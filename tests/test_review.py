"""Regressões da revisão geral (2.2.1). Nada aqui chama shutdown.exe: os runners são falsos."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402

logging.getLogger("shutlite").addHandler(logging.NullHandler())
PIN = "482913"


class Runner:
    """shutdown.exe falso: responde na ordem de `results` e depois sempre True."""

    def __init__(self, *results: bool) -> None:
        self.calls: list[tuple[str, int]] = []
        self.results = list(results)

    def __call__(self, action: str, seconds: int) -> bool:
        self.calls.append((action, seconds))
        return self.results.pop(0) if self.results else True


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PORT", None)
        os.environ.pop("PIN", None)

    def serve(self, runner, **kw) -> server.DualStackServer:
        cfg = server.Config(port=0, pin=PIN, data_dir=self.dir, bind="127.0.0.1", **kw)
        srv = server.build_server(cfg, runner)
        th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        th.start()

        def close() -> None:
            srv.state.stop(deliver=False)
            srv.shutdown()
            srv.server_close()
            th.join(5)
        self.addCleanup(close)
        return srv

    def post(self, srv, path: str, raw: bytes) -> tuple[int, dict]:
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        try:
            c.request("POST", path, raw, {"Content-Type": "application/json"})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def load(self, *argv: str) -> server.Config:
        return server.Config.load(server.parse_args(["--data-dir", str(self.dir), *argv]))


class DryRunIsolationTests(_Base):
    def test_simulated_schedule_is_never_resumed_by_the_real_server(self):
        self.serve(Runner(), dry_run=True).state.schedule(600, "shutdown")
        self.assertFalse(self.serve(Runner()).state.snapshot()["scheduled"])

    def test_simulation_does_not_consume_a_real_schedule(self):
        self.serve(Runner()).state.schedule(600, "shutdown")
        sim = self.serve(Runner(), dry_run=True)
        self.assertFalse(sim.state.snapshot()["scheduled"])
        sim.state.cancel()
        self.assertTrue((self.dir / "state.json").exists())


class ExactTimeTests(unittest.TestCase):
    def test_never_early_even_with_fractional_now(self):
        for frac in (0.0, 0.001, 0.6, 0.999):
            now = time.mktime((2026, 7, 10, 22, 0, 0, 0, 0, -1)) + frac
            at = time.localtime(now + server.seconds_until(23, 30, now))
            with self.subTest(frac=frac):
                self.assertEqual((at.tm_hour, at.tm_min, at.tm_sec), (23, 30, 0))


class StopTests(_Base):
    def test_failed_delivery_on_quit_is_not_retried_behind_the_users_back(self):
        run = Runner(False)  # a 1ª entrega falha; uma 2ª daria certo
        srv = self.serve(run)
        self.post(srv, "/api/shutdown", json.dumps({"pin": PIN, "seconds": 600}).encode())
        code, body = self.post(srv, "/api/quit", json.dumps({"pin": PIN}).encode())
        self.assertEqual((code, body["handoff"]["ok"]), (200, False))
        info = srv.state.stop()  # é o que o server_close faz logo depois
        self.assertEqual(info, body["handoff"])
        self.assertEqual(len(run.calls), 1)

    def test_a_new_schedule_after_a_failed_delivery_is_still_delivered(self):
        run = Runner(False)
        st = server.ShutdownState(run, None)
        st.schedule(600, "shutdown")
        self.assertFalse(st.hand_off_pending()["ok"])
        st.schedule(900, "shutdown")
        self.assertTrue(st.hand_off_pending()["ok"])

    @unittest.skipUnless(os.name == "nt", "eventos de console só existem no Windows")
    def test_closing_the_window_delivers_and_ctrl_c_does_not(self):
        import ctypes
        run = Runner()
        srv = self.serve(run)
        srv.state.schedule(600, "restart")
        with mock.patch.object(ctypes.windll.kernel32, "SetConsoleCtrlHandler", create=True) as reg:
            server.deliver_on_window_close(srv)
        handler = reg.call_args[0][0]
        self.assertEqual(handler(0), 0)  # CTRL_C_EVENT: segue o caminho normal
        self.assertEqual(run.calls, [])
        handler(server.CTRL_CLOSE_EVENT)
        self.assertEqual(run.calls, [("restart", 600)])


class ConfigFileTests(_Base):
    def test_broken_config_is_reported_and_never_overwritten(self):
        f = self.dir / "config.json"
        for raw in ('{"port": 4444, "pin": "minhasenha",}', '{"pin": "123456"', "pin=123456", "[1, 2]"):
            with self.subTest(raw=raw):
                f.write_text(raw, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "não é um JSON válido"):
                    self.load()
                self.assertEqual(f.read_text(encoding="utf-8"), raw)

    def test_missing_or_empty_config_still_generates_a_pin(self):
        f = self.dir / "config.json"
        for raw in (None, "", "{}", "{ \n }"):
            with self.subTest(raw=raw):
                f.unlink(missing_ok=True)
                if raw is not None:
                    f.write_text(raw, encoding="utf-8")
                self.assertRegex(self.load().pin, r"^\d{6}$")

    def test_numeric_pin_says_to_use_quotes(self):
        (self.dir / "config.json").write_text('{"pin": 123456}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "entre aspas"):
            self.load()

    def test_port_zero_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "porta inválida: 0"):
            self.load("--port", "0", "--pin", PIN)

    def test_unwritable_data_dir_is_a_clear_error(self):
        with mock.patch.object(server, "_write_json", side_effect=PermissionError(13, "negado")):
            with self.assertRaisesRegex(ValueError, "--data-dir"):
                self.load()


class MalformedRequestTests(_Base):
    def test_malformed_bodies_get_an_answer(self):
        srv = self.serve(Runner())
        for raw in (b"[" * 60000, b'{"pin": "\\ud800"}', b"\xff\xfe"):
            with self.subTest(raw=raw[:20]):
                self.assertEqual(self.post(srv, "/api/cancel", raw)[0], 401)


class UrlTests(unittest.TestCase):
    def urls(self, bind: str) -> list[str]:
        with mock.patch.object(server, "get_ipv4", return_value=["192.168.0.5"]), \
                mock.patch.object(server, "get_ipv6", return_value=["fd00::5"]):
            return server.list_urls(server.Config(port=1, pin=PIN, data_dir=Path("."), bind=bind), 3333)

    def test_only_addresses_that_answer(self):
        every = ["http://localhost:3333", "http://192.168.0.5:3333", "http://[fd00::5]:3333"]
        self.assertEqual(self.urls(""), every)
        self.assertEqual(self.urls("::"), every)
        self.assertEqual(self.urls("0.0.0.0"), every[:2])
        self.assertEqual(self.urls("127.0.0.1"), ["http://localhost:3333"])
        self.assertEqual(self.urls("::1"), ["http://[::1]:3333"])
        self.assertEqual(self.urls("192.168.0.5"), ["http://192.168.0.5:3333"])
        self.assertEqual(self.urls("fd00::5"), ["http://[fd00::5]:3333"])


class SecondLaunchTests(_Base):
    def launch(self, who: str, *argv: str):
        out = io.StringIO()
        with mock.patch.object(server, "build_server", side_effect=OSError("em uso")), \
                mock.patch.object(server, "_probe", return_value=who), \
                mock.patch.object(server, "setup_logging"), \
                mock.patch.object(server.webbrowser, "open") as browser, contextlib.redirect_stdout(out):
            code = server.main(["--data-dir", str(self.dir), "--pin", PIN, *argv])
        return code, browser

    def test_already_running_opens_the_panel(self):
        code, browser = self.launch("shutlite", "--open")
        self.assertEqual(code, 0)
        browser.assert_called_once_with("http://localhost:3333")

    def test_other_program_or_no_browser_is_still_an_error(self):
        for who, argv in (("other", ["--open"]), ("shutlite", [])):
            with self.subTest(who=who, argv=argv):
                code, browser = self.launch(who, *argv)
                self.assertEqual(code, 1)
                browser.assert_not_called()


@unittest.skipUnless(os.name == "nt", "início automático só existe no Windows")
class AutostartFileTests(_Base):
    def autostart(self) -> int:
        with mock.patch.dict(os.environ, {"APPDATA": str(self.dir)}), contextlib.redirect_stdout(io.StringIO()):
            return server.set_autostart(True)

    def test_line_endings_are_plain_crlf(self):
        self.assertEqual(self.autostart(), 0)
        raw = next(self.dir.rglob("shutlite.cmd")).read_bytes()
        self.assertNotIn(b"\r\r\n", raw)
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_failure_is_reported(self):
        with mock.patch.object(server.Path, "write_bytes", side_effect=PermissionError(13, "negado")):
            self.assertEqual(self.autostart(), 1)


class PageTests(unittest.TestCase):
    """Garantias estáticas do painel (o comportamento é conferido no navegador)."""

    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    def test_every_request_has_a_timeout(self):
        self.assertEqual(len(re.findall(r"\bfetch\(", self.page)), 1, "use request(), que tem limite de tempo")

    def test_pairing_link_decode_is_guarded(self):
        self.assertRegex(self.page, r"try \{ v = decodeURIComponent")

    def test_ids_used_by_the_script_exist(self):
        ids = set(re.findall(r'\bid="([^"]+)"', self.page))
        used = set(re.findall(r'\$\("([^"]+)"\)', self.page))
        self.assertEqual(used - ids, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)
