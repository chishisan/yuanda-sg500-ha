"""Embedded TCP proxy: replaces the vendor cloud for the SG500 WiFi module.

The module is an HF-LPB100 that dials a fixed ``server:port`` and speaks the
Yuanda frame protocol over that socket. There is no local API, so something has
to sit in front of it. This module does that inside Home Assistant:

    WiFi module --TCP--> :9000 (this proxy) --TCP--> vendor cloud :9000
    commands are injected straight into the module socket

The vendor cloud keeps working (so the phone app stays online), and Home
Assistant gets live state without any external helper process.
"""
from __future__ import annotations

import asyncio
import logging

from . import frames

_LOGGER = logging.getLogger(__name__)

READ_SIZE = 8192
UPSTREAM_TIMEOUT = 8
REPEAT_DELAY = 0.6


class LocalBridge:
    """TCP proxy + command injector running in the HA event loop."""

    def __init__(self, hub, cloud_host: str, cloud_port: int, listen_port: int):
        self.hub = hub
        self.cloud_host = cloud_host
        self.cloud_port = cloud_port
        self.listen_port = listen_port
        self._server: asyncio.AbstractServer | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self._tasks: set[asyncio.Task] = set()
        self._seq = 0
        self._mac: bytes | None = None

    async def async_start(self) -> None:
        self._server = await asyncio.start_server(
            self._client_cb, "0.0.0.0", self.listen_port
        )
        _LOGGER.info(
            "Yuanda local proxy listening on :%s, forwarding to %s:%s",
            self.listen_port, self.cloud_host, self.cloud_port,
        )

    async def _client_cb(self, reader: asyncio.StreamReader,
                         writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._tasks.add(task)
        try:
            await self._handle_client(reader, writer)
        finally:
            if task is not None:
                self._tasks.discard(task)

    async def async_stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.close()
        for writer in list(self._writers):
            try:
                writer.close()
            except Exception:  # pragma: no cover - shutdown path
                pass
        self._writers.clear()
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        if server is not None:
            # wait_closed() waits for every live connection to finish, and the
            # module keeps its socket open forever, so it must be bounded.
            try:
                await asyncio.wait_for(server.wait_closed(), 3)
            except Exception:  # pragma: no cover - shutdown path
                pass

    # ------------------------------------------------------------------ proxy

    async def _handle_client(self, reader: asyncio.StreamReader,
                             writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        try:
            up_reader, up_writer = await asyncio.wait_for(
                asyncio.open_connection(self.cloud_host, self.cloud_port),
                UPSTREAM_TIMEOUT,
            )
        except Exception as exc:
            _LOGGER.warning("Yuanda proxy: cloud connect failed (%s), closing %s", exc, peer)
            writer.close()
            return

        _LOGGER.info("Yuanda module connected from %s", peer)
        self._writers.add(writer)
        self.hub.async_set_online(True)

        try:
            await asyncio.gather(
                self._pump(reader, up_writer, parse=True),
                self._pump(up_reader, writer, parse=False),
            )
        except Exception as exc:  # pragma: no cover - network noise
            _LOGGER.debug("Yuanda proxy session ended: %s", exc)
        finally:
            self._writers.discard(writer)
            for sock in (writer, up_writer):
                try:
                    sock.close()
                except Exception:
                    pass
            _LOGGER.info("Yuanda module disconnected (%s)", peer)
            if not self._writers:
                self.hub.async_set_online(False)

    async def _pump(self, src: asyncio.StreamReader, dst: asyncio.StreamWriter,
                    parse: bool) -> None:
        try:
            while True:
                data = await src.read(READ_SIZE)
                if not data:
                    break
                if parse:
                    self._observe(data)
                dst.write(data)
                await dst.drain()
        except (ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
            pass
        except Exception as exc:  # pragma: no cover
            _LOGGER.debug("Yuanda proxy pump error: %s", exc)

    # ------------------------------------------------------------------ state

    def _observe(self, data: bytes) -> None:
        """Parse status frames coming from the module."""
        if len(data) < 52 or data[0] != 0x5A or data[2] != 0xB2:
            return
        if len(data) >= 19 and data[13:19] != b"\x00\x00\x00\x00\x00\x00":
            self._mac = bytes(data[13:19])
        self.hub.apply_status_frame(data)

    # --------------------------------------------------------------- commands

    def _next_seq(self) -> int:
        self._seq += 1
        if self._seq > 249:
            self._seq = 1
        return self._seq

    async def _send(self, frame: bytes) -> int:
        sent = 0
        for writer in list(self._writers):
            try:
                writer.write(frame)
                await writer.drain()
                sent += 1
            except Exception as exc:
                _LOGGER.debug("Yuanda inject failed: %s", exc)
        return sent

    async def _send_repeated(self, build) -> int:
        if self._mac is None:
            _LOGGER.warning("Yuanda module MAC unknown yet, command not sent")
            return 0
        result = 0
        for _ in range(2):
            result = await self._send(build(self._next_seq(), self._mac))
            await asyncio.sleep(REPEAT_DELAY)
        return result

    async def async_set_speed(self, speed: int) -> None:
        await self._send_repeated(lambda seq, mac: frames.set_speed_frame(seq, speed, mac))

    async def async_set_power(self, on: bool) -> None:
        await self._send_repeated(
            lambda seq, mac: (
                frames.power_on_frame(seq, mac) if on else frames.power_off_frame(seq, mac)
            )
        )

    async def async_query(self) -> None:
        if self._mac is None:
            return
        await self._send(frames.query_speed_frame(self._next_seq(), self._mac))
