#!/usr/bin/env python3
"""Yuanda SG500 bridge service.

A transparent TCP proxy between the SG500 WiFi module and the original cloud,
plus a small HTTP API that the Home Assistant integration talks to.

    WiFi module --TCP--> :9000 (this bridge) --TCP--> original cloud
    HA integration --HTTP--> :9123 (this bridge)

Environment variables:
    CLOUD_HOST      original cloud host (default 111.230.217.138)
    CLOUD_PORT      original cloud port (default 9000)
    PROXY_PORT      local TCP proxy port for the WiFi module (default 9000)
    HTTP_PORT       HTTP API port (default 9123)
    STATE_DIR       directory for seq/power state files (default ./)

HTTP API:
    GET /status              -> device state JSON
    GET /set?speed=N         -> set speed 1..50
    GET /power?on=0|1        -> power off/on
    GET /query               -> query frame
    GET /raw?hex=...         -> inject a raw frame (debug)

Requires only the Python 3 standard library (no pip packages).
"""
import json
import os
import socket
import socketserver
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import yuanda_protocol as yp

CLOUD_HOST = os.environ.get("CLOUD_HOST", "111.230.217.138")
CLOUD_PORT = int(os.environ.get("CLOUD_PORT", "9000"))
PROXY_PORT = int(os.environ.get("PROXY_PORT", "9000"))
HTTP_PORT = int(os.environ.get("HTTP_PORT", "9123"))
STATE_DIR = os.environ.get("STATE_DIR", ".")

SEQ_PATH = os.path.join(STATE_DIR, "yuanda_seq.txt")
POWER_PATH = os.path.join(STATE_DIR, "yuanda_power.txt")

_lock = threading.RLock()
_devices = set()
_state = {
    "speed": None, "co2": None, "airflow": None,
    "indoor_temp": None, "outdoor_temp": None,
    "fresh_temp": None, "exhaust_temp": None,
    "last_seen": 0.0, "seq": 1, "power": 1, "mac": None,
}

try:
    with open(SEQ_PATH, "r", encoding="ascii") as f:
        _state["seq"] = max(0, min(249, int(f.read().strip())))
except Exception:
    pass
try:
    with open(POWER_PATH, "r", encoding="ascii") as f:
        _state["power"] = 1 if f.read().strip() == "1" else 0
except Exception:
    pass


def _be(data, i):
    return int.from_bytes(data[i:i + 2], "big")


def _temp(data, i):
    v = _be(data, i)
    return None if v == 0 else round((v - 250) / 10, 1)


def log(line):
    print(line, flush=True)


def observe(tag, data):
    """Parse 179-byte status frames and func=04 ACK frames."""
    if tag != "DEV->CLOUD" or len(data) < 52 or data[0] != 0x5A or data[2] != 0xB2:
        return
    speed, co2, airflow = data[37], _be(data, 46), _be(data, 50)
    with _lock:
        # Learn the real module MAC from its frames so this bridge works with
        # any SG500 unit, not just the one whose MAC was hardcoded.
        if len(data) >= 19 and data[13:19] != b"\x00\x00\x00\x00\x00\x00":
            _state["mac"] = bytes(data[13:19])
        if 1 <= speed <= 50:
            _state["speed"] = speed
        if 0 < co2 < 10000:
            _state["co2"] = co2
        if 0 <= airflow < 10000:
            _state["airflow"] = airflow
        _state["indoor_temp"] = _temp(data, 38)
        _state["outdoor_temp"] = _temp(data, 40)
        _state["fresh_temp"] = _temp(data, 42)
        _state["exhaust_temp"] = _temp(data, 44)
        # Power state lives in the periodic func=0x05 status frame at byte33.
        if len(data) > 33 and data[32] == 0x05 and data[33] in (0, 1):
            p = 1 if data[33] == 1 else 0
            if p != _state["power"]:
                _state["power"] = p
                try:
                    with open(POWER_PATH, "w", encoding="ascii") as f:
                        f.write(str(p))
                except Exception:
                    pass
        _state["last_seen"] = time.time()


