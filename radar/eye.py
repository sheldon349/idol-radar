"""读一个文件夹里的图：认出每一行字和位置，顺便压一份放大看的。单独运行，不碰别的东西。"""
import json
import os
import sys

import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

Image.MAX_IMAGE_PIXELS = 60_000_000


def main(folder: str) -> None:
    ocr = RapidOCR()
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".jpg"):
            continue
        pid, rows, size = name[:-4], [], [1, 1]
        try:
            im = Image.open(os.path.join(folder, name))
            im = im.convert("RGB")
            im.thumbnail((1600, 2600))
            size = list(im.size)
            found, _ = ocr(np.array(im)[:, :, ::-1])
            for box, text, score in found or []:
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                rows.append([[int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))], text, round(float(score), 2)])
            im.thumbnail((1080, 2400))
            im.save(os.path.join(folder, pid + ".webp"), quality=68, method=4)
        except Exception as ex:
            print(f"{pid} {type(ex).__name__}", file=sys.stderr)
        print(json.dumps({"pid": pid, "size": size, "rows": rows}, ensure_ascii=False), flush=True)


main(sys.argv[1])
