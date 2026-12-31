import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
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
                                                    "lineup": ["候鸟航线", "晨昏境", "HoshiBoshi"]})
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
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "月光城负一楼舞台"], venue="月光城负一楼舞台"), {"venue": "月光城负一楼舞台"})
        self.assertEqual(self.fill(["冬日公演", "2026.12.26", "主舞台"], venue="主舞台"), {})

    def test_a_lineup_needs_groups_we_know(self):
        lines = ["冬日公演", "2026.12.26", "小梨", "夏夏", "阿月"]
        self.assertEqual(self.fill(lines, lineup=["小梨", "夏夏", "阿月"]), {})  # 一张都是成员名字的
        lines = ["冬日公演", "2026.12.26", "候鸟航线", "晨昏境"]
        self.assertEqual(self.fill(lines, e={"title": "候鸟航线 二周年专场", "lineup": ["候鸟航线"]}, lineup=["候鸟航线", "晨昏境"]), {})
        self.assertEqual(self.fill(lines, e={"lineup": ["澪澪MIO"]}, lineup=["候鸟航线", "晨昏境"]), {})  # 已经知道会来的那组不在里面：不是这一场的
        self.assertEqual(self.fill(lines, e={"lineup": ["晨昏境"]}, lineup=["候鸟航线", "晨昏境"]), {"lineup": ["候鸟航线", "晨昏境"]})
        self.assertEqual(self.fill(lines, lineup=["候鸟航线", "晨昏境", "SkyLine_Studio"]), {})

    def test_who_made_the_poster_is_not_in_the_show(self):
        """协办、摄影，没见过的名字（也可能是另一个圈子的），都不收；寿星是成员，不是团；主办的团名字写在演出名里，照收。"""
        two = ["冬日公演", "2026.12.26", "候鸟航线", "晨昏境"]
        for more, x in ((["协办:星光漫社"], "星光漫社"), (["摄影:老王同学"], "老王同学"), (["黑狼BLACKWOLF"], "黑狼BLACKWOLF")):
            self.assertEqual(self.fill([*two, *more], lineup=["候鸟航线", "晨昏境", x]), {"lineup": ["候鸟航线", "晨昏境"]}, x)
        self.assertEqual(self.fill([*two, "男子地下偶像拼盘"], lineup=["候鸟航线", "晨昏境"]), {})
        self.pool = Pool({"候鸟航线": 9, "晨昏境": 9, "小梨花": 9, "HoshiBoshi": 9})
        self.assertEqual(self.fill(["小梨花生诞祭", *two[1:], "小梨花"], e={"title": "小梨花生诞祭"}, lineup=["小梨花", "候鸟航线", "晨昏境"]), {"lineup": ["候鸟航线", "晨昏境"]})
        self.assertEqual(self.fill(["候鸟航线主催 冬日公演", "2026.12.26", "晨昏境 HoshiBoshi"], e={"title": "候鸟航线主催 冬日公演"}, lineup=["候鸟航线", "晨昏境", "HoshiBoshi"]), {"lineup": ["候鸟航线", "晨昏境", "HoshiBoshi"]})

    def test_the_doors_are_not_the_start(self):
        day = ["冬日公演", "2026.12.26", "演出地点:某处"]
        self.assertEqual(self.fill([*day, "入场 18:00"], open="18:00", start="18:00"), {})
        self.assertEqual(self.fill([*day, "入场 18:00"], e={"open": "18:00"}, start="18:00"), {})
        self.assertEqual(self.fill([*day, "演出阵容", "预售 19:00 开抢"], start="19:00"), {})
        self.assertEqual(self.fill([*day, "入场时间 18:30 演出 19:00"], open="17:30", start="18:00"), {})
        self.assertEqual(self.fill([*day, "入场时间 18:30 演出 19:00"], open="18:30", start="19:00"), {"open": "18:30", "start": "19:00"})

    def test_a_photo_ticket_is_not_admission(self):
        day = ["冬日公演", "2026.12.26"]
        self.assertEqual(self.fill([*day, "特典券", "无签 60R", "有签 80R"], prices=[60, 80]), {})
        self.assertEqual(self.fill([*day, "预售票 ¥68", "单人有签 ¥80"], prices=[68, 80]), {})
        self.assertEqual(self.fill([*day, "预售 ¥68", "特典券", "¥60"], prices=[68, 60]), {})
        self.assertEqual(self.fill([*day, "特典会", "预售票 ¥68"], prices=[68]), {"prices": [{"name": "预售票", "price": 68}]})
        self.assertEqual(self.fill([*day, "无料入场", "票价", "60R"], prices=[60]), {})

    def test_another_show_on_the_same_day(self):
        """一条帖子两张图，说的是同一天的两场：只有日子对得上的那张，场地、票价、阵容都不用。"""
        lines, said = ["星光偶像祭", "2026.12.26", "START 13:00", "聚一场5号馆", "预售 ¥68", "候鸟航线", "晨昏境"], dict(start="13:00", venue="聚一场5号馆", prices=[68], lineup=["候鸟航线", "晨昏境"])
        both = {"title": "月影拼盘", "sources": [{"kind": "主催", "author": "甲社", "url": "u1", "pics": [P.format(1), P.format(2)]}]}
        self.assertEqual(self.fill(lines, e=both, **said), {"start": "13:00"})
        self.assertEqual(set(self.fill(lines, e={"title": "月影拼盘"}, **said)), {"start", "venue", "prices", "lineup"})  # 只有一张图，名字是花体字认不出来

    def test_the_night_part_has_its_own_time(self):
        lines = ["冬日公演", "2026.12.26", "昼公演 OPEN 12:30 START 13:00", "夜公演 OPEN 17:30 START 18:00"]
        self.assertEqual(self.fill(lines, e={"day": "晚场"}, open="12:30", start="13:00"), {})
        self.assertEqual(self.fill(lines[:2] + ["OPEN 17:30 START 18:00"], e={"day": "晚场"}, open="17:30", start="18:00"), {"open": "17:30", "start": "18:00"})

    def test_a_hall_has_a_name(self):
        day = ["冬日公演", "2026.12.26"]
        for x in ("LIVE HOUSE", "文化中心", "Studio", "演出空间"):
            self.assertEqual(self.fill([*day, f"星光 {x} 2F"], venue=x), {}, x)
        self.assertEqual(self.fill([*day, "聚一场5号馆 西藏中路268号8楼"], venue="聚一场5号馆(上海市黄浦区西藏中路269号8楼)"), {"venue": "聚一场5号馆"})

    def test_a_new_cover_keeps_what_the_old_one_said(self):
        lines = ["冬日公演", "2026.12.26", "OPEN 17:30", "START 18:00"]
        self.assertEqual(self.fill(lines, open="17:30", start="18:00"), {"open": "17:30", "start": "18:00"})
        e = show(pic=P.format(2), sources=[{"kind": "主催", "author": "甲社", "url": "u2", "pics": [P.format(2)]}, {"kind": "团体", "author": "晨昏境", "url": "u1", "pics": [P.format(1)]}])
        self.assertEqual(posters.fill(e, self.store, self.pool, True), {"open": "17:30", "start": "18:00"})  # 新封面还没读
        self.store.meta(f"look:{P.format(1)}", json.dumps({"w": posters.WAY - 1, "a": {**A, "open": "17:30", "start": "18:00"}}))
        self.assertEqual(posters.fill(e, self.store, self.pool, True), {"open": "17:30", "start": "18:00"})  # 换了问法，还没重读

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
        self.assertEqual(want({P.format(2): {"w": posters.WAY - 1, "a": A}, P.format(1): {"w": posters.WAY, "n": posters.TRIES}}), [P.format(2)])  # 换了问法重读；试满了的不再试
        for x in ({"n": 1}, {"n": 0, "m": posters.WAITS - 1}):
            self.assertEqual(want({P.format(2): {"w": posters.WAY, **x}}), [P.format(1), P.format(2)])  # 上回没读成的排后面，不挡着别的
        self.assertEqual(want({P.format(2): {"w": posters.WAY, "n": 0, "m": posters.WAITS}}), [P.format(1)])

    def test_one_by_one(self):
        todo, seen, kept = [P.format(1), P.format(2)], {}, []
        reader = mock.Mock(ask=mock.Mock(side_effect=[A, ValueError]))
        with mock.patch.object(posters, "shrink", lambda b: "x"), self.assertLogs("radar", "WARNING"):
            self.assertEqual(posters.work(todo, seen, reader, lambda b: kept.append(len(b)), 1e12, lambda p: b""), 1)
        self.assertEqual((kept, seen[P.format(1)]["a"], seen[P.format(2)]["n"]), ([1, 2], A, 1))
        posters.learn(self.store, self.dir / "没有这个文件")
        (self.dir / "a.json").write_text(json.dumps({**seen, "../坏的": {"w": 1}}), "utf-8")
        posters.learn(self.store, self.dir / "a.json")
        self.assertEqual(posters.answer(self.store, P.format(1)), A)
        self.assertEqual(posters.answer(self.store, P.format(2)), {})
        self.assertEqual(len(self.store.meta_keys("look:")), 2)

    def test_a_failed_second_reading_keeps_the_first(self):
        f = self.dir / "a.json"
        for x in ({"w": posters.WAY, "a": A}, {"w": posters.WAY, "n": 1}, {"w": posters.WAY, "n": 2}):
            f.write_text(json.dumps({P.format(1): x}), "utf-8")
            posters.learn(self.store, f)
            self.assertEqual(posters.answer(self.store, P.format(1)), A)
        self.assertEqual(json.loads(self.store.meta(f"look:{P.format(1)}"))["n"], 2)

    def test_when_it_is_not_the_pictures_fault(self):
        """图床连不上：不记在图的头上，下回再读。模型的程序退出了：只记那一张，后面的留到下回。"""
        todo, end = [P.format(i) for i in range(1, 7)], subprocess.TimeoutExpired("x", 5)
        with mock.patch.object(posters, "shrink", lambda b: b), self.assertLogs("radar", "WARNING"):
            seen = {P.format(1): {"w": posters.WAY, "n": 1}}
            self.assertEqual(posters.work(todo, seen, mock.Mock(), lambda b: None, 1e12, mock.Mock(side_effect=TimeoutError)), 0)
            self.assertEqual(seen, {P.format(i): {"w": posters.WAY, "n": int(i == 1), "m": 1} for i in (1, 2, 3)})
            for wait, want in ((mock.Mock(return_value=134), [1, 2]), (mock.Mock(side_effect=end), [1, 2, 3, 4, 5, 6])):
                seen, reader = {}, mock.Mock(ask=lambda p: (_ for _ in ()).throw(ConnectionError()) if p == P.format(2) else A)
                reader.run.wait = wait
                posters.work(todo, seen, reader, lambda b: None, 1e12, lambda p: p)
                self.assertEqual(sorted(seen), [P.format(i) for i in want])
                self.assertEqual([p for p, x in seen.items() if "n" in x], [P.format(2)])

    def test_when_each_machine_has_only_a_few(self):
        """分给几台以后，一台只有一两张：图床断线、回 503，也不能记在图的头上。"""
        X = lambda n, **m: {"w": posters.WAY, "n": n, **m}
        a, b, c, gone = P.format(1), P.format(2), P.format(3), urllib.error.HTTPError("u", 404, "", {}, None)
        reader = mock.Mock(ask=lambda p: A)
        def run(why, todo, *no):
            seen, kept = {a: X(1, m=5)}, []
            def get(p):
                if p in no:
                    raise why
                return p
            posters.work(todo, seen, reader, lambda b: kept.append(json.dumps(b)), 1e12, get)
            return seen, kept
        with mock.patch.object(posters, "shrink", lambda b: b), self.assertLogs("radar", "WARNING"):
            for why in (TimeoutError(), urllib.error.HTTPError("u", 503, "", {}, None)):
                self.assertEqual(run(why, [a, b], a, b)[0], {a: X(1, m=6), b: X(0, m=1)})
                self.assertEqual(run(why, [a], a)[0], {a: X(1, m=6)})
                self.assertEqual(run(why, [a, b], a)[0], {a: X(2, m=5), b: {"w": posters.WAY, "a": A}})  # 别的取得到，就是这张图的问题
                seen, kept = run(why, [b, a, c], a, c)
                self.assertEqual((seen[a], seen[c]), (X(2, m=5), X(1)))
                self.assertNotIn(X(2, m=5), [json.loads(x)[a] for x in kept[:-1]])  # 没弄清是谁的问题以前，不先记上
            self.assertEqual(run(gone, [a, b], a, b)[0], {a: X(2, m=5), b: X(1)})  # 图没了

    def test_half_a_letter_is_not_an_answer(self):
        body = json.dumps({"choices": [{"message": {"content": '{"lineup": ["\\ud800"]}'}}]}).encode()
        reader = posters.Reader.__new__(posters.Reader)
        reader.at = "http://127.0.0.1:1"
        with mock.patch("urllib.request.urlopen", lambda *a, **k: io.BytesIO(body)), self.assertRaises(ValueError):
            reader.ask("x")

    def test_a_broken_line_is_tried_again(self):
        ok = (mock.Mock(headers={"Content-Type": "image/jpeg"}), b"x" * 600)
        page = (mock.Mock(headers={"Content-Type": "text/html"}), b"x" * 600)
        lost = urllib.error.HTTPError("u", 404, "", {}, None)
        with mock.patch("radar.sources.http", side_effect=[TimeoutError(), page, ok]) as http:
            self.assertEqual((posters.poster("p", (0, 0, 0)), http.call_count), (ok[1], 3))
        self.assertEqual([c.args[0].split("/")[-2] for c in http.call_args_list], ["mw2000", "mw2000", "orj1080"])  # 大图给不出来，最后取小一号的
        with mock.patch("radar.sources.http", side_effect=lost) as http, self.assertRaises(urllib.error.HTTPError):
            posters.poster("p", (0, 0, 0))
        self.assertEqual(http.call_count, 1)  # 图没了，不用再试
        with mock.patch("radar.sources.http", side_effect=TimeoutError), self.assertRaises(TimeoutError):
            posters.poster("p", (0, 0))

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
        box, ok, no = self.far(), {"w": 1, "a": A}, {"w": 1, "n": 1}
        self.assertTrue(posters.push({"甲": ok, "演完": ok}, set(), str(box)))
        self.assertEqual(self.there(box), {"甲": ok, "演完": ok})
        self.assertTrue(posters.push({"甲": no, "乙": no}, {"演完"}, str(box)))  # 别的机器读成了的，不换成没读成的
        self.assertEqual(self.there(box), {"甲": ok, "乙": no})
        self.assertTrue(posters.push({"甲": {"w": 2, "n": 1}, "乙": ok}, set(), str(box)))
        self.assertEqual(self.there(box), {"甲": {"w": 2, "n": 1}, "乙": ok})
        with self.assertLogs("radar", "WARNING") as log:
            self.assertFalse(posters.push({"甲": ok}, set(), "https://x-access-token:SECRET@127.0.0.1:9/a.git", waits=(0, 0)))
            now, waited = [1000.0], []
            def hang(*a, timeout, **k):  # 网络没有回音：每条命令都等满
                waited.append(timeout)
                now[0] += timeout
                raise subprocess.TimeoutExpired("https://x-access-token:SECRET@", timeout)
            with mock.patch("subprocess.run", hang), mock.patch("time.time", lambda: now[0]), mock.patch("time.sleep", lambda s: now.__setitem__(0, now[0] + s)):
                self.assertFalse(posters.push({"甲": ok}, set(), "x", limit=90))
        self.assertLessEqual(now[0], 1095)
        self.assertNotIn("SECRET", "".join(log.output))

    def far(self):
        subprocess.run(["git", "init", "-q", "--bare", str(self.dir / "far.git")], check=True)
        return self.dir / "far.git"

    def there(self, box):
        return json.loads(subprocess.run(["git", "-C", str(box), "show", "posters:posters.json"], capture_output=True, check=True).stdout)

    def test_several_machines_read_at_once(self):
        todo = [P.format(i) for i in range(7)]
        self.assertEqual([posters.parts(n, 4) for n in (0, 1, 3, 50)], [[], ["0/1"], ["0/3", "1/3", "2/3"], ["0/4", "1/4", "2/4", "3/4"]])
        self.assertEqual(posters.parts(50, 1), ["0/1"])
        parts = [posters.share(todo, x) for x in posters.parts(7, 4)]
        self.assertEqual((parts[0], sorted(sum(parts, [])), posters.share(todo, "0/1")), ([todo[0], todo[4]], todo, todo))
        box = self.far()  # 四台抢着推，一张也不丢
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(lambda mine: posters.push({p: {"w": 1, "a": A} for p in mine}, set(), str(box), waits=(0, *[.2] * 30)), parts)), [True] * 4)
        self.assertEqual(sorted(self.there(box)), todo)

    def test_each_machine_reads_its_own(self):
        """从头到尾跑一遍：分到几张、读自己那几张、并进别人已经推上去的。"""
        page, book, box, run = self.dir / "state.json", self.dir / "posters.json", self.far(), subprocess.run
        page.write_text(json.dumps({"events": [show(id=i, pic=P.format(i), date=f"2099-01-0{i}") for i in range(1, 6)]}), "utf-8")
        posters.push({P.format(i): {"w": posters.WAY, "a": A} for i in (5, 9)}, set(), str(box))  # 9 号演完了
        old = json.dumps(self.there(box))
        def main(part, *more, get=lambda p: b""):
            book.write_text(old, "utf-8")  # 每台机器开头拿到的都一样
            said, reader = io.StringIO(), mock.Mock(ask=mock.Mock(return_value=A))
            here = lambda a, **k: run([str(box) if x.startswith("https://x-access") else x for x in a], **k)
            with mock.patch.dict(os.environ, {"PART": part, "MOST": "3", "GH_TOKEN": "x", "GITHUB_REPOSITORY": "a/b"}), mock.patch.object(sys, "argv", ["x", str(page), str(book), *more]), mock.patch.object(posters, "Reader", lambda f: reader), \
                    mock.patch.object(posters, "shrink", lambda b: "x"), mock.patch.object(posters.work, "__defaults__", (get,)), mock.patch("subprocess.run", here), contextlib.redirect_stdout(said):
                posters.main()
            return said.getvalue().strip(), reader.ask.call_count
        self.assertEqual(main(""), ('["0/3", "1/3", "2/3"]', 0))
        for i in range(3):  # 图床整个断线：谁也不记，下回照样读
            main(f"{i}/3", "eyes", get=mock.Mock(side_effect=TimeoutError))
        self.assertEqual({p: x.get("m") for p, x in self.there(box).items()}, {P.format(i): None if i == 5 else 1 for i in range(1, 6)})
        posters.push({P.format(7): {"w": posters.WAY, "a": A}}, set(), str(box))  # 这中间别的一回读了新来的 7 号
        self.assertEqual([main(f"{i}/3", "eyes") for i in range(3)], [("", 2), ("", 1), ("", 1)])
        self.assertEqual(sorted(p for p, x in self.there(box).items() if "a" in x), [P.format(i) for i in (1, 2, 3, 4, 5, 7)])
        with mock.patch.dict(os.environ, {"DAY": "2099-01-04"}):  # 名单按分活那天算
            self.assertEqual(main(""), ('["0/1"]', 0))

    def test_the_two_programs_fit_together(self):
        scan, look = ((ROOT / ".github/workflows" / f).read_text("utf-8") for f in ("scan.yml", "posters.yml"))
        self.assertIn("gh workflow run posters.yml", scan)
        self.assertLess(scan.index("posters.json"), scan.index("python3 -m radar.cloud"))
        self.assertIn("python3 -m radar.posters state.json posters.json eyes", look)
        self.assertEqual(look.count("GH_TOKEN"), 1)  # 只有推答案那一步有钥匙
        first, rest = look.split("\n  look:\n")
        self.assertIn("parts=$(python3 -m radar.posters state.json posters.json)", first)  # 名单一次定好，各台都照这一份
        self.assertNotIn("contents: write", first)
        self.assertNotIn("git fetch", rest)
        self.assertIn("DAY: ${{ needs.share.outputs.day }}", rest)
        self.assertEqual({*re.findall(r"key: (\S+)", look)}, {"eyes-2-0.3.38-1e8db192"})
        self.assertNotIn("secrets.", look)

    @unittest.skipUnless(subprocess.run([sys.executable, "-c", "import PIL"], capture_output=True).returncode == 0, "没装读图片的库")
    def test_a_big_picture_is_made_smaller(self):
        big = subprocess.run([sys.executable, "-c", "import sys;from PIL import Image;Image.new('RGBA',(3000,4000)).save(sys.stdout.buffer,'PNG')"], capture_output=True, check=True).stdout
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x"}):
            self.assertTrue(posters.shrink(big).startswith("data:image/jpeg;base64,/9j/"))
        from radar.shrink import size
        self.assertEqual([size(*x) for x in ((2000, 2829), (800, 1000), (474, 3858), (1000, 9000))], [(1080, 1528), (800, 1000), (474, 3858), (509, 4582)])  # 长条的不缩得太窄


if __name__ == "__main__":
    unittest.main()
