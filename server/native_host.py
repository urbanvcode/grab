"""Tiny helper Brave runs when the Grab button needs the app: it starts Grab in the background and exits."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read():
    raw = sys.stdin.buffer.read(4)
    if len(raw) < 4:
        return None
    return json.loads(sys.stdin.buffer.read(struct.unpack("<I", raw)[0]) or b"{}")


def write(msg):
    data = json.dumps(msg).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


def main():
    msg = read() or {}
    if msg.get("cmd") == "start":
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pyw if pyw.exists() else sys.executable)
        flags = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
        subprocess.Popen([exe, str(HERE / "grab.py"), "--quiet"], cwd=str(HERE.parent), creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True)
        write({"ok": True})
    else:
        write({"ok": False, "error": "unknown command"})


if __name__ == "__main__":
    main()
