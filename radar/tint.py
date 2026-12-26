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


def near(a, b):
    return np.abs((a - b + 180) % 360 - 180)


GRID = np.arange(0, 360, 5)


def weigh(p: np.ndarray, least: float) -> tuple:
    """每个色相有多少分量：占地大的、鲜艳的说了算；脸和胳膊的肤色少算一点。"""
    c, h = np.hypot(p[:, 1], p[:, 2]), np.degrees(np.arctan2(p[:, 2], p[:, 1])) % 360
    skin = (h > 30) & (h < 75) & (c < .11) & (p[:, 0] > .55)
    w = np.where((c > least) & (p[:, 0] > .2), c, 0) * np.where(skin, .35, 1)
    return c, h, w, np.array([(w * np.exp(-(near(h, g) / 16) ** 2)).sum() for g in GRID]) / len(p)


def tints(im: Image.Image) -> list[str]:
    whole = lab(np.asarray(im.convert("RGB").resize((60, 80), Image.BOX), float))
    for a, b in ((whole[:, :30], whole[:, 30:]), (whole[:40], whole[40:])):  # 左右或上下各是一种颜色的，两边各取一个，浅的那边也算
        x, y = weigh(a.reshape(-1, 3), .01)[3], weigh(b.reshape(-1, 3), .01)[3]
        i, j = int(x.argmax()), int(y.argmax())
        if near(GRID[i], GRID[j]) > 50 and x[i] > max(.004, 3 * y[i]) and y[j] > max(.004, 3 * x[j]):
            return [*pick(a.reshape(-1, 3), .01, 1), *pick(b.reshape(-1, 3), .01, 1)]
    return pick(whole.reshape(-1, 3), .03, 2) or ["#d3cbd9"]  # 黑白海报配一点灰紫


def pick(p: np.ndarray, least: float, most: int) -> list[str]:
    c, h, w, force = weigh(p, least)
    out = []
    for _ in range(most):
        i = int(force.argmax())
        if force[i] < (.004 if not out else max(.006, first * .3)):
            break
        first = force[i] if not out else first
        k = w * (near(h, GRID[i]) < 24)
        t = np.radians(h)
        hue = float(np.degrees(np.arctan2((k * np.sin(t)).sum(), (k * np.cos(t)).sum())) % 360)
        depth = float((k * c).sum() / k.sum())
        # 亮度跟着色相走：黄的本来就亮，蓝紫本来就深，统一成一样亮会发脏
        out.append(hexed(.8 + .065 * float(np.cos(np.radians(hue - 100))), min(.15, max(.075, .05 + .65 * depth)), hue))
        force = np.where(near(GRID, hue) < 50, 0, force)
    return out


if __name__ == "__main__":
    for pid in sys.argv[2:]:
        try:
            print(json.dumps({"pid": pid, "tint": tints(Image.open(os.path.join(sys.argv[1], pid + ".jpg")))}), flush=True)
        except Exception as ex:
            print(f"{pid} {type(ex).__name__}", file=sys.stderr)
