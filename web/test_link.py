#!/usr/bin/env python3
"""A pseudo-terminal plays a CANable and a car that answers a VIN request."""
import os
import pty
import select
import sys
import threading
import time

import slcan

VIN = b"WP1ZZZ95ZRLB00000"


def _frame(can_id, data):
    data = list(data) + [0xAA] * (8 - len(data))
    return ("t%03X%X%s\r" % (can_id, 8, "".join("%02X" % b for b in data[:8]))).encode()


def serve(master, stop):
    payload = bytes([0x62, 0xF1, 0x90]) + VIN
    buf = b""
    while not stop.is_set():
        try:
            ready, _, _ = select.select([master], [], [], 0.05)
            if not ready:
                continue
            buf += os.read(master, 512)
        except OSError:
            return
        while b"\r" in buf:
            line, buf = buf.split(b"\r", 1)
            text = line.decode("ascii", "ignore")
            if text in ("", "C", "S6", "O"):
                os.write(master, b"\r")
                continue
            if text.startswith("t7E0") and "22F190" in text.upper():
                os.write(master, _frame(0x7E8, [0x10, len(payload)] + list(payload[:6])))
                os.write(master, _frame(0x7E8, [0x21] + list(payload[6:13])))
                os.write(master, _frame(0x7E8, [0x22] + list(payload[13:])))


def main():
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    stop = threading.Event()
    threading.Thread(target=serve, args=(master, stop), daemon=True).start()
    time.sleep(0.05)
    vin = slcan.read_vin(name, each_timeout=0.5)
    stop.set()
    os.close(master)
    os.close(slave)
    assert vin == VIN.decode(), vin
    assert slcan.vin_model_type(vin) == "95B", slcan.vin_model_type(vin)
    assert slcan.vin_model_year(vin) == 2024, slcan.vin_model_year(vin)
    print("VIN %s type %s year %d" % (vin, slcan.vin_model_type(vin), slcan.vin_model_year(vin)))


def hold():
    master, slave = pty.openpty()
    print(os.ttyname(slave), flush=True)
    serve(master, threading.Event())


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hold":
        hold()
    else:
        main()
