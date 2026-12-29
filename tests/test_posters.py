import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import pics, posters
from radar.pics import Pics
from radar.pool import Pool
from radar.store import Store

ROOT = Path(__file__).parents[1]
P = "008vbpJRgy1ijmifhmdxij373w3zyx7{}"
A = {"date": "12-26", "city": "上海", "venue": "", "open": "", "start": "", "prices": [], "lineup": []}


def show(**kw):
    return {"id": 1, "title": "冬日公演", "date": "2026-12-26", "city": "上海", "venue": None, "open": None, "start": None, "end": None, "prices": [], "lineup": [], "tags": [], "status": None,
            "sources": [{"kind": "主催", "author": "甲社", "url": "u1", "pics": [P.format(1)]}], "pic": P.format(1), **kw}


class Posters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = Store(self.dir / "r.db")
        self.addCleanup(self.store.db.close)
        self.pool = Pool({"候鸟航线": 9, "晨昏境": 9, "HoshiBoshi": 9, "澪澪MIO": 9, "星巡Hoshimeguri": 9})

    def fill(self, lines, few=True, e=None, **a):
        """图上认出来的字是 lines，模型说的是 a。"""
        self.store.meta(f"pic:{P.format(1)}", json.dumps(pics.digest([[[10, 60 * i, 400, 60 * i + 40], x, 0.9] for i, x in enumerate(lines)], [1000, 1500])))
        self.store.meta(f"look:{P.format(1)}", json.dumps({"w": posters.WAY, "a": {**A, **a}}))
        return posters.fill(show(**(e or {})), self.store, self.pool, few)

    def test_what_the_poster_says_fills_the_blanks(self):
        lines = ["冬日公演", "2026.12.26", "Open 12.30", "Start 13:00", "聚一场5号馆", "预售 ¥68", "现场 ¥88", "候鸟航線", "晨昏境", "HoshiBoshi", "新来的团"]
        said = dict(open="12:30", start="13:00", venue="聚一场5号馆", prices=[68, 88], lineup=["候鸟航线", "晨昏境", "HoshiBoshi", "新来的团", "特典会", "甲社"])
        self.assertEqual(self.fill(lines, **said), {"open": "12:30", "start": "13:00", "venue": "聚一场5号馆", "prices": [{"name": "预售票", "price": 68}, {"name": "现场票", "price": 88}],
                                                    "lineup": ["候鸟航线", "晨昏境", "HoshiBoshi", "新来的团"]})
        full = {"open": "12:00", "start": "12:40", "venue": "别处剧场", "prices": [{"name": "普票", "price": 50}], "lineup": ["甲", "乙", "丙"]}
        self.assertEqual(self.fill(lines, False, full, **said), {})  # 博文写了的，以博文为准

    def test_what_is_not_on_the_poster_is_not_used(self):
        self.assertEqual(self.fill(["冬日公演", "2026.12.26"], start="19:00", open="18:30", venue="星光剧场", prices=[68], lineup=["没有的团", "也没有的团"]), {})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "START 19:00"], date="12-27", start="19:00"), {})  # 日子说错了
        self.assertEqual(self.fill(["冬日公演", "2026.12.25-12.26", "START 19:00"], start="19:00"), {})  # 两天写在一张图上

    def test_the_last_time_is_not_the_first(self):
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "入场 17:30", "演出 18:00-21:00"], open="17:30", start="21:00"), {"open": "17:30", "start": "18:00"})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "演出时间", "13:00-13:20 甲", "13:20-13:40 乙", "13:40-14:00 丙"], start="13:40"), {})  # 中间一组上台的时间
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "START 18:00", "特典会 17:00-17:50"], start="18:00"), {"start": "18:00"})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "OPEN 17:30", "START 18:00"], e={"start": "18:00"}, open="17:30", start="18:00"), {"open": "17:30"})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "OPEN 17:30", "START 18:00"], e={"start": "19:00"}, open="17:30", start="18:00"), {})

    def test_a_fancy_time_can_be_unread(self):
        """时间写成花体字，图片识字一个也没认出来：入场、开演两个都写了，前后说得通，就用。"""
        head = ["冬日公演", "2026.12.26", "OPEN", "START"]
        self.assertEqual(self.fill(head[:2], open="17:30", start="18:00"), {})  # 图上连这几个字都认不出
        self.assertEqual(self.fill(head, open="17:30", start="18:00"), {"open": "17:30", "start": "18:00"})
        self.assertEqual(self.fill(head, start="18:00"), {})
        self.assertEqual(self.fill(head, open="13:00", start="18:00"), {})
        self.assertEqual(self.fill([*head, "START 16:00"], open="17:30", start="18:00"), {})  # 图上认出了更早的
        self.assertEqual(self.fill([*head, "17:45 START"], open="17:30", start="18:00"), {})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26oPEN:17:30 START:18:00"], open="17:30", start="18:00"), {"open": "17:30", "start": "18:00"})
        self.assertEqual(self.fill([*head, "18:00 START"], open="18:00", start="18:00"), {"start": "18:00"})  # 同一个时间填了两遍

    def test_only_tickets_have_a_price_here(self):
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "预售:68元 现场:88元"], prices=[68, 88]), {"prices": [{"name": "票价", "price": 68}, {"name": "", "price": 88}]})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "票价", "68元"], prices=[68]), {"prices": [{"name": "票价", "price": 68}]})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "¥68", "¥128"], prices=[128, 68]), {"prices": [{"name": "票价", "price": 68}, {"name": "", "price": 128}]})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "特典券 60元"], prices=[60]), {})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "门牌 268"], prices=[268]), {})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "票价 68元"], e={"tags": ["免费"]}, prices=[68]), {})

    def test_a_hall_in_another_city_is_not_ours(self):
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "MAO Livehouse 广州"], venue="MAO Livehouse 广州"), {})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "甲社剧场"], venue="甲社"), {})  # 主办的名字
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "月光小剧场"], venue="月光小剧场"), {"venue": "月光小剧场"})  # 没见过的，图上得写着

    def test_a_lineup_needs_groups_we_know(self):
        lines = ["冬日公演", "2026.12.26", "小梨", "夏夏", "阿月"]
        self.assertEqual(self.fill(lines, lineup=["小梨", "夏夏", "阿月"]), {})  # 一张都是成员名字的
        lines = ["冬日公演", "2026.12.26", "候鸟航线", "晨昏境"]
        self.assertEqual(self.fill(lines, e={"title": "候鸟航线 二周年专场", "lineup": ["候鸟航线"]}, lineup=["候鸟航线", "晨昏境"]), {})
        self.assertEqual(self.fill(lines, e={"lineup": ["澪澪MIO"]}, lineup=["候鸟航线", "晨昏境"]), {})  # 已经知道会来的那组不在里面：不是这一场的
        self.assertEqual(self.fill(lines, e={"lineup": ["晨昏境"]}, lineup=["候鸟航线", "晨昏境"]), {"lineup": ["候鸟航线", "晨昏境"]})
        self.assertEqual(self.fill(lines, lineup=["候鸟航线", "晨昏境", "SkyLine_Studio"]), {})

    def test_the_page_shows_it(self):
        self.fill(["冬日公演", "2026.12.26", "START 18:00", "候鸟航线", "晨昏境"], start="18:00", lineup=["候鸟航线", "晨昏境"])
        e = show()
        shelf = Pics(self.store, self.dir / "pics")
        with mock.patch.object(self.store, "events", lambda *a, **k: [e]):
            got = shelf.dress(e, [e], self.pool)
            self.assertEqual((got["start"], got["lineup"]), ("18:00", ["候鸟航线", "晨昏境"]))
            self.assertEqual(json.loads(self.store.meta("bill:1")), ["候鸟航线", "晨昏境"])  # 找成员、取头像时也要用
            shelf.tidy()
            self.assertTrue(self.store.meta(f"look:{P.format(1)}"))
        with mock.patch.object(self.store, "events", lambda *a, **k: []):
            shelf.tidy()
        self.assertFalse(self.store.meta(f"look:{P.format(1)}"))  # 演完就清掉

    def test_which_ones_to_read(self):
        rows = [show(id=1, date="2026-12-30", pic=P.format(1)), show(id=2, date="2026-12-27", pic=P.format(2)), show(id=3, date="2026-12-20", pic=P.format(3)), show(id=4, pic=None), show(id=800001, pic=P.format(4)),
                show(id=5, pic=P.format(5), start="18:00", venue="甲", prices=[{"name": "普票", "price": 1}], lineup=["甲", "乙"])]
        want = lambda seen: posters.wanted(rows, seen, "2026-12-26")
        self.assertEqual(want({}), [P.format(2), P.format(1)])
        full = {"start": "18:00", "venue": "甲", "prices": [{"name": "普票", "price": 1}], "lineup": ["甲"]}
        self.assertEqual([posters.lacks(show(title=t, **full)) for t in ("甲 一周年 OneMan", "冬日公演")], [False, True])
        self.assertEqual(want({P.format(2): {"w": posters.WAY, "a": A}}), [P.format(1)])
        self.assertEqual(want({P.format(2): {"w": posters.WAY - 1, "a": A}, P.format(1): {"w": posters.WAY, "n": 3}}), [P.format(2)])  # 换了问法重读；试过三回的不再试

    def test_one_by_one(self):
        rows, seen, kept = [show(pic=P.format(i), date="2099-01-01") for i in (1, 2)], {}, []
        reader = mock.Mock(ask=mock.Mock(side_effect=[A, ValueError]))
        with mock.patch.object(posters, "shrink", lambda b: "x"), self.assertLogs("radar", "WARNING"):
            self.assertEqual(posters.work(rows, seen, reader, lambda b: kept.append(len(b)), 1e12, lambda p: b""), 1)
        self.assertEqual((kept, seen[P.format(1)]["a"], seen[P.format(2)]["n"]), ([1, 2], A, 1))
        posters.learn(self.store, self.dir / "没有这个文件")
        (self.dir / "a.json").write_text(json.dumps({**seen, "../坏的": {"w": 1}}), "utf-8")
        posters.learn(self.store, self.dir / "a.json")
        self.assertEqual(posters.answer(self.store, P.format(1)), A)
        self.assertEqual(posters.answer(self.store, P.format(2)), {})
        self.assertEqual(len(self.store.meta_keys("look:")), 2)

    def test_it_is_called_now_and_then(self):
        page = self.dir / "state.json"
        page.write_text(json.dumps({"events": [show(date="2099-01-01")]}), "utf-8")
        self.assertTrue(posters.due(self.store, page))
        self.assertFalse(posters.due(self.store, page))  # 刚叫过
        self.store.meta("look-at", "0")
        self.assertTrue(posters.due(self.store, page))
        self.store.meta("look-at", "0")
        self.store.meta(f"look:{P.format(1)}", json.dumps({"w": posters.WAY, "a": A}))
        self.assertFalse(posters.due(self.store, page))

    def test_answers_go_up_without_showing_the_key(self):
        box, f = self.dir / "far.git", self.dir / "posters.json"
        subprocess.run(["git", "init", "-q", "--bare", str(box)], check=True)
        f.write_text("{}", "utf-8")
        self.assertTrue(posters.push(f, str(box)))
        f.write_text('{"a": 1}', "utf-8")
        self.assertTrue(posters.push(f, str(box)))
        self.assertEqual(subprocess.run(["git", "-C", str(box), "show", "posters:posters.json"], capture_output=True, text=True).stdout, '{"a": 1}')
        with self.assertLogs("radar", "WARNING") as log:
            self.assertFalse(posters.push(f, "https://x-access-token:SECRET@127.0.0.1:9/a.git"))
        self.assertNotIn("SECRET", "".join(log.output))

    def test_the_two_programs_fit_together(self):
        scan, look = ((ROOT / ".github/workflows" / f).read_text("utf-8") for f in ("scan.yml", "posters.yml"))
        self.assertIn("gh workflow run posters.yml", scan)
        self.assertLess(scan.index("posters.json"), scan.index("python3 -m radar.cloud"))
        self.assertIn("python3 -m radar.posters state.json posters.json eyes", look)
        self.assertEqual(look.count("GH_TOKEN"), 1)  # 只有推答案那一步有钥匙
        self.assertNotIn("secrets.", look)

    @unittest.skipUnless(subprocess.run([sys.executable, "-c", "import PIL"], capture_output=True).returncode == 0, "没装读图片的库")
    def test_a_big_picture_is_made_smaller(self):
        big = subprocess.run([sys.executable, "-c", "import sys;from PIL import Image;Image.new('RGBA',(3000,4000)).save(sys.stdout.buffer,'PNG')"], capture_output=True, check=True).stdout
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x"}):
            self.assertTrue(posters.shrink(big).startswith("data:image/jpeg;base64,/9j/"))


if __name__ == "__main__":
    unittest.main()
