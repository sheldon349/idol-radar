"""逐张对照海报原图核对过的时间表：改了读图或者认名字的规则，先看这里有没有变差。"""
import gzip
import json
import unittest
from pathlib import Path

from radar import pics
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


if __name__ == "__main__":
    unittest.main()
