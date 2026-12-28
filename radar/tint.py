"""从海报里取主色，一张最多两个。单独运行，不碰别的东西。参数：文件夹，图的编号……"""
import json
import os
import sys

import numpy as np
from PIL import Image

A = np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]])
B = np.array([[.2104542553, .793617785, -.0040720468], [1.9779984951, -2.428592205, .4505937099], [.0259040371, .7827717662, -.808675766]])


def lab(rgb: np.ndarray) -> np.ndarray:
    """OKLab：数值差多少，眼睛看着就差多少，挑颜色比 RGB 准。"""
    x = rgb / 255
    return np.cbrt(np.where(x > .04045, ((x + .055) / 1.055) ** 2.4, x / 12.92) @ A.T) @ B.T


def hexed(light: float, chroma: float, hue: float) -> str:
    """屏幕显示不出来的，把鲜艳度往下收，色相不变。"""
    while True:
        v = np.array([light, chroma * np.cos(np.radians(hue)), chroma * np.sin(np.radians(hue))])
        x = np.linalg.inv(A) @ (np.linalg.inv(B) @ v) ** 3
        if chroma < .01 or (x > -.002).all() and (x < 1.002).all():
            x = np.clip(x, 0, 1)
            return "#" + "".join(f"{round(float(c) * 255):02x}" for c in np.where(x > .0031308, 1.055 * x ** (1 / 2.4) - .055, 12.92 * x))
        chroma -= .004


def tints(im: Image.Image) -> list[str]:
    p = lab(np.asarray(im.convert("RGB").resize((60, 80), Image.BOX), float).reshape(-1, 3))
    c, h = np.hypot(p[:, 1], p[:, 2]), np.degrees(np.arctan2(p[:, 2], p[:, 1])) % 360
    dark = float(np.clip((.56 - p[:, 0].mean()) / .2, 0, 1))  # 整张有多暗：0 是亮的，1 是很暗的
    rich = c / (p[:, 0] + .12) * .62  # 暗处的颜色数值小，看着却不淡，按亮度折算
    skin = (h > 30) & (h < 75) & (c < .11) & (p[:, 0] > .55)
    w = np.where((c > .03) & (p[:, 0] > .2), c, 0) * (1 - dark) + np.where((c > .011) & (p[:, 0] > .1), rich, 0) * dark
    w *= np.where(skin, .35, 1) * np.where(p[:, 0] > .62, 1 - .65 * dark, 1)  # 占地大的、鲜艳的说了算；肤色少算一点，暗海报上亮的小图和字也少算一点
    near = lambda a, b: np.abs((a - b + 180) % 360 - 180)
    grid = np.arange(0, 360, 5)
    force = np.array([(w * np.exp(-(near(h, g) / 16) ** 2)).sum() for g in grid]) / len(p)
    out = []
    for _ in range(2):
        i = int(force.argmax())
        if force[i] < (.004 + .002 * dark if not out else max(.006, first * .3)):
            break
        first = force[i] if not out else first
        k = w * (near(h, grid[i]) < 24)
        t = np.radians(h)
        hue = float(np.degrees(np.arctan2((k * np.sin(t)).sum(), (k * np.cos(t)).sum())) % 360)
        depth = float((k * (c * (1 - dark) + rich * dark)).sum() / k.sum())
        # 亮度跟着色相走：黄的本来就亮，蓝紫本来就深，统一成一样亮会发脏。海报越暗，配的颜色也深一点、浓一点
        light = .8 + .065 * float(np.cos(np.radians(hue - 100))) - .115 * dark
        out.append(hexed(light, min(.15 + .01 * dark, max(.075 - .012 * dark, .05 + .65 * depth + .035 * dark)), hue))
        force = np.where(near(grid, hue) < 50, 0, force)
    return out or [hexed(.85 - .135 * dark, .018, 310)]  # 黑白海报配一点灰紫


def lighten(path: str) -> None:
    """售票页上的原图常常好几兆：列表用的缩到 640 宽，点开看的缩到 1280 宽。"""
    for ext, most, side, kind in ((".jpg", 300_000, (640, 1600), "JPEG"), (".webp", 1_500_000, (1280, 2800), "WEBP")):
        if os.path.exists(path + ext) and os.path.getsize(path + ext) > most:
            im = Image.open(path + ext).convert("RGB")
            im.thumbnail(side)
            im.save(path + ".part", kind, quality=80)
            os.replace(path + ".part", path + ext)


if __name__ == "__main__":
    for pid in sys.argv[2:]:
        try:
            if pid.startswith("o_"):  # 时间表原图：大小不变，只是压得轻一点
                f = os.path.join(sys.argv[1], pid)
                Image.open(f + ".jpg").convert("RGB").save(f + ".part", "JPEG", quality=85, progressive=True, optimize=True)
                if os.path.getsize(f + ".part") < os.path.getsize(f + ".jpg"):
                    os.replace(f + ".part", f + ".jpg")
                continue
            if pid.startswith("a_"):  # 公式照上的脸，裁成头像：「a_编号_左_上_边长」，都是千分之几
                im = Image.open(os.path.join(sys.argv[1], pid + ".jpg")).convert("RGB")
                x, y, s = map(int, pid.split("_")[-3:])
                x, y, s = x * im.width / 1000, y * im.height / 1000, s * im.width / 1000
                im.resize((360, 360), Image.LANCZOS, (x, y, min(x + s, im.width), min(y + s, im.height))).save(os.path.join(sys.argv[1], "c" + pid[1:] + ".jpg"), "JPEG", quality=86)
                continue
            if pid.startswith("t_"):
                lighten(os.path.join(sys.argv[1], pid))
            print(json.dumps({"pid": pid, "tint": tints(Image.open(os.path.join(sys.argv[1], pid + ".jpg")))}), flush=True)
        except Exception as ex:
            print(f"{pid} {type(ex).__name__}", file=sys.stderr)
