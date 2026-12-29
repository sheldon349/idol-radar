"""把图缩到一千来像素宽。单独运行，不带任何密钥：图从标准输入进来，缩好的从标准输出出去。"""
import io
import sys

from PIL import Image

Image.MAX_IMAGE_PIXELS = 60_000_000
SIDE = 1080

if __name__ == "__main__":
    im = Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB")
    im.thumbnail((SIDE, 2 * SIDE))
    im.save(sys.stdout.buffer, "JPEG", quality=90)
