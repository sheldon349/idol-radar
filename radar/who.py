"""团名 → 这个团的微博主页。"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from .parser import clean_group, is_other, norm_name
from .store import now
from .tt import _SOLO, is_rest, tt_rows, whose

_IDOL = re.compile(r"偶像|アイドル|\bidols?\b", re.I)
_OFFICIAL = re.compile(r"off[ic]{1,3}al|官方|公式", re.I)
_STAGE = re.compile(r"偶像|地偶|担当|电切|特典|\bidols?\b", re.I)
_ONE = re.compile(r"(?<!招募)(?<!招)(?<!新)成员(?!招|募)|担当|推し|(?:的|是|团体)研修生|个人账?号")  # 说的是一个人，不是团
_PLAIN = str.maketrans("宮螢終藍過夢響絆鏡戀時國緋獸錄雲風際歡樂淚愛緣靈變燈蘿異聲繪無憶極黃飯銀鐵龍鳳薔貓體團録薬藥廃廢記絵霧劇場載劍遙轉灣輝鳴謎線鐘紅純學園詩詞說話語誓約瑠綺魚鯊櫻澤綾彌實蝕", "宫萤终蓝过梦响绊镜恋时国绯兽录云风际欢乐泪爱缘灵变灯萝异声绘无忆极黄饭银铁龙凤蔷猫体团录药药废废记绘雾剧场载剑遥转湾辉鸣谜线钟红纯学园诗词说话语誓约琉绮鱼鲨樱泽绫弥实蚀")


def _key(s: str) -> str:
    return norm_name(re.sub(r"(?:偶像(?:团体|组合)|公式)$", "", s)).translate(_PLAIN)


_STAR = re.compile(r"([^\s:+&×|/]{1,20}?)\s*(?:20\d\d)?\s*(?:生日|生诞|生誕|毕业|卒业|birthday|sp(?![a-z]))", re.I)
_RUN = re.compile(r"[^\W\d_a-z]{2,}|[a-z]{4,}", re.I)


def star(name: str) -> str:
    """「小夜生日SP」是谁的。"""
    m = _STAR.search(unicodedata.normalize("NFKC", name)) if _SOLO.search(name) else None
    return m[1] if m else ""


def member(who: str, teams: list[str], users: list[dict]) -> str | None:
    """寿星本人的账号：名字对得上，所在的团这场也演。「砂奈」在 iceSoda 演的那场，就是「砂奈Nana-iceSoda」。"""
    x, got = _key(who), {}
    if not x:
        return None
    sides = {s for g in teams for s in (_key(_bare(g)), *(_key(w) for w in _RUN.findall(unicodedata.normalize("NFKC", _bare(g))))) if len(s) >= (4 if s.isascii() else 2) and s != x} - {"偶像", "团体", "official", "idol"}
    for u in users:
        parts = [_key(s) for s in re.split(r"[_\-·丨| ]+", u["name"]) if _key(s)]
        hers = [s for s in parts if s == x or s.startswith(x) and s[len(x)].isascii() != x[-1].isascii()]
        why = _key(re.split(r"偶像|旗下", (u.get("why") or "").split(" ")[0])[0])
        if not hers or _OFFICIAL.search(u["name"]) or is_other(u["name"], f"{u.get('why')} {u.get('bio')}"):
            continue
        rest = "".join(s for s in parts if s not in hers)
        if any(s in rest for s in sides):
            got.setdefault(2, set()).add(u["uid"])
        elif any(s in _key(u.get("why") or "") or len(why) >= 5 and SequenceMatcher(None, s, why).ratio() > 0.88 for s in sides):
            got.setdefault(1, set()).add(u["uid"])
    best = got[max(got)] if got else ()
    return next(iter(best)) if len(best) == 1 else None


_PAIR = re.compile(r"(?m)^[^\w\n@]*(?:\d{1,2}:\d{2}\s*[-~–—]+\s*\d{1,2}:\d{2}\s*[】:|]?[ \t]*)?([^\s@:|][^\n@:|]{1,40}?)[ \t]*@([^\s@()]{2,40})[^\w\n@]*$")  # 「14:00-14:20 甲团(初披露)@甲团Alpha」


def paired(name: str, account: str) -> bool:
    """名单里紧跟在团名后面 @ 的，是不是这个团自己的号：「甲团Alpha@Alpha甲团」「小夜@橘猫小夜」。「甲团@莫莫_甲团」是团员。"""
    x, y = norm_name(clean_group(_bare(name))), norm_name(clean_group(account))
    runs = lambda s: sorted(re.findall(r"[a-z0-9]+|[^a-z0-9]+", s))
    return bool(x) and (x == y or runs(x) == runs(y) or len(x) > 2 and x in y and not re.search(r"[_\-·]", account))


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
    many = len(k) >= 4 and sum(map(in_it, users)) >= 3  # 好几个人都把团名写在自己名字里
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
        if own in like and (idol or official and fans >= 50 and (crew or many or not plain or len(k) >= 7)):
            s = 4
        elif any(says.search(w) for w in why.split(" ")) or says.search(why):  # 微博认证写着「偶像团体StarXross」
            s = 3
        elif own in like and len(k) >= 4 and (called or same and (fans >= 200 and crew >= 2 or fans >= 30 and mixed)):
            s = 2
        elif own not in like and len(k) >= 4 and own.startswith(k) and (official and not plain or called and not why or re.search("偶像团体|偶像组合", bio) and not _ONE.search(bio)):
            s = 1
        elif own not in like and len(k) >= 4 and own.endswith(k) and re.search(rf"(?:偶像|idol).{{0,8}}{x}|{x}\S{{0,12}}(?:偶像|idol)", bio, re.I) and not _ONE.search(bio) and not re.search(rf"我是.{{0,20}}{x}\S{{0,3}}的(?!官方|公式|主催|运营|女子|偶像)", bio, re.I):
            s = 1
        else:
            continue
        if s == 1 and official and re.search(rf"偶像(?:团体|组合)(?!成员).{{0,8}}{x}", why, re.I):  # 官方号、认证也写着是这个团的「忍者刀NinjaBlade_Official」，比恰好同名的音乐厂牌「NinjaBlade」可靠
            s = 3
        best = max(best or (0,), (s, idol, official, fans, u["uid"]))
    return best


def _plain(k: str) -> str:
    """「Rêver」→「Rever」：微博账号名里打不出带符号的字母。"""
    return k if k.isascii() else unicodedata.normalize("NFC", re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFD", k)))


class Homes:
    def __init__(self, store, accounts: list[dict] = (), book: Path = Path(__file__).with_name("homes.json")):
        self.store, self.known = store, json.loads(book.read_text("utf-8")) if book.exists() else {}
        self.known.update({norm_name(clean_group(a["name"])): a["uid"] for a in accounts if a.get("uid") and a.get("role") == "团体"})
        self.lack: dict[str, str] | None = None
        self._tails: tuple[int, dict[str, str]] = (-1, {})
        self.peers = None  # 从同场各团的成员名单里找寿星（cast 接上的）
        self.stars: dict[str, tuple[str, list[str]]] = {}  # 还不知道主页的寿星：「哪一项@第几场」→ (名字, 同场的团)

    def _note(self, k: str) -> dict:
        return json.loads(self.store.meta(f"who:{k}") or "{}")

    def of(self, name: str) -> str | None:
        for k in dict.fromkeys(map(norm_name, (_bare(name), clean_group(_bare(name)), f"{_bare(name)}公式"))):  # 阵容里有时写的是「某团_Official」「某团公式」
            uid, sure = self._note(k).get("uid"), self.known.get(k) or self.known.get(_plain(k)) or ""
            if uid := sure if sure and sure[0] != "-" else uid if sure != f"-{uid}" else None:  # 名单里核对过的为准；写「-编号」的：找到的这个不是她
                return uid
        return self.of(whose(name)) if whose(name) != name else self._half(norm_name(clean_group(_bare(name))))

    def _half(self, k: str) -> str | None:
        """「一骑当千OneKiss」「一骑当千HiSpark」是一家的几个团，常常只写「Onekiss」「Hi spark」。"""
        if self._tails[0] != len(self.known):
            house: dict[str, dict[str, str]] = {}
            for name, uid in self.known.items():
                if uid[0] != "-" and (m := re.fullmatch(r"([\u3040-\u30ff\u4e00-\u9fff]{2,})([a-z][a-z0-9]{3,})", name)):
                    house.setdefault(m[1], {})[m[2]] = uid
            self._tails = len(self.known), {t: u for x in house.values() if len({*x.values()}) > 1 for t, u in x.items()}
        return self._tails[1].get(k) if k not in self.known else None

    def has(self, uid: str) -> bool:
        """核对过的团：还没进哪一场的阵容，她们自己写的特典时间、出席也先记着。"""
        return uid in self.known.values()

    def hers(self, name: str, eid: int) -> str | None:
        """「某某生日SP」的主页。重名的人多，只在这一场里算数。"""
        return self._note(f"{norm_name(name)}@{eid}").get("uid")

    def want(self) -> dict[str, str]:
        """还不知道主页的团，演出近的在前。"""
        if self.lack is None:
            self.lack, self.stars, own, beside = {}, {}, {}, {}
            for e in self.store.events():
                for s in e.get("sources") or ():
                    beside.setdefault((s.get("url"), e["date"]), []).append(e)
            for e in self.store.events():
                names = [*(r[0] for r in tt_rows(self.store, e["id"])), *(e.get("lineup") or [])]
                for n in names:
                    if (who := star(n)) and not self.of(n) and not self.hers(n, e["id"]):
                        if len(her := {u for x in e.get("lineup") or () if not _SOLO.search(x) and _key(who) in {_key(w) for w in (_bare(x), *_RUN.findall(unicodedata.normalize("NFKC", _bare(x))))} and (u := self.of(x))}) == 1:
                            self.store.meta(f"who:{norm_name(n)}@{e['id']}", json.dumps({"uid": her.pop()}))  # 寿星自己就在阵容里：一个人演出的「甲甲Alpha」，时间表上写「甲甲生日SP」
                            continue
                        near = [x for s in e.get("sources") or () if s.get("url") for o in beside[s["url"], e["date"]] if o is not e for x in o.get("lineup") or ()]  # 同一条帖子里那天的另一场，有她的团
                        self.stars[f"{norm_name(n)}@{e['id']}"] = who, [x for x in dict.fromkeys([*names, *near]) if not _SOLO.search(x)]
                for n in map(_bare, names):
                    if (k := norm_name(n)) and len(k) > 1 and len(n) <= 24 and not is_rest(n) and not _SOLO.search(n) and k not in self.lack and not self.of(n):
                        self.lack[k] = n
            for e in self.store.events((now() - dt.timedelta(days=90)).date().isoformat()) if self.lack else ():
                own |= {k: m[1] for s in e.get("sources") or () if (m := re.match(r"https://weibo\.com/(\d+)/", s.get("url") or "")) and (k := norm_name(clean_group(s.get("author") or "")))
                        and (_OFFICIAL.search(s["author"]) or k in map(norm_name, e.get("lineup") or ()))}
            for k in own.keys() & self.lack.keys():  # 自己发过场次的团
                self._found(k, own[k])
        return self.lack

    def _found(self, k: str, uid: str) -> None:
        self.store.meta(f"who:{k}", json.dumps({"uid": uid}))
        self.want().pop(k, None)
        self.stars.pop(k, None)

    def learn(self, p: dict) -> None:
        """路过的微博：团自己发的，主页就有了；@ 到的，记下账号的准确写法。"""
        want = self.want()
        if (k := norm_name(clean_group(p.get("author") or ""))) in want and (uid := pick(want[k], [{"uid": p["uid"], "name": p["author"], "bio": p.get("bio")}])):
            self._found(k, uid)
        for a in p.get("mentions") or ():
            if (k := norm_name(clean_group(a))) in want and a != self._note(k).get("as") and _OFFICIAL.search(a) and not is_other(a):
                self.store.meta(f"who:{k}", json.dumps({"as": a}, ensure_ascii=False))
        for k, (who, teams) in list(self.stars.items()):
            if (a := member(who, teams, [{"uid": a, "name": a} for a in p.get("mentions") or ()])) and a != self._note(k).get("as"):
                self.store.meta(f"who:{k}", json.dumps({"as": a}, ensure_ascii=False))

    def tagged(self, p: dict) -> None:
        """这条帖子的阵容是一个个 @ 出来的：账号名里没写「官方」，也就是这个团。"""
        at = {k: a for a in p.get("mentions") or () if (k := norm_name(clean_group(a)))}
        pairs = _PAIR.findall(unicodedata.normalize("NFKC", p.get("text") or ""))
        at |= {norm_name(clean_group(_bare(n))): a for n, a in pairs if a in (p.get("mentions") or ()) and paired(n, a)} if len(pairs) > 2 else {}  # 一行一个「甲团@甲团的号」
        for e in self.store.events() if len(at) > 2 else ():
            if any(s["url"] == p["url"] for s in e["sources"]):
                for k in {norm_name(_bare(n)) for n in e.get("lineup") or () if not self.of(n)} & at.keys():
                    if self._note(k).get("as") != at[k] and not is_other(at[k]):
                        self.store.meta(f"who:{k}", json.dumps({"as": at[k]}, ensure_ascii=False))

    def due(self) -> list[str]:
        """这回去找谁：有准确账号的先来，找过没找到的过半个月再试。"""
        notes, old = {k: self._note(k) for k in [*self.want(), *self.stars]}, (now() - dt.timedelta(days=15)).isoformat()
        return sorted((k for k, x in notes.items() if x.get("at", "") < old or k in self.stars and not x.get("uid") and x.get("of") != len(self.stars[k][1])), key=lambda k: "as" not in notes[k])

    def _stage(self, wb, uid: str) -> bool:
        """只是名字一样，认证和简介都没提偶像：看看最近发的是不是演出的事。主页锁着的不算错。"""
        try:
            posts = wb.timeline(uid)
        except Exception:
            return True
        return not posts or any(_STAGE.search(p.get("text") or "") for p in posts)

    def seek(self, wb, k: str) -> int:
        x, name, one = self._note(k), self.want().get(k), self.stars.get(k)
        of = {"of": len(one[1])} if one else {}  # 同场的团变了，再找一次
        uid = wb.resolve(x["as"]) if x.get("as") else None
        if not uid and one:
            uid = self.peers and self.peers(*one) or member(*one, wb.users(f"{one[0]} 偶像团体成员")) or member(*one, wb.users(f"{one[0]} 偶像")) or member(*one, wb.users(one[0]))
        elif not uid:
            got = _best(name, users := wb.users(name))
            if (not got or got[0] == 2) and (one := wb.resolve(f"{name}_Official")):  # 有的账号搜不到，但名字猜得到
                got = max(got or (0, None), _best(name, [{**wb.profile(one), "uid": one}, *users]) or (0, None))
            uid = got and got[-1]
            if uid and got[0] == 2 and not got[1] and not self._stage(wb, uid):
                uid = None
        if uid and self.known.get(k) != f"-{uid}":
            self._found(k, uid)
            return 1
        self.store.meta(f"who:{k}", json.dumps({**x, "at": now().isoformat(), **of}, ensure_ascii=False))
        return 0
