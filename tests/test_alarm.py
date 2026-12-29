"""故障提醒：该响的响一次，没发成的下次再发，好好的时候不响。"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from radar import alarm

KEY, ROOT = "barkSecretKey123", Path(__file__).parent.parent
ENV = {"BARK": f"https://bark.example/{KEY}/", "GITHUB_REPOSITORY": "a/b", "GH_TOKEN": "t", "GITHUB_RUN_ID": "9", "GITHUB_EVENT_NAME": "schedule", "GITHUB_ACTOR": "me"}
HOUR, DAY = 3600, 86400


class Alarm(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.path, self.sent, self.down, self.clock = Path(box.name) / "alarm.json", [], None, 1.8e9
        self.touched = self.clock  # main 分支上一次改动
        for p in (mock.patch("urllib.request.urlopen", self.open), mock.patch.object(alarm.time, "time", lambda: self.clock), mock.patch("builtins.print"),
                  mock.patch.object(alarm, "changed", lambda: self.touched)):
            p.start()
            self.addCleanup(p.stop)

    def open(self, req, timeout=0):
        self.assertEqual(req.full_url, "https://bark.example/push")
        self.sent.append(json.loads(req.data))
        if self.down:
            raise self.down
        return io.BytesIO(b"{}")

    def scan(self, *how, wait=300, **env):
        """每次扫描以后运行一次。返回这几次一共响了哪些。"""
        n = len(self.sent)
        for x in how:
            alarm.check({**ENV, "SCAN": x, "TIMER": "1", **env}, self.path)
            self.clock += wait
        return [m["title"] for m in self.sent[n:]]

    def book(self):
        return json.loads(self.path.read_text("utf-8"))

    # ---- 扫描出错
    def test_three_failures_in_a_row_ring_once(self):
        bad, good = "failure", "success"
        self.assertEqual(self.scan(good, bad, bad, good, bad, bad), [])  # 没到三次
        self.assertEqual(self.scan(bad, WHY="网络不通，多半过一会儿自己恢复"), ["扫描连续出错"])
        self.assertEqual((self.sent[0]["body"], self.sent[0]["url"]), ("连续 3 次没有成功，网页暂时停在旧内容。\n原因：网络不通，多半过一会儿自己恢复", "https://github.com/a/b/actions/workflows/scan.yml"))
        self.assertEqual(self.scan(*[bad] * 50), [])
        self.assertEqual(self.scan(good, bad, bad), [])  # 成功一次就重新数
        self.assertEqual(self.scan(bad), ["扫描连续出错"])

    def test_the_last_good_scan_is_written_down(self):
        self.scan("success")
        at = self.book()["ok"]
        self.scan("failure", "failure", "skipped")
        self.assertEqual((at, self.book()["ok"], self.book()["broke"]), (1.8e9, 1.8e9, 3))
        self.scan("success")
        self.assertEqual((self.book()["ok"], self.book()["broke"]), (1.8e9 + 1200, 0))

    def test_what_was_not_sent_is_sent_next_time(self):
        for self.down in (OSError(f"bad {KEY}"), urllib.error.HTTPError("u", 400, f"no {KEY}", {}, None)):
            self.path.unlink(missing_ok=True)
            self.touched = self.clock - 50 * DAY
            three = ["扫描连续出错", "外部定时已停", "请改一次 README.md"]
            self.assertEqual(self.scan("failure", "failure", TIMER="0"), three[1:] * 2)
            self.assertEqual(self.scan("failure", TIMER="0"), three)
            self.assertEqual(self.book()["said"], {})
            self.down = None
            self.assertEqual(self.scan("failure", TIMER="0"), three)
            self.assertEqual(self.scan("failure", TIMER="0"), [])
        self.assertNotIn(KEY, str(print.call_args_list))  # 日志是公开的
        self.assertIn("HTTPError 400", str(print.call_args_list))

    def test_without_bark_nothing_is_counted_as_said(self):
        self.assertEqual(self.scan(*["failure"] * 4, BARK="", TIMER="0"), [])
        self.assertEqual(self.scan("failure", TIMER="0"), ["扫描连续出错", "外部定时已停"])

    def test_a_damaged_record_starts_over(self):
        self.path.write_text("{", "utf-8")
        self.assertEqual(self.scan("success"), [])
        self.assertEqual(self.book(), {"said": {}, "ok": 1.8e9, "broke": 0})

    def test_the_file_that_was_spoilt_is_named(self):
        """名单多一个逗号、存成别的编码、程序漏一个括号：说出是哪个文件第几行，点开就能改。"""
        with tempfile.TemporaryDirectory() as d:
            here = Path(d) / "radar"
            here.mkdir()
            fine = {"radar/mend.json": '{\n"a": 1\n}', "radar/more.txt": "一行", "radar/x.py": "a = (1)\n", "cities.txt": "广州\n"}

            def write(name="", data=b""):
                for k, v in fine.items():
                    (Path(d) / k).write_bytes(v.encode())
                if name:
                    (Path(d) / name).write_bytes(data)
                return alarm.spoilt(here)
            self.assertIsNone(write())
            for name, data, want in (("radar/mend.json", b'{\n"a": 1,,\n"b": 2\n}', "第 2 行"), ("radar/x.py", b"b = 1\na = (1\n", "第 2 行"), ("cities.txt", "广州\n".encode("gbk"), "UTF-8")):
                got = write(name, data)
                self.assertEqual((got[0], want in got[1]), (name, True), got)
            write("radar/mend.json", b'{\n"a": 1,,\n}')
            with mock.patch.object(alarm, "spoilt", side_effect=lambda f=alarm.spoilt: f(here)):
                self.scan(*["failure"] * 3, WHY="别的")
        self.assertIn("原因：radar/mend.json 第 2 行附近写错了", self.sent[0]["body"])
        self.assertEqual(self.sent[0]["url"], "https://github.com/a/b/edit/main/radar/mend.json")
        self.assertIsNone(alarm.spoilt())  # 仓库里现在的都是好的

    def test_reasons_are_plain_and_carry_no_secrets(self):
        import sqlite3
        for ex, want in ((urllib.error.URLError(KEY), "网络不通"), (TimeoutError(KEY), "网络不通"), (ConnectionResetError(KEY), "网络不通"), (sqlite3.DatabaseError(KEY), "数据库"), (KeyError(KEY), "KeyError")):
            self.assertIn(want, alarm.why(ex)); self.assertNotIn(KEY, alarm.why(ex)); self.assertNotIn("\n", alarm.why(ex))
        try:
            alarm.timer(None)
        except AttributeError as ex:
            self.assertRegex(alarm.why(ex), r"（alarm.py 第 \d+ 行，AttributeError）")
        self.scan(*["skipped"] * 3)
        self.scan("success", *["failure"] * 3)
        self.assertEqual([m["body"].split("原因：")[1] for m in self.sent], ["还没开始扫描就停了，多半是 GitHub 临时故障", "程序没能启动，请点开看红色那一步"])

    def test_it_stands_on_its_own(self):
        """名单写坏时别的程序都起不来，它不能跟着起不来。"""
        code = "import sys, radar.alarm; print([m for m in sys.modules if m.startswith('radar.')])"
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), "['radar.alarm']", r.stderr[-400:])

    # ---- 外部定时
    def runs(self, *some, env=(), n=0):
        """GitHub 上的运行记录：(怎么触发的, 谁, 几分钟前)。"""
        say = lambda m: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock - m * 60))
        rows = [{"id": 9 + i, "event": e, "actor": {"login": who, "type": "Bot" if who.endswith("[bot]") else "User"}, "created_at": say(m)} for i, (e, who, m) in enumerate(some)]
        ask = mock.Mock(side_effect=lambda req, timeout=0: io.BytesIO(json.dumps({"workflow_runs": rows}).encode()))
        with mock.patch("urllib.request.urlopen", ask):
            got = alarm.timer({**ENV, **dict(env)})
        self.assertEqual(ask.call_count, n)
        return got

    def test_whether_the_timer_is_there(self):
        me, bot, by = "sheldon349", "github-actions[bot]", "workflow_dispatch"
        self.assertIs(self.runs(("schedule", me, 0), (by, me, 5), n=1), True)
        self.assertIs(self.runs(("schedule", me, 0), (by, me, 59), n=1), True)
        self.assertIs(self.runs(("schedule", me, 0), (by, me, 61), n=1), False)
        self.assertIs(self.runs(("schedule", me, 0), (by, bot, 5), ("push", me, 6), n=1), False)  # 盯票来叫的、改代码带起来的都不算
        self.assertIs(self.runs(env={"GITHUB_EVENT_NAME": by, "GITHUB_ACTOR": me}.items()), True)  # 这一次就是它叫的，不用查
        self.assertIs(self.runs((by, bot, 0), env={"GITHUB_EVENT_NAME": by, "GITHUB_ACTOR": bot}.items(), n=1), False)

    def test_not_knowing_is_not_a_stop(self):
        """查询失败、名单不全、回来的东西看不懂：都当不知道。"""
        self.assertIsNone(self.runs(n=1))
        self.assertIsNone(self.runs(("schedule", "x", 0), env={"GITHUB_RUN_ID": "777"}.items(), n=1))
        for back in (urllib.error.HTTPError("u", 403, "", {}, None), TimeoutError(), io.BytesIO(b"<html>"), io.BytesIO(b'{"message": "x"}')):
            with mock.patch("urllib.request.urlopen", side_effect=[back]):
                self.assertIsNone(alarm.timer(ENV))
        self.assertIsNone(alarm.timer({}))
        for got, want in ((None, []), (True, ["TIMER=1"]), (False, ["TIMER=0"])):
            with mock.patch.object(alarm, "timer", return_value=got), mock.patch("sys.argv", ["x", "timer"]), mock.patch.object(alarm.sys, "stdout"), mock.patch("builtins.print") as said:
                alarm.main()
            self.assertEqual([c.args[0] for c in said.call_args_list], want)
        self.assertEqual(self.scan("success", TIMER=""), [])

    def test_a_stopped_timer_rings_once_a_day(self):
        self.assertEqual(self.scan(*["success"] * 5), [])
        self.assertEqual(self.scan(*["success"] * 287, TIMER="0"), ["外部定时已停"])  # 一天差五分钟
        self.assertEqual(self.scan(*["success"] * 2, TIMER="0"), ["外部定时已停"])
        self.assertEqual(self.scan("success", "success", TIMER="1"), [])
        self.assertEqual(self.scan("success", TIMER="0"), [])  # 好了又停，也还是一天一次
        self.assertIn("cron-job.org", self.sent[0]["body"]); self.assertEqual(self.sent[0]["url"], "https://console.cron-job.org/jobs")

    # ---- 60 天停用
    def test_a_quiet_repository_is_mentioned_every_five_days(self):
        rang = []
        for day in range(63):
            if self.scan("success", wait=0):
                rang.append(day)
            self.clock += DAY
        self.assertEqual(rang, [45, 50, 55, 60])
        self.assertIn("已有 45 天没有改动", self.sent[0]["body"])
        self.assertEqual(self.sent[0]["url"], "https://github.com/a/b/edit/main/README.md")
        self.touched = self.clock  # 改过一次 README.md
        self.assertEqual(self.scan(*["success"] * 44, wait=DAY), [])
        self.touched = None  # 查不到就不说
        self.clock += 100 * DAY
        self.assertEqual(self.scan("success"), [])

    def test_renewed_by_itself_nothing_is_asked(self):
        """「一直开着」每次都成，就不用人去改 README.md；一直没成，满 45 天才说。"""
        for _ in range(20):
            self.assertEqual(self.scan("success", KEPT="1", wait=5 * DAY), [])
        self.assertEqual(self.scan(*["success"] * 40, wait=DAY), [])
        self.assertEqual(self.scan("success", "success", wait=DAY), ["请改一次 README.md"])
        self.assertIn("自动续期也没有成功", self.sent[0]["body"])
        flow = (ROOT / ".github/workflows/scan.yml").read_text("utf-8")
        step = flow[flow.index("name: 一直开着"):flow.index("name: 外部定时在不在")]
        self.assertIn("scan tickets edge", step); self.assertIn("|| bad=1", step); self.assertIn('if [ -z "$bad" ]; then echo "KEPT=1" >> "$GITHUB_ENV"; fi', step)

    def test_steps_come_in_the_right_order(self):
        """外部定时要在凌晨会提前退出的那一步之前查；提醒要在存档之前，扫描出错也照样运行。"""
        flow = (ROOT / ".github/workflows/scan.yml").read_text("utf-8")
        at = [flow.index(x) for x in ("取回上次的存档", "radar.alarm timer", "exit 0", "then exit 0; fi", "python3 -m radar.cloud", "name: 故障提醒", "name: 存档")]
        self.assertEqual(at, sorted(at))
        step = flow[at[5]:at[6]]
        self.assertIn("!cancelled() && steps.load.outcome == 'success'", step)
        self.assertEqual(set(re.findall(r"^          (\w+):", step, re.M)), {"BARK", "SCAN", "WHY"})


class Changed(unittest.TestCase):
    def test_the_last_change_is_read_from_git(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            git = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, env={**os.environ, "GIT_COMMITTER_DATE": "2026-12-01T00:00:00Z"})
            with mock.patch.object(alarm, "HERE", Path(d) / "radar"):
                self.assertIsNone(alarm.changed())
                git("init", "-q")
                git("-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "--allow-empty", "-m", "x")
                self.assertEqual(alarm.changed(), 1796083200.0)


if __name__ == "__main__":
    unittest.main()
