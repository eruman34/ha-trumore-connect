"""Remote A/C control over the Togg gRPC gateway (tva-api:9443, HTTP/2).

Schema reverse-engineered against a live vehicle (Dec 2026):

- ``GetClimateControlStatus`` is *server streaming*; the request is
  ``{1: string vin}`` and the first streamed message is a snapshot:
  ``{1: {1: varint state, 2: {1: float target_c}}}`` — the ``state`` field is
  absent (proto3 default 0) while the A/C is off, ``1`` while it runs.
- ``SendClimateControlCommand`` request is
  ``{1: string vin, 2: {1: varint action, 2: float target_c}}`` with
  ``action`` 1 = start, 0 = stop. The server replies with an empty stream, so
  a unary client sees an "END_STREAM" error; that means success here.

Starting takes up to ~4 minutes to surface in the status (the app warns about
this); stopping reflects quickly. The remote A/C auto-stops after 15 minutes.

The calls are blocking; call them from an executor thread.
"""
from __future__ import annotations

import logging
import struct
import time
from typing import Any

import grpc

_LOGGER = logging.getLogger(__name__)

GRPC_TARGET = "tva-api.togg.cloud:9443"
_SERVICE = "tr.com.togg.tva.remotecontrol.gRpcRemoteControlService"
_GET = f"/{_SERVICE}/GetClimateControlStatus"
_SEND = f"/{_SERVICE}/SendClimateControlCommand"

ACTION_STOP = 0
ACTION_START = 1


class TrumoreRemoteControlError(Exception):
    """gRPC call failed."""


def _field_bytes(num: int, payload: bytes) -> bytes:
    return bytes([(num << 3) | 2, len(payload)]) + payload


def _varint_field(num: int, value: int) -> bytes:
    out = bytearray([(num << 3) | 0])
    while True:
        b = value & 0x7F
        value >>= 7
        out.append(b | (0x80 if value else 0))
        if not value:
            break
    return bytes(out)


def _parse_fields(payload: bytes) -> list[tuple[int, str, Any]]:
    """Minimal protobuf walker -> [(field, kind, value)]."""
    out: list[tuple[int, str, Any]] = []
    i = 0
    n = len(payload)
    while i < n:
        key = payload[i]
        i += 1
        field, wire = key >> 3, key & 7
        if wire == 0:
            value = 0
            shift = 0
            while i < n:
                byte = payload[i]
                i += 1
                value |= (byte & 0x7F) << shift
                shift += 7
                if not byte & 0x80:
                    break
            out.append((field, "varint", value))
        elif wire == 2:
            if i >= n:
                break
            length = payload[i]
            i += 1
            sub = payload[i : i + length]
            i += length
            out.append((field, "bytes", sub))
        elif wire == 5:
            sub = payload[i : i + 4]
            i += 4
            if len(sub) == 4:
                out.append((field, "float", struct.unpack("<f", sub)[0]))
        elif wire == 1:
            sub = payload[i : i + 8]
            i += 8
            if len(sub) == 8:
                out.append((field, "double", struct.unpack("<d", sub)[0]))
        else:
            break
    return out


def _sub(payload: bytes, field: int) -> bytes | None:
    for fnum, kind, value in _parse_fields(payload):
        if fnum == field and kind == "bytes":
            return value
    return None


class TrumoreRemoteControl:
    """Blocking gRPC client for the vehicle's remote climate service."""

    def __init__(self, token: str, device_id: str | None) -> None:
        self._metadata = [
            ("authorization", f"Bearer {token}"),
            ("x-app-version", "2.1.28"),
            ("x-app-build-number", "667"),
            ("x-app-platform", "android"),
            ("x-device-id", device_id or "home-assistant"),
        ]

    def _channel(self) -> grpc.Channel:
        return grpc.secure_channel(GRPC_TARGET, grpc.ssl_channel_credentials())

    def get_status(self, vin: str) -> dict[str, Any]:
        """Return {active: bool|None, target_c: float|None}."""
        request = _field_bytes(1, vin.encode())
        with self._channel() as channel:
            stub = channel.unary_stream(
                _GET,
                request_serializer=lambda b: b,
                response_deserializer=lambda b: b,
            )
            call = stub(request, metadata=self._metadata, timeout=30)
            try:
                for message in call:
                    inner = _sub(message, 1)
                    if inner is None:
                        return {"active": None, "target_c": None}
                    active: bool | None = None
                    target: float | None = None
                    for fnum, kind, value in _parse_fields(inner):
                        if fnum == 1 and kind == "varint":
                            active = value != 0
                        elif fnum == 2 and kind == "bytes":
                            for snum, skind, sval in _parse_fields(value):
                                if snum == 1 and skind == "float":
                                    target = round(sval, 1)
                    return {"active": active if active is not None else False, "target_c": target}
            except grpc.RpcError as err:
                raise TrumoreRemoteControlError(str(err.details())) from err
            finally:
                call.cancel()
        return {"active": None, "target_c": None}

    def set_climate(self, vin: str, action: int, target_c: float) -> None:
        """Send start/stop with a target temperature.

        The reply is a stream with one message: {1: command-uuid, 2: state}.
        state "FAILED" means the vehicle did not take the command right now
        (deeply asleep, or a previous command is still finishing). Like the
        app's command queue, resend shortly before giving up.
        """
        inner = (
            _varint_field(1, action)
            + bytes([0x15])
            + struct.pack("<f", target_c)
        )
        request = _field_bytes(1, vin.encode()) + _field_bytes(2, inner)
        for attempt in range(3):
            state = self._send_once(request)
            if state is None or state.upper() != "FAILED":
                return
            time.sleep(10)
        raise TrumoreRemoteControlError(
            "vehicle rejected the climate command (asleep/offline)"
        )

    def _send_once(self, request: bytes) -> str | None:
        """One Send call; returns the state string, or None if accepted silently."""
        with self._channel() as channel:
            stub = channel.unary_stream(
                _SEND,
                request_serializer=lambda b: b,
                response_deserializer=lambda b: b,
            )
            call = stub(request, metadata=self._metadata, timeout=20)
            try:
                for message in call:
                    state: str | None = None
                    for fnum, kind, value in _parse_fields(message):
                        if fnum == 2 and kind == "bytes":
                            state = value.decode("ascii", "replace")
                    return state
            except grpc.RpcError as err:
                if err.code() not in (
                    grpc.StatusCode.UNKNOWN,
                    grpc.StatusCode.DEADLINE_EXCEEDED,
                ):
                    raise TrumoreRemoteControlError(
                        str(err.details() or err.code())
                    ) from err
            finally:
                call.cancel()
        return None
