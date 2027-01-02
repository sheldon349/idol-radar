import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
from collections import Counter
from pathlib import Path
from unittest import mock

from radar import cloud, hand, mall, engine, sources, store
from radar.engine import now
from radar.pics import READER
from radar.store import Store
from tests.test_engine import DAY, TEXT, post

COOKIE, BARK = "SUB=_2AsecretCookieValue; XSRF-TOKEN=abc", "barkSecretKey123"
ENV = {"BARK": f"https://api.day.app/{BARK}/", "WEIBO_COOKIE": COOKIE, "CITIES": "上海 杭州", "GROUPS": "绝密团体", "PAGES_ON": "1",
       "GITHUB_REPOSITORY": "someone/idol-radar"}

ANON = {k: v for k, v in ENV.items() if k != "WEIBO_COOKIE"}


SRC = {"kind": "主催", "author": "a", "url": "https://weibo.com/1/R1", "at": "", "delay": 0}
BLANK = {"title": "x", "day": None, "date": "2099-01-01", "city": None, "start": None, "open": None, "venue": None, "prices": [], "lineup": [], "tags": []}


class Cloud(unittest.TestCase):
    GOODS = [("1", "上海·某某之夜 聚八场 预售门票", 118, "14:30,预售票"), ("2", "上海·某某之夜 聚五场 预售门票", 68, "17:45,预售票"), ("3", "上海·某某之夜 聚五场 门票", 88, "17:45,现场票"),
             ("4", "北京·某某之夜", 88, "18:30,预售票"), ("5", "上海·某某之夜 当日票", 99, "17:45,票"), ("6", "上海·某某之夜 聚五场 预售门票", 68, None)]

    def goods(self, path):
        if path.startswith("search?"):
            return {"items": [{"goods_id": i, "iid": f"9{i}", "name": n, "price": p, "cate_id": mall.TICKET if i != "6" else 1} for i, n, p, _ in self.GOODS]}
        return {"skus": [{"name": f"2026-12-31 {next(s for i, *_, s in self.GOODS if path.endswith('=' + i))}"}]}

    def test_the_right_ticket_among_many(self):
        ev = {"title": "2026某某之夜 in 上海", "date": "2026-12-31", "city": "上海", "start": "17:45", "venue": "上海 · 聚一场5号馆(又又中心)", "prices": [{"name": "预售票", "price": 68}]}
        with mock.patch.object(mall, "_get", side_effect=self.goods):
            for new, want in (({}, "92"), ({"venue": "聚一场8号馆", "start": "14:30", "prices": []}, "91"), ({"city": "北京", "venue": "幸会剧场", "start": "18:30"}, "94"), ({"date": "2027-01-01"}, None), ({"title": "KISS"}, "92"), ({"title": "7"}, None), ({"venue": None, "start": None, "prices": []}, None)):
                self.assertEqual(mall.find({**ev, **new}), want and f"https://shop.sc.weibo.com/h5/goods/index?iid={want}", new)
        self.assertEqual([mall.halls(x) for x in ("聚一场5号馆(又又中心)", "聚八场", "聚8场", "新世界城12楼6号馆", "某某Live")], [{"5"}, {"8"}, {"8"}, {"6"}, set()])
        self.assertEqual([mall.is_front(x) for x in ("https://shop.sc.weibo.com/h5/shop/index?uid=1", "https://shop.sc.weibo.com/h5/goods/index?iid=1", None)], [True, False, False])

    def test_a_shop_front_becomes_the_ticket_page(self):
        """原来只有店铺首页的，悄悄换成商品页；原来没有链接的，换上并推送；十分钟里不重复找。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        for i, url in enumerate(("https://shop.sc.weibo.com/h5/shop/index?uid=1", None, "https://www.showstart.com/event/7")):
            e.store.upsert({**BLANK, "title": f"某某之夜{'甲乙丙'[i]}", "date": f"2099-01-0{i + 1}", "city": "上海", "ticket_url": url, "shop": "微博购" if i < 2 else None, "approval": None, "on_sale": False, "ticket_hint": None, "sale_at": None, "status": None}, {**SRC, "url": f"https://weibo.com/1/R{i}"})
        page = "https://shop.sc.weibo.com/h5/goods/index?iid=9"
        with mock.patch.object(mall, "find", side_effect=[None, page, page]) as find, mock.patch.object(e, "notify_event") as tell:
            e.shop_pages()
            e.shop_pages()
            self.assertEqual((find.call_count, tell.call_count), (2, 1))
            e.store.meta("mall:1", "2000-01-01T00:00:00")
            e.shop_pages()
        self.assertEqual([x["ticket_url"] for x in sorted(e.store.events(""), key=lambda x: x["date"])], [page, page, "https://www.showstart.com/event/7"])
        self.assertEqual((find.call_count, tell.call_count), (3, 1))

    feed: list = []
    listed: list = []

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.pushed, self.bodies, self.errors, self.copied, self.asked = [], [], [], [], []
        self.posts = [post(uid="9020801408")]

    def app_links(self, sids):
        self.asked.append(sids)
        return {i: f"https://4v0q.t4m.cn/{i}" for i in sids}

    def run_once(self, env=ENV, **fail):
        wb = mock.Mock(logged_in=False)
        wb.search.return_value = []
        wb.original.return_value = None
        wb.why_not_logged_in.return_value = ""
        wb.following.return_value = []
        wb.timeline.side_effect = fail.get("timeline") or (lambda uid: [p for p in self.posts if p["uid"] == uid])
        out = self.dir / "out.txt"
        out.write_text("")
        with mock.patch.dict(os.environ, {**env, "GITHUB_OUTPUT": str(out)}, clear=True), \
                mock.patch("sys.argv", ["x", "--state", f"{self.dir}/state", "--out", f"{self.dir}/site", "--accounts", f"{self.dir}/accounts.txt",
                                        "--cities", f"{self.dir}/cities.txt", "--groups", f"{self.dir}/groups.txt", "--pics", f"{self.dir}/pics"]), \
                mock.patch.object(cloud, "ready", return_value=None), mock.patch("radar.pics.ready", return_value=None), mock.patch("radar.pics.Pics._get", return_value=None), mock.patch("radar.tw._json", side_effect=fail.get("hub") or OSError), \
                mock.patch("radar.hk._get", side_effect=fail.get("hk") or OSError), mock.patch("radar.hk.Desk.listed", return_value=[]), \
                mock.patch.object(sources, "Weibo", side_effect=fail.get("weibo") or (lambda cookie="": wb)), mock.patch.multiple(sources, showstart_search=lambda w: [], showstart_all=lambda n: [], showstart_newest=lambda n=30: [self.plain("北京")]), \
                mock.patch.object(sources, "showstart_city", side_effect=lambda c: [dict(i) for i in self.listed if i["city"] == c] or [self.plain(c)]), \
                mock.patch.object(sources, "fetch_approval_list", return_value=[]), mock.patch.object(cloud.CloudEngine, "_sleep"), \
                mock.patch.object(sources, "app_links", side_effect=self.app_links), mock.patch.object(cloud, "online", return_value=fail.get("online", "")) as self.looked, \
                mock.patch.object(cloud.CloudEngine, "push", lambda s, t, b="", u="", c="", urgent=False: self.bodies.append((b, u)) or self.copied.append(c) or self.pushed.append(t) or list(self.errors)), \
                mock.patch.object(cloud.CloudEngine, "weibo_jobs", self.limited(cloud.CloudEngine.weibo_jobs)), \
                mock.patch("radar.engine.time.sleep"), self.assertLogs("radar", logging.INFO) as logs:
            cloud.main()
        return "\n".join(logs.output), out.read_text(), wb

    @staticmethod
    def plain(city):  # 秀动上总有别的演出，不会是空的
        return {"id": "ss:1", "url": "https://www.showstart.com/event/1", "title": "民谣之夜", "date": "2099-01-01", "start": None, "city": city, "venue": None, "price": None, "lineup": []}

    @staticmethod
    def limited(real):  # 只跑一轮，不等到时间用完
        def jobs(self, wb):
            for name, fn in real(self, wb):
                if not name:
                    return
                yield name, fn
        return jobs

    def test_state_carries_over_between_machines(self):
        self.run_once(ANON)
        self.assertEqual(self.pushed, ["地偶雷达推送已开启"])  # 第一次只建档，不拿旧帖刷屏
        self.posts.append(self.other("另一场冬日公演", 2))
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 2)
        self.assertIn("新场次", self.pushed[1])
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 2)
        d = json.loads((self.dir / "site/state.json").read_text("utf-8"))
        self.assertEqual(len(d["events"]), 2)
        self.assertEqual(json.loads((self.dir / "state/state.json").read_text("utf-8"))["round_no"], 6)

    def test_one_broken_step_does_not_stop_the_rest(self):
        """没有人盯着也要一直跑：哪一步出错就跳过哪一步，哪一场坏了就把哪一场先放一边。连着五次都错的才说。"""
        self.posts += [self.other("甲公演", 31), self.other("乙公演", 32)]
        self.run_once(ANON)
        page = lambda: {e["title"] for e in json.loads((self.dir / "site/state.json").read_text("utf-8"))["events"]}
        whole, real = page(), cloud.Places.of
        self.assertGreater(len(whole), 2)

        def of(places, e):
            if "乙公演" in e["title"]:
                raise KeyError("坏数据")
            return real(places, e)
        self.posts.append(self.other("丙公演", 33))
        with mock.patch.object(cloud.Engine, "strict", False), mock.patch.object(cloud.Places, "of", of), mock.patch.object(cloud.CloudEngine, "settle_plans", side_effect=KeyError("x")), \
                mock.patch("radar.cast.Cast.learn", side_effect=TypeError("y")):
            log = self.run_once(ANON)[0]
            self.assertEqual({t for t in page() if "公演" in t} ^ {t for t in whole if "公演" in t}, {t for t in whole if "乙公演" in t} | {t for t in page() if "丙公演" in t})
            self.assertTrue(any("丙公演" in t for t in page())); self.assertIn("并场 出错", log)
            for _ in range(4):
                self.run_once(ANON)
            self.assertEqual(sum("信息源异常" in t for t in self.pushed), 1); self.assertIn("处", self.pushed[-1])
        self.run_once(ANON)
        saved = json.loads((self.dir / "state/state.json").read_text("utf-8"))
        self.assertTrue(all(h["ok"] for n, h in saved["health"].items() if n.startswith("扫描·"))); self.assertTrue(any("乙公演" in t for t in page()))
        self.assertNotIn("扫描·", (self.dir / "site/state.json").read_text("utf-8"))

    def test_runs_that_never_finish_are_told(self):
        """一轮没有跑完：这里只把原因留下，由后面「故障提醒」那一步说（见 test_alarm），不说两遍。"""
        self.run_once(ANON); self.pushed.clear()
        with mock.patch.object(cloud.Engine, "strict", False), mock.patch.object(cloud, "fingerprint", side_effect=RuntimeError):
            for _ in range(5):
                self.assertRaises(SystemExit, self.run_once, ANON)
                self.assertIn("RuntimeError", (self.dir / "out.txt").read_text("utf-8"))
        self.assertEqual(self.pushed, [])

    def test_looking_after_itself(self):
        """钥匙和小号的登录快到期了，各说一次；换了新的，下回快到期会再说。"""
        e = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22, "WEIBO_COOKIE": f"SUB=a; ALF=02_{int(time.time()) + 3 * 86400 + 60}"}, {}, ""), Store(":memory:"), {})
        e.push = lambda title, body="", url="", *a, **k: said.append(title) or []
        said: list = []
        e.look_after(); e.look_after()
        self.assertEqual(said, ["地偶雷达｜微博小号 3 天后需重新登录"])
        was = e.cfg["weibo"]["cookie"]
        for cookie in (f"SUB=a; ALF=02_{int(time.time()) + 30 * 86400}", was):
            e.cfg["weibo"]["cookie"] = cookie; e.look_after()
        self.assertEqual(said, ["地偶雷达｜微博小号 3 天后需重新登录"] * 2)
        day = lambda n: (now() + dt.timedelta(days=n)).date().isoformat()
        with mock.patch.object(cloud, "DUE", ((day(9), "某把钥匙", "这样换", "https://x.test"), (day(40), "另一把", "", ""), (day(-3), "旧的", "", ""))):
            e.look_after(); e.look_after()
        self.assertEqual(len(said), 3); self.assertRegex(said[2], r"^地偶雷达｜某把钥匙 9 天后到期$")

    def other(self, title, n, **kw):
        kw = {"city_hint": "上海", **kw}
        return post(text=TEXT.replace("Nemuless IDOL World~暮れ明けDay&Night~", title).replace(" / ", f"x{n} / z{n}"), id=f"wb:{n}", uid="9020801408", **kw)

    def test_old_posts_are_not_news(self):
        self.run_once(ANON)
        old, late = self.other("旧公演", 21), self.other("昨日公演", 22)
        old["at"] -= dt.timedelta(days=12)
        late["at"] -= dt.timedelta(hours=30)
        self.posts += [old, late]
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 2)  # 只说昨天那场
        self.assertIn("昨日公演", self.pushed[1])
        d = json.loads((self.dir / "site/state.json").read_text("utf-8"))
        self.assertIn("旧公演", [e["title"] for e in d["events"]])
        self.posts.append({**old, "id": "wb:21:1", "at": now(), "text": old["text"] + "\n本场演出取消"})
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 3)  # 有了变动照样说
        self.assertIn("旧公演", self.pushed[2])
        self.assertNotIn("新场次", self.pushed[2])

    def test_pushes_as_soon_as_found(self):
        self.run_once(ANON)
        self.posts += [self.other("冬日公演", 11), self.other("春日公演", 12)]
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 2)  # 同时放出两场，只响一次
        self.assertTrue(self.pushed[1].startswith("2 场新演出"), self.pushed)
        body, url = self.bodies[1]
        self.assertTrue("冬日公演" in body and "春日公演" in body)
        ids = {e["title"]: str(e["id"]) for e in Store(str(self.dir / "state/radar.db")).events()}
        page, _, asked = url.partition("#new=")
        self.assertEqual((page, set(asked.split(","))), ("https://someone.github.io/idol-radar/", {ids["冬日公演"], ids["春日公演"]}))  # 点开就是这几场
        self.posts.append(self.other("夏日公演", 13))
        self.errors = ["HTTP 500"]
        self.run_once(ANON)  # 紧接着又有新的，马上推；发失败也不会反复试
        self.errors = []
        self.run_once(ANON)
        self.assertEqual(["夏日公演" in x for x in self.pushed], [False, False, True, True])
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 4)

    def test_single_notice_opens_its_own_post(self):
        self.run_once({**ANON, "CITIES": "", "GROUPS": ""})
        self.posts.append(post(text="非常抱歉，本次演出取消，退票方式稍后公布", id="wb:77", uid="9020801408", url="https://weibo.com/9020801408/RxNotice1"))
        self.run_once({**ANON, "CITIES": "", "GROUPS": ""})
        self.assertEqual((self.pushed[-1].split("\n")[0], self.bodies[-1][1]), ("1 条变动", "https://weibo.com/9020801408/RxNotice1"))

    def test_show_without_city_counts_for_its_organizer(self):
        """帖子没写城市的，网页按主催常驻的城市算。"""
        name = next(a["name"] for a in json.loads((Path(cloud.__file__).parent / "organizers.json").read_text("utf-8"))["accounts"] if a["city"] == "广州")
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        far = next(n for n, c in e.home.items() if c == "上海")
        for n, whos in enumerate(((far, name), ("某外地主催",))):  # 上海的团发过、广州的主催也发过：算广州，跟推送时一样
            for k, who in enumerate(whos):
                e.store.upsert({**BLANK, "title": f"冬日公演 Vol.{n}", "date": (now() + dt.timedelta(days=9 + n)).date().isoformat(), "city": None}, {**SRC, "author": who, "url": f"https://weibo.com/1/R{n}{k}"})
        cloud.publish(e, self.dir / "home", "", ["广州"])
        rows = json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"]
        self.assertEqual({x["title"]: x["home"] for x in rows}, {"冬日公演 Vol.0": "广州", "冬日公演 Vol.1": None})
        state = json.loads((self.dir / "home/state.json").read_text("utf-8"))
        self.assertIn("广州", state["towns"])  # 设置页里能选的城市
        self.assertEqual(state["push"]["cities"], ["广州"])

    def test_a_groups_own_show_without_city(self):
        """团体自己的专场没写城市：平时都在广州演的，算广州；到处跑的不猜。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        for n in range(5):
            for who, city in (("甲团", "广州"), ("乙团", ("广州", "上海")[n % 2])):
                e.store.upsert({**BLANK, "title": f"拼盘{who} Vol.{n}", "date": (now() + dt.timedelta(days=9 + n)).date().isoformat(), "city": city, "lineup": [who, "丙团", "丁团"]}, {**SRC, "url": f"https://weibo.com/1/{who}{n}"})
        own = lambda who, **k: {**BLANK, "title": "生诞祭", "sources": [{**SRC, "kind": "团体", "author": f"{who}_Official"}], **k}
        self.assertEqual([e.towns(own("甲团")), e.towns(own("乙团")), e.towns(own("甲团", lineup=["甲团", "乙团", "丙团"]))], [["广州"], [], []])
        self.assertEqual(e.wants(own("甲团"))[0], True)
        there = (now() + dt.timedelta(days=10)).date().isoformat()  # 乙团这天在上海还有一场：地点「购票后通知」的跨年off会，也算上海
        self.assertEqual(e.towns(own("乙团", title="乙团跨年off会", date=there, lineup=["乙团"])), ["上海"])
        home = lambda *cities: e.store.meta("trip:77", json.dumps({"days": {f"2098-01-{n:02d}": [c, None, "https://weibo.com/77/a", ""] for n, c in enumerate(cities, 1)}})) and e.towns(own("乙团", title="莫莫生日SP", lineup=["乙团"], sources=[{**SRC, "kind": "团体", "author": "乙团_Official", "url": "https://weibo.com/77/b"}]))
        self.assertEqual([home(*["西安"] * 5), home(*["西安"] * 4), home(*["西安"] * 5, "成都"), home(*["西安"] * 5, None)], [["西安"], [], [], ["西安"]])  # 公布的行程五天以上都在同一座城市
        e.store.upsert({**BLANK, "title": "别的演出", "city": "呼和浩特", "venue": "WHOHOT LIVEHOUSE"}, {**SRC, "url": "https://weibo.com/1/V"})
        self.assertEqual(e.towns(own("甲团", venue="WHOHOT Livehouse")), ["呼和浩特"])

    def test_the_profile_tells_where_a_group_is_based(self):
        """自己发的生日场没写城市，平时在哪演也看不出来：照官号简介「杭州少女偶像团」。"""
        from radar.parser import based
        self.assertEqual([based(x) for x in ("这里是某某旗下杭州少女偶像团Sweet ～  请加粉丝群", "天津新生态女子偶像团「某某」演出·合作 请私信", "常驻北京｜合作私信", "北京、上海、广州巡演中的偶像", "偶像团体｜12.31上海 1.2杭州", None, "某某文化广州所属 // 电子王道偶像", "深圳本地王道系唱跳团体，合作请联系", "上海/杭州偶像团体", "来自成都，活动于上海")], ["杭州", "天津", "北京", None, None, None, "广州", "深圳", None, None])
        e = cloud.CloudEngine(cloud.build_config({}, {}, ""), Store(":memory:"), {})
        ev = {"id": 9, "title": "周周生日SP", "date": f"{now().date() + dt.timedelta(days=9)}", "venue": None, "city": None, "lineup": ["甜甜团"], "sources": [{"kind": "团体", "author": "甜甜团_official", "url": "https://weibo.com/4047/Rv"}]}
        with mock.patch.object(e.store, "events", return_value=[ev]), mock.patch.object(e, "_rest"):
            self.assertEqual((e.towns(ev), e.baseless()), ([], ["4047"]))
            for _ in range(4):  # 什么都没给的，过后再问，问够了算了
                e.find_base(mock.Mock(profile=mock.Mock(return_value={"name": "", "bio": ""})), "4047")
                self.assertEqual(e.baseless(), ["4047"])
            e.find_base(mock.Mock(profile=mock.Mock(return_value={"name": "甜甜团", "bio": "某某旗下杭州少女偶像团"})), "4047")
            self.assertEqual((e.towns(ev), e.baseless()), (["杭州"], []))
            hi = lambda text, uid="4047": {"uid": uid, "text": text}
            for posts, want in (([hi("嗨!你好\n我们是广州新派偶像『某某』"), hi("我们是上海的偶像团体", "9")], ["广州"]), ([hi("我们是广州偶像团体"), hi("常驻成都")], []), ([hi("12.31 广州偶像拼盘")], [])):
                e.store.meta("base:4047", "-")
                self.assertEqual(e.baseless(), ["4047"])
                e.find_base(mock.Mock(profile=mock.Mock(return_value={"name": "甜甜团", "bio": "合作请私信"}), timeline=mock.Mock(return_value=posts)), "4047")
                self.assertEqual((e.towns(ev), e.baseless()), (want, []))
            e.store.meta("base:4047", "杭州")
            shut = mock.Mock(profile=mock.Mock(side_effect=OSError("被拦了")))
            e.find_base(shut, "4048"); e.find_base(shut, "4048")
            self.assertEqual(shut.profile.call_count, 1)
        away = [{**ev, "id": i, "city": c, "sources": ev["sources"]} for i, c in enumerate(("天津", "西安", "杭州"))]
        with mock.patch.object(e.store, "events", return_value=[*away, ev]):
            self.assertEqual(e.towns(ev), [])  # 到处跑的团，简介说明不了什么

    def test_the_line_up_tells_the_city(self):
        """主催去外地办、没写城市的：来的团平时都在哪演，就先归到哪。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        day = lambda n: (now() + dt.timedelta(days=n)).date().isoformat()
        for i, (n, c) in enumerate((n, c) for n, c in (("甲团", "上海"), ("乙团", "上海"), ("丙团", "上海"), ("丁团", "广州")) for _ in range(3)):
            e.store.upsert({**BLANK, "title": f"公演{i}号", "date": day(-i - 1), "city": c, "lineup": [n]}, {**SRC, "url": f"https://weibo.com/1/P{i}"})
        e.home[cloud.norm_name("某主催")] = "厦门"
        show = lambda *names: e.towns({"id": 99, "venue": None, "lineup": list(names), "sources": [{"kind": "主催", "author": "某主催"}]})
        self.assertEqual([show("甲团", "乙团", "丙团", "新团"), show("甲团", "乙团"), show("甲团", "乙团", "丁团")], [["上海", "厦门"], ["厦门"], ["厦门"]])

    def test_birthday_stage_links_to_the_star(self):
        """时间表里的「小雪生诞SP」跳到本人主页；两场同名、不是同一个人的，都不跳。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        ids = [e.store.upsert({**BLANK, "title": f"冬日公演 Vol.{n}", "date": (now() + dt.timedelta(days=9 + n)).date().isoformat(), "city": "广州", "lineup": ["初雪"]}, {**SRC, "url": f"https://weibo.com/1/R{n}"})[2]["id"] for n in range(2)]
        for i, k, uid in ((0, "初雪小雪生诞sp", "11"), (0, "小夜生日sp", "12"), (1, "小夜生日sp", "13")):
            e.store.meta(f"who:{k}@{ids[i]}", json.dumps({"uid": uid}))
        names = {ids[0]: ["初雪:小雪生诞SP", "小夜生日SP"], ids[1]: ["小夜生日SP"]}
        shelf = mock.Mock(dir=self.dir, dress=lambda x, *_: {"tt": [{"pic": None, "rows": [{"n": n} for n in names[x["id"]]]}]})
        cloud.publish(e, self.dir / "home", "", [], shelf)
        page = json.loads((self.dir / "home/state.json").read_text("utf-8"))
        self.assertEqual(page["homes"], {"初雪": "11", "初雪:小雪生诞SP": "11"})
        self.assertEqual([x["tags"] for x in page["events"]], [["生诞"]] * 2)  # 时间表里排了谁的生日场，演出名里没写也标上

    def test_a_group_that_left_is_marked(self):
        e = {"date": "2026-12-27", "lineup": ["Astra", "Astral", "Aunova"], "out": {"Astra": "u"}, "tt": [{"rows": [{"n": "Astra"}, {"n": "Astral"}, {"n": "AUNOVA"}, {"n": "合影", "rest": 1}]}]}
        got = cloud.without(e)
        self.assertEqual((got["lineup"], [r.get("off") for r in got["tt"][0]["rows"]]), (["Astral", "Aunova"], [1, None, None, None]))
        self.assertEqual(cloud.without({"date": "2026-12-27", "lineup": ["Aunova偶像"], "out": {"Aunova": "u"}})["lineup"], [])

    def test_what_it_was_before_is_published(self):
        """原来的时间留给网页划掉；改回去了就不再划。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": (now() + dt.timedelta(days=3)).date().isoformat(), "city": "广州", "start": "20:30", "venue": "甲馆"}, {**SRC, "url": "https://weibo.com/1/R1"})[2]
        e.notify_event("updated", ["开演时间：20:00 → 20:30", "场地：甲馆 → 乙馆"], ev, SRC)
        cloud.publish(e, self.dir / "home", "")
        self.assertEqual(json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"][0]["old"], {"start": "20:00"})

    def test_a_show_with_its_own_post_is_marked(self):
        """几场堆在一条预告里的，不算有自己的帖子；演完的场次也要数进去。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        day = lambda n: (now() + dt.timedelta(days=n)).date().isoformat()
        for title, n, url in (("甲生诞祭", -9, "R1"), ("乙生诞祭", 3, "R1"), ("丙周年公演", 4, "R2"), ("丁音乐节", 5, "R3"), ("丁 音乐节 情报公开", 6, "R3")):
            e.store.upsert({**BLANK, "title": title, "date": day(n), "city": "广州"}, {**SRC, "url": f"https://weibo.com/1/{url}"})
        cloud.publish(e, self.dir / "home", "")
        got = {x["date"]: x.get("own") for x in json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"]}
        self.assertEqual(got, {day(3): None, day(4): 1, day(5): 1, day(6): 1})

    def test_members_are_published_with_the_page(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        e.homes.of = {"甲团Alpha": "7"}.get
        e.store.upsert({**BLANK, "title": "冬日公演", "date": (now() + dt.timedelta(days=3)).date().isoformat(), "city": "广州", "lineup": ["甲团Alpha"]}, {**SRC, "url": "https://weibo.com/1/R1"})
        e.cast.keep("7", [{"u": "1", "a": "莫莫_甲团", "n": "莫莫", "r": "Momo", "c": "红", "p": "one"}, {"u": "2", "a": "琉璃_甲团", "n": "琉璃", "r": "", "c": "", "p": "two"}])
        e.cast.plan(e.store.events(), {"广州"})
        self.assertEqual(e.cast.faces(), ["one", "two"])
        shelf = cloud.Pics(e.store, self.dir / "pp")
        shelf.face("one").write_bytes(b"jpg")
        cloud.publish(e, self.dir / "home", "", [], shelf)
        self.assertEqual(json.loads((self.dir / "home/cast.json").read_text("utf-8")), {"7": {"m": [["1", "莫莫", "Momo", "红", "one"], ["2", "琉璃", "", "", 0]]}})
        self.assertTrue((self.dir / "home/p/a_one.jpg").exists())
        self.assertEqual(len(json.loads((self.dir / "home/state.json").read_text("utf-8"))["cast"]), 10)

    def test_the_time_everybody_shares(self):
        """「特典时间:16:30-18:00 统一后特」：网页上每个团都用得着，跟着场次给出去。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        e.store.upsert({**BLANK, "title": "某某祭", "date": (now() + dt.timedelta(days=3)).date().isoformat(), "city": "杭州", "start": "14:00", "lineup": ["甲团"], "uni": [990, 1080, "舞台旁"]}, SRC)
        cloud.publish(e, self.dir / "home", ""); [x] = json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"]
        self.assertEqual((x["uni"], "uni" in x["sources"][0]), ([990, 1080, "舞台旁"], False))

    def test_a_first_show_is_marked_once(self):
        """主办标了、官号也说了，只在最早的那一场标；以前上过台的团不标。海报上读到的字也算。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        e.homes.of = {"丁团": "4", "戊团": "5"}.get
        day = lambda n: (now() + dt.timedelta(days=n)).date().isoformat()
        for n, title, names, new, pics in ((-3, "旧场", ["甲团"], [], []), (3, "首场", ["甲团", "丁团", "戊团"], ["丁团", "甲团"], ["poster"]), (9, "次场", ["丁团", "戊团"], ["丁团"], [])):
            e.store.upsert({**BLANK, "title": title, "date": day(n), "city": "广州", "lineup": names}, {**SRC, "url": f"https://weibo.com/1/{title}", "new": new, "pics": pics})
        e.store.meta("pic:poster", json.dumps({"v": READER, "eye": 2, "text": ["某某祭", "戊团（初披露）"]}))
        cloud.publish(e, self.dir / "home", "")
        got = {x["title"]: x for x in json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"]}
        self.assertEqual((got["首场"]["new"], got["次场"].get("new")), (["丁团", "戊团"], None))
        self.assertFalse(any("new" in x for v in got.values() for x in v["sources"]))
        e.store.patch(next(x["id"] for x in e.store.events() if x["title"] == "首场"), met=["戊团"], near=["戊团"], guests=["丁团"], base=None, hosts=["甲"], retried=True, pv="x", wing="中大")
        cloud.publish(e, self.dir / "home", ""); x = next(x for x in json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"] if x["title"] == "首场")
        self.assertEqual((x["near"], {"met", "guests", "hosts", "retried", "pv", "wing", "base", "lent", "fold", "feast", "told"} & {*x}), (["戊团"], set()))  # 自己记事用的不公开
        e.store.patch(next(x["id"] for x in e.store.events() if x["title"] == "首场"), new=["乙团", "丁团"])  # 核对过写在更正表里的，和认出来的合在一起
        cloud.publish(e, self.dir / "home", "")
        self.assertEqual(next(x["new"] for x in json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"] if x["title"] == "首场"), ["乙团", "丁团", "戊团"])
        e.store.patch(next(x["id"] for x in e.store.events() if x["title"] == "次场"), new=["丁团", "己团"])  # 手写在后一场的，前面官宣了更早的一场：让位；图上盖着章的也算
        e.store.upsert({**BLANK, "title": "盖章场", "date": day(5), "city": "广州", "lineup": ["庚团", "辛团"]}, {**SRC, "url": "https://weibo.com/1/stamp", "pics": ["stamp"]})
        e.store.meta("pic:stamp", json.dumps({"v": READER, "eye": 2, "size": [1600, 2000], "rows": [[[430, 760, 555, 845], "初披露!", 1], [[350, 940, 480, 980], "庚团", 1], [[700, 940, 830, 980], "辛团", 1]]}))
        cloud.publish(e, self.dir / "home", ""); got = {x["title"]: x.get("new") for x in json.loads((self.dir / "home/state.json").read_text("utf-8"))["events"]}
        self.assertEqual((got["次场"], got["盖章场"]), (["己团"], ["庚团"]))

    def test_push_does_not_wait_for_the_scan_to_end(self):
        self.run_once(ANON)
        self.posts.append(self.other("冬日公演", 11))
        after = []
        self.run_once(ANON, timeline=lambda uid: (after.append((uid, len(self.pushed))), [p for p in self.posts if p["uid"] == uid])[1])
        self.assertEqual(after[-1][1], 2)  # 看后面的账号时，前面发现的已经推出去了

    def test_push_respects_cities(self):
        env = {**ANON, "CITIES": "哈尔滨", "GROUPS": ""}
        self.run_once(env)
        self.posts += [self.other("冬日公演", 11, city_hint="上海"), self.other("春日公演", 12, city_hint="广州")]
        self.run_once(env)
        self.assertEqual(self.pushed, ["地偶雷达推送已开启"])
        self.posts += [self.other("夏日公演", 13, city_hint="哈尔滨"), self.other("秋日公演", 14, city_hint="上海")]
        self.run_once(env)
        self.assertEqual(len(self.pushed), 2)
        self.assertIn("夏日公演", self.pushed[1])  # 只有一场时，标题直接写演出

    def test_followed_groups_push_from_every_city(self):
        """groups.txt 里的团，在哪个城市演都推；名单和最近一条推送放到网页的设置里。"""
        (self.dir / "cities.txt").write_text("广州\n", "utf-8")
        (self.dir / "groups.txt").write_text("# 说明\n甲乙团\n\nz12Cascadex12_Official\n", "utf-8")
        env = {**ANON, "CITIES": "", "GROUPS": ""}
        self.run_once(env)
        self.posts += [self.other("冬日公演", 11), self.other("春日公演", 12)]  # 两场的阵容不同，只有后一场有她们
        self.run_once(env)
        self.assertEqual((len(self.pushed), "春日公演" in self.pushed[1]), (2, True), self.pushed)
        page = json.loads((self.dir / "site/state.json").read_text("utf-8"))
        self.assertEqual((page["push"], page["config"]["groups"]), ({"groups": ["甲乙团", "z12Cascadex12_Official"], "cities": ["广州"]}, []))

    def test_latest_push_on_the_page(self):
        e = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22}, {}, "", "广州"), Store(":memory:"), {}); e.no_app = True
        told = lambda: (cloud.publish(e, self.dir / "home", "", ["广州"]), json.loads((self.dir / "home/state.json").read_text("utf-8"))["push"])[1]
        with mock.patch("urllib.request.urlopen"):
            e.push("地偶雷达推送已开启", ""); self.assertEqual(told(), {"groups": [], "cities": ["广州"]})
            e.push("新场次｜1.10 广州 冬日公演", "")
            self.assertEqual({k: v for k, v in told().items() if k != "at"}, {"groups": [], "cities": ["广州"], "title": "新场次｜1.10 广州 冬日公演", "got": None})
            e.hush = True; e.push("新场次｜1.11 上海 春日公演", ""); self.assertEqual(told()["title"], "")  # 名单写在 Secrets 里的，不露出来

    def test_removed_accounts_leave_no_status(self):
        ok = {"fails": 0, "last_ok": None, "ok": True, "msg": "", "at": "", "n": 0}
        e = cloud.CloudEngine(cloud.build_config({}, {}, ""), Store(":memory:"), {"health": {"微博·MOMENTIA": ok, "微博·某某男团": ok, "秀动·广州": ok}})
        self.assertEqual(list(e.health), ["微博·MOMENTIA", "秀动·广州"])

    def test_portraits_until_the_poster_is_out(self):
        """还没有海报的：寿星用她自己的照片，团体自己的周年、最终场用在籍成员的；拼盘不用。"""
        m = lambda n, r, p, *more: [p, n, r, "", p, *more]
        cast = {"1": {"m": [m("昼", "Hiru", "a"), m("多莉", "Dolly", "b"), m("小白", "Shiro", "c", "", "2026-01-01"), m("阿飞", "Fei", "d", "", "", "飞行")]}, "2": {"m": [m("小慎", "Shin", "e"), m("时苏苏", "", "f"), m("四一", "Kokona", "")]}, "3": {"m": [m("小慎", "Mia", "g")]}}
        homes = {"黑匣星SKStern": "1", "黑匣星": "1", "江屿": "2", "丙团": "3"}
        pick = lambda title, *lineup: cloud.portraits({"title": title, "lineup": list(lineup), "date": "2027-01-09"}, homes, cast)
        for title, lineup, want in (("黑匣星 昼生日SP × 江屿 小慎Shin 生诞", ["黑匣星SKStern", "江屿", "丙团"], ["a", "e"]), ("黑匣星 dolly 毕业公演", ["黑匣星SKStern"], ["b"]), ("时苏苏生诞祭", ["江屿", "丙团"], ["f"]),
                                    ("黑匣星 二周年om", ["黑匣星SKStern"], ["a", "b"]), ("黑匣星 最终场", ["黑匣星SKStern", "江屿"], []), ("四一Kokona生诞祭", ["江屿"], []), ("黑匣星 主催演出", ["黑匣星SKStern"], []), ("武汉 拼盘演出（名字待公布）", ["黑匣星SKStern"], []), ("昼夜颠倒Vol.3", ["黑匣星SKStern"], [])):
            self.assertEqual(pick(title, *lineup), want, title)

    def test_page_for_its_own_domain(self):
        """给大家用的那一份：同一个版本号，只多两个标记；备用线路取回来的网页也补上标记。"""
        key = "K" * 87
        for own in (False, True):
            with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "someone/idol-radar"}):
                ver = cloud.shell(self.dir / f"w{own}", "someone/idol-radar", own, own, key)
        mine, theirs = ((self.dir / f"w{own}/index.html").read_text("utf-8") for own in (False, True))
        self.assertIn(f'data-cloud="https://github.com/someone/idol-radar" data-ver="{ver}"', mine)
        mine, theirs = mine.replace('<meta name="robots" content="noindex"><title>地偶雷达</title>', ""), re.sub(r'<title>地偶雷达｜[^<]+</title>\n<meta name="apple-mobile-web-app-title" content="地偶雷达"><meta name="description" content="地偶雷达[^"]+"><link rel="canonical" href="https://www.diouleida.com/"><meta name="msvalidate.01" content="[0-9A-F]{32}">', "", theirs)
        self.assertEqual(theirs.replace(f' data-own data-say data-push="{key}" data-ver=', " data-ver="), mine)
        self.assertNotIn("<title>", mine)
        self.assertNotIn("noindex", theirs)
        self.assertEqual((self.dir / f"wTrue/{cloud.SEEK}.txt").read_text("utf-8"), cloud.SEEK)
        self.assertIn("Sitemap: https://www.diouleida.com/sitemap.xml", (self.dir / "wTrue/robots.txt").read_text("utf-8"))
        self.assertFalse((self.dir / "wFalse/robots.txt").exists())
        a, b = ((self.dir / f"w{own}/sw.js").read_text("utf-8") for own in (False, True))
        self.assertTrue("repo='someone/idol-radar'" in a and "%" + "REPO%" not in a + b and "%" + "OWN%" not in a + b)
        self.assertIn(f"' data-own data-say data-push=\"{key}\" data-ver='", b)
        icons = [i["src"] for i in json.loads((self.dir / "wTrue/manifest.webmanifest").read_text("utf-8"))["icons"]]  # 添加到主屏幕要用的图标都在
        self.assertTrue(len(icons) > 3 and all((self.dir / "wTrue" / i).exists() for i in icons))

    def bell_engine(self):
        e = cloud.CloudEngine(cloud.build_config(ENV, {}, "", "", ""), Store(":memory:"), {})
        e.store.meta("told", "1")
        return e

    def add(self, e, title, **kw):
        at = now().isoformat()
        state, changes, ev = e.store.upsert({**BLANK, "title": title, "date": DAY.isoformat(), "start": "18:00", **kw}, {**SRC, "at": at})
        e.notify_event(state, changes, ev, SRC)
        return ev["id"]

    def test_bells_for_everyone(self):
        """网页推送：不管自己只推哪些城市，每个城市的都整理出来；同一场只说一条，没城市的先等着。"""
        e = self.bell_engine()
        a = self.add(e, "甲演出", city="广州", venue="某某空间")
        b = self.add(e, "乙演出", venue="另一处")
        self.assertTrue(e.bells())
        self.assertEqual([(r["id"], r["c"]) for r in e.rung], [(a, ["广州"])])
        self.assertTrue(e.rung[0]["t"].startswith("新场次｜") and "广州 甲演出" in e.rung[0]["t"] and "某某空间" in e.rung[0]["b"])
        self.assertEqual([q["id"] for q in e.wave], [b])
        e.store.patch(b, city="上海")
        ev = next(x for x in e.store.events() if x["id"] == a)
        e.notify_event("updated", ["开演：18:00 → 18:30"], ev, SRC)
        e.notify_event("updated", ["状态：取消"], ev, SRC)
        self.assertTrue(e.bells())
        self.assertEqual({(r["id"], r["t"].split("｜")[0]) for r in e.rung[1:]}, {(a, "状态"), (b, "新场次")})
        self.assertIn("18:00 → 18:30", next(r["b"] for r in e.rung[1:] if r["id"] == a))
        self.assertEqual((len({r["n"] for r in e.rung}), e.wave), (3, []))
        for r in e.rung:
            r["n"] -= 31 * 60 * 1000
        self.assertFalse(e.bells())  # 半小时以前的不再发
        self.assertEqual(e.rung, [])

    def test_bells_before_sale(self):
        """开票前半小时提醒一次；存档里也带着，下次接着用。"""
        e = self.bell_engine()
        i = self.add(e, "丙演出", city="成都", sale_at=(now() + dt.timedelta(minutes=20)).isoformat(timespec="minutes"))
        e.wave = []
        self.assertTrue(e.bells())
        self.assertEqual([(r["id"], r["c"], r["s"], r["t"].split("｜")[1]) for r in e.rung], [(i, ["成都"], 1, "丙演出")])
        self.assertRegex(e.rung[0]["t"], r"^(19|20) 分钟后开票")
        e.bells()
        self.assertEqual(len(e.rung), 1)
        self.assertEqual([r["id"] for r in e.dump()["rung"]], [i])

    def test_one_bell_for_the_same_thing(self):
        """连演两天、分两个厅的同名演出，一起官宣、一起开票，各只响一次；别的城市的另说。"""
        e, sale = self.bell_engine(), (now() + dt.timedelta(minutes=20)).isoformat(timespec="minutes")
        ids = [self.add(e, "跨年之夜", city=c, venue=v, sale_at=sale, date=(DAY + dt.timedelta(days=d)).isoformat()) for c, v, d in (("上海", "某某空间", 0), ("上海", "某某空间", 1), ("北京", "另一处剧场", 5))]
        self.assertEqual(len(set(ids)), 3)
        e.bells()
        self.assertEqual(sorted((r["id"], r["c"][0], "s" in r) for r in e.rung), sorted([(ids[0], "上海", False), (ids[0], "上海", True), (ids[2], "北京", False), (ids[2], "北京", True)]))
        two = next(r["t"] for r in e.rung if r["id"] == ids[0] and "s" not in r)
        self.assertIn("、", two.split("｜")[1].split()[0])  # 两个日期都写上

    def test_bells_from_afar(self):
        """港澳台另外收来的：头一次收到的一批不响，之后新出现的才说。"""
        e = self.bell_engine()
        far = [{**BLANK, "id": 900001, "title": "台北的演出", "date": DAY.isoformat(), "city": "台北", "start": "18:00", "status": None, "sources": [{**SRC, "at": ""}]}]
        self.assertFalse(e.bells(far))
        more = [*far, {**far[0], "id": 800001, "title": "香港的演出", "city": "香港"}]
        self.assertTrue(e.bells(more))
        self.assertEqual([(r["id"], r["c"]) for r in e.rung], [(800001, ["香港"])])
        self.assertTrue(e.bells([*more, {**far[0], "id": 850001, "title": "高雄的演出", "city": "高雄"}]))
        self.assertEqual(e.rung.pop()["c"], ["台湾", "高雄"])
        self.assertTrue(e.rung[0]["t"].endswith("香港 香港的演出"))
        e.bells(more)
        self.assertEqual(len(e.rung), 1)

    def test_a_bell_follows_a_merged_show(self):
        e = self.bell_engine()
        i = self.add(e, "丁演出", city="广州")
        e._moved(i, 99, False)
        self.assertEqual([q["id"] for q in e.wave], [99])
        e._moved(99, 7, True)
        self.assertEqual(e.wave, [])  # 并进去的那场已经说过

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_the_page_and_its_worker_parse(self):
        """网页里的程序写坏一个字，整页就是空白。"""
        page = (cloud.WEB / "index.html").read_text("utf-8")
        code = re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)
        self.assertTrue(code)
        for i, x in enumerate([*code, (cloud.WEB / "sw.js").read_text("utf-8")]):
            f = self.dir / f"{i}.mjs"
            f.write_text(x, "utf-8")
            r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_what_the_page_works_out(self):
        r = subprocess.run(["node", str(Path(__file__).with_name("page.mjs"))], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual((r.returncode, r.stdout.split()[-1:]), (0, ["ok"]), r.stderr[-600:])

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_sending_bells(self):
        r = subprocess.run(["node", str(Path(__file__).with_name("ring.mjs"))], capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.split()[-1:]), (0, ["ok"]), r.stderr[-600:])

    def test_test_push(self):
        sent = []
        for more in ({}, {"EDGEONE": "t"}):  # 有自己的域名就点开自己的域名
            with mock.patch.dict(os.environ, {**ENV, **more}, clear=True), mock.patch("sys.argv", ["x", "--test"]), mock.patch("builtins.print"), \
                    mock.patch("urllib.request.urlopen", lambda r, timeout=0: sent.append(json.loads(r.data)) or mock.Mock()):
                cloud.main()
        self.assertEqual([(x["title"], x["url"]) for x in sent], [("推送测试", "https://someone.github.io/idol-radar/"), ("推送测试", "https://www.diouleida.com/")])
        self.assertIn("EDGEONE: ${{ secrets.EDGEONE_TOKEN && '1' }}", (Path(cloud.__file__).parents[1] / ".github/workflows/test.yml").read_text("utf-8"))
        with mock.patch.dict(os.environ, ENV, clear=True), mock.patch("sys.argv", ["x", "--test"]), mock.patch("urllib.request.urlopen", side_effect=OSError(f"bad {BARK}")), self.assertRaises(SystemExit) as no:
            cloud.main()
        self.assertNotIn(BARK, str(no.exception)); self.assertIn("推送失败", str(no.exception))

    def test_what_visitors_write_reaches_the_phone(self):
        """网页里写的反馈发到手机：收到了才删，没收到的重发；内容不进日志，也不进公开的存档。"""
        cfg = cloud.build_config({"BARK": f"https://api.day.app/{BARK}/"}, {}, "", "广州")
        e, sent, asked, fail = cloud.CloudEngine(cfg, Store(":memory:"), {}), [], [], []
        mail = [{"k": "say/1-a", "t": "日期写错了", "n": "设备 Android"}, {"k": "say/2-b", "t": "少了一场", "n": ""}]
        node = lambda how, done: asked.append(list(done)) or ("", json.dumps([m for m in mail if m["k"] not in done]))
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b", "GH_TOKEN": ""}), mock.patch.object(e, "node", side_effect=node), mock.patch("radar.engine.Engine.push", lambda s, title, body, *a: sent.append((title, body, a[-1])) or list(fail)), \
                mock.patch.object(e, "read_hits", side_effect=lambda age=60: dict(hits)), self.assertLogs("radar") as logs:
            hits = {0: 5, 1: 5}
            e.letters(); e.letters()
            self.assertEqual([x[:2] for x in sent], [("问题反馈", "日期写错了\n设备 Android"), ("问题反馈", "少了一场")])
            slot = {q["say"]: m["slot"] for m in e.sent for q in m["q"]}
            hits[slot["say/2-b"]] += 1  # 后一条收到了，前一条断网时丢了
            for m in e.sent:
                m["at"] -= 3600
            e.settle()
            for m in e.sent:
                m["lost"] -= 600
            e.settle()
            self.assertEqual((e.sent, e.heard, e.queue), ([], ["say/2-b"], []))
            e.letters()
            self.assertEqual((asked[-1], e.heard, [x[1][:5] for x in sent[2:]]), (["say/2-b"], [], ["日期写错了"]))
            hits = {}  # 没有回执可等的时候，发出去就算收到；没发成的下次再发
            e.sent, fail[:] = [], ["x"]
            e.letters()
            self.assertEqual(e.heard, [])
            fail.clear()
            e.letters()
            self.assertEqual(e.heard, ["say/1-a", "say/2-b"])
            e.heard, sent[:] = [], []  # 一下子来很多的，几封合成一条，太长的截短；连着两条发不出去就等下一次
            mail[:] = [{"k": f"say/{i}-c", "t": f"第{i}条" + "<" * 800, "n": "", "at": time.time() * 1000} for i in range(12)]
            with mock.patch.dict(os.environ, {"GH_TOKEN": "x"}):  # 回执这会儿读不到，刚写的先留着
                e.letters()
            self.assertEqual((sent, e.heard), ([], []))
            e.letters()
            self.assertEqual(([x[0] for x in sent], len(e.heard)), (["问题反馈"] * 5, 5))  # 每条都装不下，一次最多五条，剩下的等下一次
            self.assertTrue(all(len(x[1].encode()) + 5 * x[1].count("<") < 3700 for x in sent), [len(x[1]) for x in sent])
            e.heard, sent[:] = [], []
            mail[:] = [{"k": f"say/{i}-d", "t": f"第{i}条" + "字" * 300, "n": f"设备 {i}", "at": time.time() * 1000} for i in range(6)]
            e.letters()
            self.assertEqual(([x[0] for x in sent], len(e.heard)), (["问题反馈（3 条）", "问题反馈（3 条）"], 6))
            self.assertTrue(all(any(m["t"] in x[1] and m["n"] in x[1] for x in sent) for m in mail))  # 合成一条的，一个字都不少
            e.heard, sent[:], fail[:] = [], [], ["x"]
            e.letters()
            self.assertEqual((len(sent), e.heard), (2, []))
        out = json.dumps(e.dump(), ensure_ascii=False) + "".join(logs.output)
        self.assertFalse([x for x in ("日期写错了", "少了一场", "abc") if x in out], out)

    def test_only_guangzhou(self):
        (self.dir / "cities.txt").write_text("# 说明\n广州市\n", "utf-8")
        self.run_once(ANON)
        nowhere = {"uid": "9020801408", "author": "某外地主催"}
        self.posts += [self.other("冬日公演", 11, city_hint="上海"), self.other("春日公演", 12, city_hint="广州")]
        self.run_once(ANON)  # Secrets 里写着上海，以 cities.txt 为准
        self.assertEqual((len(self.pushed), "春日公演" in self.pushed[1]), (2, True), self.pushed)
        self.posts.append({**self.other("夏日公演", 13, city_hint=None), **nowhere})
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 2)  # 不知道在哪，先不推
        self.posts.append({**self.other("夏日公演", 13, city_hint="广州"), **nowhere, "id": "wb:14", "url": "https://weibo.com/2/x"})
        self.run_once(ANON)
        self.assertEqual((len(self.pushed), "夏日公演" in self.pushed[2]), (3, True))  # 认出是广州，补推
        self.posts.append(self.other("秋日公演", 15, city_hint=None))
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), 4)  # 没写城市，但主催眠梦莉丝在广州

    def test_showstart_listing_is_pushed_with_link_and_number(self):
        (self.dir / "cities.txt").write_text("广州")
        self.run_once(ANON)
        two = [self.other("冬日公演", 41, city_hint="广州"), self.other("春日公演", 42, city_hint="广州")]
        self.posts += two
        self.run_once(ANON)
        start = len(self.pushed)
        ev = {e["title"]: e for e in Store(str(self.dir / "state/radar.db")).events()}
        item = lambda n, title: {"id": f"ss:{n}", "url": f"https://www.showstart.com/event/{n}", "title": title, "date": ev[title]["date"],
                                 "start": ev[title]["start"], "city": "广州", "venue": "MAO", "price": 98, "lineup": []}
        self.listed = [item(319008, "冬日公演"), item(319009, "春日公演"), {**item(5, "冬日公演"), "title": "交响音乐会", "id": "ss:5", "url": "https://www.showstart.com/event/5"}]
        self.run_once(ANON)
        self.assertEqual(sorted(t.split("｜")[0] for t in self.pushed[start:]), ["秀动上架"] * 2)  # 一场一条
        self.assertEqual(sorted(self.copied[start:]), ["319008", "319009"])
        body, url = self.bodies[start]
        self.assertIn(self.copied[start], body)
        self.assertEqual(url, "https://4v0q.t4m.cn/" + self.copied[start])  # 直接进 App
        rows = json.loads((self.dir / "site/state.json").read_text("utf-8"))["events"]
        self.assertEqual({e["app"] for e in rows if e["app"]}, {"https://4v0q.t4m.cn/319008", "https://4v0q.t4m.cn/319009"})
        self.assertEqual(sorted(sum(self.asked, [])), ["319008", "319009"])  # 每场只取一次
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), start + 2)  # 只响一次

    def test_page_and_data_carry_the_same_version(self):
        self.run_once(ANON)
        ver = json.loads((self.dir / "site/state.json").read_text("utf-8"))["ver"]
        self.assertIn(f'data-ver="{ver}"', (self.dir / "site/index.html").read_text("utf-8"))

    def test_a_show_that_runs_past_midnight_stays_on_the_page(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        for title, end in (("跨年公演", "24:50"), ("昼公演", "18:00"), ("没写散场的公演", None)):
            e.store.upsert({**BLANK, "title": title, "date": "2026-12-31", "start": "14:00", "end": end}, {**SRC, "url": f"https://weibo.com/1/{title}"})
        e.store.upsert({**BLANK, "title": "元旦公演", "date": "2027-01-01"}, SRC)
        for name, uid, n in (("常出现的主办", "1", 2), ("只见过一回的", "2", 1)):
            for _ in range(n):
                e.store.suggest(name, uid)

        def page(at):
            with mock.patch.object(cloud, "now", return_value=at), mock.patch("radar.store.now", return_value=at):
                cloud.publish(e, self.dir / "site", "someone/idol-radar")
            return json.loads((self.dir / "site/state.json").read_text("utf-8"))
        first = page(dt.datetime(2027, 1, 1, 0, 20))
        self.assertEqual([x["title"] for x in first["events"]], ["跨年公演", "元旦公演"])
        self.assertEqual([x["title"] for x in page(dt.datetime(2027, 1, 1, 2, 49))["events"]], ["跨年公演", "元旦公演"])  # 演完了还有终特
        self.assertEqual([x["title"] for x in page(dt.datetime(2027, 1, 1, 2, 51))["events"]], ["元旦公演"])
        self.assertEqual([c["name"] for c in first["candidates"]], ["常出现的主办"])

    def test_open_app_page_is_used_until_direct_links_arrive(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        ev = {"ticket_url": "https://www.showstart.com/event/7", "sources": []}
        with mock.patch.object(e.store, "events", return_value=[ev]), mock.patch.object(sources, "app_links", side_effect=OSError) as ask, self.assertLogs("radar"):
            e.link_apps()
            e.link_apps()
        self.assertEqual(ask.call_count, 1)
        self.assertIn("/openApp?target=", e.ticket_link(ev))

    def test_direct_links_are_renewed_before_they_die(self):
        """直达链接过几天就失效，点开只到秀动首页：放了四天的每轮都重新取，没确认过的不用。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        ev = {"ticket_url": "https://www.showstart.com/event/319116", "sources": []}
        t = dt.datetime(2026, 12, 28, 14, 0)
        link = lambda at, d=1: f"https://4v0q.t4m.cn/{d}{int((at - dt.datetime(2017, 3, 1)).total_seconds() * 1000) << 22}?mobDownload=x"
        old, new = link(t - dt.timedelta(days=8)), link(t)
        self.assertEqual(sources.app_made(new), t)
        self.assertEqual(sources.app_made("https://4v0q.t4m.cn/11297712162349879296?m").date(), dt.date(2026, 12, 20))
        e.store.meta("app:319116", old)  # 以前存下的，不知道什么时候取的
        self.assertIn("/openApp?target=", e.ticket_link(ev))
        with mock.patch.object(e.store, "events", return_value=[ev]), mock.patch.object(sources, "app_links") as ask:
            def step(when, answer=None):
                ask.reset_mock(); ask.side_effect = lambda ids: {i: answer for i in ids}
                with mock.patch.object(cloud, "now", lambda: when), mock.patch.object(engine, "now", lambda: when):
                    e.link_apps()
                    return ask.call_count, e.ticket_link(ev)
            hour = dt.timedelta(hours=1)
            self.assertEqual(step(t, new), (1, new))
            self.assertEqual(step(t + 5 * hour, new), (0, new))
            self.assertEqual(step(t + 13 * hour, new), (1, new))
            self.assertEqual(step(t + 100 * hour, new), (1, new))
            self.assertEqual(step(t + 100.05 * hour, new), (0, new))  # 同一轮里不重复问
            self.assertEqual(step(t + 100.2 * hour, new), (1, new))
            last = link(t + 169 * hour)
            self.assertEqual(step(t + 169 * hour, last), (1, last))
            with mock.patch.object(cloud, "now", lambda: t + 260 * hour), mock.patch.object(engine, "now", lambda: t + 260 * hour), self.assertLogs("radar"):
                ask.side_effect = OSError
                e.link_apps()
                self.assertIn("/openApp?target=", e.ticket_link(ev))

    def test_venue_spot_is_read_from_the_ticket_page(self):
        page = ('<p>场地： <a href="/venue/1">广州 广州音乐唐人馆livehouse</a></p><p>地址：广州市荔湾区某某路1号 <span>查看地图</span></p>'
                'site:{userType:3,name:"x",longitude:113.259313,latitude:23.094799,cityName:"广州"}')
        lat, lng, *rest = sources.parse_showstart_spot(page)
        self.assertEqual(rest, ["广州音乐唐人馆livehouse", "广州市荔湾区某某路1号", "广州"])
        self.assertTrue(abs(lat - 23.0887) < 2e-4 and abs(lng - 113.2528) < 2e-4)  # 百度系换成国内通用的
        self.assertEqual(sources.parse_showstart_spot("<p>场地： <a>广州 某处</a></p>site:{longitude:a,latitude:b}"), [])

    def test_the_same_venue_shares_one_spot(self):
        store = Store(":memory:")
        for sid, spot in {"1": [23.0917, 113.2913, "MAO Livehouse广州中大店（二号馆）", "广州市海珠区新港西路82号中大门", "广州"],
                          "2": [23.0887, 113.2528, "MAO Livehouse广州（太古仓店）", "广州市海珠区革新路124号", "广州"],
                          "3": [31.2352, 121.4735, "聚一场", "上海市黄浦区南京西路2-68号", "上海"], "4": [31.2184, 121.4210, "聚一场", "上海市长宁区长宁路823号", "上海"], "5": []}.items():
            store.meta(f"spot:{sid}", json.dumps(spot))
        where = cloud.Places(store)
        of = lambda venue, city="广州", url=None: where.of({"venue": venue, "city": city, "ticket_url": url, "sources": []})
        self.assertEqual(of("随便", url="https://www.showstart.com/event/2")[:2], [23.0887, 113.2528])
        self.assertEqual(of("中大Mao LiveHouse(1号馆)")[2], "MAO Livehouse广州中大店（二号馆）")
        store.meta("spot:6", json.dumps([23.0918, 113.2919, "MAO Livehouse广州中大店（一号馆）", "广州市海珠区新港西路82号中大门", "广州"]))
        near = cloud.Places(store).of
        self.assertEqual([near({"venue": v, "city": "广州", "sources": []})[2][-4:] for v in ("MAO LIVE HOUSE 广州中大一号馆", "中大Mao LiveHouse(2号馆)", "中大Mao LiveHouse")], ["一号馆）", "二号馆）", "二号馆）"])
        self.assertEqual(of("海珠区新港西路 82 号某层")[2:], ["", "广州市海珠区新港西路82号中大门"])
        self.assertEqual(of("中大Mao LiveHouse(广州市海珠区某某城3层)")[:2], of("中大Mao LiveHouse")[:2])  # 带着地址也是同一家
        self.assertNotEqual(cloud.Places.key("某某LIVE(甲乙路店)"), cloud.Places.key("某某LIVE(丙丁路店)"))
        self.assertIsNone(of("MAO Livehouse"))  # 哪家店没写明
        self.assertIsNone(of("聚一场", "上海"))  # 两家分店，分不清
        self.assertIsNone(of("中大Mao LiveHouse", "上海"))
        self.assertIsNone(of(None))

    def test_a_hall_lends_its_place(self):
        """没有票页的场地：别场的地址里写着它，或者秀动上有同一家的别的演出。"""
        store = Store(":memory:")
        store.meta("spot:1", json.dumps([31.2352, 121.4736, "聚一场IDOL 南京西路新世界店", "上海市黄浦区南京西路2-68号 新世界12楼聚一场8号馆", "上海"]))
        store.meta("spot:2", json.dumps([31.2184, 121.421, "聚一场IDOL 中山公园又又中心店", "上海市长宁区长宁路823号又又中心B1聚一场 5号馆", "上海"]))
        store.meta("spot:3", json.dumps([28.2254, 112.9599, "RIFF LIVE", "湖南省长沙市岳麓区保利时光汇5F(达丰空间保利店旁)", "长沙"]))
        of = lambda venue, city: (cloud.Places(store).of({"venue": venue, "city": city, "sources": []}) or [0])[0]
        self.assertEqual([of("上海・聚一場8號館", "上海"), of("上海 · 聚一场5号馆 (又又中心)", "上海"), of("聚一场", "上海"), of("达丰空间(保利店)& RIFF LIVE(长沙市某某区)", "长沙")], [31.2352, 31.2184, 0, 28.2254])
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), store, {})
        rows = [{"city": c, "venue": v, "sources": []} for c, v in (("北京", "某驿"), ("北京", "某驿"), ("南京", "南京市雨花台区楚翘城1701 Live House"), ("广州", "某喵 LIVE"), ("上海", "聚一场8号馆"))]
        listing = [{"id": f"ss:{i}", "city": c, "venue": v} for i, c, v in ((7, "北京", "某驿Space（甲乙店）"), (8, "上海", "某驿"), (9, "南京", "1701 Live House"), (10, "南京", "1701 Egg Bar 蛋吧"), (11, "广州", "某喵LIVE（甲店）"), (12, "广州", "某喵LIVE（乙店）"))]
        at = {"7": 39.92, "9": 31.97, "10": 35.0, "11": 23.0, "12": 23.2}
        with mock.patch.object(store, "events", return_value=rows), mock.patch.object(sources, "showstart_search", return_value=listing) as ask, mock.patch.object(e, "_sleep"), \
                mock.patch.object(sources, "showstart_page", side_effect=lambda i: ([at[i], 113.0, "场", "址", "城"], {})):
            e.halls()
            self.assertEqual([of("某驿", "北京"), of("南京市雨花台区楚翘城1701 Live House", "南京"), of("某喵 LIVE", "广州")], [39.92, 31.97, 0])  # 两家分店，分不清
            n = ask.call_count
            e.halls()
        self.assertEqual((n, ask.call_count), (3, 3))  # 一个场地查一次

    def test_a_short_name_finds_the_hall_on_the_map(self):
        """帖子只写「聚8场」：换成场馆的名字再找，地图上有。"""
        store = Store(":memory:")
        store.meta("spot:1", json.dumps([31.2352, 121.4736, "聚一场IDOL 某某路新世界店", "上海市黄浦区某某路2-68号 新世界12楼聚一场8号馆", "上海"]))
        store.meta("spot:2", json.dumps([31.2184, 121.421, "聚一场IDOL 某某公园又又中心店", "上海市长宁区某某路823号又又中心B1聚一场 5号馆", "上海"]))
        of = lambda venue: (cloud.Places(store).of({"venue": venue, "city": "上海", "sources": []}) or [0])[0]
        self.assertEqual([of("聚8场"), of("新世界城12F聚8场"), of("聚5场"), of("聚一场")], [31.2352, 31.2352, 31.2184, 0])

    def test_the_address_from_the_posts(self):
        """地图上没有的场馆，两个号写的地址对得上，就写在后面；只有一个号写过、互相对不上的不写。"""
        def shown(*venues, trip=""):
            store = Store(":memory:"); e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), store, {}); e.no_app = True; day = (now() + dt.timedelta(days=9)).date()
            row = lambda i, v, d: store.upsert({"title": f"某某{'甲乙丙丁'[i]}之夜", "day": None, "date": d.isoformat(), "city": "厦门", "start": None, "open": None, "venue": v, "prices": [], "lineup": [f"{'甲乙丙丁'[i]}团"], "tags": []}, {"kind": "主催", "author": f"主催{i}", "url": f"https://weibo.com/{i}/R{i}", "at": "", "delay": 0})
            for i, v in enumerate(venues):
                row(i, v, day - dt.timedelta(days=30 + i))
            if trip:
                store.meta("trip:9", json.dumps({"name": "抹茶", "days": {day.isoformat(): ["厦门", "E-FIVE BOX", "u", ""]}, "what": {day.isoformat(): trip}}))
            row(3, "E-FIVE BOX", day)
            with tempfile.TemporaryDirectory() as d:
                cloud.publish(e, Path(d) / "home", "")
                return next(x["venue"] for x in json.loads((Path(d) / "home/state.json").read_text("utf-8"))["events"] if x["date"] == day.isoformat())
        far = "某省某市某区瑞景商业广场2楼 (Efive-BOX)"
        self.assertEqual(shown(far, trip="活动地点:瑞景商业广场2楼 E-FIVE"), "E-FIVE BOX（瑞景商业广场2楼）")
        self.assertEqual(shown(far, far), "E-FIVE BOX（某省某市某区瑞景商业广场2楼）")
        for had in ((far,), (far, "某市某某路9号3楼 E-FIVE"), ("厦门 E-FIVE", "E-FIVE BOX")):
            self.assertEqual(shown(*had), "E-FIVE BOX", had)

    def test_the_page_says_which_hall(self):
        """各团行程占的位：网页上写明是哪个馆，地图也找那个馆；没写明的只写场馆名。"""
        e = {"title": "MAO Livehouse 拼盘演出（名字待公布）", "venue": "MAO Livehouse", "wing": "中大二号馆"}
        self.assertEqual((cloud.placed(e)["title"], cloud.placed(e)["venue"]), ("MAO Livehouse 中大二号馆 拼盘演出（名字待公布）", "MAO Livehouse 中大二号馆"))
        for x in ({**e, "wing": ""}, {k: v for k, v in e.items() if k != "wing"}, {**e, "venue": None}, {**e, "venue": "MAO Livehouse 中大二号馆"}):
            self.assertEqual(cloud.placed(x), x)

    def test_the_day_is_only_on_the_poster(self):
        """主催的正文写了几点、在哪、有谁，没写哪天：海报读出一个日子就补上；图上有好几个日子的不猜。"""
        text = "新年派对2.0堂堂来袭~\n派对时间:18:00入场 18:10开场\n派对地点:梓驿Space(朝阳门店)\n派对嘉宾:@甲团Alpha @乙团Beta @丙团Gamma @丁团Delta"
        day = (now() + dt.timedelta(days=4)).date()
        for others, want in (([], [(day.isoformat(), "北京", "18:10")]), ([[day.month % 12 + 1, 9]], [])):
            store = Store(":memory:"); e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), store, {})
            p = post(text=text, author="星焰工厂", uid="9", id="wb:77:0", url="https://weibo.com/9/Ry2", at=now(), pics=["006poster"])
            wb = mock.Mock(**{"original.return_value": dict(p), "comments.return_value": []})
            e.ingest_post(p, "主催"); e.posters()
            self.assertEqual((store.events(), list(json.loads(store.meta("undated"))), "006poster" in json.loads(store.meta("loose"))), ([], ["Ry2"], True))
            store.meta("pic:006poster", json.dumps({"v": READER, "dates": [[day.month, day.day], *others], "size": [9, 9], "text": []})); e.posters()
            with mock.patch.object(engine, "LEADS", []), mock.patch.object(e, "_rest"):
                for _, u, k in e.to_visit():
                    e.visit(wb, u, k)
            self.assertEqual([(x["date"], x["city"], x["start"]) for x in store.events("")], want)

    def test_spots_are_read_once(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        rows = [{"city": c, "date": "2026-12-26", "ticket_url": f"https://www.showstart.com/event/{i}", "sources": []} for i, c in ((7, "上海"), (8, "广州"), (8, "广州"))]
        with mock.patch.object(e.store, "events", return_value=rows), mock.patch.object(sources, "showstart_page", return_value=([], {"tiers": []})) as ask, mock.patch.object(e, "_sleep"):
            e.locate()
            e.locate()
            self.assertEqual([c.args[0] for c in ask.call_args_list], ["8", "7"])
            e.store.meta("sale:7", '{"at": "2026-01-01"}'); e.store.meta("sale:6", "{}")
            e.locate()  # 第二天再看一次；已经没有的场次不留
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["8", "7", "7"])
        self.assertEqual(sorted(e.store.meta_keys("sale:")), ["sale:7", "sale:8"])

    def test_one_broken_ticket_page_does_not_hold_up_the_rest(self):
        """一张票页一直打不开：先看别的，过一小时再试它。连着三张都打不开才算秀动出了问题。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        rows, asked, down = [{"city": "广州", "date": "2027-01-09", "ticket_url": f"https://www.showstart.com/event/{i}", "sources": []} for i in range(30, 36)], [], {"30"}

        def page(sid):
            asked.append(sid)
            if sid in down:
                raise cloud.urllib.error.HTTPError(sid, 500, "", {}, None)
            return [], {"tiers": []}
        with mock.patch.object(e.store, "events", return_value=rows), mock.patch.object(sources, "showstart_page", side_effect=page), mock.patch.object(e, "_sleep"):
            e.locate(); e.locate()
            self.assertEqual(asked, ["30", "31", "32", "33", "34", "35"])
            with mock.patch.object(cloud, "now", lambda: now() + dt.timedelta(minutes=70)):
                e.locate()
            self.assertEqual(asked[6:], ["30"])
            e.store.drop_meta(e.store.meta_keys("sale:")); down.update(map(str, range(30, 36)))
            with self.assertRaises(OSError):
                e.locate()
            self.assertEqual(len(asked), 10)

    def test_the_ticket_page_is_read_again_when_the_sale_moves(self):
        """主催改了开票时间、快要开票的时候，票页马上重看一次，提醒按新的时间响。"""
        t, day = now(), (now() + dt.timedelta(days=5)).date().isoformat()
        at = lambda h: (t + dt.timedelta(hours=h)).isoformat()[:16]
        e, sale, asked = self.bell_engine(), {"tiers": [], "from": [["预售票", at(4), 88]], "day": day[5:], "a": 720, "b": 900}, []
        i = self.add(e, "某某偶像日 Vol.9", city="广州", date=day, start="12:00", ticket_url="https://www.showstart.com/event/7", sale_at=at(4))
        sold = lambda: cloud.next_sale(next(x for x in e.store.events() if x["id"] == i))[0]
        with mock.patch.object(sources, "showstart_page", side_effect=lambda s: asked.append(s) or ([], sale)), mock.patch.object(e, "_sleep"):
            e.locate(); e.locate()
            self.assertEqual((len(asked), sold()), (1, at(4)))
            sale["from"] = [["预售票", at(6), 88]]; e.store.patch(i, sale_at=at(6))
            e.locate(); e.locate()
            self.assertEqual((len(asked), sold()), (2, at(6)))
            with mock.patch.object(cloud, "now", lambda: now() + dt.timedelta(hours=4.8)):  # 离开票一个多小时
                e.locate(); e.locate()
            self.assertEqual(len(asked), 3)

    def test_which_day_it_is(self):
        """一条帖子公布的连着两天、名字一样：标上第几天。漫展里的、只是占位的、隔着一周的不数；帖子自己写了的照旧。"""
        run = lambda title, *days, city="上海", kind="主催", **kw: [{"id": int(d.replace("-", "")), "title": title, "city": city, "date": d, "sources": [{"kind": kind, "url": "u1"}], **kw} for d in days]
        self.assertEqual(cloud.nth(run("甲乙 POP Vol.11", "2027-01-02", "2027-01-03")), {20270102: "DAY1", 20270103: "DAY2"})
        self.assertEqual(cloud.nth(run("甲乙 POP Vol.11", "2026-12-31", "2027-01-01", "2027-01-02")), {20261231: "DAY1", 20270101: "DAY2", 20270102: "DAY3"})
        for same in (run("甲乙 POP", "2027-01-02", "2027-01-09"), run("甲乙 POP", "2027-01-02"), run("某某动漫游戏嘉年华 地下偶像", "2027-01-02", "2027-01-03"), run("上海 拼盘演出（名字待公布）", "2027-01-02", "2027-01-03"),
                     run("甲乙 POP DAY1", "2027-01-02", "2027-01-03"), run("甲乙 POP", "2027-01-02", "2027-01-03", day="DAY1"), run("甲乙 POP", "2027-01-02", "2027-01-03", kind="团体"), run("甲乙 POP", "2027-01-02") + run("甲乙 POP", "2027-01-03", city="北京")):
            self.assertEqual(cloud.nth(same), {}, same[0]["title"])

    def test_two_days_named_in_one_list(self):
        """主催一条帖子写了两天、名单合在一起：两天的时间表都有了，只在第二天上台的，第一天不列。"""
        ev = lambda i, day, on, names: {"id": i, "date": f"2027-01-0{day}", "lineup": [*names], "tt": [{"rows": [{"n": n, "a": k, "b": k + 1} for k, n in enumerate(on)]}] if on else [], "sources": [{"kind": "微博", "url": "https://weibo.com/1/R"}]}
        for on, want in (("甲乙丙丁戊", "甲乙丙丁戊庚"), ((), "甲乙丙丁戊己庚")):  # 庚：两天的表上都没有，不动她
            days = [ev(1, 1, on, "甲乙丙丁戊己庚"), ev(2, 2, "甲乙丙丁戊己", "甲乙丙丁戊己庚")]
            cloud.by_day(days)
            self.assertEqual(["".join(e["lineup"]) for e in days], [want, "甲乙丙丁戊己庚"])
        days = [ev(1, 1, "甲乙丙丁戊", "甲乙丙丁戊庚"), ev(2, 2, "甲乙丙丁戊己", "甲乙丙丁戊己")]
        cloud.by_day(days)
        self.assertEqual(["".join(e["lineup"]) for e in days], ["甲乙丙丁戊庚", "甲乙丙丁戊己"])  # 分开写的名单照原样

    def test_a_source_only_for_the_page_is_quiet_for_a_day(self):
        e = cloud.CloudEngine(cloud.build_config({"BARK": BARK}, {}, "", "广州"), Store(":memory:"), {})
        book = mock.Mock(bad="", refresh=mock.Mock(return_value=3))
        e._guard("香港场次", lambda: e._far(book))
        self.assertEqual((e.health["香港场次"]["ok"], e.health["香港场次"]["n"]), (True, 3))
        book.bad = "TimeoutError"
        for _ in range(6):
            e._guard("香港场次", lambda: e._far(book))
        self.assertEqual((e.health["香港场次"]["fails"], e.down), (6, []))
        e.health["香港场次"]["last_ok"] = (now() - dt.timedelta(days=2)).isoformat()
        e._guard("香港场次", lambda: e._far(book)); e._guard("香港场次", lambda: e._far(book))
        self.assertEqual(e.down, ["香港场次"])
        e.down, desk = [], mock.Mock(shopped=mock.Mock(side_effect=OSError("HTTP 503")))
        for _ in range(9):
            e._guard(cloud.SHOP, desk.shopped)
        self.assertEqual(e.down, [])  # 从来没读成过的，也等一整天
        e.health[cloud.SHOP]["since"] = (now() - dt.timedelta(days=2)).isoformat()
        e._guard(cloud.SHOP, desk.shopped)
        self.assertEqual((e.down, cloud.SHOP.startswith(cloud.PRIVATE)), ([cloud.SHOP], True))

    def test_poster_from_the_ticket_page(self):
        """帖子里没有海报的，封面用秀动页上的那张。"""
        page = r'<script>({detail:{title:"某\"公演\"",poster:"https:\u002F\u002Fs2.showstart.com\u002Fimg\u002F2026\u002Fa_1.0x0.jpg",site:{poster:"https:\u002F\u002Fs2.showstart.com\u002Fb.png"}}})</script>'
        art = sources.parse_showstart_art(page)
        self.assertEqual((art, sources.parse_showstart_art("<p>页面不存在</p>")), ("https://s2.showstart.com/img/2026/a_1.0x0.jpg", ""))
        e, day = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}), (cloud.now() + cloud.dt.timedelta(days=3)).date().isoformat()
        for i in (7, 8):
            e.store.upsert({"title": f"公演{i}", "day": None, "date": day, "city": "广州", "start": None, "open": None, "venue": None, "prices": [], "lineup": [], "tags": [], "ticket_url": f"https://www.showstart.com/event/{i}"},
                           {"kind": "秀动", "author": "秀动", "url": f"https://www.showstart.com/event/{i}", "at": cloud.now().isoformat(), "delay": 0})
        with mock.patch.object(sources, "showstart_page", side_effect=lambda s: ([], {"tiers": [], "art": art if s == "7" else ""})), mock.patch.object(e, "_sleep"):
            e.locate()
        shelf, got = cloud.Pics(e.store, self.dir / "pp"), []
        with mock.patch("radar.tw.http", lambda u, *a, **k: got.append(u) or (None, b"\xff\xd8\xff...")):
            cloud.Hub(e.store, shelf.dir).posters()
        self.assertEqual(sorted(got), [f"{art}?imageMogr2/thumbnail/{n}x" for n in (1280, 640)])
        cloud.publish(e, self.dir / "home", "", [], shelf)
        a, b = sorted(json.loads((self.dir / "home" / "state.json").read_text("utf-8"))["events"], key=lambda x: x["title"])
        self.assertEqual((a["big"], (self.dir / "home" / "p" / f"{a['pic']}.jpg").exists(), "pic" in b), (1, True, False))
        x = next(x for x in e.store.events() if x["title"] == a["title"]); y, m, d = day.split("-")  # 封面上写着几点的，也读
        self.assertEqual((shelf.front(x), [p for p in shelf.unread(False) if p.startswith("t_")]), (a["pic"], [a["pic"]]))
        e.store.meta(f"pic:{a['pic']}", json.dumps({"v": READER, "size": [1000, 1500], "rows": [[[50, 50 * i, 400, 50 * i + 30], w, 0.99] for i, w in enumerate((a["title"], f"{y}.{int(m)}.{int(d)}", "10:35入场10:45开场"), 1)]}, ensure_ascii=False))
        shelf.tidy(); self.assertTrue(e.store.meta(f"pic:{a['pic']}")); self.assertEqual([p for p in shelf.unread(False) if p.startswith("t_")], [])
        got = shelf.dress(x, e.store.events(), []); self.assertEqual((got["open"], got["start"]), ("10:35", "10:45"))
        self.assertEqual(shelf.dress({**x, "start": "10:45"}, e.store.events(), [])["open"], "10:35")  # 秀动写了 10:45 开演：跟海报一样，把入场补上
        self.assertEqual([shelf.dress({**x, **other}, e.store.events(), []).get("open") for other in ({"start": "18:00"}, {"start": "10:45", "date": (cloud.dt.date.fromisoformat(day) + cloud.dt.timedelta(days=1)).isoformat()})], [None, None])  # 时间或日子对不上的不补

    def test_each_ticket_has_its_own_sale_time(self):
        """无料票已经能领、VIP 票明晚才开：页面和提醒都写明是哪一种。重复的值在页面里提成了参数。"""
        day, soon = (now() + dt.timedelta(days=3)).date(), now() + dt.timedelta(minutes=9)
        page = (f'<p>演出时间：{day:%m月%d日} 22:00-{day:%m月%d日} 23:59</p><span>￥0.01 无料票</span><span>￥277 VIP</span><span>￥88 当日票</span>'
                '<script>window.__NUXT__=(function(a,b,c){return {data:[{detail:{tickets:[{id:"x1",ticketName:b,startTime:"2026-01-01 00:00:00",endTime:c,instruction:b,status:a,sellPriceStr:"0.01",originalPriceStr:"77"},'
                f'{{id:"x2",ticketName:"VIP",startTime:"{soon:%Y-%m-%d %H:%M}:00",endTime:c,instruction:"（含,团T）",status:a,sellPriceStr:"277",originalPriceStr:"277"}},'
                f'{{id:"x3",ticketName:"当日票",startTime:"{day} 00:00:00",endTime:c,instruction:"",status:a,sellPriceStr:"88",originalPriceStr:"88"}},'
                '{id:"x4",ticketName:"摄影票",startTime:c,endTime:c,instruction:"",status:a,sellPriceStr:"8",originalPriceStr:"8"}]}}]}}(0,"无料票","2027-01-01 00:00:00"));</script>')
        sale = sources.parse_showstart_sale(page)
        self.assertEqual(sale["from"], [["无料票", "2026-01-01T00:00", 0.01], ["VIP票", f"{soon:%Y-%m-%dT%H:%M}", 277], ["当日票", f"{day}T00:00", 88]])
        e = self.bell_engine(); e.push = mock.Mock(return_value=[])
        i = self.add(e, "夏至 主催演出（名字待公布）", city="上海", date=day.isoformat(), start="22:00", ticket_url="https://www.showstart.com/event/7", prices=[{"name": "VIP特典票", "price": 277}])
        with mock.patch.object(sources, "showstart_page", return_value=([], sale)), mock.patch.object(e, "_sleep"):
            e.locate()
        self.assertEqual([n for n, _ in next(x for x in e.store.events() if x["id"] == i)["tix"]], ["无料票", "VIP特典票", "当日票"])  # 主催写的名字留着
        e.wave = []; e.bells(); e.remind_sales()
        self.assertIn("VIP特典票开票", e.rung[0]["b"])
        self.assertIn(f"VIP特典票 {soon:%H:%M} 开票", e.push.call_args.args[1])
        cloud.publish(e, self.dir / "home", "", [])
        ev = next(x for x in json.loads((self.dir / "home" / "state.json").read_text("utf-8"))["events"] if x["id"] == i)
        self.assertEqual((ev["title"], ev["sale_at"], ev["tix"], ev["ing"]), ("夏至 主催演出", f"{soon:%Y-%m-%dT%H:%M}", [[f"{soon:%Y-%m-%dT%H:%M}", ["VIP特典票"]]], 1))
        gone = f"{now() - dt.timedelta(days=1):%Y-%m-%dT%H:%M}"
        for tix, want in (([["甲票", ev["sale_at"]], ["乙票", ev["sale_at"]]], (ev["sale_at"], [], False)), ([["甲票", gone]], (gone, [], True)), ([["现场票", f"{day}T10:00"]], (gone, [], False))):
            self.assertEqual(store.opens({"date": day.isoformat(), "sale_at": gone, "tix": tix, "sources": []}), want)
        self.assertEqual(store.next_sale({"date": day.isoformat(), "sale_at": ev["sale_at"], "sources": [{"for": [ev["sale_at"], "VIP票"]}]}), (ev["sale_at"], ["VIP票"]))

    def test_ticket_page_fills_in_tiers_and_closing_time(self):
        page = lambda when, *tiers: f'<p>演出时间：<!-- -->{when}</p><div class="buy">' + "".join(f"<button><span>￥{t}</span></button>" for t in tiers) + "</div>"
        sale = sources.parse_showstart_sale(page("12月26日 18:30-12月27日 00:10", "0 普通票（免费预约）", "128 VIP", "0.01 摄影票", "298 SVIP票【严禁未成年人购票】"))
        self.assertEqual(sale, {"day": "12-26", "a": 1110, "b": 1450, "tiers": [["普通票", 0], ["VIP票", 128], ["SVIP票", 298]]})
        self.assertEqual(sources.parse_showstart_sale(page("12月26日 10:00-12月28日 22:00", "68 预售票"))["b"], 0)  # 连着几天的，看不出哪天几点散场
        self.assertEqual(sources.parse_showstart_sale("<p>页面不存在</p>"), {"tiers": []})
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        def add(title, date, start, prices, sid="7"):
            return e.store.upsert({"title": title, "day": None, "date": date, "city": "广州", "start": start, "open": None, "venue": None, "prices": [{"name": n, "price": p} for n, p in prices],
                                   "lineup": [], "tags": [], "ticket_url": f"https://www.showstart.com/event/{sid}"}, {"kind": "主催", "author": title, "url": f"u{title}", "at": "", "delay": 0})[2]["id"]
        noon, night = add("午场公演", "2099-12-26", "13:40", [("预售票", 88)]), add("假面之夜", "2099-12-26", "18:30", [])
        low, own, far = (add(t, f"2099-12-{d}", "12:00", p, "8") for t, d, p in (("甲祭", 27, [("起售价", 48)]), ("乙祭", 27, [("早鸟", 48), ("预售", 68)]), ("丙祭", 28, [("起售价", 48)])))
        two = {"day": "12-27", "a": 720, "b": 1080, "tiers": [["早鸟票", 48], ["预售票", 68], ["现场票", 78]]}
        with mock.patch.object(sources, "showstart_page", side_effect=lambda s: ([], sale if s == "7" else two)), mock.patch.object(e, "_sleep"):
            e.locate()
        ev = {x["id"]: x for x in e.store.events()}
        self.assertEqual((ev[noon]["prices"], ev[noon].get("fin")), ([{"name": "预售票", "price": 88}], None))  # 一个链接卖两场，票务页写的是晚场
        self.assertEqual(([p["price"] for p in ev[night]["prices"]], ev[night]["tags"], ev[night]["fin"]), ([128, 298], ["免费"], 1450))
        self.assertEqual([p["price"] for p in ev[low]["prices"]], [48, 68, 78])
        self.assertEqual([p["name"] for p in ev[own]["prices"]], ["早鸟", "预售", "现场票"])  # 主催写的名字留着，只补缺的
        self.assertEqual((ev[far]["prices"], ev[far].get("fin")), ([{"name": "起售价", "price": 48}], None))
        for tiers, want in (([["普通票", 9.9]], []), ([["无料票", 0.01], ["VIP票", 128]], ["免费"]), ([["VIP票", 128]], ["免费"])):  # 起先写的无料，后来改成要买票的
            e.store.patch(ev[low]["id"], tags=["免费"], prices=[])
            e.price("8", {**two, "tiers": tiers})
            self.assertEqual(next(x for x in e.store.events() if x["id"] == ev[low]["id"])["tags"], want, tiers)

    def test_direct_link_is_the_same_as_the_official_button(self):
        reply = {"res": {"links": [{"targetLink": "https://4v0q.t4m.cn/51299750164820189184"}], "download": "https://itunes.apple.com/cn/app/id923912459?mt=8", "iosScheme": "ssdk12de8ed9d7f0e"}}
        with mock.patch.object(sources, "http", return_value=(None, json.dumps(reply).encode())):
            url = sources.app_links(["319015"])["319015"]
        self.assertEqual(url, "https://4v0q.t4m.cn/51299750164820189184?mobDownload=https://itunes.apple.com/cn/app/id923912459?mt=8&scheme=ssdk12de8ed9d7f0eopenapp%3Fparams%3D"
                              "HcyWxI9VRAyc%2F%2FSCu%2BQ%2BfRfutyie0VOI1XczeM2nZTpZWJAGXAfaw9nRKmYk6igiane9av%2FrP0ohoMcr9P2OyKg8DkDKLCL5OUUBjvJezf6Km1EFD7AeWDmfimTS9hmKGyuSSTN4ZjVLQEEW929dAw%3D%3D%26data%3De30%3D")

    def test_label_taken_for_a_venue_is_read_again_once(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        e.store.upsert({"title": "圣诞公演", "day": None, "date": "2099-01-01", "city": "广州", "start": None, "open": None, "venue": "活动地点", "prices": [], "lineup": [], "tags": []},
                       {"kind": "主催", "author": "某主催", "url": "https://weibo.com/1/Rabc", "at": "", "delay": 0})
        e.prune()
        ev, = e.store.events()
        self.assertEqual((ev["venue"], ev["detail_url"], ev["detailed"], ev["retried"]), (None, "https://weibo.com/1/Rabc", False, True))

    def _engine(self, *rows):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        for i, (row, kind) in enumerate(rows):
            base = {"title": "x", "day": None, "date": "2099-01-01", "city": "广州", "start": None, "open": None, "venue": None, "prices": [], "lineup": [], "tags": []}
            with mock.patch("radar.store.same_event", return_value=False):
                e.store.upsert({**base, **row}, {"kind": kind, "author": f"a{i}", "url": f"https://weibo.com/{i}/R{i}", "at": "", "delay": 0})
        return e

    def test_same_show_stored_twice_becomes_one(self):
        e = self._engine(({"title": "冬日公演 Vol.3", "open": "12:30"}, "揭示板"), ({"title": "冬日公演 Vol.3", "start": "13:40", "venue": "MAO"}, "团体"), ({"title": "春日公演 Vol.4"}, "主催"))
        e.dedupe()
        a, b = e.store.events()
        self.assertEqual((a["venue"], a["open"], a["start"], len(a["sources"])), ("MAO", "12:30", None, 2))  # 13:40 是团体自己上台的时间
        self.assertEqual(b["title"], "春日公演 Vol.4")

    def test_the_same_acts_on_both_timetables(self):
        """名字写错了、阵容只在时间表的图上：图上是同一批团，就是同一场。「平特」「合影」这些环节不算团。"""
        e = self._engine(({"title": "终末游戏 小茜生日特别公演", "lineup": ["甲团Alpha", "乙团Beta", "丙团 Gamma", "丁团Delta"], "venue": "MAO Livehouse上海"}, "主催"), ({"title": "偶像之夜", "venue": "上海·MAO Livehouse(重庆南路308号)"}, "团体"), ({"title": "小场"}, "主催"), ({"title": "另一场"}, "主催"))
        a, b, c, d = (x["id"] for x in e.store.events())
        e.store.meta(f"tt:{b}", json.dumps({"rows": [["甲团Alpha", 720, 745], ["乙团Beta", 745, 770], ["丙团Gamma", 770, 795], ["平特", 795, 900]]}))
        for i, n in ((c, "戊团"), (d, "己团")):
            e.store.meta(f"tt:{i}", json.dumps({"rows": [[n, 720, 745], ["平特", 745, 770], ["终特", 770, 795]]}))
        e.dedupe()
        self.assertEqual([(x["id"], x["title"], len(x["sources"])) for x in e.store.events()], [(a, "终末游戏 小茜生日特别公演", 2), (c, "小场", 1), (d, "另一场", 1)])

    def test_old_shows_are_read_again_with_new_rules(self):
        e = self._engine(({"title": "19:50", "start": "01:00"}, "主催"), ({"title": "认错的一场"}, "团体"))
        text = "冬日公演 Vol.3\n时间:2099年1月1日\n地点:MAO Livehouse\n预售票:58元\nOPEN 12:30 START 13:00"
        wb = mock.Mock()
        wb.original.side_effect = [{"text": text, "at": now(), "links": []}, {"text": "本周行程\n" + text.replace("1月1日", "1月2日"), "at": now(), "links": []}]
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e, "push") as push:
            for ev in e.to_reread():
                e.reread(wb, ev)
        ev, = e.store.events()
        self.assertEqual((ev["title"], ev["start"], ev["prices"][0]["price"], e.to_reread()), ("冬日公演 Vol.3", "13:00", 58, []))
        push.assert_not_called()

    def test_cities_with_more_shows_waiting_are_matched_first(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {"last": {"showstart": 9e9, "approvals": 9e9}})
        for i, c in enumerate(["上海"] * 6 + ["长春", "绍兴", "北京", "北京", "广州"]):
            e.store.upsert({"title": f"公演{'甲乙丙丁戊己庚辛壬癸子'[i] * 6}", "day": None, "date": "2099-01-01", "city": c, "start": None, "open": None, "venue": None, "prices": [],
                            "lineup": [], "tags": []}, {"kind": "主催", "author": str(i), "url": f"https://weibo.com/{i}", "at": "", "delay": 0})
        seen, clock = [], [10**9]
        with mock.patch.object(e, "_poll_showstart_city", side_effect=lambda c: seen.append(c) or clock.__setitem__(0, clock[0] + 25) or 0), \
                mock.patch.object(e, "_sleep"), mock.patch.object(sources, "showstart_all", return_value=[]), mock.patch("radar.tw._json", side_effect=OSError), mock.patch.object(cloud.time, "time", side_effect=lambda: clock[0]):
            for _ in range(4):
                e.scan_others()
                clock[0] += 200
        self.assertEqual(seen[:3], ["广州", "上海", "北京"])
        self.assertEqual(seen.count("广州"), 4)
        self.assertEqual(set(seen), {"广州", "上海", "北京", "长春", "绍兴"})  # 场次少的也轮得到

    def test_unsent_pushes_are_kept_without_repeats(self):
        (self.dir / "cities.txt").write_text("广州")
        self.run_once(ANON)
        self.posts += [self.other("冬日公演", 41, city_hint="广州")]
        self.run_once(ANON)
        ev = Store(str(self.dir / "state/radar.db")).events()[-1]
        self.listed = [{"id": "ss:7", "url": "https://www.showstart.com/event/7", "title": "冬日公演", "date": ev["date"], "start": ev["start"],
                        "city": "广州", "venue": None, "price": None, "lineup": []}]
        n, self.errors = len(self.pushed), ["断网"]
        self.run_once(ANON)
        self.errors = []
        self.listed = []
        self.run_once(ANON)
        self.assertEqual([t.split("｜")[0] for t in self.pushed[n:]], ["秀动上架"] * 2)  # 第一次没发出去，下次补发
        self.run_once(ANON)
        self.assertEqual(len(self.pushed), n + 2)

    def test_followed_accounts_come_from_the_feed(self):
        old = self.other("旧公演", 30); old["at"] -= dt.timedelta(days=2)
        polled = []
        wb = mock.Mock()
        wb.search.return_value, wb.original.return_value, wb.why_not_logged_in.return_value = [], None, ""
        wb.timeline.side_effect = lambda uid: polled.append(uid) or []
        saved, store = {}, Store(":memory:")

        def scan(feed):
            nonlocal saved
            polled.clear()
            wb.following.side_effect = feed if isinstance(feed, Exception) else None
            wb.following.return_value = feed
            e = cloud.CloudEngine(cloud.build_config({"WEIBO_COOKIE": "SUB=x", "BARK": "k"}, saved, "", "广州"), store, saved)
            with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_sleep"), mock.patch.object(e, "_rest"), \
                    mock.patch.object(cloud.CloudEngine, "weibo_jobs", self.limited(cloud.CloudEngine.weibo_jobs)), \
                    mock.patch.object(e, "push", side_effect=lambda t, *a, **k: self.pushed.append(t) or []):
                wb.logged_in = False
                e.scan_weibo(time.time() + 60)
            saved = json.loads(json.dumps(e.dump()))
            return e
        me = old["uid"]
        scan([old])
        self.assertIn(me, polled)  # 第一次读，还不能确定接得上
        stranger = {**self.other("私人关注的演出", 31), "uid": "1", "author": "路人"}
        hidden = self.other("粉丝限定公演", 32, public=False)
        e = scan([self.other("元旦公演", 33), stranger, hidden, old])
        self.assertNotIn(me, polled)  # 关注流里有，就不去主页了
        self.assertEqual([t["title"] for t in store.events() if "公演" in t["title"] or "演出" in t["title"]].count("元旦公演"), 1)
        everything = json.dumps([saved, store.events()], ensure_ascii=False)
        self.assertNotIn("路人", everything)
        self.assertNotIn("私人关注", everything)
        self.assertNotIn("粉丝限定", everything)
        saved["last"]["feed"] -= 86400 * 5
        scan([self.other("二月公演", 34)])
        self.assertIn(me, polled)  # 中间断了一段，照常去看主页
        scan(sources.Blocked("需要登录或登录已失效"))
        self.assertIn(me, polled)  # 关注流读不到，也照常去看
        self.assertNotIn("weibo_pause", saved["last"])

    def test_details_are_filled_before_time_runs_out(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        evs = [{"id": i, "city": c, "date": d, "detail_url": "u", "sources": []} for i, c, d in
               ((1, "上海", "2099-01-01"), (2, "广州", "2099-01-09"), (3, "广州", "2099-01-05"))]
        got = []
        with mock.patch("radar.engine.LEADS", []), mock.patch.object(e.store, "events", return_value=evs), mock.patch.object(e, "fill_detail", side_effect=lambda wb, ev: got.append(ev["id"])):
            names = []
            for name, fn in e.weibo_jobs(mock.Mock(logged_in=False)):
                if not name:
                    break
                names.append(name)
                if name == "补全详情":
                    fn()
        self.assertEqual(got, [3, 2])  # 先补要推送的城市，近的在前
        self.assertLess(names.index("补全详情"), len(names) - 6)

    def test_last_night_stays_until_the_meet_and_greet_ends(self):
        e, at = {"date": "2026-12-27", "start": "19:00", "end": "22:30"}, lambda h, m: dt.datetime(2026, 12, 28, h, m)
        self.assertTrue(cloud.running(e, at(0, 20)))
        self.assertFalse(cloud.running(e, at(0, 40)))
        self.assertTrue(cloud.running({**e, "aft": [1370, 1500]}, at(0, 50)))
        self.assertTrue(cloud.running({**e, "end": "00:30"}, at(2, 0)))
        self.assertFalse(cloud.running({**e, "end": None, "start": "14:00"}, at(0, 1)))
        self.assertFalse(cloud.running({**e, "start": None}, at(0, 1)))

    def test_running_out_of_time_never_skips_an_account(self):
        saved, polled = {}, set()
        wb = mock.Mock(logged_in=False)
        wb.search.return_value, wb.original.return_value = [], None
        wb.timeline.side_effect = lambda uid: polled.add(uid) or []
        for _ in range(30):
            e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), saved)
            clock = iter(range(10**9, 10**9 + 10_000))
            with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_sleep"), \
                    mock.patch.object(e, "_guard", side_effect=lambda n, fn: (fn(), e._mark(n, True), 0)[2]), \
                    mock.patch.object(cloud.time, "time", side_effect=lambda: next(clock)):
                e.scan_weibo(10**9 + 45)  # 每次都在看账号的途中到点
            saved = e.dump()
            uids = {a["name"]: a["uid"] for a in e.cfg["weibo"]["accounts"]}
            self.assertEqual([n for n in saved["checked"] if uids[n] not in polled], [])
        self.assertGreater(len(polled), 60)
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {"checked": {"MOMENTIA": 3, "乙": 3}, "health": {"微博·MOMENTIA": {"ok": True}}})
        self.assertEqual(e.checked, {"MOMENTIA": 3})  # 以前记错的，重新看

    def test_taiwan_shows_go_on_the_page_quietly(self):
        (self.dir / "cities.txt").write_text("台北")
        d = {"slug": "x", "title": "公演 Vol.1", "date": "2099-01-02", "hostSlug": "h", "start": "2099-01-02T18:00:00", "venueSlugs": ["v"], "performers": [{"performers": [{"name": "木苺FRUCTOSE", "slug": "kiichigo_fructose"}]}]}
        hub = {"index.json": {"generatedAt": "1"}, "events.json": {"items": [d]}, "events/x.json": d, "venues.json": {"items": [{"slug": "v", "name": "某音樂", "address": "臺北市某街1號"}]}, "hosts.json": {"items": []},
               "performers/kiichigo_fructose.json": {"name": "木苺FRUCTOSE", "type": "group", "social": {"instagram": "https://www.instagram.com/kf/"}, "members": [{"slug": "a"}]}, "performers/a.json": {"name": "甲子", "type": "member"}}
        self.run_once({"BARK": "k" * 22}, hub=hub.__getitem__)
        self.pushed.clear()
        self.run_once({"BARK": "k" * 22}, hub=hub.__getitem__)
        self.assertEqual(self.pushed, [])
        site = json.loads((self.dir / "site/state.json").read_text("utf-8"))
        e = next(e for e in site["events"] if e["id"] >= 900000)
        self.assertEqual((e["title"], e["city"], e["venue"], e["start"], e["who"]), ("公演 Vol.1", "台湾", "台北 某音樂", "18:00", {"木苺FRUCTOSE": "5948508484"}))  # 有微博主页的，写微博
        self.assertEqual(site["homes"].get("木苺FRUCTOSE"), "5948508484")
        self.assertEqual(json.loads((self.dir / "site/cast.json").read_text("utf-8"))["5948508484"]["m"][0][1], "甲子")
        self.assertEqual([c for c in site["towns"] if c[0] == "台"], ["台湾"])

    def test_hong_kong_shows_go_on_the_page_quietly(self):
        (self.dir / "cities.txt").write_text("香港")
        d = {"name": "某某生誕祭", "startDate": "2099-01-02T19:00:00+08:00", "location": {"name": "CHAMAME"}, "performer": [{"name": "Melty S"}], "organizer": {"name": "Reversi-アイドル計画"}, "offers": [{"name": "Normal", "price": 250}]}
        web = lambda url: '"event_path":"A","event_start_date":"2099-01-02T11:00:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>'
        for _ in range(2):
            self.run_once({"BARK": "k" * 22}, hk=web)
        self.assertFalse([t for t in self.pushed if "某某生誕祭" in t])
        e = next(e for e in json.loads((self.dir / "site/state.json").read_text("utf-8"))["events"] if 800000 <= e["id"] < 900000)
        self.assertEqual((e["title"], e["city"], e["start"], e["lineup"], e["prices"], e["tags"]), ("某某生誕祭", "香港", "19:00", ["Melty S"], [{"name": "普通票", "price": 250, "cur": "HK$"}], ["生诞"]))

    def test_chosen_city_is_checked_more_often(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        e.prefer, e.batch = {u for u, c in e.uid_city.items() if c == "广州"}, 45  # 跟正式运行时一样
        wb, seen = mock.Mock(logged_in=False), []
        for name, _ in e.weibo_jobs(wb):
            if e.round_no >= 22:
                break
            if name and name.startswith("微博·"):
                seen.append(name[3:])
        times = {a["name"]: seen.count(a["name"]) for a in e.cfg["weibo"]["accounts"] if a.get("auto")}
        gz = [n for a, n in times.items() if e.home[cloud.norm_name(a)] == "广州"]
        rest = [n for a, n in times.items() if e.home[cloud.norm_name(a)] != "广州"]
        self.assertGreater(min(gz), 1.5 * max(rest))
        self.assertGreaterEqual(min(rest), 2)  # 别的城市也没被饿着

    def test_a_group_about_to_play_is_read_more_often(self):
        """这两天就要演的团，主页多看几次：明天那场能不能拍，常常只在转发里说一句。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        e.prefer, e.batch, e.feed_ok = set(), 4, True
        auto = [a for a in e.cfg["weibo"]["accounts"] if a.get("auto") and a.get("uid")]
        her, late = auto[5], auto[6]
        e.fed = {a["uid"]: time.time() for a in auto}  # 关注流里都看得到
        for a, n in ((her, 1), (late, 9)):
            e.homes.known[engine.norm_name(engine.clean_group(a["name"]))] = a["uid"]
            e.store.upsert({**BLANK, "title": f"某某拼盘 {n}", "date": (now().date() + dt.timedelta(days=n)).isoformat(), "city": "成都", "lineup": [a["name"]]}, {"kind": "主催", "author": "某夏", "url": f"https://weibo.com/1/x{n}", "text": ""})
        e.cast.due, seen = list, []
        self.assertEqual(e.cast.soon, {})  # 每次都是新机器，排队之前自己算好
        for name, _ in e.weibo_jobs(mock.Mock(logged_in=False)):
            if e.round_no >= 150:
                break
            seen += [name[3:]] if name and name.startswith("微博·") else []
        self.assertGreater(seen.count(her["name"]), 1.5 * seen.count(late["name"]))
        self.assertGreaterEqual(seen.count(late["name"]), 1)

    def test_chores_and_pages_take_turns(self):
        """补资料的活再多再慢，主催的主页照样轮得到：两边各用一半时间；补资料的几样活也各有进展。"""
        for hour, least, rest in ((12, 80, 9), (3, 50, 20)):  # 后半夜很少有人发帖，补资料多做一些
            clock, seen = [1e9], []
            e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
            e.prefer, e.batch, e.feed_ok = set(), 45, True
            e.cast_due, e.rota, e.to_reread = lambda: [("crew", str(i)) for i in range(40)], lambda: [str(i) for i in range(40)], lambda: [{"id": i} for i in range(5)]
            e.to_visit = e.homes.due = list
            slow = {"find_cast": 9, "glance": 12, "reread": 5, "_poll_account": 3}
            for m, sec in slow.items():
                setattr(e, m, lambda *a, m=m, sec=sec: (seen.append(m), clock.__setitem__(0, clock[0] + sec)))
            with mock.patch("radar.engine.time.time", lambda: clock[0]), mock.patch("radar.engine.now", lambda at=engine.now().replace(hour=hour, minute=12): at):
                for name, fn in e.weibo_jobs(mock.Mock(logged_in=False)):
                    if clock[0] > 1e9 + 190:
                        break
                    if name.startswith(("微博·", "补全")):
                        fn()
            used = {m: seen.count(m) * sec for m, sec in slow.items()}
            self.assertGreater(used["_poll_account"], least)
            self.assertGreater(min(used["find_cast"], used["glance"], used["reread"]), rest)

    def test_alt_account_is_used_sparingly(self):
        """锁着的主页，一次运行里小号最多看 2 个，要推送的城市看得更勤，其余走搜索；被拦了就歇着，只读关注流。"""
        clock, by, blocked = [1e9], [], []
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        accs = [a for a in e.cfg["weibo"]["accounts"] if a.get("uid") and a.get("auto")]; e.prefer = {u for u, c in e.uid_city.items() if c == "广州"}
        mine = [a["uid"] for a in accs if a["uid"] in e.prefer][:6]; rest = [a["uid"] for a in accs if a["uid"] not in e.prefer][:24]
        e.cfg["weibo"].update(cookie="SUB=x", accounts=accs); e.locked = {u: 1e9 for u in mine + rest}

        def weibo(cookie=""):
            wb = mock.Mock(logged_in=bool(cookie)); wb.search.return_value, wb.following.return_value, wb.why_not_logged_in.return_value = [], [], ""
            wb.timeline.side_effect = lambda uid: (by.append(uid), blocked and (_ for _ in ()).throw(sources.Blocked("HTTP 403")))[1] or [] if cookie else []
            return wb

        def run():
            by.clear(); clock[0] += 300
            with mock.patch.object(sources, "Weibo", side_effect=weibo), mock.patch.object(e, "_sleep", lambda s: clock.__setitem__(0, clock[0] + 0.01)), mock.patch("time.sleep"), \
                    mock.patch("time.time", lambda: clock[0]), mock.patch.object(cloud.CloudEngine, "weibo_jobs", self.limited(cloud.CloudEngine.weibo_jobs)):
                e.scan_weibo(clock[0] + 200)
            return list(by)
        runs = [run() for _ in range(48)]
        n = Counter(u for r in runs for u in r)
        self.assertEqual({len(r) for r in runs}, {2})
        self.assertEqual(set(n), set(mine + rest))
        self.assertGreater(min(n[u] for u in mine), max(n[u] for u in rest))
        blocked.append(1)
        self.assertEqual(len(run()), 1)
        self.assertEqual([len(run()) for _ in range(8)], [0] * 8)  # 歇着的时候一个也不碰
        blocked.clear()
        self.assertEqual(len([run() for _ in range(2)][-1]), 2)

    def test_followed_groups_are_seen_again_without_the_alt_account(self):
        """一次扫描小号只读一遍关注流；要推送的城市里关注了的，过一会儿直接看公开主页；有新场次就早点收尾。"""
        day = dt.datetime(2026, 12, 26, 18, 0, tzinfo=dt.timezone(dt.timedelta(hours=8)))

        def run(at, new=None):
            clock, feeds, homes = [at.timestamp()], [], []
            e = cloud.CloudEngine(cloud.build_config({"WEIBO_COOKIE": "SUB=x"}, {}, "", "广州"), Store(":memory:"), {})
            e.prefer, star = {"7901112897"}, "7901112897"; e.fed = {star: at.timestamp()}; e.last["feed"] = at.timestamp() - 300; e.checked = {"StarHoneyOfficial": 0}
            tick = lambda s: clock.__setitem__(0, clock[0] + s)

            def feed():
                feeds.append(round(clock[0] - at.timestamp()))
                return [post(uid=star, author="StarHoneyOfficial", text="早安", at=at.replace(tzinfo=None) - dt.timedelta(days=1))]

            def weibo(cookie=""):
                wb = mock.Mock(logged_in=bool(cookie)); wb.why_not_logged_in.return_value = ""; wb.search.return_value = wb.comments.return_value = wb.users.return_value = []
                wb.following.side_effect = feed; wb.original.return_value = None
                wb.timeline.side_effect = lambda u: homes.append((u, round(clock[0] - at.timestamp()))) or (new and len(homes) == 3 and e.notify_event("new", [], {"id": 0, "city": "广州", "sources": []}, {"kind": "主催", "url": ""})) or []
                return wb
            fake = lambda: dt.datetime.fromtimestamp(clock[0], day.tzinfo).replace(tzinfo=None, microsecond=0)
            with mock.patch.object(sources, "Weibo", side_effect=weibo), mock.patch.object(e, "_sleep", tick), mock.patch("time.sleep", tick), mock.patch("time.time", lambda: clock[0]), \
                    mock.patch.object(cloud, "now", fake), mock.patch.object(engine, "now", fake), mock.patch.object(e, "flush"):
                e.scan_weibo(at.timestamp() + 192)
            return feeds, [t for u, t in homes if u == star], len(homes), clock[0] - at.timestamp()
        for minute in (0, 11):
            feeds, seen, n, _ = run(day.replace(minute=minute))
            self.assertEqual(len(feeds), 1); self.assertGreater(n, 25)
            self.assertTrue(seen and 90 <= seen[0] < 130, seen)
        self.assertEqual(run(day.replace(hour=4))[1], [])
        self.assertLess(run(day, new=True)[3], 60)

    def test_any_news_ends_the_round_early(self):
        """秀动上架、改时间也一样先更新网页；别的城市消息不断时，隔一阵仍完整看一轮。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        ev, src = {"id": 0, "city": "广州", "told": True, "sources": []}, {"kind": "秀动", "url": ""}
        e.notify_event("updated", ["秀动上架"], ev, src)
        self.assertTrue(e.rush and not e.late())
        e.rush -= cloud.HURRY + 1
        self.assertTrue(e.late())
        for full, hurry in ((0, False), (cloud.time.time() - 300, True)):
            e.rush, e.last["full"] = 0.0, full
            e.notify_event("updated", ["秀动上架"], {**ev, "city": "上海"}, src)
            self.assertEqual(bool(e.rush), hurry)
            e.rush, e.cast.fresh = 0.0, cloud.time.time() - cloud.HURRY - 1  # 今天要演的团改了特典时间、出席
            self.assertEqual(e.late(), hurry)

    def test_a_round_that_comes_early_leaves_the_alt_account_alone(self):
        """上一轮提前收尾、马上接着看的这一轮：小号还照原来的间隔用。"""
        for ago, early, times in ((100, 90, 0), (290, 280, 1), (100, 0, 1)):
            e = cloud.CloudEngine(cloud.build_config({"WEIBO_COOKIE": "SUB=x"}, {}, "", ""), Store(":memory:"), {})
            e.last.update(feed=cloud.time.time() - ago, full=cloud.time.time() - 500, again=cloud.time.time() - (early or 900))
            wb = mock.Mock(); wb.why_not_logged_in.return_value = ""; wb.following.return_value = []
            with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_sleep"), mock.patch.object(e, "weibo_jobs", return_value=iter(())):
                e.scan_weibo(cloud.time.time() + 5)
            self.assertEqual((wb.following.call_count, bool(e.login)), (times, bool(times)))

    def test_waits_count_from_when_the_request_went_out(self):
        """微博回话要一两秒，这段时间也算在间隔里；很久没请求了就不用等。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {}); e.cfg["weibo"]["gap"] = 2.0
        with mock.patch.object(cloud.time, "time", lambda: 1000.0), mock.patch.object(cloud.time, "sleep") as doze, mock.patch.object(e, "_sleep") as wait:
            for sent, low, high in ((1000.0, 1.8, 2.2), (998.5, 0.3, 0.7), (990.0, 0, 0)):
                with mock.patch.object(sources.Weibo, "at", sent):
                    e._rest(); e._rest(1, 2.5)
                for got in (wait.call_args[0][0], doze.call_args[0][0]):
                    self.assertTrue(low <= got <= high, (sent, got))

    def test_old_long_posts_do_not_crowd_out_new_ones(self):
        """规则改进后要重看旧帖：长文一轮只重取几条，新帖不受影响，剩下的以后接着看。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {}); wb = mock.Mock(logged_in=False); wb.full_text.side_effect = lambda p: {**p, "text": p["text"] + "。"}
        old = {c: [post(text=f"12月30日 演出 {c}{i}", id=f"wb:{c}{i}:0", url=f"https://weibo.com/9/{c}{i}", secs=9 * 86400) for i in range(3)] for c in "abcd"}
        with mock.patch.object(e, "_rest"), mock.patch.object(e, "_missed", return_value=True):
            for c, ps in old.items():
                e._take_posts(wb, ps, f"uid:{c}", e.role_of)
            e.store.db.execute("UPDATE seen SET at='2020-01-01T00:00:00'"); e.store.meta("rules_at", "2021-01-01T00:00:00"); left = []
            for _ in range(3):
                e.relook, n = engine.RELOOK, wb.full_text.call_count
                for c, ps in old.items():
                    e._take_posts(wb, [{**p, "long": True} for p in ps], f"uid:{c}", e.role_of)
                left.append(wb.full_text.call_count - n)
            self.assertEqual(left, [6, 6, 0])
            n = wb.full_text.call_count; e.relook = 0
            e._take_posts(wb, [post(text="新的长文", id="wb:new:0", url="https://weibo.com/9/new", long=True)], "uid:a", e.role_of); self.assertEqual(wb.full_text.call_count, n + 1)

    def test_chosen_city_is_seen_twice_on_the_hour(self):
        """近一半的帖子定时在整点、半点发。"""
        for minute, times in ((1, 2), (31, 2), (11, 1)):
            e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {}); clock = [0.0]
            e.prefer, e.batch = {u for u, c in e.uid_city.items() if c == "广州"}, 45
            seen, at = Counter(), dt.datetime(2026, 12, 26, 18, minute)
            with mock.patch("time.time", lambda: clock[0]), mock.patch.object(engine, "now", lambda: at):
                for name, _ in e.weibo_jobs(mock.Mock(logged_in=False)):
                    if not name:
                        break
                    clock[0] += 3; seen[name[3:]] += name.startswith("微博·")
            names = [a["name"] for a in e.cfg["weibo"]["accounts"] if a.get("uid") in e.prefer]
            self.assertEqual({seen[n] for n in names}, {times}, minute)

    def test_blocked_search_does_not_stop_the_rest(self):
        """只有搜索被拦：停一小时搜索，主页照看；某一个主页总要验证，也不耽误别的。"""
        wb = mock.Mock(logged_in=False); wb.search.side_effect = sources.Blocked("需要登录或登录已失效"); seen = []
        bad = lambda uid: seen.append(uid) or ((_ for _ in ()).throw(sources.Blocked("返回的不是数据，可能是验证页")) if len(seen) == 3 else [])
        wb.timeline.side_effect = bad; e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {})
        with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_rest"), \
                mock.patch.object(cloud.CloudEngine, "weibo_jobs", self.limited(cloud.CloudEngine.weibo_jobs)):
            e.scan_weibo(time.time() + 60); e.scan_weibo(time.time() + 60)
        self.assertGreater(len(seen), 30); self.assertEqual(wb.search.call_count, 1); self.assertNotIn("weibo_pause", e.last)

    def test_slows_down_when_blocked(self):
        wb = mock.Mock(logged_in=False); wb.search.side_effect = wb.timeline.side_effect = sources.Blocked("HTTP 432"); e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {})
        with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_sleep"):
            e.scan_weibo(time.time() + 60); slow = e.last["gap"]; self.assertGreater(slow, cloud.GAP); self.assertIn("weibo_pause", e.last)
            e.last.pop("weibo_pause"); wb.search.side_effect = None; wb.search.return_value = []
            with mock.patch.object(e, "weibo_jobs", return_value=iter(())):
                e.scan_weibo(time.time() + 60)
        self.assertEqual(e.cfg["weibo"]["gap"], slow); self.assertLess(e.last["gap"], slow)

    def test_nothing_private_reaches_public_files(self):
        boom = RuntimeError(f"Invalid header value {COOKIE} {BARK} _2AsecretCookieValue")
        logs, _, _ = self.run_once(timeline=lambda uid: (_ for _ in ()).throw(boom))
        text = logs.replace("radar", "")
        for f in self.dir.rglob("*"):
            if f.is_file():
                text += f.read_bytes().decode("utf-8", "ignore")
        self.assertIn("Invalid header value", text)
        for secret in ("_2AsecretCookieValue", BARK, "绝密团体", "杭州\"]"):
            self.assertNotIn(secret, text)

    def test_crash_is_scrubbed_and_state_kept(self):
        with mock.patch.object(cloud, "publish", side_effect=RuntimeError(COOKIE)), self.assertRaises(SystemExit) as stop, \
                self.assertLogs("radar", logging.ERROR) as logs:
            self.run_once()
        self.assertEqual(stop.exception.code, 1)
        self.assertNotIn("_2AsecretCookieValue", "".join(logs.output))
        self.assertGreater(json.loads((self.dir / "state/state.json").read_text("utf-8"))["round_no"], 0)
        why = (self.dir / "out.txt").read_text("utf-8")  # 原因留给「故障提醒」那一步
        self.assertRegex(why, r"^why=程序处理内容时出错（cloud.py 第 \d+ 行，RuntimeError）")
        self.assertNotIn("_2AsecretCookieValue", why)

    def test_a_scan_that_cannot_start_says_why(self):
        with mock.patch.object(cloud, "assemble", side_effect=KeyError("city")), self.assertRaises(KeyError):
            self.run_once()
        self.assertIn("KeyError", (self.dir / "out.txt").read_text("utf-8"))
        self.run_once()
        self.assertNotIn("why=", (self.dir / "out.txt").read_text())  # 好好的一次什么也不留

    def test_a_manual_scan_tells_how_the_alt_account_is(self):
        """换完 Cookie 手动扫一次，手机上看得到换对了没有。"""
        by_hand = {**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch"}

        def weibo(cookie="", why="", feed=None):
            wb = mock.Mock(logged_in=bool(cookie))
            wb.search.return_value, wb.original.return_value, wb.timeline.return_value = [], None, []
            wb.why_not_logged_in.return_value = why
            wb.following.side_effect, wb.following.return_value = feed, []
            return wb
        for env, how, want in ((by_hand, {}, "微博小号：正常"), (by_hand, {"feed": sources.Blocked("需要登录或登录已失效")}, "微博小号：异常，需要登录或登录已失效"),
                               (by_hand, {"why": "复制 Cookie 时尚未登录"}, "微博小号：异常，复制 Cookie 时尚未登录"), (by_hand, {}, "微博小号：正常"), ({**by_hand, "WEIBO_COOKIE": ""}, {}, "微博小号：尚未设置")):
            self.run_once(env, weibo=lambda cookie="": weibo(cookie, **how))
            self.assertEqual((self.pushed[-1], self.bodies[-1][0].split("\n")[1:], self.bodies[-1][1]), ("地偶雷达推送已开启", [want], "https://someone.github.io/idol-radar/"))

    def test_the_check_after_publishing_still_reads_where_it_was_published(self):
        """推送点开是正式网址；上一次发布成没成，还是看 GitHub 那份，正式网址要晚几分钟才更新。"""
        for _ in range(2):
            self.run_once()
        self.looked.assert_called_once_with("https://someone.github.io/idol-radar/")

    def test_alt_account_only_reads_locked_pages(self):
        locked = "9020801408"
        mine = {"login": [], "visitor": []}
        good = [post(uid=locked), self.other("粉丝限定", 21, public=False)]

        def weibo(cookie=""):
            who = "login" if cookie else "visitor"
            wb = mock.Mock(logged_in=bool(cookie))
            wb.search.return_value, wb.original.return_value = [], None
            wb.why_not_logged_in.return_value = "复制 Cookie 时尚未登录" if self.errors == ["x"] else ""

            def timeline(uid):
                mine[who].append(uid)
                if who == "visitor" and uid == locked:
                    raise sources.Locked("要登录")
                return good if uid == locked else []
            wb.timeline.side_effect = timeline
            def feed():
                if not cookie:
                    self.fail("没登录不该读关注流")
                if self.errors == ["x"]:
                    raise sources.Blocked("需要登录或登录已失效")
                return self.feed
            wb.following.side_effect = feed
            return wb
        self.run_once(weibo=weibo)
        self.assertEqual(mine["login"], [locked])
        self.assertGreater(len(set(mine["visitor"])), 8)
        state = (self.dir / "site/state.json").read_text("utf-8")
        self.assertIn("Nemuless", state)
        self.assertNotIn("粉丝限定", state)
        self.assertNotRegex(state, "小号|关注流|批文·|cookie")
        self.errors = ["x"]  # 小号失效：不影响别的，连续几次才提醒
        for _ in range(6):
            _, _, wb = self.run_once(weibo=weibo)
        self.assertEqual(sum("信息源异常：微博小号" in x for x in self.pushed), 1)
        self.assertEqual(mine["login"], [locked])  # 没登录上就不再拿它去试
        self.assertNotIn("weibo_pause", (self.dir / "state/state.json").read_text("utf-8"))

    def test_publish_only_when_needed(self):
        self.assertIn("publish=true", self.run_once()[1])
        self.assertIn("publish=false", self.run_once()[1])
        self.assertIn("publish=true", self.run_once({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch"})[1])
        self.assertIn("publish=false", self.run_once({**ENV, "PAGES_ON": ""})[1])
        self.assertEqual(self.pushed.count("地偶雷达推送已开启"), 2)  # 手动运行时再报一次平安
        self.assertIn("publish=false", self.run_once({**ENV, "GITHUB_EVENT_NAME": "workflow_dispatch", "AUTO": "1"})[1])
        self.assertEqual(self.pushed.count("地偶雷达推送已开启"), 2)  # 外部定时每 5 分钟来一次，不能每次都响
        path = self.dir / "state/state.json"
        path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "ver": "旧网页"}), "utf-8")
        self.assertIn("publish=true", self.run_once()[1])  # 场次没变，网页改过了，也要发布
        self.assertIn("publish=false", self.run_once()[1])
        live = json.loads(path.read_text("utf-8"))["live"]
        for shown, want in ((live, "false"), ("", "false"), ("2026-01-01T00:00:00", "true")):  # 线上还是更早那次的，说明上次没发成
            self.assertIn(f"publish={want}", self.run_once(online=shown)[1], shown)

    def test_rate_limit_backs_off_next_run(self):
        self.run_once(timeline=lambda uid: (_ for _ in ()).throw(sources.Blocked("HTTP 432")))
        _, _, wb = self.run_once()
        self.assertFalse(wb.timeline.called)

    def test_rotation_continues(self):
        seen = [{c.args[0] for c in self.run_once(ANON)[2].timeline.call_args_list} for _ in range(2)]
        self.assertGreaterEqual(len(seen[0] | seen[1]), 3 + 16)

    def test_cookie_formats(self):
        want = "SUB=_2A25a; MLOGIN=1; XSRF-TOKEN=ab-c="
        for raw in (want, "Cookie: " + want, "cookie:\n" + want, want.replace("; ", ";\n"), f"“{want}”"[1:-1] + ";",
                    f"curl 'https://m.weibo.cn/api/config' -H 'accept: */*' -b '{want}' -H 'mweibo-pwa: 1'",
                    f"curl 'https://m.weibo.cn/api/config' -H 'cookie: {want}' -H 'mweibo-pwa: 1'",
                    'curl ^"https://m.weibo.cn/api/config^" ^\n  -H ^"accept: */*^" ^\n  -b ^"' + want + '^" ^\n  -H ^"mweibo-pwa: 1^"',
                    '$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession\n' + "\n".join(
                        '$session.Cookies.Add((New-Object System.Net.Cookie("%s", "%s", "/", ".weibo.cn")))' % tuple(p.split("=", 1)) for p in want.split("; "))):
            self.assertEqual(sources.clean_cookie(raw), want, raw)
        self.assertEqual(sources.clean_cookie("  "), "")

    def test_login_check_says_what_is_wrong(self):
        def check(cookie, login=False):
            w = sources.Weibo(cookie)
            with mock.patch.object(w, "_json", return_value={"login": login}):
                return w.why_not_logged_in()
        self.assertEqual(check("SUB=a; MLOGIN=1", True), "")
        self.assertIn("缺少 SUB", check("_T_WM=1; MLOGIN=1"))
        self.assertIn("尚未登录", check("SUB=a; MLOGIN=0"))
        self.assertIn("m.weibo.cn", check("SUB=a; SCF=b"))
        self.assertIn("已失效", check("SUB=a; MLOGIN=1"))

    def test_accounts_file(self):
        (self.dir / "accounts.txt").write_text("# 说明\n新主催 # 备注\nhttps://weibo.com/u/1234567890\n@某团\n-MOMENTIA\n", "utf-8")
        book, team = json.loads((Path(cloud.__file__).parent / "organizers.json").read_text("utf-8"))["accounts"], json.loads((Path(cloud.__file__).parent / "homes.json").read_text("utf-8"))
        host = next(a["uid"] for a in book if a["role"] == "主催"); crew = next(u for u in team.values() if u not in {a["uid"] for a in book})
        cfg = cloud.build_config({}, {"auto": [{"name": n, "uid": u, "role": r, "auto": True} for n, u, r in (("猜错的主催", host, "团体"), ("猜错的团", crew, "主催"), ("没核过的", "77", "主催"))]}, "")
        self.assertEqual([a["role"] for a in cfg["weibo"]["accounts"] if a["uid"] in (host, crew, "77")], ["主催", "团体", "主催"])  # 核实过的身份说了算
        cfg = cloud.build_config({}, {"uids": {"新主催": "42"}, "auto": [{"name": "自动的", "uid": "77", "role": "主催", "auto": True}]},
                                 (self.dir / "accounts.txt").read_text("utf-8"))
        acc = {a["name"]: a["uid"] for a in cfg["weibo"]["accounts"]}
        self.assertEqual((acc["新主催"], acc["1234567890"], acc["某团"], acc["自动的"]), ("42", "1234567890", "", "77"))
        self.assertNotIn("MOMENTIA", acc)
        self.assertGreater(len(acc), 90)

    def test_a_blocked_account_comes_back(self):
        saved = {"auto": [{"name": "自动的", "uid": "77", "role": "主催", "auto": True}, {"name": "另一个", "uid": "78", "role": "主催", "auto": True}]}
        self.addCleanup(hand.load)
        hand.load("屏蔽 自动的\n屏蔽 MOMENTIA".encode())
        cfg = cloud.build_config({}, saved, "")
        names = {a["name"] for a in cfg["weibo"]["accounts"]}
        self.assertEqual((names & {"自动的", "MOMENTIA", "另一个"}), {"另一个"})
        e = cloud.CloudEngine(cfg, Store(":memory:"), {})
        self.assertIn("自动的", [a["name"] for a in e.dump()["auto"]])  # 名单里替它留着
        hand.load(b"")
        self.assertIn("自动的", {a["name"] for a in cloud.build_config({}, e.dump(), "")["weibo"]["accounts"]})

    def test_corrections_by_hand(self):
        self.run_once()
        site = lambda: json.loads((self.dir / "site/state.json").read_text("utf-8"))["events"]
        was, = site()
        self.addCleanup(hand.load)
        hand.load(f"改 {was['date']} {was['title']} 时间=20:15 名字=改过的名字\n删 {was['date']} 哪有这一场\n把它删了\n屏蔽 没见过的团".encode())
        self.pushed.clear(), self.bodies.clear()
        self.errors.append("HTTP Error 500")  # 没发成的，下一轮再说
        self.run_once()
        self.errors.clear()
        for _ in range(3):
            self.run_once()
        said = [(t, *b) for t, b in zip(self.pushed, self.bodies) if "更正.txt" in t]
        self.assertEqual((len(said), said[0]), (2, said[1]))
        self.assertEqual(said[1][0], "更正.txt 有 3 行没有生效")
        self.assertEqual([re.search(r"第 (\d) 行(.{4})", l).groups() for l in said[1][1].splitlines()], [("2", "没有找到"), ("3", "看不懂："), ("4", "没有见过")])
        self.assertIn("/edit/main/%E6%9B%B4%E6%AD%A3.txt", said[1][2])
        now_, = site()
        self.assertEqual((now_["title"], now_["start"], "hand" in now_), ("改过的名字", "20:15", False))
        hand.load(f"屏蔽 {was['sources'][0]['author']}".encode())
        self.run_once()
        self.assertEqual(site(), [])
        hand.load(b"")
        self.run_once()
        now_, = site()
        self.assertEqual((now_["id"], now_["title"], now_["start"]), (was["id"], was["title"], was["start"]))
        self.assertEqual(len([t for t in self.pushed if "更正.txt" in t]), 2)

    def test_many_failures_are_one_push(self):
        down = lambda uid: (_ for _ in ()).throw(RuntimeError("HTTP Error 502: Bad Gateway"))
        for _ in range(9):
            self.run_once(timeline=down)
        told = [x for x in self.pushed if "信息源异常" in x]
        self.assertTrue(told); self.assertLessEqual(len(told), 2)

    def test_a_warning_that_was_not_sent_is_sent_again(self):
        """来源掉线的提醒：发出去了才算说过，没发成的下一次再发；同一次故障只说一次，好了再坏又会说。"""
        e, sent, fail = cloud.CloudEngine(cloud.build_config({"BARK": BARK}, {}, "", ""), Store(":memory:"), {}), [], ["断网"]
        e.push = lambda t, b="", u="", c="", urgent=False: sent.append(t) or list(fail)

        def scan(ok=False):
            e._mark("秀动·列表", ok, "" if ok else "HTTP 502")
            e.tell_down()
        for _ in range(4):
            scan()
        self.assertEqual(sent, [])
        scan(); scan()
        self.assertEqual((sent, e.dump()["warned"]), (["信息源异常：秀动·列表"] * 2, []))
        fail.clear()
        scan(); scan(); scan()
        self.assertEqual((len(sent), e.dump()["warned"]), (3, ["秀动·列表"]))
        scan(ok=True)
        for _ in range(5):
            scan()
        self.assertEqual(len(sent), 4)

    def test_a_dead_edgeone_token_rings_once(self):
        """反馈连着五次取不到，说一次该换令牌；中间通过一次的不响，没发成的下次再发，也不放到网页上。"""
        e, sent, fail = cloud.CloudEngine(cloud.build_config({"BARK": BARK}, {}, "", ""), Store(":memory:"), {}), [], []
        e.push = lambda t, b="", u="", c="", urgent=False: sent.append((t, b, u)) or list(fail)
        dead, slow = subprocess.CalledProcessError(1, "node", stderr="Error: 找不到 EdgeOne 项目"), subprocess.TimeoutExpired("node", 60)

        def scan(*nodes):
            for x in nodes:
                with mock.patch.object(e, "node", side_effect=[x]):
                    e.letters()
                e.tell_down()
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b", "GH_TOKEN": ""}):
            scan(*[dead] * 4, ("", "[]"), *[dead] * 4)
            self.assertEqual(sent, [])
            fail.append("断网")
            scan(dead)
            fail.clear()
            scan(dead, dead, dead)
            self.assertEqual([x[0] for x in sent], ["网页推送已停"] * 2)
            self.assertIn("多半是 EdgeOne 令牌到期", sent[1][1]); self.assertIn("EDGEONE_TOKEN", sent[1][1])
            self.assertEqual(sent[1][2], "https://github.com/a/b/settings/secrets/actions")
            scan(("", "[]"), *[slow] * 5)
        self.assertEqual(len(sent), 3)
        self.assertIn("连不上 EdgeOne", sent[2][1]); self.assertNotIn("EDGEONE_TOKEN", sent[2][1])
        cloud.publish(e, self.dir / "home", "", [])
        self.assertNotIn(cloud.EDGE, json.loads((self.dir / "home/state.json").read_text("utf-8"))["health"])

    def test_the_edgeone_warning_is_not_hidden_among_others(self):
        e, sent = cloud.CloudEngine(cloud.build_config({"BARK": BARK}, {}, "", ""), Store(":memory:"), {}), []
        e.push = lambda t, b="", u="", c="", urgent=False: sent.append(t) or []
        for _ in range(5):
            for name in ("秀动·列表", cloud.EDGE, "微博主页"):
                e._mark(name, False, "x")
        e.tell_down()
        self.assertEqual(sent, ["网页推送已停", "信息源异常：秀动·列表 等 2 处"])

    def test_the_scan_waits_for_the_letters_before_it_tells(self):
        """整轮跑下来：令牌坏了，第五次扫描时响，一共只响这一次。"""
        env = {**ANON, "EDGEONE": "token-token"}
        with mock.patch.object(cloud.CloudEngine, "node", side_effect=subprocess.CalledProcessError(1, "node", stderr="Error: 找不到 EdgeOne 项目")):
            for n in range(1, 8):
                self.run_once(env)
                self.assertEqual(self.pushed.count("网页推送已停"), int(n >= 5), n)

    def test_empty_pages_are_noticed(self):
        with mock.patch.object(Cloud, "plain", staticmethod(lambda c: {**{"id": "ss:1", "url": "", "title": "", "date": "2000-01-01"}, "city": c})), \
                mock.patch.object(cloud.CloudEngine, "take_listings", return_value=[]):
            for _ in range(2):
                self.run_once()
        self.assertFalse(any("秀动·列表" in x for x in self.pushed))
        self.posts = []
        for _ in range(6):
            self.run_once()
        self.assertEqual(sum("微博主页" in x for x in self.pushed), 1)

    def test_page_keeps_reading_while_search_rests(self):
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", ""), Store(":memory:"), {}); wb = mock.Mock(); wb.search.side_effect = sources.Blocked("HTTP 432")
        with self.assertRaises(sources.Blocked):
            e._find(wb, "星屑")
        self.assertEqual((e._find(wb, "星屑"), e.idle, wb.search.call_count), ([], True, 1))

    def test_a_show_with_a_ticket_word_in_its_name(self):
        """「绮星现场v1」：演出名里的「现场」不是现场票；真正的现场票还是不要。"""
        goods = [("1", "北京·绮星现场v1 预售票", 88, "13:30,单人预售票"), ("2", "北京·绮星现场v1 现场票", 98, "13:30,单人现场票")]
        ev = {"title": "绮星现场v1", "date": "2026-12-31", "city": "北京", "start": "13:30", "venue": "梓驿Space", "prices": [{"name": "单人预售票", "price": 88}]}
        with mock.patch.object(self, "GOODS", goods, create=True), mock.patch.object(mall, "_get", side_effect=self.goods):
            self.assertEqual(mall.find(ev), "https://shop.sc.weibo.com/h5/goods/index?iid=91")

    def page(self, names, run):
        """网页里的几个小函数单独拿出来跑。"""
        page = (cloud.WEB / "index.html").read_text("utf-8")
        code = "\n".join(re.search(rf"(?m)^(?:const {n}=|function {n}\().*(?:\n[ ].*)*", page)[0] for n in names)
        r = subprocess.run(["node", "-e", code + "\nconsole.log(JSON.stringify(" + run + "))"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        return json.loads(r.stdout)

    def test_a_ticket_page_that_is_gone(self):
        """一张票下架了（404）：排在它后面的照读，它自己第二天再看。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        rows = [{"city": c, "date": "2026-12-26", "ticket_url": f"https://www.showstart.com/event/{i}", "sources": []} for i, c in ((8, "广州"), (7, "上海"))]

        def page(sid):
            if sid == "8":
                raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
            return [], {"tiers": []}
        with mock.patch.object(e.store, "events", return_value=rows), mock.patch.object(sources, "showstart_page", side_effect=page) as ask, mock.patch.object(e, "_sleep"):
            e.locate()
            e.locate()
        self.assertEqual([c.args[0] for c in ask.call_args_list], ["8", "7"])

    def test_a_line_of_dashes(self):
        """名单里拿一串减号当分隔线：不是「去掉」，下面加的账号都留着。"""
        for text in ("某某新主催\n-\n", "某某新主催\n----\n另一家\n"):
            names = [a["name"] for a in cloud.build_config({}, {}, text, "广州")["weibo"]["accounts"]]
            self.assertEqual([n for n in ("某某新主催", "另一家") if n in names], ["某某新主催", "另一家"][:text.count("\n") - 1], text)


if __name__ == "__main__":
    unittest.main()
