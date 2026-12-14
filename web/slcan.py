"""SLCAN (Lawicel) client for a CANable on macOS.

Opens the serial port at 500 kbit/s and reads the VIN with the same UDS request
the diagnostic engine uses (22 F1 90 on the shared gateway and cluster addresses).
Service routines stay in owis-cli; this module only identifies the car.
"""
import os
import select
import termios
import time

VIN_PAIRS = ((0x7E0, 0x7E8), (0x710, 0x77A), (0x714, 0x77E), (0x713, 0x77D), (0x715, 0x77F))
YEAR_CODES = "123456789ABCDEFGHJKLMNPRSTVWXY"


def vin_valid(vin):
    if len(vin) != 17 or not vin.startswith("WP"):
        return False
    return all(c.isalnum() and c not in "IOQ" for c in vin)


def vin_model_type(vin):
    if not vin_valid(vin):
        return ""
    if vin[6] == "A" and vin[3:6] != "ZZZ":
        return "9" + vin[7] + vin[11]
    return vin[6] + vin[7] + vin[11]


def vin_model_year(vin):
    if not vin_valid(vin):
        return 0
    i = YEAR_CODES.find(vin[9])
    return 2001 + i if i >= 0 else 0


class Slcan:
    def __init__(self, port):
        self.port = port
        self.fd = None
        self.buf = b""

    def open(self):
        self.fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            attr = termios.tcgetattr(self.fd)
            attr[0] = 0
            attr[1] = 0
            attr[2] |= termios.CLOCAL | termios.CREAD
            attr[3] = 0
            attr[4] = termios.B115200
            attr[5] = termios.B115200
            attr[6][termios.VMIN] = 0
            attr[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSANOW, attr)
        except termios.error:
            pass
        self._write("\r")
        self._write("C\r")
        self._write("S6\r")
        self._write("O\r")
        time.sleep(0.05)
        self._drain()

    def close(self):
        if self.fd is None:
            return
        try:
            self._write("C\r")
        except OSError:
            pass
        os.close(self.fd)
        self.fd = None

    def _write(self, text):
        data = text.encode()
        while data:
            n = os.write(self.fd, data)
            data = data[n:]

    def _drain(self):
        while True:
            ready, _, _ = select.select([self.fd], [], [], 0)
            if not ready:
                return
            try:
                chunk = os.read(self.fd, 512)
            except BlockingIOError:
                return
            if not chunk:
                return

    def send_frame(self, can_id, data):
        body = "".join("%02X" % b for b in data)
        self._write("t%03X%X%s\r" % (can_id & 0x7FF, len(data), body))

    def recv_frame(self, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            end = self.buf.find(b"\r")
            if end < 0:
                wait = max(0, deadline - time.time())
                ready, _, _ = select.select([self.fd], [], [], wait)
                if not ready:
                    break
                try:
                    chunk = os.read(self.fd, 512)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                self.buf += chunk
                continue
            line = self.buf[:end].decode("ascii", "ignore")
            self.buf = self.buf[end + 1:]
            frame = _parse_frame(line)
            if frame:
                return frame
        return None

    def isotp(self, tx, rx, payload, timeout):
        frame = [len(payload)] + list(payload)
        frame += [0xAA] * (8 - len(frame))
        self.send_frame(tx, frame)
        first = self._wait_id(rx, timeout)
        if not first:
            return None
        kind = first[0] >> 4
        if kind == 0:
            n = first[0] & 0x0F
            if n == 0 or n + 1 > len(first):
                return None
            return first[1:1 + n]
        if kind != 1 or len(first) < 8:
            return None
        length = ((first[0] & 0x0F) << 8) | first[1]
        out = list(first[2:])
        self.send_frame(tx, [0x30, 0x00, 0x00, 0xAA, 0xAA, 0xAA, 0xAA, 0xAA])
        seq = 1
        while len(out) < length:
            nxt = self._wait_id(rx, 1.0)
            if not nxt or (nxt[0] >> 4) != 2 or (nxt[0] & 0x0F) != seq:
                return None
            out.extend(nxt[1:])
            seq = (seq + 1) & 0x0F
        return out[:length]

    def _wait_id(self, can_id, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            frame = self.recv_frame(deadline - time.time())
            if frame and frame[0] == can_id:
                return frame[1]
        return None


def _parse_frame(line):
    if len(line) < 5 or line[0] not in "tT":
        return None
    try:
        if line[0] == "t":
            can_id = int(line[1:4], 16)
            n = int(line[4], 16)
            raw = line[5:5 + n * 2]
        else:
            can_id = int(line[1:9], 16)
            n = int(line[9], 16)
            raw = line[10:10 + n * 2]
        if len(raw) != n * 2:
            return None
        data = [int(raw[i:i + 2], 16) for i in range(0, len(raw), 2)]
        return can_id, data
    except ValueError:
        return None


def read_vin(port, each_timeout=0.35):
    """Return the VIN string, or '' when the port opens but no module answers."""
    link = Slcan(port)
    link.open()
    try:
        for tx, rx in VIN_PAIRS:
            payload = link.isotp(tx, rx, [0x22, 0xF1, 0x90], each_timeout)
            if not payload or payload[0] != 0x62 or len(payload) < 20:
                continue
            vin = bytes(payload[3:20]).decode("ascii", "ignore")
            if vin_valid(vin):
                return vin
        return ""
    finally:
        link.close()
