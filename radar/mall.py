"""微博购：主催常常只贴店铺首页，点进去看不到票。这里去微博购里找到这一场自己的那张票。"""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from .parser import normalize
from .sources import http

API = "https://daogou.e.weibo.com/aj/shop/"
TICKET = 23010059  # 微博购的「演出票」这一类，拍立得、周边不在里面
_LATE = re.compile(r"当日|现场|特典|拍立得|周边|补差")
_HALL = re.compile(r"聚(?:一场)?\s*([1-9])\s*(?:场|号馆)|(?<!\d)([1-9])\s*号馆")
_NUM = str.maketrans("一二三四五六七八九", "123456789")


def is_front(url: str | None) -> bool:
    """这个链接只是店铺首页，不是哪一张票。"""
    return bool(re.match(r"https?://shop\.(?:sc|e)\.weibo\.com/(?:h5|pages)/shop/", url or ""))


def _get(path: str) -> dict:
    r, body = http(API + path, {"Referer": "https://shop.e.weibo.com/"})
    return json.loads(body).get("data") or {}


def halls(s: str) -> set[str]:
    """「聚一场5号馆」「聚五场」都是 5 号馆。"""
    s = re.sub(r"聚一场|聚([一二三四五六七八九])场", lambda m: "聚" + (m[1] or "").translate(_NUM) + ("场" if m[1] else ""), normalize(s or ""))
    return {a or b for a, b in _HALL.findall(s)} | set(re.findall(r"聚\s*([1-9])\s*(?:号馆|场)?", s))


def core(title: str) -> str:
    """拿去搜的字：演出名里最长的一段，不带年份、城市、第几场。"""
    s = re.sub(r"20\d\d|\bin\b.*|(?:vol|v)\.?\s*\d.*", " ", normalize(title or ""), flags=re.I)
    return max(re.findall(r"[\w·]+", s), key=len, default="")


def _late(name: str, ev: dict) -> bool:
    """当日票、特典券这些，不是要找的预售票。演出名、场地名里自带的「现场」不算：「绮星现场v1 预售票」。"""
    for w in re.findall(r"[\u4e00-\u9fff]+?(?:当日|现场|特典|周边)", f"{ev['title']} {ev.get('venue') or ''}"):
        name = name.replace(w, " ")
    return bool(_LATE.search(name))


def find(ev: dict) -> str | None:
    """这一场在微博购的商品页。日期、城市、场馆都对得上，而且只剩一张票，才算找到。"""
    if len(word := core(ev["title"])) < 3:
        return None
    goods = [g for g in _get(f"search?page_num=1&count=50&keyword={quote(word)}").get("items") or () if g.get("cate_id") == TICKET and not _late(g["name"], ev)]
    goods = [g for g in goods if not (city := re.match(r"\s*([\u4e00-\u9fff]{2,4})\s*[·・]", g["name"])) or city[1] == ev.get("city")]
    room, prices, left = halls(f"{ev['title']} {ev.get('venue') or ''}"), {float(p["price"]) for p in ev.get("prices") or () if p.get("price")}, []
    for g in goods[:8]:
        text = " ".join(s.get("name") or "" for s in _get(f"product/detail?ids={g['goods_id']}").get("skus") or () if not _late(s.get("name") or "", ev))
        days = set(re.findall(r"20\d\d-\d\d-\d\d", text))
        if ev["date"] not in days or (h := halls(g["name"])) and room and not h & room:
            continue
        start = ev.get("start") and f"{ev['date']} {ev['start']}" in text
        left.append((bool(h & room) + bool(start) + (float(g.get("price") or 0) in prices), str(g["iid"])))
    left.sort(reverse=True)
    if not left or not left[0][0] or len(left) > 1 and left[0][0] == left[1][0]:
        return None
    return f"https://shop.sc.weibo.com/h5/goods/index?iid={left[0][1]}"
