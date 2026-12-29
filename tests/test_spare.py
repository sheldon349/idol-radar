import contextlib
import datetime as dt
import io
import json
import socket
import ssl
import time
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from radar import __main__ as app
from radar import hand, spare
from radar.engine import Engine
from radar.server import make_server
from radar.store import Store, now
from tests.test_engine import DAY, engine, post
from tests.test_hand import show, src

ROOT = Path(__file__).parent.parent


class Folder(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name) / "地偶雷达 备用"
        self.dir.mkdir()
        self.data = self.dir / "data"

    def said(self, fn, *a):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = fn(*a)
        return code, out.getvalue()


class Once(Folder):
    """重复双击只开一份。"""

    def run_app(self, *more):
        with mock.patch("sys.argv", ["radar", "--data", str(self.data), "--no-poll", *more]):
            return self.said(app.main)

    def test_the_second_one_only_opens_the_page(self):
        self.data.mkdir()
        e = engine(access_key="k-e-y", port=0)
        srv = make_server(e, lambda: None)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        (self.data / "config.json").write_text(json.dumps({"port": srv.server_port, "access_key": "k-e-y"}), "utf-8")
        with contextlib.closing(spare.hold(self.data)), mock.patch.object(app.webbrowser, "open") as page:
            code, out = self.run_app("--host", "0.0.0.0", "--open")
        self.assertEqual((code, page.call_args.args), (3, (f"http://127.0.0.1:{srv.server_port}/?key=k-e-y",)))
        self.assertIn("已经在运行", out)
        self.assertFalse((self.data / "radar.db").exists())  # 没有去碰存档

    def test_one_that_is_not_ready_says_so(self):
        self.data.mkdir()
        with contextlib.closing(spare.hold(self.data)), mock.patch.object(app, "answers", return_value=False), mock.patch.object(app.webbrowser, "open") as page:
            code, out = self.run_app("--open")
        self.assertEqual((code, page.called), (1, False))
        self.assertIn("过一分钟再双击", out)

    def test_the_hold_ends_with_the_program(self):
        self.data.mkdir()
        a = spare.hold(self.data)
        self.assertIsNone(spare.hold(self.data))
        a.close()
        b = spare.hold(self.data)
        self.assertIsNotNone(b)
        b.close()

    def test_a_port_taken_by_something_else(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            code, out = self.run_app("--host", "127.0.0.1", "--port", str(s.getsockname()[1]))
        self.assertEqual(code, 1)
        self.assertIn("这个端口被占着", out)

    def test_two_servers_never_share_a_port(self):
        a = make_server(engine(port=0), lambda: None)
        self.addCleanup(a.server_close)
        with self.assertRaises(OSError):
            make_server(engine(port=a.server_port), lambda: None)

    def test_broken_files_are_named(self):
        self.data.mkdir()
        (self.data / "config.json").write_text('{\n"port": 8787\n"access_key": ""}', "utf-8")
        code, out = self.run_app()
        self.assertEqual(code, 1)
        self.assertRegex(out, "config.json 写坏了，在第 3 行附近")
        (self.data / "config.json").unlink()
        (self.data / "radar.db").write_text("x" * 4096)
        code, out = self.run_app()
        self.assertEqual(code, 1)
        self.assertIn("双击「更新存档」换一份新的", out)


class Fresh(Folder):
    """更新存档。"""

    def setUp(self):
        super().setUp()
        self.data.mkdir()
        self.cloud = self.dir / "cloud.db"
        self.at = now().isoformat()

    def make(self, path, *rows, seen=None):
        s = Store(str(path))
        ids = [s.upsert(show(title, **kw), src(url=f"https://weibo.com/1111111111/{title}"))[2]["id"] for title, kw in rows]
        s.is_new("wb:1:1")
        with s.db:
            s.db.execute("UPDATE seen SET at=?", (seen or self.at,))
        return s, ids

    def update(self, *raw):
        """raw：两个地址各回什么；不给就是云端那份。"""
        got = iter(raw or [self.cloud.read_bytes()])

        def opened(req, timeout=0, context=None):
            x = next(got)
            if isinstance(x, Exception):
                raise x
            return contextlib.closing(io.BytesIO(x))
        with mock.patch.object(spare.urllib.request, "urlopen", side_effect=opened):
            return self.said(spare.update, self.data)

    def shows(self):
        return {e["title"]: e for e in spare.look(self.data / "radar.db")[0]}

    def test_stars_and_own_entries_are_kept(self):
        s, _ = self.make(self.cloud, ("甲之夜拼盘", {"start": "19:00"}), ("乙的生诞祭", {}), ("丙巡演广州站", {}))
        s.db.close()
        s, ids = self.make(self.data / "radar.db", ("甲之夜拼盘", {}), ("乙的生诞祭", {}), ("云端已经删掉的", {}), ("云端删掉但收藏了", {}))
        s.patch(ids[0], starred=True)
        s.patch(ids[3], starred=True)
        e = Engine(engine().cfg, s)
        self.assertTrue(e.ingest_post(post(author="手动添加", url="manual:1"), "手动", silent=True))
        with s.db:
            s.db.execute("UPDATE events SET first_seen=?", ((now() - dt.timedelta(days=9)).isoformat(),))
        s.db.close()
        code, out = self.update()
        got = self.shows()
        self.assertEqual(code, 0)
        self.assertIn("本机的 3 场", out)
        self.assertEqual({t: bool(e["starred"]) for t, e in got.items() if e["sources"][0]["kind"] != "手动"}, {"甲之夜拼盘": True, "乙的生诞祭": False, "丙巡演广州站": False, "云端删掉但收藏了": True})
        self.assertEqual((got["甲之夜拼盘"]["start"], len(got)), ("19:00", 5))
        self.assertEqual(len([e for e in got.values() if e["sources"][0]["kind"] == "手动"]), 1)
        self.assertEqual({e["title"] for e in spare.look(self.data / "上一份.db")[0]} & {"云端已经删掉的"}, {"云端已经删掉的"})
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["radar.db", "radar.lock", "上一份.db"])

    def test_an_own_entry_joins_the_same_show(self):
        s, _ = self.make(self.cloud, ("甲之夜拼盘", {}))
        s.db.close()
        s, ids = self.make(self.data / "radar.db", ("甲之夜拼盘", {}))
        s.patch(ids[0], sources=[{"kind": "手动", "author": "手动添加", "url": "manual:1", "at": self.at, "delay": 0}])
        s.db.close()
        self.assertEqual(self.update()[0], 0)
        self.assertEqual([s["kind"] for s in self.shows()["甲之夜拼盘"]["sources"]], ["主催", "手动"])

    def test_what_was_seen_after_the_cloud_stopped_stays(self):
        s, _ = self.make(self.cloud, ("甲之夜拼盘", {}), seen=(now() - dt.timedelta(days=5)).isoformat())
        s.db.close()
        s, ids = self.make(self.data / "radar.db", ("乙的生诞祭", {}), ("云端早就删掉的", {}))
        with s.db:
            s.db.execute("UPDATE events SET first_seen=? WHERE id=?", ((now() - dt.timedelta(days=9)).isoformat(), ids[1]))
        s.db.close()
        self.assertEqual(self.update()[0], 0)
        self.assertEqual({*self.shows()}, {"甲之夜拼盘", "乙的生诞祭"})

    def test_a_failed_download_changes_nothing(self):
        s, _ = self.make(self.data / "radar.db", ("甲之夜拼盘", {}))
        s.db.close()
        was = (self.data / "radar.db").read_bytes()
        empty = self.dir / "empty.db"
        Store(str(empty)).db.close()
        for raw in ([urllib.error.URLError("timed out")] * 2, [b"<html>", b"SQLite format 3\0" + b"x" * 5000], [empty.read_bytes()] * 2):
            code, out = self.update(*raw)
            self.assertEqual(code, 1)
            self.assertIn("本机的存档没有动", out)
            self.assertEqual((self.data / "radar.db").read_bytes(), was)
            self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["radar.db", "radar.lock"])

    def test_the_second_address_is_tried(self):
        s, _ = self.make(self.cloud, ("甲之夜拼盘", {}))
        s.db.close()
        code, out = self.update(OSError("被拦了"), self.cloud.read_bytes())
        self.assertEqual((code, [*self.shows()]), (0, ["甲之夜拼盘"]))
        self.assertNotIn("改名", out)  # 本来没有存档的，就没有旧的

    def test_an_unreadable_old_one_is_replaced(self):
        s, _ = self.make(self.cloud, ("甲之夜拼盘", {}))
        s.db.close()
        (self.data / "radar.db").write_bytes(b"x" * 5000)
        (self.data / "radar.db-journal").write_bytes(b"y" * 600)
        code, out = self.update()
        self.assertEqual((code, [*self.shows()]), (0, ["甲之夜拼盘"]))
        self.assertIn("没能带过来", out)
        self.assertFalse((self.data / "radar.db-journal").exists())

    def test_certificates_are_still_checked(self):
        c = spare.trust()
        self.assertEqual((c.verify_mode, c.check_hostname), (ssl.CERT_REQUIRED, True))
        if spare.os.name == "nt":
            self.assertTrue(c.get_ca_certs())
            self.assertTrue(all(ssl.cert_time_to_seconds(x["notAfter"]) > time.time() for x in c.get_ca_certs()))

    def test_not_while_the_radar_is_on(self):
        with contextlib.closing(spare.hold(self.data)), mock.patch.object(spare, "fetch") as fetch:
            code, out = self.said(spare.update, self.data)
        self.assertEqual((code, fetch.called), (1, False))
        self.assertIn("先关掉它的黑色窗口", out)


