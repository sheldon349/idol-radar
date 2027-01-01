import datetime as dt
import io
import json
import re
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from urllib.parse import quote

from radar import sources
from radar.__main__ import lan_ips
from radar.engine import DEFAULTS, SCAN, Engine, add_builtin_accounts, merge_config, same_org, _by_day, _half
from radar.parser import find_city, is_fair, own_bill
from radar.pics import film
from radar.server import apply_settings, make_server, public_config
from radar.cast import finish
from radar.store import Store, now, mend
from tests.test_parser import NEMULESS

DAY = (now() + dt.timedelta(days=6)).date()
TEXT = NEMULESS.replace("2026.12.31", DAY.strftime("%Y.%m.%d"))


def engine(**over):
    e = Engine(merge_config(json.loads(json.dumps(DEFAULTS)), over), Store(":memory:"))
    e.sent = []
    e.push = lambda title, body, url="", copy="", urgent=False, extra=None: e.sent.append((title, body, url, urgent)) or []
    return e


def post(text=TEXT, author="眠梦莉丝IDOLworks", secs=40, **kw):
    return {"id": "wb:1", "bid": "X", "uid": "1", "author": author, "at": now() - dt.timedelta(seconds=secs), "text": text,
            "links": [], "mentions": ["MOMENTIA", "某新主催"], "long": False,
            "url": f"https://weibo.com/1/{author}", **kw}


class Hearts(unittest.TestCase):
    def test_a_heart_in_the_name_is_left_out_of_the_search(self):
        """「Neo♡Pop」带着爱心搜，微博一条都给不出来。"""
        wb = sources.Weibo(""); wb._json = mock.Mock(return_value={})
        wb.search("甲♡Pop 出席成员"); wb.users("甲❤️Pop")
        self.assertEqual([re.search(r"q%3D(.*?)%26t", c.args[0])[1] for c in wb._json.call_args_list], [quote("甲Pop 出席成员", safe=""), quote("甲Pop", safe="")])


class Echo(unittest.TestCase):
    def test_what_she_adds_to_the_hosts_poster_is_heard_at_once(self):
        """官号转发主办的海报，自己写了「出席成员…服装…」：看到就听，不等轮到她。没说谁来的转发不算。"""
        e, day = engine(), (now().date() + dt.timedelta(days=1)); e.homes.known["甲团alpha"] = "77"
        e.cast.keep("77", [{"u": str(i), "a": f"{n}_甲团Alpha", "n": n, "r": "", "c": c, "p": "p"} for i, (n, c) in enumerate((("莫莫", "红"), ("琉璃", "蓝"), ("云羽", "粉")))])
        e.cast.plan([{"id": 1, "date": day.isoformat(), "start": "13:00", "city": "广州", "lineup": ["甲团Alpha", "乙团"]}], {"广州"})
        host = post(text=f"某某祭 Vol.3\n{day.month}月{day.day}日 开演13:00", uid="1", long=True)
        for words, want in (("见面啦", None), ("最后一场!出席成员:❤️💙 演出服装:4.0打歌服", ["0", "1"])):
            e.heed([{**host, "said": {"author": "甲团Alpha", "uid": "77", "at": now(), "text": words, "url": "https://weibo.com/77/S"}}])
            got = json.loads(e.store.meta("seat:77") or "{}").get(day.isoformat())
            self.assertEqual(got and finish(got, e.cast.crew("77"))["h"], want); self.assertEqual(got and got["wear"], want and "4.0打歌服")


