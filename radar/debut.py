"""第一次登台的团。

只认写明了的：主办在阵容、时间表里给哪个团标了「初披露」，或者这个团自己说了哪天是初披露。
新衣装、新曲、新体制、某位成员的初披露，都不是团的第一次登台。"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

from .parser import CITIES, clean_group, norm_name, split_names

_MARK = re.compile(r"初\s*披(?:露目?)?|お?披露目|首次?\s*披露|(?:正式)?出道(?:首演|公演|演出|舞台|live|专场|[场場](?![次地所合])|(?=\s*(?:$|[)\]】」』!|,。~啦咯])))|首次登[台场場]|首次公演|首次演出(?=\s*(?:[将就]|会?在|定于|日期|时间))|首次亮相|初登[台场場]|初舞台|デビュー(?:ライブ|公演|live|ステージ)?|\bdebut\b(?:\s*(?:live|stage|show))?", re.I)
# 去掉以后不影响意思的字：「甲团 初披露公演 决定！」
_PLAIN = re.compile(r"预计|将于|定于|公演|演出|舞台|live|日期|日程|时间|地点|决定|確定|确定|正式|即将|开催|開催|解禁|团体|組合|组合|女团|地下偶像|偶像|新团|新人|本场|当日|首次|の|day|vol\.?\s*\d+", re.I)
_OTHER = re.compile(r"衣装|衣裝|新衣|服装|服裝|打歌|原创|原創|单曲|單曲|新曲|歌|曲|cover|翻跳|翻唱|体制|體制|成员|成員|メンバー|训练生|训生|见习|研修|练习生|个人|担当|生日|生诞|生誕|周年|纪念|倒计时|百天|\bmv\b|\bpv\b|视频|照|写真|福利|周边|物贩|特典|后|以来|至今|回顾|从", re.I)
_CREDITS = re.compile(r"作[曲词詞]|编[曲舞]|編[曲舞]|原创曲?[.\s]*\d")
_CLOCK = re.compile(r"\d{1,2}\s*[:：]\s*\d{2}(?:\s*[-~–—至到]+\s*\d{1,2}\s*[:：]\s*\d{2})?|(?<!\d)\d{3,4}\s*[-~–—]+\s*\d{3,4}(?!\d)")
_DATE = re.compile(r"(?<![\d.])(?<!\d:)(?:(?:20)?(2\d)\s*[年/.\-]\s*)?(1[0-2]|0?[1-9])\s*[月/.\-]\s*(3[01]|[12]\d|0?[1-9])\s*[日号]?(?![\d:]|\.\d)")


_FILL = re.compile(r"我们的?|本团的?|来[啦了咯袭]+|啦|咯|[终終]于|就要|就在|到来|迎来|情报|信息|预告|公告|通知|安排|[将会在]")  # 说的是自己、又没别的意思的话
_SOON = {"今天": 0, "今日": 0, "今晚": 0, "明天": 1, "明日": 1, "明晚": 1, "后天": 2}
_LIMIT = re.compile(r"截止|有效|优惠|福利|限时|预售|开售|开票|上架|之?前|活动时间")


def _flat(s: str) -> str:
    return unicodedata.normalize("NFKC", s)


def _bare(line: str) -> str:
    """去掉「初披露」、时刻和不影响意思的字，剩下的应该正好是团名。"""
    return re.sub(r"[(\[【「『〔]\s*[)\]】」』〕]", " ", _PLAIN.sub(" ", _CLOCK.sub(" ", _MARK.sub(" ", line))))


def marked(text: str, loose: bool = True) -> list[str]:
    """标着「初披露」的那几个名字：「14:25-14:45 丁团（初披露）」「初披露：甲、乙」，还有小标题下面一行一个的。
    loose=False：图上读出来的字，只认写在同一行的。名字对不对得上，由调用的地方拿阵容去核对。"""
    out, under = [], False
    for line in _flat(text).split("\n"):
        if not _MARK.search(line):
            if under and re.search(r"\w", line) and not re.search(r"[::]|^\W*[【\[]", line.strip()):
                out += split_names(line)
            else:
                under = False
            continue
        if len(row := [x for x in re.split(r"[/、,|]", line) if re.search(r"\w", x)]) > 1 and (one := [x for x in row if re.search(rf"\w\W*[(\[【「『〔]\s*(?:{_MARK.pattern})\s*[)\]】」』〕]\s*$", x, re.I)]):
            line = "/".join(one)  # 「甲 / 乙 / 丙(初披露)」：括号只跟着丙，说的就只是丙
        rest = _bare(line)
        under = loose and not re.search(r"\w", rest)
        if not _OTHER.search(rest):
            out += [n for n in split_names(re.sub(r"^\W*[::]\s*", "", rest)) if norm_name(n)]
        elif norm_name(rest):  # 团名里带着「歌」「曲」的，整行只有名字才算
            out.append(clean_group(rest))
    return list(dict.fromkeys(n for n in out if n))


def stamped(rows: list, whose) -> list[str]:
    """图上盖在格子角上的「初披露！」：团名在它正下方，取同一列里最近的一个。rows：图上的字和位置；whose(字)：是阵容里的哪个团，不是就给空的。
    「新体制！」「新衣装」盖的是别的章；同一列里往下找到的头一个团名离得太远，也不算。"""
    mid, out = lambda b: (b[0] + b[2]) / 2, []
    marks = [b for b, s, *_ in rows if _MARK.search(x := _flat(s)) and not re.search(r"\w", _MARK.sub("", x))]
    names = [(b, n) for b, s, *_ in rows if marks and (n := whose(s))]
    for m in marks:
        w = m[2] - m[0]
        below = [(b, n) for b, n in names if 0 < (b[1] + b[3]) / 2 - (m[1] + m[3]) / 2 < 3 * w and abs(mid(b) - mid(m)) < 1.2 * w]
        if below:
            top = min(b[1] for b, _ in below)
            line = [(b, n) for b, n in below if b[1] - top < b[3] - b[1]]  # 同一排里挨得最近的
            out.append(min(line, key=lambda x: abs(mid(x[0]) - mid(m)))[1])
    return list(dict.fromkeys(out))


def _days(line: str, at: dt.date) -> list[dt.date]:
    out = []
    for m in _DATE.finditer(line):
        for y in [2000 + int(m[1])] if m[1] else [at.year, at.year + 1]:
            try:
                d = dt.date(y, int(m[2]), int(m[3]))
            except ValueError:
                continue
            if -1 <= (d - at).days <= 120:
                out.append(d)
                break
    return out


def said(text: str, at: dt.date, mine: set[str]) -> dt.date | None:
    """官号自己说的初披露是哪天。mine：团名的几种写法。写了好几天的，听最早的那天。"""
    text, own, whole = re.sub(r"[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f]+(?=(?:正式)?(?:初披|出道))", " ", _flat(text)), [], False
    for i, line in enumerate(rows := text.split("\n")):
        for m in _MARK.finditer(line):
            before, after = line[:m.start()], line[m.end():]
            if _OTHER.search(before[-9:]) or _OTHER.match(after.lstrip()[:4]) or re.match(r"\s*(?:于|以|完|结束|圆满|顺利|感谢|谢谢)", after):
                continue
            if "披" in m[0] and _CREDITS.search(text[:text.find(line)]) and not any(norm_name(x) and norm_name(x) in norm_name(line) for x in mine):  # 上面写着作曲、编舞是谁：初披露的是这首歌
                continue
            days, rest = _days(line, at), _bare(_DATE.sub(" ", line))
            named = lambda w: not (k := norm_name(_FILL.sub(" ", w))) or k in {norm_name(x) for x in mine}  # 没说是谁，或者说的就是自己
            if (on := re.match(r"(?:公演|演出|舞台|live)?[ \t]*(?:就|正?是)?在?[ \t]*(今[天日晚]|明[天日晚]|后天)(?![^\W\d_](?<![啦咯哦哟喔]))", after, re.I)) and not days and named(re.split(r"[!！?？,，。~\s【「]", before)[-1]):  # 「初登场就在明天,来提前认识成员吧」
                own.append(at + dt.timedelta(days=_SOON[on[1]]))
                continue
            gap = re.sub(r"^[\s,，、|·:：]+|^\s*[-~–]\s*\d{1,2}(?!\d)", "", _DATE.split(before)[-1]) if _DATE.search(before) else ""  # 日期和「初披露」中间只隔着城市、场地
            close = bool(_DATE.search(before)) and not gap.strip() and not re.search(r"[^\W\d_]", _DATE.sub(" ", before))  # 「12.5 初披露」
            alone = (close or gap and len(gap) < 20 and not re.search(r"[@,，。!！?？]|恭喜|祝|预计|将", gap) and re.search(r"[\s|()\[【」】「·:/日号馆厅]$", before)) and re.match(r"\s*(?:公演|演出|舞台|live|日|场)?(?:$|[\s()\[\]【】「」|!/,。~]|网页链接)", after, re.I)
            if (nx := re.match(r"\s*(?:公演|演出|舞台|live)?\s*(?:日期|时间|定?于|将于|是|在)?\s*:?\s*", after, re.I)) and _DATE.match(after, nx.end()) and norm_name(re.split(r"[!！?？,，。~\s【「]", before)[-1]) in {norm_name(x) for x in mine}:  # 「开票啦!!ACE初披露演出1.2在聚8场12:00」
                own.append(_days(after, at)[0]) if _days(after, at) else None
                continue
            if close and len(days) == 1 and re.match(r"(?:公演|演出|舞台|live)?(?:电切|特典|门?票|情报|信息|时间)", after, re.I):  # 「12月20日初披露演出电切已上架」
                own.append(days[0])
                continue
            if len(days) == 1 and not _OTHER.search(_MARK.sub("", line)) and not _LIMIT.search(line) and (re.search(r"我们|本团", line) or re.match(r"\s*(?:日期|时间)?\s*:?\s*(?:[将会就]*[在于]|定[在于])?\s*", after).end() and _DATE.match(after, re.match(r"\s*(?:日期|时间)?\s*:?\s*(?:[将会就]*[在于]|定[在于])?\s*", after).end()) and named(re.split(r"[!！?？,，。~\s【「]", before)[-1])):  # 「我们将于1月3日在某地迎来出道首演」「首次演出将会在12月12日…」
                own.append(days[0])
                continue
            left = norm_name(rest)
            for s in sorted(mine, key=len, reverse=True):
                left = left.replace(norm_name(s), "", 1)
            left = re.sub("|".join(CITIES), "", left)
            if days and (alone or not left):  # 「12.27 北京（初披露）」
                own.append(days[0])
            elif not days and left and not norm_name(_FILL.sub(" ", rest)) and (near := [x for l in rows[i + 1:i + 4] if not _LIMIT.search(l) for x in _days(l, at)]) and len({*near}) == 1:  # 「我们的出道演出来啦:」下一行「1月3日|某某聚一场|17:20-17:40」
                own.append(near[0])
            elif not days and not left:  # 「某某 初披露公演」：日期写在下面
                whole = True
    if own:
        return min(own)
    days = {d for line in text.split("\n") for d in _days(line, at)}
    return days.pop() if whole and len(days) == 1 else None


def titled(title: str, lineup: list[str]) -> list[str]:
    """演出名就叫「某某初披露公演」。"""
    title = _flat(title)
    if not _MARK.search(title):
        return []
    left = norm_name(_bare(title))
    return [n for n in lineup if left == norm_name(n)] or (lineup if len(lineup) == 1 and not left else [])


def firsts(e: dict, homes: dict[str, str], days: dict[str, str], before, lines: list[str] = (), stamps: list[str] = ()) -> list[str]:
    """这一场里第一次登台的是哪几个团。homes：团名 → 官号；days：官号 → 自己说的初披露日期；lines：海报、时间表图上的字；stamps：图上盖着章的团；
    before(团名)：这个团在这天之前上过台没有，上过的就是主办写的别的意思（新体制、新衣装）。"""
    names = list(dict.fromkeys([*(r["n"] for t in e.get("tt") or () for r in t["rows"] if not r.get("rest") and not r.get("dj")), *e["lineup"]]))
    told = {norm_name(n) for s in e["sources"] for n in s.get("new") or ()} | {norm_name(n) for x in lines for n in marked(x, False)}
    told |= {norm_name(n) for n in (*stamps, *titled(e["title"], e["lineup"]))}
    return [n for n in names if (norm_name(n) in told or n in homes and days.get(homes[n]) == e["date"]) and not before(n)]
