import ast
import collections
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import check, cloud

ROOT = check.HERE.parent


class Names(unittest.TestCase):
    """同一个文件里起了两回的名字，后一个会悄悄盖掉前一个：规则白写了，测试也白测了。"""

    def test_every_name_is_used_once(self):
        for f in sorted([*(ROOT / "radar").glob("*.py"), *(ROOT / "tests").glob("*.py")]):
            tree, twice = ast.parse(f.read_text("utf-8")), []
            for node in [tree, *(x for x in ast.walk(tree) if isinstance(x, ast.ClassDef))]:
                names = collections.Counter()
                for x in node.body:
                    if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and not getattr(x, "decorator_list", None):
                        names[x.name] += 1
                    elif isinstance(x, ast.Assign):
                        names.update({y.id for t in x.targets for y in ast.walk(t) if isinstance(y, ast.Name)})
                twice += [n for n, k in names.items() if k > 1]
            self.assertEqual(twice, [], f.name)


class Check(unittest.TestCase):
    """名单写坏了：换回上一份好的，说清哪个文件第几行，只说一次。"""

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.root, self.state = Path(t.name) / "repo", Path(t.name) / "state"
        (self.root / "radar").mkdir(parents=True)
        for f in [*(f"radar/{n}.json" for n in check.BOOKS), *check.TEXTS]:
            (self.root / f).write_bytes((ROOT / f).read_bytes())
        self.told, self.up = [], True

    def run_once(self, **env):
        def push(env, name, title, body, url):
            self.told.append((title, body, url))
            return self.up
        with mock.patch.object(check, "push", push), mock.patch("builtins.print"):
            return check.check({"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "a/b", **env}, self.state, self.root)

    def text(self, f):
        return (self.root / f).read_bytes().decode()

    def test_what_is_there_now_is_fine(self):
        self.assertEqual((self.run_once(), self.told), ([], []))
        self.assertEqual({f.name for f in (self.state / "good").iterdir()}, {*(f"{n}.json" for n in check.BOOKS), *check.TEXTS})

    def test_a_comma_too_many(self):
        self.run_once()
        for n in check.BOOKS:
            f = self.root / "radar" / f"{n}.json"
            good, self.told[:] = f.read_text("utf-8"), []
            lines = good.splitlines()
            at = min(3, len(lines))
            bad = "\n".join([*lines[:at - 1], ",," + lines[at - 1], *lines[at:]])
            for _ in range(3):  # 每一轮拿到的都是写坏的那份
                f.write_text(bad, "utf-8")
                self.assertEqual(self.run_once(), [f"radar/{n}.json"])
                self.assertEqual(json.loads(f.read_text("utf-8")), json.loads(good))
            self.assertEqual([(t, u) for t, _, u in self.told], [(f"{n}.json 第 {at} 行写错了", f"https://github.com/a/b/edit/main/radar/{n}.json")])
            self.assertIn("上一份好的", self.told[0][1])
            f.write_text(good, "utf-8")
            self.assertEqual(self.run_once(), [])
            f.write_text(bad, "utf-8")
            self.run_once()
            self.assertEqual(len(self.told), 2)  # 改好以后又写坏，再说一次
            f.write_text(good, "utf-8")
            self.run_once()

    def test_right_marks_but_wrong_content(self):
        for f, change, line, say in (
                ("mend", lambda d: d.update({"Zz": {"2027-1-2": {"start": "19:00"}}}), None, "2027-01-02"),
                ("mend", lambda d: d.update({"Zz": {"2027-01-02": {"lineup": "甲团"}}}), None, "方括号"),
                ("others", lambda d: d.pop("t"), None, "缺了 t"),
                ("organizers", lambda d: d["accounts"][5].pop("city"), None, "缺了 city"),
                ("organizers", lambda d: d["accounts"][5].update(uid=123), None, "写法不对"),
                ("homes", lambda d: d.update({"甲团": 123}), None, "甲团"),
                ("leads", lambda d: d.append("https://weibo.com/1/a"), None, "两段"),
                ("leads", lambda d: d.append(["https://weibo.com/1/a", "团体", 1230]), None, "两段"),
                ("leads", lambda d: d.append(["https://weibo.com/1/a", "团体", "1230", "1231"]), None, "两段"),
                ("leads", lambda d: d.append(["https://weibo.com/1/a"]), None, "两段"),
                ("hub", lambda d: d["shows"][0].update(start="9:30"), None, "19:00"),
                ("hk", lambda d: d["groups"].append(["甲团"]), None, "3 段")):
            d = json.loads(self.text(f"radar/{f}.json"))
            change(d)
            bad = check.look(f"{f}.json", json.dumps(d, ensure_ascii=False, indent=1))
            self.assertIn(say, bad[1], f)
            self.assertGreater(bad[0], 0)
        d = json.loads(self.text("radar/organizers.json"))
        name = d["accounts"][5]["name"]
        d["accounts"][5].pop("city")
        text = json.dumps(d, ensure_ascii=False, indent=1)
        n, _ = check.look("organizers.json", text)
        self.assertIn(name, text.splitlines()[n - 1])  # 说的就是那一行

    def test_a_new_part_of_the_member_list(self):
        """cast.json 里认得哪几个小节，照 cast.py 读的来：程序会读的新小节放行，拼错的照样说。"""
        code = 'a = self.book.pop("nick", {})\nb = self.book.get(home, ())\nc = self.book["fans"]\nd = self.book.get("tour", {})'
        self.assertEqual({*check.parts(code)}, {"?nick", "?fans", "?tour"})
        self.assertLessEqual({*check.parts((check.HERE / "cast.py").read_text("utf-8"))}, {*check.BOOKS["cast"]})
        d = json.loads(self.text("radar/cast.json"))
        text = lambda k: json.dumps({**d, k: {"甲团": ["小甲"]}}, ensure_ascii=False, indent=1)
        with mock.patch.dict(check.BOOKS, cast={**check.parts(code), **check.BOOKS["cast"]}):
            self.assertIsNone(check.look("cast.json", text("nick")))
            self.assertIn("nicks", check.look("cast.json", text("nicks"))[1])

    def test_a_push_that_failed_is_tried_again(self):
        self.run_once()
        (self.root / "radar/others.json").write_text("{", "utf-8")
        self.up = False
        self.run_once()
        (self.root / "radar/others.json").write_text("{", "utf-8")
        self.up = True
        self.run_once()
        (self.root / "radar/others.json").write_text("{", "utf-8")
        self.run_once()
        self.assertEqual(len(self.told), 2)

    def test_what_the_alarm_wrote_is_kept(self):
        self.state.mkdir()
        (self.state / "alarm.json").write_text('{"ok": 5, "broke": 0, "said": {"idle": 1}}', "utf-8")
        (self.root / "radar/others.json").write_text("{", "utf-8")
        self.run_once()
        self.assertEqual({k: v for k, v in json.loads((self.state / "alarm.json").read_text("utf-8")).items() if k != "bad"}, {"ok": 5, "broke": 0, "said": {"idle": 1}})

    def test_no_good_copy_yet(self):
        (self.root / "radar/others.json").write_text("{", "utf-8")
        self.assertEqual(self.run_once(), ["radar/others.json"])
        self.assertIn("没有上一份", self.told[0][1])

    def test_a_missing_or_empty_list_comes_back(self):
        self.run_once()
        (self.root / "radar/homes.json").unlink()
        (self.root / "radar/hk.json").write_text("", "utf-8")
        self.run_once()
        self.assertEqual([self.text(f"radar/{n}.json") for n in ("homes", "hk")], [(self.state / "good" / f"{n}.json").read_bytes().decode() for n in ("homes", "hk")])

    def test_on_ones_own_computer_the_bad_copy_is_kept_aside(self):
        self.run_once()
        (self.root / "radar/others.json").write_text("{写了一半", "utf-8")
        self.run_once(GITHUB_ACTIONS="")
        self.assertEqual(self.text("radar/others.json.写坏"), "{写了一半")

    def test_texts_in_any_encoding(self):
        for f, s in (("更正.txt", "删 2027-01-02 某某演出\r\n"), ("cities.txt", "广州\n上海\n"), ("groups.txt", "夢見少年隊\n"), ("accounts.txt", "某某主催\n")):
            for code in ("gbk", "utf-8-sig", "utf-16"):
                (self.root / f).write_bytes(s.encode(code))
                self.assertEqual(self.run_once(), [], (f, code))
                self.assertEqual(self.text(f), s)
        self.assertEqual(self.told, [])

    def test_a_text_that_cannot_be_read(self):
        (self.root / "更正.txt").write_text("屏蔽 甲团\n", "utf-8")
        self.run_once()
        (self.root / "更正.txt").write_bytes(b"\x00\x01\x02\xff\xff")
        self.assertEqual(self.run_once(), ["更正.txt"])
        self.assertEqual(self.text("更正.txt").replace("\r", ""), "屏蔽 甲团\n")
        self.assertIn("%E6%9B%B4%E6%AD%A3.txt", self.told[0][2])

    def test_one_wrong_city_does_not_stop_the_others(self):
        self.run_once()
        (self.root / "cities.txt").write_text("广州\n上梅\n", "utf-8")
        self.run_once()
        self.assertEqual((self.told[0][0], "上梅" in self.told[0][1], check.read_cities(self.text("cities.txt"))), ("cities.txt 第 2 行写错了", True, ["广州", "上梅"]))
        (self.root / "cities.txt").write_text("上梅\n", "utf-8")  # 一个都不认得，用上一份
        self.run_once()
        self.assertEqual(self.text("cities.txt"), (ROOT / "cities.txt").read_bytes().decode())

    def test_a_link_that_is_not_a_home_page(self):
        (self.root / "accounts.txt").write_text("某某主催\nhttps://weibo.com/abc\nhttps://weibo.com/u/1234567890\n", "utf-8")
        self.run_once()
        self.assertEqual(self.told[0][0], "accounts.txt 第 2 行写错了")
        self.assertEqual([a["name"] or a["uid"] for a in cloud.read_accounts(self.text("accounts.txt"))[0]][:1], ["某某主催"])
        self.assertEqual(len(cloud.read_accounts(self.text("accounts.txt"))[0]), 2)

    def test_both_workflows_look_first(self):
        for f, then in (("scan.yml", "python3 -m radar.cloud"), ("tickets.yml", "python3 -m radar.tickets")):
            t = (ROOT / ".github/workflows" / f).read_text("utf-8")
            self.assertLess(t.index("python3 -m radar.check"), t.index(then))


if __name__ == "__main__":
    unittest.main()
