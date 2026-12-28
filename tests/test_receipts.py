"""断网时被苹果挤掉的推送，联网后补回来；收到过的不再出现第二条。"""
import io
import json
import os
import re
import unittest
from unittest import mock
from radar import cloud
from radar.store import Store
from tests.test_flow import D, GZ, noapp, show, ss
from tests.test_engine import post


class Phone:
    """一部手机、替它收信的苹果，和数下载次数的 GitHub。断网时苹果只留最后一条，下载次数晚十分钟才加上。"""
    LAG = 616

    def __init__(self, icons=24, clock=lambda: 0):
        self.online, self.kept, self.count, self.clock = True, None, {i: [] for i in range(icons)}, clock
        self.rang, self.screen, self.broken = [], {}, False  # 响过的每一条；通知中心里现在有的（按编号）

    def arrive(self, m):
        self.rang.append(m["title"])
        self.screen[m["id"]] = m
        if m.get("icon") and not self.broken:
            self.count[int(m["icon"].split("/")[-1].split(".")[0])].append(self.clock())

    def connect(self):
        self.online = True
        if self.kept:
            self.arrive(self.kept)
        self.kept = None

    def open(self, req, timeout=0):
        if "api.github.com" in req.full_url:
            if not self.count:
                raise OSError("404")
            return io.BytesIO(json.dumps({"assets": [{"name": f"{i}.png", "download_count": sum(self.clock() - x >= self.LAG for x in n)} for i, n in self.count.items()]}).encode())
        m = json.loads(req.data)
        if self.online:
            self.arrive(m)
        else:
            self.kept = m
        return io.BytesIO(b"{}")

    def seen(self):
        """通知中心里每一场各出现几次。"""
        text = "\n".join(m["title"] + "\n" + m["body"] for m in self.screen.values())
        return {n: text.count(f"{n}号之夜") for n in "甲乙丙丁戊己" if f"{n}号之夜" in text}


