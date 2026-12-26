"""团名 → 这个团的微博主页。"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .parser import clean_group, is_other, norm_name
from .store import now
from .tt import _SOLO, is_rest, tt_rows, whose

_IDOL = re.compile(r"偶像|アイドル|\bidols?\b", re.I)
_OFFICIAL = re.compile(r"off[ic]{1,3}al|官方|公式", re.I)
_STAGE = re.compile(r"偶像|地偶|担当|电切|特典|\bidols?\b", re.I)
_ONE = re.compile(r"(?<!招募)(?<!招)(?<!新)成员(?!招|募)|担当|推し|(?:的|是|团体)研修生|个人账?号")  # 说的是一个人，不是团
_PLAIN = str.maketrans("宮螢終藍過夢響絆鏡戀時國緋獸錄雲風際歡樂淚愛緣靈變燈蘿異聲繪無憶極黃銀鐵龍鳳薔貓體團録薬藥廃廢記絵霧劇場載劍遙轉灣輝鳴謎線鐘紅純學園詩詞說話語誓約瑠", "宫萤终蓝过梦响绊镜恋时国绯兽录云风际欢乐泪爱缘灵变灯萝异声绘无忆极黄银铁龙凤蔷猫体团录药药废废记绘雾剧场载剑遥转湾辉鸣谜线钟红纯学园诗词说话语誓约琉")


def _key(s: str) -> str:
    return norm_name(re.sub(r"(?:偶像(?:团体|组合)|公式)$", "", s)).translate(_PLAIN)


def _bare(name: str) -> str:
    """「蝴蝶空鏡(仅27)」「某团 (1.2日)」去掉括号里的备注。"""
    return re.sub(r"\s*[(（][^()（）]*[)）]\s*", "", name) or name


def _fans(s) -> float:
    m = re.match(r"([\d.]+)(万?)", str(s or ""))
    return float(m[1]) * (1e4 if m[2] else 1) if m else 0


def pick(name: str, users: list[dict]) -> str | None:
    return (_best(name, users) or (0, None))[-1]


def _best(name: str, users: list[dict]) -> tuple | None:
    """这些账号里，哪个是这个团的官方号：(把握, …, uid)。拿不准就不认。"""
    k, full, x, best = _key(name), norm_name(name), re.escape(name), None
    if len(k) < 2:
        return None
    like = {k, _key(name.replace("!", "i"))}  # Kawa!!um 的账号叫 Kawaiium
    exact = re.sub(r"[\W_]", "", name)
    mixed = bool(re.search(r"[a-z]{3}", full) and re.search(r"[\u3040-\u9fff]{2}", full))  # 中英文都有的名字不会撞
    plain = not re.search(r"[\u3040-\u9fff]{2}", full)  # 只有字母的名字容易撞上公司、路人

    def in_it(u: dict) -> bool:  # 「成员名_团名」
        parts = re.split(r"[_ ·]+", u["name"]) if re.search(r"[_ ·]", u["name"].strip("_ ·")) else u["name"].split("-")
        return len(parts) > 1 and any(re.sub(r"[\W_]", "", x) == exact for x in parts) and not _OFFICIAL.search(u["name"])
    crew = sum(in_it(u) and (len(k) >= 7 or not plain or bool(_STAGE.search(f"{u.get('why')} {u.get('bio')}"))) for u in users)
    says = re.compile(rf"^(?:女子|地下)*偶像(?:团体|组合)\s*{x}[\w\s-]{{0,14}}$|^{x}\S{{0,12}}偶像(?:团体|组合)(?!成员)", re.I)
    for u in users:
        short = re.split(r"(?<=.)[_ -]+(?=off[ic]{1,3}al)", u["name"], flags=re.I)[0]
        own, why, bio = next((o for o in (_key(short), _key(clean_group(short))) if o in like), _key(clean_group(short))), u.get("why") or "", u.get("bio") or ""
        idol, official = bool(_IDOL.search(f"{why} {bio}")), bool(_OFFICIAL.search(u["name"]))
        if is_other(u["name"], f"{why} {bio}") or _ONE.search(why or bio) and not official:
            continue
        fans, same = _fans(u.get("fans")), re.sub(r"[\W_]", "", u["name"]) == exact
        called = any(re.search(rf"@{re.escape(u['name'])}(?![\w-])", o.get("bio") or "") for o in users if o is not u)
        if own in like and (idol or official and fans >= 50 and (crew or not plain or len(k) >= 7)):
            s = 4
        elif any(says.search(w) for w in why.split(" ")) or says.search(why):  # 微博认证写着「偶像团体StarXross」
            s = 3
        elif own in like and len(k) >= 4 and (called or same and (fans >= 200 and crew >= 2 or fans >= 30 and mixed)):
            s = 2
        elif own not in like and len(k) >= 4 and own.startswith(k) and (official and not plain or called and not why or re.search("偶像团体|偶像组合", bio) and not _ONE.search(bio)):
            s = 1
        elif own not in like and len(k) >= 4 and own.endswith(k) and re.search(rf"(?:偶像|idol).{{0,8}}{x}|{x}\S{{0,12}}(?:偶像|idol)", bio, re.I) and not _ONE.search(bio):
            s = 1
        else:
            continue
        best = max(best or (0,), (s, idol, official, fans, u["uid"]))
    return best


class Homes:
    def __init__(self, store, accounts: list[dict] = (), book: Path = Path(__file__).with_name("homes.json")):
        self.store, self.known = store, json.loads(book.read_text("utf-8")) if book.exists() else {}
        self.known.update({norm_name(clean_group(a["name"])): a["uid"] for a in accounts if a.get("uid") and a.get("role") == "团体"})
        self.lack: dict[str, str] | None = None

    def _note(self, k: str) -> dict:
        return json.loads(self.store.meta(f"who:{k}") or "{}")

    def of(self, name: str) -> str | None:
        for k in dict.fromkeys(map(norm_name, (_bare(name), clean_group(_bare(name)), f"{_bare(name)}公式"))):  # 阵容里有时写的是「某团_Official」「某团公式」
            if uid := self._note(k).get("uid") or self.known.get(k):
                return uid
        return self.of(whose(name)) if whose(name) != name else None

    def want(self) -> dict[str, str]:
        """还不知道主页的团，演出近的在前。"""
        if self.lack is None:
            self.lack = {}
            for e in self.store.events():
                for n in map(_bare, [*(r[0] for r in tt_rows(self.store, e["id"])), *(e.get("lineup") or [])]):
                    if (k := norm_name(n)) and len(k) > 1 and len(n) <= 24 and not is_rest(n) and not _SOLO.search(n) and k not in self.lack and not self.of(n):
                        self.lack[k] = n
        return self.lack

    def _found(self, k: str, uid: str) -> None:
        self.store.meta(f"who:{k}", json.dumps({"uid": uid}))
        self.want().pop(k, None)

    def learn(self, p: dict) -> None:
        """路过的微博：团自己发的，主页就有了；@ 到的，记下账号的准确写法。"""
        want = self.want()
        if (k := norm_name(clean_group(p.get("author") or ""))) in want and (uid := pick(want[k], [{"uid": p["uid"], "name": p["author"], "bio": p.get("bio")}])):
            self._found(k, uid)
        for a in p.get("mentions") or ():
            if (k := norm_name(clean_group(a))) in want and a != self._note(k).get("as") and _OFFICIAL.search(a) and not is_other(a):
                self.store.meta(f"who:{k}", json.dumps({"as": a}, ensure_ascii=False))

    def due(self) -> list[str]:
        """这回去找谁：有准确账号的先来，找过没找到的过半个月再试。"""
        notes, old = {k: self._note(k) for k in self.want()}, (now() - dt.timedelta(days=15)).isoformat()
        return sorted((k for k, x in notes.items() if x.get("at", "") < old), key=lambda k: "as" not in notes[k])

    def seek(self, wb, k: str) -> int:
        x, name = self._note(k), self.want()[k]
        uid = wb.resolve(x["as"]) if x.get("as") else None
        if not uid:
            got = _best(name, users := wb.users(name))
            if (not got or got[0] == 2) and (one := wb.resolve(f"{name}_Official")):  # 有的账号搜不到，但名字猜得到
                got = max(got or (0, None), _best(name, [{**wb.profile(one), "uid": one}, *users]) or (0, None))
            uid = got and got[-1]
        if uid:
            self._found(k, uid)
            return 1
        self.store.meta(f"who:{k}", json.dumps({**x, "at": now().isoformat()}, ensure_ascii=False))
        return 0
