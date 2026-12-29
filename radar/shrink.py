"""把图缩到一千来像素宽，长条的按面积算，不缩得太窄。单独运行，不带任何密钥：图从标准输入进来，缩好的从标准输出出去。"""
import io
import sys

from PIL import Image

Image.MAX_IMAGE_PIXELS = 60_000_000
SIDE = 1080


def size(w: int, h: int) -> tuple[int, int]:
    k = min(1, SIDE / w, (2 * SIDE * SIDE / (w * h)) ** 0.5)
    return max(1, round(w * k)), max(1, round(h * k))


if __name__ == "__main__":
    im = Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB")
    im.thumbnail(size(*im.size))
    im.save(sys.stdout.buffer, "JPEG", quality=90)