class Receipts(unittest.TestCase):
    def setUp(self):
        self.clock = 1.8e9
        self.phone, self.store, self.saved = Phone(clock=lambda: self.clock), Store(":memory:"), {}
        self.store.meta("told", "1")
        for p in (mock.patch("urllib.request.urlopen", lambda *a, **k: self.phone.open(*a, **k)), mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "someone/idol-radar", "GH_TOKEN": "t"}),
                  mock.patch.object(cloud.time, "time", lambda: self.clock)):
            p.start(); self.addCleanup(p.stop)

    def run_once(self, *texts, wait=300, listed=()):
        """跑一轮：每条帖子之间隔几秒，跑完存档，等下一轮。"""
        e = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22}, self.saved, "", GZ), self.store, self.saved)
        e.no_app = True
        e.flush()
        for i, text in enumerate(texts):
            e.ingest_post(post(text=text, links=re.findall(r"https://wap\S+", text), author="眠梦莉丝IDOLworks", id=f"wb:{self.clock}:{i}", url=f"https://weibo.com/9/{self.clock}{i}"), "主催")
            e.catch_up(); self.clock += 20; e.flush()
        if listed:
            e.take_listings(list(listed), True); self.clock += 20; e.flush()
        for _ in range(3):
            self.clock += 65; e.flush()
        self.saved = json.loads(json.dumps(e.dump())); self.clock += wait - 215 if wait > 215 else 0
        return e

    def test_online(self):
        for i, n in enumerate("甲乙丙丁"):
            self.run_once(show(f"{n}号之夜", D(9 + i)))
        for _ in range(6):
            self.run_once()
        self.assertEqual((len(self.phone.rang), self.phone.seen(), self.saved["sent"]), (4, dict.fromkeys("甲乙丙丁", 1), []))

    def test_icons_come_from_our_own_address(self):
        """有自己的域名时，图标和点开的网页都走自己的域名：国内的手机常常打不开 GitHub，回执收不到会重复推。"""
        for env, start in (({"EDGEONE": "t"}, cloud.SITE + "i/"), ({}, "https://github.com/someone/idol-radar/releases/download/icon/")):
            with mock.patch.dict(os.environ, env), mock.patch.object(self.phone, "arrive", wraps=self.phone.arrive) as got:
                self.run_once(show("甲号之夜" if env else "乙号之夜", D(9 if env else 12)))
                self.assertRegex(got.call_args[0][0]["icon"], "^" + re.escape(start) + r"\d+\.png\?\d+$")
        self.assertEqual([cloud.front({"GITHUB_REPOSITORY": "Someone/idol-radar", **e}) for e in ({"EDGEONE": "t"}, {})], [cloud.SITE, "https://someone.github.io/idol-radar/"])

    def test_settings_show_the_latest_push(self):
        """设置里看得到最近推了什么、手机收到没有。"""
        self.phone.online = False
        self.run_once(show("甲号之夜", D(9)))
        self.assertEqual((self.saved["rang"]["got"], "甲号之夜" in self.saved["rang"]["title"]), (False, True))
        for _ in range(6):
            self.run_once()
        self.assertIs(self.saved["rang"]["got"], False)
        self.phone.connect()
        for _ in range(6):
            self.run_once()
        self.assertIs(self.saved["rang"]["got"], True)

    def test_two_days_come_back_as_one(self):
        text = lambda n, a, b: f"【{n}号之夜】\n地点:广州市MAO\nDAY1\n时间:{D(a):%Y年%m月%d日}\nOPEN 12:30 START 13:00\nDAY2\n时间:{D(b):%Y年%m月%d日}\nOPEN 12:30 START 13:00\n预售票:58元\nhttps://wap.showstart.com/pages/activity/detail/detail?activityId=319212"
        self.run_once(show("丙号之夜", D(5))); self.phone.online = False
        self.run_once(text("甲", 9, 10)); self.run_once(show("乙号之夜", D(12)))
        self.phone.connect()
        for _ in range(8):
            self.run_once()
        self.assertEqual(self.phone.seen(), dict.fromkeys("甲乙丙", 1))
        self.assertEqual(sum("甲号" in x for x in self.phone.rang), 1); self.assertEqual(self.saved["sent"], [])

    def test_offline_all_night(self):
        """断网时来了五条，只有最后一条自己到；其余的联网后补上，每场正好一次。"""
        self.run_once(show("甲号之夜", D(9)))
        self.phone.online = False
        for i, n in enumerate("乙丙丁"):
            self.run_once(show(f"{n}号之夜", D(10 + i)))
        self.run_once(show("戊号之夜", D(13)), show("己号之夜", D(14)))
        for _ in range(60):
            self.run_once()
        self.phone.connect(); self.assertEqual(self.phone.seen(), dict.fromkeys("甲己", 1))
        for _ in range(8):
            self.run_once()
        self.assertEqual((self.phone.seen(), len(self.phone.rang), self.saved["sent"]), (dict.fromkeys("甲乙丙丁戊己", 1), 3, []))
        self.assertIn("4 场新演出", self.phone.rang[-1])

    def test_later_message_already_told_it(self):
        """错过了「新场次」，但同一场的取消已经收到，就不再说一遍新场次；错过的取消要补。"""
        a = show("甲号之夜", D(9)); gone = a.replace("【甲", "【演出取消】【甲")
        self.phone.online = False
        self.run_once(a); self.run_once(gone); self.phone.connect()
        for _ in range(8):
            self.run_once()
        self.assertEqual([t[:3] for t in self.phone.rang], ["状态｜"])
        self.phone.online = False; b = show("乙号之夜", D(10))
        self.run_once(b); self.run_once(b.replace("【乙", "【演出取消】【乙")); self.run_once(show("丙号之夜", D(11))); self.phone.connect()
        for _ in range(8):
            self.run_once()
        self.assertEqual([t[:3] for t in self.phone.rang], ["状态｜", "新场次", "状态｜"])

    def test_older_change_never_follows_a_newer_one(self):
        """开票时间改了两次、上架后又取消：错过的旧消息不会跟在新消息后面。"""
        a = show("甲号之夜", D(9)); sale = lambda h: f"{a}开票时间：{D(3).month}月{D(3).day}日 {h}:00"
        self.run_once(sale(12)); self.phone.online = False
        self.run_once(sale(18)); self.run_once(sale(20)); self.phone.connect()
        for _ in range(8):
            self.run_once()
        self.assertEqual(len(self.phone.rang), 2, self.phone.rang)
        self.assertIn("20:00", self.phone.rang[-1] + "".join(m["body"] for m in self.phone.screen.values()))
        b = show("乙号之夜", D(10)); self.run_once(b); self.phone.online = False; n = len(self.phone.rang)
        with noapp:
            self.run_once(listed=[ss(400001, "乙号之夜", D(10).isoformat())])
        self.run_once(b.replace("【乙", "【演出取消】【乙")); self.phone.connect()
        for _ in range(8):
            self.run_once()
        self.assertEqual([x[:2] for x in self.phone.rang[n:]], ["状态"])

    def test_many_missed_tickets_ring_once(self):
        """断网时错过好几场能买票的，联网后合成一条补上。"""
        self.phone.online = False
        with noapp:
            for i, n in enumerate("甲乙丙丁戊己"):
                self.run_once(show(f"{n}号之夜", D(9 + i)), listed=[ss(400001 + i, f"{n}号之夜", D(9 + i).isoformat())])
            self.phone.connect(); n = len(self.phone.rang)
            for _ in range(10):
                self.run_once()
        self.assertEqual(len(self.phone.rang) - n, 1, self.phone.rang)
        self.assertEqual(set(self.phone.seen()), set("甲乙丙丁戊己"))

    def test_offline_again_while_catching_up(self):
        """刚联网要补，手机又断网，来回三次，最后还是都收到。"""
        self.phone.online = False
        self.run_once(show("甲号之夜", D(9)))
        for i, n in enumerate("乙丙丁"):
            self.run_once(show(f"{n}号之夜", D(10 + i))); self.phone.connect(); self.run_once(); self.phone.online = False
            for _ in range(8):
                self.run_once()
        self.phone.connect(); self.run_once(show("戊号之夜", D(14)))
        for _ in range(12):
            self.run_once()
        self.assertEqual((self.phone.seen(), self.saved["sent"]), (dict.fromkeys("甲乙丙丁戊", 1), []))

    def test_lost_receipt_replaces_the_same_notification(self):
        """收到了、回执却丢了：补的那条编号相同，通知中心里还是一条。"""
        self.phone.broken = True; self.run_once(show("甲号之夜", D(9))); self.phone.broken = False
        self.run_once(show("乙号之夜", D(10)))
        for _ in range(8):
            self.run_once()
        self.assertEqual((self.phone.seen(), len(self.phone.rang)), (dict.fromkeys("甲乙", 1), 3))

    def test_without_icons_or_receipts(self):
        """图标还没放上去，或手机从不取图标：照常一条一次。"""
        for icons, broken in ((0, False), (24, True)):
            self.phone, self.saved, self.store = Phone(icons, lambda: self.clock), {}, Store(":memory:"); self.store.meta("told", "1"); self.phone.broken = broken
            for i, n in enumerate("甲乙丙"):
                self.run_once(show(f"{n}号之夜", D(9 + i)))
            for _ in range(8):
                self.run_once()
            self.assertEqual((len(self.phone.rang), self.phone.seen()), (3, dict.fromkeys("甲乙丙", 1)), icons)

    def test_many_while_offline(self):
        """断网期间来的比图标还多，也都补得回来。"""
        self.phone.online = False
        for i in range(30):
            self.run_once(show(f"第{i:02d}回公演", D(9 + i)))
        self.phone.connect()
        for _ in range(12):
            self.run_once()
        got = "\n".join(m["title"] + m["body"] for m in self.phone.screen.values())
        self.assertEqual(len(self.phone.rang), 2); self.assertIn("29 场新演出", self.phone.rang[1]); self.assertIn("还有 17 条", got)

    def test_run_that_did_not_save(self):
        """推完没存上档，下一轮重发的是同一个编号，手机上还是一条。"""
        old = dict(self.saved); self.run_once(show("甲号之夜", D(9))); self.saved = old; self.store = Store(":memory:"); self.store.meta("told", "1")
        self.run_once(show("甲号之夜", D(9))); self.assertEqual(self.phone.seen(), {"甲": 1})

    def test_a_note_without_a_number(self):
        """错过的是没有编号的短帖原话，收到的那条说的场次后来并掉了：照样对得完、补得上，不在每一轮开头中断。"""
        self.run_once(show("甲号之夜", D(9))); ev, = self.store.events(); self.phone.online = False
        e = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22}, self.saved, "", GZ), self.store, self.saved); e.no_app = True
        e._notify_loose_status(post(text="因场地原因,本次公演延期,已购票的可退", author="眠梦莉丝IDOLworks", url="https://weibo.com/9/N"), "postponed"); e.flush(); self.clock += 20
        e.notify_event("updated", ["开演时间：13:00 → 14:00"], ev, ev["sources"][0]); e.flush()
        self.store.delete(ev["id"]); self.phone.connect(); self.saved = json.loads(json.dumps(e.dump()))
        for _ in range(12): self.run_once()
        self.assertEqual((sum("本次公演延期" in m["body"] for m in self.phone.screen.values()), self.saved["sent"]), (1, []))


if __name__ == "__main__":
    unittest.main()
