import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import stall, tw
from radar.store import Store

ART = "https://static.accupass.com/eventbanner/1.jpg"
PEOPLE = {"items": [{"slug": s, "name": n, "type": t} for s, n, t in (("a", "甲團", "group"), ("b", "乙團/BETA", "group"), ("c", "💫小丙💫", "member"), ("m", "男團", "group"))]}
PLACES = {"items": [{"name": "某劇場", "address": "241新北市三重區某路1號", "embedUrl": "x!2d121.5!3d25.05!3m2"}]}
OFFERS = [{"name": "早鳥｜一般票", "price": 700, "priceCurrency": "TWD", "validFrom": "2020-01-01T16:00:00.000Z", "validThrough": "2020-02-01T15:59:00.000Z"},
          {"name": "預購｜前方票", "price": 1200, "priceCurrency": "TWD", "validFrom": "2020-02-01T16:00:00.000Z", "validThrough": "2099-01-08T15:59:00.000Z", "availability": "https://schema.org/InStock"}]


def cuti(**k):
    return {"@type": "Event", "name": "某祭 EP.5", "startDate": "2099-01-09T02:00:00.000Z", "endDate": "2099-01-09T13:30:00.000Z", "location": {"name": "某劇場"}, "offers": OFFERS,
            "description": "旗袍 LIVE（10:00 入場、10:40 開演）。\r\n\r\n【演出陣容（3 組）】\r\n甲團、乙團-先行版、小丙\r\n\r\n【入場須知】\r\n・分流", **k}


def accu(**k):
    return {"@type": "Event", "name": "🫧 小丙生誕祭 🫧", "startDate": "2099-01-24T14:00:00+08:00", "endDate": "2099-01-24T22:30:00+08:00", "location": {"name": "別的地方", "address": "台灣高雄市某路"}, "image": ART,
            "performer": [{"name": "乙團／BETA"}, {"name": "小丙（Bing）"}], "organizer": {"name": "某主辦"}, "eventStatus": "https://schema.org/EventScheduled", **k}


