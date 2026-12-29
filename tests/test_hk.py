import datetime as dt
import gzip
import json
import tempfile
import unittest
from http.client import HTTPException
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from radar import hk, sources, tw
from radar.store import Store

DAY = "2099-01-02"
OFFERS = [{"name": "𝐕𝐈𝐏", "price": 550, "availability": "https://schema.org/SoldOut", "validFrom": "2020-01-01T22:00:00+08:00", "validThrough": "2020-02-01T23:59:00+08:00"},
          {"name": "Normal", "price": 250, "availability": "https://schema.org/InStock", "validFrom": "2020-01-01T22:00:00+08:00", "validThrough": "2099-01-01T23:59:00+08:00"},
          {"name": "當日", "price": 300, "availability": "https://schema.org/PreSale", "validFrom": f"{DAY}T00:00:00+08:00", "validThrough": "2099-01-03T00:00:00+08:00"}]


def show(**k):
    return {"@type": "Event", "name": "【某某Fes Vol.1】", "eventStatus": "https://schema.org/EventScheduled", "startDate": f"{DAY}T19:00:00+08:00", "doorTime": f"{DAY}T18:30:00+08:00", "location": {"name": "CHAMAME"},
            "performer": [{"name": "Meltys"}, {"name": "ChottoCrazy"}, {"name": "新团"}], "organizer": {"name": "某主办"}, "offers": OFFERS, **k}


