#!/usr/bin/env python3
"""Small hosted API example. The token stays in this process, never in logs."""

import ctypes
from ctypes import wintypes
import json
import os
import sys
import threading
import urllib.error
import urllib.request


class GhostPlugin:
    def __init__(self, handshake):
        self.api_base = handshake["apiBase"].rstrip("/")
        self.token = handshake["token"]
        self.stop_name = handshake["stopEvent"]
        self.stopped = threading.Event()
        # Local API traffic must not be sent to an HTTP_PROXY environment proxy.
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call_api(self, path, payload=None):
        headers = {"X-Ghost-Plugin-Token": self.token}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self.api_base + path, data=data, headers=headers)
        try:
            with self.http.open(request, timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                self.stopped.set()
            elif error.code == 429:
                self.stopped.wait(2)
        except (OSError, ValueError):
            pass
        return None

    def wait_for_stop(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.OpenEventW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenEventW(0x00100000, False, self.stop_name)
        if not handle:
            # Leave shutdown to the host's bounded Job Object cleanup.
            self.stopped.wait()
            return
        try:
            while not self.stopped.is_set():
                if kernel.WaitForSingleObject(handle, 250) == 0:
                    self.stopped.set()
        finally:
            kernel.CloseHandle(handle)

    def work(self):
        self.call_api("/api/plugin/v1/ui/toast", {
            "title": "Flow Guard", "message": "Plugin handshake and API connection succeeded."
        })
        while not self.stopped.is_set():
            result = self.call_api("/api/plugin/v1/stats/overview")
            if isinstance(result, dict) and isinstance(result.get("groups"), list):
                self.call_api("/api/plugin/v1/log/ingest", {
                    "level": "info", "message": "Visible plugin-owned target groups: %d" % len(result["groups"])
                })
            self.stopped.wait(10)


def main():
    if "GHOST_PLUGIN_ID" not in os.environ:
        print("Standalone example: install the .gpkg in Ghost to exercise its APIs.")
        return 0
    try:
        handshake = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
        valid = (isinstance(handshake, dict) and type(handshake.get("v")) is int
                 and handshake["v"] == 1
                 and all(isinstance(handshake.get(key), str) and handshake[key]
                         for key in ("apiBase", "token", "stopEvent")))
    except (ValueError, UnicodeError):
        valid = False
    receipt = {"v": 1, "ok": valid}
    if not valid:
        receipt["error"] = "invalid handshake"
    sys.stdout.buffer.write((json.dumps(receipt) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()
    if not valid:
        return 1
    plugin = GhostPlugin(handshake)
    threading.Thread(target=plugin.wait_for_stop, daemon=True).start()
    threading.Thread(target=plugin.work, daemon=True).start()
    plugin.stopped.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