class Clicks(unittest.TestCase):
    def test_the_two_files_open_on_any_windows(self):
        for name in ("启动雷达.bat", "更新存档.bat"):
            raw = (ROOT / name).read_bytes()
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), name)
            self.assertTrue(raw.isascii(), name)  # 批处理里写中文，cmd 会从半截字读起，后面几行就乱了；中文放在 nopy.txt
            self.assertIn(b'cd /d "%~dp0"', raw)
            self.assertIn(b"type radar\\nopy.txt", raw)
        self.assertIn("还没有 Python", (ROOT / "radar" / "nopy.txt").read_text("utf-8"))


class Notes(unittest.TestCase):
    """本机版：更正.txt 改了就生效。"""

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.addCleanup(hand.load)
        p = mock.patch.object(hand, "FILE", Path(t.name) / "更正.txt")
        p.start()
        self.addCleanup(p.stop)
        hand.load()

    def test_an_edit_works_without_a_restart(self):
        e = engine()
        e.store.upsert(show("甲之夜拼盘"), src())
        e.heed_hand()
        self.assertEqual((e.health["更正.txt"]["ok"], len(e.store.events())), (True, 1))
        hand.FILE.write_text(f"删 {DAY} 甲之夜拼盘\n删 {DAY} 没有这一场", "gbk")
        e.heed_hand()
        self.assertEqual((e.health["更正.txt"]["ok"], e.store.events()), (False, []))
        self.assertIn("第 2 行没有找到这一场", e.health["更正.txt"]["msg"])
        hand.FILE.unlink()
        e.heed_hand()
        self.assertEqual((e.health["更正.txt"]["ok"], len(e.store.events())), (True, 1))
        self.assertEqual(e.sent, [])

    def test_a_file_that_cannot_be_read_waits(self):
        e = engine()
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("正在用")), mock.patch.object(Path, "exists", return_value=True):
            e.heed_hand()
        self.assertIn("没有读成", e.health["更正.txt"]["msg"])
        e.heed_hand()
        self.assertTrue(e.health["更正.txt"]["ok"])

    def test_a_blocked_account_is_not_read(self):
        e = engine()
        a = next(a for a in e.cfg["weibo"]["accounts"] if a["name"] == "MOMENTIA")
        names = lambda: {n for n, _ in iter(lambda j=e.weibo_jobs(mock.Mock(logged_in=False)): next(j), (None, None))}
        self.assertIn("微博·MOMENTIA", names())
        hand.FILE.write_text("屏蔽 MOMENTIA", "utf-8")
        e.heed_hand()
        self.assertNotIn("微博·MOMENTIA", names())
        self.assertIn(a, e.cfg["weibo"]["accounts"])  # 名单里还留着，去掉那一行就接着看


if __name__ == "__main__":
    unittest.main()
