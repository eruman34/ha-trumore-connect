"""Trumore cloud API client (Keycloak headless PKCE login + vehicle telemetry)."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from typing import Any

import aiohttp

from .const import (
    AUTH_BASE,
    AUTH_EXEC_ID,
    CLIENT_ID,
    REDIRECT_URI,
    REALM,
    USER_AGENT,
    VEHICLE_INFO_URL,
    VEHICLES_URL,
    WARRANTY_URL,
)


class TrumoreAuthError(Exception):
    """Login/refresh failed — credentials should be re-asked."""


class TrumoreApiError(Exception):
    """Transient API error."""


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class TrumoreClient:
    """Async client; owns a long-lived aiohttp session and token state."""

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._access: str | None = None
        self._refresh_token: str | None = None
        self._expires_at = 0.0

    # ---- auth -------------------------------------------------------------

    def _token_ready(self) -> bool:
        return bool(self._access) and self._expires_at > time.time() + 60

    async def _token_post(self, data: dict[str, str]) -> dict[str, Any]:
        try:
            resp = await self._session.post(REALM + "/protocol/openid-connect/token", data=data)
            payload = await resp.json()
        except (aiohttp.ClientError, ValueError) as err:
            raise TrumoreApiError(str(err)) from err
        if resp.status != 200:
            if resp.status in (400, 401):
                raise TrumoreAuthError(payload.get("error", f"HTTP {resp.status}"))
            raise TrumoreApiError(f"token HTTP {resp.status}")
        self._access = payload["access_token"]
        self._refresh_token = payload.get("refresh_token") or self._refresh_token
        self._expires_at = time.time() + int(payload.get("expires_in", 300))
        return payload

    async def _login(self) -> None:
        """Headless authorization-code + PKCE login (mirrors the Trumore app WebView)."""
        verifier, challenge = _pkce_pair()
        query = {
            "client_id": CLIENT_ID,
            "response_type": "code",
            "scope": "openid profile email roles",
            "redirect_uri": REDIRECT_URI,
            "state": secrets.token_hex(8),
            "nonce": secrets.token_hex(8),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "ui_locales": "tr",
            "country": "tur",
        }
        jar = aiohttp.CookieJar(unsafe=True)
        async with aiohttp.ClientSession(cookie_jar=jar, headers={"User-Agent": USER_AGENT}) as sess:
            try:
                resp = await sess.get(REALM + "/protocol/openid-connect/auth", params=query)
                html = await resp.text()
            except aiohttp.ClientError as err:
                raise TrumoreApiError(str(err)) from err
            match = re.search(r'"url":\s*"([^"]+login-actions/authenticate[^"]*)"', html)
            if not match:
                raise TrumoreApiError("login page: authenticate url not found")
            auth_url = match.group(1).replace("\\/", "/")
            if not auth_url.startswith("http"):
                auth_url = AUTH_BASE + auth_url
            try:
                resp = await sess.post(auth_url, data={"authExecId": AUTH_EXEC_ID})
                html = await resp.text()
            except aiohttp.ClientError as err:
                raise TrumoreApiError(str(err)) from err
            action = re.search(r'"loginAction":\s*"([^"]+)"', html)
            exec_id = re.search(r"[?&]execution=([0-9a-f-]{36})", action.group(1).replace("\\/", "/")) if action else None
            if not exec_id:
                raise TrumoreApiError("login form: execution not found")
            data = {
                "username": self._username,
                "password": self._password,
                "execution": exec_id.group(1),
                "action_type": "quick_login",
                "submit": "Log in",
            }
            try:
                resp = await sess.post(
                    action.group(1).replace("\\/", "/"), data=data, allow_redirects=False
                )
            except aiohttp.ClientError as err:
                raise TrumoreApiError(str(err)) from err
            location = resp.headers.get("Location", "")
            if resp.status not in (301, 302, 303) or "code=" not in location:
                raise TrumoreAuthError("login rejected (check e-mail/password)")
            code = None
            for part in location.split("?", 1)[-1].split("&"):
                if part.startswith("code="):
                    code = part[5:]
                    break
        await self._token_post(
            {
                "grant_type": "authorization_code",
                "code": code or "",
                "redirect_uri": REDIRECT_URI,
                "client_id": CLIENT_ID,
                "code_verifier": verifier,
            }
        )

    async def _refresh(self) -> bool:
        if not self._refresh_token:
            return False
        try:
            await self._token_post(
                {"grant_type": "refresh_token", "refresh_token": self._refresh_token, "client_id": CLIENT_ID}
            )
            return True
        except TrumoreAuthError:
            return False

    async def ensure_auth(self) -> None:
        if self._token_ready():
            return
        if not await self._refresh():
            await self._login()

    def token_state(self) -> dict[str, Any]:
        """Serializable token state (persist in the config entry)."""
        return {
            "access_token": self._access,
            "refresh_token": self._refresh_token,
            "expires_at": self._expires_at,
        }

    def load_token_state(self, state: dict[str, Any]) -> None:
        self._access = state.get("access_token")
        self._refresh_token = state.get("refresh_token")
        self._expires_at = float(state.get("expires_at") or 0.0)

    @property
    def access_token(self) -> str | None:
        return self._access

    def device_id(self) -> str | None:
        """Keycloak `sub` claim — the stable per-account device id the app sends."""
        if not self._access:
            return None
        try:
            payload = self._access.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            sub = claims.get("sub")
            return str(sub) if sub else None
        except (ValueError, IndexError):
            return None

    # ---- data -------------------------------------------------------------

    async def _get_json(self, url: str, params: dict[str, str] | None = None) -> Any:
        await self.ensure_auth()
        for attempt in (1, 2):
            try:
                resp = await self._session.get(
                    url, params=params, headers={"Authorization": f"Bearer {self._access}"}
                )
            except aiohttp.ClientError as err:
                raise TrumoreApiError(str(err)) from err
            if resp.status == 401 and attempt == 1:
                self._expires_at = 0.0
                await self.ensure_auth()
                continue
            if resp.status != 200:
                raise TrumoreApiError(f"HTTP {resp.status} from {url}")
            try:
                return await resp.json()
            except ValueError as err:
                raise TrumoreApiError("non-JSON response") from err
        raise TrumoreApiError("unauthorized after retry")

    async def vehicles(self) -> list[dict[str, Any]]:
        data = await self._get_json(VEHICLES_URL)
        return data if isinstance(data, list) else []

    async def vehicle_info(self, vin: str) -> dict[str, Any]:
        data = await self._get_json(VEHICLE_INFO_URL, {"vin": vin})
        return data if isinstance(data, dict) else {}

    async def _post_json(self, url: str, body: dict[str, Any]) -> Any:
        await self.ensure_auth()
        for attempt in (1, 2):
            try:
                resp = await self._session.post(
                    url, json=body, headers={"Authorization": f"Bearer {self._access}"}
                )
            except aiohttp.ClientError as err:
                raise TrumoreApiError(str(err)) from err
            if resp.status == 401 and attempt == 1:
                self._expires_at = 0.0
                await self.ensure_auth()
                continue
            if resp.status != 200:
                raise TrumoreApiError(f"HTTP {resp.status} from {url}")
            try:
                return await resp.json()
            except ValueError as err:
                raise TrumoreApiError("non-JSON response") from err
        raise TrumoreApiError("unauthorized after retry")

    async def warranty_info(self, vin: str) -> dict[str, Any]:
        """Warranty rows for one VIN from the super-app insurance gateway.

        ``POST .../ExtendedWarranty/SmartDevices`` lists every vehicle on the
        account; the response carries the factory warranty ("standart*") and
        any extended warranty ("extended*") per coverage type.
        """
        data = await self._post_json(WARRANTY_URL, {})
        for row in (data or {}).get("data") or []:
            if row.get("vin") == vin:
                return row
        return {}

    @staticmethod
    def extract_warranties(row: dict[str, Any]) -> dict[str, Any]:
        """Flatten the warranty row; the 0001-01-01 zero date means 'none'."""

        def real_date(value: Any) -> str | None:
            if not isinstance(value, str) or value.startswith("0001-"):
                return None
            return value

        out: dict[str, Any] = {
            "warranty_km_limit": None, "warranty_status": None,
            "battery_warranty_km_limit": None, "battery_warranty_status": None,
        }
        for item in row.get("smartDeviceWarranties") or []:
            coverage = (
                "battery_warranty" if item.get("type") == "BATTERY" else "warranty"
            )
            # extended coverage wins over the factory one when present
            start = real_date(item.get("extendedStartDate") if item.get("isExtended") else None) \
                or real_date(item.get("standartStartDate"))
            end = real_date(item.get("extendedEndDate") if item.get("isExtended") else None) \
                or real_date(item.get("standartEndDate"))
            status = item.get("extendedStatus") if item.get("isExtended") else item.get("standartStatus")
            out[f"{coverage}_start"] = start
            out[f"{coverage}_end"] = end
            out[f"{coverage}_status"] = (status or "NONE").lower()
            out[f"{coverage}_km_limit"] = (
                item.get("extendedMileageLimit")
                if item.get("isExtended") and item.get("extendedMileageLimit")
                else item.get("standartMileageLimit")
            ) or None
        return out

    @staticmethod
    def extract(data: dict[str, Any]) -> dict[str, Any]:
        """Flatten the VehicleInfo payload to plain fields."""

        def content(node: Any) -> dict:
            return (node or {}).get("content") or {}

        tel = data.get("telemetry") or {}
        batt = content(tel.get("battery"))
        rng = content(tel.get("vehicleRange"))
        rng_val = (rng.get("estRange") or {}).get("range")
        # >=900 is the TSP "--" sentinel (range unknown), not a real distance
        rng_val = rng_val if rng_val and rng_val < 900 else None
        loc = content(tel.get("location"))
        tp = content(tel.get("tirePressure"))
        odo = (tel.get("odometerStatus") or {}).get("odometerStatusContent") or {}
        b12 = (tel.get("batteryPowerStatus") or {}).get("batteryPowerStatusContent") or {}
        drive = content(tel.get("driveMode")).get("driveModeState") or {}
        last_trip = (data.get("lastTripInfo") or {}).get("myTrip") or {}
        cur_trip = (data.get("lastTripInfo") or {}).get("currentTrip") or {}
        out: dict[str, Any] = {
            "vin": data.get("vin"),
            "updated_on": tel.get("updatedOn") or data.get("timestamp"),
            "soc": (batt.get("batteryStateOfCharge") or {}).get("batteryStateOfChargeValue"),
            "energy_kwh": (batt.get("batteryTotalEnergy") or {}).get("batteryTotalEnergyValue"),
            "est_range": rng_val,
            "latitude": (loc.get("latitude") or {}).get("latitudeValue"),
            "longitude": (loc.get("longitude") or {}).get("longitudeValue"),
        }
        kpa_to_psi = 0.1450377
        for corner in ("frontLeft", "frontRight", "rearLeft", "rearRight"):
            kpa = (tp.get(corner) or {}).get(f"{corner}Value") if isinstance(tp, dict) else None
            out[f"tpms_{corner}"] = round(kpa * kpa_to_psi, 1) if kpa else None

        # richer vehicle card: odometer, cabin/outside temp, 12V battery, last trip
        odo_m = (odo.get("odometer") or {}).get("odometerValue")
        out["odometer_km"] = round(odo_m / 1000, 1) if odo_m else None
        out["outside_temp"] = (odo.get("outsideTemp") or {}).get("outsideTempValue")
        out["inside_temp"] = round(v, 1) if (v := (odo.get("insideTemp") or {}).get("insideTempValue")) else None
        low_soc = (
            (b12.get("lowVoltageStateOfChargeValue") or {}).get("lowVoltageStateOfChargeValue")
        )
        # 255 is the TSP "not available" sentinel (vehicle asleep)
        out["battery_12v"] = low_soc if low_soc not in (None, 0, 255) else None
        dist_m = last_trip.get("distance")
        out["last_trip_km"] = round(dist_m / 1000, 1) if dist_m else None
        dur = last_trip.get("duration") or {}
        minutes = int(dur.get("hours") or 0) * 60 + int(dur.get("minutes") or 0)
        out["last_trip_minutes"] = minutes or None
        out["last_trip_consumption"] = last_trip.get("avgConsumptions") or None
        out["last_trip_avg_speed"] = last_trip.get("avgSpeed") or None
        out["last_trip_time"] = last_trip.get("updatedOn")

        # trip computer: totals since the last user reset
        cur_m = cur_trip.get("distance")
        out["trip_since_reset_km"] = round(cur_m / 1000, 1) if cur_m else None
        cur_dur = cur_trip.get("duration") or {}
        cur_minutes = int(cur_dur.get("hours") or 0) * 60 + int(cur_dur.get("minutes") or 0)
        out["trip_since_reset_minutes"] = cur_minutes or None
        out["trip_since_reset_consumption"] = cur_trip.get("avgConsumptions") or None
        out["trip_since_reset_avg_speed"] = cur_trip.get("avgSpeed") or None
        mode = drive.get("driveMode")
        out["drive_mode"] = (
            mode.replace("DRIVEMODE_", "").title() if isinstance(mode, str) and mode else None
        )

        # vehicle software version (matches the app's "Yazılım sürümü" card)
        ver = data.get("versionInfo") or {}
        out["software_version"] = ver.get("version") or None
        out["software_updated_on"] = ver.get("updatedOn") or None
        return out

    async def close(self) -> None:
        pass  # session is owned by HA's http component
