"""Govee BLE "v1" encryption (AES-128-ECB block + RC4 tail) — fork patch for the H70A1.

Used by devices such as the H70A1 that expose no 2b12 version characteristic
yet silently ignore plaintext frames. Verified against an Android HCI capture
of the Govee Home app talking to an H70A1 (fw 1.03.00, hw 3.05.00):

  > E7 01 <17 random> <xor>       encrypted with the shared communication key
  < E7 01 <16-byte session key> ..
  > E7 02 <17 random> <xor>
  < E7 02 ...                     handshake confirmed
  then every 20-byte frame is v1_transform(frame, session_key)

The communication key is a vendor-global constant compiled into the app
(same constant used by teh-hippo/ha-govee-led-ble, MIT). Not a user secret.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from dataclasses import dataclass
from functools import reduce
from operator import xor

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

try:  # cryptography >= 43
    from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
except ImportError:  # pragma: no cover
    from cryptography.hazmat.primitives.ciphers.algorithms import ARC4

_LOGGER = logging.getLogger(__name__)

KEY_COMMUNICATION = b"MakingLifeSmarte"
V1_MODELS = {"H70A1"}
_MAGIC = 0xE7


def v1_transform(data: bytes, key: bytes, *, encrypt: bool) -> bytes:
    boundary = len(data) // 16 * 16
    cipher = Cipher(algorithms.AES(key), modes.ECB())  # vendor's choice
    ctx = cipher.encryptor() if encrypt else cipher.decryptor()
    result = ctx.update(data[:boundary]) + ctx.finalize()
    if boundary < len(data):
        tail = Cipher(ARC4(key), mode=None).encryptor()
        result += tail.update(data[boundary:]) + tail.finalize()
    return result


def _handshake(opcode: int) -> bytes:
    body = bytes((_MAGIC, opcode)) + os.urandom(17)
    return v1_transform(body + bytes((reduce(xor, body),)), KEY_COMMUNICATION, encrypt=True)


def _parse(payload: bytes, key: bytes) -> bytes | None:
    if len(payload) != 20:
        return None
    plain = v1_transform(payload, key, encrypt=False)
    return plain if reduce(xor, plain) == 0 else None


@dataclass
class GoveeV1Session:
    key: bytes

    def wrap(self, frame: bytes) -> bytes:
        return v1_transform(frame, self.key, encrypt=True)

    def unwrap(self, packet: bytes) -> bytes:
        return v1_transform(packet, self.key, encrypt=False)


async def async_establish_v1_session(client, write_uuid: str, notify_uuid: str, *, timeout: float = 6.0) -> GoveeV1Session:
    loop = asyncio.get_running_loop()
    replies: dict[int, asyncio.Future[bytes]] = {1: loop.create_future(), 2: loop.create_future()}

    def _on_notify(_sender, data: bytearray) -> None:
        plain = _parse(bytes(data), KEY_COMMUNICATION)
        if plain and plain[0] == _MAGIC and plain[1] in replies and not replies[plain[1]].done():
            replies[plain[1]].set_result(plain)

    await client.start_notify(notify_uuid, _on_notify)
    try:
        async with asyncio.timeout(timeout):
            await client.write_gatt_char(write_uuid, _handshake(1), response=False)
            key = (await replies[1])[2:18]
            await client.write_gatt_char(write_uuid, _handshake(2), response=False)
            await replies[2]
    except BaseException:
        with contextlib.suppress(Exception):
            await client.stop_notify(notify_uuid)
        raise
    _LOGGER.debug("Govee v1 BLE session established with %s", client.address)
    return GoveeV1Session(key=bytes(key))
