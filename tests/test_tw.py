import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import tw
from radar.store import Store

DAY = "2099-01-02"


def perf(name, slug):
    return {"name": name, "slug": slug}


def show(**k):
    return {"slug": "x-1", "title": "公演 Vol.1", "date": DAY, "hostSlug": "somebody", "doors": f"{DAY}T11:00:00", "start": f"{DAY}T11:20:00", "venueSlugs": ["v"], "announcements": {"instagram": "https://www.instagram.com/p/1/"},
            "tickets": [{"label": "現場票", "price": "600", "currency": "NTD"}, {"label": "女性", "price": "0", "currency": "NTD"}], "bannerImage": tw.IMG + "a.jpg", "cancelled": False,
            "performers": [{"type": "performance", "performers": [perf("木苺FRUCTOSE", "kiichigo_fructose")]}], **k}


class Taiwan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hub, self.made, self.asked = tw.Hub(Store(":memory:"), Path(self.tmp.name)), "1", []
        self.shows = {"x-1": show()}
        self.people = {"kiichigo_fructose": {"name": "木苺FRUCTOSE", "type": "group", "social": {"instagram": "https://www.instagram.com/kf/"}, "members": [{"slug": "a"}, {"slug": "b"}, {"slug": "c"}]},
                       "a": {"name": "甲子🌧️12/26生誕祭@某處", "type": "member", "social": {"instagram": "https://www.instagram.com/a/"}, "avatarImage": tw.IMG + "face.jpg"},
                       "b": {"name": "𓆩乙女𓆪", "type": "member"}, "c": {"name": "已毕业", "type": "member", "archived": True}}

    def ask(self, path):
        self.asked.append(path)
        kind, _, slug = path[:-5].partition("/")
        if path == "index.json":
            return {"generatedAt": self.made}
        if kind == "events":
            return self.shows[slug] if slug else {"items": [{"slug": s, "date": x["date"]} for s, x in self.shows.items()]}
        if kind == "performers":
            return self.people[slug]
        return {"items": [{"slug": "v", "name": "某音樂", "address": "10862臺北市萬華區某街1號", "embedUrl": "https://maps/!2d121.505509!3d25.045826!"}] if kind == "venues" else [{"slug": "somebody", "name": "某企划"}]}

    def read(self):
        with mock.patch.object(tw, "_json", self.ask):
            return self.hub.refresh()

    def test_names(self):
        one = tw.tidy_name
        self.assertEqual([one(x) for x in ("七瀬円香🌧️12/26生誕祭@杰克", "𓆩鬼塚湊𓆪", "雪薇♥️Yukibi", "@兔兔子🐰つつ子", "MEぐ ܸ+", "布呤ᴘᴜʀɪɴ", "EMOKO-イモコ-", "ヴァリス")],
                         ["七瀬円香", "鬼塚湊", "雪薇 Yukibi", "兔兔子 つつ子", "MEぐ", "布呤PURIN", "EMOKO-イモコ-", "ヴァリス"])
        self.assertEqual([one(x) for x in ("し。", "SETXUNA。", "YUI ゆい ⁺ ˚⋆｡°", "一ノ瀬 かな⚰️卒。")], ["し。", "SETXUNA。", one("YUI ゆい"), one("一ノ瀬 かな⚰️卒")])
        self.assertEqual([one(x, True) for x in ("♡ 曖昧な宝石 ♡", "月宵◇クレシエンテ", "Heart pickᰔ", "Happy Holiday!!", "おれ。")], ["曖昧な宝石", "月宵◇クレシエンテ", "Heart pick", "Happy Holiday!!", "おれ。"])

    def test_event(self):
        self.shows["x-1"]["schedule"] = [
            {"type": "break", "startTime": f"{DAY}T11:00:00", "endTime": f"{DAY}T11:20:00", "label": "開場"},
            {"type": "performance", "startTime": f"{DAY}T11:20:00", "endTime": f"{DAY}T11:40:00", "performers": [perf("木苺FRUCTOSE", "kiichigo_fructose")], "meetAndGreet": {"startTime": f"{DAY}T11:45:00", "endTime": f"{DAY}T12:55:00", "area": "a"}},
            {"type": "performance", "startTime": f"{DAY}T23:50:00", "endTime": "2099-01-03T00:10:00", "performers": [perf("甲子", "a")]}]
        self.assertEqual(self.read(), 1)
        e, = self.hub.events([])
        self.assertEqual((e["id"], e["city"], e["open"], e["start"], e["last"], e["perk"]), (tw.FIRST, "台北", "11:00", "11:20", 1450, "12:55"))
        self.assertEqual(e["prices"], [{"name": "現場票", "price": 600, "cur": "NT$"}, {"name": "女性", "price": 0, "cur": "NT$"}])
        self.assertEqual(e["spot"][:2], [25.045826, 121.505509])
        self.assertEqual(e["tt"][0]["rows"][1], {"a": 680, "b": 700, "n": "木苺FRUCTOSE", "pa": 705, "pb": 775, "p": "A区"})
        self.assertEqual([(s["author"], s["url"]) for s in e["sources"]], [("某企划", "https://www.instagram.com/p/1/"), ("地下偶像資訊站", "https://idolinfohub.com/events/x-1")])
        self.assertEqual(e["who"], {"木苺FRUCTOSE": "https://www.instagram.com/kf/", "甲子": "https://www.instagram.com/a/"})
        self.assertFalse({"poster", "card", "slugs", "slug"} & e.keys())
        crew = self.hub.cast([e])["https://www.instagram.com/kf/"]["m"]
        self.assertEqual([(m[0], m[1]) for m in crew], [("https://www.instagram.com/a/", "甲子"), ("https://www.instagram.com/kf/", "乙女")])  # 毕业的不列，没有主页的用团的

    def test_a_map_seen_from_far_away(self):
        at = lambda wide, address="某市某路1号": tw.spot({"name": "某音樂", "address": address, "embedUrl": f"https://maps/!1d{wide}!2d121.481785!3d25.030012!"})
        self.assertEqual(at("3614.9"), [25.030012, 121.481785, "某音樂", "某市某路1号"])
        self.assertEqual(at("28921.3"), [None, None, "某音樂", "某市某路1号"])  # 画面的中心离场馆几公里，只留地址
        self.assertIsNone(at("28921.3", None))

    def test_an_hour_written_with_one_digit(self):
        """「2026-11-07T9:30:00」也读得懂；有一场读不懂的，别的照常。"""
        self.shows["x-1"] = show(doors=f"{DAY}T9:00:00", start=f"{DAY}T9:30:00")
        self.shows["x-2"] = show(slug="x-2", title="公演 Vol.2", start=5)
        with self.assertLogs("radar", "WARNING"):
            self.read()
        self.assertEqual([(e["title"], e["open"], e["start"]) for e in self.hub.events([])], [("公演 Vol.1", "09:00", "09:30")])

    def test_until_when(self):
        """票名里写着卖到几时：过了就写截止；「共10位」留着，几天通用的日期不动。副标题写着生日，也是生诞。"""
        day = "2027-01-21"
        self.assertEqual([tw.window(n, day) for n in ("王室貴賓（共10位，預購 12/15 19:00～12/28 23:59）", "早鳥票（11/01－11/10）", "預售票（12/04 23:59 截止）")],
                         [("王室貴賓（共10位）", {"from": "2026-12-15T19:00", "to": "2026-12-28T23:59"}), ("早鳥票", {"from": "2026-11-01T00:00", "to": "2026-11-10T23:59"}), ("預售票", {"from": "", "to": "2026-12-04T23:59"})])
        self.assertEqual({tw.window(n, day)[1] == {} for n in ("兩日票 1/21－1/22", "單日票 1/21-1/22", "當日票", "生日套票 1/1-1/2")}, {True})
        self.shows["x-1"] |= {"subtitle": "2099 SOMEONE'S BIRTHDAY LIVE", "tickets": [{"label": "THE ROYAL GUEST｜王室貴賓（共10位，預購 12/15 19:00～12/28 23:59）", "price": 1800}]}
        self.read()
        for at, want in (("2098-12-20T10:00", (True, None, None)), ("2098-12-29T00:10", (True, None, "预售已截止")), ("2098-12-01T00:00", (False, "2098-12-15T19:00", None))):
            with mock.patch.object(tw.hk, "now", lambda: dt.datetime.fromisoformat(at)):
                e, = self.hub.events([])
            self.assertEqual((e["on_sale"], e["sale_at"], e["ticket_hint"]), want)
            self.assertEqual((e["prices"], e["sell"], e["tags"]), ([{"name": "THE ROYAL GUEST｜王室貴賓（共10位）", "price": 1800, "cur": "NT$"}], 0, ["生诞"]))

    def test_only_reviewed_groups(self):
        crowd = [{"type": "performance", "performers": [perf(f"团{i}", f"new{i}")]} for i in range(4)]
        self.shows = {"a": show(slug="a", performers=crowd), "b": show(slug="b", performers=[*crowd[:2], {"performers": [perf("木苺FRUCTOSE", "kiichigo_fructose")]}]),
                      "c": show(slug="c", performers=[{"performers": [perf("TPE48", "tpe48")]}])}
        self.people |= {f"new{i}": {"name": f"团{i}", "type": "group"} for i in range(4)}
        self.read()
        self.assertEqual([x["slug"] for x in json.loads(self.hub.store.meta("hub"))["events"]], ["b"])

    def test_reads_again_only_when_changed(self):
        self.read()
        self.asked.clear()
        self.assertEqual((self.read(), self.asked), (0, ["index.json"]))
        self.made, self.shows["x-2"] = "2", show(slug="x-2", title="公演 Vol.2", start=f"{DAY}T18:00:00")
        self.assertEqual(self.read(), 1)
        self.assertEqual([(e["id"], e["title"]) for e in self.hub.events([])], [(tw.FIRST, "公演 Vol.1"), (tw.FIRST + 1, "公演 Vol.2")])
        self.made, self.shows["x-1"]["cancelled"] = "3", True
        self.assertEqual(self.read(), 1)
        self.assertEqual([e["status"] for e in self.hub.events([])], ["cancelled", None])
        self.assertEqual([e["title"] for e in self.hub.events([{"date": DAY, "title": "公演 Vol.1", "city": None, "start": None}])], ["公演 Vol.2"])  # 微博上已经有了

    def test_a_failed_read_is_tried_again(self):
        self.read()
        real, self.made = self.ask, "2"
        with mock.patch.object(tw, "_json", lambda p: (_ for _ in ()).throw(OSError()) if p.startswith("events/") else real(p)), self.assertLogs("radar", "WARNING"):
            self.hub.refresh()
        self.assertEqual(len(self.hub.events([])), 1)  # 上次的还在
        self.asked.clear()
        self.read()
        self.assertIn("events/x-1.json", self.asked)

    def test_pictures(self):
        self.read()
        (self.hub.dir / "t_old.jpg").write_bytes(b"")
        with mock.patch.object(tw, "http", return_value=(None, b"\xff\xd8\xff...")):
            self.assertEqual(self.hub.posters(), 3)  # 海报大小各一张，头像一张
            self.assertEqual(self.hub.posters(), 0)
        e, = self.hub.events([])
        self.assertEqual((e["big"], (self.hub.dir / f"{e['pic']}.webp").exists(), (self.hub.dir / "t_old.jpg").exists()), (1, True, False))
        self.assertTrue(self.hub.cast([e])["https://www.instagram.com/kf/"]["m"][0][4].startswith("tw"))

    def test_one_place(self):
        """台湾各地合成一处，原来的城市写在场地前面。"""
        self.assertEqual([tw.gather(e) for e in ({"city": "新北", "venue": "某劇場"}, {"city": "台北", "venue": "台北某館"}, {"city": "高雄", "venue": None}, {"city": "广州", "venue": "某处"}, {"city": None, "home": "台北"})],
                         [{"city": "台湾", "venue": "新北 某劇場"}, {"city": "台湾", "venue": "台北某館"}, {"city": "台湾", "venue": "高雄"}, {"city": "广州", "venue": "某处"}, {"city": None, "home": "台湾"}])
        self.assertEqual([tw.gather({"city": "日本", "venue": v})["venue"] for v in ("吉祥寺SEATA", "某某SEATA")], ["东京 吉祥寺SEATA", "某某SEATA"])
        self.assertEqual([tw.region(c) for c in ("台南", "香港", None)], ["台湾", "香港", None])


if __name__ == "__main__":
    unittest.main()
