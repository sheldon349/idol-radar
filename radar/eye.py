"""读一个文件夹里的图：认出每一行字和位置，顺便压一份放大看的。单独运行，不碰别的东西。
后面加 fine：再切成三段放大读一遍，小字、花体字能多认出一些，慢一倍多，只给时间表里有漏的图用。"""
import json
import os
import sys

import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

Image.MAX_IMAGE_PIXELS = 60_000_000


def look(ocr, im, dx: int = 0, dy: int = 0, k: float = 1.0) -> list:
    found, _ = ocr(np.array(im)[:, :, ::-1])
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


def main(folder: str, fine: bool) -> None:
    ocr = RapidOCR()
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".jpg"):
            continue
        pid, rows, more, size = name[:-4], [], [], [1, 1]
        try:
            im = Image.open(os.path.join(folder, name))
            im = im.convert("RGB")
            im.thumbnail((1600, 2600))
            size = list(im.size)
            rows = look(ocr, im)
            if fine:
                more = blend(rows, closer(ocr, im))
            im.thumbnail((1080, 2400))
            im.save(os.path.join(folder, pid + ".webp"), quality=68, method=4)
        except Exception as ex:
            print(f"{pid} {type(ex).__name__}", file=sys.stderr)
        print(json.dumps({"pid": pid, "size": size, "rows": rows, **({"fine": more} if fine else {})}, ensure_ascii=False), flush=True)


main(sys.argv[1], sys.argv[2:] == ["fine"])
