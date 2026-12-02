"""Protocol helpers for Yuanda SG500 WiFi module frames."""
import struct

HEADER = bytes.fromhex("40 01 00 00 c4 25 00 4f 01 01")


def crc16_x25(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def build_frame(seq: int, func: int, payload: bytes = b"", request: bool = True, flag: int = 0x10, tail: int = 0x01, mac: bytes | None = None, sub: int = 0x01) -> bytes:
    """Build a 179-byte command frame; payload is placed at byte 37.

    tail is byte 176: 0x01 for query/status frames, 0x18 for set commands.
    sub is byte 33: 0x01 = power on, 0x00 = value-setting (speed) commands.
    mac: target module MAC (6 bytes), learned from the device's own frames.
    Building a command before the MAC is known is an error, so a frame never
    gets sent to somebody else's module.
    """
    if mac is None or len(mac) != 6:
        raise ValueError("module MAC unknown; wait for a device frame first")
    body = bytearray(176)
    body[0:2] = b"\x00\xb2"
    body[2:12] = HEADER
    body[12:18] = mac
    body[18] = flag
    body[21] = seq & 0xFF
    body[22] = 0x00
    body[30] = 0x01 if request else 0x02
    body[31] = func
    body[32] = sub & 0xFF
    body[36:36 + len(payload)] = payload
    body[175] = tail
    crc = crc16_x25(bytes(body))
    return b"\x5a" + bytes(body) + struct.pack(">H", crc)


def parse_frame(frame: bytes) -> dict:
    if len(frame) < 5 or frame[0] != 0x5A:
        raise ValueError("invalid frame")
    body = frame[1:-2]
    crc = int.from_bytes(frame[-2:], "big")
    return {
        "len": len(frame),
        "crc_ok": crc == crc16_x25(body),
        "flag": frame[19],
        "seq": frame[22],
        "dir_flag": frame[23],
        "request_flag": frame[31],
        "func": frame[32],
        "sub": frame[33],
        "payload": frame[37:-2],
    }


def set_speed_frame(seq: int, speed: int, mac: bytes | None = None) -> bytes:
    """调风速帧：func=0x04, sub(byte33)=0x00, tail=0x18, byte37=speed。

    抓包确认（20:23:01 云端下发）：sub 必须为 0x00；若为 0x01 模块会当成
    开机指令并忽略风速值，表现为「能读不能写」。
    """
    if not 1 <= speed <= 50:
        raise ValueError("speed must be 1..50")
    return build_frame(seq, 0x04, bytes([speed]), tail=0x18, mac=mac, sub=0x00)


def query_speed_frame(seq: int, mac: bytes | None = None) -> bytes:
    """未使用：抓包中没有云端查询样本，此帧与开机帧同构，调用会误开机。"""
    return build_frame(seq, 0x04, b"\x00", mac=mac, sub=0x00)


def power_frame(seq: int, on: bool, mac: bytes | None = None) -> bytes:
    """开关机帧：func=0x04，sub(byte33)=1 开机 / 0 关机，tail=0x01。
    抓包确认：19:20:28 云端下发 01 04 01（sub=1）开机，18:59:45 下发 01 04 00 关机。
    """
    f = bytearray(build_frame(seq, 0x04, b"", tail=0x01, mac=mac))
    f[33] = 0x01 if on else 0x00  # sub=1 开机, sub=0 关机
    f[37] = 0x00
    f[-2:] = struct.pack(">H", crc16_x25(bytes(f[1:-2])))
    return bytes(f)


def power_off_frame(seq: int, mac: bytes | None = None) -> bytes:
    return power_frame(seq, False, mac)


def power_on_frame(seq: int, mac: bytes | None = None) -> bytes:
    return power_frame(seq, True, mac)