class HongKong(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        book = Path(self.tmp.name) / "hk.json"
        book.write_text(json.dumps({"hosts": ["Reversi-アイドル計画"], "groups": [["Melty S", "meltys-official", "", "Meltys"], ["Chotto Crazy", "", "chottocrazy_r"]],
                                    "shows": [{"slug": "a", "title": "某生誕祭", "date": "2099-01-05", "open": "19:00", "start": "19:30", "venue": "茶豆", "prices": [["早鸟票", 200, "2020-01-01T00:00"], ["普通票", 250], ["当日票", 280]],
                                               "url": "https://forms.gle/x", "host": "某人", "lineup": ["Chotto Crazy", "甲"], "end": "22:30"}]}), "utf-8")
        self.store, self.web, self.asked = Store(":memory:"), {"ONE": show()}, []
        self.desk = hk.Desk(self.store, book)

    def ask(self, url):
        self.asked.append(url)
        if url.endswith("/events"):
            return "".join(f'{{\\"event_id\\":1,\\"event_path\\":\\"{p}\\",\\"name\\":\\"x\\",\\"event_start_date\\":\\"{d["startDate"][:10]}T11:00:00.000Z\\"}}' for p, d in self.web.items())
        return f'<script type="application/ld+json">{json.dumps(self.web[url.rsplit("/", 1)[1]])}</script>'

    def read(self):
        with mock.patch.object(hk, "_get", self.ask):
            return self.desk.refresh()

    def events(self, rows=()):
        return tw.Hub(self.store).events(list(rows))

    def test_read(self):
        self.assertEqual(self.read(), 2)
        a, b = self.events()
        self.assertEqual((a["title"], a["city"], a["date"], a["open"], a["start"], a["venue"], a["sell"], a["shop"]), ("某某Fes Vol.1", "香港", DAY, "18:30", "19:00", hk.ROOM, 1, "Hz Event"))
        self.assertEqual(a["lineup"], ["Melty S", "Chotto Crazy", "新团"])
        self.assertEqual(a["prices"], [{"name": "普通票", "price": 250, "cur": "HK$"}, {"name": "当日票", "price": 300, "cur": "HK$"}])
        self.assertEqual(a["who"], {"Chotto Crazy": "https://www.instagram.com/chottocrazy_r/"})
        self.assertEqual((b["title"], [p["name"] for p in b["prices"]], b["shop"]), ("某生誕祭", ["普通票", "当日票"], "Google 表单"))
        self.assertFalse({"slug", "slugs", "ig", "poster", "card"} & (a.keys() | b.keys()))
        self.assertEqual(self.read(), 0)
        self.assertEqual([e["id"] for e in self.events()], [a["id"], b["id"]])

    def test_poster(self):
        """活动页上有海报的，封面就用它；别处的图不取。"""
        self.web = {"ONE": show(image=hk.IMG + "posters/1.jpg"), "TWO": show(name="另一场", startDate="2099-02-01T19:00:00+08:00", image="https://example.com/2.jpg")}
        self.read()
        hub, got = tw.Hub(self.store, Path(self.tmp.name)), []
        with mock.patch.object(tw, "http", lambda u, *a, **k: got.append(u) or (None, b"\xff\xd8\xff...")):
            hub.posters()
        self.assertEqual(set(got), {hk.IMG + "posters/1.jpg"})
        a, b, c = hub.events([])
        self.assertEqual((a["big"], (hub.dir / f"{a['pic']}.jpg").exists(), "pic" in b, "pic" in c), (1, True, False, False))

    def test_changes(self):
        """改时间、改票价跟着变；网站读不到就用上次的。"""
        self.read()
        one = self.events()[0]["id"]
        self.web["ONE"]["startDate"], self.web["TWO"] = f"{DAY}T20:00:00+08:00", show(name="另一场", startDate="2099-02-01T19:00:00+08:00")
        self.assertEqual(self.read(), 2)
        self.assertEqual([(e["title"], e["start"]) for e in self.events()], [("某某Fes Vol.1", "20:00"), ("某生誕祭", "19:30"), ("另一场", "19:00")])
        self.assertEqual(self.events()[0]["id"], one)
        with mock.patch.object(hk, "_get", side_effect=OSError):
            self.desk.refresh()
        self.assertEqual(len(self.events()), 3)
        self.web["ONE"]["eventStatus"] = "https://schema.org/EventCancelled"
        self.read()
        self.assertEqual(self.events()[0]["status"], "cancelled")

    def test_ours(self):
        """不认识的主办和阵容不上网页。"""
        self.web = {"A": show(performer=[{"name": "甲"}, {"name": "乙"}, {"name": "丙"}, {"name": "Meltys"}]), "B": show(performer=[{"name": "甲"}], organizer={"name": "Reversi-アイドル計画 "})}
        self.read()
        self.assertEqual([e["lineup"] for e in self.events()], [["甲"], ["Chotto Crazy", "甲"]])

    def test_tickets(self):
        """还没开票的写开票时间，卖完的写售罄。"""
        late = [{**OFFERS[1], "availability": "https://schema.org/PreSale", "validFrom": "2098-12-01T20:00:00+08:00"}, OFFERS[2]]
        self.web = {"A": show(offers=late), "B": show(offers=[{**OFFERS[1], "availability": "https://schema.org/SoldOut"}]), "C": show(offers=[OFFERS[0], OFFERS[2]], location={"name": "以電郵通知"})}
        self.read()
        a, b, c = self.events()[:3]
        self.assertEqual((a["sale_at"], a["on_sale"], a["sell"]), ("2098-12-01T20:00", False, 0))
        self.assertEqual((b["ticket_hint"], b["on_sale"], b["sell"], len(b["prices"])), ("已售罄", True, 0, 1))
        self.assertEqual((c["ticket_hint"], c["venue"], [p["name"] for p in c["prices"]]), (f"预售已截止，{hk.MAIL}", None, ["当日票"]))

    def test_same(self):
        """微博上已经收过的同一场不重复放。"""
        self.read()
        mine = {"date": "2099-01-05", "city": "香港", "title": "某生誕祭", "venue": "茶豆", "start": "19:30", "lineup": [], "sources": []}
        self.assertEqual([e["title"] for e in self.events([mine])], ["某某Fes Vol.1"])

    def test_the_one_whose_day_it_is(self):
        """名单只写嘉宾时，演出名里的寿星排在最前；认不出是谁的不加。"""
        gang = [{"name": "ChottoCrazy"}, {"name": "甲"}]
        self.web = {"A": show(name="Meltys2027初生誕祭 【夜】", performer=gang), "B": show(name="陌生人2027生誕祭", performer=gang), "C": show(name="Melty S 2027生誕祭", performer=[*gang, {"name": "Meltys"}])}
        self.read()
        self.assertEqual([e["lineup"] for e in self.events()][:3], [["Melty S", "Chotto Crazy", "甲"], ["Chotto Crazy", "甲"], ["Chotto Crazy", "甲", "Melty S"]])

    def test_filled_in(self):
        """微博那条缺的购票入口、截止时间和阵容，照核对过的补；票价改过的照微博；取消出演的不补回来。"""
        self.read()
        hub, mine = tw.Hub(self.store), {"date": "2099-01-05", "city": "香港", "title": "某生誕祭", "venue": "茶豆", "start": "19:30", "lineup": ["甲", "乙"], "sources": [], "ticket_url": None, "ticket_hint": None, "prices": []}
        ours, = [e for e in self.desk.listed()]
        got, moved, off = hub.fill([mine, {**mine, "prices": [{"name": "普通票", "price": 1, "cur": "HK$"}]}, {**mine, "out": ["Chotto Crazy"], "ticket_url": "https://a.b/"}])
        self.assertEqual((got["ticket_url"], got["shop"], got["lineup"]), ("https://forms.gle/x", "Google 表单", ["Chotto Crazy", "甲", "乙"]))
        self.assertEqual([p["price"] for p in got["prices"]], [p["price"] for p in hk.today(ours)["prices"]])
        self.assertEqual(ours["end"], "22:30")
        self.assertEqual((moved["ticket_url"], moved["prices"][0]["price"]), ("https://forms.gle/x", 1))
        self.assertEqual((off["ticket_url"], off["lineup"], off["prices"]), ("https://a.b/", ["甲", "乙"], []))
        self.assertEqual(hub.fill([{**mine, "city": "广州"}])[0]["lineup"], ["甲", "乙"])

    def test_words(self):
        self.assertEqual([hk.ticket(x) for x in ("𝐍𝐨𝐫𝐦𝐚𝐥", "vip", "Early", "𝐃𝐨𝐨𝐫", "前方チケット")], ["普通票", "VIP", "早鸟票", "当日票", "前方チケット"])
        self.assertEqual([hk.ticket(x) for x in ("Priority Entry", "優先票", "Referral", "學生票", "女性", "General Admission", "SVIP", "VIP門票", "一般預購", "攝影劵")], ["优先入场", "优先入场", "推荐票", "学生票", "女性票", "普通票", "SVIP", "VIP门票", "普通票", "摄影券"])
        self.assertEqual(hk.tidy("宮崎なおみ2027生誕祭\u200e ꒦꒷꒷꒦꒷ 【𝑴𝒆𝒍𝒕𝒚 𝑵𝒆𝒄𝒓𝒐𝒎𝒂𝒏𝒄𝒚🐈\u200d⬛🎀 ❤️︎ 】"), "宮崎なおみ2027生誕祭 【Melty Necromancy】")
        self.assertEqual([hk.tidy(x) for x in ("N!Ǝꓤ", "KN♡CK-KNOCK", "Ks♡ME")], ["N!Ǝꓤ", "KN♡CK-KNOCK", "Ks♡ME"])

    def test_book(self):
        """清单里的写法都能用。"""
        rows = hk.Desk(self.store).listed()
        self.assertEqual([(e["title"], e["day"]) for e in rows if "araara" in e["slug"]], [("Araara Party 2027", "DAY1"), ("Araara Party 2027", "DAY2")])
        self.assertEqual(len({e["slug"] for e in rows}), len(rows))
        for e in rows:
            self.assertTrue(e["lineup"] and e["prices"] and e["ticket_url"].startswith("https://") and e["start"], e["title"])

    def test_links_for_a_show_first_seen_on_weibo(self):
        """微博上先看到的香港场次，团体的主页照名册补；在微博有成员资料的，用微博的。"""
        hub = tw.Hub(self.store)
        hub._save("hub-who", {"meltys-official": {"n": "Melty S", "u": "https://www.instagram.com/meltys_official/", "g": 1, "m": ["a"]}, "a": {"n": "甲", "u": "https://www.instagram.com/a/", "f": ""}})
        ev = [{"id": 1, "city": "香港", "lineup": ["Melty S", "乙团", "丙团"]}, {"id": 2, "city": "广州", "lineup": ["Melty S"]}]
        with mock.patch.object(tw.hk, "Desk", lambda s: self.desk):
            hub.adopt(ev, {"乙团": "8", "丙团": "9"}, {"8": {"m": [["1", "丁", "", "", 0]]}})
        self.assertEqual((ev[0]["who"], "who" in ev[1]), ({"Melty S": "https://www.instagram.com/meltys_official/", "乙团": "8", "丙团": "9"}, False))
        self.assertEqual([m[1] for m in hub.cast(ev)["https://www.instagram.com/meltys_official/"]["m"]], ["甲"])

    def test_weibo_first_for_those_who_have_one(self):
        """资料站来的场次：在微博有主页的团用微博的，成员的微博和代表色一起补上，没有账号的成员也列出来。"""
        hub = tw.Hub(self.store)
        hub.stars, hub.extra = {"a": ["11", "水"]}, {"7": [["丑", "Ushi", "黄"], ["子", "", ""]]}
        hub._save("hub-who", {"meltys-official": {"n": "Melty S", "u": "https://www.instagram.com/meltys_official/", "g": 1, "m": ["a"]}, "a": {"n": "甲", "u": "https://www.instagram.com/a/", "f": ""}})
        ev = [{"id": 1, "city": "香港", "lineup": ["Melty S", "木苺FRUCTOSE", "Paradise"], "who": {"Melty S": "https://www.instagram.com/meltys_official/", "木苺FRUCTOSE": "https://www.instagram.com/k/"}}]
        self.desk.weibo, known = {"7", "8"}, {"7": {"m": [["1", "子", "Ne", "粉", 0]]}}
        with mock.patch.object(tw.hk, "Desk", lambda s: self.desk):
            hub.more.add("meltys-official")
            hub.adopt(ev, {"木苺FRUCTOSE": "7", "Paradise": "9"}, known)
        self.assertEqual(ev[0]["who"], {"Melty S": "https://www.instagram.com/meltys_official/", "木苺FRUCTOSE": "7"})
        self.assertEqual([m[:4] for m in known["7"]["m"]], [["1", "子", "Ne", "粉"], ["", "丑", "Ushi", "黄"]])  # 没有账号的，不拿团的主页当她的
        self.assertEqual(hub.cast(ev)["https://www.instagram.com/meltys_official/"]["m"][0][:4], ["11", "甲", "", "水"])
        with mock.patch.object(tw.hk, "Desk", lambda s: self.desk):  # 微博那边还没有成员资料：主页用微博的，成员照资料站列
            hub.adopt(ev, {"Melty S": "8"}, known)
        self.assertEqual((ev[0]["who"]["Melty S"], [m[1] for m in hub.cast(ev)["8"]["m"]]), ("8", ["甲"]))

        ev = [{"id": 2, "city": "香港", "lineup": ["Melty S"]}]
        with mock.patch.object(tw.hk, "Desk", lambda s: self.desk):  # 微博上先看到的场次也一样
            hub.adopt(ev, {"Melty S": "8"}, known)
        self.assertEqual((ev[0]["who"], [m[1] for m in hub.cast(ev)["8"]["m"]]), ({"Melty S": "8"}, ["甲"]))
        hub.stars = {"a": ["11", "水", "别的团"]}
        self.assertEqual(hub.cast(ev)["8"]["m"][0][:4], ["11", "甲", "", ""])  # 她在另一个团的颜色，不写到这个团里

    def test_every_home_we_wrote_down_is_reachable(self):
        """名册里写了微博的团，团名那张表里也得有，不然场次对不上主页。"""
        root = Path(hk.__file__).parent
        known = json.loads((root / "homes.json").read_text("utf-8"))
        self.assertFalse(set(json.loads((root / "hk.json").read_text("utf-8"))["weibo"]) - set(known.values()))

    def test_a_guest_the_directory_knows(self):
        """香港场次的嘉宾，名册里全名对得上的香港个人，也有主页。"""
        self.store.meta("hub-hk", json.dumps({"鬼川ルエ": "rue_m.a.d"}, ensure_ascii=False))
        desk = hk.Desk(self.store)
        self.assertEqual((desk.team("鬼川ルエ"), desk.team("鬼川")), (("鬼川ルエ", "rue_m.a.d", ""), ("鬼川", "", "")))


SAMPLE = json.loads(gzip.decompress((Path(__file__).parent / "peacock.json.gz").read_bytes()))  # 2026 年 12 月 28 日存下的：商店的三十七件门票商品，一份不登录就能看的表单，登记过的十二场
YUA, YUNA = "PHOTO-2026-12-19-02-21-43-2.jpg", "7BF67F37-48ED-4068-976D-879CA5127C5B-scaled.jpeg"


class Shop(unittest.TestCase):
    """购票页上的海报、时间、场地、阵容，程序自己补；商店里的新场次，程序自己收。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store, self.goods, self.form, self.day, self.asked, self.books = Store(":memory:"), json.loads(json.dumps(SAMPLE["goods"])), SAMPLE["form"], "2026-12-28", [], Path(self.tmp.name) / "hk.json"
        self.only(*(s["slug"] for s in SAMPLE["shows"]))

    def ask(self, url):
        self.asked.append(url)
        if url == hk.GOODS:
            return json.dumps(self.goods)
        if url == "https://forms.gle/Nmj4NuwMW9tFkzW37":
            return self.form
        if url.endswith("/events"):
            return '"event_path":"A","event_start_date":"2020-01-01T11:00:00"'
        raise OSError("HTTP Error 401")

    def read(self, ask=None):
        """这一天读一遍：存下来的场次，按编号前面的那串字找。"""
        def fetch(url):
            if isinstance(ask, type):
                raise ask
            return (ask or self.ask)(url)
        with mock.patch.object(hk, "_get", fetch), mock.patch.object(hk, "now", lambda: dt.datetime.fromisoformat(f"{self.day}T12:00:00+08:00")):
            self.desk = hk.Desk(self.store, self.books)
            self.new = self.desk.refresh()
        return {e["slug"]: e for e in json.loads(self.store.meta("hk"))["events"]}

    def only(self, *shows):
        """名册照旧，登记过的只留这几场。"""
        b = json.loads(Path(hk.__file__).with_name("hk.json").read_text("utf-8"))
        self.books.write_text(json.dumps({**b, "shows": [s for s in SAMPLE["shows"] if s["slug"] in shows]}, ensure_ascii=False), "utf-8")

    def item(self, i, swap=None, **k):
        """把某一件商品改一改。"""
        p = next(p for p in self.goods if p["id"] == i)
        for a, b in (swap or {}).items():
            self.assertIn(a, p["description"] + p["name"])
            p |= {"description": p["description"].replace(a, b), "name": p["name"].replace(a, b)}
        p.update(k)

    def test_shows_we_wrote_down_get_their_posters(self):
        before = self.read(OSError)
        self.assertFalse([e for e in before.values() if e["poster"]])
        after = self.read()
        self.assertEqual({s: e["id"] for s, e in after.items()}, {s: e["id"] for s, e in before.items()})  # 没有多出来的，编号不变
        self.assertEqual({s: e["poster"].rsplit("/", 1)[1] for s, e in after.items() if e["poster"]}, {"my:yua2027": YUA, "my:yuna2027": YUNA})
        self.assertTrue(after["my:yua2027"]["poster"].startswith(tw.ART))
        same = ("title", "date", "start", "end", "venue", "lineup", "prices", "ticket_url", "shop")
        for s in ("my:yua2027", "my:yuna2027"):  # 页面上写成「黒宮ゆうや」「星宮hime @hanamaru」的，还是原来那几位
            self.assertEqual([after[s][k] for k in same], [before[s][k] for k in same])
        self.assertEqual((after["my:yuna2027"]["open"], after["my:yuna2027"]["ticket_hint"]), ("18:30", f"VIP 票 18:30 入场，普通票 19:00 入场，{hk.MAIL}"))
        self.assertEqual(self.asked.count(hk.GOODS), 1)
        self.read()
        self.assertEqual((self.new, self.desk.bad, self.desk.shut), (0, "", ""))

    def test_a_form_anyone_can_read(self):
        """表单上新写的嘉宾补上；表单的预览图不是海报。要登录的跳过，不算出错。"""
        e = self.read()["my:type16"]
        self.assertEqual((e["open"], e["start"], e["lineup"][2], e["lineup"][-1], len(e["lineup"]), e["poster"]), ("19:15", "19:30", "Hizuki × Kuyumi", "儚月テレパシー", 9, ""))
        self.form = self.form.replace("19:15 OPEN 19:30 START", "19:30 OPEN 20:00 START").replace("活動前一天以電郵通知", "Nebula Live House")
        self.assertEqual([self.read()["my:type16"][k] for k in ("open", "start", "venue", "ticket_hint")], ["19:30", "20:00", "Nebula Live House", None])
        self.form = "<html>要登录</html>"
        self.assertEqual([self.read()["my:type16"][k] for k in ("start", "venue")], ["20:00", "Nebula Live House"])
        self.assertEqual((self.desk.bad, self.desk.shut), ("", ""))

    def test_nothing_is_lost_when_it_cannot_be_read(self):
        keep = lambda got: {s: (e["poster"], e["lineup"], e["open"]) for s, e in got.items()}
        was = keep(self.read())
        for ex in (OSError, HTTPException, sources.Blocked):
            self.assertEqual((keep(self.read(ex)), self.desk.bad), (was, ex.__name__))
        for code, why in ((404, "地址没有了，可能改版了：HTTP 404"), (410, "地址没有了，可能改版了：HTTP 410"), (503, "连不上：HTTP 503")):  # 商店打不开，单独记一笔，不算售票站的错
            shut = lambda url: self.ask(url) if url != hk.GOODS else (_ for _ in ()).throw(HTTPError(url, code, "", {}, None))
            self.assertEqual((keep(self.read(shut)), self.desk.bad, self.desk.shut), (was, "", why))
            self.assertRaisesRegex(OSError, f"HTTP {code}", self.desk.shopped)
        self.item(7391, prices=None)  # 有一件写坏了，别的照读
        self.assertEqual((keep(self.read())["my:yuna2027"][0], self.desk.shut, self.desk.shopped()), (was["my:yuna2027"][0], "", 0))

    def test_it_says_so_when_the_shop_has_changed(self):
        """商店改版，读不懂了：场次照上次的，记一笔。过期的商品读没读懂不算数。"""
        def each(f):
            goods = json.loads(json.dumps(SAMPLE["goods"]))
            for p in goods:
                f(p)
            return json.dumps(goods)
        was = self.read()
        for page in ("[]", "<html>", json.dumps([{"id": 1}]), each(lambda p: p.update(prices={"amount": p["prices"]["price"]})), each(lambda p: p.pop("images")), each(lambda p: p.update(description="<img src='a.jpg'>")),
                     each(lambda p: p.update(description=p["description"].replace("：", "→").replace(":", "→")))):
            self.assertEqual(self.read(lambda url: page if url == hk.GOODS else self.ask(url)), was)
            self.assertIn("改版", self.desk.shut)
        new = json.loads(json.dumps(next(p for p in self.goods if p["id"] == 7391)))
        self.goods.append(new | {"id": 9000, "permalink": f"{hk.PEA}/product/new/", "name": "《Normal》Holic Q 新春LIVE", "description": new["description"].replace("06/01/27 (Wed）", "07/01/27 (Thu）")})
        for i in (7386, 7391, 7481, 7487):
            self.item(i, prices=None)
        self.assertIn("pk:9000", self.read())  # 在卖的几场都读不懂了，新的那场读得懂：照收，也记一笔
        self.assertIn("改版", self.desk.shut)
        self.goods, self.day = [p for p in self.goods if p["id"] < 7000], "2027-03-01"
        self.assertEqual((self.read(), self.desk.shut), ({}, ""))  # 只剩过期的，不是改版

    def test_new_shows_are_found(self):
        """商店里从头到尾的每一场都认得：VIP、Normal 合成一场，日场夜场分开，摄影券、通票、试放的商品不单算一场。"""
        self.only()
        self.day = "2026-04-01"
        got = self.read()
        self.assertEqual([(e["title"], e["date"][5:], e["open"], e["start"], len(e["lineup"]), e["poster"].rsplit("/", 1)[-1]) for e in got.values()], [
            ("Holic Q Debut ONE-MAN-LIVE", "04-10", "18:30", "19:00", 1, "IMG_8440.jpg"),
            ("Holic Q – 愛溺恋詩Live", "05-20", "19:30", "20:00", 5, ""),
            ("Peacock 2nd Live – 你老婆s喺呢度啊", "05-26", "19:00", "19:30", 5, ""),
            ("MARU Z 1ST ANNIVERSARY", "06-12", "18:30", "19:00", 1, "PHOTO-2026-05-17-05-16-56.jpg"),
            ("「雨のち晴れ」多々良ぽえ初·生誕祭2026", "06-22", "18:30", "19:00", 11, "PHOTO-2026-05-18-18-19-29.jpg"),
            ("Peacock Party vol.3「教師發展日」", "06-30", "19:00", "19:30", 5, ""),
            ("Peacock Party vol.4「七夕。與你的浴衣之約」", "07-07", "19:00", "19:30", 5, ""),
            ("2026白藤にや生誕祭|Still Alive!", "07-17", "19:00", "19:30", 12, "VIP.png"),
            ("(DAY)MARU Zes Vol.7 MAGMAZ IN HONG KONG", "09-19", "12:30", "13:00", 7, "PHOTO-2026-08-17-16-01-28.jpg"),
            ("(NIGHT)MARU Zes Vol.7 MAGMAZ IN HONG KONG", "09-19", "18:30", "19:00", 6, "PHOTO-2026-08-17-16-01-28.jpg"),
            ("MAGMAZ INFERNO TOUR 2026 HONG KONG", "09-20", "12:30", "13:00", 3, "PHOTO-2026-08-20-13-04-07.jpg"),
            ("『痛恋永依』Holic Q Live", "10-02", "19:00", "19:30", 5, "PHOTO-2026-09-13-01-42-33.jpg"),
            ("Peacock Entertainment 無料ライブ", "10-04", "18:00", "18:30", 5, "PHOTO-2026-09-25-15-59-54.jpg"),
            ("加藤コマ2026初生誕祭 「バブボス」", "11-12", "18:30", "19:00", 9, "VIP-17.png"),
            ("宮本メイ生誕祭2026 – 「最前線でお前の恨みを殺す。」", "11-18", "19:00", "19:30", 15, "IMG_D4A17452F045-1.jpeg"),
            ("桃香ゆな2027初生誕祭", "01-06", "18:30", "19:30", 7, YUNA),
            ("音羽ゆあ2027初生誕祭「悪い子たち全部逮捕する♡」", "01-19", "18:30", "19:30", 14, YUA)])
        poe, tour = got["pk:1872"], got["pk:4947"]
        self.assertEqual((poe["lineup"][:3], poe["venue"], poe["ticket_hint"], poe["shop"]), (["多々良ぽえ", "Holic Q", "NOVA"], None, f"VIP 票 18:30 入场，普通票 18:45 入场，{hk.MAIL}", "Peacock"))
        self.assertEqual([(p["name"], p["price"], p["to"]) for p in poe["prices"]], [("VIP", 680, "2026-06-12T23:59"), ("普通票", 180, "2026-06-21T23:59"), ("当日票", 250, "")])
        self.assertEqual(([p["name"] for p in tour["prices"]], tour["prices"][0].get("out")), (["早鸟票", "普通票", "优先入场", "当日票"], 1))
        self.assertEqual((got["pk:1420"]["venue"], got["pk:2376"]["venue"]), (hk.ROOM, "Nebula Live House"))
        self.assertIn("general-magmaz", tour["ticket_url"])

    def test_found_shows_follow_the_shop(self):
        """卖完、改期、有人不来、下架，都跟着商店；编号不变。演完就没有了。"""
        self.only()
        a = self.read()["pk:7481"]
        self.assertEqual((a["title"], a["lineup"][:3], a["venue"]), ("音羽ゆあ2027初生誕祭「悪い子たち全部逮捕する♡」", ["音羽ゆあ", "Holic Q", "Melty S"], hk.ROOM))
        for i in (7481, 7487):
            self.item(i, {"19/01/2027（二）": "26/01/2027（二）", "白菜、": "", "Start 19:30": "Start 20:00"}, is_in_stock=i != 7481)
        self.goods = [p for p in self.goods if p["id"] != 7386]
        got = self.read()
        b = got["pk:7481"]
        self.assertEqual((b["id"], b["date"], b["start"], len(b["lineup"]), "白菜" in b["lineup"], b["prices"][0].get("out")), (a["id"], "2027-01-26", "20:00", 13, False, 1))
        self.assertEqual([p["name"] for p in got["pk:7386"]["prices"]], ["普通票", "当日票"])  # 撤掉 VIP 那件，还是同一场
        self.goods = [p for p in self.goods if p["id"] not in (7391, 7405)]
        c = self.read()["pk:7386"]
        with mock.patch.object(hk, "now", lambda: dt.datetime.fromisoformat("2026-12-28T12:30:00+08:00")):
            d = hk.today(c)
        self.assertEqual((d["sell"], d["ticket_hint"].split("，")[0], d["poster"].rsplit("/", 1)[1]), (0, "预售已截止", YUNA))
        for i, k in ((7481, "VIP"), (7487, "Normal")):
            self.item(i, {f"《{k}》音羽": f"《{k}》【中止】音羽"})
        self.assertEqual(self.read()["pk:7481"]["status"], "cancelled")
        self.day = "2027-02-01"
        self.assertEqual((self.read(), json.loads(self.store.meta("hk-page"))), ({}, {}))

    def test_shows_we_wrote_down_follow_too(self):
        """登记过的：加了嘉宾就加上，来不了的去掉；改期跟着改，编号不变，也不多出一场。"""
        self.only("yuna2027", "yua2027")
        first = self.read()
        for i, day in ((7386, "06/01/27 (三）"), (7391, "06/01/27 (Wed）")):
            self.item(i, {"宮崎なおみ、": "", "Holic Q、": "Holic Q、CELESTIA、", day: "13/01/27 (三）"})
        for _ in range(2):
            got = self.read()
            self.assertEqual(got["my:yuna2027"]["lineup"], ["桃香ゆな", "Melty S", "Maru Z", "Holic Q", "晴月きんぎょ", "幽夜", "CELESTIA"])
            self.assertEqual((got["my:yuna2027"]["date"], got["my:yuna2027"]["id"], [*got]), ("2027-01-13", first["my:yuna2027"]["id"], ["my:yuna2027", "my:yua2027"]))

    def test_when_in_doubt_leave_it_out(self):
        """没有认得的团、写着两天、日期和星期对不上、不在香港、男地偶、见面会、没写开演：都不收。"""
        self.only()
        keep, who, day, name = json.dumps([p for p in self.goods if p["id"] == 7391]), "Melty S、Maru Z、Holic Q、宮崎なおみ、晴月きんぎょ、黒宮ゆうや", "06/01/27 (Wed）", "桃香ゆな2027初生誕祭"
        for n, swap, k in ((1, {}, {}), (0, {who: "甲、乙"}, {"brands": []}), (1, {who: "甲、猫崎もか@バブルビーム"}, {"brands": []}), (0, {day: "06/01/27 (Thu）"}, {}), (0, {day: "06/01/27、07/01/27"}, {}),
                           (0, {"成功購買門票後會透過電郵通知地點": "台北某處"}, {}), (0, {name: "メンズ地下アイドル祭"}, {}), (0, {name: "Melty S オフ会"}, {}), (0, {"Start：19:30": ""}, {}), (0, {day: "26/12/30"}, {}),
                           *((0, {name: f"Melty S {x}"}, {}) for x in ("見面會", "见面会", "撮影会", "攝影會", "握手會", "簽名會", "サイン会", "チェキ会", "1日店長", "見面會 @ Chamame Live House")), (1, {name: "Melty S LIVE & 見面會"}, {}), (1, {name: "桃香ゆな生誕祭+チェキ会"}, {})):
            self.goods, self.store = json.loads(keep), Store(":memory:")
            self.item(7391, swap, **k)
            self.assertEqual(len(self.read()), n, (swap, k))

    # ---- 改一改商店里的那一件，看收不收、怎么写
    HER, WHO, SAY, SPOT, WHEN = "桃香ゆな2027初生誕祭", "Melty S、Maru Z、Holic Q、宮崎なおみ、晴月きんぎょ、黒宮ゆうや", "🎀 Yuna 2027 1st Birthday Live 🎀", "(成功購買門票後會透過電郵通知地點)", "06/01/27 (Wed）"

    def sole(self, swap=None, *brands, keep=False, **k):
        """商店里只有《Normal》桃香ゆな那一件，改一改再读；keep：接着上一遍读。"""
        self.goods = [json.loads(json.dumps(next(p for p in SAMPLE["goods"] if p["id"] == 7391)))]
        if not keep:
            self.store = Store(":memory:")
        self.item(7391, swap, **({"brands": [{"name": b} for b in brands]} if brands else {}), **k)
        return [*self.read().values()]

    def test_boy_groups(self):
        """男团的场次，繁体写的、只在说明里写的，都认得；女团自己的场次请了男嘉宾，照收。"""
        self.only()
        for n, swap, brands in ((0, {self.HER: "男子組合BLAZE 1周年LIVE", self.WHO: "BLAZE、Rexus、Holic Q"}, ()), (0, {self.HER: "男團之夜LIVE", self.WHO: "BLAZE、Holic Q"}, ()),
                                (0, {self.HER: "BLAZE 1周年LIVE", self.WHO: "BLAZE、Rexus、Holic Q", self.SAY: "香港男子地下偶像組合 BLAZE"}, ("Holic Q",)),
                                (0, {self.HER: "BLAZE 1周年LIVE", self.WHO: "BLAZE、Holic Q", self.SAY: "香港男子地下偶像組合 BLAZE 誠邀女團 Holic Q 同台"}, ("Holic Q",)),
                                (0, {self.HER: "佐藤健太生誕祭2027", self.WHO: "Holic Q、Maru Z", self.SAY: "メンズ地下アイドル 佐藤健太"}, ()),
                                (0, {self.HER: "新春LIVE", self.WHO: "BLAZE（男子組合）、Rexus（男子組合）、Holic Q"}, ()),
                                (1, {self.HER: "Holic Q 2周年LIVE", self.WHO: "Maru Z、BLAZE（男子組合）"}, ("Holic Q",)), (1, {self.HER: "Holic Q 2周年LIVE", self.WHO: "25hours"}, ("Holic Q",)),
                                (1, {self.HER: "Holic Q 2周年LIVE", self.SAY: "特別企劃：與男子組合 BLAZE 對盤"}, ("Holic Q",)), (0, {self.HER: "Holic Q × 25hours 對盤LIVE", self.WHO: "Holic Q、25hours"}, ("Holic Q",)),
                                (1, {self.SAY: "特別嘉賓：BLAZE（男子組合）"}, ()), (1, {self.SAY: "誠邀男子組合 BLAZE 擔任嘉賓"}, ()), (1, {"*不設退款。": "*男子組合 BLAZE 的物販另設。"}, ()),
                                (1, {self.HER: "桃香ゆな生誕祭 翻跳男團舞"}, ())):
            self.assertEqual(len(self.sole(swap, *brands)), n, (swap, brands))
        for n, t, who in ((0, "Summer Paradise 2027 LIVE", "Paradise、25hours、4error4、2bad、cau5eu"), (0, "Holic Q presents BOYS LIVE", "Holic Q、25hours、4error4、2bad、cau5eu"), (0, "MADNESS FES 2027", "M.A.D、25hours、4error4、2bad、cau5eu"),
                          (1, "Holic Q 2周年LIVE", "25hours、Maru Z、4error4")):  # 演出名里有认得的团，也要看男团占多少
            self.assertEqual(len(self.sole({self.HER: t, self.WHO: who}, "Holic Q")), n, (t, who))
        self.only("yuna2027")  # 登记过的照样跟着更新
        self.assertEqual([(e["slug"], e["start"]) for e in self.sole({self.SAY: "男子組合 BLAZE 同場", "Start：19:30": "Start：20:00"})], [("my:yuna2027", "20:00")])

    def test_a_boy_group_introduces_itself(self):
        """说明里写着「香港男團 某某」，某某就是演出名里的那位，或者写着男团主办、男团专场：不收。演出名写着男团的一样。"""
        self.only()
        for line in ("香港男團 BLAZE 一周年", "香港人氣男團BLAZE 首次專場！", "誠邀各位粉絲參加男子組合 BLAZE 一周年演出！", "特別公演：香港男子組合 BLAZE", "男生組合 BLAZE", "男性アイドルユニット BLAZE", "Boy group BLAZE from Hong Kong", "BLAZE（男團）首次登場", "BLAZE 係香港人氣男子組合"):
            for who in ("BLAZE、Holic Q", "Holic Q"):
                self.assertEqual(self.sole({self.HER: "BLAZE 1周年LIVE", self.WHO: who, self.SAY: line}, "Holic Q"), [], (line, who))
        for t, line in (("佐藤健太生誕祭2027", "香港男團 BLAZE 成員 佐藤健太"), ("新年對盤LIVE", "主辦單位：香港男團 BLAZE"), ("新年對盤LIVE", "全港男團對盤LIVE！"), ("Holic Q × BLAZE 對盤LIVE", "女團 Holic Q × 男團 BLAZE"),
                        *((t, "🎀") for t in ("男性アイドル BLAZE LIVE", "男生組合 BLAZE LIVE", "男仔團 BLAZE LIVE", "BLAZE boy group 1周年LIVE", "香港男子地下偶像企劃 BLAZE LIVE"))):
            self.assertEqual(self.sole({self.HER: t, self.WHO: "Holic Q", self.SAY: line}, "Holic Q"), [], (t, line))

    def test_girls_who_dance_to_boy_groups(self):
        """女团场次提到男团：翻跳、反串、同场嘉宾、辞演、服装主题，都照收，收下的也留着。"""
        self.only()
        for line in ("當日將翻跳男子組合 BTS 的歌曲", "今次主題係男子偶像團 cover！", "同場：BLAZE（男子組合）", "※男子組合 BLAZE 因故辭演", "Dress code：男子偶像風", "桃香ゆな最愛的男子組合 EXO", "桃香ゆな × 男子組合 BLAZE", "主辦方特別邀請男子組合 BLAZE", "主題：男團之夜"):
            was = self.sole()
            self.assertEqual((len(was), self.sole({self.SAY: line}, keep=True), len(self.sole({self.SAY: line}))), (1, was, 1), line)
        for t in ("Peacock Party vol.8「男團Cover之夜」", "Peacock Party vol.8「翻跳男團之夜」", "Peacock Party vol.8「反串男團DAY」", "Peacock Party vol.8「男團企劃」", "Holic Q「男子團體翻跳」LIVE", "桃香ゆな生誕祭「男子組合に変身」"):
            self.assertEqual([e["title"] for e in self.sole({self.HER: t, self.WHO: "Holic Q、Maru Z、Melty S"})], [t])
            self.assertEqual(self.hz(name=t, performer=[{"name": n} for n in ("Holic Q", "Maru Z", "Melty S")], organizer={"name": "Reversi-アイドル計画"})["title"], t)
        for day, i in (("2026-11-01", 6685), ("2026-11-01", 6678), ("2026-12-28", 7487), ("2026-05-25", 1880)):
            self.day, self.store, self.goods = day, Store(":memory:"), [json.loads(json.dumps(p)) for p in SAMPLE["goods"] if p["id"] == i]
            was = self.read()
            self.goods[0]["description"] = "當日將翻跳男子組合 BTS 的歌曲<br />\n" + self.goods[0]["description"]
            self.assertEqual((len(was), self.read()), (1, was), i)

    def hz(self, **k):
        """售票站上只有这一场，读一遍。"""
        d = show(**{"name": "Holic Q LIVE", "performer": [{"name": "Holic Q"}], "startDate": "2027-02-19T19:30:00+08:00", **k})
        return self.read(lambda url: '"event_path":"A","event_start_date":"2027-02-19T11:30:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>' if "hz-event" in url else self.ask(url)).get("hz:A")

    def test_a_birthday_with_guests_we_do_not_know(self):
        """生诞祭的嘉宾一个都不认得，商品挂着认得的女团：照收。收下的那一场，取消、改时间照样跟着。"""
        self.only()
        some = {self.WHO: "甲子、乙子"}
        self.assertEqual([e["lineup"] for e in self.sole(some, "Melty S")], [["桃香ゆな", "甲子", "乙子"]])
        self.assertEqual((self.sole(some, "某某"), self.sole({**some, self.SAY: "香港男團 BLAZE 成員"}, "Melty S"), self.sole({**some, self.HER: "NIGHT LIVE"}, "Melty S")), ([], [], []))
        self.sole()
        pages = json.loads(self.store.meta("hk-page"))
        pages["pk:7391"]["lineup"] = ["桃香ゆな", "甲子", "乙子"]
        self.store.meta("hk-page", json.dumps(pages))
        self.assertEqual([(e["status"], e["start"]) for e in self.sole({**some, "《Normal》": "《Normal》【活動取消】", "Start：19:30": "Start：20:00"}, "某某", keep=True)], [("cancelled", "20:00")])

    def test_it_turns_out_to_be_a_boy_group(self):
        """收下以后名单、演出名改成了男团的，从网页撤下；名单只读到一两位的，照旧留着。"""
        self.only()
        for swap in ({self.WHO: "Holic Q、25hours、4error4、2bad、cau5eu"}, {self.HER: "男子地下偶像 新年對盤LIVE"}, {self.SAY: "香港男子地下偶像組合 BLAZE 主辦"}):
            self.assertEqual([e["lineup"] for e in self.sole({self.HER: "新年對盤LIVE", self.WHO: "Holic Q"})], [["Holic Q"]])
            self.assertEqual((self.sole({self.HER: "新年對盤LIVE", self.WHO: "Holic Q"} | swap, keep=True), json.loads(self.store.meta("hk-page"))), ([], {}), swap)
        was = self.sole({self.HER: "新年對盤LIVE"})
        for names in ("25hours", ""):
            self.assertEqual(self.sole({self.HER: "新年對盤LIVE", self.WHO: names}, keep=True), was, names)

    def test_the_name_says_boys(self):
        """演出名、名单、说明写着是男的，请了一个认得的女团也不收；两边都有的，和女团自己的场次照收。"""
        self.only()
        men, mix, hers = "BLAZE、Rexus、ASTRAEA、Holic Q", "BLAZE、Rexus、Holic Q", "Holic Q、Maru Z、Melty S"
        for t in ("BOYS FES 2027", "BOYS NIGHT 2027", "BOYS NIGHT feat. Holic Q", "ボーイズフェス", "メンズナイト", "メンズライブ vol.2", "MEN'S IDOL FES 2027", "男子限定LIVE", "男子アイドルフェス", "男偶之夜LIVE", "男仔偶像祭", "男生偶像祭", "イケメンフェス2027",
                  "男子偶像舞台祭 2027", "男子地下偶像企劃 LIVE", "男地偶企劃LIVE vol.2", "男子偶像主題LIVE", "男子偶像歌謠祭", "男子偶像風雲榜LIVE", "メンズ地下アイドル舞台LIVE", "メンズ地下アイドル企画 LIVE", "男アイドル歌合戦"):
            for who in (men, mix):
                self.assertEqual(self.sole({self.HER: t, self.WHO: who}), [], (t, who))
        for t in ("BOYS & GIRLS FES 2027", "GIRLS vs BOYS LIVE", "男女對盤LIVE", "ボーイズ&ガールズ LIVE", "カウボーイズLIVE", "Tomboys LIVE"):
            self.assertEqual(len(self.sole({self.HER: t, self.WHO: mix})), 1, t)
        for t, who in (("Holic Q 男裝DAY LIVE", "Maru Z"), ("Holic Q BOYS LIVE", "Maru Z"), ("Peacock Party vol.8「男團企劃」", hers), ("BOYS NIGHT LIVE", hers)):
            self.assertEqual(len(self.sole({self.HER: t, self.WHO: who}, "Holic Q")), 1, t)
        for tag in ("メンズ", "BOYS", "男", "男偶"):
            self.assertEqual(self.sole({self.HER: "新春對盤LIVE 2027", self.WHO: f"BLAZE（{tag}）、Rexus（{tag}）、Holic Q"}), [], tag)
        for line in ("全男班陣容！", "香港男子地下偶像大集合！", "香港最強男團集結！", "四組男團 × 特別嘉賓 Holic Q", "出演：男團 BLAZE、Rexus、ASTRAEA", "本次活動為男子偶像活動"):
            self.assertEqual(self.sole({self.HER: "新春對盤LIVE 2027", self.WHO: men, self.SAY: line}), [], line)
            self.assertEqual(len(self.sole({self.HER: "新春對盤LIVE 2027", self.WHO: hers, self.SAY: "嘉賓陣容公開！"})), 1)

    def test_someone_we_know_has_to_be_on(self):
        """Peacock 主办的，在 Hz Event 上架也要有一个认得的团；商店里写了名单的，看名单。"""
        self.only()
        men, two = [{"name": n} for n in ("甲男", "乙男", "丙男")], ({"name": "BOYS NIGHT 2027"}, {"name": "Melty S 2027生誕祭"})
        for n, k in ((0, two[0]), (1, two[1]), (0, {**two[0], "performer": [*men, {"name": "Holic Q"}]}), (1, {"name": "NIGHT LIVE 2027", "performer": [*men, {"name": "Holic Q"}]}), (0, {**two[0], "organizer": {"name": "Reversi-アイドル計画"}}), (1, {"name": "NIGHT LIVE 2027", "organizer": {"name": "Reversi-アイドル計画"}})):
            d = show(**{"performer": men, "organizer": {"name": "Peacock Entertainment"}, "startDate": "2027-02-19T19:30:00+08:00", **k})
            self.goods, self.store = SAMPLE["goods"][:1], Store(":memory:")
            got = self.read(lambda url: '"event_path":"A","event_start_date":"2027-02-19T11:30:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>' if "hz-event" in url else self.ask(url))
            self.assertEqual("hz:A" in got, bool(n), k)
        self.assertEqual([len(self.sole({self.HER: t, self.WHO: "甲男、乙男、丙男"}, "Holic Q")) for t in ("NIGHT LIVE 2027", "Holic Q 2周年LIVE")], [0, 1])

    def test_put_off(self):
        """标了延期、取消的，写成对应的状态，演出名里去掉那个括号；说的是某种票的不算。登记过的一样。"""
        yua = lambda: next((e["title"], e["status"], e["date"]) for e in self.read().values() if "音羽ゆあ" in e["title"])
        name = "音羽ゆあ2027初生誕祭「悪い子たち全部逮捕する♡」"
        for shows in ((), ("yua2027",)):
            self.only(*shows)
            for tag, status in (("【延期】", "postponed"), ("【活動延期】", "postponed"), ("【改期】", "postponed"), ("【順延】", "postponed"), ("[POSTPONED]", "postponed"), ("[CANCELLED]", "cancelled"), ("【Canceled】", "cancelled"), ("【早鳥票延期】", None), ("【VIP截止延期】", None)):
                for new in (f"《VIP》{tag}音羽", f"{tag}《VIP》音羽"):
                    self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                    self.item(7481, {"《VIP》音羽": new})
                    self.assertEqual((yua(), yua()), ((name, status, "2027-01-19"),) * 2, (shows, new))
            for line, status in (("【活動取消】", "cancelled"), ("本次活動因故延期", "postponed"), ("活動延期至26/01/2027（二）", "postponed"), ("如遇颱風，活動將會延期", None)):
                self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                self.item(7487, {"日期：": f"{line}\n日期："})
                self.assertEqual(yua(), (name, status, "2027-01-19"), (shows, line))

    def test_only_a_part_is_put_off(self):
        """早鸟优惠、嘉宾、特典延期，晚一点开场，或者取消的是限购：演出照常。取消的是别的票种，这种票照卖。"""
        self.only()
        for tag in ("早鳥優惠延期", "早鳥延期", "Early Bird 延期", "優惠延期至1/1", "嘉賓延期", "特典延期", "特典會取消", "入場時間延後", "開場延後30分鐘", "延後至20:00開演", "VIP票取消", "攝影券取消", "取消限購"):
            e, = self.sole({"《Normal》": f"《Normal》【{tag}】"})
            self.assertEqual((e["status"], [p.get("out", 0) for p in e["prices"]]), (None, [0, 0]), tag)
        for tag, status in (("嘉賓變更及活動延期", "postponed"), ("早鳥延期】【活動延期", "postponed"), ("VIP取消】【活動取消", "cancelled")):
            self.assertEqual([e["status"] for e in self.sole({"《Normal》": f"《Normal》【{tag}】"})], [status], tag)

    def test_the_notice_says_so(self):
        """说明里单独一行说整场取消、延期的，各种写法都认；说规矩的、晚一点开演的，照常。"""
        self.only()
        for status, lines in (("cancelled", ("活動取消，已購票人士將全數退款。", "因颱風關係，活動取消。", "由於颱風影響，本次演出被迫取消", "【重要公告】活動取消", "公演中止のお知らせ", "【取消】桃香ゆな生誕祭", "This event has been cancelled due to typhoon")),
                              ("postponed", ("活動延期，新日期將另行公佈", "活動延期（新日期待定）", "活動因颱風延期", "＊活動延期＊ 新日期待定", "本場活動順延一星期")),
                              (None, ("活動延後至20:00開始", "延後至20:00開演", "活動延後30分鐘", "如因颱風關係，活動取消，全數退款", "若活動取消，將全數退款", "活動取消/延期：以主辦公佈為準", "活動取消或延期恕不另行通知", "活動取消：如因主辦單位原因…", "【如遇颱風】活動取消", "嘉賓取消出演", "Event is cancelled if fewer than 20 tickets are sold"))):
            for line in lines:
                self.assertEqual([e["status"] for e in self.sole({self.SAY: line})], [status], line)

    def test_hz_puts_it_in_the_title(self):
        """Hz Event 标题上写着延期、取消的，写成对应的状态，演出名里去掉那个括号；换上新日子以后是照常。"""
        got = lambda **k: [self.hz(**k)[x] for x in ("title", "status", "date")]
        for tag, status in (("【活動取消】", "cancelled"), ("［CANCELLED］", "cancelled"), ("【VIP取消】", None), ("【延期】", "postponed"), ("【延期】", "postponed")):
            self.assertEqual(got(name=tag + "Holic Q LIVE"), ["Holic Q LIVE", status, "2027-02-19"], tag)
        for _ in range(2):
            self.assertEqual(got(name="【延期】Holic Q LIVE", startDate="2027-03-05T19:30:00+08:00"), ["Holic Q LIVE", None, "2027-03-05"])

    def test_put_off_to_a_new_day(self):
        """换上新日子以后就是照常，「延期」两个字还挂在标题里也一样；只改了一件的，先写延期。"""
        yua = lambda: next((e["status"], e["date"]) for e in self.read().values() if "音羽ゆあ" in e["title"])
        for shows in ((), ("yua2027",)):
            self.only(*shows)
            self.day = "2026-12-28"
            for at_once in (False, True):
                self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                self.read()
                for i, k in ((7481, "VIP"), (7487, "Normal")):
                    self.item(i, {f"《{k}》音羽": f"《{k}》【延期】音羽"})
                if not at_once:
                    self.assertEqual(yua(), ("postponed", "2027-01-19"))
                self.move(7481, 7487, day="26/01/2027（二）")
                self.assertEqual((yua(), yua()), ((None, "2027-01-26"),) * 2)
            self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
            self.read()
            self.item(7481, {"《VIP》音羽": "《VIP》【延期】音羽", "19/01/2027（二）": "26/01/2027（二）"})
            self.assertEqual(yua(), ("postponed", "2027-01-19"))
            self.day = "2026-12-30"
            self.assertEqual((yua(), len(self.read())), ((None, "2027-01-26"), 2))

    def test_put_off_elsewhere(self):
        """登记过的场次，表单上写了延期也认；Hz Event 标着延期的一样。"""
        self.form = self.form.replace('content="門票預約:', 'content="【延期】門票預約:')
        self.assertEqual(self.read()["my:type16"]["status"], "postponed")
        d = show(name="Holic Q LIVE", performer=[{"name": "Holic Q"}], startDate="2027-02-19T19:30:00+08:00", eventStatus="https://schema.org/EventPostponed")
        got = self.read(lambda url: '"event_path":"A","event_start_date":"2027-02-19T11:30:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>' if "hz-event" in url else self.ask(url))
        self.assertEqual(got["hz:A"]["status"], "postponed")

    def test_shows_in_other_cities(self):
        """外地的场次不收：看地点，也看演出名里的「某某站」。香港的上海街、北京道、长沙湾照收。"""
        self.only()
        for n, spots in ((0, ("廣州 MAO Livehouse", "深圳 B10", "上海市某某路 Livehouse", "Live Music Association Macau", "澳門某處", "Shibuya Club Tokyo", "東京某處", "渋谷 某某", "Singapore Aliwal Arts Centre", "新加坡某處", "Taipei 某處", "臺中某處")),
                         (1, ("油麻地上海街123號", "尖沙咀北京道1號", "長沙灣某工廈", "重慶大廈某樓", "長沙灣東京街5號", "300 Shanghai Street", "某中心舞台中央", "Nebula Live House", "Singapore Club, Hong Kong"))):
            for x in spots:
                self.assertEqual([e["city"] for e in self.sole({self.SPOT: x})], ["香港"] * n, x)
        for n, title in ((0, "Holic Q 廣州單獨公演"), (0, "Holic Q TOUR 台北站"), (0, "HOLIC Q LIVE IN TAIPEI"), (1, "Tokyo Rose LIVE"), (1, "MADE IN TOKYO LIVE"), (1, "Holic Q TOUR 香港站")):
            self.assertEqual(len(self.sole({self.HER: title})), n, title)
        for n, title, spot in ((0, "Holic Q LIVE in Guangzhou", "MAO Livehouse"), (0, "Holic Q TOUR 2027 廣州", "MAO Livehouse"), (0, "【廣州】Holic Q LIVE", self.SPOT), (0, "Holic Q 澳門LIVE", self.SPOT), (0, "Holic Q Taipei LIVE", self.SPOT), (0, "Holic Q LIVE @Taipei", self.SPOT),
                               (0, "Holic Q LIVE", "天河區某某路 MAO Livehouse"), (0, "Holic Q LIVE", "西門町 某某"), (0, "Holic Q LIVE", "London O2"), (0, "Holic Q LIVE", "深圳葵涌某某"), (0, "Holic Q LIVE", "上海 中環廣場"), (0, "Holic Q LIVE", "東莞沙田某某"),
                               (1, "Holic Q 台灣公演凱旋LIVE", "旺角 Mom Livehouse"), (1, "Holic Q 台灣公演凱旋LIVE", self.SPOT), (1, "MAGMAZ（日本）× Holic Q LIVE", self.SPOT), (1, "Holic Q LIVE in Osaka 報告會", "觀塘 某某")):
            self.assertEqual(len(self.sole({self.HER: title, self.SPOT: spot})), n, (title, spot))
        self.sole()
        for n, title in ((1, "Holic Q × YOLOZ（廣州）2MAN LIVE"), (1, "Holic Q × YOLOZ (東京) 對盤LIVE"), (0, "Holic Q × YOLOZ 2MAN LIVE（廣州）"), (0, "Holic Q × YOLOZ 2MAN LIVE【廣州】"), (0, "Holic Q LIVE（廣州）")):  # 团名后面的括号写着从哪里来
            self.assertEqual(len(self.sole({self.HER: title, self.SPOT: "以電郵通知"})), n, title)
        self.assertEqual(self.sole({self.SPOT: "廣州 MAO Livehouse"}, keep=True), [])  # 收下以后才写明在广州的，撤下
        self.only("yuna2027")
        self.assertEqual([(e["slug"], e["city"], e["venue"]) for e in self.sole({self.SPOT: "廣州 MAO Livehouse"})], [("my:yuna2027", "香港", None)])

    def test_hong_kong_places_named_after_other_cities(self):
        """葵涌大連排道、旺角 Osaka Bar、灣仔寧波同鄉會都在香港：照收，收下的留着，登记过的照样跟着更新。"""
        self.only()
        for x in ("葵涌大連排道192號某工廈", "大連排道192號", "旺角 Osaka Bar", "旺角 Shibuya Bar", "Kyoto Livehouse, Mong Kok", "旺角中山樓", "石硤尾 南昌社區中心", "深水埗南昌薈", "中環PMQ 韓國文化院", "上環港澳碼頭 Macau Ferry Terminal", "灣仔寧波同鄉會", "銅鑼灣 東京中心", "觀塘某工廈天台中庭"):
            self.sole()
            self.assertEqual([(e["city"], e["venue"]) for e in self.sole({self.SPOT: x}, keep=True)], [("香港", x)], x)
        self.assertEqual(self.hz(location={"name": "葵涌大連排道192號"})["venue"], "葵涌大連排道192號")
        self.only("yuna2027")
        self.assertEqual([(e["slug"], e["status"], e["start"]) for e in self.sole({self.SPOT: "葵涌大連排道192號", "《Normal》": "《Normal》【活動取消】", "Start：19:30": "Start：20:00"})], [("my:yuna2027", "cancelled", "20:00")])

    def test_meetings_are_not_shows(self):
        """签售、拍摄会、拍立得会、聚餐，挂着周年、生日的名字也一样；和演出一起办的照收。"""
        self.only()
        for n, titles in ((0, ("Holic Q Photo Session", "Holic Q 拍攝會", "Holic Q 拍摄会", "Holic Q 簽售會", "Holic Q 签售", "Holic Q 拍立得會", "Holic Q 簽名活動", "Holic Q 聚餐", "Holic Q 1st Anniversary 握手會", "Holic Q Birthday Party 攝影會", "Holic Q 2周年見面會",
                               "Holic Q 拍照會", "Holic Q 影相會", "Holic Q 寫真會", "Holic Q 粉絲會", "Holic Q 茶話會", "Holic Q 晚餐會", "Holic Q Photo-session", "Holic Q Cheki Session")),
                          (1, ("Holic Q 1st Anniversary", "Holic Q 1st Anniversary LIVE & 握手會", "桃香ゆな生誕祭+チェキ会", "Holic Q 公演＋簽售", "Holic Q 對盤＋握手會"))):
            for t in titles:
                self.assertEqual(len(self.sole({self.HER: t}, "Holic Q")), n, t)

    def test_what_each_ticket_costs(self):
        """认不出的票种用括号里的原文；同名的票看还在卖的那件；带逗号的价钱读得全。"""
        self.only()
        base = next(p for p in SAMPLE["goods"] if p["id"] == 7391)
        def sell(*goods, text=base["description"]):
            self.store, self.goods = Store(":memory:"), [{**base, "id": 9000 + i, "permalink": f"{hk.PEA}/product/{i}/", "name": f"{k}{self.HER}", "prices": {**base["prices"], "price": str(p * 100)}, "is_in_stock": on, "description": text} for i, (k, p, on) in enumerate(goods)]
            e, = self.read().values()
            return e["title"], [(p["name"], p["price"], p.get("out", 0)) for p in e["prices"]][:len(goods)], e["ticket_url"][-2]
        self.assertEqual(sell(("《Normal》", 180, False), ("《Normal》", 200, True)), (self.HER, [("普通票", 200, 0), ("当日票", 250, 0)], "1"))
        self.assertEqual(sell(("《Normal》", 180, True), ("《Normal》", 200, True)), (self.HER, [("普通票", 180, 0), ("当日票", 250, 0)], "0"))
        self.assertEqual(sell(("《特典券》", 50, True), ("《Normal》", 200, True)), (self.HER, [("特典券", 50, 0), ("普通票", 200, 0)], "1"))
        self.assertEqual(sell(("《SVIP》", 1000, True), ("《學生優惠劵》", 90, True), ("《Normal》", 200, True)), (self.HER, [("SVIP", 1000, 0), ("学生优惠券", 90, 0), ("普通票", 200, 0)], "2"))
        self.assertEqual(sell(("《Normal》", 200, True), ("《VIP》", 900, True), text=base["description"].replace("為$250", "為$1,200"))[1], [("普通票", 200, 0), ("VIP", 900, 0)])
        self.assertEqual([p["price"] for p in json.loads(self.store.meta("hk"))["events"][0]["prices"]], [200, 900, 1200])
        for k, name in (("2人套票", "2人套票"), ("1日票", "1日票"), ("第一排", "第一排"), ("Student Ticket", "学生票"), ("VIP Admission Ticket", "VIP"), ("Peacock 會員優先預購券", "Peacock 会员优先预购券")):
            self.assertEqual(sell((f"《{k}》", 300, True), ("《Normal》", 180, True)), (self.HER, [(name, 300, 0), ("普通票", 180, 0)], "1"))
        for t, title, day in (("《新春祭》2027", "《新春祭》2027", None), ("《DAY1》新春祭", "新春祭", "DAY1")):  # 说明里也这样写的、写着第几天的，是演出名
            self.assertEqual([(e["title"], e["day"], [p["name"] for p in e["prices"]]) for e in self.sole({"《Normal》" + self.HER: t, self.SAY: t})], [(title, day, ["普通票", "当日票"])])
        for t in ("《桃香ゆな生誕祭》LIVE", "《狂想夜》Holic Q LIVE", "《第2部》Holic Q LIVE", "《夜場》Holic Q LIVE"):  # 带「祭」「夜」的、写着哪一部的，也是演出名
            self.assertEqual([(e["title"], [p["name"] for p in e["prices"]]) for e in self.sole({"《Normal》" + self.HER: t})], [(t, ["普通票", "当日票"])])

    def test_afternoon_and_evening(self):
        """「7:30pm」「晚上7:30」是 19:30；商店和表单都一样，截止时间也是。"""
        self.only()
        for a, b, want in (("7:00pm", "7:30pm", ("19:00", "19:30")), ("6:30 PM", "7:00 PM", ("18:30", "19:00")), ("晚上7:00", "晚上7:30", ("19:00", "19:30")), ("下午2:00", "下午2:30", ("14:00", "14:30")), ("7:00", "7:30pm", ("19:00", "19:30")),
                           ("7pm", "7:30p.m.", ("19:00", "19:30")), ("12:00pm", "12:30pm", ("12:00", "12:30")), ("11:30am", "12:30pm", ("11:30", "12:30")), ("19:00", "19:30", ("19:00", "19:30"))):
            self.assertEqual([(e["open"], e["start"]) for e in self.sole({"Open：VIP 18:30｜Normal 19:00": f"Open：{a}", "Start：19:30": f"Start：{b}"})], [want], (a, b))
        self.assertEqual([e["prices"][0]["to"] for e in self.sole({"05/01/2027 23:59": "05/01/2027 11:59pm"})], ["2027-01-05T23:59"])
        self.only("type16")
        for line in ("OPEN 7:15pm START 7:30pm", "7:15pm OPEN 7:30pm START"):
            self.store, self.form = Store(":memory:"), SAMPLE["form"].replace("19:15 OPEN 19:30 START", line)
            self.assertEqual([self.read()["my:type16"][k] for k in ("open", "start")], ["19:15", "19:30"], line)

    def move(self, *goods, day, was="19/01/2027（二）"):
        """音羽ゆあ那场的商品换个日期。"""
        for i in goods:
            self.item(i, {was: day})

    def yua(self):
        """音羽ゆあ那场：来源、编号、日期。多出一条，也看得出来。"""
        return [(s, e["id"], e["date"]) for s, e in self.read().items() if "音羽ゆあ" in e["title"]]

    def test_one_show_whose_tickets_disagree_on_the_day(self):
        """改期时两件商品先后改：一直是一场，编号不变，都改好了日期才变；再改一次也一样。发过的编号没有多，就不会多推一次。"""
        a, b, c = "19/01/2027（二）", "26/01/2027（二）", "02/02/2027（二）"
        for shows, slug in (((), "pk:7481"), (("yua2027",), "my:yua2027")):
            for one, two in ((7481, 7487), (7487, 7481)):
                self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                self.only(*shows)
                (_, n, _), = was = self.yua()
                self.assertEqual(was, [(slug, n, "2027-01-19")])
                for old, new, day, then in ((a, b, "2027-01-26", "2027-01-19"), (b, c, "2027-02-02", "2027-01-26")):
                    self.move(one, was=old, day=new)
                    self.assertEqual((self.yua(), self.yua()), ([(slug, n, then)],) * 2)
                    self.move(two, was=old, day=new)
                    self.assertEqual((self.yua(), self.yua()), ([(slug, n, day)],) * 2)
                self.assertEqual((self.new, len(json.loads(self.store.meta("hk-id"))), sum(k.startswith("pk:") for k in json.loads(self.store.meta("hk-page")))), (0, 2, 2 - len(shows)))

    def test_a_day_typed_wrong_at_first(self):
        """一上架就有一件写错日期的，等改对了再收，不留下假日期的那场。先上架的那件写错的，跟着改过来。"""
        self.only()
        self.move(7487, day="26/01/2027（二）")
        self.assertEqual(self.yua(), [])
        self.move(7487, was="26/01/2027（二）", day="19/01/2027（二）")
        self.assertEqual([x[::2] for x in self.yua()], [("pk:7481", "2027-01-19")])
        self.goods, self.store = [p for p in json.loads(json.dumps(SAMPLE["goods"])) if p["id"] != 7481], Store(":memory:")
        self.move(7487, day="26/01/2027（二）")
        (slug, n, _), = self.yua()
        self.goods.append(next(p for p in SAMPLE["goods"] if p["id"] == 7481))
        self.assertEqual(self.yua(), [(slug, n, "2027-01-26")])
        self.move(7487, was="26/01/2027（二）", day="19/01/2027（二）")
        self.assertEqual((self.yua(), len(json.loads(self.store.meta("hk-page")))), ([(slug, n, "2027-01-19")], 2))

    def test_a_ticket_nobody_corrects(self):
        """另一件一直没改：过了一天照改过的那件，不来回变；买不到的那件不看，当场就改。"""
        for sold, days in ((False, ["2027-01-19", "2027-01-26", "2027-01-26", "2027-01-26"]), (True, ["2027-01-26"] * 4)):
            self.goods, self.store, self.day, got = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:"), "2026-12-28", []
            (slug, n, _), = self.yua()
            self.move(7487, day="26/01/2027（二）")
            self.item(7481, is_in_stock=not sold)
            for self.day in ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"):
                (s, i, day), = self.yua()
                self.assertEqual((s, i), (slug, n))
                got.append(day)
            self.assertEqual(got, days)

    def test_a_false_day_left_from_before_is_cleared(self):
        """同一场已经分成两条的，读一遍就只剩一条；后来登记了的，也用原来的编号。"""
        self.only()
        self.read()
        pages, nums = json.loads(self.store.meta("hk-page")), json.loads(self.store.meta("hk-id"))
        pages["pk:7487"] = {**pages["pk:7481"], "slug": "pk:7487", "date": "2027-01-26", "ids": {"7487": "2027-01-26"}}
        self.store.meta("hk-page", json.dumps(pages))
        self.assertEqual(self.yua(), [("pk:7481", nums["pk:7481"], "2027-01-19")])
        self.only("yua2027")
        self.assertEqual(self.yua(), [("my:yua2027", nums["pk:7481"], "2027-01-19")])
        self.assertNotIn("pk:7481", json.loads(self.store.meta("hk-page")))

    def test_taken_down_and_put_up_again(self):
        """商品撤了，换个日期重新上架（原来那件，或者新开一件）：还是同一场，编号不变，原来的日期不留着。"""
        for shows, slug in (((), "pk:7481"), (("yua2027",), "my:yua2027")):
            for new in (0, 1000):
                self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                self.only(*shows)
                (_, n, _), = self.yua()
                vip = next(p for p in self.goods if p["id"] == 7481)
                self.goods = [p for p in self.goods if p["id"] not in (7481, 7487)]
                self.assertEqual(self.yua(), [(slug, n, "2027-01-19")])
                self.goods.append(vip | {"id": 7481 + new, "description": vip["description"].replace("19/01/2027（二）", "26/01/2027（二）")})
                self.assertEqual((self.yua(), self.yua()), ([(slug, n, "2027-01-26")],) * 2)

    def test_two_nights_are_two_shows(self):
        """同名的两天，各有各的 VIP 和普通票：是两场。"""
        self.only()
        for i in (7481, 7487):
            p = json.loads(json.dumps(next(p for p in SAMPLE["goods"] if p["id"] == i)))
            self.goods.append(p | {"id": i + 1000, "permalink": p["permalink"] + "2", "description": p["description"].replace("19/01/2027（二）", "20/01/2027（三）")})
        self.assertEqual([x[::2] for x in self.yua()], [("pk:7481", "2027-01-19"), ("pk:8481", "2027-01-20")])

    def test_what_the_page_no_longer_says_stays(self):
        """撤掉一种票，海报还在；嘉宾、地点读不出了，照上次的。自己找到的和登记过的一样。"""
        self.only()
        self.day = "2026-04-01"
        whole = self.read()
        for slug, e in whole.items():
            ids = [*json.loads(self.store.meta("hk-page"))[slug]["ids"]]
            for i in ids if len(ids) > 1 else ():
                self.goods, keep = [p for p in SAMPLE["goods"] if str(p["id"]) not in ids or str(p["id"]) == i], self.store.meta("hk-page")
                got = self.read()[slug]
                self.assertEqual([got[k] for k in ("poster", "open", "venue", "lineup", "ticket_hint")], [e[k] for k in ("poster", "open", "venue", "lineup", "ticket_hint")], (slug, i))
                self.store.meta("hk-page", keep)
        for shows in ((), ("yua2027",)):
            self.goods, self.store, self.day = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:"), "2026-12-28"
            self.only(*shows)
            was = self.read()
            for i in (7481, 7487):
                self.item(i, {"Guests：": "Lineup→", "地點：茶豆CHAMAME Livehouse": ""})
            self.assertEqual((self.read(), self.desk.shut), (was, ""))

    def test_one_door_time_again(self):
        """VIP 和普通票改成同时入场：分开写的两个时间去掉，登记时手写的地点提示留着。"""
        for shows, note in (((), ""), (("yua2027",), ""), (("yua2027",), "VIP 票 18:30 入场，普通票 19:00 入场，地点：观塘区")):
            self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
            self.only(*shows)
            if note:
                b = json.loads(self.books.read_text("utf-8"))
                b["shows"][0] |= {"hint": note, "venue": ""}
                self.books.write_text(json.dumps(b), "utf-8")
                for i in (7481, 7487):
                    self.item(i, {"地點：茶豆CHAMAME Livehouse": ""})
            hint = lambda: next((e["open"], e["ticket_hint"]) for e in self.read().values() if "音羽ゆあ" in e["title"])
            self.assertEqual(hint(), ("18:30", "VIP 票 18:30 入场，普通票 19:00 入场" + "，地点：观塘区" * bool(note)))
            self.item(7487, {"Normal 19:00｜": "Normal 18:30｜"})
            self.assertEqual((hint(), hint()), (("18:30", "地点：观塘区" if note else None),) * 2)

    def test_called_off(self):
        """标在哪一件上都算整场取消；只说某种票取消的，只停那种票。"""
        for shows in ((), ("yua2027",)):
            for i, k, n in ((7481, "VIP", "VIP"), (7487, "Normal", "普通票")):
                for new, status, out in ((f"《{k}》【中止】音羽", "cancelled", []), (f"《{k}》【公演取消】音羽", "cancelled", []), (f"《{k}》【{k} 取消】音羽", None, [n]), (f"《{k}票取消》音羽", None, [n])):
                    self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
                    self.only(*shows)
                    self.item(i, {f"《{k}》音羽": new})
                    e, = (e for e in self.read().values() if "音羽ゆあ" in e["title"])
                    self.assertEqual((e["title"], e["status"], [p["name"] for p in e["prices"] if p.get("out")]), ("音羽ゆあ2027初生誕祭「悪い子たち全部逮捕する♡」", status, out), (shows, new))

    def test_goods_taken_off_the_shelf(self):
        """列表没列满就是全部商品，不在里面的就是下架了；列满了的，比最旧那件还旧的说不准。"""
        sell = lambda e: hk.today(e)["sell"]
        for shows, slug in (((), "pk:7386"), (("yuna2027",), "my:yuna2027")):
            for full, on in ((50, 0), (3, 1)):
                self.goods, self.store, self.day = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:"), "2026-12-28"
                self.only(*shows)
                self.read()
                self.goods, self.day = [p for p in self.goods if p["id"] >= 7481], "2026-12-30"
                with mock.patch.object(hk, "FULL", full), mock.patch.object(hk, "now", lambda: dt.datetime.fromisoformat("2026-12-30T12:30:00+08:00")):
                    got = self.read()
                    self.assertEqual([sell(e) for s, e in got.items()], [on, 1], (slug, full))
                    self.assertIn(slug, got)

    def test_day_and_month_the_wrong_way_round(self):
        """没写星期的，日和月对调正好是认得的那一场，就按认得的算：登记过的、同一场另一件写了星期的都行。"""
        self.only("yuna2027")
        self.item(7386, {"06/01/27 (三）": "01/06/27"})
        self.item(7391, {"06/01/27 (Wed）": "01/06/27"})
        self.assertEqual({s: e["date"] for s, e in self.read().items()}, {"my:yuna2027": "2027-01-06", "pk:7481": "2027-01-19"})
        self.goods, self.store = json.loads(json.dumps(SAMPLE["goods"])), Store(":memory:")
        self.only()
        self.item(7386, {"06/01/27 (三）": "01/06/27"})
        self.assertEqual({s: e["date"] for s, e in self.read().items()}, {"pk:7386": "2027-01-06", "pk:7481": "2027-01-19"})

    def test_moved_forward_and_over(self):
        """改早了的场次，演完就没有了，不会照登记的日期又冒出来。"""
        self.only("yua2027")
        self.read()
        self.move(7481, 7487, day="12/01/2027（二）")
        (slug, n, day), = self.yua()
        self.assertEqual((slug, day), ("my:yua2027", "2027-01-12"))
        self.day = "2027-01-14"
        self.assertEqual((self.yua(), self.yua(), self.read(OSError)), ([], [], {}))

    def test_a_show_that_turns_up_on_hz_later(self):
        """先在商店找到、后来 Hz Event 也上架的，编号和首次看到的时间照旧，不会又当成新场次；Hz Event 撤了再回到商店的，也一样。"""
        d = show(name="音羽ゆあ2027初生誕祭", startDate="2027-01-19T19:30:00+08:00", performer=[{"name": "Holic Q"}])
        hz = lambda url: '"event_path":"A","event_start_date":"2027-01-19T11:30:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>' if "hz-event" in url else self.ask(url)
        for shows, slug in (((), "pk:7481"), (("yua2027",), "my:yua2027")):
            self.store, self.day = Store(":memory:"), "2026-12-28"
            self.only(*shows)
            was = self.read()[slug]
            for self.day, ask, at in (("2026-12-29", hz, "hz:A"), ("2026-12-30", None, slug), ("2026-12-31", hz, "hz:A")):
                got = self.read(ask)
                self.assertEqual((got[at]["id"], got[at]["first_seen"], len(got)), (was["id"], was["first_seen"], 2))
            d["startDate"] = "2027-01-26T19:30:00+08:00"  # 两边日期不一样了，是两条，编号不能重
            apart = {s: e["id"] for s, e in self.read(hz).items()}
            self.assertEqual(len({*apart.values()}), 3)
            d["startDate"] = "2027-01-19T19:30:00+08:00"
            self.assertEqual((self.read(hz)["hz:A"]["id"], self.read()[slug]["id"]), (apart["hz:A"], apart[slug]))  # 又对上了、又只剩商店的：都是说过的编号

    def test_a_show_first_seen_on_weibo_borrows_the_poster(self):
        """微博那条没有海报的，用商店里的这张。"""
        self.read()
        hub = tw.Hub(self.store, Path(self.tmp.name))
        with mock.patch.object(tw, "http", lambda u, *a, **k: (None, b"\xff\xd8\xff...")):
            hub.posters()
        mine = {"date": "2027-01-19", "city": "香港", "title": "音羽ゆあ2027初生誕祭", "venue": "茶豆", "start": "19:30", "lineup": ["音羽ゆあ"], "sources": [], "ticket_url": None, "prices": []}
        a, b = hub.fill([mine, {**mine, "pic": "x"}])
        self.assertTrue((hub.dir / f"{a['pic']}.jpg").exists())
        self.assertEqual((b["pic"], a["shop"]), ("x", "Peacock"))

    def test_a_shop_poster_for_a_show_on_hz(self):
        """Hz Event 上也有的同一场，不重复放；那边没有海报的，用商店里的。"""
        d = show(name="音羽ゆあ2027初生誕祭", startDate="2027-01-19T19:30:00+08:00", performer=[{"name": "Holic Q"}])
        got = self.read(lambda url: '"event_path":"A","event_start_date":"2027-01-19T11:30:00"' if url.endswith("/events") else f'<script type="application/ld+json">{json.dumps(d)}</script>' if "hz-event" in url else self.ask(url))
        self.assertEqual((got["hz:A"]["poster"].rsplit("/", 1)[1], "my:yua2027" in got), (YUA, False))

    def test_notes(self):
        self.assertEqual([hk.day_of(x) for x in ("06/01/27 (三)", "02·10·2026(Fri)", "2026年7月7日 (二)", "10/1/2027(日)", "31/02/2027", "02/01/2027 & 03/01/2027", "06/01/27(Thu)")], ["2027-01-06", "2026-10-02", "2026-07-07", "2027-01-10", None, None, None])
        self.assertEqual(hk.guests("Guests:\n甲\n乙 x 丙\n\n丁、戊"), ["甲", "乙 × 丙"])
        self.assertEqual(hk.guests("嘉賓:甲、乙@某团、\n丙(排名不分先後)\nTicket\nVIP、A"), ["甲", "乙@某团", "丙"])
        self.assertEqual(hk.guests("嘉賓：甲、以及神秘嘉賓、TBA、Secret Guest、シークレット花言葉".replace("：", ":")), ["甲", "シークレット花言葉"])
        self.assertEqual([hk.guests(f"Guests:{x}") for x in ("後日公布", "敬請期待", "稍後公佈", "近日公開", "To be announced", "Secret Guest", "待定", "OCTOBER")], [[]] * 7 + [["OCTOBER"]])
        self.assertEqual([hk.star(x) for x in ("合同生誕祭2027", "三人生誕祭", "1月生誕祭", "甲甲×乙乙合同生誕祭")], [[], [], [], ["甲甲", "乙乙"]])
        self.assertEqual([hk.star(x) for x in ("「雨のち晴れ」多々良ぽえ初·生誕祭2026", "2026白藤にや生誕祭｜Still Alive！", "甲甲&乙乙生誕祭", "Peacock Party vol.4")], [["多々良ぽえ"], ["白藤にや"], ["甲甲", "乙乙"], []])


if __name__ == "__main__":
    unittest.main()
