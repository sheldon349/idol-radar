"""团名池：见过的团体名字，加上主页对得上的，每个团一个正确写法。
图上读出来的名字，跟池子里哪个团足够像，就用池子里的写法；像不像看差在哪：O 和 0、l 和 1 这种看着差不多的不算什么，整个字母不一样的算得多。"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .parser import clean_group, norm_name
from .who import _PLAIN

_LOOK = ("il1jtf", "o0qdc", "uvyw", "s5", "6gb9", "2z", "83b", "nmhr", "ceo", "ao", "kx")
_TWIN = {(a, b) for g in _LOOK for a in g for b in g}
_TURN = {ord(a): b for a, b in zip("abdeghjmnpquwy69", "eqpa6ylwudbnmh96")}
_REAL = {"rightnowidol": "RightNow!!", "beginmidnight": "凌晨12点", "germinate研修生": "GM-Loading", "яиx": "YAIX", "爱意浮游mermaid": "爱意浮游Mermaid", "starx": "StarXross", "and": "And&", "arena组合": "Arena", "memoofdazemod": "Memo of Daze", "华": "華SinoIdol", "neoxarchive": "NeoX", "xarchive": "NeoX", "初翼回响公学理事会": "初翼回响公学", "youstudio": "KoyoKi"}  # 账号名和海报上的写法不一样的团：照海报写
_KIND = re.compile(r"研修|见习|予备|候补|mini|限定|分队|小队|\d|期|部$", re.I)  # 「某团研修生」是另一个团
_JUNK = re.compile(r"^\d{3,4}\s*[-~–]|生日|生诞|生誕|毕业|卒业|周年|\bsp\b|披露|^团体?:|排序|鸣谢|仅供参考|为准|敬请|参演day|步行约"
                   r"|^(?:出席|参演|出演)?(?:成员|嘉宾|乐队|团体|dj)$|^(?:无料|無料|免费)入[场場]|^(?:主办|协办|支持)单位$|^场地支持$|^拼盘(?:公演|演出)$|阵容如下|^微博\W|^微博$|^special\W*$|^livehouse[\u4e00-\u9fff]+店$", re.I)


@lru_cache(50000)
def key(name: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", norm_name(name)) if not "\u0300" <= c <= "\u036f")  # Rêver 就是 Rever
    return unicodedata.normalize("NFC", s).replace("0", "o").translate(_PLAIN)  # 图上的 0 和 O 分不清


@lru_cache(50000)
def gap(x: str, y: str) -> float:
    """两个名字差多少：0 一样，1 完全不同。"""
    row = [float(i) for i in range(len(y) + 1)]
    for i, a in enumerate(x, 1):
        left, row[0] = row[0], float(i)
        for j, b in enumerate(y, 1):
            swap = left + (0 if a == b else 0.4 if (a, b) in _TWIN else 1)
            left, row[j] = row[j], min(swap, row[j] + 1, row[j - 1] + 1)
    return row[-1] / max(len(x), len(y), 1)


@lru_cache(50000)
def tidy(name: str) -> str:
    """去掉「(仅27)」「9.」「_公式」这些不是名字的。"""
    name = re.sub(r"(?<=[A-Za-z])[(（](?=[A-Za-z]+$)", " ", name)  # 「Neo♡Pop」的爱心读成了半个括号
    n = clean_group(re.sub(r"\s*[(（][^()（）]*(?:[)）]\s*|$)|^\d{1,2}[.、]\s*|^[\d&]+日:\s*", "", name)).strip()
    return re.sub(r"(?<=..)[_\s]*公式$", "", n) or n


def _wide(c: str) -> bool:
    return not c.isascii()


def _load(s: str) -> int:
    """这几个字有多大分量：汉字一个顶三个字母。"""
    return sum(3 if _wide(c) else 1 for c in s)


def _sure_hit(x: str, y: str) -> bool:
    """只错、漏、多了一个字，而对上的已经够多。"""
    if abs(len(x) - len(y)) > 1:
        return False
    i = next((i for i, (a, b) in enumerate(zip(x, y)) if a != b), min(len(x), len(y)))
    rest = (x[i + 1:], y[i + 1:]) if len(x) == len(y) else (x[i + 1:], y[i:]) if len(x) > len(y) else (x[i:], y[i + 1:])
    return rest[0] == rest[1] and any(map(_wide, x[:i] + rest[0])) and _load(x[:i] + rest[0]) >= (7 if len(x) < len(y) else 9)


def turned(name: str) -> str:
    """一行字被倒过来读了：「oozjopi」是「idolzoo」。"""
    s = unicodedata.normalize("NFKC", name).lower()
    return s[::-1].translate(_TURN) if s.isascii() else name


def _shuffled(x: str, y: str) -> bool:
    """「METELW」是「Mewtel」：字母一个不差，只是中间的顺序打乱了。"""
    return x != y and len(x) >= 6 and x.isascii() and x[0] == y[0] and sorted(x) == sorted(y) and gap(x, y) <= 0.4


def closest(x: str, keys, sure: bool, team=lambda k: k) -> str | None:
    """最像的那个；还有别的也差不多像，就不猜。"""
    got, bag = [], Counter(x)
    for k in keys:
        if abs(len(k) - len(x)) <= 0.3 * max(len(k), len(x)) and sum((bag & Counter(k)).values()) >= 0.4 * max(len(k), len(x)):
            g = gap(x, k)
            if _shuffled(x, k):
                got.append((0.05, k))
            elif not (sure and x.isascii() and len(x) == len(k) and g * len(x) >= 1):  # 「Wandora」读得清清楚楚，就不是「PANDORA」
                got.append((0.05 if _sure_hit(x, k) else g, k))
    if not got or (best := min(got))[0] > (0.13 if sure else 0.26):
        return None
    return best[1] if min((g for g, k in got if team(k) != team(best[1])), default=1) - best[0] >= 0.08 else None


_BORN = re.compile(r"([^\s#@【】\[\]()（）「」]{2,40}?)(?:的|\s|·|20\d\d)*(?:生日|生誕|生诞|毕业|卒業|卒业)")


def people_in(text: str, accounts: list[str], teams) -> set[str]:
    """帖子里提到的成员：「某某生日」「某某生诞祭」，和「成员名_团名」这样的账号。"""
    out = {p for m in _BORN.finditer(unicodedata.normalize("NFKC", text)) for p in re.split(r"[、&/,+×|·・:-]|和", m[1])}
    for a in accounts:
        x = [p for p in re.split(r"[_-]", a) if p]
        if len(x) == 2 and (teams.exact(x[1]) or teams.exact(x[0])) and not teams.exact(a):
            out.add(x[0] if teams.exact(x[1]) else x[1])
    return {p for x in out if 2 <= len(p := re.sub(r"^[\W\d_]+|[\W_]+$", "", x)) <= 14 and not teams.exact(p)}


_HERS = re.compile(r"(.+?)(\s*(?:的)?(?:生日|生诞|生誕|毕业|卒业|sp\b).*)$", re.I)


class Pool(list):
    """当作一串名字用；right() 给出正确写法，near() 找最像的。"""

    def __init__(self, counts: dict[str, int], uid_of=lambda n: None, people=()):
        self.people = {key(p): p for p in people}
        self.n: Counter = Counter()
        self.at: dict[str, str] = {}  # 去掉标点大小写 → 最常见的写法
        self.uid: dict[str, str] = {}
        self.full: dict[str, str] = {}  # 「星辰」→「星辰PROJECT」
        best: Counter = Counter()
        for raw, n in counts.items():
            name = tidy(raw)
            k = key(name)
            if len(k) < 2 or _JUNK.search(name):
                continue
            uid = uid_of(name)
            if n < 2 and not uid:
                continue
            if uid:
                self.uid[k] = uid
                if n > 1 and raw.lower() == name.lower() + "project":
                    self.full[k] = raw
            self.n[k] += n
            if n > best[k]:
                best[k], self.at[k] = n, name
        self.same: dict[str, str] = {}  # 写错了的 → 同一个主页下最常见、又差不多的那个
        teams: dict[str, list[str]] = {}
        for k, u in self.uid.items():
            teams.setdefault(u, []).append(k)
        for ks in teams.values():
            top = max(ks, key=lambda k: self.n[k])
            for k in ks:
                if k != top and self.n[top] >= 3 * self.n[k] and k not in top and top not in k and (gap(k, top) <= 0.3 or sorted(k) == sorted(top)):
                    self.same[k] = top
        for k in self.at:  # 只是把字母的顺序打反了，又少见得多：@ 到的是个同样打错的陌生账号，也不管它
            if len(k) >= 7 and k not in self.same and (near := [t for t in self.at if t != k and self.n[t] >= 8 * self.n[k] and sorted(t) == sorted(k) and gap(k, t) <= 0.3]):
                self.same[k] = near[0]
        for k in self.at:  # 不知道主页的，只差一点点、又少见得多，也是写错了
            if k not in self.uid and len(k) >= 7:
                near = [t for t in self.at if t != k and self.n[t] >= 3 * self.n[k] and abs(len(t) - len(k)) <= 1 and gap(k, t) <= 0.13]
                if len(near) == 1:
                    self.same[k] = near[0]
        self.blur = {k.replace("rn", "m"): k for k in self.uid if "m" in k or "rn" in k}  # 票面上「Stern」抄成了「Stem」
        super().__init__(sorted(self.at.values()))
        self._seen: dict[tuple, str | None] = {}
        self._uid_of = uid_of
        self._names: dict[str, list[str]] = {u: ks for u, ks in teams.items()}

    def right(self, name: str) -> str:
        """池子里写错了的，换成正确写法；叫「某团PROJECT」的写全；全小写的照最常见的大小写；别的原样。"""
        k = key(tidy(name))
        if real := _REAL.get(norm_name(name)):
            return real
        if k in self.same:
            return self.at[self.same[k]]
        if k not in self.at and len(k) > 5 and (t := self.blur.get(k.replace("rn", "m"))) and not self._uid_of(name):
            return self.at[self.same.get(t, t)]
        name = tidy(name) if name.endswith("公式") else name
        return self.full.get(k) or (got if name.islower() and (got := self.at.get(k, "")).lower() == name else name)

    def usual(self, name: str, shown: Counter = Counter()) -> str:
        """同一个团在各场写得不一样（「Seafoam」「SeaFoam」「YUMETORI」「采梦YUMETORI」），网页上统一成最常见的那种。

        shown：这次网页上的各种写法。微博账号名里不能有「!」「♡」「ê」，海报上有的话照海报。"""
        name = self.right(name)
        if name in _REAL.values() or name in self.full.values() or not (k := key(tidy(name))) or re.search(r"生日|生诞|毕业|sp\b", name, re.I) or k not in self.at and re.search(r"[&+×:·]", name):
            return name
        near = lambda x, y: (y in x or x in y) and not _KIND.search(x.replace(y, "", 1) if y in x else y.replace(x, "", 1)) or gap(x, y) <= 0.2
        rest, kin = {*self._names.get(self.uid.get(k) or self._uid_of(name), ())} - {k}, [k]
        for x in kin:
            kin += (more := [y for y in rest if near(x, y)])
            rest -= {*more}
        top = max(kin, key=lambda t: (self.n[t], len(t)))
        forms = {s: key(tidy(s)) for s in shown if not re.search(r"生日|生诞|毕业|sp\b|[(（]", s, re.I)}
        fancy = [s for s, t in forms.items() if t in kin and (t == top or self.n[t] * 4 >= self.n[top]) and (re.search(r"[!?&♡♥☆★:'*%∞₀-₉±]", s) or any("\u0300" <= c <= "\u036f" for c in unicodedata.normalize("NFD", s) if not _wide(s[0])))]
        name = max(fancy, key=lambda s: (shown[s], s)) if fancy else self.at.get(top, name)
        if not fancy and ("_" in name or name == name.lower()):  # 「Last_Calling」是账号名，海报上写「LastCalling」；「澪澪mio」写「澪澪MIO」
            name = max((s for s, t in forms.items() if t == top and "_" not in s and s != s.lower() and shown[s] * 2 >= shown[name]), key=lambda s: (shown[s], s), default=name)
        return re.sub(r"(?<=[\u3040-\u9fff])_(?=[A-Za-z])|(?<=[A-Za-z])_(?=[\u3040-\u9fff])", "", name).strip("_")

    def exact(self, name: str) -> str | None:
        k = key(tidy(name))
        if k in self.at:
            return self.at[self.same.get(k, k)]
        if len(k) < 3 or not (uid := self._uid_of(name)):
            return None
        kin = self._names.get(uid, [])  # 主页表里有，是这个团的另一种写法；读错过、特意记下来的，换成正确的
        return self.at[max(kin, key=lambda t: self.n[t])] if kin and not any(k in t or t in k for t in kin) else tidy(name)

    def team(self, name: str) -> str:
        k = key(tidy(name))
        return self.uid.get(k) or self._uid_of(name) or self.same.get(k, k)

    def who(self, name: str, lineup: list[str], fuzzy: str | None, sure: bool) -> str | None:
        """先看这一场的阵容（fuzzy：阵容里最像的），再看整个池子。池子里明明有这个名字、阵容里那个又是别的团的，听池子的。"""
        if not (got := self.exact(name)):
            return fuzzy or self.near(name, sure)
        k, t = key(got), self.team(got)
        for n in [*([fuzzy] if fuzzy else []), *lineup]:
            x = key(tidy(n))
            if x == k or x in k or k in x or self.team(n) == t and (n == fuzzy or gap(x, k) <= 0.5):
                return n
        return got

    def near(self, name: str, sure: bool = True) -> str | None:
        """sure：这几个字读得有把握。没把握的才放宽，免得把别的团改成这个团。"""
        if (name, sure) not in self._seen:
            self._seen[name, sure] = self._near(name, sure)
        return self._seen[name, sure]

    def _near(self, name: str, sure: bool) -> str | None:
        if got := self.exact(name):
            return got
        x = key(tidy(name))
        if _load(x) < 4:
            return None
        if part := self._part(x, sure):
            return part
        if k := closest(x, self.at, sure, self._team):
            return self.at[self.same.get(k, k)]
        return self.exact(turned(name)) if len(x) > 4 else None

    def person(self, name: str, sure: bool) -> str:
        """「某某生日SP」里的人名，帖子里写过的用帖子里的写法。"""
        head = re.match(r"(?:.*[+&×:]\s*)?", name)[0]
        m = _HERS.match(name[len(head):])
        if not m or key(m[1]) in self.people or not (k := closest(key(m[1]), self.people, sure)):
            return name
        return head + self.people[k] + m[2]

    def heard(self, name: str) -> bool:
        """「某团-某某生日SP」里的人名，是不是帖子里写过的。"""
        m = _HERS.match(re.sub(r"生[B8](?= ?[S5]P$)", "生日", name))
        return bool(m) and any(key(x) in self.people for x in (m[1], re.split(r"[-–—·+&×:]", m[1])[-1]))

    def solo(self, name: str, lineup: list[str]) -> str | None:
        """「某某生日SP」对到阵容里写着的那一项：后半截要一样，人名差一点也认。"""
        x = _HERS.match(name)
        said = {key(m[1]): n for n in lineup if x and (m := _HERS.match(n)) and key(m[2]) == key(x[2])}
        k = closest(key(x[1]), said, False) if said else None
        return said[k] if k else None

    def _part(self, x: str, sure: bool) -> str | None:
        """「夜明序曲」是「夜明序曲Liora」：只读出了中文或者外文那一半；没把握的，只读出开头一截也算。"""
        head = lambda k: k.startswith(x) and (_load(x) >= (9 if x.isascii() else 6) and _wide(x[-1]) != _wide(k[len(x)]) or not sure and _load(x) >= (6 if x.isascii() else 9))
        got = [k for k in self.at if len(k) > len(x) and (head(k) or k.endswith(x) and len(x) >= 6 and _wide(x[0]) != _wide(k[-len(x) - 1]))]
        if not got and all(map(_wide, x)):  # 「银河苑剂」是「银河药剂StarPotion」：中文那一半里读错了一个字
            got = [k for k in self.at if len(k) > len(x) and not _wide(k[len(x)]) and _sure_hit(x, k[:len(x)])]
        return self.at[self.same.get(got[0], got[0])] if got and len({self._team(k) for k in got}) == 1 else None

    def several(self, line: str) -> list[str]:
        """「狂言绮语TakeBlue 银河药剂SHINEMOON」：几个团名挤在一行里，从空格、中英文交界的地方拆开，清清楚楚认得两个以上的才算。"""
        bits = [b for w in line.split() for b in re.findall(r"[\u3040-\u30ff\u3400-\u9fff]+|[^\u3040-\u30ff\u3400-\u9fff]+", w)]
        out, i = [], 0
        while i < len(bits):
            for j in range(min(len(bits), i + 4), i, -1):
                x = "".join(bits[i:j])
                if _load(k := key(tidy(x))) >= 5 and (got := self.exact(x) or self._part(k, True) or next((self.at[t] for t in self.at if _shuffled(k, t)), None)):
                    out.append(got)
                    i = j - 1
                    break
            i += 1
        return out if len(out) > 1 else []

    def halved(self, x: str, y: str) -> bool:
        """x 是 y 里中文或者外文的那一半：「Mirage」和「月令时Mirage」。"""
        a, b = key(tidy(x)), key(tidy(y))
        if a in self.uid and b not in self.uid:  # 「某某-甲团」是甲团的一个人
            return False
        i = b.find(a) if 2 < len(a) < len(b) else -1
        return i == 0 and _wide(a[-1]) != _wide(b[len(a)]) or i > 0 and i + len(a) == len(b) and _wide(a[0]) != _wide(b[i - 1])

    def _team(self, k: str) -> str:
        return self.uid.get(k) or self.same.get(k, k)
