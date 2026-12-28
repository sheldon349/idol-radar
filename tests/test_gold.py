"""逐张对照海报原图核对过的时间表：改了读图或者认名字的规则，先看这里有没有变差。"""
import datetime as dt
import gzip
import json
import unittest
from pathlib import Path

from radar import parser, pics
from radar.pool import Pool
from radar.store import Store


class Gold(unittest.TestCase):
    def test_every_row_is_still_right(self):
        g = json.loads(gzip.decompress((Path(__file__).parent / "gold.json.gz").read_bytes()))
        store, pool = Store(":memory:"), Pool(g["counts"], g["homes"].get, g["people"])
        for p, n in g["notes"].items():
            store.meta(f"pic:{p}", json.dumps(n))
        wrong, rows = [], 0
        for ev in g["shows"]:
            want = g["want"].get(str(ev["id"]))
            if want is None:
                continue
            got = [[[r["a"], r["b"], r["n"]] for r in t["rows"]] for t in pics.timetable(ev, store, g["shows"], pool)]
            rows += sum(map(len, want))
            a, b = ({(i, x, y, n) for i, t in enumerate(some) for x, y, n in t} for some in (want, got))
            wrong += [(ev["id"], "少了" if x in a else "多了", *x) for x in sorted(a ^ b, key=str)]
        self.assertGreater(rows, 600)
        self.assertEqual(wrong, [], f"{rows} 行里 {len(wrong)} 处不一样")

    def test_posts_still_read_the_same(self):
        """人工核对过的场次，原帖里读出来的名字、时间、票价、阵容。"""
        wrong, n = [], 0
        for text, at, days in json.loads(gzip.decompress((Path(__file__).parent / "posts.json.gz").read_bytes())):
            got = parser.parse_post(text, dt.datetime.fromisoformat(at))
            for day, want in days.items():
                n += len(want)
                some = [{**e, "n": len(e.get("lineup") or ())} for e in got if e["date"] == day]
                best = max(some, key=lambda e: sum(e.get(k) == v for k, v in want.items()), default={})
                wrong += [(text[:20], day, k, v, best.get(k)) for k, v in want.items() if best.get(k) != v]
        self.assertGreater(n, 150)
        self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