class Taiwan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.book = Path(self.tmp.name) / "hub.json"
        self.write(shows=[])
        self.store, self.cv, self.ac, self.asked = Store(":memory:"), {"e5": cuti()}, {"11": accu()}, []

    def write(self, **k):
        self.book.write_text(json.dumps({"hosts": [], "groups": ["a", "b"], "no": ["m"], "alias": {"丙丙": "c"}, **k}), "utf-8")

    def ask(self, url):
        self.asked.append(url)
        page = lambda d: f'<script type="application/ld+json">{json.dumps({"@graph": [d, {"@type": "Event", "superEvent": {}}]})}</script>'
        if url.endswith("/calendar"):
            return '"initialCalendar":' + json.dumps([{"title": "x", "kind": "event", "href": f"/activities/{k}", "id": "1", "start": d["startDate"]} for k, d in self.cv.items()], separators=(",", ":")).replace('"', '\\"')
        if "/search?" in url:
            return "".join(json.dumps({"eventIdNumber": i, "photoUrl": "p", "name": d["name"], "startDateTime": d["startDate"]}, ensure_ascii=False, separators=(",", ":")).replace('"', '\\"') for i, d in self.ac.items())
        k = url.rsplit("/", 1)[1]
        return page(self.cv.get(k) or self.ac[k])

    def read(self, ask=None):
        with mock.patch.object(stall, "_get", ask or self.ask), mock.patch.object(tw, "_json", lambda p: PEOPLE if p.startswith("perf") else PLACES):
            return stall.Stall(self.store, self.book).refresh()

    def events(self, rows=()):
        return tw.Hub(self.store).events(list(rows))

    def test_read(self):
        self.assertEqual(self.read(), 2)
        a, b = self.events()
        self.assertEqual((a["title"], a["date"], a["open"], a["start"], a["end"], a["city"], a["spot"][:2], a["lineup"], a["shop"], a["sell"]), ("某祭 EP.5", "2099-01-09", "10:00", "10:40", "21:30", "新北", [25.05, 121.5], ["甲團", "乙團", "小丙"], "CutiVerse", 1))
        self.assertEqual(a["prices"], [{"name": "预售 前方票", "price": 1200, "cur": "NT$"}])
        self.assertEqual((b["title"], b["start"], b["city"], b["lineup"], b["prices"], b["ticket_url"]), ("小丙生誕祭", "14:00", "高雄", ["乙團", "小丙"], [], "https://www.accupass.com/event/11"))
        self.assertFalse({"slug", "slugs", "ig", "poster", "card", "live"} & (a.keys() | b.keys()))
        self.assertEqual(json.loads(self.store.meta("stall"))["events"][1]["poster"], ART)
        self.assertEqual((self.read(), [e["id"] for e in self.events()]), (0, [a["id"], b["id"]]))

    def test_other_circles_stay_out(self):
        """不认识的阵容、男团、国外的活动不上网页，看过的三天内不再打开。"""
        self.cv = {"a": cuti(description="【演出陣容】\n甲、乙、丙、丁"), "b": cuti(description="【演出陣容】\n甲團、男團"), "c": cuti(location={"name": "Bangkok Hall"})}
        self.ac = {"12": accu(performer=[{"name": "路人"}]), "13": accu(name="紅酒品飲會")}
        self.assertEqual((self.read(), self.events()), (0, []))
        self.assertIn("https://www.accupass.com/event/12", self.asked)
        self.assertNotIn("https://www.accupass.com/event/13", self.asked)
        self.asked.clear()
        self.read()
        self.assertNotIn("https://www.accupass.com/event/12", self.asked)

    def test_the_last_copy_is_kept(self):
        """网站读不到就用上次的；取消了会标出来。"""
        self.read()
        self.assertEqual(self.read(mock.Mock(side_effect=OSError)), 0)
        self.assertEqual(len(self.events()), 2)
        self.ac["11"]["eventStatus"] = "https://schema.org/EventCancelled"
        self.read()
        self.assertEqual([e["status"] for e in self.events()], [None, "cancelled"])

    def test_checked_by_hand_comes_first(self):
        show = {"title": "小丙2099生誕祭", "date": "2099-01-24", "open": "14:00", "start": "14:30", "venue": "某劇場", "host": "某主辦", "lineup": ["丙丙", "甲團"]}
        self.write(shows=[{**show, "slug": "ac:11", "url": "https://www.accupass.com/event/11", "shop": "ACCUPASS", "prices": [["预售票", 800]]},
                          {**show, "slug": "x", "date": "2099-02-01", "title": "在售", "url": "https://t.example/1", "shop": "iNDIEVOX", "live": 1}, {**show, "slug": "y", "date": "2099-02-02", "title": "官网", "url": "https://o.example/", "hint": "以官网为准"}])
        self.read()
        got = {e["title"]: e for e in self.events()}
        self.assertEqual(sorted(got), sorted(["某祭 EP.5", "小丙2099生誕祭", "在售", "官网"]))
        self.assertEqual((got["小丙2099生誕祭"]["start"], got["小丙2099生誕祭"]["prices"][0]["price"], got["在售"]["sell"], got["在售"]["on_sale"], got["官网"]["ticket_url"], got["官网"]["ticket_hint"]), ("14:30", 800, 1, True, None, "以官网为准"))

    def test_one_page_that_does_not_open(self):
        """有一场的页面打不开：留着上次的，新开的照样读进来。"""
        self.read()
        self.ac = {"12": accu(name="小丁生誕祭")}  # 11 从搜索里没了，页面也打不开
        self.read(); self.read()
        self.assertEqual(sorted(e["title"] for e in self.events()), ["小丁生誕祭", "小丙生誕祭", "某祭 EP.5"])

    def test_shown_once(self):
        """资料站或微博已经有的同一场，不重复放。"""
        self.read()
        same = {"date": "2099-01-09", "city": "新北", "title": "某祭 EP.5", "venue": "某劇場", "start": "10:40", "lineup": [], "sources": []}
        self.assertEqual([e["title"] for e in self.events([same])], ["小丙生誕祭"])
        self.store.meta("hub", json.dumps({"events": [{**same, "slug": "s", "slugs": {}, "id": 900001}]}))
        self.assertEqual([e["id"] for e in self.events() if e["date"] == "2099-01-09"], [900001])

    def test_words(self):
        self.assertEqual([stall.clocks(x) for x in ("10:00 入場、10:40 開演", "OPEN 09:45｜START 10:20", "開場 9:30 開演 10:00", "晚上見")], [("10:00", "10:40"), ("09:45", "10:20"), ("09:30", "10:00"), (None, None)])
        self.assertEqual(stall.cast("🎤 演出者\r\n甲團\r\n乙團 / 小丙\r\n\r\n會員"), ["甲團", "乙團", "小丙"])
        self.assertEqual(stall.cast("🎤 出演團體\n甲團 / 小丙\n━━━━\n票價"), ["甲團", "小丙"])
        self.assertEqual((stall.local("2027-01-08T15:59:00.000Z"), stall.local("2027-01-24T14:00:00+08:00")), ("2027-01-08T23:59", "2027-01-24T14:00"))
        self.assertEqual(tw.capitals("21-ᴘᴏxxɪᴏɴ- Taxi"), "21-POXXION- Taxi")

    def test_the_book(self):
        """清单里的写法都能用。"""
        b = json.loads(Path(stall.__file__).with_name("hub.json").read_text("utf-8"))
        self.assertEqual(len({s["slug"] for s in b["shows"]}), len(b["shows"]))
        for s in b["shows"]:
            self.assertTrue(s["lineup"] and s["host"] and s["start"] and s["url"].startswith("https://") and s.get("art", "https://static.accupass.com/").startswith(tw.ART), s["title"])


if __name__ == "__main__":
    unittest.main()
