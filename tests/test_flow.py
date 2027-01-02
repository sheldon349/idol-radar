"""一场演出从发现到推送：不漏推、不重推、不推错。"""
import datetime as dt
import json
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock
from radar import cloud, engine, hand, parser, sources, store
from radar.engine import now
from radar.parser import moved_days, parse_post, same_event
from radar.store import Store
from tests import test_cloud
from tests.test_engine import post
D = lambda n: (now() + dt.timedelta(days=n)).date()
GZ = "广州"
BLANK = {"title": "x", "day": None, "date": "2099-01-01", "city": GZ, "start": None, "open": None, "venue": None, "prices": [], "lineup": [], "tags": []}
def src(kind, n=1, author=None): return {"kind": kind, "author": author or f"a{n}", "url": f"https://weibo.com/{n}/R{n}", "at": "", "delay": 0}
def ss(n, title, date, start="13:00", city=GZ, lineup=("KiraNeko",)): return {"id": f"ss:{n}", "url": f"https://www.showstart.com/event/{n}", "title": title, "date": date, "start": start, "city": city, "venue": "MAO", "price": 98, "lineup": list(lineup)}
def eng(saved=None, key="k" * 22):
    e = cloud.CloudEngine(cloud.build_config({"BARK": key}, saved or {}, "", GZ), Store(":memory:"), saved or {})
    e.out = []; e.fail = False
    e.push = lambda t, b="", u="", c="", urgent=False, extra=None: (["断网"] if e.fail else e.out.append((t, b, u, c)) or [])
    e.store.meta('told','1'); e.store.learn_groups(["KiraNeko"]); fl=e.flush
    def end():
        e.catch_up(); fl()
    e.flush=end
    return e
def show(title, d, extra="", city="广州市天河区MAO"): return f"【{title}】\n时间:{d:%Y年%m月%d日}\n地点:{city}\n预售票:58元\nOPEN 12:30 START 13:00\n{extra}"
noapp = mock.patch.object(sources, "app_links", side_effect=lambda ids: {i: f"app/{i}" for i in ids})

HOST = "眠梦莉丝IDOLworks"
def by(text, n, ago=1, edit=0, **k): return post(text=text, author=HOST, uid="9020801408", id=f"wb:{n}:{edit}", bid=f"B{n}", url=f"https://weibo.com/9/B{n}", secs=int(ago * 3600), **k)
SS = "https://www.showstart.com/event/319119"

class Steady(unittest.TestCase):
    """推送稳不稳：该响的响一次，旧消息不当新消息。"""
    def setUp(self):
        for p in (noapp, mock.patch("radar.engine.time.sleep")): p.start(); self.addCleanup(p.stop)
        self.e = eng()

    def said(self, *posts, silent=False):
        n = len(self.e.out)
        for p in posts: self.e.ingest_post(p, "主催", silent=silent)
        self.e.flush()
        return [x[0].split("｜")[0] for x in self.e.out[n:]]

    def test_a_link_added_later_is_pushed_once(self):
        for link, how in ((SS, "改原帖"), ("https://weidian.com/item.html?itemID=7575", "另发一条")):
            self.e = eng(); a = show("甲之夜", D(9))
            self.assertEqual(self.said(by(a, 1)), ["新场次"])
            again = by(a, 1, .5, 1, links=[link]) if how == "改原帖" else by(a + "购票在这里", 2, .5, links=[link])
            self.assertEqual(self.said(again), ["购票链接"], how)
            self.e.take_listings([ss(319119, "甲之夜", D(9).isoformat())] if link == SS else [], True); self.e.flush()
            self.assertEqual(len(self.e.out), 2, how)

    def test_a_short_note_that_tickets_are_out(self):
        """「某某 Vol.9 开票啦」没写日期，只有名字和链接：配到那一场上，推一次。"""
        shop = "https://weidian.com/item.html?itemID=7575"
        for link, say, want in ((SS, "星月协奏曲 Vol.9 开票啦！", 1), (shop, "【星月协奏曲 Vol.9】预售票现已开启", 1), (shop, "星月协奏曲 Vol.9 的门票上架啦", 1), (shop, "星月协奏曲 Vol.90 开票啦！", 0),
                                (shop, "开票啦！", 0), (shop, "星月协奏曲 Vol.9 当天的电切已上架，购票的朋友看过来", 0), (shop, "星月协奏曲 Vol.9 周边开售", 0), ("https://weibo.com/1/x", "星月协奏曲 Vol.9 开票啦！", 0)):
            self.e = eng(); self.said(by(show("星月协奏曲 Vol.9", D(9)), 1), by(show("星月协奏曲", D(12)), 5)); got = self.said(by(say, 2, .5, links=[link]))
            self.assertEqual(got, ["购票链接"] * want, say)
            x = next(x for x in self.e.store.events() if x["title"].endswith("Vol.9")); self.assertEqual(x.get("ticket_url"), link if want else None, say)
            self.assertEqual(self.said(by(say, 2, .5, links=[link])), [], say)
        self.e = eng(); self.said(by(show("星月协奏曲 Vol.9", D(9)), 1)); self.assertEqual(self.said(by("星月协奏曲 Vol.9 开票啦！", 2, 50, links=[shop])), [])  # 前几天的，放上网页就好
        self.assertEqual(self.e.store.events()[0]["ticket_url"], shop)
        other = post(text="星月协奏曲 Vol.9 开票啦！", author="别家", id="wb:9:0", url="https://weibo.com/8/B9", links=[shop]); self.e = eng(); self.said(by(show("星月协奏曲 Vol.9", D(9)), 1)); self.assertEqual(self.said(other), [])

    def test_guests_come_one_after_another(self):
        """大活动的阵容一弹一弹公布：补到自己那一场，重读原帖也不会丢。"""
        d = D(9); say = lambda n, who, name="星月协奏曲 Vol.9": f"{d.year}年{d.month}月{d.day}日 {name}\n\n接下来第{n}弹演出团体是...\n◤ {who} ◢"
        first = by(show("星月协奏曲 Vol.9", d), 1); self.said(first)
        had = self.e.store.events()[0]["lineup"]
        for k, (n, who) in enumerate((("二", "甲星"), ("三", "乙夢"), ("三", "乙夢"))):
            self.assertEqual(self.said(by(say(n, who), 2 + k, .5)), [])
        self.said(by(say("四", "丙月", "别的演出 Vol.2"), 6, .5))
        x, = self.e.store.events(); self.assertEqual(x["lineup"], [*had, "甲星", "乙夢"])
        self.e._reread(first, x, x["sources"][0])
        self.assertEqual(self.e.store.events()[0]["lineup"], [*had, "甲星", "乙夢"])

    def test_guests_of_a_show_of_two_days(self):
        """帖子本身也读得出这两天的，点名的那一家一样要补上。"""
        d, e = D(40), D(41); head = f"{d.year}.{d.month:02d}.{d.day:02d}-{e.month:02d}.{e.day:02d}|HONG KONG\n星月 Festival 27' Premium、{d.month}月{d.day}日-{e.month}月{e.day}日於香港舉行\n\n"
        self.said(by(head + "📣第一彈日本演出隊伍將於近日公布,敬請留意!!", 1, 90))
        self.said(by(head + "接下來第二彈日本演出隊伍是...📣\n◤ 甲星 ◢ ( 网页链接 )", 2, 20))
        self.assertEqual([(x["date"], x["lineup"]) for x in self.e.store.events()], [(d.isoformat(), ["甲星"]), (e.isoformat(), ["甲星"])])

    def test_an_old_link_is_no_news_when_listed(self):
        self.assertEqual(self.said(by(show("甲之夜", D(9)), 1, 9 * 24, links=[SS]), silent=True), [])
        self.e.take_listings([ss(319119, "甲之夜", D(9).isoformat())], True); self.e.flush()
        self.assertEqual(self.e.out, [])

    def test_a_change_to_an_old_show_is_not_a_new_show(self):
        a = show("甲之夜", D(9)); self.e.ingest_post(by(a, 1, 9 * 24), "主催", silent=True)
        self.assertEqual(self.said(by(f"{a}开票时间：{D(3).month}月{D(3).day}日 20:00", 1, 8.9 * 24, 1)), ["开票时间"])

    def test_an_old_post_edited_today_is_not_a_new_show(self):
        p = {**by(show("甲之夜", D(9)), 1, 1, 3), "made": now() - dt.timedelta(days=12)}
        for before, rang in ((False, 0), (True, 1)):  # 以前看过这条、那时还没写这一场，就是新添的
            self.e = eng(); self.e.store.meta("seeded:uid:9", "1")
            before and self.e.store.is_new("wb:1:0")
            self.e._take_posts(mock.Mock(), [p], "uid:9", lambda _: "主催"); self.e.flush()
            self.assertEqual((len(self.e.store.events()), len(self.e.out)), (1, rang))

    def test_an_older_post_never_undoes_a_newer_one(self):
        a = show("甲之夜", D(9)); self.said(by(a.replace("12:30", "13:30").replace("13:00", "14:00"), 2, 1))
        self.assertEqual(self.said(by(a, 1, 10)), [])
        self.assertEqual((self.e.store.events()[0]["open"], self.e.store.events()[0]["start"]), ("13:30", "14:00"))

    def test_merging_with_a_show_already_told(self):
        """一场已经推过，另一场还排着队，后来发现是同一场：不再说第二遍。"""
        a = self.e.store.upsert({**BLANK, "title": "地下偶像冬日公演 Vol.3"}, src("主催", 1))[2]
        self.e.notify_event("new", [], a, {"kind": "主催", "url": "u"}); self.e.flush(); self.e.fail = True
        with mock.patch("radar.store.same_event", return_value=False): b = self.e.store.upsert({**BLANK, "title": "地下偶像冬日公演 Vol.3", "lineup": ["KiraNeko"]}, src("团体", 2))[2]
        self.e.notify_event("new", [], b, {"kind": "团体", "url": "u2"}); self.e.flush(); self.assertEqual(len(self.e.queue), 1)
        self.e.store.absorb(*(x for x in (next(e for e in self.e.store.events() if e["id"] == i) for i in (b["id"], a["id"]))))
        self.e.fail, self.e.bad = False, 0; [q.pop("held", None) for q in self.e.queue]; self.e.flush()
        self.assertEqual((len(self.e.out), self.e.queue, len(self.e.store.events())), (1, [], 1))

    def test_a_short_notice_is_said_once(self):
        self.e.home = {cloud.norm_name(HOST): GZ}
        got = [self.said(by("公演延期通知，具体时间另行公布" + "。" * k, 9, 1, k)) for k in range(3)]
        self.assertEqual(got, [["1 条变动"], [], []])

    def test_sent_but_unanswered_keeps_its_number(self):
        """送到了、没等到答复：马上再发一次，下一轮也原样再发，编号都相同。"""
        e = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22}, {}, "", GZ), Store(":memory:"), {}); e.store.meta("told", "1"); e.no_app = True
        got, broken = [], [True]
        def net(req, timeout=0):
            if "api.github" in req.full_url: raise OSError("404")
            got.append(json.loads(req.data)["id"])
            if broken[0]: raise TimeoutError()
            return mock.Mock()
        with mock.patch("urllib.request.urlopen", net):
            e.ingest_post(by(show("甲之夜", D(9)), 1), "主催"); e.flush(); saved = json.loads(json.dumps(e.dump()))
            self.assertEqual(len(got), 2)
            broken[0] = False; f = cloud.CloudEngine(cloud.build_config({"BARK": "k" * 22}, saved, "", GZ), e.store, saved); f.no_app = True
            f.ingest_post(by(show("乙之夜", D(10)), 2), "主催"); f.flush()
        self.assertEqual((len(got), got.count(got[0]), len(set(got))), (4, 3, 2), got)

    def test_postponed_without_a_new_day(self):
        """主催只说「某某延期」、没写新日子：记到那一场上；后来定了新日子，挪的是原来那条。"""
        a = "星月协奏曲 Vol.9"
        for say, want in ((f"非常抱歉,原定的「{a}」因场地原因延期举办,新的日期另行通知", "postponed"), (f"「{a}」预售票截止时间延期至本周五", None), (f"另一场「星光」延期了,「{a}」如期举办", None)):
            self.e = eng(); self.said(by(show(a, D(9)), 1, 3)); self.said(by(say, 2, 2))
            self.assertEqual([x["status"] for x in self.e.store.events()], [want], say)
            self.assertEqual(self.said(by(show(a, D(16)), 3, 1)), ["日期"] if want else ["新场次"], say)
        self.e = eng(); self.said(by(show(a, D(9)), 1, 3)); self.said(by(f"「{a}」因故延期,新的日期另行通知", 2, 2)); self.said(by(show(a, D(16)), 3, 1))
        self.assertEqual([(x["date"], x["status"]) for x in self.e.store.events()], [(D(16).isoformat(), None)])

    def test_a_guest_does_not_correct_the_host(self):
        """来演的团发几条都改不了主催写的时间、场地，自己不来了也不算演出取消；说售罄了的照记，主催自己改的照样算。"""
        a = show("霜降之夜 Vol.3", D(9)); self.said(by(a, 1, 5)); n = 10
        say = lambda more, n, city="广州MAO": self.e.ingest_post(post(text=f"【霜降之夜 Vol.3】\n日期:{D(9):%Y年%m月%d日}\n地点:{city}\n{more}", author="KiraNeko_Official", uid="5", id=f"wb:{n}:0", bid=f"K{n}", url=f"https://weibo.com/5/K{n}", secs=9000 - n * 60), "团体")
        look = lambda: next((x["start"], x["venue"], x["status"]) for x in self.e.store.events())
        for n, (more, city, want) in enumerate((("期待与大家见面", "广州MAO", None), ("OPEN 14:00 START 14:30", "广州MAO", None), ("期待与大家见面", "广州SD Livehouse", None), ("非常抱歉,我们因故取消本场演出,改日再见", "广州MAO", None), ("预售票已售罄", "广州MAO", "soldout")), 11):
            say(more, n, city); self.assertEqual(look(), ("13:00", "广州市天河区MAO", want), more)
        self.said(by(a.replace("13:00", "14:00"), 1, 1, 1)); self.assertEqual(look()[0], "14:00")

    def test_an_old_post_edited_after_the_move(self):
        """改期以后主催又去编辑旧帖（加一句话），写着的还是老日子：不改回去，也不响。"""
        a = show("星月协奏曲 Vol.9", D(9)); d = lambda n: f"{D(n).month}月{D(n).day}日"; old = now() - dt.timedelta(hours=9)
        self.said(by(a, 1, 9)); self.assertEqual(self.said(by(f"延期公告\n原定于{d(9)}举办的「星月协奏曲 Vol.9」因场地原因,现延期至{d(16)}举办。", 2, 1)), ["日期"])
        self.assertEqual(self.said(by(a + "\n谢谢大家的支持", 1, 0, 1, made=old)), [])
        self.assertEqual([x["date"] for x in self.e.store.events()], [D(16).isoformat()])

    def test_a_postponed_show_is_not_the_next_one(self):
        """标了延期的那场，不会变成同一家主催下周在同一个场地、同几个团的另一场。"""
        who = "出演团体:甲团Alpha / 乙团Beta / 丙团Gamma / 丁团Delta"
        self.said(by("【延期公告】\n" + show("绮丽偶像日mini Vol.220", D(9), who), 1, 3)); self.assertEqual(self.e.store.events()[0]["status"], "postponed")
        self.assertEqual(self.said(by(show("2027偶像之夜", D(16), who), 2, 1)), ["新场次"])
        self.assertEqual([(x["date"], x["title"]) for x in self.e.store.events()], [(D(9).isoformat(), "绮丽偶像日mini Vol.220"), (D(16).isoformat(), "2027偶像之夜")])

    def test_a_later_sale_keeps_the_closing_time(self):
        """只改了开票时间：散场、特典几点照旧；开演改了才重新看。"""
        a = show("星尘引力场 Vol.1", D(9)); sale = lambda h: f"{a}开票时间：{D(3).month}月{D(3).day}日 {h}:00"
        self.said(by(sale(21), 1, 3)); i = self.e.store.events()[0]["id"]; self.e.store.patch(i, end="17:20", perk="20:30")
        self.assertEqual(self.said(by(sale(22), 1, 2, 1)), ["开票时间"]); x, = self.e.store.events(); self.assertEqual((x["end"], x["perk"]), ("17:20", "20:30"))
        self.said(by(sale(22).replace("13:00", "14:00"), 1, 1, 2)); x, = self.e.store.events(); self.assertEqual((x["start"], x["end"], x["perk"]), ("14:00", None, None))