class ProxyHandler(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(None)
        peer = client.getpeername()
        log(f"=== DEVICE Connected {peer}")
        try:
            upstream = socket.create_connection((CLOUD_HOST, CLOUD_PORT), timeout=8)
            upstream.settimeout(None)
        except Exception as exc:
            log(f"!!! upstream failed: {exc}")
            client.close()
            return
        with _lock:
            _devices.add(client)
        stop = threading.Event()

        def pump(src, dst, tag):
            try:
                while not stop.is_set():
                    data = src.recv(8192)
                    if not data:
                        break
                    observe(tag, data)
                    dst.sendall(data)
            except Exception as exc:
                log(f"!!! pump {tag}: {exc}")
            finally:
                stop.set()

        t1 = threading.Thread(target=pump, args=(client, upstream, "DEV->CLOUD"), daemon=True)
        t2 = threading.Thread(target=pump, args=(upstream, client, "CLOUD->DEV"), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        with _lock:
            _devices.discard(client)
        client.close()
        upstream.close()
        log(f"=== DEVICE Disconnected {peer}")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def next_seq():
    with _lock:
        n = _state["seq"] + 1
        if n >= 250:
            n = 1
        _state["seq"] = n
    try:
        with open(SEQ_PATH, "w", encoding="ascii") as f:
            f.write(str(n))
    except Exception:
        pass
    return n


def inject(frame):
    with _lock:
        targets = list(_devices)
    for sock in targets:
        try:
            sock.sendall(frame)
        except Exception as exc:
            log(f"!!! inject failed: {exc}")
    return len(targets)


def send_repeated(build, times=2):
    """Device occasionally ignores a single frame; send with fresh seq."""
    with _lock:
        mac = _state.get("mac")
    n = 0
    for _ in range(times):
        n = inject(build(next_seq(), mac))
        time.sleep(0.6)
    return n


class ApiHandler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/status":
            with _lock:
                snap = {k: _state[k] for k in (
                    "speed", "co2", "airflow", "indoor_temp",
                    "outdoor_temp", "fresh_temp", "exhaust_temp",
                    "last_seen", "power"
                )}
                online = len(_devices) > 0
            snap["online"] = online
            snap["last_seen"] = (
                datetime.fromtimestamp(snap["last_seen"]).isoformat()
                if snap["last_seen"] else None
            )
            self._send(snap)
        elif u.path == "/set":
            try:
                speed = int(q.get("speed", ["0"])[0])
                if not 1 <= speed <= 50:
                    raise ValueError("speed must be 1..50")
                n = send_repeated(lambda seq, mac: yp.set_speed_frame(seq, speed, mac))
                self._send({"ok": n > 0, "speed": speed, "targets": n})
            except Exception as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
        elif u.path == "/power":
            try:
                on = q.get("on", ["0"])[0] in ("1", "true", "on")
                n = send_repeated(
                    lambda seq, mac: yp.power_on_frame(seq, mac) if on else yp.power_off_frame(seq, mac)
                )
                self._send({"ok": n > 0, "on": on, "targets": n})
            except Exception as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
        elif u.path == "/query":
            try:
                with _lock:
                    mac = _state.get("mac")
                n = inject(yp.query_speed_frame(next_seq(), mac))
                self._send({"ok": n > 0, "targets": n})
            except Exception as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
        elif u.path == "/raw":
            try:
                frame = bytes.fromhex(q.get("hex", [""])[0].replace(" ", ""))
                n = inject(frame)
                self._send({"ok": n > 0, "targets": n, "len": len(frame)})
            except Exception as exc:
                self._send({"ok": False, "error": str(exc)}, 400)
        else:
            self._send({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    log(f"### Yuanda bridge: proxy :{PROXY_PORT} -> {CLOUD_HOST}:{CLOUD_PORT}, api :{HTTP_PORT}")
    threading.Thread(
        target=Server(("0.0.0.0", PROXY_PORT), ProxyHandler).serve_forever,
        daemon=True,
    ).start()
    ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), ApiHandler).serve_forever()
