"""Public SDK regressions: permissions, packages, signatures and Windows lifecycle."""

import contextlib
import ctypes
from ctypes import wintypes
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpkg

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "examples" / "plugin-template"
FLOW = ROOT / "examples" / "flow-guard"


class Packaging(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin = self.root / "plugin"
        shutil.copytree(TEMPLATE, self.plugin)
        self.manifest = json.loads((self.plugin / "manifest.json").read_text(encoding="utf-8"))

    def pack(self, permissions, version):
        self.manifest["permissions"] = permissions
        (self.plugin / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = gpkg.main(["pack", "--src", str(self.plugin), "--out", str(self.root / "dist"), "--min-app-version", version])
        return result, output.getvalue()

    def test_standard_permissions_and_minimum_versions(self):
        groups = ["ghost.target.v1", "ghost.upstream.v1", "ghost.egress.v1", "ghost.stats.v1",
                  "ghost.events.v1", "ghost.ui.v1", "ghost.log.v1", "ghost.api.v1", "ghost.egress"]
        for permission in groups:
            with self.subTest(permission=permission):
                result, output = self.pack([permission], "1.2.1")
                self.assertEqual(result, 1, output)
                self.assertIn("min_app_version_too_low", output)
                self.assertEqual(self.pack([permission], "1.2.2")[0], 0)

    def test_13_permissions_reject_old_clients(self):
        for permission in ["ghost.target.borrow.v1", "ghost.secret_env.v1"]:
            with self.subTest(permission=permission):
                result, output = self.pack([permission], "1.2.2")
                self.assertEqual(result, 1)
                self.assertIn("min_app_version_too_low", output)
                self.assertEqual(self.pack([permission], "1.3.0")[0], 0)

    def test_legacy_permissions_still_work(self):
        result, output = self.pack(["events.read.control", "events.read.data", "stats.read", "config.read", "log.write", "plugin.assets"], "1.2.0")
        self.assertEqual(result, 0, output)

    def test_unknown_permission_is_not_silently_accepted(self):
        result, output = self.pack(["ghost.typo.v1"], "1.3.0")
        self.assertEqual(result, 1)
        self.assertIn("unknown_permission", output)

    def test_python_cannot_adopt_a_native_socket(self):
        result, output = self.pack(["upstream.connect"], "1.3.0")
        self.assertEqual(result, 1)
        self.assertIn("entry_kind_unsupported", output)

    def test_private_pem_is_rejected(self):
        (self.plugin / "leak.pem").write_text("-----BEGIN PRIVATE KEY-----\nnot-a-real-key\n", encoding="ascii")
        result, output = self.pack([], "1.3.0")
        self.assertEqual(result, 1)
        self.assertIn("secret_in_package", output)

    def test_output_inside_source_is_rejected(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = gpkg.main(["pack", "--src", str(self.plugin), "--out", str(self.plugin / "dist")])
        self.assertNotEqual(result, 0)
        self.assertIn("out_inside_src", output.getvalue())

    def test_scaffold_then_pack_without_private_repository(self):
        target = self.root / "new-plugin"
        command = [sys.executable, "-B", str(ROOT / "tools/create_plugin.py"), str(target), "--id", "io.github.test.hello", "--name", "Hello"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((target / "manifest.json").read_text(encoding="utf-8"))["id"], "io.github.test.hello")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(gpkg.main(["pack", "--src", str(target), "--out", str(self.root / "new-dist"), "--min-app-version", "1.3.0"]), 0)
        self.assertTrue((self.root / "new-dist" / "io.github.test.hello-0.1.0.gpkg").is_file())
        # A second invocation must preserve the first project's files.
        (target / "main.py").write_text("# user changes\n", encoding="ascii")
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual((target / "main.py").read_text(), "# user changes\n")

    def test_scaffold_validates_before_creating_files(self):
        target = self.root / "invalid"
        result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/create_plugin.py"), str(target), "--id", "INVALID"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_examples_pack_sign_verify_and_detect_tampering(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("cryptography is needed for signing tests")
        for source in [TEMPLATE, FLOW]:
            with self.subTest(source=source.name):
                dist = self.root / (source.name + "-dist")
                keys = self.root / (source.name + "-keys")
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(gpkg.main(["keygen", "--out", str(keys)]), 0)
                    self.assertEqual(gpkg.main(["pack", "--src", str(source), "--out", str(dist), "--min-app-version", "1.3.0"]), 0)
                    self.assertEqual(gpkg.main(["sign", "--key", str(keys / "dev-private.pem"), "--dist", str(dist)]), 0)
                    self.assertEqual(gpkg.main(["verify", "--dist", str(dist), "--pubkey", str(keys / "dev-public.b64")]), 0)
                    archive = next(dist.glob("*.gpkg"))
                    with zipfile.ZipFile(archive) as package:
                        self.assertIn("manifest.json", package.namelist())
                        self.assertFalse(any(name.endswith((".pem", ".key")) for name in package.namelist()))
                    description = dist / "ghost-plugin.json"
                    description.write_bytes(description.read_bytes() + b" ")
                    self.assertEqual(gpkg.main(["verify", "--dist", str(dist), "--pubkey", str(keys / "dev-public.b64")]), 1)


class Protocol(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows hosted API integration")
    def test_api_example_calls_routes_and_stops_without_logging_token(self):
        import http.server
        import queue
        import threading
        calls = queue.Queue()
        token = "sdk-test-secret-not-for-output"

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if length else None
                calls.put((self.command, self.path, self.headers.get("X-Ghost-Plugin-Token"), body))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                response = {"groups": [{"id": "owned-target"}]} if self.command == "GET" else {"status": "ok"}
                self.wfile.write(json.dumps(response).encode())

            do_GET = reply
            do_POST = reply

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.SetEvent.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        name = "Local\\GhostFlowTest-" + uuid.uuid4().hex
        handle = kernel.CreateEventW(None, True, False, name)
        self.assertTrue(handle)
        process = subprocess.Popen([sys.executable, "-B", str(FLOW / "main.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, GHOST_PLUGIN_ID="io.github.example.flow-guard"))
        try:
            handshake = {"v": 1, "apiBase": "http://127.0.0.1:%d" % server.server_port, "token": token, "stopEvent": name}
            process.stdin.write((json.dumps(handshake) + "\n").encode())
            process.stdin.flush()
            received = [calls.get(timeout=4) for _ in range(3)]
            self.assertEqual([(x[0], x[1]) for x in received], [
                ("POST", "/api/plugin/v1/ui/toast"),
                ("GET", "/api/plugin/v1/stats/overview"),
                ("POST", "/api/plugin/v1/log/ingest"),
            ])
            self.assertTrue(all(x[2] == token for x in received))
            self.assertIn("1", received[-1][3]["message"])
            kernel.SetEvent(handle)
            stdout, stderr = process.communicate(timeout=3)
            self.assertEqual(process.returncode, 0, stderr)
            self.assertEqual(json.loads(stdout), {"v": 1, "ok": True})
            self.assertNotIn(token.encode(), stdout + stderr)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
            kernel.CloseHandle(handle)
            server.shutdown()
            server.server_close()

    def test_bad_handshake_replies_without_echoing_credentials(self):
        for source in [TEMPLATE, FLOW]:
            with self.subTest(source=source.name):
                environment = dict(os.environ, GHOST_PLUGIN_ID="io.github.test.hello")
                result = subprocess.run([sys.executable, "-B", str(source / "main.py")], input=json.dumps({"v": True, "token": "DO-NOT-ECHO"}) + "\n", text=True, capture_output=True, env=environment, timeout=5)
                self.assertEqual(result.returncode, 1)
                self.assertIs(json.loads(result.stdout)["ok"], False)
                self.assertNotIn("DO-NOT-ECHO", result.stdout + result.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows named-event lifecycle")
    def test_template_flushes_handshake_and_exits_on_named_stop(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.SetEvent.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        event_name = "Local\\GhostSdkTest-" + uuid.uuid4().hex
        handle = kernel.CreateEventW(None, True, False, event_name)
        self.assertTrue(handle)
        self.addCleanup(kernel.CloseHandle, handle)
        environment = dict(os.environ, GHOST_PLUGIN_ID="io.github.test.hello")
        process = subprocess.Popen([sys.executable, "-B", str(TEMPLATE / "main.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        try:
            process.stdin.write((json.dumps({"v": 1, "stopEvent": event_name, "token": "DO-NOT-ECHO"}) + "\n").encode())
            process.stdin.flush()
            import queue
            import threading
            result = queue.Queue()
            threading.Thread(target=lambda: result.put(process.stdout.readline()), daemon=True).start()
            receipt = result.get(timeout=3)
            self.assertEqual(json.loads(receipt), {"v": 1, "ok": True})
            self.assertIsNone(process.poll())
            kernel.SetEvent(handle)
            stdout, stderr = process.communicate(timeout=3)
            self.assertEqual(process.returncode, 0)
            self.assertNotIn(b"DO-NOT-ECHO", receipt + stdout + stderr)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


if __name__ == "__main__":
    unittest.main(verbosity=2)
