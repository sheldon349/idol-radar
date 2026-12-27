"""生日 SP 请了谁：歌单上的「初一Fr.七韵文化」，正文里的「嘉宾:@某某_某团」。"""
from __future__ import annotations

import re
import unicodedata

from .who import _key

_FR = re.compile(r"\s*F[r1]\s*[.:,]\s*|\s+(?:fr|from)[.\s]\s*", re.I)
_GAP = re.compile(r"[\s!|/、,&+·・:]+")
_CAME = re.compile(r"(?:助演|(?<!飞行)嘉宾|\bguests?\b|ゲスト)[^\n:@]{0,24}?(:)?\s*((?:(?<=:)|@|$).*)$", re.I)
SONGS = re.compile(r"song\s*list|set\s*list|セトリ|セットリスト|歌单|曲目|嘉宾|\bguests?\b", re.I)


_LIST = re.compile(r"(?:生日|生诞|生誕|\bsp).{0,8}(?:歌单|曲目|セトリ|set\s*list|song\s*list)", re.I)
_NTH = re.compile(r"\s*(?:[1-9]\ufe0f?\u20e3|\d{1,2}\s*[.、)]|[①-⑩])")


def invited(text: str) -> tuple[list[str], list[str]]:
    """正文里写的嘉宾：(@ 了账号的, 只写了名字的)。「SP助演嘉宾:云宝/沐樱/莉奈」，或者一首歌一段、下面 @ 一起唱的人。"""
    ats, names, on = [], [], False
    songs = bool(_LIST.search(text))
    for line in unicodedata.normalize("NFKC", text).split("\n"):
        if m := _CAME.search(line):
            on, line = True, m[2]
            if m[1] and "@" not in line:
                some = [s.strip() for s in re.split(r"[/、,，|·&]+|\s+", line) if s.strip()]
                names += some if len(some) > 1 and all(_key(s) and len(s) < 13 for s in some) else []
        elif songs and _NTH.match(line):
            on = True
        elif not line.strip() or "@" not in line:
            on = False
        ats += re.findall(r"@([\w·\-]+)", line) if on else []
    return ats, names


def _cut(s: str, known: set[str], teams: set[str]) -> tuple[str, str]:
    """「Rever 初一」「ReHeartMisaki」：前一位的团名，后一位的名字。"""
    if m := re.match(r"(.*\S)[\s!|/、,&+]+(\S+)\s*$", s):
        return m[1].rstrip("! "), m[2]
    for j in range(1, len(s)):  # 连着写的，后半截是认识的名字、前半截是别处写过的团，就从那里断开
        if len(_key(s[j:])) > 1 and (_key(s[j:]) in known or _key(s[:j]) in teams):
            return s[:j], s[j:]
    m = re.match(r"([\x21-\x7e]+)([\u4e00-\u9fff]\S*)$|(\S*[\u4e00-\u9fff])([A-Za-z]\S*)$", s)
    return (m[1] or m[3], m[2] or m[4]) if m else (s, "")


def pairs(lines: list[str], known: set[str]) -> list[tuple[str, str]]:
    """歌单上每一处「某某 Fr.某团」：(名字, 团)。"""
    out, cut = [], [_FR.split(unicodedata.normalize("NFKC", line).strip()) for line in lines]
    teams = {_key(x[-1]) for x in cut if len(x) > 1} - {""}
    for first, *rest in cut:
        name = _GAP.split(first.strip())[-1]
        for i, s in enumerate(rest, 1):
            team, after = (s, "") if i == len(rest) else _cut(s.strip(), known, teams)
            if _key(name):
                out.append((name, team.strip("! ")))
            name = after
    return out