class Pipeline(unittest.TestCase):
    def test_a_reused_number_starts_clean(self):
        import tempfile
        from pathlib import Path
        from radar.pics import Pics
        s, src = Store(":memory:"), {"kind": "主催", "author": "甲", "url": "a", "at": now().isoformat(), "delay": 0}
        ev = lambda t: {"title": t, "date": DAY.isoformat(), "city": "上海", "lineup": [], "prices": [], "tags": [], "venue": None}
        a = s.upsert(ev("甲之夜"), src)[2]["id"]
        s.meta(f"tt:{a}", json.dumps({"pics": ["p"], "rows": [["乙团", 840, 860]]}))
        s.meta(f"bill:{a}", '["乙团"]')
        s.delete(a)
        self.assertEqual((s.meta(f"tt:{a}"), s.meta(f"bill:{a}")), (None, None))
        b = s.upsert(ev("丙之夜"), {**src, "url": "b"})[2]["id"]
        s.meta(f"tt:{b}", json.dumps({"pics": ["p"], "rows": [["乙团", 840, 860]]}))  # 早先留下来的
        with tempfile.TemporaryDirectory() as d:
            Pics(s, Path(d)).moved(s.events(), [])
        self.assertIsNone(s.meta(f"tt:{b}"))

    def test_showstart_venue_replaces_a_non_venue(self):
        old = {"title": "x", "sources": [], "lineup": [], "prices": [], "venue": "票务:秀动(稍后见🍎区)"}
        new = {"title": "x", "lineup": [], "prices": [], "venue": "MAO"}
        self.assertEqual(Store._merge(old, new, {"kind": "秀动", "author": "秀动", "url": "u"}), [])
        self.assertEqual(old["venue"], "MAO")

    def test_her_own_birthday_show_gets_its_real_name(self):
        """团先预告「某某生日SP・毕业」，后来自己发了正式公告（有场地、有阵容）：名字用公告的；已经公布过的，再发别的说法不改。"""
        src = lambda u: {"kind": "团体", "author": "甲团_Official", "url": u, "at": "2026-12-30T20:43:00"}
        blank = {"day": None, "open": None, "start": None, "end": None, "city": "杭州", "venue": None, "prices": [], "lineup": ["甲团"], "tags": ["生诞"], "sources": [{**src("a"), "at": "2026-12-12T12:12:00"}]}
        new = {**blank, "title": "某某企划 Air live&甲团周周生日sp", "venue": "某某Live", "lineup": ["乙团", "丙团", "丁团"]}
        old = {**blank, "title": "甲团 周周生日SP・毕业"}
        Store._merge(old, new, src("b")); self.assertEqual(old["title"], "某某企划 Air live&甲团周周生日sp・毕业")
        for more in ({"venue": "某某Live"}, {"title": "甲团 三周年"}):
            old = {**blank, "title": "甲团 周周生日SP", **more}; was = old["title"]
            Store._merge(old, new, src("b")); self.assertEqual(old["title"], was)

    def test_an_added_address_is_not_a_new_venue(self):
        src = {"kind": "主催", "author": "甲", "url": "a"}
        def told(a, b):
            old = {"title": "x", "lineup": [], "prices": [], "sources": [src], "venue": a}
            return len(Store._merge(old, {**old, "venue": b}, src)), old["venue"]
        for a, b in (("某某剧场", "某某剧场(黄浦区某某路2-68号 某某城12楼6号馆)"), ("某某LIVE武汉店", "某某LIVE武汉店(洪山区某某广场5号门旁3F)"), ("广州琶洲某某世贸博览馆", "广州琶洲某某世贸博览馆 互动舞台")):  # 漫展里的哪个舞台，也是同一处
            self.assertEqual((told(a, b), told(b, a)), ((0, b), (0, b)))
        a, b = "某某购物广场(未央区某某路168号 五楼)", "西安某某购物广场"  # 前面多写了城市名，还是那一处，留写得细的
        self.assertEqual((told(a, b), told(b, a)), ((0, a), (0, a)))
        self.assertEqual([told("某某LIVE", b)[0] for b in ("某某LIVE(二号馆)", "某某LIVE(中山路店)")], [1, 1])
        self.assertEqual(told("某某剧场(甲区某某路1号)", "某某剧场(乙区某某街9号)")[0], 1)
        self.assertEqual(told("某某博览馆 主舞台", "某某博览馆 副舞台"), (1, "某某博览馆 副舞台"))  # 换了个舞台要说
        old = {"title": "x", "lineup": [], "prices": [], "sources": [src], "venue": "ThreeLive", "sale_at": "2099-01-01T20:00"}
        self.assertEqual(Store._merge(old, {**old, "venue": "NEXTLIVE", "sale_at": "2099-01-02T20:00"}, src), ["开票时间：2099-01-01 20:00 → 2099-01-02 20:00", "场地：ThreeLive → NEXTLIVE"])
        a, b = "某市某区某路2-68号某城12F 聚一场8号馆", "上海 · 聚一场8号馆(某路某城12F)"  # 同一家场馆换个写法
        self.assertEqual(Store._merge({**old, "venue": a}, {**old, "venue": b}, src), [])
        self.assertEqual(Store._merge({**old, "venue": a}, {**old, "venue": b.replace("8", "5")}, src), [f"场地：{a} → " + b.replace("8", "5")])
        a, b = "上海 · 聚一场5号馆(又又中心) (长宁区某某路823号 又又中心B1)", "上海 · 聚一场5号馆(长宁区某某路823号又又中心B1)"  # 括号里是商场
        self.assertEqual(Store._merge({**old, "venue": a}, {**old, "venue": b}, src), [])

    def test_doors_after_the_start(self):
        """「17:45入场|16:00正式开演」：写错了的入场时间不摆出来；23:30 入场、零点开演的照旧。"""
        for (o, s), want in ((("17:45", "16:00"), None), (("15:45", "16:00"), "15:45"), (("23:30", "00:00"), "23:30"), (("18:00", None), "18:00")):
            self.assertEqual(mend({"title": "x", "date": "2027-01-03", "open": o, "start": s, "lineup": [], "sources": []})["open"], want)

    def test_a_number_is_not_used_twice(self):
        """占位的那条并走、删掉以后，它的编号不给后来的场次：旧链接会点到别的场次上。"""
        s, src = Store(":memory:"), {"kind": "主催", "author": "甲", "url": "a"}
        self.addCleanup(s.db.close)
        add = lambda t, d: s.upsert({"title": t, "date": d, "city": "上海", "lineup": [], "prices": [], "tags": []}, {**src, "url": t})[2]["id"]
        a, b = add("某某公演", "2099-01-01"), add("另一场专场", "2099-02-01")
        s.delete(b)
        s.delete(a)
        self.assertEqual([add("第三场生诞祭", "2099-03-01"), add("第四场拼盘", "2099-04-01")], [b + 1, b + 2])

    def test_the_same_hall_written_another_way(self):
        """「广州中大店（二号馆）」和「中大二号馆」是同一个馆，不报场地变更；后来写明了哪个馆的记下来；换到太古仓才是改了场地。"""
        src = {"kind": "主催", "author": "甲", "url": "a"}
        def told(a, b):
            old = {"title": "x", "lineup": [], "prices": [], "sources": [src], "venue": a}
            return len(Store._merge(old, {**old, "venue": b}, src)), old["venue"]
        for a, b in (("MAO Livehouse广州中大店（二号馆）", "MAO LIVE HOUSE中大二号馆"), ("中大Mao LiveHouse(2号馆)", "广州·MAO LIVE HOUSE中大二号馆")):
            self.assertEqual((told(a, b)[0], told(b, a)[0]), (0, 0), a)
        self.assertEqual(told("中大MAO", "MAO Livehouse 中大二号馆"), (0, "MAO Livehouse 中大二号馆"))
        for b in ("MAO LiveHouse 太古仓", "MAO LIVE HOUSE 广州中大一号馆"):
            self.assertEqual(told("MAO LIVE HOUSE中大二号馆", b), (1, b))
        two, tower = "广州中大MAO 2号馆", "某某路823号又又中心B1楼104 聚一场5号馆"
        for b in ("MAO Livehouse 广州(中大店)", "MAO Livehouse广州", "中大店二号馆 MAO"):  # 后来写得粗的，还记着原来那个馆
            self.assertEqual((told(two, b)[0], "2" in told(two, b)[1] or "二" in told(two, b)[1]), (0, True), b)
        for a, b in (("又又中心", "聚一场5号馆"), ("聚一场5号馆(又又中心)", tower), ("聚8场", "聚一场8号馆"), ("聚一场8号馆", "某某路2-68号新世界城12F聚8场")):  # 5号馆就在又又中心里
            self.assertEqual((told(a, b), told(b, a)), ((0, max(a, b, key=len)),) * 2, a)
        self.assertEqual(told("聚一场5号馆", "聚一场8号馆"), (1, "聚一场8号馆"))

    def test_end_time_is_filled_in_quietly(self):
        blank = {"title": "x", "lineup": [], "prices": []}
        old, org = {**blank, "sources": [{"kind": "主催", "author": "甲", "url": "a"}], "start": "14:00"}, {"kind": "主催", "author": "甲", "url": "b"}
        self.assertEqual(Store._merge(old, {**blank, "end": "18:00"}, org), [])
        self.assertEqual(Store._merge(old, {**blank, "end": "19:00"}, {"kind": "团体", "author": "乙", "url": "c"}), [])
        self.assertEqual(old["end"], "18:00")
        self.assertEqual(len(Store._merge(old, {**blank, "start": "15:00"}, org)), 1)  # 时间改了，旧的散场就不算数
        self.assertIsNone(old["end"])

    def test_checked_values_stay_after_rereading(self):
        e = engine()
        ev, day = self.show(e)
        url, names, d = "https://weibo.com/1/HOST", ev["lineup"], day.isoformat()
        book = {"HOST": {d: {"cut": names[:1], "end": "23:30", "rows": [[780, 810, names[1]]], "tags": ["会员专场"], "fill": {"lineup": ["别的"]}}, f"{d} 别的演出名": {"lineup": []}}, "groups": ["某新团"]}
        p = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), bid="HOST", url=url)
        with mock.patch("radar.store.MEND", book):
            with mock.patch.object(e.store, "patch", wraps=e.store.patch) as patch:
                e.store.mend_all(); e.store.mend_all()
            self.assertEqual((patch.call_count, e.store.counts().get("某新团")), (1, 1))  # 一版只套一次
            for again in (lambda: None, lambda: e.ingest_post(p, "主催"), lambda: e._reread(p, e.store.events()[0], e.store.events()[0]["sources"][0])):
                again()
                x, = e.store.events()
                self.assertEqual((x["lineup"], x["end"], x["sources"][0]["rows"], x["tags"]), (names[1:], "23:30", [[780, 810, names[1]]], ["会员专场"]))
            e.store.upsert({**x, "lineup": [*names, "新来的"]}, {"kind": "团体", "author": "某团", "url": "https://weibo.com/5/D"})
            self.assertEqual(e.store.events()[0]["lineup"], [*names[1:], "新来的"])  # 别家写的名单更长，也不带回来
        self.assertEqual(e.sent, [])
        with mock.patch("radar.store.MEND", {"HOST": {d: {"gone": 1}}}):  # 官方更正：那天没有这一场。还有别家写着的，留着
            e.store.mend_all(); [x] = e.store.events()
            self.assertEqual([s["url"] for s in x["sources"]], ["https://weibo.com/5/D"])
            e.store.patch(x["id"], sources=[{**x["sources"][0], "url": url}]); e.store.meta("mend-book", ""); e.store.mend_all()
            self.assertEqual(e.store.events(), [])
        with mock.patch("radar.engine.MEND", {"HOST": {d: {"gone": 1}}}):  # 第一次读到的时候也不收
            e.ingest_post(p, "主催"); self.assertEqual(e.store.events(), [])

    def test_a_fair_is_a_show_only_when_idols_are_in_it(self):
        e, day = engine(), DAY
        e.store.learn_groups(["甲团Alpha"]); e.homes.known["甲团alpha"] = "71"
        head, foot = "WonderHobby模玩区「全阵容剧透」正式解锁!\n", f"某某动漫游戏嘉年华 广州站 40th\n【漫展日期】{day.year}年{day.month}月{day.day}日\n【漫展时间】每日09:00-17:00(16:00停止检票入场)\n【漫展地点】广州琶洲·保利世贸博览馆1-6号馆"
        toys = "⭐特邀嘉宾⭐\n人气嘉宾+大神评委空降现场,近距离互动玩不停!\n"
        for i, (text, n) in enumerate(((head + toys + foot, 0), (f"地偶舞台情报公开!\n出演团体:\n甲团Alpha\n{foot}", 1))):
            e.ingest_post(post(text=text, author="某某动漫游戏嘉年华", uid="88", id=f"wb:f{i}", bid=f"F{i}", url=f"https://weibo.com/88/F{i}"), "主催")
            self.assertEqual(len(e.store.events()), n, text)
        self.assertNotIn("88", [a.get("uid") for a in e.cfg["weibo"]["accounts"]])  # 漫展的号不守着
        self.assertEqual([is_fair(x) for x in ("萌卡动漫展", "萤火虫漫展武汉站", "夏至Official", "长沙也有偶像拼盘Live!")], [True, True, False, False])

    def test_checked_values_fill_what_is_missing(self):
        store, e = Store(":memory:"), {"title": "某团二周年", "date": DAY.isoformat(), "lineup": [], "prices": [], "tags": []}
        with mock.patch("radar.store.MEND", {"B": {f"{DAY} 某团": {"fill": {"lineup": ["某团"]}}}}):
            store.upsert(e, {"kind": "揭示板", "author": "板", "url": "https://weibo.com/2/B"})
            store.upsert({**e, "title": "另一场甲乙丙"}, {"kind": "揭示板", "author": "板", "url": "https://weibo.com/2/B"})
            self.assertEqual([x["lineup"] for x in store.events()], [["某团"], []])
            store.upsert({**e, "lineup": ["某团", "甲", "乙"]}, {"kind": "主催", "author": "主", "url": "https://weibo.com/3/C"})
            self.assertEqual(store.events()[0]["lineup"], ["某团", "甲", "乙"])

    def test_a_value_known_to_be_wrong(self):
        """拍立得的开售时间曾被当成开票：只去掉那一个值，以后真公布了照收；另一天的时间表带错了的去掉。"""
        store, day, src = Store(":memory:"), DAY.isoformat(), {"kind": "团体", "author": "某团", "url": "https://weibo.com/2/B"}
        with mock.patch("radar.store.MEND", {"B": {day: {"drop": {"sale_at": "2026-12-14T20:00"}}, "2020-01-01": {"rows": [[1, 2, "甲"]]}}}):
            x = {"title": "某团二周年", "date": day, "lineup": [], "prices": [], "tags": []}
            store.upsert({**x, "sale_at": "2026-12-14T20:00"}, {**src, "rows": [[1, 2, "甲"]]})
            self.assertEqual((store.events()[0]["sale_at"], store.events()[0]["sources"][0].get("rows")), (None, None))
            store.upsert({**x, "sale_at": f"{day}T10:00"}, src)
            self.assertEqual(store.events()[0]["sale_at"], f"{day}T10:00")

    def test_birthday_shows_are_tagged_wherever_they_come_from(self):
        store = Store(":memory:")
        for i, t in enumerate(("甲生日公演", "乙 BIRTHDAY 2027", "聖誕2026")):
            store.upsert({"title": t, "date": (DAY + dt.timedelta(days=i)).isoformat(), "lineup": [], "prices": [], "tags": ["免费"]}, {"kind": "秀动", "author": "秀动", "url": str(i)})
        self.assertEqual([x["tags"] for x in store.events()], [["免费", "生诞"], ["免费", "生诞"], ["免费"]])

    def show(self, e, **kw):
        """一场明天的演出，主催的原帖在 weibo.com/1/HOST。"""
        day = (now() + dt.timedelta(days=1)).date()
        text = TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d"))
        ev, = e.ingest_post(post(text=text, bid="HOST", url="https://weibo.com/1/HOST", **kw), "主催")
        e.sent.clear()
        return ev, day

    def test_a_repost_saying_the_timetable_changed(self):
        e = engine()
        ev, day = self.show(e)
        week, who = "周" + "一二三四五六日"[day.weekday()], ev["lineup"][0]
        said = {"author": f"{who}_Official", "at": now(), "text": f"{week}TT有调整，别记错时间哟", "url": "https://weibo.com/9/SAY"}
        weekly = post(text="本周信息", author=said["author"], id="wb:77:0", bid="W", url="https://weibo.com/9/W")
        e.store.meta("visit:HOST", now().isoformat())
        e.heed([{**weekly, "said": {**said, "text": "TT如有调整以现场为准"}}])
        self.assertNotIn("tt_note", e.store.events()[0])
        e.heed([{**weekly, "said": said}])
        self.assertEqual(e.store.events()[0]["tt_note"], {"by": said["author"], "at": said["at"].isoformat(), "url": said["url"]})
        self.assertIsNone(e.store.meta("visit:HOST"))  # 马上回头看主催的原帖
        (title, body, url, _), = e.sent
        self.assertTrue(title.startswith("时间表已调整｜"))
        self.assertEqual(url, said["url"])
        e.heed([{**weekly, "said": {**said, "author": "路人", "url": "https://weibo.com/8/FAN", "text": f"知道啦//@{said['author']}:{week}TT有调整，别记错时间哟"}}])
        self.assertEqual(len(e.sent), 1)  # 别人转了一遍，不再响一次

    def test_a_repost_about_another_day(self):
        """转发的是昨天那场的时间表说「tt有调整」：昨天的场次已经过了，不能算到她们剩下的那一场头上。"""
        e = engine()
        ev, day = self.show(e)
        who, gone = ev["lineup"][0], now() - dt.timedelta(days=1)
        old = post(text=f"某某偶像日 Vol.224\n日期:{gone.year}年{gone.month}月{gone.day}日\n演出排期:\n{who}|18:00-18:20", author="别的主催", id="wb:9", bid="O", url="https://weibo.com/7/O", via="别的主催")
        e.heed([{**old, "said": {"author": f"{who}_Official", "at": now(), "text": "tt有调整，请注意", "url": "https://weibo.com/9/S"}}])
        e.heed([{**old, "said": {"author": f"{who}_Official", "at": now(), "text": f"{who}因故无法出席本场活动", "url": "https://weibo.com/9/T"}}])
        self.assertEqual((e.sent, e.store.events()[0].get("tt_note"), e.store.events()[0].get("out")), ([], None, None))

    def test_the_lead_of_her_own_show(self):
        """自己的场，「GUEST:」后面只列了客人：主角补在最前面；写「演出团体」的是全部名单。"""
        e = engine(); e.homes.known["甲团某某alpha"] = "71"; e.cast.crew = lambda h: [{"n": "莫莫", "r": "Momo"}] if h == "71" else []
        for title, label, want in (("莫莫生日前夜祭", "💃GUEST:@乙团Beta", True), ("甲团某某二周年ONEMAN&首次主催拼盘", "嘉宾团体:\n@乙团Beta", True), ("莫莫生日前夜祭", "演出团体:\n@乙团Beta", False),
                                   ("琉璃生日前夜祭", "嘉宾团体:\n@乙团Beta", False), ("甲团某某主催 秋日拼盘", "嘉宾团体:\n@乙团Beta", False)):
            found = [{"date": "2099-01-01", "title": title, "lineup": ["乙团Beta", "丙团"], "city": "上海", "venue": "", "start": "", "end": "", "tags": []}]
            e._own_bill(found, {"uid": "71", "author": "甲团某某Alpha", "text": f"{title}\n{label}\n@丙团", "at": dt.datetime(2098, 12, 25, 12), "mentions": []})
            self.assertEqual(found[0]["lineup"], ["甲团某某Alpha"] * want + ["乙团Beta", "丙团"], title + label)

    def test_a_group_outside_the_list_tells_of_her_own_big_show(self):
        """名单以外的团，读成员资料时看到她们自己说的周年专场，直接收；行程、别家的场不另算。"""
        e, wb = engine(), mock.Mock(full_text=lambda p: p)
        big = "【重大发表】\n%d.%d.%d(SAT)\nMAO Livehouse永庆坊店\n1ST ANNIVERSARY ONEMAN LIVE(with bandset part)" % (DAY.year, DAY.month, DAY.day)
        with mock.patch.object(e, "role_of", return_value="微博"):
            e.herald(wb, [post(text="1月行程\n%d.%d 上海\n%d.%d 杭州" % (DAY.month, DAY.day, DAY.month, DAY.day), author="Meltic_Official", id="wb:1:0"), post(text=big, author="Meltic_Official", id="wb:2:0")])
        [x] = e.store.events()
        self.assertEqual((x["title"], x["lineup"], x["venue"], x["sources"][0]["kind"]), ("Meltic 1ST ANNIVERSARY ONEMAN LIVE(with bandset part)", ["Meltic"], "MAO Livehouse永庆坊店", "团体"))

    def test_pages_of_groups_outside_the_list_are_read_in_turn(self):
        """团自己卖票的派对收进来，拼盘的上台情报不另算；没动静的隔天再翻，被拦了歇一个小时。"""
        e, wb, old = engine(), mock.Mock(full_text=lambda p: {**p, "text": party}), now() - dt.timedelta(days=60)
        e.homes.known = {"某团": "71", "锁着的团": "72", "久不更新的团": "73", "被拦的团": "74", "名单里的团": "75"}
        e.cfg["weibo"]["accounts"] = [{"name": "名单里的团", "uid": "75", "role": "团体"}]
        day = f"{DAY.year}.{DAY.month}.{DAY.day}"
        party = f"【某团动物园跨年派对✨】\n🎫派对入场券 109/枚\n【仅限15枚 {now().year}.{now().month}.{now().day} 晚上22:00开🎫】\n🎮派对时间:{day} 20:00-23:59\n🔻派对举办地点:长沙市岳麓区麓山南路4号 甜梦屋"
        bill = f"某团演出情报\n{day}\n地址:汉神购物广场\n登台时间:22:05\n特典时间:自由平特"
        pages = {"71": [post(text=bill, author="某团_Official", uid="71", id="wb:1:0"), post(text=party[:55], long=True, author="某团_Official", uid="71", id="wb:2:0")],
                 "73": [post(text=party, author="久不更新的团", uid="73", id="wb:3:0", at=old)]}
        def timeline(u):
            if u in pages: return pages[u]
            raise (sources.Locked if u == "72" else sources.Blocked)("HTTP 432")
        wb.timeline.side_effect = timeline
        self.assertEqual(sorted(e.rota()), ["71", "72", "73", "74"])
        e.cast.soon = {"73": {}}
        self.assertEqual(e.rota()[0], "73")  # 近期有演出的先翻
        e.cast.soon = {}
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
            wb.search.return_value, wb.profile.return_value = [], {"name": ""}
            self.assertEqual([e.glance(wb, u) for u in ("71", "72", "73", "74", "71")], [2, 0, 1, 0, 0])
        self.assertLessEqual({"wb:1:0", "wb:2:0", "wb:3:0"}, {c.args[0]["id"] for c in hear.call_args_list})  # 谁出席、几点特典，也一起听
        [x] = e.store.events()
        self.assertEqual((x["title"], x["date"], x["start"], x["city"], x["lineup"], x["sale_at"]), ("某团动物园跨年派对✨", DAY.isoformat(), "20:00", "长沙", ["某团"], f"{now().date()}T22:00"))
        self.assertEqual((e.rota(), wb.timeline.call_count), ([], 4))
        later = now() + dt.timedelta(hours=5)
        with mock.patch("radar.engine.now", return_value=later):
            self.assertEqual(sorted(e.rota()), ["71", "74"])

    def test_who_may_announce_next(self):
        """主页多看几次的：手上有演出的，和这个月刚办完的主催。很久没办的、只是去演过的团不算。"""
        e = engine()
        for n, (who, days) in enumerate((("甲主催", 5), ("乙主催", -12), ("丙主催", -60), ("丁团", -12), ("戊团", 3))):
            e.store.upsert({"title": f"{who}的演出", "date": (now().date() + dt.timedelta(days=days)).isoformat(), "city": "上海", "venue": None, "lineup": [], "prices": [], "tags": []}, {"kind": "团体" if "团" in who else "主催", "author": who, "url": f"https://weibo.com/{n}/A", "at": now().isoformat(), "delay": 0})
        self.assertEqual(e._busy(), {"甲主催", "乙主催", "戊团"})

    def test_acts_on_stage_soon_are_looked_at_first(self):
        """这两天就要演的团跟别的团一半一半地看：特典时间、临时改动都在这时候说。"""
        e = engine()
        e.homes.known = {f"团{i}": str(70 + i) for i in range(1, 7)}
        for i in range(1, 7):
            e.store.meta(f"glance:{70 + i}", (now() - dt.timedelta(hours=20 - i)).isoformat())
        e.cast.soon = {u: {"names": ["x"], "days": [(now().date() + dt.timedelta(days=d)).isoformat()]} for u, d in (("75", 1), ("76", 0), ("71", 9))}
        self.assertEqual(e.rota(), ["75", "71", "76", "72", "73", "74"])
        self.assertEqual(e.pressing(), ["75", "76"])
        e.store.meta("glance:75", (now() - dt.timedelta(hours=2)).isoformat())
        self.assertEqual((e.pressing(), e.rota()[0]), (["76"], "76"))  # 两个小时前刚翻过
        e.cast.soon["88"] = {"names": ["新来的"], "days": [now().date().isoformat()]}  # 主页是程序自己认出来的，一样要翻
        self.assertEqual(e.pressing(), ["88", "76"])

    def test_a_quiet_group_on_stage_today_is_looked_at_again(self):
        """锁着的主页早上什么都没搜到：今天就演的一小时后再来，这两天要演的三小时，别的过一天。早先排到明天的，今天要演就当没翻过。"""
        e, t = engine(), now().replace(hour=9)
        e.homes.known, e.helping = {"甲团": "71", "乙团": "72", "丙团": "73"}, lambda args: True
        e.cast.soon = {u: {"names": ["x"], "days": [(t.date() + dt.timedelta(days=d)).isoformat()]} for u, d in (("71", 0), ("72", 1), ("73", 9))}
        wb = mock.Mock(profile=lambda u: {"name": "x"}, timeline=mock.Mock(side_effect=sources.Locked("要登录")), search=lambda w: [])
        with mock.patch("radar.engine.time.sleep"), mock.patch("radar.engine.now", return_value=t):
            for u in ("71", "72", "73"):
                e.glance(wb, u)
            self.assertEqual([e.store.meta(f"glance:{u}")[5:16] for u in ("71", "72", "73")], [f"{t + dt.timedelta(hours=h):%m-%dT%H:%M}" for h in (1, 3, 24)])
            self.assertEqual(e.pressing(), [])
            for u in ("71", "73"):
                e.store.meta(f"glance:{u}", (t + dt.timedelta(hours=20)).isoformat())
            self.assertEqual((e.pressing(), "73" in e.rota()), (["71"], False))

    def test_one_search_hears_many_groups(self):
        """这两天要演的团多的时候，按情报里常用的词搜：认识的团发的都听一遍，同一条只听一次；演出少的日子不带日期，慢慢搜。"""
        e, d = engine(), now().date() + dt.timedelta(days=1)
        e.homes.known = {f"团{i}": str(70 + i) for i in range(1, 13)}
        e.cast.soon = {str(70 + i): {"names": [f"团{i}"], "days": [d.isoformat()]} for i in range(1, 5)}
        self.assertEqual(e.nearby(), ["特典 演出"])
        e.helping = lambda args: True
        self.assertFalse([w for w in e.nearby() if "." in w])
        e.cast.soon = {str(70 + i): {"names": [f"团{i}"], "days": [d.isoformat()]} for i in range(1, 13)}
        words = e.nearby()
        self.assertIn(f"{d.month}.{d.day} 特典时间", words); self.assertIn("starlink偶像计划", words); self.assertFalse([w for w in words if "{" in w])
        ago = lambda m: (now() - dt.timedelta(minutes=m)).isoformat()
        e.store.meta("near-at", json.dumps({**{w: ago(8) for w in words}, words[3]: ago(20), words[0]: ago(2)}, ensure_ascii=False))
        self.assertEqual((e.nearby()[0], words[0] in e.nearby(), len(e.nearby())), (words[3], False, len(words) - 1))  # 最久没搜的先来，刚搜过的等一等
        e.helping = None
        self.assertEqual(e.nearby(), [words[3]])
        e.store.drop_meta(["near-at"])
        says = lambda i: post(text=f"{d.month}.{d.day} 某某公演\n演出时间:18:0{i}-18:20\n平特时间:19:00-20:00", author=f"团{i}", uid=str(70 + i) if i < 9 else "999", id=f"wb:{i}:0", bid=f"P{i}", url=f"https://weibo.com/{70 + i}/P{i}")
        wb = mock.Mock(); wb.search.return_value = [says(1), says(2), says(9)]
        with mock.patch("radar.engine.time.sleep"):
            self.assertEqual([e.overhear(wb, "平特时间"), e.overhear(wb, "平特时间")], [2, 0])
        self.assertEqual([bool(json.loads(e.store.meta(f"stand:{u}") or "{}").get(d.isoformat())) for u in ("71", "72", "999")], [True, True, False])

    def test_a_search_also_brings_hosts(self):
        """按常用的词搜到名单里主催刚发的场次：跟看主页一样收进来，不用等轮到她。"""
        e, d = engine(), now().date() + dt.timedelta(days=9)
        e.cfg["weibo"]["accounts"].append({"name": "某某企划", "uid": "801", "role": "主催"}); e.store.meta("seeded:uid:801", "1"); e.store.learn_groups(["甲团", "乙团"])
        says = post(text=f"【NEO Fes 3.0】\n{d.year}.{d.month}.{d.day}\n城市:武汉\n地点:元气幻界(汉街万达3F)\n入场:13:30 开演:13:40\n预售58 现场78\n出演团体(排名不分先后):\n@甲团_Official \n@乙团", author="某某企划", uid="801", id="wb:19:0", bid="Q9", url="https://weibo.com/801/Q9")
        other = {**says, "author": "路人", "uid": "802", "id": "wb:20:0", "bid": "Q8", "url": "https://weibo.com/802/Q8"}
        wb = mock.Mock(); wb.search.return_value = [other, says]
        with mock.patch("radar.engine.time.sleep"):
            e.overhear(wb, "特典 演出"); e.overhear(wb, "行程 特典")
        [x] = e.store.events(); self.assertEqual((x["date"], x["city"], x["lineup"], [s["url"] for s in x["sources"]]), (d.isoformat(), "武汉", ["甲团", "乙团"], ["https://weibo.com/801/Q9"]))

    def test_who_runs_the_show_she_goes_to(self):
        """团自己写了那天要去武汉，网页上没有那一场：拿她的账号名去搜，不在名单里的主办发的宣传帖就收进来；有了那一场就不再搜。"""
        e, d = engine(), now().date() + dt.timedelta(days=5); day = d.isoformat()
        e.homes.known = {"甲团": "71", "乙团": "72", "丙团": "73"}
        for u, n in (("71", "甲团_Official"), ("72", "乙团"), ("73", "丙团")):
            e.store.meta(f"trip:{u}", json.dumps({"name": n, "days": {day: ["武汉", None, "u", now().isoformat()]}}))
        e.store.meta("trip:74", json.dumps({"name": "丁团", "days": {(d + dt.timedelta(days=30)).isoformat(): ["武汉", None, "u", now().isoformat()]}}))
        self.assertEqual([u for u, _ in e.unplaced()], ["71", "72", "73", "74"])  # 那十天没有行程的丁团排在后面
        says = post(text=f"【NEO Fes 2.0】\n{d.year}.{d.month}.{d.day}\n地点:元气幻界(汉街万达3F)\n入场:13:30 开演:13:40\n预售58 现场78\n出演团体(排名不分先后):\n@甲团_Official \n@乙团", author="某某企划", uid="999", id="wb:9:0", bid="P9", url="https://weibo.com/999/P9", mentions=["甲团_Official", "乙团"])
        old = {**says, "id": "wb:8:0", "at": now() - dt.timedelta(days=80)}; e.store.learn_groups(["甲团", "乙团"])
        wb = mock.Mock(); wb.search.return_value = [old, says]
        with mock.patch("radar.engine.time.sleep"):
            e.ask_host(wb, *e.unplaced()[0])
        self.assertIn("甲团_Official ", wb.search.call_args.args[0])
        [x] = e.store.events(); self.assertEqual((x["date"], x["city"], x["start"], x["lineup"]), (day, "武汉", "13:40", ["甲团", "乙团"]))
        self.assertEqual([u for u, _ in e.unplaced()], ["73", "72", "74"])  # 甲团刚问过，乙团有着落了，不用急
        d2 = now().date() + dt.timedelta(days=33)  # 十几天前官宣的专场，早不在主页第一页了
        wb.search.return_value = [post(text=f"丁团四周年 one-man LIVE·初宣\n\n{d2.year}/{d2.month}/{d2.day}\n📍杭州某某演艺活动中心", author="丁团", uid="74", id="wb:7:0", bid="P7", url="https://weibo.com/74/P7", at=now() - dt.timedelta(days=12))]
        with mock.patch("radar.engine.time.sleep"):
            e.ask_host(wb, "74", "丁团")
        self.assertEqual([(x["title"], x["date"], x["city"]) for x in e.store.events() if x["date"] == d2.isoformat()], [("丁团四周年 one-man LIVE", d2.isoformat(), "杭州")])
        for u in ("72", "73"):
            e.store.meta(f"asked:{u}", now().isoformat())
        self.assertEqual(e.unplaced(), [])

    def test_the_hours_are_in_the_comments(self):
        """「特典时间:以此帖评论区公告为准」：她们在自己那条下面补了几点，放回那一行再听；下回没看到评论也不会丢。"""
        e, d = engine(), now().date() + dt.timedelta(days=1); e.homes.known = {"甲团": "71"}; e.cast.soon = {"71": {"names": ["甲团"], "days": [d.isoformat()]}}
        p = post(text=f"📅 {d:%Y年%m月%d日}\n某某公演\n出席成员:小红\n演出时间 :18:45-19:05\n特典时间 :以此帖评论区公告为准 \n演出服装 :黑系私服", author="甲团", uid="71", id="wb:1:0", url="https://weibo.com/71/P1", talk=2)
        wb = mock.Mock(); wb.timeline.return_value = [p]; wb.comments.return_value = [{"text": "特典时间:19:40-21:10(A区)", "at": now(), "links": [], "pics": []}, {"text": "票在这里", "at": now(), "links": [], "pics": []}]
        told = lambda: json.loads(e.store.meta("stand:71") or "{}").get(d.isoformat(), {}).get("v")
        with mock.patch("radar.engine.time.sleep"):
            e.glance(wb, "71"); self.assertEqual(told(), [[1180, 1270, "", "A区", 1125]])
            wb.comments.return_value = []; e.glance(wb, "71"); self.assertEqual(told(), [[1180, 1270, "", "A区", 1125]])

    def test_a_group_repeats_the_camera_rule(self):
        """团体转发自己那条官宣，补一句「本番最后一首歌&sp环节可以摄影」：记到那一场上，后说的盖过先说的；别人转的、说不准哪一场的不算。"""
        e, tomorrow = engine(), now().date() + dt.timedelta(days=1)
        day = f"{tomorrow.month} / {tomorrow.day}"
        first = post(text=f"【活动情报解禁】\n甲团 × 乙团 2Man Live\n{day}\nOP 18:30 / ST 19:00\n📍新世界树剧场 / 上海市黄浦区新世界城12楼\n⚠️本番环节禁止摄影录像录音\n⭕️Special Part摄影允许\n预售 ¥88", author="甲团_Official", uid="71", id="wb:1:0", at=now() - dt.timedelta(days=3))
        e.homes.known = {"甲团": "71", "乙团": "72"}
        e._take_posts(mock.Mock(), [first], "uid:71", lambda _: "主催")
        said = lambda who, uid, words, h: {**first, "via": who, "said": {"author": who, "uid": uid, "at": now() - dt.timedelta(hours=h), "text": words, "url": f"https://weibo.com/{uid}/r{h}"}}
        again = said("甲团_Official", "71", f"{tomorrow.month}.{tomorrow.day}就是2Man‼️ 📢:本番最后一首歌&sp环节可以摄影📷👌", 5)
        wb = mock.Mock(timeline=mock.Mock(return_value=[again, said("路人", "9", "本番全场可以摄影", 4)]))
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear"):
            e.glance(wb, "71")
        [got] = e.store.events()
        self.assertEqual(got["lens"]["v"], [[1, "本番最后一首歌、SP 环节可摄影"]])
        self.assertEqual(film(got, e.store), [[1, "本番最后一首歌、SP 环节可摄影"], [0, "本番其余环节禁止摄影、录像、录音"]])
        e.heed([said("甲团_Official", "71", "全场可以摄影", 9)])  # 更早说的不算
        self.assertEqual(e.store.events()[0]["lens"]["v"], [[1, "本番最后一首歌、SP 环节可摄影"]])

    def test_who_is_likely_to_post_next(self):
        """第 32 场这两天就要演、主催还没发：办过前几场的主催，主页多看几次。"""
        e, day = engine(), now().date()
        row = lambda n, d, *src: {"title": f"她吃了那朵花·{n}", "date": (day + dt.timedelta(days=d)).isoformat(), "city": "北京", "venue": "某剧场", "start": "14:00", "lineup": [], "prices": [], "sources": list(src)}
        host = {"kind": "主催", "author": "某事务所", "url": "https://weibo.com/77/abc", "at": now().isoformat(), "delay": 0}
        for r in (row("叁拾壹", -3, host), row("叁拾贰", 3, {"kind": "秀动", "author": "秀动", "url": "https://www.showstart.com/event/1", "at": now().isoformat(), "delay": 0})):
            e.store.upsert({k: v for k, v in r.items() if k != "sources"}, r["sources"][0])
        self.assertEqual(e.awaited(), {"77"})

    def test_long_posts_are_read_again_by_better_rules(self):
        """读法改进以后，以前听过的长帖再取一遍全文；一次最多取三条。"""
        e, n = engine(), iter(range(99))
        cut = [post(text=f"某团 {DAY.month}.{DAY.day} 广州 ...全文", long=True, author="某团_Official", uid="71", id=f"wb:{i}:0") for i in range(6)]
        wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": f"某团 {DAY.month}.{DAY.day} 广州 {next(n)}"}), timeline=lambda u: [dict(p) for p in cut])
        with mock.patch("radar.engine.time.sleep"):
            for version, want in ((1, 3), (1, 6), (1, 6), (2, 9), (2, 12)):
                with mock.patch("radar.engine.PARSER", version):
                    e.glance(wb, "71")
                self.assertEqual(wb.full_text.call_count, want, version)

    def test_a_locked_page_is_found_by_searching(self):
        """主页要登录才能看的团：按团名搜出她们自己的帖，一样听出席和行程；记住管用的搜法，不再去敲锁着的门。"""
        e, say = engine(), post(text=f"某团 本周行程\n{DAY.month}.{DAY.day} 出席成员:全员 ...全文", long=True, author="某团_Official", uid="72", id="wb:5:0")
        e.homes.known = {"某团mou": "72", "某团": "72"}
        wb = mock.Mock(profile=mock.Mock(return_value={"name": "某团_Official"}), full_text=lambda p: {**p, "text": "某团 本周行程\n出席成员:全员"}, timeline=mock.Mock(side_effect=sources.Locked("要登录")))
        wb.search.side_effect = lambda w: [say, {**say, "uid": "9", "id": "wb:6:0"}] if w == "某团_Official" else [{**say, "uid": "9", "id": "wb:7:0"}, {**say, "id": "wb:8:0", "at": now() - dt.timedelta(days=90)}]
        e.store.meta("glance:72", (now() + dt.timedelta(days=3)).isoformat())  # 早先的规矩：锁着的放三天
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear, mock.patch.object(e, "_days_ahead", return_value=["12.31"]):
            self.assertEqual((e.rota(), e.glance(wb, "72"), e.rota()), (["72"], 2, []))
            with mock.patch("radar.engine.now", return_value=now() + dt.timedelta(hours=4)):
                self.assertEqual((e.rota(), e.glance(wb, "72")), (["72"], 2))
        self.assertEqual([c.args[0] for c in wb.search.call_args_list], ["某团mou 特典", "某团mou", "某团_Official", "某团 特典时间", "某团mou 特典", "某团_Official", "某团mou 12.31"])  # 每回再换一个说法
        self.assertEqual((wb.timeline.call_count, wb.profile.call_count, {c.args[0]["id"] for c in hear.call_args_list}), (1, 1, {"wb:5:0"}))

    def test_the_host_swaps_a_group(self):
        """主催改了自己那条的名单：撤下的团去掉，新添的补上；只显示了半截的不算。"""
        s, src = Store(":memory:"), {"kind": "主催", "author": "某主办", "url": "https://weibo.com/1/A", "at": now().isoformat()}
        show = lambda *names: {"title": "某某Fes Vol.13", "date": DAY.isoformat(), "city": "广州", "start": "17:00", "venue": "甲馆", "lineup": [*names], "prices": [], "tags": []}
        s.upsert(show("甲团", "乙团", "丙团", "丁团"), src)
        s.upsert(show("戊团"), {**src, "kind": "团体", "author": "戊团", "url": "https://weibo.com/5/E"})
        line = lambda: s.events(hidden=True)[0]["lineup"]
        s.upsert(show("甲团", "乙团"), src)
        self.assertEqual(line()[:4], ["甲团", "乙团", "丙团", "丁团"])
        s.upsert(show("甲团", "乙团", "丙团", "丁团"), src)
        s.upsert(show("甲团", "己团", "丙团", "丁团"), src)
        self.assertEqual([n for n in line() if n != "戊团"], ["甲团", "丙团", "丁团", "己团"])
        self.assertEqual(len(s.events(hidden=True)), 1)

    def test_an_edited_post_behind_a_locked_page(self):
        """主页锁着的，搜到的一直是改之前的那一版：明天的行程写在哪条里，隔三小时打开原帖看一眼，帮手隔一小时。"""
        e, t = engine(), now()
        day, url = t.date() + dt.timedelta(days=1), "https://weibo.com/72/ABC"
        old = post(text=f"{day.month}.{day.day} 广州\n地址:????", author="某团_Official", uid="72", id="wb:5:0", url=url, secs=86400)
        new = {**old, "id": "wb:5:1", "at": t - dt.timedelta(hours=1), "text": f"{day.month}.{day.day} 广州 MAO Livehouse"}
        e.homes.known, e.cast.soon = {"某团": "72"}, {"72": {"names": ["某团"], "days": [day.isoformat()], "near": True, "at": ""}}
        wb = mock.Mock(profile=mock.Mock(return_value={"name": "某团_Official"}), timeline=mock.Mock(side_effect=sources.Locked("要登录")), search=lambda w: [dict(old)], original=mock.Mock(side_effect=lambda u: dict(new)))
        hall = lambda: json.loads(e.store.meta("trip:72"))["days"][day.isoformat()][1]
        got = []
        with mock.patch("radar.engine.time.sleep"):
            for h, helping in ((0, None), (1, None), (2, None), (5, None), (6.5, lambda x: True)):
                e.helping = helping
                with mock.patch("radar.engine.now", return_value=t + dt.timedelta(hours=h)):
                    e.glance(wb, "72")
                got.append((wb.original.call_count, hall()))
        self.assertEqual(got, [(0, None), (1, "MAO Livehouse"), (1, "MAO Livehouse"), (2, "MAO Livehouse"), (3, "MAO Livehouse")])

    def test_a_locked_page_on_the_day(self):
        """今天就演的，帮手隔半小时就打开一次原帖；明天的还是隔一小时。"""
        for ahead, want in ((0, [1, 2, 3]), (1, [1, 1, 2])):
            e, t = engine(), now().replace(hour=12)
            day, url = t.date() + dt.timedelta(days=ahead), "https://weibo.com/72/ABC"
            e.helping = lambda x: True
            e.store.meta("trip:72", json.dumps({"name": "某团_Official", "days": {day.isoformat(): ["广州", None, url, t.isoformat()]}}))
            e.store.meta("shut:72", (t + dt.timedelta(days=2)).isoformat())
            wb, got = mock.Mock(original=mock.Mock(return_value=None)), []
            with mock.patch("radar.engine.time.sleep"):
                for m in (0, 35, 70):
                    with mock.patch("radar.engine.now", return_value=t + dt.timedelta(minutes=m)):
                        e._reopen(wb, "72", [])
                    got.append(wb.original.call_count)
            self.assertEqual(got, want)

    def test_a_plan_pushed_off_the_first_page(self):
        """行程写在一条里，后来又发了十几条，那条不在主页第一页了：她们再改，也要打开原帖看得到；还在第一页的不用另外打开。"""
        e, t = engine(), now().replace(hour=12)
        e.helping = lambda x: True
        link = lambda n: f"https://weibo.com/72/{n}"
        on = lambda n: (t.date() + dt.timedelta(days=n)).isoformat()
        e.store.meta("trip:72", json.dumps({"name": "某团_Official", "days": {on(1): ["广州", None, link("PLAN"), t.isoformat()], on(6): ["广州", None, link("LATER"), t.isoformat()]}}))
        e.store.meta("stand:72", json.dumps({on(1): {"at": t.isoformat(), "v": [[1110, 1230, "", "", 1040]], "k": link("PLAN")}, on(2): {"at": t.isoformat(), "v": [], "k": "https://weibo.com/99/OTHER"}}))
        new = post(text="某团行程", author="某团_Official", uid="72", id="wb:7:9")
        wb, got = mock.Mock(original=mock.Mock(side_effect=lambda url: {**new, "url": url})), []
        for m, page in ((0, ["PLAN", "LATER"]), (5, ["A", "B"]), (35, ["A", "B"]), (70, ["A", "B"]), (400, ["A", "B"])):
            with mock.patch("radar.engine.time.sleep"), mock.patch("radar.engine.now", return_value=t + dt.timedelta(minutes=m)):
                back = e._reopen(wb, "72", [{**new, "url": link(x)} for x in page])
            got.append(([c.args[0][-5:].strip("/") for c in wb.original.call_args_list], len(back)))
            wb.original.reset_mock()
        self.assertEqual(got, [([], 2), (["PLAN", "LATER"], 4), ([], 2), (["PLAN"], 3), (["PLAN", "LATER"], 4)])

    def test_a_locked_page_under_another_spelling(self):
        """阵容上写「甲团100%」，账号叫「甲团百分百」：照账号的写法把几个说法也搜一遍，搜到的行程照听，记住管用的那个。"""
        e, say = engine(), post(text="甲团百分百 行程", author="甲团百分百-Official", uid="72", id="wb:5:0", secs=9 * 86400)
        e.homes.known = {"甲团100%": "72"}
        wb = mock.Mock(profile=mock.Mock(return_value={"name": "甲团百分百-Official"}), timeline=mock.Mock(side_effect=sources.Locked("要登录")))
        wb.search.side_effect = lambda w: [say] if w == "甲团百分百 行程" else []
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
            e.glance(wb, "72")
        self.assertEqual((e.store.meta("word:72"), [c.args[0]["id"] for c in hear.call_args_list]), ("甲团百分百 行程", ["wb:5:0"]))

    def test_a_source_post_is_heard_again(self):
        """早就收过的来源帖，当时还不认识成员：回头看原帖的时候再听一遍。"""
        e, wb = engine(), mock.Mock()
        self.show(e)
        for _ in range(2):
            wb.original.return_value = post(text="某团 行程", author="某团_Official", id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST")
            with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
                e.visit(wb, "https://weibo.com/1/HOST", "团体")
            self.assertEqual({c.args[0]["url"] for c in hear.call_args_list}, {"https://weibo.com/1/HOST"})

    def test_a_long_post_that_comes_back_cut_is_fetched_again(self):
        """轮流翻主页时没拿到全文的：下回再取，不拿半截的当名单听。"""
        e, cut = engine(), post(text=f"某团演出情报\n{DAY.year}.{DAY.month}.{DAY.day}\n地址:汉神购物广场 ...全文", long=True, author="某团_Official", uid="71", id="wb:9:0")
        wb = mock.Mock(full_text=mock.Mock(side_effect=[cut, {**cut, "text": "某团演出情报\n出席成员:全员"}]), timeline=lambda u: [cut])
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
            for _ in range(3):
                e.glance(wb, "71")
        self.assertEqual((wb.full_text.call_count, {c.args[0]["text"] for c in hear.call_args_list}), (2, {"某团演出情报\n出席成员:全员"}))

    def test_long_posts_of_a_followed_group_are_heard_again(self):
        """自动收录的团照主催那样看主页：早就看过的长帖，听法改进以后也取一遍全文再听，每版只取一次；关注流、搜索里碰到的不取。"""
        e, say = engine(), post(text="轰趴OFF会\n当天流程 ...全文", long=True, author="某团_Official", uid="71", id="wb:9:0")
        e.cast.soon = {"71": {"names": ["某团"], "days": [DAY.isoformat()], "near": True, "at": ""}}; e.store.is_new("wb:9:0"); e.store.meta("seeded:uid:71", "1")
        wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": "轰趴OFF会\n22:00 特典会"}))
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
            for channel, ear, want in (("following", 1, 0), ("uid:71", 1, 1), ("uid:71", 1, 1), ("uid:71", 2, 2)):
                with mock.patch("radar.engine.EAR", ear):
                    e._take_posts(wb, [dict(say)], channel, lambda _: "团体")
                self.assertEqual(wb.full_text.call_count, want, (channel, ear))
        self.assertEqual({c.args[0]["text"] for c in hear.call_args_list}, {"轰趴OFF会\n22:00 特典会"})

    def test_long_posts_of_the_coming_days_after_every_change(self):
        """四天内就要演的团，这一周发的长帖，听法每改进一次（EAR_AT）都再取一遍全文听；还早的、发了很久的，等大改版。"""
        for ahead, secs, want in ((2, 0, 2), (9, 0, 1), (2, 9 * 86400, 1)):
            for way in ("glance", "polled"):
                e, day = engine(), now().date() + dt.timedelta(days=ahead)
                say = post(text=f"某团 {day.month}.{day.day} 演出情报 ...全文", long=True, author="某团_Official", uid="71", id="wb:9:0", secs=secs)
                e.cast.soon = {"71": {"names": ["某团"], "days": [day.isoformat()], "near": True, "at": ""}}; e.store.meta("seeded:uid:71", "1")
                wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": f"某团 {day.month}.{day.day} 演出情报\n出席成员:全员"}), timeline=lambda u: [dict(say)])
                way == "polled" and e.store.is_new("wb:9:0")
                with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear"):
                    for ver in ("2026-12-30T10:00", "2026-12-30T10:00", "2026-12-30T20:00"):
                        with mock.patch("radar.engine.EAR_AT", ver):
                            e.glance(wb, "71") if way == "glance" else e._take_posts(wb, [dict(say)], "uid:71", lambda _: "团体")
                self.assertEqual(wb.full_text.call_count, want, (way, ahead, secs))

    def test_a_long_post_that_opens_with_frills(self):
        """长帖露出来的一段只有花边、招呼，日子和出席成员都在后面：近期要演的团一周内发的照取全文，隔得久的、近期没有演出的不取。"""
        for soon, days, want in ((True, 0, 1), (True, 9, 0), (False, 0, 0)):
            e, cut = engine(), post(text="⋆⋆┈┈⋆⋆\n你好!我是某团的演出情报播报小助手 ...全文", long=True, author="某团_Official", uid="71", id="wb:9:0", secs=days * 86400)
            e.cast.soon = {"71": {"names": ["某团"], "days": [DAY.isoformat()], "near": True, "at": ""}} if soon else {}
            wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": f"{DAY.year}.{DAY.month}.{DAY.day}\n出席人员:全员"}), timeline=lambda u: [dict(cut)])
            with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "hear") as hear:
                for _ in range(2):
                    e.glance(wb, "71")
            self.assertEqual((wb.full_text.call_count, any("全员" in c.args[0]["text"] for c in hear.call_args_list)), (want, bool(want)), (soon, days))

    def test_an_old_pinned_schedule_is_read_whole_once(self):
        """置顶的行程挂了一个多月、没显示全：翻主页时取一次全文，把后面的日子记下来；别的旧帖不取。"""
        e, day = engine(), now().date() + dt.timedelta(days=9)
        pin, old = (post(text="某团置顶 ...全文", long=True, author="某团_Official", uid="71", id=f"wb:{n}:3", secs=40 * 86400) for n in (9, 8))
        e.store.meta("top:71", "wb:9:3@2026-01-01#5")
        wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": f"某团置顶\n未来行程\n{day.month}.{day.day} 上海"}), timeline=lambda u: [pin, old])
        with mock.patch("radar.engine.time.sleep"):
            for _ in range(3):
                e.glance(wb, "71")
        self.assertEqual((wb.full_text.call_count, list(json.loads(e.store.meta("trip:71") or "{}").get("days", {}))), (1, [day.isoformat()]))

    def test_a_groups_schedule_leads_to_the_organizers_posts(self):
        """团体的行程里，「网页链接」就是主催的原帖：没收到过的去看，收到过的、说过的不再看。"""
        from radar.sources import Weibo
        self.assertEqual(Weibo.bid("5377087482888746"), "RwloEc7uG")
        e = engine()
        self.show(e)
        e.homes.known["某团"] = "77"
        d = now() + dt.timedelta(days=2)
        mid = lambda days: str((int(time.time()) - days * 86400 - 515483463) << 22)
        raw = f'<a href="https://weibo.com/4016828225/{mid(5)}">网页链接</a> <a href="https://weibo.com/77/{mid(3)}">网页链接</a> <a href="https://weibo.com/88/{mid(200)}">网页链接</a>'
        url = f"https://weibo.com/4016828225/{Weibo.bid(mid(5))}"
        plan = post(text=f"本周行程\n{d.month}月{d.day}日\n某某空间\n网页链接", raw=raw, uid="77", author="某团_Official", bid="PLAN")
        e.follow({**plan, "uid": "78", "author": "路人"})
        e.follow({**plan, "text": "周边通贩\n网页链接"})
        self.assertEqual(json.loads(e.store.meta("leads") or "[]"), [])
        for _ in range(2):
            e.follow(plan)
        self.assertEqual(json.loads(e.store.meta("leads")), [[url, "微博"]])
        self.assertIn((url, "微博"), [x[1:] for x in e.to_visit()])
        e.store.meta(f"visit:{url.rpartition('/')[2]}", now().isoformat())
        e.follow(plan)
        self.assertEqual(json.loads(e.store.meta("leads")), [])
        self.assertNotIn(url, [x[1] for x in e.to_visit()])

    def test_pictures_without_words_are_kept_for_later(self):
        """只写了「分享图片」的帖子，图留着读；写了字的、已经是场次的不用；团体行程里链接过去的，写了字也看。"""
        e = engine()
        pic = lambda k: k * 30
        e.loose(post(text="分享图片", bid="A", url="https://weibo.com/1/A", pics=[pic("a")]))
        e.loose(post(text="今天的合照来啦，谢谢大家冒着大雨过来看我们，下次再见", bid="B", url="https://weibo.com/1/B", pics=[pic("b")]))
        e.loose(post(text="今天的合照来啦，谢谢大家冒着大雨过来看我们，下次再见", bid="C", url="https://weibo.com/1/C", pics=[pic("c")]), True)
        e.loose(post(text="分享图片", bid="D", url="https://weibo.com/1/D", pics=[pic("d")], at=now() - dt.timedelta(days=8)))
        self.assertEqual(sorted(json.loads(e.store.meta("loose"))), [pic("a"), pic("c")])

    def test_the_time_before_it_changed_is_kept(self):
        e = engine()
        ev, day = self.show(e)
        text = TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d"))
        t = e.store.events()[0]["start"]
        new = f"{int(t[:2]) + 1:02d}{t[2:]}"
        self.assertNotIn("old", e.store.events()[0])
        for _ in range(2):  # 同一条帖子再读一遍，还是原来的
            e.ingest_post(post(text=text.replace(t, new).replace(t.lstrip("0"), new), bid="HOST", url="https://weibo.com/1/HOST"), "主催")
        self.assertEqual(e.store.events()[0]["old"]["start"], t)

    def test_a_group_that_cannot_come(self):
        """主催转发自己的官宣说「某团因不可抗力无法出席本场活动」。"""
        e = engine()
        ev, day = self.show(e)
        host, (a, b, c, *_) = "眠梦莉丝IDOLworks", ev["lineup"]
        orig = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), bid="HOST", url="https://weibo.com/1/HOST", via=host)
        say = lambda text, who=host, u="SAY", at=None: e.heed([{**orig, "said": {"author": who, "at": at or now(), "text": text, "url": f"https://weibo.com/9/{u}"}}])
        say(f"{a}成员小A因身体原因无法出席本场活动")
        say(f"{a}因不可抗力无法出席本场活动", "路人")
        self.assertNotIn("out", e.store.events()[0])
        say(f"很遗憾的告知各位，{a}因不可抗力无法出席本场活动，特此通知")
        say(f"很遗憾的告知各位，{a}因不可抗力无法出席本场活动，特此通知")
        self.assertEqual(e.store.events()[0]["out"], {a: "https://weibo.com/9/SAY"})
        (title, body, url, _), = e.sent
        self.assertTrue(title.startswith("阵容变更｜"))
        self.assertIn(f"{a} 取消出演", body)
        self.assertNotIn(f"{a}、", body)
        self.assertEqual(url, "https://weibo.com/9/SAY")
        say("因成员个人行程变化，我们无法出席本次演出，非常抱歉", f"{b}_Official", "OWN")  # 那个团自己说的
        self.assertEqual(list(e.store.events()[0]["out"]), [a, b])
        say(f"小A发烧了，成员们都很担心。因身体原因无法出席本场活动", f"{c}_Official", "ONE")
        say(f"非常抱歉因故无法出席演出，希望明年能有更多的机会见到大家！", f"路人甲", "NOT")
        self.assertEqual(list(e.store.events()[0]["out"]), [a, b])
        self.assertEqual(e.store.events()[0]["lineup"], ev["lineup"])  # 原来的阵容照旧存着，帖子重读一遍也不会又冒出来
        e.heed([post(text=f"{c}因故无法参加{day.month}.{day.day}的演出", at=now() - dt.timedelta(days=3), bid="Z", url="https://weibo.com/1/Z")])
        self.assertEqual((list(e.store.events()[0]["out"]), len(e.sent)), ([a, b, c], 2))  # 过了一天才看到的，记下来就好

    def test_a_group_that_misses_every_show_it_listed(self):
        """那个团自己写「本周的演出场次:」，下面一行一场，最后「很遗憾都无法出席」：列出来的那几天都记上。"""
        e = engine()
        ev, day = self.show(e)
        a, b, *_ = ev["lineup"]; late = day + dt.timedelta(days=1)
        e.heed([post(text=f"本周的演出场次:\n{day.month}.{day.day} {ev['title']}\n{late.month}.{late.day} 某某 Fes\n\n因突发情况,很遗憾都无法出席", bid="Z", author=f"{b}_Official", url="https://weibo.com/9/Z")])
        self.assertEqual(e.store.events()[0].get("out"), None)  # 「因突发情况」和「都无法出席」不在一行开头，说得不够清楚的先不动
        e.heed([post(text=f"本周的演出场次:\n{day.month}.{day.day} {ev['title']}\n{late.month}.{late.day} 某某 Fes\n\n很遗憾都无法出席", bid="Y", author=f"{b}_Official", url="https://weibo.com/9/Y")])
        self.assertEqual(e.store.events()[0]["out"], {b: "https://weibo.com/9/Y"})

    def test_which_show_the_group_left(self):
        e = engine()
        ev, day = self.show(e)
        e.ingest_post(post(id="wb:2", bid="H2", url="https://weibo.com/1/H2"), "主催")
        a = ev["lineup"][0]
        e.heed([post(text=f"{a}因故无法出席演出", bid="Z", url="https://weibo.com/1/Z")])
        self.assertFalse(any(x.get("out") for x in e.store.events()))  # 两场都有她们，没说是哪场
        e.heed([post(text=f"{a}因故无法出席{DAY.month}月{DAY.day}日的演出", bid="Z", url="https://weibo.com/1/Z")])
        self.assertEqual([bool(x.get("out")) for x in e.store.events()], [False, True])

    def test_the_group_itself_says_sorry(self):
        """官号转发主办的原帖，只写「非常抱歉因故无法出席演出」：没说是谁，就是整个团不来。"""
        e = engine()
        ev, day = self.show(e)
        a = ev["lineup"][0]
        orig = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), bid="HOST", url="https://weibo.com/1/HOST", via="眠梦莉丝IDOLworks")
        e.heed([{**orig, "said": {"author": f"{a}_official", "at": now(), "text": "非常抱歉因故无法出席演出，希望明年能有更多的机会更好的状态见到大家！", "url": "https://weibo.com/9/SAY"}}])
        self.assertEqual(e.store.events()[0].get("out"), {a: "https://weibo.com/9/SAY"})
        e = engine(); ev, day = self.show(e); wb = mock.Mock()  # 专门去看那条转发，读到的是原帖加她们自己的那句
        wb.original.return_value = {**orig, "echo": {"author": f"{a}_official", "uid": "9", "at": now(), "text": "非常抱歉因故无法出席演出，希望明年能有更多的机会见到大家！", "url": "https://weibo.com/9/SAY"}}
        e.visit(wb, "https://weibo.com/9/SAY", "团体")
        self.assertEqual(e.store.events()[0].get("out"), {a: "https://weibo.com/9/SAY"})

    def test_the_day_they_will_be_back(self):
        """「无法出席本场活动，只能3号再跟大家见面了」：来不了的是转发的这一场，3 号那场照样来；以前记反了的改回来。"""
        e = engine()
        ev, day = self.show(e)
        then = day + dt.timedelta(days=2)
        e.ingest_post(post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), then.strftime("%Y.%m.%d")), id="wb:2", bid="H2", url="https://weibo.com/1/H2"), "主催")
        a, u = ev["lineup"][0], "https://weibo.com/9/SAY"
        on = lambda d: next(x for x in e.store.events() if x["date"] == d.isoformat())
        e.store.patch(on(then)["id"], out={a: u})
        orig = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), bid="HOST", url="https://weibo.com/1/HOST", via="眠梦莉丝IDOLworks")
        e.heed([{**orig, "said": {"author": f"{a}_Official", "at": now(), "text": f"因多名成员个人行程原因，{a}将无法出席本场活动，只能{then.day}号再跟大家见面了 //@{a}_Official:新年第一场演出", "url": u}}])
        self.assertEqual((on(day).get("out"), on(then).get("out")), ({a: u}, None))

    def test_an_unclear_day_is_only_looked_at_again(self):
        e = engine()
        ev, day = self.show(e)
        next_, = e.ingest_post(post(id="wb:2", bid="H2", url="https://weibo.com/1/H2"), "主催")
        e.sent.clear()
        for b in ("HOST", "H2"):
            e.store.meta(f"visit:{b}", now().isoformat())
        e.heed([post(text="tt有调整，请注意", author=ev["lineup"][0], bid="S", url="https://weibo.com/9/S")])
        self.assertFalse(any(x.get("tt_note") for x in e.store.events()))
        self.assertEqual((e.sent, e.store.meta("visit:HOST"), e.store.meta("visit:H2")), ([], None, None))

    def test_late_shows_beside_many_leads(self):
        """要再看一遍的线索排了一长串，今明两天的场次也先看拖得最久的两场。"""
        e, leads = engine(), [((True, -1e9, (True, "9")), f"L{i}", "团体") for i in range(9)]
        old = [((True, -5.0), "A", "主催"), ((True, -3.0), "B", "主催"), ((True, -2.5), "C", "主催"), ((True, -1.2), "D", "主催")]
        for rows, want in (([((False, -1.5), "N", "主催"), *leads, *old], ["N", "A", "B", "L0", "L1", "L2", "L3"]), ([*leads, old[-1]], [f"L{i}" for i in range(7)]), (old, ["A", "B", "C", "D"])):
            with mock.patch.object(e, "to_visit", return_value=rows):
                self.assertEqual([f.args[1] for _, f in e.chores(mock.Mock(), set()) if getattr(f.func, "__name__", "") == "visit"], want)

    @mock.patch("radar.engine.LEADS", [])
    def test_ticket_link_in_the_comments(self):
        e = engine()
        ev, day = self.show(e)
        e.store.patch(ev["id"], ticket_url=None, shop=None)
        self.assertEqual([x[1:] for x in e.to_visit()], [("https://weibo.com/1/HOST", "主催")])
        card = "http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_110040168282250003911224"
        wb = mock.Mock()
        wb.original.return_value = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3, pics=["p1"])
        wb.comments.return_value = [{"text": "微博购直通车", "at": now(), "links": [card], "pics": ["q1"], "url": "https://weibo.com/1/HOST"}]
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, "https://weibo.com/1/HOST", "主催")
        x, = e.store.events()
        self.assertEqual((x["ticket_url"], x["shop"], [m[0] for m in x["sources"][0]["more"]]), (card, "微博购", ["q1"]))
        self.assertEqual([(t.split("｜")[0], u) for t, _, u, _ in e.sent], [("购票链接", "https://m.weibo.cn/feature/applinks/index?scheme=sinaweibo%3A%2F%2Fbrowser%3Furl%3Dhttps%253A%252F%252Fshop.sc.weibo.com%252Fh5%252Fgoods%252Findex%253Fiid%253D110040168282250003911224")])
        self.assertEqual(e.to_visit(), [])  # 刚看过
        e.more = [("https://weibo.com/1/HOST", "主催"), ("https://weibo.com/2/MORE", "主催")]
        self.assertEqual([x[1] for x in e.to_visit()], ["https://weibo.com/2/MORE"])  # 点名要看的，看一次
        e.more = [("https://weibo.com/71/SEAT", "团体")]; e.store.meta("visit:SEAT", "2026-12-20T10:00:00"); self.assertEqual(e.to_visit(), [])
        e.cast.soon = {"71": {"names": ["甲团"], "days": [now().date().isoformat()]}}
        self.assertEqual([x[1] for x in e.to_visit()], ["https://weibo.com/71/SEAT"])  # 听法改进以前看过，这几天又要演的，再看一遍
        with mock.patch("radar.engine.LEADS", [["https://weibo.com/71/SEAT", "团体"], ["https://weibo.com/9/NEW", "团体"]]), mock.patch("radar.engine.MEND", {"SEAT": {now().date().isoformat(): {}}}):
            e.more = []; e.to_visit(); e.store.meta("visit:SEAT", "2026-12-20T10:00:00")
            self.assertEqual([x[1] for x in e.to_visit()], ["https://weibo.com/9/NEW", "https://weibo.com/71/SEAT"])  # 从没看过的排在再看一遍的前面
        e.cast.soon["72"] = {"names": ["乙团"], "days": [(now().date() + dt.timedelta(days=1)).isoformat()]}
        with mock.patch("radar.engine.LEADS", [["https://weibo.com/72/A", "团体"], ["https://weibo.com/71/SEAT", "团体"]]):
            e.to_visit(); [e.store.meta(f"visit:{k}", "2026-12-20T10:00:00") for k in ("A", "SEAT")]
            self.assertEqual([x[1] for x in e.to_visit()], ["https://weibo.com/71/SEAT", "https://weibo.com/72/A"])  # 今天演的排在明天演的前面
        e.store.meta("visit:SEAT", now().isoformat()); self.assertEqual(e.to_visit(), []); e.cast.soon = {}
        e.store.meta("visit:LEAD", now().isoformat())  # 从别处顺路看过，那时候还读不懂；写进线索表，就照现在的读法再看一遍
        with mock.patch("radar.engine.LEADS", [["https://weibo.com/9/LEAD", "主催"]]):
            self.assertEqual([x[1] for x in e.to_visit()], ["https://weibo.com/9/LEAD"])
            e.store.meta("visit:LEAD", now().isoformat()); self.assertEqual(e.to_visit(), [])
        for mark in "ab":  # 读法又改好了：换个记号，再看一遍，只看一遍
            with mock.patch("radar.engine.LEADS", [["https://weibo.com/9/LEAD", "主催", mark]]):
                self.assertEqual([x[1:] for x in e.to_visit()], [("https://weibo.com/9/LEAD", "主催")], mark)
                e.store.meta("visit:LEAD", now().isoformat()); self.assertEqual(e.to_visit(), [])
        wb.comments.side_effect = sources.Blocked("HTTP 432")
        with mock.patch("radar.engine.time.sleep"), self.assertLogs("radar"):
            e.visit(wb, "https://weibo.com/1/HOST", "主催")
            e.visit(wb, "https://weibo.com/1/HOST", "主催")
        self.assertEqual(wb.comments.call_count, 2)  # 评论被拦就歇一小时，原帖照看

    def test_homepages_can_wait(self):
        e = engine()
        self.show(e)
        wb = mock.Mock()
        wb.users.side_effect = sources.Blocked("HTTP 432")
        k = e.homes.due()[0]
        with mock.patch("radar.engine.time.sleep"):
            self.assertEqual([e.find_home(wb, k), e.find_home(wb, k)], [0, 0])
        self.assertEqual((wb.users.call_count, e.sent, k in e.homes.due()), (1, [], True))

    def test_one_group_read_wrong_does_not_stop_the_others(self):
        e = engine()
        with mock.patch("radar.engine.time.sleep"), mock.patch.object(e.cast, "do", side_effect=[KeyError(""), 3, sources.Blocked("HTTP 432"), 3]) as do:
            with self.assertLogs("radar", "WARNING"):
                self.assertEqual(e.find_cast(None, "ear", "1"), 0)
            self.assertEqual([e.find_cast(None, "ear", x) for x in "234"], [3, 0, 0])  # 被拦了才歇一个小时
        self.assertEqual(do.call_count, 3)

    def test_links_for_several_days(self):
        e = engine()
        d1, d2 = (now() + dt.timedelta(days=n) for n in (3, 4))
        rows = [{**e.store.upsert({**{k: [] for k in ("prices", "lineup", "tags")}, "title": "双日场", "date": f"{d:%Y-%m-%d}", "day": None, "city": "上海", "venue": None, "start": None, "open": None, "end": None}, {"kind": "主催", "author": "甲", "url": f"u{i}"})[2]} for i, d in enumerate((d1, d2))]
        a, b = "https://k.youshop10.com/a", "https://k.youshop10.com/b"
        e._sell(rows, {b: f"{d2.month}.{d2.day} 的票", a: f"{d1.month}.{d1.day} 的票"}, {"kind": "主催", "url": "u0"}, {b})
        self.assertEqual([x["ticket_url"] for x in e.store.events()], [a, b])
        self.assertEqual([u for _, _, u, _ in e.sent], [b])

    def test_a_post_we_failed_to_read_is_read_again(self):
        """早就看过、当时没认出是演出的帖：点名再去看一次，就照新的读法收进来。"""
        e = engine()
        wb, url = mock.Mock(), "https://weibo.com/1/HOST"
        wb.original.return_value = p = post(id="wb:1:0", bid="HOST", url=url)
        wb.comments.return_value = []
        e.store.meta("seeded:visit", "1")
        self.assertTrue(e.store.is_new(p["id"]))
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, url, "主催")
            self.assertEqual(len(rows := e.store.events()), 1)
            e.visit(wb, url, "主催")
        self.assertEqual([x["id"] for x in e.store.events()], [x["id"] for x in rows])

    def test_an_old_link_goes_on_the_page_quietly(self):
        e = engine()
        ev, day = self.show(e)
        e.store.patch(ev["id"], ticket_url=None, shop=None)
        link, wb = "https://wap.showstart.com/pages/activity/detail/detail?activityId=319119", mock.Mock()
        wb.original.return_value = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3, secs=4 * 86400)
        wb.comments.return_value = [{"text": "票务链接", "at": now() - dt.timedelta(days=3), "links": [link], "pics": [], "url": "https://weibo.com/1/HOST"}]
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, "https://weibo.com/1/HOST", "主催")
        self.assertEqual((e.store.events()[0]["ticket_url"], e.sent), (link, []))

    def test_a_group_goes_to_a_convention(self):
        """团体在自己主页说要去漫展：阵容里至少有她们。"""
        e = engine()
        e.homes.known["某某团"] = "77"
        text = f"某某团的第一次见面✨\n逛郑州平行线动漫展\n📆{DAY.year}.{DAY.month}.{DAY.day}📍郑州·中原国际会展中心 🕙10:00\n🎫B站 💰75 早鸟39 现场88\n*我团演出时间待定"
        e.herald(mock.Mock(), [post(text=text, author="某某团_official", uid="77", id="wb:6:0")])
        [x] = e.store.events()
        self.assertEqual((x["title"], x["lineup"], x["venue"]), ("郑州平行线动漫展", ["某某团"], "郑州·中原国际会展中心"))

    def test_a_group_joins_the_convention_we_have(self):
        """漫展主办只写了一个团，另一个团在自己的行程里写着也去：算上她。别的城市的、不去了的，不算。"""
        d, both, one = DAY, ["甲团Alpha", "某某团"], ["甲团Alpha"]
        for line, want in (("40th郑州平行线漫展\n地点:中原会展中心二层4号馆\n参与成员:全员\n演出时间:13:00-13:20", both), ("???", one), ("平行线动漫嘉年华SP", both), ("武汉平行线漫展", one), ("平行线漫展因故无法参加", one), ("曲线漫展", one),
                           (" 平行线 【郑州】", both), (" 郑州平行线💛🤍", both), ("(五)郑州元旦平行线", both), (" 平行线 【武汉】", one), (" 郑州 某某咖啡", one)):  # 行程里只写简称的，日期和名字写在一行
            e = engine(); e.homes.known["某某团"] = "77"
            e.store.upsert({"title": "平行线动漫游戏嘉年华·郑州站 地下偶像", "day": None, "date": d.isoformat(), "city": "郑州", "start": "10:00", "open": None, "end": None, "venue": "郑州中原会展中心 互动舞台", "prices": [], "lineup": ["甲团Alpha"], "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None, "tags": [], "detail_url": None},
                           {"kind": "主催", "author": "平行线动漫游戏嘉年华", "url": "https://weibo.com/9/A", "at": now().isoformat(), "delay": 0})
            next_day = d + dt.timedelta(days=1)
            say = post(text=f"近期行程\n{d.month}.{d.day}{line if line[0] in ' (' else chr(10) + line}\n{next_day.month}.{next_day.day}\n???", author="某某团_official", uid="77", id="wb:6:0", url="https://weibo.com/77/B")
            for _ in range(2):  # 同一条听两遍也只算一回
                e._listen(mock.Mock(), "77", [dict(say)])
                e.converge()
                self.assertEqual([(x["title"], x["lineup"]) for x in e.store.events() if x["date"] == d.isoformat() and not x.get("plan")], [("平行线动漫游戏嘉年华·郑州站 地下偶像", want)], repr(line))

    def test_she_goes_on_the_other_day(self):
        """早先把写在「时间:1月2日」上面的漫展名字算到前一天去了：重听时从前一天的阵容里拿掉。"""
        d, rule = DAY, "•················· ⭑·················•"
        after, url = d + dt.timedelta(days=1), "https://weibo.com/77/B"
        e = engine(); e.homes.known["某某团"] = "77"
        for i, x in enumerate((d, after)):
            e.store.upsert({"title": "平行线动漫游戏嘉年华·郑州站 地下偶像", "day": None, "date": x.isoformat(), "city": "郑州", "start": "10:00", "open": None, "end": None, "venue": "郑州中原会展中心 互动舞台", "prices": [], "lineup": ["甲团Alpha"], "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None, "tags": [], "detail_url": None},
                           {"kind": "主催", "author": "平行线动漫游戏嘉年华", "url": f"https://weibo.com/9/A{i}", "at": now().isoformat(), "delay": 0})
        at = lambda x: next(e_ for e_ in e.store.events() if e_["date"] == x.isoformat() and not e_.get("plan"))
        e.store.patch(at(d)["id"], came={"某某团": url}, lineup=["甲团Alpha", "某某团"])
        e._at_fair(post(text=f"本周行程\n【某某生日SP】\n时间:{d.month}月{d.day}日\n地点:郑州某某馆\n{rule}\n平行线漫展\n时间:{after.month}月{after.day}日\n地点:中原会展中心\n{rule}", author="某某团_official", uid="77", id="wb:6:0", url=url))
        self.assertEqual([at(x)["lineup"] for x in (d, after)], [["甲团Alpha"], ["甲团Alpha", "某某团"]])

    def test_a_long_post_heard_before_the_crew_was_known(self):
        """听那条长帖的时候还没查到成员，名单记不下来；成员查到以后，同一条再取一次全文听一遍。"""
        d, wb = DAY, mock.Mock()
        e = engine(); e.homes.known["某某团"] = "77"; e.cast.soon = {"77": {"names": ["某某团"], "days": [d.isoformat()], "near": True, "at": ""}}
        full = f"情报\n{d.month}.{d.day}\n出席成员:❤️💙\n某某剧场"
        wb.full_text.side_effect = lambda p: {**p, "text": full, "long": False}
        say = lambda: e._listen(wb, "77", [post(text=full[:12] + " ...全文", long=True, author="某某团_official", uid="77", id="wb:6:0", url="https://weibo.com/77/B")])
        with mock.patch("radar.engine.time.sleep"):
            say(), say()
            self.assertEqual((wb.full_text.call_count, e.cast._load("seat:77")), (1, {}))
            crew = [{"u": "1", "a": "莫莫_某某团", "n": "莫莫", "r": "", "c": "红", "p": "x"}, {"u": "2", "a": "琉璃_某某团", "n": "琉璃", "r": "", "c": "蓝", "p": "x"}]
            with mock.patch.object(e.cast, "crew", return_value=crew):
                say(), say()
        self.assertEqual((wb.full_text.call_count, e.cast._load("seat:77")[d.isoformat()]["dots"]), (2, ["❤", "💙"]))

    def test_a_group_names_the_show_she_is_in(self):
        """「『2026某某线文化年会』/ 出席成员… / 汇报时间…」：主办没列全阵容，团自己的情报写着这一场的全名，算上她。"""
        d, both, one = DAY, ["甲团Alpha", "某某团"], ["甲团Alpha"]
        day, on = f"{d.month}月{d.day}日", "\n出席成员:全员\n汇报时间:18:10-18:25"
        for text, twin, want in ((f"情报\n『2026某某线文化年会』\n时间:{day}\n地点:水墩北路1号{on}", False, both), (f"❗本周末严肃出席[2026某某线文化年会]❗{on}\n汇报地点:水墩北路1号首章新所3号楼", False, both),
                                 (f"『2026某某线文化年会』\n时间:{day}{on}", True, one),  # 同名的有两场，分不清
                                 (f"『2026某某线文化年会Vol.2』\n时间:{day}{on}", False, one), ("『2026某某线文化年会』\n时间:1月30日" + on, False, one),
                                 (f"{day}\n预祝『2026某某线文化年会』圆满成功", False, one), ("『2026某某线文化年会』好期待", False, one)):
            e = engine(); e.homes.known["某某团"] = "77"
            show = {"title": "2026某某线文化年会", "day": None, "date": d.isoformat(), "city": "杭州", "start": "17:30", "open": None, "end": None, "venue": "首章新所", "prices": [], "lineup": one, "status": None, "tags": []}
            src = {"kind": "主催", "author": "某某线文化", "url": "https://weibo.com/9/A", "at": now().isoformat(), "delay": 0}
            e.store.upsert(show, src)
            if twin:
                e.store.upsert({**show, "date": (d + dt.timedelta(days=1)).isoformat()}, {**src, "url": "https://weibo.com/9/B"})
            for _ in range(2):  # 同一条听两遍也只算一回
                e._listen(mock.Mock(), "77", [post(text=text, author="某某团_official", uid="77", id="wb:6:0", url="https://weibo.com/77/B")])
                e.converge()
                self.assertEqual([x["lineup"] for x in e.store.events() if x["date"] == d.isoformat() and not x.get("plan")], [want], repr(text))

    def test_a_free_open_rehearsal(self):
        """自己办的「公开排练」：不收门票，写明了几点在哪，也是一场。只说了哪天的不收。"""
        text = f"【公排公告/无料入场】\n某某团公开排练企划 vol.3\n📅 举办日期:{DAY.year}年{DAY.month}月{DAY.day}日%s\n📍 活动地址:朝阳区北投购物公园银塔之约斜对面\n出演成员:@小葵Aoi-某某团\n本场免费,北京地铁北土城站B口出站"
        for hours, n in (("(11:00-17:20)", 1), ("", 0)):
            e = engine(); e.homes.known["某某团"] = "77"
            e.herald(mock.Mock(), [post(text=text % hours, author="某某团", uid="77", id="wb:6:0")])
            self.assertEqual([(x["title"], x["start"], x["city"]) for x in e.store.events()], [("某某团公开排练企划 vol.3", "11:00", "北京")] * n)

    def test_a_free_roadshow(self):
        """自己在商场办的「路演」：不收门票，写明了几点在哪，也是一场。名字前面粘着的日子去掉；只说了哪天的、路演大赛不收。"""
        text = f"新地图点亮!印象城我们来啦!\n❄️{DAY.month}.{DAY.day}某某团ALPHA新年路演%s❄️\n携手某某城 无料%s开启 新年歌单惊喜🦋\n🧭地点:北京某某城1楼(1号门进)\n%s{DAY.year}.{DAY.month}.{DAY.day}这一天也要在一起!"
        for (a, b, c), n in ((("", "路演", "🕐时间:20:30-21:10\n"), 1), (("", "路演", ""), 0), (("大赛", "观赛", "🕐时间:20:30-21:10\n"), 0)):
            e = engine(); e.homes.known["某某团alpha"] = "77"
            e.herald(mock.Mock(), [post(text=text % (a, b, c), author="某某团ALPHA", uid="77", id="wb:6:0")])
            self.assertEqual([(x["title"], x["start"], x["end"], x["city"], x["tags"], x["lineup"]) for x in e.store.events()], [("某某团ALPHA新年路演", "20:30", "21:10", "北京", ["免费"], ["某某团ALPHA"])] * n, (a, c))

    def test_a_trip_to_japan(self):
        """「JADX首次日本远征解禁」：别家在东京办的，她们去。以前按团的常驻城市猜过「上海」的，重读时改过来。"""
        text = f"【甲团首次日本远征解禁】\n「某某 大忘年会」\n🕐 {DAY.year}/{DAY.month}/{DAY.day}\n📍 吉祥寺SEATA\n⏰ OPEN23:30 / START23:45\n🎫 VIP ¥5,000 一般 ¥1,000"
        e = engine(); e.homes.known["甲团"] = "77"; p = post(text=text, author="甲团", uid="77", id="wb:6:0", url="https://weibo.com/77/JP")
        e.herald(mock.Mock(), [p]); [x] = e.store.events()
        self.assertEqual((x["city"], x["venue"], x["lineup"], x["prices"][0]), ("日本", "吉祥寺SEATA", ["甲团"], {"name": "VIP票", "price": 5000, "cur": "日元"}))
        e.store.patch(x["id"], city=None, prices=[]); x = e.store.events()[0]; e._reread(p, x, x["sources"][0])
        self.assertEqual([(x["city"], len(x["prices"])) for x in e.store.events()], [("日本", 2)])

    def test_more_ways_to_search(self):
        """主页锁着的团：每回换一个说法搜，只搜团名的隔几回就有一次。"""
        e, asked = engine(), []
        for _ in range(24):
            e._other_words([], "77", "甲团", {"甲团 特典"}, lambda w: asked.append(w) or [])
        self.assertEqual((asked[0], asked.count("甲团") >= 2, {"甲团 解禁", "甲团 远征", "甲团 门票", "甲团 行程"} <= set(asked)), ("甲团", True, True))

    def test_a_locked_page_two_days_before(self):
        """这两天就要演的团，主页锁着：「物贩时间」那条带着「特典」搜不到，每回都把团名本身也搜一遍，隔一个钟头再来，今天就演的隔半个；不急的照旧一种一种换着搜，隔两个钟头。"""
        week = post(text=f"【本周行程】\n{DAY.month}.{DAY.day} 某某剧场\n出演时间:15:45-16:00\n物贩时间:16:15-17:45", author="甲团", uid="77", id="wb:9:0", url="https://weibo.com/77/W")
        for n, words, minutes in ((0, ["甲团 特典", "甲团"], 30), (1, ["甲团 特典", "甲团"], 60), (9, ["甲团 特典"], 120)):
            e, later = engine(), []; e.homes.known["甲团"] = "77"; e.store.meta("words:77", "3"); e.store.meta("shut:77", (now() + dt.timedelta(days=1)).isoformat())
            e.cast.soon = {"77": {"names": ["甲团"], "days": [(now().date() + dt.timedelta(days=n)).isoformat()]}}
            wb = mock.Mock(); wb.search.side_effect = lambda w: [week] if w == "甲团" else [post(text="甲团特典规则", author="甲团", uid="77", id="wb:8:0", url="https://weibo.com/77/R")] if "特典" in w else []
            with mock.patch("radar.engine.time.sleep"):
                got = e._home_posts(wb, "77", lambda **k: later.append(k))
            asked = [c.args[0] for c in wb.search.call_args_list]
            self.assertEqual((asked[:-1], later, "wb:9:0" in {p["id"] for p in got}), (words, [{"minutes": minutes}], n < 2))

    def test_searching_by_the_day(self):
        """「【近期演出】12.31成都 1.1成都」：置顶帖里只有日子和城市，隔一回按「甲团 12.31」搜。搜到的长帖摘要里看不见日子，也取全文。"""
        e, asked = engine(), []
        with mock.patch("radar.engine.now", return_value=dt.datetime(2026, 12, 30, 14, 0)):
            self.assertEqual(e._days_ahead("77"), ["12.31", "1.1", "1.2"])
            e.cast.soon = {"77": {"names": ["甲团"], "days": ["2026-12-30", "2027-02-01"]}}
            self.assertEqual(e._days_ahead("77"), ["12.30", "12.31", "1.1"])
            for _ in range(4):
                e._other_words([], "77", "甲团", {"甲团 特典"}, lambda w: asked.append(w) or [])
            self.assertEqual(asked, ["甲团 演出", "甲团 12.30", "甲团", "甲团 出席成员"])  # 今天就要演：先搜情报多半会写的那几个
            e.cast.soon["77"]["days"] = ["2027-01-04"]; e.store.meta("words:77", "0"); asked.clear()
            for _ in range(6):
                e._other_words([], "77", "甲团", {"甲团 特典"}, lambda w: asked.append(w) or [])
        self.assertEqual(asked[1::2], ["甲团 12.31", "甲团 1.1", "甲团 1.2"])
        e.cast.soon, day = {}, now().date() + dt.timedelta(days=2)
        p = post(text="来自某地的地下偶像团体 ...全文", author="甲团", uid="77", id="wb:8:0", long=True, secs=9 * 86400)
        wb = mock.Mock(full_text=mock.Mock(side_effect=lambda p: {**p, "text": f"来自某地的地下偶像团体\n【近期演出】\n{day.month}.{day.day}成都\n{(day + dt.timedelta(days=1)).month}.{(day + dt.timedelta(days=1)).day}成都"}))
        with mock.patch("radar.engine.time.sleep"):
            e._listen(wb, "77", _by_day("甲团 特典", [p])); self.assertEqual(wb.full_text.call_count, 0)
            e._listen(wb, "77", _by_day("甲团 12.31", [p]))
        self.assertEqual({k: v[0] for k, v in json.loads(e.store.meta("trip:77"))["days"].items()}, {day.isoformat(): "成都", (day + dt.timedelta(days=1)).isoformat(): "成都"})

    def test_an_old_post_is_heard_again(self):
        """回头读一条早就看过的行程：不当新帖，特典时间照新的读法再记一遍。"""
        e, wb = engine(), mock.Mock(); url = "https://weibo.com/77/SEEN"
        p = post(text=f"甲团\n{DAY.month}.{DAY.day} 某某社\n演出时间:15:00-15:20\n特典时间:15:40-17:10", author="甲团", uid="77", id="wb:7:0", bid="SEEN", url=url)
        wb.original.return_value, e.cast.soon = p, {"77": {"names": ["甲团"], "days": [DAY.isoformat()]}}
        e.store.is_new(p["id"])
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, url, "团体")
        self.assertEqual(json.loads(e.store.meta("stand:77"))[DAY.isoformat()]["v"], [[940, 1030, "", "", 900]])

    def test_half_of_the_name(self):
        """「时隙TIMESLOT」：正文里只写「时隙」，搜全名找不到那条「特殊项目启动」。只有一种文字的名字不拆。"""
        self.assertEqual(_half("时隙TIMESLOT"), ["时隙 特典时间", "时隙 出席成员"])
        self.assertEqual([_half(n) for n in ("幻夢", "Aunova", "星JQ", "Re:Comi!")], [[]] * 4)
        e, asked = engine(), []
        for _ in range(6):
            e._other_words([], "77", "时隙TIMESLOT", {"时隙TIMESLOT 特典"}, lambda w: asked.append(w) or [])
        self.assertEqual(asked[:5:2], ["时隙 特典时间", "时隙 出席成员", "时隙TIMESLOT"])

    def test_the_time_everybody_shares(self):
        """「特典时间:16:30-18:00 统一后特」跟着那条原帖存，场次本身不多一个字段；原帖改掉了就跟着没有。"""
        text = f"某某祭\n演出时间:{DAY.year}.{DAY.month}.{DAY.day} 14:00-16:30\n演出地点:杭州某某城1F中庭2号厅\n特典时间:%s\n特典地点:某某城1F中庭2号厅舞台旁\n14:00-14:20 甲团\n14:20-14:35 乙团\n16:05-16:30 丙团"
        e = engine(); p = post(text=text % "16:30-18:00\n统一后特"); e.ingest_post(p, "主催"); [x] = e.store.events()
        self.assertEqual((x["sources"][0]["uni"], "uni" in x), ([990, 1080, "某某城1F中庭2号厅舞台旁"], False))
        e._reread({**p, "text": text % "平特/终特均可"}, x, x["sources"][0]); self.assertNotIn("uni", e.store.events()[0]["sources"][0])

    def test_a_groups_own_off_party(self):
        """名单以外的团自己办的 OFF会：有名字、有完整的日子就收，城市场地没写就留空。去别家的、顺口一提的不收。"""
        text = "#心電SiGNAL[超话]# \n【毕业限定OFF会】\n%s\n（具体时间地点将另行告知）\n\n凭积分卡报名参加OFF会：\n持有30积分起，免费入场并赠送五寸团切拍立得1张\n持有20积分起，入场费用18元/人\n不足20积分的，入场费用58元/人\n\n入场券购买：http://t.cn/AXQkJ9eu"
        whole = f"{DAY.year}年{DAY.month}月{DAY.day}日 晚间"

        def hear(words):
            e = engine()
            e.homes.known["心電SiGNAL"] = "77"
            e.herald(mock.Mock(), [post(text=words, author="心電SiGNAL_Official", uid="77", id="wb:6:0")])
            return [(x["date"], x["title"], x["lineup"], x["city"], x["venue"], x["day"], len(x["prices"]), x["ticket_hint"]) for x in e.store.events()]
        want = [(DAY.isoformat(), "心電SiGNAL 毕业限定OFF会", ["心電SiGNAL"], None, None, "晚间", 2, "凭积分卡报名，30积分起免费")]
        self.assertEqual(hear(text % whole), want)
        for other in (text % f"{DAY.month}.{DAY.day} 晚间", text.replace("【毕业限定OFF会】", "【关于OFF会的说明】") % whole, text % whole + "\n我团18:00登台", text % whole + "\n特典时间：19:00-20:00", text % whole + "\n主办：某某文化", text % whole + "\n地点：B站直播间"):
            self.assertEqual(hear(other), [], other)
        fair = f"某某动漫展 声优见面会\n{DAY:%Y年%m月%d日} 14:00\n地点：广州某某会展中心\n票价60元"
        self.assertEqual([x[1] for x in hear(fair)], ["某某动漫展 声优见面会"])  # 漫展的节目，前面不写她们的团名

    def test_an_off_party_of_two_groups(self):
        """「ReNus × 云梦 Special off会」：名字里认得出的团都在；写着自己是主办的见面会，来的是哪几个团等公布。"""
        known = {"云梦": "云梦CloudDream", "ReNus": "ReNus"}.get
        self.assertEqual(own_bill("", "ReNus", "ReNus × 云梦 Special off会", known), (["ReNus", "云梦CloudDream"], "ReNus × 云梦 Special off会"))
        self.assertEqual(own_bill("", "ReNus", "ReNus & 圣诞派对 off会", known), (["ReNus"], "ReNus & 圣诞派对 off会"))
        e = engine()
        x, = self.again(e, f"{DAY:%Y.%m.%d}杭州 | 地下偶像粉丝见面会\n\n时间：{DAY:%Y.%m.%d}（周日）12:00-21:00\n地点：杭州市萧山区某某棋牌\n预售票78元/人\n\n主办：\n眩晕症Megrims", "")
        self.assertEqual((x["title"], x["lineup"]), ("地下偶像粉丝见面会", []))

    def test_an_organizer_shares_a_groups_own_show(self):
        """主催转发了名单以外的团说自己专场的帖子：算那个团自己说的，阵容就是她们。"""
        e = engine()
        e.homes.known["某某团"] = "77"
        text = f"【转+关】抽两位\n🃏活动预告🃏\n🤡琦琦生诞Special Bandset 某某团 Oneman Live🤡\n📍{DAY.year}年{DAY.month}月{DAY.day}日(午场)in上海·MAO Livehouse"
        e._take_posts(mock.Mock(), [post(text=text, author="某某团_official", uid="77", id="wb:5:0", via="某主催", said={"author": "某主催", "uid": "1", "text": "转发微博", "at": now(), "url": "https://weibo.com/1/X"})], "u1", e.role_of)
        [x] = e.store.events()
        self.assertEqual((x["date"], x["lineup"], x["venue"], x["sources"][0]["kind"]), (DAY.isoformat(), ["某某团"], "上海·MAO Livehouse", "团体"))

    def test_the_ticket_code_is_a_picture_in_the_comments(self):
        """「🔗见评论区」，评论里只有一张小程序码：页面写明去哪里扫，后来贴了链接就换成链接。"""
        for more, words, want in (("\n🔗见评论区", "今晚十点开", SCAN), ("", "门票⬇️", SCAN), ("", "今晚十点开", None), ("\n🔗见评论区", "时间表 1月30日", None),
                                 ("", "来咯来咯上票咯", SCAN), ("", "票来了!", SCAN), ("", "已开票", SCAN), ("", "出票一张,原价转让", None), ("", "帮朋友求票", None), ("", "明晚8点开票", None), ("", "上票价格表", None), ("", "票务🔗", SCAN), ("", "開票啦", SCAN),
                                 ("", "周六开票", None), ("", "停止售票", None), ("", "票务问题加群", None), ("", "有人出票吗", None), ("", "暂未开票", None), ("", "已开票价", None)):
            e = engine()
            ev, day = self.show(e)
            e.store.patch(ev["id"], ticket_url=None, shop=None, ticket_hint=None)
            text, wb = TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")) + more, mock.Mock()
            wb.original.return_value = post(text=text, id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3, secs=4 * 86400)
            says = {"text": words, "at": now(), "links": [], "pics": ["q1"], "url": "https://weibo.com/1/HOST"}
            wb.comments.return_value = [says]
            with mock.patch("radar.engine.time.sleep"):
                e.visit(wb, "https://weibo.com/1/HOST", "主催")
                self.assertEqual((e.store.events()[0]["ticket_hint"], [x for x in e.sent if not x[0].startswith("开票时间")]), (want, []), words)
                self.assertEqual(len(e.sent), words == "明晚8点开票")
                if want:
                    wb.comments.return_value = [says, {**says, "text": "门票 网页链接", "links": ["https://k.youshop10.com/a"], "pics": []}]
                    e.visit(wb, "https://weibo.com/1/HOST", "主催")
                    self.assertEqual([e.store.events()[0][k] for k in ("ticket_hint", "ticket_url")], [None, "https://k.youshop10.com/a"])

    def test_the_sale_hour_is_in_the_comments(self):
        """帖子里没写几点开票，发帖人在评论里补了「晚上22:00开票」「12月30日20:00开票」：没写日期的就是发的那天，已经过了的不算；只说摄影票的不算。"""
        at = now().replace(hour=9, minute=0, second=0, microsecond=0); d = (at + dt.timedelta(days=1)).date()
        for words, want in (("晚上22:00开票@某某 辛苦转转", f"{at.date()}T22:00"), (f"{d.month}月{d.day}日20:00开票", f"{d}T20:00"), ("8:00开票", None), ("摄影票22:00开售", None), ("大家22:00见", None)):
            e = engine(); ev, day = self.show(e); e.store.patch(ev["id"], sale_at=None); wb = mock.Mock()
            wb.original.return_value = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3, secs=4 * 86400)
            wb.comments.return_value = [{"text": words, "at": at, "links": [], "pics": [], "url": "https://weibo.com/1/HOST"}]
            with mock.patch("radar.engine.time.sleep"):
                e.visit(wb, "https://weibo.com/1/HOST", "主催")
            self.assertEqual(e.store.events()[0].get("sale_at"), want, words)

    def test_a_mini_program_link_in_the_comments(self):
        """在微信小程序里买票，评论里贴了「#小程序://某某计划/8fq…」：记下来，页面上点一下就复制。"""
        for words, want in (("#小程序://某某计划/8fqneIlYQwUr", "#小程序://某某计划/8fqneIlYQwUr"), ("普通票传送门 #小程序://某某计划/8fqneIlYQwUr", "#小程序://某某计划/8fqneIlYQwUr"), ("生日T恤预售 #小程序://某某计划/8fqneIlYQwUr", None),
                            ("购入链接:#小程序://微店买买/某某场ShowTime时尚精品***/KmEedYc9yyLa", "#小程序://微店买买/某某场ShowTime时尚精品***/KmEedYc9yyLa")):  # 商品名夹在中间的，后面那串编号也要
            e = engine(); ev, day = self.show(e); e.store.patch(ev["id"], ticket_url=None, shop=None, ticket_hint=None); wb = mock.Mock()
            wb.original.return_value = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3, secs=4 * 86400)
            wb.comments.return_value = [{"text": words, "at": now(), "links": [], "pics": [], "url": "https://weibo.com/1/HOST"}]
            with mock.patch("radar.engine.time.sleep"):
                e.visit(wb, "https://weibo.com/1/HOST", "主催")
            self.assertEqual(e.store.events()[0].get("mini"), want, words)

    def talk(self, e, says, author="甲团Alpha", body="", kind="团体", **kw):
        """发帖人在自己的帖子下面补了几句（一句晚一分钟），回头看一遍。"""
        url, wb = "https://weibo.com/1/OWN", mock.Mock()
        wb.original.return_value = post(text=body, author=author, id="wb:1:0", bid="OWN", url=url, talk=3, **{"secs": 40 * 86400, **kw})
        wb.comments.return_value = [{"text": t, "at": at + dt.timedelta(minutes=i), "links": [], "pics": [], "url": url} for i, (t, at) in enumerate(says)]
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, url, kind)
        return e.store.events("")

    def own(self, e, days=(6,), lineup=("甲团Alpha",), kind="团体", author="甲团Alpha", more=(), title="某市动漫展", **kw):
        """一条帖子写了几天的演出，库里各有一场。"""
        src = lambda k, a, u: {"kind": k, "author": a, "url": u, "at": (now() - dt.timedelta(days=40)).isoformat(), "delay": 0}
        dates = [(now() + dt.timedelta(days=d)).date() for d in days]
        for d in dates:
            i = e.store.upsert({"title": title, "date": d.isoformat(), "city": "上海", "venue": None, "lineup": list(lineup), "prices": [], "tags": [], "status": None, **kw}, src(kind, author, "https://weibo.com/1/OWN"))[2]["id"]
            e.store.patch(i, sources=[src(kind, author, "https://weibo.com/1/OWN"), *(src(*x) for x in more)])
        return dates, "\n".join(f"{d:%Y.%m.%d} {title}" for d in dates)

    def test_called_off_in_the_comments(self):
        """「接主办通知，因不可抗力，本场活动取消」只补在自己的评论里：这一场只有她们、只有这一条来源，就是取消了。多早说的都算，刚说的才推送；重读原帖也不会变回去。"""
        for ago, rings in ((0.01, 1), (30, 0)):
            e = engine()
            (d,), _ = self.own(e)
            body = f"和小红一起逛某市动漫展\n#小偶像# #漫展#\n📆{d:%Y.%m.%d}📍上海·某会展中心 🕙10:00\n🎫B站 💰75 现场88 🔗评论区"
            for _ in range(2):  # 第二遍不再响
                x, = self.talk(e, [("票务🔗", now() - dt.timedelta(days=ago + 1)), ("接主办通知，因不可抗力，本场活动取消。\n小红哭泣😭", now() - dt.timedelta(days=ago))], body=body)
            self.assertEqual((x["status"], [t.split("｜")[0] for t, *_ in e.sent]), ("cancelled", ["状态"] * rings))
            e.store.patch(x["id"], pv=0)
            e._reread(post(text=body, author="甲团Alpha", id="wb:1:0", url="https://weibo.com/1/OWN"), x, x["sources"][0])
            self.assertEqual([y["status"] for y in e.store.events()], ["cancelled"])

    def test_a_guest_cannot_call_off_the_whole_show(self):
        """来演的团在自己评论里说取消、来不了：这一场还有别的团、或者别家也写过的，只算她们不来。来不了的是一位成员，不算。"""
        host = ("主催", "主办甲", "https://weibo.com/2/HOST")
        for lineup, more in ((("甲团Alpha", "乙团Beta"), ()), (("甲团Alpha",), (host,)), (("甲团Alpha", "乙团Beta"), (host,))):
            for words, gone in (("很遗憾,因不可抗力,本场活动取消", True), ("因个人原因,我们无法出席本次活动", True), ("成员小红因身体原因取消本次演出", False), ("特典会因故取消", False), ("本场活动延期", False)):
                e = engine()
                _, body = self.own(e, lineup=lineup, more=more)
                x, = self.talk(e, [(words, now() - dt.timedelta(days=20))], body=body)
                self.assertEqual((x.get("status"), list(x.get("out") or [])), (None, ["甲团Alpha"] if gone else []), (words, lineup, more))
        e = engine()
        _, body = self.own(e)
        self.assertEqual(self.talk(e, [("因个人原因,我们无法出席本次活动", now())], body=body)[0]["status"], "cancelled")  # 只有她们的，来不了就是没有了

    def test_which_day_was_called_off(self):
        """一条帖子写了几天：评论写着哪天就是哪天；没写、对不上，不下结论。过了的那天也算一天。"""
        for days in ((3, 6), (-1, 6)):
            for words, want in (("{b.month}.{b.day}的活动取消", [None, "cancelled"]), ("本场活动取消", [None, None]), ("{c.month}.{c.day}的活动取消", [None, None]), ("今天接到主办通知,活动取消", [None, None])):
                e = engine()
                (a, b), body = self.own(e, days)
                got = self.talk(e, [(words.format(b=b, c=b + dt.timedelta(days=9)), now())], body=body)
                self.assertEqual([x["status"] for x in got], want, (words, days))
        e = engine()
        (a,), body = self.own(e)
        self.assertIsNone(self.talk(e, [(f"{a - dt.timedelta(days=9):%m.%d}的活动取消", now())], body=body)[0]["status"])  # 说的是别的日子
        self.assertIsNone(self.talk(e, [("本场活动取消", now() - dt.timedelta(days=9))], body=body, secs=60)[0]["status"])  # 说完以后原帖又改过，听原帖的

    def test_what_the_host_adds_in_the_comments(self):
        """主催在评论里说售罄、延期、照常：照最后说的算；卖完的是周边、某一种票，还有现场票的，不算售罄。"""
        for says, want, body in ((["票已售罄,感谢支持"], "soldout", ""), (["票已售罄", "追加50张,票的数量不多"], None, ""), (["票已售罄", "晚点加票"], None, ""), (["预售票售罄"], None, "\n现场票100"), (["VIP票售罄"], None, ""), (["团切已售罄"], None, ""), (["周边售罄,现在有票的都能入场"], None, ""),
                                 (["本次演出延期,时间另行通知"], "postponed", ""), (["周边延期发货"], None, ""), (["本场演出因场地原因取消"], "cancelled", ""), (["活动取消", "刚跟场地确认,演出照常举行"], None, ""), (["票已售罄", "活动取消"], "cancelled", ""),
                                 (["如演出取消,将全额退款"], None, ""), (["一旦发现,取消本次活动参与资格"], None, ""), (["活动会取消吗?"], None, ""), (["抽奖活动取消"], None, "")):
            e = engine()
            _, text = self.own(e, lineup=("甲团Alpha", "乙团Beta"), kind="主催", author="主办甲", title="某某偶像祭")
            x, = self.talk(e, [(t, now() - dt.timedelta(hours=1)) for t in says], author="主办甲", body=text + body, kind="主催")
            self.assertEqual((x["status"], x.get("out")), (want, None), says)
        x, = self.talk(e, [("乙团Beta因故无法出席本场演出", now())], author="主办甲", body=text, kind="主催")
        self.assertEqual((x["status"], list(x["out"])), (None, ["乙团Beta"]))

    def test_only_the_whole_show_can_be_called_off(self):
        """评论里有「取消」「售罄」「延期」的，多半在说别的：限购、返场、别的团、上一次、某一部、某一种票。一句话从头到尾说的就是这一场，才算。"""
        def after(says, body="", title="某某偶像祭"):
            e = engine()
            (self.d,), text = self.own(e, lineup=("甲团Alpha", "乙团Beta"), kind="主催", author="主办甲", title=title)
            x, = self.talk(e, [(t.format(d=self.d, late=self.d + dt.timedelta(days=9)), now() - dt.timedelta(hours=1)) for t in ([says] if isinstance(says, str) else says)], author="主办甲", body=text + body, kind="主催")
            return x["status"], list(x.get("out") or [])
        for t in ("本场取消限购", "本场活动取消限购,每人可买4张", "乙团Beta,演出取消", "返场活动取消", "集章活动取消", "满减活动取消", "圣诞活动取消", "上次活动取消的朋友,这次可以优先入场", "网传本场活动取消是谣言", "活动取消的话会退款吗",
                  "活动取消的话会原路退款", "北京站演出取消,上海站照常", "第二部演出取消", "昼场演出取消", "购票须知:演出取消全额退款", "首批票售罄", "学生票已售罄", "双人票售罄", "A区门票售罄", "T恤延期发货", "演出延期10分钟", "演出延期到13:30开始", "{late.month}月{late.day}日的演出延期", "除夕那场演出取消"):
            self.assertEqual(after(t)[0], None, t)
        for t, want in (("某某偶像祭取消了,对不起大家", "cancelled"), ("活动已取消", "cancelled"), ("本场活动临时取消", "cancelled"), ("因场地方突发原因导致本场演出取消", "cancelled"), ("受不可抗力影响,本场演出取消举办", "cancelled"), ("【重要通知】原定於{d.month}月{d.day}日的活動取消", "cancelled"),
                        ("原定{d.month}月{d.day}日的演出取消,改期至{late.month}月{late.day}日", "postponed"), ("本场演出延期至{late.month}月{late.day}日", "postponed"), ("门票已全部售罄", "soldout"), ("SOLD OUT!票已售罄", "soldout")):
            self.assertEqual(after(t)[0], want, t)
        for t in ("没有余票了哦", "不加票", "不会加票的", "不追加票了"):
            self.assertEqual(after(["票已售罄", t])[0], "soldout", t)

    def again(self, e, text, words, author="眩晕症Megrims", who=None, ago=0.01, kind="团体", long=False, heard=True):
        """先收一条公告，再听发帖人（或 who）转发它时写的话。"""
        url = "https://weibo.com/1/OWN"
        p = post(text=text, author=author, id="wb:1:0", bid="OWN", url=url, uid="1", secs=9 * 86400, mentions=[])
        got = e.ingest_post(p, kind, silent=True) if heard else []
        said = {"author": who or author, "uid": "2" if who else "1", "at": now() - dt.timedelta(days=ago), "text": words, "url": "https://weibo.com/1/RE"}
        e.heed([{**p, "long": long, "via": who or author, "said": said}])
        return [next(x for x in e.store.events("") if x["id"] == g["id"]) for g in got] if heard else e.store.events("")

    HELD = """偶像心跳☆抵达日2.0 免费公益活动【终宣】

时间：{0}（周日）12:15-19:40
地点：杭州市萧山区ETALIVEHALL（奥体AT天地负一层A102b）
免票观演，12:00进场，12:15开演

舞台演出时间表：
12:15-12:30 Gara@Garaaaa
12:30-12:45 毛绒暴打团fluffyboxing@毛绒暴打团Fluffy_Boxing
12:45-13:00 ChorDoux@ChorDoux
13:00-13:15 乱反射RANDOM@乱反射RANDOM_OFFICAL
13:15-13:30 Pilipala@Pilipala_official
17:45-18:05 冬未Fuyumi生日sp@冬未Fuyumi_眩晕症Megrims
#杭州地下偶像##地下偶像##眩晕症Megrims[超话]#""".format(f"{DAY:%Y.%m.%d}")

    def test_called_off_when_reposting_her_own(self):
        """转发自己的公告说「接主办通知，因不可抗力，本场活动取消」，跟写在自己评论里一样算；别人转发时说的不算。"""
        text = f"和小F前往中原大地 逛郑州平行线动漫展\n#小偶像# #漫展#\n📆{DAY:%Y.%m.%d}📍郑州·中原国际会展中心 🕙10:00\n🎫B站 💰75 早鸟39 现场88 VIP168 🔗评论区\n*我团演出时间待定，建议大家尽早入场！"
        words = "接主办通知，因不可抗力，本场活动取消。 小F哭泣😭"
        for who, ago, rings in ((None, 0.01, 1), (None, 6, 0), ("路人", 0.01, 0)):
            e = engine()
            x, = self.again(e, text, words, "-FIVEver-", who, ago)
            self.assertEqual((x["lineup"], x["status"], len(e.sent)), (["FIVEver"], None if who else "cancelled", rings))
            self.again(e, text, words, "-FIVEver-", who, ago, heard=False)
            self.assertEqual(len(e.sent), rings)  # 每轮都会看到这条转发：只算一次
        x, = self.again(engine(), text, "照常举行！刚刚主办确认演出照常//@-FIVEver-:" + words, "-FIVEver-")
        self.assertIsNone(x["status"])  # 后面那句说得早，听前面的
        e, wb = engine(), mock.Mock()
        self.again(e, text, "", "-FIVEver-")
        wb.timeline.return_value = [{**post(text=text, author="-FIVEver-", uid="1", url="https://weibo.com/1/OWN", secs=9 * 86400), "via": "-FIVEver-", "said": {"author": "-FIVEver-", "uid": "1", "at": now() - dt.timedelta(days=6), "text": words, "url": "https://weibo.com/1/RE"}}]
        self.assertEqual((e._home_posts(wb, "1", lambda **k: None), e.store.events()[0]["status"]), ([], "cancelled"))  # 过了几天才翻到她的主页

    def test_a_group_that_runs_the_show_can_call_it_off(self):
        """名单里算团体的号办的场：完整的公告、只讲一天、没有别的号发过、自己不在阵容里，她说取消才是整场取消。差一条都不算。"""
        words, src = "非常抱歉告知，本次活动取消，抽奖照旧，6个月内可线下兑换。", lambda k, a: {"kind": k, "author": a, "url": f"https://weibo.com/5/{a}", "at": now().isoformat(), "delay": 0}
        for long in (False, True):  # 转发里带的原文常常只有前半截，这时照收帖时看的全文算
            e = engine()
            x, = self.again(e, self.HELD, words, long=long)
            self.assertEqual((x["status"], [t.split("｜")[0] for t, *_ in e.sent]), ("cancelled", ["状态"]))
            blank = {"title": x["title"], "date": x["date"], "city": x["city"], "venue": x["venue"], "lineup": [], "prices": [], "tags": [], "status": None}
            e.store.upsert(blank, src("团体", "ChorDoux"))
            self.assertEqual(e.store.events()[0]["status"], "cancelled")
            e.store.upsert(blank, src("场地", "ETALIVEHALL"))  # 场馆后来也发了这一场：是把她认错成主办了
            self.assertEqual([(y["status"], y.get("out")) for y in e.store.events()], [(None, None)])
        day = self.HELD.split("\n")[2]
        for text in (self.HELD + "\n我团13:30登台", self.HELD + "\n特典时间：14:00", self.HELD + "\n出席成员：小红 小蓝", self.HELD + "\n上海小分队将会为大家带来精彩演出！", "本周行程\n" + self.HELD, self.HELD + "\n主办：某某文化",
                     self.HELD.replace("免票观演，", "").replace("免费", "").replace("-12:30 ", " ").replace("-12:45 ", " ").replace("-13:00 ", " "), self.HELD.replace("ChorDoux@ChorDoux", "眩晕症Megrims@眩晕症Megrims"), self.HELD.replace(day, day + f"\n下一场：{DAY + dt.timedelta(days=7):%Y.%m.%d}")):
            self.assertEqual({y["status"] for y in self.again(engine(), text, words)} - {None}, set(), text)
        e = engine()
        x, = self.again(e, self.HELD, "")
        e.store.patch(x["id"], sources=[*x["sources"], src("主催", "某某文化")])
        self.assertIsNone(self.again(e, self.HELD, words, heard=False)[0]["status"])

    def test_a_meeting_called_off(self):
        """场次本身就是见面会的，「本次特典会取消」是整场取消；是演出的，只是没有特典。"""
        text = f"""{DAY:%Y.%m.%d}杭州 | 地下偶像粉丝见面会

时间：{DAY:%Y.%m.%d}（周日）12:00-21:00
地点：杭州市萧山区奥体AT天地负一层B128号（赢麻24H自助棋牌）&108号（卡路里咖啡轻食）
入场门票（两场馆通用）：预售票78元/人，当日票88元/人
摆放应援物料需要在{DAY - dt.timedelta(days=1):%m.%d} 18:00前私信主办方预留位置。

嘉宾签售时间表：
Gara@Garaaaa ，13:00-14:00&19:00-20:00，棋牌室1号桌
眩晕症Megrims，18:10-19:10&20:00-21:00，棋牌室5号桌

主办：
眩晕症Megrims"""
        words = "因为不可抗力，本次特典会取消，已下单的特典会门票已退回，特典福利券问题请私信官号进行沟通"
        self.assertEqual([x["status"] for x in self.again(engine(), text, words)], ["cancelled"])
        self.assertEqual([x["status"] for x in self.again(engine(), text, "特典会门票抽奖取消")], [None])
        self.assertEqual([x["status"] for x in self.again(engine(), self.HELD, words)], [None])

    def test_part_of_it_called_off(self):
        """缺席的是一位成员、取消的是一个人的平特、限购、抽奖、某个环节，说取消的是来演的团：整场都照常。"""
        for words in ("因身体原因，@秋音Akina-PumpkinPuff 将缺席本周末的演出，对大家造成的不便我们深感抱歉。已经购买团切/秋音电切的粉丝如果可以联系客服进行延期处理。", "杨淳平特取消，可以在摊位提前买券", "本场活动取消限购", "抽奖活动取消", "抽奖取消，活动照常",
                      "应援棒环节取消", "合影环节因故取消", "本次活动取消入场抽签", "SN两天演出取消，已购买电切的订单陆续退款", "乱反射RANDOM因故取消出演", "成员冬未Fuyumi因故取消出演本场活动"):
            self.assertEqual({x["status"] for x in self.again(engine(), self.HELD, words)}, {None}, words)
        yard = f"YGG IDOL Fes -{DAY:%m.%d} 高小一生日sp\n📆{DAY:%Y.%m.%d} 🕥10:30 🕔我团17:00\n📍新世界城12楼6号馆新世界树剧场\n🎫秀动 💰78 摄影98 当日98 🔗评论区\n上海小分队将会为大家带来精彩演出！"
        for told in (lambda e: self.again(e, yard, "因不可抗力，本场活动取消", "-FIVEver-", heard=False), lambda e: e.ingest_post(post(text=f"非常抱歉，因不可抗力，{DAY.month}月{DAY.day}日的演出取消", author="-FIVEver-", id="wb:9:0", bid="N", url="https://weibo.com/1/N", uid="1"), "团体")):
            e = engine()
            x, = self.again(e, yard, "", "-FIVEver-")
            e.store.patch(x["id"], lineup=["FIVEver", "甲团Alpha"], sources=[*x["sources"], {"kind": "场地", "author": "新世界树剧场", "url": "https://weibo.com/6/V", "at": now().isoformat(), "delay": 0}])
            told(e)
            self.assertEqual([(y["status"], list(y["out"])) for y in e.store.events()], [(None, ["FIVEver"])])  # 来演的团说取消，只算她们不来

    def test_a_comment_rings_only_once(self):
        """评论有时翻得到、有时翻不到：算过的那条不再算，售罄、加票不来回推送。"""
        e, a, b = engine(), ("票已售罄", now() - dt.timedelta(hours=5)), ("追加50张门票", now() - dt.timedelta(hours=3))
        _, body = self.own(e, kind="主催", author="主办甲", title="某某偶像祭", lineup=("甲团Alpha", "乙团Beta"))
        got = [self.talk(e, says, author="主办甲", body=body, kind="主催")[0]["status"] for says in ([a], [a, b], [a], [a, b], [a])]
        self.assertEqual((got, len(e.sent)), (["soldout", None, None, None, None], 2))

    def test_the_others_still_play(self):
        """只收到她们一条帖，评论里说来不了，先当取消；主催的帖后来才到（或早先分开存着的并过来），那就只是她们不来。"""
        for split in (None, 0, 1):
            e = engine()
            (d,), body = self.own(e, title="某某偶像祭Vol.3")
            x, = self.talk(e, [("因个人原因,我们无法出席本次活动", now() - dt.timedelta(hours=1))], body=body)
            self.assertEqual(x["status"], "cancelled")
            if split is None:
                e.ingest_post(post(text=f"某某偶像祭Vol.3\n日期:{d:%Y.%m.%d}\n地点:上海某某剧场\nOPEN 13:00 START 13:30\n参演团体:甲团Alpha、乙团Beta、丙团Gamma\n预售票80元 现场票100元", author="主办甲", id="wb:77:0", bid="H", url="https://weibo.com/2/H", uid="2"), "主催", silent=False)
            else:
                i = e.store.upsert({"title": "别的名字", "date": d.isoformat(), "city": "上海", "venue": None, "lineup": ["乙团Beta", "丙团"], "prices": [], "tags": [], "status": None}, {"kind": "主催", "author": "主办甲", "url": "h", "at": "2026-12-01T00:00:00", "delay": 0})[2]["id"]
                y = next(z for z in e.store.events() if z["id"] == i)
                e.store.absorb(*((x, y) if split else (y, x)))
            got, = e.store.events("")
            self.assertEqual((got["status"], list(got["out"])), (None, ["甲团Alpha"]), split)

    def test_shows_on_sale_are_looked_at_once_a_day(self):
        """有购票链接、还有几天才演的：一天回头看一眼，取消常常只补在评论里。头一回收进来就是旧帖的，马上看。"""
        e = engine()
        self.own(e, ticket_url="https://www.showstart.com/event/9")
        self.assertIn("https://weibo.com/1/OWN", [x[1] for x in e.to_visit()])
        for hours, due in ((20, 0), (25, 1)):
            e.store.meta("visit:OWN", (now() - dt.timedelta(hours=hours)).isoformat())
            self.assertEqual("https://weibo.com/1/OWN" in [x[1] for x in e.to_visit()], bool(due))

    def test_an_ancient_comment_is_not_about_this_show(self):
        e = engine()
        ev, day = self.show(e)
        e.store.patch(ev["id"], ticket_url=None, shop=None)
        wb = mock.Mock()
        wb.original.return_value = post(text=TEXT.replace(DAY.strftime("%Y.%m.%d"), day.strftime("%Y.%m.%d")), id="wb:1:0", bid="HOST", url="https://weibo.com/1/HOST", talk=3)
        wb.comments.return_value = [{"text": "购票链接", "at": now() - dt.timedelta(days=500), "links": ["https://k.youshop10.com/a"], "pics": [], "url": "https://weibo.com/1/HOST"}]
        with mock.patch("radar.engine.time.sleep"):
            e.visit(wb, "https://weibo.com/1/HOST", "主催")
        self.assertIsNone(e.store.events()[0]["ticket_url"])
        e.store.patch(ev["id"], ticket_url="https://k.youshop10.com/a", shop="微店")
        page = "https://www.showstart.com/event/319514"
        x = e.store.events()[0]
        e.store.upsert({**{k: x[k] for k in ("title", "date", "day", "city", "venue", "start", "open", "end", "prices", "lineup", "tags")}, "ticket_url": page, "on_sale": True, "shop": "秀动"}, {"kind": "秀动", "author": "秀动", "url": page, "at": now().isoformat(), "delay": 0})
        self.assertEqual([(x["ticket_url"], x["shop"]) for x in e.store.events()], [(page, "秀动")])  # 有秀动的票页就用票页

    def test_a_postponed_show_and_its_sale(self):
        """公布过延期的，到了原定的开票时间：提醒里写明以公告为准。"""
        self.assertEqual([bool(Engine.wavers({"status": s})) for s in (None, "soldout", "postponed")], [False, False, True])

    def test_a_singers_own_concert_stays_out(self):
        """去地偶拼盘当过嘉宾的歌手，自己的演唱会不收；简介写着偶像的照收。"""
        other = Engine._other
        self.assertTrue(other(post("个人音乐会 1.3 广州", "甲歌手", bio="歌手｜唱作人｜全平台同名")))
        self.assertTrue(other(post("个人音乐会 1.3 广州", "乙", uid="6033592700")))
        self.assertFalse(other(post("专场 1.3 广州", "丙", bio="地下偶像｜歌手")))
        self.assertFalse(other(post("专场 1.3 广州", "丁团_Official", bio="用歌声传递星光")))
        text = "【星星个人音乐会】\n📅" + f"{(now() + dt.timedelta(days=20)):%Y年%m月%d日} 19:00\n📍广州·粤發Live\n预售票:58元"
        e = engine()
        self.assertEqual(len(e.ingest_post(post(text=text, author="甲", url="https://weibo.com/6033592700/A", mentions=[]), "主催")), 1)
        e.prune()  # 以前收进来的也撤下
        self.assertEqual(e.store.events(), [])

    def test_bands_stay_out(self):
        e = engine()
        text = "【霜降之夜】\n📅" + f"{(now() + dt.timedelta(days=20)):%Y年%m月%d日} 19:00\n📍广州·粤發Live\n预售票:58元\n参演团体:\n@霜降\n@月蚀誓"
        self.assertEqual(len(e.ingest_post(post(text=text, author="霜降Frost_official"), "主催")), 1)
        e.ingest_post(post(text="新歌配信中!\n#霜降Frost乐队#", author="霜降Frost_official"), "主催")  # 自己说是乐队
        e.prune()
        self.assertEqual(e.store.events(), [])
        self.assertEqual(e.ingest_post(post(text=text, author="霜降Frost_official"), "主催"), [])
        self.assertEqual(len(e.ingest_post(post(text=text + "\n#月蚀誓乐队#", author="眠梦莉丝IDOLworks"), "主催")), 1)  # 请了乐队来的地偶场照收
        self.assertEqual(e.ingest_post(post(text=text.replace("霜降之夜", "Kuria 同窗会 Vol.2"), author="某账号"), "主催"), [])

    def test_a_bands_show_with_her_groups_in_it(self):
        """乐队办的场，请了地偶团的就收：三组里有一组认得的地偶，总表、秀动也一样。"""
        day = now() + dt.timedelta(days=20)
        text = f"【Live】\n「霜降乐队 Present - 秋日合演 Vol.5」3man Live\n@霜降Frost_official × 梅花 × @某某团\n⏰:{day:%Y/%m/%d} 18:30/19:00\n🎫:78/88\n📌:广州Mao Livehouse 中大二号馆\n#霜降Frost乐队#"
        i = {"id": "ss:1", "url": "https://www.showstart.com/event/1", "title": "霜降乐队 秋日合演", "date": day.date().isoformat(), "start": "19:00", "city": "广州", "venue": "MAO", "price": 78}
        for known, kept in (({}, 0), ({"某某团": "77"}, 1)):
            e = engine(); e.homes.known = known
            for kind in ("主催", "微博"):
                got = e.ingest_post(post(text=text, author="霜降Frost_official", mentions=["霜降Frost_official", "某某团"], url=f"https://weibo.com/9/{kind}"), kind)
                self.assertEqual(len(got), kept, (known, kind))
            e.prune()
            self.assertEqual([x["city"] for x in e.store.events()], ["广州"] * kept)
            e = engine(); e.homes.known = known
            self.assertEqual(e.ingest_showstart({**i, "lineup": ["霜降", "梅花", "某某团"]}, silent=True) is not None, bool(kept))
        line = {"day": None, "date": day.date().isoformat(), "open": None, "start": None, "city": "广州", "venue": None, "prices": [], "lineup": [], "tags": [], "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None, "title": "Kuria 秋日合演", "detail_url": "https://weibo.com/9/Rx"}
        e.ingest_roundup([line], post(author="地下偶像相关揭示板"), silent=True)
        self.assertEqual((e.store.events("")[1:], [x[0] for x in json.loads(e.store.meta("leads"))]), ([], ["https://weibo.com/9/Rx"]))  # 总表只写了名字：先去看原帖

    def test_a_call_for_acts_is_a_show_too(self):
        """「演出人员招募!」：演出名、日子、时间、地点都定了，就是一场。"""
        day = (now() + dt.timedelta(days=40)).date()
        text = f"某某_Official“赶海”行动vol.11 暨 回家看看sp演出人员招募!\n每年春节,大家都会回老家。\n时间:春节假期初六{day.year}年{day.month}月{day.day}日周四(春节假期初六)13:00\n地点:辽宁大连 · 赫兹空间\n主办:某某_Official\n如有意向可联系"
        got = engine().ingest_post(post(text=text, author="某某_Official", mentions=[]), "主催")
        self.assertEqual([(x["title"], x["date"], x["start"], x["city"]) for x in got], [("“赶海”行动vol.11 暨 回家看看sp", day.isoformat(), "13:00", "大连")])
        self.assertEqual(engine().ingest_post(post(text=f"某某_Official 新成员招募!\n面试时间:{day.year}年{day.month}月{day.day}日 13:00\n地点:大连 赫兹空间", author="某某_Official", mentions=[]), "主催"), [])

    def test_where_the_convention_sells_its_tickets(self):
        """漫展的舞台帖没写在哪买票：去找这个账号别的帖子，日子和城市对得上的，把会员购的链接补上。"""
        day = DAY.isoformat()
        e = engine()
        for uid, city in (("71", "武汉"), ("72", "广州")):
            e.store.upsert({"title": f"某漫展{city}站 地下偶像", "day": None, "date": day, "city": city, "start": "11:00", "open": None, "venue": "国博", "prices": [], "lineup": [], "tags": []},
                           {"kind": "主催", "author": f"某漫展{city}", "url": f"https://weibo.com/{uid}/A", "at": now().isoformat(), "delay": 0})
        say = lambda uid, text, links, i: post(text=text, author="某漫展", uid=uid, links=links, id=f"wb:{i}:0", url=f"https://weibo.com/{uid}/B{i}", mentions=[])
        when = f"【漫展日期】{DAY.year}年{DAY.month}月{DAY.day}日\n【漫展地点】"
        wb = mock.Mock(search=mock.Mock(side_effect=lambda w: [say("99", f"🎫 购票平台:会员购 网页链接\n{when}武汉国博", ["https://b23.tv/别家"], 1), say("71", f"现场视频 网页链接\n{when}武汉国博", ["https://b23.tv/视频"], 2), say("71", f"🎫 购票平台:哔站会员购 网页链接\n{when}武汉国博", ["https://b23.tv/Ws1b"], 3)] if "武汉" in w else [say("72", f"⏬️购票平台⏬️\n▸bilibili会员购\n{when}广州保利", [], 4)]))
        with mock.patch("radar.engine.time.sleep"):
            self.assertEqual(e.gateless(), {"71": "某漫展武汉", "72": "某漫展广州"})
            self.assertEqual([e.find_gate(wb, u, n) for u, n in list(e.gateless().items())], [1, 0])
        self.assertEqual({x["city"]: (x.get("ticket_url"), x["shop"]) for x in e.store.events()}, {"武汉": ("https://b23.tv/Ws1b", "会员购"), "广州": (None, "会员购")})
        self.assertEqual((e.gateless(), e.sent), ({}, []))

    def test_a_convention_sells_one_pass_for_all_its_days(self):
        """漫展头一天有会员购的链接，后来才收的第二天跟着带上；别的城市、别的展不带。"""
        e = engine()
        for i, (title, day, city, link, src) in enumerate((("某某动漫嘉年华·广州站 地下偶像", 0, "广州", "https://show.bilibili.com/platform/detail.html?id=1", "A"), ("某某动漫嘉年华·广州站 地下偶像", 1, "广州", None, "A"),
                                                            ("某某动漫嘉年华·武汉站 地下偶像", 1, "武汉", None, "A"), ("另一个动漫展 地下偶像", 3, "广州", None, "B"))):
            e.store.upsert({"title": title, "day": None, "date": (DAY + dt.timedelta(days=day)).isoformat(), "city": city, "start": "11:00", "open": None, "venue": "展馆", "prices": [], "lineup": [], "tags": [], "ticket_url": link, "shop": "会员购" if link else None},
                           {"kind": "主催", "author": "某某动漫嘉年华", "url": f"https://weibo.com/71/{src}", "at": now().isoformat(), "delay": 0})
        e.dedupe()
        self.assertEqual([(x["city"], bool(x.get("ticket_url")), x.get("shop")) for x in sorted(e.store.events(), key=lambda x: x["id"])], [("广州", True, "会员购"), ("广州", True, "会员购"), ("武汉", False, None), ("广州", False, None)])

    def test_only_her_shows(self):
        text = "【霜降之夜 地下偶像拼盘】\n📅" + f"{(now() + dt.timedelta(days=20)):%Y年%m月%d日} 19:00\n📍广州·粤發Live\n预售票:58元\n参演团体:\n@霜降\n@月蚀誓"
        for kw in ({"author": "STAR_TOWN星计划"}, {"author": "DreamFlyer偶像事务所"}, {"bio": "广州男子地下偶像团体 持续招募中"}, {"bio": "上海地下偶像男团"},
                   {"mentions": ["Rooftop_Project", "LEVAN_official", "某某"]}, {"mentions": ["小船Gali_Rooftop", "某某", "某某2"]}, {"text": text + "\n#广州男地偶#"},
                   {"text": text.replace("粤發Live", "可游米剧场").replace("霜降之夜", "米粒宇宙")}):
            for kind in ("主催", "团体", "微博", "场地"):
                e = engine(); e.store.learn_groups(["霜降", "月蚀誓"])
                self.assertEqual(e.ingest_post(post(**{"text": text, "author": "某主催", "mentions": [], **kw}), kind), [], (kind, kw))
        for kw in ({"bio": "广州女子地下偶像团体"}, {"bio": ""}, {"mentions": ["霜降_official", "月蚀誓_official", "Rooftop_Project", "某某"]}):
            e = engine(); e.store.learn_groups(["霜降", "月蚀誓"])
            self.assertEqual(len(e.ingest_post(post(**{"text": text, "author": "某主催", "mentions": [], **kw}), "微博")), 1, kw)

    def test_her_shows_only_from_listings(self):
        e = engine(); add_builtin_accounts(e.cfg); e.store.learn_groups(["Rooftop", "KiraNeko", "Cascade"]); e.prune()
        i = {"id": "ss:1", "url": "https://www.showstart.com/event/1", "date": DAY.isoformat(), "start": "15:00", "city": "北京", "venue": "MASK", "price": 80}
        for t, names in (("GLORY星际搭车指南 Vol.56", ["Rooftop"]), ("地下偶像拼盘 冬", ["Rooftop", "LEVAN", "KiraNeko"]), ("某某地下偶像拼盘", ["甲", "乙", "丙"]), ("男子地下偶像之夜", ["KiraNeko"])):
            self.assertIsNone(e.ingest_showstart({**i, "title": t, "lineup": names}, silent=False), t)
        self.assertEqual(e.sent, [])
        for n, (t, names) in enumerate((("地下偶像拼盘 夏", ["KiraNeko", "Cascade", "Rooftop"]), ("绮丽偶像日mini Vol.300", []))):
            self.assertIsNotNone(e.ingest_showstart({**i, "id": f"ss:{n}", "url": f"https://www.showstart.com/event/{n}", "start": f"1{n}:00", "title": t, "lineup": names}, silent=False), t)
        ev = e.store.events()[0]; e._sleep = lambda s: None
        with mock.patch.object(sources, "showstart_hosts", return_value={"Glory偶像事务所": "host"}):
            e._check_hosts(ev, "u")
        self.assertNotIn(ev["id"], [x["id"] for x in e.store.events()])
        self.assertEqual([c["name"] for c in e.store.candidates()], [])

    def test_his_line_on_the_board_goes_too(self):
        e = engine(); wb = mock.Mock(); wb.original.return_value = post(text=TEXT, author="Etherea_Project")
        line = {"day": None, "date": DAY.isoformat(), "open": None, "start": None, "city": "上海", "venue": None, "prices": [], "lineup": [], "tags": [],
                "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None, "title": "冬夜拼盘", "detail_url": "https://weibo.com/1/x"}
        with mock.patch("radar.engine.time.sleep"):
            e.ingest_roundup([line], post(author="地下偶像相关揭示板"), silent=False, wb=wb)
        self.assertEqual((e.store.events(), e.sent), ([], []))

    def test_all_shows_or_from_today(self):
        e = engine()
        for n in (-3, 2):
            e.store.upsert({"title": f"第{n}天", "date": (now().date() + dt.timedelta(days=n)).isoformat(), "city": "上海", "lineup": [], "tags": [], "prices": []}, {"kind": "主催", "author": "甲", "url": f"u{n}", "at": now().isoformat()})
        self.assertEqual([len(e.store.events()), len(e.store.events(""))], [1, 2])

    def test_evening_show_of_ones_own_after_the_afternoon_fes(self):
        e, day = engine(), (now().date() + dt.timedelta(days=5)).isoformat()
        row = {"day": None, "date": day, "open": None, "start": None, "end": None, "city": "上海", "venue": "鼎植偶像公园", "status": None, "sale_at": None, "prices": [], "lineup": [], "tags": [],
               "ticket_url": None, "ticket_hint": None, "detail_url": None}
        src = lambda u: {"kind": "团体", "author": "ReRa_official-", "url": f"https://weibo.com/1/{u}", "at": now().isoformat(), "delay": 0}
        _, _, own = e.store.upsert({**row, "title": "幽婚 1st Anniversary ONEMAN LIVE"}, src("a"))
        _, _, fes = e.store.upsert({**row, "title": "ReRa Fes 9.0", "start": "19:00", "end": "21:00"}, {**src("c"), "at": (now() - dt.timedelta(days=2)).isoformat()})  # 行程帖把晚上的专场写在拼盘名下
        self.assertEqual(e.store.upsert({**row, "title": "ReRa Fes 9.0", "open": "13:05", "start": "13:20", "venue": "鼎植偶像公园"}, src("c"))[2]["id"], fes["id"])  # 后来写清了拼盘几点
        e.dedupe()
        got = {x["id"]: (x["start"], x["end"]) for x in e.store.events()}
        self.assertEqual(got, {own["id"]: ("19:00", "21:00"), fes["id"]: ("13:20", None)})
        again = e.store.upsert({**row, "title": "ReRa Fes 9.0", "start": "19:00", "end": "21:00"}, src("d"))  # 拼盘几点已经知道了，才看到行程帖
        self.assertEqual((again[0], again[1]), ("same", []))
        self.assertEqual({x["id"]: (x["start"], x["end"]) for x in e.store.events()}, got)

    def test_organizer_post_corrects_a_wrong_date_in_the_table(self):
        day = now().date() + dt.timedelta(days=40)
        wrong, d = day - dt.timedelta(days=10), dt.date.isoformat
        text = ("【Live】\n「Astra Present - Indigo Session Vol.5」3man Live\n@Astra_Official × 梅花五\n\n...743:59:59\n\n"
                f"⏰:{day:%Y/%m/%d}(五) 18:30/19:00\n🎫:78/88\n📌:广州Mao Livehouse 中大二号馆")
        for already in (False, True):
            e = engine()
            row = {"title": "Astra Present - Indigo Session Vol.5", "day": None, "date": d(wrong), "open": None, "start": None, "city": "广州", "venue": None,
                   "status": None, "sale_at": None, "prices": [], "lineup": [], "tags": [], "ticket_url": None, "ticket_hint": None, "detail_url": "https://weibo.com/1/a"}
            src = {"kind": "揭示板", "author": "板", "url": "https://weibo.com/2/b", "at": now().isoformat(), "delay": 0}
            _, _, ev = e.store.upsert(row, src)
            if already:
                e.store.upsert({**row, "date": d(day), "detail_url": None}, {**src, "kind": "秀动", "url": "https://www.showstart.com/event/9"})
            e.ingest_post(post(text=text, author="Astra_Official"), "主催", silent=True, into=ev["id"])
            got, = e.store.events()
            self.assertEqual((got["date"], got["open"], got["start"], got["venue"], [p["price"] for p in got["prices"]]),
                             (d(day), "18:30", "19:00", "广州Mao Livehouse 中大二号馆", [78, 88]))
            state, _, _ = e.store.upsert(row, {**src, "url": "https://weibo.com/2/c"})  # 总表又发一遍错的日期
            self.assertEqual((state, len(e.store.events()), e.store.events()[0]["date"]), ("same", 1, d(day)))

    def test_new_event_pushes_once(self):
        e = engine()
        e.ingest_post(post(), "主催")
        e.ingest_post(post(author="路人转发"), "微博")
        self.assertEqual(len(e.sent), 1)
        self.assertIn("新场次", e.sent[0][0])
        self.assertIn("预售票98", e.sent[0][1])
        self.assertEqual(len(e.store.events()), 1)
        self.assertEqual(len(e.store.events()[0]["sources"]), 2)

    def test_a_group_on_the_list_is_heard_again(self):
        """名单里的团（按账号翻的）：早就看过的帖，这几天要演就再听一遍，听法改进以后才补得上；没取全文的长帖不听。"""
        e = engine(); wb, p = mock.Mock(), post(text="🔍掉落书页:莫莫、琉璃", author="甲团_official", uid="77", id="wb:7:0")
        e._take_posts(wb, [p], "uid:77", e.role_of)
        with mock.patch.object(e.cast, "hear") as hear:
            e._take_posts(wb, [p], "uid:77", e.role_of); hear.assert_not_called()
            e.cast.soon = {"77": {"names": ["甲团"], "days": [], "near": True, "at": ""}}
            e._take_posts(wb, [{**p, "long": True}], "uid:77", e.role_of); hear.assert_not_called()
            e._take_posts(wb, [p], "uid:77", e.role_of); hear.assert_called_once()

    def test_first_scan_is_silent(self):
        e = engine()
        wb = mock.Mock()
        e._take_posts(wb, [post()], "c", lambda p: "主催")
        self.assertEqual((e.sent, len(e.store.events())), ([], 1))
        e._take_posts(wb, [post(), post(text=TEXT.replace("Nemuless IDOL World~暮れ明けDay&Night~", "另一场冬日公演").replace(" / ", "x / z"), id="wb:2")], "c", lambda p: "主催")
        self.assertEqual(len(e.sent), 1)

    def test_approval_then_announcement(self):
        e = engine(approvals={"organizer_companies": ["某某文化传播有限公司"]})
        doc = {"title": "Nemuless IDOL World", "organizer": "某某文化传播有限公司", "venue": "某剧场", "dates": [DAY.isoformat()],
               "doc_no": "0000", "performers": [], "city": "上海"}
        e.ingest_approval(doc, "http://gov/1", "上海市文旅局", "上海", silent=False)
        self.assertTrue(e.sent[0][0].startswith("已获批"))
        e.ingest_post(post(), "主催")
        ev, = e.store.events()
        self.assertTrue(e.sent[1][0].startswith("主催已官宣"))
        self.assertEqual((ev["title"], len(ev["lineup"]), ev["approval"]["doc_no"]), ("Nemuless IDOL World~暮れ明けDay&Night~", 22, "0000"))


    def test_time_and_place_announced_later(self):
        """官宣时时间、地点都还没定的，定下来再通知一次；同一条内容不重复写。"""
        e = engine(); e.cfg["push"]["bark_key"] = "k" * 22
        day = (dt.date.today() + dt.timedelta(days=40)); on = f"{day.year}.{day.month}.{day.day}"
        e.ingest_post(post(f"【某某跨年特别演出】\n演出时间:\n{on}|Open&Start&活动地址待公开"), "主催")
        self.assertEqual(e.sent[-1][1].split("\n")[0], "时间、地点待公布")
        e.ingest_post(post(f"【某某跨年特别演出】\n日期:{on}\n时间:OPEN 13:00 START 13:30\n地点:广州 粤發Live\n票价:预售69", id="wb:2", url="https://weibo.com/1/later"), "主催")
        self.assertEqual(len(e.sent), 2)
        self.assertTrue(e.sent[1][0].startswith("时间、地点已公布｜")); self.assertTrue(e.sent[1][1].startswith("13:00 入场"))
    def test_showstart_first_then_organizer(self):
        e = engine()
        item = {"title": "Nemuless IDOL World Day1", "date": DAY.isoformat(), "start": "16:00", "city": "广州", "venue": "MAO", "price": 98,
                "lineup": ["山海誓约", "青苔法则", "弥漫星云", "SIRIUS"], "url": "https://www.showstart.com/event/319212"}
        e.store.learn_groups(["山海誓约", "SIRIUS"])
        e.ingest_showstart(item, False)
        e.ingest_post(post(), "主催")
        ev, = e.store.events()
        self.assertEqual((ev["city"], ev["day"], ev["on_sale"], len(ev["lineup"]), len(ev["prices"])), ("广州", None, True, 22, 3))

    def test_unrelated_approval_ignored(self):
        e = engine()
        doc = {"title": "新年交响音乐会", "organizer": "某交响乐团", "venue": "音乐厅", "dates": [DAY.isoformat()], "doc_no": "1", "performers": ["甲"], "city": "上海"}
        self.assertEqual(e.ingest_approval(doc, "http://gov/2", "上海市文旅局", "上海", False), [])

    def test_change_only_from_trusted_source(self):
        e = engine()
        e.ingest_post(post(), "主催")
        e.ingest_post(post(text=TEXT.replace("16:00", "16:30"), author="路人"), "微博")
        self.assertEqual(len(e.sent), 1)
        e.ingest_post(post(text=TEXT.replace("16:00", "16:30")), "主催")
        self.assertIn("开演时间：16:00 → 16:30", e.sent[1][1])

    def test_a_dated_note_from_the_organizer(self):
        """主催另发一条写着日子和名字的短帖：「本场取消见送」不能把整场标成取消；「演出已取消，请凭票退款」「演出推迟」要认得。只有一家不来的，另记在她们头上（见 test_flow）。"""
        day, text = f"{DAY.month}月{DAY.day}日", f"【霜降之夜 Vol.3】\n日期:{DAY:%Y年%m月%d日}\n地点:广州MAO Livehouse\nSTART 13:30\n预售票:58元\n参演团体:\n甲星Alpha\n乙团Beta"
        for words, want, rings in (("因场地原因，本场取消见送", None, 0), ("本场演出取消限购", None, 0), ("本场取消现场票，只有预售", None, 0), ("成员小红因身体原因取消本次演出", None, 1), ("乙团Beta因成员受伤，演出取消，其余团体照常演出", None, 0),
                                   ("演出取消，特典会也一并取消，请凭票联系退款", "cancelled", 1), ("演出已取消", "cancelled", 1), ("本场演出推迟，新的时间另行通知", "postponed", 1), ("演出推迟10分钟开始", None, 0)):
            e = engine(); e.ingest_post(post(text=text, author="主办甲", id="wb:1:0", url="https://weibo.com/1/A"), "主催", silent=True)
            for _ in range(2):
                e.ingest_post(post(text=f"【霜降之夜 Vol.3】\n{day}\n{words}", author="主办甲", id="wb:2:0", url="https://weibo.com/1/B"), "主催")
            self.assertEqual(([x["status"] for x in e.store.events()], len(e.sent)), ([want], rings * (1 if want else 2)), words)

    def test_her_own_night_with_guests(self):
        """自己的周年、专场、成员生诞请了别的团来：她们说取消、延期，就是整场的事，不是「她们不来了」。去别家的场照旧只算她们不来。"""
        text = f"【{{}}】\n日期:{DAY:%Y年%m月%d日}\n地点:广州MAO Livehouse\nSTART 13:30\n预售票:58元\n参演团体:\n甲星Alpha\n乙团Beta\n丙语Gamma"
        for title, ours in (("甲星Alpha 二周年专场", True), ("甲星Alpha 小红生诞祭", True), ("小红Red生诞祭", True), ("霜降之夜 Vol.3", False), ("乙团Beta 小蓝生诞祭", False), ("甲星Alpha×乙团Beta 周年专场", False), ("AlphaBeat 三周年拼盘", False)):
            for words, st in ((f"非常抱歉，原定{DAY.month}月{DAY.day}日的{title}因故取消，已购票的朋友将全额退款", "cancelled"), (f"非常抱歉，原定{DAY.month}月{DAY.day}日的{title}因故延期，新的时间另行通知", "postponed")):
                want = (st, []) if ours else (None, ["甲星Alpha"] if st == "cancelled" else [])
                for way in ("另发一条", "转发自己"):
                    e = engine(); e.cast.crew = lambda home: [{"n": "小红", "r": "Red", "u": "9", "a": "小红_甲星Alpha", "c": "", "s": ""}]
                    if way == "转发自己":
                        x, = self.again(e, text.format(title), words, "甲星Alpha")
                    else:
                        e.ingest_post(post(text=text.format(title), author="甲星Alpha", id="wb:1:0", url="https://weibo.com/1/A"), "团体", silent=True)
                        e.ingest_post(post(text=words, author="甲星Alpha", id="wb:2:0", url="https://weibo.com/1/B"), "团体"); x, = e.store.events()
                    self.assertEqual((x["status"], list(x.get("out") or [])), want, (title, words, way))

    def test_loose_cancel_notice(self):
        e = engine()
        e.ingest_post(post(text="非常抱歉，本次演出取消，退票方式稍后公布"), "主催")
        self.assertTrue(e.sent[0][3])

    def test_city_filter_and_favourite(self):
        t = TEXT + "\n地点：上海 某剧场"
        e = engine(push={"cities": ["广州"]})
        e.ingest_post(post(t), "主催")
        self.assertEqual(e.sent, [])
        e = engine(push={"cities": ["广州"], "groups": ["kiraneko"]})
        e.ingest_post(post(t), "主催")
        self.assertTrue(e.sent[0][3])

    def test_unknown_city_still_pushes(self):
        e = engine(push={"cities": ["广州"]})
        e.ingest_post(post(), "主催")
        self.assertEqual(len(e.sent), 1)

    def test_board_edit_pushes_only_new_line_with_details(self):
        e = engine()
        d = f"{DAY.month}/{DAY.day}"
        def raw(n): return "<br />".join(f'{d} 上海 某演出 Vol.{i} <a href="https://weibo.com/77/{i}">网页链接</a>' for i in range(1, n + 1))
        def board(n): return post(text="总表", author="地下偶像相关揭示板", uid="7716940453", raw=raw(n), id=f"wb:9:{n}")
        wb = mock.Mock()
        e._take_posts(wb, [board(6)], "b", e.role_of)
        self.assertEqual((e.sent, len(e.store.events())), ([], 6))
        wb.original.return_value = post(author="新主催A", uid="42", text=f"【某演出 Vol.7】\n{DAY:%Y.%m.%d}\n地点：上海 某馆\nOPEN 13:00 START 13:30\n预售票 66元")
        with mock.patch("time.sleep"):
            e._take_posts(wb, [board(7)], "b", e.role_of)
        self.assertEqual(len(e.sent), 1)
        self.assertIn("预售票66", e.sent[0][1])
        self.assertIn({"name": "新主催A", "uid": "42", "role": "主催", "auto": True}, e.cfg["weibo"]["accounts"])

    def test_sale_reminder_once(self):
        e = engine()
        e.ingest_post(post(), "主催", silent=True)
        e.store.patch(1, sale_at=(now() + dt.timedelta(minutes=9)).isoformat(timespec="minutes"))
        e.remind_sales(); e.remind_sales()
        self.assertEqual(len(e.sent), 1)

    def test_loops_go_on_after_an_error(self):
        """排下一件事、查开票时出了错：记在「信息源状态」里，等一分钟接着跑。"""
        e, waits, ran = engine(), [], []

        def jobs(wb):
            ran.append(e.round_no)
            if len(ran) == 1:
                raise ValueError("坏了")
            yield "微博·甲", lambda: 1
            yield None, None
        e.stop = mock.Mock(is_set=lambda: len(waits) > 2, wait=lambda s: waits.append(s))
        with mock.patch.object(e, "weibo_jobs", jobs), self.assertLogs("radar"):
            e.weibo_loop()
        self.assertEqual((ran, waits[0]), ([0, 1], 60))
        self.assertEqual({n: h["ok"] for n, h in e.health.items()}, {"微博任务": True, "微博·甲": True})
        self.assertEqual((e.health["微博任务"]["last_ok"], bool(e.health["微博·甲"]["last_ok"])), (None, True))  # 网页顶上「多久前刚巡逻完」只看抓取来源
        waits.clear()
        with mock.patch.object(e, "remind_sales", side_effect=[ValueError("坏了"), None, None]), mock.patch.object(e, "heed_hand"), self.assertLogs("radar"):
            e.reminder_loop()
        self.assertEqual((waits, e.health["开票提醒"]["ok"], e.health["开票提醒"]["last_ok"]), ([60, 30, 30], True, None))
        for _ in range(5):
            e._mark("开票提醒", False, "坏了")
        self.assertEqual([s[:2] for s in e.sent], [("开票提醒出错了", "连续 5 次出错：坏了")])

    def test_candidates_learned(self):
        e = engine()
        e.ingest_post(post(author="某拼盘主办"), "微博")
        self.assertEqual({c["name"] for c in e.store.candidates()}, {"某拼盘主办"})

    def test_a_repost_about_one_of_two_shows_that_day(self):
        """她转发甲场的原帖说「周几TT有调整」，同一天还有乙场：改的是甲场，乙场不提醒。"""
        e = engine()
        ev, day = self.show(e)
        week, who = "周" + "一二三四五六日"[day.weekday()], ev["lineup"][0]
        e.store.upsert({"title": "别处的夜场", "date": day.isoformat(), "city": "上海", "venue": "别的剧场", "start": "21:00", "lineup": [who], "prices": [], "tags": []}, {"kind": "主催", "author": "别的主催", "url": "https://weibo.com/7/B", "at": now().isoformat(), "delay": 0})
        self.assertEqual(len(e.store.events()), 2)
        e.heed([{**post(bid="B", id="wb:7:B", url="https://weibo.com/7/B", author="别的主催", text="【别处的夜场】时间表公开"), "said": {"author": f"{who}_Official", "at": now(), "text": f"{week}TT有调整，别记错时间哟", "url": "https://weibo.com/9/SAY"}}])
        self.assertEqual({x["title"]: bool(x.get("tt_note")) for x in e.store.events()}, {ev["title"]: False, "别处的夜场": True})

    def test_two_groups_whose_names_only_look_alike(self):
        """永昼Eternal、永恆劇場_ETERNAL 是两个团：一家说来不了、改时间，不记到另一家的场次上。"""
        for text in ("永昼Eternal因故无法出席明天的演出", "明天TT有调整，别记错时间哟"):
            for home, want in (({"永昼Eternal": "8", "永恆劇場_ETERNAL": "9"}, 0), ({"永昼Eternal": "8"}, 1)):
                e = engine(); ev, day = self.show(e); e.store.patch(ev["id"], lineup=["永恆劇場_ETERNAL", "MOMENTIA"])
                with mock.patch.object(e.homes, "of", side_effect=home.get):
                    e.heed([post(text=text.replace("明天", f"{day.month}月{day.day}日"), author="永昼Eternal", uid="8", bid="Z", url="https://weibo.com/8/Z")])
                x, = e.store.events(); self.assertEqual((bool(x.get("out") or x.get("tt_note")), len(e.sent)), (bool(want), want), (text, home))


class Coverage(unittest.TestCase):
    """主催名单齐不齐：内置名单、锁住的主页、自动发现、秀动主办方核对。"""
    ACC = {"name": "MOMENTIA", "uid": "7", "role": "主催"}

    def test_builtin_list_merges_once(self):
        cfg = merge_config(json.loads(json.dumps(DEFAULTS)), {})
        n = add_builtin_accounts(cfg)
        acc = cfg["weibo"]["accounts"]
        self.assertGreater(n, 80)
        self.assertEqual(len({a["uid"] for a in acc}), len(acc))
        acc.pop()
        self.assertEqual((add_builtin_accounts(cfg), len(acc)), (0, n + 3))

    def test_locked_page_is_not_mistaken_for_no_news(self):
        wb = sources.Weibo()
        wb._json = lambda *a, **k: {"cards": [{"card_type": 7, "name": "登录注册后查看更多微博"}]}
        self.assertRaises(sources.Locked, wb.timeline, "7")
        wb._json = lambda *a, **k: {"cards": []}
        self.assertEqual(wb.timeline("7"), [])

    def test_locked_account_falls_back_to_search(self):
        e = engine(weibo={"gap": 0})
        wb = mock.Mock(logged_in=False)
        wb.timeline.side_effect = sources.Locked("锁")
        wb.search.return_value = [post(uid="7", author="MOMENTIA"), post(uid="8", id="wb:9", author="路人")]
        self.assertEqual([p["uid"] for p in e._account_posts(wb, self.ACC)], ["7"])
        self.assertEqual(e.access, {"7": "search"})
        wb.search.return_value = []
        e._account_posts(wb, self.ACC)
        self.assertEqual((e.access["7"], wb.timeline.call_count), ("blind", 1))
        wb.search.side_effect = lambda w: [post(uid="7", author="MOMENTIA")] if "偶像" in w else []
        e._account_posts(wb, self.ACC)
        wb.search.reset_mock()
        e._account_posts(wb, self.ACC)
        said = [c.args[0] for c in wb.search.call_args_list]  # 上回找得到的词，再加一个轮着换的：只用一个词会漏掉新帖
        self.assertEqual((e.access["7"], said[0], len(set(said))), ("search", "MOMENTIA 偶像", 2))

    def test_login_unlocks_immediately(self):
        e = engine(weibo={"gap": 0})
        e.locked, e.access = {"7": __import__("time").time()}, {"7": "blind"}
        self.assertTrue(e._connect("SUB=x").logged_in)
        wb = mock.Mock(logged_in=True)
        wb.timeline.return_value = [post(uid="7", author="MOMENTIA")]
        self.assertEqual(len(e._account_posts(wb, self.ACC)), 1)
        self.assertEqual((e.access["7"], wb.search.called), ("open", False))

    def test_new_organizer_found_by_bio(self):
        e = engine()
        names = lambda: [a["name"] for a in e.cfg["weibo"]["accounts"]]
        e.ingest_post(post(author="某偶像厂牌", uid="77", bio="某地偶像活动主办厂牌"), "微博")
        self.assertIn("某偶像厂牌", names())
        e.ingest_post(post(author="路人甲", uid="78", bio="吃饭睡觉"), "微博")
        self.assertNotIn("路人甲", names())
        self.assertIn("路人甲", [c["name"] for c in e.store.candidates()])

    def test_trace_finds_organizer_of_showstart_only_event(self):
        e = engine()
        item = {"id": "ss:1", "url": "https://www.showstart.com/event/1", "title": "闪耀偶像日 TiARA FES VOL.24", "date": DAY.isoformat(),
                "start": "15:00", "city": "太原", "venue": "The Boo", "price": 80, "lineup": []}
        self.assertIsNone(e.ingest_showstart(item, silent=True))  # 名字里只写了「偶像」，看不出是谁办的
        e.store.learn_groups(["Vitaleet"])
        ev = e.ingest_showstart({**item, "lineup": ["Vitaleet"]}, silent=True)
        t = f"「闪耀偶像日 TiARA FES VOL.24」\n{DAY:%Y年%m月%d日}\nOPEN 14:30 / START 15:00\n地点:The Boo\n预售 80 现场 100"
        wb = mock.Mock()
        wb.search.return_value = [post(text=t, author="TiARA_Official", uid="70", bio="")]
        e._trace(wb, ev)
        self.assertIn("TiARA_Official", [a["name"] for a in e.cfg["weibo"]["accounts"]])
        got, = e.store.events()
        self.assertEqual((got["traced"], len(got["sources"])), (True, 2))

    def test_failed_post_is_retried(self):
        e = engine()
        e.store.meta("seeded:c", "1")
        wb, real = mock.Mock(), e.ingest_post
        e.ingest_post = mock.Mock(side_effect=RuntimeError("临时故障"))
        e._take_posts(wb, [post()], "c", lambda p: "主催")
        self.assertEqual(e.sent, [])
        e.ingest_post = real
        e._take_posts(wb, [post()], "c", lambda p: "主催")
        self.assertEqual(len(e.sent), 1)

    def test_new_board_line_is_pushed_even_if_detail_fails(self):
        e = engine()
        wb = mock.Mock()
        wb.original.side_effect = sources.Blocked("HTTP 432")
        line = {"day": None, "date": DAY.isoformat(), "open": None, "start": None, "city": "广州", "venue": None, "prices": [], "lineup": [], "tags": [],
                "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None, "title": "冬夜拼盘", "detail_url": "https://weibo.com/1/x"}
        with mock.patch("radar.engine.time.sleep"):
            e.ingest_roundup([line], post(), silent=False, wb=wb)
        self.assertEqual(len(e.sent), 1)

    def test_search_ignores_ordinary_shows(self):
        e = engine()
        plain = f"【某某摇滚乐队巡演】\n{DAY:%Y年%m月%d日}\nOPEN 19:00 / START 20:00\n地点:某某LIVE\n预售 80 现场 100"
        self.assertEqual(e.ingest_post(post(text=plain, author="某场地"), "场地"), [])
        self.assertEqual(e.ingest_post(post(text=plain + "\n地下偶像拼盘", author="某场地"), "场地"), [])  # 没说是谁
        self.assertEqual(len(e.ingest_post(post(text=plain + "\n地下偶像拼盘 女团专场", author="某场地"), "场地")), 1)

    def test_showstart_hosts_are_checked_against_list(self):
        html = ('<a href="/host/list">厂牌</a><div class="title"><i></i>演出主办方</div><div><a href="/host/1"><div class="name" data-v>MOMENTIA</div></a>'
                '<a href="/host/2"><div class="name">某家没见过的主办</div></a></div>')
        self.assertEqual(sources.parse_showstart_hosts(html), {"MOMENTIA": "host", "某家没见过的主办": "host"})
        one = lambda kind, name: f'<div class="title-2">演出主办方</div> <a href="/{kind}/24" class="item"><div class="bd"><div class="name" data-v>{name}</div></div></a><div class="title-2">演出详情</div><a href="/artist/9"><div class="name">别的艺人</div></a>'
        self.assertEqual([sources.parse_showstart_hosts(one(*x)) for x in (("venue", "新世界树剧场"), ("artist", "UltimaIdols"))], [{"新世界树剧场": "venue"}, {"UltimaIdols": "artist"}])
        e = engine()
        e._sleep = lambda s: None
        ev = e.ingest_post(post(), "主催")[0]
        with mock.patch.object(sources, "showstart_hosts", return_value={"MOMENTIA": "host", "七韵": "host", "某家没见过的主办": "host", "某某LIVE": "venue", "新来的团": "artist"}):
            e._check_hosts({**ev, "lineup": ["新来的团"]}, "u")
        self.assertIn("某家没见过的主办", [c["name"] for c in e.store.candidates()])
        self.assertFalse({"MOMENTIA", "七韵", "某某LIVE", "新来的团"} & {c["name"] for c in e.store.candidates()})  # 场馆、台上的团都不是主办
        self.assertNotIn("某某LIVE", e.store.events()[0]["hosts"])

    def test_no_48_or_overground_from_any_source(self):
        e = engine()
        t = TEXT.replace("Nemuless IDOL World~暮れ明けDay&Night~", "SNH48 GROUP 新年演唱会")
        for kind in ("主催", "团体", "微博"):
            self.assertEqual(e.ingest_post(post(text=t), kind), [])
        self.assertEqual(e.ingest_post(post(author="CGT48-某成员"), "微博"), [])
        self.assertEqual(e.sent, [])

    def test_prune_removes_old_mistakes_only(self):
        e = engine()
        add_builtin_accounts(e.cfg)
        base = {"day": None, "date": DAY.isoformat(), "open": None, "start": None, "city": "广州", "venue": None, "prices": [], "lineup": []}
        for i, (title, kind) in enumerate((("千禧偶像回忆杀演唱会", "秀动"), ("某歌手《Idol》巡演", "秀动"), ("绮丽偶像日mini Vol.9", "秀动"),
                                           ("冬夜特别公演", "主催"), ("AKB48 粉丝见面会", "获批"))):
            e.store.upsert({**base, "title": title}, {"kind": kind, "author": kind, "url": f"u{i}", "at": now().isoformat()})
        self.assertEqual(e.prune(), 3)
        self.assertEqual({x["title"] for x in e.store.events()}, {"绮丽偶像日mini Vol.9", "冬夜特别公演"})

    def test_same_org(self):
        self.assertTrue(same_org("绮丽偶像日KFC", "绮丽偶像日KileFestivalCity"))
        self.assertFalse(same_org("星极STUDIO", "星辰iDols"))

    def test_a_first_look_that_failed_is_tried_again(self):
        """主催原帖、按演出名反查，头一次请求超时：不算看过，下次再读；读到的 404 才算。"""
        for boom, want in ((TimeoutError("timed out"), None), (sources.Blocked("HTTP 418"), None), (urllib.error.HTTPError("u", 404, "", {}, None), str)):
            e = engine(); wb = mock.Mock()
            wb.original.side_effect = boom
            with mock.patch.object(e, "_rest"), self.assertRaises(type(boom)):
                e.visit(wb, "https://weibo.com/7/RwAbCdEfG", "主催")
            self.assertEqual(bool(e.store.meta("visit:RwAbCdEfG")), bool(want), boom)
        e = engine(); e.store.learn_groups(["Vitaleet"]); wb = mock.Mock()
        ev = e.ingest_showstart({"id": "ss:1", "url": "https://www.showstart.com/event/1", "title": "闪耀偶像日 TiARA FES VOL.24", "date": DAY.isoformat(), "start": "15:00", "city": "太原", "venue": "The Boo", "price": 80, "lineup": ["Vitaleet"]}, silent=True)
        wb.search.side_effect = TimeoutError("timed out")
        for n in range(8):
            with self.assertRaises(TimeoutError): e._trace(wb, ev)
            self.assertEqual(bool(e.store.events()[0].get("traced")), n >= 6, n)  # 一直不成的，几次以后不再试


class Sources(unittest.TestCase):
    def test_weibo_retweet_uses_original(self):
        orig = {"id": 2, "bid": "B", "created_at": "Wed Dec 23 05:37:00 +0800 2026", "text": "原帖<br />正文",
                "user": {"id": 9020801408, "screen_name": "眠梦莉丝IDOLworks"}}
        p, = sources.Weibo("x")._posts([{"id": 1, "text": "转", "user": {"id": 7, "screen_name": "揭示板"}, "retweeted_status": orig}])
        self.assertEqual((p["author"], p["text"], p["at"]), ("眠梦莉丝IDOLworks", "原帖\n正文", dt.datetime(2026, 12, 23, 5, 37)))

    def test_showstart_list(self):
        html = ('<a href="/event/291573" class="show-item item"><div class="title">冬日偶像祭</div><div class="artist">艺人：KiraNeko/Seafoam</div>'
                '<div class="price">价格：<span>¥49起</span></div><div class="time">时间：2026/12/31 16:00</div>'
                '<div class="addr"><i class="el-icon-location"></i>[上海]某LIVE</div></a>')
        i, = sources.parse_showstart(html)
        self.assertEqual((i["date"], i["start"], i["city"], i["venue"], i["price"], i["lineup"]),
                         ("2026-12-31", "16:00", "上海", "某LIVE", 49, ["KiraNeko", "Seafoam"]))

    def test_approval_links(self):
        i = "0" * 32
        html = f'<a href="javascript:void(0)" onclick="show(\'{i}\')">某演出</a><a href="/about">关于</a>'
        l, = sources.approval_links("http://wsbs.wgj.sh.gov.cn/a/web/welcome/index!toResultNotice.action?flag=1", html, "getDocumentinfobyId")
        self.assertEqual(l["url"], f"http://wsbs.wgj.sh.gov.cn/a/web/welcome/index!getDocumentinfobyId.action?id={i}")


class Talk(unittest.TestCase):
    def test_only_the_authors_own_comments(self):
        wb, at = sources.Weibo(""), "Sat Dec 26 09:00:00 +0800 2026"
        link = '<a href="https://weibo.cn/sinaurl?u=https%3A%2F%2Fwap.showstart.com%2Fpages%2Factivity%2Fdetail%2Fdetail%3FactivityId%3D319119">网页链接</a>'
        rows = {"data": [{"id": 5, "text": "想去", "user": {"id": 2}, "created_at": at}, {"id": 6, "text": "票务链接：" + link, "user": {"id": 1}, "created_at": at, "pic": {"pid": "abc"}}]}
        with mock.patch.object(wb, "_json", return_value=rows):
            c, = wb.comments({"id": "wb:9:0", "uid": "1", "url": "https://weibo.com/1/X"})
        self.assertEqual((c["links"], c["pics"], c["url"]), (["https://wap.showstart.com/pages/activity/detail/detail?activityId=319119"], ["abc"], "https://weibo.com/1/X"))

    def test_what_was_said_when_reposting_is_kept(self):
        user = lambda i, n: {"id": i, "screen_name": n}
        at = "Sat Dec 26 09:00:00 +0800 2026"
        p, = sources.Weibo("")._posts([{"id": 2, "bid": "B", "text": "周六 TT 有调整", "user": user(9, "某团"), "created_at": at, "retweeted_status": {"id": 1, "bid": "A", "text": "本周信息", "user": user(9, "某团"), "created_at": at}}])
        self.assertEqual((p["bid"], p["said"]["text"], p["said"]["url"]), ("A", "周六 TT 有调整", "https://weibo.com/9/B"))


class Web(unittest.TestCase):
    def setUp(self):
        self.e = engine(access_key="secret-key", port=0, weibo={"cookie": "SUB=private"}, push={"bark_key": "private"})
        self.srv = make_server(self.e, lambda: None)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_port}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def call(self, path, data=None, key="secret-key"):
        req = urllib.request.Request(self.base + path, json.dumps(data).encode() if data is not None else None,
                                     {"Cookie": f"radar_key={key}", "Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
            return r.read().decode()

    def test_requires_key(self):
        for path, data in (("/api/state", None), ("/api/settings", {"cities": []})):
            with self.assertRaises(urllib.error.HTTPError) as c:
                self.call(path, data, key="wrong")
            self.assertEqual(c.exception.code, 401)

    def test_paste_and_state(self):
        r = json.loads(self.call("/api/paste", {"text": TEXT, "city": "广州"}))
        self.assertTrue(r["ok"])
        state = self.call("/api/state")
        self.assertNotIn("private", state)

    def test_a_whole_curl_command_is_a_login(self):
        for raw in ("SUB=abc; SUBP=1", "curl 'https://m.weibo.cn/' \\  -H 'accept: */*' \\  -b 'SUB=abc; SUBP=1' \\  -H 'x: y'", 'curl ^"https://m.weibo.cn/^" ^  -H ^"cookie: SUB=abc; SUBP=1^" ^  -H ^"x: y^"'):
            self.assertTrue(json.loads(self.call("/api/settings", {"cookie": raw}))["config"]["cookie_set"])
            self.assertEqual(self.e.cfg["weibo"]["cookie"], "SUB=abc; SUBP=1")
        with self.assertRaises(urllib.error.HTTPError) as c:  # 没登录就复制的：说一声，原来的留着
            self.call("/api/settings", {"cookie": "curl 'https://m.weibo.cn/' -b 'SUBP=1; MLOGIN=0'"})
        self.assertIn("没有微博的登录信息", json.loads(c.exception.read())["error"])
        self.assertEqual(self.e.cfg["weibo"]["cookie"], "SUB=abc; SUBP=1")
        self.call("/api/settings", {"cookie": ""})
        self.assertEqual(self.e.cfg["weibo"]["cookie"], "")

    def test_home_screen_icon_opens_without_login(self):
        page = self.call("/")
        path = page.split('rel="manifest" href="')[1].split('"')[0]
        self.assertEqual(json.loads(self.call("/" + path, key="none"))["start_url"], "/?key=secret-key")
        self.assertEqual(json.loads(self.call("/manifest.webmanifest", key="none"))["start_url"], "./")  # 没口令的人拿不到口令

    def test_lan_address(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value.getsockname.side_effect = [("198.18.0.1", 1), ("10.8.0.2", 1), ("192.168.1.20", 1), ("192.168.1.20", 1), ("59.66.1.2", 1)]
        with mock.patch("radar.__main__.socket.socket", return_value=fake), \
                mock.patch("radar.__main__.socket.gethostbyname_ex", side_effect=OSError):
            self.assertEqual(lan_ips(), ["192.168.1.20", "10.8.0.2", "59.66.1.2"])

    def test_nanjing_road_is_in_shanghai(self):
        self.assertEqual(find_city("新世界树剧场 (南京西路2-68号)"), "上海")
        self.assertEqual((find_city("沈阳中街盛京龙城商场内二楼"), find_city("某馆(沈阳路2号)"), find_city("天津街某馆")), ("沈阳", None, None))
        self.assertIsNone(find_city("某剧场（南京东路100号）"))
        self.assertEqual((find_city("南京 1865 创意园"), find_city("北京路步行街 广州某馆")), ("南京", "广州"))
        e = engine()
        base = dict(day=None, date=DAY.isoformat(), open=None, start="19:30", prices=[], tags=[], sale_at=None, ticket_url=None, ticket_hint=None, status=None, lineup=[])
        src = {"kind": "团体", "author": "4EYEZ_Official", "url": "u1", "at": "", "delay": 0}
        e.store.upsert({**base, "title": "見えてるか?", "city": "南京", "venue": "新世界树剧场"}, src)
        e.store.upsert({**base, "title": "見えてるか? 4EYEZ 1st Anniversary One-Man Live", "city": "上海", "venue": None}, {**src, "kind": "揭示板", "url": "u2"})
        e.store.upsert({**base, "title": "呆素鸡 2027 年卡 · 启航开售", "city": "杭州", "venue": None}, {**src, "kind": "微博", "url": "u3"})
        self.assertEqual(e.prune(), 2)
        self.assertEqual([x["city"] for x in e.store.events()], ["上海"])

    def test_bark_link(self):
        apply_settings(self.e.cfg, {"bark": "https://bark.example.com/abc123/推送内容"})
        self.assertEqual((self.e.cfg["push"]["bark_server"], self.e.cfg["push"]["bark_key"]), ("https://bark.example.com", "abc123"))
        for given in ("“https://api.day.app/abc123”", "推送：https://api.day.app/abc123?sound=bell", " https://api.day.app/abc123/\n", "abc123"):
            apply_settings(self.e.cfg, {"bark": given})
            self.assertEqual(self.e.cfg["push"]["bark_key"], "abc123", given)

    def test_weibo_links_open_the_app(self):
        """推送里的微博链接换成微博 App 接得住的那种，别的链接不动。"""
        sent = []
        with mock.patch("radar.engine.urllib.request.urlopen", side_effect=lambda r, timeout=0: sent.append(json.loads(r.data)["url"]) or mock.MagicMock()):
            e = Engine({**DEFAULTS, "push": {**DEFAULTS["push"], "bark_key": "x" * 22}}, Store(":memory:"))
            for u in ("https://weibo.com/9020801408/RxirTwDvG", "https://weibo.com/u/9020801408", "https://www.showstart.com/event/319212", ""):
                e.push("a", "b", u)
        self.assertEqual(sent, ["https://m.weibo.cn/status/RxirTwDvG", "https://weibo.com/u/9020801408", "https://www.showstart.com/event/319212", ""])

    def test_a_warning_counts_only_when_it_was_sent(self):
        """来源掉线的提醒没发成，下次接着发；发成了就不再响。"""
        e, sent, fail = Engine(json.loads(json.dumps(DEFAULTS)), Store(":memory:")), [], ["断网"]
        with mock.patch.object(e, "push", side_effect=lambda t, *a, **k: sent.append(t) or list(fail)):
            for _ in range(6):
                e._mark("微博主页", False, "HTTP 502")
            self.assertEqual(sent, ["信息源异常：微博主页"] * 2)
            fail.clear()
            for _ in range(4):
                e._mark("微博主页", False, "HTTP 502")
        self.assertEqual(len(sent), 3)

    def test_push_error_says_why_without_the_key(self):
        e = Engine(merge_config(json.loads(json.dumps(DEFAULTS)), {"push": {"bark_key": "mySecretKey"}}), Store(":memory:"))
        boom = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO('{"message":"failed to get device token [mySecretKey]"}'.encode()))
        with mock.patch("radar.engine.urllib.request.urlopen", side_effect=boom), self.assertLogs("radar") as logs:
            err, = e.push("t", "b")
        self.assertIn("failed to get device token [***]", err)
        self.assertNotIn("mySecretKey", "".join(logs.output) + err)


if __name__ == "__main__":
    unittest.main()