class Flow(unittest.TestCase):
    def setUp(self):
        for p in (noapp, mock.patch("radar.engine.time.sleep")): p.start(); self.addCleanup(p.stop)

    def test_queue_survives_merge(self):
        e = eng()
        a = e.store.upsert({**BLANK, "title": "地下偶像冬日公演 Vol.3"}, src("主催", 1))[2]
        with mock.patch("radar.store.same_event", return_value=False):
            b = e.store.upsert({**BLANK, "title": "地下偶像冬日公演 Vol.3", "lineup": ["KiraNeko"], "on_sale": True, "ticket_url": "https://www.showstart.com/event/7"}, {**src("秀动", 2), "url": "https://www.showstart.com/event/7"})[2]
        e.notify_event("new", [], b, {"kind": "秀动", "url": "u"})
        e.fail = True; e.flush(); saved = json.loads(json.dumps(e.dump())); self.assertIn(b["id"], [q["id"] for q in saved["queue"]])
        e.fail = False; e.bad = 0; [q.pop('held',None) for q in e.queue]
        e.prune(); e.flush()
        self.assertEqual([x[3] for x in e.out], ["7"])

    def test_other_dates_in_detail_post_are_pushed(self):
        e = eng(); wb = mock.Mock()
        text = f"【冬日巡演 LIVE】\n{D(9):%Y.%m.%d}\n地点:上海市育音堂\nOPEN 18:00 START 18:30\n预售票:58元\n{D(12):%Y.%m.%d}\n地点:广州市MAO\nOPEN 18:00 START 18:30\n预售票:58元"
        p = post(text=text, author="某新主催", uid="555555555", id="wb:9", url="https://weibo.com/5/T")
        wb.original.return_value = p
        line = {**BLANK, "title": "冬日巡演 LIVE", "city": "上海", "date": D(9).isoformat(), "detail_url": "https://weibo.com/7716940453/53"}
        e.ingest_roundup([line], post(author="地下偶像相关揭示板", id="wb:8", url="https://weibo.com/7/B"), False, wb); e.flush()
        e.store.meta("seeded:uid:5", "1")
        e._take_posts(wb, [p], "uid:5", e.role_of); e.flush()
        self.assertIn(GZ, [x["city"] for x in e.store.events()])
        self.assertTrue([x for x in e.out if GZ in x[0]])

    def test_trace_does_not_swallow_fresh_posts(self):
        e = eng(); wb = mock.Mock()
        p = post(text=show("春日公演", D(9)), author="眠梦莉丝IDOLworks", uid="9020801408", id="wb:9", url="https://weibo.com/9/T")
        e.store.meta("seeded:uid:9020801408", "1")
        ev = e.store.upsert({**BLANK, "title": "别的秀动演出"}, {**src("秀动"), "url": "https://www.showstart.com/event/1"})[2]
        wb.search.return_value = [p]
        e._trace(wb, ev); e.flush()
        e._take_posts(wb, [p], "uid:9020801408", e.role_of); e.flush()
        self.assertIn("春日公演", [x["title"] for x in e.store.events()])
        self.assertTrue(e.out)

    def test_new_account_fresh_post(self):
        e = eng(); e.store.meta("booted", "1"); wb = mock.Mock()
        e._take_posts(wb, [post(text=show("春日公演", D(9)), author="新账号", uid="77777777", id="wb:9", url="https://weibo.com/9/T")], "uid:77777777", lambda p: "主催"); e.flush()
        self.assertTrue(e.out)

    def test_whole_country_sweep(self):
        e = eng(); day = D(9).isoformat(); seen = []
        full = [ss(100 + i, "某某巡演", day) for i in range(60)]
        pages = {1: full, 2: full, 3: [{**ss(7, "地下偶像冬日公演", day), "city": "银川"}]}
        with mock.patch.object(sources, "showstart_all", side_effect=lambda n: seen.append(n) or pages[n]), mock.patch.object(e, "_sleep"):
            e._poll_showstart_all(2); self.assertEqual((seen, e.store.meta("ss:page")), ([1, 2], "3"))
            e._poll_showstart_all(2); self.assertEqual((seen, e.store.meta("ss:page")), ([1, 2, 3], "1"))
        self.assertEqual([(x["title"], x["city"]) for x in e.store.events()], [("地下偶像冬日公演", "银川")])

    def test_unclear_account_is_kept_as_candidate(self):
        e = eng(); p = post(text=show("地下偶像拼盘 冬日公演", D(9)), author="某地拼盘", uid="77777777", id="wb:9", url="https://weibo.com/9/T")
        self.assertEqual(e.ingest_post(p, "微博"), [])
        self.assertEqual([c["name"] for c in e.store.candidates()], ["某地拼盘"])

    def test_reread_uses_fresh_copy(self):
        e = eng(); wb = mock.Mock(); day = D(9).isoformat()
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": day}, src("主催"))[2]
        e.store.meta("seeded:sscity:广州", "1")
        jobs = e.to_reread()
        with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "冬日公演", day)]):
            e._poll_showstart_city(GZ); e.flush()
            wb.original.return_value = {"text": "已删改", "at": now(), "links": []}
            for x in jobs: e.reread(wb, x)
            e._poll_showstart_city(GZ)
        self.assertEqual([x["title"] for x in e.store.events()], ["冬日公演"])

    def test_reread_keeps_city(self):
        e = eng(); wb = mock.Mock(); day = D(9).isoformat()
        e.store.upsert({**BLANK, "title": "冬日公演", "date": day, "city": None}, src("主催"))
        e.store.meta("seeded:sscity:广州", "1")
        jobs = e.to_reread()
        with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "冬日公演", day)]): e._poll_showstart_city(GZ)
        wb.original.return_value = {"text": show("冬日公演", D(9), city="MAO"), "at": now(), "links": []}
        for x in jobs: e.reread(wb, x)
        self.assertEqual(e.store.events()[0]["city"], GZ)

    def test_reread_correction_is_pushed(self):
        e = eng(); wb = mock.Mock()
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": D(9).isoformat()}, src("主催"))[2]
        e.notify_event("new", [], ev, {"kind": "主催", "url": "u"}); e.flush()
        wb.original.return_value = {"text": show("冬日公演", D(10)), "at": now(), "links": []}
        e.reread(wb, ev); e.flush()
        x, = e.store.events()
        self.assertEqual(x["date"], D(10).isoformat())
        self.assertEqual(len(e.out), 2)

    def test_redated_survives_merge(self):
        e = eng(); board = "https://weibo.com/7/板"
        row = {**BLANK, "title": "Astra Session Vol.5", "date": D(5).isoformat(), "detail_url": "https://weibo.com/1/a"}
        with mock.patch("radar.store.same_event", return_value=False):
            e.store.upsert({**BLANK, "title": "Astra Session Vol.5", "date": D(15).isoformat()}, src("团体", 3))
            b = e.store.upsert(row, src("揭示板", 4))[2]
        e.store.redate(b["id"], D(15).isoformat())
        e.dedupe(); self.assertEqual(len(e.store.events()), 1); e.flush()
        e.ingest_roundup([row], post(author="地下偶像相关揭示板", id="wb:8", url=board), False); e.flush()
        self.assertEqual((len(e.store.events()), len(e.out)), (1, 1))

    def test_a_group_edits_the_date(self):
        """团体改了自己原帖里的日期：总表先收过的也是挪过去，写上原定哪天；总表再发一遍不会变回去。"""
        e = eng(); url, board = "https://weibo.com/5/A", "https://weibo.com/7/板"
        p = lambda n, d: post(text=show("新年专场 vol.9", D(d)), author="KiraNeko", uid="5", id=f"wb:5:{n}", url=url, secs=600 - n)
        row = {**BLANK, "title": "新年专场 vol.9", "date": D(5).isoformat(), "city": "广州", "detail_url": url}
        roundup = lambda n: e.ingest_roundup([row], post(author="地下偶像相关揭示板", id=f"wb:8:{n}", url=board), False)
        roundup(0); e.ingest_post(p(0, 5), "团体"); e.dedupe(); [x] = e.store.events(); e.flush()
        e.ingest_post(p(1, 6), "团体"); e.dedupe(); e.flush(); roundup(1); e.dedupe(); [y] = e.store.events()
        self.assertEqual((y["id"], y["date"], y["old"]), (x["id"], D(6).isoformat(), {"date": D(5).isoformat()}))
        self.assertIn("日期", e.out[-1][1])

    def test_showstart_show_recognised_later(self):
        e = eng(); day = D(9).isoformat(); e.store.meta("seeded:sscity:广州", "1")
        with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "MIDNIGHT PARTY", day, lineup=())]): e._poll_showstart_city(GZ)
        self.assertEqual(e.store.events(), [])
        e.store.learn_groups(["KiraNeko", "Cascade", "StarFairy"])
        with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "MIDNIGHT PARTY", day, lineup=["KiraNeko", "Cascade", "StarFairy"])]): e._poll_showstart_city(GZ)
        e.flush(); self.assertTrue(e.out)

    def test_two_numbers(self):
        e = eng(); day = D(9).isoformat(); e.store.meta("seeded:sscity:广州", "1")
        with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "地下偶像冬日公演 一部", day, "13:00"), ss(8, "地下偶像冬日公演 二部", day, "14:30")]): e._poll_showstart_city(GZ)
        e.flush(); self.assertEqual(sorted(x[3] for x in e.out), ["7", "8"])

    def test_reminder_retried(self):
        e = eng(); e.store.upsert({**BLANK, "sale_at": (now() + dt.timedelta(minutes=20)).isoformat()[:16]}, src("主催"))
        e.fail = True; e.remind_sales(1800); e.fail = False; e.remind_sales(1800)
        self.assertEqual(len(e.out), 1)

    def test_group_time_does_not_block_official(self):
        e = eng(); base = {**BLANK, "title": "冬日公演"}
        e.store.upsert({**base, "start": "19:40"}, src("团体", 1))
        e.store.upsert({**base, "open": "17:30", "start": "18:00"}, src("主催", 2))
        x = e.store.upsert({**base, "start": "18:00"}, src("秀动", 3))[2]
        self.assertEqual((x["open"], x["start"]), ("17:30", "18:00"))

    def test_feed_retweets(self):
        e = eng({"last": {"feed": time.time() - 3600}})
        t = lambda h: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).strftime("%a %b %d %H:%M:%S +0000 %Y")
        u = lambda i, n: {"id": i, "screen_name": n}
        raw = [{"id": 1, "bid": "A", "user": u(7716940453, "地下偶像相关揭示板"), "text": "转", "created_at": t(.1),
                "retweeted_status": {"id": 2, "bid": "B", "user": u(9005908525, "七韵IdolProductions"), "text": "老帖", "created_at": t(60)}}]
        e.login = sources.Weibo("SUB=x"); e.store.meta("seeded:following", "1")
        with mock.patch.object(e.login, "_json", return_value={"statuses": raw}): e._poll_feed(mock.Mock())
        self.assertNotIn("9005908525", e.fed)
        self.assertFalse(e.feed_ok)

    def test_one_broken_account_does_not_pause_weibo(self):
        e = eng(); wb = mock.Mock(logged_in=False); wb.search.return_value = []; wb.original.return_value = None; seen = []
        def tl(uid):
            seen.append(uid)
            if uid == "9020801408": raise urllib.error.HTTPError("u", 500, "Internal Server Error", {}, None)
            return []
        wb.timeline.side_effect = tl
        with mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.object(e, "_sleep"), mock.patch.object(cloud.CloudEngine, "weibo_jobs", test_cloud.Cloud.limited(cloud.CloudEngine.weibo_jobs)):
            for _ in range(6): e.last.pop("weibo_pause", None); e.scan_weibo(time.time() + 60)
        self.assertLess(e.last.get("weibo_pause", 0) - time.time(), 100)

    def test_post_older_than_12h(self):
        e = eng(); e.store.meta("seeded:uid:9", "1"); wb = mock.Mock()
        p = post(text=show("春日公演", D(9)), author="眠梦莉丝IDOLworks", uid="9020801408", id="wb:9", secs=13 * 3600)
        e._take_posts(wb, [p], "uid:9", e.role_of); e.flush()
        self.assertEqual(len(e.store.events()), 1); self.assertTrue(e.out)

    def test_city_learned_later(self):
        e = eng(); e.store.meta("seeded:uid:9", "1"); wb = mock.Mock()
        old = post(text=show("春日公演", D(9), city="MAO"), author="某外地团", uid="8", id="wb:8", secs=13 * 3600, url="https://weibo.com/8/a")
        new = post(text=show("春日公演", D(9)), author="某外地主催", uid="9", id="wb:9", url="https://weibo.com/9/a")
        e._take_posts(wb, [old], "uid:9", lambda p: "团体"); e._take_posts(wb, [new], "uid:9", lambda p: "主催"); e.flush()
        self.assertEqual(e.store.events()[0]["city"], GZ); self.assertTrue(e.out)

    def test_dedupe_race(self):
        e = eng(); day = D(9).isoformat(); e.store.meta("seeded:sscity:广州", "1")
        with mock.patch("radar.store.same_event", return_value=False):
            for i in (1, 2): e.store.upsert({**BLANK, "title": "冬日公演", "date": day}, src("主催", i))
        real, once = e.store.absorb, []
        def absorb(a, b):
            if not once:
                once.append(1); t = threading.Thread(target=side); t.start(); t.join(1)
                self.t = t
            return real(a, b)
        def side():
            with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "冬日公演", day)]): e._poll_showstart_city(GZ)
        with mock.patch.object(e.store, "absorb", side_effect=absorb): e.dedupe()
        self.t.join()
        e.flush(); side(); e.flush(); x, = e.store.events()
        self.assertEqual([x[3] for x in e.out], ["7"])

    def test_ticket_link_from_weibo_still_announced(self):
        e = eng(); day = D(9); e.store.meta("seeded:uid:9", "1"); e.store.meta("seeded:sscity:广州", "1"); wb = mock.Mock()
        me = dict(author="眠梦莉丝IDOLworks", uid="9020801408")
        e._take_posts(wb, [post(text=show("春日公演", day), id="wb:1", url="https://weibo.com/9/a", **me)], "uid:9", e.role_of); e.flush()
        e._take_posts(wb, [post(text=show("春日公演", day, "购票戳链接"), id="wb:2", url="https://weibo.com/9/b", links=["https://wap.showstart.com/pages/activity/detail/detail?activityId=319015&ssfrom=user-1"], **me)], "uid:9", e.role_of); e.flush()
        with mock.patch.object(sources, "showstart_city", return_value=[ss(319015, "春日公演", day.isoformat())]):
            for _ in range(3): e._poll_showstart_city(GZ); e.flush()
        self.assertEqual([x[3] for x in e.out], ["", "319015"])

    def test_second_show_keeps_its_name(self):
        """同一天同一个场地先后预告了两场：再发一次第一场，第二场的名字不变。"""
        e = eng(); hall = "广州市天河区MAO"
        first = show("她吃了那朵花 公演", D(9)); second = f"【再登楼 公演】\n时间:{D(9):%Y年%m月%d日}\n地点:{hall}\n更多情报敬请期待"
        for i, text in enumerate((first, second, "倒计时!\n" + first)):
            e.ingest_post(post(text=text, author="眠梦莉丝IDOLworks", id=f"wb:{i}", url=f"https://weibo.com/9/{i}"), "主催"); e.flush()
        self.assertEqual({x["title"] for x in e.store.events()}, {"她吃了那朵花 公演", "再登楼 公演"})
        self.assertEqual(len(e.out), 2, e.out)

    def test_announced_then_listed_then_named(self):
        """先发预告，秀动按正式名字上架，主催再把预告改成正式名字：始终是一场。"""
        e = eng(); d = D(9); early = f"【一月主催公演 预告】\n日期:{d:%Y年%m月%d日}\n地点:广州SD Livehouse\n预售票:58元"
        say = lambda text, n: (e.ingest_post(post(text=text, author="眠梦莉丝IDOLworks", id=f"wb:1:{n}", url="https://weibo.com/9/1"), "主催"), e.flush())
        say(early, 0)
        e.take_listings([{**ss(400001, "地下偶像 霜降之夜 Vol.3", d.isoformat()), "venue": "SD Livehouse"}], True); e.flush()
        say(show("霜降之夜 Vol.3", d, city="广州SD Livehouse 南馆"), 1)
        e.prune()
        self.assertEqual([x["title"] for x in e.store.events()], ["霜降之夜 Vol.3"])

    def test_goods_title_loop(self):
        e = eng(); row = {**BLANK, "title": "某某写真集发售纪念LIVE", "date": D(9).isoformat(), "detail_url": "https://weibo.com/1/a"}
        for i in range(3):
            e.prune(); e.ingest_roundup([row], post(author="地下偶像相关揭示板", id=f"wb:{i}", url="https://weibo.com/7/B"), False); e.flush()
        self.assertLessEqual(len(e.out), 1)

    def test_showstart_date_change(self):
        e = eng(); day = D(9).isoformat(); e.store.meta("seeded:sscity:广州", "1")
        for d in (day, D(16).isoformat()):
            with mock.patch.object(sources, "showstart_city", return_value=[ss(7, "地下偶像冬日公演", d)]): e._poll_showstart_city(GZ); e.flush()
        self.assertEqual([x["date"] for x in e.store.events()], [D(16).isoformat()])

    def test_better_time_pair(self):
        e = eng()
        with mock.patch("radar.store.same_event", return_value=False):
            e.store.upsert({**BLANK, "title": "冬日公演", "open": "14:00", "start": "14:30"}, src("微博", 1))
            e.store.upsert({**BLANK, "title": "冬日公演", "open": "15:30", "start": "16:00"}, src("主催", 2))
        e.dedupe(); x, = e.store.events(); self.assertEqual((x["open"], x["start"]), ("15:30", "16:00"))

    def test_poison_entry(self):
        e = eng(); sent = []
        for i, t in enumerate(("坏的公演甲", "好的公演乙", "妙的演出丙")):
            ev = e.store.upsert({**BLANK, "title": t, "ticket_url": f"https://www.showstart.com/event/{i}"}, src("主催", i))[2]
            e.notify_event("new", [], ev, {"kind": "主催", "url": "u"})
        e.push = lambda t, *a, **k: ["HTTP 400"] if "坏" in t else sent.append(t) or []
        for _ in range(5):
            e.bad = 0; [q.pop('held', None) for q in e.queue]; e.flush()
        self.assertEqual(len(sent), 2)

    def test_odd_date(self):
        html = '<a class="show-item" href="/event/7"><div class="title">地下偶像冬日公演</div><div class="time">时间：2099/13/45 19:00</div><div class="addr">[广州] MAO</div></a>'
        e = eng(); e.store.meta("seeded:sscity:广州", "1")
        with mock.patch.object(sources, "showstart_city", return_value=sources.parse_showstart(html)): e._poll_showstart_city(GZ)
        e.flush()
        self.assertEqual(e.store.events(), [])

    def test_same_listing_is_quiet(self):
        """同一页反复看，场地写法被整理过也不会当成改了。"""
        e = eng(); day = D(9).isoformat(); e.store.meta("seeded:sscity:广州", "1")
        item = {**ss(7, "地下偶像冬日公演", day), "venue": "地址:MAO Livehouse❗️"}
        for _ in range(4):
            with mock.patch.object(sources, "showstart_city", return_value=[item]): e._poll_showstart_city(GZ)
            e.flush(); e.prune()
        self.assertEqual(len(e.out), 1)
        with mock.patch.object(sources, "showstart_city", return_value=[{**item, "start": "15:00"}]): e._poll_showstart_city(GZ); e._poll_showstart_city(GZ)
        e.flush(); self.assertEqual([x[0].split("｜")[0] for x in e.out], ["新场次", "开演时间"])

    def test_known_shows_are_not_told_again(self):
        """换上这套规则的第一次运行：已有的场次算说过，没写城市的留着等。"""
        e = eng(); fresh = e.store
        for i, c in enumerate((GZ, "上海", None)):
            fresh.upsert({**BLANK, "title": f"公演{'甲乙丙'[i]}", "city": c}, src("微博", i))
        fresh.db.execute("DELETE FROM meta WHERE k='told'"); e.catch_up(first=True); e.flush()
        self.assertEqual(e.out, []); self.assertEqual([q["state"] for q in e.queue], ["new"])
        x = next(x for x in fresh.events() if not x["city"]); fresh.patch(x["id"], city=GZ); e.flush(); e.flush()
        self.assertEqual([x[0] for x in e.out], ["新场次｜1.1 广州 公演丙"])

    def test_told_once_when_merged(self):
        """已经推过的那场，后来又冒出一条重复的再合并，不再推一遍。"""
        e = eng(); e.store.upsert({**BLANK, "title": "冬日公演"}, src("主催", 1)); e.flush()
        with mock.patch("radar.store.same_event", return_value=False):
            b = e.store.upsert({**BLANK, "title": "冬日公演"}, src("团体", 2))[2]
        e.notify_event("new", [], b, {"kind": "团体", "url": "u"}); e.dedupe(); e.flush()
        self.assertEqual(len(e.out), 1); self.assertEqual(e.queue, [])

    def test_reread_only_fills_gaps(self):
        """几家都写过的场次重读时只补缺的，不改已有的。"""
        e = eng(); wb = mock.Mock()
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": D(9).isoformat(), "start": "14:00"}, src("主催", 1))[2]
        e.store.patch(ev["id"], sources=[src("主催", 1), src("团体", 2)]); x, = e.to_reread()
        wb.original.return_value = {"text": show("冬日公演", D(9), "阵容:甲团/乙团/丙团"), "at": now(), "links": []}
        e.reread(wb, x); x, = e.store.events()
        self.assertEqual((x["start"], x["title"], len(x["lineup"]), x["prices"][0]["price"]), ("14:00", "冬日公演", 3, 58)); self.assertEqual(e.to_reread(), [])

    def test_reread_keeps_what_only_the_picture_says(self):
        """总表链接过来的帖子只写了「详见下图」：还是那一场，来源留着；正文写的是别的日子，才是认错了。"""
        for text, left in (("元旦Off会【一宣】🔥\n详见下图", 2), (show("别的公演", D(12)), 1)):
            e = eng(); wb = mock.Mock(); row = {**src("揭示板"), "url": "https://weibo.com/7/B"}
            ev = e.store.upsert({**BLANK, "title": "元旦Off会", "date": D(9).isoformat()}, row)[2]
            e.store.patch(ev["id"], sources=[row, src("团体", 1)], lineup=["甲团"]); x, = e.to_reread()
            wb.original.return_value = {"text": text, "at": now(), "links": [], "author": "甲团_Official"}
            e.reread(wb, x); x = next(x for x in e.store.events() if x["id"] == ev["id"])
            self.assertEqual((len(x["sources"]), x["lineup"]), (left, ["甲团"] * (left > 1)))

    def test_one_days_table_stays_on_that_day(self):
        """一条帖子写了两天，核对过的时间表只是第一天的：重读时不带到第二天去，早先带错的也清掉。"""
        e = eng(); wb = mock.Mock(); a, b = D(9), D(10); url = src("主催", 1)["url"]
        text = f"【冬日祭】\n{a:%Y.%m.%d}\n地点：某某Live House\n开演：13:00\n\n【冬日祭 第二天】\n{b:%Y.%m.%d}\n地点：某某Live House\n开演：13:00"
        wb.original.return_value = {"text": text, "at": now(), "links": [], "author": "某主催"}
        with mock.patch.dict("radar.store.MEND", {url.rpartition("/")[2]: {a.isoformat(): {"rows": [[780, 800, "甲团"]]}}}):
            for d, t in ((a, "冬日祭"), (b, "冬日祭 第二天")):
                x = e.store.upsert({**BLANK, "title": t, "date": d.isoformat()}, {**src("主催", 1), "rows": [[780, 800, "甲团"]]})[2]
                e.store.patch(x["id"], pv=None)
            for x in e.to_reread():
                e.reread(wb, x)
        self.assertEqual({x["date"]: bool(x["sources"][0].get("rows")) for x in e.store.events()}, {a.isoformat(): True, b.isoformat(): False})

    def test_reread_of_a_groups_own_show(self):
        """团体自己的生诞祭没写阵容，第一次按她们自己算，重读也一样；整理过的名字不改回去。"""
        for had, want in (([], ["甲乙团"]), (["甲乙团Alpha"], ["甲乙团Alpha"])):
            e = eng(); wb = mock.Mock(); text = f"【小月生诞祭】\n{D(9):%Y.%m.%d}\n地点：某某Live House\n开演：18:00"
            ev = e.store.upsert({**BLANK, "title": "小月生诞祭", "date": D(9).isoformat(), "lineup": had}, src("团体", 1))[2]; x, = e.to_reread()
            wb.original.return_value = {"text": text, "at": now(), "links": [], "author": "甲乙团_Official"}
            e.reread(wb, x); self.assertEqual(e.store.events()[0]["lineup"], want)

    def test_board_rows_get_a_second_look(self):
        """只有总表写过、详情帖当时没读懂的，规则改进后再读一次，只读一次。"""
        e = eng(); ev = e.store.upsert({**BLANK, "title": "冬日公演", "detail_url": "https://weibo.com/1/a"}, src("揭示板"))[2]
        e.store.patch(ev["id"], detailed=True); e.prune(); self.assertFalse(e.store.events()[0]["detailed"])
        e.store.patch(ev["id"], detailed=True); e.prune(); self.assertTrue(e.store.events()[0]["detailed"])

    def test_organizer_post_corrects_listing_times(self):
        """秀动填的是入场时间；只有一条主催原帖时，时间、状态和开票时间都以它为准。"""
        e = eng(); wb = mock.Mock(); s2 = {**src("秀动"), "url": "https://www.showstart.com/event/7"}
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": D(9).isoformat(), "start": "12:30", "status": "soldout", "sale_at": f"{D(1)}T21:00", "tags": ["免费", "生诞"]}, s2)[2]
        e.store.patch(ev["id"], sources=[s2, src("主催", 1)]); x, = e.to_reread()
        wb.original.return_value = {"text": show("冬日公演", D(9)), "at": now(), "links": []}
        e.reread(wb, x); x, = e.store.events()
        self.assertEqual((x["open"], x["start"], x["status"], x["sale_at"], x["tags"]), ("12:30", "13:00", None, None, ["生诞"]))

    def test_reread_with_several_posts(self):
        """几家都写过、又上了秀动：秀动把入场当开演、只写起售价的，按主催写的改；名字换成新读法。"""
        e = eng(); wb = mock.Mock(); s2 = {**src("秀动"), "url": "https://www.showstart.com/event/7"}; low = [{"name": "起售价", "price": 44}]
        ev = e.store.upsert({**BLANK, "title": "冬日公演", "date": D(9).isoformat(), "start": "12:30", "prices": low}, s2)[2]
        e.store.patch(ev["id"], sources=[s2, src("主催", 1), src("团体", 2)]); x, = e.to_reread()
        wb.original.return_value = {"text": show("冬日公演", D(9)), "at": now(), "links": []}
        e.reread(wb, x); x, = e.store.events()
        self.assertEqual((x["open"], x["start"], [p["name"] for p in x["prices"]]), ("12:30", "13:00", ["预售票"]))
        e.store.patch(x["id"], prices=low, pv=None, sources=[s2, src("主催", 1)]); x, = e.to_reread()
        wb.original.return_value["text"] = "招呼一下大家\n" + show("冬日公演 ONEMAN LIVE", D(9)); e.reread(wb, x)
        self.assertEqual(e.store.events()[0]["title"], "冬日公演 ONEMAN LIVE")

    def test_a_name_that_differs_only_in_symbols(self):
        """总表也写过的一场，名字听总表的；和原帖只差符号的，写法按原帖现在的读法来。"""
        for had, want in (("冬日公演vol.19 💥跨年回", "冬日公演vol.19 跨年回"), ("冬日公演vol.19 跨年特别回", "冬日公演vol.19 跨年特别回")):
            e = eng(); wb = mock.Mock()
            ev = e.store.upsert({**BLANK, "title": had, "date": D(9).isoformat(), "start": "13:00"}, src("主催", 1))[2]
            e.store.patch(ev["id"], sources=[src("主催", 1), {**src("揭示板"), "url": "https://weibo.com/7/B"}]); x, = e.to_reread()
            wb.original.return_value = {"text": show("冬日公演vol.19 💥跨年回💥", D(9)), "at": now(), "links": []}
            e.reread(wb, x)
            self.assertEqual(e.store.events()[0]["title"], want)

    def test_blocked_reread_is_tried_again(self):
        e = eng(); wb = mock.Mock(); wb.original.side_effect = sources.Blocked("HTTP 432")
        e.store.upsert({**BLANK, "title": "冬日公演"}, src("主催", 1)); x, = e.to_reread()
        with self.assertRaises(sources.Blocked):
            e.reread(wb, x)
        self.assertEqual(len(e.to_reread()), 1)

    def test_skipped_posts_get_a_second_look(self):
        """规则改进后，以前跳过的帖子再看一遍：昨天的推一次，更早的只放上网页。"""
        e = eng(); wb = mock.Mock(); old = "2020-01-01T00:00:00"
        a = post(text=show("春日公演", D(9)), author="眠梦莉丝IDOLworks", secs=86400, id="wb:1:1", url="https://weibo.com/9/A")
        c = post(text=show("旧日公演", D(11)), author="眠梦莉丝IDOLworks", secs=12 * 86400, id="wb:3:1", url="https://weibo.com/9/C")
        b = post(text="今天也辛苦啦,晚安", author="眠梦莉丝IDOLworks", secs=3 * 86400, id="wb:2:1", url="https://weibo.com/9/B")
        e.store.meta("seeded:uid:9", "1")
        for p in (a, b, c):
            e.store.is_new(p["id"])
        e.store.db.execute("UPDATE seen SET at=?", (old,)); e._take_posts(wb, [a, b, c], "uid:9", e.role_of); self.assertEqual(e.store.events(), [])
        e.prune(); e.store.meta("rules_at", (now() + dt.timedelta(seconds=1)).isoformat()); e._take_posts(wb, [a, b, c], "uid:9", e.role_of)
        self.assertEqual([x["title"] for x in e.store.events()], ["春日公演", "旧日公演"]); e.flush(); self.assertEqual(len(e.out), 1); self.assertIn("春日公演", e.out[0][0])
        e.store.meta("rules_at", now().isoformat()); e._take_posts(wb, [a, b, c], "uid:9", e.role_of); e.flush(); self.assertEqual(len(e.out), 1)

    def test_listing_matches_by_name_and_time(self):
        """主催和秀动写的演出名不同：同一分钟开演，再加上名字或场地对得上，就是同一场。"""
        d = D(9).isoformat(); a = lambda title, venue=None, by=None, n=0, start="18:00": {**BLANK, "date": d, "title": title, "venue": venue, "start": start, "lineup": [f"团{i}" for i in range(n)], "sources": [src(*by)] if by else []}
        same = [(a("星焰家族小偶像", "We Show Live", ("主催", 1, "BlazeStarFactory_星焰工厂"), 19), {**a("BlazeStarFactory&Glitch Reset 周年庆", "WeShow Live"), "lineup": ["Glitch-Reset"]}),
                (a("THE INFINITE PARADE 梦花火", None, ("团体", 1, "夢花火YUMEHANABI_official")), a("夢花火YUMEHANABI 2nd Anniversary Oneman", "新世界树剧场")),
                (a("放課後の革命 Vol.19", "西安·VeinLab未来俱乐部"), a("放課後Season Vol.19", "VeinLab未来俱乐部")),
                (a("GLORY星际搭车指南 Vol.55", "Mask Livehouse"), a("GLORY星际搭车指南 Vol.56", "MASK"))]
        for x, y in same:
            self.assertTrue(same_event(x, y), x["title"]); self.assertTrue(same_event(y, x)); self.assertFalse(same_event(x, {**y, "start": "14:00"}), x["title"])
        self.assertFalse(same_event(a("绮丽偶像日mini Vol.220", "新世界城十二夜剧场"), a("绮丽偶像日mini Vol.224", "新世界城聚一场8号馆")))
        self.assertFalse(same_event(a("冬日公演", "MAO"), a("别的乐队专场", "MAO")))

    def test_lowest_price_follows_the_listing(self):
        e = eng(); i = {**ss(7, "地下偶像冬日公演", D(9).isoformat()), "price": 9}; e.take_listings([i], True); e.flush()
        e.take_listings([{**i, "price": 9.9}], True); e.flush(); x, = e.store.events()
        self.assertEqual((x["prices"], len(e.out)), ([{"name": "起售价", "price": 9.9}], 1))

    def test_plan_then_announcement(self):
        """主催先发日程，名字以后才定：先占位，公布后换成正式的，不留两条。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        text = f"近期活动预告🎫\n{l(2)} 成都·?🎂\n{l(5)} 广州·喜邻里\n{l(7)} 广州·喜邻里🎂\n{l(9)} 广州·唐人馆\n{l(9)} 成都·?\n事务所旗下团体\n@永昼Eternal"
        plan = post(text=text, author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A", mentions=["永昼Eternal"])
        e = eng(); e.store.upsert({**BLANK, "date": D(7).isoformat(), "title": "VERGE · 永昼Eternal Oneman"}, src("揭示板", 3)); e.flush(); e.out.clear()
        e.ingest_post(plan, "主催"); e.prune(); e.flush()
        self.assertEqual([(x["date"], x["title"], x["venue"]) for x in e.store.events() if x.get("plan")], [(D(2).isoformat(), "成都 生诞演出（名字待公布）", None), (D(5).isoformat(), "喜邻里 演出（名字待公布）", "喜邻里"), (D(9).isoformat(), "唐人馆 演出（名字待公布）", "唐人馆"), (D(9).isoformat(), "成都 演出（名字待公布）", None)])
        self.assertEqual(len(e.out), 1); self.assertEqual(e.to_reread(), []); e.out.clear()
        e.ingest_post(post(text=show("岁末 LIVE", D(5), city="广州·粤发LIVE"), author="夏至Official", id="wb:2:0", url="https://weibo.com/9/B"), "主催"); e.flush()
        x, = [x for x in e.store.events() if x["date"] == D(5).isoformat()]; self.assertEqual((x["title"], x["venue"], x["plan"]), ("岁末 LIVE", "广州·粤发LIVE", None)); self.assertTrue(e.out[0][0].startswith("主催已官宣｜"))
        e.ingest_post(post(text=show("永昼Eternal 新年 LIVE", D(9), city="广州市别处"), author="永昼Eternal", id="wb:3:0", url="https://weibo.com/8/C"), "团体"); e.prune()
        e.ingest_post(plan, "主催"); e.prune()
        self.assertEqual([x["title"] for x in e.store.events() if x["city"] == GZ], ["岁末 LIVE", "VERGE · 永昼Eternal Oneman", "永昼Eternal 新年 LIVE"])

    def test_several_groups_going_to_the_same_place(self):
        """官宣以前：两个团都写着同一天同一个场地，或者三个团写着同一座城市，先占个位；公布了换成正式的，占位不推送。"""
        e, d = eng(), lambda n: f"{D(n).month}.{D(n).day}"
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"]
        e.homes.known.update({n.lower(): f"90000000{i}" for i, n in enumerate(names)})
        def says(i, text, n=1, ago=2): e.cast.route(post(text=f"近期行程:\n{text}", author=f"{names[i]}_official", uid=f"90000000{i}", id=f"wb:9{i}{n}:0", url=f"https://weibo.com/90000000{i}/P{i}{n}", secs=ago * 3600))
        held = lambda: sorted((x["date"], x["city"], x["venue"], sorted(x["lineup"])) for x in e.store.events() if x.get("act") == engine.MET)
        says(0, f"{d(9)} 上海 世界树🎂\n{d(12)} 广州"); e.settle_plans()
        self.assertEqual(held(), [(D(9).isoformat(), "上海", "新世界树剧场", names[:1])])  # 只有一个团：写明了场馆的先占，只写了城市的不占
        says(1, f"{d(9)} 新世界树剧场\n{d(12)} 广州"); says(2, f"{d(12)} 广州\n{d(9)} 上海"); e.settle_plans()
        tree, gz = (D(9).isoformat(), "上海", "新世界树剧场", names[1:2] + names[:1]), (D(12).isoformat(), GZ, None, names[2:3] + names[1:2] + names[:1])
        tree, gz = (*tree[:3], sorted(tree[3])), (*gz[:3], sorted(gz[3]))
        self.assertEqual(held(), [tree, gz])
        e.settle_plans(); e.flush()
        self.assertEqual((held(), e.out), ([tree, gz], []))
        says(2, f"{d(12)} 深圳", ago=1); e.settle_plans()  # 同一条行程改了，广州只剩两个团
        self.assertEqual(held(), [tree])
        old = next(x for x in e.store.events() if x.get("act") == engine.MET); e.store.patch(old["id"], starred=True)
        e.ingest_post(by(show("星之夜 Vol.3", D(9), "出演团体:甲团Alpha/乙团Beta/丁团Delta", "上海·新世界树剧场(黄浦区南京西路2-68号)"), 5), "主催"); e.settle_plans()
        new = [x for x in e.store.events() if x["date"] == D(9).isoformat()]
        self.assertEqual([(x["title"], x["starred"], x.get("act")) for x in new], [("星之夜 Vol.3", True, None)])
        self.assertIn(f"{old['id']}|{old['first_seen']}", new[0]["was"])
        e.settle_plans(); self.assertEqual(held(), [])

    def test_two_rooms_of_one_hall(self):
        """同一家场馆的两个厅各办各的：起先都只写了场馆，照日子并在一场；后来四个团写明「Pro厅」、一个写「mini厅」，她去的是另一场。"""
        e, day = eng(), f"{D(9).month}.{D(9).day}"
        names = [f"{c}团{x}" for c, x in zip("甲乙丙丁戊己庚辛壬", ("Alpha", "Beta", "Gamma", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India"))]
        e.homes.known.update({n.lower(): f"90000020{i}" for i, n in enumerate(names)})
        def says(i, where, n): e.cast.route(post(text=f"近期行程\n{day} 成都 {where}", author=names[i], uid=f"90000020{i}", id=f"wb:8{i}{n}:0", url=f"https://weibo.com/90000020{i}/R{i}{n}", secs=9000 - n))
        e.store.upsert({**BLANK, "title": "某夏 主催演出（名字待公布）", "date": D(9).isoformat(), "city": "成都", "venue": None, "start": None, "lineup": names[:5]}, src("主催"))
        e.store.patch(e.store.events()[0]["id"], plan=["某夏"], met=names[:5])
        have = lambda: sorted(sorted(x["lineup"]) for x in e.store.events())
        for i in range(5):
            says(i, "不歪艺术空间", 0)
        e.settle_plans(); self.assertEqual((have(), e.store.events()[0]["lent"]), ([sorted(names[:5])], "不歪艺术空间"))
        for i in range(5):
            says(i, "不歪艺术空间" + ("Pro厅" if i else "(mini厅)"), 1)
        for i in (5, 6, 7, 8):
            says(i, "", 1)
        e.settle_plans(); e.settle_plans(); self.assertEqual(have(), sorted([sorted([names[0], *names[5:]]), sorted(names[1:5])]))
        self.assertEqual([(x["venue"], x["lent"]) for x in e.store.events() if names[1] in x["lineup"]], [(None, "不歪艺术空间 Pro厅")])
        self.assertEqual(e.converge(), 0)

    def test_a_birthday_in_the_plan_and_on_her_own_page(self):
        """主办的日程里写着「南宁🎂」，来的团自己也预告了「南宁 ???🎂」：网页上合成一条；日程里没写🎂的、寿星不在里面的，不合。"""
        for tags, who, n in ((["生诞"], ["甲团Alpha", "乙团Beta"], 1), ([], ["甲团Alpha", "乙团Beta"], 2), (["生诞"], ["乙团Beta", "丙团Gamma"], 2)):
            e, day = eng(), D(9).isoformat()
            e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002", "丙团gamma": "900000003"}
            at = {**BLANK, "date": day, "city": "南宁", "venue": None, "start": None}
            e.store.upsert({**at, "title": "某某 Idol Party", "lineup": who, "tags": tags}, src("主催")); a = e.store.events()[0]["id"]
            e.store.upsert({**at, "title": "甲团Alpha 生诞", "lineup": ["甲团Alpha"], "tags": ["生诞"], "plan": ["甲团Alpha"], "act": "900000001"}, {**src("团体"), "url": "https://weibo.com/900000001/B"})
            b = next(x["id"] for x in e.store.events() if x["id"] != a)
            e.store.patch(a, plan=["某某"], met=who); e.store.patch(b, plan=["甲团Alpha"], act="900000001")
            e.settle_plans(); rows = cloud.fold(e.store.events())
            self.assertEqual((len(rows), any({*who, "甲团Alpha"} == {*x["lineup"]} for x in rows)), (n, n == 1 or tags == []), (tags, who))
            self.assertEqual(e.converge(), 0)
        e, day = eng(), D(9).isoformat()  # 旗下的两个团：一个另发了预告、写明了在哪，一个只写了行程，活动名都空着
        e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002", "丙团gamma": "900000003"}
        at = {**BLANK, "date": day, "city": "南宁", "start": None}; hall = "南宁市某某区某某汇候朋现场"
        e.store.upsert({**at, "title": "某某 Idol Party", "venue": None, "lineup": [], "tags": ["生诞"]}, src("主催")); a = e.store.events()[0]["id"]
        for i, (n, v) in enumerate((("丙团Gamma", None), ("甲团Alpha", hall))):
            u = {"甲团Alpha": "900000001", "丙团Gamma": "900000003"}[n]
            _, _, x = e.store.upsert({**at, "title": f"{n} 生诞", "venue": v, "lineup": [n], "tags": ["生诞"], "plan": [n], "act": u}, {**src("团体"), "url": f"https://weibo.com/{u}/B{i}"})
            e.store.patch(x["id"], plan=[n], act=u)
        e.store.patch(a, plan=["某某", "甲团alpha", "乙团beta", "丙团gamma"])
        e.cast.route(post(text=f"近期行程\n{D(9).month}.{D(9).day} 南宁\n{D(12).month}.{D(12).day} 南京", author="乙团Beta", uid="900000002", id="wb:81:0", url="https://weibo.com/900000002/Y"))
        e.settle_plans(); e.settle_plans(); [x] = [x for x in cloud.fold(e.store.events()) if x["date"] == day]
        self.assertEqual((sorted(x["lineup"]), x["venue"]), (sorted(["甲团Alpha", "乙团Beta", "丙团Gamma"]), hall))

    def test_a_night_of_old_songs(self):
        """办地偶拼盘的主办发的「跨年金曲晚会」：一个团也没写，通篇没提偶像、特典，不收；写了的照收。"""
        for more, n in (("", 0), ("\n出演团体:甲团Alpha/乙团Beta", 1), ("\n特典会:21:00", 1)):
            e = eng(); d = D(9)
            e.ingest_post(post(text=f"【跨年金曲晚会】\n📍演出地点:某声空间(天津市南开区某某道46号)\n📅演出日期:{d.year}年{d.month}月{d.day}日晚\n⏰开演时间:START 20:00\n🎫票务信息:早鸟票 99{more}", author="某离电波", uid="99", id="wb:71:0", url="https://weibo.com/99/S"), "主催")
            self.assertEqual(len(e.store.events()), n, more)

    def test_the_number_of_the_hall_is_filled_in(self):
        """主办只写了大楼和门牌，来的团写明了几号馆：换成写得细的，不算变更；反过来不换，写着别处的也不换。"""
        road, five = "又又中心(某区某某路823号(地铁站8号口旁))", "又又中心 某区某某路823号又又中心B1F 5号馆"
        for a, b, want in ((road, five, five), (five, road, five), (road, "聚一场8号馆", road)):
            e = eng(); at = dict(title="某某冬日大特典会", date=D(9).isoformat(), city="上海", start="13:00", lineup=["甲团", "乙团"])
            e.store.upsert({**BLANK, **at, "venue": a}, src("主催"))
            _, changes, x = e.store.upsert({**BLANK, **at, "venue": b}, {**src("团体"), "author": "甲团", "url": "https://weibo.com/8/K"})
            self.assertEqual((x["venue"], changes), (want, []), (a, b))

    def test_a_stage_time_without_a_place(self):
        """城里那天只有一处占位、没有公布别的场：只写了几点上台、没写在哪的团，时间又正好空着，就是那里的；撞了时间、离得太远、没写几点的，都不算。"""
        def held(*more, **o):
            e, day = eng(), f"{D(9).month}.{D(9).day}"
            for i, (n, where, at) in enumerate([("甲团", "上海 世界树", "14:00-14:15"), ("乙团", "上海 世界树", "14:20-14:35"), ("丙团", "上海 世界树", "18:00-18:20"), *more]):
                e.homes.known[n] = f"90000010{i}"
                p = post(text=f"近期行程\n{day} {where}\n演出时间:{at}" if at else f"近期行程\n{day} {where}", author=n, uid=f"90000010{i}", id=f"wb:7{i}:0", url=f"https://weibo.com/90000010{i}/Q{i}")
                e.cast.route(p); e.cast.hear(p)
            if o:
                e.store.upsert({**BLANK, "title": "某某之夜", "date": D(9).isoformat(), "city": "上海", "venue": "又又中心", "lineup": ["戊方", "己方", "庚方"], **o}, src("主催"))
            e.converge(); e.converge()
            return sorted(next(x["lineup"] for x in e.store.events() if x.get("act") == engine.MET and x["venue"] == "新世界树剧场"))
        base = ["丙团", "乙团", "甲团"]
        self.assertEqual(held(("丁团", "上海", "16:00-16:20")), sorted([*base, "丁团"]))
        for w in (("丁团", "上海", "14:20-14:40"), ("丁团", "上海", "21:00-21:20"), ("丁团", "上海", "")):
            self.assertEqual(held(w), base, w)
        self.assertEqual(held(("丁团", "上海", "16:00-16:20"), start="13:00"), sorted([*base, "丁团"]))  # 另一场的阵容已经公布全了，没有她
        self.assertEqual(held(("丁团", "上海", "16:00-16:20"), lineup=["戊方"]), base)  # 另一场的阵容还没公布全

    def test_a_guest_says_the_whole_show_is_off(self):
        """「原定1.1在某地举行的「第四届 某某 LIVE」不得已取消」：来演的团在自己主页说的，写着那一场的名字，就是整场不办了；主办后来又发过的听主办的。只说自己原定的取消了，算她们不来。"""
        day, was = D(5), f"{D(5).year}.{D(5).month}.{D(5).day}"
        def told(line, title="第四届星光 LIVE", **kw):
            e = eng(); e.homes.known["甲团"] = "900000101"
            e.store.upsert({**BLANK, "title": title, "date": day.isoformat(), "city": GZ, "venue": "某某小镇", "lineup": ["甲团", "乙团"]}, {**src("主催"), "at": kw.pop("at", (now() - dt.timedelta(days=9)).isoformat())})
            e._heard_off(post(text=f"‼️重要通知‼️\n\n因一些不可抗力因素\n{line}\n希望原本要来参加活动的宝宝们千万不要跑空了呀!\n\n▪️已购买电切的宝宝也会通过平台全额退款~", author="甲团", uid="900000101", id="wb:72:0", url="https://weibo.com/900000101/Q2", at=now() - dt.timedelta(hours=1), **kw))
            e.flush(); x, = e.store.events(); return x.get("status"), list(x.get("out") or ()), [t.split("｜")[0] for t, *_ in e.out]
        for line in (f"原定{was}在广州花田小镇举行的「第四届 星光 LIVE」不得已取消", f"很遗憾,原定于{day.month}月{day.day}日举办的第四届星光LIVE取消", f"接主办通知,{day.month}月{day.day}日举办的『第四届星光LIVE』因故取消"):
            self.assertEqual(told(line), ("cancelled", [], ["状态"]), line)
        self.assertEqual(told(f"原定{day.month}月{day.day}日的「第四届星光 LIVE」取消")[:2], (None, ["甲团"]))
        for line in (f"原定{D(6).month}月{D(6).day}日举办的「第四届星光 LIVE」取消", "「第五届星光 LIVE」取消", f"{day.month}月{day.day}日举办的「第四届星光 LIVE」取消限购", f"{day.month}月{day.day}日举办的「第四届星光 LIVE」照常,特典会取消", "如「第四届星光 LIVE」取消将全额退款"):
            self.assertEqual(told(line)[:2], (None, []), line)
        line = f"原定{was}在广州花田小镇举行的「第四届 星光 LIVE」不得已取消"
        self.assertEqual(told(line, at=now().isoformat())[:2], (None, []))
        self.assertEqual(told(line, said={"author": "丙", "uid": "3", "at": now(), "text": "x", "url": "y"})[:2], (None, []))

    def test_the_show_is_in_the_past_list(self):
        """「【历史行程】」下面写着去年元旦的「1.1 上海 某某 IDOL Fes」：不是今年元旦这一场；早先认错的去掉。"""
        e = eng(); day = D(9)
        e.store.upsert({**BLANK, "title": "某某星光 IDOL Fes", "date": day.isoformat(), "city": "上海", "venue": "新世界树剧场", "lineup": ["戊方", "己方"]}, src("主催"))
        e.homes.known["甲团"] = "900000101"
        say = lambda text: post(text=text, author="甲团", uid="900000101", id="wb:71:0", url="https://weibo.com/900000101/Q1")
        old = f"关于甲团\n出席成员:全员\n【近期行程】\n{D(12).month}.{D(12).day} 南京\n【历史行程】\n{day.month}.{day.day} 上海 某某星光 IDOL Fes\n{D(20).month}.{D(20).day} 杭州"
        came = lambda: next(iter(e.store.events())).get("came") or {}
        e._by_title(say(old)); self.assertEqual(came(), {})
        e._by_title(say(old.replace("【历史行程】", "【行程】"))); self.assertEqual(came(), {"甲团": "https://weibo.com/900000101/Q1"})
        for head in ("【历史行程】", "┈┈┈ ♰.往 期 行 程.♰ ┈┈┈"):  # 标题每个字之间空一格的也一样
            e._by_title(say(old.replace("【历史行程】", "【行程】"))); self.assertTrue(came())
            e._by_title(say(old.replace("【历史行程】", head))); self.assertEqual((came(), next(iter(e.store.events()))["lineup"]), ({}, ["戊方", "己方"]))

    def test_the_lineup_is_only_on_the_poster(self):
        """「1.23 郑州【🍚生诞】」先占了位；主办发了公告，来的团只印在海报上：是同一场。"""
        e, day = eng(), D(9).isoformat(); e.homes.known["甲团"] = "900000001"
        e.store.upsert({**BLANK, "title": "甲团 小红 生诞", "date": day, "city": "郑州", "lineup": ["甲团"]}, src("团体"))
        e.store.patch(e.store.events()[0]["id"], act="900000001", plan=["甲团"])
        e.store.upsert({**BLANK, "title": "心跳闪耀vol.4", "date": day, "city": "郑州", "venue": "TZ HOUSE", "lineup": []}, src("主催", 2))
        new = next(x for x in e.store.events() if x["title"] == "心跳闪耀vol.4")
        e.settle_plans(); self.assertEqual(len(e.store.events()), 2)
        e.store.meta(f"bill:{new['id']}", '["乙团", "甲团", "丙团"]')
        e.settle_plans(); self.assertEqual([x["title"] for x in e.store.events()], ["心跳闪耀vol.4"])

    def test_a_name_mistyped_on_the_ticket_page(self):
        """秀动上把「甲甲星SKStern」打成了「甲甲星SKStem」：存的时候就改对，她们先占位的生日 SP 才并得进去；谁也不像的新团照原样。"""
        e, day = eng(), D(9).isoformat(); e.homes.known["甲甲星skstern"] = "900000001"; e.store.learn_groups(["甲甲星SKStern"] * 3)
        e.store.upsert({**BLANK, "title": "甲甲星 莫莫生日SP", "date": day, "city": "武汉", "lineup": ["甲甲星SKStern"]}, src("团体"))
        e.store.patch(e.store.events()[0]["id"], act="900000001", plan=["甲甲星SKStern"])
        e.store.upsert({**BLANK, "title": "某某 Live Vol.1", "date": day, "start": "13:00", "city": "武汉", "venue": "武汉 VOX LIVEHOUSE", "lineup": ["SeaFoam", "甲甲星SKStem", "新来的团"]}, {**src("秀动", 2), "author": "秀动"})
        e.prune()
        self.assertEqual([(x["title"], x["lineup"]) for x in e.store.events()], [("某某 Live Vol.1", ["SeaFoam", "甲甲星SKStern", "新来的团"])])

    def test_five_groups_in_town_beside_one_groups_own_day(self):
        """广州那天有一场某团自己的生诞祭（没写在哪）：五个团都写着「广州 ???」，是另一场拼盘；只有三个的，说不准。"""
        for who, n in (("甲乙丙丁戊", 1), ("甲乙丙", 0)):
            e = eng(); e.store.upsert({**BLANK, "title": "小紫生诞祭&己方 BANDSET", "date": D(9).isoformat(), "city": GZ, "lineup": ["己方"]}, src("团体"))
            self.going(e, {f"{c}团": "广州 ???" for c in who}); e.settle_plans(); e.settle_plans()
            self.assertEqual(len([x for x in e.store.events() if x.get("act") == engine.MET and x["city"] == GZ]), n, who)

    def test_a_birthday_notice_does_not_hide_the_shared_day(self):
        """那天已经有别的团的生日预告、或者一场专场：几个团都写着那座城市，照样占位；有一场没公布阵容的拼盘，就先不占。"""
        for had, more, n in (({"title": "戊团 小红 生诞", "lineup": ["戊团"]}, {"act": "900000009", "plan": ["戊团"]}, 1), ({"title": "戊团 Mini Oneman-Live", "lineup": []}, {}, 1), ({"title": "某夏 主催演出（名字待公布）", "lineup": []}, {}, 0)):
            e, day = eng(), D(9)
            e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002", "丙团gamma": "900000003"}
            e.store.upsert({**BLANK, "date": day.isoformat(), "city": GZ, "start": None, "venue": None, **had}, src("团体"))
            if more:
                e.store.patch(e.store.events()[0]["id"], **more)
            for i, x in enumerate(("甲团Alpha", "乙团Beta", "丙团Gamma"), 1):
                e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} 广州", author=x, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
            e.converge()
            self.assertEqual(sum(x.get("act") == engine.MET for x in e.store.events()), n, had["title"])
        for i, x in ((4, "丁团Delta"),):  # 「某夏」预告的自家场次，别家来了四个团：多半是另一场
            e.homes.known[x.lower()] = "900000004"
            e.store.patch(e.store.events()[0]["id"], plan=["某夏"])
            e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} 广州", author=x, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
            e.converge()
            self.assertEqual(sum(x.get("act") == engine.MET for x in e.store.events()), 1)

    def test_a_schedule_that_names_the_show(self):
        """行程里写了活动的名字：「杭州（参与年会汇报成员…）」去的就是那天的年会，不另外占位；只写了城市的照旧，别人的专场不算。"""
        e, day = eng(), D(9)
        e.homes.known |= {f"{x}团{y}": f"90000000{i}" for i, (x, y) in enumerate((("甲", "alpha"), ("乙", "beta"), ("丙", "gamma")), 1)}
        blank = {**BLANK, "date": day.isoformat(), "city": "杭州", "start": "14:00"}
        e.store.upsert({**blank, "title": "2026杭州某某线文化年会", "venue": "某某会议室", "lineup": ["戊团"]}, src("主催"))
        e.store.upsert({**blank, "title": "某某线 Oneman Live 专场", "venue": "某某剧场", "lineup": ["己团"]}, src("主催"))
        when = f"{day.month}月{day.day}日"
        for i, n, say in ((1, "甲团Alpha", f"【{when}·周四】\n📍杭州(具体时间地点请dm)\n参与年会汇报成员|红白\n年会服装|青花瓷"), (2, "乙团Beta", f"{when} 【杭州】某某线文化年会"), (3, "丙团Gamma", f"{when} 杭州")):
            e.cast.route(post(text=f"本周行程\n{say}\n1月30日 上海", author=n, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        e.converge()
        self.assertEqual({x["title"]: sorted(x["lineup"]) for x in e.store.events()}, {"2026杭州某某线文化年会": ["乙团Beta", "戊团", "甲团Alpha"], "某某线 Oneman Live 专场": ["己团"]})
        self.assertEqual(e.converge(), 0)

    def test_the_name_below_the_city(self):
        """「———2026.12.31 in杭州———」隔一行才是「『某某年会』」：跟置顶那条「12.31 杭州 跨年」先听哪条都一样，去的是年会。"""
        day = D(9); d = f"{day.month}.{day.day}"
        week = dict(text=f"【本周活动预告】\n————{day.year}.{d} in杭州———\n\n『2026杭州某某线文化年会』\n出席成员:\n【汇报时间】00:25-00:40", id="wb:91:0", url="https://weibo.com/900000001/P1", secs=10800)
        top = dict(text=f"💡近期行程💡\n{d} 杭州 跨年\n1.30 上海", id="wb:92:0", url="https://weibo.com/900000001/P2", secs=3600)
        for says in ((week, top), (top, week)):
            e = eng(); e.homes.known["甲团alpha"] = "900000001"
            e.store.upsert({**BLANK, "date": day.isoformat(), "city": "杭州", "start": "14:00", "title": "2026杭州某某线文化年会", "venue": "某某会议室", "lineup": ["戊团"]}, src("主催"))
            for s in says:
                e.cast.route(post(author="甲团Alpha", uid="900000001", **s))
            e.converge()
            self.assertEqual([sorted(x["lineup"]) for x in e.store.events()], [["戊团", "甲团Alpha"]], says[0]["id"])

    def test_read_once_more_as_new(self):
        """规则改进以前收过的帖子，线索表里记着「重读」：场次也当新帖再读一遍，只读一次。"""
        e, day, url = eng(), D(9), "https://weibo.com/8/A"; e.homes.known["甲团alpha"] = "8"
        p = dict(text=f"【重要公告】\n剩余演出场次如下:\n{day.month}月{day.day}日 成都Oneman Live", author="甲团Alpha", id="wb:8:0", url=url, uid="8")
        e.store.is_new("wb:8:0"); e.store.meta("visit:A", (now() - dt.timedelta(hours=2)).isoformat()); wb = mock.Mock(); wb.original.side_effect = lambda _: post(**p); wb.comments.return_value = []
        have = lambda: [(x["title"], x["city"]) for x in e.store.events()]
        with mock.patch("radar.engine.time.sleep"):
            for mark, want in ((["b"], []), (["重读"], [("甲团Alpha Oneman Live", "成都")])):
                with mock.patch("radar.engine.LEADS", [[url, "团体", *mark]]):
                    e.visit(wb, url, "团体"); self.assertEqual(have(), want, mark)
            with mock.patch("radar.engine.LEADS", [[url, "团体", "重读"]]), mock.patch.object(e, "ingest_post", side_effect=AssertionError):
                e.visit(wb, url, "团体")

    def test_a_line_of_her_schedule_is_the_show_there(self):
        """「活动:跨年夜 地点:扩列 演出时间:21:15-21:30」：那天在那里、名单里有她们的那一场，不另立一张；后两天写着成都，也不借给这一天。"""
        a, b = D(3), D(4); w = lambda d, act, at, t, k: f"📅日期:{d.year}年{d.month:02d}月{d.day:02d}日\n🎫活动:{act}\n🎫详情:\n🏝️地点:{at}\n⏰演出时间:{t}\n⏰物贩时间:{k}\n👸出席成员:💛🖤🩷\n👗本场衣装:豹纹\n\n"
        p = dict(text=w(a, "跨年夜‼️", "扩列", "21:15-21:30", "平特") + w(b, "", "成都", "", ""), author="甲团Alpha", uid="8", id="wb:8:0", url="https://weibo.com/8/A")
        for venue, names, want in (("扩列Space", ["乙团", "丙团", "甲团Alpha"], ["跨年活动"]), ("扩列Space", ["乙团", "丙团", "丁团"], ["跨年夜", "跨年活动"]), ("坚果NUTS", ["乙团", "丙团", "甲团Alpha"], ["跨年夜", "跨年活动"]), (None, ["乙团", "丙团", "甲团Alpha"], ["跨年夜", "跨年活动"])):
            for late in (0, 1):
                e = eng(); e.homes.known["甲团alpha"] = "8"; e.cfg["weibo"]["accounts"].append({"name": "甲团Alpha", "uid": "8", "role": "团体"})
                put = lambda: e.store.upsert({**BLANK, "date": a.isoformat(), "city": "重庆", "title": "跨年活动", "venue": venue, "lineup": names}, src("团体", 5, author="别的团"))
                late or put(); e.ingest_post(post(**p), "团体"); late and put(); e.dedupe()
                self.assertEqual(sorted(x["title"] for x in e.store.events() if x["date"] == a.isoformat()), sorted(want), (venue, names, late))
                self.assertEqual({x["city"] for x in e.store.events() if x["date"] == a.isoformat()}, {"重庆"})

    def test_a_song_teaser_is_about_the_show_she_told(self):
        """「♪《某某天国》8人 ver.」末尾一句「2027.01.02|无锡」：她们自己早就发过那天在无锡的一场拼盘，说的就是那场；那场是别人发的、或者说的是自己的生诞祭，另算。"""
        day = D(3)
        for who, title, want in (("甲团Alpha", "某某天国", ["迎新公演"]), ("别的团", "某某天国", ["某某天国", "迎新公演"]), ("甲团Alpha", "莫莫生诞祭", ["莫莫生诞祭", "迎新公演"])):
            e = eng(); e.homes.known["甲团alpha"] = "8"
            e.store.upsert({**BLANK, "date": day.isoformat(), "city": "无锡", "title": "迎新公演", "start": "13:00", "venue": "某某MONO 负一楼舞台", "lineup": ["乙团", "丙团", "甲团Alpha"]}, src("团体", 5, author=who))
            e.store.upsert({**BLANK, "date": day.isoformat(), "city": "无锡", "title": title, "lineup": ["甲团Alpha"]}, src("团体", 6, author="甲团Alpha"))
            e.dedupe()
            self.assertEqual(sorted(x["title"] for x in e.store.events()), sorted(want), (who, title))

    def test_the_hall_and_the_address_the_other_way_round(self):
        """主催写「某馆(mini厅) - 某路8号」，团体的行程写「某路8号某馆.Mini厅」：同一处，名单里又有她们，不另立一张。"""
        a, b, hall = D(3), D(4), "成都市武侯区高升桥东路8-16号A座3层不歪艺术空间.Mini厅"
        day = lambda d, act, at, t: f"【{d.year}.{d.month}.{d.day}】\n\n🎮活动:{act}\n\n🕹地点:{at}\n\n🕧演出时间:{t}\n\n*本番演出后平特➕终特\n*服装\n私服自搭\n_______\n\n"
        for names, at, want in ((["乙团", "丙团", "甲团Alpha"], hall, ["某某Fes 新年场"]), (["乙团", "丙团", "丁团"], hall, ["某某Fes 新年场", "红白之夜"]), (["乙团", "丙团", "甲团Alpha"], "成都市锦江区某某路9号扩列Space", ["某某Fes 新年场", "红白之夜"])):
            e = eng(); e.homes.known["甲团alpha"] = "8"; e.cfg["weibo"]["accounts"].append({"name": "甲团Alpha", "uid": "8", "role": "团体"})
            e.store.upsert({**BLANK, "date": b.isoformat(), "city": "成都", "title": "某某Fes 新年场", "start": "13:20", "open": "12:50", "venue": "不歪艺术空间(mini厅) - 成都市武侯区高升桥东路8-16号A座3层", "lineup": names}, src("主催", 5, author="别的主催"))
            e.ingest_post(post(text="本周内测任务发布!\n\n" + day(a, "🎤 某岛 IDOL LIVE Vol.32 🎤", hall, "14:50-15:10") + day(b, "甲企划×乙事务所 Present\n\n🎇红白之夜🎇\n ~丙团 出道100日記念~", at, "18:00-18:20"), author="甲团Alpha", uid="8", id="wb:8:0", url="https://weibo.com/8/A"), "团体"); e.dedupe()
            self.assertEqual(sorted(x["title"] for x in e.store.events(b.isoformat()) if x["date"] == b.isoformat()), sorted(want), (names, at))

    def test_a_bare_line_of_one_group_does_not_push_the_city_out(self):
        """八个团都写着成都：其中一个团另发了一行「跨年夜」，没说几点、没有票价、没有阵容，占的位照旧；主催发的、团少的，还是说不准。"""
        for kind, n, want in (("团体", 8, 2), ("主催", 8, 1), ("团体", 6, 1)):
            e = eng(); e.store.upsert({**BLANK, "title": "跨年夜", "date": D(9).isoformat(), "city": "成都", "venue": "某小馆", "lineup": []}, src(kind))
            self.going(e, {x + "团": "成都" for x in "甲乙丙丁戊己庚辛"[:n]}); self.assertEqual(len(self.settled(e)), want, (kind, n))

    def test_read_once_more_with_the_new_names(self):
        """早先照旧读法收下的，名字写成了栏目名：「重读」以后换成新的读法。"""
        e, day, url = eng(), D(9), "https://weibo.com/8/A"; m = f"{day.month}.{day.day}"
        p = dict(text=f"【星光厂live情报】新年特别场\n\n🆓无料观演!\n\n{m} 偶像日\n15:00-15:15 甲团Alpha\n15:15-15:30 乙团Beta\n\n地址:上海市闵行区百联南方4楼星光厂", author="星光厂", id="wb:8:0", url=url, uid="8")
        e.ingest_post(post(**p), "主催"); x = e.store.events()[0]; self.assertEqual(x["title"], "星光厂 新年特别场")
        e.store.patch(x["id"], title="星光厂live情报"); e.store.is_new("wb:8:0"); wb = mock.Mock(); wb.original.side_effect = lambda _: post(**p); wb.comments.return_value = []
        with mock.patch("radar.engine.time.sleep"):
            for mark, want in ((["b"], "星光厂live情报"), (["重读"], "星光厂 新年特别场")):
                with mock.patch("radar.engine.LEADS", [[url, "主催", *mark]]):
                    e.visit(wb, url, "主催"); self.assertEqual([y["title"] for y in e.store.events()], [want], mark)

    def test_her_own_group_is_there_on_her_birthday(self):
        """「某某企划 & 甲团 小夜生日sp / 参演团体:…」只点了来帮忙的团：自己也在；早先收漏了的补上，写了来不了的不补。"""
        e, d = eng(), D(5); e.homes.known |= {"甲团alpha": "8"}
        says = post(text=f"某某企划 live&甲团Alpha 小夜生日sp\n日期:{d.year}年{d.month}月{d.day}日\n演出地点:杭州市某某路488号迷笛Live\n票价:指名票88/现场票108\n参演团体:\n@乙团Beta \n@丙团Gamma \n@丁团Delta", author="甲团Alpha", uid="8", id="wb:8:0", url="https://weibo.com/8/A")
        found = engine.read_post(says, "团体"); e._own_bill(found, says)
        self.assertEqual([x["lineup"] for x in found], [["乙团Beta", "丙团Gamma", "丁团Delta", "甲团Alpha"]])
        other = {**says, "author": "戊团", "uid": "9"}; found = engine.read_post(other, "团体"); e._own_bill(found, other)
        self.assertEqual([len(x["lineup"]) for x in found], [3])  # 别的团转述的，名字不在标题里
        e.store.upsert({**BLANK, "date": d.isoformat(), "city": "杭州", "title": "某某企划 & 甲团Alpha 小夜生日SP", "lineup": ["乙团Beta", "丙团Gamma", "丁团Delta"], "act": "8"}, {**src("团体", author="甲团Alpha"), "url": "https://weibo.com/8/A"})
        x = e.store.events()[0]; e.store.patch(x["id"], out={"甲团Alpha": "https://weibo.com/8/B"}); e.converge()
        self.assertEqual(len(e.store.events()[0]["lineup"]), 3)
        e.store.patch(x["id"], out={}); e.converge()
        self.assertEqual((e.store.events()[0]["lineup"][-1], e.converge()), ("甲团Alpha", 0))

    def test_our_own_members_are_listed_above_the_guests(self):
        """「出演成员:」底下 @ 的都是自己团的人，「出演团体:」只写了来帮忙的团：自己也在阵容里。@ 的是别团的人、或者只写了一位的，不补。"""
        e, d = eng(), D(5); e.homes.known |= {"甲团alpha": "8"}
        text = f"🎂 Momo's Dreamland 🎂\n\n📅 日期:{d.year}年{d.month}月{d.day}日\n🕧时间:12:30入场\n📍地点:某某Livehouse\n🎫门票:49元\n\n🍬出演成员:\n🩷@莫莫Momo{{0}} \n💜@琉璃Ruri{{1}} \n🩵飞行成员:@云羽 \n(小虫因身体原因不参与此次活动)\n\n✨出演团体:\n@乙团Beta \n@丙团Gamma "
        for tails, want in ((("_甲团Alpha",) * 2, ["甲团Alpha", "乙团Beta", "丙团Gamma"]), (("_甲团Alpha", "_丁团"), ["乙团Beta", "丙团Gamma"]), (("_丁团",) * 2, ["乙团Beta", "丙团Gamma"])):
            says = post(text=text.format(*tails), author="甲团Alpha_Official", uid="8", id="wb:8:0", url="https://weibo.com/8/A")
            found = engine.read_post(says, "团体"); e._own_bill(found, says)
            self.assertEqual([x["lineup"] for x in found], [want], tails)

    def test_one_night_two_shows_stay_apart(self):
        """三个团一晚赶两场，照行程并进了还没说场地的那场：不能因为两边都有她们就当成一场。早先并错了的，线索表里记「拆开」就分回来。"""
        e, d = eng(), D(5).isoformat(); names = ["甲团Alpha", "乙团Beta", "丙团Gamma"]
        blank = {**BLANK, "date": d, "city": "上海", "prices": [{"name": "预售票", "price": 68}]}
        e.store.upsert({**blank, "title": "某某之夜 in 上海", "venue": "聚一场5号馆", "start": "17:25", "lineup": [*names, "丁团", "戊团"]}, src("主催", 1))
        e.store.upsert({**blank, "title": "7.in 跨年特别活动", "venue": None, "start": None, "lineup": [], "prices": []}, src("主催", 2))
        ids = {x["title"]: x["id"] for x in e.store.events()}
        e.store.patch(ids["7.in 跨年特别活动"], lineup=names, came={n: "https://weibo.com/9/A" for n in names})
        self.assertEqual((e.dedupe(), len(e.store.events())), (0, 2))
        a, b = sorted(e.store.events(), key=lambda x: x["id"])
        self.assertTrue(engine.same_event(a, {**b, "came": None}))  # 主催自己公布的阵容这么像，才是一场
        url, text = b["sources"][0]["url"], f"无料❗️【7.in 跨年特别活动】\n⏰演出时间:\n{d.replace('-', '.')}|Open&Start&活动地址待公开\n免费入场"
        e.store.absorb(a, b); one = e.store.events()[0]
        e.store.patch(one["id"], tags=["免费"], ticket_hint="私信领票")
        p = post(text=text, author="某某事务所", url=url)
        wb = mock.Mock(); wb.original.side_effect = lambda u: {**p}; wb.comments.return_value = []
        with mock.patch.object(engine, "LEADS", [[url, "主催", "拆开1"]]):
            for _ in range(2):
                e.visit(wb, url, "主催")
        got = {x["title"]: x for x in e.store.events()}
        self.assertEqual(sorted(got), ["7.in 跨年特别活动", "某某之夜 in 上海"])
        self.assertEqual((got["某某之夜 in 上海"]["tags"], [s["url"] for s in got["某某之夜 in 上海"]["sources"]], got["某某之夜 in 上海"].get("was")), ([], [a["sources"][0]["url"]], []))
        self.assertEqual([w.split("|")[0] for w in got["7.in 跨年特别活动"]["was"]], [str(b["id"])])

    def test_she_took_one_of_the_two_halls_off_her_list(self):
        """「1.9²(聚8➕新世界)」改成「1.9(聚8)」：照旧行程并进新世界树那场的撤下来，去聚8 那场；另有帖子写着那天在新世界树的不动。"""
        for more in (False, True):
            e, day = eng(), D(9); d = day.isoformat(); e.homes.known["甲团alpha"] = "900000001"
            blank = {**BLANK, "date": d, "city": "上海", "start": None}
            e.store.upsert({**blank, "title": "小蓝生日SP", "venue": "新世界树剧场", "lineup": ["乙团"]}, src("团体", 1, author="乙团"))
            e.store.upsert({**blank, "title": "小红生日SP", "venue": "聚8场", "lineup": ["丙团"]}, src("团体", 2, author="丙团"))
            says = lambda at, i: e.cast.route(post(text=f"近期行程\n{day.month}.{day.day}({at})\n{D(16).month}.{D(16).day}(聚8)", author="甲团Alpha", uid="900000001", id=f"wb:91:{i}", at=now() - dt.timedelta(hours=5 - i), url="https://weibo.com/900000001/P1"))
            says("聚8➕新世界", 0); e.converge()
            have = lambda: {x["title"]: "甲团Alpha" in x["lineup"] for x in e.store.events() if x["date"] == d}
            self.assertEqual(have(), {"小蓝生日SP": True, "小红生日SP": True})
            if more:
                e.store.meta("stand:900000001", json.dumps({d: {"at": now().isoformat(), "k": "https://weibo.com/900000001/P2", "v": [[None, None, "", "", 900]]}}))
            x = next(x for x in e.store.events() if x["title"] == "小红生日SP"); e.store.patch(x["id"], lineup=["丙团"], met=[])
            says("聚8", 1); e.converge()
            self.assertEqual(have()["小蓝生日SP"], more); self.assertTrue(more or have()["小红生日SP"]); self.assertEqual(e.converge(), 0)

    def test_a_show_without_a_city_is_at_her_home(self):
        """「小蓝2027生诞祭」没写城市，那个团平时都在广州：上海那边一个团写明了场馆的，照样占一条。"""
        for home in ("广州", None):
            e, d = eng(), D(9).isoformat(); e.homes.known["甲团alpha"] = "900000001"
            e.store.upsert({**BLANK, "date": d, "city": None, "venue": None, "start": None, "title": "小蓝2027生诞祭", "lineup": ["乙团"]}, src("团体", 1, author="乙团"))
            e.cast.route(post(text=f"近期行程\n{D(9).month}.{D(9).day}(yyt)\n{D(16).month}.{D(16).day}(聚8)", author="甲团Alpha", uid="900000001", id="wb:91:0", url="https://weibo.com/900000001/P1"))
            with mock.patch.object(e, "towns", return_value=[home] if home else []):
                e.converge()
            self.assertEqual([x["venue"] for x in e.store.events() if x["date"] == d and x["city"] == "上海"], ["育音堂"] if home else [], home)

    def test_two_halls_on_the_same_day(self):
        """「1.9(聚8➕新世界)」：两处都算她去的，已经写进一处的，另一处照样补；老存档里一天只有一项的照旧。"""
        e, day = eng(), D(9); d = day.isoformat()
        e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002"}
        blank = {**BLANK, "date": d, "city": "上海", "start": None, "lineup": []}
        e.store.upsert({**blank, "title": "某某祭", "venue": "聚一场8号馆", "lineup": ["甲团Alpha", "丁团"]}, src("主催"))
        e.cast.route(post(text=f"近期行程\n{day.month}.{day.day}(聚8➕新世界)", author="甲团Alpha", uid="900000001", id="wb:91:0", url="https://weibo.com/900000001/P1"))
        e.store.meta("trip:900000002", json.dumps({"name": "乙团Beta", "days": {d: ["上海", "新世界树剧场", "https://weibo.com/900000002/P2", now().isoformat()]}}))
        self.assertEqual(json.loads(e.store.meta("trip:900000001"))["days"][d][1::3], ["聚一场8号馆", "新世界树剧场"])
        e.converge()
        self.assertEqual({x["venue"]: sorted(x["lineup"]) for x in e.store.events()}, {"聚一场8号馆": ["丁团", "甲团Alpha"], "新世界树剧场": ["乙团Beta", "甲团Alpha"]})
        self.assertEqual(e.converge(), 0)

    def test_a_group_living_on_the_hosts_page(self):
        """旗下的团没有自己的主页、用主催的账号：那条帖子办的是别人的拼盘，已经收成一场了，就不再拿旗下的团去占一个位；她自己写的行程照旧算。"""
        for url, more in (("https://weibo.com/900000001/P1", 0), ("https://weibo.com/900000001/P3", 1)):
            e, d = eng(), D(9).isoformat(); e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002"}
            e.cfg["weibo"]["accounts"].append({"name": "某某偶像事务所", "uid": "900000001", "role": "主催"})
            e.store.upsert({**BLANK, "date": d, "city": "沈阳", "title": "突如其来的偶像Live", "start": "15:00", "venue": "某某广场中庭舞台", "lineup": ["丙团", "丁团"]}, {**src("主催", author="某某偶像事务所"), "url": "https://weibo.com/900000001/P1"})
            for u, n, at in (("900000001", "甲团Alpha", url), ("900000002", "乙团Beta", "https://weibo.com/900000002/P2")):
                e.store.meta(f"trip:{u}", json.dumps({"name": n, "days": {d: ["沈阳", None, at, now().isoformat()]}}))
            e.converge()
            self.assertEqual([sorted(x["lineup"]) for x in e.store.events() if x.get("plan")], [["乙团Beta", "甲团Alpha"]] * more)
        e, d = eng(), D(9).isoformat(); e.homes.known |= {"甲团alpha": "900000001"}  # 她自己的周表提到别家主催办的、还没公布阵容的那一场：照样算她要去
        e.cfg["weibo"]["accounts"].append({"name": "甲团Alpha_Official", "uid": "900000001", "role": "主催"})
        x = {**BLANK, "date": d, "city": "沈阳", "title": "某某祭", "start": None, "venue": "聚一场8号馆", "lineup": []}
        e.store.upsert(x, src("主催", n=5)); e.store.upsert(x, {**src("主催", author="甲团Alpha_Official"), "url": "https://weibo.com/900000001/P1"})
        e.store.meta("trip:900000001", json.dumps({"name": "甲团Alpha", "days": {d: ["沈阳", "聚一场8号馆", "https://weibo.com/900000001/P1", now().isoformat()]}}))
        e.converge()
        self.assertEqual([x["lineup"] for x in e.store.events()], [["甲团Alpha"]])

    def test_only_half_of_the_post_is_shown(self):
        """一天赶两处，列表里那条帖子只显示到第一场：全文里读到的第二个场地留着。全文改成只去一处的，听新的。"""
        e, day = eng(), D(9); d = day.isoformat(); e.homes.known["甲团alpha"] = "900000001"
        one, two = "「第一场」\n演出时间:20:05-20:25\n地点:聚一场8号馆\n", "「第二场」\n演出时间:22:15-22:30\n地点:新世界树剧场\n"
        says = lambda text, i: e.cast.route(post(text=f"【行程更新】\n『{day:%Y.%m.%d}』\n{text}", author="甲团Alpha", uid="900000001", id=f"wb:91:{i}", at=now() - dt.timedelta(hours=5 - i), url="https://weibo.com/900000001/P1"))
        have = lambda: json.loads(e.store.meta("trip:900000001"))["days"][d][1::3]
        says(one + two, 0); self.assertEqual(have(), ["聚一场8号馆", "新世界树剧场"])
        says(one + "「第二场」\n演出时间: ...全文", 0); self.assertEqual(have(), ["聚一场8号馆", "新世界树剧场"])
        says(one, 1); self.assertEqual(have(), ["聚一场8号馆"])

    def test_a_group_says_it_cannot_make_that_day(self):
        """「1.16 武汉【身体原因遗憾缺席】」：不拿她去占位、补阵容；主催名单里有她的，记成来不了；行程改回来就撤掉。"""
        e, day, late = eng(), D(9), D(10)
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma"]
        e.homes.known.update({n.lower(): f"90000000{i}" for i, n in enumerate(names)}); e.store.learn_groups(names)
        def says(i, tail="", ago=2): e.cast.route(post(text=f"近期行程:\n{day.month}/{day.day} (六) 武汉{tail}\n{late.month}/{late.day} (日) 武汉", author=f"{names[i]}_official", uid=f"90000000{i}", id=f"wb:9{i}:{ago}", url=f"https://weibo.com/90000000{i}/P{i}", secs=ago * 3600))
        e.store.upsert({**BLANK, "title": "某某偶像祭", "date": day.isoformat(), "city": "武汉", "lineup": names[:2]}, src("主催"))
        for i in range(3): says(i)
        e.converge()
        show = lambda: next(x for x in e.store.events() if x["title"] == "某某偶像祭")
        self.assertEqual((show()["lineup"], show().get("out")), (names[:2], None))
        says(0, "【身体原因遗憾缺席】", 1); says(2, "(因故缺席)", 1); e.converge(); e.converge()
        self.assertEqual((show()["lineup"], show()["out"]), (names[:2], {names[0]: "https://weibo.com/900000000/P0"}))
        self.assertEqual([*json.loads(e.store.meta("trip:900000002"))["days"]], [late.isoformat()])  # 另一天照去
        says(0, "", 0); e.converge()
        self.assertIsNone(show()["out"])
        says(1, "(小红缺席)", 0); e.converge()
        self.assertIsNone(show()["out"])  # 来不了的是一位成员

    def test_the_guessed_city_is_confirmed(self):
        """主催没写在哪座城市、照它常在的城市猜的：来的团行程里写着那天在哪，就照她们写的。"""
        for said, city, base in (("长沙「某某 9th Live」", "长沙", None), ("武汉「某某 9th Live」", "武汉", None), ("", "长沙", 1)):
            e, day = eng(), D(9)
            e.homes.known["甲团alpha"] = "900000001"
            e.store.upsert({**BLANK, "title": "某某 9th Live", "date": day.isoformat(), "city": "长沙", "lineup": ["甲团Alpha"]}, src("主催")); e.store.patch(e.store.events()[0]["id"], base=1)
            if said:
                e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} {said}", author="甲团Alpha", uid="900000001", id="wb:91:0", url="https://weibo.com/900000001/P1"))
            e.converge()
            x, = e.store.events()
            self.assertEqual((x["city"], x.get("base")), (city, base))

    def test_an_organizer_is_not_a_group(self):
        """主催的行程写的是它办的场，不是有个叫「夏至」的团去演；以前补进去的也拿掉。自己也是团的主催照旧。"""
        e, day = eng(), D(9)
        e.cfg["weibo"]["accounts"] += [{"name": "某夏Official", "uid": "900000009", "role": "主催"}, {"name": "双面团Both", "uid": "900000008", "role": "主催"}]
        e.homes.known |= {"甲团alpha": "900000001", "双面团both": "900000008"}
        e.store.upsert({"title": "某夏 主催演出（名字待公布）", "day": None, "date": day.isoformat(), "city": "广州", "start": None, "open": None, "venue": "喜邻里", "prices": [], "lineup": ["某夏"], "met": ["某夏"], "tags": []}, {"kind": "主催", "author": "某夏Official", "url": "https://weibo.com/900000009/H", "at": "", "delay": 0})
        for i, n in ((9, "某夏Official"), (8, "双面团Both"), (1, "甲团Alpha")):
            e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} 广州 喜邻里", author=n, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        e.converge()
        x, = e.store.events()
        self.assertEqual((sorted(x["lineup"]), sorted(x["met"])), (["双面团Both", "甲团Alpha"],) * 2)

    def test_a_members_own_page_is_not_a_group(self):
        """成员自己的主页也写着行程：她的团自己会写，不把她当成另一个团；官号没了、由她代发的团照旧。"""
        e, day = eng(), D(9)
        e.homes.known |= {"甲团alpha": "900000001", "小红red": "900000005", "乙团beta": "900000006"}
        e.cast._save("crew:900000001", [{"u": "900000005", "a": "小红Red_甲团", "n": "小红", "r": "Red", "c": "红", "p": "", "no": 0}])
        e.cast._save("crew:900000006", [{"u": "900000006", "a": "小蓝Blue_乙团", "n": "小蓝", "r": "Blue", "c": "蓝", "p": "", "no": 0}])
        self.assertEqual([e.cast.one_of(f"90000000{i}") for i in (5, 6, 1)], ["900000001", None, None])
        self.assertNotIn("900000005", e.rota())
        for i, n in ((5, "小红Red_甲团"), (1, "甲团Alpha"), (6, "小蓝Blue_乙团")):
            e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} 广州 喜邻里", author=n, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        e.converge()
        x, = e.store.events()
        self.assertEqual((len(x["lineup"]), [n for n in x["lineup"] if "小红" in n]), (2, []))

    def test_the_agencys_groups_go_to_its_own_show(self):
        """事务所预告了自己办的一场、没写阵容；旗下的团行程里写着那天去那座城市：去的就是这一场。别家的团不算。"""
        e, day = eng(), D(9)
        e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002", "丙团gamma": "900000003"}
        e.store.upsert({**BLANK, "title": "某夏 主催演出（名字待公布）", "date": day.isoformat(), "city": "成都", "lineup": []}, src("主催"))
        [x] = e.store.events(); e.store.patch(x["id"], plan=["某夏", "甲团alpha", "乙团beta"])
        for i, n in ((1, "甲团Alpha"), (3, "丙团Gamma")):
            e.cast.route(post(text=f"近期行程\n{day.month}.{day.day}(五)成都", author=n, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        e.converge()
        [x] = e.store.events()
        self.assertEqual((x["lineup"], x["met"]), (["甲团Alpha"], ["甲团Alpha"]))
        self.assertEqual(e.converge(), 0)
        with mock.patch.object(e.cast, "whose", return_value=["乙团Beta"]):  # 「某某生诞祭」：寿星自己的团排在前面，以前漏了的补上
            for had, met in ((["甲团Alpha"], ["甲团Alpha"]), ([], [])):
                e.store.patch(x["id"], lineup=had, met=met)
                self.assertEqual((e.converge(), e.converge()), (1, 0))
                [y] = e.store.events()
                self.assertEqual((y["lineup"], y["met"]), (["乙团Beta", "甲团Alpha"], ["甲团Alpha"]))

    def test_an_agency_does_not_go_on_stage(self):
        """事务所自己的帖子也写着那天的演出：她办演出、不上台，不补进阵容；以前补进去的拿掉，再跑几遍都不变。"""
        e, day = eng(), D(9)
        e.homes.known |= {"某某偶像事务所": "900000001"}
        e.store.upsert({**BLANK, "title": "某某LIVE新年首演", "date": day.isoformat(), "city": "沈阳", "venue": "某某live", "start": "14:00", "lineup": ["甲团", "乙团", "丙团"]}, src("主催"))
        [x] = e.store.events(); e.store.patch(x["id"], met=["某某偶像事务所"] * 3)
        e.store.meta("trip:900000001", json.dumps({"name": "某某偶像事务所", "days": {day.isoformat(): ["沈阳", None, "https://weibo.com/900000001/P1", "2026-12-28T18:32:41"]}, "what": {day.isoformat(): "某某LIVE新年首演"}}))
        self.assertEqual((e.converge(), e.converge()), (1, 0))
        [x] = e.store.events()
        self.assertEqual((x["lineup"], x["met"]), (["甲团", "乙团", "丙团"], []))

    def test_the_city_from_the_groups_own_schedule(self):
        """官宣写着「活动地址待公开」，来的团行程里写了那天在哪座城市：城市就是那里；几个团说得不一样的不算。"""
        e, day = eng(), D(9)
        e.homes.known |= {"甲团alpha": "900000001", "乙团beta": "900000002"}
        go = lambda i, n, at: e.cast.route(post(text=f"未来行程\n{day.month}.{day.day}({at})", author=n, uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        e.store.upsert({**BLANK, "title": "某夏 跨年特别活动", "date": day.isoformat(), "city": None, "lineup": ["甲团Alpha", "乙团Beta", "丙团Gamma"]}, src("主催"))
        go(1, "甲团Alpha", "1933")
        self.assertEqual((e.converge(), e.store.events()[0]["city"], e.converge()), (1, "上海", 0))
        e.store.patch(e.store.events()[0]["id"], city=None)
        go(2, "乙团Beta", "广州")
        self.assertEqual((e.converge(), e.store.events()[0]["city"]), (0, None))

    def test_going_to_a_smaller_city(self):
        """小一些的城市一天多半只有一场：两个团就算；一个写了场地、一个只写了城市，就在那个场地。那天已经有演出的不占。"""
        def held(*texts, had=""):
            e = eng()
            if had:
                e.store.upsert({**BLANK, "title": "某某 Vol.5", "date": D(9).isoformat(), "city": had, "venue": "某某剧场", "start": "13:00", "lineup": ["戊团", "己团", "庚团"]}, src("主催"))
            for i, t in enumerate(texts):
                e.homes.known["甲乙丙"[i] + "团"] = f"90000000{i}"
                e.cast.route(post(text=t, author="甲乙丙"[i] + "团", uid=f"90000000{i}", id=f"wb:7{i}:0", url=f"https://weibo.com/90000000{i}/R{i}"))
            e.settle_plans()
            return [(x["city"], x["venue"], sorted(x["lineup"])) for x in e.store.events() if x.get("act") == engine.MET]
        day = f"{D(9).month}月{D(9).day}日"
        week = f"本周演出情报\n\n{day}(五)\n演出时间:待解禁\n活动地点:瑞景商业广场2楼 E-FIVE\n出席成员:💙💚"
        self.assertEqual(held(week, f"行程\n{day} 厦门 全员"), [("厦门", "E-FIVE BOX", ["乙团", "甲团"])])
        self.assertEqual(held(week, f"行程\n{day} 厦门 全员", had="厦门"), [])
        self.assertEqual(held(f"行程\n{day} 福州", f"行程\n{day} 福州"), [("福州", None, ["乙团", "甲团"])])
        self.assertEqual(held(f"行程\n{day} 深圳", f"行程\n{day} 深圳"), [])
        e, spot = eng(), dict(enumerate(("九序音乐中心", "", "", "")))
        for i, hall in spot.items():  # 一家写了场地、三家只写了城市：深圳一天就一场，成都说不准
            for city, d in (("深圳", D(9)), ("成都", D(10))):
                e.homes.known[f"{'甲乙丙丁'[i]}团"] = f"90000000{i}"
                e.cast.route(post(text=f"行程\n{d.month}.{d.day} {city} {(hall if city == '深圳' else hall and '扩列')}", author="甲乙丙丁"[i] + "团", uid=f"90000000{i}", id=f"wb:7{i}{d.day}:0", url=f"https://weibo.com/90000000{i}/R{i}{d.day}"))
        e.settle_plans()
        self.assertEqual([(x["city"], x["venue"], len(x["lineup"])) for x in e.store.events() if x.get("act") == engine.MET], [("深圳", "九序音乐中心", 4), ("成都", None, 4)])

        # 日期和城市一行、场地在下面一行的；那天城里没有别的演出，只写了城市的也算上。场地是后来才写的，还是原来那一场
        guang = f"本周活动情报\n\n{day}(日) 广州\n📍SD Livehouse(南馆)\n\n成员微博"
        self.assertEqual(held(guang, guang, f"行程\n{day} 广州"), [("广州", "SD Livehouse", ["丙团", "乙团", "甲团"])])
        self.assertEqual(held(guang, guang, f"行程\n{day} 广州", had="广州"), [("广州", "SD Livehouse", ["乙团", "甲团"])])
        e = eng()
        def tell(i, t):
            e.homes.known["甲乙丙"[i] + "团"] = f"90000000{i}"
            e.cast.route(post(text=t, author="甲乙丙"[i] + "团", uid=f"90000000{i}", id=f"wb:6{i}:{len(t)}", url=f"https://weibo.com/90000000{i}/S{len(t)}", at=engine.now() - dt.timedelta(minutes=99 - len(t))))
        for i in range(3):
            tell(i, f"行程\n{day} 广州")
        e.settle_plans(); [x] = e.store.events(); e.store.patch(x["id"], starred=True)
        e.store.upsert({**BLANK, "title": "某团 某某生日SP", "date": D(9).isoformat(), "city": None, "lineup": ["戊团"]}, src("团体"))  # 没写城市的另一场，不碍事
        tell(0, guang), tell(1, guang)
        e.settle_plans()
        [y] = [y for y in e.store.events() if y.get("act") == engine.MET]
        self.assertEqual((y["id"], y["starred"], y["title"], y["venue"]), (x["id"], True, "SD Livehouse 拼盘演出（名字待公布）", "SD Livehouse"))
        e.homes.known["甲组合"] = "900000000"
        e.store.patch(y["id"], lineup=[m.replace("甲团", "甲组合") for m in y["lineup"]])
        self.assertEqual((e.converge(), "甲组合" in next(z for z in e.store.events() if z["id"] == y["id"])["lineup"]), (0, True))  # 同一个团换个写法，不反复改

    def test_a_show_somewhere_else_takes_no_seat(self):
        """没写城市、也没写阵容的场次，只有跟要来的团、跟这座城市对得上，才说明那里已经有一场；别处的不会把占位挤掉。"""
        day = f"{D(9).month}月{D(9).day}日"
        def held(uid, name="某处", home=None):
            e = eng()
            for i in range(3):
                e.homes.known["甲乙丙"[i] + "团"] = f"90000000{i}"
                e.cast.route(post(text=f"行程\n{day} 广州", author="甲乙丙"[i] + "团", uid=f"90000000{i}", id=f"wb:6{i}:0", url=f"https://weibo.com/90000000{i}/S{i}"))
            e.settle_plans(); [x] = e.store.events()
            e.home |= {store.norm_name(name): home} if home else {}
            e.store.upsert({**BLANK, "title": "某某之夜", "date": D(9).isoformat(), "city": None, "lineup": []}, {**src("团体"), "author": name, "url": f"https://weibo.com/{uid}/Q1"})
            e.settle_plans()
            return [y["id"] for y in e.store.events() if y.get("act") == engine.MET] == [x["id"]]
        self.assertEqual([held("7"), held("7", home="成都"), held("7", home="广州"), held("900000001", "乙团")], [True, True, False, False])

    def test_the_hall_is_written_more_precisely_later(self):
        """行程里先写「育音堂」，后来写明是音乐公园：还是原来那一条，不算新的一场；同一天小镇 C 厅的是另一场。"""
        e = eng(); self.going(e, {"甲团": "上海 育音堂"}); e.settle_plans(); [x] = e.store.events()
        self.assertEqual((x["venue"], x.get("wing") or ""), ("育音堂", ""))
        self.going(e, {"甲团": "上海 YYTP"}); e.settle_plans(); [y] = e.store.events()
        self.assertEqual((y["id"], y["venue"], y["wing"]), (x["id"], "育音堂", "音乐公园"))
        self.going(e, {"乙团": "上海 育音堂小镇C厅"}); self.settled(e)
        self.assertEqual(sorted((z["wing"], z["lineup"]) for z in e.store.events()), [("小镇C厅", ["乙团"]), ("音乐公园", ["甲团"])])

    def test_two_halls_of_one_livehouse(self):
        """同一天，两个团在 MAO 中大二号馆，两个团在 MAO 太古仓：是两场。只写了「MAO」的，那天写明的只有一处就算在那里，有两处就不猜。"""
        day = f"{D(9).month}.{D(9).day}"
        two, dock = (f"本周活动情报\n{day} 广州·MAO LIVE HOUSE中大二号馆", f"本周活动情报\n{day}（四） 广州\n📍 MaoLivehouse（中大二号馆）"), (f"演出信息\n{day}（四）：MAO LiveHouse 太古仓",) * 2
        def held(*texts, had=None):
            e = eng()
            if had:
                e.store.upsert({**BLANK, "title": "某某 Vol.5", "date": D(9).isoformat(), "city": "广州", "venue": had, "lineup": []}, src("主催"))
            for i, t in enumerate(texts):
                n = "甲乙丙丁戊"[i] + "团"; e.homes.known[n] = f"90000000{i}"
                e.cast.route(post(text=t, author=n, uid=f"90000000{i}", id=f"wb:7{i}:0", url=f"https://weibo.com/90000000{i}/R{i}"))
            e.settle_plans(); self.assertEqual(e.converge(), 0)
            return sorted((x["venue"], x.get("wing", ""), "".join(sorted(m[0] for m in x["lineup"]))) for x in e.store.events())
        M = "MAO Livehouse"
        self.assertEqual(held(*two, *dock), sorted([(M, "中大二号馆", "乙甲"), (M, "太古仓", "丁丙")]))
        self.assertEqual(held(two[0], dock[0]), [("MAO Livehouse", "中大二号馆", "甲"), ("MAO Livehouse", "太古仓", "乙")])  # 一处一个团，都写明了是哪个馆
        self.assertEqual(held(*two, f"行程\n{day} 广州 MAO"), [(M, "中大二号馆", "丙乙甲")])
        self.assertEqual(held(*two, *dock, f"行程\n{day} 广州 MAO"), sorted([(M, "中大二号馆", "乙甲"), (M, "太古仓", "丁丙")]))
        self.assertEqual(held(*[f"行程\n{day} 广州 MAO"] * 2), [(M, "", "乙甲")])
        self.assertEqual(held(*two, had="MAO LiveHouse 太古仓"), [("MAO LiveHouse 太古仓", "", ""), (M, "中大二号馆", "乙甲")])  # 那边已经有一场，不是这两个团的
        self.assertEqual(held(*two, had="中大Mao LiveHouse(2号馆)"), [("中大Mao LiveHouse(2号馆)", "", "乙甲")])  # 场次里是帖子原来的写法，也认得出
        self.assertEqual(held(*[f"行程\n{day} 广州 MAO"] * 2, had="MAO LIVE HOUSE 广州中大一号馆"), [("MAO LIVE HOUSE 广州中大一号馆", "", "乙甲")])

        inside, tower = f"行程\n{day} 上海\n📍某某路823号又又中心B1楼104聚一场5号馆", f"行程\n{day} 上海 又又中心"  # 有的写里面的馆，有的写大楼：是一场
        self.assertEqual(held(inside, inside, tower, tower), [("聚一场5号馆", "", "丁丙乙甲")])
        self.assertEqual(held(inside, inside, tower), [("聚一场5号馆", "", "乙甲")])

    def test_two_halls_in_all_kinds_of_writing(self):
        """一天跑两个馆的团、写法不一的两处、只写了「MAO」的官宣：不中断扫描，跑一遍就停下来，谁在哪个馆不弄混。"""
        def held(rows, city="上海", **o):
            e = eng()
            if o:
                e.store.upsert({**BLANK, "title": "某某之夜", "date": D(9).isoformat(), "city": city, "lineup": [], **o}, src("主催"))
            self.going(e, {n: f"{city} {x}" for n, x in rows.items()})
            return sorted((cloud.placed(x)["venue"] if x.get("act") else x["title"], x.get("city"), "".join(sorted(m[0] for m in x["lineup"]))) for x in self.settled(e) if x["date"] == D(9).isoformat())
        tower, eight = "聚一场5号馆", "聚一场8号馆"
        self.assertEqual(held({"甲团": tower, "乙团": tower, "丙团": "又又中心/聚8", "丁团": "又又中心/聚8"}), [(tower, "上海", "丁丙乙甲"), (eight, "上海", "丁丙")])  # 5号馆就在又又中心里
        self.assertEqual(held({"甲团": "又又中心", "乙团": tower, "丙团": tower}, venue="又又中心"), [("某某之夜", "上海", "丙乙甲")])
        self.assertEqual(held({"甲团": "聚8场", "乙团": "聚8场", "丙团": "聚8场➕新世界树", "丁团": "新世界树"}, venue=eight, lineup=["戊团", "丙团"]), [("新世界树剧场", "上海", "丁丙"), ("某某之夜", "上海", "丙乙戊甲")])
        two, dock = "MAO中大二号馆", "太古仓MAO"
        self.assertEqual(held({"甲团": two, "乙团": two, "丙团": dock, "丁团": dock}, "广州", venue="MAO Livehouse", lineup=["甲团"]),
                         [("MAO Livehouse 太古仓", "广州", "丁丙"), ("某某之夜", "广州", "乙甲")])  # 官宣只写了「MAO」：甲团的行程里写着是中大二号馆
        self.assertEqual(held({"甲团": "聚8场/新世界树 某某之夜 Vol.2"}, title="某某之夜 Vol.2", venue=eight, lineup=["甲团", "戊团"]), [("某某之夜 Vol.2", "上海", "戊甲")])  # 早就在那一场里了，另一处还没别的团

    def test_everything_settles_in_one_round(self):
        """补进一个团，才知道是哪座城市；知道了城市，别处的占位才对得上。都在这一轮里做完，不留到五分钟以后。"""
        e = eng(); e.store.upsert({**BLANK, "title": "某某之夜", "date": D(9).isoformat(), "city": None, "venue": "聚一场8号馆", "lineup": ["庚团"]}, src("主催"))
        self.going(e, {"甲团": "上海 聚8场", "乙团": "上海 聚8场"}); [x] = [x for x in self.settled(e) if x["date"] == D(9).isoformat()]
        self.assertEqual((x["city"], sorted(m[0] for m in x["lineup"])), ("上海", ["乙", "庚", "甲"]))

    def test_old_trips_say_no_hall(self):
        """早先存的行程、占的位都没记是哪个馆：按没写算，还是那一场，不多出一条。"""
        e, day = eng(), D(9).isoformat()
        for i, n in enumerate(("甲团", "乙团")):
            e.homes.known[n] = f"90000000{i}"
            e.store.meta(f"trip:90000000{i}", json.dumps({"name": n, "days": {day: ["广州", "SD Livehouse", f"https://weibo.com/90000000{i}/R{i}", f"2026-12-2{i}T10:00:00"]}}))
        self.assertEqual((e.converge(), e.converge()), (1, 0)); [x] = e.store.events()
        e.cast.route(post(text=f"本周活动情报\n{D(9).month}月{D(9).day}日(日) 广州\n📍SD Livehouse(南馆)", author="甲团", uid="900000000", id="wb:70:1", url="https://weibo.com/900000000/R9"))
        e.converge(); [y] = e.store.events()
        self.assertEqual((y["id"], y["venue"], y["wing"], sorted(y["lineup"])), (x["id"], "SD Livehouse", "南馆", ["乙团", "甲团"]))
        self.assertEqual(e.converge(), 0)
        old = json.loads(e.store.meta("trip:900000000")); del old["wing"]; e.store.meta("trip:900000000", json.dumps(old))
        for kw in ({}, {"venue": "SD Livehouse 南馆", "wing": None}):  # 场次上写明过的（更正表也会写），不因为行程里没记就抹掉
            e.store.patch(x["id"], **kw); self.assertEqual(e.converge(), 0); [z] = e.store.events()
            self.assertEqual(cloud.placed(z)["venue"], "SD Livehouse 南馆")

    def test_what_she_calls_the_hall(self):
        """同一个号一条只写「新世界」，另一条同一天写明了「新世界城12F聚8场」：两天都这样，她写的「新世界」就是聚8场，只管她这个号。"""
        a, b, c = (f"{D(n).month}.{D(n).day}" for n in (3, 5, 8)); pin = f"演出行程\n{a} 上海 新世界\n{b} 上海 新世界\n{c} 上海 新世界"
        def went(*texts, uid="900000001"):
            e = eng()
            for i, t in enumerate(texts):
                e.cast.route(post(text=t, author="甲团", uid=uid, id=f"wb:8{i}:0", url=f"https://weibo.com/{uid}/R{i}", at=engine.now() - dt.timedelta(minutes=60 - i)))
            return e, [json.loads(e.store.meta(f"trip:{uid}"))["days"][D(n).isoformat()][1] for n in (3, 5, 8)]
        full = lambda d, x="聚8场": f"本周行程\n{d} 上海\n📍 上海市某某路2-68号新世界城12F{x}"
        tree, eight = "新世界树剧场", "聚一场8号馆"
        self.assertEqual(went(pin)[1], [tree] * 3)
        self.assertEqual(went(pin, full(a))[1], [eight, tree, tree])  # 只对上一天，不算
        e, got = went(pin, full(a), full(b)); self.assertEqual(got, [eight] * 3)
        self.assertEqual(went(full(a), full(b), pin)[1], [eight] * 3)  # 先写明、后来置顶里只写「新世界」
        self.assertEqual(went(pin, full(a), full(b, "新世界树剧场"))[1], [eight, tree, tree])  # 两天说得不一样
        self.assertEqual(went(pin, f"行程\n{a}（聚8➕新世界）", f"行程\n{b}（聚8➕新世界）")[1][2], tree)  # 并排写成两个地方的，新世界不是聚8
        e.cast.route(post(text=pin, author="乙团", uid="900000002", id="wb:89:0", url="https://weibo.com/900000002/R9"))
        self.assertEqual({x[1] for x in json.loads(e.store.meta("trip:900000002"))["days"].values()}, {tree})  # 别的号照旧

    def test_a_birthday_notice_is_part_of_that_days_bill(self):
        """团自己写的「某某生日SP」，说的就是当天那场拼盘：网页上只出一条，用生日的名字、凑齐阵容；正式的公布了一起换掉。在茶餐厅自己办的单独算。"""
        def told(city, *rows):
            e = eng(); d = D(9)
            for i, row in enumerate(rows):
                n = "甲乙丙丁"[i] + "团"; e.homes.known[n] = f"90000000{i}"
                p = post(text=f"行程预告:\n{d.month}.{d.day} {row}", author=n, uid=f"90000000{i}", id=f"wb:5{i}:0", url=f"https://weibo.com/90000000{i}/V{i}")
                e.ingest_post(p, "团体"); e.cast.route(p)
            e.settle_plans(); e.settle_plans()
            return e, [(x["title"], x["venue"], sorted(x["lineup"])) for x in cloud.fold(e.store.events())]
        e, got = told("上海", "上海 世界树 (小夏生日sp)", "上海 新世界树剧场 (多莉生日sp)", "上海")
        self.assertEqual([(t, v) for t, v, _ in got], [("甲团 小夏生日SP × 乙团 多莉生日SP", "新世界树剧场")])
        self.assertEqual(got[0][2], ["乙团", "甲团"])
        self.assertEqual(len(e.store.events()), 3)  # 库里各是各的，网页上才合成一条
        [x] = cloud.fold(e.store.events()); self.assertEqual({int(w.split("|")[0]) for w in x["was"]} | {x["id"]}, {y["id"] for y in e.store.events()})
        e.store.upsert({**BLANK, "title": "某某拼盘 Vol.3", "date": D(9).isoformat(), "city": "上海", "start": "13:00", "venue": "新世界树剧场", "lineup": ["甲团", "乙团", "丙团"]}, src("主催")); e.settle_plans()
        self.assertEqual([x["title"] for x in cloud.fold(e.store.events())], ["某某拼盘 Vol.3"])
        self.assertEqual(told("广州", "广州 (小夏生日sp)", "广州", "广州")[1], [("甲团 小夏生日SP", None, ["丙团", "乙团", "甲团"])])
        self.assertEqual(told("武汉", "武汉 (小夏生日sp)", "武汉 (多莉生日sp)")[1], [("甲团 小夏生日SP × 乙团 多莉生日SP", None, ["乙团", "甲团"])])
        self.assertEqual(len(told("广州", "广州 (小夏生日sp)", "广州")[1]), 1)
        e, _ = told("成都", "成都 (小夏生日sp)", "成都", "成都", "成都")
        [a] = [x for x in e.store.events() if engine._solo(x)]; e.store.patch(a["id"], venue="天府红商场7F 胜记冰室"); e.settle_plans()
        self.assertEqual([(x["title"], len(x["lineup"])) for x in cloud.fold(e.store.events())], [("甲团 小夏生日SP", 1), ("成都 拼盘演出（名字待公布）", 3)])

        # 毕业SP、最终场跟生日SP一样：同城同一天写了要去的团并进来
        self.assertEqual(told("长春", "长春 (小夏毕业SP)", "长春")[1], [("甲团 小夏毕业SP", None, ["乙团", "甲团"])])
        self.assertEqual(told("合肥", "合肥 小夏毕业公演", "合肥", "合肥")[1], [("甲团 小夏毕业公演", None, ["丙团", "乙团", "甲团"])])
        self.assertEqual(len(told("上海", "上海 (小夏毕业SP)", "上海")[1]), 1)
        for together, want in ((3, ["甲团 小夏毕业SP × 乙团 多莉毕业SP"]), (0, ["甲团 小夏毕业SP", "乙团 多莉毕业SP"])):  # 甲团的公告没写城市：平时都在长春演，常同台的乙团那天写着长春，就是同一场
            e = eng(); d = D(9); e.homes.known |= {"甲团": "900000000", "乙团": "900000001"}
            for i in range(4):
                e.store.upsert({**BLANK, "title": f"某某 LIVE {i}", "date": D(-3 - i).isoformat(), "city": "长春", "lineup": ["甲团", "乙团"] if i < together else ["甲团", "丙团"]}, src("主催", 60 + i))
            for i, row in enumerate((f"毕业公告\n成员小夏将于{d.year}年{d.month}月{d.day}日毕业。\n{d.month}.{d.day} 小夏毕业SP", f"行程预告:\n{d.month}.{d.day} 长春 (多莉毕业SP)")):
                n = "甲乙"[i] + "团"; p = post(text=row, author=n, uid=f"90000000{i}", id=f"wb:5{i}:0", url=f"https://weibo.com/90000000{i}/V{i}")
                e.ingest_post(p, "团体"); e.cast.route(p)
            e.settle_plans(); e.settle_plans()
            self.assertEqual(sorted(x["title"] for x in cloud.fold(e.store.events()) if x["date"] == d.isoformat()), sorted(want))
        self.assertTrue(engine._solo(x := {"act": "9", "plan": ["甲团"], "title": "甲团 最终场"}))
        self.assertFalse(engine._solo({**x, "title": "甲团 1st巡演 最终场"}))  # 自己的巡演，别的团不会在这里

    def test_a_full_bill_in_town_already(self):
        """那天城里已经有一场阵容齐的拼盘：还有三家只写了「12.31 杭州」，多半也是去那里，不再另占一个位。"""
        def told(city, full):
            e = eng(); d = D(9)
            if full:
                e.store.upsert({**BLANK, "title": "某某文化年会", "date": d.isoformat(), "city": city, "start": "17:30", "venue": "某某会议室", "lineup": [f"{x}团" for x in "戊己庚辛壬癸"]}, src("主催"))
            for i, n in enumerate(("甲团", "乙团", "丙团")):
                e.homes.known[n] = f"90000000{i}"
                e.cast.route(post(text=f"行程预告:\n{d.month}.{d.day} {city}\n{D(12).month}.{D(12).day} 南京", author=n, uid=f"90000000{i}", id=f"wb:6{i}:0", url=f"https://weibo.com/90000000{i}/Y{i}"))
            e.settle_plans()
            return sorted(x["title"] for x in e.store.events(d.isoformat()) if x["date"] == d.isoformat())
        self.assertEqual(told("杭州", True), ["某某文化年会"])
        self.assertEqual(told("杭州", False), ["杭州 拼盘演出（名字待公布）"])
        self.assertEqual(len(told("成都", True)), 2)  # 一天常有好几场的城市照旧

    def test_someone_elses_own_night_in_that_hall(self):
        """她写的场馆那天只排着别的团的专场，名单上没有她：跟当天只写了城市的几个团放在一起，不能哪边都没有。"""
        for title, names in (("戊团 3rd Anniversary One Man Live", ["戊团"]), ("某某大拼盘 Vol.3", ["戊团", "己团", "庚团", "辛团"])):
            e = eng(); d = D(9)
            e.store.upsert({**BLANK, "title": title, "date": d.isoformat(), "city": "广州", "start": "17:30", "venue": "MAO LIVE HOUSE 广州中大一号馆", "lineup": names}, src("主催"))
            for i, (n, at) in enumerate((("甲团", ""), ("乙团", ""), ("丙团", ""), ("丁团", " (Mao中大一馆)"))):
                e.homes.known[n] = f"90000000{i}"
                e.cast.route(post(text=f"行程预告:\n{d.month}.{d.day} 广州{at}\n{D(12).month}.{D(12).day} 南京", author=n, uid=f"90000000{i}", id=f"wb:8{i}:0", url=f"https://weibo.com/90000000{i}/Z{i}"))
            e.settle_plans(); got = [sorted(x["lineup"]) for x in e.store.events(d.isoformat()) if x["date"] == d.isoformat() and x["title"] != title]
            self.assertEqual(got, [sorted(["甲团", "乙团", "丙团"] + ["丁团"] * ("One" in title))])

    def test_whose_day_it_is_from_the_line_itself(self):
        """「1.10 上海 新世界树 生日sp」：她自己没有另发预告，行程那一行就写着；照行程占的位用她的名字，标上生诞。"""
        def told(*rows):
            e, d = eng(), D(9)
            for i, row in enumerate(rows):
                e.homes.known["甲乙丙"[i] + "团"] = f"90000000{i}"
                e.cast.route(post(text=f"近期行程\n{d.month}.{d.day} {row}\n{D(12).month}.{D(12).day} 南京", author="甲乙丙"[i] + "团", uid=f"90000000{i}", id=f"wb:4{i}:0", url=f"https://weibo.com/90000000{i}/W{i}"))
            e.settle_plans(); self.assertEqual(e.converge(), 0)
            return [(x["title"], x["tags"], sorted(x["lineup"])) for x in cloud.fold(e.store.events(D(9).isoformat())) if x["date"] == D(9).isoformat()]
        self.assertEqual(told("上海 新世界树 生日sp", "上海 新世界树"), [("甲团 生日SP", ["生诞"], ["乙团", "甲团"])])
        self.assertEqual(told("上海 新世界树 小夏毕业SP", "上海 新世界树 多莉生诞祭"), [("甲团 小夏毕业SP × 乙团 多莉生诞祭", ["生诞"], ["乙团", "甲团"])])
        self.assertEqual(told("上海 新世界树 乙团小夏生日sp", "上海 新世界树 小夏生日sp"), [("乙团 小夏生日SP", ["生诞"], ["乙团", "甲团"])])  # 过生日的是别的团的
        self.assertEqual(told("上海 新世界树", "上海 新世界树"), [("新世界树剧场 拼盘演出（名字待公布）", [], ["乙团", "甲团"])])

    def test_the_hall_from_the_groups_own_schedule(self):
        """主办写「活动地址待公开」，来的团行程里写了「12.31(1933)」：网页上先写这个场地，海报上写着别处、主办公布了，都听主办的；场次上还是空着，不算已经公布。几个团说得不一样、那天另外还有一场、一天写了两个场馆的，不算。"""
        def told(*rows, more=(), lineup=("甲团", "乙团", "丙团")):
            e, d = eng(), D(9)
            e.store.upsert({**BLANK, "title": "某夏 跨年特别活动", "date": d.isoformat(), "city": "上海", "lineup": [*lineup]}, src("主催"))
            for t in more:
                e.store.upsert({**BLANK, "title": t, "date": d.isoformat(), "city": "上海", "venue": "某某剧场", "start": "18:00", "lineup": ["甲团", "戊团"]}, src("主催", 2))
            for i, at in enumerate(rows):
                e.homes.known["甲乙丙"[i] + "团"] = f"90000000{i}"
                at and e.cast.route(post(text=f"近期行程\n{d.month}.{d.day} {at}", author="甲乙丙"[i] + "团", uid=f"90000000{i}", id=f"wb:3{i}:0", url=f"https://weibo.com/90000000{i}/X{i}"))
            e.converge(); self.assertEqual(e.converge(), 0)
            return e, page(e)
        def page(e, **got):
            e.no_app = True
            with tempfile.TemporaryDirectory() as d:
                cloud.publish(e, Path(d) / "home", "", [], mock.Mock(dir=Path(d), dress=lambda *_: got))
                x = next(x for x in json.loads((Path(d) / "home/state.json").read_text("utf-8"))["events"] if x["title"].startswith("某夏"))
            self.assertNotIn("lent", x)
            return x.get("venue")
        e, at = told("(1933)", "上海")
        [x] = e.store.events()
        self.assertEqual((at, x["venue"], page(e, venue="聚一场8号馆"), e.out), ("1933老场坊", None, "聚一场8号馆", []))
        for rows, o in ((["(1933)", "上海 新世界树"], {}), (["(1933)"], {"more": ["别的夜场"]}), (["(1933)"], {"lineup": ["乙团", "丙团"]}), ([f"(1933)\n{D(9).month}.{D(9).day} 又又中心"], {})):
            self.assertIsNone(told(*rows, **o)[1], rows)
        said = {**BLANK, "title": x["title"], "date": x["date"], "city": "上海", "lineup": x["lineup"]}
        for new, want in (({"start": "19:00"}, "1933老场坊"), ({"start": "19:00", "venue": "聚一场8号馆"}, "聚一场8号馆")):
            _, changes, y = e.store.upsert({**said, **new}, src("主催"))
            self.assertEqual((y["id"], page(e), any("1933" in c for c in changes)), (x["id"], want, False))
        self.assertEqual((e.converge(), len(e.store.events()), page(e)), (0, 1, "聚一场8号馆"))

        for rows, want in (({"甲团": "成都 不歪艺术空间", "乙团": "成都 不歪艺术空间mini厅"}, "不歪艺术空间 mini厅"), ({"甲团": "成都 不歪艺术空间"}, None), ({"甲团": "成都 不歪艺术空间", "乙团": "成都 天府红7F胜记冰室"}, None)):  # 几个团凑出来的「某地 拼盘演出」：两个团写了同一处才算
            e = eng(); self.going(e, {**{x + "团": "成都" for x in "丙丁戊己庚辛壬癸"}, **rows})
            x = next((x for x in self.settled(e) if x.get("act") == engine.MET and x["date"] == D(9).isoformat() and "丙团" in x["lineup"]), {})
            self.assertEqual((x.get("venue") or x.get("lent")), want, rows)

        e, d = eng(), D(9)  # 生日预告先借了场地，行程后来改成没定的，跟着撤回
        e.homes.known["甲团"] = "900000001"
        e.store.upsert({**BLANK, "title": "甲团 小夏生日SP", "date": d.isoformat(), "city": "上海", "lineup": ["甲团"], "plan": ["甲团"], "act": "900000001"}, src("团体"))
        for at in ("新世界树剧场", None):
            e.store.meta("trip:900000001", json.dumps({"name": "甲团", "days": {d.isoformat(): ["上海", at, "u", now().isoformat()]}}))
            e.converge(); self.assertEqual(e.store.events()[0]["lent"], at)

    def test_a_group_says_it_is_coming(self):
        """官号转发这一场的原帖说「全员出席」「在这里见」：补进阵容，照人工核对写的场次也补，原帖重读以后还在。抽奖、道贺、去看的、别的日子的不算。"""
        a, b = D(5), D(6)
        def told(text, who="丁团_Official", days=(a,), trip=None, **o):
            e = eng(); e.homes.known |= {"丁团": "900000004", "甲团": "900000001"}
            trip and e.store.meta("trip:900000004", json.dumps({"name": who, "days": {a.isoformat(): [*trip, "https://weibo.com/900000004/T", now().isoformat()]}}))
            rows = [{**BLANK, "title": f"某某拼盘{d.day}", "date": d.isoformat(), "city": "杭州", "venue": "某某剧场", "lineup": ["甲团", "乙团"]} for d in days]
            for r in rows:
                e.store.upsert(r, src("主催"))
            e.heed([{**post(uid="1", id="wb:21:0", url="https://weibo.com/1/R1", author="某主催", text="某某拼盘"), "said": {"author": who, "uid": "900000004", "at": now(), "text": text, "url": "https://weibo.com/900000004/S", **o}}])
            return e, rows, [x["lineup"] for x in e.store.events()]
        have, more = ["甲团", "乙团"], ["甲团", "乙团", "丁团"]
        md = lambda d: f"{d.month}月{d.day}日"
        for t in (f"{md(a)}来和我们一起跨年吧[举手]全员出席", "在这里见!", "出席成员:💛💜", "演出时间:14:00-14:20", "祝小红生日快乐!全員出席", "在這裡~", "感谢邀请 本次出席成员:💛"):
            self.assertEqual(told(t)[2], [more], t)
        for t in ("转发本条抽3位无料入场,全员出席", "恭喜某某拼盘,期待见面", "这周去看大家!在这里见", "丁团因故无法出席本次演出", f"{md(b)}全员出席", "好期待", "再见啦",
                  "丁团因故無法出席本次演出", "没办法参加啦,大家玩得开心", "这次不能和大家见面了", "这次见不到大家,下次见面吧", "全员请假", "可能出席", "小红将特别出席", "成员小红作为观众参加",
                  "欢迎大家参加!", "购票链接在这里", "参演名单在这里", "祝@某某 首次出演顺利!", "祝参演的大家演出顺利", "观众全员送小卡", "和我们一起支持妹妹团吧", "在这里祝大家圣诞快乐", "上次全员出席,很开心"):
            self.assertEqual(told(t)[2], [have], t)
        self.assertEqual(told("全员出席", who="路人", uid="77")[2], [have])
        for t, trip, want in (("转发微博", ("杭州", None), more), ("好期待", ("杭州", "某某剧场"), more), ("转发微博", ("上海", None), have), ("恭喜", ("杭州", None), have)):  # 只是转发，自己的行程里写着那天去那座城市
            self.assertEqual(told(t, trip=trip)[2], [want], (t, trip))
        self.assertEqual(told("在这里见!", days=(a, b))[2], [have, have])  # 一条帖子两天，没说是哪天
        self.assertEqual(told(f"{md(b)}在这里见!", days=(a, b))[2], [have, more])
        e, [r], _ = told("全员出席")
        _, _, x = e.store.upsert({**r, "lineup": ["甲团", "乙团", "丙团"]}, src("主催"))
        self.assertEqual(x["lineup"], ["甲团", "乙团", "丙团", "丁团"])
        e.converge(); self.assertEqual(e.store.events()[0]["lineup"], ["甲团", "乙团", "丙团", "丁团"])
        e.homes.known["丁团delta"] = "900000004"  # 主办后来列上了，用的是另一种写法：只留一个
        e.store.upsert({**r, "lineup": ["甲团", "乙团", "丙团", "丁团Delta"]}, src("主催")); e.converge()
        self.assertEqual((e.store.events()[0]["lineup"], e.converge()), (["甲团", "乙团", "丙团", "丁团Delta"], 0))
        with mock.patch.dict(store.MEND, {"R1": {a.isoformat(): {"lineup": ["甲团", "戊团"]}}}):  # 照人工核对写的阵容
            e, [r], got = told("全员出席")
            self.assertEqual(got, [["甲团", "戊团", "丁团"]])
            self.assertEqual(e.store.upsert(r, src("主催"))[2]["lineup"], ["甲团", "戊团", "丁团"])

    def test_the_pinned_schedule_already_seen(self):
        """早就看过的帖子也记下行程；主页锁着、那时还不记行程的团，照记下的编号把置顶那条再取一次，只取一次。"""
        e, d = eng(), D(9)
        e.homes.known["甲团"] = "900000001"
        p = post(text=f"近期行程\n{d.month}.{d.day} 武汉", author="甲团", uid="900000001", id="wb:31:0", url="https://weibo.com/900000001/Y")
        e.store.is_new(p["id"])
        e._take_posts(mock.Mock(), [p], "uid:900000001", e.role_of)
        self.assertEqual([*json.loads(e.store.meta("trip:900000001"))["days"]], [d.isoformat()])
        e.homes.known["乙团"] = "900000002"
        e.store.upsert({**BLANK, "title": "某某拼盘", "date": D(3).isoformat(), "lineup": ["甲团", "乙团"]}, src("主催"))
        e.store.meta("top:900000002", "wb:41:0@x#5")
        e.cast.plan(e.store.events(), set())
        self.assertEqual([x for x in e.cast.due() if x[0] == "path"], [("path", "900000002")])
        wb = mock.Mock(); wb.bid.return_value = "Z"; wb.original.return_value = {**p, "uid": "900000002", "id": "wb:41:0"}
        e.cast.do(wb, "path", "900000002")
        self.assertEqual((wb.original.call_args[0], [*json.loads(e.store.meta("trip:900000002"))["days"]]), (("https://weibo.com/900000002/Z",), [d.isoformat()]))
        self.assertNotIn("path", [x[0] for x in e.cast.due()])

    def test_the_schedule_of_a_locked_page(self):
        """主页锁着的团看不到置顶：搜「团名 行程」「团名 2027」「团名」，行程表就记下来，过五天再搜一次；一直不知道往后去哪的，过一天就再搜；读法改进以后，看过的置顶也再读一遍。"""
        e, u = eng(), "900000003"
        e.homes.known["丙团"] = u
        e.store.upsert({**BLANK, "title": "某某拼盘", "date": D(3).isoformat(), "lineup": ["丙团", "丁团"]}, src("主催"))
        e.cast.plan(e.store.events(), set())
        path = lambda: [x[1] for x in e.cast.due() if x[0] == "path"]
        self.assertEqual(path(), [])
        e.store.meta(f"shut:{u}", (now() + dt.timedelta(days=3)).isoformat())
        self.assertEqual(path(), [u])
        rows = "".join(f"\n{D(i).month}.{D(i).day} 上海 {s}" for i, s in ((3, "新世界树"), (9, "聚8"), (10, "MAO")))
        p = {**post(text="【丙团行程表】" + rows, author="丙团", uid=u, id="wb:51:0", url=f"https://weibo.com/{u}/Q"), "long": False}
        wb = mock.Mock(); wb.search.side_effect = lambda q: [p, {**p, "uid": "5", "id": "wb:52:0", "author": "路人"}] if q == "丙团" else []
        e.cast.do(wb, "path", u)
        self.assertEqual([c[0][0] for c in wb.search.call_args_list], ["丙团 行程", f"丙团 {(now() + dt.timedelta(days=20)).year}", "丙团"]); wb.full_text.assert_not_called()
        self.assertEqual([*json.loads(e.store.meta(f"trip:{u}"))["days"]], [D(i).isoformat() for i in (3, 9, 10)])
        self.assertIsNone(e.store.meta("trip:5"))
        self.assertEqual(path(), [])
        book, was = e.store.meta(f"trip:{u}"), lambda n: e.store.meta(f"way:{u}", f"{e.store.meta(f'way:{u}').partition('|')[0]}|{(now() - dt.timedelta(days=n)).isoformat()}")
        was(2)
        self.assertEqual(path(), [])
        e.store.meta(f"trip:{u}", "{}")
        self.assertEqual(path(), [u])
        e.store.meta(f"trip:{u}", book); was(6)
        self.assertEqual(path(), [u])
        wb.search.side_effect = lambda q: 1 / 0
        with self.assertRaises(ZeroDivisionError):
            e.cast.do(wb, "path", u)
        self.assertEqual(path(), [u])  # 没搜成，下回再来
        chat = [{**p, "text": f"今天谢谢大家{i}", "id": f"wb:6{i}:0", "url": f"https://weibo.com/{u}/C{i}", "at": now() - dt.timedelta(hours=i), "long": True} for i in range(5)]  # 没显示全的好几条：最像行程表的先取全文，再旧也取
        wb.search.side_effect = lambda q: [*chat, {**p, "text": f"近期行程\n{D(3).month}.{D(3).day} 上海", "id": "wb:70:0", "at": now() - dt.timedelta(days=9), "long": True}]
        wb.full_text.side_effect = lambda p: {**p, "text": f"近期行程\n{D(3).month}.{D(3).day} 上海\n{D(12).month}.{D(12).day} 杭州"} if p["id"] == "wb:70:0" else dict(p)
        e.store.meta(f"trip:{u}", "{}"); e.cast.do(wb, "path", u)
        self.assertEqual(([*json.loads(e.store.meta(f"trip:{u}"))["days"]], wb.full_text.call_count), ([D(i).isoformat() for i in (3, 12)], 3))

    def test_the_schedule_is_not_the_pinned_post(self):
        """主页开着、置顶的是成员介绍：搜一次「团名 行程」，把另一条里的行程表找出来；置顶的就是行程表，就不用搜。"""
        rows = "".join(f"\n{D(i).month}.{D(i).day} 西安" for i in (3, 4))
        for pin, asked in (("【成员】\n甲子\n乙丑", ["戊团 行程"]), ("【行程】" + rows, [])):
            e, u = eng(), "900000005"
            e.homes.known["戊团"] = u
            e.store.upsert({**BLANK, "title": "某某拼盘", "date": D(3).isoformat(), "lineup": ["戊团", "己团"]}, src("主催"))
            e.store.meta(f"top:{u}", "wb:81:0@x#5")
            e.cast.plan(e.store.events(), set())
            p = {**post(text=pin, author="戊团", uid=u, id="wb:81:0", url=f"https://weibo.com/{u}/P"), "long": False}
            wb = mock.Mock(); wb.bid.return_value = "P"; wb.original.return_value = p
            wb.search.return_value = [{**p, "text": "行程预告" + rows, "id": "wb:82:3", "url": f"https://weibo.com/{u}/T"}]
            e.cast.do(wb, "path", u)
            self.assertEqual([c[0][0] for c in wb.search.call_args_list], asked)
            self.assertEqual([*json.loads(e.store.meta(f"trip:{u}"))["days"]], [D(i).isoformat() for i in (3, 4)])

    def test_groups_never_asked_come_first(self):
        """主页锁着的团排队搜行程：一次都没搜过、也不知道她们要去哪的先来，读法改进以后要重读的排最后。"""
        e = eng()
        for i, (way, trip) in enumerate((("0|2026-01-01T00:00:00", "{}"), ("", '{"days": {}}'), ("", ""))):
            u = f"90000001{i}"
            e.homes.known[f"团{i}号"] = u
            e.store.upsert({**BLANK, "title": f"某某拼盘{i}", "city": "上海", "date": D(3 + i).isoformat(), "lineup": [f"团{i}号"]}, src("主催"))
            e.store.meta(f"shut:{u}", (now() + dt.timedelta(days=3)).isoformat())
            [e.store.meta(k, v) for k, v in ((f"way:{u}", way), (f"trip:{u}", trip)) if v]
        e.cast.plan(e.store.events(), set())
        self.assertEqual([x[1] for x in e.cast.due() if x[0] == "path"], ["900000012", "900000011", "900000010"])

    def test_the_schedule_of_a_group_that_hosts(self):
        """名单里算主催、自己也有成员上台的团：近期一场都没排到，也去看她的行程；主页锁着就搜。只办演出的不看。"""
        e, u = eng(), "900000009"
        e.cfg["weibo"]["accounts"] = [{"name": n, "uid": x, "role": r} for n, x, r in (("某某事务所", "900000008", "主催"), ("戊团_official", u, "主催"), ("己团", "900000007", "团体"))]
        e.homes.known = {"某某社": "900000008", "戊团": u, "己团": "900000007"}
        for x in (u, "900000007"):
            e.cast.keep(x, [{"u": f"{x}1", "a": "小夏_戊团", "n": "小夏", "r": "", "c": "", "p": ""}])
        e.cast.plan([], set())
        tour = lambda: [x for x in e.cast.due() if x[0] == "tour"]
        self.assertEqual(tour(), [("tour", u)])
        days = [D(i) for i in (3, 9, 10, 17)]  # 四个多月前发的，表是后来改的，没给修改时间
        p = {**post(text="演出：" + "".join(f"\n{d.month}.{d.day} {x}" for d, x in zip(days, ("鼎植", "聚八", "聚八", "某某 Festival mao"))), author="戊团_official", uid=u, id="wb:81:0", url=f"https://weibo.com/{u}/T"), "at": now() - dt.timedelta(days=130), "long": False}
        wb = mock.Mock(); wb.timeline.side_effect = sources.Locked("锁着"); wb.search.side_effect = lambda q: [p] if q == "戊团 行程" else []
        e.cast.do(wb, "tour", u)
        self.assertEqual({d: x[:2] for d, x in json.loads(e.store.meta(f"trip:{u}"))["days"].items()}, {d.isoformat(): ["上海", h] for d, h in zip(days, ("鼎植偶像公园", "聚一场8号馆", "聚一场8号馆", "MAO Livehouse"))})
        self.assertEqual(tour(), [])
        e.store.meta(f"way:{u}", f"{e.store.meta(f'way:{u}').partition('|')[0]}|{(now() - dt.timedelta(days=6)).isoformat()}")
        self.assertEqual(tour(), [("tour", u)])  # 过五天再看一次
        e.store.meta(f"shut:{u}", ""); e.store.meta(f"trip:{u}", "{}"); wb.search.reset_mock()
        wb.timeline.side_effect = None; wb.timeline.return_value = [{**p, "text": p["text"][:8], "long": True}, {**p, "id": "wb:82:0"}]; wb.full_text.return_value = p
        e.cast.do(wb, "tour", u)
        self.assertEqual(len(json.loads(e.store.meta(f"trip:{u}"))["days"]), 4); wb.search.assert_not_called()  # 主页开着的，看置顶那条
        e.store.meta(f"trip:{u}", "{}"); e.cast.route({**p, "made": p["at"] - dt.timedelta(days=9)})
        self.assertEqual(json.loads(e.store.meta(f"trip:{u}")).get("days", {}), {})  # 知道是哪天改的，照那天算

    def test_a_name_kept_for_the_groups_own_notice(self):
        """更正表里给生日预告起的名字，不拿去给照着同一条帖子占的拼盘用。"""
        d = D(9).isoformat()
        with mock.patch.object(store, "MEND", {"A": {d: {"title": "甲团 小夏生诞", "venue": "某某剧场"}}}):
            for title, want in (("郑州 拼盘演出（名字待公布）",) * 2, ("甲团 生诞", "甲团 小夏生诞")):
                self.assertEqual([store.mend({"title": title, "date": d, "lineup": [], "sources": [{"url": "https://weibo.com/9/A"}]})[k] for k in ("title", "venue")], [want, "某某剧场"])

    def test_the_official_show_takes_the_place_of_a_birthday_notice(self):
        """团先发的生日应援只说了哪天：正式的拼盘公布了（名字里没写生日也一样）就并进去，收藏留着；没有她们的拼盘、别的城市的不动。"""
        for title, lineup, city, left in (("某某拼盘 Vol.3", ["凌晨12点", "乙团"], "上海", 1), ("Aoyi生诞祭 拼盘", [], "上海", 1), ("某某拼盘 Vol.3", ["丙团", "乙团"], "上海", 2), ("某某拼盘 Vol.3", ["凌晨12点"], "北京", 2)):
            e, d = eng(), D(9).isoformat()
            a = e.store.upsert({**BLANK, "title": "Aoyi 生诞祭", "date": d, "city": "上海", "lineup": ["凌晨12点"]}, src("团体", author="凌晨12点_Official"))[2]
            e.store.patch(a["id"], starred=True); e.settle_plans(); self.assertEqual(len(e.store.events()), 1)
            e.store.upsert({**BLANK, "title": title, "date": d, "city": city, "start": "13:00", "venue": "某某剧场", "lineup": lineup}, src("主催", 2)); e.settle_plans()
            got = e.store.events()
            self.assertEqual(len(got), left, title)
            if left == 1:
                self.assertEqual((got[0]["start"], got[0]["venue"], got[0]["starred"], len(got[0]["sources"])), ("13:00", "某某剧场", True, 2))
                self.assertIn("拼盘", got[0]["title"])

    def test_the_official_name_wins(self):
        """团先发的生日预告里场地都写了，主催后来正式公布：用公布的名字，说一声已官宣。揭示板上记的「某团二周年om」，办的那个团自己写了全名：用全名；别的团来演的、秀动上架了的，名字不动。"""
        d = D(9).isoformat(); e = eng()
        e.store.upsert({**BLANK, "title": "夏夏Moa2027生日SP", "date": d, "venue": "音乐唐人馆", "lineup": ["甲团", "乙团"]}, src("团体", author="甲团"))
        _, said, x = e.store.upsert({**BLANK, "title": "Summer Fes. 夏雪祭·夏夏Moa生日SP", "date": d, "venue": "音乐唐人馆", "start": "11:00"}, src("主催", 2))
        self.assertEqual((x["title"], x["lineup"], "主催已官宣" in said), ("Summer Fes. 夏雪祭·夏夏Moa生日SP", ["甲团", "乙团"], True))
        full = "「弹珠逆行」波子汽水_Ramune 二周年ONEMAN Live"
        for lineup, author, more, want in ((["波子汽水Ramune"], "波子汽水_Ramune地下偶像", {}, full), (["波子汽水Ramune", "乙团"], "乙团", {}, "波子汽水二周年om"), (["波子汽水Ramune"], "波子汽水_Ramune地下偶像", {"ticket_url": "https://www.showstart.com/event/1"}, "波子汽水二周年om")):
            e = eng(); e.store.upsert({**BLANK, "title": "波子汽水二周年om", "date": d, "city": "沈阳", "lineup": lineup, **more}, src("揭示板"))
            self.assertEqual(e.store.upsert({**BLANK, "title": full, "date": d, "city": "沈阳", "venue": "北驿馆", "lineup": lineup}, src("团体", 2, author=author))[2]["title"], want)

    def test_the_board_wrote_half_of_the_name(self):
        """揭示板那一行只有短名、没写谁来；办的那个团自己的公告里名字更长：用长的。名字对不上的不动。"""
        d = D(9).isoformat()
        for new, want in (("甲团自习课 第21堂~角&莫莫生日Party~", "甲团自习课 第21堂~角&莫莫生日Party~"), ("乙场馆 甲团自习课 第21堂 演出", "甲团自习课 第21堂")):
            e = eng(); e.store.upsert({**BLANK, "title": "甲团自习课 第21堂", "date": d, "city": "广州", "lineup": []}, src("揭示板", 2))
            self.assertEqual(e.store.upsert({**BLANK, "title": new, "date": d, "city": "广州", "venue": "某某剧场", "start": "19:00", "lineup": ["甲团"]}, src("团体", author="甲团"))[2]["title"], want)

    def test_free_no_longer(self):
        """主办起先写「无料入场」，后来改成普通票 9.9 元：不再标「免费」。只有 VIP 票、摄影票要钱的，还是免费。"""
        d = D(9).isoformat()
        for name, price, want in (("普通票", 9.9, []), ("VIP票", 128, ["免费"]), ("摄影票", 9.9, ["免费"]), ("无料票", 0.01, ["免费"])):
            e = eng(); row = {**BLANK, "title": "某某Fes Vol.13", "date": d, "city": "广州", "venue": "某某剧场", "tags": ["免费"]}
            e.store.upsert(row, src("主催"))
            self.assertEqual(e.store.upsert({**row, "tags": [], "prices": [{"name": name, "price": price}]}, src("主催"))[2]["tags"], want)

    def test_the_organizers_schedule_names_the_same_birthday(self):
        """主办的日程里先写了谁的生诞，团自己又说了一遍：还是那一场。"""
        for first in (0, 1):
            e, d = eng(), D(9)
            def host():
                h = e.store.upsert({**BLANK, "title": "四一Kokona生诞祭", "date": d.isoformat(), "city": "北京"}, src("主催"))[2]
                e.store.patch(h["id"], plan=["某团"], of=1)
            def group():
                e.homes.known["某团"] = "900000001"
                e.ingest_post(post(text=f"2027四一Kokona生日周边公布\n四一Kokona生日SP将于{d.year}年{d.month}月{d.day}日举办,更多情报请关注后续消息", author="某团", uid="900000001", id="wb:5:0", url="https://weibo.com/900000001/K"), "团体")
            (host if first else group)(); (group if first else host)()
            e.settle_plans()
            self.assertEqual([x["title"] for x in e.store.events()], ["四一Kokona生诞祭"], first)

    def test_that_place_already_has_a_show(self):
        """两个馆一起办的、阵容只在时间表图上的场次：写着去那里的团说的就是它，不另外占位。"""
        for venue, rows in (("新世界树剧场 & 聚一场8号馆(南京西路2-68号)", []), ("某某剧场", ["甲团Alpha", "乙团Beta", "丙团Gamma"])):
            e = eng(); d = D(9)
            ev = e.store.upsert({**BLANK, "title": "某某 POP Vol.11", "date": d.isoformat(), "city": "上海", "venue": venue, "start": "11:40"}, src("主催"))[2]
            e.store.meta(f"tt:{ev['id']}", json.dumps({"rows": [[n, 700, 720] for n in rows]}))
            for i, n in enumerate(("甲团Alpha", "乙团Beta", "丙团Gamma")):
                e.homes.known[n.lower()] = f"90000000{i}"
                e.cast.route(post(text=f"行程\n{d.month}.{d.day} 上海 {'' if rows else '世界树'}", author=n, uid=f"90000000{i}", id=f"wb:8{i}:0", url=f"https://weibo.com/90000000{i}/Q{i}"))
            e.settle_plans()
            self.assertEqual([x["title"] for x in e.store.events()], ["某某 POP Vol.11"], venue)

    def test_a_group_joins_the_show_at_that_hall(self):
        """那天那个场地只有一场、阵容还没公布：行程里写了要去那里的团补进去。阵容已经公布的不动。"""
        for extra, want in (("", ["甲团Alpha", "丁团Delta"]), ("OPEN 12:30 START 13:00", ["甲团Alpha"])):
            e = eng(); e.homes.known["丁团delta"] = "900000003"
            row = {**BLANK, "title": "甲团 小夏生日SP", "date": D(6).isoformat(), "venue": "广州·音乐唐人馆", "lineup": ["甲团Alpha"], "start": "13:00" if extra else None}
            e.store.upsert(row, src("团体"))
            e.cast.route(post(text=f"NEXT:\n{D(6).month}.{D(6).day}🏷唐人馆", author="丁团Delta", uid="900000003", id="wb:77:0", url="https://weibo.com/900000003/P77"))
            e.settle_plans(); e.settle_plans()
            self.assertEqual([x["lineup"] for x in e.store.events()], [want])

    def test_the_tickets_came_before_the_news(self):
        """秀动先上了架，几点开演写着、阵容只列了一两个：行程里写了那天去那个场地的团补进去。列了三个以上的、一个团自己的专场、主办已经发过公告的，不动。"""
        def held(title, had, kind="秀动"):
            e = eng(); e.store.upsert({**BLANK, "title": title, "date": D(9).isoformat(), "city": "深圳", "venue": "原鼓LIVE（深圳湾超级总部基地）", "start": "11:50", "lineup": had}, src(kind))
            self.going(e, {"甲团": "深圳 原鼓LIVE", "乙团": "深圳 原鼓"}); e.settle_plans(); e.settle_plans()
            return next(sorted(x["lineup"]) for x in e.store.events() if x["title"] == title)
        name = "「某某」女子偶像拼盘演出丨Somewhere Fes Vol.01"
        self.assertEqual(held(name, ["己方"]), ["乙团", "己方", "甲团"])
        self.assertEqual(held(name, ["己方", "庚方", "辛方"]), ["己方", "庚方", "辛方"])
        self.assertEqual(held("己方 One Man Live", ["己方"]), ["己方"])
        self.assertEqual(held(name, ["己方"], "主催"), ["己方"])

    def test_the_only_show_in_a_small_city(self):
        """小城市那天只有一家主催排着一场、阵容还没公布：行程里只写了那座城市的团，去的就是这一场。当天还有别的场次、写了别的场地的，不算；大城市也不算。"""
        def held(rows, city="南宁", more=None):
            e = eng(); row = {**BLANK, "title": "某某 Idol Party", "date": D(9).isoformat(), "city": city, "plan": ["某某主催"]}
            e.store.upsert(row, src("主催"))
            if more:
                e.store.upsert({**BLANK, "title": more, "date": D(9).isoformat(), "city": city, "venue": "候朋现场", "start": "13:00", "lineup": ["己方", "庚方", "辛方"]}, src("主催", 2))
            self.going(e, rows); e.settle_plans(); e.settle_plans()
            return next(sorted(x["lineup"]) for x in e.store.events() if x["title"] == "某某 Idol Party")
        self.assertEqual(held({"甲团": "南宁", "乙团": "南宁"}), ["乙团", "甲团"])
        self.assertEqual(held({"甲团": "南宁"}), ["甲团"])
        self.assertEqual(held({"甲团": "南宁"}, more="别家之夜"), [])
        self.assertEqual(held({"甲团": "南宁 MAO Livehouse"}), [])
        self.assertEqual(held({"甲团": "广州"}, city="广州"), [])

    def test_a_birthday_of_someone_elses_member(self):
        """别家成员的生诞，两个去演的团各自写在行程里：还是一场，两个团都算，名字用写得全的、不带团名；自己团的照旧带。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"; crew = lambda *n: [{"u": f"{n[0]}{i}", "a": f"{x}_团", "n": x, "r": "", "c": ""} for i, x in enumerate(n)]
        told = lambda *rows: [(x["title"], x["lineup"]) for x in self._birthdays(crew, rows)]
        a, b = ("甲团", f"{l(9)} 广州 Yukii生诞祭"), ("乙团", f"{l(9)} 广州 Yukii 2027生诞祭 love letter")
        for rows in ((a, b), (b, a), (a, b, a)):
            with self.subTest(rows):
                [(title, lineup)] = told(*rows)
                self.assertEqual((title, sorted(lineup)), ("Yukii 2027生诞祭 love letter", ["乙团", "甲团"]))
        own = ("丙团", f"{l(9)} 广州 Yukii生诞祭")  # 她自己的团
        for rows in ((a, own), (own, a)):
            [(title, lineup)] = told(*rows)
            self.assertEqual((title, sorted(lineup)), ("丙团 Yukii生诞祭", ["丙团", "甲团"]))
        self.assertEqual(sorted(told(a, ("乙团", f"{l(9)} 上海 Yukii生诞祭"))), [("Yukii生诞祭", ["乙团"]), ("Yukii生诞祭", ["甲团"])])  # 不在一座城市
        self.assertEqual(told(("甲团", f"{l(9)} 广州 没见过的人生诞祭")), [("甲团 没见过的人生诞祭", ["甲团"])])

    def _birthdays(self, crew, rows):
        e = eng(); ids = {n: f"90000000{i}" for i, n in enumerate(("甲团", "乙团", "丙团"))}; e.homes.known |= ids
        for n, names in (("甲团", ("莫莫", "琉璃", "小昼")), ("乙团", ("星铃", "弱弱", "黛黛")), ("丙团", ("Yukii", "朝露", "青苔"))):
            e.cast._save(f"crew:{ids[n]}", crew(*names))
        for i, (n, row) in enumerate(rows):
            e.ingest_post(post(text=f"近期行程\n{row}", author=n, uid=ids[n], id=f"wb:6{i}:0", url=f"https://weibo.com/{ids[n]}/B{n}", secs=100 - i), "团体")
        return e.store.events()

    def test_the_shows_own_name_beats_the_schedule(self):
        """一条写「小绝生日sp」，另一条写了那场演出自己的名字：同一场，用演出的名字。只在搜索里见过的帖子，一样占位。"""
        d = D(9); e = eng(); e.homes.known["甲团"] = "900000001"
        say = lambda t, i, kind="微博", at=60: e.ingest_post(post(text=t, author="甲团", uid="900000001", id=f"wb:7{i}:0", url=f"https://weibo.com/900000001/S{i}", secs=at), kind)
        got = lambda: [(x["title"], x["lineup"], x["city"]) for x in e.store.events()]
        say(f"「尾声」将在{d.month}.{d.day} HiLAND Hyper Link小绝生诞中回归", 1, at=90); self.assertEqual(got(), [("HiLAND Hyper Link 小绝生诞", ["甲团"], None)])
        say(f"近期行程\n{d.month}.{d.day} 武汉 小绝生日sp", 2); self.assertEqual(got(), [("HiLAND Hyper Link 小绝生诞", ["甲团"], "武汉")])
        e, row = eng(), f"近期行程\n{d.month}.{d.day} 武汉 小绝🎂"
        say(row, 3); self.assertEqual(got(), [])  # 没认过主页的账号，搜到的不算
        e.homes.known["甲团"] = "900000001"; say(row, 4, at=60 * 86400); self.assertEqual(got(), [])  # 两个月前的
        say(row, 5); self.assertEqual(got(), [("甲团 小绝 生诞", ["甲团"], "武汉")])

    def test_the_schedule_adds_whose_day_it_is(self):
        """主催日程改过，名字后面添上了是谁的生诞：跟着改；换了别的写法的不动。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"; e = eng()
        for i, t in enumerate(("【偶像回响Live Vol.39】", "【偶像回响Live Vol.39】林林🎂")):
            e.ingest_post(post(text=f"主催日程预告:\n{l(3)}{t}\n{l(9)}【偶像回响Live Vol.40】\n{l(12)}【某某Fes 2.0】", author="夏至Official", id=f"wb:1:{i}", url="https://weibo.com/9/A", secs=60 - i), "主催")
        self.assertEqual([x["title"] for x in e.store.events()], ["偶像回响Live Vol.39 林林生诞", "偶像回响Live Vol.40", "某某Fes 2.0"])
        e.ingest_post(post(text=f"主催日程预告:\n{l(3)}【偶像回响Live Vol.38】\n{l(9)}【偶像回响Live Vol.40】\n{l(12)}【某某Fes 2.0】", author="夏至Official", id="wb:1:2", url="https://weibo.com/9/A", secs=57), "主催")
        self.assertEqual([(x["title"], x["tags"]) for x in e.store.events()][0], ("偶像回响Live Vol.38", []))  # 改成了别的一期，不再是谁的生诞

    def test_her_own_show_has_her_in_it(self):
        """名字里写着自己团名的 One Man、周年、生诞，没单列阵容：至少有自己，写了几个日子的也算；别家的专场不算。"""
        rows = lambda *t: [{"title": x, "lineup": []} for x in t]
        for titles, want in ((("VERGE · 永昼Eternal Mini Oneman-Live", "某某拼盘 Vol.3"), [["永昼Eternal"], []]), (("永昼Eternal 2周年", "别团 One Man Live"), [["永昼Eternal"], []])):
            found = rows(*titles); eng()._own_bill(found, {"author": "永昼Eternal_Official", "text": ""})
            self.assertEqual([x["lineup"] for x in found], want)

    def test_the_hall_is_not_an_act(self):
        """场馆替她们发的「甲团两周年ONEMAN LIVE来啦!@甲团」：上台的是甲团，不是场馆；没认出是谁的就空着。"""
        e = eng(); e.homes.known["甲团alpha"] = "8"; hall = {"author": "某某Livehouse", "uid": "55"}
        e.cfg["weibo"]["accounts"] = [*e.cfg["weibo"]["accounts"], {"name": "某某Livehouse", "uid": "55", "role": "场地", "city": ""}]
        for title, text, want in (("星落两幕甲团Alpha两周年ONEMAN LIVE", "来啦!@甲团Alpha @某某Livehouse", ["甲团Alpha"]), ("某某Livehouse 两周年", "@某某Livehouse", [])):
            found = [{"title": title, "lineup": []}]; e._own_bill(found, {**hall, "text": text}); self.assertEqual(found[0]["lineup"], want)

    def test_the_host_stands_above_her_guests(self):
        """自己办的场：「@甲团」单独一行，下面「特邀嘉宾」只点了客人，自己也在。"""
        e = eng(); e.homes.known["甲团alpha"] = "8"; p = {"author": "甲团Alpha", "uid": "8", "text": "圣诞特别活动\n@甲团Alpha\n\n特邀嘉宾:\n@乙团\n@丙团"}
        for text, want in ((p["text"], ["甲团Alpha", "乙团", "丙团"]), (p["text"].replace("特邀嘉宾", "演出阵容"), ["乙团", "丙团"])):
            found = [{"title": "圣诞特别活动", "lineup": ["乙团", "丙团"]}]; e._own_bill(found, {**p, "text": text}); self.assertEqual(found[0]["lineup"], want)
        for line, want in (("本场|某某系列 & 甲团Alpha的期末考", ["甲团Alpha", "乙团", "丙团"]), ("本场|某某系列", ["乙团", "丙团"])):  # 「嘉宾: 乙团|丙团」：客人写了，主角在「本场|」那一行
            found = [{"title": "某某系列 Vol.4", "lineup": ["乙团", "丙团"]}]; e._own_bill(found, {**p, "at": dt.datetime(2026, 12, 21), "text": f"💠某某系列 Vol.4💠\n✨{line}\n▫️嘉宾: 乙团|丙团"}); self.assertEqual(found[0]["lineup"], want)

    def test_her_birthday_has_her_own_group(self):
        """团体给自己人办的生诞祭，「🎤 嘉宾:」下面 @ 的都是客人：过生日的是自己团的，自己也在；替别家发的不加。"""
        e = eng(); e.homes.known["甲团alpha"] = "8"; e.cast.crew = lambda home: [{"n": "莫莫", "r": "Momo", "u": "1", "a": "莫莫_甲团", "c": "", "s": ""}] if home == "8" else []
        for title, head, want in (("莫莫2026生诞祭", "🎤 嘉宾:", ["甲团Alpha", "乙团", "丙团"]), ("ALPHA GAME & Momo BIRTHDAY SPECIAL", "🩶GUEST", ["甲团Alpha", "乙团", "丙团"]), ("小白2026生诞祭", "🎤 嘉宾:", ["乙团", "丙团"]), ("莫莫2026生诞祭", "演出阵容:", ["乙团", "丙团"])):
            found = [{"title": title, "lineup": ["乙团", "丙团"]}]; e._own_bill(found, {"author": "甲团Alpha", "uid": "8", "at": dt.datetime(2026, 12, 21), "text": f"『{title}』\n{head}\n@乙团\n@丙团"}); self.assertEqual(found[0]["lineup"], want, title + head)

    def test_who_helps_out_at_her_own_show(self):
        """「甲团 1st Anniversary」下面写着「【助演团队】:@乙团」：那是请来助演的，不是演出名；几天都是她们俩。"""
        text = f"🌌甲团Alpha 1st Anniversary🌟\n\n🧱➕关抽三人平分126\n\n【助演团队】:\n@乙团__Official \n【免费入场】\n\n⏰{D(3).month}月{D(3).day}日·Live 时间:\n【19:50】:入场\n【20:00】:演出开始\n🏠地点:成都市成华区完美文创公园4号仓\n\n⏰{D(4).month}月{D(4).day}日·Live 时间:\n【19:20】:入场\n【19:30】:演出开始\n地点:📍北京·声花LiveHouse"
        e, p = eng(), post(text=text, author="甲团Alpha-Official", uid="777")
        found = engine.read_post(p, "团体"); e._own_bill(found, p)
        self.assertEqual([(x["title"], x["lineup"], x["city"], x["open"], x["start"]) for x in found], [("甲团Alpha 1st Anniversary", ["甲团Alpha", "乙团"], "成都", "19:50", "20:00"), ("甲团Alpha 1st Anniversary", ["甲团Alpha", "乙团"], "北京", "19:20", "19:30")])
        p["text"] = text.replace("@乙团__Official ", "@乙团__Official \n@丙团_Official")
        found = engine.read_post(p, "团体"); e._own_bill(found, p)
        self.assertEqual({tuple(x["lineup"]) for x in found}, {("甲团Alpha", "乙团", "丙团")})
        for who, want in (("🤡SPECIAL GUEST🃏\n@般若海岸", ["甲团Alpha", "般若海岸"]), ("GUEST:@琦琦kiki-MISOLOGY", ["甲团Alpha"]), ("GUEST\n@乙团_official\n@丙团", ["甲团Alpha", "乙团", "丙团"])):
            p["text"] = f"莫莫生诞 Special 甲团Alpha Oneman Live\n{D(3):%Y.%m.%d}\n📍上海·MAO Livehouse\nOPEN 12:30\nSTART 13:00\n\n{who}\n\n预售票:90元"
            found = engine.read_post(p, "团体"); e._own_bill(found, p)
            self.assertEqual([x["lineup"] for x in found], [want], who)

    def going(self, e, rows, n=9, cut="近期行程"):
        """几个团各发一条行程：{团: 那一行写什么}，日子都是同一天。编号跟着团名走。几条算同一时刻发的：先后差一秒，团名的顺序就会变。"""
        at = post()["at"]
        for who, line in rows.items():
            i = "甲乙丙丁戊己庚辛壬癸子丑寅卯辰".index(who[0]) + 1
            e.homes.known[who.lower()] = f"90000000{i}"
            e.cast.route(post(text=f"{cut}\n{D(n).month}.{D(n).day} {line}\n{D(15 + i).month}.{D(15 + i).day} 南京", author=who, uid=f"90000000{i}", id=f"wb:5{i}:0", at=at, url=f"https://weibo.com/90000000{i}/V{i}"))

    def test_two_halls_in_one_evening(self):
        """「第一场 … 地点:又又中心」「第二场 … 地点:1933老场坊」，或者分成两条写：各写了几点上台，两场都有她。阵容早就公布的那一场也补上；没写上台时间、开演时间写明了的不补。"""
        day = f"{D(9).year}.{D(9).month}.{D(9).day}"
        def held(*texts, **o):
            e = eng()
            e.store.upsert({**BLANK, "title": "甲某之夜", "date": D(9).isoformat(), "city": "上海", "venue": "又又中心", "start": "17:30", "lineup": ["甲团", "戊团", "己团", "庚团", "辛团"]}, src("主催"))
            e.store.upsert({**BLANK, "title": "乙某之夜", "date": D(9).isoformat(), "city": "上海", "venue": "1933老场坊", "lineup": ["戊方", "己方", "庚方", "辛方"], **o}, src("主催", 2))
            e.homes.known["甲团"] = "900000001"
            for i, t in enumerate(texts):
                p = post(text=t, author="甲团", uid="900000001", id=f"wb:9{i}:0", url=f"https://weibo.com/900000001/W{i}")
                e.cast.route(p); e.cast.hear(p)
            e.converge(); e.converge()
            self.assertEqual(len(e.store.events()), 2)
            return "甲团" in next(x["lineup"] for x in e.store.events() if x["title"] == "乙某之夜")
        one = f"『{day}』\n「第一场」\n出席成员:全员\n演出时间:20:25-20:45\n特典时间:18:30-20:00\n地点:又又中心\n「第二场」\n出席成员:全员\n演出时间:%s\n特典时间:无特典\n地点:1933老场坊"
        self.assertTrue(held(one % "22:15-22:30"))
        self.assertFalse(held(one % "待定"))
        self.assertFalse(held(one % "22:15-22:30", start="13:00"))
        two = [f"{day}\n演出时间:20:25-20:45\n特典时间:18:30-20:00\n演出地点:又又中心\n出席成员:全员", f"{day}\n演出地点:1933老场坊\n演出时间:22:15-22:30\n出席成员:全员"]
        self.assertTrue(held(*two))
        self.assertTrue(held(one % "22:15-22:30", two[0].replace("又又中心", "聚一场5号馆")))  # 后来又单发一条其中一场的
        self.assertTrue(held(two[0].replace("又又中心", "聚一场5号馆"), one % "22:15-22:30"))
        self.assertTrue(held(*two, f"{day}\n上海 又又中心&1933老场坊"))
        self.assertFalse(held(two[0], two[1].replace("演出时间:22:15-22:30\n", "")))

    def test_her_party_is_not_everybodys(self):
        """成都有一家自己的周年公演，还没说在哪、只写了自己；同一天另外八个团的行程都写着成都：另占一个位。只多出来几个团的，说不准是不是去那里。"""
        def held(n, title="己方 三周年公演"):
            e = eng(); e.store.upsert({**BLANK, "title": title, "date": D(9).isoformat(), "city": "成都", "lineup": ["己方"]}, src("主催"))
            self.going(e, {x + "团": "成都" for x in "甲乙丙丁戊己庚辛"[:n]})
            return [len(x["lineup"]) for x in self.settled(e) if x.get("act") == engine.MET and x["date"] == D(9).isoformat()]
        self.assertEqual([held(8), held(6), held(8, "某某之夜")], [[8], [], []])

    def test_her_hour_tells_which_show(self):
        """萌趣厂那天有一场，阵容只写了一家；另一个团自己写的上台时间正好在它开演以后、结束以前：去的就是这一场。"""
        def held(say):
            e = eng(); e.store.upsert({**BLANK, "title": "某某之夜", "date": D(9).isoformat(), "city": "上海", "venue": "萌趣厂", "start": "19:00", "end": "21:00", "lineup": ["己方"]}, src("主催"))
            e.homes.known["甲团"] = "900000001"; p = post(text=f"{D(9).month}.{D(9).day}\n演出地点:上海 萌趣厂\n演出时间:{say}", author="甲团", uid="900000001", id="wb:51:0", url="https://weibo.com/900000001/V1")
            e.cast.route(p); e.cast.hear(p); e.settle_plans()
            return next(x["lineup"] for x in e.store.events() if x["title"] == "某某之夜")
        self.assertEqual([held("19:00-19:15"), held("14:00-14:15")], [["己方", "甲团"], ["己方"]])

    def test_one_hall_does_not_speak_for_the_whole_city(self):
        """成都一天不止一场：只有丁团写了场地，别家只写了城市，不能说都在那里；丁团也照样列着。小城市两家的，多半就是同一处。"""
        where = "成都 天府红7F胜记冰室"
        e = eng(); self.going(e, {"甲团": "成都", "乙团": "成都", "丙团": "成都", "丁团": where}); [x] = self.settled(e)
        self.assertEqual((x["venue"], x["title"], sorted(x["lineup"])), (None, "成都 拼盘演出（名字待公布）", sorted(["甲团", "乙团", "丙团", "丁团"])))
        e = eng(); self.going(e, {"甲团": "成都", "丁团": where}); [x] = self.settled(e)
        self.assertEqual((x["venue"], sorted(x["lineup"])), ("胜记冰室", sorted(["甲团", "丁团"])))

    def test_two_halls_and_the_rest_of_the_city(self):
        """成都跨年夜：四个团写明在胜记冰室、两个团写明在不歪艺术空间，另外九个团只写了城市：两个馆各列一条，还没说在哪的另列一条，谁都不漏。"""
        a, b, c = [f"{x}团" for x in "甲乙丙丁"], ["戊团", "己团"], [f"{x}团" for x in "庚辛壬癸子丑寅卯辰"]
        e = eng(); self.going(e, {**dict.fromkeys(a, "成都 天府红7F胜记冰室"), **dict.fromkeys(b, "成都 不歪艺术空间mini厅"), **dict.fromkeys(c, "成都")}, 9)
        self.assertEqual({x["venue"]: sorted(x["lineup"]) for x in self.settled(e)}, {"胜记冰室": sorted(a), "不歪艺术空间": sorted(b), None: sorted(c)})

    def settled(self, e):
        """跑到不动为止只要一遍：第二遍存档一个字都不改（每五分钟跑一轮，来回改会不停地推送）。"""
        dump = lambda: {x["id"]: {k: v for k, v in x.items() if k != "updated"} for x in e.store.events("")}
        e.settle_plans(); one = dump()
        self.assertEqual((e.settle_plans(), dump()), (0, one))
        return cloud.fold(e.store.events())

    def test_who_is_only_guessed(self):
        """照着同一天、同一个地方放进来的团，另记在 near 里，阵容照旧写着；正文、转发、同一个活动名、旗下的团连场馆都对上的，不算推断。"""
        def told(rows, title="戊团 小红生日SP", kind="团体", patch=(), **o):
            e = eng(); e.homes.known["戊团"] = "900000005"
            e.store.upsert({**BLANK, "date": D(9).isoformat(), "title": title, "lineup": ["戊团"], **o}, src(kind, author="戊团" if kind == "团体" else "某夏"))
            e.store.patch(e.store.events()[0]["id"], **dict(patch)); self.going(e, rows)
            [x] = self.settled(e)
            return x["title"], x["lineup"], x.get("near") or []
        guest = {"venue": "某某剧场", "start": "18:00"}
        self.assertEqual(told({"甲团": "广州 喜邻里"}, venue="粤发LIVE"), ("戊团 小红生日SP", ["戊团", "甲团"], ["甲团"]))  # 只是同一个场馆
        self.assertEqual(told({"甲团": "广州 喜邻里"}, venue="粤发LIVE", patch={"came": ["甲团"]})[2], [])  # 她们转发时说了要来
        self.assertEqual(told({"甲团": "广州 参加某某文化年会"}, "某某文化年会", "主催", lineup=["戊团", "己团"], **guest), ("某某文化年会", ["戊团", "己团", "甲团"], []))  # 写了同一个活动名
        ours = {"plan": ["某夏", "甲团", "乙团"], "title": "某夏 主催演出（名字待公布）", "kind": "主催", "lineup": []}
        self.assertEqual(told({"甲团": "广州 喜邻里", "乙团": "广州"}, venue="喜邻里", patch={"plan": ours["plan"]}, **{k: v for k, v in ours.items() if k != "plan"})[1:], (["甲团", "乙团"], ["乙团"]))  # 旗下的：场馆对得上的算，只有城市的是推断
        self.assertEqual(told({}, "戊团 小红生日SP")[2], [])

    def test_a_guess_that_is_later_written_down(self):
        """推断的团，后来主办的正文写上了，就不再是推断的；公布的阵容比推断的短，也听公布的。"""
        e = eng(); d = D(9).isoformat(); base = {**BLANK, "date": d, "title": "戊团 小红生日SP", "venue": "粤发LIVE"}
        e.store.upsert({**base, "lineup": ["戊团"]}, src("主催")); self.going(e, {"甲团": "广州 喜邻里", "乙团": "广州 粤发LIVE"})
        self.assertEqual(self.settled(e)[0]["near"], ["甲团", "乙团"])
        e.store.upsert({**base, "lineup": ["戊团", "甲团_Official"]}, src("主催", 2)); [x] = self.settled(e)
        self.assertEqual((sorted(x["lineup"]), x["near"]), (["乙团", "戊团", "甲团_Official"], ["乙团"]))
        e.store.upsert({**base, "lineup": ["戊团", "甲团", "乙团"]}, src("主催", 3)); [x] = self.settled(e)
        self.assertEqual((len(x["lineup"]), x.get("near")), (3, None))

    def test_the_name_on_the_second_line(self):
        """「1.3(SUN.)广州」下一行才写活动名，再下一行写着 OPEN / START：占位的场次叫这个名字，入场、开演也带上。"""
        e = eng(); line = "(SUN.)广州\nMini Starry Fes In GZ\n🕰 OPEN 12:00/START 12:30\n📍 粤发LIVE"
        self.going(e, {"甲团": line, "乙团": "广州 粤发LIVE"}); [x] = self.settled(e)
        self.assertEqual((x["title"], x["open"], x["start"], x["lineup"]), ("Mini Starry Fes", "12:00", "12:30", ["甲团", "乙团"]))
        self.going(e, {"丙团": line.replace("12:", "13:")}); [x] = self.settled(e)  # 两家写的不一样：说不准
        self.assertEqual((x["title"], x["open"], x["start"]), ("Mini Starry Fes", None, None))

    def test_moved_to_the_next_building(self):
        """来演的团各自改了情报，同一个园区写成另一号楼：两个团写的一样才改，主办重发旧地址也不改回去。"""
        hall = "首章新所%s号楼4楼会议室"; d = D(9); day = f"{d.month}.{d.day}"
        def told(*says, at=0):
            e = eng(); e.homes.known.update({"甲团": "900000001", "乙团": "900000002", "丙团": "900000003"})
            e.store.upsert({**BLANK, "title": "某某文化年会", "date": d.isoformat(), "city": "杭州", "venue": hall % 1 + "(水墩北路1号)", "lineup": ["甲团", "乙团", "丙团"]}, src("主催", 3))
            for i, n in says:
                e._rehoused(post(text=f"年会日期:{day}\n⛳️年会地点:杭州市上城区水墩北路1号{hall % n}", author="某团", uid=f"90000000{i}", id=f"wb:8{i}:0", url=f"https://weibo.com/90000000{i}/B{i}"))
            return e
        where = lambda e: e.store.events()[0]["venue"]
        self.assertEqual(where(told((1, 3))), hall % 1 + "(水墩北路1号)")
        self.assertEqual(where(told((1, 3), (1, 3))), hall % 1 + "(水墩北路1号)")
        self.assertEqual(where(told((1, 3), (2, 2))), hall % 1 + "(水墩北路1号)")
        e = told((1, 3), (2, 3)); self.assertEqual((where(e), len(e.out)), (hall % 3 + "(水墩北路1号)", 0))
        e.store.upsert({**BLANK, "title": "某某文化年会", "date": d.isoformat(), "city": "杭州", "venue": hall % 1 + "(水墩北路1号)", "lineup": ["甲团", "乙团", "丙团"]}, src("主催", 3))
        self.assertEqual((where(e), len(e.store.events())), (hall % 3 + "(水墩北路1号)", 1))

    def test_a_group_writes_another_hour_than_the_board(self):
        """表发出来以后，来演的团自己写的上台时间差了二十分钟：连她附的图一起记到那一场；一样的、写得比表早的、差得太远的不记。"""
        names, day = [f"{x}团" for x in "甲乙丙丁戊己庚辛"], D(5)

        def told(hour, back=0, pics=("9" * 32,), rows=None):
            e = eng(); e.homes.known["乙团"] = "900000002"; s = {**src("主催", 3), "at": (now() - dt.timedelta(hours=30)).isoformat(), "pics": ["8" * 32], **({"rows": rows} if rows else {})}
            e.store.upsert({**BLANK, "title": "某某Fes", "date": day.isoformat(), "city": "上海", "venue": "某某剧场", "start": "12:00", "lineup": names}, s); x = e.store.events()[0]
            e.store.meta(f"tt:{x['id']}", json.dumps({"pics": ["8" * 32], "rows": [[n, 720 + 20 * i, 740 + 20 * i] for i, n in enumerate(names)]}))
            p = {**post(text="x", author="乙团", uid="900000002", id="wb:7:0", url="https://weibo.com/900000002/B7"), "at": now() - dt.timedelta(hours=1 + back), "pics": [*pics]}
            e.store.meta("stand:900000002", json.dumps({day.isoformat(): {"at": p["at"].isoformat(), "k": p["url"], "v": [[hour + 40, hour + 130, "", "A区", hour]]}}))
            e._retimed(p); e._retimed(p)
            return [(s["pics"], s["turn"][:2]) for s in e.store.events()[0]["sources"] if s.get("turn")]
        self.assertEqual(told(760), [(["9" * 32], ["乙团", 760])])
        self.assertEqual((told(740), told(760, 48), told(900)), ([], [], []))
        self.assertEqual(told(715, rows=[[720 + 20 * i, 740 + 20 * i, n] for i, n in enumerate(names)]), [])  # 主办用文字写明了：图还是旧的，来演的团照旧图抄

    def test_guests_folded_into_a_birthday(self):
        """占位并进寿星的预告：寿星那几个团以外都是推断的；没有寿星的占位拼盘不另记。"""
        e = eng(); self.going(e, {"甲团": "上海 新世界树 生日sp", "乙团": "上海 新世界树", "丙团": "上海 新世界树"})
        [x] = self.settled(e); self.assertEqual((x["title"], sorted(x["lineup"]), sorted(x["near"])), ("甲团 生日SP", ["丙团", "乙团", "甲团"], ["丙团", "乙团"]))
        e = eng(); self.going(e, {"甲团": "上海 新世界树", "乙团": "上海 新世界树"})
        [x] = self.settled(e); self.assertEqual((x["title"].endswith("拼盘演出（名字待公布）"), x.get("near")), (True, None))
        e = eng(); e.store.upsert({**BLANK, "title": "甲团 小夏生日SP", "date": D(9).isoformat(), "city": "武汉", "lineup": ["甲团"]}, src("团体"))
        e.store.patch(e.store.events()[0]["id"], plan=["甲团"], act="900000001"); self.going(e, {"甲团": "武汉", "乙团": "武汉", "丙团": "武汉"})
        [x] = self.settled(e); self.assertEqual((x["title"], x["lineup"][0], sorted(x["near"])), ("甲团 小夏生日SP", "甲团", ["丙团", "乙团"]))

    def test_guesses_leave_once_the_show_is_known(self):
        """几点、在哪都公布了：日程只写同一座城市的不再列；日程写的就是这个场馆的留着。"""
        e = eng(); e.homes.known["戊团"] = "900000005"
        e.store.upsert({**BLANK, "title": "戊团 小红生日SP", "date": D(9).isoformat(), "lineup": ["戊团"], "venue": "粤发LIVE"}, src("团体", author="戊团"))
        self.going(e, {"甲团": "广州", "乙团": "广州 粤发LIVE"}); self.settled(e); [x] = e.store.events()
        e.store.patch(x["id"], lineup=["戊团", "甲团", "乙团"], met=["甲团", "乙团"], near=["甲团", "乙团"])  # 场馆还没公布时照着城市放进来的
        [x] = self.settled(e); self.assertEqual((x["near"], x["there"]), (["甲团", "乙团"], ["乙团"]))
        e.store.patch(x["id"], start="18:00", open="17:30"); [x] = self.settled(e); self.assertEqual((x["lineup"], x["near"]), (["戊团", "乙团"], ["乙团"]))

    def test_the_real_name_replaces_the_stand_in(self):
        """占位已经转正、名字还是「（名字待公布）」：主催公布了正式的名字就换上，手写的临时叫法跟着作废。"""
        d = D(3).isoformat(); base = {**BLANK, "date": d, "venue": "粤发LIVE", "start": "16:15", "lineup": ["甲团"]}
        s = Store(":memory:"); s.upsert({**base, "title": "夏至 × 某某 联合主办（名字待公布）"}, src("主催"))
        with mock.patch.object(store, "MEND", {"R1": {d: {"title": "夏至 × 某某 联合主办（名字待公布）"}}}):
            s.upsert({**base, "title": "夏夏 & 冬冬 Fes. 再见2026"}, src("主催", 2)); s.mend_all()
        self.assertEqual([x["title"] for x in s.events()], ["夏夏 & 冬冬 Fes. 再见2026"])
        s = Store(":memory:"); s.upsert({**base, "title": "夏至 × 某某 联合主办（名字待公布）"}, src("主催")); s.upsert({**base, "title": "跨年拼盘"}, src("团体", 2))
        self.assertIn("名字待公布", s.events()[0]["title"])

    def test_the_guesses_follow_the_spelling_on_the_page(self):
        """网页上统一了写法，near 里的跟着；没有推断的就不带这一项，日程没写城市的不把常驻的城市当成写明的。"""
        e = eng(); e.no_app = True; d = D(9).isoformat()
        for i in range(3):
            e.store.upsert({**BLANK, "title": f"别场{i}", "date": D(20 + i).isoformat(), "lineup": ["空色轨迹", "戊团"]}, src("主催", 50 + i)); e.store.learn_groups(["空色轨迹"])
        e.store.upsert({**BLANK, "title": "戊团 小红生日SP", "date": d, "lineup": ["戊团", "空色軌跡", "甲团"], "met": ["空色軌跡", "甲团"], "near": ["空色軌跡"]}, src("团体", 60))
        e.store.upsert({**BLANK, "title": "某某派对", "date": d, "base": 1, "plan": ["夏至"]}, src("主催", 61, "夏至Official"))
        with tempfile.TemporaryDirectory() as t:
            cloud.publish(e, Path(t) / "home", "", [], mock.Mock(dir=Path(t), dress=lambda *_: {}, face=lambda _: Path(t) / "x"))
            x, y = (next(x for x in json.loads((Path(t) / "home/state.json").read_text("utf-8"))["events"] if x["title"] == n) for n in ("戊团 小红生日SP", "某某派对"))
        self.assertEqual((x["near"], x["near"][0] in x["lineup"], "near" in y, "base" in y, y["city"], y["home"]), (["空色轨迹"], True, False, False, None, GZ))

    def test_a_schedule_that_does_not_say_where(self):
        """主催的日程没写城市：先按常驻的归类，网页上空着；正式公告说在别处，照样换掉占位，不留两条。写明了城市的，别处的不是它。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        def left(*posts, at=""):
            e = eng(); e.ingest_post(post(text=f"主催日程预告:\n{l(5)} {at}黑塔生诞祭\n{l(6)} {at}???\n{l(9)} {at}过小年包饺子(马年封箱)\n……\n旗下团体:\n@永昼Eternal", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A", mentions=["永昼Eternal"]), "主催"); e.prune()
            self.assertEqual([e.wants(x)[0] for x in e.store.events()], [True] * 3)
            for i, (who, kind, title, n, city) in enumerate(posts):
                e.ingest_post(post(text=show(title, D(n), city=city), author=who, id=f"wb:{i + 5}:0", url=f"https://weibo.com/8/F{i}"), kind); e.prune()
            return [(x["title"], x["city"]) for x in self.settled(e) if x["date"] < D(9).isoformat()]
        self.assertEqual(left(), [("黑塔生诞祭", None), ("夏至 主催演出（名字待公布）", None)])
        self.assertEqual(left(at="广州 "), [("黑塔生诞祭", GZ), ("夏至 主催演出（名字待公布）", GZ)])
        away = ("夏至Official", "主催", "新春大作战 Vol.81 ~黑塔Rita生诞祭~", 5, "长沙市某某LIVE"), ("夏至Official", "主催", "冬日公演", 6, "长沙市某某LIVE")
        self.assertEqual(left(*away), [("新春大作战 Vol.81 ~黑塔Rita生诞祭~", "长沙"), ("冬日公演", "长沙")])
        self.assertEqual(left(("别家", "主催", "别家的公演", 6, "长沙市某某LIVE")), [("黑塔生诞祭", None), ("夏至 主催演出（名字待公布）", None), ("别家的公演", "长沙")])
        self.assertEqual(sorted(left(away[1], at="广州 ")), [("冬日公演", "长沙"), ("夏至 主催演出（名字待公布）", GZ), ("黑塔生诞祭", GZ)])

    def test_an_old_name_is_replaced_on_the_next_read(self):
        """起名的办法改了：早先占的位，重读那条日程就换成新名字，还是原来那一条，不推送。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        e = eng(); sheet = post(text=f"近期活动预告🎫\n{l(2)} 成都·?🎂\n{l(5)} 广州·喜邻里\n{l(9)} 广州·唐人馆", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A")
        e.ingest_post(sheet, "主催"); e.prune(); e.flush(); e.out.clear(); ids = [x["id"] for x in e.store.events()]
        for i in ids:
            e.store.patch(i, title="夏至 主催演出（名字待公布）", pv=0, met=["永昼Eternal"])
        e.ingest_post(sheet, "主催"); e.prune(); e.flush()
        self.assertEqual([(x["id"], x["title"]) for x in e.store.events()], list(zip(ids, ("成都 生诞演出（名字待公布）", "喜邻里 演出（名字待公布）", "唐人馆 演出（名字待公布）"))))
        self.assertEqual(e.out, [])

    def test_the_name_from_the_lines_of_the_groups(self):
        """占位的几个团里，有团在行程那行写了活动名的，就用那个名字；一个团自己写全了日子、场馆、活动名的也占一条。"""
        def told(rows, had=()):
            e = eng()
            for i, x in enumerate(had):
                e.store.upsert({**BLANK, "date": D(9).isoformat(), "city": "福州", **x}, src("主催", 70 + i))
            self.going(e, rows)
            return [(x["title"], x["venue"], len(x["lineup"]), x.get("near")) for x in self.settled(e)]
        self.assertEqual(told({"甲团": "福州音企only", "乙团": "福州音企o"}), [("福州音企only", None, 2, None)])
        self.assertEqual(told({"甲团": "台州怪奇大作战", "乙团": "台州 怪奇大作战"})[0][0][-5:], "怪奇大作战")  # 两个团写得一样
        self.assertEqual(told({"甲团": "福州 怪奇大作战", "乙团": "福州"})[0][0], "福州 拼盘演出（名字待公布）")  # 只有一个团写、又看不出是活动名
        self.assertEqual(told({"甲团": "天津 星映津湾 Vol.02 梦歌音乐现场"}), [("星映津湾 Vol.02", "梦歌音乐现场", 1, None)])
        self.assertEqual(told({"甲团": "天津 梦歌音乐现场"}), [("梦歌音乐现场 拼盘演出（名字待公布）", "梦歌音乐现场", 1, None)])
        self.assertEqual(told({"甲团": "天津 星映津湾 Vol.02"}), [])  # 没写在哪个场馆
        self.assertEqual(told({"甲团": "福州 甲团专场", "乙团": "福州"})[0][0], "福州 拼盘演出（名字待公布）")  # 一家自己的专场，不拿来叫几家一起的
        full = {"title": "星映津湾 Vol.02", "city": "天津", "venue": "梦歌音乐现场", "lineup": ["戊团", "己团", "庚团"], "start": "14:00"}
        self.assertEqual([x[0] for x in told({"甲团": "天津 星映津湾 Vol.02 梦歌音乐现场"}, [full])], ["星映津湾 Vol.02"])

    def test_a_slot_takes_the_name_another_group_wrote(self):
        """一个团只写了自己几点在哪上台，另一个团写了那天那里是哪一场：是同一场，用那个名字；只写了时间地点的那个团是推断的。"""
        def told(line):
            e, d = eng(), D(9); e.homes.known |= {"duststar": "900000001", "心電signal": "900000002"}
            for i, (who, text) in enumerate((("心電SiGNAL_Official", f"剩余演出场次为:\n{d.year}年{d.month}月{d.day}日 {line}\n{D(11).month}月{D(11).day}日 毕业限定OFF会"),
                                             ("DustStar_Official", f"本周活动\n\n📅日程:{d:%Y.%m.%d}(周日)\n📍 地点:天津梦歌现场(河东区津塘路154号金地广场3层339)\n🕐演出时间:15:50-16:15\n👗特典时间:17:40-19:40\n💃演出成员:🩵🤍💜🩷"))):
                p = post(text=text, author=who, uid=f"90000000{2 - i}", id=f"wb:{i + 1}:0", url=f"https://weibo.com/90000000{2 - i}/A{i}"); e.ingest_post(p, "团体"); e.cast.route(p)
            e.flush(); e.out.clear(); rows = [(x["title"], x["start"], x["lineup"], x.get("near") or []) for x in self.settled(e) if x["date"] == d.isoformat()]
            e.flush(); self.assertEqual(e.out, [])
            return rows
        self.assertEqual(told("星映津湾 Vol.02 梦歌音乐现场"), [("星映津湾 Vol.02", "15:50", ["DustStar", "心電SiGNAL"], ["DustStar"])])
        e, d = eng(), D(9)  # 场馆名册里没有的地方，另一家写短了：「福州 某龙中庭」
        p = post(text=f"本周演出预告\n\n{d.month}.{d.day}.(周天)\n出席成员:小甲、小乙\n演出地点:福州 某龙广场1层中庭舞台\n演出时间:15:00开始\n特典时间:待定", author="甲甲团Official", uid="900000077", id="wb:1:0", url="https://weibo.com/900000077/A"); e.ingest_post(p, "团体"); e.cast.route(p)
        self.going(e, {"乙乙团": "福州 某龙中庭", "丙丙团": "福州 万某中庭"})
        self.assertEqual([(x["venue"], sorted(x["lineup"])) for x in self.settled(e) if x["date"] == d.isoformat()], [("某龙广场1层中庭舞台", ["乙乙团", "甲甲团"])])
        self.assertEqual(told("梦歌音乐现场")[0][0], "DustStar 梦歌现场演出")

    def test_a_group_names_the_host(self):
        """「12.31 夏至×宫灯百合联合主办🌿出道场」没写城市：那天夏至正好排着一场，就是它；排着两场的说不准，别家的不动。"""
        def told(line, sheet="{d} 广州·喜邻里"):
            e, d = eng(), f"{D(9).month}.{D(9).day}"
            e.ingest_post(post(text=f"近期活动预告🎫\n{sheet.format(d=d)}\n{D(12).month}.{D(12).day} 广州·唐人馆\n{D(13).month}.{D(13).day} 广州·唐人馆", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A"), "主催"); self.going(e, {"甲团": line})
            return [(x["title"], x["lineup"], x.get("near") or []) for x in self.settled(e) if x["date"] == D(9).isoformat()]
        self.assertEqual(told("夏至×宫灯百合联合主办🌿出道场"), [("夏至×宫灯百合 联合主办（名字待公布）", ["甲团"], [])])
        self.assertEqual(told("夏至主办🌿出道场"), [("喜邻里 演出（名字待公布）", ["甲团"], [])])
        self.assertEqual(told("别家×宫灯百合联合主办"), [("喜邻里 演出（名字待公布）", [], [])])
        self.assertEqual({x[0] for x in told("夏至×宫灯百合联合主办", "{d} 广州·喜邻里\n{d} 广州·唐人馆")}, {"喜邻里 演出（名字待公布）", "唐人馆 演出（名字待公布）"})

    def test_one_group_and_a_hall(self):
        """「2027.1.22上海 新世界树」：只有一个团写着，日子和场馆都写明了，先占一条。推断出来的场地、很久没更新的行程、同城还有一场没说在哪的，都不占；公布了就换成正式的。"""
        day = D(9)
        def told(line, had=(), ago=2, later=None):
            e = eng(); e.homes.known["甲团"] = "900000001"
            for i, x in enumerate(had):
                e.store.upsert({**BLANK, "date": day.isoformat(), "city": "上海", **x}, src("主催", 70 + i))
            e.cast.route(post(text=f"近期活动行程:\n{day.year}.{day.month}.{day.day}{line}\n{D(12).year}.{D(12).month}.{D(12).day} 上海", author="甲团", uid="900000001", id="wb:91:0", url="https://weibo.com/900000001/P1", secs=ago * 3600))
            out = self.settled(e)
            if later:
                e.store.upsert({**BLANK, "date": day.isoformat(), "city": "上海", **later}, src("主催", 80)); out = self.settled(e)
            return [(x["title"], x["venue"], x["lineup"]) for x in out]
        e = eng()
        for i, at in enumerate(("广州 粤发live", "广州", "广州", "广州")):  # 三个团只写了广州，一个写了场馆：多半是同一场，合成一条
            e.homes.known["甲乙丙丁"[i] + "团"] = f"90000000{i}"
            e.cast.route(post(text=f"近期活动行程:\n{day.month}.{day.day} {at}\n{D(12).month}.{D(12).day} 上海", author="甲乙丙丁"[i] + "团", uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
        self.assertEqual(len([x for x in self.settled(e) if x["city"] == GZ]), 1)
        want = ("新世界树剧场 拼盘演出（名字待公布）", "新世界树剧场", ["甲团"])
        self.assertEqual(told("上海 新世界树"), [want])
        self.assertEqual(told("上海 新世界"), [])  # 「新世界」是哪一处，靠惯例猜的
        self.assertEqual(told("上海 新世界树", ago=24 * 40), [])
        there = {"title": "某某 Fes", "venue": "聚一场8号馆", "lineup": ["乙团", "丙团"], "start": "13:00"}
        self.assertEqual([x[0] for x in told("上海 新世界树", [there])], ["某某 Fes", want[0]])
        self.assertEqual([x[0] for x in told("上海 新世界树", [{"title": "某某 Fes", "venue": None}])], ["某某 Fes"])
        e = eng(); e.homes.known["甲团"] = "900000001"; e.store.upsert({**BLANK, "date": day.isoformat(), "city": "上海", "title": "多莉生诞祭", "lineup": ["戊团"]}, src("团体", 70))  # 别的团自己发的生诞，场地还没说：不是同一场
        e.cast.route(post(text=f"近期活动行程:\n{day.month}.{day.day} 上海 新世界树\n{D(12).month}.{D(12).day} 上海", author="甲团", uid="900000001", id="wb:91:0", url="https://weibo.com/900000001/P1"))
        self.assertEqual([x["title"] for x in self.settled(e)], ["多莉生诞祭", want[0]])
        fair, club = ({"city": "武汉", "title": t, "venue": v, "lineup": ["乙团", "丙团"], "start": "13:00"} for t, v in (("某某动漫游戏嘉年华 地下偶像", "国际博览中心"), ("某某 Fes", "ThreeLive")))
        ours = {"city": "武汉", "title": "乙团 二周年ONEMAN", "venue": "ThreeLive", "lineup": ["乙团"], "start": "13:00"}
        self.assertEqual([len(told("武汉 MAO Livehouse", x)) for x in ([], [fair], [club], [ours], [{**ours, "venue": "MAO Livehouse"}])], [1, 2, 1, 2, 1])  # 外地同一天只有漫展、只有别家专场的，场馆写得明明白白的还是另一场
        for at, n in (("琶洲保利世贸博览馆", 2), (None, 1)):  # 三个团只写了广州，那天广州有漫展：场馆写明了的是另一处
            e = eng(); e.store.upsert({**BLANK, "date": day.isoformat(), "city": GZ, "title": "某某动漫游戏嘉年华 地下偶像", "venue": at, "lineup": ["戊团"]}, src("主催", 71))
            for i, t in enumerate("甲乙丙"):
                e.homes.known[t + "团"] = f"90000000{i}"
                e.cast.route(post(text=f"近期活动行程:\n{day.month}.{day.day} 广州\n{D(12).month}.{D(12).day} 上海", author=t + "团", uid=f"90000000{i}", id=f"wb:9{i}:0", url=f"https://weibo.com/90000000{i}/P{i}"))
            self.assertEqual(len([x for x in self.settled(e) if x["city"] == GZ]), n, at)
        self.assertEqual([x[0] for x in told("上海 新世界树", later={"title": "某某 Fes", "venue": "新世界树剧场", "lineup": ["甲团", "乙团"], "start": "13:00"})], ["某某 Fes"])

    def test_her_own_schedule_says_the_city(self):
        """团体自己的预告没写城市，先照常驻的算；她们的行程里那天写了在哪座城市，就是那里。"""
        def told(*lines):
            e = eng(); e.homes.known["永昼eternal"] = "8"
            say = lambda n, text: post(text=text, author="永昼Eternal", id=f"wb:{n}:0", url=f"https://weibo.com/8/T{n}", uid="8")
            e.ingest_post(say(1, f"行程预告:\n{D(3).month}.{D(3).day} 南京\n{D(6).month}.{D(6).day} (多莉生日sp)"), "团体")
            for i, line in enumerate(lines):
                e.cast.route(say(i + 2, f"近期行程\n{D(6).month}.{D(6).day} {line}\n{D(8).month}.{D(8).day} 南京"))
            return [(x["title"], x["city"]) for x in self.settled(e)]
        self.assertEqual(told(), [("永昼Eternal 多莉生日SP", None)])
        self.assertEqual(told("武汉"), [("永昼Eternal 多莉生日SP", "武汉")])

    def test_one_group_holding_a_place_gives_way(self):
        """只有一个团写着、先占了位的那一场，正式公布了就换成正式的，不留两条。"""
        e = eng(); self.going(e, {"甲团": "天津 星映津湾 Vol.02 梦歌音乐现场"}); [x] = self.settled(e)
        e.ingest_post(post(text=show("星映津湾Special Vol.02", D(9), "参演:甲团/乙团/丙团", "天津市河东区梦歌音乐现场"), author="没听过的主催", id="wb:2:0", url="https://weibo.com/7/B"), "主催"); [y] = self.settled(e)
        self.assertEqual((x["title"], y["title"], y.get("plan"), f"{x['id']}|{x['first_seen']}" in y["was"]), ("星映津湾 Vol.02", "星映津湾Special Vol.02", None, True))

    def test_the_archive_uses_the_common_spelling(self):
        """行程补进来的团，存档里就用大家通用的写法；早先存着的写法不反复改。"""
        e = eng()
        for i in range(3):
            e.store.upsert({**BLANK, "title": f"别场{i}", "date": D(20 + i).isoformat(), "lineup": ["空色轨迹", "戊团"]}, src("主催", 50 + i)); e.store.learn_groups(["空色轨迹"])
        e.homes.known["空色軌跡"] = "900000009"
        e.cast.route(post(text=f"近期行程\n{D(9).month}.{D(9).day} 上海 新世界树", author="空色軌跡", uid="900000009", id="wb:59:0", url="https://weibo.com/900000009/V9")); self.going(e, {"甲团": "上海 新世界树"})
        self.assertEqual(sorted(self.settled(e)[0]["lineup"]), ["甲团", "空色轨迹"])

    def fix(self, e, *lines):
        """更正.txt 里写着这几行。"""
        self.addCleanup(hand.load)
        hand.load("\n".join(lines).encode())
        e.store.by_hand()

    def test_the_old_day_of_a_show_moved_by_hand(self):
        """更正.txt 里改了日期，几个团的行程里还写着原来那天：去的就是这一场，原来那天不用占位。"""
        e, day = eng(), D(9)
        e.store.upsert({**BLANK, "title": "某某祭", "date": day.isoformat(), "city": "昆明", "venue": "某某剧场", "start": "14:00", "lineup": ["甲团", "乙团", "丙团", "丁团"]}, src("主催"))
        for i, n in enumerate(("甲团", "乙团", "丙团")):
            e.homes.known[n] = f"90000000{i}"
            e.cast.route(post(text=f"近期行程\n{day.month}.{day.day} 昆明\n{D(12).month}.{D(12).day} 南京", author=n, uid=f"90000000{i}", id=f"wb:6{i}:0", url=f"https://weibo.com/90000000{i}/Y{i}"))
        want = lambda: [(x["title"], x["date"]) for x in e.store.events() if x["city"] == "昆明"]
        for lines, at in (([f"改 {day.isoformat()} 某某祭 日期={D(11).isoformat()}"], D(11)), ([], day)):
            self.fix(e, *lines)
            e.settle_plans(); e.converge()
            self.assertEqual(want(), [("某某祭", at.isoformat())])

    def test_a_double_deleted_by_hand(self):
        """同一场有两条，在更正.txt 里删掉了重复的那条：留着的照样补阵容、照样借行程里写的场地。"""
        for at, lineup, key, want in (("广州·音乐唐人馆", [], "lineup", ["丁团Delta"]), (None, ["丁团Delta", "戊团"], "lent", "音乐唐人馆")):
            for double in (False, True):
                e = eng(); e.homes.known["丁团delta"] = "900000003"
                row = {**BLANK, "date": D(6).isoformat(), "venue": at, "lineup": lineup}
                e.store.upsert({**row, "title": "某某冬日祭"}, src("主催"))
                if double:
                    e.store.upsert({**row, "title": "跨年夜", "start": "19:00"}, src("主催", 2))
                    self.fix(e, f"删 {row['date']} 跨年夜")
                e.cast.route(post(text=f"NEXT:\n{D(6).month}.{D(6).day}🏷唐人馆", author="丁团Delta", uid="900000003", id="wb:77:0", url="https://weibo.com/900000003/P77"))
                e.converge()
                self.assertEqual([(x["title"], x.get(key)) for x in e.store.events()], [("某某冬日祭", want)], double)

    def test_a_groups_own_big_nights_hold_a_place(self):
        """团体行程里写着「(多莉生日sp)」「最终场」的那几行先占位；正式公告出来换成正式的，改了行程跟着改。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        trip = lambda n, *rows: post(text="行程预告:\n" + "\n".join(rows), author="永昼Eternal", id=f"wb:{n}:0", url=f"https://weibo.com/8/T{n}", uid="8")
        have = lambda e: [(x["date"], x["title"], x["city"], bool(x.get("plan"))) for x in e.store.events()]
        d = lambda n: D(n).isoformat()
        e = eng(); one = trip(1, f"{l(3)} 广州", f"{l(4)} 武汉 (昼生日sp)", f"{l(6)} 武汉 (多莉生日sp)", f"{l(8)} 最终场🔚")
        e.ingest_post(one, "团体"); e.prune()
        self.assertEqual(have(e), [(d(4), "永昼Eternal 昼生日SP", "武汉", True), (d(6), "永昼Eternal 多莉生日SP", "武汉", True), (d(8), "永昼Eternal 最终场", GZ, True)])  # 没写城市的，按她们常驻的算
        e.ingest_post(one, "团体"); e.prune(); self.assertEqual(len(have(e)), 3)
        e.ingest_post(post(text=show("检查点 vol.20", D(4), "阵容:\n@永昼Eternal\n@KiraNeko", city="武汉市某某LIVE"), author="检查点", id="wb:2:0", url="https://weibo.com/7/B", uid="7"), "主催"); e.prune()
        self.assertEqual(have(e)[0], (d(4), "检查点 vol.20", "武汉", False)); self.assertEqual(len(have(e)), 3)
        e.ingest_post(post(text=show("别家 LIVE", D(6), "阵容:\n@永昼Eternal\n@KiraNeko", city="上海市某某LIVE"), author="别家", id="wb:3:0", url="https://weibo.com/6/B", uid="6"), "主催"); e.prune()
        self.assertEqual(sorted(x[1] for x in have(e) if x[0] == d(6)), ["别家 LIVE", "永昼Eternal 多莉生日SP"])  # 不是一座城市
        e.ingest_post(trip(1, f"{l(3)} 广州", f"{l(4)} 武汉 (昼生日sp)", f"{l(7)} 武汉 (多莉生日sp)"), "团体"); e.prune()
        self.assertEqual([x[:2] for x in have(e) if x[3]], [(d(7), "永昼Eternal 多莉生日SP")])

    def test_the_same_trip_found_by_searching(self):
        """名单外的团在主页上写了几点在哪演、已经占了位；搜索又搜到同一条，那一场要留着。"""
        text = f"演出信息\n【{D(4).month}月{D(4).day}日】\n📍宁波\n参演成员|🤍💜\n演出时间|13:30-13:50\n演出地点|某某会客厅"
        p = post(text=text, author="永昼Eternal", id="wb:1:0", url="https://weibo.com/8/A", uid="8")
        e = eng(); e.homes.known["永昼eternal"] = "8"; have = lambda: [(x["title"], x["city"], x["start"]) for x in e.store.events()]
        e.ingest_post(p, "微博"); self.assertEqual(have(), [])
        e.ingest_post(p, "团体"); first = have(); self.assertEqual(first, [("永昼Eternal 某某会客厅演出", "宁波", "13:30")])
        for kind in ("微博", "微博", "团体", "微博"):
            e.ingest_post(p, kind); self.assertEqual(have(), first)
        e.ingest_post({**p, "id": "wb:1:1", "text": "演出信息\n敬请期待"}, "微博"); self.assertEqual(have(), [])  # 真从行程里拿掉了的，照旧撤下

    def test_the_last_one_before_new_year(self):
        """先说了那天是最终场、谁的生日，行程里又写「1.17杭州(封箱)」：名字留着说得具体的。一月的旧帖到年底才看到，不占明年的位。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        trip = lambda n, ago, *rows: post(text="行程预告:\n" + "\n".join(rows), author="永昼Eternal", id=f"wb:{n}:0", url=f"https://weibo.com/8/T{n}", uid="8", secs=ago * 86400)
        have = lambda e: [x["title"] for x in e.store.events()]
        for rows, want in ((("最终场", "(封箱)"), "永昼Eternal 最终场"), (("多莉生日sp", "(封箱)"), "永昼Eternal 多莉生日SP"), (("(封箱)", "多莉生日sp"), "永昼Eternal 多莉生日SP"), (("(封箱)", "(封箱)"), "永昼Eternal 封箱"), (("(永昼年前封箱场)", "岁末封箱公演"), "永昼Eternal 封箱")):
            e = eng()
            for n, row in enumerate(rows):
                e.ingest_post(trip(n, 3 - n, f"{l(19)} 杭州 {row}"), "团体")
            self.assertEqual(have(e), [want], rows)
            e.ingest_post(trip(1, 2, f"{l(19)} 杭州 {rows[1]}"), "团体"); self.assertEqual(have(e), [want], rows)
        e = eng(); e.ingest_post(trip(5, 340, f"{l(19)} 杭州【封箱】", f"{l(20)} 上海 多莉生诞祭"), "团体"); self.assertEqual(have(e), [])

    def test_guests_who_name_someone_elses_birthday(self):
        """寿星自己的团、「参演甲团小蓝生诞祭」「@小蓝_甲团 生诞祭」的团各写一条：是一场，谁先谁后结果一样；几条再读一遍，存档零改动、不多推。"""
        day = f"{D(9).month}.{D(9).day} 上海 "
        rows = [post(text=f"行程\n{day}{t}", author=who, uid=u, id=f"wb:{u}:0", url=f"https://weibo.com/{u}/T", secs=3600 * int(u)) for u, who, t in (("1", "甲团Alpha", "小蓝生诞祭"), ("2", "乙团Beta", "参演甲团Alpha小蓝生诞祭"), ("3", "丙团Gamma", "@小蓝_甲团Alpha 生诞祭"))]
        for order in ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)):
            e = eng(); e.cast.stranger = lambda who, u: u != "1" and "小蓝" in who
            whole = lambda: [{k: v for k, v in x.items() if k != "updated"} for x in e.store.events()]
            for i in order: e.ingest_post(rows[i], "团体")
            e.flush(); had, n = whole(), len(e.out)
            self.assertEqual([(x["title"], sorted(x["lineup"]), x["plan"], x["act"]) for x in had], [("甲团Alpha 小蓝生诞祭", ["丙团Gamma", "乙团Beta", "甲团Alpha"], ["甲团Alpha"], "1")], order)
            for i in order: e.ingest_post(rows[i], "团体"); self.assertEqual(whole(), had, order)
            e.flush(); self.assertEqual(len(e.out), n)

    def test_a_small_show_only_the_groups_speak_of(self):
        """小地方的场，主办没有公告：团体写了几点在哪上台，就收成一场；几个团写了同一处的是一场，主办后来公布了换成主办的。"""
        l = lambda n: f"{D(n).month}月{D(n).day}日"
        say = lambda who, n, at, hall="某某酒吧", city="石家庄": post(text=f"本周行程\n【{l(n)}】\n📍{city}\n参演成员|🤍💜\n演出时间|{at}\n演出地点|{hall}", author=who, id=f"wb:{who}{n}:0", url=f"https://weibo.com/{len(who)}/{who}{n}", uid=str(len(who)))
        have = lambda e: [(x["title"], x["city"], x["venue"], x["start"], x["lineup"]) for x in e.store.events()]
        e = eng()
        with mock.patch.object(e, "push", return_value=[]):
            e.ingest_post(post(text=f"别团 小夜生日SP\n{D(4).year}.{D(4).month}.{D(4).day}\n敬请期待", author="别团", id="wb:9:0", url="https://weibo.com/9/A", uid="9"), "团体")
            [x] = e.store.events(); self.assertIsNone(x["city"])  # 不知道在哪座城市的别家场次，不挡着
            e.ingest_post(say("永昼Eternal", 4, "15:15-15:35"), "团体"); e.store.delete(x["id"]); e.ingest_post(say("永昼Eternal", 4, "15:15-15:35"), "团体"); e.prune()
            self.assertEqual(have(e), [("永昼Eternal 某某酒吧演出", "石家庄", "某某酒吧", "15:15", ["永昼Eternal"])])
            e.ingest_post(say("KiraNeko", 4, "14:30-14:50"), "团体"); e.prune()
            self.assertEqual(have(e), [("石家庄 某某酒吧 拼盘演出", "石家庄", "某某酒吧", "14:30", ["永昼Eternal", "KiraNeko"])])
            e.ingest_post(post(text=show("某某拼盘 vol.3", D(4), "阵容:\n待公布", city="石家庄市某某酒吧"), author="某主办", id="wb:2:0", url="https://weibo.com/7/B", uid="7"), "主催"); e.prune()
            self.assertEqual([x[:2] for x in have(e)], [("某某拼盘 vol.3", "石家庄")])
            e.ingest_post(say("永昼Eternal", 4, "15:15-15:35", "另一处剧场"), "团体"); e.prune()
            self.assertEqual(len(have(e)), 1)  # 那天当地已经有场次：多半就是那一场，不另起一条

    def test_a_show_written_only_on_the_picture(self):
        """日子只写在图上的：更正表里写着整场的，读到那条帖子就建出来；重读不会多一场。"""
        book = {"A": {D(5).isoformat(): {"add": {"title": "三周年公演", "city": "成都", "lineup": ["永昼Eternal"]}}, D(-5).isoformat(): {"add": {"title": "演过的", "city": "成都"}}}}
        with mock.patch("radar.engine.MEND", book), mock.patch("radar.store.MEND", book):
            e = eng(); p = post(text="敬请期待", author="永昼Eternal", id="wb:1:0", url="https://weibo.com/8/A", uid="8")
            e.ingest_post(p, "团体"); e.ingest_post(p, "团体"); e.prune()
            self.assertEqual([(x["title"], x["city"], x["lineup"]) for x in e.store.events()], [("三周年公演", "成都", ["永昼Eternal"])])
            [x] = e.store.events(); e.store.patch(x["id"], pv=0)
            self.assertEqual(e.to_reread(), [])  # 解析规则升级了，也不拿正文去重读
            with mock.patch("radar.engine.LEADS", [["https://weibo.com/8/A", "团体"]]):
                e.to_visit()  # 新加的线索先认下
                e.store.meta("visit:A", (now() - dt.timedelta(hours=2)).isoformat()); self.assertEqual([u for x, u, _ in e.to_visit() if x[1] == -1e9], [])
                e.store.delete(x["id"]); self.assertEqual([u for _, u, _ in e.to_visit()], ["https://weibo.com/8/A"])  # 库里没了，再看一遍

    def test_whole_shows_in_the_book_are_visited(self):
        """整场写在更正表里的，原帖要在线索里，不然没有哪一轮会去读它。"""
        from radar.engine import LEADS, MEND
        self.assertLessEqual({b for b, v in MEND.items() if b != "groups" and any("add" in x for x in v.values())}, {u.rpartition("/")[2] for u, *_ in LEADS})

    def test_a_show_known_from_several_groups(self):
        """几个团的行程拼出来的一场先占位；主办发了，名字一样或者有两家在，就换成正式的。"""
        book = {"A": {D(5).isoformat(): {"add": {"title": "星映津湾 Vol.02", "city": GZ, "lineup": ["永昼Eternal", "甲团Alpha", "乙团Beta"], "act": 1}}}}
        for title, names, left in (("星映津湾Vol.02", ["丙团", "丁团"], 1), ("新年特别公演", ["乙团Beta", "甲团Alpha", "丙团"], 1), ("新年特别公演", ["甲团Alpha", "丙团"], 2)):
            with mock.patch("radar.engine.MEND", book), mock.patch("radar.store.MEND", book):
                e = eng(); e.ingest_post(post(text="敬请期待", author="永昼Eternal", id="wb:1:0", url="https://weibo.com/8/A", uid="8"), "团体")
                e.ingest_post(post(text=show(title, D(5)) + "\n参演:" + "/".join(names), author="夏至Official", id="wb:2:0", url="https://weibo.com/9/B"), "主催"); e.prune()
                self.assertEqual((len(e.store.events()), [x["title"] for x in e.store.events() if not x.get("plan")]), (left, [title]), names)

    def test_named_schedule_of_an_organizer(self):
        """「主催日程预告」只有日子和名字：城市按主催常驻的算，先占位；正式公布了换成正式的。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"; rows = {3: "黑塔生诞祭", 5: "四一生诞祭", 9: "过小年包饺子(马年封箱)"}
        sheet = lambda rows, who="夏至Official", n=1: post(text="资讯合集:\n主催日程预告:\n" + "\n".join(f"{l(k)} {v}" for k, v in rows.items()) + "\n……\n旗下团体:\n@永昼Eternal", author=who, id=f"wb:{n}:0", url=f"https://weibo.com/9/A{n}", mentions=["永昼Eternal"])
        e = eng(); e.ingest_post(sheet(rows, "没听过的主催"), "主催"); e.ingest_post(sheet({3: "黑塔生诞祭", 5: "四一生诞祭"}, n=2), "主催"); self.assertEqual(e.store.events(), [])
        e.ingest_post(sheet(rows, n=3), "主催"); e.prune()
        self.assertEqual([(x["date"], x["title"], x["city"]) for x in e.store.events()], [(D(k).isoformat(), v, GZ) for k, v in rows.items()])
        e.ingest_post(post(text=show("新春大作战 Vol.81 ~黑塔Rita生诞祭~", D(3)), author="夏至Official", id="wb:4:0", url="https://weibo.com/9/B"), "主催"); e.ingest_post(sheet(rows, n=3), "主催"); e.prune()
        self.assertEqual([x["title"] for x in e.store.events()], ["新春大作战 Vol.81 ~黑塔Rita生诞祭~", *list(rows.values())[1:]])

    def test_the_last_show_of_the_year_is_one_show(self):
        """主办日程写「过小年包饺子(某某马年封箱)」，团自己写「某日 马年封箱」：同一天、同一座城市、名单里有她们，就是同一场。"""
        d = D(9).isoformat(); e = eng(); e.homes.known["戊团"] = "900000005"
        host = {**BLANK, "id": 1, "title": "过小年包饺子(某某马年封箱)", "date": d, "plan": ["夏至", "戊团"], "lineup": ["戊团"], "sources": []}
        held = {**BLANK, "id": 2, "title": "戊团 封箱", "date": d, "plan": ["戊团"], "act": "900000005", "lineup": ["戊团"], "sources": []}
        self.assertEqual(e.hers([host, held], held), host)
        for other in ({"title": "某某派对"}, {"lineup": ["己团"]}, {"city": "上海"}):
            self.assertIsNone(e.hers([{**host, **other}, held], held), other)

    def test_a_video_still_counts_after_a_short_read(self):
        """看主页只拿到前半截正文的，视频封面照读过全文的算；换成海报了就不再是视频。"""
        text = f"新年第一场专场情报公开！大家久等了，这一次准备了很多全新的内容。\n【冬日公演】\n时间:{D(9):%Y年%m月%d日}\n地点:广州市天河区MAO\n预售票:58元\nOPEN 12:30 START 13:00\n"
        film = lambda t, n=0, **k: {**post(text=t, author="甲团Alpha", id=f"wb:5:{n}", url="https://weibo.com/8/F1"), "pics": ["006abc"], "still": True, **k}
        e = eng(); e.cfg["weibo"]["accounts"].append({"name": "甲团Alpha", "role": "团体"}); e.ingest_post(film(text), "团体")
        was = lambda: [(s.get("still"), s["pics"]) for s in e.store.events()[0]["sources"]]
        self.assertEqual(was(), [(1, ["006abc"])])
        e.keep_pics([film(text[:40] + "...全文")]); self.assertEqual(was(), [(1, ["006abc"])])
        e.keep_pics([{k: v for k, v in film(text, pics=["006poster"]).items() if k != "still"}]); self.assertEqual(was(), [(None, ["006poster"])])
        e.ingest_post(film(text, 1), "团体"); self.assertEqual(was(), [(1, ["006abc"])])

    def test_a_placeholder_gives_way_to_its_own_post(self):
        """合并预告里先占位的，等到自己的帖子就换成那一场：谁的生诞、哪个团的周年对得上就行，不多出一条。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        sheet = post(text=f"资讯合集:\n主催日程预告:\n{l(3)} 黑塔生诞祭\n{l(5)} 四一Kokona生诞祭\n{l(5)} 鱼鱼生诞祭\n{l(9)} 过小年包饺子(马年封箱)\n……\n旗下团体:\n@永昼Eternal", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A")
        e = eng(); e.ingest_post(sheet, "主催"); e.prune()
        for i, (title, n) in enumerate((("黑塔 Birthday Live 2027", 3), ("鱼鱼Yuyu生诞祭「海底派对」", 5))):
            e.ingest_post(post(text=show(title, D(n)), author="没听过的团", id=f"wb:{i + 5}:0", url=f"https://weibo.com/8/F{i}"), "团体"); e.prune()
        e.ingest_post(sheet, "主催"); e.prune()
        self.assertEqual([(x["title"], bool(x.get("plan"))) for x in e.store.events()], [("黑塔 Birthday Live 2027", False), ("四一Kokona生诞祭", True), ("鱼鱼Yuyu生诞祭「海底派对」", False), ("过小年包饺子(马年封箱)", True)])

    def test_which_placeholder_a_post_stands_for(self):
        """主催自己发的换掉自己排的；同一天排了几场的认准是哪一场，别家名字相近的各算各的。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        def left(rows, *posts):
            e = eng(); e.ingest_post(post(text="资讯合集:\n主催日程预告:\n" + "\n".join(f"{l(n)} {t}" for n, t in [*rows, (20, "过小年包饺子(马年封箱)"), (21, "元宵大会")]) + "\n……\n旗下团体:\n@甲团Alpha", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A"), "主催"); e.prune()
            for i, (who, title, text) in enumerate(posts):
                e.ingest_post(post(text=text or show(title, D(3)), author=who, id=f"wb:{i + 5}:0", url=f"https://weibo.com/8/F{i}"), "主催" if who[0] in "夏乙" else "团体"); e.prune()
            return [(x["title"], bool(x.get("plan"))) for x in e.store.events() if x["date"] == D(3).isoformat()]
        for was, now_ in (("鱿鱼&蜗牛生诞祭", "蜗牛Wowo&鱿鱼 Birthday Live"), ("黑塔生诞祭", "Kuroto生诞祭2027"), ("鱼鱼生诞祭", "甲团 1st Anniversary Live")):
            self.assertEqual(left([(3, was)], ("夏至Official", now_, None)), [(now_, False)])
        self.assertEqual(sorted(left([(3, "新年特别公演")], ("乙社", "跨年特别公演", None))), [("新年特别公演", True), ("跨年特别公演", False)])
        self.assertEqual(sorted(left([(3, "鱼鱼生诞祭"), (3, "跨年大会")], ("夏至Official", "跨年大会豪华拼盘特别版", None))), [("跨年大会豪华拼盘特别版", False), ("鱼鱼生诞祭", True)])
        self.assertEqual(len(left([(3, "鱼鱼生诞祭"), (3, "跨年大会")], ("夏至Official", "新春大作战 Vol.3", None))), 3)

    def test_schedule_is_read_again_when_rules_improve(self):
        """规则改进后，日程帖没改过也重读一次：补上场地，不推送。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        p = post(text=f"主催日程预告:\n{l(3)} 黑塔生诞祭\n{l(5)} 四一生诞祭\n{l(9)} 过小年包饺子(梓驿马年封箱)", author="夏至Official", id="wb:3:0", url="https://weibo.com/9/A3", secs=9 * 86400)
        e = eng(); e.store.meta("seeded:a", "1"); wb = mock.Mock(); take = lambda: e._take_posts(wb, [p], "a", lambda p: "主催"); take()
        last = lambda: [(x["title"], x["venue"], x["pv"]) for x in e.store.events()][-1]
        for x in e.store.events(): e.store.patch(x["id"], venue=None, pv=1)
        take(); self.assertEqual(last(), ("过小年包饺子(梓驿马年封箱)", None, 1))
        e.store.meta("rules", "1"); e.prune(); e.out.clear()
        with e.store.db: e.store.db.execute("UPDATE seen SET at='2020-01-01T00:00:00'")
        take(); e.flush(); self.assertEqual((last(), e.out), (("过小年包饺子(梓驿马年封箱)", "梓驿", engine.PARSER), []))

    def _plan(self, lines, *then, n=1, team=("永昼Eternal", "Solstella_Official", "BoopyBite_", "-Purelee-")):
        """先有一份日程，再依次看到后面的帖子。返回 (推送, 每一天有哪些：(名字, 城市, 场地))。"""
        l = lambda k: f"{D(k).month}.{D(k).day}"
        sheet = lambda rows, n=1, edit=0, ago=30: post(text="近期活动预告🎫\n" + "\n".join(f"{l(k)} {w}" for k, w in rows) + "\n" + "\n".join("@" + x for x in team), author="夏至Official", id=f"wb:P{n}:{edit}", url=f"https://weibo.com/9/P{n}", secs=ago * 3600, mentions=list(team))
        e = eng(); e.ingest_post(sheet(lines), "主催"); e.prune(); e.flush(); e.out.clear()
        self.ids = {x["id"] for x in e.store.events()}
        for i, x in enumerate(then):
            text, who = (x, "夏至Official") if isinstance(x, str) else x if isinstance(x, tuple) else (None, None)
            e.ingest_post(sheet(x["rows"], x.get("n", 1), 1, 1) if text is None else post(text=text, author=who, id=f"wb:{i}:0", url=f"https://weibo.com/9/F{i}", secs=(9 - i) * 60), "主催"); e.prune(); e.flush()
        got = {}
        for x in e.store.events(): got.setdefault(next(k for k in range(60) if D(k).isoformat() == x["date"]), set()).add(("?" if x.get("plan") else x["title"], x["city"], x["venue"]))
        self.last = e.store.events()
        return [t.split("｜")[0] for t, *_ in e.out], got

    BASE = [(5, "广州·喜邻里"), (9, "广州·唐人馆🎂"), (9, "成都·?🎂"), (20, "广州·喜邻里")]

    def test_plan_gives_way_to_the_right_show(self):
        two, fa, mao = [(5, "广州·唐人馆"), (5, "广州·喜邻里"), (9, "广州·唐人馆")], "广州·粤发LIVE", "广州·MAO Livehouse"
        fes = show("Summer Fes. 冬", D(5), city=fa)
        self.assertEqual(self._plan(two, fes)[1][5], {("?", GZ, "唐人馆"), ("Summer Fes. 冬", GZ, fa)})  # 同一天两场，按场地认
        self.assertEqual(self._plan(two, fes, show("永昼 生诞祭", D(5), city="广州·音乐唐人馆")), (["主催已官宣"] * 2, {5: {("Summer Fes. 冬", GZ, fa), ("永昼 生诞祭", GZ, "广州·音乐唐人馆")}, 9: {("?", GZ, "唐人馆")}}))
        self.assertEqual(len(self._plan(two, show("甲", D(5), city=mao), show("永昼 生诞祭", D(5), city="广州·SD Livehouse"))[1][5]), 2)  # 两场都换了地方
        for who, d, city in (("流明LUMEN-official", 9, "成都·不歪艺术空间"), ("别家主催", 5, fa)):  # 别家的演出不顶替
            got = self._plan(self.BASE, (show("别家 FES", D(d), city=city, extra="阵容:甲团 / 乙团 / 丙团"), who))[1]
            self.assertEqual({x[0] for x in got[d] if x[1] == city[:2]}, {"?", "别家 FES"})
        for city in (fa, mao):  # 合办的先发，看旗下团体来了多少
            said, got = self._plan(self.BASE, (show("Shikisai & Summer Fes", D(5), city=city, extra="出演团体:Solstella / 永昼Eternal / Purelee / 青苔法则"), "Kaleido偶像事务所"))
            self.assertEqual((said, got[5]), (["新场次"], {("Shikisai & Summer Fes", GZ, city)}))
            self.assertTrue(any(int(w.split("|")[0]) in self.ids for x in self.last for w in x.get("was") or []))  # 收藏跟着过去
        bare = f"【Summer Fes. 冬】情报公开\n活动日期:{D(5).month}月{D(5).day}日\nOPEN 12:30 START 13:00\n预售票:58元"
        self.assertEqual(self._plan(self.BASE, bare)[1][5], {("Summer Fes. 冬", GZ, "喜邻里")})  # 没写城市

    def test_plan_gives_way_to_the_partner_s_post(self):
        """合办的另一家先发了公告：演出名里写着这一家，或者照行程那天要来的差不多全在里面，都是预告过的那一场。"""
        x = {"date": "2027-01-09", "city": "成都", "title": "勝联举盃,夏至入蜀", "venue": "某某艺术空间", "lineup": list("甲乙丙丁") + ["戊团Epsilon"], "sources": [{"kind": "主催", "author": "别家主催"}]}
        plan = {"date": "2027-01-09", "city": "成都", "title": "成都 生诞演出（名字待公布）", "venue": None, "lineup": [], "plan": ["夏至"], "sources": []}
        self.assertTrue(engine.covers(x, plan)); x["title"] = "元旦特别公演"; self.assertFalse(engine.covers(x, plan))
        six = [f"{c}团Alpha" for c in "甲乙丙丁戊己"]
        self.assertTrue(engine.covers({**x, "lineup": six + [f"{n}号团" for n in range(20)]}, {**plan, "lineup": six}))
        self.assertFalse(engine.covers({**x, "lineup": six[:4] + ["别的团"]}, {**plan, "lineup": six}))

    def test_plan_is_corrected(self):
        for n in (1, 2):  # 改了原帖，或者新发一份
            said, got = self._plan(self.BASE, {"n": n, "rows": [(6, "广州·喜邻里"), (9, "广州·唐人馆🎂"), (9, "成都·MAO🎂"), (20, "广州·喜邻里")]})
            self.assertEqual((said, sorted(got), ("?", "成都", "MAO") in got[9]), (["日期"], [6, 9, 20], True))
        self.assertEqual(sorted(self._plan(self.BASE, {"rows": [self.BASE[0], *self.BASE[2:]]})[1][9]), [("?", "成都", None)])  # 去掉一行
        self.assertEqual(self._plan(self.BASE, {"rows": self.BASE}), ([], {5: {("?", GZ, "喜邻里")}, 9: {("?", GZ, "唐人馆"), ("?", "成都", None)}, 20: {("?", GZ, "喜邻里")}}))

    def test_moved_to_another_day(self):
        d = lambda n: f"{D(n).month}月{D(n).day}日"
        fes, move = show("Summer Fes. 冬", D(20), city="广州·粤发LIVE"), f"延期公告\n原定于{d(20)}举办的「Summer Fes. 冬」因场地原因,现延期至{d(22)}举办。"
        want = {("Summer Fes. 冬", GZ, "广州·粤发LIVE")}
        full = f"因场地原因,「Summer Fes. 冬」由{d(20)}调整至{d(22)}\n" + show("Summer Fes. 冬", D(22), city="广州·粤发LIVE")
        for then in ([fes, move], [fes, full], [fes, "【延期通知】\n" + fes, show("Summer Fes. 冬", D(22), city="广州·粤发LIVE")]):
            said, got = self._plan(self.BASE, *then)
            self.assertEqual((said[0], said[-1], got.get(20), got[22]), ("主催已官宣", "日期", None, want))
        said, got = self._plan(self.BASE, move); self.assertEqual((said, got.get(20), got[22]), (["日期"], None, {("?", GZ, "喜邻里")}))
        said, got = self._plan(self.BASE, fes, (move, "别家主催")); self.assertEqual((got[20], 22 in got), (want, False))  # 别人转述的不算
        for t in ("开票时间由12月20日改为12月22日", "特典会原定1月3日改到1月4日", "演出推迟至19:10开始", "原定于12月26日举办的「甲」现决定延期举办"): self.assertEqual(moved_days(t, dt.date(2026, 12, 18)), [], t)

    def test_edited_post_wins(self):
        """主催改了原帖里的票价、阵容，页面跟着改。"""
        a = show("LUMEN FES", D(9), extra="出演阵容:甲团 / 乙团 / 丙团 / 丁团")
        for b, names, price in ((a.replace(" / 丁团", ""), 3, 58), (a.replace("58", "98"), 4, 98)):
            e = eng(); [e.ingest_post(post(text=t, author=HOST, id=f"wb:1:{i}", url="https://weibo.com/9/A", secs=600), "主催") for i, t in enumerate((a, b))]
            x, = e.store.events(); self.assertEqual((len(x["lineup"]), x["prices"][0]["price"]), (names, price))

    def test_timetable_of_another_show_that_day(self):
        """同一天先拼盘、后专场：拼盘的时间表不贴到专场上，早先贴错的摘下来。"""
        d = f"{D(1).month}.{D(1).day}"
        solo = f"†ReRa 1st Anniversary ONEMAN LIVE「幽婚」情报公开†\n📍上海·鼎植偶像公园\n⏰{d}\n喜堂已备,静候赴宴。"
        fes = f"ReRa Fes 9.0 一年の軌跡、ここから\nLive演出信息公布&Timetable更新\n⏰演出时间:\n{D(1):%Y.%m.%d}|Open 13:05& Start 13:20\n📍演出地址:\n上海市长宁区愚园路1398号b1鼎植偶像公园\n👤Guest:\n@ERROZ_Official\n@NiiCORE_Official\n@Token_Official\n🎫票务信息:\n无料观演"
        e = eng(); mk = lambda t, n, **k: post(text=t, author="ReRa_official-", id=f"wb:{n}:0", url=f"https://weibo.com/9/{n}", secs=600, **k)
        e.ingest_post(mk(solo, 1), "团体"); p = mk(fes, 2, pics=["x"]); e.heed([p]); e.ingest_post(p, "团体")
        one, two = sorted(e.store.events(), key=lambda x: "Fes" in x["title"])
        self.assertEqual([[s["url"][-1] for s in x["sources"]] for x in (one, two)], [["1"], ["2"]])
        e.store.patch(one["id"], sources=[*one["sources"], {**two["sources"][0], "fresh": True}]); e.prune()
        self.assertEqual([len(x["sources"]) for x in e.store.events()], [1, 1])

    def _two(self, first, second, kind="主催", kind2=None, **kw):
        """先看到一条、推过，再看到第二条。返回第二条推了什么，和最后的场次。"""
        e = eng(); a = dict(author="眠梦莉丝IDOLworks", id="wb:1:0", url="https://weibo.com/9/A")
        e.ingest_post(post(text=first, **a), kind); e.flush(); e.out.clear()
        late = kw.pop("silent", False); e.ingest_post(post(text=second, **{**a, "id": "wb:1:1", **kw}), kind2 or kind, silent=late); e.catch_up(); e.flush()
        return [t for t, *_ in e.out], e.store.events()

    def test_edits_of_the_same_post(self):
        """原帖改日期、后来才定名字、补了详情帖、换了场地写法，都还是那一场。"""
        a = show("霜降之夜 Vol.3", D(9)); early = f"【一月主催公演 预告】\n{D(9):%Y年%m月%d日}\n地点:广州SD Livehouse\n预售票:58元"; full = show("霜降之夜 Vol.3", D(9), city="广州SD Livehouse 南馆"); b = dict(id="wb:2:0", url="https://weibo.com/9/B")
        for first, second, kw, head, name in ((a, show("霜降之夜 Vol.3", D(16)).replace("12:30", "17:30").replace("13:00", "18:00"), {}, "日期｜", "霜降之夜 Vol.3"), (early, full, {}, "演出名｜", "霜降之夜 Vol.3"), (early, full, b, "演出名｜", "霜降之夜 Vol.3"),
                                              (show("霜降之夜", D(9), city="Mao Livehouse(中大二店)"), show("霜降之夜", D(9), city="广州Mao Livehouse(中大二号馆)"), b, None, "霜降之夜")):
            out, ev = self._two(first, second, **kw)
            self.assertEqual([x["title"] for x in ev], [name], second); self.assertEqual([t[:len(head or "")] for t in out], [head] if head else [], second)
        out, ev = self._two(a, show("霜降之夜 Vol.4", D(16))); self.assertEqual([x["title"] for x in ev], ["霜降之夜 Vol.3", "霜降之夜 Vol.4"]); self.assertTrue(out[0].startswith("新场次"))
        out, ev = self._two(a, f"【霜降之夜 Vol.3】\n日期:{D(9):%Y年%m月%d日}\n地点:广州MAO\n演出时间:15:30\n预售票:58元", kind2="团体", author="Rever_Official", id="wb:3:0", url="https://weibo.com/8/C")
        self.assertEqual((out, len(ev), ev[0]["start"]), ([], 1, "13:00"))

    def test_cancellations(self):
        """说过的场次取消了，多晚看到都要说；只是其中一位不来、别的场取消，不算这场取消。"""
        a = show("霜降之夜 Vol.3", D(9)); d = f"{D(9).month}月{D(9).day}日"; b = dict(id="wb:2:0", url="https://weibo.com/9/B")
        for text, kw in ((a.replace("【霜降", "【演出取消】【霜降"), {}), (f"【取消公告】非常抱歉,原定{d}举办的「霜降之夜 Vol.3」因故取消,将全额退款", b)):
            for silent in (False, True):
                out, (x,) = self._two(a, text, silent=silent, **kw); self.assertEqual((x["status"], [t[:3] for t in out]), ("cancelled", ["状态｜"]), text)
        for text in (f"【取消公告】{d}「霜降之夜 Vol.3」甲星因身体原因取消出演,由乙星代替,演出照常进行", f"原定{D(3).month}月{D(3).day}日举办的「秋分之夜」因故取消,可凭票参加{d}「霜降之夜 Vol.3」"):
            out, (x,) = self._two(a, text, **b); self.assertIsNone(x["status"]); self.assertEqual(len(out), 1)
        e = eng(); e.ingest_post(post(text=a + "\n因故演出取消", author="眠梦莉丝IDOLworks"), "主催"); e.flush(); self.assertTrue(e.out[0][0].startswith("状态｜")); self.assertIn("取消", e.out[0][1])

    def test_notices_in_other_words(self):
        """主办另发一条说不办了、改到哪天：名字加没加括号、原来是哪天写没写，都要记到那一场上。"""
        name, b = "霜降之夜 Vol.3", dict(id="wb:2:0", url="https://weibo.com/9/B"); a, d, to = show(name, D(9)), f"{D(9).month}月{D(9).day}日", f"{D(23).month}月{D(23).day}日"
        for text in (f"原定于{d}举办的「{name}」因场地原因无法如期举行", f"很遗憾地通知大家,{d}「{name}」不得已取消", f"各位观众:\n{name}因场地原因停办", f"「{name}」将不再举办"):
            out, (x,) = self._two(a, text + "。\n已购票的观众可全额退款。", **b); self.assertEqual((x["status"], x["date"], [t[:3] for t in out]), ("cancelled", D(9).isoformat(), ["状态｜"]), text)
        for text in (f"{d}「{name}」因场地原因暂缓举办", f"各位观众:\n{name}将延后举行,时间另行通知"):
            _, (x,) = self._two(a, text, **b); self.assertEqual((x["status"], x["date"]), ("postponed", D(9).isoformat()), text)
        for text in (f"{d}「{name}」因场地原因延期至{to}", f"「{name}」因场地原因推迟至{to}举行", f"各位观众:\n{name}由于不可抗力因素,改至{to}举办", f"「{name}」({D(9).month}.{D(9).day} 广州)时间变更为{to}"):
            _, (x,) = self._two(a, text + "。\n已购的票继续有效。", **b); self.assertEqual((x["status"], x["date"]), (None, D(23).isoformat()), text)
        for text in (f"「{name}」开票时间延期至{to}", f"{name}特典券延期至{to}使用", f"「{name}」成员莫莫的特典取消"):
            _, (x,) = self._two(a, text, **b); self.assertEqual((x["status"], x["date"]), (None, D(9).isoformat()), text)

    def test_a_new_hour_or_hall_in_another_post(self):
        """主办另发一条说开演改到几点、场地换到哪：记到那一场上，照常演，不是延期。说的是哪个团几点上台、特典在哪、开票几点的不算。"""
        name, b = "霜降之夜 Vol.3", dict(id="wb:2:0", url="https://weibo.com/9/B"); a, d = show(name, D(9), "参演团体:\n甲星Alpha\n乙团Beta"), f"{D(9).month}月{D(9).day}日"
        hall = lambda x: "SD" if "SD" in x["venue"] else "MAO"
        for text, want in ((f"{d}「{name}」开演时间由13:00变更为14:30", ("14:30", "MAO")), (f"「{name}」因场地原因,演出将延后至14:30开始", ("14:30", "MAO")), (f"【变更通知】\n【{name}】\n{d}\n开演时间:13:00→14:30", ("14:30", "MAO")),
                           (f"原定于{d}举办的「{name}」场地变更至广州SD Livehouse", ("13:00", "SD")), (f"{name}将改在广州SD Livehouse举办", ("13:00", "SD")), (f"「{name}」\n场地变更通知\n原场地:广州MAO\n新场地:广州SD Livehouse", ("13:00", "SD")),
                           (f"{d}「{name}」甲星Alpha演出时间变更为14:30", ("13:00", "MAO")), (f"「{name}」特典场地变更至SD二楼", ("13:00", "MAO")), (f"「{name}」开票时间改为14:30", ("13:00", "MAO")), (f"「{name}」开演时间改为14:30左右,以现场为准", ("13:00", "MAO"))):
            out, (x,) = self._two(a, text + "。\n已购的票继续有效。", **b); self.assertEqual(((x["start"], hall(x)), x["status"]), (want, None), text); self.assertEqual(sum(n.startswith(("开演时间｜", "场地｜")) for n in out), want != ("13:00", "MAO"), (text, out))

    def test_one_act_drops_out(self):
        """「乙团的演出取消」「乙团因故取消演出」：不来的是那一家，整场照常；写在完整公告里的、另发一条的都一样。"""
        a = show("霜降之夜 Vol.3", D(9), "参演团体:\n甲星Alpha\n乙团Beta\n丙语Gamma"); name = f"【重要通知】\n{D(9).month}月{D(9).day}日「霜降之夜 Vol.3」\n"
        for words, hers in (("乙团Beta的演出取消", True), ("乙团Beta今日演出取消", True), ("乙团Beta因故取消演出", True), ("乙团Beta部分的演出将取消", True), ("乙团Beta因成员受伤,演出取消,其余团体照常演出", True), ("因行程原因,乙团Beta将不参与本次演出", True),
                            ("乙团Beta辞演", True), ("因场地原因,演出取消", False), ("甲星Alpha、乙团Beta参演的本场演出因故取消", False)):
            for text in (a + "\n\n⚠️" + words, name + words):
                e = eng(); e.ingest_post(post(text=a, author=HOST, id="wb:1:0", url="https://weibo.com/9/A", at=now() - dt.timedelta(days=2)), "主催", silent=True)
                p = post(text=text, author=HOST, id="wb:2:0", url="https://weibo.com/9/B", at=now() - dt.timedelta(hours=1)); e.ingest_post(p, "主催"); e.heed([{**p, "via": HOST}])
                x, = e.store.events(); self.assertEqual((x["status"], list(x.get("out") or ())), (None, ["乙团Beta"]) if hers else ("cancelled", []), text)

    def test_the_sale_told_in_another_post(self):
        """公告早发过了，另发一条只说哪天几点开票、或者开票改了时间：记到那一场上。说的是拍立得、周边、摄影票的不算。"""
        name, day, on, b = "霜降之夜 Vol.3", f"{D(9).month}月{D(9).day}日", f"{D(2).month}月{D(2).day}日", dict(id="wb:2:0", url="https://weibo.com/9/B")
        for first in (show(name, D(9)), show(name, D(9)) + f"\n开票时间:{D(1).month}月{D(1).day}日12:00"):
            for text, want in ((f"「{name}」\n开票时间:{on}20:00", True), (f"{day}「{name}」将于{on}晚8点开票", True), (f"「{name}」开票时间更改为{on}20:00", True), (f"【{name}】\n{day}\n⏰{on} 20:00\n🎫秀动开票", True), (f"{name}\n定于{on}20:00上架秀动", True),
                               (f"「{name}」\n拍立得{on}20:00开售", False), (f"「{name}」\n摄影票开票时间:{on}20:00", False), (f"「{name}」\n周边{on}20:00开始售卖", False)):
                out, (x,) = self._two(first, text, **b); self.assertEqual((x["sale_at"] == f"{D(2)}T20:00", x["start"], x["status"]), (want, "13:00", None), text); self.assertEqual(any(n.startswith("开票时间｜") for n in out), want, (text, out))

    def test_acts_added_later(self):
        """公告早发过了，另发一条「追加参演团体」：认得的团补进那一场。"""
        name, b = "霜降之夜 Vol.3", dict(id="wb:2:0", url="https://weibo.com/9/B"); first = show(name, D(9), "参演团体:\n甲星Alpha\n乙团Beta")
        parser._twins()  # 它记着第一次的结果，别让下面的假名单混进去
        with mock.patch("radar.parser._homes", lambda: {"丙语gamma": "3", "丁香delta": "4"}):
            for text, new in ((f"「{name}」追加参演团体:丙语Gamma", ["丙语Gamma"]), (f"「{name}」\n🎉追加嘉宾公开🎉\n\n@丙语Gamma_Official\n@丁香Delta", ["丙语Gamma", "丁香Delta"]), (f"{D(9).month}月{D(9).day}日「{name}」新增两组参演团体:丙语Gamma、丁香Delta", ["丙语Gamma", "丁香Delta"]),
                              (f"「{name}」新增出演团体:\n丙语Gamma", ["丙语Gamma"]), (f"「{name}」追加嘉宾:神秘人物", []), (f"「{name}」新增现场票,感谢丙语Gamma", [])):
                _, (x,) = self._two(first, text, **b); self.assertEqual(x["lineup"], ["甲星Alpha", "乙团Beta", *new], text)

    def test_what_was_changed(self):
        """改了几点、换到哪，从一句话里抽出来；很长、翻来覆去的字也读得完。"""
        told = lambda t: engine.revised(t, "霜降之夜 Vol.3", ["甲星Alpha", "乙团"])
        for text, want in (("入场时间变更为14:00,开演时间变更为14:30", {"open": "14:00", "start": "14:30"}), ("今日演出时间变更为14:30-18:00", {"start": "14:30", "end": "18:00"}), ("因不可抗力,本次活动调整场地至广州某某广场,全场无料", {"venue": "广州某某广场"}),
                           ("由于不可抗力 原定于11月28日(周六)广州某厂的演出场地变更至广州某某中轴广场 以下为活动信息", {"venue": "广州某某中轴广场"}), ("场地变更通知\n演出地点:广州SD Livehouse", {"venue": "广州SD Livehouse"}),
                           ("演出地点变更,详情见图", {}), ("本场活动由户外改为室内进行", {}), ("退票时间调整至12:30截止", {}), ("第一部开演时间改为12:00", {}), ("演出时间改至1月24日13:00", {}), ("演出结束后移至二楼进行特典会", {}), ("现场真的不太好找,更换至指定地点", {}),
                           *((w * (145 // len(w)), {}) for w in ("重要通知", "场地变更", "演出时间", "12:00→", "→", " "))):
            self.assertEqual(told(text), want, text)

    def test_the_first_post_does_not_undo_the_change(self):
        """场地换了以后，原来那条公告又读到一遍：还是新的场地。转发自己的公告说的也一样。"""
        name = "霜降之夜 Vol.3"; first = dict(text=show(name, D(9)), author=HOST, uid="9020801408", id="wb:1:0", url="https://weibo.com/9/A")
        for way in ("另发一条", "转发自己"):
            e = eng(); e.ingest_post(post(**first, at=now() - dt.timedelta(days=3)), "主催"); words = f"「{name}」场地变更至广州SD Livehouse"
            if way == "另发一条":
                e.ingest_post(post(text=words, author=HOST, uid="9020801408", id="wb:2:0", url="https://weibo.com/9/B", at=now() - dt.timedelta(hours=1)), "主催")
            else:
                e.heed([{**post(**first, at=now() - dt.timedelta(days=3)), "via": HOST, "said": {"author": HOST, "uid": "9020801408", "at": now() - dt.timedelta(hours=1), "text": "⚠️场地变更至广州SD Livehouse", "url": "https://weibo.com/9/B"}}])
            for _ in range(2):
                x, = e.store.events(); self.assertIn("SD", x["venue"], way); self.assertIsNone(x["status"])
                e.ingest_post(post(**first, at=now() - dt.timedelta(days=3)), "主催")

    def test_failed_full_text_is_read_again(self):
        """长文没取到全文：下轮再取，不能就此漏掉；同一句原话也只转一次。"""
        e = eng(); wb = mock.Mock(); full = show("霜降之夜 Vol.3", D(9)); p = {**post(text="【霜降之夜 Vol.3】情报公开! ...全文", author="眠梦莉丝IDOLworks", id="wb:5:0", url="https://weibo.com/9/L"), "long": True}
        q = {**p, "id": "wb:6:0", "url": "https://weibo.com/9/M", "text": "非常抱歉,公演取消 ...全文"}
        e.store.meta("seeded:uid:9", "1"); wb.full_text.side_effect = sources.Blocked("HTTP 432")
        for _ in range(3):
            e._take_posts(wb, [dict(p), dict(q)], "uid:9", e.role_of); e.flush()
        self.assertEqual((len(e.out), wb.full_text.call_count), (1, 3))  # 一条被拦，同一页的先不取了
        wb.full_text.side_effect = lambda x: {**x, "text": full if x["id"] == "wb:5:0" else x["text"]}
        e._take_posts(wb, [dict(p), dict(q)], "uid:9", e.role_of); e.flush(); e._take_posts(wb, [dict(p), dict(q)], "uid:9", e.role_of)
        self.assertEqual(([x["title"] for x in e.store.events()], len(e.out), wb.full_text.call_count), (["霜降之夜 Vol.3"], 2, 5))

    def test_listing_number_is_told_once(self):
        """主催帖里已经带着秀动编号、推过了，秀动列表里再看到就不重复；编号是后来才有的照推。"""
        i = {"id": "ss:7", "title": "霜降之夜 Vol.3", "date": D(9).isoformat(), "start": "13:00", "venue": "MAO", "city": GZ, "price": 58, "lineup": [], "url": "https://www.showstart.com/event/7", "soldout": False}
        for links, n in ((["https://www.showstart.com/event/7"], 0), ([], 1)):
            e = eng(); e.ingest_post(post(text=show("霜降之夜 Vol.3", D(9)), author="眠梦莉丝IDOLworks", links=links), "主催"); e.flush(); e.out.clear()
            e.take_listings([i], True); e.flush(); self.assertEqual(len(e.out), n, links)

    def test_board_table_edits(self):
        e = eng(); p = post(author="地下偶像相关揭示板", id="wb:7:0", url="https://weibo.com/7/T"); line = lambda title, n, link: {**BLANK, "title": title, "date": D(n).isoformat(), "detail_url": f"https://weibo.com/9/{link}"}
        e.ingest_post(post(text=show("午前主催活动解禁", D(5)), author="午前4時_official", id="wb:8:0", url="https://weibo.com/9/X"), "团体"); e.ingest_roundup([line("霜降之夜", 9, "Y")], p, False); e.flush(); e.out.clear()
        e.ingest_roundup([line("霜降之夜", 16, "Y"), line("ユートピア終電", 5, "X"), line("少女乐队之夜", 6, "Z")], p, False); e.flush()
        self.assertEqual([(x["date"], len(x["sources"])) for x in e.store.events()], [(D(5).isoformat(), 2), (D(16).isoformat(), 1)]); self.assertEqual([t[:3] for t, *_ in e.out], ["日期｜"])

    def test_board_line_known_only_after_reading(self):
        """总表里只写「偶像之夜」，链接是总表自己的转发：点开原帖才知道早就收过。不多出一场，也不再推一遍。"""
        e = eng(); mine = post(text=show("2026偶像之夜 in 广州", D(3)) + "\n阵容:甲团/乙团/丙团/丁团", author="夏至Official", id="wb:8:0", url="https://weibo.com/9/X")
        e.ingest_post(mine, "主催"); e.flush(); e.out.clear()
        with mock.patch("radar.engine.time.sleep"):
            e.ingest_roundup([{**BLANK, "title": "偶像之夜", "city": GZ, "date": D(3).isoformat(), "detail_url": "https://weibo.com/7/5379938166248534"}],
                             post(author="地下偶像相关揭示板", id="wb:7:0", url="https://weibo.com/7/T"), False, mock.Mock(original=mock.Mock(return_value=mine)))
        e.flush(); self.assertEqual(([(x["title"], len(x["sources"])) for x in e.store.events()], e.out), ([("2026偶像之夜 in 广州", 2)], []))

    def test_edit_after_the_first_day(self):
        text = f"【星屑 1st ONEMAN LIVE】\n日期:{D(-3):%Y/%m/%d}\nOPEN 19:00 START 19:30\n地点:广州·粤發Live\n\n【预告】\n{D(20):%Y/%m/%d} 霜降Uri生诞祭 广州 敬请期待"
        p = post(text=text, author="某新主催", uid="5", id="wb:9:0", url="https://weibo.com/5/T"); e = eng()
        e.ingest_post({**p, "at": now() - dt.timedelta(days=15), "made": now() - dt.timedelta(days=15)}, "主催")
        before = [(x["date"], x["title"], x["start"]) for x in e.store.events() if x["date"] >= D(0).isoformat()]; e.flush(); e.out.clear()
        e.ingest_post({**p, "id": "wb:9:1", "at": now(), "made": now() - dt.timedelta(days=15)}, "主催"); e.flush()
        self.assertEqual([(x["date"], x["title"], x["start"]) for x in e.store.events() if x["date"] >= D(0).isoformat()], before)
        self.assertEqual((len(before), before[0][2], e.out), (1, None, []))

    def test_more_exact_hall_is_filled_in_quietly(self):
        e = eng(); day = D(9)
        e.store.upsert({**BLANK, "title": "星屑 LAND", "date": day.isoformat(), "start": "17:00", "venue": "SDlivehouse"}, {**src("秀动"), "url": "https://www.showstart.com/event/9"})
        p = post(text=f"【星屑 LAND】\n{day:%Y年%m月%d日}\n广州 SD LiveHouse 南馆\nOPEN 16:40 START 17:00\n预售票:50元", author="某新主催", uid="5", id="wb:9:0", url="https://weibo.com/5/T")
        e.ingest_post(p, "主催"); e.flush(); e.out.clear()
        x, = e.store.events(); self.assertIn("南馆", x["venue"])
        e.ingest_post({**p, "id": "wb:9:1"}, "主催"); e.flush()
        self.assertEqual([o[:2] for o in e.out], [])

    def test_two_days_with_one_ticket_page_ring_once(self):
        e = eng(); link = "https://wap.showstart.com/pages/activity/detail/detail?activityId=319212"
        two = lambda n, b="13:00": f"【双日航线】\n地点:广州市MAO Livehouse\nDAY1\n时间:{D(9):%Y年%m月%d日}\nOPEN 12:30 START 13:00\nDAY2\n时间:{D(10):%Y年%m月%d日}\nOPEN 12:30 START {b}\n预售票:68元\n"
        p = post(text=two(0), author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A")
        e.ingest_post(p, "主催"); e.flush(); self.assertEqual(len(e.out), 1); e.out.clear()
        e.ingest_post({**p, "id": "wb:1:1", "links": [link]}, "主催"); e.flush()
        self.assertEqual([o[0] for o in e.out], [f"购票链接｜{D(9).month}.{D(9).day}、{D(10).month}.{D(10).day} 广州 双日航线"])
        self.assertEqual(e.out[0][1].count("开演"), 1); e.out.clear()
        e.ingest_post({**p, "id": "wb:1:2", "links": [link], "text": two(0, "14:00")}, "主催"); e.flush()  # 只有第二天改了时间
        self.assertEqual(len(e.out), 1); self.assertIn("DAY2", e.out[0][0]); self.assertIn("14:00", e.out[0][1])

    def test_refused_original_is_asked_again(self):
        for error, tries in ((sources.Blocked("HTTP 432"), 7), (sources.Blocked("返回的不是数据，可能是验证页"), 1)):
            e = eng(); wb = mock.Mock(); wb.original.side_effect = error; n = 0
            ev = e.store.upsert({**BLANK, "detail_url": "https://weibo.com/5/T"}, src("揭示板"))[2]
            while not e.store.events()[0].get("detailed") and n < 20:
                n += 1
                with self.assertRaises(sources.Blocked):
                    e.fill_detail(wb, ev)
            self.assertEqual(n, tries)

    def test_old_long_post_without_full_text(self):
        e = eng(); wb = mock.Mock(); wb.full_text.side_effect = lambda p: p; e.store.meta("seeded:uid:9", "1")
        p = {**post(text="【星屑偶像祭】活动详情 ...全文", author="某新主催", uid="9", id="wb:7:0"), "long": True, "at": now() - dt.timedelta(days=5)}
        e._take_posts(wb, [p], "uid:9", e.role_of)
        wb.full_text.side_effect = lambda q: {**q, "text": show("星屑偶像祭", D(9), "参演团体:\nKiraNeko\nCascade")}
        e._take_posts(wb, [p], "uid:9", e.role_of)
        self.assertEqual([x["title"] for x in e.store.events()], ["星屑偶像祭"])

    def test_one_night_in_several_halls(self):
        """同一个名字、同一晚分在几个场馆办：一条帖子写了两个馆的拆开，早先并成一场的分开，团体的帖子对到自己那个馆。"""
        day = D(9); names = lambda c, n: [f"{c}团{x}" for x in "甲乙丙丁戊己庚辛"[:n]]
        at = lambda *n: "\n".join("@" + x for x in n)
        head = f"2099跨年之夜 in 上海\n📅 {day:%Y.%m.%d}\n"
        tree = head + f"🕜 OPEN 13:30 / START 14:00\n📍 上海 · 大树剧场 (黄浦区南京西路1号)\n🎫 票价:预售票148\n当日票168\n【出演阵容】\n{at(*names('树', 6))}"
        both = head + ("🕠\n聚8场: OPEN 14:15 / START 14:30\n聚5场:OPEN 17:10 / START 17:25\n\n📍\n上海 · 星光8号馆 (黄浦区西藏路2号)\n上海 · 星光5号馆 (长宁区长宁路3号)\n\n"
                       f"🎫 聚8场票价:\n预售118\n当日138\n\n聚5场票价:\n预售68\n当日88\n\n⏰ 开票:{D(3):%m月%d日} 18:00\n\n【出演阵容】\n聚8场:\n{at(*names('八', 6))}\n\n聚5场:\n{at(*names('五', 7))}\n\n⚠️ 特典会另行公布")
        parts = parse_post(both, now().replace(tzinfo=None))
        self.assertEqual([(e["day"], e["open"], e["start"], [p["price"] for p in e["prices"]], len(e["lineup"]), "8号馆" in e["venue"], e["sale_at"][-5:]) for e in parts],
                         [("聚8场", "14:15", "14:30", [118, 138], 6, True, "18:00"), ("聚5场", "17:10", "17:25", [68, 88], 7, False, "18:00")])
        e = eng(); one = parse_post(tree, now().replace(tzinfo=None))[0]
        a, b = {**src("主催"), "author": "大树", "url": "https://weibo.com/1/Ra"}, {**src("主催"), "author": "星光", "url": "https://weibo.com/2/Rb"}
        _, _, ev = e.store.upsert({**one, "lineup": one["lineup"] + parts[0]["lineup"], "venue": parts[0]["venue"], "open": None}, a)
        e.store.patch(ev["id"], sources=[a, b], pv=None)
        self.assertEqual([x["id"] for x in e.to_reread()], [ev["id"]])
        wb = mock.Mock(); wb.original.side_effect = lambda u: post(text=tree if u == a["url"] else both, author="大树" if u == a["url"] else "星光", secs=4 * 86400)
        with mock.patch.object(e, "_rest"):
            e.reread(wb, next(x for x in e.store.events() if x["id"] == ev["id"]))
        e.dedupe()
        got = sorted((x["start"], len(x["lineup"]), [p["price"] for p in x["prices"]], [s["author"] for s in x["sources"]]) for x in e.store.events())
        self.assertEqual(got, [("14:00", 6, [148, 168], ["大树"]), ("14:30", 6, [118, 138], ["星光"]), ("17:25", 7, [68, 88], ["星光"])])
        self.assertEqual(next(x["id"] for x in e.store.events() if x["start"] == "14:00"), ev["id"])
        said = {**one, "lineup": [], "prices": [], "venue": None, "open": None, "start": None}
        _, _, hit = e.store.upsert(said, {**src("团体"), "author": "五团丙", "url": "https://weibo.com/3/Rc"})
        self.assertEqual((hit["start"], len(e.store.events()), e.out), ("17:25", 3, []))

    def test_two_days_behind_one_link(self):
        """总表先把 9 日写成 8 日，改正以后又补上 10 日，两天是同一个链接：10 日是另一场。"""
        e = eng(); row = lambda n: {**BLANK, "title": "VOLT FES 3.0V", "date": D(n).isoformat(), "detail_url": "https://weibo.com/7/5377566070279659"}
        more = [{**BLANK, "title": f"别的演出{i}", "date": D(20).isoformat(), "city": "上海", "detail_url": f"https://weibo.com/1/A{i}"} for i in range(3)]
        for days in ((8,), (9,), (9, 10), (9, 10)):
            e.ingest_roundup([*map(row, days), *more], post(author="地下偶像相关揭示板", id=f"wb:8:{len(e.out)}", url="https://weibo.com/7/B"), False); e.flush()
        self.assertEqual([x["date"] for x in e.store.events() if "VOLT" in x["title"]], [D(9).isoformat(), D(10).isoformat()])

    def test_a_town_written_by_hand_in_a_sheet_without_towns(self):
        """主办日程没写城市的那几行，更正.txt 里写了城市：网页上显示写的那座；日程编辑过、重读，还是同一条；那一行去掉，回到空着。"""
        l = lambda n: f"{D(n).month}.{D(n).day}"
        e = eng()
        sheet = post(text=f"主催日程预告:\n{l(5)} 黑塔生诞祭\n{l(6)} 春日公演\n{l(9)} 过小年包饺子(马年封箱)\n……\n旗下团体:\n@永昼Eternal", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A", mentions=["永昼Eternal"])
        seen = lambda: [(x["id"], x["title"], x["city"]) for x in cloud.fold(e.store.events())]
        e.ingest_post(sheet, "主催")
        self.assertEqual(seen(), [(1, "黑塔生诞祭", None), (2, "春日公演", None), (3, "过小年包饺子(马年封箱)", None)])
        self.fix(e, f"改 {D(5).isoformat()} 黑塔生诞祭 城市=长沙")
        e.settle_plans()
        self.assertEqual(seen()[0], (1, "黑塔生诞祭", "长沙"))
        e.ingest_post({**sheet, "id": "wb:1:1", "text": sheet["text"].replace("春日", "夏日")}, "主催")
        e.prune()
        self.assertEqual(seen(), [(1, "黑塔生诞祭", "长沙"), (2, "夏日公演", None), (3, "过小年包饺子(马年封箱)", None)])
        self.fix(e)
        self.assertEqual(seen()[0], (1, "黑塔生诞祭", None))

    def test_a_lineup_written_by_hand_is_not_a_guess(self):
        e, day = eng(), D(9).isoformat()
        e.homes.known["戊团"] = "900000005"
        e.store.upsert({**BLANK, "date": day, "title": "戊团 小红生日SP", "lineup": ["戊团"], "venue": "粤发LIVE"}, src("主催"))
        self.going(e, {"甲团": "广州 喜邻里", "乙团": "广州 粤发LIVE"})
        near = lambda: [(x["lineup"], x.get("near")) for x in cloud.fold(self.settled(e))]
        self.assertEqual(near(), [(["戊团", "甲团", "乙团"], ["甲团", "乙团"])])
        self.fix(e, f"改 {day} 小红生日SP 阵容=戊团、甲团")
        self.assertEqual(near(), [(["戊团", "甲团"], None)])
        self.fix(e)
        self.assertEqual(near(), [(["戊团", "甲团", "乙团"], ["甲团", "乙团"])])

    def test_a_name_written_by_hand_still_takes_the_others(self):
        """只写了自己几点在哪上台的那条，更正.txt 里写了名字：名字不动，同一场的别的团照样补进来。"""
        e, d = eng(), D(9)
        e.homes.known |= {"duststar": "900000001", "心電signal": "900000002"}
        ask = lambda: [(x["title"], x["lineup"]) for x in self.settled(e) if x["date"] == d.isoformat()]
        for i, (who, text) in enumerate((("DustStar_Official", f"本周活动\n\n📅日程:{d:%Y.%m.%d}\n📍 地点:天津梦歌现场(河东区津塘路154号金地广场3层339)\n🕐演出时间:15:50-16:15\n👗特典时间:17:40-19:40"),
                                         ("心電SiGNAL_Official", f"剩余演出场次为:\n{d.year}年{d.month}月{d.day}日 星映津湾 Vol.02 梦歌音乐现场\n{D(11).month}月{D(11).day}日 毕业限定OFF会")), 1):
            p = post(text=text, author=who, uid=f"90000000{i}", id=f"wb:{i}:0", url=f"https://weibo.com/90000000{i}/A{i}")
            e.ingest_post(p, "团体")
            if i == 1:
                self.fix(e, f"改 {d.isoformat()} 梦歌 名字=大派对")
            e.cast.route(p)
        self.assertEqual(ask(), [("大派对", ["DustStar", "心電SiGNAL"])])
        self.fix(e)
        self.assertEqual(ask(), [("星映津湾 Vol.02", ["DustStar", "心電SiGNAL"])])

    def test_a_hall_as_the_page_shows_it(self):
        """网页上写着「MAO Livehouse 中大二号馆 拼盘演出」：照着抄进更正.txt 找得到；场地改成别处的，馆名不再跟着。"""
        e, day = eng(), D(9).isoformat()
        self.going(e, {"甲团": "广州 中大二号馆MAO", "乙团": "广州 MAO Livehouse 中大二号馆", "丙团": "广州 中大二号馆MAO"})
        seen = lambda: [(p["title"], p["venue"]) for p in map(cloud.placed, self.settled(e))]
        title = "MAO Livehouse 中大二号馆 拼盘演出（名字待公布）"
        self.assertEqual(seen(), [(title, "MAO Livehouse 中大二号馆")])
        self.fix(e, f"改 {day} MAO Livehouse 中大二号馆 拼盘演出 场地=某某剧场")
        self.assertEqual([v for _, v in seen()], ["某某剧场"])
        self.fix(e)
        self.assertEqual(seen(), [(title, "MAO Livehouse 中大二号馆")])


class View(unittest.TestCase):
    """取场次来看：没动过就用上回那一份，一有改动就重新取。"""

    def test_the_shows_kept_at_hand(self):
        s = Store(":memory:"); same = lambda: self.assertEqual([s.view(d) for d in ("", now().date().isoformat(), D(20).isoformat())], [s.events(""), s.events(), s.events(D(20).isoformat())])
        same(); s.upsert({**BLANK, "title": "甲团专场", "date": D(9).isoformat(), "city": "昆明", "lineup": ["甲团"]}, src("主催")); same()
        first = s.view(""); s.meta("别的", "1"); self.assertIs(s.view("")[0], first[0])
        s.upsert({**BLANK, "title": "乙团专场", "date": D(30).isoformat(), "city": "昆明", "lineup": ["乙团"]}, src("主催", 2)); same()
        a, b = s.view(""); s.patch(a["id"], came={"丙团": "x"}); same(); self.assertEqual(s.view("")[0]["came"], {"丙团": "x"})
        with self.assertRaises(ValueError), s.lock, s.db:  # 改到一半退回去的
            s.db.execute("UPDATE events SET date=? WHERE id=?", (D(1).isoformat(), b["id"])); s.view(""); raise ValueError
        same(); s.redate(b["id"], D(8).isoformat()); same(); s.delete(a["id"]); same(); self.assertEqual(len(s.view("")), 1)
        s.aside.add(b["id"]); same(); self.assertEqual(s.view(""), [])


class Seats(unittest.TestCase):
    """占位：照日程、行程先占的一条，跟别的来源对得上、不重复，合并过一遍就不再变。"""
    TEAMS = {"甲团": ("莫莫", "琉璃", "小昼"), "乙团": ("星铃", "弱弱", "黛黛"), "丙团": ("Yukii", "朝露", "青苔"), "丁团": ("小夏", "小冬", "小春")}
    ID = {n: f"90000000{i}" for i, n in enumerate("甲团 乙团 丙团 丁团".split(), 1)}
    L = staticmethod(lambda n: f"{D(n).month}.{D(n).day}")

    def setUp(self):
        self.e = self.fresh()

    def fresh(self, home=()):
        e = eng(); e.homes.known |= self.ID; e.home |= dict(home)
        for n, names in self.TEAMS.items():
            e.cast._save(f"crew:{self.ID[n]}", [{"u": f"{n}{i}", "a": f"{x}_{n}", "n": x, "r": "", "c": ""} for i, x in enumerate(names)])
        return e

    def say(self, e, who, row, i, head="近期行程"):
        """一个团发一条（或者改了同一条，i 越大越新）行程。"""
        p = post(text=f"{head}\n{row}", author=who, uid=self.ID[who], id=f"wb:6{self.ID[who][-1]}:{i}", url=f"https://weibo.com/{self.ID[who]}/B{who}", secs=500 - i)
        e.cast.route(p); e.ingest_post(p, "团体")

    def slot(self, city, hall, at="13:30-14:00", n=9):
        return f"剩余演出场次为:\n{D(n):%Y年%m月%d日} {city}\n演出地点|{hall}\n演出时间|{at}\n出席成员:全员"

    def still(self, e):
        """再合并、再清理几遍，一处也不改。返回网页上看到的。"""
        e.prune(); a = {x["id"]: {k: v for k, v in x.items() if k != "updated"} for x in e.store.events("")}
        self.assertEqual([e.settle_plans(), e.settle_plans()], [0, 0]); e.prune()
        self.assertEqual({x["id"]: {k: v for k, v in x.items() if k != "updated"} for x in e.store.events("")}, a)
        return sorted((x["date"], x["city"], x["title"], x["venue"], sorted(x["lineup"])) for x in cloud.fold(e.store.events()))

    def test_schedule_with_and_without_the_city(self):
        """主催日程这回写了城市、那回没写（存的是常驻城市）：还是同一场，编号和收藏都留着，不再推一遍。"""
        bare, full = f"{self.L(5)} 黑塔生诞祭\n{self.L(9)} 某某Fes 2.0", f"{self.L(5)} 长沙 黑塔生诞祭\n{self.L(9)} 长沙 某某Fes 2.0"
        plan = lambda t, n: post(text=f"主催日程预告:\n{t}\n{self.L(12)} 过小年包饺子\n……\n旗下团体:\n@永昼Eternal", author="夏至Official", id=f"wb:{n}:0", url=f"https://weibo.com/9/A{n}", secs=100 - n, mentions=["永昼Eternal"])
        for one, two in ((bare, full), (full, bare)):
            e = self.fresh({"夏至": GZ}); e.ingest_post(plan(one, 1), "主催"); e.prune(); e.flush()
            for x in e.store.events(): e.store.patch(x["id"], starred=True)
            old = {x["title"]: x["id"] for x in e.store.events()}; e.out.clear()
            e.ingest_post(plan(two, 2), "主催"); e.prune(); e.flush()
            self.assertEqual({x["title"]: x["id"] for x in e.store.events()}, old)
            self.assertTrue(all(x["starred"] for x in e.store.events())); self.assertEqual(e.out, [])
            self.assertEqual([x["city"] for x in sorted(e.store.events(), key=lambda x: x["date"])][:2], ["长沙", "长沙"])
            self.assertEqual([x[1] for x in self.still(e)], ["长沙", "长沙", None])  # 一直没写城市的，网页上空着

    def test_schedule_two_shows_a_day(self):
        """一天两场的，补写了城市以后，各归各的名字。"""
        plan = lambda t, n: post(text=f"主催日程预告:\n{t}\n{self.L(12)} 过小年包饺子\n……\n旗下团体:\n@永昼Eternal", author="夏至Official", id=f"wb:{n}:0", url=f"https://weibo.com/9/A{n}", secs=100 - n, mentions=["永昼Eternal"])
        e = self.fresh({"夏至": GZ}); e.ingest_post(plan(f"{self.L(5)} 某某Fes 1.0\n{self.L(5)} 某某Fes 2.0", 1), "主催"); old = {x["title"]: x["id"] for x in e.store.events()}
        e.ingest_post(plan(f"{self.L(5)} 长沙 某某Fes 1.0\n{self.L(5)} 广州 某某Fes 2.0", 2), "主催")
        self.assertEqual({x["title"]: x["id"] for x in e.store.events()}, old)
        self.assertEqual({x["title"]: x["city"] for x in e.store.events()}, {"某某Fes 1.0": "长沙", "某某Fes 2.0": GZ, "过小年包饺子": GZ})

    def test_one_group_never_doubles_a_known_show(self):
        """只有一个团写了活动名的：那一场已经有了（Vol.02 和 Vol.2、公告没写场馆、已经取消）就不另占。"""
        row = f"{self.L(9)} 天津 MOMENTIA FES Vol.02 梦歌音乐现场"
        for had, n in (({"title": "MOMENTIA FES Vol.2"}, 1), ({"title": "MOMENTIA FES Vol.2", "venue": "天津市某某路津湾广场"}, 1), ({"title": "MOMENTIA FES Vol.2", "status": "cancelled"}, 1), ({"title": "摩曼蒂亚祭"}, 1),
                       ({"title": "MOMENTIA FES Vol.21", "venue": "天津市某某路津湾广场", "start": "13:00", "lineup": ["A团", "B团", "C团", "D团", "E团"]}, 2), ({"title": "摩曼蒂亚祭", "venue": "MAO Livehouse", "start": "14:00"}, 2)):
            e = self.fresh(); e.store.upsert({**BLANK, "date": D(9).isoformat(), "city": "天津", **had}, src("主催", 70)); self.say(e, "甲团", f"{row}\n{self.L(20)} 南京", 0)
            self.assertEqual(len(self.still(e)), n, had)

    def test_settles_in_one_go(self):
        """合并一遍改动了别的，接着再合并，直到不动为止：下一轮扫描不会又改一回。"""
        e = self.e; steps = iter([3, 1, 0, 9])
        def step():
            if n := next(steps): e.store.upsert({**BLANK, "title": f"第{n}场", "date": D(n).isoformat(), "city": GZ}, src("主催", n))
            return n
        with mock.patch.object(e, "converge", side_effect=step):
            self.assertEqual(e.settle_plans(), 4)
        with mock.patch.object(e, "converge", return_value=1) as again:  # 手写定死的那几项补了也还是原样：存档没变，不再跑第二遍
            e.settle_plans()
        self.assertEqual(again.call_count, 1)

    def test_city_written_later_wins(self):
        """团体的预告先没写城市、存的常驻城市；后来她自己、或者同去的团写明了在哪，就听写明的。"""
        for who in ("甲团", "乙团"):
            e = self.fresh({"甲团": GZ}); self.say(e, "甲团", f"{self.L(9)} Yukii生诞祭", 0); self.say(e, who, f"{self.L(9)} 武汉 Yukii生诞祭", 1)
            [x] = self.still(e); self.assertEqual(x[1:3], ("武汉", "Yukii生诞祭"), who)
        e = self.fresh({"甲团": GZ}); self.say(e, "乙团", f"{self.L(9)} 武汉 Yukii生诞祭", 0); self.say(e, "甲团", f"{self.L(9)} Yukii生诞祭", 1)
        self.assertEqual(self.still(e)[0][1], "武汉")

    def test_one_guest_drops_out(self):
        """两个团的行程里都写着去同一位的生诞：一个团改了行程不去了，另一个团写的还在。"""
        for gone, left in (("甲团", "乙团"), ("乙团", "甲团")):
            e = self.fresh(); [self.say(e, n, f"{self.L(9)} 广州 Yukii生诞祭", i) for i, n in enumerate(("甲团", "乙团"))]
            self.say(e, gone, f"{self.L(10)} 广州 某某专场", 5)
            [x] = [x for x in self.still(e) if x[0] == D(9).isoformat()]; self.assertEqual(x[2:], ("Yukii生诞祭", None, [left]))

    def test_same_star_written_twice(self):
        """两个团的行程写着一样的「某某 Vol.10~小夏生日SP」：名字只写一遍。"""
        e = self.e; [self.say(e, n, f"{self.L(9)} 天津 7.in TIANJIN Vol.10.0~小夏生日SP 梦歌音乐现场\n{self.L(20 + i)} 南京", 0) for i, n in enumerate(("甲团", "乙团"))]
        self.assertEqual([x[2] for x in self.still(e)], ["7.in TIANJIN Vol.10.0~小夏生日SP"])
        for names, one in ((["小藻生日SP", "TiARA研修生 小藻生日SP"], "TiARA研修生 小藻生日SP"), (["甲团 小夏生日SP", "甲团 小冬生日SP"], "甲团 小夏生日SP × 甲团 小冬生日SP"), (["甲团 生日SP", "乙团 生日SP"], "甲团 生日SP × 乙团 生日SP")):
            self.assertEqual(cloud.together(names), one)

    def test_stage_time_and_a_birthday_in_the_same_hall(self):
        """一个团只写了几点在哪上台，另一个团写着那天那里是谁的生诞：先后倒过来也是一张卡片。别处的生诞是另一场。"""
        a, b = ("甲团", self.slot("天津", "梦歌音乐现场")), ("乙团", f"{self.L(9)} 天津 梦歌音乐现场 弱弱生日SP")
        for steps in ((a, b), (b, a)):
            e = self.fresh(); [self.say(e, w, r, i) for i, (w, r) in enumerate(steps)]
            self.assertEqual(self.still(e), [(D(9).isoformat(), "天津", "乙团 弱弱生日SP", "梦歌音乐现场", ["乙团", "甲团"])])
        e = self.fresh(); self.say(e, *a, 0); self.say(e, "乙团", f"{self.L(9)} 天津 新歌空间 弱弱生日SP", 1); self.assertEqual(len(self.still(e)), 2)

    def test_stage_time_moved_elsewhere(self):
        """两个团写了在同一处上台；一个团后来改到别处，不把另一个团也带过去。重读旧的那条，名字不变回去。"""
        e = self.e; self.say(e, "甲团", self.slot("武汉", "某某空间"), 0); self.say(e, "乙团", self.slot("武汉", "某某空间", "14:00-14:20"), 1)
        both = [(x[2], x[4]) for x in self.still(e)]; self.assertEqual(both, [("武汉 某某空间 拼盘演出", ["乙团", "甲团"])])
        self.say(e, "甲团", self.slot("武汉", "某某空间"), 2); self.assertEqual([(x[2], x[4]) for x in self.still(e)], both)
        self.say(e, "甲团", self.slot("武汉", "另一家剧场"), 3); self.assertEqual([(x[3], x[4]) for x in self.still(e)], [("另一家剧场", ["甲团"])])

    def test_her_own_slot_is_not_a_guess(self):
        """账号叫 Kawaiium，团名存的是 Kawa!!um：照主页认得是同一个团，不把她再补进自己那场一遍；自己写了活动名的，不算推断。"""
        e = self.e; e.homes.known["kawaum"] = "7884585771"; e.store.learn_groups(["Kawa!!um"])
        p = post(text="近期行程\n" + self.slot('天津', '梦歌音乐现场').replace("天津\n", "天津\n【波浪线文化年会】\n"), author="Kawaiium_Official", uid="7884585771", id="wb:77:0", url="https://weibo.com/7884585771/K1", secs=100)
        e.cast.route(p); e.ingest_post(p, "团体"); self.say(e, "乙团", f"{self.L(9)} 天津 波浪线文化年会 梦歌音乐现场", 1); self.still(e)
        [x] = e.store.events(); self.assertEqual((x["title"], x["lineup"], x.get("near")), ("波浪线文化年会", ["Kawaiium", "乙团"], None))

    def test_a_checked_city_is_no_guess(self):
        """更正表里写明了城市的，不再是照常驻推断的。"""
        e = self.fresh({"夏至": GZ}); p = post(text=f"主催日程预告:\n{self.L(5)} 黑塔生诞祭\n{self.L(9)} 某某Fes 2.0\n{self.L(12)} 过小年包饺子", author="夏至Official", id="wb:1:0", url="https://weibo.com/9/A1")
        with mock.patch.dict(store.MEND, {"A1": {D(9).isoformat(): {"city": "长沙"}}}):
            e.ingest_post(p, "主催"); e.ingest_post(p, "主催")
            self.assertEqual([x[1] for x in self.still(e)], [None, "长沙", None])

    def test_same_hall_same_minute_same_lineup(self):
        """同一条帖子早先读成「奇妙青年局二次元」，核对过叫「二次元奇妙青年局」：场地、开演、阵容一样，重读不多出一场。阵容不一样的照样分开。"""
        e = self.e; had = {**BLANK, "date": D(9).isoformat(), "city": "乌鲁木齐", "venue": "万达广场（乌鲁木齐经开店）", "start": "19:00", "lineup": ["占星时刻"]}
        e.store.upsert({**had, "title": "奇妙青年局二次元"}, src("团体")); e.store.upsert({**had, "title": "二次元奇妙青年局"}, src("团体")); self.assertEqual(len(e.store.events()), 1)
        e.store.upsert({**had, "title": "跨年倒数派对", "lineup": ["别的团"]}, src("团体", 2)); self.assertEqual(len(e.store.events()), 2)

    def test_her_birthday_headline_over_a_known_show(self):
        """团体的帖子大标题是「某某 BIRTHDAY」，下面引号里写着当天那场的名字：说的就是那一场。引号里是别的话、或者在别处的，另算。"""
        text = f"EyesOnly\n【瞳战:HIBIKI BIRTHDAY】\n\n⚔️响生诞预告视频公开⚔️\n\n「起承转合」\n\n{D(9).year}.{self.L(9)} in空格现场\n昆明"
        for t, n in ((text, 1), (text.replace("起承转合", "备战生诞版"), 2), (text.replace("空格现场", "另一处现场"), 2)):
            e = self.fresh(); e.homes.known["eyesonly"] = "7951139687"
            e.store.upsert({**BLANK, "title": "起承转合", "date": D(9).isoformat(), "city": "昆明", "venue": "云南省昆明市盘龙区瑞鼎城空格现场", "open": "11:30", "start": "12:00", "lineup": ["EyesOnly", "獸行錄"]}, src("微博", 3))
            e.ingest_post(post(text=t, author="EyesOnly_Official", uid="7951139687", id="wb:81:0", url="https://weibo.com/7951139687/E1"), "团体")
            self.assertEqual((len(e.store.events()), "起承转合" in [x["title"] for x in e.store.events()]), (n, True), t)


class Notices(unittest.TestCase):
    """主办发过公告以后，另外发一条通知：换团、加团、改价、改钟点。"""
    A, B, C = "SeaFoam", "Meltic", "山海誓约"

    def setUp(self):
        self.day = D(9); self.d = f"{self.day.month}月{self.day.day}日"; self.T = "霜降之夜 Vol.3"
        self.heads = (f"{self.d}「{self.T}」\n", f"【{self.T}】\n{self.d}\n", f"【重要通知】\n{self.d}「{self.T}」\n")

    def after(self, note, first="", more=(), **kw):
        """先发公告，再发通知，回来的是存着的那几场。"""
        e = eng(); text = show(self.T, self.day, f"参演团体:\n{self.A}\n{self.B}") + first
        ago = lambda **x: now() - dt.timedelta(**x)
        for i, t in enumerate((text, *more)):
            e.ingest_post(post(text=t, author=HOST, uid="9020801408", id=f"wb:{i}:0", url=f"https://weibo.com/9/A{i}", at=ago(days=2)), "主催")
        q = post(**{**dict(text=note, author=HOST, uid="9020801408", id="wb:9:0", url="https://weibo.com/9/B", at=ago(hours=1)), **kw})
        e.ingest_post(q, "主催" if q["author"] == HOST else "团体"); e.heed([{**q, "via": q["author"]}]); e.flush()
        return e.store.events(hidden=True)

    def who(self, e):
        return {n for n in e["lineup"] if n not in (e.get("out") or {})}

    def test_one_team_instead_of_another(self):
        A, B, C = self.A, self.B, self.C
        for line in (f"参演团体调整:{B}因故无法出演,{C}替补出演", f"阵容变动:{B} → {C}", f"原定出演的{B}因行程冲突取消,改由{C}出演", f"很遗憾通知大家,{B}将缺席本次演出,同时欢迎{C}加入", f"{B}临时缺席,由{C}顶替",
                     f"{B}因成员身体原因无法出演\n新增参演团体:{C}", f"{B}更换为{C}", f"由{C}代替{B}出演", f"出演团体变更:{B}改为{C}", f"{B}因故缺席,特邀{C}救场", f"因团队内部调整,原定{B}演出由{C}替代出演"):
            for h in self.heads:
                [e] = self.after(h + line); self.assertEqual((self.who(e), e["status"]), ({A, C}, None), h + line)
        [e] = self.after(f"因{B}成员个人行程安排原因无法出席本次活动,出演团体更换为@{C}_official ,本场tt已更新"); self.assertEqual(self.who(e), {A, C})

    def test_one_more_team(self):
        for line in (f"追加参演团体:{self.C}", f"阵容追加!{self.C}确定加入", f"欢迎新朋友{self.C}加入本次演出", f"惊喜嘉宾解禁:{self.C}", f"神秘嘉宾揭晓:{self.C}", f"本场新增{self.C}参演", f"{self.C}参战决定!", f"追加嘉宾{self.C}!敬请期待"):
            for h in self.heads:
                [e] = self.after(h + line); self.assertEqual(self.who(e), {self.A, self.B, self.C}, h + line)

    def test_who_is_not_swapped(self):
        """两个团本来都在，只是换了先后；流程表；别的团自己说的；不认得的名字。"""
        both = {self.A, self.B}
        for line in (f"出演顺序调整:{self.A} → {self.B}", f"流程:{self.A}→{self.C}", f"{self.A}改为平特", f"欢迎大家来看{self.C}的新衣装", f"{self.A}更换为谁也不认识的团"):
            [e] = self.after(self.heads[0] + line); self.assertEqual(self.who(e), both, line)
        [e] = self.after(self.heads[0] + f"{self.A} → {self.C} 两边跑,行程变动大", author="Meltic_Official", uid="77"); self.assertEqual(self.who(e), both)
        rows = self.after(f"{self.B}更换为{self.C}", more=(show("立冬之夜 Vol.1", D(12), f"参演团体:\n{self.A}\n{self.B}"),)); self.assertEqual([self.who(e) for e in rows], [both, both])  # 两场都请了，没说是哪一场

    def test_ticket_prices_change(self):
        for line in ("票价调整:预售票由58元调整为48元", "预售票价由58改为48", "即日起预售票降价至48元", "票价更正:预售48元", "🎫预售票:¥58 ➜ ¥48"):
            for h in self.heads:
                [e] = self.after(h + line); self.assertEqual([p["price"] for p in e["prices"]], [48], h + line)

    def test_sold_out_and_back(self):
        """卖完了记成售罄；只卖完一种、现场还有的不算；后来又放出来的，重新算有票。"""
        for line in ("门票已全部售罄!感谢支持", "门票已售罄", "SOLD OUT", "预售票已全部售罄!!本场不设当日票售卖!"):
            [e] = self.after(self.heads[0] + line); self.assertEqual(e["status"], "soldout", line)
        for line in ("预售票已售罄,现场票80元", "VIP票已售罄", "早鸟票已售罄", "预售票售罄,现场仍有少量票"):
            [e] = self.after(self.heads[0] + line); self.assertEqual(e["status"], None, line)
        for line, want in (("追加门票30张,20:00放出", None), ("补票通道已开放", None), ("本场不再加票,感谢大家", "soldout")):
            [e] = self.after(self.heads[0] + line, more=(self.heads[0] + "门票已全部售罄",)); self.assertEqual(e["status"], want, line)

    def test_tickets_at_the_door(self):
        for line in ("预售票已售罄,现场票80元", "当天现场票80元,先到先得"):
            [e] = self.after(self.heads[1] + line); self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("预售票", 58), ("现场票", 80)], line)
        for line, free in (("本次演出改为免费入场!", True), ("本场特典改为免费", False)):
            [e] = self.after(self.heads[1] + line); self.assertEqual((not e["prices"], "免费" in e["tags"]), (free, free), line)

    def test_another_hour_the_same_day(self):
        """同一天改个钟点：开演改过来，不标「延期」。"""
        for h in ("【演出时间变更通知】\n", "【时间变更】\n", "【活动时间调整公告】\n", "【更正】\n"):
            for w in (self.heads[0], f"原定于{self.d}举办的「{self.T}」\n"):
                for line in ("开演时间:13:00→13:30", "OPEN 13:00 START 13:30", "13:00开演 → 13:30开演", "开演13:30", "入场13:00/开演13:30", "演出将推迟至13:30开始"):
                    [e] = self.after(h + w + line); self.assertEqual((e["start"], e["status"]), ("13:30", None), h + w + line)
        for line in ("开演时间提前半小时,12:30开演", "演出结束时间调整为21:00"):
            [e] = self.after(self.heads[2] + line); self.assertEqual((e["start"], e["status"]), ("12:30" if "提前" in line else "13:00", None), line)

    def test_tickets_open_later(self):
        a, b = (f"{D(n).month}月{D(n).day}日" for n in (1, 2))
        for h in self.heads:
            [e] = self.after(h + f"开票时间由{a}12:00延后至{b}20:00", f"\n开票时间:{a}12:00"); self.assertEqual(e["sale_at"][:16], f"{D(2)}T20:00", h)


class SmallTown(unittest.TestCase):
    def test_two_teams_name_the_same_show(self):
        """小城市里的免费拼盘，没有主催发公告：一个团写了整场叫什么，另一个团只写了自己那段「莫莫生日sp」。是同一场，用整场的名字；先看到哪条都一样。"""
        d = D(40); a = f"📌汕头『某某物语』随机宅舞地下偶像演出\n\n📅{d.year}/{d.month}/{d.day}\n📍 汕头万达广场\nStart 13:00\n可可生日sp⏰ 13:30-13:50\n🎫无料入场\n\n特典会:终演后特\n服装:2.0公式服\n甲团"
        b = f"🛸-演出行程通知-❗\n\n🩷莫莫生日sp\n 时间:13:50-14:10\n\n📍活动地点:汕头市万达广场2号门内舞台\n🗓️日期:{d.year}.{d.month}.{d.day}\n⏱️时间:13:00\n👗服装:公式服2.0\n🫂特典会:终演后特\n 无料入场"
        two = [dict(text=t, author=n, uid=u, id=f"wb:{u}:0", url=f"https://weibo.com/{u}/a", at=now() - dt.timedelta(hours=h)) for t, n, u, h in ((a, "SeaFoam_Official", "71", 20), (b, "Meltic_Official", "72", 2))]
        for turn in (two, two[::-1]):
            e = eng()
            for q in turn:
                e.ingest_post(post(**q), "团体")
            [x] = e.store.events(hidden=True)
            self.assertEqual((x["title"], x["date"], x["start"], len(x["sources"])), ("某某物语", d.isoformat(), "13:00", 2))
            self.assertIn("万达广场", x["venue"]); self.assertNotIn("物语", x["venue"])

    def test_the_birthday_night_gets_its_own_name(self):
        """团先说一声「莫莫生日SP定档几号」，场地、时间也在周行程里写了；过几天自己发了正式公布，写了整场叫什么：用正式的名字。反过来，正式的名字有了以后再提一句生日SP，不换回去。"""
        from radar.store import Store
        src = lambda k, h: {"kind": "团体", "author": "甲团Alpha", "url": f"https://weibo.com/7/{k}", "at": (now() - dt.timedelta(hours=h)).isoformat()}
        show = lambda t, *who, **kw: {"title": t, "date": D(20).isoformat(), "start": "14:40", "open": None, "venue": "某某市某某天地7F冰室", "city": "成都", "lineup": list(who), "prices": [], "tags": ["生诞"], **kw}
        full, teams = "初见课堂 vol.01 莫莫生日SP", ("SeaFoam", "Meltic", "午前4时", "甲团Alpha")
        for was, new, kw, want in (("甲团Alpha 莫莫momo生日SP", full, {}, full), (full, "甲团Alpha 莫莫生日SP", {}, full), ("甲团Alpha 莫莫momo生日SP", "甲团Alpha 莫莫生日SP", {}, "甲团Alpha 莫莫momo生日SP"),
                                   ("甲团Alpha 莫莫momo生日SP", full, {"start": None, "venue": None}, "甲团Alpha 莫莫momo生日SP"), ("甲团Alpha 莫莫momo生日SP", "初见课堂 vol.01 琉璃生日SP", {}, "甲团Alpha 莫莫momo生日SP")):
            old = {**show(was, *teams), "sources": [src("a", 90)]}
            Store._merge(old, show(new, *teams, **kw), src("b", 5))
            self.assertEqual(old["title"], want, (was, new, kw))

    def test_a_name_by_hand_gives_way_to_the_real_one(self):
        """生日预告没写全，名字是更正表里照那条帖子手写的：主办后来正式公布了，用正式的名字，以后每次套更正表都不再盖回去。"""
        from radar import store as S
        d = D(20); real = "某某Fes Vol.9 ~莫莫生诞祭~"
        src = lambda kind, who, k, h: {"kind": kind, "author": who, "url": f"https://weibo.com/7/{k}", "at": (now() - dt.timedelta(hours=h)).isoformat()}
        show = lambda t, *who, **kw: {"title": t, "date": d.isoformat(), "day": None, "start": None, "open": None, "venue": None, "city": "广州", "lineup": list(who), "prices": [], "tags": [], **kw}
        with mock.patch.dict(S.MEND, {"Hand1": {d.isoformat(): {"title": "SeaFoam 莫莫 生诞祭"}}}):
            for kind, who in (("主催", "某某企划"), ("团体", "SeaFoam")):
                st = eng().store
                st.upsert(show("SeaFoam 莫莫生日SP定档", "SeaFoam"), src("团体", "SeaFoam", "Hand1", 90))
                [x] = st.events(); self.assertEqual(x["title"], "SeaFoam 莫莫 生诞祭")
                st.upsert(show(real, "SeaFoam", "Meltic", "午前4时", start="14:30", open="14:00", venue="某某Live"), src(kind, who, "Real1", 5), x["id"])
                [x] = st.events(); self.assertEqual((x["title"], x["namer"]), (real, "Real1"), kind)
                st.patch(x["id"], perk="20:00"); [x] = st.events(); self.assertEqual(x["title"], real)
            st = eng().store  # 先分开存成两条、后来对上的
            a = st.upsert(show(real, "SeaFoam", "Meltic", start="14:30", venue="某某Live"), src("主催", "某某企划", "Real1", 5))[2]
            b = st.upsert(show("莫莫的生日", "SeaFoam", city="佛山"), src("团体", "SeaFoam", "Hand1", 90))[2]
            self.assertNotEqual(a["id"], b["id"]); st.absorb(a, b)
            [x] = st.events(); self.assertEqual((x["title"], len(x["sources"])), (real, 2))

    def test_a_month_on_the_wall_of_a_livehouse(self):
        """场馆的月度总览，乐队、歌手、地偶场排在一张表里：凭哪一行自己写的收。给其中一场的票页找原帖找到这张表，也一样；那一场照旧挂上原帖。"""
        rows = [(20, "某某乐队&别的乐队【二号厅】"), (21, "某某歌手 巡回演唱会"), (22, "“彩虹 Live Vol.1”"), (27, "另一位歌手 LIVE"), (28, "星星 Hyper Link Vol.09"), (34, "某某实机演示 VOL.3"), (35, "月亮Idol Live Vol.16封箱场")]
        text = "#某月演出总览#\n" + "\n".join(f"{D(n):%m/%d} 周{'一二三四五六日'[D(n).weekday()]} | {t}" for n, t in rows) + "\n\n链接请移步演出详情\n购票前请认真阅读观众须知\n\n地址:︎ 武汉市某某区某某街5号楼负1层(各大地图应用搜索\"武汉云朵\"均可导航)\n演出详情(秀动)网页链接"
        for found_by_ticket in (True, False):
            e = eng()
            e.store.upsert({**BLANK, "title": "星星 Hyper Link Vol.07", "date": D(-5).isoformat(), "city": "武汉"}, src("主催", 1))
            ev = e.store.upsert({**BLANK, "title": "“彩虹 Live Vol.1”", "date": D(22).isoformat(), "city": "武汉", "venue": "武汉 云朵 LIVEHOUSE", "start": "13:00", "lineup": ["KiraNeko"]}, src("秀动", 2))[2]
            e.ingest_post(post(text=text, author="云朵武汉", uid="77", id="wb:771:0", url="https://weibo.com/77/Wall1", links=["https://www.showstart.com/venue/1"]), "微博", silent=True, into=ev["id"] if found_by_ticket else None)
            e.prune()
            new = {x["title"]: x for x in e.store.events(D(1).isoformat())}
            self.assertEqual({*new} - {"星星 Hyper Link Vol.09", "月亮Idol Live Vol.16封箱场"}, {"“彩虹 Live Vol.1”"})
            self.assertEqual(len(new["“彩虹 Live Vol.1”"]["sources"]), 2)
            if found_by_ticket:
                self.assertEqual(len(new), 3); self.assertEqual(new["星星 Hyper Link Vol.09"]["venue"], "武汉云朵")
                self.assertIsNone(new["星星 Hyper Link Vol.09"]["ticket_url"])
                e.store.patch(new["星星 Hyper Link Vol.09"]["id"], ticket_url="https://www.showstart.com/venue/1"); e.prune()  # 以前存下的
                self.assertFalse([x for x in e.store.events() if "venue/" in (x["ticket_url"] or "")])


if __name__ == "__main__":
    unittest.main()
