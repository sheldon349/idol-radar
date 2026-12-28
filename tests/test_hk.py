import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import hk, tw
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


if __name__ == "__main__":
    unittest.main()
