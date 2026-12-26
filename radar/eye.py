"""读一个文件夹里的图：认出每一行字和位置，顺便压一份放大看的。单独运行，不碰别的东西。
没读到日期的，另一个模型也读一遍，互相补漏。后面加 fine：再切成三段放大读一遍，也两个模型都读，慢两三倍，只给有时间表的图用。
fine 后面再写上大模型的位置：像名字的那几行，交给它再认一次。它准，但是慢，整张图都用它太久。"""
import json
import os
import re
import sys

from functools import lru_cache

import numpy as np
from PIL import Image
from rapidocr import RapidOCR

Image.MAX_IMAGE_PIXELS = 60_000_000
PLAIN = re.compile(r"\d ?[:：.] ?\d\d|^[\W\d_]*$")  # 时间、日期、票价，不是名字
DAY = re.compile(r"(?<![\d:])\d{1,2} ?[./月] ?\d{1,2}(?![\d:])|20\d\d[01]\d[0-3]\d")


def first():
    """平时用的模型。"""
    ocr = RapidOCR(params={"Global.log_level": "error"})

    def read(im, use_cls: bool) -> tuple[list, None]:
        r = ocr(im, use_cls=use_cls)
        return list(zip(r.boxes.tolist(), r.txts, r.scores)) if r.boxes is not None else [], None
    return read


@lru_cache(1)
def second():
    """老一点的模型：总体差一些，但有的花体字、反着写的字母只有它认得出。"""
    from rapidocr_onnxruntime import RapidOCR as Old
    return Old()


def look(ocr, im, dx: int = 0, dy: int = 0, k: float = 1.0) -> list:
    found, _ = ocr(np.array(im)[:, :, ::-1], use_cls=False)  # 不判断字是不是倒着的：海报上没有倒着的字，判断错了整行就没了
    out = []
    for box, text, score in found or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        out.append([[int(min(xs) / k + dx), int(min(ys) / k + dy), int(max(xs) / k + dx), int(max(ys) / k + dy)], text, round(float(score), 2)])
    return out


def closer(ocr, im, k: float = 1.6) -> list:
    """从上到下切成三段，每段放大 k 倍。被切断在边上的字不要，隔壁那段有完整的。"""
    w, h = im.size
    out = []
    for i in range(3):
        y0, y1 = max(0, int((i - 0.06) / 3 * h)), min(h, int((i + 1.06) / 3 * h))
        part = im.crop((0, y0, w, y1)).resize((int(w * k), int((y1 - y0) * k)), Image.LANCZOS)
        out += [r for r in look(ocr, part, 0, y0, k) if (y0 == 0 or r[0][1] > y0 + 4) and (y1 == h or r[0][3] < y1 - 4)]
    return out


def same(a: list, b: list) -> bool:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and 2 * w * h > min((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))


def blend(rows: list, more: list) -> list:
    """第二遍多认出来的添上；同一处两遍读得不一样的，留更有把握的那个。"""
    rows = list(rows)
    for box, text, score in more:
        near = [i for i, r in enumerate(rows) if same(r[0], box)]
        if not near:
            rows.append([box, text, score])
        elif len(near) == 1:
            _, old, sure = rows[near[0]]
            if score > sure + 0.02 and len(text) >= 0.8 * len(old) or len(text) > 1.2 * len(old) and score > max(0.75, sure - 0.1):
                rows[near[0]] = [box, text, score]
    return rows


def fill(rows: list, more: list) -> list:
    """另一个模型读到的：没有的添上，原来读得没把握、它有把握得多的才换。"""
    rows = list(rows)
    for box, text, score in more:
        near = [i for i, r in enumerate(rows) if same(r[0], box)]
        dated = DAY.search(text) and not any(DAY.search(rows[i][1]) for i in near)  # 「12.27」只读出「12」的
        if not near or dated and len(near) > 1:
            rows.append([box, text, score])
        elif dated or len(near) == 1 and rows[near[0]][2] < 0.75 and score > rows[near[0]][2] + 0.15:
            rows[near[0]] = [box, text, score]
    return rows


def again(rows: list, im, model: str) -> list:
    """名字再认一次：大模型的把握不比原来差多少，就听它的。"""
    ocr = RapidOCR(params={"Global.log_level": "error", "Rec.model_path": model})
    out = []
    for box, text, score in rows:
        x0, y0, x1, y1 = box
        if len(text) > 1 and not PLAIN.search(text) and x1 - x0 > 8 and y1 - y0 > 8:
            r = ocr(np.array(im.crop((x0, y0, x1, y1)))[:, :, ::-1], use_det=False, use_cls=False)
            if r.txts and r.txts[0].strip() and r.scores[0] >= score - 0.05:
                text, score = r.txts[0], round(float(r.scores[0]), 2)
        out.append([box, text, score])
    return out


def main(folder: str, fine: bool, model: str = "") -> None:
    ocr = first()
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".jpg"):
            continue
        pid, rows, more, size = name[:-4], [], [], [1, 1]
        try:
            im = Image.open(os.path.join(folder, name))
            im = im.convert("RGB")
            im.thumbnail((1600, 2600))
            size = list(im.size)
            rows, dated = look(ocr, im), lambda: any(DAY.search(r[1]) for r in rows)
            old = look(second(), im) if fine or not dated() else []
            rows = rows if dated() else fill(rows, old)
            if fine:
                more = fill(blend(rows, closer(ocr, im)), old)
                if model:
                    try:
                        more = again(more, im, model)
                    except Exception as ex:  # 大模型用不了，就用小模型读的
                        print(f"大模型 {type(ex).__name__}", file=sys.stderr)
            im.thumbnail((1080, 2400))
            im.save(os.path.join(folder, pid + ".webp"), quality=68, method=4)
        except Exception as ex:
            print(f"{pid} {type(ex).__name__}", file=sys.stderr)
        print(json.dumps({"pid": pid, "size": size, "rows": rows, **({"fine": more} if fine else {})}, ensure_ascii=False), flush=True)


main(sys.argv[1], sys.argv[2:3] == ["fine"], "".join(sys.argv[3:4]))
