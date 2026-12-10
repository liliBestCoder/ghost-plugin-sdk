#!/usr/bin/env python3
"""My plugin -- start here. The smallest correct Ghost Proxifier plugin:

  * hosted or standalone: GHOST_PLUGIN_ID in the environment decides, never
    "can stdin be read" (docs/plugin-sdk/spec-host-protocol.md §3.0);
  * hosted: read ONE handshake line from stdin, write ONE line to stdout and
    flush it, then wait on the stop event the host NAMED in the handshake;
  * standalone: no stdin, no token, no Ghost -- run until Ctrl+C.

It has no UI and asks for no permissions (manifest.json). For a UI, the
event stream and log.write, see the events viewer example next to this
template in the SDK (examples/plugin-events-viewer/).

The handshake's `token` is a credential: never print it, log it or write it
to a file.
"""

import json
import os
import sys
import time

SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF


def write_line(obj):
    # flush: on a pipe stdout is block buffered, and an unflushed receipt is
    # a handshake timeout -- the plugin "fails to start".
    sys.stdout.buffer.write((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def wait_for_stop(name):
    """Blocks until the host sets the event it named in the handshake -- and
    blocks FOREVER if that event cannot be opened. Never returns early: the
    host reads a plugin that exits by itself as a crash and restarts it (1, 4,
    9 s, then gives up), so returning here would turn a missing event into a
    restart loop. Blocking instead leaves the plugin running; the host then
    stops it the hard way (after its graceful-stop timeout it ends the job)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenEventW.restype = wintypes.HANDLE
    k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = k32.OpenEventW(SYNCHRONIZE, False, name)
    if not handle:
        while True:                         # see the docstring: never return, never exit
            time.sleep(3600)
    k32.WaitForSingleObject(handle, INFINITE)


def run_hosted():
    try:
        hs = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
    except ValueError:
        hs = None
    # `type(...) is int`: true == 1 and 1.0 == 1 in Python, and neither is the
    # integer 1 the protocol says.
    if not isinstance(hs, dict) or type(hs.get("v")) is not int or hs["v"] != 1:
        write_line({"v": 1, "ok": False, "error": "unsupported protocol version"})
        return 1
    if not isinstance(hs.get("stopEvent"), str) or not hs["stopEvent"]:
        write_line({"v": 1, "ok": False, "error": "the handshake has no stopEvent"})
        return 1
    write_line({"v": 1, "ok": True})
    # ... start your work here, on its own thread ...
    wait_for_stop(hs["stopEvent"])
    return 0


def run_standalone():
    print("my plugin is running on its own; Ctrl+C to stop", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(run_hosted() if "GHOST_PLUGIN_ID" in os.environ else run_standalone())
