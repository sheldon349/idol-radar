"""把微博正文这类自由文案解析成结构化场次。纯函数，不联网，方便测试。"""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import html as html_lib
import json
import logging
import re
import signal
import threading
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

log = logging.getLogger("radar")


class _Stuck(Exception):
    """一条帖子读了太久。"""


def squeeze(text: str) -> str:
    """一口气几十个空格、十几个空行，压短再读：长了什么也不多说，只会拖慢。"""
    return re.sub(r"(?:[ \t]*\n){12,}", "\n\n\n", re.sub("[ \t\xa0\u3000\u200b]{40,}", " ", text))


def in_time(empty, most: float = 8):
    """规则上千条，难免有哪条碰上没见过的排版会一直试下去。一条帖子读这么多秒还没读完就当没读出来，不让后面的都等着。empty：没读出来时给什么。"""
    def wrap(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            a = (squeeze(a[0]), *a[1:]) if a and isinstance(a[0], str) else a
            if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread() or signal.getitimer(signal.ITIMER_REAL)[0]:
                return fn(*a, **k)  # 里面一层、别的线程里的，照常读

            def late(*_):
                raise _Stuck

            was = signal.signal(signal.SIGALRM, late)
            signal.setitimer(signal.ITIMER_REAL, run.most)
            try:
                return fn(*a, **k)
            except _Stuck:
                text = a[0]["text"] if isinstance(a[0], dict) else a[0]
                log.warning("这条读得太久，先跳过：%s", re.sub(r"\s+", " ", text[:40]))
                return empty()
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, was)
        run.most = most
        return run
    return wrap


CITIES = (
    "上海 北京 广州 深圳 成都 重庆 杭州 南京 武汉 西安 天津 苏州 长沙 郑州 青岛 沈阳 大连 "
    "厦门 福州 合肥 宁波 无锡 济南 昆明 哈尔滨 长春 佛山 东莞 珠海 南昌 南宁 贵阳 石家庄 "
    "太原 常州 温州 烟台 徐州 绍兴 嘉兴 金华 台州 泉州 扬州 南通 洛阳 海口 三亚 兰州 银川 西宁 拉萨 "
    "呼和浩特 乌鲁木齐 中山 惠州 汕头 香港 澳门 台北"
).split()
# 小一些的城市。有的名字平常也当别的词用，前后不挨着别的字才算
TOWNS = ("吉林 大庆 齐齐哈尔 牡丹江 鞍山 锦州 丹东 营口 葫芦岛 包头 鄂尔多斯 保定 唐山 秦皇岛 承德 邯郸 廊坊 沧州 大同 晋中 运城 潍坊 临沂 淄博 威海 济宁 泰安 "
         "连云港 盐城 镇江 淮安 泰州 湖州 丽水 衢州 舟山 芜湖 蚌埠 阜阳 马鞍山 漳州 莆田 赣州 九江 上饶 新乡 开封 宜昌 襄阳 荆州 黄石 株洲 湘潭 衡阳 岳阳 郴州 江门 湛江 茂名 肇庆 清远 "
         "桂林 柳州 玉林 北海 绵阳 宜宾 泸州 乐山 南充 遵义 六盘水 曲靖 玉溪 大理 咸阳 宝鸡 汉中 榆林 昌吉 新北 台中 台南 高雄 桃园").split()
_PROVINCE = "河北 山西 辽宁 吉林 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 四川 贵州 云南 陕西 甘肃 新疆 黑龙江 内蒙古 省 自治区".split()
_TOWN = re.compile(r"(?:(?<![\u4e00-\u9fff])|%s)(%s)(?=市|站|场|$|[^\u4e00-\u9fff]|(?:国际)?(?:体育|会展|展览|博览|会议|奥体|大剧院))" % ("|".join(f"(?<={p})" for p in _PROVINCE), "|".join(TOWNS)))  # 「广西柳州」也算

# 只写明场地、没写城市时用来反推城市。只收名字里不会跨城市重名的场地。
VENUE_CITY = {"Chamame": "香港", "育音堂": "上海", "瓦肆": "上海", "十二夜剧场": "上海", "新世界树": "上海", "那晚声": "哈尔滨", "又又中心": "上海", "聚一场8号馆": "上海", "聚一场5号馆": "上海", "萌趣厂": "上海", "鼎植偶像公园": "上海",
              "梓驿": "北京", "Mask Stage": "北京", "魅现场": "北京", "门空间": "北京", "幸会剧场": "北京", "黄昏黎明": "北京", "梦歌音乐现场": "天津", "首章新所": "杭州", "胜记冰室": "成都", "勝記冰室": "成都", "天府红": "成都", "锡上MONO": "无锡",
              "SD Livehouse": "广州", "粤发live": "广州", "粤發live": "广州", "琶洲": "广州", "保利世贸": "广州", "粤发剧场": "广州", "喜邻里": "广州", "中大mao": "广州", "中大一号馆": "广州", "中大二号馆": "广州", "中大二店": "广州", "中大店": "广州", "太古仓": "广州", "大沙头": "广州", "珠江夜游": "广州", "WHOHOT": "呼和浩特", "音乐唐人馆": "广州", "喜邻里": "广州", "百联南方": "上海", "永庆坊": "广州", "西演SPACE": "西安", "1701Live": "南京",
              "声音共和": "广州", "候朋": "南宁", "侯朋": "南宁", "HOU LIVE": "深圳", "THE BOXX": "上海", "万代南梦宫": "上海", "星在文化中心": "上海", "VAS ear": "上海", "印艺文创园": "北京", "绮星现场": "北京", "悠唐": "北京",
              "东郎": "北京", "北新桥": "北京", "东朗": "北京", "正火艺术中心": "成都", "光圈club": "西安", "乐华城": "西安", "小寨": "西安", "年轻力中心": "北京", "THE BOX 朝外": "北京", "上滨生活": "上海", "柳巷": "太原", "黄色潜水艇展演中心": "台州"}
# 各地拼盘常借的场地，从往年的宣传里一处处对出来的
VENUE_CITY.update({v.replace("_", " "): c for c, vs in {"无锡": "江阴八佰伴 江阴南门八佰伴", "沈阳": "盛京龙城 盛京大家庭 盛京百货 红梅原料库 红梅文创",
                   "长春": "音浪live 乐活live GOIN_LIVE",
                   "大连": "赫兹空间 空岛之间",
                   "合肥": "背影骑士",
                   "南宁": "候朋现场 侯朋现场 两巷人民剧院",
                   "昆明": "空格现场 瑞鼎城 万彩城 合流Live 云纺商业区 南亚风情",
                   "长沙": "达丰空间 RIFF_LIVE",
                   "重庆": "蜚声live 蜚声phase 浮岛FOO 扩列space 坚果NUTS",
                   "成都": "偶联剧场 麓湖水上剧场",
                   "杭州": "EchoSpace 卡农音乐厅 MATATAKI",
                   "武汉": "不晚InTime 季佳π",
                   "郑州": "TK360 魔愈空间 Shadowspace TZ_HOUSE",
                   "福州": "唯美客 灵犀LIVE",
                   "温州": "INSPEIS 美美时尚广场",
                   "天津": "二十年音乐现场 PingpongSpace",
                   "上海": "日不落剧场 白玉兰剧场 鑫耀光环 星偶界 五角场",
                   "北京": "东三Live",
                   "广州": "191Space",
                   "深圳": "HOU_LIVE(下沙店)"}.items() for v in vs.split()})
# 只写到区、又不和别的城市重名的
DISTRICT_CITY = {d: c for c, ds in {"广州": "越秀 荔湾 海珠 天河 番禺 花都 增城 从化", "上海": "黄浦 徐汇 长宁 静安 虹口 杨浦 闵行 嘉定 松江 青浦 奉贤 浦东新",
                                    "北京": "海淀 丰台 石景山 通州 昌平 东城 西城", "深圳": "福田 罗湖 宝安 龙岗 盐田", "武汉": "江汉 江岸 硚口 武昌 洪山 汉阳 江夏", "承德": "双桥 双滦",
                                    "郑州": "金水 中原 二七 惠济", "成都": "锦江 青羊 金牛 武侯 成华 龙泉驿 双流 温江 郫都", "杭州": "拱墅 上城 滨江 余杭 萧山 临平", "南京": "秦淮 建邺 玄武 栖霞 雨花台 江宁",
                                    "重庆": "渝中 沙坪坝 九龙坡 南岸 渝北", "西安": "雁塔 碑林 莲湖 未央 灞桥", "苏州": "姑苏 吴中 相城 虎丘", "长沙": "芙蓉 天心 岳麓 开福 雨花", "天津": "南开 河西 津南",
                                    "合肥": "蜀山 庐阳 包河 瑶海", "福州": "台江 仓山 晋安", "厦门": "思明 湖里 集美", "昆明": "五华 盘龙 官渡 呈贡", "沈阳": "沈河 皇姑 浑南", "济南": "历下 历城 槐荫", "青岛": "市南 市北 崂山",
                                    "宁波": "海曙 鄞州", "无锡": "梁溪 新吴", "南宁": "青秀 西乡塘", "哈尔滨": "道里 南岗 香坊", "长春": "南关 宽城 绿园", "太原": "小店 迎泽 杏花岭 万柏林", "贵阳": "云岩 观山湖",
                                    "大连": "沙河口 甘井子", "佛山": "禅城 顺德", "珠海": "香洲", "温州": "鹿城 瓯海 龙湾", "徐州": "云龙 泉山", "呼和浩特": "赛罕"}.items() for d in ds.split()}

# 归哪座城市管的县级市：「江阴 南门八佰伴A馆」在无锡
_COUNTY = {"江阴": "无锡", "昆山": "苏州", "义乌": "金华", "榆次": "晋中"}
KNOWN = {*CITIES, *TOWNS, *_COUNTY.values(), "台湾", "日本"}  # 场次的城市只会是这些
_COUNTY_AT = re.compile(r"(?<![\u4e00-\u9fff])(%s)(?=市|站|$|[^\u4e00-\u9fff])" % "|".join(_COUNTY))

# ---------------------------------------------------------------- 文本清洗

_IMG_ALT = re.compile(r"<img[^>]*\balt=[\"']?([^\"'>]*)[\"']?[^>]*>", re.I)


def html_to_text(raw: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", raw or "", flags=re.I)
    s = re.sub(r"</p>", "\n", s, flags=re.I)
    s = _IMG_ALT.sub(lambda m: m.group(1), s)
    s = re.sub(r"<[^>]+>", "", s)
    return normalize(html_lib.unescape(s))


_MIDNIGHT = re.compile(r"(?<![-~–—至到日号天时间])(?<![-~–—至到日号间][ :])凌晨12点(?![ ]?[开入进检截前整半])")  # 团名「凌晨12点」


def _clock(m: re.Match) -> str:
    h = int(m[2])
    if h > 24 or int(m[3] or 0) > 59 or m[0] == "12点" and _MIDNIGHT.search(m.string, max(0, m.start() - 8)):
        return m[0]
    if m[1] and m[1][0] in "下傍晚" and h < 12:
        h += 12
    return f"{m[1] or ''} {h:02d}:{m[3] or ('30' if m[4] else '00')} "


_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_M, _D = r"(1[0-2]|0[1-9])", r"(3[01]|[12]\d|0[1-9])"
_THEN = r"(?=\W{0,3}(?:(?:[01]?\d|2[0-3])\s?:\s?[0-5]\d|(?:周|星期)[一二三四五六日天]|(?:mon|tue|wed|thu|fri|sat|sun)(?![a-z]{4})))"  # 后面跟着几点或星期几，才是日子


def _spell_dates(s: str) -> str:
    """「1227 16:00」「20261227」「261227(周日)」「12-27 周日」「12·27 16:00」「Dec.27 16:00」都写成 12.27 的样子。"""
    s = re.sub(r"(?:\d\ufe0f?\u20e3){2,}", lambda m: re.sub(r"\D", "", m[0]), s)  # 1️⃣2️⃣
    s = re.sub(rf"((?:时间|日期|date|[⏰🗓📅📆])\W{{0,3}})(20[2-4]\d){_M}{_D}(?!\d)|(?<!\d)(20[2-4]\d){_M}{_D}(?!\d){_THEN}", lambda m: f"{m[1] or ''}{m[2] or m[5]}.{m[3] or m[6]}.{m[4] or m[7]}", s)  # 只写「20261224 舞台部分」的是录像
    s = re.sub(rf"(?<![\d.])(2[4-9]){_M}{_D}(?!\d){_THEN}", r"20\1.\2.\3", s)
    s = re.sub(rf"(?<![\d./:\-~]){_M}[\-・·•。]{_D}(?!\d){_THEN}", r"\1.\2", s)
    for m in {m[0] for m in re.finditer(rf"(?<![\w./:\-~¥￥]){_M}{_D}(?!\d){_THEN}", s)}:  # 写过一次「1227 16:00」的，别处的「1227」也是
        s = re.sub(rf"(?<![\w./:\-~¥￥]){m}(?![\d.:元r])", f"{m[:2]}.{m[2:]}", s)
    s = re.sub(rf"(?i)(?<![\d.])(?<!\d:)(3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?[. ]{{0,2}}({'|'.join(_MONTHS)})(?![a-z]{{7}})[a-z]*[.,]?[ ]?(20[2-4]\d)(?!\d)", lambda m: f"{m[3]}.{_MONTHS[m[2].lower()]}.{int(m[1])}", s)  # 「25 Apr 2025」
    s = re.sub(rf"(?i)(?<![a-z])({'|'.join(_MONTHS)})(?![a-z]{{7}})[a-z]*[. ]{{0,2}}(3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?[, ]{{1,2}}(20[2-4]\d)(?!\d)", lambda m: f"{m[3]}.{_MONTHS[m[1].lower()]}.{int(m[2])}", s)  # 「April 25, 2025」
    s = re.sub(rf"(?i)(?<![a-z])({'|'.join(_MONTHS)})[a-z]{{0,6}}[. ]{{0,2}}{_D.replace('0[1-9]', '0?[1-9]')}(?:st|nd|rd|th)?(?![\d:]){_THEN}", lambda m: f"{_MONTHS[m[1].lower()]}.{int(m[2])}", s)
    return re.sub(rf"(?i)(?<![\d.:]){_D.replace('0[1-9]', '0?[1-9]')}(?:st|nd|rd|th)?[. ]{{0,2}}({'|'.join(_MONTHS)})(?![a-z]{{7}})[a-z]*{_THEN}", lambda m: f"{_MONTHS[m[2].lower()]}.{int(m[1])}", s)


# 香港、澳门、台湾的帖子写繁体，栏目名统一成简体，后面的规则就都用得上
_OLD = dict(zip("地點 場地 會場 場館 時間 日期時間 開場 開演 進場 入場 票價 門票 當日 優先 全日劵 全日券 特典會 出演單位 參演 團體 主辦 前賣 預售 上半場 下半場 開催決定 舉行 舉辦 嘉賓 陣容".split(),
                "地点 场地 会场 场馆 时间 日期时间 开场 开演 进场 入场 票价 门票 当日 优先 全日券 全日券 特典会 出演团体 参演 团体 主办 预售 预售 上半场 下半场 开催决定 举行 举办 嘉宾 阵容".split()))
_OLD_WORD = re.compile("|".join(sorted(_OLD, key=len, reverse=True)))


_FRILLS = re.compile("[\u0700-\u074f\u1bc0-\u1bff\u0800-\u083f\u0980-\u09ff\u0b00-\u0b7f\u0c80-\u0cff\u0e00-\u0fff\u1000-\u109f\u1400-\u16ff\u1760-\u177f\u18b0-\u18ff\u1c00-\u1c4f\u318d\u02b0-\u02ff\uaa80-\uaadf\u10a0-\u10ff\u1c90-\u1cbf\u1b00-\u1b7f\ua980-\ua9df\uabc0-\uabff\u0d00-\u0dff\u0a00-\u0aff\u1980-\u19df\ua8d0-\ua8ff\ua500-\ua63f\u3164\u029a\u025e\U00010000-\U000107ff\U00012000-\U0001254f\U00013000-\U0001345f\U00016800-\U00016a5f\U0001bc00-\U0001bcaf]")  # 「𓂂𓏻୨୧ଘᰔ」「ঌ໒ᛝㆍ」都是当花边用的字


# 微博自带的表情，转成文字是「[打call]」这样：不是演出名，也不是团名
_FACES = re.compile(r"\[(?:打call|泪奔?|給?给?你小心心|老师好|期待|兔子|爱你|老师爱你|捂嘴哭|抱一抱|来?抱抱|哇|二哈|心|羞嗒嗒|音乐|有票了|doge|憧憬|猪头|豬頭|绿丝带|么么哒|哪吒使坏|爱慕|淡淡的|并不简单|熊猫|话筒|送花花|礼物|手指比心|作揖|开学季|鼓掌|可怜|许愿星|赢牛奶|太开心|举手|嘻嘻|可乐|裂开|努力|馋嘴|饞嘴|跪了|团圆时刻|奶牛猫"
                    r"|思考|拜托|不愧是你|祈祷|阴险|写作业|干杯|星星|相爱|干饭人|飞机|求关注|苦涩|抓狂|流鼻血|笑哈哈|好喜欢|给力|比耶|鸡腿|酷|长芽|围观|威武|好运连连|失望|哆啦A梦\S{1,3}|可爱|晕|奋斗|加油|awsl|害羞|耶|费解|全力以赴|拳头|允悲|求饶|yeah|鲜花|点赞|开摆|柯基|航天员|假期开启|春游家族|单身狗|震惊|疑问|你好|女孩儿|偷笑|赞啊?|太阳|顶|笑cry"
                    r"|喵喵|哨子|浮云|奥特曼|坏笑|草泥马|流汗|卡皮巴拉|怒|来|嘘|舔屏|无聊|摇摇马|拜拜|黑线|挤眼|傻眼|吃惊|彩虹屁|桃里桃气|月亮|酸|我来了|咖啡|哈哈|委屈|照相机|举车|圣诞树|雪人|福到啦?|烟花|微风|下雨|花木兰|看涨|舞龙舞狮|虎爪比心|点亮平安灯|融化|挖鼻|色|呵呵|钱|吐|左哼哼|右哼哼|闭嘴|鄙视|生病|感冒|睡觉?|困|打脸|衰|伤心|心碎|ok|haha|good|good|弱|no|握手|给你花花)\]", re.I)
_BARE_SLOT = r"(?m)^[ \t]*([01]\d|2[0-3])([0-5]\d)[ \t]*[-~–—][ \t]*([01]\d|2[0-3])([0-5]\d)[ \t]+(?=\S)"


_SHORT_DAY = re.compile(rf"(?m)^([^\w\n]*)2([6-9])([1-9])([0-2]\d|3[01])(?=[ \t]*(?:{'|'.join(CITIES)}|[【\[「]))")


def short_day(s: str) -> str:
    """「261231广州【…】」下面接着「27101广州【…】」：一月写成一位的 2027.1.01。"""
    s = _LONG_DASH.sub("-", _ODD_DASH.sub("-", _SHORT_DAY.sub(r"\g<1>202\2.\3.\4 ", s)))
    doors = {(x[2], x[4]) for r in (_DOOR_THEN, _THEN_DOOR) for x in r.finditer(s)}
    sure = len(doors) > 1 and all(b[1] in "05" for _, b in doors)  # 入场、开演各写了一个，都是整五分：是钟点，不是日子
    return _THEN_DOOR.sub(lambda m: _door_time(m, sure), _DOOR_THEN.sub(lambda m: _door_time(m, sure), s))


_SPREAD = re.compile(r"(?m)^([^\w\n]*)((?:[\u4e00-\u9fff][ \t\u3000]+){2,}[\u4e00-\u9fff])(?=[^\w\n]*$)")
_HEAD_WORD = re.compile(r"行程|活动|演出|成员|情报|信息|资料|特典|预告|介绍|安排|公告|通知|时间|地点|回忆|曲目|票价|嘉宾|阵容")


def tighten(s: str) -> str:
    """「✧ 近 期 行 程 ✧」「♰.往 期 行 程.♰」：标题每个字之间都空了一格，合回去。"""
    return _SPREAD.sub(lambda m: m[1] + x if _HEAD_WORD.search(x := re.sub(r"\s+", "", m[2])) else m[0], s)


def close_up(s: str) -> str:
    """每一行之间都空了一行的：空行去掉一半。"""
    return re.sub(r"[ \t]*\r?\n[ \t]*\r?\n", "\n", s) if s.count("\n") > 7 and not re.search(r"\S[ \t]*\r?\n[ \t]*\S", s) else s


_DOOR = r"(?:open|start|(?<![a-z])end(?![a-z])|结束|終演|终演|开场|開場|开演|開演|入场|入場|进场|進場|检票|檢票)"
_DOOR_THEN = re.compile(rf"(?i)({_DOOR}(?:时间|時間|time)?[ \t]*[:：|/]?[ \t]*)(1\d|2[0-3])([.。]?)([0-5]\d)()(?![\d:：.。年月日%元]|/\d|[ \t]*[-~–—][ \t]*\d{{1,2}}[./月])")  # 「OPEN 16.45 / START 17.00」「开演 1430」
_THEN_DOOR = re.compile(rf"(?i)((?<![\d¥￥])(?<!\d[:：./]))(1\d|2[0-3])([.。]?)([0-5]\d)([ \t]*[(（]?(?:正式)?{_DOOR})")  # 「1245入场 1250开场」


def _door_time(m: re.Match, sure: bool) -> str:
    """12.31、10.11 也可能是日子，2027 是年份：分不清的不动。"""
    h, dot, mi = int(m[2]), m[3], int(m[4])
    return m[0] if h < 13 and 0 < mi < 32 and dot and not sure or not dot and h == 20 and 20 <= mi < 30 else f"{m[1]}{m[2]}:{m[4]}{m[5]}"


_ODD_DASH = re.compile(r"(?<=\d)[ \t]*[\u2010-\u2012\u2212\ufe63][ \t]*(?=\d)")  # 「11:50‑12:10」「15:40−16:10」：看着是短横线，其实是别的字符
_LONG_DASH = re.compile(r"(?<=\d[:：][0-5]\d)[ \t]*(?:[\u2500\u2501\u2015\u2e3a\u30fc\u4e00\u3030\u223c\u2053]+|to|till|until|直到)[ \t]*(?=(?:[01]?\d|2\d)[:：][0-5]\d)", re.I)  # 「19:00──21:00」「19:00 to 21:00」


_LABEL = re.compile(r"(时间|日期|日程|地点|地址|场地|票务|票价)[ \t]*[\u2300-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff\ufe0f]{1,4}[ \t]*:")  # 「时间⏰: 2026.12.31」「地点📍:某某」：标签和冒号中间夹着小图标


_FIELD = r"(?:(?:演出|活动|活動|开场|開場|开演|開演|入场|入場|公演|特典|出演|参演)?(?:时间|時間|地点|地點|场地|場地|日期|地址|会场|會場|場館|场馆|阵容|陣容)|日程|票价|票價|票务|票務)"
_FIELD_WIDE = re.compile(r"(?m)^([^\w\n]*)([\u4e00-\u9fff](?:[ \u3000][\u4e00-\u9fff]){1,4})(?=[ \t]*[:：|｜])")
_FIELD_BOX = re.compile(rf"(?m)^([^\w\n【]*)【[ \t]*({_FIELD})[ \t]*】[ \t]*[:：]?[ \t]*(?=[^\s:：【])")
_FIELD_SIGN = re.compile(rf"(?m)^([^\w\n]*{_FIELD})[ \t]*(?:[—–]{{1,3}}|-{{1,3}}|[▶►➤➜➡→⇒»≫丨]{{1,3}}\ufe0f?|[|｜](?=[^\n|｜]*$))[ \t]*(?=[^\s\-—–|｜:：])(?!{_FIELD})")
_FIELD_GAP = re.compile(rf"(?m)^([^\w\n]*{_FIELD})[ \u3000]+(?=[^\s:：|｜丨/\-—–~])(?![IiLl][ \t]*$)(?!{_FIELD}|(?i:venue|place|time|date|ticket|live|open|start|info)\b)(?=(?:[^\n:：]|(?<=\d)[:：](?=\d))*$)")
_FIELD_TRAD = re.compile(rf"(?m)^[^\w\n]*{_FIELD}(?=[ \t]*[:：])")
_TRAD_FIELD = str.maketrans("時間點場開陣價務會館動", "时间点场开阵价务会馆动")
_DOOR_SIGN = re.compile(rf"(?i)(?:(?<=票)|({_DOOR}(?:时间|時間|time)?))[ \t]*[▶►➤➜➡→⇒»≫丨]\ufe0f?[ \t]*(?=(?(1)\d{{1,2}}[:：]\d\d|[¥￥]?\d{{2,4}}(?![\d.:：月/])))")

_DOOR_BOX = re.compile(rf"(?i)【[ \t]*({_DOOR}(?:时间|時間|time)?)[ \t]*】[ \t]*[:：]?[ \t]*(?=\d{{1,2}}[:：]\d\d)")


def _fields(s: str) -> str:
    """「时间▶2026.12.31」「地点——某某」「【票价】88」「日期｜1月2日」「地址 某某路」「演 出 时 间:」：标签后面跟什么都当冒号。"""
    s = _DOOR_BOX.sub(r"\1 ", s)
    s = _FIELD_WIDE.sub(lambda m: m[1] + x if re.fullmatch(_FIELD, x := re.sub(r"\s", "", m[2])) else m[0], s)
    s = _FIELD_GAP.sub(r"\1:", _FIELD_SIGN.sub(r"\1:", _FIELD_BOX.sub(r"\1\2:", s)))
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动|活動)?(?:日期|时间|時間|日程)[ \t]*[:：][ \t]*20[23]\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?![\d/])", r"\1.\2.\3", s)  # 「日期:20270102」
    return _DOOR_SIGN.sub(lambda m: (m[1] or "") + ":", _FIELD_TRAD.sub(lambda m: m[0].translate(_TRAD_FIELD), s))


_BARE_SPAN = r"(?m)^([^\w\n]*[0-2]?\d:[0-5]\d)[ \t]+([0-2]?\d:[0-5]\d)[ \t]+(?=@|[^\W\d])"


_NUMBER_ROW = r"(?m)^([^\w\n]*)\d{1,2}[ \t]*\(([^()\n]{2,30})\)[ \t]*(?=\d{1,2}:\d{2}[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2}[ \t]*$)"


_SALE_BELOW = re.compile(r"(?m)(?<![\d./])((?:20\d\d ?[./年] ?)?\d{1,2} ?[./月] ?\d{1,2}日?[ \t]*(?:\([^()\n]{1,4}\))?[ \t]*[0-2]?\d:[0-5]\d)[^\w\n]*\n[^\w\n]*((?:秀动|大麦|猫眼|预售票?|门票|正式|准时|统一|同步|线上)*(?:开票|开售|开抢|开启售票|开始售票))(?=[^\w\n]*$)")


@functools.lru_cache(4096)  # 同一条帖子要给十几处看，每处都先整理一遍
def normalize(s: str) -> str:
    s = short_day(close_up(tighten(_fields(s))))
    if len(re.findall("[點會時開場進價門當優劵參團體辦賣預舉賓陣於為與]", s)) > 3:  # 有几个繁体字才算，别去动日文名
        s = re.sub(r"(开场|开演)\s*/\s*(?=\d{1,2}:\d{2})", r"\1 ", _OLD_WORD.sub(lambda m: _OLD[m[0]], s))  # 「上半部开场 / 11:45」
    s = s.replace("\u200b", "").replace("\ufeff", "").replace("\xa0", " ").replace("\u3000", " ").replace("ℹ", "✳")  # ℹ️ 是图标，Python 却当它是字母
    s = _LABEL.sub(r"\1:", s.replace("\r\n", "\n").replace("：", ":").replace("｜", "|"))
    s = re.sub(r"『([^『』\n]*[「【][^『』\n]*)』", lambda m: "『" + re.sub(r"[ \t]*[【】][ \t]*", " ", re.sub("「([^「」]*)」", "“\\1”", m[1])).strip() + "』", s)  # 「『【某某 FES 2026】「某某周年庆典」』」：外面那层才是整个演出名
    s = re.sub(r"(?m)(?<=\S)[ \t]*【[ \t]*(%s)[ \t]*】(?=[^\w\n]*$)" % "|".join(_PINYIN), r" \1", s, flags=re.I)  # 「某某日×某某 【 Guangzhou 】」：括号里只是城市
    s = re.sub(r"(?i)\b(open|start)[ \t]*[▶►➤➡→]+\ufe0f?[ \t]*(?=\d)", r"\1 ", s)  # 「OPEN▶13:45 / START:14:00」
    s = re.sub(r"[丨│┃︱]", "|", s).replace("〖", "【").replace("〗", "】").replace("岀", "出")  # 「岀演嘉宾」是异体字
    # 数学粗体/全角字母数字（𝗗𝗔𝗬𝟭、ＯＰＥＮ）转回普通字符，其余字符保持原样
    s = "".join(
        unicodedata.normalize("NFKC", c) if "\U0001d400" <= c <= "\U0001d7ff" or "！" <= c <= "～" else c
        for c in s
    )
    s = re.sub(r"(?<=\d:\d\d)([ \t]*)[〜∼](?=[ \t]*\d{1,2}:\d\d)", r"\1~", s)  # 「14:30〜14:50|某某团」
    s = re.sub(r"(?<!公)开[ \t]*[🎫🎟]", "开票", s)  # 「晚上22:00开🎫」
    s = _FACES.sub(" ", s.replace("[蛋糕]", "🎂")) if "[" in s else s
    s = re.sub(r"(?i)(\bday ?\d)\ufe0f?\u20e3(?=\d)", r"\1 ", s)  # 「DAY1️⃣2026年5月3日」
    s = _FRILLS.sub(" ", re.sub("[\u20d0-\u20e2\u20e4-\u20ff]", "", s))  # 「๑⃙⃘」套在外面的圈；1️⃣ 的方框留着
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"(?m)^([^\w\n]*)(?:行程|场次|活动|演出) ?\d:(?=\d{1,2} ?(?:月 ?\d|[./] ?\d{1,2}(?![\d.:元])))", r"\1", s)  # 「行程1:12月31日」「场次2:12.06」：冒号前面是第几场，不是 1 点 12 分
    s = re.sub(r"(?i)(?<![a-z])(day ?\d):(?=\d{1,2} ?(?:月 ?\d|[./] ?\d{1,2}(?![\d.:元])))", r"\1 ", s)  # 「DAY1:11月28日」：不是 1 点 11 分
    s = re.sub(r"(?im)^([^\w\n]*)(?:地[点址][ \t]*)?(?:(?:live|event|stage|show)[ \t]*)?(venue|place|location)[ \t]*(?:[:|]?[ \t]*(?=$)|[:|][ \t]*|[ \t](?=[\u4e00-\u9fff]))", r"\1\2:", s)  # 「📍 LIVE VENUE」下一行才是地方；「LIVE VENUE|某某剧场」
    s = re.sub(r"(?im)^([^\w\n]*)(?:the )?next(?: ?(?:stage|live|show))?[^\w\n]*(?=(?:20)?\d\d ?[./年] ?\d{1,2} ?[./月] ?\d|\d{1,2} ?(?:月 ?\d|[./] ?\d{1,2}(?![\d.:元])))", r"\1", s)  # 「Next Stage:1.3 武汉 in 元气幻界」「THE NEXT 1.1武汉」
    s = re.sub(r"(?m)^([^\w\n]*20[23]\d) (?=(?:0?[1-9]|1[0-2]) ?[./] ?(?:0?[1-9]|[12]\d|3[01])(?![\d.:/%元]))", r"\1.", s)  # 「——2026 12.31 in杭州——」
    s = re.sub(r"(?<!\d)(20\d\d)\s?[·・•]\s?(\d{1,2})\s?[·・•]\s?(\d{1,2})(?!\d)", r"\1.\2.\3", s)  # 「2026·12·26」
    s = re.sub(r"\b(open|start)(?:ing)?(?:[ \t]*time)?[ \t]*[:|][ \t]*([01]\d|2[0-3])([0-5]\d)(?![\d:.])", r"\1:\2:\3", s, flags=re.I)  # 「OPENING TIME:1900」
    s = re.sub(r"\b(open|start)[ \t]*[-–—][ \t]*(?=(?:[01]?\d|2[0-3]):[0-5]\d)", r"\1 ", s, flags=re.I)  # 「OPEN-11:00」
    s = re.sub(r"(?<![\d.])(1[3-9]|2[0-3])\.([0-5]\d)[ \t]*[-~–—][ \t]*(1[3-9]|2[0-3])\.([0-5]\d)(?![\d.])", r"\1:\2-\3:\4", s)  # 「20.00-20.30」：不可能是月日
    s = re.sub(r"((?:开场|入场|进场|检票|开演)(?:时间)?[ \t]*[:|][ \t]*)([01]\d|2[0-3])([0-5]\d)(?!\d|[ \t]*[.:/年月\-])", r"\1\2:\3", s)  # 「开场时间:1520」
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动|公演)?(?:时间|時間)[^\w\n]*)([01]\d|2[0-3])([0-5]\d)[ \t]*[-~–—至到][ \t]*([01]\d|2[0-6])([0-5]\d)(?![\d.:/年月])", r"\1\2:\3-\4:\5", s)  # 「时间 1900~2130」
    s = re.sub(r"[¥￥]?(?<![\d.])(\d{1,4}(?:\.\d{1,2})?)[ \t]*(?:CNY|RMB)(?![a-z])", r"¥\1", s, flags=re.I)
    s = re.sub(r"(?<!\d)(?<!\d:)(0?[1-9]|1\d):([0-5]\d)[ \t]*([ap])\.?m\b(?!\w)", lambda m: f"{int(m[1]) + 12 * (m[3] in 'pP' and int(m[1]) < 12)}:{m[2]}", s, flags=re.I)  # 「08:30Pm」
    s = re.sub(r"(?<![\d.])(?<!\d:)([01]?\d|2[0-3])[ \t]?:[ \t]+([0-5]\d)(?![\d:.])(?=[^\w\n]*(?:\n|$|[-~–—]|开始|起))", r"\1:\2", s)  # 「20: 30」「15 : 00开始」
    s = re.sub(r"(?<!\d)(1[0-2]|0?[1-9])月(\d{1,2})[ \t]+(\d{1,2})(?=[号日])", lambda m: f"{m[1]}月{m[2]}日/{m[3]}" if 0 < int(m[3]) - int(m[2]) < 4 else m[0], s)  # 「2月16 17号」
    s = re.sub(r"(?<=[日号)\s:])(1\d|2[0-3]|9)[ \t]*[-~–—至到][ \t]*(1\d|2[0-4])点(?![\d半])", lambda m: f"{m[1]}:00-{m[2]}:00" if int(m[1]) < int(m[2]) else m[0], s)  # 「11月14日14-18点」
    s = re.sub(r"(周年(?:纪念)?|生[诞誕]祭?|生日|毕业)[ \t]*OM(?![A-Za-z\d])", r"\1ONEMAN", s)  # 「某某一周年OM」：专场
    # 「下午14点30分」「晚上7点半」→ 14:30、19:30
    s = re.sub(r"(上午|中午|下午|傍晚|晚上?)?\s?(?<!\d)(\d{1,2})点(?:(\d{2})分?|(半)|整|(?=[\s,，。/~\-开入进检]|$))", _clock, s)
    s = re.sub(r"(?<!\d)([01]?\d|2[0-3])时([0-5]\d)分(?!钟)", r"\1:\2", s)  # 「开始:14时10分」
    s = re.sub(r"(下午|傍晚|晚上?)[ \t]?(?<!\d)(0?[1-9]|1[01])\s?:\s?(\d{2})(?!\d)", lambda m: f"{m[1]} {int(m[2]) + 12}:{m[3]}", s)  # 「晚上7:30」→ 19:30
    # 「2 0 2 6 . 1 2 . 2 9」这种拆开写的日期合回去
    s = _spell_dates(re.sub(r"2 0 2 \d(?: ?[./年] ?\d(?: \d)?)+", lambda m: m[0].replace(" ", ""), s))
    s = re.sub(r"(?<=[开演场束始止]:)[ \t]*【[ \t]*(\d{1,2}:\d{2})[ \t]*】", r"\1", s)  # 「开场:【12:00】|结束:【16:00】」
    s = re.sub(r"(?m)^[ \t]*[-–][ \t]*(?=(?:20)?\d\d[./年-]\d{1,2}[./月-]\d|\d{1,2}(?:[./]|月)\d)", "", s)  # 「-2027/1/1」：行首的短横线是项目符号
    s = re.sub(r"[,，;；、 \t]*报名(?:出演|参演|演出)?(?:请|可|方式|咨询)?[ \t:]*(?:私信|私聊|私我|联系|扫码|dm(?![a-z]))[^\s,，。!！]*", "", s, flags=re.I)  # 「1.1主催某某商场地偶拼,报名私信」：前面是演出的日子
    if len(re.findall(rf"(?m)[^\W_][ \t|]+{_FROM_TO}[ \t]*$", s)) > 2:  # 一行一个「某某团|16:00-16:20」，里面漏了竖线的「某某团19:40-20:00」
        s = re.sub(rf"(?m)(?<=[^\W\d_])(?<![间时時])(?={_FROM_TO}[ \t]*$)", " ", s)
    if len(re.findall(_BARE_SLOT, s)) > 2:  # 「1400-1415 某某团」一行一个
        s = re.sub(_BARE_SLOT, r"\1:\2-\3:\4 ", s)
    if len(re.findall(_NUMBER_ROW, s)) > 2:  # 「1(某某团) 16:30-16:45」：前面是第几个上台，团名在括号里
        s = re.sub(_NUMBER_ROW, r"\1\2 ", s)
    s = re.sub(r"地偶拼(?=[\s,，。!！]|$)", "地偶拼盘", s)
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?(?:时间|日期|地[点址]|场地|票价|[入开]场|开演))[ \t]*[\u2600-\u27bf\U0001F300-\U0001FAFF\ufe0f]+[ \t]*:", r"\1:", s)  # 「地点🧭:某某商场」
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?)(地點|時間|會場)(?=[ \t]*:)", lambda m: m[1] + _OLD[m[2]], s)  # 只有小标题是繁体字
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动|公演)?)(?:会场|会場|(?<=活动)场所)(?=[ \t]*:[ \t]*[^\s:])", r"\1地点", s)  # 「🏤会场:某区某路 某某5号馆」
    s = re.sub(r"(?m)^([^\w\n]*)(?!偶像)[\u4e00-\u9fff]{0,2}坐标(?:定位)?[ \t]*:[ \t]*(?=[^\s:])", r"\1地点:", s)  # 「梦境坐标:某某冰室」
    s = re.sub(r"(?mi)^([^\w\n]*(?:演出|活动)?(?:地[点址]|场地)[ \t]*:[ \t]*)\(in[. \t]*([\u4e00-\u9fff]{2,4})\)[ \t]*(?=\S)", r"\1\2·", s)  # 「📍演出地点:(in.某市)某某公社」
    s = re.sub(r"(?m)^([^\w\n]*?)[—–-]+[ \t]*((?:演出|活动|出席|参演|公演)?(?:时间|日期|地[点址]|场地|票价|人员|成员|团体|服装|曲目))[ \t]*[—–-]+[ \t]*:", r"\1\2:", s)  # 「—地点—:某某中心」
    s = re.sub(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)0(?=[ \t]*[&/\n])", r"\1:\2", s)  # 「18:400」手滑多打了一个 0
    s = re.sub(r"\A\s*(?:地下偶像相关|starlink偶像计划)[ \t]*\n(?=[^\n]*\w)", "", s)  # 发在话题里自带的一行
    s = re.sub(r"(?m)^([^\w\n]*)[\[【][ \t]*((?:演出|活动|公演)?(?:时间|日期|地[点址]|场地|票价))[ \t]*[\]】][ \t]*:", r"\1\2:", s)  # 「[活动时间]:」
    s = re.sub(r"(?m)^([^\w\n]*[\u4e00-\u9fff]{0,4}(?:时间|日期|地[点址]|场地|票价|时段))[ \t]*[∞➤▶►➡→»✦⇒]+\ufe0f?[ \t]*(?=\S)", r"\1:", s)  # 「行动地点∞某市 某某现场」
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?时间)[ \t]*[&和及/+][ \t]*地[点址][ \t]*[】\]:]+[ \t]*((?:20\d\d[年./-])?\d{1,2}[月./-]\d{1,2}日?(?:[ \t]*\([^)\n]*\))?(?:[ \t]*\d{1,2}:\d{2})?)[ \t]+([^\W\d][^\n:]{3,40})$", r"\1:\2\n地点:\3", s)  # 「【演出时间&地点】2025年11月8日 某某剧院」
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?(?:地址|地点|时间|票价|阵容))[ \t]+[Il丨][ \t]*$", r"\1:", s)  # 「演出地址 I」，下面一行才是内容
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?时间[ \t]*[&和及/+][ \t]*地[点址][^\w\n]*\n(?:[^\w\n]*(?:20\d\d|\d{1,2})[年./月][^\n]*\n){1,4})[^\w\n]*(?=[^\W\d][^\n:]{3,40}(?:\n|$))", r"\1地点:", s)  # 「时间&地点」下面先是日期，再是场地
    s = re.sub(r"(?m)^([^\w\n]*)<([\u4e00-\u9fff]{2,6})>[ \t]*(?=\S)", r"\1\2:", s)  # 「<开场时间>13:30」
    s = re.sub(r"(?<=[日号)\s])((?:0?[89]|1\d|2[0-3]))[ \t]*[-~–—][ \t]*(?=(?:1\d|2[0-3]):[0-5]\d(?!\d))", r"\1:00-", s)  # 「6月14 - 15日13- 22:00」
    s = re.sub(r"(?m)(?:^|[ \t])抽奖详情[ \t]*(?:[\u4e00-\u9fff]{2,3}·[^\n@/、|]{2,30})?$", "", s)  # 微博给抽奖帖自动加在末尾的链接
    s = re.sub(rf"(?m)^[^\w\n]*(\S[^\n]{{3,50}}?)[ \t]+(20\d\d)[./](\d{{1,2}})[./](\d{{1,2}})[ \t]+(\d\d:\d\d)[ \t]*-[ \t]*\3[./]\4[ \t]+(\d\d:\d\d)[ \t]+((?:{'|'.join(CITIES)})市?[ \t]+[^\s#][^\n#]{{1,30}}?)[ \t]*$",
               r"【\1】\n时间:\2.\3.\4 \5-\6\n地点:\7", s)  # 从 B 站分享的演出：「某某拼盘 2023.12.17 13:00 - 12.17 19:00 沈阳市 某某场馆」
    s = re.sub(r"(?m)^([^\w\n]*(?:0[1-9]|1[0-2])[./]?(?:0[1-9]|[12]\d|3[01]))[ \t]*[-–—][ \t]*(?![「『【])([^\n/「」:：@]{2,40})\n(?=[^\n:：@]*\S[ \t]+//)", r"\1 - 「\2」\n", s)  # 「1205 - █▅▃ALPHA▃▅█」：没有括号的也一样
    s = re.sub(r"(?m)^([^\w\n]*)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])[ \t]*[-–—][ \t]*(?=[「『【])", r"\1\2.\3 ", re.sub(r"(?m)^([^\w\n]*(?:0[1-9]|1[0-2])[./](?:0[1-9]|[12]\d|3[01]))[ \t]*[-–—][ \t]*(?=[「『【])", r"\1 ", s))  # 「0605 - 「某某Fes 前夜祭」」
    s = re.sub(r"(?m)^([^\w\n]*\d{2}\.\d{2} [「『【][^」』】\n]+[」』】][^\w\n]*\n)((?:(?:[^\n:：@]|(?<=[A-Za-z]):(?=[A-Za-z]))*\S[ \t]+//[ \t]*(?:[^\n:：@]|(?<=[A-Za-z]):(?=[A-Za-z]))*\n)+[^\n:：@]*)", lambda m: f"{m[1]}出演团体:\n" + re.sub(r"[ \t]*//[ \t]*\n?", "\n", m[2]), s)  # 下面「甲(SH) // 乙 //」一家一家用两道斜线隔开
    s = re.sub(r"(?m)^[^\w\n]*[\U0001F550-\U0001F567⏰⏱⌚🕰][^\w\n]*((\d{1,2}):(\d\d)[ \t]*[-~–—至到]+[ \t]*(\d{1,2}):(\d\d))[^\w\n]*$", lambda m: f"活动时间:{m[1]}" if (int(m[4]) - int(m[2])) * 60 + int(m[5]) - int(m[3]) >= 120 else m[0], s)  # 「⏰14:00~20:00」单独一行：整场从几点到几点
    s = re.sub(r"(?:完[ \t]+全[ \t]+)?[无無][ \t]+料(?![\w])", lambda m: "完全无料" if "全" in m[0] else "无料", s)  # 「【 完 全 无 料 】」
    s = re.sub(r"(?m)^[^\n]*\d日[^\n]{0,6}的?票款[^\n]*$", "", s)  # 「12月7日周日和12月8日周一的票款,会自动退回」：不是那两天有演出
    s = re.sub(r"\b(open|start)[ \t]*\([ \t]*(?:入场|入場|开场|開場|进场|检票|开演|開演)[ \t]*\)[ \t]*[:|]?[ \t]*(?=\d{1,2}:\d\d)", r"\1:", s, flags=re.I)  # 「Open(入场) :18:50 Start(开演) :19:00」
    s = re.sub(r"(?m)^([^\w\n]{0,3}?[📍📌🏟🏠🗓📅📆⏰🕐-🕧]\ufe0f?)[ \t]*\|[ \t]*(?=[^\s|])", r"\1 ", s)  # 「🏟️|某某会展中心」「⏰|14:30-15:00」：图标后面隔着一竖
    s = re.sub(r"(?mi)^([^\w\n]*)(?:addr?|adress|位址)\.?[ \t]*:[ \t]*(?=[^\s:])", r"\1地址:", s)  # 「📍ADDR:某市·某某商业中心 5F」
    s = re.sub(r"(?m)^[^\w\n]*【(?:宣传片|预告片|宣传视频|pv)】(?:[ \t]*#[^\s#]+)*[ \t]*$\n?", "", s, flags=re.I)  # 「【宣传片】#share #某某」下一行才是演出名
    s = re.sub(r"(?m)^([^\w\n]*)(秀动|猫眼|大麦|微店|票务)[ \t]*[:|]?[ \t]*((?:20\d\d[年./])?\d{1,2}[月./]\d{1,2}日?(?:[ \t]*\([^)\n]{1,4}\))?[ \t]*\d{1,2}:\d\d)[^\w\n]*$", r"\1开票时间:\3 \2", s)  # 「🛒 秀动 3月2日 20:00」：几点在哪开票
    s = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?(?:场地|地[点址]|会场))[ \t]*/[ \t]*(?=[^\s/])", r"\1:", s)  # 「📍 场地 / 某现场(某街1号)」
    s = re.sub(rf"(?m)^[^\w\n@]*@[ \t]+([^\s@#][^\n@#]{{1,29}}?)[ \t]*\n[ \t]*(?=(?:[\u4e00-\u9fff]{{2,8}}[省市]|(?:{'|'.join(CITIES)}))[^\n]*[区县路街道号层楼])([^\n]{{6,60}}?)[ \t]*$", r"地点:\1(\2)", s)  # 「@ 某某 Bar」下一行「某省某市/某区某路」
    s = re.sub(r"(?<=[^\s\d:])[ \t]*[¥￥][ \t]*:[ \t]*(?=\d{1,4}(?!\d))", ":", s)  # 「前売り￥:49.9/当日￥:59.9」
    s = re.sub(r"(?m)^([^\w\n]*)(?:紧急|突发|临时)开催[ \t]*[‖|:!！]+[ \t]*(?=\S)", r"\1", s)  # 「紧急开催‖某某一周年特别Live」
    if len(re.findall(_BARE_SPAN, s)) > 2:  # 「13:10 13:30 甲团」：排期里两个钟点只隔着空格
        s = re.sub(_BARE_SPAN, r"\1-\2 ", s)
    s = re.sub(r"(\d:[0-5]\d[ \t]*(?:正式|准时)?)(?:开启|开始|开放)(?:线上)?[售购抢]票", r"\1开票", s)  # 「20:00开启售票」不是 20:00 开演
    s = _SALE_BELOW.sub(r"\1 \2", s)  # 「⏰1月3日 20:00」下一行「🎫秀动开票」
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def extract_links(raw: str) -> list[str]:
    """取出正文里的外链。微博会包一层 sinaurl 跳转，这里解开。"""
    found = re.findall(r"href=[\"']([^\"']+)[\"']", raw or "") + re.findall(r"https?://[^\s<>\"'，。）)】]+", raw or "")
    out: list[str] = []
    for u in found:
        u = html_lib.unescape(u)
        p = urlparse(u)
        if "sinaurl" in p.path:
            u = unquote((parse_qs(p.query).get("u") or [""])[0]) or u
            p = urlparse(u)
        host = p.netloc.lower()
        if p.scheme not in ("http", "https") or not host:
            continue
        if re.search(r"(^|\.)(weibo\.(cn|com)|sinaimg\.cn|sinajs\.cn)$", host) and shop_url(u) != "微博购":
            continue
        if u not in out:
            out.append(u)
    return out


# ---------------------------------------------------------------- 日期与时间

_DATE = re.compile(
    r"(?:(?<![\d./\-])(?<!\d:)|(?<=[日号\d][/\-])(?=20\d\d\s*[./\-年]|\d{1,2}\s*月)|(?<=\d\.\d\d[/\-])(?=\d{1,2}\.\d)|(?<=\d\.\d[/\-])(?=\d{1,2}\.\d))(?:"
    r"(?P<y>20\d\d|2\d)\s*[./\-年]\s*(?P<m>\d{1,2})\s*[./\-月]\s*(?P<d>\d{1,2})\s*[日号]?"
    r"|(?P<m2>\d{1,2})\s*月\s*(?P<d2>\d{1,2})\s*[日号]?"
    r"|(?P<m3>\d{1,2}) ?[./] ?(?P<d3>\d{1,2})"
    r")(?!\d|[:%]|/(?!20\d\d\s*[./\-年]|\d{1,2}(?:\s*月|\.\d|[日号]?(?![\d./])))|\.\d|\s*[元倍折万k]|月\d)"  # 「1. 8月23日」前面的「1.」是第几条
)
_TIME = r"(\d{1,2})\s*:\s*(\d{2})"
_SALE_WORD = r"(?:开票|开售|开抢|发售|起售|上票|开(?:启|放)(?:线[上下]|现场)?(?:售|购)票|开启预售|预售开启|预售开始|售票开始|(?:预售|售票|销售|放出|上线)时间)"
_NOT_EVENT_DATE = re.compile(_SALE_WORD + r"|截止|截至|抽奖|开奖|报名|投稿|发货|通贩|预约时间|售卖|贩售|贩卖|申请|持续[至到]|最终[于在]|\d\s*(?:在?(?:秀动|微店|微博购|猫眼|大麦|线上|平台|小程序)(?:上|平台)?)?[上下]架|抽\s*[\d一二两三四五六七八九十]+\s*[位名个人][^\n,，。]{0,8}(?:入场|门票)\s*(?=2)|小时(?:之?后|前)不?限")


_MORE_DAYS = re.compile(r"[日号]?\s*(?:\([^)\n]{1,8}\)\s*)?[-~–—&+/、和至到]\s*(?:20\d\d\s*[./年-]\s*(?=\d{1,2}\s*[月./-]))?(?:(\d{1,2})\s*[月./]\s*)?(\d{1,2})\s*[日号]?(?![\d:.%/]|\s*[元点月场名张位团组人个折])")
_DUE = re.compile(r"\s*[日号]?\s*(?:\([^)\n]{1,8}\)\s*)?(?:(?:凌晨|早上?|[上中下]午|中|傍晚|晚上?)\s*)?(?:\d{1,2}(?::\d{2}|点半?)\s*)?(?:之|以)?前(?![夜排台往后奏置売卖售贩票半场方面卫])")  # 「12.27 24:00前联系客服」是截止时间
_CLOCKED = r"[日号]?\s*(?:\([^)\n]{1,8}\)\s*)?(?:(?:凌晨|早上?|[上中下]午|中|傍晚|晚上?)\s*)?(?:\d{1,2}(?::\d{2}|点半?)\s*)?"  # 日子后面跟着的「晚上」「中午 12:00」
_WINDOW = re.compile(r"[日号]?\s*(?:\([^)\n]{1,8}\)\s*)?(\d{1,2}):\d{2}\s*[-~–—至到]+\s*")


def _more_days(line: str, end: int, d: dt.date) -> list[dt.date]:
    """「12.26-27」「1月2日&3日」后面省写的日子。隔得远的不是连着几天的演出。"""
    out = []
    while m := _MORE_DAYS.match(line, end):
        try:
            last = dt.date(d.year + (int(m[1] or d.month) < d.month), int(m[1] or d.month), int(m[2]))
        except ValueError:
            break
        if not 0 < (last - d).days <= 3:
            break
        run = re.search(r"[-~–—至到]", re.sub(r"\([^)\n]*\)", "", m[0]))  # 「1日-3日」是连着三天；「1日、3日」只有写着的那两天
        out += [d + dt.timedelta(days=i) for i in range(1, (last - d).days + 1)] if run else [last]
        d, end = last, m.end()
    return out


def _near(month: int, day: int, ref: dt.date) -> dt.date | None:
    """没写年份：12 月说的「1/2」是明年，1 月初说的「12/31」是刚过去的那天，12 月说的「9/5」也是已经过去的。"""
    for y in (ref.year - 1, ref.year, ref.year + 1):
        try:
            if (d := dt.date(y, month, day)) >= ref - dt.timedelta(days=150):
                return d
        except ValueError:
            pass
    return None


def _mk_date(m: re.Match, ref: dt.date) -> dt.date | None:
    y = m.group("y")
    month = int(m.group("m") or m.group("m2") or m.group("m3"))
    day = int(m.group("d") or m.group("d2") or m.group("d3"))
    try:
        if y:
            return dt.date(int(y) if len(y) == 4 else 2000 + int(y), month, day)
    except ValueError:
        return None
    return _near(month, day, ref)


_DAY = r"(?:((?:20)?2\d)\s*[年./-]\s*)?(\d{1,2})\s*[月./-]\s*(\d{1,2})(?!\d|:)\s*[日号]?"
_SHIFT = re.compile(rf"(?:原定|原本?|由|从|将)[^\n。;!\d]{{0,8}}{_DAY}(?P<x>[^\n。;!]{{0,60}}?)(?:延期|改期|调整|变更|推迟|顺延|提前|改)(?:举[办行]|演出)?(?:至|到|为|在)[^\n。;!\d]{{0,4}}{_DAY}")


def moved_days(text: str, ref: dt.date) -> list[tuple[str, str]]:
    """「原定1月16日的演出延期至1月17日」→ [(原来那天, 新的那天)]。说开票、特典改时间的不算。"""
    out = []
    for m in _SHIFT.finditer(normalize(text)):
        a, b = (dt.date(int(y) % 100 + 2000, int(mo), int(d)) if y and 1 <= int(mo) <= 12 and 1 <= int(d) <= 28 else _near(int(mo), int(d), ref) for y, mo, d in (m.group(1, 2, 3), m.group(5, 6, 7)))
        if a and b and a != b and not re.search(r"开票|售票|发售|预售|贩售|预约|抽奖|特典|截止|出演|登场", m.string[max(0, m.start() - 8): m.start()] + m["x"]):
            out.append((a.isoformat(), b.isoformat()))
    return out


_NEW_DAY = re.compile(rf"(?P<x>[^\n。;!]{{0,60}}?)(?:延期|改期|推迟|顺延|延后|调整|变更|改)(?:举[办行]|演出)?(?:至|到|为|在)[^\n。;!\d]{{0,4}}{_DAY}")


def new_days(text: str, ref: dt.date) -> set[str]:
    """「某某派对因场地原因延期至1月24日」→ 新的那天；原来是哪天没写。说开票、特典改时间的不算。"""
    return {d.isoformat() for m in _NEW_DAY.finditer(normalize(text)) if not re.search(r"开票|售票|发售|预售|贩售|预约|抽奖|特典|截止|出演|登场|票价|[电团]切|发货", m["x"])
            and (d := _near(int(m[3]), int(m[4]), ref) if not m[2] else dt.date(int(m[2]) % 100 + 2000, int(m[3]), int(m[4])) if 1 <= int(m[3]) <= 12 and 1 <= int(m[4]) <= 28 else None)}


_PERK_HEAD = re.compile(r"^\W*(?:特典会?|物[贩販]|[平终終前后後]特)(?:时间|期间|日期|安排)?\W*$")


_ON_SALE = re.compile(r"[^\w\n]*(?:20\d\d[./年-])?\d{1,2}[./月]\d{1,2}日?[ \t]*(?:\([^)\n]{1,4}\))?[ \t]*\d{1,2}:\d{2}[ \t]*(?:[~～起】\]][^\w\n]*)")  # 「【12.26 20:00~】」
_TICKET_ROW = re.compile(r"^[^\w\n]*[^\n:,，。¥￥]{0,12}(?:票|VIP)[^\n¥￥\d]{0,6}[¥￥]?\d{2,4}(?!\d|[:.月])", re.I)


def find_event_dates(text: str, ref: dt.date) -> list[tuple[int, dt.date]]:
    """返回 [(所在位置, 日期)]，跳过开票日、抽奖截止日这类非演出日期。"""
    out = []
    pos, label, listed = 0, "", False
    for line in text.split("\n"):
        skip, under = -1, False
        if re.fullmatch(r"\W*(20\d\d)[./年-](\d{1,2})[./月-](\d{1,2})日?\s*[-~–—至到]+\s*(?!\1)20\d\d[./年-]\2[./月-]\3日?\W*", line):
            line = " " * len(line)  # 「2025.7.20-2026.7.20」：几周年
        for m in _DATE.finditer(line):
            if m.start() == skip:
                continue
            if (w := _WINDOW.match(line, m.end())) and (to := _DATE.match(line, w.end()) or re.match(r"\d{1,2}[./]\d{1,2}\s*\d{1,2}:\d{2}", line[w.end():]) and _DATE.match(" " * w.end() + line[w.end():], w.end())):  # 「12.23 15:00—12.25 20:00」是活动期限
                a, b = _mk_date(m, ref), _mk_date(to, ref)
                skip = to.start()
                late = re.match(r"\s*(?:\([^)\n]{1,8}\)\s*)?(?:凌晨\s*)?0?[0-8]:", line[to.end():])
                if a and b and b > a and not ((b - a).days == 1 and int(w[1]) >= 12 and late):  # 跨年夜「22:00-次日 5:00」还是演出
                    continue
            if re.search(r"(?:去|前)年(?:的|\W)?\s*$", line[: m.start()]):
                continue  # 「去年11月14日,我在北京邂逅了…」
            if re.search(r"仅\s*$", line[: m.start()]) or re.match(_CLOCKED + r"(?:(?:手动|自动|准时)*开(?=\s*$|[)）】」』\],，。!])|[将会再手]?抽[取出选]?\s*(?:\d|[一二两三四五六七八九十]|[本该此]场|送|粉丝|幸运|\S{0,8}(?:团切|特典券|拍立得|[三五]寸|门票|\*\s*\d)))", line[m.end():]) \
                    or re.search(r"抽.{0,40}$", line[: m.start()]) and re.match(_CLOCKED + r"(?:随机数?|摇号)?\s*(?:开(?![演场始唱])|公布|揭晓|截)", line[m.end():]):
                continue  # 「(仅1.2日)」是某一组的出演日，「抽1位…12月21日晚上开」「12月21日抽2人」「1月4日抽本场5寸团切*1」是开奖
            if re.search(r"(?:详情|信息|情报|名单|阵容|安排)[^\n,，。\d]{0,6}[于在]\W*$", line[: m.start()]) and re.match(_CLOCKED + r"(?:正式)?(?:公布|公开|揭晓|解禁|发布)", line[m.end():]):
                continue  # 「具体详情将于7月12日 正式公布」
            if _DUE.match(line, m.end()) or re.match(r"\s*[日号]?\s*(?:\([^)\n]{1,8}\)\s*)?\d{1,2}(?:\s*:\s*\d{2}|[時时点]\d{0,2}分?)\s*(?:結束|结束|截止|[为為]止|停止)", line[m.end():]):  # 「预约於12月28日18時結束」
                continue
            if re.search(r"(?:福利|优惠|买\W*\d+\W*送|活动价|特价|折扣|打折)[^\n]{0,24}(?:延期|延长|持续|有效)[至到]\W*$", line[: m.start()]):
                continue  # 「福利延期:买5送1,延期至2025.11.11」
            if re.search(r"票[^\n,，。]{0,10}$", line[: m.start()]) and re.match(_CLOCKED + r"(?:准时|正式|统一)?(?:放出|上线|发布)", line[m.end():].replace("(", " ").replace(")", " ")):
                continue  # 「早鸟票11月25日20:00放出」「门票将于11月25日 20:00上线」
            if re.fullmatch(r"\W*(?:特典会?|物[贩販]|[平终終]特)(?:时间|期间|日期|安排)?\W*", line[: m.start()]) and (at := _mk_date(m, ref)) and {at, at - dt.timedelta(days=1)} & {x for _, x in out}:
                continue  # 「特典会时间:2027.01.01 24:00-2:00(凌晨)」：演出是哪天前面写过了
            if len(label) <= 14 and re.search(r"(?:售卖|贩[售卖]|申请|报名|开票|预售|售票|抽奖|开奖|截止)(?:(?:时间|期间|日期)(?:\s*[&/及和与]\s*(?:方式|平台|渠道|链接))?)?\W*$", label) and re.fullmatch(r"\W*(?:\d{1,2}[日号]\W*|[^\W\d]{0,8}票\W*)?", line[: m.start()]):
                under = True
                continue  # 「预售时间」单独一行，日期写在下一行；「开票时间:」下面「19日:2026/12/10 19:00」一天一行、「优先票|2026.12.30 19:00」一种票一行的，几行都是
            if _ON_SALE.fullmatch(line) and _TICKET_ROW.search(label):
                continue  # 「优先票 ¥388」下面一行「【12.26 20:00~】」：这种票几时开卖
            if _PERK_HEAD.match(label) and not re.search(r"\w", line[: m.start()]) and _mk_date(m, ref) in {x for _, x in out}:
                under = True
                continue  # 「特典时间:」下面「12.18 23:10-24:30」：那天的演出前面写过了，这是特典会几点
            if re.search(r"(?:今天|今日|现在|即日|日)起?[至到]\s*$", line[: m.start()]) and re.match(r"[日号]?\s*(?:\([^)\n]{1,4}\)\s*)?(?:期间)?(?:内|前)?[,，]?\s*(?:发布|转发|分享|带话题|购票|购买|下单|关注)", line[m.end():]):
                continue  # 「今天起到5月29日发布微博带话题…可享免费啤酒」
            if re.match(r"\s*(?:[^\s\d]{0,6}?的?)生日快乐", line[m.end():]):
                continue  # 「祝莫莫10月12日生日快乐以及10月11日生日sp顺利举办」：前一个是生日，不是演出
            around = line[max(0, m.start() - 14): m.end() + 16]
            if re.search(r"(?:福利|奖励|奖品|权益)[^\n]{0,24}$", line[: m.start()]) and re.search(r"兑现|发放|揭晓", line[m.end():]):
                continue  # 「所有排名福利,统一在6月7日本场活动正式兑现」
            if re.search(r"[可能于]在?\s*$", line[: m.start()]) and "领取" in line[m.end():]:
                continue  # 「凭本场记录可在1.1的活动领取…」
            if re.search(r"[凭憑]\s*$", line[: m.start()]) or re.match(r"[日号]?\s*(?:当[日天]的?\s*)?(?:切(?![片糕])|[^\W\d_]{0,6}票(?:根)?\s*(?:同样|也[可能享]))", line[m.end():]):
                continue  # 「凭12.31切可免费入场」「12.31 VIP票同样享有1.1优先入场」：说的是另一天的票
            if _NOT_EVENT_DATE.search(around) or re.search(r"(?:售卖|贩售|销售|申请|报名|开票|预售|售票|上架|下架)(?:(?:时间|期间)?\s*:|时间|期间)", line[: m.start()]) or re.fullmatch(r"\W*(?:开启|开放)(?:时间)?\s*:\s*", line[: m.start()]) and re.match(_CLOCKED + r"起\W*$", line[m.end():]):
                continue  # 后面一样是「开启时间:6月15日 20:00起」：周边、权益包哪天开卖
            if m.group("m3") and not _short_date_ok(line, m):
                continue
            d = _mk_date(m, ref)
            if d and d <= ref and _SIGNED.search(label) and not re.search(r"\w", line[: m.start()] + line[m.end():]) and not re.search(r"\w", re.sub(r"[#@]\S+", "", text[pos + len(line):])):
                continue  # 「甲团运营组」下面单独一行「2026年12月18日」是落款
            if d:
                out += [(pos + m.start(), x) for x in [d, *_more_days(line, m.end(), d)]]
        pos += len(line) + 1
        label, listed = (label, True) if under else (line.strip(), False) if line.strip() else ("" if listed else label, False)
    if here := {d for p, d in out for a in [text.rfind("\n", 0, p) + 1] if re.match(r"[^\w\n]*(?:出席|到场)(?:日期|时间)[ \t]*:", text[a:p])}:
        out = [x for x in out if x[1] in here]  # 漫展开两天，写明了「出席日期:4月4日」
    elif re.search(r"共\s*[2-7二两三四五六七]\s*天", text) and len({d for _, d in out}) > 1 and len(here := {d for p, d in out for a in [text.rfind("\n", 0, p) + 1] if re.match(r"[^\w\n]*(?:演出|出演|舞台|登台)(?:日期|时间)[ \t]*:", text[a:p]) and re.search(r"\d:\d\d", text[p:].split("\n")[0])}) == 1:
        out = [x for x in out if x[1] in here]  # 「演出时间:10月16日13:30-16:00」，下面是漫展自己的「10月16日-18日(共3天)」
    lone = [] if out else [m for m in _VOL_DATE.finditer(text) if not _NOT_EVENT_DATE.search(m[0])] or [*_UP_DATE.finditer(text)]
    if len(lone) == 1 and (d := _near(int(lone[0][1]), int(lone[0][2]), ref)):
        out = [(lone[0].start(1), d)]
    return out


_SIGNED = re.compile(r"^[^:,，。!?]{0,24}(?:运营[组部]?|事[务務]所|工作室|委员会|制作组|企划|staff|official|官方)\W*$", re.I)
_UP_DATE = re.compile(r"(?m)^\W*(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])日?的?(?:演出|活动|公演|拼盘)(?:的?(?:门票|票务))?\W{0,2}(?:现已|已经|已|正式)?(?:上票|开票|开售|上架)")  # 「10.3演出已上票」，全文没写别的日期时才认
_VOL_DATE = re.compile(r"^[^\n]*\bvol\.? ?\d+[ \t]+(\d{1,2})[./](\d{1,2})[ \t]*$", re.I | re.M)  # 「Kuria 同窗会 Vol.2 12.26」，全文只有这一个日期时才认


def _short_date_ok(line: str, m: re.Match) -> bool:
    """「1/2」「4.5」太容易误判，只在像日期的上下文里才认。"""
    before, after = line[: m.start()], line[m.end():]
    if not re.search(r"\w", before) and re.match(r"\s*(?:主催|主办)(?!方)", after):  # 「12.6主催杭州地偶女拼」
        return True
    if re.match(r"\s*(?:[(（\[]?\s*(?:周(?!年)|星期|(?<=[(（\[])[一二三四五六日月火水木金土](?=[)）\]])|mon|tue|wed|thu|fri|sat|sun))", after, re.I):  # 「12/19(土)」
        return True
    if re.search(r"(?:日期|时间|date|day\s*\d?|[🗓📅📆⌚⏰🕐-🕧]\ufe0f?)\s*[:|]?\s*$", before, re.I):
        return True
    if not re.search(r"\w", before) and re.match(r"[,，]\s*\S", after) and _SHOW.search(after):  # 「3.14,某某主题公演开催」
        return True
    if not re.search(r"\w", before) and re.match("(?:%s)[\u4e00-\u9fff]{2}" % "|".join(CITIES), after) and int(m["m3"]) <= 12:
        return True  # 「2.14重庆封箱,六组舞台已就位」
    if not re.search(r"\w", before) and int(m["m3"]) <= 12 and "/" not in m[0] and not re.search(r"[【「『《(]", before) and re.fullmatch(r"\s*(?!の)[^\W\d][^\n:。,，、/]{0,20}?(?:生日|生[诞誕]|毕业|周年)\s*(?:sp|公演|专场|派对|祭)\W*", after, re.I):
        return True  # 「🦚1.24莫莫Momo生日sp」单独一行
    if re.search(r"[」』】》]\s*$", before) and re.match(r"\s*(?:%s)市?[站场](?!\w)" % "|".join(CITIES), after):
        return True  # 「某某 One Man Live」1.1珠海站
    if not re.search(r"\w", before) and re.match(r"(?:参演|出演|演出)(?:团体|阵容|名单|嘉宾)", after):
        return True  # 「12.18参演团体:甲 / 乙」「12.19参演团体:…」一天一行
    if not re.search(r"[\w\u4e00-\u9fff]", before) and (not after.strip() or after[0] in " |)）】" or re.match(r"[^\w\s.,、/~\-]{1,3}[ \t]*\d{1,2}[ \t]*:[ \t]*\d{2}", after)):
        return True
    return False


def _hm(h: str, m: str) -> str | None:
    return f"{int(h):02d}:{m}" if int(h) < 30 and int(m) < 60 else None


_PAIR_AFTER = re.compile(_TIME + r"[ \t]*[】)]?[ \t]*[(:\[]?[ \t]*(?:观众)?(?:开始|准时)?(?:入场|进场|检票|开场|open)[)\]]?[ \t]*[/|,、~\-]*[ \t]*\n?[ \t]*" + _TIME + r"(?:[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2})?"
                         + r"[ \t]*[】)]?[ \t]*[(:\[]?[ \t]*(?:活动|演出|公演)?(?:正式)?(?:开演|开场|开始|start)", re.I)


_NOT_SHOW_TIME = re.compile(r"特典|终特|平特|见面|会面|合影|合照|[售贩卖]|开票|上架|下架|开[奖抽启]|抽奖|电切|团切|截[止至队]|发货|销售|招募|应援|投票|报名|预约|领取|排队|集合|直播|更新|公开(?!排练)|解禁|发布|投放|物料|上台|仅[^\n]{0,4}日|投稿|\d[ \t]*开[ \t]*(?:\)|$)")
_DAY_TIME = re.compile(r"(?m)^(?:(?P<label>[^\w\n]*[\u4e00-\u9fff]{2,4}时间[^\w\n]*\n)[^\w\n]*|(?P<said>[^\w\n]*(?:演出|活动|公演|举办)?(?:时间|日期)[ \t]*:[^\d\n:]{0,12})|[^\w\n]*)"
                       r"(?:20\d\d(?:\W{1,2}|年))?\d{1,2}[./月]\d{1,2}日?[ \t]*(?:[-~–—至到&][ \t]*(?:\d{1,2}[./月])?\d{1,2}(?:日|(?=[ \t(]))[ \t]*)?(?:(?:周|星期)[一二三四五六日天][ \t]*)?(?:\([^)\n]{1,10}\))?(?:[ \t]*(?:周|星期)[一二三四五六日天])?[^\w\n]{0,3}" + _TIME)


_PAIR_UNDER = re.compile(r"(?:入场|进场|检票|开场|open)[^\w\n]{1,8}(?:开场|开演|开始|start)[^\w\n]*\n[^\w\n]*" + _TIME + r"[^\w\n:]{1,8}" + _TIME, re.I)  # 「入场💗开场」下面一行「13:00💗13:30」
_PAIR_INSIDE = re.compile(_TIME + r"[ \t]*(?:(?:正式|准时)?(?:开演|开始|开场)[!~。,]*[ \t]*)?\([ \t]*" + _TIME + r"[ \t]*(?:开始)?(?:入场|进场|检票|开场)[ \t]*\)")  # 「12:00(11:45入场)」


_LET_IN = re.compile(r"(?m)^[^\w\n]*(?:(?:活动|演出)?时间[ \t]*:?[^\w\n]*)?" + _TIME + r"(?:[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2})?[ \t]*】?[ \t]*:?[ \t]*(?:观众|检票|开始|准时)*(?:入场|进场|检票|open(?![a-z]))([^\n]*)\n*([^\n]*)", re.I)


def _flow(text: str) -> tuple[str, str] | None:
    """时间写在前面的流程：「18:30入场/18:40有奖竞猜/19:00开演/20:30特典会」；「12:45 观众进场」下面一行「13:00-13:20 甲团」。(开场, 开演)"""
    if row := re.search(r"(?m)^[^\w\n]*" + _TIME + r"[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d{2})[ \t]+[^\d\n]{0,8}(?:入场|进场|检票)[^\w\n]*\n[^\w\n]*(?=\3[ \t]*[-~–—])" + _TIME + r"[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2}[ \t]+[^\d\n]{0,12}(?:演出|公演|舞台)", text):
        return _hm(row[1], row[2]), _hm(row[4], row[5])  # 「12:30-12:40 观众入场」下一行「12:40-14:10 A组演出」
    if not (m := _LET_IN.search(text)):
        return None
    s = re.search(_TIME + r"(?:[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2})?[ \t]*(?:正式|准时)?(?:开演|开场|开始|演出|公演|start(?![a-z]))", m[3], re.I) or not re.search(r"\d:\d", m[3]) and re.match(r"[^\w\n]*" + _TIME + r"(?!\d)(?![^\n]*(?:特典|[平终]特|入场|进场))", m[4])
    return (_hm(m[1], m[2]), _hm(s[1], s[2])) if s and 0 < int(s[1]) * 60 + int(s[2]) - int(m[1]) * 60 - int(m[2]) <= 180 else None


def _lone_row(text: str) -> re.Match | None:
    """整帖只写了一个时段、就在「20:00-20:30 甲团」这一行里的那一行。(时, 分, 时, 分, 名字)"""
    m = re.search(r"(?m)^[ \t]*" + _TIME + r"[ \t]*[-~–—]+[ \t]*" + _TIME + r"[ \t]+([^\W\d][^\n:,，。!！?？]{1,24}?)[ \t]*$", text)
    return m if m and len(re.findall(_TIME, text)) == 2 and not re.search(r"特典|[平终前后]特|物[贩販]|签售|入场|检票|抽|开票|舞|彩排", m[5]) else None


_BIT = re.compile(r"\W*(?:(?P<on>(?:正式|正常|偶像)?(?:演出|公演|舞台|live))|(?P<fore>前特)|(?P<late>[后後终終]特|终演后?的?特典会?)|(?P<perk>平特|(?:平行)?特典会?))(?![\w:])", re.I)


def _bits(text: str, whole: bool = False) -> list[tuple[int, int, str, str]]:
    """「20:00-21:15 前特 某某咖啡内」「21:30-22:30 演出」「22:45-24:30 后特」，一行一段 → [(几点, 到几点, 哪一段, 在哪)]。"""
    rows = []
    for x in text.split("\n"):
        if (m := re.match(r"[^\w\n]*" + _SPAN.pattern, x)) and (k := _BIT.match(x, m.end())):
            a = int(m[1]) * 60 + int(m[2])
            rows.append((a, a + (int(m[3]) * 60 + int(m[4]) - a) % 1440, k.lastgroup, x[k.end():].strip(" \t:|/-—")))
    on = [r for r in rows if r[2] == "on"]
    return rows if len(on) == 1 < len(rows) and (whole or on[0][1] - on[0][0] > 45) else []  # 团体自己上台的二十分钟不算


_STARTS_ON = re.compile(r"(?i)(?:(?<![a-z\d])st(?:art)?|开演|开始)(?:时间|[ \t]*time)?[ \t]*:?[ \t]*(?:20\d\d[./年-])?(1[0-2]|0?[1-9])[./月-](3[01]|[12]\d|0?[1-9])日?[ \t]+0[0-5]:\d\d")


_MOVED_TO = r"(?:现|统一|已|将)*(?:推迟|延后|延迟|提前|调整|更改|变更|更正|改)(?:至|到|为|成)"


def find_times(text: str, whole: bool = False) -> tuple[str | None, str | None]:
    text = re.sub(rf"(?i)(?:由|从|原)?(?<!\d)(?<!\d:)\d{{1,2}}:\d{{2}}[ \t]*(入场|开场|开演)?[ \t]*{_MOVED_TO}[ \t]*(?=\d{{1,2}}:\d{{2}})", "", text)  # 「开演时间由13:00调整为13:30」
    text = re.sub(r"(?i)((?:开场|开演|(?<![a-z])start)(?:时间)?[ \t]*:?[ \t]*)(\d{1,2}):(\d{2})[ \t]*(?:→|➜|➡\ufe0f?|->|=>)[ \t]*(?=(\d{1,2}):(\d{2}))", lambda m: m[1] if abs(int(m[4]) * 60 + int(m[5]) - int(m[2]) * 60 - int(m[3])) <= 120 else m[0], text)  # 「开演:13:00→13:30」
    text = re.sub(r"(?<!\d)(?<!\d:)\d{1,2}:\d{2}[ \t]*(入场|开场|开演)[ \t]*(?:→|➜|➡\ufe0f?|->|=>)[ \t]*(?=\d{1,2}:\d{2}[ \t]*\1)", "", text)  # 「13:00开演 → 13:30开演」
    text = re.sub(r"(?i)(?<![a-z])entry(?=[ \t]*:?[ \t]*\d{1,2}:\d{2})", "OPEN", re.sub(r"(?i)((?<![a-z])open[ \t]*:?[ \t]*\d{1,2}:\d{2})(?=start)", r"\1 ", text))  # 「ENTRY 12:25 START 12:30」「Open14:35Start14:45」
    text = re.sub(r"((?:入场|进场|检票|开场|开演|演出)时间[ \t]*:[ \t]*)(?:20\d\d[./年-])?\d{1,2}[./月-]\d{1,2}日?[ \t]+(?=\d{1,2}:\d\d)", r"\1", text)  # 「入场时间:2026.4.12 13:40」
    text = re.sub(r"(?i)((?<![a-z\d])(?:open|start|op|st)(?:[ \t]*time)?[ \t]*:?[ \t]*)(?:20\d\d[./年-])?(?:1[0-2]|0?[1-9])[./月-](?:3[01]|[12]\d|0?[1-9])日?[ \t]+(?=\d{1,2}:\d\d)", r"\1", text)  # 「OPEN 01.09 23:30 / START 01.10 00:00」：零点开演
    text = re.sub(r"(?:[上中下]午|傍晚|晚上?)[ \t]*(?=\d{1,2}[ \t]*:[ \t]*\d{2})", " ", text)  # 「入场时间:下午 14:30」：normalize 已经换成 24 小时的了
    if (o := re.search(r"open[ \t]*time\W{0,4}" + _TIME, text, re.I)) and (s := re.match(r"\s*\W{0,4}live[ \t]*time\W{0,4}" + _TIME, text[o.end():], re.I)):  # 「【Open time】13:00」下一行「【Live time】13:10」
        return _hm(o[1], o[2]), _hm(s[1], s[2])
    text = re.sub(r"【((?:开场|入场|进场|检票|开演)(?:时间)?)】[ \t]*:?[ \t]*(?=\d)", r"\1:", text)  # 「【开场】14:00」下一行「【开演】14:30」
    text = re.sub(r"(?<!\d)(?<!\d:)([01]\d|2[0-3])([0-5]\d)(?=[ \t]*(?:open|start)(?![a-z]))", r"\1:\2", text.replace("開場", "开场").replace("開演", "开演"), flags=re.I)  # 「1830 OPEN 1900 START」
    text = re.sub(r"(?m)^[^\n:]{0,8}(?:特典会?|物[贩販])[^\n\d:]{0,6}\n[^\w\n]*(?:时间|时段)[ \t]*:[^\n]*", "", text)  # 「1、终演后特典」下面一行「时间:16:30~20:30」
    if (o := re.search(_TIME + r"[ \t]*(?:开场|入场|进场)(?=[ \t]*[/|,，、])", text)) and (s := re.match(r"[^\n]{0,40}?[/|,，、][ \t]*" + _TIME + r"[ \t]*(?:正式)?本番", text[o.end():])):  # 「12:50 开场 / 13:00 金曲暖场 / 13:20 本番表演」
        return _hm(o[1], o[2]), _hm(s[1], s[2])
    if pair := _flow(text):
        return pair
    if pair := _PAIR_AFTER.search(text):  # 「18:30开场 19:00开演」，时间写在前面
        return _hm(pair[1], pair[2]), _hm(pair[3], pair[4])
    if (pair := _PAIR_UNDER.search(text) or _PAIR_INSIDE.search(text)) and 0 < (gap := (int(pair[3]) - int(pair[1])) * 60 + int(pair[4]) - int(pair[2])) * (1 if pair.re is _PAIR_UNDER else -1) <= 180:
        return (_hm(pair[1], pair[2]), _hm(pair[3], pair[4]))[::1 if gap > 0 else -1]
    both = re.search(r"(?:(?<![a-z\d])op(?:en)?|开场|入场|进场|检票)(?:时间)?\s*[/&|]\s*(?:st(?:art)?|开演|开场|开始)(?:时间)?\s*[:|]?\s*" + _TIME + r"\s*[/&|\-~]\s*" + _TIME, text, re.I)
    if both and (int(both[3]) * 60 + int(both[4]) - int(both[1]) * 60 - int(both[2])) % 1440 <= 180:  # 「开场/开演 13:30-20:00」是起止
        return _hm(both[1], both[2]), _hm(both[3], both[4])
    o = re.search(r"(?:(?<![a-z\d])op(?:en)?|开场|入场|进场|检票)(?:时间|\s*time)?\s*[:|/]?\s*" + _TIME, text, re.I)
    s = re.search(_TIME + r"[ \t]*(?:正式|准时)?(?:演出|公演|活动)(?:正式|准时)?开始", text) or re.search(r"(?:(?<![a-z\d])st(?:art|rat|ar(?=[ \t]*:?[ \t]*\d))?|开演|开始|(?:演出|live[ \t]*)时间段?|演出时段|live[ \t]*演出)(?:时间?|\s*time)?\s*[:|/]?\s*" + _TIME, text, re.I)
    if s and not whole and s[0].startswith("演出时") and (w := re.search(r"活动时间[ \t:]*" + _TIME + r"[ \t]*[-~–—至到]+[ \t]*" + _TIME, text)) and (int(w[3]) - int(w[1])) * 60 + int(w[4]) - int(w[2]) >= 180 and int(w[1]) * 60 + int(w[2]) < int(s[1]) * 60 + int(s[2]) < int(w[3]) * 60 + int(w[4]):
        s = w  # 「活动时间 15:00-21:00」下一行「演出时间 19:00-20:00」：后面这段是她们自己上台
    if s and re.search("演出时|live", s[0], re.I) and (end := re.match(r"\s*[-~–—]+\s*" + _TIME, text[s.end():])) \
            and 0 < (int(end[1]) - int(s[1])) * 60 + int(end[2]) - int(s[2]) <= (20 if whole else 45):
        s = None  # 「演出时间:15:30-15:50」是团体自己上台的二十分钟，不是整场的开演时间。whole：主催写的，就是整场
    if not s and o and re.match(r"入场|进场|检票", o[0]):  # 「进场 15:30 开场 16:00」，这里的开场就是开演
        s = re.search(r"开场(?:时间)?\s*[:|/]?\s*" + _TIME, text[o.end():])
    if not s and (on := [r[0] for r in _bits(text, whole) if r[2] == "on"]):
        return _hm(o[1], o[2]) if o else None, f"{on[0] // 60:02d}:{on[0] % 60:02d}"
    if not o and not s:  # 「【19:50】:入场」
        o = re.search(_TIME + r"\s*】?\s*:?\s*(?:入场|进场|开场|open\b)", text, re.I)
        s = re.search(_TIME + r"[ \t]*(?:(?:正式|准时)?开演|start\b(?![ \t]+[a-z]))", text, re.I) or re.search(r"^\W*(?:(?:活动|演出|派对|公演|当日|开演)*时间)?(?:[^\w\n]|\d{1,2}[./月]\d{1,2}日?(?=\W))*" + _TIME + r"[ \t]*(?:准时)?开始(?!售|抢|预|接|报|贩)", text, re.M)
    if o and not s:  # 「开场 12:00 演出 12:30」
        s = re.match(r"[ \t,，/|]*(?:演出|公演)[ \t]*:?[ \t]*" + _TIME, text[o.end():])
    if o and not s and (s := re.search(r"(?m)^[^\w\n]*(?:演出|公演|表演)[ \t]*:?[ \t]*" + _TIME + r"(?:\s*[-~–—]+\s*" + _TIME + ")?", text[o.end():])) and s[3] and not whole and 0 < (int(s[3]) - int(s[1])) * 60 + int(s[4]) - int(s[2]) <= 45:
        s = None  # 「入场:13:40」下一行「演出:14:00-18:00」
    if o and not s and "开场" in o[0]:  # 只写了「14:15开场」，就是开演
        o, s = (early if (early := re.search(r"(?:入场|进场|检票)(?:时间)?\s*[:|/]?\s*" + _TIME, text)) and _hm(early[1], early[2]) < _hm(o[1], o[2]) else None), o  # 「开场时间:13:30」下一行「入场时间:12:50」
    if not o and not s:  # 「TIME :13:30 - 21:00」「⏰ 活动时间 12:00-19:00」
        s = re.search(r"(?:^|\n|(?:\d日|[./]\d{1,2})[ \t]*(?:\([^)\n]{1,6}\))?[ \t]+)[^\w\n]*(?:(?:time|时间)\s*[:|]|活[动動][时時][间間]\s*[:|]?)\s*" + _TIME + r"\s*(?:[-~–—]+|[至到])\s*" + _TIME, text, re.I)
        if s and not whole and 0 < (int(s[3]) - int(s[1])) * 60 + int(s[4]) - int(s[2]) <= 45:
            s = None
    if not o and not s and (s := re.search(r"(?m)^[^\w\n]*日期[ \t:]+\S[^\n]*\n[^\w\n]*时间[ \t]+" + _TIME + r"\s*[-~–—至到]+\s*" + _TIME, text)) and not whole and 0 < (int(s[3]) - int(s[1])) * 60 + int(s[4]) - int(s[2]) <= 45:  # 「日期 2026年12月31日」下一行「时间 19:00-21:30」
        s = None
    if not o and not s:  # 「将与@甲团Alpha 一同于19:00为大家献上演出」
        s = re.search(r"于[ \t]*" + _TIME + r"[ \t]*(?:准时)?(?:为(?:大家|各位))?(?:献上|带来|进行|开始)[^\n,，。:]{0,6}(?:演出|公演|表演)", text)
    if not o and not s:  # 「18:00-19:00地偶演出」
        s = re.search(_TIME + r"\s*[-~–—]+\s*" + _TIME + r"[ \t]*(?:地下偶像|地偶|偶像)(?:演出|公演|live)", text, re.I) \
            or re.search(r"(?:(?:地下偶像|地偶|偶像)(?:舞台|演出|公演|live)|(?:出演|演出)[ \t]*[&和及+][ \t]*特典会?时间)[^\w\n]{0,4}" + _TIME + r"\s*[-~–—]+\s*" + _TIME, text, re.I)  # 「地下偶像舞台❕15:30-18:00」「出演&特典会时间 14:00 - 19:00」
        if s and 0 < (int(s[3]) - int(s[1])) * 60 + int(s[4]) - int(s[2]) <= 45:
            s = None
    if not o and not s and (whole or find_prices(text) or is_free(text) or re.search(r"(?m)^[^\w\n]*日期[ \t]*:[^\n]*\n[^\w\n]*时间[ \t]*:", text)):  # 「时间:14:00」单独一行，写着票价的
        s = re.search(r"(?m)^(?:[^\w\n]*(?:票务|票价|门票)[ \t]*:[ \t]*\w{2,8})?[^\w\n]*(?:演出|活动|公演|开演)?时间[ \t]*[:|][ \t]*" + _TIME + r"(?:[ \t]*[ap]m)?(?![ \t]*[-~–—至到/|])[^\w\n]*$", text, re.I)
    if whole and not o and not s:  # 整帖只有一行「20:00-20:30 甲团」：一家撑一场的小公演
        s = _lone_row(text)
    if not o and not s:  # 「📍世界树剧场 17:00」
        s = next((m for m in re.finditer(r"(?m)^[^\w\n]*[📍🚩][^\w\n]*([^\n:]{2,30}?)[ \t]+" + _TIME + r"[^\w\n]*$", text) if _hall(m[1])), None)
        s = s and re.search(_TIME, s[0])
    if not o and not s:  # 「🎸狂欢时间🎸」下面一行「🥁12.27 16:00」，各家的小标题不一样
        s = next((m for m in _DAY_TIME.finditer(text) if not _NOT_SHOW_TIME.search(text[max(0, text.rfind("\n", 0, max(0, m.start() - 1))):m.end()] + re.split(r"\n|[/|](?=[^\d\n]*特典)", text[m.end():])[0])
                  and (whole or m["label"] or m["said"]) and not ((end := re.match(r"\s*[-~–—至到]+\s*" + _TIME, text[m.end():])) and 0 < (int(end[1]) - int(m[3])) * 60 + int(end[2]) - int(m[4]) <= 45)), None)
        if s and (two := re.match(r"\s*/\s*" + _TIME, text[s.end():])) and 0 < (int(two[1]) - int(s[3])) * 60 + int(two[2]) - int(s[4]) <= 120:  # 「18:30/19:00」
            return _hm(s[3], s[4]), _hm(two[1], two[2])
        return None, _hm(s[3], s[4]) if s and not re.match(r"\s*(?:[-~–—]+|[至到])\s*(?:20\d\d\W)?\d{1,2}[./月]\d", text[s.end():]) else None  # 「12/16 12:27~12/17 12:27」是活动期限
    return (_hm(o[1], o[2]) if o else None), (_hm(s[1], s[2]) if s else None)


_SPAN = re.compile(_TIME + r"\s*(?:-+|[~–—至到]+)\s*(?:次日|凌晨)?\s*" + _TIME)
_AFTER = re.compile(r"特典|畅饮|[平终終前后後]特(?!别)|物[贩販]|见面|合影|签[售名]|[电团]切|拍摄|售|入场|检票|礼包|\bmeet\b|bonus", re.I)  # 这些时段不是在演
_LAST = r"(?:终特|终[演场]后?[ \t]*(?:的)?特典?会?|终[演场]后特典?会?)"  # 终演后特典


_PERKS = re.compile(r"特典|[平终終前后後]特(?!别)|物[贩販]|见面会|合影|签售|\bmeet\b|\bbonus\b", re.I)


def _perks(text: str) -> list[tuple[int, int]]:
    """写明是特典会的时段：(几点开始, 多久)，都是分钟。"""
    out = []
    text = re.sub(rf"(?m)^([^\w\n]*特典会?时间[^\w\n]*)\n[^\w\n]*(?={_TIME}[ \t]*[-~–—至到]+[ \t]*{_TIME}[^\w\n]*$)", r"\1 ", text)  # 「特典时间:」下面一行「18:25-20:30」
    for line in text.split("\n"):
        if re.search(r"特典券|[贩售]卖|贩售|预[售约]|电切|发售|开票|购票", line):
            continue
        for m in _SPAN.finditer(line):
            back, on = line[:m.start()], line[m.end():]
            back = back[max((x.end() for x in _SPAN.finditer(back)), default=0):]  # 「演出13:00~13:20特典会14:30~17:00」：只看紧挨着的那几个字
            if _PERKS.search(back) or not re.search(r"\w{2}", back) and _PERKS.search(on[:12]):
                a = int(m[1]) * 60 + int(m[2])
                out.append((a, (int(m[3]) * 60 + int(m[4]) - a) % 1440))
    return out


def find_perk(text: str, start: str | None, end: str | None = None) -> str | None:
    """特典会到几点：写了几段的，看最晚的一段。"""
    if not start:
        return None
    base, z = (int(t[:2]) * 60 + int(t[3:5]) for t in (start, end or start))
    late = max(((a - base) % 1440 + n for a, n in _perks(text) if 15 <= n <= 360 and (a - base) % 1440 <= 900), default=0)
    return f"{(base + late) // 60:02d}:{(base + late) % 60:02d}" if (z - base) % 1440 + 10 < late <= 1020 else None


_ENDING = re.compile(r"[^\w\n]*" + _SPAN.pattern + r"\W*(?:终演后|统一)的?(?:特典会?|[终後后]特)(?:时间)?\s*(?:[(]([^()\n]{2,20})[)])?\W*")


def ending(text: str, start: str) -> list | None:
    """「15:30-16:00 生日票合影」「16:00-18:00 终演后特典会(夜猫)」：写明是终演后的，只有这一段。[几点, 到几点, 在哪]"""
    if len(ms := [m for x in text.split("\n") if (m := _ENDING.fullmatch(x))]) != 1:
        return None
    a, b = (int(ms[0][i]) * 60 + int(ms[0][i + 1]) for i in (1, 3))
    a += 1440 if a < int(start[:2]) * 60 + int(start[3:5]) else 0
    return [a, a + (b - a) % 1440, ms[0][5]]


def one_perk(text: str, start: str | None) -> list | None:
    """主办写着「特典时间:16:30-18:00 统一后特」，全文只有这一段：每个团都是这个时间。[几点, 到几点, 在哪]；提到平特、各团自己安排的不算。"""
    if start and (bits := _bits(text)) and len(late := [r for r in bits if r[2] == "late"]) == 1 and not any(r[2] == "perk" for r in bits):  # 前特、演出、后特一行一段：后特是统一的，前特也带上
        fore = [r for r in bits if r[2] == "fore"]
        return [*late[0][:2], late[0][3] or None, *([[*fore[0][:2], fore[0][3] or None]] if len(fore) == 1 else [])]
    if not start or re.search(r"[平前]特(?!别)|平行|随时|自由特典|各团|自行", text):
        return None
    if end := ending(text, start):
        return end
    spans = {(a, a + n) for a, n in _perks(text)} or {(int(m[1]) * 60 + int(m[2]), None) for m in re.finditer(r"(?m)^[^\w\n]*(?:统一|全员)?(?:特典会?|[终後后]特)(?:时间|开始(?:时间)?)?\W{0,3}(?:(?:20\d\d\W)?\d{1,2}[./月]\d{1,2}日?\W*(?:(?:周|星期)\S\W*)?)?(\d{1,2}):(\d\d)(?!\s*[-~–—至到\d])", text)}
    if len(spans) != 1:
        return None
    a, b = spans.pop()
    late = 1440 if a < int(start[:2]) * 60 + int(start[3:5]) else 0
    at = re.search(r"(?m)^[^\w\n]*特典会?(?:地[点址]|场地|位置|区域)(?:[ \t]*:[ \t]*|[ \t]+)([^\n]{2,40}?)[ \t]*$", text)
    return [a + late, b and b + late, at and at[1]]


_SHOT = {"攝影": "摄影", "撮影": "摄影", "拍照": "摄影", "照相": "摄影", "攝像": "摄像", "錄像": "录像", "录影": "录像", "錄影": "录像", "錄音": "录音", "録画": "录像", "録音": "录音", "拍攝": "拍摄"}
_LENS = r"(?:摄影|攝影|撮影|摄像|攝像|录像|錄像|录影|錄影|录音|錄音|拍照|照相|拍摄|拍攝|录制|录屏|録画|録音)(?![区票师券集展棚日位机权]|设备|器材|作品|内容|素材|会(?!场))"
_LENSES = _LENS + r"(?:\s*(?:以?及|或者?|[、/和与&+])?\s*" + _LENS + ")*"
_BAN = r"(?:禁止|严禁|谢绝|不可以?(?!抗)|不得|不允许|不准|请勿|禁(?=摄影|撮影)|[🚫❌🈲]\ufe0f?(?=\s*" + _LENS + "))"
_LET = r"(?:(?<!未经)(?<!不)允许|(?<![不否许])可以?(?![能惜爱])|⭕\ufe0f?(?=\s*" + _LENS + "))"
_SOLE = r"(?:[仅只](?:限|能|可以?|允许))"
_CAM = re.compile(rf"(?P<sole>{_SOLE})|(?P<ban>{_BAN})|(?P<let>{_LET})|(?P<lens>{_LENSES})", re.I)
_SAYS = re.compile(r"\s*(?:行为)?\s*(?:均|一律|全程|全面)?\s*:?\s*(?:(?P<ban>禁止|不可|NG(?![a-z])|[🚫❌✕✖×🈲])|(?P<let>允许|许可|可(?![能惜爱])|OK(?![a-z])|自由|[⭕🆗]))", re.I)
_STAGE = re.compile(r"本场|演出|表演|公演|活动|观众|现场|全场|全程|本番|舞台|live|开场|会场|环节|(?<![a-z])(?:mc|part|encore)(?![a-z])|安可|第.首|最后", re.I)
_ASIDE = re.compile(r"切聊|切时|物贩|手合|合影|团切|拍立得|接单|电话|商品|周边|视频券|代切|第三视角|抽|投稿|上传|是否|能否|打卡|感谢(?!.{0,2}配合)|[?？]")


_SEE_OFF = re.compile(r"可摄影?的?[见見]送|[见見]送[会會]?(?:环节)?(?:可摄|(?:可以?|允许)(?:摄影|拍摄))")


def find_cam(text: str, day: str | None = None, ref: dt.date | None = None, host: bool = True) -> list[list]:
    """演出时能不能拍：[[能不能, 「仅开场至第一次MC环节可摄影」], …]。特典会上的规矩不算。
    一条写了好几天的：各天有各天的说法就用那天的；只写了一处的，主催的算每一天，团体的行程只算写着的那天。"""
    text, got, head, at = normalize(text), [], "", 0
    for line in text.split("\n"):
        if re.match(r"\W*(?:【[^】]*】|\S{2,12}(?:须知|规则|规定|守则|事项))\W*$", line):
            head = line
        line = re.sub(r"解禁摄影|摄影解禁|开放(?:摄影|拍摄|拍照)", "允许摄影", re.sub(r"可摄(?![影像])", "可摄影", line))
        line = re.sub(r"(?<=\S)禁摄(?![影像])", "禁止摄影", line) if re.search(_LENS, line) else line  # 「sp环节允许摄影,本番禁摄」
        for part in re.split(r"[。;；‼📢]|[!！](?!\s*[/、])", line):
            if _SEE_OFF.search(part):
                got.append((at, [1, "见送环节可摄影"]))
                continue
            if not re.search(_LENS + "|(?:摄影|拍摄|录像|摄像)(?:区|设备|器材)|禁摄", part) or _ASIDE.search(part) or re.search("特典|成员|切" if not _STAGE.search(part) else "特典", part + head) and not re.search(r"演出|公演|本场|本番|舞台|(?<![a-z])live", part, re.I):
                continue
            inside = [m for m in re.findall(r"\(([^()]{4,24})\)", part) if re.match(r"\W*(?:除.{1,12}外|全[程场])", m)]  # 一长行里括号带过的：「(除VVIP外禁止拍摄)」
            got += [(at, x) for x in [y for m in inside for y in _cams(m)] or _cams(part)]
        at += len(line) + 1
    days = find_event_dates(text, ref) if day and ref else []
    if len({d for _, d in days}) > 1:
        mine = [(max(((p, d) for p, d in days if p <= a), default=(0, None))[1], x) for a, x in got]
        if not host or len({d for d, _ in mine}) > 1:
            mine = [(d, x) for d, x in mine if d and d.isoformat() == day]
        got = mine
    out = []
    for _, x in got:
        if x not in out:
            out.append(x)
    return out[:4]


def relight(had: list[list], say: list[list]) -> list[list]:
    """官号临演前又补了一句「本番最后一首歌&sp环节可以摄影」：新说的写在前面，说同一段的旧话换掉，「本番环节禁止摄影」改成「本番其余环节」。"""
    seg = lambda s: re.sub(r"\s|环节|部分|期间", "", re.sub(r"special\s*part", "sp", re.split(r"(?:禁止|仅?可|仅限)", s)[0].lower()))
    new = "|".join(seg(x[1]) for x in say)
    if not say or any(not ok and seg(s) in ("", "全场", "全程") for ok, s in say):
        return say or had
    out = [*say]
    for ok, s in had:
        part = seg(s)
        if part and (part in map(lambda x: seg(x[1]), say) or part not in ("本番", "全场", "全程", "本场") and part in new):
            continue
        if not ok and any(o for o, _ in say) and (part in ("", "全场", "全程", "本场") or part == "本番" and "本番" in new):
            s = ("本番其余环节" if part == "本番" else "其余环节") + s[s.index("禁止"):] if "禁止" in s else s
        out.append([ok, s])
    return out[:4]


def _cams(s: str) -> list[list]:
    """一句话里说的几条。"""
    s = re.sub(r"[不无未]禁止?(?=摄影|拍摄|录像|录音|拍照|录制|摄像)", "允许", re.sub(r"[不无未]禁止?摄(?![影像])", "允许摄影", s))  # 「拍摄|全场不禁摄」
    s = re.sub(r"^\W*(?:拍摄|摄影)\s*[:|]\s*(?=\S*允许)", "", s)
    if m := re.search(r"[仅只](?:限|有)?(?:(?:购买|持有?|凭)[^,，()]{0,4}摄影票的?(?:观众|粉丝|老师)?(?:可以?|能|允许)(?:进入|前往|[于在])[^,，()]{0,6}|[^,，()]{0,6})(?:摄影|拍摄)区[内里]?(?:可以?|能|允许)?[^,，()]{0,3}(?:使用|架设|携带)[^,，()]{1,10}", s):
        return [[1, m[0].strip()]]  # 「仅购买摄影票观众可在二楼摄影区架设设备」「仅二楼摄影区可使用脚架」
    if m := re.search(r"[仅只](?:可|限|能|允许)([于在][^,，]{0,6}(?:摄影|拍摄)区[^,，()]{0,14})", s):
        return [[1, f"摄影票 {fee[1]}，可" + m[1].replace("进行", "").strip() if (fee := re.search(r"摄影票[^\w\n]*(\d{2,4})(?![\d:])", s[:m.start()])) else m[0].strip()]]
    if m := re.search(r"(?:禁止|严禁|不可|不得|请勿)(携带[^,，(]{0,12}(?:摄影|拍摄|录像|摄像)(?:设备|器材))", s):
        return [[0, "禁止" + m[1]]]
    if "禁摄" in s and not re.search(_LENS, s):
        return [[0, "禁止摄影"]]
    out, i, last = [], 0, 0
    while m := _CAM.search(s, i):
        i = m.end()
        if m["lens"]:  # 「Special Part 摄影允许」
            if not (v := _SAYS.match(s, i)):
                continue
            ok, how, shots, i = not v["ban"], "", m["lens"], v.end()
        else:  # 「全场禁止任何形式的摄影、录像」
            if not (v := re.compile(r"([^,，:：]{0,16}?)(" + _LENSES + ")").match(s, i)):
                continue
            how = re.sub(r"^(?:任何|一切|所有|各种|以|非官方|未经|进行|自由|自行|随意|的|形式|人员|允许|许可|授权|方式|全场|全程|\s)+|(?:进行|来|的|\s)+$", "", v[1])
            if how and not re.match("在|于|使用|用|手持|手机", how):
                if not m["ban"] or _CAM.search(how):
                    continue
                how = ""
            ok, shots, i = not m["ban"], v[2], v.end()
        pre = re.split(r"[,，]", s[last:m.start()])
        pre = pre[-2] if len(pre) > 1 and not re.search(r"\w", pre[-1]) and re.search(r"(?:期间|环节|时|中|段|部分)\s*$", pre[-2]) else pre[-1]
        pre = re.sub(r"^(?:[^\w“「『]|[①-⑳]|\d{1,2}[.、)])+", "", pre)
        pre = re.sub(r"^(?:本场|本次|此次|本(?!番))?(?:演出|活动|公演|live(?![a-z]))?(?:现场|期间|过程中|中(?!场))?(?:[^\w“「『])*", "", pre, flags=re.I)
        pre = re.sub(r"(?:均|都|一律|全面|将|请|(?:^|(?<=\W))(?:观众|粉丝)|[:：\s])+$", "", pre)
        sole, last = bool(m["sole"]) or pre.startswith("仅"), i
        if who := re.match(r"的(?:出演|演出|参演)?(?:团体|组合|艺人)(?:\s*[为有是]?\s*[:：]\s*(.+))?", s[i:]):  # 「禁止摄影的团体为: A / B」
            if not who[1] and not pre:
                continue
            pre, i = "、".join(x.strip() for x in re.split(r"\s*[/、]\s*", who[1]) if x.strip()) if who[1] else pre + "团体", len(s) if who[1] else i
        elif len(pre) > 30 or re.search(_BAN, pre) or not m["lens"] and ok and not _STAGE.search(s) and not pre or not (_STAGE.search(s) or re.search(r"区|前排|后排|手机|相机", s) or len(s.strip()) <= (20 if not ok else 12)):
            continue
        shots = "、".join(dict.fromkeys(_SHOT.get(x, x) for x in re.findall(_LENS, shots)))
        pre = re.sub(r"\s*[&+＋]\s*", "、", re.sub(r"(?i)(?<![A-Za-z])sp(?=[\u4e00-\u9fff])", "SP ", re.sub(r"(?i)(?<=[\u4e00-\u9fff])(?=sp[\u4e00-\u9fff])", " ", pre)))
        pre = re.sub(r"^(?:[今明后][天日晚](?:的?(?:演出|活动|公演))?的?)", "", pre)
        gap = " " if re.search(r"[A-Za-z0-9]$", pre) else ""
        note = re.match(r"\s*\(([^()]*(?:仅|限|除|区|手机|相机)[^()]*)\)", s[i:])
        out.append([int(ok), f"{pre}{gap}{'' if ok else '禁止'}{('仅限' if m['sole'].endswith('限') else '仅可') if m['sole'] else '可' if ok else ''}{how}{shots}" + (f"（{note[1]}）" if note and len(note[1]) <= 18 else "")])
    return out


_OPEN_ROW = re.compile(r"(?m)^[^\w\n]*\d{1,2}:\d{2}[ \t]*[-~–—]+[ \t]*[?？]{1,2}[ \t:]*(?=\S)")


def only_span(text: str, start: str | None) -> str | None:
    """整条帖子只写了一段「20:30-21:10」，又是从开演那一刻起的：到几点。"""
    spans = _SPAN.findall(normalize(text))
    return f"{int(spans[0][2]):02d}:{spans[0][3]}" if start and len(spans) == 1 and f"{int(spans[0][0]):02d}:{spans[0][1]}" == start < f"{int(spans[0][2]):02d}:{spans[0][3]}" else None


def find_end(text: str, start: str | None, whole: bool = False) -> str | None:
    """帖子里写明的散场时间：「END 18:00」「14:00-19:00」、排期表最后一组下台、终演后特典开始。start 是这一场的开场或开演；whole 是说写的是整场，不是自己上台那一段。"""
    if not start:
        return None
    base = int(start[:2]) * 60 + int(start[3:5])

    def since(h: str, m: str) -> int:  # 从开场算起多少分钟，过了零点接着数
        return (int(h) * 60 + int(m) - base) % 1440

    def told(n: int) -> str | None:
        return f"{(base + n) // 60:02d}:{(base + n) % 60:02d}" if 45 <= n <= 14 * 60 else None

    if re.search(r"start\W{0,4}\d{1,2}[:：]\d{2}\s*[-~～—–]+\s*[?？]", text, re.I):
        ends = [since(m[3], m[4]) for line in text.split("\n") for m in _SPAN.finditer(line) if not _AFTER.search(line)]
        return told(max(ends)) if len(ends) > 1 else None  # 「Start:19:00-??:??」：自己说了还不知道几点结束；下面排了流程的，到最后一项
    text = re.sub(_TIME + r"[ \t]*(?:提前)?结束(?:本场|当[日天])?的?(?:[平終终前后後]特|特典)", " ", text)  # 「@莫莫 于21:40结束特典」
    text = re.sub(r"特(?:典会?)?[^\n\d]{0,4}" + _TIME + r"[ \t]*结束", " ", text)  # 「某某特至17:30结束」说的是特典
    m = re.search(r"(?:(?<![a-z])end(?:\s*time)?|散场|终演|(?:演出|活动)结束|(?<!\w)结束(?=\s*:)|持续[至到])(?:时间)?\s*[:|/]?\s*" + _TIME, text, re.I) or re.search(_TIME + r"[ \t]*(?:散场|终演(?!后)|(?:演出|活动)?结束)", text)
    if m and (hit := told(since(m[1], m[2]))):
        return hit
    if (on := [r[1] for r in _bits(text, whole) if r[2] == "on"]) and (hit := told((on[0] - base) % 1440)):
        return hit
    text = re.sub(r"(?m)^[^\w\n]*(?:平行|终演后?|终场)?特典会?(?:时间段?|安排|时间表)?[^\w\n]*\n(?:(?:[^\w\n]*(?:地[点址]|位置|场地|参[与加演]团[体队])[^\n\d]*|[^\w\n]*)\n){0,4}(?:[^\n]*\d{1,2}:\d{2}[^\n]*(?:\n|$))+", "\n", text)  # 「平行特典时间段」下面一家一行
    if _OPEN_ROW.search(text) and len(_SPAN.findall(text)) > 1:
        return None  # 「16:30-16:50 甲团」「16:50- ?? SP环节」：最后一段到几点还不知道
    slots, stage = [], bool(re.search(r"偶像?(?:演出|公演|live)", text, re.I))
    for line in text.split("\n"):
        if stage and re.search(r"随机?宅?舞|宅舞", line):
            continue  # 「18:00-19:00地偶演出 19:00-21:00随机宅舞」：偶像的部分到七点
        if not (m := _SPAN.search(line)) or _AFTER.search(line[:m.start()]) or not _SPAN.search(line, m.end()) and _AFTER.search(line[m.end():]):
            continue
        a, n = since(m[1], m[2]), (int(m[3]) * 60 + int(m[4]) - int(m[1]) * 60 - int(m[2])) % 1440
        slots.append((a - 1440 if a >= 1380 else a, n))
    reach, k, long = 45, 0, False
    for a, n in sorted(slots):
        if a > reach + 30:  # 接不上的，是别的什么时间
            break
        reach, k, long = max(reach if k else 0, a + n), k + 1, long or a <= 20 and (n >= 75 or n >= 45 and whole and any(a + n - 5 <= (x - base) % 1440 <= a + n + 90 for x, _ in _perks(text)))  # 「18:00-19:00演出，19:00-21:00特典会」
    if long or k >= 3 and "全文" not in text[-8:]:
        return told(reach)
    if whole and (m := _lone_row(text)) and _hm(m[1], m[2]) == start:
        return _hm(m[3], m[4])
    m = re.search(_LAST + r"[^\n\d]{0,10}" + _TIME, text) or re.search(r"特典会?(?:时间)?\s*[:|]?\s*" + _TIME + r"\s*(?:-+|[~–—至到]+)\s*\d{1,2}\s*:\s*\d{2}\s*\(?" + _LAST, text)
    return told(since(m[1], m[2])) if m else None


_TICKET = r"(?<!摄影)票|VIP|🎫"


def only_goods(text: str) -> bool:
    """通篇卖的是拍立得、周边，没提门票。"""
    return any(w.upper() != "CD" for w in _GOODS_WORD.findall(text)) and not re.search(_TICKET + r"|秀动|showstart", text, re.I) and not _TICKET_WORD.search(text)


def _that_night(m: re.Match, ref: dt.datetime) -> str:
    """只写了几点、没写哪天的开票：还没到点，就是发帖那天；过了点的说不准，不写。"""
    return f"{ref.month}月{ref.day}日 " if (int(m[2]), int(m[3])) > (ref.hour, ref.minute) else ""


def _sale_piece(line: str) -> str:
    """「1月10日「某某派对」将于1月3日晚8点开票」：一行里写了几个日子，只看跟「开票」挨着的那一段。"""
    at = [m.start() for m in _DATE.finditer(line)]
    pieces = [(line[max(0, a - 14 if i else 0):a], line[a:b]) for i, (a, b) in enumerate(zip(at, [*at[1:], len(line)]))]
    hit = [x for head, x in pieces if re.search(r"\d{1,2}(?:[ \t]*:[ \t]*\d\d|[ \t]*点)", x) and (re.search(_SALE_WORD, x) or re.search(_SALE_WORD + r"(?:时间)?[^\w\n]{0,4}(?:为|是|定于|更改为|变更为|改为|推迟至|提前至)?[^\w\n]{0,3}$", head))]
    return hit[0] if len(at) > 1 and len(hit) == 1 else line


def find_sale_time(text: str, ref: dt.datetime, bare: bool = False) -> str | None:
    """开票时间 → 「2026-12-25T20:00」。只认同时写了钟点的。bare：没写哪天的「晚上22:00开票」，还没到点的就是发的那天。"""
    if only_goods(text):
        return None
    text = re.sub(r"(?m)^([^\w\n]*(?:购票|售票|开票)[ \t]*:[ \t]*)([01]?\d|2[0-3]):([0-5]\d)(?=[ \t]+(?:微店|微博|秀动|[vV]店|小程序))", lambda m: f"{m[1]}{_that_night(m, ref)}{m[2]}:{m[3]}开票", text)  # 「🔗 购票:22:30 微店」：就是发帖当天
    text = re.sub(r"(?m)^([^\w\n]*(?:售票|购票|票务|开票|门票)[^\n\d]{0,6}?(?:[今明][日天晚]|\d{1,2}[./月]\d{1,2}日?)[^\n\d]{0,4})([01]?\d|2[0-3])[.:]([0-5]\d)[ \t]*(?:正式|准时)?(?:开启|开始|开放)", r"\1\2:\3开票", text)  # 「售票 今晚19.00开启」
    text = re.sub(r"(票价[ \t]*:(?:[^\n]*\n){1,8}?[^\w\n]*)(?:销售|售卖|贩售)时间(?=[ \t]*:)", r"\1开票时间", text)  # 「票价:…」下面「销售时间:12月24日 20:00 - …」
    text = re.sub(r"(?mi)^([^\w\n]*(?:S*VIP|预售票?|早鸟票?)(?:[ \t]*[&/、和及+][ \t]*(?:S*VIP|预售票?|早鸟票?))*[ \t]*\d{1,2}[./月]\d{1,2}日?[ \t]*\d{1,2}:\d{2})[ \t]*开(?=\W|$)", r"\1开票", text)  # 「VIP&SVIP 10.28 12:00开」
    text = re.sub(r"(?m)^([^\w\n]*(?:秀动|大麦|猫眼|票务)[ \t:]*\d{1,2}[./月]\d{1,2}日?[ \t]*\d{1,2}:\d\d)[ \t]*(?:正式|准时)?(?:上架|上线|开放)", r"\1开票", text)  # 「🛒 秀动 3月23日 20:00 上架」「🎫票务3/12 20:00上架秀动」
    text = re.sub(r"(?m)^([^\w\n]*(?:秀动|大麦|猫眼)[^\n]*\n[^\w\n]*)上架时间(?=[ \t:]*\d)", r"\1开票时间", text)  # 「秀动 🔍 某某」下一行「上架时间 1月19日 18:00」
    text = re.sub(r"(\d{1,2}[./月]\d{1,2}日?[ \t]*(?:\([^()\n]{1,4}\))?[ \t]*(?:[晚早]上?|下午|中午)?[ \t]*\d{1,2}(?::\d\d|点半?)[ \t]*(?:正式|准时)?)(?:上架|上线)(?=[ \t]*(?:秀动|大麦|猫眼))", r"\1开票", text)  # 「1月3日20:00上架秀动」
    text = re.sub(rf"(?:由|从|原定?于?)[ \t]*(?:20\d\d[./年])?\d{{1,2}}[./月]\d{{1,2}}日?[^\n,，。\d]{{0,6}}\d{{1,2}}(?::\d\d|点半?)[ \t]*(?:开票|开售)?[ \t]*(?={_MOVED_TO})", "", text)  # 「开票时间由1月2日12:00延后至1月3日20:00」
    lines, got = text.split("\n"), []
    lines = [re.sub(r"(\d:\d{2}).*", r"\1开售", l) if i and _ON_SALE.fullmatch(l) and _TICKET_ROW.search(lines[i - 1]) else l for i, l in enumerate(lines)]
    for i, line in enumerate(lines):
        if got and not re.search(_TIER, line, re.I):  # 「VIP 150元(11/20 20:00开售)」「普通 5元(11/19 20:00开售)」：几种票分开开的，取最早的一种
            continue
        if not re.search(_SALE_WORD + r"|票[^\n,，。]{0,8}\d[^\n,，。]{0,14}(?:放出|上线|发布)|票[^\n,，。]{0,8}\d[^\n,，。]{0,20}(?<![已下])上架\W*$", line) or re.search(r"福利|免单|摄影票[^\n]*上架|切", line) and not re.search(_SALE_WORD, line) or re.search(r"福利|免单", line):
            continue
        line = re.sub(r"(?<=[日号])([ \t]*(?:[晚早]上?|下午|上午|中午)?[ \t]*\d{1,2})[时時](?!\d|间|段)", r"\1点", line)  # 「双端早鸟票将在25日14时上架」
        top = next((k + 1 for k in range(i - 1, -1, -1) if not lines[k].strip()), 0)  # 这一段从哪一行开始
        if re.search(r"即日起?[ \t]*[~至到\-–—]", line):
            continue  # 「(售票时间即日起至2月15日 24:00)」：已经在卖了，写的是卖到什么时候
        line = re.sub(r"\s*[~至到\-–—]\s*[^~至到\n]{0,24}(?:截止|下架).*$", "", line)  # 「今日20:00开售~1月3日20:00截止」
        if "摄影票" in line and not re.search(r"(?<!摄影)票|VIP", re.sub(_SALE_WORD, "", line), re.I):
            continue  # 「摄影票:¥98(限10张)【12.24 晚20:00开票】」：说的只有摄影票，「开票」两个字不算门票
        alone = top == i and re.fullmatch(r"\W*(?:统一)?(?:开售|开票|发售)时间\W*", line) and re.search(r"(?mi)^[^\w\n]*(?:ticket|票务|票价|门票)(?:信息|情报)?[^\w\n]*$", text)  # 「🎫TICKET…」「🛒GOODS…」下面单独一段「⏰开售时间」：票和周边一起开卖
        if not alone and not re.search(_TICKET, line, re.I) and (re.search(r"摄影票|权益包|周边|物贩|电切|团切|拍立得|生写|宿题|签绘", line) or any(
                re.search(r"权益包|周边|[贩販]售|拍立得|生写", x) and not re.search(_TICKET, x, re.I) for x in lines[max(0, min(top, i - 2)):i]) and not any(re.search(_TICKET, x, re.I) for x in lines[top:i])):
            continue  # 生日权益包、摄影票、周边的开售时间，不是门票的
        if not re.search(r"\d", line):  # 「开票时间:」单独一行，时间写在下一行
            line += " " + next((x for x in lines[i + 1:] if x.strip()), "")
        line = _sale_piece(re.sub(r"(\d{1,2})\.\s+(\d{1,2})(?!\d)", r"\1.\2", line))
        t, over = re.search(_TIME, line), 0
        hour = None if t else re.search(r"(?:(晚上?|下午|今晚|中午)\s*)?(\d{1,2})\s*点(半)?", line)
        if t:
            h, mi = int(t[1]), int(t[2])
            if h == 24 or h in (0, 12) and re.search(r"晚上?\s*(?:凌晨\s*)?$", line[:t.start()]):  # 「今晚0点」「晚上12点」「24:00」是第二天零点
                h, over = 0, 1
            elif h == 12 and re.search(r"凌晨\s*$", line[:t.start()]):
                h = 0
            elif h < 12 and re.search(r"今晚|晚上|下午", line):
                h += 12
        elif hour:
            h, mi = int(hour[2]), 30 if hour[3] else 0
            if hour[1] and hour[1] != "中午" and h < 12:
                h += 12
        else:
            continue
        if h > 23 or mi > 59:
            continue
        m = _DATE.search(line)
        if m:
            day = _mk_date(m, ref.date())
        elif n := re.search(r"(?<![\d月.])(\d{1,2})[号日](?!\s*(?:场|厅|馆))", line):  # 「16号 18:00 开售」
            day = next((d for d in (ref.date() + dt.timedelta(days=k) for k in sorted(range(-14, 17), key=abs)) if d.day == int(n[1])), None)  # 帖子编辑过，可能已经开售了
        elif re.search(r"明[天日晚]", line):
            day = ref.date() + dt.timedelta(days=1)
        elif re.search(r"今[天日晚]", line):
            day = ref.date()
        elif bare and (h, mi) > (ref.hour, ref.minute):
            day = ref.date()
        else:
            continue
        if day:
            got.append(f"{day + dt.timedelta(days=over)}T{h:02d}:{mi:02d}")
            if not re.search(_TIER, line, re.I):
                break
    return min(got, default=None)


def sale_for(text: str, at: str | None, ref: dt.datetime, prices: list[dict], free: bool) -> str | None:
    """开票时间只说了某一种票的：「VIP开售时间:12.29 21:00」。别的票都是现场才卖的，不用特意写。"""
    names = [p["name"] for p in prices]
    for line in text.split("\n") if at else ():
        bare = re.sub(r"\([^()]*\)", "", line)
        kinds = {m[0] for m in re.finditer(_TIER, re.sub(_SALE_WORD, " ", bare), re.I)} - {"入场"} or {n for n in names if n.endswith("礼包") and n in bare}
        if len(kinds) == 1 and find_sale_time(line, ref) == at:
            k = kinds.pop()
            same = [n for n in names if k.lower() in n.lower()]
            if free or [n for n in names if n not in same and not re.search("现场|当日|全价", n)]:
                return same[0] if len(same) == 1 else k + "票"
    return None


# ---------------------------------------------------------------- 票价 / 场地 / 阵容 / 标题

_TIER = r"(?:SS?R?|S|V)?VIP|[日夜]场(?=S*VIP)|特别(?=票)|联票(?=预售|现场|当日)|全日|早[鸟鳥]|预售|全价|[A-ES](?=票)|前区(?=票)|两场(?=通票)|现场|当日|普通|普(?=票)|一般|单日|双日|两日|通|学生|女生|女性(?=票)|前排|指名|优先|无料|入[场場]|团体|双人|单人" \
        r"|前[售売]|预购|(?:生日|生[诞誕])(?=票)|(?:全场|[午晚日夜昼早]场|[上下]午场|全天|cosplay|cos)(?=票|券)|[三四五]人(?=票|券|预售|现场|早鸟)|(?:[上下]部|[昼夜日晚]场)(?=票?[ \t]*[:|][ \t]*(?:[¥￥][ \t]*\d|\d{2,3}[ \t]*(?:元|r(?![a-z])|\n|\Z)))"
_PRICE = re.compile(
    rf"(?P<n>(?:{_TIER}){{1,3}}(?:门?票|券|礼包|价(?=[ \t]*[:|]?[ \t]*[¥￥\d]))?)(?:[」』]|】(?=[ \t]*(?:[¥￥]|\d+(?:\.\d+)?[ \t]*(?:元|💰))))?(?:\([^)\n]{{1,20}}\))?[ \t🎫🎟💰\ufe0f]*(?:[:|]|[-–—]{{1,2}}(?=[ \t]*(?:[¥￥$]|\d{{2,4}}[ \t]*(?:元|r(?![a-z])|HKD))))?[\s💰]*(?:¥|￥|RMB|CNY|(?:HKD?|MOP)?\$|(?:HKD|MOP)(?=\d))?\s*(?P<p>\d{{1,4}}(?:\.\d{{1,2}})?)(?![ \t]*[\d:倍张名人轮点\ufe0f\u20e3日月号天寸组期周年份位折.]|[ \t]*(?:D|drinks?)(?![a-z])|[ \t]*/[ \t]*\d|/(?=\d)|[ \t]*(?:权益|积分))\s*(?:元|r\b)?",
    re.I,
)


def num(s: str) -> int | float:
    return int(float(s)) if float(s) == int(float(s)) else float(s)


_KINDS = "预售|早鸟|现场|当日|全价|普通"


_PART_HEAD = re.compile(r"[^\w\n]*(?:\d{4}|\d{1,2}[./月]\d{1,2}日?)?[ \t]*([上下])(?:半场|部)(?:[^\w\n]*(无料|無料|免费)?[^\w\n]*|[ \t]*[·・|][ \t]*[^\n:]{2,40})")


def _parts(text: str) -> list[tuple[str, str | None, str]]:
    """「上部」一段、「下部」一段：[(哪一部, 标题上写的无料, 底下那几行)]。"""
    lines = text.split("\n")
    heads = [(i, m[1] + "部", m[2]) for i, l in enumerate(lines) if (m := _PART_HEAD.fullmatch(l))]
    if [h for _, h, _ in heads] != ["上部", "下部"]:
        return []
    end = lambda i, j: next((k for k in range(i + 1, j) if not lines[k].strip() and any(map(str.strip, lines[i + 1:k]))), j)
    return [(part, free, "\n".join(lines[i + 1:end(i, j)])) for (i, part, free), (j, *_) in zip(heads, [*heads[1:], (len(lines),)])]


def _by_part(text: str) -> list[dict]:
    """「上部」无料 / OPEN 16:00；「下部」/ 预售票:68：一晚分两部分，各写各的票，票名前面带上是哪一部。"""
    out = []
    for part, free, some in _parts(text):
        got = [{"name": part, "price": 0}] if free or re.search(r"(?m)^[^\w\n]*(?:(?:门票|票价|入场)\W*)?(?:无料|無料|免费)(?:入场|观演)?\W*$", some) else [{**p, "name": part + p["name"]} for p in find_prices(some)]
        if not got:
            return []
        out += got
    return out


_FEE = r"(?:[¥￥][ \t]*\d{1,4}(?:\.\d{1,2})?(?:[ \t]*(?:元|r(?![a-z])))?|(?<!\d)(?<!\d[.:])\d{1,4}(?:\.\d{1,2})?[ \t]*(?:元|r(?![a-z])))"
_FEE_NAME = rf"(?:(?:{_KINDS})+(?:票|券)?|[单双两三四]票[单双两三四五]人|(?!特典|兑换|抽|赠|优惠|门票|票价)[\u4e00-\u9fff]{{1,5}}票|S?VIP票?)(?![\u4e00-\u9fff]*(?:切|拍立得|签))"
_FEE_KIND = re.compile(rf"(?P<p>{_FEE})|(?P<k>{_FEE_NAME})", re.I)
_FEE_IN = re.compile(rf"({_FEE}|(?<![\d¥￥])(?<!\d[.:])\d{{2,4}}(?:\.\d{{1,2}})?)[ \t]*\([ \t]*((?:{_KINDS})+)(?:票|券)?[ \t]*\)", re.I)


def _fee_first(line: str) -> str:
    """「¥58 预售票 / ¥78 现场票」「¥38(现场票)」：价钱写在前面，换成「预售票¥58」。先写票种的那一行不动。"""
    if re.search(r"[抽送减满]|消费", line):
        return line
    if re.search(r"票|🎫|入场|[¥￥]", line):
        line = _FEE_IN.sub(r" \2票\1 ", line)
    kinds = "".join(m.lastgroup for m in _FEE_KIND.finditer(line))
    return re.sub(rf"({_FEE})[ \t]*({_FEE_NAME})", lambda m: re.sub("[票券]$", "", m[2]) + ("" if m[2][-1] == "人" else "票") + f"{m[1]}\n", line, flags=re.I) if re.fullmatch("(?:pk)+", kinds) else line


_LETTERED = re.compile(r"(?mi)^[^\w\n]*【(normal|S{1,3}|[A-E])】[ \t]*[¥￥][ \t]*(\d{1,4}(?:\.\d{1,2})?)(?![\d.:])")


_ZONE_FEE = re.compile(r"(?m)^[^\w\n]*([前后中内外][方场侧]?区域?|[一二三四\d]号[馆厅](?=[ \t]*(?:优先|普通|VIP)票))[ \t]*((?:优先|普通|VIP)票)[ \t]*[:|]?[ \t]*[¥￥]?[ \t]*(\d{2,4})(?![\d:.])[^\n]*$", re.I)
_HALF_FEE = re.compile(r"(?m)^[^\w\n]*([上下](?:半[部场]|部))[ \t]*((?:VIP|SVIP|早鸟|预售|现场|当日|全价|普通)票?)[ \t]*[:|]?[ \t]*[¥￥]?[ \t]*(\d{1,4}(?:\.\d{1,2})?)(?![\d:.])[^\n]*$", re.I)


_HALL_KIND = r"(预售|早鸟|当日|现场|普通|VIP)票?"


def _by_hall(text: str) -> list[dict]:
    """「甲空间 预售 68¥ | 现场 ¥88」「乙馆 预售 58¥ | 现场 ¥78」「双会场 均 98¥」：两个会场各卖各的，票名带上是哪边的。会场名地址里也写着才算。"""
    plain, lines, out, halls = lambda x: re.sub(r"[\W_]", "", x).lower(), text.split("\n"), [], set()
    for i, line in enumerate(lines):
        if not (m := re.match(rf"[^\w\n]*([^\W\d][\w.]{{1,9}}?)[ \t]*(?={_HALL_KIND}[^\w\n]*\d{{2,3}}(?!\d))", line, re.I)) or not any(plain(m[1]) in plain(l) and re.search("[市区路号楼层]", l) for k, l in enumerate(lines) if k != i):
            continue
        halls.add(plain(m[1]))
        out += [{"name": f"{m[1]}{x[1].upper()}票", "price": int(x[2])} for x in re.finditer(rf"{_HALL_KIND}[^\w\n]*(\d{{2,3}})(?!\d)", line[m.end():], re.I)]
    if len(halls) < 2:
        return []
    return out + [{"name": "双会场通票", "price": int(m[1])} for m in [re.search(r"(?:双|两个?)会场(?:通票|套票|联票|均)?[^\w\n]*(?:均[^\w\n]*)?(\d{2,3})(?!\d)", text)] if m]


_WAS_NOW = re.compile(rf"((?:[单双][人日]|特价|优惠|学生|普通|预售|早鸟|现场|当日|全价|通|门|(?i:s*vip)){{1,3}}票?)[ \t]*(?:的?票?价格?)?[ \t]*:?[ \t]*(?:由|从|原价|原定?|原来)?[ \t]*~{{0,2}}(?:[¥￥]?[ \t]*\d{{2,4}}[ \t]*(?:元|r(?:mb)?(?![a-z]))?[ \t]*~{{0,2}}[ \t]*[,，]?[ \t]*)?(?:→|➜|➡\ufe0f?|->|=>|(?:现|统一|已|将)*(?:下调|降价|上调|调整|更改|变更|更正|改|降|调)[ \t]*(?:至|到|为|成)|现价|现为)[ \t]*[¥￥]?[ \t]*(\d{{2,4}})(?![\d.:/月日%])(?=[ \t]*(?:元|r(?:mb)?(?![a-z]))|[^\w\n]|$)", re.M)  # 「预售票:¥128 ➜ ¥98」「现场票由138元调整为108元」


def find_prices(text: str) -> list[dict]:
    text = _WAS_NOW.sub(lambda m: f"{m[1]}{'' if m[1].endswith('票') else '票'}:¥{m[2]}", text)
    text = re.sub(r"((?:预售|早鸟|现场|当日|普通|通)票)仅[ \t]*(?=[¥￥]?\d{2,4}[ \t]*元)", r"\1 ", text)  # 「预售票仅78元,现场票98元」
    text = re.sub(r"(?m)^([^\w\n]*)(?:\d\ufe0f?\u20e3)?[ \t]*(普通|一般|基础)(?:票务|入场票?|票)[】\]]?[ \t]*:?[ \t]*(?:[无無]料|免费)[^\w\n]*$", r"\1\2票:0元", text)  # 「【普通票务】无料」「【SVIP】349元」
    text = re.sub(r"(预售|早鸟)票?[ \t]*[&/+、和][ \t]*(现场|当日)票?[ \t]*:?[ \t]*([¥￥][ \t]*\d{2,3})(?!\d)(?:/1D\b)?", r"\1票\3 \2票\3", text)  # 「🎫:预售&现场￥39/1D」
    if parts := _by_part(text) or _by_hall(text):
        return parts
    if re.search(r"(?m)^[^\w\n]*(?:料金|票价|票务)[ \t]*:", text):  # 「料金:」一段，「专场料金:」又一段：后一段是晚上那场自己的
        text = re.sub(r"(?m)^[^\w\n]*专场(?:料金|票价|票务)[ \t]*:[^\n]*(?:\n[^\n]*\S[^\n]*)*", "", text)
    gone = re.sub(r"(?m)^[^\n]*\d{2,4}[^\n\d]*\([ \t]*已(?:经)?(?:截止|结束|停售)[ \t]*\)[^\n]*$", "", text)  # 「早鸟门票230 (已截止)」：现在买不到了
    if gone != text and (now_on := find_prices(gone)):
        return now_on
    zones = [*_ZONE_FEE.finditer(text)]
    if len({m[1] for m in zones}) > 1:  # 「前方区域优先票:500」「后方区域普通票:100」
        own = [{"name": m[1] + m[2], "price": num(m[3])} for m in zones]
        return [*own, *(p for p in find_prices(_ZONE_FEE.sub(" ", text)) if p["price"] not in {x["price"] for x in own})]
    tiers = [*re.finditer(_ZONED, text)]
    if len({m[1] for m in tiers}) > 1:
        return [{"name": f"{m[1]}{x[1]}票{x[2] or ''}", "price": int(x[3])} for m in tiers for x in re.finditer(r"([单双两三四]日通?|通)票?(\([^()\n]*\))?[ \t]*:?[ \t]*[¥￥]?(\d{2,4})", m[2])]
    halves = [*_HALF_FEE.finditer(text)]
    if len({m[1] for m in halves}) > 1:  # 「上部预售票:¥55」「下部预售票:¥70」「全日通票:¥105」
        own = [{"name": m[1][0] + "部" + re.sub(r"(?<!票)$", "票", m[2]).replace("vip", "VIP"), "price": num(m[3])} for m in halves]
        return [*own, *(p for p in find_prices(_HALF_FEE.sub(" ", text)) if p["name"] not in {x["name"] for x in own})]
    text = "\n".join(map(_fee_first, text.split("\n")))
    text = re.sub(rf"((?:{_KINDS})票?)[ \t]*(?:=[ \t]*[¥￥]?[ \t]*(\d{{2,4}}(?:\.\d{{1,2}})?)|\([ \t]*[¥￥]?[ \t]*(\d{{2,4}}(?:\.\d{{1,2}})?)[ \t]*(?:元|r)?[ \t]*\))(?!\d)", lambda m: f"{m[1]}:{m[2] or m[3]}", text, flags=re.I)  # 「预售票(58)」「预售票=58」
    text = re.sub(r"VIP权益[ \t]*预售票?[ \t]*(\d{2,4})[ \t]*/[ \t]*全价票?[ \t]*(?=\d{2,4})", r"VIP预售票\1 VIP全价票", text, flags=re.I)  # 「VIP权益预售 128 / 全价 208」
    text = re.sub(r"(\d)[ \t]*[%％]", r"\1倍", text)  # 「入场100%送红包」不是票价
    text = re.sub(r"[抽揪][ \t]*(?:\d{1,2}[ \t]*[张份位][ \t]*)?入[场場][券票][ \t]*\d{1,2}(?!\d)", " ", text)  # 「抽入场券3」：送三张
    text = re.sub(rf"(?m)^([^\w\n]*)((?:{_KINDS}))票?[ \t]*单人票?[ \t]*:?[ \t]*([¥￥]?\d{{2,4}})[ \t/、|,，]+双人票?[ \t]*:?[ \t]*(?=[¥￥]?\d{{2,4}}(?!\d))", r"\1\2单人票\3 \2双人票", text)  # 「预售票单人69 双人129」
    text = re.sub(r"([单双两三]日)联票(?=[ \t]*:?[ \t]*[¥￥]?\d{2,4}(?![\d.:月]))", r"\1通票", text)  # 「两日联票138」
    text = re.sub(r"(?i)(S*VIP|入场|普通)套餐(?=[ \t]*:?[ \t]*[¥￥]?\d{2,4}[ \t]*(?:/[ \t]*[份人位]|元|r(?![a-z]))[^\n]*(?:\n[ \t]*\([^\n]*)?(?:入场|饮|甜品))", r"\1票", text)  # 「入场套餐:88r(含主题甜品+饮品)」「VIP套餐 28/份:优先入场」
    text = re.sub(r"(?<=票)([ \t]*:?[ \t]*[¥￥]?\d{2,4})[ \t]*/[ \t]*[份位](?![\u4e00-\u9fff])", r"\1元", text)
    text = re.sub(r"(?:票务(?:信息)?|票价|门票)[ \t]*:[ \t]*([¥￥]\d{2,3})(?![\d.])[ \t]*\(仅?[^()\n]{0,4}现场票\)", r"现场票\1", text)  # 「票务信息:¥58(仅当场现场票)」
    if re.search("早鸟|预售", text):
        text = re.sub(r"场[贩販](?:[券票])?(?=[ \t]*:?[ \t]*[¥￥]?[ \t]*\d{2,3}(?!\d))", "现场票", text)  # 「早鸟 30」「预售 44.9」「场贩59.9」
    text = re.sub(r"(?mi)^([^\w\n]*)door[ \t]*:?[ \t]*\$?[ \t]*(?=\d{3}(?![\d:.]))", r"\1现场票", text)  # 「Door 330」
    text = re.sub(r"(?m)^([^\w\n]*🎫[^\w\n]*\d{2,4})[ \t]*💰\ufe0f?[ \t]*\((?:门票)?含[^()\n]*\)[ \t]*$", r"\1元", text)  # 「🎫:68💰 (门票含指名福利)」
    both = []  # 「学生/女性18」：两种人都能买
    lone = []  # 「SVIP1权益 288/ SVIP2权益666」「【Normal】¥0.01」「【S】¥167」「【SS】¥310」：票种只有一两个字母
    text = re.sub(r"(SVIP\d)权益[ \t]*(\d{2,4})(?![\d.:])", lambda m: lone.append({"name": m[1].upper() + "票", "price": int(m[2])}) or " ", text, flags=re.I)
    text = re.sub(r"([单双]日)(?:酒水|饮品|饮料)?畅饮[ \t]*(?=\d{2,3}[ \t]*元)", r"\1票", text)  # 「单日酒水畅饮58元」
    text = re.sub(r"(票[ \t]*:?)[ \t]*(\d{1,4}(?:\.\d{1,2})?)[ \t]*/[ \t]*人(?![\u4e00-\u9fff])", r"\1¥\2", text)  # 「观演票 9.9/人」
    text = re.sub(r"(?m)^([^\w\n]*)([SAB])票[ \t]*[・·•][ \t]*([\u4e00-\u9fff]{2,6})[ \t]*:?[ \t]*[¥￥][ \t]*(\d{1,2}),?(\d{3})(?!\d)", lambda m: lone.append({"name": f"{m[2]}票({m[3]})", "price": int(m[4] + m[5])}) or m[1], text)  # 「S票・前方区域 ¥3,000」
    if len(re.findall(_LETTERED, text)) > 1:
        text = _LETTERED.sub(lambda m: lone.append({"name": "普通票" if m[1].lower() == "normal" else m[1] + "票", "price": num(m[2])}) or "", text)
    out, seen, hall = [], set(), {}
    text = re.sub(r"([\u4e00-\u9fff]) ([\u4e00-\u9fff]) 票", r"\1\2票", text)  # 「普 通 票」
    text = re.sub(r"(?<=[¥￥$])([ \t]*\d{1,3}),(\d{3})(?![\d,])", r"\1\2", text)  # 「¥4,000(+1D)」
    text = re.sub(r"(票】?)[ \t]*(?:限?(?:量|定)?)[ \t]*\d{1,3}[ \t]*[张份名][ \t]*(?=[¥￥][ \t]*\d)", r"\1", text)  # 「【VIP票】30张 ￥258」
    text = re.sub(r"(VIP|普通|预售|现场)(?:现金|现付)[ \t]*(?=[¥￥]?[ \t]*\d{2,4}(?!\d))", r"\1票", text, flags=re.I)  # 「VIP现金128」
    text = re.sub(r"(?<![\d,])(?:(\d{1,2}),)?(\d{3,4})[ \t]*円", r"¥\1\2", text)  # 「前売2,000円」
    text = re.sub(r"(女[性生])优惠票?(?=[ \t]*:?[ \t]*[¥￥]?\d{2,3}(?!\d))", r"\1票", text)  # 「普通50|现场70|女性优惠25」
    text = re.sub(r"(女[性生])票?[ \t]*:?[ \t]*(?:[¥￥][ \t]*0(?![\d.])|[無无]料(?=\W|入|$)|免费(?=\W|入|$))", r"\1票0元", text)  # 「女性 ¥0」
    dues = {}  # 「优先票|5000 积分+¥168」：168 元这一档还要扣积分
    text = re.sub(r"(票[ \t]*[|:]?[ \t]*)(\d{2,6})[ \t]*积分[ \t]*[+➕加][ \t]*(?=[¥￥]?[ \t]*(\d{2,4})(?!\d))", lambda m: dues.update({int(m[3]): m[2]}) or m[1], text)
    text = re.sub(r"💴\ufe0f?", "¥", re.sub(r"(?<=\d)[ \t]*人民元", "元", re.sub(r"前売り?(?:[券票])?(?=[ \t]*:?[ \t]*[¥￥]?\d)", "预售票", text)))  # 「前売120人民元 / 当日140人民元」「门票:💴120」
    text = re.sub(r"(前区|优先)(?:入场)?[券票](?=[ \t]*:?[ \t]*[¥￥]?\d{2,4}(?!\d))", r"\1票", text)  # 「前区入场券:80」
    text = re.sub(r"(?<!\w)预[ \t]*:?[ \t]*(\d{2,4})[ \t]*[¥￥元r]?[ \t]*[,，/、| ][ \t]*现场?[ \t]*:?[ \t]*(?=\d{2,4}(?![\d:]))", r"预售票\1 现场票", text)  # 「预55,现65」
    text = re.sub(rf"((?:{_KINDS}))票?[ \t]*/[ \t]*((?:{_KINDS}))票[ \t]*:?[ \t]*([¥￥]?\d{{2,4}}(?!\d))(?![ \t]*/)", r"\1票\3 \2票\3", text)  # 「预售票/现场票¥98」
    text = re.sub(rf"(?m)^([^\w\n]*)【({_KINDS})票?】([^\n]*)$", lambda m: m[1] + re.sub(r"(?=[单双三四]人票?[ \t]*:?[ \t]*[¥￥]?\d)", m[2], m[3]) if re.search(r"[单双三四]人票?[ \t]*:?[ \t]*[¥￥]?\d", m[3]) else m[0], text)  # 「【预售】单人¥58 双人¥108」下面一行「【现场】…」
    text = re.sub(r"(?m)^[^\n]*(?:(?:[午晚日夜昼早]|[上下]午)场|全[天日])票?[ \t]*:?[ \t]*[¥￥]?\d{2,3}(?![\d:点])[^\n]*$", lambda m: re.sub(r"((?:[午晚日夜昼早]|[上下]午)场|全[天日])票?[ \t]*:?[ \t]*(?=[¥￥]?\d{2,3}(?![\d:点]))", r"\1票", m[0]) if len(re.findall(r"(?:场|全[天日])票?[ \t]*:?[ \t]*[¥￥]?\d{2,3}(?![\d:点])", m[0])) > 1 else m[0], text)  # 「午场88 | 晚场98 | 全天168」
    text = re.sub(r"(?m)^([^\w\n]*)(?:学生/女性|女性/学生)票?(?=[ \t]*:?[ \t]*[¥￥]?\d{2,3}(?!\d))", lambda m: both.append(1) or m[1] + "学生票", text)
    text = re.sub(r"(?m)^(\W*全日(?:通)?[券票]?(?:\([^)\n]*\))?)\s*([^\n]*(?:一般|普通|优先|VIP)[^\n]*\d)[ \t]*$", lambda m: re.sub("一般|普通|优先|VIP", r"全日\g<0>", m[2]), text)  # 「全日券(一部+二部)一般 320 / 优先 420」
    text = re.sub(r"\bnormal(?:\s*ticket)?(?=\s*:?\s*[¥￥]?\s*\d)", "普通票", text, flags=re.I)  # 「Normal:44|VIP:298」
    text = re.sub(r"\bwalk[ -]?in\b(?=\s*:?\s*[¥￥$]?\s*\d)", "现场票", text, flags=re.I)
    text = re.sub(r"(票|VIP)[坐站]席(?=[ \t]*[:|]?[ \t]*[¥￥]?\d)", r"\1", text, flags=re.I)  # 「VIP坐席|¥238」「普票站席|¥88(早鸟价¥77)」
    text = re.sub(r"(票[ \t]*:?[ \t]*)【[ \t]*[¥￥]?(\d{2,4})[ \t]*元?[ \t]*】", r"\1\2", text)  # 「普通票:【45】」
    text = re.sub(r"\bADV[ \t]*:?[ \t]*(?=[¥￥$]?\d{2,4})([^\n:]{2,30}?)\bDOOR\b", r"预售票:\1现场票", text, flags=re.I)  # 「ADV:300+1D,DOOR:350+1D」；单写一个「DOOR 18:00」是开场
    text = re.sub(r"(?<![\d.])(\d{2,4}(?:\.\d)?)[ \t]*\(((?:早鸟|预售|当日|现场|全价|学生)票|[前預预][售売贩]|当日|现场|S?VIP|early|full|student|double)\)", lambda m: f"{ {'early': '早鸟票', 'full': '全价票', 'student': '学生票', 'double': '双人票', '当日': '当日票', '现场': '现场票'}.get(m[2].lower(), '预售票' if m[2][-1] in '售売贩' else m[2] + '票' * (m[2][-1] in 'Pp')) }{m[1]}", text, flags=re.I) if len(re.findall(r"\d[ \t]*\((?:(?:早鸟|预售|当日|现场|全价|学生)票|[前預预][售売贩]|当日|现场|S?VIP|early|full|student|double)\)", text, re.I)) >= 2 else text  # 「普票 29.9(早鸟票) 39.9(当日票)」「30 (Early) / 50 (Full)」
    text = re.sub(r"(?m)^([^\w\n]*(?:[(【][^)】\n]{1,4}[)】][ \t]*)?)(\d{2,4}[ \t]*(?:HKD|元|r)?)(?=[ \t]*/[ \t]*(?:当日|现场)[票券]?[ \t]*:?[ \t]*\d)", r"\1预售票\2", text)  # 「(昼) 280HKD / 当日券 380HKD」
    text = re.sub(r"(?m)((?:联|双日|两日)票?|(?:双|两)日联票?)[ \t:]*(?=预售[ \t]*[¥￥]?\d+[^\n\w]*(?:现场|当日))预售[ \t]*([¥￥]?\d+)([^\n\w]*)(现场|当日)", lambda m: f"{(k := '双日' if m[1][0] in '双两' else '联票')}预售票{m[2]}{m[3] or ' '}{k}{m[4]}票", text)  # 「6+7日联票预售108现场128」
    for m in _PRICE.finditer(text):
        name = m["n"]
        if re.search(r":3\s*$", m[0]) and re.match(r"[ \t]*(?:\n|$)", text[m.end("p"):]):
            continue  # 「按先来后到入场:3」是个笑脸
        if re.match(r"[ \t]*元?[ \t]*/[ \t]*杯", text[m.end():]) or re.search(r"(?:特调|饮品|饮料|酒水)[^\n\d:]{0,4}:?[ \t]*$", text[max(0, m.start() - 10): m.start("n")]):
            continue  # 「特调价格:49.9元/杯」
        if re.search(r"特典会?[ \t]*$", text[max(0, m.start() - 6): m.start("n")]) and re.match("入[场場]", name):
            continue  # 「观演无料，特典会入场券69元」：不是演出的门票
        whole, _, frac = m["p"].partition(".")
        if len(frac) == 1 and re.match(rf"[ \t/|]*(?:{_TIER})票?[ \t:]*[¥￥]?\d{{2}}", text[m.end():]):
            pass  # 「早鸟 9.9 预售 78 现场 88」
        elif name.endswith("票") and re.match(r"[ \t]*\((?:秀动|猫眼|大麦|线[上下]|限[ \t]*\d|需|仅限|凭)", text[m.end():]):
            pass  # 「普通票9.9(秀动)」「摄影票9.9(限10」
        elif frac and int(whole) <= 12 and 1 <= int(frac) <= 31 and not re.search(r"[¥￥]|元$|r$", m[0], re.I) and not (":" in m[0] and not re.match(r"[ \t]*[(\d周开日晚]", text[m.end():])):
            continue  # 「预售 12.22 20:00」是日期
        name = re.sub(r"礼包$|(?<!全)价$|(?<=.)入[场場](?=[票券]$)", "", name).replace("場", "场").replace("鳥", "鸟").replace("门票", "票")
        name = name if name.endswith(("票", "券")) else name + "票"
        name = name.replace("vip", "VIP")
        if stage := re.search(r"[【「『]([\w ]{1,8}(?:舞台|厅|馆|场))$", text[: m.start()]):  # 「【甲舞台单日预售票】118元」「【乙舞台单日预售票】98元」
            hall.setdefault(name, {}).setdefault(stage[1].strip(), num(m["p"]))
        if name not in seen:
            seen.add(name)
            out.append({"name": name, "price": num(m["p"])})
    if out and not seen & {"普通票", "普票", "票"} and (m := re.search(r"💰\W{0,3}(\d{2,3})(?=[ \t]+(?:早鸟|现场|当日|VIP|摄影|预售|学生)\w{0,2}[ \t]*\d)", text, re.I)):
        out.insert(0, {"name": "普通票", "price": int(m[1])})  # 「💰75 早鸟39 现场88」：第一个没写名字的就是普通票
    if out and not seen & {"普通票", "普票", "票", "一般票"} and re.search(r"(?m)^[^\w\n]*(?:普通|一般|普(?=票))票?[^\w\n]*(?:无料|免费)(?!特典)", text) and not is_free(text):
        out.append({"name": "普通票", "price": 0})  # 「【SVIP】¥598」「【普通票】无料(需购买0.1价格无料票)」
    out += [p for p in lone if p["name"] not in seen]
    if out:  # 「FC会员限量礼包:268(优先入+全体合影)」「普通礼包:39.9」：写明能入场的礼包就是票
        out += [{"name": m[1], "price": num(m[2])} for m in re.finditer(r"(?m)^[^\w\n]*((?!普通)[^\W\d]\w{1,11}礼包)[ \t]*:[ \t]*[¥￥]?(\d{2,4})(?!\d)[^()\n]{0,3}\([^()\n]*(?:优先入|入[场場])", text) if all(p["price"] != num(m[2]) for p in out)]
    if any(len(v) > 1 for v in hall.values()):  # 几个舞台各卖各的票
        out = [q for p in out for q in ([{"name": k + p["name"], "price": v} for k, v in hall[p["name"]].items()] if p["name"] in hall else [p])]
    if out and not hall:  # 「普通票:258R」下面一行「感谢票:198R」：单独一行的，自己起的名字也是一种票
        for m in re.finditer(r"(?m)^[^\w\n]*(?!特典|兑换|抽奖|摄影|门票|票价|[^\n]*(?:积分|赠))([\u4e00-\u9fff]{2,6}票(?:[二三四五六]人)?|(?:[\u4e00-\u9fff]{2,6}[ \t]+)?[两三四]票[三四五六]人)[ \t]*(?:[:|][ \t]*[¥￥]?|[¥￥])[ \t]*(\d{2,4})(?!\d|[ \t]*[:./月年张位]|[^\n]*(?:➜|→|->))", text):
            if m[1] not in seen and all(p["price"] != num(m[2]) and p["name"] not in m[1] and m[1] not in p["name"] for p in out):
                out.append({"name": m[1], "price": num(m[2])})
    if not out:  # 自己起名的票种，写了 ¥ 才认：「未雨票 ￥77 / 现世票 ￥97 / 同窗共赴 两票三人(学生及教职工) ￥140」
        out = [{"name": re.sub(r"\s*\(.*", "", m[1]), "price": num(m[2])} for m in re.finditer(r"((?:(?:(?<=\n)|(?<=[/|])|(?<=[/|] ))[\u4e00-\u9fff]{2,6}[ \t]+(?=[两三四]票[三四五六]人))?[\u4e00-\u9fff]{1,6}(?:票|(?<!特典)(?<!优惠)(?<!抽奖)(?<!指名)(?<!饮品)(?<!代金)(?<!合影)(?<!切)券)(?:[二三四五六]人(?:[ \t]*\([^)\n]*\))?)?)\s*[:|]?\s*(?:[¥￥]|💰\ufe0f?)\s*(\d{1,4}(?:\.\d{1,2})?)(?!\d)", text) if m[1] != "摄影票"]
    if not out:
        for m in re.finditer(r"(?:票价|门票|(?<![切影得典恤衣套品物调])(?<!典券)价格|料金|TICKET)\s*[:|]?\s*(?:(?:[¥￥]|CNY|RMB)\s*|(?!20[2-4]\d\s*[./年\-]|(?:0?[1-9]|1[0-2])\s*[./月]\s*\d{1,2}(?!\d|\s*[元起])))(\d{1,4}(?:\.\d{1,2})?)(?![\d.:]|\s*(?:[张位名个份年月日号点]|人(?!民币)))", text, re.I):
            more = re.match(r"[ \t]*元?[ \t]*/[ \t]*[¥￥][ \t]*(\d{2,4})(?![\d.:])", text[m.end():])  # 「票价:¥68/¥88」
            out += [{"name": "票价", "price": num(p)} for p in (m[1], more and more[1]) if p]  # 「抽3张门票 2026.8.21开」「TICKET」下一行「06.05」是日子
            break
    if not out:  # 「🎫:78/88」
        m = re.search(r"(?m)[🎫🎟]\ufe0f?[ \t]*:?[ \t]*[¥￥💰]\ufe0f?[ \t]*(\d{2,3}\.\d{1,2})()()[ \t]*(?:元|r)?[ \t]*$", text, re.I) or re.search(rf"[🎫🎟]\ufe0f?\s*:?\s*(?:¥|￥|💰)?\s*(\d{{2,4}})(?:\s*/\s*(\d{{2,4}}))?\s*(?:元|r)?\s*(?:\((?!无料)({_TIER})票?\)\s*)?(?:\n|$)", text, re.I) \
            or re.search(r"[🎫🎟]\ufe0f?\s*:?\s*[¥￥]\s*(\d{2,4})(?:\s*/\s*(\d{2,4}))?()(?![\d.:/])", text)  # 「🎫 ¥58 (秀动)」：写了 ¥，后面还有别的字也认
        m = m or re.search(r"[🎫🎟]\ufe0f?[ \t]*(?:VD|[微薇]店|秀动|粗门|大麦|票星球)?[ \t]*:?[ \t]*(\d{2,4})[ \t]*(?:元|r(?![a-z]))(?![ \t]*(?:红包|现金|优惠|\*))()()", text, re.I)  # 「🎫微店:58元」「🎫:39r/1D(含饮品一杯)」
        if m and not (m[2] and int(m[1]) <= 12 and int(m[2]) <= 31):
            out = [{"name": f"{m[3]}票" if m[3] else "票价", "price": num(p)} for p in m.groups()[:2] if p]  # 「🎫:💰20.27」
    if not out and (m := re.search(r"(?<![\d.])(0\.0?1)[ \t]*元?的?(?:门|入场)?票", text)):  # 「入场仍需购买0.01门票」
        out = [{"name": "普通票", "price": float(m[1])}]
    for p in out:
        if both and p["name"] == "学生票":
            p["name"] = "学生/女性票"
        if p["price"] in dues and "积分" not in p["name"]:
            p["name"] += f"（需{dues[p['price']]}积分）"
    return out or by_points(text)[0]


_VENUE = re.compile(
    r"(?:^|\n)\W{0,6}(?:(?:演出|活动|派对|会议|live)?(?:地点|场地|会场|场馆|场所|場所|会場|地址)(?:[ \t]*/[ \t]*(?:venue|place|address|location|add))?|add(?:ress)?|venue|place|target(?=[ \t]*:)|stage(?=[^\w\n]*[^\W\d])|live\s*house)(?:\s*[:|】\]]|[^\w\n]*\n)\s*(?P<v>[^\n|]{2,70})"
    r"|(?:[📍📌🚏🏟🗺🧭🏠]\ufe0f?[ \t]*:?[ \t]*|(?:^|\n)[^\w\n]*[📍📌🚏🏟🗺🧭🏠]\ufe0f?\s*:?\s*)(?P<v2>[^\n|]{2,70})",
    re.I,
)


_THEMED = re.compile(r"(?:^|\n)[^\w\n]{0,8}([\u4e00-\u9fff]{2,4})(?:地点|场地|地址)(?:\s*[:|】\]]|[^\w\n]*\n)[ \t]*([^\n|]{2,70})")
_SENTENCE = re.compile(r"只提供|集章[,，]?可?|可兑换|如需|如有|请(?:详?见|看|查看|参[考照见阅])|[见看]评论|请[于在勿提联务关您到留注]|[前后]联系|告知|私信(?:通知|获取|领取)|20\d\d[./年]\d|\d{1,2}:\d{2}")


_DAY_FIRST = re.compile(r"\s*(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./-]\s*\d{1,2}\s*日?\s*(?:\([^)\n]{1,8}\))?\s*(?:in\s*(?=\W*[\u4e00-\u9fff])|[@于在])?\s*(?=[^\n]*(?:live|剧[场院]|空间|[馆场]|stage|中心|house|space|俱乐部))", re.I)


_DAY_LEAD = re.compile(r"\W*(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}(?!\d)\s*[日号]?\s*(?:-\s*\d{1,2}\s*[日号]?\s*)?(?:\([^)\n]{1,8}\)|(?:周|星期)[一二三四五六日天])?\W*")
_NAMED = re.compile(r"\bvol\W{0,2}\d|fes(?![a-z]{4})|生[诞誕]|生日|专场|公演|拼盘|派对|周年|(?:one|two|three)\s*-?\s*man", re.I)  # 这一行写的是演出名，不是场地


def _hall(s: str) -> bool:
    """认得的场地，或者名字里写着是场地。"""
    return bool(stage_at(s) or venue_city(s) or re.search(r"剧[场院]|空间|现场|俱乐部|中心|冰室|[^\W\da-z_]馆|live\s*house|space(?![a-z])|\blive\s*$", s, re.I))


def _spot_said(m: re.Match) -> str:
    """「📍2027年1月17日(午场)in上海·MAO Livehouse」：日子后面才是地方。「📍12月19日(六)某某FES Vol.78」「📍活动信息」说的不是地方。"""
    said = re.sub(r"[ \t]+(?:[🕐-🕧⏰🎫🎟💰🔗📆📅🗓].*)", "", m["v"] or m["v2"])  # 「📍郑州·中原国际会展中心 🕙10:00」
    if (at := re.fullmatch(r"(.{2,30}?)[ \t]+\d{1,2}:\d{2}(?:[ \t]*[-~–—].*)?", said)) and _hall(at[1]):  # 「📍世界树剧场 17:00」
        said = at[1]
    if m["v2"]:
        if re.match(r"\W*(?:场贩|物贩|周边|特典会?|摊位|集合|检票|排队)\w{0,3}(?:位置|地[点址]|区域)[ \t]*:", said):
            return ""  # 「🚏场贩位置:某某馆检票入场处」
        if re.match(r"\W*第.{1,3}[枚个处站]坐标", said):
            return ""  # 「🧭 第三枚坐标:【东 · 某市】」：巡演的口号
        day = _DAY_LEAD.match(said)
        if re.match(rf"\W*(?:{'|'.join(CITIES)})?[ \t]*[【『「《]", said) and _NAMED.search(said):
            return ""  # 「📌深圳【某某 Vol.01】」
        if day and re.search(r"\w", rest := said[day.end():]) and (_NAMED.search(rest) or not _hall(rest) and not _DAY_FIRST.match(said) and not re.match(r"(?:%s)[ \t·]*\w{2}" % "|".join(CITIES), rest)) \
                or re.search(r"福利|购买|价格|特典券|每人限", said) or _is_heading(said) or re.fullmatch(r"\W*(?:%s)\W*|\W*(?:平台|购票|票务|秀动|导航|微店).*" % "|".join(CITIES), said):
            return ""
    return _DAY_FIRST.sub("", said, count=1) if _DAY_FIRST.match(said) else said


def _spot_ok(v: str) -> bool:
    return not _SENTENCE.search(v) and not re.search(r"待|未定|更新|公布|公开|解禁|变更|调整|不变|见|相同|tb[ad]", v, re.I)


_PIPED = re.compile(r"(?m)^([^\w\n]*(?:(?:演出|活动)?(?:地点|地址|场地)[ \t]*:|📍(?!\W*(?:演出|活动)?(?:地点|地址|场地|会场|场馆)\s*\|))[^\n|]{2,24})\|[ \t]*(?=[^\n|:]{2,40}$)(?=[^\n]*(?:中心|馆|[楼层]|广场|大厦|商场|厅|[路街道巷]\d*号|交[叉汇]口))")


_DAY_SPOT = re.compile(r"(?m)^[^\w\n]*(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?[ \t]*(?:\([^)\n]{1,8}\))?[ \t]*(?:\|[ \t]*([^\W\d][^\n:,，。!?@#|]{2,34}?)|\n[^\w\n]*([^\W\d][^\n:,，。!?@#|]{2,24}?))[ \t]*$")  # 「7.18|某某 VENUE 某某现场」；「08/24(月)」下面一行「🩵 某某 VENUE」


def _tagless(v: str) -> str:
    """「某某沙滩 杭州·某某小镇」：地点写在正文最后一行，后面粘着微博的定位，只留前面的。"""
    m = re.search(r"(?<=[^\s:|·•-])[ \t]+(?:%s)[·•][^\s:|]{2,30}(?: ?\([^()\n]{2,20}\))?[ \t]*$" % "|".join(CITIES), v)
    return v[:m.start()] if m and re.search(r"[^\W\d]{3}", v[:m.start()]) else v


def find_venue(text: str) -> str | None:
    text = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?)(?:地[ \t]*[点址]|场地|会场)[ \t]*:[ \t]*#([^#\n]{2,30})#[ \t]*$", r"\1地点:\2", text)  # 「地点:#theboo#」
    text = re.sub(r"(?m)^([^\w\n]*(?:演出|活动)?)(?:场[地馆]|地点|会场)(?:名称?|全称)[ \t]*:", r"\1地点:", text)  # 「场地名称:」下一行才是地址
    text = re.sub(r"(?m)^([^\w\n]*)(?:演出|活动)?位置[ \t]*:[ \t]*(?=[^\n]*(?:[市区县]|路|live|剧[场院]|空间|中心))", r"\1地点:", text, flags=re.I)  # 「位置:某某live某市某区…」
    text = _PIPED.sub(r"\1 ", text)  # 「THE BOX 朝外|年轻力中心 A馆 L2层」：一条竖线前后是同一处
    if (two := re.search(r"(?m)^[^\w\n]*(?:演出|活动)?(?:地点|地址|场地)[ \t]*:?[ \t]*\n([^\n():]{2,20})\([^()\n]{6,60}\)[ \t]*\n([^\n():]{2,20})\([^()\n]{6,60}\)[ \t]*$", text)) and _hall(two[1]) and _hall(two[2]):
        return f"{two[1].strip()}、{two[2].strip()}"  # 双会场：两行各是一处
    spots = [m for m in _VENUE.finditer(text) if (said := _spot_said(m)) and not _SENTENCE.search(said) and not re.search(r"[『「][^』」\n]+[』」][^\n]{0,14}(?:演出|拼盘|公演|专场|嘉年华|派对|活动)\W*$", said)]  # 📌 后面也常常是一句提醒，或者「某市『某某物语』地下偶像演出」
    inside = lambda m: m["v2"] and m[0].strip()[:1] in "🗺🧭🏠🏟" and re.search(r"[^\W\d]", text[:m.start()].rsplit("\n", 1)[-1])
    m = next((m for m in spots if not inside(m)), spots[0] if spots else None)  # 「单曲Momo生誕祭🗺️某某終電」下面「📍某某剧场」：夹在演出名中间的图标
    if not m and (themed := next((m for m in _THEMED.finditer(text) if not re.search(r"特典|见面|领取|招募|工作|排练|[贩售]|会议|排队|集合|寄存|无料|物|投放|取", m[1]) and not _SENTENCE.search(m[2])), None)):
        return clean_venue(themed[2])  # 「狂欢地点」「任务地点」：各家的小标题不一样
    if not m:
        text = re.sub(r"#[^#\n]{2,30}(?:预告|情报|资讯|公告)#", "", text)  # 「#某某livehouse演出预告#」是话题
        if plain := next((x for x in re.finditer(r"(?m)^[^\w\n]*(?:演出|活动)?(?:地点|地址|场地)[ \t]+([^\n:,，。!?@]{4,40}?)[ \t]*$", text) if _spot_ok(x[1])), None):
            return clean_venue(plain[1])  # 「地点 某某购物中心7层会议厅」，后面没有冒号
        if len(re.findall(r"(?m)^[^\w\n]*(?:演出|活动|开场)?(?:时间|阵容|风格)\s*:", text)) > 1:
            text = re.sub(r"(?:#[^#\n]{1,40}#[ \t]*)+(?=(?:%s)[ \t]*[·•・])" % "|".join(CITIES), "\n", text)  # 「#现场演出##合肥# 合肥·某某LIVEHOUSE」：话题后面是定位
        if hall := _in_hall(text):
            return clean_venue(hall)
        if (mid := re.search(r"(?m)^[^\w\n]*(?:演出|活动)?日期[ \t]*:[^\n]*\n[^\w\n]*([^\n:,，。!?@#]{4,30})\n[^\w\n]*(?:演出|活动)?时间[ \t]*:", text)) and re.search(r"广场|商场|商城|中心|剧场|空间|中庭|内场|楼|馆|live", mid[1], re.I):
            return clean_venue(mid[1])  # 「日期:…」「某某广场一楼内场」「时间:…」：场地夹在中间
        if at := re.search(r"(?m)^[^\w\n]*(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?[ \t]*(?:\([^)\n]{1,6}\))?[ \t]*@[ \t]+([^\n@()]{2,40}\([^)\n]*[市区縣县路號号][^)\n]*\))", text):
            return clean_venue(at[1])  # 「5月11日(日) @ 某某 Studio(某市某区某路)」
        if at := re.search(rf"(?m)^[^\w\n]*(?:20\d\d[./年])?\d{{1,2}}[./月]\d{{1,2}}日?[ \t]*(?:\([^)\n]{{1,6}}\))?[ \t]+((?:{'|'.join(CITIES)})[^\s:,，。!?@#·|]{{2,14}}(?:艺术中心|文化中心|剧场|剧院|音乐厅|livehouse))[^\w\n]*$", text, re.I):
            return clean_venue(at[1])  # 「⏰6月19日 兰州某某艺术中心」
        if at := re.search(rf"(?m)^[^\w\n]*场地(?:支持|提供)[ \t]*:?[ \t]*((?:{'|'.join(CITIES)}))[ \t]*-[ \t]*@([^\s@]{{2,20}})[ \t]*$", text):
            return clean_venue(f"{at[1]}·{at[2]}")  # 「场地支持 深圳 - @某某」
        if at := next((x for x in _DAY_SPOT.finditer(text) if (stage_at(x[1]) and not re.search(r"\d", _HALL_TAIL.sub(" ", x[1])) if x[1] else _hall_word(x[2])) and not _NAMED.search(x[1] or x[2])), None):
            return clean_venue(at[1] or at[2])
        if (at := re.search(r"(?m)^[^\w\n]*(?:20\d\d年)?\d{1,2}[./月]\d{1,2}日?[ \t]*[,，]?[ \t]*(?:一起)?来([\u4e00-\u9fffA-Za-z]{2,12}?)(?:和|跟|与|同)(?:我们|大家|她们)", text)) and _hall_word(at[1]):
            return clean_venue(at[1])  # 「12月31日,来某某剧场和我们一起尽情享受吧!」
        if at := next((x for r in (_CLOCK_HALL, _SLASH_HALL) for x in r.finditer(text) if _hall(x[1]) and not _NAMED.search(x[1])), None):
            return clean_venue(at[1])
        if full := _FULL_ADDRESS.search(text):
            return clean_venue(f"{full[2]}({full[1].strip()})")
        m = _ADDRESS.search(text) or _HOUSE.search(text) or _BESIDE.search(text) or _HELD.search(text) or next((m for m in _CITY_DOT.finditer(text) if _hall(m[1]) and not _NAMED.search(m[1])), None)  # 没写「地点:」，直接一行「场地(某市某区…)」或「某某 Livehouse」
        if m and re.search(r"ticket|[¥￥]\s*\d", m[0], re.I):  # 「S TICKET(前区) ¥4,000」
            m = None
        m = m or re.search(r"(?m)^[^\n]*\d:\d{2}[^\w\n]*\n[^\w\n]*((?:%s)市[\u4e00-\u9fff]{1,4}[区县][^\n:,，。@]{2,40}?)[ \t]*$" % "|".join(CITIES), text)  # 日期时间下面一行就是地址
        return clean_venue(re.sub(r"^in\s+", "", re.sub(r"\s*[\[\]]\s*", " ", m[1])).strip()) if m else None
    v, after = clean_venue(_tagless(_spot_said(m))), text[m.end():].lstrip(" ").split("\n")[1:2]
    if v and after and "(" not in v and re.search(r"\d+[号號]$|(?:大堂|大厦|商场|广场|酒店|饭店)[ \t]*(?:[BF]?\d+[楼层F]?)?$", v) and re.fullmatch(r"[^\w\n]*\w[^\n:@,，。!?]{0,24}(?:live[ \t]*house|livehouse|剧场|live)(?:[ \t]*\([^()\n]{2,8}\))?\W*", after[0], re.I) and not _NAMED.search(after[0]) and _hall(hall := clean_venue(after[0]) or ""):
        return f"{hall}({v})" if "(" not in hall else f"{re.sub(r'[ ]+[(]', '(', hall)} {v}"  # 「某某路265号」下一行「某某 Livehouse (某某店)」
    if v and "(" not in v and (pier := re.search(r"(?m)^[^\w\n]*(?:登船|上船|乘船)(?:地[点址]|码头|位置)[ \t]*:[ \t]*([^\n:,，。!?@#]{3,24}?)[^\w)\n]*$", text)) and pier[1] not in v:
        return f"{v}({clean_venue(pier[1])})"  # 「活动地点:某某号」下面「登船地点:某某码头」：要去的是码头
    if v and re.search(r"\d+[号號]$", v) and (more := re.match(r"[ \t]*\n((?:[ \t]+[^\W_][^\n:@]{0,40}(?:\n|$)){1,2})", text[m.end():])) and not _SENTENCE.search(more[1]) and not _FIELD_LINE.search(more[1]):
        return clean_venue(re.sub(r"(?<=\d) (?=[号號])", "", " ".join(more[1].split())) + f"({v})")  # 「地址:某市某区某路134号」折到下面一两行才写哪栋楼、叫什么
    if v and _BARE.search(v) and after and _ROOM.search(after[0].strip()) and not _SENTENCE.search(after[0]):  # 地址写在上面，场地名写在下一行
        return clean_venue(f"{after[0].strip()}({v})")
    if v and not _SITE.search(re.sub(r"\([^()]{1,8}[店馆]\)", "", v)) and after and (m := _STREET.match(after[0])) and (road := clean_venue(m[1])):  # 场地名在上面，下一行整行是地址
        return f"{v}({road})"
    return v


_IN = re.compile(r"(?:^|\n)\W{0,6}(?:(?:20\d\d\s*[./\-年]\s*)?\d{1,2}\s*[./\-月]\s*\d{1,2}\s*日?\s*(?:\([^)\n]*\)|(?:周|星期)[一二三四五六日天])?\s*)?in(?![a-z])\.?[^\w\n]*([^\n:,。!?@「『【《|~]{2,40})", re.I)
_BOXED_HALL = re.compile(r"(?:^|\n)\W{0,4}(?:20\d\d\s*[./\-年]\s*)?\d{1,2}\s*[./\-月]\s*\d{1,2}\s*日?\s*(?:\([^)\n]*\))?\s*(?:%s)\s*\[\s*([^\]\n]{2,30}?)\s*\](?=\s*(?:\n|$))" % "|".join(CITIES))
_FULL_ADDRESS = re.compile(r"(?m)^[^\w\n]*((?:%s)市[^\n:,，。@]{1,8}[区县][^\n:,，。@]*\d+号[^\n:,，。@]{0,16})\n[^\w\n]*([^\s:,，。@()\d][^\s:,，。@()]{1,12}(?:现场|剧场|空间|livehouse|俱乐部))[ \t]*$" % "|".join(CITIES), re.I)  # 一行地址，下面一行场地名
_DAY_HALL = re.compile(r"\W*(?:20\d\d\s*[./\-年]\s*)?\d{1,2}\s*[./\-月]\s*\d{1,2}\s*日?\s*(?:\([^)\n]*\))?\s*([^\s\n:,，|·]{2,12}(?:space|剧场|剧院|空间|中心|广场|livehouse)[ \t]*[·・][ \t]*[^\n:,，|@]{2,24}?)(?=[ \t]*(?:\n|$))", re.I)  # 「11.28(六)某某SPACE·车库LIVE(入口右侧)」
_CITY_DOT = re.compile(r"(?:^|\n)[^\w\n]{0,4}((?:%s)[ \t]*[·•・][ \t]*[^\n:,。!?@#|]{2,30}?)[^\w)\n]*(?=\n|$)" % "|".join(CITIES))


def _in_hall(text: str) -> str | None:
    """「2026.12.05 in 新世界树剧场」「in MASK LIVE」：in 后面是场地；「2026.12.24 in 世界树 某某 Fes」场地后面跟着演出名。「2026.12.12天津[某某空间]」。"""
    for m in _IN.finditer(text):
        said = re.sub(r"[^\w)]+$", "", m[1])
        first, _, rest = said.partition(" ")
        if rest and _NAMED.search(rest):
            said = first if _hall(first) else ""
        if said and not _NAMED.search(said) and _hall(said):
            return re.sub(r"\s*[\[\]]\s*", " ", said).strip()
    m = _BOXED_HALL.search(text) or _DAY_HALL.match(text)
    return m[1].strip() if m else None


_CLOCK_HALL = re.compile(r"\d{1,2}:\d{2}[ \t]*[@|][ \t]*([^\s@,，。!?:]{2,24})(?=\s|$)")  # 「2023年11月26日 14:00 @某某livehouse长沙」
_SLASH_HALL = re.compile(rf"[ \t]*[/|][ \t]*(?:{'|'.join(CITIES)})[ \t]*[/|][ \t]*([^/|\n@]{{2,30}}?)[ \t]*(?=\n|$)")  # 「某某Live Vol.04 / 广州 / 某某livehouse」
_BARE = re.compile(r"^[^()]{0,8}(?:市|区|县)[^()]*(?:路|街|道|号|广场|中心|城|汇|[\dBF]+[F楼层])[^()]*$", re.I)
_ROOM = re.compile(r"^(?!.*[:票])\w[^\n]{0,28}(?:空间|剧场|剧院|house|live|stage|space|馆|店\))$|^[黄黃]色[潜潛]水艇\w{0,4}$", re.I)
_SITE = re.compile(r"\(|[路街道巷](?!演)|\d+号|[市区县][^)\n]*[楼层号]|广场[^)\n]*[楼层F]|\d[ \t]*(?:[楼层]|F(?![a-z]))", re.I)
_STREET = re.compile(
    r"^\W{0,6}(?:(?:详细)?(?:地址|位置)[ \t]*:[ \t]*)?\(?(?:中国)?(?:[\u4e00-\u9fff]{2,3}省)?(?!\d{1,2}[./月])(?=[^\n]*(?:[市区县][^\n]*(?:[路街道巷号楼层]|\dF|广场|中心)|[路街道巷][ \t]*\d+|(?:广场|中心|大厦|商场)[^\n]{0,6}\d[ \t]*[楼层F]))"
    r"(?![^\n]*(?:票|特典|时间|导航|集合|[入进]场|open|start|\d:\d|\.\.\.|[。!?@¥#]|https?:))([^\n:()】]{4,50}(?:\([^)\n]{1,20}\)[^\n:()]{0,10})?)[)】\s]*$", re.I)


_UNTOLD = r"[待未](?:通知|定|公开|公布|解禁|官宣|更新|确认|编辑|补充|披露|发布)"
_LATER = rf"(?:{_UNTOLD}|待?主[办催]方?公布|(?:稍后|后续|晚[点些]|近[期日])(?:公[开布]|更新|通知|解禁|披露|发布)|(?:更新|编辑|确认|筹备)中(?!\w))"  # 写在「场地:」「活动:」后面才算


def venue_later(text: str) -> bool:
    """「地点:待解禁」「活动地址待公开」：有这一栏，只是还没公布。"""
    return bool(re.search(r"(?:地点|场地|会场|地址)[ \t]*" + _UNTOLD, text)) or any(not _SENTENCE.search(v) and not clean_venue(v) for m in _VENUE.finditer(text) if (v := m["v"] or m["v2"]))


def bare_venue(v: str | None) -> str:
    """场地名去掉括号里的地址；「(中山路店)」「(二号馆)」是名字，留着。"""
    return re.sub(r"\((?![^)\d]*[店馆]\))[^)]*(?:[市区县路街道巷楼层]|\df)[^)]*\)?", " ", unicodedata.normalize("NFKC", v or ""), flags=re.I)


def _same_hall(v: str) -> bool:
    """「@某某武汉 武汉某某LIVEHOUSE」：账号和场馆名说的是同一处。"""
    x, _, y = v.strip(" @").partition(" ")
    left = re.sub("|".join(CITIES), "", x).lower()
    return len(left) > 1 and left in y.lower()


def clean_venue(v: str | None) -> str | None:
    v = re.sub(r"(?<=[A-Za-z])(?:(?:地下)?偶像)?相关#[^\n]*$", "", v or "")  # 「某某livehouse地下偶像相关#某某计划##地下偶像#」
    v = re.sub(r"^\W*(?:(?:地址|地点)[ \t]*:[^\w(]*)?(?=(?:地址|地点)[ \t]*:)", "", v)  # 「地点:📍 地址:某市某路」
    v = m[1] if (m := re.search(r"地图[^\n\"“「『]{0,8}搜索?[\"“「『]([^\"”」』\n]{3,20})[\"”」』]", v)) else v.lstrip("\ufe0e\ufe0f ")  # 「某街5号楼负1层(各大地图应用搜索"某市某某"均可导航)」
    v = m[1] if (m := re.match(r"\W*@?[^\s@()]{2,16}[ \t]+([^\s@()]{4,30}(?:\([^()\n]*\))?)[ \t]*$", v)) and _hall(m[1]) and not re.match(r"live[ \t]*house", m[1], re.I) and _same_hall(v) else v  # 「@某某武汉 武汉某某LIVEHOUSE」
    v = re.sub(r"\s*(?:网页链接.*|(?:#[^#\n]{1,40}#\s*)+|(?:https?://|www\.)\S*)$", "", v or "")  # 「聚一场8号馆网页链接」「国际会展中心#某某动漫展##同人祭#」
    if (m := re.fullmatch(r"([^@\n(]*(?:[市区县][^@\n(]*[路街道号楼层]|\d[楼层F])[^@\n(]*?)[\s.,，。]*@([^\s@()]{2,24}?)[ \t]*", v)) and _hall(m[2]):
        v = f"{m[2]}({m[1].strip()})"  # 「某市某区某道20号一楼.@二十年音乐现场」
    v = re.sub(r"(?<=\w)\s+@\S+\s*$", "", v)  # 「@某某LIVEHOUSE @某某」
    if (m := re.fullmatch(r"([^\s@()]{3,24})@([^\s@()]{2,24})[ \t]*(\([^\n]*\))?", v)) and any(m[1][i:i + 2].lower() in m[2].lower() for i in range(len(m[1]) - 1) if re.fullmatch(r"[\u4e00-\u9fff]{2}", m[1][i:i + 2])):
        v = m[1] + (m[3] or "")  # 「某地云朵LIVE@云朵现场(某区某路6号)」：后面是它自己的账号
    v = re.sub(r"^[ \t]*[▽△▼▲◇◆]+[ \t]*(?=\w)|(?<=\w)[ \t]*[▽△▼▲◇◆]+[ \t]*$", "", re.sub(r"^\W*(?i:in)[ \t]+(?=[\u4e00-\u9fff])", "", v))  # 「▽上海某某Livehouse▽」「📍In 某某空间」
    v = re.sub(r"(?<=\))@[^\s@()]{2,24}[ \t]*(?=$|\()", " ", v).strip()  # 「某某音乐空间(某某店)@某某空间」
    v = re.sub(r"(?<=\w)[ \t]*\((?:具体|详细)(?:地[址点]|位置|场地)[^()\n]*(?:下单|客服|私信|通知|联系|发送|公布|评论)[^()\n]*\)", "", v)  # 「某某乡(具体地址下单后客服发送)」
    v = re.sub(r"(?<=[\w)])[ \t]*\(已?(?:经)?确认[!~。]*\)", "", re.sub(r"(?<=[\w)])[ \t]+具体(?:位置|地[址点])[^\n()]{2,24}(?=\()", "", v))  # 「某某Livehouse(已确认!)」「某区某路122号 具体位置等过两天发布 但是就在这个(某某广场)」
    v = re.sub(r"(?<=\w{3})\s*[!~,，。]+\s*(?:期待|欢迎|等你|不见不散|我们).*$", "", v)  # 「龙湖天街EchoSpace!期待与你相遇」
    if v and (m := re.search(r"\s*(?:\.{3}|…)\s*全文\s*$", v)):  # 场地也只剩半截：括号里的地址断了的只留场地名
        v = v[:m.start()] if v.count("(") <= v.count(")") else v[:v.rindex("(")]
        v = v if len(re.sub(r"\W", "", v)) > 2 else ""
    v = re.sub(r"^(?:[\u4e00-\u9fff]{0,4}(?:地点|场地|会场|场馆|地址)(?:名称)?\s*:|(?:venue|address)\s*:|(?:20)?(?:\d\d[./年])?\d{1,2}[./月]\d{1,2}日?(?:\([^)]*\))?(?=\s*[\u4e00-\u9fffA-Za-z]))\s*", "", (v or "").strip(" :·・-"), flags=re.I)
    v = re.sub(r"^地点\W+|^in[ \t]*(?=[\u4e00-\u9fff])", "", v)
    v = re.sub(r"(?<=[\w)])[ \t]+地铁[近\d][^\s()]{1,12}站?$|(?<=\w)[ \t]*\([^()\n]{0,4}空调[^()\n]{0,4}\)[^\w)]*$", "", v)  # 「某某现场(某某店) 地铁近一号桥站」「某某(加装空调版)」
    v = re.sub(r"(?<=\w{3})\s+(?:(?:正式|盛大)?开[催演]|见)\W*$", "", v)  # 「日不落剧场 开催」
    v = re.sub(r"(?<=[\w)])\s*(?:免费停车|停车免费|提供停车位?)\W*$", "", v)  # 「某某乐园 免费停车」
    v = re.sub(r"(?<=[\w)])\s*(?:首次?(?:演出|披露|演)|初披露)\W*$", "", v)  # 「中大Mao(1号馆)首演」：新歌在那天首演
    v = re.sub(r"(?<=\S)\s*•\s*(?=\S)", "·", v)  # 「广州 •音乐唐人馆」
    v = re.sub(r"^[@•·\s\U0001F000-\U0001FAFF\u2600-\u27BF\ufe0f]+|[\s!\U0001F000-\U0001FAFF\u203c\u2600-\u27BF\ufe0f]+$", "", v)
    v = m[1] if (m := re.fullmatch(r"【([^【】]+)】", v)) else re.sub(r"】$", "", v) if "【" not in v else v
    v = re.sub(r"\)(?=(?:[\u4e00-\u9fff]{2,3}省)?[\u4e00-\u9fff]{2,3}市[\u4e00-\u9fff]{1,5}[区县])", ") ", v)  # 「某某空间(mini厅)某市某区某路8号」：场地和地址之间空一格
    return None if re.match(_LATER + r"|TB[AD]\b|[将將][于於]?[^\d]{0,8}(?:以|用|透過|通过)?(?:電郵|邮件|私信|短信|DM)", v, re.I) or _SENTENCE.search(v) or re.fullmatch(r"(?:演出|特典|出演|本场)?(?:[衣服][装裝]|时间|主题|成员|票价|嘉宾|阵容)\W*", v) else v or None  # 「演出地址: 🎀衣装:」：地址空着，后面是下一栏


_FREE = re.compile(r"(?m:^[^\w\n]*(?:票务|票价|门票)(?:信息|情报)?[^\w\n]*\n[^\w\n]*(?:无料|無料|免费)[^\w\n]*$)|(?m:^[^\w\n]*(?:(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?)?[^\w\n]*(?:完全|全场)(?:无料|無料|免费)[^\w\n]*$)|(?:无料|無料|免费|免票)(?:观演|入场|入場|进场|公演|路演|演出|参加|观看)|免费活动|入场免费|(?:首次|本场|此次|今天)(?:无料|無料|免费)场(?!地)|(?m:^[^\w\n]*🎫\ufe0f?[ \t]*:?[ \t]*演出(?:无料|無料|免费))|免费(?:的)?(?:次元|二次元|偶像|地偶)?(?:派对|拼盘)|(?<!\w)(?:购票|票价|门票|入场|票务)(?:方式)?\s*:\s*(?:无料|無料|免费)(?![ \t]*(?:[+➕]|\([^)\n]*[限需]))|^\W*(?:无料|無料|免费)\W{0,4}【|(?m:^[^\w\n]*观演\W{0,6}(?:无料|無料|免费)[^\w\n]*$)|(?m:^[^\w\n]*(?:🆓|🎫\ufe0f?\s*[:|]?\s*(?:无料|無料|免费)场?(?=\s|$)|free(?=[ \t]*(?:$|\(|入场))))|(?m:^[^\w\n]*(?:[\d①-⑨]{1,2}[^\w\n]*)?入[场場][ \t]*(?:无料|無料|免费)[^\w\n]*$)|(?<!\w)普(?:通|(?=票))[ \t]*(?:票|入场)?[ \t]*🎫?\ufe0f?[ \t]*:[ \t]*(?:🆓\ufe0f?[ \t]*)?(?:无料|無料|免费)(?![ \t]*[+➕])|观演[ \t]*free(?![a-z])|(?:全场|本场|全程|两天)均?(?:无料|無料|免费)(?![ \t]*(?:[+➕]|特典|周边|[^\n]{0,6}领))", re.I)
_CLUB = re.compile(r"仅限?会员制?[可能]?观演|(?:本场|本次|此次)[^\n,。]{0,4}仅限?会员|会员制[^\n,。]{0,4}观演|入场(?:方式|条件)?\s*:[^\n,。;]{0,12}(?<!非)会员入场(?!\s*(?:免|优先|[\d¥]))")
_BORN = re.compile(r"生[诞誕]|(?<!先)(?<!周年庆)生日(?![记常])|(?<![聖圣])[诞誕](?=[ \t·]*20\d\d)|birthday|\bb-?day\b", re.I)


def charged(prices: list[dict]) -> bool:
    """普通票是要钱的：VIP、前区、优先这些另说；有一档 0 元、0.01 元的，还是能免费进。"""
    return all(p["price"] >= 1 for p in prices) and any(not re.search("VIP|前区|优先|摄影", p["name"], re.I) for p in prices)


def _free_that_day(text: str, day: dt.date) -> str:
    """「06.05:【完全无料】」只说那一天：别的日子的这一行去掉。"""
    return re.sub(r"(?m)^[^\w\n]*(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])日?[^\w\n]*(?:完全|全场)(?:无料|無料|免费)[^\w\n]*$", lambda m: m[0] if (int(m[1]), int(m[2])) == (day.month, day.day) else "", text)


def is_free(text: str) -> bool:
    """不收门票的场次。「抽3位无料入场🎫」是奖品，不是整场免费。"""
    text = re.sub(r"(?<=[无無]料)\ufe0f", "", text)
    return any(not re.search(r"[抽揪送][^\n,，。]{0,8}$|(?:表演|参演|报名)[^\n,，。]{0,4}$|(?:cos|coser|考生|学生|女[性生]|儿童)[ \t]*$|凭[^\n,，。]{0,8}证(?:\([^()\n]*\))?[^\n,，。]{0,6}$", text[:m.start()], re.I) for m in _FREE.finditer(text))  # 「舞台招募:表演当日免票入场」说的是上台的人


def born(name: str | None) -> bool:
    """演出名里写明是谁的生日；「聖誕2026」不是。"""
    return bool(_BORN.search(unicodedata.normalize("NFKC", name or "")))


def _fete_day(name: str, text: str) -> bool:
    """这一场是不是谁的生日：只看演出名，和写着演出名的那一行小标题。"""
    if born(name) or len(name) > 2 and any(name in l and "生日快乐" not in l and _BORN.search(l) for l in text.split("\n")):
        return True
    if re.search(r"(?im)^\W*(?:[本这][场次]|当[日天]|活动)(?:还|也)?(?:特?设有?|含有?|包含|附有?|有)[^,，。\n]{0,30}(?:生日|生[诞誕])[ \t]*sp|^[^\n]{0,80}[。!][本这][场次](?:还|也)有[^,，。\n]{1,16}的(?:生日|生[诞誕])[ \t]*sp|^[^\n:@]{2,24}(?:生日|生[诞誕])[ \t]*sp[ \t]*专场[^\w\n]*$|^(?=[^\n]*/[^\n]*/)[^\n]*[/:][ \t]*[^/:\n]{1,16}[ \t]birthday[ \t]special[^\w\n]*(?:/|$)|^[^\w\n]*(?:\d{4})?[上下]部[ \t]*[·・|][^\n]*(?:生日|生[诞誕])[ \t]*(?:sp|祭)", text):  # 「🎂本场设有甲甲生日sp、乙乙生日sp」；嘉宾一栏里的「甲团/乙团/Momo Birthday Special」
        return True
    if (no := re.search(r"(?i)vol\.?[ \t]*\d[\d.]*", name)) and any(norm_name(no[0]) in (k := norm_name(l)) and (head := norm_name(name[:no.start()])) and head in k and re.search(r"(?i)(?:生日|生[诞誕])[ \t]*sp\W*$", l) for l in text.split("\n")):  # 票务那一行「某某&某某 vol.53 甲甲生日SP」
        return True
    rows = [l for l in text.split("\n") if re.search(r"\w", l)]  # 演出名正下方的副标题「甲甲&乙乙生日SP」「圣诞特别公演 × 甲甲生日SP」
    at = next((i for i, l in enumerate(rows[:8]) if len(name) > 2 and (name in l or len(norm_name(name)) > 5 and norm_name(name) in norm_name(l))), None)
    if re.search(r"\A(?:[^\n:@]{1,24}\n)?[^\w\n]*[^\n:@]{1,16}(?:20\d\d)?[ \t]*生[诞誕]祭[^\n:@]{0,24}\n\s*[&×+][ \t]*\n[^\w\n]*[^\n]{0,12}主[催办]", text):
        return True  # 「🍞莫莫 2026生诞祭·「某某」🍞」「&」「👁甲团主催·【某某 Fes Vol6】」
    rows = [re.sub(r"[ \t]*@\S+[ \t]*$", "", l) for l in rows]  # 「莫莫Momo生日sp🎂@莫莫Momo_甲团」
    return at is not None and any(len(l) <= 50 and re.search(r"(?:(?:生日|生[诞誕])\s*(?:sp|祭|会|(?:特别)?(?:公演|演出))|(?<=\w\w)生[诞誕])\W*$", l, re.I) and not re.search(r"[,，。:]|\d[月./]\d", l) for l in rows[at + 1:at + 3])


_HELD = re.compile(r"\d{1,2}:\d\d\s*在\s*@?([^\s,。!?@:]{2,20}?)\s*(?:举行|举办|开演)")  # 「20:00-21:30在@某某 举行」
_HOUSE = re.compile(r"(?:^|\n)\W{0,6}(?!票|购票|周边)([^\n:,。!?@]{0,20}(?<![A-Za-z])live\s*house(?![a-z])[^\n:,。!?@]{0,16})(?=\n|$)", re.I)
_BESIDE = re.compile(r"(?:^|\n)\W{0,4}(?:20\d\d\s*[./\-年]\s*)?\d{1,2}\s*[./\-月]\s*\d{1,2}\s*日?\s*(?:\([^)\n]*\))?\s*@\s*((?=[^\n]*(?:live|剧[场院]|空间|[场馆]|stage|中心))(?=[^\n]*[ \t]|(?:%s))[^\n@:]{3,30}?)[ \t]*(?=\n|$)" % "|".join(CITIES), re.I)  # 「2027/1/16 @ 南京1701 Live House」
_ADDRESS = re.compile(r"(?:^|\n)[^\w@]{0,4}((?![^\n(]*(?:票|券|切\(|秀动))[^\n(]{2,30}\([^)\n]*(?:市|(?<!评论)(?<!摄影)(?<!🍎)(?<!地)区)[^)\n]*\))")


_NOT_ROAD = r"(?:(?<=沈阳)(?=中街)|(?![东南西北中]?[一二三四]?(?:路|街|大道)|(?<=南京)[东西](?!\w)|(?<=苏州)河|(?<=中山)(?:公园|陵|堂|大学|医|纪念)))"  # 上海的「中山公园」；「南京西路」「某某馆 南京西」在上海；「沈阳中街」就是沈阳


_JAPAN = {"东京": "東京 东京 吉祥寺 新宿 渋谷 涩谷 秋葉原 秋叶原 下北沢 下北泽 池袋 歌舞伎町 六本木 代官山 原宿 恵比寿 高円寺 新木場", "大阪": "大阪 心斎橋 心斋桥 難波", "名古屋": "名古屋", "横滨": "横浜 横滨",
          "京都": "京都", "神户": "神戸 神户", "福冈": "福岡 福冈", "札幌": "札幌"}
_IN_JAPAN = re.compile("|".join(w for ws in _JAPAN.values() for w in ws.split()))
_TO_JAPAN = re.compile(r"日本(?:远征|遠征|公演|巡演|巡回)")
_JAPANESE = re.compile(r"\((?:月|火|水|木|金|土)(?:\W?祝)?\)|[ァ-ヶ]{2}|[ぁ-ん]{2}|円|各\s*1D|tiget\.net|livepocket|ticketdive|eplus\.jp|t\.pia\.jp")


def in_japan(venue: str | None, text: str, url: str | None = None) -> bool:
    """去日本演的：场馆写着「吉祥寺SEATA」；场馆不认得的，说了「日本远征」，日子、票价又是日本的写法。"""
    return bool(venue and not re.search("|".join(CITIES), venue) and not venue_city(venue) and (_IN_JAPAN.search(venue) or _TO_JAPAN.search(text) and _JAPANESE.search(f"{text} {url or ''}")))


def nippon(venue: str | None) -> str:
    """「吉祥寺SEATA」在东京。"""
    v = venue or ""
    return v if any(c in v for c in _JAPAN) else next((f"{c} {v}" for c, ws in _JAPAN.items() if any(w in v for w in ws.split())), v)


def venue_city(venue: str | None) -> str | None:
    key = norm_name(venue)
    return next((c for v, c in VENUE_CITY.items() if norm_name(v) in key), None) or next((c for d, c in DISTRICT_CITY.items() if re.search(d + "区(?!域)", venue or "")), None)


_BASED = r"[^\n，。；;|｜/]{0,10}?(?:偶像|地偶|idol|女团|团体|组合)"


def based(bio: str | None) -> str | None:
    """简介里写的是哪里的团：「杭州少女偶像团」「天津新生态女子偶像团」「常驻北京」。写了几个城市的说不准。"""
    bio = bio or ""
    if any(re.search(rf"(?:{'|'.join(CITIES)})市?\s*[/|｜、&＆和与·,，]?\s*{c}", bio) for c in CITIES):  # 「上海/杭州偶像团体」
        return None
    hit = {c for c in CITIES if re.search(rf"{c}(?:市|本土|本地|的)?{_BASED}|(?:常驻|位于|来自|坐标|根据地|活跃于|活动于)于?\W{{0,2}}{c}|{c}\W?所属", bio, re.I)}
    return hit.pop() if len(hit) == 1 else None


_PINYIN = {k: c for k, c in (x.split(":") for x in "guangzhou:广州 shanghai:上海 beijing:北京 shenzhen:深圳 hangzhou:杭州 nanjing:南京 wuhan:武汉 chengdu:成都 chongqing:重庆 changsha:长沙 fuzhou:福州 xiamen:厦门 zhengzhou:郑州 tianjin:天津 shenyang:沈阳 dalian:大连 qingdao:青岛 jinan:济南 "
                                               "hefei:合肥 kunming:昆明 nanning:南宁 guiyang:贵阳 harbin:哈尔滨 changchun:长春 wenzhou:温州 ningbo:宁波 suzhou:苏州 wuxi:无锡 xi'an:西安 xian:西安 taiyuan:太原 nanchang:南昌 shijiazhuang:石家庄".split())}
_SPELT = re.compile(rf"(?<![A-Za-z@_.\-])({'|'.join(_PINYIN)})(?![A-Za-z_])", re.I)  # 「Idol in FUZHOU Vol.68」


def find_city(*parts: str | None) -> str | None:
    for i, p in enumerate(parts):
        if not p:
            continue
        p = p.replace("北京时间", "")
        hit = min(((m.start(), c) for c in CITIES if c in p for m in re.finditer(("(?<!大)" if c == "上海" else "") + c + _NOT_ROAD, p)), default=None)
        if hit:
            return hit[1]
        if hit := venue_city(p):
            return hit
        if "大上海" in p:  # 郑州的大上海城
            return "郑州"
        if m := _TOWN.search(p):
            return m[1]
        if m := _COUNTY_AT.search(p):
            return _COUNTY[m[1]]
        m = re.search(r"(?:^|省|自治区|[^\u4e00-\u9fff])([\u4e00-\u9fff]{2,3})市(?=[\u4e00-\u9fff]{1,4}(?:区|县|市))", p) if i == 0 else None
        if m:
            return m[1]
        if m := re.search(r"\b(?:(Hong\s?Kong)|(Maca[uo])|(Taipei))\b", p, re.I):
            return ("香港", "澳门", "台北")[m.lastindex - 1]
        if m := _SPELT.search(p):
            return _PINYIN[m[1].lower()]
    return None


_LINEUP_HEAD = re.compile(
    r"^\W*(?:day\s*\d+\s*)?(?:[当本两双]日|本[次场期]的?|所有|全部)?(?:第[一二三四五六七八九十\d]+弹)?(?:参演|出演|助演|演出|登场|出席|参与|参加|活动|派对|地偶|地下|女子|乐队|偶像|嘉宾|特邀|团队(?=阵容|名单)|团体(?=阵容|名单))*(?:团体|团队|阵容|小?偶像|嘉宾|艺人|人员|名单|者)(?:如下)?(?:/环节)?"
    r"\s*(?:一览|名单|官宣|公开)?(?:\s*[及和与&]\s*(?:演出|出演|登场)?(?:时间表?|排期|顺序|特典))?(?:\([^)\n]*\))?(?!\s*[×✕✖])(?:(?:[^\w@×✕✖]+|(?=@))(?P<rest>.*))?$"
    r"|^(?:[^\s:,。@]{2,8}(?:参演|参与|出演)|特邀[^\s:,。@]{1,6})(?:团体|团队|阵容|偶像)\s*:(?P<rest3>.*)$"
    r"|^\W*(?:day\s*\d+\s*)?(?:(?:参演|出演|line\s*-?\s*up)(?!\s*(?:成员|人员|日期|时间|地[点址]|场[地次馆]))\s*[:|】\]]?|(?:cast|act|idol)\s*(?:[:|】\]]|$)|(?:groups?|guests?)\s*:)\s*(?P<rest2>.*)$",
    re.I,
)
_FIELD_LINE = re.compile(r"(?<![a-z])(?:open|start)(?![a-z])|(?:风格|曲风)\s*:|票|日期|(?<!\d)时间|地点|地址|场地(?!下|偶)|会场|venue|¥|\d{1,2}:\d{2}|https?://|另外|注意|特典|(?:预售|现场|早鸟|当日|全价|VIP)[ \t]*:?[ \t]*[¥￥]?\d{2}", re.I)


_SLOT = re.compile(r"^[^\w\n@]*@?((?![^\n]{0,8}(?:特典|物贩|入场|开场|终演|换场|休息|转场|撤场|彩排|演出|观众))[^\n]{2,30}?)[ \t|]+\d{1,2}:\d{2}[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2}[^\w\n]*$"
                   r"|^[^\w\n]*\d{1,2}:\d{2}[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2}[ \t]*[:|]?[ \t]*@?((?![^\n]{0,8}(?:特典|物贩|入场|开场|终演|换场|休息|转场|撤场|彩排|演出|观众))(?:[^\n:：]|(?<=[A-Za-z]):(?=[A-Za-z])){2,30})$", re.M)  # 「12:40-13:00 共鸣Re:Sonate」
_ROW = re.compile(r"^[^\w\n@]*(?:\d{1,2}[ \t]*\((?P<n1>[^()\n]{2,30})\)|@?(?P<n2>[^\n|]{2,30}?)[ \t|]+)[ \t]*(?P<a>\d{1,2}:\d{2})[ \t]*[-~–—]+[ \t]*(?P<b>\d{1,2}:\d{2})[ \t]*$"
                  r"|^[^\w\n]*(?P<a2>\d{1,2}:\d{2})[ \t]*[-~–—]+[ \t]*(?P<b2>\d{1,2}:\d{2})[ \t]*】?[ \t]*[:|]?[ \t]*@?(?P<n3>(?:[^\n:|]|(?<=[A-Za-z]):(?=[A-Za-z])){2,30})$", re.M)
_BREAK = re.compile(r"^[^\w\n]*(?P<a>\d{1,2}:\d{2})[ \t]*[-~–—]+[ \t]*(?P<b>\d{1,2}:\d{2})[ \t]*】?[ \t]*[:|]?[ \t]*(?P<n>[^\n]{2,40})$")
_NOT_ACT = re.compile(r"特典|[平终終前后後]特|物[贩販]|[入开進进]场|终演|换场|休息|转场|撤场|彩排|演出|出演|观众|时间|环节|见面|合影|拍摄|宅舞|大赛|抽奖|签售|暂休|\d:\d")


_FROM_TO = r"\d{1,2}:\d{2}[ \t]*[-~–—]+[ \t]*\d{1,2}:\d{2}"
_TAGGED = re.compile(rf"^(?P<l>[^\w\n@]*(?:{_FROM_TO}[ \t]*】?[ \t]*[:|]?[ \t]*)?[^\s@:|][^\n@:|]{{1,40}})(?P<at>@[^\s@()]{{2,40}}(?:\([^\s@()]*\))?)(?P<r>(?:[ \t|]+{_FROM_TO})?)$")  # 「15:15-15:30 某团fluffy@某团_Fluffy」：账号只有一个，前面写着名字；「1(某团@某团) 21:30-21:50」括号里的不拆


def find_table(text: str) -> list[tuple[int, int, str, bool]]:
    """正文里一行一组、一组接一组的排期：「1(甲) 21:30-21:50」「【20:30-20:50】:乙」→ [(几点上, 几点下, 团名, 是不是团)]。
    抽奖、倒计时这些环节也留着，前后才接得上。中间断开的不算，那是自己的行程；五组以上的，歇一会儿不要紧。"""
    rows, mins = [], lambda t: int(t.split(":")[0]) * 60 + int(t.split(":")[1])
    for line in text.split("\n"):
        line = re.sub(rf"\({_FROM_TO}\)\s*$", lambda m: f" {m[0].strip()[1:-1]}", line).rstrip()  # 「@某团 (20:00-20:20)」
        m = _ROW.match(tag["l"] + tag["r"] if (tag := _TAGGED.match(line)) else line)  # 量名字多长，不连后面的账号
        name = (m["n1"] or m["n2"] or m["n3"]).strip() if m else ""
        act = bool(name) and not _NOT_ACT.search(name)
        if not act and not (m := _BREAK.match(line)):
            continue
        a, b = (mins(m["a"] or m["a2"]), mins(m["b"] or m["b2"])) if act else (mins(m["a"]), mins(m["b"]))
        a += 1440 if rows and a < rows[0][0] - 360 else 0  # 过了零点
        bye = "+解散SP" if act and re.search(r"[+＋➕]\s*(?:解散|毕业|卒业)(?:sp|公演)?$", name, re.I) and "解散" in name else ""  # 最后一场，写在名字后面
        rows.append((a, b + 1440 if b < a % 1440 or a >= 1440 else b, (clean_group(name + (tag["at"] if tag else "")) or name) + bye if act else m["n"].strip(), act))
    acts = [i for i, r in enumerate(rows) if r[3]]
    long = [rows[i][1] - rows[i][0] for i in acts]
    if len(acts) < 2 or any(not 5 <= x <= 60 for x in long) or 3 * sum(x < 10 for x in long) > len(long):  # 开场的暖场可能只有五分钟
        return []
    first, last = acts[0], acts[-1]
    rest = 30 if len(acts) >= 5 else 0
    if any(not 0 <= y[0] - x[1] <= rest for x, y in zip(rows[first:last], rows[first + 1:last + 1])):
        return []
    while last + 1 < len(rows) and 0 <= rows[last + 1][0] - rows[last][1] <= 60:
        last += 1
    return rows[first:last + 1]


def find_rows(text: str) -> list[tuple[int, str]]:
    """上面那张表里的团：[(几点上台, 团名)]。"""
    return [(a, n) for a, _, n, act in find_table(text) if act]


_NOT_LINEUP = {*CITIES, "Special", "SPECIAL", "关注", "转发", "点赞", "评论", "收藏"}


_HALF = re.compile(r"\n[^\w\n]*(?:\n[^\w\n]*)*(?:[上下]半?[部场]|第?[一二三1-3]部|[昼夜日][部场])\s*(?:\([^)\n]*\))?\s*:\s*(?=[^\n/]*/[^\n/]*/)")  # 「上半部(一部) : 甲 / 乙 / 丙」空一行「下半部(二部) : 丁 / …」


_DJS = re.compile(r"^\W*(?:参演|特邀|出演|嘉宾|暖场|本场)*[ \t]*DJs?[ \t]*(?:阵容|嘉宾|名单)?[ \t]*(?:[:|】\]][ \t]*(?P<rest>.*))?$", re.I)


def find_djs(text: str) -> list[str]:
    """「参演DJ」下面 @ 的几位是放歌的，不是上台的团。"""
    out, on = [], False
    for line in unicodedata.normalize("NFKC", text).split("\n"):
        if m := _DJS.match(line.strip()):
            on, line = True, m["rest"] or ""
        elif on and line.strip() and not re.match(r"\W*@", line):
            on = False
        out += split_names(line) if on and line.strip() else []
    return out


_PROSE = re.compile(r"无[料票]入[场場]|免费入场|无需(?:预约|购票|报名)|请(?:大家|各位|您|勿|合理|关注)|赠送|抽[奖取一两二三四五六七八九十\d]|(?:购[买票]|取票)(?:方式|渠道|平台)|不退不?|禁止|不可抗力|捐赠|欢迎大家|享受|奖池|(?:本|此)[场次](?:演出|活动|特调|入场)|敬请谅解|不见不散|(?:[现那]场|到时候?)见[!~。]")  # 名单下面接着写的说明

_CHATTER = re.compile(r"[,，。;；]|[\u4e00-\u9fff][!！~～…]+\W*$|[一-鿿]{9,}|红包|福利|放送|领取|一起|我们|你们|大家|快乐|感谢|期待|欢迎|注意|规则|须知|说明")  # 像在说话，不像团名


_BANDS = re.compile(r"\W*乐队(?:阵容|名单|团体|嘉宾)")


# 「参加地偶:」「出席小偶像名单」「地偶part:」「with:」「[所有出演嘉宾/出演グループ]:」都是「参演团体:」
_ALIAS = re.compile(r"^[^\w\n@]*(?:(?:参加|参演|出演|演出)(?:地偶|组合|顺序)[ \t]*:|(?:出席|参演|参加)?小偶像名单(?:[ \t]*\([^)\n]*\))?[ \t]*:?|地偶[ \t]*part[ \t]*:|with[ \t]*:|(?:所有)?[出参]演嘉宾[ \t]*/[ \t]*[^\n\]:/]{2,8}\][ \t]*:?)", re.I)
_CREW = re.compile(r"(?m)^[^\w\n@]*(?P<h>(?:本[场次日])?(?:参[与加演]|出[席演]|演出|登场|到场|当日|活动)*成员|(?:出席|到场)人员|(?:策划|执行|主[办催]|承办|协办|协力|出品|统筹)+(?:方|单位)?)(?:名单|微博|一览)?(?:[ \t]*\([^)\n]*\))?(?:[ \t]*[:|】\]][^\n]*|[^\w\n]*(?=\n[^\w\n@]*@)|[ \t]*@[^\n]*)(?:\n[^\w\n@]*@[^\n]*)*")
_SAME = re.compile(r"(?:official|offical|offcial|idols?|live|project|group|girls|team|info|band|公式|地下?偶像?|(?:女子|地下)?偶像(?:团体|组合)?|组合|乐队|%s)" % "|".join(CITIES))


def _mates(names: list[str]) -> bool:
    """「@甲_某团 @乙_某团 @丙_某团」：过半都带着同一个团名，是团里的几个人，不是几个团。"""
    seen: dict[str, int] = {}
    for n in names:
        for k in {norm_name(x) for x in re.split(r"[_\-]", n)} if re.search(r"[^_\-][_\-]+[^_\-]", n) else ():
            if len(k) >= 2 and not _SAME.fullmatch(k):
                seen[k] = seen.get(k, 0) + 1
    top = max(seen.values(), default=0)
    return top >= 3 and top * 2 > len(names)


_DAY_NUMS = r"(?:\d{1,2}[月./])?\d{1,2}[ \t]*[日号]?(?:[ \t]*[/、&,+和][ \t]*(?:\d{1,2}[月./])?\d{1,2}[ \t]*[日号]?)*"
_DAYS_TAG = re.compile(rf"(?P<n>@[^\s@]*?|[^/／、|，,\n@]*?)[ \t]*\((?P<d>[仅只限]?[ \t]*{_DAY_NUMS})[ \t]*(?P<x>限定|only|[出参]演|出席)?\)", re.I)
_DAYS_LED = re.compile(rf"^\W*(?P<d>[仅只限]?[ \t]*{_DAY_NUMS})(?:限定)?[ \t]*:(?=[^\n]*[^\W\d])")


def _today(text: str, d: dt.date, days: list[dt.date]) -> str:
    """几天的活动，名单里写着「甲团(5日/6日)」「乙团(28日限定)」「丙团(仅27)」「仅20日:丁团/戊团」：这一天不来的去掉。"""
    nums = {x.day for x in days}

    def which(m: re.Match) -> set[int]:
        got = {int(x) for x in re.findall(r"(?<![\d月.])(?<!\d/)(?:\d{1,2}[月./])?(\d{1,2})(?![\d月./]\d?)", m["d"])}
        return got if re.search(r"[日号仅只限]", m[0]) and got <= nums else set()
    out, led, off, tags = [], False, False, re.findall(r"(?m)^[^\w\n]*(\d{1,2})[ \t]*[.月/][ \t]*(\d{1,2})日?[ \t]*(?:\([^)\n]{1,6}\))?[ \t]*[:;][ \t]*$", text)
    marks = {(x.month, x.day) for x in days} if len(days) > 1 and len(tags) == len(days) and {(int(a), int(b)) for a, b in tags} == {(x.month, x.day) for x in days} else ()  # 「团队阵容:」下面「4.4:」一份、「4.5:」一份
    text = re.sub(r"(?m)(@\S+)[ \t]*【(?:0?[1-9]|1[0-2])[./](\d{1,2})】", r"\1 (\2日)", text)  # 「@甲团_Official 【06.13】」：只来这一天
    for line in re.sub(r"【([仅只限][^】\n]{1,12}|[^】\n]{1,12}(?:限定|only))】", r"(\1)", text, flags=re.I).split("\n"):
        if marks and (m := re.fullmatch(r"[^\w\n]*(\d{1,2})[ \t]*[.月/][ \t]*(\d{1,2})日?[ \t]*(?:\([^)\n]{1,6}\))?[ \t]*[:;][ \t]*", line)):
            off = (int(m[1]), int(m[2])) != (d.month, d.day)
            continue
        off = off and bool(line.strip())
        if off:
            continue
        if (m := _DAYS_LED.match(line)) and (got := which(m)):
            while led and out and not out[-1].strip():
                out.pop()  # 「19&20日:」和「仅20日:」中间隔着空行，还是同一份名单
            led = True
            if d.day not in got:
                continue
            line = line[m.end():]
        left = _DAYS_TAG.sub(lambda m: m[0] if not (got := which(m)) else m["n"] if d.day in got else "", line)
        if re.search(r"\w", left) or not re.search(r"\w", line):  # 一行一个团的，整行都去掉了就不留空行：空行会被当成名单到头了
            out.append(left)
    return "\n".join(out)


_TOGETHER = re.compile(r"(?m)^[^\w\n]*((?:[^\n、。!?,，:]{2,24}、){3,}[^\n、。!?,，:]{2,24}?)[ \t]*[将会]?(?:共同|一同|一起)(?:参与|参演|出演|登场|带来)")  # 「甲、乙、丙、丁 将共同参与本次企划」


_TORN = re.compile(r"[^\s/|、,@]*[ \t]*(?:\.{3}|…)[ \t]*全文\s*$")  # 没拿到全文的帖，最后一个名字多半只剩半截


_IDOLS_ROW = re.compile(r"^[^\w\n]*(?:地下|女子)?(?:偶像|地偶)(?:团体)?[ \t]*:[ \t]*(?=\w)")
_BANDS_ROW = re.compile(r"^[^\w\n]*(?:ACG|二次元|动漫)?[ \t]*乐队[ \t]*:[ \t]*(?=\w)", re.I)


def find_lineup(text: str, loose: bool = False) -> list[str]:
    """loose：确定是演出帖了，没有小标题的「甲/乙/丙/丁」「甲 × 乙 × 丙」也算。"""
    text = re.sub(r"(?m)^([^\w\n@]*)(?:地下偶像|地偶|偶像团体)[ \t]*(?=@)", r"\1", _TORN.sub("", text))  # 「🌟地下偶像@甲团 |@乙团 … 🌟ACG乐队@丙 …」
    text = re.sub(r"(?m)^[^\w\n]*【(?:人气|特邀|参演|出演)?(?:地偶|地下偶像|偶像团体)】[ \t]*((?:@[^\s@、,，/]+[ \t]*[、,，/]?[ \t]*){3,})[^\n]*$", lambda m: "参演团体:\n" + "\n".join(re.findall(r"@[^\s@、,，/]+", m[1])) + "\n", text)  # 「【人气地偶】@甲团 、@乙团 …,专场演出+特典会确定!」
    text = re.sub(r"(?m)^([^\w\n@]*@[^\s@]+_official)[ \t]+[A-Z]{1,3}[∞+][ \t]*$", r"\1", text, flags=re.I)  # 「@某某_Official PM∞」
    text = re.sub(r"(?m)(@[^\n]*?)[ \t|]*[^\w\s@]*(?<![^\W_])(?:ACG|二次元|特邀)?[ \t]*(?:乐队|(?:Anison[ \t]*)?DJs?|VJ)[ \t]*:?[ \t]*@[^\n]*$", r"\1", text, flags=re.I)
    text = re.sub(r"(?m)^([^\n@():]{2,20}?)[ \t]*\((?:[^\w\n@()]*@[^\s()@]+[ \t]*){2,}\)[ \t]*$", r"\1", text)  # 「某某组合 (@莫莫 @琉璃)」
    text = re.sub(r"(?m)^[^\w\n]*(?:演出)?时间[ \t]*[/&和及][ \t]*((?:参演|出演|演出)?(?:嘉宾|团体|阵容|名单))[^\w\n]*\n[^\n]*\d{1,2}:\d{2}[^\n]*\n", r"\1:\n", text)  # 「【演出时间/参演嘉宾】」下面先写几点开演，再一行一个团
    text = _HALF.sub("\n", text)
    if re.search(r"(?mi)^[^\w\n]*(?:idol|地下偶像|地偶|偶像)[】\]:\s]*$", text):  # 「【IDOL】:」「【DJ】:」「【唱见】:」分开列的，只收前面那份
        text = re.sub(r"(?msi)^[^\w\n]*(?:DJ|VJ|唱见|舞见|歌见|歌手|coser)[】\]:\s]*\n.*?(?=^[^\w\n]*【|^[^\w\n]*(?:票|时间|地[点址]|主办)|\n[ \t]*\n[^\w\n@]*[【\[]|\Z)", "\n", text)
    text = _CREW.sub(lambda m: m["h"] + ":", text)  # 「出席成员:」下面 @ 的是团里的人，「策划执行」下面 @ 的是主办
    lines, found, one = [_ALIAS.sub("参演团体:", l) for l in text.split("\n")], [], []
    if all(any(r.match(l) for l in lines) for r in (_IDOLS_ROW, _BANDS_ROW)):  # 「ACG乐队:甲/乙」「地下偶像:丙/丁」各占一行
        lines = [_IDOLS_ROW.sub("", l) for l in lines if not _BANDS_ROW.match(l)]
    if any(re.match(r"\W*(?:参演|出演|演出)(?:地下|女子)?(?:偶像|地偶)(?:团体)?\W*$", l) for l in lines):  # 「参演乐队:」「参演偶像团体:」分开列的，只收后面那份
        lines = ["乐队阵容:" if re.match(r"\W*(?:参演|出演|演出)乐队\W*$", l) else l for l in lines]
    for i, line in enumerate(lines):
        m = _LINEUP_HEAD.match(line)
        if not m or re.match(r"\s*#[^\s#]+[ \t]+#", line) or _BANDS.match(line) or m["rest2"] and re.match(r"\W*\d{1,2}:\d{2}", m["rest2"]):  # 「出演 12:20〜12:40」写的是几点上台
            continue
        chunk = [(m["rest"] or m["rest2"] or m["rest3"] or "").strip()]
        rest = lines[i + 1:]
        for j, nxt in enumerate(rest):
            nxt = re.sub(r"^([^\w\n]*)\d\d:\d\d(?=@)", r"\1", nxt.strip())  # 「23:11@贰叁壹壹」：团名就叫这个
            if not nxt:
                # 空行后面还是 @名单，或是「5号厅:」这种分厅小标题，就接着读
                following = next((l.strip() for l in rest[j:] if l.strip()), "")
                airy = not rest[0].strip() and 1 < len(following) <= 24 and not re.search(r"[:。!?…#]|网页链接", following) and not _FIELD_LINE.search(following) and not _DATE.search(following) and not _is_heading(following) \
                    and sum(bool(a.strip()) == bool(b.strip()) for a, b in zip(rest[:j + 2], rest[1:j + 2])) == 0  # 从头就是空一行写一个团
                if any(chunk) and not (airy or following.startswith("@") or re.fullmatch(r"[^\s:]{1,8}:", following)):
                    break
                continue
            if _BANDS.match(nxt) or any(chunk) and re.match(r"\W*(?:主办|承办|协办|出品|策划|执行|统筹|场地支持|(?:特别)?鸣谢|(?:(?:特别|互动)环节|(?:[现本][场次])?(?:MC|主持人?))\s*:)", nxt, re.I):
                break
            if any(chunk) and re.match(r"\W*(?:本[场次日])?(?:出席|登场|参加|出演|参演|到场)(?:成员|人员)(?:名单)?\s*:", nxt):  # 接着写的是主办团自己来的人
                break
            if re.match(r"\W*(?:出[席演]|演出|表演|本场)?(?:曲目|歌单|服装|衣装|setlist)[ \t]*(?:单)?[ \t]*(?::|$)", nxt, re.I):  # 「出席人员:@甲 @乙」下面是「出席曲目:」
                break
            if any(chunk) and re.match(r"[^\w\n]*[📍📌🚩⏰🎫🎟]", nxt):  # 「Guest:甲团」下面一行就是场地
                break
            if any(chunk) and re.match(r"\W*SP(?:环节|舞台|阶段)?[^\n:@]{0,6}嘉宾\W*$", nxt, re.I):  # 「SP环节特邀嘉宾」「▷SP特邀嘉宾:」下面 @ 的是一个个人
                break
            if re.fullmatch(r"[^\s:@]{1,8}:", nxt) and not _FIELD_LINE.search(nxt) and not re.search("生日|生[诞誕]|毕业", nxt):
                continue
            if (h := _LINEUP_HEAD.match(nxt)) and h["rest2"] is None:  # 下一个「地偶阵容:」小标题
                break
            if any(chunk) and (_DJS.match(nxt) or re.search(r"麻烦|求转|帮转|板板", nxt)):  # 「@某某bot @某某揭示板 麻烦各位转发~」
                break
            if any(chunk) and "@" not in nxt and _PROSE.search(nxt):
                break
            if "@" not in nxt and len(c := [x for x in chunk if x]) >= 2 and all(re.match(r"\W*@", x) for x in c) and _CHATTER.search(nxt) and norm_name(clean_group(nxt)) not in _homes():
                break  # 一行 @ 一个团，下面没空行就接着写「新年的红包,一人一份哦~」
            if any(chunk) and re.match(r"🎂|[^@]*生日|\W*祝\W*@[^\n]*快乐", nxt):  # 名单下面的「🎂小弥、四白生日」
                bare = re.sub(r"\([^()]*(?:生日|生[诞誕])[^()]*\)|^[^\w(]+|[^\w)!]+$", "", re.sub(r"\([^()]*(?:生日|生[诞誕])[^()]*\)", "", nxt)).strip()
                after = rest[j + 1].strip() if j + 1 < len(rest) else ""
                if len([c for c in chunk if c]) >= 3 and bare and not re.search("生日|生[诞誕]|[、,，]", bare):
                    chunk.append(bare)  # 「🎂甲团🎂(莫莫生日SP)」也是名单里的一家
                    continue
                if len([c for c in chunk if c]) >= 3 and re.fullmatch(r"[^\n、,，]{2,14}生日\s*sp\W*", nxt, re.I) and 1 < len(after) <= 24 and not re.search(r"[:。!?…#,，、]|网页链接", after) and not _FIELD_LINE.search(after) and not _DATE.search(after) and not _is_heading(after):
                    continue  # 「莫莫生日SP」夹在名单中间，下面还有团
                if len([c for c in chunk if c]) >= 3 and re.fullmatch(r"\W*下半场\W*", next((l for l in rest[j + 1:] if l.strip()), "")):
                    continue  # 「9.莫莫生日SP@莫莫」是上半场最后一个，「下半场:」还有一份
                break
            if not re.match(r"\W*@", nxt) and (_FIELD_LINE.search(nxt) or _DATE.search(nxt) or (len(nxt) > 60 and not re.search(r"[/／、|，,]|@[^@]+@", nxt))):
                break
            chunk.append(nxt)
        if not re.search(r"[/／、|，,@]", "".join(chunk)) and sum(len(c.split()) >= 3 for c in chunk) >= max(2, len([c for c in chunk if c]) / 2):  # 一行写好几组，只用空格隔开
            chunk = [n for c in chunk for n in re.split(r"\s+(?!(?:one|two|three)(?![a-z]))", c.strip(), flags=re.I)]  # 「Reset Two」是一家
        names = split_names("\n".join(c for c in chunk if c))
        if _mates(re.findall(r"@([^\s@/、|，,]+)", "\n".join(chunk)) or names):
            continue
        if len(names) >= 2:
            if re.search(r"等\W*$", "".join(chunk)):  # 「参演团体:甲 / 乙 / 等」，后面排期里还有别家
                names = split_names("\n".join([*names, *(n for _, n in find_rows(text))]))
            found.append(names)
        elif names and m["rest"] and re.match(r"\W*(?:参演|出演|演出)团体", line) and norm_name(names[0]) in _homes():
            one = one or names  # 「参演团体:甲团 (新成员披露)」：就她们一家
        elif names and re.search(r"(?:特邀|飞行|演出|参演)[^\n]{0,4}嘉宾|(?:特邀|飞行)[^\n]{0,4}(?:团体|组合)", line) and "@" in "".join(chunk):
            one = one or names  # 「特邀嘉宾团体:」只请了一家
    if found:
        names = max(found, key=len)
        if one and len(found) == 1 and len(names) < 4:  # 「参演团体:甲团、乙团」「特邀演出嘉宾:@丙团」
            names = [*names, *(n for n in one if norm_name(n) in _homes() and norm_name(n) not in {*map(norm_name, names)})]
        if len(names) > 4 and len(rows := split_names("\n".join(n for _, n in find_rows(text)))) > 4 and len(mine := {*map(norm_name, names)}) * .7 <= len(mine & {*map(norm_name, rows)}):  # 名单里漏写的一家，时间表里排着
            names = [*names, *(n for n in rows if norm_name(n) not in mine and norm_name(n) in _homes())]
        if new := re.search(r"(?m)^[^\w\n@]*(?:新(?:的)?团体?)[ \t]*(?:初?披露|首次?登场)\W*\n((?:[^\w\n@]*@[^\n]+(?:\n|$)){1,6})", text):  # 名单下面另起一段「新团体初披露」
            names = split_names("\n".join([*names, new[1]]))
        if len(both := [clean_group(a) for a in re.findall(r"@([^\s@]{2,40})", (re.search(r"(?m)^[^\w\n]*联合主[催办]\W*((?:\n[^\w\n@]*@[^\n]+){2,4})", text) or ["", ""])[1])]) > 1 and all(norm_name(n) in _homes() for n in both):
            names = split_names("\n".join([*both, *names]))  # 「联合主催:」下面是两个团自己
        return names
    # 没有「阵容」小标题，直接一行一个 @
    tags = re.findall(r"(?:^|\n)\s*((?:[^\n@]{1,20}[ \t])?[^\w\n@]{0,4}@[^\s@【]{2,40})[ \t]*(?:[^\w\s@()【】]{0,4}[ \t]*(?:【[^】\n]{1,8}】|\([^()\n]{1,30}\)|\(\s*(?:特邀|SP)?(?:助演|嘉宾|飞行|支援)[^()\n]{1,120}\)))?\s*(?=\n|$)", text)
    tags = [t for t in tags if not (re.search(r"@\S*(?:剧[场場]|live\s*house)\W*$", t, re.I) and stage_at(t))]  # 「@某某剧场」是在哪演
    names = split_names("\n".join(tags)) if len(tags) >= 3 and not _mates([t.split("@")[1].split("(")[0] for t in tags]) else []
    if not names and (run := max(re.findall(r"(?:(?:^|(?<=\n))[^\w\n@]*[^\n@:,，。]{2,24}@[^\s@]{2,40}[ \t]*(?:\n|$)){5,}", text), key=len, default="")) and not _mates(re.findall(r"@([^\s@]+)", run)):  # 「🐱甲团@甲团_official」一行一个，连着五行以上
        names = split_names(run)
    if len(names) >= 3:  # 一串 @ 里夹着一家没有 @ 到的，认得出是团才收
        plain = [l.strip() for a, l in zip(lines, lines[1:]) if "@" in a and l.strip() and "@" not in l and norm_name(clean_group(l)) in _homes()]
        names = split_names("\n".join([*names, *plain])) if plain else names
    if loose and not names and (row := max((l for l in lines if len(re.findall(r"@[^\s@]{2,40}", l)) >= 4 and len(re.sub(r"@[^\s@]{2,40}|\W", "", l)) <= 6), key=len, default="")) and not _mates(re.findall(r"@([^\s@]{2,40})", row)):  # 「课程参与」下面一行里 @ 了八家
        names = split_names(re.sub(r"\s*@", "\n@", row))
    slots = [a or b for a, b in _SLOT.findall(text)]  # 「团名 17:00-17:15」一行一个的演出排期
    if names and "@" in text and len(rows := split_names("\n".join(n for _, n in find_rows(text)))) > len(names) and {*map(norm_name, names)} <= {*map(norm_name, rows)}:
        names = rows  # 排期里有几家没有 @ 到
    if not names and len(slots) >= 4:
        names = max(split_names("\n".join(slots)), split_names("\n".join(n for _, n in find_rows(text))), key=len)  # 「某团fluffy@某团_Fluffy」这样的行，上面那条规则嫌名字太长
    if not names:
        names = split_names("\n".join(n for _, n in find_rows(text)))
    teams = re.findall(r"^[^\n:]{0,6}[A-Fa-f一二三四]组\s*:\s*([^\n]+[、/][^\n]+)$", text, re.M)  # 「A组:甲、乙」「B组:丙、丁」
    if not names and len(teams) >= 2:
        names = split_names("\n".join(teams))
    if not names and (m := _TOGETHER.search(text)):
        names = split_names(m[1])
    if loose and not names and (row := next((l for l in lines if l.count("|") >= 3 and re.search(r"(?:排名|排序|顺序)?不分(?:先|前)", l)), "")):  # 「甲|乙|丙|丁(排名不分前后)」没有小标题
        names = split_names(re.sub(r"\([^()]*不分[^()]*\)|^[^\w(]+", "", row))
    for line in [re.sub(r"^\W*(?:live|偶像|地偶|演出|参演)*(?:guest|嘉宾)s?[ \t]*:[ \t]*", "", l, flags=re.I) for l in lines] if loose and not names else []:
        if re.match(r"\W*(?:(?:活动|演出)?(?:内容|流程|环节|项目|形式|名称?)|场次|主题|标题)\s*:", line):
            continue  # 「活动内容:地偶拼盘/舞台展示/随机舞蹈」
        for sep, least in ((r"\s*[/／]\s*", 4), (r"\s+[×xX✕✖]\s+", 3)):
            parts = re.split(sep, line.strip())
            if parts[0].count("|") == 1 and "|" not in "".join(parts[1:]) and "×" in sep:
                parts[0] = parts[0].split("|")[1].strip()  # 「S³ | 甲 × 乙 × 丙」前面是这次联动的名字
            if len(parts) >= least and all(re.search(r"\w", x) and len(x) <= 28 for x in parts) and not re.search(r"\d\s*[:元]|[×xX]\s*\d|[¥。?]|(?<![A-Za-z])!(?![A-Za-z])|!(?![A-Za-z]|\s*[/／]|\s*$)|票|时间|特典|入场|合影", line) \
                    and not set(parts) & _NOT_LINEUP and (len(parts) < 4 or sum(bool(re.search(r"[A-Za-z\u3040-\u30ff]", x)) for x in parts) >= 2):  # 城市、曲风、抽奖步骤也这样写
                names = max(names, split_names("\n".join(parts)), key=len)
    if not names and not one and len(rows := re.findall(r"(?m)^[ \t]*([☑✅✔✓]\ufe0f?[ \t]*[^\n:,，。!?@#]{2,24})$", text)) >= 3 and re.search("地偶|偶像|阵容|团体", text) and all(not re.search(r"\d\s*[元张份人枚]|[券票]|免费|特典|合影|抽|送|购|时间", r) for r in rows):
        names = split_names("\n".join(re.sub(r"^\W+", "", r) for r in rows))  # 「☑甲团」一行一个，打着勾
    if loose and not names and not one and (m := _lone_row(text)):
        return split_names(m[5])
    if loose and not names and not one and (row := next((c for l in lines if len(c := [clean_group(x) for x in l.split("、")]) >= 5 and sum(norm_name(x) in _homes() for x in c) >= max(3, len(c) // 3)), None)):
        return split_names("、".join(row))  # 日期下面一行「甲、乙、丙、丁、戊」，有几家是认得的团
    return names or one or (_two_men(text) if loose else [])


_TWO_MEN = re.compile(r"(?mi)^(?:[^\n]*[|「『【~《])?[^\w\n]*(?:\d{1,2}月\d{1,2}日[ \t]*)?([^\W\d][^\n|「『【~《》】』」:,，。@]{1,24}?)(?:[ \t]*[×✕&][ \t]*|[ \t]+x[ \t]+|(?<=[\u4e00-\u9fff])x(?=[\u4e00-\u9fff]))([^\W_][^\n|「『【~《》】』」:,，。@]{1,24}?)[^\w\n]{0,4}(?:(?:winter|summer|spring|autumn|first|1st)[ \t]+)?(?:双团|2[ \t-]?man|two[ \t-]?man)")


def _two_men(text: str) -> list[str]:
    """「甲团 × 乙团 Two Man Live」「甲团×乙团 双团演出」：没有另写名单，就是这两家；至少有一家是认得的团。"""
    for m in _TWO_MEN.finditer(text):
        two = [clean_group(x.strip()) for x in m.groups()]
        if any(norm_name(x) in _homes() for x in two) and all(len(x) > 1 and not bad_title(x) for x in two):
            return split_names("\n".join(two))
    return []


_PLACE = "|".join([*CITIES, *TOWNS])
# 团从哪来：「某团(山东)」「某团 (JP)」
_FROM = "|".join([*CITIES, *TOWNS, *"山东 山西 河南 河北 湖南 湖北 广东 广西 江苏 浙江 安徽 福建 江西 四川 云南 贵州 陕西 甘肃 青海 海南 辽宁 黑龙江 内蒙古 宁夏 新疆 西藏 东北 台湾 日本 韩国 中国".split(),
                  *"JP KR TW HK CN SH BJ GZ SZ CD HZ NJ WH CQ TJ XA".split()])
_ONLY_DAYS = r"\([^()]*(?:\d[日号]|[仅只限]\s*\d{1,2}(?=\)))[^()]*\)"  # 「某团(28日限定)」「某团(5日/6日)」「某团(仅27)」：哪天来
_SUFFIX = re.compile(r"(?<=..)[\s_\-]+(?:地下|女子)?偶像(?:团体|组合)$|(?<=[A-Za-z]{2})(?:地下|女子)偶像(?:团体|组合)?$")


@functools.lru_cache(50000)
def clean_group(name: str) -> str:
    """@BubbleLabo_Official → BubbleLabo，方便和秀动、批文里的写法对上。"""
    name = re.sub(r"(?<=\w)[ \t]+\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*$", "", name)  # 「@某团_Official 19:20-21:00」
    name = re.sub(r"(?i)(?<=\w)[ \t]*\([^()]{0,16}(?:(?<![a-z])sp(?:ecial)?|生日|生[诞誕]|首演|首秀|披露)[^\w()]*\)[ \t]*$", "", re.sub(rf"(?i)(?<=\w)[ \t]*\((?:{'|'.join(CITIES)})\)[ \t]*[^()\s]{{1,8}}(?:生日|生[诞誕])[ \t]*sp[ \t]*(?:\([\d./月日]+\))?[ \t]*$", "", name))  # 「@甲团_official (莫莫 🎂sp)」「甲团(重庆)莫莫生日sp(11.16)」
    n = re.sub(rf"\s*\({_FROM_TO}\)\s*$", "", re.sub(r"^\s*\((?:%s)\)\s*" % "|".join(CITIES), "", name))
    n = re.sub(r"^\W*(?:\d{3,4}|\d{1,2}:\d{2})\s*[-~–]+\s*(?:\d{3,4}|\d{1,2}:\d{2})\s+|^\W*(?:团体?|乐队|地偶|主演|嘉宾|特[别邀](?:邀请|嘉宾|团体)|ゲスト|guests?)\s*:\s*|^\W*乐队[ \t]+(?=\w\S)", "", n, flags=re.I)  # 「ゲスト:某团」
    n = re.sub(r"(?i)(?<=\w\w)[ \t]+解散[ \t]*sp$", "", n)  # 「某某酱 解散sp」
    n = re.sub(r"(?<=\w)[_\-](?:official|offical)(?=[ \t]+(?:训练生|练习生|研修生|预备生)$)|(?<=\w)[_\-]公式$", "", n, flags=re.I)  # 「某某_official 训练生」「某某_公式」
    n = re.sub(rf"\s*(?:{_ONLY_DAYS}|\([^()]*(?:按[^()]{{0,6}}顺序|不分先[后後]|不分前后|无先[后後])[^()]*\)|\(debut\))\s*$", "", n, flags=re.I)  # 「某团 (排名不分先后)」
    n = re.sub(r"(?<=\w\w)\s*\([^()]*(?:飞行|(?:不参与|不参加|没有|无)特典)[^()]*\)(?=\s*(?:@|$))", "", n)  # 「某某子(有飞行嘉宾哦)」「某团(本场不参与特典)」
    n = re.sub(r"(?<=\w)\s*\((?:🎂|🍰)[^()]{0,8}\)\s*$|(?<=\w\w)_\d{1,2}月\d{1,2}日[^\s_]*$", "", n)  # 「某团_Official (🎂SP)」「@莫莫momo_7月26日月诞备战版」
    n = re.sub(r"(?<=\w\w)[ \t]*(?:【(?:[^【】]{0,4}远征|限定|特邀|(?i:[^【】]{0,8}band[ -]?set))】|\([^()]{0,4}结业\)|\(仅(?:出演|参演|参加)?[ \t]*day[ \t]*\d\))\W*(?=$|@)", "", n, flags=re.I)  # 「某团【远征】@某团」「某团(二期结业)」「某团(仅出演DAY2)」
    n = re.sub(r"(?i)(?<=[A-Za-z]{3})[_\-]official(?=[\u4e00-\u9fff]{2})", "", n)  # 「@Alpha_Official某某俱乐部」
    n = re.sub(r"(?<=\w\w)[_\-](?:休息|休养|暂休|活动休止)中$", "", n)  # 「@莫莫momo_休息中」
    n = re.sub(r"(?<=\w)\s*\((?:\d|[^()]*新团[^()]*披露[^()]*)\)\s*$", "", n)  # 「某团(3)」「某团(!!新团披露!!)」
    n = re.sub(r"^\W*(?:个人势(?:地下|地)?偶像|乐队主唱|独立偶像)[\s:]+(\w.*?)(?: with \S.*)?$", r"\1", n)  # 「个人势地下偶像 某某 with 某某」
    n = re.sub(r"(?<=\w)-\s*\([\u4e00-\u9fff]{1,4}\)\s*$", "", n)  # 「@甲团Alpha- (莫莫)」：来的是谁
    n = re.sub(r"(?<=[^\W_])_?[ \t]*\(新\)[ \t]*(?=@|$)", "", n)  # 「甲团Alpha_(新)」
    n = re.sub(r"(?<=\w\w)\s*\((?:[^\s()]{1,8}\s+){1,7}[^\s()]{1,8}\)\s*$", lambda m: "" if re.search(r"[\u3040-\u9fff]", m[0]) else m[0], n)  # 「@甲团 (莫莫 琉璃 Eri)」：来的是这几位
    n = re.sub(r"(?<=\w)·+$", "", re.sub(r"^(?:(?![±≠≒∞])[@\W_])+(?=[±≠≒∞]?[\w\u3040-\u9fff])", "", n))  # 「@·甲团·」
    n = re.sub(r"^(\w{2,8}?)(?:生[诞誕]|生日)(?:祭|sp)?[^\w@]*@", r"\1@", n, flags=re.I).split("@")[0].strip()  # 「团名@账号」取前面；「莫莫生诞祭@莫莫Momo」是莫莫
    n = re.sub(r"[\s」』】]+$", "", n) if not re.search("[「『【]", n) else n
    n = re.sub(r"(?:\s抽奖详情|[\s\U0001F000-\U0001FAFF\u2600-\u27BF\ufe0f])+$", "", n)
    n = re.sub(r"(?<=[\w)])\s*[^\w\s()]+\s*(?:初披露|初次?登场|首次登场|首演)[^\w()]*$|(?<=\w)\s*\([^()]{1,12}(?:🎂|🍰)\W*\)\s*$|(?<=\w)\s*\((?:限定(?:组合|团体?|回归|复活)?|(?i:[^()]{0,8}band[ -]?set))\)\s*$", "", n)  # 「某团 (长沙)✨初披露」「某团(莫莫🎂)」
    n = re.sub(r"(?<=\w\w)\s*\([京津沪渝冀豫辽黑湘皖鲁苏浙赣鄂桂甘晋蒙陕吉闽贵粤青川宁琼广蓉杭汉深]\s*(?:[^\w()]\s*[\u4e00-\u9fff]{2,6}\s*)?\)\s*$", "", n)  # 「某团 (广)」「某团 (渝·限定回归)」
    n = re.sub(r"^([\u4e00-\u9fff]{3,8})\1$", r"\1", n)  # 团名连着写了两遍
    n = re.sub(r"\s*\(\s*(?:%s|[双两三全]日(?:[出参]演|出席|都来)?|(?:初披露|初次?登场|首次登场|首演|首秀|初)\W*|[^()]{0,8}(?:偶像|地偶)(?:团体?|团队|组合|企划)|新体制|[^()]{0,8}(?:生日|生诞|毕业|卒业|解散)[^()]{0,4})\s*\)\s*$|:.*(?:SP|生诞|毕业|卒业).*$|\s[^\s:]*(?:生诞|生日|周年|毕业|卒业)(?:SP|祭)?$" % _FROM, "", n, flags=re.I)
    if re.fullmatch(r"[\u4e00-\u9fff]{2,3}[ \t]*&[ \t]*[\u4e00-\u9fff]{2,3}(?:毕业|卒业|生日|生诞)[ \t]*sp", n, re.I) and not re.search("团[ \t]*&", n) and norm_name(n.split("&")[0]) not in _homes():
        return n  # 「莫莫&琉璃毕业SP」：两个人的
    n = re.sub(r"(?<=\w)\s*[+&]\s*[^\s+&]{0,8}(?:解散|毕业|卒业|生日|生诞|初披露|出道(?:第?\d{1,2}|第?[一二三四五六七八九十两]{1,3})周年)(?:sp|祭|公演|环节)*$", "", n, flags=re.I)  # 「某团+解散sp」「某团+莫莫出道一周年SP」
    n = re.sub(r"(?<=[\w!?])\s*\((?:TH|TP|FZ|TW|KR|SG|MY|MO|XM|ZZ|CS|WH|CD|CQ|HZ|NJ|SZ|BJ|SH|TJ|SY)\)\s*$", "", n)  # 「某某团(TH)」：从哪里来的
    n = re.sub(r"(?<=[_\- ])(official)[ \t]*\([A-Z]{1,3}[∞+]?\)\s*$", r"\1", n, flags=re.I)  # 「@某某_Official (PM∞)」
    n = re.sub(r"(?<=\w)-[ \t]+[\u4e00-\u9fff]{2,8}(?:小分队|小队|分队)$", "", n)  # 「@FA甲- 蜜枣小分队」
    n = re.sub(r"(?<=.)[\s_\-一.]*(?:official|offical|offcial|info|project|online)[_\-]*$", "", n, flags=re.I)
    n = n if norm_name(n) in _twins() else _SUFFIX.sub("", n)
    n = re.sub(r"(?<=[A-Za-z]{3})官方$", "", n)
    n = re.sub(r"(?<=[A-Za-z]{3})组合$", "", n)  # 「@Arena组合」是账号的写法
    n = re.sub(r"(?:[\u4e00-\u9fff][\-~]){2,}[\u4e00-\u9fff]", lambda m: re.sub(r"[\-~]", "", m[0]), n)  # 账号改成「某-某-某-某_Abc」：横线是花样
    n = re.sub(r"(?<=\w\w)但\S{1,8}版$|(?<=\w\w)-[\u4e00-\u9fff]{2,10}中[zZ]*$", "", n)  # 「某团_偶像团体」「某某但流浪小鼠版」
    n = re.sub(r"(?<=\w\w)\s*\((?:%s|曼谷|东京|大阪|名古屋|首尔|台北|高雄|香港|澳门|新加坡|吉隆坡|泰国|日本|韩国|台湾|马来西亚)\)\s*$" % "|".join(CITIES), "", n)  # 「某团 (重庆) (初披露)」：两个括号；「某团(曼谷)」
    return re.sub(r"[\s:_\-]+$", "", n)


@functools.lru_cache(None)
def _homes() -> dict[str, str]:
    return json.loads((Path(__file__).parent / "homes.json").read_text("utf-8"))


@functools.lru_cache(None)
def _twins() -> set[str]:
    """去掉「女子偶像团体」这类后缀就和别的团重名的：「Astra女子偶像团体」和「Astra」是两家。"""
    book = _homes()
    return {k for k, uid in book.items() if (short := norm_name(_SUFFIX.sub("", k))) != k and book.get(short, uid) != uid}


_NOT_NAME = re.compile(rf"^特邀(?:女团|团体|嘉宾|主持)$|即将上架|跨团[^\s@]{{0,6}}(?i:sp)$|^(?:平行|[平終终前后後])特(?:典会?)?$|(?:检录|海选|(?:晋级|[半总]?决|复|初)赛|裁判|颁奖|签到|彩排)(?:入场|赛|环节|仪式|表演|开始|至决赛)*$|邀请(?:每一位|各位|大家)|(?:衣装|服装)\s*:|积分(?:卡|\s*[\d兑])|括号内|^知名[唱舞]见|^还有(?:许多|很多|更多)|^观演(?i:free|免费|无料)|特别共演$|^第.{{1,2}}[弹彈]|[\u4e00-\u9fff]{{6,}}。$|作为(?:概念|主题)|招募中|^不论|欢迎各|(?:近期|稍后|后续)(?:更新|公布|公开)\W*$|嘉宾们$|多多(?:支持|关照|关注)|(?i:\b(?:birthday|bday)\b\W*(?:special|sp|live|event))|^(?:{'|'.join(CITIES)})$|" + r"网页链接|微博视频|指路\W*(?::|$)|希望大家|请(?:稍[等后候]|等待|期待)|🧱|抽\W*[🎫🎟]|(?i:stage\s?time)|[电留团]切|评论区|##|(?i:^(?:special|guest)s?$)|^(?:交通|步行|地址|时间|本场|一起)|(?i:^(?:ticket|venue|price|time)$)|首字母|排名(?:不分|顺序)|^注\s*:|以上(?:排序|顺序|排名)|^(?:秀动|票务)\W*[🔍:]|官宣|阵容公布|敬请期待|^[待未](?:解锁|解禁|公布|公开|官宣|定$)|^新增\W*$|[组位](?:地偶|地下偶像|偶像)|(?:嘉宾|揭示板|偶像事务所)$|随舞|随机舞|宅舞|环节|^新团(?:初?披露|登场)$|(?:热情|魅力|活力)$|(?:情报|详情|信息)?[^\s]{0,2}(?:下周|近日|稍后|后续|之后|明天|明日)[^\s]{0,2}(?:公[开布]|相见|见(?![A-Za-z]))|^期待(?:与|和)|^and\s*more|(?:笑容|道路?|故事|相遇)[。!]?$|线下见面|(?i:^(?:本番|sp|全员|待定)$)|(?i:^let.?s\b)|^(?:生日|新年|节日|圣诞)快乐|请查收|签售|^(?:换气|休息)(?:\W|$)")


_ONE_CHAR = {"華"}  # 团名就一个字的


_HAILS = r"(?:(?:广西|广东|湖南|湖北|黑龙江|贵州|四川|云南|河南|河北|山东|山西|陕西|江苏|浙江|安徽|福建|江西|海南|吉林|辽宁|甘肃|青海|内蒙古|宁夏|新疆|西藏)省?[ \t]*)?(?:%s|柳州|钦州|永州|桂林|北海|玉林|百色|梧州)?(?<=[\u4e00-\u9fff]{2})市?" % "|".join(CITIES)


_PLAYER = re.compile(r"(?m)^[^\w\n]*(?:琵琶|二胡|古筝|鼓手?|吉他手?|贝斯手?|键盘手?|主唱|主持人?|MC|DJ|VJ|PA|摄影师?)[ \t]*(?:@|:)[^\n]*(?:\n|$)", re.I)
_KIND = re.compile(r"(?m)^([^\w\n]*)(?:(?:视觉系|特邀|参演)?(?:乐队|(?:地下|女子)?偶像(?:团体|组合)?|地偶|团体|组合))[ \t]*(?=@)")


_ENCORE = re.compile(r"(?<=\S)\s*(?:(?P<year>(?<!出道)(?:第?\d{1,2}|第?[一二三四五六七八九十两]{1,3})\s*周年)|生日)(?:纪念|特别)?\s*sp$", re.I)


def _glued(p: str) -> list[str]:
    """「甲团Alpha 乙团法则」：中间漏了竖线，两边都是认得的团、合起来不是，就是两家。「甲团(莫莫)&乙团」合着上台的也是。"""
    if len(two := re.split(r"[ \t]*&[ \t]*", p.strip())) == 2 and norm_name(clean_group(p)) not in _homes():
        bare = [re.sub(r"\([^()]*\)$", "", x).strip() for x in two]
        return bare if norm_name(bare[1]) in _homes() and (norm_name(bare[0]) in _homes() or two[0].endswith(")")) else [p]
    words = p.split()
    known = lambda w: len(k := norm_name(" ".join(w))) > 2 and k in _homes()
    cut = [i for i in range(1, len(words)) if known(words[:i]) and known(words[i:])] if not known(words) else []
    return [" ".join(words[:cut[0]]), " ".join(words[cut[0]:])] if len(cut) == 1 else [p]


def _one_row(l: str) -> str:
    m = re.fullmatch(r"(\W*(?:\d{1,2}[ \t]*[.、)．][ \t]*)?)([^\s@:|/、][^@\n:|/、]{0,30}?)[ \t]*@(\S+)((?:[ \t]+@\S+)*)\s*", l)
    if not m:
        return l
    name, hers = norm_name(clean_group(m[2])), [norm_name(clean_group(a)) for a in (m[3] + m[4]).replace("@", " ").split()]
    if len(m[2]) == 1 and m[2].isalpha() and not m[4] and re.match(rf"{re.escape(m[2])}[_\-]\w{{2,}}", m[3]):
        return m[1] + m[3]
    return m[1] + m[2] if m[4] and name in _homes() and not any(a in _homes() or a in name or name in a for a in hers) else l


def _her_two(s: str) -> str:
    """「某某&某某@莫莫 @琉璃-努力版」：一行一个团的名单里，团名后面跟着的两个 @ 都是她们自己的号。"""
    lines = s.split("\n")
    if len([1 for l in lines if re.fullmatch(r"(?=[^@\n]*\w)[^@\n]+(?:@[^\s@]+\s*)+", l)]) > 3:  # 「3. 甲团@莫莫_zz @琉璃-zz」：后面两个都是她们的人；「4. 葵@葵_甲团」：名字只有一个字，写账号
        lines = [_one_row(l) for l in lines]
        s = "\n".join(lines)
    if sum(bool(re.fullmatch(r"\W*@\S+\s*", l)) for l in lines) < 3:
        return s
    return "\n".join(m[1] if (m := re.fullmatch(r"\W*([^\W\d_][^@\n:|/、]{0,20}?&[^@\n:|/、]{1,20}?)[ \t]*@\S+[ \t]+@\S+\s*", l)) else l for l in lines)


def _full_name(m) -> str:
    """「Alpha@Alpha-zzZ」：简称查不到是谁，后面 @ 的账号查得到，就用账号里的全称。「kumo@kumo_xx」下划线后面多半是别的说明，照旧。"""
    short, full = norm_name(clean_group(m[2])), norm_name(name := clean_group(m[4]))
    return f"{m[1]}{name}{m[3]}@{m[4]}" if len(short) > 1 and "_" not in name and short != full and full.startswith(short) and full in _homes() and short not in _homes() else m[0]


def split_names(s: str) -> list[str]:
    s = _her_two(s)
    first = s
    s = re.sub(r"(?m)^\W*(?:live|偶像|地偶|演出|参演)*(?:guest|嘉宾)s?[ \t]*:[ \t]*(?=[^\n]*[/／|、])", "", s, flags=re.I)  # 「LIVE偶像GUEST:甲/乙」
    s = re.sub(r"(?m)((?:^|[|/、，,:])[ \t]*)([^\s@|/、，,:()\[\]【】][^@|/、，,:\n]{1,24}?)([ \t]*)@([^\s@|/、，,()]{3,40})", _full_name, s)
    s = re.sub(r"(?<=[|:])([^|@\n]*[^\s|@][ \t]*)@[^|\n]*", r"\1", s) if re.search(r"(?m)^(?=[^\n@|]*\|)[^\n]*(?:\|[^\n]*){3}$", s) else s  # 「甲|乙|丙@莫莫_丙 @琉璃_丙|丁」：竖线隔开的一格是一家，后面 @ 的是她们的人
    s = re.sub(r"(?<!\w)([A-Za-z])://(?=[A-Za-z])", "\\1:\u2215\u2215", s)  # 「X://某某」是团名
    s = re.sub(r"[^()\n]*(?:事[务務]所|企划)[ \t]*\(([^()\n]*[、/,，][^()\n]*)\)", r"\1", s)  # 「@某某事务所 (甲团、乙团)」：来的是这几家
    s = re.sub(r"(?m)^([^\w\n@]*)@\S*(?:事[务務]所|厂牌|文化)[ \t]+([^\s@(][^\n@]*)$", lambda m: m[1] + m[2] if norm_name(clean_group(m[2])) in _homes() else m[0], s)  # 「@某某事务所 甲团(限定组合)」：来的是后面那一家
    s = re.sub(r"\([^()\n]*[、/,，|][^()\n]*\)", lambda m: re.sub(r"\s*[、/,，|]\s*", " ", m[0]), s)  # 「@甲团 (莫莫、琉璃)」：括号里的不拆
    s = _KIND.sub(r"\1", _PLAYER.sub("", s)) if "@" in s else s  # 「乐队@甲团」「琵琶@某某」
    s = re.sub(r"\(\s*@([^()\s@]{2,40})\s*\)", r"@\1 ", s)  # 「甲团(@甲团官方 )」
    if len(cells := s.split("/")) > 4:  # 「@甲 /乙团 @乙团的账号名 /@丙」：斜线隔开的一格是一家
        s = "/".join(m[1] if (m := re.fullmatch(r"\s*([^\s@/][^@/\n]{1,24}?)[ \t]*@(\S+)\s*", c)) and not {norm_name(clean_group(m[1])), norm_name(clean_group(m[2]))} <= _homes().keys() else c for c in cells)
    s = re.sub(r"(?i)(@[^\s@]+)[ \t]+(?:with|feat\.?)[ \t]+(?=@)", r"\1\n", s)  # 「@甲团_official with @莫莫」
    s = re.sub(num, r"\1", s) if len(re.findall(num := r"(?m)^([^\w\n@]*)\d{1,2}[ \t]*[.、)．][ \t]*(?=[^\d\s])", s)) > 1 else s  # 「1.@甲团」「2. @乙团」：编了号的
    s = re.sub(rf"(?m)^([^\w\n]*)(?:{_HAILS})[ \t]*[|｜·][ \t]*(?=[^\n]*\w)", r"\1", s)  # 「广西柳州|某某镜@某某镜_Official」
    s = re.sub(r"【((?:初披露?|初次?登场|首次登场|首演|首秀|出道)\W*)】", r"(\1)", s)
    s = re.sub(r"(?m)(@[^\s@]+)[ \t]*[^\w\s@()\[\]【】、/,，|]*[ \t]*[(\[【]?(初披露|初次?登场|首次登场|新体制)[)\]】]?[^\w\n@、/,，|]*$", r"\1 (\2)", s)  # 「@某某_Official ✨【初披露】」
    s = re.sub(r"(?<!\S)(?:@[^\s@]+){3,}", lambda m: m[0][0] + m[0][1:].replace("@", "\n@"), re.sub(r"(?<=\))[ \t]*(?=@[^\n]*@)", "\n", s))  # 「@甲_Official@乙@丙_official」一个挨一个，中间没空格
    if len(dots := [l for l in s.split("\n") if "@" not in l and len(re.findall(r"\S[ \t]*·[ \t]*\S", l)) > 1]) == 1 and s.count("\n@") > 1:  # 「甲 · 乙 · 丙(西安)」下面再把她们一个个 @ 一遍，「@乙Alpha_official」就是乙
        listed = [k for n in dots[0].split("·") if len(k := norm_name(clean_group(n))) > 1]
        s = "\n".join(l for l in s.split("\n") if not (l.lstrip().startswith("@") and (k := norm_name(clean_group(l))) and any(k == x or re.fullmatch(rf"{re.escape(x)}[a-z]+", k) for x in listed)))
    # 行尾是分隔符说明只是折行；否则换行本身就是分隔
    s = re.sub(r"\s*([/／、|])\s*\n\s*", r"\1", s)
    s = re.sub(r"\n\s*([/／、|])\s*", r"\1", s)
    s = re.sub(rf"(?m)^(\W*\((?:{_PLACE})\)[^\n]*?\S)(?=\((?:{_PLACE})\)[ \t]*\w)", r"\1\n", s)  # 「(温州)甲@甲官方(温州)乙@乙官方」漏了换行
    s = re.sub(r"(?<=\S\S)[ \t]*等[等。.~…]*\s*$", "", s) if re.search(r"[/／、|，,@]", s) else s  # 「甲 乙 丙 等。」
    s = "\n".join(l if re.match(r"[^@]*\w[^@]*\s@[^@]*$", l) else re.sub(r"(?<=\S)\s+@", "\n@", l) for l in s.split("\n"))  # 「团名 @账号」一行一个的不拆
    s = "\n".join(re.sub(r"^(\W*@\S*[A-Za-z]\S*)[ \t]+(?=[A-Za-z][A-Za-z0-9!' \-]{3,24}$)(?!official|live|vol)", r"\1\n", l, flags=re.I) for l in s.split("\n")) if s.count("@") > 2 else s  # 「@甲 Reset Two @乙」：中间那个没有 @ 到
    s = "\n".join(re.sub(r"[ \t]*[·・•][ \t]+", "\n", l) if "@" not in l and len(re.findall(r"\S[ \t]*[·・•][ \t]+\S", l)) > 1 else l for l in s.split("\n"))  # 「甲 · 乙 · 丙(西安)· 丁」写在一行，下面又一行一个 @
    parts = re.split(r"\s*[/／、|，,\n]\s*", s)
    if len(parts) > 3:  # 「@莫莫_甲团 生日SP」：单独一段给哪个人的，她的团前面写过了
        fete, teams = re.compile(r"(?:生日|生[诞誕]|毕业|卒业)\s*(?:sp|祭)\W*$", re.I), {norm_name(clean_group(p)) for p in parts}
        parts = [p for p in parts if not ((fete.search(p) or re.search(r"\ssp\W*$", p, re.I)) and ((w := re.match(r"\W*@?[^\s@_]{1,20}_([^\s@_]{2,24})\s", p)) and ((k := norm_name(clean_group(w[1]))) in teams or k.isascii() and len(k) > 4 and any(re.fullmatch(rf"[\u3040-\u30ff\u4e00-\u9fff]+{re.escape(k)}", x) for x in teams) or len(k) > 1 and not k.isascii() and any(re.fullmatch(rf"{re.escape(k)}[a-z]+", x) for x in teams))))
                 and not (fete.search(p) and (w := re.match(r"\W*@([A-Za-z]{4,20}|[\u4e00-\u9fff]{2,8})-([^\s@_\-]{2,24})\s", p)) and any(len(k) > 3 and any(x == k or x.endswith(k) and re.fullmatch(r"[\u3040-\u30ff\u4e00-\u9fff]+", x[:-len(k)]) for x in teams) for k in map(norm_name, w.groups())))  # 「@Alpha-莫莫 生日sp」「@Momo-Alpha 生日sp」
                 and not (fete.search(p.split("@")[0]) and (w := re.match(r"[^@]+@[^\s@_]{1,20}_([^\s@_]{2,24})\W*$", p)) and norm_name(clean_group(w[1])) in teams)  # 「莫莫毕业SP@莫莫momo_甲团」
                 and not (fete.search(p) and (w := re.match(r"\W*@?([^\s@]{2,40}_[^\s@_]{1,12})\s", p)) and any(len(x) > 3 and x != norm_name(clean_group(p)) and norm_name(w[1]).startswith(x) for x in teams))]  # 名单里写的是「甲風Alpha」，她的账号只写「_Alpha」
    if len(parts) == 1:
        dots = next((c for c, n in ((";", 2), ("·", 3), ("・", 3), ("•", 3)) if s.count(c) >= n and "@" not in s), None)  # 「甲;乙;丙」「甲·乙·丙·丁」
        parts = re.split(rf"\s*{dots}\s*", s) if dots else re.split(r"\s+[·・]\s+|\s{2,}", s)
    out, keys = [], []
    parts = [x for p in parts for x in (_glued(p) if len(parts) > 3 and re.search(r"\S[ &]\S", p) and "@" not in p else [p])]
    for raw, p in zip(parts, map(clean_group, parts)):
        k = norm_name(p)
        if (1 < len(p) or p in _ONE_CHAR or re.search(r"(?<![\w一-鿿])[一-鿿]\s*\((?:初披露?|首演|出道)\)", raw)) and len(p) <= 32 and not any(_same_name(k, x) for x in keys) and re.search(r"[^\W_\uff9e\uff9f]", p) and not _NOT_NAME.search(p) and not _is_heading(p) and p.count(")") <= p.count("("):
            out.append(p)
            keys.append(k)
    crew = {n for n in out if (m := re.search(r"[_\-]([^_\-]{2,})$", n)) and norm_name(m[1]) in keys and re.search(rf"@{re.escape(n)}[\s\S]*\n[ \t]*{re.escape(m[1])}[ \t]*$|(?i:{re.escape(m[1])}[ \t]*@[^\n]*@{re.escape(n)}|{re.escape(m[1])}[ \t]*@{re.escape(n)})", first)}  # 「甲团@莫莫_甲团 @琉璃_甲团」：后一位是甲团的人
    crew |= {n for n in out if (m := re.fullmatch(r"[^_]{2,20}_([\u3040-\u30ff\u4e00-\u9fff]{2,8})", n)) and norm_name(n) not in _homes() and any(re.fullmatch(rf"{re.escape(norm_name(m[1]))}[a-z]{{2,}}", k) for k in keys)}  # 「莫莫Momo_甲甲」，名单里有「甲甲Alpha」：是她们的人
    out = [n.replace("\u2215", "/") for n in out if not re.match(r"DJ[ \t.:]+\w", n, re.I)]  # 「DJ kumo」是放歌的
    # 「某团三周年sp」是表里那个团的第二段
    return [n for n in out if n not in crew and not ((m := _ENCORE.search(n)) and norm_name(n[: m.start()]) in keys)
            and not ((m := re.search(r"[ \t]*(?:(?:毕业|卒业|解散)[ \t]*|(?<=\w)[ \t]+)sp$", n, re.I)) and len(out) > 3 and norm_name(n[: m.start()]) in keys)]  # 「甲团毕业SP」「Alpha Sp」：前面那个团的第二段


def _same_name(a: str, b: str) -> bool:
    """同一个团的两种写法：只差标点空格，或者一边多了中文日文名（STEP ONE = STEP-ONE第一歩）。"""
    if len(a) > len(b):
        a, b = b, a
    return a == b or len(a) >= 5 and bool(re.fullmatch(r"[a-z]+", a)) and bool(re.fullmatch(rf"{a}[\u3040-\u30ff\u4e00-\u9fff]+|[\u3040-\u30ff\u4e00-\u9fff]+{a}", b))


_HEADING = re.compile(
    r"^(?:新|今[日晚]|明[日晚]|当日|最新|重磅|重要|官宣|事[务務]所|活動|速報|情報|紧急|本次|主办|主催|自主|day\d*|活动|演出|公演|出演|参演|助演|登场|团体|团队|阵容|嘉宾|票务|票价|购票|门票|开票|售票|时间|地点|"
    r"场地|特典会?|注意|事项?|福利|抽奖|关抽|live|event|info|new|mc|off会|全[员体]|协力|入场|流程|timetable|lineup|act|dj|周边|及|和|与|单独|顺序|按|"
    r"参与|参加|出席|成员|人员|衣装|服装|地址|[电留团]切|内容|方式|策划|执行|名单|行程|日程|揭晓|首批|特别嘉宾|免票|[初一二三四五六]宣|最?[终終]宣|"
    r"地偶|独家|平台|早鸟|速递|快讯|上线啦?|统宣|歌单|大?披露|お知らせ|情报|信息|解禁|告知|预告|公开|通知|公告|详情|官博|链接|票务信息|一览|介绍|决定|更新|速报|宣传|延期|取消|变更|须知|说明|安排|速览|公布)+$", re.I)


def _is_heading(t: str) -> bool:
    s = re.sub(r"[\W_]+|网页链接", "", t)
    return not s or bool(re.fullmatch(r"(?:参演|出演|演出|登场|嘉宾|特邀|现场|地下|女子|ACG|J-?ROCK|J-?POP|二次元|视觉系)*(?:乐队|偶像)(?:阵容|名单|团体)?", s, re.I) or _HEADING.match(s) or re.fullmatch(r"\W*(?:完全|全场)?(?:无料|無料|免费)(?:入场|公演)?\W*", s) or re.fullmatch(r"(?:open|live|start|end)time", s, re.I) or re.match(r"定[档檔]\d*[月日]?\d*日?$|(?:\d+[月日]?\d*日?)?(?:活动|演出)?[初一二三四五六]宣(?:活动|演出)?\d*[月日]?\d*日?$", s) or re.fullmatch(r"\W*@?[^\s@]+[_-]official\W*", t, re.I) or re.match(r"转.{0,3}关|关.{0,3}转|转发?.{0,4}抽|[关评赞转砖]{1,4}抽|[关评赞转砖]{2,4}$|\d+[月日]\d*日?$|第[一二三四1-4]场$", s))  # 「转➕关,抽福利」「🧱+关 抽66」「🧱+🥫」是抽奖说明；「7月18日」是日子


PAIR = r"^\W*?([\u2600-\u27bf\U0001F300-\U0001FAFF])\ufe0f?[ \t]*(\S.{3,}?)[ \t]*\1\ufe0f?$"  # 「❤️莫莫 · 2026生诞专场❤️」「🧧某某 FES 2026 🧧」


def clean_title(t: str) -> str:
    """去掉演出名前后的套话：「重磅官宣|」「正式官宣!」「-@某某 生日SP」、多出来的括号。"""
    t = re.sub(r"^[\s✟⫘]*⫘[\s✟⫘]*|[\s✟⫘]*⫘[\s✟⫘]*$", "", re.sub(r"(?<=.{4})[ \t]*(?:正式)?拉开[帷序][幕章]\W*$", "", t))  # 「某某联合生日SP 正式拉开帷幕!」「⫘⫘ 某某生誕祭 ⫘⫘」
    t = re.sub(r"^\s*\\+[ \t]*(?=\w)", "", t)  # 「\\甲团! 定期公演『某某』」
    t = re.sub(r"(?<=.[拼盘会演祭])\d{1,2}月\d{1,2}[日号]场次?(?:来[啦咯了])?\W*$", "", t)  # 「某某地偶见面会5月24号场次来啦」
    t = re.sub(r"(?i)(?<=\d)[ \t]*[^\w\s)\]】」』》~!]+\ufe0f?[ \t]*(?:演出|活动|公演)(?:情报|信息|详情)\W*$", "", t) if re.search(r"(?i)vol\.?\s*\d", t) else t  # 「某某 Vol.01 ✨ 演出情报」
    t = re.sub(r"(?<=[^\W\d_]) *[\u08d3-\u08ff\u0300-\u036f][ \t]*[❦❧✿❀✾][ \t]*(?=\w)", " ", t)  # 「Aesthetic Doll ࣨ ❦莫莫2026生诞祭」
    t = re.sub(r"(?<=.{4}演出)\d{1,2}\.\d{1,2}来[啦咯了](?:\W.*)?$", "", t)  # 「某地地下偶像演出4.26来啦 一个月不见,超想念你们哒!」
    t = re.sub(r"(?<=.{4}\w)[ \t]+解禁[ \t]*!?$", "", t)  # 「甲团 × 乙团 TwoMan Live 解禁」
    t = re.sub(r"(?<=.{4})[ \t]+正式官宣(?:定[档檔])?\W*$|(?<=.{3}活动)出炉\W*$", "", t)  # 「某某 LIVE Vol.01 正式官宣定档」「某某Tea Time 紧急开催」「某某地偶活动出炉」
    t = re.sub(r"^\W*(?:全场|全程|完全)(?:无料|免费)(?:入场|观演)?[\s|!·]+(?=\S.{4})|(?<=.{5})[ \t]+(?:全场|全程|完全)(?:无料|免费)(?:入场|观演)?\W*$", "", t)  # 「某某 vol.46 全场无料」「全场无料入场 某某夜」
    t = re.sub(r"(?<=\w)[^\w\n)」』】]*📍[^\n]{2,30}$", "", t) if re.match(r"[^\n📍]{5,}(?<![为至到在于])📍", t) else t  # 「某某 十七生日sp✧.·:·.📍某某 Livehouse」
    t = m[1] if (m := re.fullmatch(r"[^\n]{6,}为(?i:ota|大家|老师)[们s]?(?:呈现|带来|献上)[ \t]*([^\s,，。]{3,16})", t)) else t  # 「依托某某举办的音响展,我们联合某某为OTA们呈现初夏游乐园」
    t = re.sub(r"\s*(?:\.{3}|…)\s*全文\s*$", "", t)
    t = m[1] if (m := re.fullmatch(r"\W*〈([^〈〉]{4,})〉\W*", t)) else t
    t = re.sub(rf"^\W*[A-Za-z\d]+_(?i:official)(?:{'|'.join(sorted(CITIES, key=len, reverse=True))})?(?=[A-Z][A-Z ]{{4,}})", "", t)  # 「Jia_Official某地ALPHA IDOL FES …」
    t = re.sub(r"^\W*20\d\d/\d{1,2}/\d{1,2}(?:\([^()]{1,3}\))?[ \t]*(?=\S.{4})", "", t)  # 「2025/1/24(五) 某某开催」
    t = re.sub(r"(?<=\w)[ \t]+[~～][ \t]*$|(?i:(?<=[日诞誕]sp))[~～][ \t]*$", "", t) if len(re.findall("[~～]", t)) == 1 else t  # 「某某meet ~」
    t = re.sub(r"(?<=\w[。!])_+$", "", t)  # 「某某,某某。_」
    t = re.sub(rf"^\W*(?:0?[1-9]|1[0-2])?(?:[./]\d{{1,2}})?[ \t]*[-~–—][ \t]*(?:0?[1-9]|1[0-2])[./](?:3[01]|[12]\d|0?[1-9])[ \t]+(?:(?:{'|'.join(CITIES)})[ \t]*[·•|][ \t]*)?(?=\S.{{4}})", "", t)  # 「04.04-04.05 武汉·某某vol.1」
    t = re.sub(r"^\W*(?:中秋|国庆|新年|元旦|春节|圣诞|元宵|端午|七夕|万圣)节?快乐\W*[!~。]\W*(?=\S{4})", "", t)  # 「中秋快乐!国庆某某」
    t = re.sub(r"(?<=[祭场演会Pp])[ \t]+(?:活动|演出)?情报(?:正式)?(?:解禁|公开|公布)\W*$", "", t)
    t = re.sub(r"(?i)(\bvol\.?\s*\d+(?:\.\d+)?)[ \t]+[^\n]{0,12}(?:观演(?:指南|须知)|摄影(?:区|位)?报名|购票指南|入场须知)[^\n]*$", r"\1", t)  # 「某某 Vol.6 观演指南&摄影区报名今日上线!」
    t = re.sub(r"(?<=[|/·])\s+|\s{2,}", lambda m: " " * (len(m[0]) > 1), _FRILLS.sub(" ", t)).strip() if _FRILLS.search(t) else t  # 「某某晚会|ʚ话剧」：早先收下的名字里还留着花边
    t = re.sub(r"\s*[“\"](?=[^”\"]*$)", " ", t) if len(re.findall(r"[“”\"]", t)) == 1 else t  # 「倍速“某某计划vol.5」只剩半个引号
    t = re.sub(r"(?<=[A-Za-z\d][.\d]\d)(?:和|要|将|即将)[^\d]*见面.*$", "", t)  # 「某某 idollive1.0和要在七夕大家见面啦——!宣发的有些晚了…」
    t = re.sub(r"(?<=\S)#([^#\s]{2,30})#(?=\s*\S)", r"\1", t)  # 「玖月·#偶像研究会# vol.1」
    t = re.sub(r"^\W*[—─━=]{3,}\W*|\W*[—─━=]{3,}\W*$", "", t)  # 「———🌊某某festival Vol.1———」
    t = re.sub(r"(?<=.{4})\s*\((?:周|星期)[一二三四五六日天]\)\W*$", "", t)  # 「偶像拼盘(周六)】」
    t = re.sub(r"(?<=.{4})\s*[【\[(](?:免费|无料|免票)(?:入场|观演)?[】\])]\W*$", "", t)  # 「某某专场Live【免费入场】」
    t = re.sub(rf"(?<=.{{4}})\s*[/|]\s*(?:{'|'.join(CITIES)})\s*[/|]\s*[^/|\n]{{2,30}}$", "", t)  # 「某某Live Vol.04 / 广州 / 某某livehouse」
    t = re.sub(r"^\W*(?:即将)?(?:迎来|带来|举[行办])了?一[场个](?:[^\s,，。的]{1,8}的)?\s*(?=\S{4})", "", t)  # 「迎来一场超燃的某某嘉年华」
    if "网页链接" in t:  # 「»» 某某 Party Vol.30 ««网页链接」「· ✶ 某某 Vol.31 · ✶ 网页链接」
        t = re.sub(r"[\s«»·•✶✦✧✨⋆♡]*(?:网页链接[\s«»·•✶✦✧✨⋆♡]*)+$", "", t)
        t = re.sub(r"^[\s«»·•✶✦✧✨⋆♡]+", "", t)
    t = re.sub(r"^(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])[ \t]*\|[ \t]*(?=\S.{4})", "", t)  # 「1225|某某派对」
    t = re.sub(rf"^\W*(?:{'|'.join(CITIES)})[\u4e00-\u9fff]{{0,2}}[ \t]*\|[ \t]*(?=(?:\d{{1,2}}月\d{{1,2}}日)?\S.{{5}})", "", t)  # 「深圳宝安|11月22日本周日某某Live Vol.01」
    t = re.sub(r"^\W*\d{1,2}月\d{1,2}日[ \t]*\(?[本这]?(?:周|星期)[一二三四五六日天]\)?[ \t]*(?=\S.{4})", "", t)
    t = re.sub(r"^\W*(?:20\d\d年)?\d{1,2}月\d{1,2}日\s+(?=\S.{5})", "", t)
    t = re.sub(rf"^\W*(?:0?[1-9]|1[0-2])[./](?:0?[1-9]|[12]\d|3[01])[ \t]*(?:{'|'.join([*CITIES, *TOWNS])})(?:站)?[ \t]+(?=\S.{{4}})", "", t)  # 「12.26绍兴 某某LIVE1.0」
    t = re.sub(r"(?<=\w{2})(live)[ \t]*情报$", r"\1", t, flags=re.I)  # 「甲团live情报」
    t = re.sub(r"(?<=\w)\W*演出情报\W*$", "", t) if re.search(r"\w\s*[×✕✖]\s*\w", t) else t  # 「『 甲团 × 乙团 』演出情报」
    t = m[1] if (m := re.fullmatch(rf"\W*(?:{'|'.join(CITIES)})[ \t]*【([^【】]{{5,}})】\W*", t)) else t  # 「深圳【某某 Vol.01】」
    t = re.sub(r"(?<=.{2})\s+20\d\d[./]\d{1,2}[./]\d{1,2}[ \t]*[-~–—]+[ \t]*(?:20\d\d[./])?\d{1,2}[./]\d{1,2}\W*$", "", t)  # 「某某場 2026.07.11~07.12」
    t = re.sub(r"(?<=.{5})\s+20\d\d\s*[./]\s*\d{1,2}\s*[./]\s*\d{1,2}\W*$", "", t)  # 「某某Net 14.0 2026.05.01」
    t = re.sub(r"(?<=.{4})\s*(?:[(（]\d{1,2}[./月]\d{1,2}日?\s*开奖[)）]|[、,，]\s*\d{1,2}月\d{1,2}(?:日?[-~]\d{1,2})?日[于於在]\S{2,6}[举舉][行办辦])\W*$", "", t) if re.match(r".{4}", t) else t  # 「甲团冬日饭局 (12.25开奖)」「甲团 Fes 27'、4月10-11日於香港举行」
    t = re.sub(r"^\W*下次(?:再?见|见面)\W+(?=\d)", "", t.strip())  # 「下次见 12.27 某某 live」；「下次见 某某 twoman live」是演出名
    t = re.sub(r"^官宣\s*!+\s*(?=\S{4})", "", t)
    t = re.sub(r"^[^|\n]{2,20}(?:主[催办辦]|协办|承办)\s*\|\s*(?=\S.{5})", "", t)  # 「某某协办|某某 Festival Vol 03」
    t = re.sub(r"^(?:今[日天晚]|现已|现在|正式|火热|即将)*(?:开票|开售|上票)\s*[|:!]+\s*(?=\S.{4})", "", t)  # 「今日开票|某某 POP Vol.11」
    t = re.sub(r"(?<=.{5})[^\w)~」』】]*(?:TT|时间表|time\s?table)(?:来[咯啦了]|公开|公布|解禁)(?:\W.*)?$", "", t, flags=re.I)  # 「某某 POP Vol.11🎆TT来咯!速来抽奖」
    t = re.sub(r"^\W*联合[ \t]*@[^\s@]+[ \t]*(?:特别)?(?:呈现|举办|打造|主办|推出)[^\w「『【《]*(?=\S.{4})", "", t)  # 「联合@某某空间 特别呈现——某某之夜」
    t = re.sub(r"(?<=.{4})[ \t]+(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])(?:[/&、~-](?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])){1,2}$", "", t)  # 「某某 Fes. 0912/0913」
    t = re.sub(r"[\s·•✨⋆˚｡\u0300-\u036f]*[\u0300-\u036f][\s·•✨⋆˚｡\u0300-\u036f]*$", "", t)  # 「~某某の軌跡 ✨·̩͙」
    t = re.sub(r"^\W*倒计时[ \t]*\d{1,3}[ \t]*天[ \t]*[|:!]+[ \t]*(?=\S.{4})", "", t)  # 「⏳ 倒计时2天|某某 POP Vol.10 即将开演!」
    t = re.sub(r"(?<=.{5})\s*(?:即将(?:开演|登场|上演)|(?:演出)?(?:时间表|TT)(?:\(TT\))?(?:正式)?(?:发布|出炉))\W*$", "", t)  # 「📋 某某 POP Vol.8 演出时间表发布」
    t = re.sub(r"^📋\ufe0f?\s*(?=\S.{4})", "", t)
    t = re.sub(r"^我们[^\s,，。]{0,14}(?:助阵|出演|参[加演与])\s*(?=\S{6})", "", t)  # 「我们将会作为BandSet助阵某某六周年演出」
    t = re.sub(r"(?<=.{5})\s*(?:如约而至|即将登场|即将到来|等你来|等着你)\W*$", "", t)
    t = re.sub(r"(?<=.{6}[\u4e00-\u9fff])预警[ \t]*!+\W*$", "", t)  # 「某某城周末狂欢预警!」
    t = re.sub(r"(?<=\w)[\U0001F300-\U0001FAFF\u2600-\u27bf\ufe0f\s]{2,}$", "", t) if re.match(r"[\w「『【《]", t) and len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27bf]", re.search(r"\W*$", t)[0])) > 1 else t  # 「某某2026生诞祭🐣😋💕」
    t = "" if re.fullmatch(r"\W*(?:[双两三]日|周末)(?:偶像|地偶|地下偶像)?拼盘\W*", t) else t  # 「8月2-3日 双日拼盘情报公开」，名字在下一行
    t = re.sub(r"(?<=.{4})[\s·|!]+(?:正式|即将)(?:开催|启动|举[行办])?\W*$|(?<=.{4}\w)[^\w」』】》)]+紧急(?:开催)?\W*$|(?<=[\w\s]\w{2})启幕\W*$|(?<=.{4}\d)(?:正式|即将)(?:开催|启动|举[行办])?\W*$", "", t)  # 「某某日 Vol.1 正式开催!」「某某日 Vol.2正式开催!」
    t = re.sub(r"(?<=.{4})[\s·|]+(?:(?:(?:今|明)[日天晚]|现已|已经?|即将)?(?:正式|火热|同步)*(?:开票|开售|上票)(?:中|啦|了)?)\W*$", "", t)  # 「某某之夜·跨年公演 正式开票!!」
    t = re.sub(r"^[^\n]{0,12}(?:记得|快来|一定要)[^\n]{0,24}?[!~。]+\s*(?=\S.{3,}vol\W?\d)", "", t, flags=re.I)  # 「大家记得来看演出哦!!! 某某定期公演vol.14」
    t = re.sub(r"(?<=\d)\s*\(\d{1,2}/\d{1,2}\)$", "", t)  # 「某某 Festival vol.24 (3/1)」
    t = re.sub(r"^(?:举行|舉行|举办|舉辦)\s*(?=[A-Za-z])|(?<=\d)!share#.*$", "", t)
    t = re.sub(r"(?<=\w)#(?=\s+\w)", "", t) if t.count("#") == 1 else t  # 「#某某# 夏日派对」剩下的半个话题
    t = re.sub(r"(?<=.{4})[\s·|]*[他她它]?(?:正式|强势|重磅|火热|震撼)*(?:开冲|(?<!场)来袭|[首初]宣|即刻起航|来啦|来咯|冲呀)\W*$", "", t)  # 「10月某某偶像拼盘开冲!」
    t = re.sub(PAIR, r"\2", t)
    t = re.sub(r"^「([^」]{2,30})」[ \t]*(?=v(?:ol)?\W?\d[\d.]*$)", r"\1 ", t, flags=re.I)  # 「「某某」 v3」
    t = re.sub(r"^[\s.*·•]+(?=[\U0001F300-\U0001FAFF\u2600-\u27bf])", "", t)  # 「 .*👑某某Vol.1」
    t = t if (m := re.match(r"\s*([\U0001F300-\U0001FAFF\u2600-\u27bf])", t)) and t.count(m[1]) > 1 else re.sub(r"^[\U0001F300-\U0001FAFF\u2600-\u27bf\ufe0f\s]+(?=\w.{3,}[^\s\U0001F300-\U0001FAFF\u2600-\u27bf\ufe0f]$)", "", t)  # 「🎸乐队偶像日—杭州场」；前后都有的是花边，留着
    t = re.sub(r"(?<=.{5})\s+(?:自?主[催办]|承办)活动$", "", t) if re.search(r"vol|fes|live|祭", t, re.I) else t  # 「某某祭vol.2 主催活动」
    t = re.sub(r"^(?:参[与加]|出演)[ \t]+(?=\S.{4})", "", t) if _SHOW_WORD.search(t) else t  # 「参与 某某 Idol Live」
    t = re.sub(r"^(?:本周|这次|本次)?[是我们]{0,3}与[^\s,，。]{2,16}一起[举主]办的\s*(\S.{2,}?)[哦啦呀噢]?!*$", r"\1", t)  # 「本周是与某某一起举办的某某Only哦!」
    t = re.sub(r"(?<=.{4})\s*(?<![-~至到\d])\d{1,2}月\d{1,2}日(?:正式|即将|准时|火热)?(?:开[演催幕]|举[办行]|见)\W*$", "", t)  # 「某某 POP Vol.9 11月14日开演!」
    t = re.sub(r"(?<=.{4})\W*倒计时\W*(?:\d{1,3}\s*天)?\W*$", "", t)  # 「「某某」生日会倒计时⌛3天」
    t = re.sub(r"^\W*(?:官宣)?定[档檔][\s!|]*(?=\S{4}|@\s)", "", t) if not re.fullmatch(r"\W*定[档檔]\W*[\d./月日\s]*\W*", t) else t
    if m := re.match(r"^\W*(\w{2,8})\s*[\]】|:]+\s*(.*\w.*)$", t):
        if _is_heading(m[1]):
            t = re.sub(r"^[@\s\U0001F000-\U0001FAFF]+", "", m[2])
    if m := re.match(r"^(.{4,}?)[\s\-—~❄\ufe0f]+@", t):
        t = m[1]
    t = re.sub(r"^\w+[_-]Official(?=[^\w\s])[^\w「『【《(]*(?=\w{4})", "", t, flags=re.I)  # 「某团_Official🎄圣诞节特别活动🎄」
    if (m := re.match(r"\W*in\s+(\S+)\s+(?=\S)", t, re.I)) and stage_at(m[1]) and _NAMED.search(t[m.end():]):
        t = t[m.end():]  # 「in 世界树 某某 Fes」
    t = re.sub(r"^\w+[_-]Official\s*(?=[“「『《]\w)", "", t, flags=re.I)  # 「某团_Official“赶海”行动」
    t = re.sub(r"(?<=.{4})\s*(?:演出|参演|出演)?(?:人员|成员|嘉宾|团体)?(?:招募|招新)(?:中|开始|开启|启动)?\W*$", "", t) if len(t) > 8 else t  # 「某某公演 演出人员招募!」
    short = re.sub(r"\s*[【\[(]?\s*(?:正式官宣|官宣|(?:正式)?定[档檔]|(?<=站)来袭|(?<=\s)(?:[双两]场|重磅|强势|火热|正式)来袭|(?:[初一二三四五六票]|最?[终終])宣(?:出炉|来[了啦袭])?|(?:参演)?阵容(?:公布|公开|解禁|官宣|发布)|[開开]催(?:[決决]定)?|(?:\d{1,2}月份?)?(?:活动|演出)?情报(?:公开|解禁)|[今明][日天晚]\s*\d{1,2}:\d{2}\s*(?:开票|开售))\W*$", "", t)
    t = re.sub(r"(\bvol\.? ?\d+)[ \t]+\d{1,2}[./]\d{1,2}$", r"\1", short if len(short) >= 4 else t, flags=re.I)
    if m := re.match(r"^[\[［【「『]([^\[\]［］【】「」『』]+)[\]］】」』]$", t):
        t = m[1]
    t = re.sub(r"(?<=专场)演$", "演出", t)  # 秀动的名字有长短限制，最后一个字常被截掉
    ends = "\\s\U0001F4A5\U0001F525\u2190-\u21ff\U0001F4C1\U0001F4C2\U0001F493-\U0001F49F\U0001F5A4\U0001F90D\U0001F90E\U0001F9E1\U0001FA75-\U0001FA77"  # 箭头、文件夹、爱心
    t = re.sub(r"(?<=\w)[ \t]+·$", "", t.strip(" ʚɞ◢◣◥◤"))  # 「「重瓣」莫莫2026生诞祭 · 活动情报解禁」
    return re.sub(rf"^[{ends}]+|[{ends}]+$", "", t)


_NOISE = re.compile(r"^@|^\W*(?:官?宣[喽咯啦了]+\W*){1,3}$|^\W*(?:\d{1,2}月\d{1,2}[日号]\W*){1,3}$|^\W*本[周月]\S{0,16}?相?关?(?:演出|活动|出演)(?:情报|信息|安排|一览)\W*$|^\W*[^\s\W]{2,16}[ \t]+(?:演出|活动)安排\W*$|^\W*(?:购票|入场|优惠|票务|活动)?(?:政策|规则)?(?:细则|规则|须知)\W*$|^\W*新规(?:粉丝)?(?:活动|福利|特典|优惠)\W*$|^\W*(?:入场|整理|换票|取票)(?:次序|顺序)\W*$|^\W*(?:[預预][約约]|[報报]名|[購购]票)[ \t]*(?i:url|page|link|网址|链接)\W*(?:网页链接\W*)?$|^\W*[会會][场場场][^\w\s][^\n]*(?:注意|留意)\W*$|^\W*(?:转?[抽送]|兑换)[^\n]{0,40}(?:门票|入场券)|^\W*\d{1,2}[./月]\d{1,2}日?(?:参演|出演|演出)(?:嘉宾|团[体队]|名单)\W*$|不可抗力|(?:本次|本场|此次)(?:活动|演出)(?:临时)?(?:调整|变更|更换|改)|^\W*(?:已|全部|门票|预售票?)*(?:售罄|完售|sold\s*out)\W*$|^(?:大家可以)?(?:无料|免费|免票)(?:入场|观演)|详情见|转发?[+➕&].{0,3}关|抽\s*[一二两三四五六七八九十\d]{1,3}\s*(?:张|位|名|人)|票(?:\([^)\n]*\))?:[^\n]{0,8}\d\s*元|\d\s*元/人|(?:门票|通票|入场券)(?:\([^)\n]*\))?\s*[×x✖*]\s*\d|^[\d:.\-~/\s年月日号]+$|如下\W*$|^\W*(?:本|[这這下]|[就在]*)?(?:周|週|星期)[一二三四五六日天末]\W*\d{1,2}月\d{1,2}日\W*(?:[举舉][行办辦]|见)?\W*$|[电团留]切[^\n]{0,8}(?:开放|上架|上线|预约|下架|截止|\d{1,2}[点:])|^\W*\d{1,2}[./月]\d{1,2}[日号]?(?:[ \t]|[早中下晚][上午]?|\d{1,2}(?::\d\d|点半?)|手动|自动|准时)*开奖?\W*$")  # 最后一样是「『1.8手动开』」：哪天开奖
_LEAVING = re.compile(r"场次后[^\n]{0,16}毕业|正式从[^\n]{1,24}毕业|将?于[^\n]{4,20}(?:正式)?(?:毕业|退团|脱退)[^\n]{0,8}\n[^\n]*(?:感谢|祝愿)")  # 成员毕业公告：里面提到的场次，主办另有自己的帖子
_STOP = re.compile(r"\W*(?:%s)\W*(?:站|场|公演|篇)?\W*" % "|".join(CITIES))  # 「广州站」「广州公演」是巡演的一站，不是演出名
_DECIDED = re.compile(r"[开開]催[决決]定\W*$")
_OPENER = re.compile(r"^\W*为(?:了)?庆祝|^\W*[^\n]{0,14}(?:活动|演出|主催公演)(?:情报)?解禁\W*$")  # 「某某主催活动解禁」是开场白，演出名在下面


_GUEST = re.compile(r"第\s*[一二三四五六七八九十\d]+\s*[弹彈](?![^\n]*(?:近日|即[将將]|敬[请請]))[^\n]*(?:演出|出演|参演|參演|嘉宾|嘉賓|阵容|陣容)[^\n]*\n\s*[^\w\n]*[◤【「『《]\s*([^◢】」』》\n]{2,40}?)\s*[◢】」』》]")


_MORE_ACTS = re.compile(r"(?mi)(?:追加|新增|增加)[了的]?(?:[一两二三四五六\d]{1,2}[组支位])?(?:特别|神秘|惊喜|飞行|参演|出演|演出|登场|嘉宾|团体|团队|偶像|艺人|阵容|guest){1,4}(?:解禁|公开|公布|披露|决定|确定|情报|信息|名单){0,2}[^\w\n@]{0,8}(?:\n[^\w\n@]{0,8}){0,2}(?P<v>@?[^\s@][^\n]*(?:\n[^\w\n@]{0,8}@[^\n]+){0,12})")


_ONE_TEAM = r"@?(?P<%s>[^\s@,:;!?()【】「」『』|/→➜➡。、][^\n@,:;!?()【】「」『』|/→➜➡。、]{0,36}?)"
_TEAM_X, _TEAM_Y, _SHOWS_UP = _ONE_TEAM % "x", _ONE_TEAM % "y", r"(?:出演|参演|參演|登场|参加|出席|演出)"
_STAND_IN = r"(?:紧急|临时)?(?:代替|替代|顶替|接替|替补|替换|补位|救场)"
_SWAPS = [re.compile(p, re.I) for p in (  # x 下去，y 上来
    rf"(?:因|由于)\s*{_TEAM_X}\s*(?:全体|部分|的|成员|团体|个人|行程|突发|身体|临时)[^\n,;。!]{{0,30}}?(?:无法|不能|缺席|不参)[^\n,;。!]{{0,14}},\s*(?:{_SHOWS_UP}|参战)?(?:团体|团队|嘉宾|阵容)?(?:将|现)?(?:更?换|替换|变更|改)(?:为|成)\s*{_TEAM_Y}(?=\s*(?:$|[,;。!()]))",  # 「因乙团成员行程原因无法出席,出演团体更换为丙团」
    rf"(?:原定|原本|本来)(?:由|的)?(?:{_SHOWS_UP}的?)?(?:团体)?\s*{_TEAM_X}\s*(?:因|由于|的|演出|出演|临时|,)[^\n;。!]{{0,40}}?(?:改|换|更换|变更|现|将)?(?:为|由|成)\s*{_TEAM_Y}\s*(?:{_STAND_IN}|{_SHOWS_UP})",
    rf"由\s*{_TEAM_Y}\s*{_STAND_IN}\s*(?:原定的?)?{_TEAM_X}(?:的)?(?=\s*(?:$|[,;。!]|{_SHOWS_UP}))",
    rf"(?:^|(?<=[\s,:」』】)]))(?:将|由)?{_TEAM_X}\s*(?:的)?{_SHOWS_UP}?\s*(?:因故|临时|将|现)?\s*(?:更?换|替换|变更|改)(?:为|成|由)\s*{_TEAM_Y}(?=\s*(?:$|[,;。!()]|{_STAND_IN}|{_SHOWS_UP}))",
)]
_ARROWED = re.compile(rf"(?:^|(?<=[\s,:」』】)])){_TEAM_X}\s*(?:→|➜|➡\ufe0f?|->|=>)\s*{_TEAM_Y}(?=\s*(?:$|[,;。!()]))")
_JOINS = [re.compile(p, re.I) for p in (  # y 是后来加进来的
    rf"(?:由|特邀|邀请到?)\s*{_TEAM_Y}\s*{_STAND_IN}",
    rf"(?:^|(?<=[\s,:」』】)])){_TEAM_Y}\s*(?:将|会)?\s*{_STAND_IN}{_SHOWS_UP}",
    rf"(?:{_SHOWS_UP}|参战)(?:团体|团队|嘉宾|阵容)(?:更?换|替换|变更|改)(?:为|成)\s*{_TEAM_Y}(?=\s*(?:$|[,;。!()]))",
    rf"欢迎(?:我们的|新的?)*(?:朋友|嘉宾|团体|伙伴)*(?:们)?\s*{_TEAM_Y}\s*(?:的)?(?:加入|{_SHOWS_UP})(?:到)?(?:我们|本[次场]|此次|这[次场]|阵容|演出|$|[,。!])",
    rf"(?:追加|新增|增加)\W{{0,6}}{_TEAM_Y}\s*(?:确[定认]|决定|正式)?(?:加入|参战|{_SHOWS_UP})",
    rf"(?:惊喜|神秘|特别|飞行|隐藏|特邀)(?:参演|演出|出演)?(?:嘉宾|团体|阵容)\s*(?:解禁|揭晓|公开|公布|披露){{1,2}}\W{{0,6}}(?:是|为)?\s*{_TEAM_Y}(?=\s*(?:$|[,;。!()]))",
    rf"(?:^|(?<=[\s,:!」』】)])){_TEAM_Y}\s*(?:确[定认]|决定|正式)?(?:加入(?:阵容|本[次场]|此次)?|参战|{_SHOWS_UP})(?:决定|确[定认])",
    rf"(?:阵容|团体|嘉宾)(?:追加|新增)\W{{0,6}}{_TEAM_Y}\s*(?:确[定认]|决定|正式)(?:加入|参战|{_SHOWS_UP})",
    rf"(?:追加|新增)(?:飞行|特别|神秘|惊喜)?(?:参演|演出|出演)?(?:嘉宾|团体)\W{{0,4}}{_TEAM_Y}(?=\s*(?:$|[,;。!()]))",
)]


def swaps(text: str) -> list[tuple[str | None, str]]:
    """主办说「乙团更换为丙团」「阵容变动:乙团 → 丙团」「由丙团代替乙团出演」：[(下去的, 上来的)]；只说谁来顶替、谁是新加的，前一格空着。上来的要是认得的团；说的是几点、几层改成什么，不算。"""
    known, name, out, above = lambda n: norm_name(clean_group(n)) in _homes(), lambda n: clean_group(n.strip()), [], ""
    if not re.search(r"代替|替代|顶替|接替|替补|替换|补位|救场|[换更改][为成由]|[→➜➡]|->|=>|追加|新增|增加|欢迎|揭晓|解禁|公开|公布|披露|决定|确[定认]", text):
        return []
    for line in re.split(r"[\n。;]", text):
        pats = [*_SWAPS, *([_ARROWED] if re.search(r"变[更动化]|调整|更换|替换|换团", above + line) and len(re.findall(r"[→➜➡]|->|=>", line)) == 1 else [])]
        hits = [(name(m["x"]), name(m["y"])) for p in pats for m in p.finditer(line) if known(m["y"]) and norm_name(m["x"]) != norm_name(m["y"]) and not re.fullmatch(rf"(?:{_SHOWS_UP}|参战)?(?:的?(?:团体|团队|嘉宾|阵容))?", m["x"])]
        out += hits or [(None, name(m["y"])) for p in _JOINS for m in p.finditer(line) if known(m["y"])]
        above = line if line.strip() else above
    return list(dict.fromkeys(out))


def find_guests(text: str) -> list[str]:
    """大活动的阵容一弹一弹地公布：「接下来第二弹演出团体是…」下面一行写着是谁；「追加参演团体:某某」只收认得的团。"""
    return list(dict.fromkeys([*(y for _, y in swaps(text)), *(n for m in _GUEST.finditer(text) for n in split_names(m[1]) if not bad_title(n)), *(n for m in _MORE_ACTS.finditer(text) for n in split_names(m["v"]) if norm_name(n) in _homes())]))


def bad_title(t: str) -> bool:
    return bool(_NOISE.search(t) or re.fullmatch(r"\W*(?:(?:20\d\d[年./-])?\d{1,2}[月./]\d{1,2}日?\W*)?(?:(?:周|星期|礼拜)[一二三四五六日天]|(?:公开)?[排彩]练)\W*|\W*[\u4e00-\u9fff]之日\W*", t) or re.match(r"(?:观众|正式)?(?:活动|演出|入场|开场|开演)(?:开始|时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d\W*$", t) or re.search(r"(?:邀请|迎来)了?(?:一位|两位|几位)?(?:飞行|支援)(?:成员|嘉宾)", t) or _is_heading(t) or _FRILLS.search(t) or re.search(r"开启(?:线[上下])?(?:售票|预售|抢票|购票)\W*$", t))


_NOTICE = re.compile(r"[^\n]{0,16}(?:通知|公告|声明|说明|告示|启事|致歉信?|道歉信?)\W*")  # 「病休通知」「临时维护通知」：标题只说这是一则通知


_FAIR_ROW = re.compile(r"^\W*\S[^\n]{1,24}(?:嘉年华|动漫展|漫展|动漫节|音乐节)\s*(?:sp)?\W{0,3}(?:\w{2,4}站)?(?:\s*(?:\d{1,3}(?:st|nd|rd|th)|第\d{1,3}届))?\W*$", re.I)


def _even(t: str) -> str:
    """括号只剩半个的补齐：「某某日 【 WuHan mini Vol.1」「某某 FES】某某庆典」。"""
    for a, b in ("【】", "「」", "『』", "《》", "()", "[]", "“”"):
        if t.count(a) == t.count(b) + 1 and t.rfind(a) > t.rfind(b):
            t = t.rstrip() + b if len(t) - t.rfind(a) > 2 else t[:t.rfind(a)].rstrip()
        elif t.count(b) == t.count(a) + 1 and (a not in t or t.find(b) < t.find(a)):
            t = re.sub(r"\s+", " ", t.replace(b, " ", 1)).strip()
    return t


_DATED_MEET = re.compile(r"(?mi)^[^\w\n]*(?:20\d\d(?:0[1-9]|1[0-2])[0-3]\d|(?:20\d\d[年./-])?\d{1,2}[月./-]\d{1,2}日?)[^\w\n]+([^\s\d,，。@:|][^\n,，。@:|]{1,28}?off\s*会)[^\w\n]*(?:(?:紧急|正式|决定|即?[将將])*(?:[开開]催|[举舉][办辦行]|来袭|启动))?\W*$")


_CREST = re.compile(r"([^\w\s@#:(\[【<「『《]{2,})[ \t]*([^\W\d_][^\n:@#,，。!！?？]{1,23}?)[ \t]*([^\w\s@#:)\]】>」』》]{2,})")
_CREST_NOT = re.compile(r"入场|无料|免费|票|开[启催售演场放]|预[约告]|解禁|情报|公开|主题|宿题|演出|阵容|嘉宾|时间|地点|周边|特典|[日行]程|出席|成员|决定|定档|感谢|期待|大家|一起|我们|[你请了吧啦]")


def _crest(line: str) -> str | None:
    """「某团 Oneman Live开催」下面单独一行「‧₊🌱新的气息🌱₊‧」，两边花边对称：是这一场的副标题。"""
    m = _CREST.fullmatch(line.strip())
    return m[2] if m and {*m[1]} & {*m[3]} and not _CREST_NOT.search(m[2]) else None


_WHO_WEARS = re.compile(r"(?m)^[^\w\n]*(?:(?:出席|出勤|参演|参与|参加)(?:成员|人员|衣装|服装)|(?:演出|特典)(?:会)?(?:衣装|服装?)|飞行(?:成员|嘉宾)?)[ \t]*[:@][^\n]*$")


def find_title(text: str) -> str:
    if len({m[1] for m in _CREDIT.finditer(text)}) > 1 and (rows := [l for l in text.split("\n") if _SHOW_WORD.search(re.sub(r"[《「『【][^》」』】\n]*[》」』】]", "", l)) and not _CREDIT.search(l) and not _SPOKEN.match(l)]):
        text = "\n".join(re.split("[📍📌🏠]", l)[0] for l in rows)  # 新歌预览、MV：「《ONE》作词:… 作曲:…」是歌名，下面「1月2日 某团 2ND ANNIVERSARY ONEMANLIVE 首演」才是演出名
    if re.search(r"(?mi)^.*(?:歌单|set\s?list)\W*$", text):  # 「某某 OM歌单」下面一首一行的，不是演出名
        text = re.sub(r"(?mi)^\W*(?:part\W{0,2}\d+|(?!\d+/\d)\d{1,2}[/.、].*)$", "", text)
    text = re.sub(r"(?m)^[^\w\n]*(?:观众|正式)?(?:活动|演出|入场|开场|开演)(?:开始|时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d[^\w\n]*$|^[^\w\n]*[^\n]{0,10}以[^\n\d]{1,8}为准[^\w\n]*$", "", text)  # 「活动开始:13:00」「(tt以文案为准)」
    t = _raw_title(text)
    if _WHO_WEARS.match(t):  # 「出席成员:甲&神秘支援成员」「飞行@某某」「出席衣装:私服」不是演出名：这几行拿掉再找
        t = _raw_title(_WHO_WEARS.sub("", text))
    t = clean_title(t)
    if not _SHOW_WORD.search(t) and not _FAIR_ROW.search(t) and len(rows := {re.sub(r"^\W+|\W+$", "", l) for l in text.split("\n") if _FAIR_ROW.search(l) and not re.search(r"[,，。!?:#@]|[我你咱们逛]|一起|前往|相约|(?<!未)来", l)}) == 1:
        t = re.sub(r"^\d{1,2}月\d{1,2}日\s*", "", rows.pop())  # 开头是招呼语，下面单独一行写着「某某动漫游戏嘉年华SP·武汉站」
    if re.fullmatch(r"\S{2,16}\s?主[催办辦]\W*", t) and (m := re.search(rf"{re.escape(t)}[^\w\n]*\n+[^\w\n]*([A-Za-z\u3040-\u30ff\u4e00-\u9fff][^\n:|/@#\d,，。!！?？]{{2,28}})\n", text)) and not _FIELD_LINE.search(m[1]) and not _is_heading(m[1].strip()) and not re.search(r"情报|信息|公[开布]|解禁|开催|演出|活动|阵容|团体|来[啦了]", m[1]):
        t = clean_title(m[1])  # 「【某团主催🧬】」下一行「Axis Mundi」才是演出名
    if not _SHOW_WORD.search(t) and (m := re.search(r"情[报報][^\w\n]*\n+[^\w\n]*20\d\d年\d{1,2}月\d{1,2}日[ \t]+([A-Za-z\u4e00-\u9fff][^\n,，。:|@#]{4,36})\n", text)) and (_SHOW_WORD.search(m[1]) or re.search("idol", m[1], re.I)):
        t = clean_title(m[1])  # 开头是贺词，「主催演出情报」下一行「2026年1月24日 某某 IDOL FES」
    if (m := re.match(r"\s*#(20\d\d年?[^#\n]{4,30}(?:晚会|嘉年华|漫展|动漫节|音乐节|fes|live))#[ \t]*\n", text, re.I)) and re.search(r"[,，]", t) and re.search(r"[!！~]$", t):
        t = m[1]  # 第一行只有话题「#2025年某某跨年晚会#」，下一行是招呼语
    if (m := re.match(r"\W*([^\W\d][^\n\d,，。:!?@#]{3,14}?)[ \t]*\n[ \t]*([\u4e00-\u9fff]{2,8}[ \t]*vol\.?[ \t]*\d+)[ \t]*\n", text, re.I)) and t == m[1].strip() and re.search("[A-Za-z]", t):
        t = f"{t} {m[2]}"  # 「IDOL UNITY」下一行「偶像联合VOL.32」
    if not _SHOW_WORD.search(t) and not re.search(r"\d", t) and t != "未命名场次":  # 选中的是副标题、小标题：开头几行里还有一行写着「某某 Fes vol.8」
        rows = [re.sub(r"^[^\w(]+|[^\w)）~]+$", "", re.sub(r"#([^#\n]{2,40})#", r" \1 ", l)).strip() for l in text.split("\n")[:6]]
        rows = [re.sub(r"\s+", " ", re.sub(r"^(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?(?:\([^)]*\))?\s*", "", r)) for r in rows if 6 <= len(r) <= 56 and re.search(r"(?<![a-z])vol\W{0,2}\d+(?:\.\d)?\W*(?:in\W?\S{2,4})?$", r, re.I) and _SHOW_WORD.search(r) and not re.search(r"[,，。:|@]|感谢|下次|上次|往期|回顾|贩|抽|入场|[\u4e00-\u9fff][!！].*\s", r) and not _FIELD_LINE.search(r)]
        t = clean_title(rows[0]) if len(rows) == 1 else t
    if re.fullmatch(r"(?:one|two|three|\d)\s*-?\s*man(?:\s*live)?(?:\s+in\s+[\w ]{2,14})?", t, re.I):  # 「2Man Live in 某市」只是形式：单独一行的「☁️ 某某馆 🐬」，下文又写「在「某某馆」等你」，才是名字
        own = [x for l in text.split("\n")[:8] if 2 < len(x := re.sub(r"^\W+|\W+$", "", l)) < 24 and not re.search(r"[@#,，。:]", x) and re.search(rf"[「『《]\W*{re.escape(x)}\W*[」』》]", text)]
        t = f"{own[0]} {t}" if len(own) == 1 else t
    if _is_heading(t) and (row := next((l for l in text.split("\n")[1:9] if 6 <= len(l) <= 60 and _SHOW_WORD.search(l) and not re.search(r"[,，。:!！?？@#|]|\d\s*[月./]\s*\d", l) and not _is_heading(l)), None)):
        t = clean_title(row)  # 「【今日公演通知】」下面几行才写着「📅某某·未来~1st Anniversary~」
    if (m := re.search(r"[\U0001F300-\U0001FAFF]", t)) and t.count(m[0]) == 1 and m.start() and (f"{t}{m[0]}" in text or f"{m[0]}{t}" in text):
        t = re.sub(r"\s+", " ", t.replace(m[0], " ")).strip()  # 「某某vol.19 💥跨年回💥」：后面那个去掉了，前面那个也不留
    if t.count("~") == 1 and re.search(r"vol\.?\s*[\d.]+~$", t, re.I):
        return t[:-1]  # 「某某 idol live Vol.1~」
    if re.fullmatch(r"\W*[^\s\W][^\n,，。:!]{1,20}?本周的?(?:演出|活动|公演)(?:信息|情报|安排|预告|一览)\W*", t):
        return "未命名场次"  # 「某团本周演出信息」
    if len(re.findall(r"@", t)) > 1 and re.search(r"、[ \t]*@", t):
        return "未命名场次"  # 「出席成员:@莫莫-甲团 、@琉璃-甲团」：一串人
    if re.search(r"\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d$", t):  # 正文没写名字，捡到的是时间表里的一行「甲团 13:00-13:15」：看话题
        tags = {*re.findall(r"#([^#\n]{2,16}(?:偶像日|偶像之夜|(?i:fes)))#", text)}
        return tags.pop() if len(tags) == 1 else "未命名场次"
    return f"{t}~" if t.count("~") % 2 and f"{t}~" in text else t  # 「Vol.81 ~某某生诞祭~🥎」：后面那个波浪号跟着表情一起去掉了


_TALK = re.compile(r"\s*(?:(?:活动|演出)?(?:情报|信息|详情)(?:披露|公开|解禁|公布|预告)?|披露|开催|来袭|来啦)\W*$")


_ZODIAC = str.maketrans("🐭🐮🐯🐰🐲🐍🐴🐑🐵🐔🐶🐷", "鼠牛虎兔龙蛇马羊猴鸡狗猪")
_UNDER = re.compile(r"[^\w@]*((?:[鼠牛虎兔龙蛇马羊猴鸡狗猪]年)?封箱|(?<=🎂)[^\W\d][^\n:@#,，。!！?？]{1,16}生[诞誕]祭)(?:\s*[^\w\s@:：,，。]+)?\s*")  # 演出名正下方单独一行：「马年封箱🧨」「🎂莫莫Momo生诞祭🎂」


def _whole_title(text: str, title: str) -> str:
    """团体自己的大场：「重大发表」下面写着「1ST ANNIVERSARY ONEMAN LIVE」；「某某 2027 生日 SP」下一行才是「First Light」。"""
    lines = [l for l in re.sub(r"#[^#\n]{1,40}#", " ", text).split("\n") if re.search(r"\w", l)][:9]
    tidy = lambda l: _TALK.sub("", re.sub(r"^[^\w【「『《]+|[^\w)）」』】》~!?]+$", "", re.sub(r"@\S+", "", l))).strip()
    big = [(i, tidy(l)) for i, l in enumerate(lines) if (_BIG.search(l) or re.search(r"20\d\d\s*生[诞誕]\W*$", l)) and len(re.sub(r"\W", "", l)) <= 40 and not re.search(r"[,，。]|活动信息|演出信息|情报\s*[】」]", l)]
    if re.search(r"\w{4}情报$", title) and (whole := next((b for _, b in big if norm_name(title[:-2]) in norm_name(b) and not b.endswith("情报")), None)):
        return clean_title(whole)  # 「【FINALONEMAN情报】」，下面才是「某团 Final Oneman」
    if longer := next((b for _, b in big if b.startswith(title) and len(b) > len(title)), None):
        return clean_title(longer)  # 第一行「甲团一周年」，下面才是「甲团一周年纪念Live」
    if len(lines) > 1 and re.search(r"(?:one|two|three)\s*-?\s*man|专场|周年|anniversary|生[诞誕]|生日", title, re.I) and re.fullmatch(rf"\W*{re.escape(title)}\W*(?:(?:演出)?(?:预告|情报|详情|公演)(?:公开|解禁|公布|披露)?|开催(?:决定)?)?\W*", lines[0]) \
            and (x := m[1] if (m := re.fullmatch(r"\W*[『「《]\s*([^』」》\n]{2,24}?)\s*[』」》]\W*", lines[1])) else re.search(r"man|专场", title, re.I) and _crest(lines[1])) and not re.search(r"\d\s*[月./:]\s*\d|@", x) and not _is_heading(x) and norm_name(x) not in norm_name(title):
        return f"{title}「{x}」"  # 「『某团 Final OneMan』预告」，下一行单独写着「『624光年』」
    if norm_name(clean_title(tidy(lines[0]))) == norm_name(title) and re.search(r"vol\W*\d|fes|live|祭|第\S+[弹回场届]", title, re.I) and (x := next((m[1] for l in lines[1:4] if (m := _UNDER.fullmatch(l.translate(_ZODIAC)))), None)) and norm_name(x) not in norm_name(title):
        return f"{title} {x}"
    if len(lines) > 1 and not _SHOW_WORD.search(title) and norm_name(clean_title(tidy(lines[0]))) == norm_name(title) and re.search(r"off\s*会|派对|茶会|见面会|轰趴", n := tidy(lines[1]), re.I) and 3 < len(n) <= 24 and not re.search(r"[\d,，。:!?@|「『《【]|预约|物贩|通贩", n) and not _is_heading(n) and not _COLUMN.search(n):
        return clean_title(n) if norm_name(title) in norm_name(n) else f"{title} {clean_title(n)}"  # 第一行只写着自己的名字，下一行「新年 KTV/桌游 off 会」才说是什么
    if not big or (_SHOW_WORD.search(title) or "主催" in title) and not re.search(r"信息|导航", title):
        return title
    at = next((i for i, l in enumerate(lines) if title[:8] in l), None)
    if at is None or re.fullmatch(r"(?:重[大磅要]|最新)?(?:发表|公布|消息|通知|官宣)|.*(?:信息|情报|安排|公告)", title) or title in big[0][1]:
        return clean_title(big[0][1])
    merch = lambda l: re.search(r"[贩販]售|预售|应援|周边|启动|解禁", l) or not re.search(r"[A-Za-z\u3040-\u30ff\u4e00-\u9fff]{2}", l)
    return f"{clean_title(big[0][1])}「{title}」" if (big[0][0] == at - 1 or big[0][0] < at and all(merch(l) for l in lines[big[0][0] + 1:at])) and len(big[0][1]) <= 36 and re.search(r"生日|生[诞誕]|周年|(?:one|two|three)\s*-?\s*man|专场", big[0][1], re.I) else title


_FAIR = re.compile(r"(?:^|[\s@「『《【:,，。]|逛|参加|来到|登陆|登上|前往|相约|空降|做客)((?:第\d{1,3}届)?(?![第本该次这那此逛参去在])[\u4e00-\u9fffA-Za-z+]{2,14}(?:动漫展|漫展|动漫节|动漫嘉年华))(?!拼盘|周边|无料|票)", re.M)


def _fair(text: str, title: str) -> str:
    """「和小F前往中原大地 逛郑州平行线动漫展」：团体去的是漫展，演出名就是漫展的名字。"""
    if _SHOW_WORD.search(title) or re.search("漫展|动漫节|嘉年华", title):
        return title
    if m := re.search(r"(?m)^[^\w\n]*([^\n,，。:@!?【】]{4,24}(?:派对|动漫展|漫展|动漫节|嘉年华))[^\w\n]*\n[^\w\n]*(?:活动|展会)?(?:日期|时间)\W[^\n]*共\s*[2-7二两三四五六七]\s*天", text):
        return m[1]  # 「东莞某某次元派对 / 【日期】2026年10月16日-18日(共3天)」
    names = {re.sub("^(?:逛|参加|来到|登陆|登上|前往|相约|空降|做客)", "", m[1]) for m in _FAIR.finditer(text)}
    return names.pop() if len(names) == 1 else title


_FAIR_TITLE = re.compile(r"漫展|同人展|动漫(?:展|节|[^\s\w]?\w{0,3}嘉年华)")
_PLATFORM = re.compile(r"(?:互动|主|副|次元|中央|中心)舞台")


def _fair_days(text: str, done: list[dict]) -> dict[str, list[str]]:
    """漫展开几天，地偶写在哪一天那一行、那一段下面：{日期: 那一行写着的团}。写着「1月1日-3日」的那行说的是整个漫展。"""
    days, out, at = {(int(e["date"][5:7]), int(e["date"][8:])): e["date"] for e in done}, {}, None
    for l in re.sub(r"#[^#\n]+#", " ", text).split("\n"):
        hit = [(days.get((int(x[1]), int(x[2]))), x[3]) for x in re.finditer(r"(?<![\d.])(?<!\d:)(?:20\d\d\s*[年./]\s*)?(1[0-2]|0?[1-9])\s*[月./]\s*(3[01]|[12]\d|0?[1-9])(?!\d)\s*[日号]?(\s*(?:\([^)\n]*\)\s*)?[-~–—至到&、/]\s*\d{1,2}(?!\s*:|\d))?", l)]
        at = (hit[0][0] if len(hit) == 1 and not hit[0][1] else None) if hit else at if re.search(r"\w", l) else None
        if at and (m := re.search(r"地下?偶像|地偶|偶像(?:拼盘|舞台|团体|专场|演出|live)|(?:参演|出演|演出)(?:团体|阵容)", l, re.I)):
            who = re.match(r"[^\w\n:]*:\s*(\S.*)", l[m.end():])
            out.setdefault(at, []).extend(split_names(who[1]) if who else [])
    return out


def _at_fair(text: str, done: list[dict]) -> list[dict]:
    """漫展里的地偶节目：「互动舞台」是在哪演，不是演出名；「时间:9:00-17:00」是开门的时间，不是开演。漫展开三天、没写哪天有地偶的，等写明了哪天再说。"""
    stage = set(_PLATFORM.findall(text))
    for e in done:
        if _FAIR_TITLE.search(e["title"]) and e["start"] and e["end"] and int(e["end"][:2]) - int(e["start"][:2]) >= 6 and not re.search(r"(?:演出|舞台|公演)时间", text):
            e.update(start=None, end=None)
        if _PLATFORM.fullmatch(e["title"]):
            e["title"] = _fair(text, "未命名场次")
        if len(stage) == 1 and e["venue"] and not _PLATFORM.search(e["venue"]):
            e["venue"] += f" {[*stage][0]}"
    if len(done) < 2 or len({(e["title"], e["venue"]) for e in done}) > 1 or not _FAIR_TITLE.search(name := _fair(text, done[0]["title"])) or _SHOW_WORD.search(name):
        return done
    told, plain = _fair_days(text, done), lambda e: not (e["lineup"] or e["start"] or e["open"])
    for e in done:
        e.update(title=name, lineup=e["lineup"] or told.get(e["date"]) or [])
    if re.search(r"(?:[两二三四]|每)天(?:都|均)(?:[有在来会]|能)", text):  # 「我们两天都在」
        return done
    return [e for e in done if e["date"] in told or not plain(e)]  # 「1月2日 地下偶像拼盘」：只有那一天


def big_news(text: str, ref: dt.date) -> bool:
    """开头几行说的是周年、专场、生诞这类自己办的大场，而且日子还没到。"""
    text = normalize(text)
    lines = [l for l in re.sub(r"#[^#\n]{1,40}#", " ", text).split("\n") if re.search(r"\w", l)][:8]
    return any(map(_BIG.search, lines)) and (any(d >= ref for _, d in find_event_dates(text, ref)) or bool(_SEE_YOU.search(text)))


_ON_AIR = re.compile(r"\W*(?:线上\W*|(?:(?:b站|哔哩哔哩|bilibili|抖音|微博|小红书|快手|视频号|淘宝|线上|官方)\W*)*直播间?\W*\d*\W*)", re.I)
_MEETUP = re.compile(r"(?:off\s*会|见面会)\W*(?:(?:vol\W*)?\d{1,2}(?:\.\d)?)?\W*$", re.I)


def meetup(e: dict, text: str, ref: dt.date) -> bool:
    """这一场就叫某某OFF会、某某见面会，日子也写全了：带年份或者星期几。「12.19 off会」这样顺口一提的不算；「某某动漫展 声优见面会」是漫展的节目。"""
    text = normalize(text)
    return bool(_MEETUP.search(e["title"])) and not _FAIR_TITLE.search(e["title"]) and e["date"] >= ref.isoformat() and any(
        (m["y"] or re.match(r"\s*\(?(?:周|星期)[一二三四五六日天]", text[m.end():])) and (d := _mk_date(m, ref)) and d.isoformat() == e["date"] for m in _DATE.finditer(text))


def own_bill(text: str, me: str, title: str, known=lambda n: None) -> tuple[list[str], str]:
    """团体自己办的场：阵容没写就是她们自己，写着「甲 x 乙 TwoMan」的是两家；演出名只写「一周年 ONEMAN」的，前面补上是谁的。

    known：这几个字是哪个团，不认识的给 None。「下次见 ReNus」「云梦 跨年」这样前后带着别的字的，挑出团名。"""
    m = re.search(r"^\W*([^\n]{2,30}?)\s*(?:[×✕✖&]\ufe0f?|(?<=\s)x(?=\s)|(?<![A-Za-z])x(?![A-Za-z]))\s*([^\n]{2,30}?)\s*(?:two|2)\s*-?\s*man", normalize(text), re.I | re.M)
    two = [re.sub(r"^@", "", x).strip() for x in m.groups()] if m else []
    two = [y for x in two if (y := known(x) or next(filter(None, map(known, x.split())), None) or (None if re.search(r"\s", x) else x))]
    if not two and _MEETUP.search(title):  # 「ReNus × 云梦 Special off会」：认得的团才算
        two = [y for x in re.split(r"\s*(?:[×✕✖&]\ufe0f?|(?<=\s)x(?=\s))\s*", _MEETUP.sub("", title)) if (y := me if norm_name(me) in norm_name(x) else known(x) or next(filter(None, map(known, x.split())), None))]
    whose = re.match(r"\W*([^\n]{2,24}?)[\s·・的]*(?:结成|出道|成立)?\s*[\d一二两三四五六七八九十]+\s*(?:周年|(?:st|nd|rd|th)\b)", title, re.I)
    if whose and (host := known(whose[1])) and norm_name(host) == norm_name(whose[1]) and norm_name(host) not in norm_name(me) and norm_name(me) not in norm_name(host):
        return [host, *(n for n in two or [me] if norm_name(n) != norm_name(host))], title  # 「甲团一周年纪念Live」是乙团发的：甲团的好日子，乙团去帮忙
    if re.search(r"(?:one|two|three|[1-4])\s*-?\s*man|周年|anniversary|off\s*会|见面会", title, re.I) and not any(norm_name(x) in norm_name(title) for x in (me, *_RUNS.findall(me)) if len(norm_name(x)) >= 2):
        title = f"{me} {title}"
    return two if len(two) > 1 and any(norm_name(me) in norm_name(x) or norm_name(x) in norm_name(me) for x in two) else [me], title


_RUNS = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]+|[A-Za-z][A-Za-z' ]+")


def helpers(text: str, ref: dt.date) -> list[str]:
    """自己的专场请了谁来助演：「【助演团队】:」「SPECIAL GUEST」下面一行一个 @。写在日期前面的，几天都来；写在某一天里的，只有一天才算得清。"""
    text = normalize(text)
    m = re.search(r"(?mi)^[^\w\n]*(?:(?:特邀|本场)?助演(?:团[队体]|嘉宾|阵容|组合|艺人)?|(?:special\s*)?guests?)[^\w\n@]*(?:\n[^\w\n@]*)?((?:@[^\s@]{2,40}[^\w\n@]*(?:\n[^\w\n@]*(?=@))?)+)", text)
    days = find_event_dates(text, ref)
    if not m or len({d for _, d in days}) > 1 and m.start() > days[0][0]:
        return []
    return split_names("\n".join(a for a in re.findall(r"@[^\s@]+", m[1]) if not re.search(r"\w[-_]+(?!off)[^\W_]{2,}", a, re.I)))  # 「@柚凛_某团」是哪位成员来客串，不是一个团


def beside(text: str, me: str) -> list[str]:
    """自己办的场，参演的一行一个、没写「阵容」：「主催@我们」的帖子里单独一行又是「@我们」，挨着的几行就是一起演的。"""
    lines, own = normalize(text).split("\n"), rf"\W*@{re.escape(normalize(me))}\s*"
    at = [i for i, l in enumerate(lines) if re.fullmatch(own, l)]
    if len(at) != 1 or not re.search(rf"主[办辦催](?:方|单位)?\W{{0,4}}@{re.escape(normalize(me))}(?![\w-])", text := "\n".join(lines)):
        return []
    a = b = at[0]
    name = lambda l: re.fullmatch(r"\W*[\w·'& \-]{2,24}(?:\((?:乐队|偶像|团体|嘉宾|飞行)\))?\W*", l) and not re.search(r"\d[:.]\d|免费|入场|开演|地[址点]|时间", l)
    while a and name(lines[a - 1]):
        a -= 1
    while b + 1 < len(lines) and name(lines[b + 1]):
        b += 1
    return list(dict.fromkeys(filter(None, (clean_group(re.sub(r"\([^()]*\)", "", l).strip(" @")) for l in lines[a:b + 1]))))


def hosted(me: str, title: str) -> bool:
    """「JOYFUL动物园跨年派对」「GWIDOL 珠江跨年航班」：演出名里写着她们自己的派对、专场。"""
    return bool(re.search(r"派对|专场|航班|游[轮船]|party(?![a-z])", title, re.I)) and any(norm_name(x) in norm_name(title) for x in _RUNS.findall(clean_group(me)) if len(norm_name(x)) >= 2)


_NUMBERED = re.compile(r"(?:live|fes|festival|party|拼盘|偶像日|祭)[^\n《]{0,12}(?<![A-Za-z])vol\.?\s*\d", re.I)


_CREDIT = re.compile(r"(作[词詞]|作曲|[编編]曲|[编編]舞|混音|母[带帶])(?=[^\n]{0,24}?[:@])", re.I)  # 新歌的制作名单
_SPOKEN = re.compile(r"\W*(?:这[场次]有|所以|因为|因此|但是|虽然|如果|谢谢|感谢)[\u4e00-\u9fff,，]")  # 正文里的一句话，不是演出名


def _raw_title(text: str) -> str:
    """演出名几乎总在开头几行：先看括号里的，再看第一行像样的文字。"""
    text = re.sub(r"[ \t]*【[ \t]*((?:%s)|(?:%s))[ \t]*】" % ("|".join(CITIES), "|".join(_PINYIN)), r" \1", text, flags=re.I)  # 「某某日×某某 【 Guangzhou 】」：括号里只是城市
    text = "\n".join(l for l in text.split("\n") if not re.search(r"\S", l) or re.search(r"[^\W\d_\uff9e\uff9f]", l) or not re.search(r"[\uff9e\uff9f]", l))  # 「✧･ﾟ:♬⋆♩」：整行都是花边
    if re.search(r"\w[^\n]*\n[^\n]*\w", text):
        text = re.sub(r"\A((?:[^\n]*\n){0,3}?)[^\w\n]*(?:联合)?主[催办][ \t]*:[^\n]*\n", r"\1", text)  # 「主催:某某 & @乙社 联合主办」写在演出名上面
    top = [l for l in text.split("\n")[:5] if re.search(r"\w", l)]
    if top and (m := re.fullmatch(r"\s*([\u2600-\u27bf\U0001F300-\U0001FAFF])\ufe0f?[ \t]*([^\n]{4,40}?)[ \t]*\1\ufe0f?[ \t]*[初一二三四五终][宣弹][^\w\n]*", top[0])) and not bad_title(m[2]):
        return m[2]  # 「✨某某·群星共鸣✨ 二宣」
    if top and (m := re.fullmatch(r"[^\w\n]*[◤◸⌜┏╔]\s*([^\n◢◿⌟┛╝,，。]{4,40}?)\s*[◢◿⌟┛╝][^\w\n]*", top[0])) and _SHOW_WORD.search(m[1]) and not (bad_title(m[1]) or _COLUMN.search(m[1]) or _SCHEDULE.search(m[1])):
        return m[1]  # 「◤ 某某之夜 in 某市 ◢」
    if top and (m := re.fullmatch(rf"\W*(?:20\d\d[年./])?\d{{1,2}}[月./]\d{{1,2}}日?[ \t]*(?:{'|'.join(CITIES)})[ \t]*\|[ \t]*([^\n|,，。:@]{{4,30}}(?:活动|咖啡厅?|派对))\W*", top[0])):
        return m[1]  # 「📅5.4海口|某某一日女仆咖啡活动」
    if top and (m := re.fullmatch(r"\W*[^\s\d【】]{2,10}[ \t]*20\d\d\.\d{1,2}\.\d{1,2}[ \t]*【([^】\n]{4,40})】\W*", top[0])) and _SHOW_WORD.search(m[1]):
        return m[1]  # 「某某观测日2026.12.12【某某 Vol.01】」
    if not re.search(r"[【《「『]|vol|fes", "\n".join(top), re.I) and len(hers := re.findall(r"(?mi)^[^\w\n]*\d{1,2}[./月]\d{1,2}日?[ \t]*([^\W\d][^\n:。,，、/]{1,20}?(?:生日|生[诞誕]|毕业|周年)[ \t]*(?:sp|公演|专场|派对|祭))[^\w\n]*$", text)) == 1 and not re.search(r"vol|fes|live", hers[0], re.I):
        return hers[0]  # 开头几行是口号，中间单独一行「🦚1.24莫莫Momo生日sp」
    if top and (m := re.fullmatch(r"[^\w\n]*([^\s「『【《:][^\n「『【《:]{2,30}(?:fes|live|祭|公演|party)[^\w\n「『【《]*[×x&]?[ \t]*[「『][^」』\n]{2,30}[」』][ \t]*[^\n「『【《:,，。!]{2,24}?(?:祭|sp|专场|公演|live|fes))(?:[ \t]*(?:活动)?(?:情报|公开|解禁|官宣|正式|公布))*[^\w\n]*", top[0], re.I)):
        return m[1]  # 「某某 FES! × 『副标题』莫莫2026生诞祭 活动情报正式解禁」
    if len(top) > 1 and re.search(r"[!~]\W*$", top[0]) and not re.search(r"[【《「『]|vol", top[0], re.I) and (m := re.fullmatch(r"\s*([\u2600-\u27bf\U0001F300-\U0001FAFF]\ufe0f?)[ \t]*([^\n:,，。!]{4,30}?)[ \t]*\1\s*", top[1])) and re.search(r"拼盘|专场|公演|fes|live", m[2], re.I):
        return m[2]  # 第一行是口号「国庆一次性看个爽!」，下一行「✨某某漫展·偶像拼盘✨」
    if len(top) > 1 and not _SHOW_WORD.search(top[0]) and re.fullmatch(r"\W*[「『“\"][^」』”\"\n]*[,，。!！?？][^」』”\"\n]*[」』”\"]\W*", top[0]) and (m := re.fullmatch(r"\W*([^\s,，。:@][^\n,，。:@]{4,40}?)\W*", top[1])) and re.search(r"(?:fes|live|vol)\W?\d|公演$|专场$", m[1], re.I):
        return m[1]  # 第一行是引号里的一句口号，下一行「某某 FES.2 某某主题公演」
    if (m := re.match(r"\W*【([^】\n]{2,16}live)】[ \t]*([^\n【】:,，。]{4,40}?\d)[ \t]*(?:正式)?开催", text, re.I)) and _SHOW_WORD.search(m[2]):
        return f"{m[1]} {m[2]}"  # 「【某某Live】某某 Fes 1.0开催」
    text = re.sub(r"([【「『][^#\n】」』]*)#([^#\n【】「」『』]{2,30})#(?=([^#\n【】「」『』]*)[】」』])", lambda m: f"{m[1]}{m[2]}" if re.search(r"\w", m[1] + m[3]) else m[0], text)  # 「玖月·#某某研究会# vol.1」「【#某某室#启动回】」：话题就是名字的一截
    if (m := re.search(r"\n[ \t]*暨[ \t]*\n([^\n@,，。:]{4,40})", text[:200])) and re.search(r"(?<![a-z])sp(?![a-z])|生日|" + _SHOW_WORD.pattern, m[1], re.I):
        return re.sub(r"[ \t]*(?:\([^)\n]*\))?[ \t]*(?:by)?[ \t]*$", "", m[1])  # 「某某首次策划 / 暨 / “某某”主题sp(生日) by@莫莫」
    if (m := re.search(r"(?m)^[ \t]*(?:📋\ufe0f?[ \t]*|拼盘[ \t]*:[ \t]*)([^\n:]{4,80}?)[ \t]*$", text)) and _SHOW_WORD.search(m[1]):
        return re.sub(r"^[^\w【「『《(]+|[^\w】」』》)~!?。]+$", "", re.sub(r"^【([^】]+)】(?=\W*$|~)", r"\1", m[1]))  # 「📋 某某 Vol.27 『副标题』」「拼盘:某某vol.04」：专门写名字的一行
    if m := re.search(r"(?m)^[^\w\n]*[^\s:「『]{2,24}主催[^\w\n「『]*\n[ \t]*[「『]([^」』\n]{3,40})[」』][^\w\n]*$", text):
        return m[1]  # 「某某主催」下一行「演出名」
    if (m := re.match(r"[^\n]*(?:[一二三四五终初][宣弹]|来袭|官宣|公开)[^\n]*\n[^\w\n#]*#([^#\n]{4,40})#[^\w\n]*\n", text)) and re.search(r"\bvol\.?\s*\d|第.{1,3}[届回弹]", m[1], re.I):
        return m[1]  # 「✨某某二宣来袭✨」下一行「#演出名 Vol.3 in 某市#」
    if (m := re.match(r"\W*[一二三四终初]宣\W+([^\n!,，。]{4,40}?)[ \t]*(?:震撼|重磅|正式|强势|火热)?来袭", text)) and not bad_title(m[1]):
        return m[1]  # 「终宣!!某某only 1.0 震撼来袭」
    if (m := re.search(r"我在秀动发现[^\n「]{0,12}「(?:\s*【[^】\n]*】(?=[^\n]*\w))?\s*([^\n]{3,60}?)\s*」(?=\s*(?:@|网页链接|\n|$))", text)) and _SHOW_WORD.search(m[1]):
        return m[1]  # 从秀动直接分享出来的：「我在秀动发现一场有趣的演出「【…】某某 vol.1」」
    if m := re.match(rf"\W*(?:\d{{1,2}}\.\d{{1,2}}\W+)?[「『]([^」』\n]{{4,30}})[」』]\s*(?:登陆|空降|降临|来到|落地)(?:{'|'.join(CITIES)})", text):
        return m[1]  # 「9.15 |「某某次元趴」登陆深圳 …」
    if top and re.search(r"[喊叫约邀][你您]|[一1]起(?:跨年|过年|玩)", top[0]) and not _SHOW_WORD.search(top[0]) and (m := next(filter(None, (re.fullmatch(r"\W*\d{1,2}(?:月\d{1,2}日|[./]\d{1,2})(?:\([^)]{1,4}\))?[^\w【「『]+([^\s:,，。!@【「『][^\n:,，。!@【「『]{2,22}(?:夜|晚会|派对|祭))\W*", l) for l in top[1:4])), None)):
        return m[1]  # 「某某喊你一起跨年啦」是口号，下面一行「12月31日 🍻 某某跨年干杯夜」
    if m := re.match(r"\W*(vol\.?\s*[\d.]+)(?:[^\w\n]*(?:来[啦了袭]|情报|公开|官宣))?[^\w\n]*\n\W*([^\n]{4,40}(?<![a-z])(?:fes|live|festival|party))[^\w\n]*\n", text, re.I):
        return f"{m[2]} {m[1]}"  # 「Vol 2.0来啦!」下一行才是演出名
    lines = [l for l in re.sub(r"#[^#\n]{1,40}#", " ", text).split("\n") if re.search(r"\w", l) and not re.match(r"\W*(?:20)?\d\d年的?第[一1]场(?:演出|活动|live)\W*$", l, re.I)][:6]
    if any(_SHOW_WORD.search(l) and not re.search(r"[,，。]", l) and not _FIELD_LINE.search(l) and not _OPENER.match(l)
           and not re.match(r"\W*[📍📌🏠🚏]", l) and not _LIVE_HOUSE.fullmatch(re.sub(r"^\W+", "", l)) for l in lines):
        lines = [l for l in lines if not _OPENER.match(l)]
    lines = [l for l in lines if not re.match(r"\W*(?:[转砖](?:发|评|关|赞|[+➕&·/ ]){1,6}\W{0,3}[抽揪]|[抽揪]\s*\d+\s*[位人个张]|【[^\w\n]*[抽揪]\s*\d+\s*[位人个张])", l)] or lines  # 「【砖关赞】抽2位分别得[Vol.18入场]」
    lines = [l for l in lines if not re.search(r"线上\S{2}\W{0,3}线下\S{2}\W*$", l)] or lines  # 「某某企划 线上蓄能💫线下相见💫」是口号
    lines = [re.sub(r"^\W*票务(?=[^\s\d:/|,，。]{4,}[^\n:]*(?:idol|live|fes|拼盘))", "", l, flags=re.I) for l in lines]
    lines = lines[:next((i for i, l in enumerate(lines) if i and re.fullmatch(r"\W*(?:参演|出演|演出|登场)?(?:团体|团队|阵容|名单|嘉宾)\W*|\W*(?:参演|出演|演出|登场)(?:团体|团队|阵容|名单|嘉宾)\s*:.*[/、|@].*", l)), 6)]  # 「参演团体:」下面都是团名
    if name := next((m[1] for l in lines[:1] if (m := re.fullmatch(r"\W*(?:[初一二三四五六]宣)?\W*[“\"]([^“”\"\n]{4,40})[”\"]\W*", l)) and _SHOW_WORD.search(m[1])), None):
        return name  # 「【二宣】💥“摇滚×某某LIVE”」
    head = "\n".join(lines)
    form = len(re.findall(r"(?m)^[^\w\n]*【[^】\n]{2,12}】[^\w\n]*\w", text)) > 3
    for pat in (r"【([^】\n]{3,60}|[^】\u4e00-\u9fff\n]{61,90})】", r"《([^》\n]{3,60})》", r"[「『]([^」』\n]{3,60})[」』]", r"(?:解禁|公开|公布)\W*\n\W*\[([^\]\n]{6,60})\]\W*(?=\n|$)"):  # 「情报解禁」下面一行的 [演出名]
        for m in re.finditer(pat, head):
            if not re.search(r"[^\W\d]", m[1]):
                continue  # 「【⌚10/10-10/12⌚】」：括号里只有日子
            if m[0][0] == "《" and re.match(r"\s*(?:和|与|、|&|x)\s*《", head[m.end():]):
                break  # 「《甲》和《乙》,两部不一样的作品」说的是作品
            if re.search(r"(?:曾|参演过|真人秀|综艺|竞演|单曲|歌曲|电影|动画|番剧|小说)[^\n。!?]{0,24}$", head[: m.start()].rsplit("\n", 1)[-1]):
                continue  # 「曾参演草莓音乐节、真人秀《某某》」说的是团体的经历
            if m[0][0] == "【" and m.start() and re.fullmatch(r"[^】\n]*live[ \t]*house[^】\n]*", m[1], re.I) and _SHOW_WORD.search(top[0]):
                continue  # 「『某某FES vol.8』」下面的【某某·LIVE HOUSE】是场地
            if m[0][0] in "「『" and not _SHOW_WORD.search(m[1]) and (led := re.match(r"\W*([^\n:,，。@「『【]{4,50}?(?<![A-Za-z])vol\.?[ \t]*\d+)[ \t]*[~|][^\n]*$", head[:m.start()].rsplit("\n", 1)[-1], re.I)) and _SHOW_WORD.search(led[1]):
                return led[1]  # 「某某 Idol Festival Vol.3 ~ 🎈莫莫『某曲』&琉璃『某曲』BirthdayMeeting」
            if m[0][0] in "「『" and re.search(r"(?:原创|新|主题|出道|翻唱|首)曲\s*$", head[:m.start()]):
                continue  # 「原创曲「某某」、新衣装初披露」是歌名
            if m[0][0] == "《" and not _SHOW_WORD.search(m[1]) and any(_NUMBERED.search(l) and m[0] not in l for l in lines):
                continue  # 「✨ 某某 Idol Live Vol.18」下面的《某某》是唱的歌
            if m[0][0] in "「『" and not _SHOW_WORD.search(m[1]) and re.search(r"[是在的把给对与和从将]$", head[:m.start()]) and re.match(r"[\u4e00-\u9fff]{3}", head[m.end():]):
                continue  # 「这是「某某镜」最后一次落英」：一句话里提到的团
            if m[0][0] in "「『" and not _SHOW_WORD.search(m[1]) and re.match(r"\W*(?:live|演出|活动)?(?:情报|公告|通知)", head[m.end():], re.I):
                continue  # 「「甲团」live情报解禁」下一行才是 [演出名]
            if m[0][0] == "【" and (re.search(r"联合主[办催辦]\W*$", m[1]) or re.fullmatch(r"[\u4e00-\u9fff]{1,5}节(?:快乐)?", m[1]) and _DATE.search(head[:m.start()].rsplit("\n", 1)[-1])
                                     or re.search(r"(?:地[点址]|场[地馆]|会场)[ \t]*:", head[:m.start()].rsplit("\n", 1)[-1])):
                continue  # 「【甲社X乙社X丙社联合主办!】」；「定档2026/03/08 【妇女节】」；「演出地址:某市某区某路4号仓【某某剧场】」
            if not _SHOW_WORD.search(m[1]) and re.search(r"合影|拍立得|特典券|基金|偶活金|补贴|入场券|门票|优先(?:入|见)|T恤", m[1]):
                continue  # 「戴面具入场可领取一张「单人手机合影」」
            if m[0][0] == "【" and not _SHOW_WORD.search(m[1]) and re.search(r"环节|设有|详见|规则", head[head.rfind("\n", 0, m.start()) + 1:].split("\n")[0].replace(m[0], "")):
                continue  # 「本期活动设有【某某大战】环节」
            if m[0][0] in "「『" and re.fullmatch(r"\W*(?:(?:b站|哔哩哔哩|秀动|大麦|猫眼|微店|票星球|纷玩岛|小红书|闲鱼)\W*)+", m[1], re.I):
                continue  # 「「B站 / 秀动 / 大麦」均有销售」
            if m[0][0] == "【" and not _SHOW_WORD.search(m[1]) and re.fullmatch(r"\W*(?:活动|演出|情报|公演)(?:速[递览报]|快讯|预告|情报|公开|解禁|通知|公告)\W*", m[1]) and (beside := re.match(r"[^\w\n「『]*([^\n,，。@:【】「」『』]{4,40}?)[^\w\n)）」』~!]*(?=\n|$)", head[m.end():])) and re.search(r"偶像日|(?<![a-z])(?:live|fes|vol)(?![a-z])|拼盘|公演", beside[1], re.I):
                return beside[1]  # 「【活动速递】明州偶像日·某某诞生」
            if m[0][0] == "【" and (whose := re.fullmatch(r"\W*((?!本|近期|最新|下周|周末)[\w·'&]{2,12}?)\s*(?:live|演出|活动)?\s*(?:情报|情報|预告)\W*", m[1], re.I)) and (beside := re.match(r"[ \t]*([\u4e00-\u9fff]{1,8}(?:特别场|专场|公演))[^\w\n]*(?=\n|$)", head[m.end():])):
                return f"{whose[1]} {beside[1]}"  # 「【某某厂live情报】新年特别场」
            if m[0][0] == "【" and re.fullmatch(r"\W*(?:远征|本周|近期|最新|演出|活动|公演|参演|出演)?(?:行程|情报|公告)\W*", m[1]) and (beside := re.match(r"[^\w\n「『@#]*([^\n,，。@:!?【】「」『』#]{6,40}?)[^\w\n)）」』~!]*(?=\n|$)", head[m.end():])) and not bad_title(beside[1]) and not re.fullmatch(r"[\d\W]*(?:(?:本|这|下)?[周月]|第?\d+[周期])?[\d\W]*", beside[1]) and re.search(r"\d|[\u4e00-\u9fff]{4}", beside[1]):
                return beside[1]  # 「【远征行程】2026某地某某文化年会」：括号里只是哪一类帖子
            if m[0][0] == "【" and form and re.search(r"\n[^\w\n]*$", head[:m.start()]) and not _SHOW_WORD.search(m[1]) and re.match(r"[^\w\n]*\w", head[m.end():]):
                continue  # 「【早鸟福利】前50位…」「【开票时间】…」一条一条写的，是小标题
            if not _is_heading(m[1]) and not _NOISE.search(m[1]) and not _STOP.fullmatch(m[1]) and not re.fullmatch(r"\W*(?:关卡|行程|活动|演出|场次|no\.?)?\s*\d{1,4}\W*", m[1], re.I) and not re.search(r"[市区县].{1,10}[路街道].{0,4}\d+号", m[1]) \
                    and not re.search(r"(?:地[点址]|场[地馆]|会场|时间|平台)\s*:?\s*$", head[: m.start()].rsplit("\n", 1)[-1]):  # 括号里是地址；「演出地点:【某某艺术中心】」
                vol = re.match(r"\s*(?:vol\.?|第|v(?=\d{1,3}(?![\w.])))\s*\d+[\d.]*(?:回|期|弹)?|[^\n@【「『《|]{0,30}?(?<![A-Za-z])vol\.?\s*\d+[\d.]*|[^\n@【「『《|,，。!]{2,14}(?:计划|公演|拼盘|live)\s*\d{1,3}(?:\.\d)?(?=\s*(?:\n|$))", head[m.end():], re.I)  # 「某某FES」VOL.14
                front = head[: m.start()].rsplit("\n", 1)[-1]
                if re.fullmatch(r"[\sA-Za-z.]*vol\.?\s*\d+[\d.]*\s*(?:[\u4e00-\u9fff]{2,6}(?:主题|特别版?|专场|篇)?\s*)?", m[1], re.I) and re.search(r"[\u4e00-\u9fff]{2}", front) and re.sub(r"\W", "", front) not in CITIES:  # 绮丽偶像日【ZhengZhou Vol.13】
                    return re.sub(r"\s+", " ", re.sub(r"^[^\w]+", "", front) + m[1]).strip()
                if m[0][0] == "【" and re.match(r"\W*\d{1,2}月\d{1,2}日", m[1]) and not re.search(r"\w", front + head[m.end():].split("\n")[0]) and re.match(r"[^\n,，。@:!?【]{4,40}(?<![A-Za-z])vol\W?\d+[^\n,，。@:]{0,6}(?:\n|$)", after := head[m.end():].strip().split("\n")[0], re.I) and (named := _row_name(after)):
                    return named  # 「【10月19日某地免费地偶拼盘】」下一行「某某重启--地偶拼盘Vol.01」
                if m[0][0] == "【" and not _SHOW_WORD.search(m[1]) and not re.search(r"\w", front + head[m.end():].split("\n")[0]) and re.search(r"\bvol\W?\d|生[诞誕]祭", after := head[m.end():].lstrip("\n").split("\n")[1 if head[m.end():m.end() + 1] not in ("", "\n") else 0], re.I) and (named := _row_name(after)):
                    return named  # 「【某某口号】」下一行「甲乙idol live VOL.1 莫莫生诞祭」
                if m[0][0] == "【" and (own := re.search(r"([\u3040-\u30ff\u4e00-\u9fff]{1,8}[诞誕]\s*20\d\d)\W*$", front)):  # 「0114💜霙誕2027🤍【Indulge】」
                    return own[1] + m[0]
                over = lines[i - 1] if (i := head[: m.start()].count("\n")) else ""
                if not _SHOW_WORD.search(m[1]) and not re.search(r"\w", front + head[m.end():].split("\n")[0]) and re.search(r"(?<![a-z])vol\W?\d", over, re.I) and _SHOW_WORD.search(over) and not re.search(r"[,，。@]", over) and not _FIELD_LINE.search(over):
                    return re.sub(r"^\W+|[^\w)）」』~!?]+$", "", over)  # 「某某 IDOL FES VOL.1」下一行『“某某”行动』：上面那行才是演出名
                row = re.sub(r"^[^\w「『]+|[^\w)）」』~!?]+$", "", front + head[m.start():].split("\n")[0])
                row = re.sub(r"^(?:行程\d*\s*:\s*)?(?:20\d\d年)?\d{1,2}月\d{1,2}日\s*(?:\([^)\n]*\))?[\s|·:]*", "", row)
                if m[0][0] in "「『" and len(row) <= 60 and re.search(r"(?:one|two|three)\s*-?\s*man|anniversary|周年|生[诞誕]祭" + ("" if _SHOW_WORD.search(m[1]) else r"|\blive\b(?!\s*house)|\bfes\b|(?<![a-z])vol(?![a-z])|[^\W\d_]祭|专场"), row.replace(m[0], ""), re.I) and not re.search(r"[,，。]|[!?]\s*\w", row):
                    return row  # 「某某 3rd Anniversary One Man Live「Promise」」「甲乙偶像祭 Vol.3「冬日恋歌」」，只取括号里认不出是谁的
                if not vol and m[0][0] in "「『" and not re.search(r"\d", m[1]) and (under := re.match(r"[^\n]{0,12}\n(?:[^\w\n]*\n)*[^\w\n]*(vol\.?[ \t]*\d+)[ \t]*[/|][^\w\n]*([^\n]*(?:生日|生[诞誕])[ \t]*sp)[^\w\n]*\n", head[m.end():] + "\n", re.I)):
                    vol = f"{under[1]} {under[2]}",  # 「『甲 × 乙』持续开催!」下面一行「Vol.17 / 莫莫生日SP」
                return re.sub(r"\s+", " ", m[1] + (" " + vol[0].strip() if vol else "")).strip()
    good = []
    if not any(map(_SHOW_WORD.search, lines[:1])) and (m := re.search(r"(?m)^[^\w\n]*([^\n,，。@:]{6,60}?)[ \t]*(?:公演|演出|活动)(?:詳細|详细|详情)\W*\n+\W*(?:公演|演出|活动)?日期\W*:", text)) and _SHOW_WORD.search(m[1]):
        return m[1]  # 「某某 Idol Festival 2024 公演詳細」下面就是「日期:」
    for line in lines:
        t = re.sub(r"^[^\w\u3040-\u9fff]+", "", line).strip()
        if (d := _DATE.match(t) or re.match(r"2[2-9][./]\d{1,2}[./]\d{1,2}(?![\d.:])", t)) and (_SHOW_WORD.search(t[d.end():]) or _BIG.search(t[d.end():]) or re.search(r"见面会\W*$", t)) and not _FIELD_LINE.search(t):  # 「2026.12.26 月见MOTO vol.10」
            t = re.sub(r"^\s*[-~–—至到]\s*(?:\d{1,2}[月./])?\d{1,2}[日号]?", "", t[d.end():])  # 「3月14日-15日 某某vol.6-7」
            t = re.sub(r"^\s*(?:\([^)]*\)|(?:周|星期)[一二三四五六日天])?[^\w【「『]*", "", t)
            t = re.sub(r"^(?:%s)\s*(?:\|\s*(?=\S{4})|[·•]\s*(?=\S{3,}.*vol))" % "|".join(CITIES), "", t, flags=re.I)  # 「2026.12.27杭州 | 某某见面会」
        if (e := re.search(r"(?<=\w)![^\w!]+$", t)) and line.strip()[:1] == t[-1]:  # 「♡ 某某拼盘Live! ♡」：两头一样的花边，名字自己带着感叹号
            t = t[:e.start() + 1]
        if (e := re.search(r"\w[ \t]+-(?=\S)[^\-\n]{2,30}(?<=\S)-(?=[^\w\-]*$)", t)):  # 「某某Fes -Happy New Year-🎇」：成对的短横是名字里的
            t = t[:e.end()]
        else:
            t = re.sub(r"[\s\W]+$", "", t) if not re.search(r"[)）」』】》~!]$", t) else t
        if (c := re.match(r"[^「『《【」』》】]*([」』》】])", t)) and re.search(r"[^\W\d]", c[0]) and line.strip().startswith(lead := dict(zip("」』》】", "「『《【"))[c[1]]):
            t = lead + t  # 「「呼吸」-莫莫2026生诞祭」：开头的括号别剥掉半个
        told = re.match(r"\W*【([^】\n]+)】\W*(?:开催|公开|官宣|来袭|解禁)?\W*$", line)  # 「【7.11活动一宣】开催!」
        ok = len(t) >= 3 and not (told and _is_heading(told[1])) and not _is_heading(t) and not _FIELD_LINE.match(t) and not _DATE.match(t) and not _NOISE.search(t) and not _STOP.fullmatch(t) and not re.match(r"\W*@", line) and not re.match(r"\W*[\u4e00-\u9fff]{0,4}(?:地[址点]|场[地馆]|日期|时间|[服衣]装|成员|特典会?)\s*:|\W*(?:演出|本场)?歌单[^\n:]{0,3}:|.*(?:歌单|set\s?list)\W*$", line, re.I) and not re.search(r"🧱\W*[+➕&][^\n]*抽|\d:\d\d[^\n]{0,8}特典", line)
        ok = ok and not _SPOKEN.match(line)
        good.append((t if len(t) <= 72 and _SHOW_WORD.search(t) or len(t) <= 60 else re.sub(r"\s*~[^~]*$", "", t[:60]) if t[:60].count("~") % 2 else re.sub(r"(?<=\W)[A-Za-z]+$", "", t[:60]) if re.match(r"[A-Za-z]", t[60:]) else t[:60]).strip() if ok else "")
    first = next((i for i, t in enumerate(good) if t), None)
    if first is None:
        return "未命名场次"
    if not _SHOW_WORD.search(good[first]) and (re.search(r"[,，。…]\s*$", lines[first]) or not any(map(_SHOW_WORD.search, good))) and (d := _DATE.search(text)):  # 开头写了一段诗，日子前面那几行才是演出名：「“摇滚,是一种态度”联合off会」
        above = [re.sub(r"^[^\w“\"]+|[^\w)）”\"~!]+$", "", l) for l in text[:text.rfind("\n", 0, d.start()) + 1].split("\n") if "@" not in l][-8:]
        if name := next((l for l in above[::-1] if 4 <= len(l) <= 40 and _SHOW_WORD.search(l) and not re.search(r"[,，。]|情报|公开|解禁", re.sub(r"[“\"][^”\"]*[”\"]", "", l)) and not _FIELD_LINE.search(l) and not _NOISE.search(l) and not _STOP.fullmatch(l) and not _is_heading(l)), None):
            return name
    if not any(map(_SHOW_WORD.search, good)) and (m := re.search(r"(?m)^[^\w\n]*(?:20\d\d[年./])?\d{1,2}[月./]\d{1,2}日?(?:\([^)\n]*\))?[ \t]+([^\s\d,，。@:|][^\n,，。@:|]{3,28}?(?:第[一二三四五六七八九十\d]+[场站期]|启动仪式))\W*$", text)):
        return m[1]  # 「⏰12月19日 某某企划北京站第二场」
    if not _SHOW_WORD.search(good[first]) and (m := _DATED_MEET.search(text)):
        return m[1]  # 开头是玩笑话，下面才是「20261231 某某跨年off会 紧急开催!」
    if not _SHOW_WORD.search(good[first]):
        if re.fullmatch(r"[^×✖✕]{2,20}[×✖✕]\ufe0f?[^×✖✕]{2,20}", good[first]) and first + 1 < len(good) and _SHOW_WORD.search(good[first + 1]):
            return good[first + 1]  # 第一行是「场地 ✖️ 主办」，下一行才是演出名
        if j := next((j for j in range(first + 1, min(first + 4, len(good))) if re.search(r"周年|公演|演出其|专场|主题日", good[j]) and not re.search(r"[,，。!?]", re.sub(r"\W公开\W*$", "", good[j]))), None):
            return (good[j - 1] + " " if j - 1 > first else "") + re.sub(r"\W公开\W*$", "", good[j])  # 第一行是招呼语，下面才是「某某 周年庆系列演出其二」
        if len(good[first]) > 12 and re.search(r"[!?,，。].", good[first]):  # 开头是玩笑话：从后面的句子里找「某地圣诞拼盘启动!」
            said = [re.sub(r"(?:正式|即[将將])?(?:启动|来啦|开始|开催|[举舉][办辦行]).*$", "", _DATE.sub("", x)).strip() for x in re.split(r"[,，。!?\n]", head)]
            if name := next((x for x in said if 4 <= len(x) <= 30 and _SHOW_WORD.search(x) and not _FIELD_LINE.search(x) and not _NOISE.search(x) and not _SPOKEN.match(x)), None):
                return name
    if _DECIDED.search(good[first]) and first + 1 < len(good) and len(good[first + 1]) >= 6:
        return good[first + 1]  # 「某某 ONEMAN LIVE 开催决定!」下一行才是演出名
    if not re.search(r"vol|第\s*\d|\d+(?:st|nd|rd|th)", good[first], re.I):
        near = good[first + 1:first + 3]
        if vol := next((t for t in near if re.search(r"\bvol\W*\d", t, re.I)), None):
            return vol
        if not _SHOW_WORD.search(good[first]):  # 第一行只是账号名、口号
            return next((t for t in near if re.search(r"\blive\b|fes\b|one\s*man|公演|派对|拼盘|party", t, re.I) and re.search(r"\d", t) and not re.search(r"[,，。]", t)), good[first])
    return good[first]


_SHOW = re.compile(r"live(?!\s*house)|fes|vol|公演|(?:one|two|three)\s*-?\s*man|专场|生诞|祭|party|拼盘|派对|周年|anniv[a-z]*sary|bandset|\btour\b|idol\s*stage|巡演|路演(?!大赛)|off\s*会|大特典会", re.I)
_SHOW_WORD = re.compile(_SHOW.pattern + r"|生日\s*(?:sp(?![a-z])|会|公演)", re.I)


_LIVE_HOUSE = re.compile(r"(?!.*(?:[诞誕春年祭季夜]|周年|特别|毕业|偶像|主催))(?:(?:%s)\W*)?(?:[\u4e00-\u9fff]{1,6}|we\s*show|mao|sd|vox)\s*live(?:\W*乐游园)?\W*(?:\(.*)?" % "|".join(CITIES), re.I)  # 「粤發Live」「WeShow Live」是场地，不是演出名


_COLUMN = re.compile(r"^(?!.*(?:\bvol|生[诞誕]|生日|专场|fes(?![a-z]{4})|祭|周年|拼盘|派对|party|(?:one|two|three)\W?man|\btour\b))[^\n]{0,24}?(?:情报|情報|信息|资讯|行程|日程|出勤|一览|导航|须知|通知|公告|预告|报告|详情|时刻表|schedule|information)(?:\W{0,3}(?:解禁|公开|更新|公布|预告))?\W*[\d①-⑩]{0,3}\W*$|日程更新\W*$|(?:活动|演出)公开\W*$", re.I)  # 「某团次回演出情报」「SCHEDULE」是栏目名
_NAME_FIELD = re.compile(r"(?m)^[^\w\n]*(?:(?:活动|演出|公演)名称?|活动|场次)[ \t]*[:|][ \t]*(?!\d{1,2}[: ]?\d{2}[ \t]*[-~–—])([^\n]{2,80})$")


def _said_names(text: str) -> list[str]:
    """「🎧活动:某某 Fes」「◆场次:…」「演出名称:…」后面写的就是演出名；「活动:待更新」是还没定。"""
    out = []
    for m in _NAME_FIELD.finditer(text):
        if re.search(r"(?:\.{3}|…)\s*全文\s*$", m[1]):
            continue
        t = re.sub(r"[ \t|]*(?:详情[ \t]*:?[ \t]*)?网页链接.*$|「情报公开」", "", m[1])
        t = re.sub(r"^[^\w【「『《(]+|[^\w】」』》)!?~]+$", "", re.sub(rf"^(?:{'|'.join(CITIES)})[ \t]*(?=[ \t【「『《]\W*\w)", "", t))
        if (b := re.match(r"[【『「]([^】』」\n]{3,60})[】』」]", t)) and (_SHOW_WORD.search(b[1]) or not re.search(r"\w", t[b.end():])):
            t = b[1].strip() + (" " + no[1] if (no := re.match(r"[ \t]*(vol\.?[ \t]*\d+(?:\.\d+)?)\W*$", t[b.end():], re.I)) else "")  # 「某某 Fes」Vol.2
        if len(t) >= 3 and not re.match(_LATER + r"|tb[acd]\b", t, re.I) and not bad_title(t) and not re.search(r"/.*/|^\d{1,2}[./月]\d{1,2}\W*$" + ("" if _SHOW_WORD.search(t) else r"|[,，。、]"), t):
            out.append(clean_title(t))
    return out


def _row_name(line: str, linked: bool = False, loose: bool = False) -> str | None:
    """紧挨着日期的一行是不是演出名：有演出的字眼，或者后面跟着「网页链接」；场地、时间、小标题、一句话都不是。"""
    linked = linked or "网页链接" in line
    t = re.sub(r"^[^\w【「『《~～]+|[^\w】」』》)!~～]+$", "", re.sub(r"[ \t]*网页链接.*$", "", line))
    t = re.sub(rf"^(?:{'|'.join(CITIES)})[ \t]+(?=\S)|(?<=\w)[ \t]+20\d\d[./]\d{{1,2}}[./]\d{{1,2}}\W*$", "", t) if linked else t  # 「➤12月25日 成都 某某场 2026.12.25网页链接」
    plain = re.sub(r"[「『][^」』\n]*[」』]", "", t)
    if not 4 - linked <= len(t) <= 60 or not re.search(r"[^\W\d_]{2}", t) or _LIVE_HOUSE.fullmatch(t) or _FIELD_LINE.search(t) or bad_title(t) or _STOP.fullmatch(t) or _COLUMN.search(t) or _hall(t) and not _NAMED.search(t) \
            or re.search(r"[,，。!?@]|阵容|发布|公布|成员|[服衣]装|见$|感谢|期待|限定|举[行办]|" + _TIME, re.sub(r"(?<=\d(?:st|nd|rd|th))!+$", "", t)) or re.match(r"\w{2,10}\s*:", t) or not (linked or loose) and not _SHOW_WORD.search(plain) and not re.search(r"偶像(?:日|祭|之?夜)|漫展|动漫节", plain):
        return None
    return clean_title(t)


_WHOSE_DAY = re.compile(r"^[^\w\n]*([^\W\d_][^\n:|,，。【「『《@#]{1,24}?(?:生[诞誕]|生日|birthday)(?:祭|sp)?[ \t]*(?:20\d\d)?)[ \t]*[·・][ \t]*$", re.I)


_BOXED = re.compile(r"(?:[^\w\n]*【\d+】)?[^\n【】]*\n\s*【((?![^】\n]*(?:特典|成员|阵容|名单|规则|须知|说明|福利|购票|票价|票务|时间|地[点址]))[^】\n]{4,60})】[ \t]*(?:\n|$)")


def _block_title(block: str, before: list[str] = []) -> str | None:
    """一条帖子写了好几天，每天各有演出名：「12月24日 惑星VORTEX ~Oneman Live」，或日期下面一行的【演出名】。"""
    if said := _said_names(block):
        return said[0]
    first, _, rest = block.partition("\n")
    m = _DATE.search(first)
    end = m.end() if m else 0
    while m and (more := _MORE_DAYS.match(first, end)):
        end = more.end()
    tail = re.sub(r"^\s*(?:\([^)]*\)|(?:周|星期)[一二三四五六日天])*[\s:·|,]*", "", first[end:]) if m else ""
    tail = re.sub(r"\s*敬[请請]期待.*$|^[^\w\n]*(?:演出|活动|公演)情报\W*$", "", tail).strip()  # 「【10月07日(水)演出情报】」下面一行才是【演出名】
    tail = re.sub(rf"(?<=专场|公演)[ \t]+{_TIME}(?:\s*[-~–—至到]+\s*{_TIME})?\W*$", "", tail)  # 「1.1 甲团专场 19:00-21:00」
    own = next((b[1] for b in re.finditer(r"[【「『《]([^】」』》\n]{3,60})[】」』》]", tail) if not bad_title(b[1]) and not _STOP.fullmatch(b[1])
                and not re.search(r"阵容|发布|公布|举行|举办|[票场部]$|[\d一二两三四五六]日$|售罄|sold|完售|取消|延期|改期|待定|决定", b[1], re.I)
                and (_SHOW_WORD.search(b[1]) or b[0][0] == "【" and not _SHOW_WORD.search(tail[b.end():b.end() + 12]) and not (_SHOW_WORD.search(tail[:b.start()]) and not re.search(r"\w", tail[b.end():]))  # 「某某派对 Vol.3【二号厅】」
                     or len(b[1]) > 4 and tail == b[0] and re.search(r"(?m)^[^\w\n]*(?:演出|活动)?(?:地[点址]|链接|网页链接)|📍", rest) and re.search(r"\d:\d\d", rest))), None)  # 「12月5日(六)「某某之花·贰拾玖」」一行只有日子和名字
    if own:
        return clean_title(own)  # 「1.9(六) 广州·喜邻里【MINERAL Vol.30】OPEN 18:50」一行一场
    tail = re.sub(r"(?i)(?<=\S)[ \t]*【[^】\n]{0,10}(?:厅|馆|社区|空间|剧场|现场|ballroom|hall)】\W*$", "", tail)  # 「某某派对 Vol.3【二号厅】」
    if len(cut := re.sub(r"^(?:%s)(?:\s+|(?=[A-Za-z][\w ]{7}))|\s*网页链接\s*$" % "|".join(CITIES), "", tail)) >= 4 and _SHOW_WORD.search(cut):
        tail = cut
    if _DAY_HALL.match(first) and not _NAMED.search(tail):
        return None
    if len(tail) >= 4 and _SHOW_WORD.search(tail) and not _LIVE_HOUSE.fullmatch(tail) and not _FIELD_LINE.search(tail) and not re.search(r"阵容|发布|公布|支持|感谢|期待", tail):
        return clean_title(tail[:60])
    if tail and not _DATE.match(tail) and (name := _row_name(tail, bool(re.match(r"\W*网页链接\W*$|\s*[📍🏠]", rest.split("\n")[0])))):  # 「📅 12.24(THU)| 某某偶像日MINI」「2026.11.22」同一行后面带着链接的
        return name
    above = before[::-1]
    for near in (rest.split("\n")[:3], above):  # 写在日期下面；没有再看日期上面几行
        if near is above and m:  # 「12月20日(SUN) 广州」下面一行就是「💫小南2026生诞祭」
            under, then = [*(x for x in rest.split("\n") if re.search(r"\w", x)), "", ""][:2]
            if (quoted := re.fullmatch(r"[^\w“]*“([^”\n]{4,40})”\W*", under)) and _SHOW_WORD.search(quoted[1]) and not re.search(r"\w", re.sub(r"\[[\u4e00-\u9fff]{1,6}\]", "", first[:m.start()]) + tail):
                return clean_title(quoted[1])  # 「2026.05.31(周日)」下面一行「“LiveFES:某某派对”」
            if not re.search(r"[📍📌🚏🏟🏠]|^\W*@", under) and (name := _row_name(under, bool(re.fullmatch(r"\W*网页链接\W*", then)), not re.search(r"\w", first[:m.start()] + tail) and bool(re.match(r"[^\w\n]*[📍📌🏟🏠]", then)))):  # 演出名下面单独一行「网页链接」
                return name
            if not re.search(r"\w", re.sub("|".join(CITIES), "", first[:m.start()] + tail)) and (two := [x[1] for l in (under, then) if (x := re.fullmatch(r"[ \t]*[\u2600-\u27bf\U0001F300-\U0001FAFF]\ufe0f?[ \t]*([^\n:,，。!?@#【「『《|\d][^\n:,，。!?@#【「『《|]{5,40}?)[ \t]*", l)) and not _FIELD_LINE.search(l) and not _hall(x[1])]) and len(two) == 2 and _SHOW_WORD.search(two[1]) and not _SHOW_WORD.search(two[0]):
                return clean_title(" ".join(two))  # 「🎸某某 GUANGZHOU」下一行「🎶某某 2ND ANNIVERSARY」
            if re.search(r"(?i)[a-z][ \t]+(?:show|presents)[^\w\n]*$", under) and not re.search(r"[:@]|\d:\d\d", under + then) and not re.search(r"\w", first[:m.start()] + tail) and _SHOW_WORD.search(then) and not _LIVE_HOUSE.fullmatch(then.strip()):
                return clean_title(then)  # 「6.21」「某某 CHANNEL IDOL SHOW」「甲团 FES VOL 4.0」：冠名在上，场名在下
            under = "" if re.search(r"[📍📌🚏🏟🏠]|@", under) else re.sub(r"^[^\w【「『《~～]+|[^\w】」』》)!~～]+$", "", under)
            if 4 <= len(under) <= 50 and not _LIVE_HOUSE.fullmatch(under) and _SHOW_WORD.search(under) and not _FIELD_LINE.search(under) and not _is_heading(under) \
                    and not _NOISE.search(under) and not re.search(r"^\w{2,10}\s*:|[,，。!?【「『@]|阵容|发布|公布|[服衣]装|" + _TIME, under):
                return clean_title(under)
        for line in near:
            b = re.search(r"【([^】\n]{3,60})】|[「『]([^」』\n]{3,60})[」』]", line)
            name = b and re.sub(r"^[^\w「『《(]+|[^\w」』》)!~?]+$", "", b[1] or b[2])
            if b and b[2] and re.search(r"曲\s*$", line[:b.start()]):
                continue  # 「原创曲「某某」新衣装初披露」是歌名
            if b and b[2] and near is not above and not re.search(r"\w", line.replace(b[0], "")) and not _SHOW_WORD.search(name) and (i := near.index(line)) and (up := _row_name(near[i - 1])) and _SHOW_WORD.search(up):
                return f"{up}『{name}』"  # 「莫莫Momo 2026生诞祭」下一行「『 某某之夜 』」
            if b and b[2] and (whose := _WHOSE_DAY.search(line[:b.start()])) and not re.search(r"\w", line[b.end():]) and sum(bool(_WHOSE_DAY.search(x.partition("「")[0])) for x in near[max(0, near.index(line) - 3):near.index(line) + 4]) == 1:  # 两天的名字挨着写在开头的，分不清是哪一天
                return clean_title(f"{whose[1]}·「{name}」")  # 「🗡莫莫MOMO2027生诞·「某某之夜」🗡」：谁的生诞也要留着
            if b and not _is_heading(name) and not _NOISE.search(name) and not _COLUMN.search(name) and not _STOP.fullmatch(name) and _SHOW_WORD.search(line if near is before else "\n".join(near)):
                return clean_title(name)
            if b and b[1] and near is not above and not re.search(r"\w", line.replace(b[0], "")) and not bad_title(name) and not _STOP.fullmatch(name) and (re.search(r"之夜|之宴|音乐会|派对", name)  # 「【2026偶像之夜】」单独一行
                    or m and not re.search(r"\w", first[:m.start()] + tail) and line == next(x for x in near if re.search(r"\w", x) and not _COLUMN.search(re.sub(r"^\W+|\W+$", "", x))) and not re.search(r"成员|出席|参演|阵容|注意|须知|公告|通知|限定|票|特典", name)):  # 日期自己占一行，紧接着就是【演出名】
                return clean_title(name)
    return None


# ---------------------------------------------------------------- 整帖解析

STATUS_WORDS = [
    ("cancelled", re.compile(r"(?:演出|公演|活动|本场|场次)\W{0,4}(?:均|都|全部)?(?:因故)?(?:取消|中止)|(?:演出|公演|活动|本场)\W{0,2}(?:已经?|将|现|只能|不得不|不得已|决定|确定|确认|正式|临时|被迫|宣布)+(?:因故)?(?:取消|中止)|因故(?:取消|中止)(?!\W*(?:出演|参演|登场|参加))|取消(?:公告|通知|本次|本场)|公演中止")),
    ("postponed", re.compile(r"延期|改期|(?:演出|公演|活动|本场)\W{0,2}(?:已经?|将|现|只能|不得不|不得已|决定|确定|临时|被迫)*(?:因故)?推迟(?!\W{0,3}[至到]?\W{0,2}(?:[上下]午|晚上|今[晚天日]|[\d半一二两几十]+\s*(?::|点|分|个?小时|刻))|入场|开场|开演|检票|开票)|推迟举[办行]|时间(?:变更|调整)|场地(?:变更|调整)|变更(?:公告|通知)")),
    ("soldout", re.compile(r"售罄|SOLD\s*OUT|完售", re.I)),
]
_REPORT = re.compile(r"返图|圆满(?:结束|收官|落幕)|感谢(?:大家|各位|所有).{0,12}(?:来场|到场|参加)|repo\b|招募|应募|招新|观演(?:年报|总结)|年度(?:观演|偶活|地偶)?(?:总结|报告)|偶活\S{0,4}(?:总结|年报)", re.I)
_FAN_LOG = re.compile(r"^[^\n:]{0,14}偶活(?:出席)?\s*(?:预告|记录册?|行程|计划|日记|清单|安排)[^\n:]{0,12}$|(?:过往|往期)偶活", re.M)  # 粉丝自己的「未来偶活预告」「过往偶活记录册」：她要去看哪几场，不是谁家的公告
_DAY_MARK = re.compile(r"(?:^|\n)[^\w\n]{0,8}(?:(?:(?:演出|活动|公演)?(?:日期|时间)|日程)[ \t]*:[^\w\n]{0,4})?day\s*\.?\s*([1-9])(?!\d)", re.I)


_SESSION = re.compile(r"(?:^|\n)[^\w\n]{0,6}(昼公演|夜公演|昼の部|夜の部|昼场|夜场|日场|晚场|DAY(?=[】\])])|NIGHT(?=[】\])])|第[一二三]部)(?=[^\n]{0,12}(?:\n[^\n]{0,12})?\d{1,2}\s*:\s*\d{2})")


_HALVES = re.compile(r"(?P<a>第?[一1]部(?!分)|上部(?=\s*(?:open|start|\d|:))|上半[场部](?!分)|昼(?:公演|の?部|场|(?=\s*[)\]】:]))|日场|白天场|DAYS?(?=\s*[)\]】:~]))|(?P<b>第?[二2]部(?!分)|下部(?=\s*(?:open|start|\d|:))|下半[场部](?!分)|夜(?:公演|の?部|场|(?=\s*[)\]】:]))|晚场|NIGHT(?=\s*[)\]】:~]))", re.I)


def split_halves(text: str) -> list[tuple[str, str]]:
    """「开场 12:00 / 开演 12:40(DAYS)」「开场 17:30 / 开演 18:00(NIGHT)」：日夜两场的时间上下挨着写，票价、名单各自标着是哪一场，拆成两份来读。"""
    lines = text.split("\n")
    marks = [_HALVES.match(l, re.match(r"[^\w\n]*", l).end()) or re.search(rf"\(\s*(?:{_HALVES.pattern})\s*\)\W*$", l, re.I) for l in lines]
    timed = [i for i, l in enumerate(lines) if marks[i] and re.search(r"(?:open|start|开场|开演|入场)\W{0,3}\d{1,2}\s*:\s*\d{2}", l, re.I)]
    if not any(marks[i]["a"] and marks[j]["b"] and not re.search(r"\w", "".join(lines[i + 1:j])) for i, j in zip(timed, timed[1:])):
        return []
    side, said = [m and ("a" if m["a"] else "b") for m in marks], {k: next(marks[i][k] for i in timed if marks[i][k]) for k in "ab"}
    near = 0
    for i in range(len(lines) + 1):  # 「(夜):主演:甲团」下面还有一行「ゲスト:乙团」：自成一段的，整段都是夜场的
        if i == len(lines) or not lines[i].strip():
            if near < i and side[near] and len({x for x in side[near:i] if x}) == 1:
                side[near:i] = [side[near]] * (i - near)
            near = i + 1
    clean = [re.sub(r"^[\s():\[\]【】「」『』~\-]*", "", _HALVES.sub("", l)) if m and not re.search(r"\w", l[:m.start()]) else l[:m.start()] if m else l for l, m in zip(lines, marks)]
    alone = [i for i, m in enumerate(marks) if m and not re.search(r"\w", clean[i])]
    for i, j in zip(alone, alone[1:]):  # 「~DAY~」单独一行，下面一行是日场的票价；「~NIGHT~」下面同样多的几行是夜场的
        if side[i] == "a" and side[j] == "b":
            under = [k for k in range(i + 1, j) if lines[k].strip()]
            for k in under:
                side[k] = "a"
            for k in [k for k in range(j + 1, len(lines)) if lines[k].strip()][:len(under)]:
                side[k] = "b"
    joined = lambda k: re.sub(r"(:[ \t]*\n)\s*\n(?=[^\n])", r"\1", "\n".join(l for l, x in zip(clean, side) if x in (None, k)))  # 「出演:」下面拿走了日场那一行，空着的一行也拿走
    return [((("第一部", "第二部") if "部" in said["a"] and "の" not in said["a"] else ("日场", "夜场"))[k == "b"], joined(k)) for k in "ab"]


_HALF_DAY = re.compile(r"\s*(?:\((?:(?:周|星期|礼拜)?[一二三四五六日天]|sun|mon|tue|wed|thu|fri|sat)\)\s*)?(?:\(((?:[上下]午|[午晚日夜昼早])场|晚间)\)|((?:[上下]午|[午晚日夜昼早])场|晚间)\W*$)", re.I)


def _half_of(day: str | None) -> str | None:
    return "夜" if re.search(r"[晚夜]", day or "") else "昼" if re.search(r"[午日昼早]", day or "") else None


def half_day(text: str, d: dt.date, ref: dt.date) -> str | None:
    """「2027年1月17日(午场)」「2027年1月5日 晚间」：日子后面写着是哪一场，钟点还没说。通篇午场、晚场都有的，不知道说的是哪场。"""
    if re.search(r"(?:午|日|昼|早)场", text) and re.search(r"[晚夜]场", text):
        return None
    return next((m[1] or m[2] for x in _DATE.finditer(text) if _mk_date(x, ref) == d and (m := _HALF_DAY.match(text[x.end():].split("\n")[0]))), None)


_NOT_OFF = re.compile(
    r"(?:取消|中止)了?(?:本[次场]|此次|当[天日])?的?(?:全部|所有|部分)?(?:限购|限制|见送|送别|特典|摄影|拍摄|拍照|录[音像制]|抽|[入进]场(?![券票])|站位|排队|排号|合影|[平终]特|环节|预[售约](?!票)|(?:现场|当日)票(?!款)|开票|指名|直播|折扣|优惠|实名|签[售绘名]|物[贩販]|集章|赠送|返场|安可|互动|彩排|点单|检票)"
    r"|(?:抽奖|开奖|集章|打卡|满减|应援|返场|签[售绘名]|预约|报名|投票|互动|折扣|优惠|特典会?|赠送|彩排|见送)\W{0,2}(?:环节|活动)\W{0,4}(?:均|都|全部|也|已经?)?(?:因故)?(?:取消|中止)")  # 「本场取消限购」「本场取消见送」「抽奖活动取消」：演出照常


_SIDELINE = (r"出演|参演|登场|出席|参加|特典|[平终前后]特|成员|队员|[电团]切|抽|行程(?!冲突|原因|安排)|返场|有权|合影|合作|签[售绘名]|摄影|拍摄|团体|组合|购票|早鸟|预[售约]|限购|直播|物[贩販]|周边|优惠|折扣|应援|见送|开票|售票|报名|入场|投票|发货|环节"
          r"|如(?![期约下上])|若|倘|万一|一旦|没有|不会|不是|并未|照常|上[一]?次|往期|去年")
_BY_NAME = re.compile(
    r"(?:[「『《【〖“\"][^「」『』《》【】〖〗“”\"\n]{3,60}[」』》】〗”\"]|(?:原[定本](?=[^\n。!;]{0,12}(?:\d|举[办行]))|(?<!\d)\d{1,2}(?:月\d{1,2}日|[./]\d{1,2}(?![\d:])日?)[^\n。!;]{0,24}?(?:举[办行辦]|开催)的)[^\n。!;:]{2,70}?)"
    r"(?P<x>(?:(?!%s)[^\n。!;:¥￥]){0,44}?)"
    r"(?:(?P<off>(?:取消|中止)[了啦]?(?=$|[^\w\n]|\n|举[办行]|并|请|敬|给|非常|感谢|后续|[本此][次场]|演出|公演|活动)|停办|(?:将|决定)?不再(?:举[办行]|开催)|(?:无法|不能|未能|没能)(?:如期|按时|按原[定计][^\n,。]{0,4}|正常)?(?:举[办行]|开展|开催)|(?:无法|不能|未能|没能)(?:如期|按时)进行)"
    r"|(?P<late>(?:延后|暂缓|暂停|推迟)(?:举[办行]|开催)|(?:推迟|顺延|延后|延|改|调整|变更)(?:至|到|为|在)[^\n\d:]{0,4}(?:20\d\d[年./])?\d{1,2}(?:月\d|[./]\d{1,2}(?![\d:]))))(?!的|时|则|,?[^\n。]{0,8}有权)" % _SIDELINE)


def _as_a_show(m: re.Match, title: str = "") -> str:
    """「原定于12月26日举办的「某某派对」因场地原因无法如期举行」：说的是这一场，写成「演出取消」「演出延期」。「「某某派对」成员小红的特典取消」不是。title：只问这一场，帖子里说取消的是别的场不算。"""
    at, one = (m.start("off") if m["off"] else m.start("late")) - m.start(), norm_name(title)
    who = norm_name(m[0][: m.start("x") - m.start() if m[0][0] in "[「『《【〖“\"" else at])
    if one and who not in one and one not in who and not ("原" in m[0][:1] and not re.search("[「『《【]", m[0][:at])):
        return m[0]
    if re.search(r"特典|[平终前后]特|[电团]切|抽奖|签[售绘名]|直播|物[贩販]|投票|应援|集章|远征", m[0][:at]) or m["late"] and re.search(r"票|场[地馆次]|地[点址]|披露|新|时间表|TT|阵容|主题", re.sub(r"[因由受][^\n,。!;]{0,20}?(?:原因|因素|影响|问题|冲突|不可抗力)", "", m["x"]), re.I):
        return m[0]
    late = not m["off"] or re.match("[无不未没]", m["off"]) and not m["off"].startswith("不再") and re.search(r"延期|改期|推迟|顺延|变更通知|择[日期]|新的?(?:演出|举办)?(?:时间|日期)", m.string)  # 「将无法如期举行」后面说了改期的
    return m[0][:at] + (" 演出延期 " if late else " 演出取消 ")


@in_time(lambda: None)
def find_status(text: str, title: str = "") -> str | None:
    door = re.search(r"(?<!无)(?<!没有)(?<!不设)(?<!不售)(?:现场|当日|普通|其他)票(?![^\n,，。!]{0,8}(?:售罄|完售|SOLD))(?!\W*(?:待定|另行|视))", text, re.I)
    text = re.sub(r"(?m)^.*(?:VIP|早鸟|指名|前排|生日|摄影%s).*(?:售罄|SOLD\s*OUT|完售).*$" % ("|预售" if door else ""), "", text, flags=re.I)  # 只是其中一种票卖完了，现场还能买
    if len(re.findall(_FROM_TO, text)) >= 5:  # 排期表里单独一行「时间调整 18:30-18:40」是留出来的空档，不是演出改时间
        text = re.sub(rf"(?m)^[^\w\n]*(?:(?:换气|休息)?[^\w\n]*时间调整[^\w\n]*{_FROM_TO}|{_FROM_TO}[^\w\n]*时间调整)[^\w\n]*$", "", text)
    text = re.sub(r"\([^()\n]*(?:根据|视)[^()\n]*调整[^()\n]*\)", "", text)  # 「(根据现场演出时间调整)」是惯例的说明
    text = re.sub(r"(?:演出)?(?:地[址点]|场[地馆])(?!方?的?(?:原因|问题|冲突))(?:[^\n,，。;；!]{0,4})(?:变更|调整)(?:通知|公告|至|为|到)?|由于[^\n,，。]{0,4}不可抗力[^\n]*(?:地[址点]|场[地馆])[^\n]{0,4}(?:变更|调整)(?:至|为|到)", " ", _NOT_OFF.sub(" ", text))  # 换了地方，照常演
    text = _BY_NAME.sub(lambda m: _as_a_show(m, title), text)
    for name, pat in STATUS_WORDS:
        if any(not re.search(r"(?:如(?![期约下上此])|若|倘|万一|一旦)[^\n。!;；]{0,24}$|或\s*$|(?:除(?!夕)|非(?!常))[^\n,，。!;；]{0,20}$|(?:往期|上次|上一?场|去年)[^\n,，。!;；]{0,8}$", text[: m.start()]) and not re.match(r"为止|即止|后|则|或|外|除外", text[m.end():])
               and not (name == "cancelled" and re.match(r"[^\n。!]{0,12}(?:改期|延期|顺延|(?:改[为到至在]|延[至到])[^\n。!]{0,8}\d)", text[m.end():])) for m in pat.finditer(text)):
            return name  # 「如演出取消将全额退款」是购票须知，不是取消
    return None


_NOT_SHOW = re.compile(
    r"(?m)^[^\w\n]*(?:(?:(?:换气|休息)[^\w\n]*)?时间(?:变更|调整)[^\w\n]*\d{1,2}:\d{2}\s*[-~–—].*|\d{1,2}:\d{2}\s*[-~–—]\s*\d{1,2}:\d{2}[^\w\n]*时间(?:变更|调整)[^\w\n]*)$"
    r"|时间(?:变更|调整)[^\w\n]*(?:\n[^\w\n]*)?(?:(?i:open|start|入场|进场|检票|开场|开演|开始)(?:时间)?[^\w\n]*)?\d{1,2}:\d{2}"
    r"|(?:结束|散场|终演|终场|完场|闭场|离场|入场|进场|检票|开演|开场|开始|演出|公演|活动)时间[^\n,，。;；!\d]{0,6}(?:由\W*\d{1,2}:\d{2}\W*)?(?:变更|调整)[^\n,，。;；!\d]{0,6}\d{1,2}:\d{2}"  # 同一天改个钟点，照常演
    r"|(?:开票|售票|开售|发售|预售|特典会?|物[贩販]|抽奖|报名|预约|截止)(?:的?(?:时间|场地|地点))?(?:变更|调整)|根据[^\n,，。()]{0,12}(?:时间|场地)(?:变更|调整)"
    r"|(?:发货|周边|开票|开售|预售票?|截止|抽奖|报名|集章|打卡|积分|特典会?)(?:的?(?:时间|活动))?[^\n,，。!演场观]{0,4}(?:延期|改期)"
    r"|特典会?[作做的]?时间(?:变更|调整)[^\n]*(?:\n[^\n]*(?:后延|顺延|延后|推迟)[^\n]*)?"  # 「某某 Oneman 特典会作时间变更如下:」下一行「整体后延1小时」
    r"|可能(?:会)?(?:出现|发生|有|存在|因)[^\n。!]{0,40}(?:变更|调整|延期|改期|取消)")


PARTLY = re.compile(
    r"(?<![因于为受])(?:成员|队员|队长)(?!们|身体|个人|受伤|生病|突发|原因|健康|的)[^\n,，。!;；]{1,12}(?:因|由于)[^\n,，。!;；]{1,14}[,，]?\s*(?:将|需|只能|不得不|决定)?\s*取消(?:本[次场]|今[日天]|当[天日])的?"
    r"|(?:取消|中止)[^\n。!;；]{0,10}(?:其[余他它][^\n。!;；]{0,3}(?:团|组合|艺人|成员|偶像|阵容|参演|出演)|(?:%s)[^\n。!;；]{0,3}[站场])[^\n。!;；]{0,10}(?:照常|正常|如期|不变|不受影响)" % "|".join(CITIES))  # 「成员小红因病取消本次演出」「乙团演出取消,其余团体照常」：来不了的只是一位、一个团、一座城市


def show_status(text: str, title: str = "") -> str | None:
    """这场演出的状态：排期里夹着一行「时间调整 18:30-18:40」、开票和特典改时间、周边延期发货，都不是演出延期。"""
    rows = text.split("\n")
    gone = [i for i, l in enumerate(rows) if re.search(r"[【\[(]已?(?:售罄|完售)[】\])]", l) and re.search(r"入场|票", l)]
    if gone and any(re.search(r"票[^\n]{0,6}[¥￥]?[ \t]*\d{2}", l) and not re.search(r"售罄|完售", l) for l in rows[gone[0]:gone[-1] + 4]):
        text = "\n".join(re.sub(r"[【\[(]已?(?:售罄|完售)[】\])]", " ", l) if i in gone else l for i, l in enumerate(rows))  # 「穿着某某t恤入场无料(数量有限)【已完售】」下面「普通票 ¥100」还有
    was = find_status(text := PARTLY.sub(" ", _NOT_SHOW.sub(" ", text)), title)
    if was == "postponed" and _CLOCK_SET.search(text) and len({(int(a), int(b)) for a, b in re.findall(r"(?<![\d:./])(\d{1,2})[./月](\d{1,2})(?![\d:])", text)}) < 2:  # 「演出时间变更通知」下面只写了新的开演几点，还是那一天
        return find_status(re.sub(r"(?m)^\W*(?:重要|紧急)?(?:(?:演出|公演|活动|开演|入场)?时间|演出|活动)?(?:变更|调整)(?:公告|通知|说明)?\W*$", " ", text), title)
    return was


_CLOCK_SET = re.compile(r"(?i)(?:open|start|入场|进场|检票|开场|开演|开始)(?:时间)?[^\w\n]{0,4}(?:由|从|调整|更改|变更|改|提前|推迟|延后|至|到|为|\s)*\d{1,2}:\d{2}|\d{1,2}:\d{2}[^\w\n]{0,3}(?:开演|开场|入场|开始)")


_POINTS = re.compile(r"^\W*(?:持有?|满|有)?\s*(?P<low>不足|不满|未满|低于)?\s*(?P<n>\d{1,5})\s*积分(?:的?(?P<up>起|及?以上)|的)?\s*[,:，]?\s*(?:(?P<free>免费|无料)入场|(?:入场(?:费用?|券|票)?|票价|门票)\s*:?\s*[¥￥]?\s*(?P<p>\d{1,4})\s*(?:元|r(?![a-z]))?\s*(?:/\s*[人位])?\W*$)", re.I)


def by_points(text: str) -> tuple[list[dict], str | None]:
    """「凭积分卡报名参加OFF会」「持有20积分起,入场费用18元/人」：几档票价，和怎么入场的那句话。有一档读不准，就只留那句话。"""
    if not (how := re.search(r"[凭持]积分卡?(报名|入场|兑换入场|参加)", text)):
        return [], None
    rows = [_POINTS.match(l) for l in text.split("\n") if re.search(r"\d\s*积分", l) and re.search(r"入场|票价|门票", l)]
    name = lambda m: f"{m['low'] or ''}{m['n']}积分{'' if m['low'] else '起'}"
    free = [name(m) for m in rows if m and m["free"]]
    return [{"name": name(m), "price": num(m["p"])} for m in rows if m["p"]] if rows and all(rows) else [], f"凭积分卡{how[1]}" + (f"，{free[0]}免费" if len(free) == 1 else "")


def _seek(text: str) -> str | None:
    """「票务:🔍某某」没写平台名：大家都知道说的是在秀动里搜。写了别的平台、小程序、预约的不算。"""
    m = re.search(r"(?m)^[^\w\n]*(?:票务|购票|门票|售票|买票)(?:方式|平台|渠道|通道)?[^\w\n🔍🔎]{0,4}[🔍🔎]\ufe0f?[ \t]*[“「\"'【]?([^\s“”「」\"'【】，。,;；()（）]{2,30})[”」\"'】]?[^\w\n]*$", text)
    return m[1] if m and not re.search(r"小程序|见|评论|预约|链接|[图扫]", m[1]) and not any(re.search(pat, text, re.I) for name, pat, _ in SHOPS if name != "秀动") else None


_QUOTE = r"[“「『\"【]([^“”「」『』\"【】\n]{2,20})[”」』\"】]"
_MINI = re.compile(rf"小程序(?:商城)?[^\w\n“「『\"【]{{0,3}}(?:(?:VX|微信|[薇威]信)?\s*(?:搜索?|检索)[^\w\n“「『\"【]{{0,3}})?{_QUOTE}|(?:VX|微信|[薇威]信)\s*(?:搜索?|检索)?[^\w\n“「『\"【]{{0,4}}{_QUOTE}\s*(?:微信)?小程序"
                   r"|小程序搜索?\s*:?\s*(\w[^\s,，。;；()]{1,19})(?=[^\w\n]*$)|(?:(?:购票|售票|票务)(?:方式|渠道|平台|通道)?|渠道)\s*:[^\w\n]*(\w[^\s:,，/()]{1,15}?)(?:微信)?小程序(?=[^\w\n]*(?:$|/|或))", re.I | re.M)
MINI = re.compile(r"#小程序://[^\s/#]{1,30}/(?:[^\n/#]{1,60}/)?[\w-]{6,40}(?!\S*/)")  # 在微信里发出来就能点开的短链接；中间可能夹着商品名：「#小程序://微店买买/某某场时尚精品***/KmEe」
_BADGE = re.compile(r"(?m)^[^\w\n]*(?![^\n]*(?:盲盒|生日|大脸|应援|毕业|[/一][个枚套张]))[^\W\d]{0,10}(?:吧唧|徽章)\W{0,3}:\W{0,3}(\d{2,3})[ \t]*(?:[rR]|元|米)[^\w\n]*$")  # 「时尚精品潮流小吧唧:38R」：买它入场


def find_mini(text: str) -> str | None:
    """「购票方式:某某小程序商城(VX搜索“某某计划”)」：在微信里搜哪个小程序买票。电切、排队用的小程序不算。"""
    lines = [*filter(str.strip, text.split("\n"))]
    return next((next(filter(None, m.groups())) for was, l in zip(["", *lines], lines) if (_SELL.search(l) or len(was) <= 14 and _SELL.search(was)) and not re.search(r"[电团留寸]切|宿题|特典券|排队|预约", l) for m in _MINI.finditer(l) if not any(re.search(pat, m[0], re.I) for name, pat, _ in SHOPS if name != "微信小程序")), None)


_DRINK = re.compile(r"(?:购买?|买|点)[^\w\n]{0,2}(?:一[杯份张])?(饮料|饮品|酒水)(券?)[^\w\n]{0,2}(?:一[杯份张])?即?可?(?:入场|进场|观演)")  # 「购饮料券即可入场观演」


def ticket_hint(text: str) -> str | None:
    if not re.search(r"秀动|showstart", text, re.I) and (mini := find_mini(text)):
        return f"微信小程序搜「{mini}」"
    m = re.search(r"秀动\s*(?:app|网)?[^\w\n]{0,4}(?:搜索?|检索|[🔍🔎]\ufe0f?)[ \t]*:?[ \t]*[“「\"'【]?([^\s“”「」\"'【】，。,;；]{2,30})", text, re.I)
    return f"秀动搜「{m[1] if m else word}」" if m or (word := _seek(text)) else by_points(text)[1] or (CODED if _CODE_ON.search(t := normalize(text)) else TALK if _TALK_ON.search(t) and not find_shop(text) else None)


CODED = "购票码见海报"
TALK = "购票方式见原帖评论"
_TALK_ON = re.compile(r"(?m)🎫\W{0,3}[见看在]\W{0,2}评论|^[^\w\n]*(?:[购买售订]票|购买|票务|门票)(?:方式|渠道|链接|入口|通道|信息|地址|平台)?\W{0,3}(?:(?!网页链接)[^\n。]){0,14}?[见看在至]\W{0,2}(?:下方)?评论")  # 「购买渠道:NexPro 微商城,见评论区」「票务见评论区」
_CODE_ON = re.compile(r"(?m)^[^\w\n]*(?:[购买售订]票|票务|门票)(?:方式|渠道|链接|入口|通道|信息)?\W{0,4}(?:[请详]*[见看]|扫描?|识别|长按)\W{0,3}(?:下方|上方)?(?:海报|图片?|[pP]\d)[^\n。]{0,6}(?:二维码|小程序码|码)")


# 购票平台：叫什么、帖子里怎么写、链接是哪个网站的
SHOPS = (("秀动", r"秀动|showstart", r"showstart\.com"), ("微博购", r"微博(?:购|小店)", r"shop\.sc\.weibo\.com|apps\.weibo\.com/linkcard/\w+:shop_sc_weibo_"),
         ("微店", r"[微薇v]\W{0,2}店|微\s?🏪|(?<![a-z])v\.d(?![a-z])|weidian", r"weidian\.com|youshop\d*\.com"), ("粗门", r"粗门", r"cumen"),
         ("大麦", r"大麦", r"damai\.cn"), ("猫眼", r"猫眼", r"maoyan\.com"), ("票星球", r"票星球", r"piaoxingqiu\.com"), ("纷玩岛", r"纷玩岛", r"fenwandao\.com"),
         ("会员购", r"[会绘][员圆]购|哔哩哔哩|(?<![a-z])b站", r"(?:show|mall)\.bilibili\.com|b23\.tv"), ("千岛", r"千岛(?!湖)", r"qiandao"), ("CPP", r"(?<![a-z])cpp(?![a-z])|无差别同人站", r"allcpp\.c(?:n|om)"),
         ("票牛", r"票牛", r"piaoniu\.com"), ("摩天轮", r"摩天轮票务", r"moretickets\.com"), ("淘宝", r"淘宝", r"taobao\.com|tb\.cn"), ("闲鱼", r"闲鱼", r"goofish\.com"),
         ("微信小程序", r"小程序(?!码)", r"(?!)"), ("TIGET", r"(?!)", r"tiget\.net"), ("LivePocket", r"(?!)", r"livepocket\.jp"), ("TicketDive", r"(?!)", r"ticketdive\.com"), ("e+", r"(?!)", r"eplus\.jp"))
_SELL = re.compile(r"购票|票务|售票|[买抢]票|开票|出票|购买|预售|门票|直通车|🎫|🎟")


def shop_url(u: str | None) -> str | None:
    """这个链接是哪家购票平台的。"""
    return next((name for name, _, host in SHOPS if re.search(rf"^https?://(?:[\w-]+\.)*(?:{host})", u or "")), None)


_ONLY_TICKETS = {"秀动", "大麦", "猫眼", "票星球", "纷玩岛", "票牛", "摩天轮"}
_ELSEWHERE = re.compile(r"^https?://(?:[\w-]+\.)*(?:instagram|x|twitter|facebook|youtube|threads|tiktok|xiaohongshu|xhslink|douyin|spotify|linktr|music\.163|y\.qq|m\.qq|qm\.qq|weibo|line|lin|youtu|discord)\.\w+/")
_TICKET_WORD = re.compile(r"[购買买抢訂订][票]|購票|票务|票務|售票|开票|開票|出票|门票|門票|入场券|入場券|预售票|直通车|预[约約]|預約|予約|🎫|🎟|ticket|(?<![电電])[单早晚全]票|[票券][价價种種]", re.I)
_GOODS_WORD = re.compile(r"拍立得|应援(?!票)|周边|通[贩販]|物[贩販]|[贩販][售卖売]|宿题|[电寸]切|切奇|写真|(?<![a-z])CD(?![a-z])|专辑|单曲|[团T]恤|团T|手幅|徽章|盲盒|棉花糖|明信片|[年季月]卡|特典券|受注|代购", re.I)


def at_hall_page(u: str | None) -> bool:
    """秀动上场馆自己的主页，不是哪一场的票页。"""
    return "showstart.com/venue/" in (u or "")


def ticket_links(text: str, links: list[str] | None) -> list[str]:
    """帖子里的外链，哪些是买票用的。店铺链接看它旁边写的是门票还是商品；社交主页不算。"""
    links, lines = [u for u in links or [] if u], text.split("\n")
    spots = [i for i, l in enumerate(lines) for _ in range(l.count("网页链接"))]
    outs = links if len(links) == len(spots) else [u for u in links if "weibo.com" not in u]  # 微博小店的链接显示的是商品名，不是「网页链接」
    pairs = list(zip(spots, outs)) if len(spots) == len(outs) else [(i, outs[0]) for i in spots] if len(set(outs)) == 1 else []

    def near(i: int) -> str:
        line = re.sub(r"(?:[电寸宿题留团]切|切奇|拍立得|周边|宿题|特典|写真)\W{0,2}预[约約]", lambda m: m[0][:-2], lines[i].replace("网页链接", " "))  # 「电切预约、周边」：约的不是票
        before = next((l for l in reversed(lines[:i]) if re.search(r"\w", l)), "")
        if len(re.findall(r"\w", line)) > 5 or _TICKET_WORD.search(line) or _GOODS_WORD.search(line):
            return line
        head = lines[next((k + 1 for k in range(i - 1, -1, -1) if not lines[k].strip()), 0)]  # 「🎫:」打头的一段，最后写「购买链接:」：中间那行讲的是票里送什么
        return f"{head} {line}" if _TICKET_WORD.search(head) and re.fullmatch(r"\W*(?:(?:购票|门票|票务|票价|售票)(?:信息|方式|链接|通道|入口|详情|相关)?)?\W*", head) else f"{before} {line}"  # 「拍立得贩售」写在上一行

    def ok(u: str) -> bool:
        name, said = shop_url(u), [near(i) for i, x in pairs if x == u]
        if at_hall_page(u):
            return False
        if name in _ONLY_TICKETS:
            return True
        if "//b23.tv/" in u:  # B站的短链接，多半是视频：旁边写着会员购的才是买票
            return any(re.search(r"[会绘][员圆]购", s) for s in said)
        if _ELSEWHERE.search(u) and not name:
            return False
        if any(map(_TICKET_WORD.search, said)):
            return True
        if any(map(_GOODS_WORD.search, said)) or re.search(r"^https?://(?:shop\d+\.v\.)?weidian\.com/?(?:\?|$)", u):  # 「GOODS MENU 微店关注:某团」：是整家店的首页，不是哪一张票
            return False
        return bool(_TICKET_WORD.search(text)) or bool(name) and not _GOODS_WORD.search(text)
    return [u for u in dict.fromkeys(links) if ok(u)]


def showstart_id(ev: dict) -> str | None:
    """场次在秀动上的编号。"""
    for u in [ev.get("ticket_url"), *(s["url"] for s in ev.get("sources", []))]:
        if m := re.search(r"showstart\.com/(?:event/|\S*?activityId=)(\d+)", u or ""):
            return m[1]
    return None


def is_sale(text: str) -> bool:
    """在说门票，不是切奇、周边这些。"""
    return bool(re.search(r"购票|票务|售票|[买抢]票|开票|出票|门票|预售票|直通车|🎫|🎟", text)) and not re.search(r"[电宿留题寸]切|切奇|拍立得|宿题|特典券|预约券|通[贩販]", text) and not is_goods(text)


def buy_page(u: str | None) -> str | None:
    """微博购的链接是一张中转卡片，换成商品页本身。"""
    m = re.search(r"/linkcard/\w+:shop_sc_weibo_(\d+)", u or "")
    return f"https://shop.sc.weibo.com/h5/goods/index?iid={m[1]}" if m else u


def find_shop(text: str) -> str | None:
    """帖子里写的购票平台。平台名单独写在下一行的也算；「禁止闲鱼倒票」不算。"""
    before = ""
    for line in filter(str.strip, normalize(text).split("\n")):
        near = line if _SELL.search(line) else f"{before} {line}" if _SELL.search(before) and len(before) <= 14 else ""
        if near and not re.search(r"禁止|谨防|[请切]?勿|不要|不支持|非官方|倒[卖票]|黄牛|转[让卖票]|代[抢购]", near) and not (_GOODS_WORD.search(near) and not re.search(r"[购买抢订]票|购買|门票|門票|票务|[开售出]票|入场", near)):  # 「电切预约受付中」下一行「微店搜索【某某】」：卖的是电切
            if hits := [(name == "微信小程序", m.start(), name) for name, pat, _ in SHOPS if (m := re.search(pat, near, re.I))]:  # 「小程序[千岛组局]」说的是千岛
                return min(hits)[2]
        before = line
    return "秀动" if _seek(text) else None


_TT = r"(?:(?<![a-z])tt(?![a-z])|time\s*table|时间表|タイテ|(?:演出|出场|出演|上场)(?:顺序|时间)|上台时间|开场时间|特典时间)"
_MOVED = re.compile(rf"{_TT}[^\n。!;]{{0,14}}?(?:调整(?!\S{{0,3}}(?:心情|状态|心态|作息))|变更|变动|改动|更改|更换|修改|修正|延迟|延后|推迟|提前(?![^\n。!;,]{{0,10}}结束)|顺延|有变|有改|改了)|(?:调整|变更|更改|更换|修改|修正|推迟|提前)了?{_TT}|(?:后续|之后|以后|后面)[^\n。!;,]{{0,10}}?时间[^\n。!;,]{{0,6}}?(?:延|推迟|提前)[^\n。!;,]{{0,4}}?(?:\d+\s*分|半小时|半个小时|\d\s*(?:个)?小时)", re.I)
_RENEW = re.compile(rf"{_TT}[^\n。!;]{{0,6}}?更新|更新了?(?:最新)?{_TT}", re.I)
_MAYBE = re.compile(r"[如若](?!下)|可能|或[会将]|万一|随时|视\S{0,8}(?:情况|而定)|以现场|现场(?:情况|调整)|根据(?:现场|实际)|请勿|禁止")


def tt_talk(text: str) -> str | None:
    """在说时间表的事：moved 改了，new 出了新的，都不是返回 None。「如有调整以现场为准」是惯例的说明，不算。"""
    kinds = set()
    for line in re.split(r"[\n。!;]", normalize(text)):
        for kind, pat in (("moved", _MOVED), ("new", _RENEW)):
            if (m := pat.search(line)) and not _MAYBE.search(line[max(0, m.start() - 12): m.end() + 10]):
                kinds.add(kind)
    return "moved" if "moved" in kinds else "new" if kinds else None


def days_said(text: str, at: dt.date) -> set[dt.date]:
    """话里说的是哪天：写了日期的、「周六」「今晚」「明天」。"""
    text = re.sub(r"[本这]月(?=\s*\d)", "", normalize(text))
    out = {d for _, d in find_event_dates(text, at)}
    for m in re.finditer(r"(?<![\d.:/])(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])(?![\d.:/])", text):  # 「12.26mini厅tt变动」
        with contextlib.suppress(ValueError):
            out |= {d for y in (at.year - 1, at.year, at.year + 1) if -1 <= ((d := dt.date(y, int(m[1]), int(m[2]))) - at).days <= 60}  # 元旦说的「12.31」是昨天
    for m in re.finditer(r"(?<![\d.:/年月\-~路街巷弄] )(?<![\d.:/年月\-~路街巷弄])(?<!大道)(?<!大道 )(3[01]|[12]\d|[1-9]) ?(?:号(?![馆线楼厅店场桌门铺区院机位台棚仓柜])|日(?!内|后|前|间|场)(?=[^\w]|[因的上下晚演活成我与和及跟]))(?! ?(?:入|出)口)", text):  # 「26号因故无法出席」：最近的那个 26 号
        out |= {d for k in range(-1, 28) if (d := at + dt.timedelta(days=k)).day == int(m[1])}
    out |= {at + dt.timedelta(days=("今", "明", "后").index(m[1])) for m in re.finditer(r"([今明后])[天日晚]", text)}
    for m in re.finditer(r"(下)?(?:周|星期|礼拜)([一二三四五六日天])(?!年)", text):
        w = "一二三四五六日".index(m[2].replace("天", "日"))
        out.add(at + dt.timedelta(days=7 - at.weekday() + w if m[1] else (w - at.weekday()) % 7))
    return out


def _signals(text: str) -> int:
    o, s = find_times(text)
    return sum((bool(o or s or re.search(r"演出时间\s*:?\s*" + _TIME, text)), bool(find_prices(text) or _FREE.search(text)), bool(find_lineup(text)), bool(find_venue(text) or venue_later(text)),
                bool(ticket_hint(text) or re.search(r"购票|售票|票务", text))))


_DATED = re.compile(r"^\W*(?:\w{0,4}(?:日期|时间|date)\s*[:|]\s*\W{0,3})?(?:20\d\d\s*[./\-年]\s*\d{1,2}\s*[./\-月]\s*\d{1,2}|2[2-9][./](?:1[0-2]|0?[1-9])[./](?:3[01]|[12]\d|0?[1-9])(?![\d.:]))", re.I | re.M)


_ALONE = re.compile(r"(?:单独|定期|个人)(?:公演|演出|live)|专场|one\s*-?\s*man", re.I)


def find_solo(text: str) -> bool:
    """「首次专场」「定期公演」：只有自己一个团的场次。"""
    return bool(_ALONE.search("\n".join([l for l in text.split("\n") if re.search(r"\w", l)][:8]))) and not re.search(r"(?:阵容|嘉宾|出演|参演)\W{0,3}(?:待|未|:|\n)|two\s*-?\s*man|双人|拼盘", text, re.I)


def _enlisting(text: str, days: list) -> bool:
    """「某某行动 vol.11 演出人员招募」：还在招人，演出名、哪天几点、在哪都定下来了，照样是一场。"""
    head = re.sub(r"招募|招新", "", next((l for l in text.split("\n") if re.search(r"\w", l)), ""))
    return len(days) == 1 and not re.search(r"返图|圆满|感谢|repo\b", text, re.I) and bool(re.search(r"(?<![a-z])vol\.?\s*\d|(?<![a-z])sp(?![a-z])|生[诞誕]|周年|[【「『《]", head, re.I)) and bool(find_venue(text)) and any(find_times(text, whole=True))


def _first_word(text: str, own: bool = False) -> int:
    """官宣第一帖常常只有演出名、日期和场地，票价和时间过几天才补。"""
    lines = [l for l in re.sub(r"#[^#\n]{1,40}#", " ", text).split("\n") if re.search(r"\w", l)]
    at, head = next((i for i, l in enumerate(lines[:9]) if _DATED.search(l)), None), "\n".join(lines[:3])
    if at is not None and len(re.findall(r"(?m)^\W*2[2-9][./]\d{1,2}[./]\d{1,2}(?![\d.:])", text)) > 1:
        at = None  # 「26.12.23 …」「26.12.24 …」一行一场：是行程
    if own and _BIG.search("\n".join(lines[max(0, at - 2):at + 3]) if at is not None else "" if _DATED.search(text) else head) and (at is not None or _SEE_YOU.search(text)):
        return 2  # 主催和团体自己说的：演出名写在日期前后两行里也算；「2周年纪念公演 1月8日不见不散」没写年份也算
    if at is None and re.search(r"(?m)^\W*2[2-9][./]\d{1,2}[./]\d{1,2}(?![\d.:])", text) or not ((_SHOW_WORD if own else _SHOW).search(head) and _DATED.search(text)) or re.search(r"streaming|单曲|專輯|专辑|原创曲|(?:digital|cd)\s*release", text, re.I):
        return 0
    return 2 if re.search(r"日(?:于|於|在)(?:%s)\W{0,2}(?:举[行办]|舉[行辦])|" % "|".join(CITIES) + r"生[诞誕]祭|(?:one|two|three)\s*-?\s*man|开催决定|(?:live|演出|公演)\s*情报\s*(?:解禁|公开)", head, re.I) else 1  # 专场和生诞祭，连场地都还没写也算


_BIG = re.compile(r"生[诞誕]\s*(?:祭|sp(?![a-z])|公演|live(?![a-z]))|生日\s*(?:sp(?![a-z])|会|(?:特别)?(?:公演|演出)|live)|(?<![a-z\d])(?:one|two|three|[1-4])\s*-?\s*man(?![a-z])|周年[^\n,。]{0,14}(?:公演|专场|live(?!\s*house)|祭)|纪念公演|(?:anniversary|birthday)[^\n]{0,12}(?:live|fes|party)", re.I)  # 自己办的大场
_SEE_YOU = re.compile(r"(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])\s*[日号]?\s*(?:\([^)\n]*\))?\W{0,3}(?:不见不散|现场见|来见|等你|我们见|见!|见$)", re.M)


@in_time(bool)
def maybe_show(text: str) -> bool:
    text = normalize(text)
    return bool(_DATE.search(text) or _SHOW_WORD.search(text))


def _blank(**kw) -> dict:
    e = dict(title="", day=None, date=None, open=None, start=None, end=None, city=None, venue=None,
             prices=[], lineup=[], sale_at=None, ticket_url=None, ticket_hint=None, shop=None, status=None, tags=[], detail_url=None)
    e.update(kw)
    return e


_TRIP = re.compile(r"^\W*(?:(?:(?:演出|活动|出[演席]|见面)?(?:日期|日程|时间)|date)\s*[:|](?!.*\d\s*[日号]?\s*[-~–至到]\s*\d{1,2}\s*[./月])\s*\W{0,3})?(?:(?P<y>(?:20)?2\d)\s*[年./\-]\s*)?(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d|\s*(?:[:.]\s*\d|%|(?!(?:[01]?\d|2[0-3]):[0-5]\d|(?<=\s)20[23]\d(?!\d|\s*[./年:\-]\s*\d)|(?<=\s)\d{1,2}(?:\.[A-Za-z]|[A-Za-z]{2}))\d)|\s*[-~–]\s*\d+:|の)\s*[日号]?|^\W*(?P<y2>(?:20)?2\d)?(?P<m2>0[1-9]|1[0-2])[·・•]?(?P<d2>0[1-9]|[12]\d|3[01])(?!\d|\s*[:.%])")  # 「12·31/广州」：月、日都写两位数的才算，「2·6秒…」是歌名；「12.31 2026某某之夜」：隔着空格的年份是活动名
_PAST_HEAD = re.compile(r"(?m)^[^\w\n]*(?:20\d\d\s*年?)?[^\w\n]*(?:往期|过往|历史|已结束|已完成)的?(?:行程|活动|演出|回忆)(?:一览|汇总|篇|回顾)*[^\w\n]*(?:网页链接[^\w\n]*)?$")
_NEXT_HEAD = re.compile(r"(?m)^[^\w\n]*(?:当前|近期|最新|未来|后续|接下来|即将|本[周月]|下[周月])\S{0,4}(?:行程|活动|演出|安排|情报)")


def to_come(text: str) -> str:
    """去掉「【历史行程】」下面那一长串：没写年份的「1.1 上海」是今年元旦，不是明年的。"""
    whole, text = text, tighten(text)
    if not (m := _PAST_HEAD.search(text)):
        return whole
    more = _NEXT_HEAD.search(text, m.end())
    return text[:m.start()] + (text[more.start():] if more else "")


_BYGONE = re.compile(r"(?:已(?:经|参[与加演]|结束|完成|举办|演出|演完|落幕|收官)|演完|演出足迹|(?<![^\W_])(?:完结|end)(?![^\W_])|往期|过[往去]|以往|历史|回[顾放]|盘点|past|finished|去年)", re.I)  # 「---END---」下面是演过的
_DONE = re.compile(r"已经?(?:结束|完成|举办|演|落幕|收官)|完结|圆满(?:结束|落幕|收官)")  # 这一行自己写着演过了
_AHEAD = re.compile(r"未来|接下来|后续|近期|即将|今后|预告|待定|upcoming|next|schedule|行程一览|(?:行程|日程|课程|活动)安排", re.I)
_FEAST = re.compile(r"生日\s*(?:特别)?\s*(?:sp(?![a-z])|公演|live(?![a-z])|会(?!员))|生[诞誕]|[最终終]{2}(?:场|場|公演)(?!地|馆|次)|(?:om|one\s*man(?:\s*live)?)\W?[最终終]{2}次|(?:毕业|畢業|卒[业業])\s*(?:公演|sp(?![a-z])|场(?!次)|式|live|(?:限定)?\s*off\s*会)|(?:出道|周年)[^\s\w]?(?:纪念)?\s*sp(?![a-z])", re.I)
_STINT = re.compile(r"^(?:\W*(?:演出|出演|上台|登场|表演|公演)时间|[^\w⏰🕐-🕧]*[⏰🕐-🕧]\W*?)\s*[:|]?\s*((?:[01]?\d|2[0-3]):[0-5]\d)(?!\d)(?:\s*[-~–—至到]+\s*((?:[01]?\d|2[0-3]):[0-5]\d))?")
_NAMED_ABOVE = re.compile(r"\W*[『【「]\s*(?!(?:近期|本周|本场|演出|活动|行程)|.*(?:行程|情报|预告|日程|安排|通知|公告|周[一二三四五六日天末]|\d\s*[月.]\s*\d))([^『』【】「」\n]{4,30}?)\s*[』】」]")  # 日期上面一行「『某某·新次元嘉年华』➡️…」：这一场的名字
_STINT_AT = [re.compile(rf"^(?:{x})\s*[:|]?\s*(\S.{{1,40}}?)\s*$") for x in (r"\W*(?:演出|出演|活动|公演)?(?:地点|地址|场地)", r"[^\w📍🏠]*[📍🏠]\W*?")]
_FIXED = re.compile(r"(?P<who>(?<=@)[\w·\-]{1,30}|[^\s,。!！?~:;、/&@()\[\]【】「」『』《》<>]{1,16}?)\s*(?:20\d\d)?\s*(?P<what>生日\s*sp|生[诞誕]\s*(?:祭|sp|公演))\W{0,3}(?:定档|定于|将于|将在|于|在)\W{0,3}(?:(?P<y>(?:20)?2\d)\s*[年./\-]\s*)?(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d|\s*[:.%])", re.I)

_ONE_MAN = re.compile(r"(?<![a-z\d])(?:\d{1,2}(?:st|nd|rd|th)\s*)?(?:mini\s*)?one\s*-?\s*man(?:\s*(?:special)?\s*(?:live|公演|专场))?(?![a-z])", re.I)
_PROMISED = re.compile(r"(?:^|[,，。:\s]|成员)(?P<who>(?!成员)[^\s,。!！?~:;/@()\[\]【】「」『』《》<>]{1,20}?)\s*将\s*[于在]\s*(?:(?P<y>(?:20)?2\d)\s*[年./\-]\s*)?(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d|\s*[:.%])\s*[日号]?(?:(?![不无没])[^\n,，。:;；]){0,16}?(?P<what>生日\s*(?:特别)?\s*(?:sp|公演)|生[诞誕]\s*(?:祭|sp|公演)|(?:毕业|卒业)\s*(?:sp|公演)|[最终終]{2}(?:场|公演))", re.I | re.M)  # 「某某将在1月17日生日SP专场演出结束后毕业」


_ON = r"(?:(?P<y>(?:20)?2\d)\s*[年./\-]\s*)?(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d|\s*[:.%])\s*[日号]?"
_LEAVES = re.compile(rf"[于在]\s*{_ON}(?:\s*从[^\s\d,，。]{{1,24}}?)?\s*(?:正式)?(?:毕业|卒业)")  # 「将于2027年1月10日从某团毕业」
_ALL_LEAVE = re.compile(rf"[于在]\s*{_ON}[^\n\d,，。]{{0,8}}?全(?:员|体(?:成员)?)\s*(?:毕业|卒业)")  # 「现体制将于1月24日全员毕业」
_OVER = re.compile(rf"自\s*{_ON}起[^\n,，。]{{0,24}}?(?:终止|结束|停止)\s*现体制")  # 「自2027年1月24起某团终止现体制运营」
_FAREWELL = re.compile(rf"[于在]\s*{_ON}\s*(?:当[天日])?(?:举[办行]|开催)[^\s\d,，。不]{{0,6}}?(?:毕业|卒业)\s*(?P<what>sp|公演)(?![a-z])", re.I)  # 「并定于2027年1月10日举办毕业sp」
_LAST_ON = re.compile(rf"(?<!不)(?:毕业|卒业)\s*(?P<what>sp|公演)\s*(?:暂|拟|预计)?(?:[设定放]\s*[在于]|安排\s*[在于]|时间\s*[:为]|将?[在于]|:)\s*{_ON}", re.I)  # 「毕业sp设在1月10号」
_OWN_KIND = r"(?:(?:[一二两三四五六七八九十]{1,2}|\d{1,2})?\s*周年(?:纪念)?\s*(?:专场\s*(?:演出|公演|live)?|演出|公演|live|one\s*-?\s*man(?:\s*live)?)|专场\s*(?:演出|公演|live)|(?<![a-z\d])(?:\d{1,2}(?:st|nd|rd|th)\s*)?one\s*-?\s*man(?:\s*live)?)(?![a-z])"
_OWN_NIGHT = [re.compile(rf"(?P<what>{_OWN_KIND})\s*(?:[『「《【](?P<name>[^』」》】\n]{{2,40}})[』」》】])?[^\S\n]*[,:]?[^\S\n]*[也已]?(?:将|正式|预计|预定|确定|决定|拟)*(?:定[档于在]于?|[于在])[^\S\n]*{_ON}(?P<rest>[^\n。!]{{0,40}})", re.I),
              re.compile(rf"{_ON}(?P<rest>[^\n。!]{{0,20}}周年[^\n。!]{{0,6}})[\n。!,]\s*届时[^\n。!,]{{0,8}}?(?:举[办行]|开催|带来)\s*(?P<what>{_OWN_KIND})", re.I)]  # 「…周年专场演出『某某』,于2027年4月5日,在广州落下帷幕」；「2月27日我们即将迎来五周年纪念日⏎届时将举办五周年纪念演出」
_COMEBACK = re.compile(rf"[于在]\s*{_ON}\s*(?P<what>[^\n,，。:;；“”]*[A-Za-z\d][^\n,，。:;；“”]*?生[诞誕](?:祭|sp|公演)?)\s*(?:中|上|里)(?!\w{{0,2}}[心午旬])", re.I)  # 「尾声将在1.16 HiLAND Hyper Link小绝生诞中回归」
_CLOSING = re.compile(r"(?:(?:[鼠牛虎兔龙蛇马羊猴鸡狗猪]|新|今|本)年|20\d\d年?|年[前末终]|岁末)?\s*封箱\s*(?:演出|公演|专场|场|sp|live|one\s*man)?", re.I)  # 「1.24 郑州【封箱】」：年前最后一场
_GARNISH = "🎉🎊✨⭐🌟💫🎁🎈🍰🎂🥚🎓📍🎵🎶🆕❗⚠🎤🎫🎟🏷📢🎆🎇☀⚡"  # 谁都拿来当点缀的，不是哪位的记号


_HEARTS = "❤♥🧡💛💚💙🩵💜🩷💗🖤🤍🤎🩶"


def _by_heart(text: str, me: str) -> dict[str, str]:
    """同一条里的成员名单：「💜@某团_弱弱yowa」→ {"💜": "弱弱yowa"}；「驯兽师💗🩷@时苏苏」两颗心都是她。好几位都写着的那颗心，记成空的。"""
    out: dict[str, set[str]] = {}
    for m in re.finditer(rf"^([^@\n]{{0,12}}[{_HEARTS}][^\w@\n]{{0,4}})@([\w·\-]+)[^\S\n]*(?:🎂?[ \t]*\d{{1,2}}\.?\d{{1,2}})?[^\S\n]*(?:\([^)\n]*\))?[^\S\n]*$", text, re.M):
        parts = [x for x in re.split(r"[_\-]", m[2]) if x and norm_name(x) not in norm_name(me) and not re.search(r"团$|official", x, re.I)]
        for h in {*re.findall(f"[{_HEARTS}]", m[1])}:
            out.setdefault(h, set()).add(re.sub(r"(?<=[\u4e00-\u9fff])([a-z])\1+$", "", parts[0]) if parts else "")  # 「时苏苏sss」：后面几个一样的字母是凑账号的
    return {h: x.pop() if len(x) == 1 else "" for h, x in out.items()}


def _by_sign(text: str, me: str) -> dict[str, str]:
    """成员名单上各人自己的小图标：「☘️ @Izumi-某团」「💚 🐸 猫猫虫 @某团-猫猫虫」→ {"🍀": "Izumi", "🐸": "猫猫虫"}。"""
    out: dict[str, set[str]] = {}
    for m in re.finditer(r"^([^@\n]{1,16})@([\w·\-]+)[^\S\n]*(?:\([^)\n]*\))?[^\S\n]*$", text, re.M):
        parts = [x for x in re.split(r"[_\-]", m[2]) if x and norm_name(x) not in norm_name(me) and not re.search(r"团$|official", x, re.I)]
        for c in {"🍀" if c == "☘" else c for c in m[1] if c not in _HEARTS and unicodedata.category(c) == "So"} if parts else ():
            out.setdefault(c, set()).add(parts[0])
    return {c: x.pop() for c, x in out.items() if len(x) == 1}


_AT_HALL = re.compile(r"新?世界树(?:剧场)?|又又(?:中心)?|聚[一八五158](?:场|\d号馆)*|迷笛|喜邻里|MAO(?:live)?|鼎植\w*|育音堂\w*|唐人馆|\w{2,}(?:live\s?house|剧场|中心|空间|广场|livespace)", re.I)


_STAGES = [(n, c, re.compile(p, re.I)) for n, c, p in (
    ("新世界树剧场", "上海", r"世界[树樹]|(?<![\u4e00-\u9fff])新世界(?![\u4e00-\u9fff]|\s*12\s*夜剧)"), ("又又中心", "上海", "又又"), ("聚一场8号馆", "上海", r"聚\s*[8八]|聚一[场場]\W{0,2}(?:[8八]|新世界城)|新世界城\W{0,3}聚一[场場](?!\W{0,2}[5五])"), ("聚一场5号馆", "上海", r"聚\s*[5五]|聚一[场場]\W{0,2}[5五]"),
    ("十二夜剧场", "上海", r"十二夜|(?<!\d)12\s*夜剧[场場]"), ("1933老场坊", "上海", r"(?<![\d.:])1933(?![\d年.\-/])"), ("鼎植偶像公园", "上海", "鼎植"), ("可游米剧场", "上海", "可游米"), ("7HERTZ LIVE", "上海", r"7\s*hertz"), ("育音堂", "上海", r"育音堂|(?:^|[^a-z])yyt(?:[pc]|own)?(?![a-z])"), ("CAVE ART VENUE", "上海", r"cave\s*art(?:\s*venue)?|(?<!by )(?<!coven )(?:^|(?<=[^a-z]))cave(?![a-z]|\s*洞穴)"), ("萌趣厂", "上海", "萌趣[厂场]"),
    ("粤发LIVE", "广州", "粤[发發]|喜邻里"), ("音乐唐人馆", "广州", "唐人[馆館]"), ("SD Livehouse", "广州", r"(?:^|[^a-z])sd\s*(?:live|[南北](?:场?馆|(?!\w)))"),
    ("门空间", "北京", r"门空间|the\s?door"), ("梓驿Space", "北京", "梓驿"), ("Mask", "北京", r"(?:^|[^a-z])mask(?:\s*stage)?(?![a-z])"), ("DDC黄昏黎明俱乐部", "北京", "(?:^|[^a-z])ddc(?![a-z])|黄昏黎明"),
    ("WeShow Live", "北京", r"we\s*show"), ("魅现场", "北京", "魅现场"), ("幸会剧场", "北京", "幸会剧场"), ("不歪艺术空间", "成都", "不歪"), ("胜记冰室", "成都", r"[胜勝][记記义義]冰室|(?:天府[红紅]|成都市?\s*)冰室|天府[红紅](?:购物中心|商[场城])?\s*7\s*(?:F(?![a-z])|[楼层])(?![^\n]{0,4}不歪)"), ("扩列Space", "重庆", r"扩列\s*(?:space|(?!\S))"),
    ("九序音乐中心", "深圳", "九序"), ("原鼓LIVE", "深圳", "原鼓(?!励)"), ("南岸Livehouse", "苏州", r"南岸\s*live|苏州\W{0,3}南岸"), ("HOU LIVE", "深圳", r"(?:^|[^a-z])hou[\s_]*live|^\W*hou\W*$|深圳\W{0,3}hou(?![a-z])|kk\s*one(?![a-z])"), ("梦歌音乐现场", "天津", "梦歌"), ("游声空间", "天津", "游声"), ("迷笛", "杭州", "迷笛"), ("Beach No.11", "武汉", r"beach\s*no"), ("元气幻界", "武汉", "元气幻界"), ("ThreeLive", "武汉", r"three\s*live"),
    ("Tonton Stage", "郑州", "tonton"), ("TZ HOUSE", "郑州", r"\btz[ \t_]*house"), ("整点剧场", "沈阳", "整点(?:剧场|现场)"), ("银河系LIVE", "沈阳", r"银河系\s*live|盛京龙城[^\n]{0,8}银河系|^\W*银河系\W*$"), ("红节奏Livehouse", "长沙", "红节奏"), ("回响福气厂", "福州", "福气厂"), ("E-FIVE BOX", "厦门", r"(?:^|[^a-z])e-?\s?five(?![a-z])"), ("新歌空间", "上海", r"新歌空间|^\W*新歌\W*$"), ("白驹Monoceros", "北京", "白驹"), ("VeinLab未来俱乐部", "西安", r"vein\s*lab"),
    ("候朋现场", "南宁", "[候侯]朋"), ("1701 Live House", "南京", r"(?<!\d)1701\s*live|南京\W{0,3}1701(?!\d)"), ("空格现场", "昆明", "空格现场"), ("TK360", "郑州", r"(?:^|[^a-z])tk\s*360"), ("首章新所", "杭州", "首章新所"), ("锡上MONO", "无锡", r"锡上\s*mono"), ("哦哦Live", "西安", r"哦哦\s*live"),
    ("背影骑士", "合肥", "背影骑士"), ("上升气流", "福州", "上升气流"), ("木西有戏剧场", "长春", "木西有戏"), ("黄色潜水艇MAX", "台州", "[黄黃]色[潜潛]水艇"), ("RIFF LIVE", "长沙", r"(?:^|[^a-z])riff(?![a-z])"),
    ("MAO Livehouse", None, "(?:^|[^a-z])mao(?=live|(?![a-z]))|^(?!.*mao).*中大[一二]号?(?:馆|(?=\\s|$))"))]  # 地偶常去的场地，各家的写法


def stages(text: str | None) -> dict[str, str | None]:
    return {n: c for n, c, r in _STAGES if r.search(text or "")}


_TREE = re.compile("世界[树樹]")


def mall_only(text: str | None) -> bool:
    """只写了商场「新世界」：多半是新世界树剧场，也有号说的是同一座楼里的聚一场8号馆（见 cast.route）。"""
    return [*stages(text)] == ["新世界树剧场"] and not _TREE.search(text)


def stage_at(text: str | None) -> tuple[str, str | None] | None:
    hit = stages(re.sub(r"(?i)新世界城?\s*1[12]\s*(?:F(?![a-z])|[楼层])(?=[^\n]*聚[^\n]{0,4}[58五八])", " ", text or ""))  # 「新世界12楼🐈聚一场8号馆」：前面是大楼
    if hit.keys() == {"又又中心", "聚一场5号馆"} and not re.search(r"[+➕&/、→➡⇒\n]", text):
        del hit["又又中心"]  # 「又又中心B1楼104聚一场5号馆」：写了大楼，又写了里面的馆
    return next(iter(hit.items())) if len(hit) == 1 else None


_PLACES = "|".join(sorted({x for v in VENUE_CITY if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", x := re.sub(r"(?i)mao$|(?<=..)[一二三]?(?:号馆|店)$", "", v)) and not stages(x)}, key=len, reverse=True))
_WING = re.compile(rf"(?:(?:{'|'.join(CITIES)})市?)?(?:(?P<at>{_PLACES}|[\u4e00-\u9fff]{{2,4}}(?=(?<![微商])店))(?:(?P<shop>[一二三四1-4])?店)?)?(?:(?P<no>[一二三四五六1-6])号?馆|(?P<side>[东南西北])场?馆)?")
_WING_SPLIT = re.compile(r"(.*?)([一二三四五六]号馆|[东南西北]馆|[BC]厅)?")


def wing(text: str | None, hall: str | None = None) -> str:
    """有好几家店、好几个馆的 Livehouse，写明的是哪一个：「MAO Livehouse广州中大店（2号馆）」→「中大二号馆」，「SD Livehouse 南场馆」→「南馆」。没写明的是空的。只看紧挨着场馆名的字，门牌号、楼层不算。"""
    hall = hall or (stage_at(text) or ("",))[0]
    if hall == "不歪艺术空间":  # 「不歪 mini厅」「不歪艺术空间.Pro厅」：同一天常常各办各的。大厅就是 Pro厅
        rooms = {"mini厅" if (x or y).lower() in ("mini", "小") else "Pro厅" for x, y in re.findall(r"(?i)(mini|pro)(?=\s*厅|\W*(?:全文)?\W*$)|([大小])\s*厅", unicodedata.normalize("NFKC", text))}
        return rooms.pop() if len(rooms) == 1 else ""
    if hall == "育音堂":  # 两处地方：愚园路的音乐公园（YYTP）、昭化路的小镇 B 厅和 C 厅（YYTC）
        t = unicodedata.normalize("NFKC", text)
        park, town = re.search(r"(?i)音乐公园|yytp|愚园路", t), re.search(r"(?i)育音堂[^\n]{0,8}小镇|yytc|yytown|昭化路|育音堂\s*[BC]\s*厅", t)
        rooms = {x.upper() for x in re.findall(r"(?i)(?:小镇|育音堂)\s*([BC])\s*厅|yyt(c)(?![a-z])", t) for x in x if x}
        return "" if park and town else "音乐公园" if park else "小镇" + (f"{rooms.pop()}厅" if len(rooms) == 1 else "") if town else ""
    if not hall.endswith("Livehouse"):
        return ""
    t = unicodedata.normalize("NFKC", text).replace("倉", "仓").replace("慶", "庆").replace("號", "号").replace("館", "馆")
    near = lambda x: re.sub(r"(?i)live|house|[\s()·•・\-—]", "", x)
    for m in next(r for n, _, r in _STAGES if n == hall).finditer(t):
        name = re.search("[A-Za-z]+", m[0]) or re.search(".+", m[0])
        front, x = t[:m.start() + name.start()], _WING.match(near(t[m.start() + name.end():]))
        y = re.search(rf"({_PLACES})(?:店?([一二三四五六1-6])号?馆|([一二])|店)?$", near(front))  # 「中大二号馆MAO」「中大二MAO」
        at = x["at"] or (y[1] if y else "")
        no = x["no"] or x["shop"] or not x["at"] and y and (y[2] or y[3]) or at and (z := re.search(rf"{at}([一二])(?!\w)", t[m.end():])) and z[1]  # 「MAO Live House 中大二」
        side = x["side"] or not at and hall.startswith("SD") and (z := re.search(r"([南北])场?馆$", near(front)) or re.match(r"(?i)[\s·]*(?:live\s*(?:house)?)?[\s·]*([南北])(?!\w)", t[m.start() + name.end():])) and z[1]  # 「某大厦2F·南馆 SD LIVEHOUSE」「SD南」
        if at or no or side:
            return at + (("一二三四五六"[int(no) - 1] if no.isdigit() else no) + "号馆" if no else side + "馆" if side else "")
    return ""


def hall_at(text: str | None) -> str | None:
    """「MAO LIVE HOUSE 广州中大店2号馆」→「MAO Livehouse 中大二号馆」：场馆叫什么，写明了哪个馆的带上。"""
    return f"{x[0]} {wing(text)}".strip() if (x := stage_at(text)) else None


_STREETS = re.compile(r"[路街道巷]|广场|商场|百货|大厦|\d[楼层]|\d号(?!馆|提前)")


def road_said(text: str) -> tuple[str, str] | None:
    """写在场馆名前面、后面括号里的地址：「某市某区瑞景商业广场2楼 （Efive-BOX）」→ (「E-FIVE BOX」, 「某市某区瑞景商业广场2楼」)。"""
    t = unicodedata.normalize("NFKC", text)
    if not (hall := hall_at(t)):
        return None
    m = next(r for n, _, r in _STAGES if hall.startswith(n)).search(t)
    x = re.search(r"([^\s():,|]{4,}(?: [^\s():,|]{4,})?)[\s(]*$", t[:m.start()]) or re.match(r"[^()\n]{0,20}\(([^()\n]{5,60})\)", t[m.end():])
    road = re.sub(r"^\W*(?:.*[】\]]|20\d\d\W\d+\W\d+\W*(?:周.)?)?\W*|新$", "", re.sub(r"\s+(?=[^\x00-\x7f])|(?<=[^\x00-\x7f])\s+", "", x[1])) if x else ""
    return (hall, road) if _STREETS.search(road) else None


def at_hall(a: str | None, b: str | None) -> bool:
    """说的是不是同一处：认得出是同一家场馆，两边又没有各写各的分馆（「中大二号馆」「太古仓」）。有一边没写是哪个馆的，照样算。"""
    x, y = ({"又又中心" if h == "聚一场5号馆" else h for h in stages(t)} for t in (a, b))  # 5号馆就在又又中心里
    for h in x & y:
        (x, m), (y, n) = (_WING_SPLIT.fullmatch(wing(t, h)).groups() for t in (a, b))
        if not (x and y and x != y or m and n and m != n):
            return True
    return False


def hall_name(venue: str, city: str | None = None) -> str:
    """只写了商场或者简写，常去的场地里正好对得上一处的，把场馆名写在前面：「喜邻里」→「粤发LIVE（喜邻里）」。给人看的，对场次、查地址还用原来的写法。"""
    v = re.sub(rf"^\W*(?:{city or '^'})市?(?:\W+|(?=\w{{3}}))", "", venue)
    bare = re.sub(r"(?:(?:商业|购物)?中心|商场|广场)?\s*(?:B?\d{1,2}|[一二三四五六七八九十]+)?(?:[楼层]|F(?![a-z]))?$", "", v, flags=re.I).strip()
    name = next((n for n, c, x in _STAGES if x.fullmatch(bare) and c in (None, city)), None) if len(stages(venue)) == 1 else None
    return venue if not name or {*norm_name(bare)} & {*norm_name(name)} else f"{name}（{v}）"


_HALL_TAIL = re.compile(r"\([^()]*\)|\d{1,2}(?::\d\d|点半?)|live|house|stage|box|club|monoceros|(?:偶像|音乐)?公[园園]|(?:艺术|音乐)?(?:空[间間]|中心)|(?:未来)?俱乐部|老场坊|冰室|[剧劇][场場]|会场|中大|[南北][馆館]|[一二三四\d]?[号號]?[馆館]"
                        r"|[日夜昼早晚]?[场場]|店|厅|(?:B?\d{1,2}|[一二三四五六七八九十]+)\s*(?:[楼樓层]|F(?![a-z]))|[昼夜]|[上下中]午|晚上|网页链接", re.I)  # 场地名后面还会带的字


def _hall_word(w: str) -> bool:
    """这个词写的就是一处常去的场地：「yyt」「长沙Mao」「整点现场」。「真绪Mao」「Mask子」是人名，「新歌」是歌。"""
    x = re.sub(rf"^(?:{'|'.join(CITIES)})市?", "", w)
    return x != "新歌" and any((m := r.match(x)) and not r.search(x[1:]) and not re.search(r"\w", _HALL_TAIL.sub(" ", x[m.end():])) for _, _, r in _STAGES)


def _both_halls(rest: str) -> list[str]:
    """行程里一天跑两处：「1.9²(聚8➕新世界)」「世界树/聚8场」「聚8场➕新世界树」「喜邻里+太古仓MAO」「MAO➡️聚8场」→ 按写的先后。只是挨着写的（「新世界12楼 聚一场8号馆」）是一个地方；「场地变更 MAO→聚8场」「MAO/聚8场 待定」只去其中一处。"""
    out, tail = [], ""
    for i, x in enumerate(() if re.search(r"[变變]更|更[改换換]|[改换換][到至成为為]|原[定本]|二[选選]一|待[定公]|未定|或|\?", rest) else re.split(r"[+➕&/、→➡⇒]\ufe0f?", rest)):
        if hit := next(((n, m) for n, _, r in _STAGES if (m := r.search(x))), None):
            n, m = hit
            front = x[:m.start() + (re.search("[A-Za-z]", m[0]).start() if n[-9:] == "Livehouse" and re.search("[A-Za-z]", m[0]) else 0)].rstrip()
            if i and re.search(r"\w", _HALL_TAIL.sub(" ", f"{tail}|{re.sub(rf'(?:新|{_PLACES})$', '', front)}")) or i and n[:3] == "MAO" and re.match(r"\W{0,3}(?:生[日诞誕]|[毕畢卒]|sp|[诞誕])", x[m.end():], re.I):
                return []  # 「聚8场(小红/Mao)」「聚8场&Mao生日SP」：后面那个是人名
            out, tail = [*out, n], x[m.end():]
        elif out and re.search(r"\w", x):
            break
    return out if len(out) == len({*out}) == len(stages(rest)) > 1 else []


_WEEKDAY = re.compile(r"(?:周|星期|礼拜)[一二三四五六日天]|[一二三四五六日天月火水木金土](?=\))|(?<![a-z])(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*", re.I)


_TWIN_DAYS = re.compile(r"^(?P<y>\W*(?:(?:20)?2\d\s*[年./\-]\s*)?)(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<a>3[01]|[12]\d|0?[1-9])\s*日?\s*[-~–—/&、]\s*(?:(?P<n>1[0-2]|0?[1-9])\s*[月./]\s*)?(?P<b>3[01]|[12]\d|0?[1-9])(?!\d|\s*[:%月/]|\s*\.\s*\d)\s*[日号]?(?P<rest>.*)$")


_EACH_DAY = re.compile(r"^(?P<y>\W*(?:(?:20)?2\d\s*[年./\-]\s*)?)(?P<m>1[0-2]|0?[1-9])\s*(?P<s>[月./])\s*(?P<d>(?:3[01]|[12]\d|0?[1-9])日?(?:\s*[/&、]\s*(?:(?P=m)\s*[月./]\s*)?(?:3[01]|[12]\d|0?[1-9])(?!\d|\s*(?:[:%月]|\.\s*\d))日?)+)(?!\s*[/&、]\s*\d)(?P<rest>.*)$")


_NEW_YEAR = re.compile(r"(12\s*[月./]\s*31)\s*日?\s*[-~–—至到/&、]\s*(?:(?:20)?2\d\s*[年./\-]\s*)?0?1\s*[月./]\s*0?1(?![\d:.])日?")


def one_night(text: str) -> str:
    """「12.31-1.1 杭州」：上台只有零点以后的那一次，是跨年那一晚，算在 31 日，不是连着两天。"""
    def night(m: re.Match) -> str:
        rest = re.split(r"\n[^\w\n]*(?:20\d\d\s*[年./\-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])(?![\d:.])", text[m.end():], maxsplit=1)[0]
        hours = [int(h) for h in re.findall(r"(?:舞台|演出|表演|上台|登台|出演|本番)(?:时间)?[^\w\n]{0,4}(\d{1,2}):\d\d", rest)]
        return f"{m[1]}日" if len(hours) == 1 and not 6 <= hours[0] < 24 else m[0]
    return _NEW_YEAR.sub(night, text)


def _days_on(line: str) -> tuple[str, list[int]]:
    """「1月23-24日 广州」「1.16/17 广州」「1.23/1.24合肥」「12.25/26/27 武汉」→ (「1月23日 广州」, 同一个月里还有哪几天)。"""
    if m := _EACH_DAY.match(line):  # 一天一天点出来的，中间隔着的不算
        days = [int(x) for x in re.findall(r"(\d+)日?(?=\s*(?:[/&、]|$))", m["d"])]
        if days == sorted({*days}) and (len(days) > 2 or m["s"] != "/"):  # 「1/2/27」是带年份的一天
            return f"{m['y']}{m['m']}月{days[0]}日 {m['rest']}", days[1:]
    m = _TWIN_DAYS.match(line)
    n = int(m["b"]) - int(m["a"]) if m and int(m["n"] or m["m"]) == int(m["m"]) else 0
    return (f"{m['y']}{m['m']}月{m['a']}日 {m['rest']}", [*range(int(m["a"]) + 1, int(m["b"]) + 1)]) if 0 < n < 3 else (line, [])


_DAY_CITY = re.compile(rf"\W*(?:(?:20)?2\d\s*[年./\-]\s*)?(1[0-2]|0?[1-9])\s*[月./]\s*(3[01]|[12]\d|0?[1-9])(?!\d)日?\s*(?:{'|'.join(CITIES)})市?\W*")
_NO_MONTH = re.compile(rf"^(\W*)1[3-9](\s*[月./]\s*(3[01]|[12]\d|0?[1-9])(?!\d)日?\s*(?:{'|'.join(CITIES)}).*)$")


_OVER_MONTH = re.compile(r"^(?P<l>\W*)(?:(?P<y>(?:20)?2\d)\s*[年./\-]\s*)?(?P<m>1[0-2]|0?[1-9])\s*[月./]\s*(?P<d>3[01]|[12]\d|0?[1-9])\s*日?\s*(?P<to>[-~–—至到/&、])\s*(?:(?P<z>(?:20)?2\d)\s*[年./\-]\s*)?(?P<n>1[0-2]|0?[1-9])\s*[月./]\s*(?P<e>[1-3])(?!\d|\s*[:%.月/])\s*日?(?P<rest>.*)$")


def _turn(line: str) -> list[str]:
    """「12月31日-1月1日 上海」：跨着月底的两三天，一天一行。只认同一行里写了在哪的。"""
    if not (m := _OVER_MONTH.match(line)) or int(m["n"]) != int(m["m"]) % 12 + 1 or not (find_city(m["rest"]) or stages(m["rest"])):
        return [line]
    y = int(m["y"]) % 100 + 2000 if m["y"] else int(m["z"]) % 100 + 2000 - (int(m["m"]) == 12) if m["z"] else None
    try:
        a = dt.date(y or 2027, int(m["m"]), int(m["d"]))
        days = [a + dt.timedelta(days=i) for i in range((dt.date(a.year + (a.month == 12), int(m["n"]), int(m["e"])) - a).days + 1)]
    except ValueError:
        return [line]
    if len(days) > 3:
        return [line]
    then = f"{find_city(m['rest']) or ''} {hall_at(m['rest']) or ''}" if re.search(r"[🎂🥚]|生[日诞誕]", m["rest"]) else m["rest"]  # 过生日的是哪一天说不准，只算在头一天
    return [f"{m['l']}{f'{x.year}年' if y else ''}{x.month}月{x.day}日 {then if i else m['rest']}" for i, x in enumerate(days[::len(days) - 1] if m["to"] in "/&、" else days)]


_CITY_FIRST = re.compile(rf"^(\W*)({'|'.join(CITIES)})市?\s*((?:(?:20)?2\d\s*[年./\-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d|\s*[:%.]|\s*[-~–]\s*\d+:)\s*[日号]?)(.*)$")


_STAGE_NO = re.compile(r"^\W*【[^】\n]{0,4}(?:关卡|场次|行程|演出|活动|公演|stage|day|vol\.?|no\.?|第)[^】\n]{0,5}】\s*(?=20\d\d\s*[年./\-]\s*\d{1,2}\s*[月./\-]\s*\d{1,2}\s*日?\s*(?:$|[(周星]))", re.I)  # 「【关卡015】2027.01.01」：每场一个编号


def _spread(lines: list[str]) -> list[str]:
    """「@ 某某 POP Vol.1 / 聚8场 / 1月2日 / 演出时间… / 1月3日 / 演出时间…」：空行隔开的一段，场名和场地写在最上面，下面几天共用。抄到每一天的日期下面。"""
    edge, out = [-1, *(i for i, l in enumerate(lines) if not l.strip()), len(lines)], []
    for a, b in zip(edge, edge[1:]):
        block = lines[a + 1:b]
        when = [i for i, l in enumerate(block) if _TRIP.match(l)]
        head = block[:when[0]] if len(when) > 1 else []
        if head and len(head) < 5 and any(len(l) < 40 and stages(l) for l in head) and not any(re.search(r"\d:\d\d|\d\s*[月.]\s*\d", l) for l in head) \
                and not any(re.search(r"\w", _WEEKDAY.sub("", block[i][_TRIP.match(block[i]).end():])) for i in when) and not any(stages(l) or find_city(l) for l in block[when[0]:]):
            block = [x for i, j in zip(when, [*when[1:], len(block)]) for x in (block[i], *head, *block[i + 1:j])]
        out += [*block, *lines[b:b + 1]]
    return out


def _rows(text: str) -> list[str]:
    """行程一天一行：「12.06长春、12.16长春」拆开；「13.31 成都」夹在 12.27 和 1.1 中间，只能是 12.31；「深圳12.19 某某中心」一行行都把城市写在前面的，换成日期在前。"""
    out = []
    for line in (x for l in normalize(text).split("\n") for x in _turn(l)):
        line = _STAGE_NO.sub("", line)
        line = re.sub(r"^(\W*(1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])日?)[ \t]+(?=\2[月./](?:3[01]|[12]\d|0?[1-9])日?[ \t]*[^\W\d])", r"\1/", line)  # 「1.16 1.17 武汉」：中间只隔着空格，也是两天
        each = re.split(r"[、,;|/\s]+(?=(?:20\d\d\s*[年./\-]\s*)?\d{1,2}\s*[月./]\s*\d)", line.strip())
        out += each if len(each) > 1 and all(map(_DAY_CITY.fullmatch, each)) else [line]
    for i, line in enumerate(out):
        if (m := _NO_MONTH.match(line)) and 0 < i < len(out) - 1 and (a := _DAY_CITY.match(out[i - 1])) and (b := _DAY_CITY.match(out[i + 1])):
            far = lambda mo, d: ((int(mo) - int(a[1])) % 12, int(d))  # 从上一行那个月数起
            if len(fit := [mo for mo in range(1, 13) if int(m[3]) <= (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[mo - 1] and far(*a.groups()) < far(mo, m[3]) < far(*b.groups())]) == 1:
                out[i] = f"{m[1]}{fit[0]}{m[2]}"
    out = _spread(out)
    turned = [_CITY_FIRST.match(l) for l in out]
    return [f"{m[1]}{m[3].rstrip()} {m[2]} {m[4].lstrip()}".rstrip() if m else l for m, l in zip(turned, out)] if sum(map(bool, turned)) > 1 else out


def _by_the_day(lines: list[str]) -> list[str]:
    """「Day 1 / 演出地址:… / 演出时间:12月31日」一段一天，地址写在日期上面的：把日期那行提到段首，下面几行才归得到这一天。"""
    heads = [i for i, l in enumerate(lines) if re.match(r"\W*day\s*\d(?!\d)", l, re.I)]
    for a, b in zip(heads, [*heads[1:], len(lines)]) if len(heads) > 1 else ():
        when = [i for i in range(a + 1, b) if _TRIP.match(lines[i])]
        if len(when) == 1 and any(re.match(r"\W*(?:(?:演出|活动)?(?:地点|地址|场地)\s*[:|]|📍)", l) or "📍" in l[:3] for l in lines[a + 1:when[0]]):
            lines = [*lines[:a + 1], lines[when[0]], *lines[a + 1:when[0]], *lines[when[0] + 1:]]
    return lines


def _redone(rows: list[tuple], lines: list[str], ref: dt.date, today: dt.date) -> bool:
    """旧置顶改过、又不知道是哪天改的：没写年份，最近的一行离发帖那天也有两个月，却都排在今天前后。"""
    if not 60 < (today - ref).days < 365 or len({r[1:3] for r in rows}) < 2 or any(r[0] for r in rows) or any(len(l) < 40 and re.search(r"(?<!\d)20[2-9]\d(?!\d)", l) and re.search(r"行程|日程|演出|活动|schedule", l, re.I) for l in lines):
        return False
    try:
        off = lambda at: [min((dt.date(y, mo, d) - at for y in (at.year - 1, at.year, at.year + 1)), key=abs).days for _, mo, d, *_ in rows]
        return min(map(abs, off(ref))) >= 60 and max(map(abs, now := off(today))) <= 92 and any(0 <= n <= 60 for n in now)
    except ValueError:
        return False


def _this_year(lines: list[str], ref: dt.date) -> int | None:
    """「2026某团【行程表】」下面从 1.11 排起：写的是那一年演过的，不是接下来的一月。返回标题上的年份。"""
    year = None
    for line in lines:
        if m := _TRIP.match(line):
            g = m.groupdict()
            return year if year is not None and not (g["y"] or g["y2"]) and year * 12 + int(g["m"] or g["m2"]) < ref.year * 12 + ref.month - 1 else None
        if len(line) < 40 and re.search(r"行程|日程|(?:活动|演出)(?:一览|安排|汇总|日历|预告)|schedule", line, re.I) and (x := re.match(r"\D{0,6}(20\d\d)(?!\d|\s*[-./~年]\s*\d|\s*[-~])", line)):
            year = int(x[1])
    return None


def _behind(year: int, months: list[tuple[object, int]], ref: dt.date) -> int:
    """从标题上那一年排起，前面几行是这个月以前的。[(这行写没写年份, 几月), …]；十二月后面接着一月，就是下一年。"""
    last = 0
    for i, (own, mo) in enumerate(months):
        year += last - mo > 7
        if own or (year, mo) >= (ref.year, ref.month):
            return i
        last = mo
    return len(months)


_THERE = re.compile(rf"^(?:[\Wiℹⓘ]*|\W*in[ \t]+)((?:{'|'.join(CITIES)})市?\s*[·•・|:/\s]\s*.{{2,34}}?)\s*$")  # 日期下面单独一行「ℹ️ 广州· SD Livehouse(南馆)」


def _there(line: str) -> re.Match | None:
    m = _THERE.match(line) or re.match(r"\W*in[ \t]+(\S.{1,33}?)\s*$", line, re.I)  # 「in 番禺区 喜邻里粤发live」
    if not m and len(line) < 18 and (x := re.fullmatch(r"\W*(\w.{1,13}?)\W*", line)) and any(len(x[1]) - len(h[0]) < 3 for _, _, r in _STAGES if (h := r.search(x[1]))):
        m = x  # 日期、时间中间单独一行「世界树」「聚8场」
    return m if m and stages(m[1]) else None


def _after(rows: list[tuple], n: int) -> bool:
    """横线下面那一段只剩这个月的一两行，但紧接着上面最后一行的日子：「12.24 西安」一条横线「12.26 西安 / 12.31 西安」。"""
    i = next(i for i, r in enumerate(rows) if r[4] == n)
    return i > 0 and rows[i - 1][1] == rows[i][1] and rows[i - 1][2] < rows[i][2] and all(a[1:3] < b[1:3] for a, b in zip(rows[i:], rows[i + 1:]))


def _brief(at: str) -> str:
    """「广东省深圳市福田区某某购物中心负一层B112a某馆」：地址太长的，只留哪座城市、哪个馆。"""
    return f"{find_city(at) or ''} {hall[0]}" if len(at) > 32 and (hall := stage_at(at)) else at


_NOT_GOING = re.compile(r"(?:^|[\s【(\[「,|/])\s*(?:(?:因为?|由于)?(?:成员|身体|健康|个人|档期|行程|家庭|天气|交通|特殊|工作|学业|时间|自身|内部|团队|不可抗力|的)*(?:原因|因素|安排|冲突|问题|故)?)\s*,?\s*(?:非常|很)?(?:遗憾|抱歉|临时)?\s*(?:缺席|(?:无法|不能|不)(?:出席|参加|出演|参演|到场|前往)|(?:取消|辞退)(?:出席|参加|出演|参演)|辞演)\s*(?:[】)\]」]|\W*$)")


def not_going(rest: str) -> bool:
    """行程这一行写着整个团不去：「1.16 武汉【身体原因遗憾缺席】」。「(莫莫缺席)」说的是一位成员，团照样去。"""
    if re.search(r"(?:[无無🈚]\ufe0f?|没有)\s*本番", rest) and re.search(r"✈|🛩|飞行", rest):  # 「12.31 成都 无本番 甲、乙✈️某团」：本团不演，两位去别的团飞行
        return True
    return bool(_NOT_GOING.search(rest)) and not re.search(r"@|成员\W*[::]", rest)


def days_off(text: str, ref: dt.date) -> dict[str, str]:
    """行程里写着整个团不去的那几天：{哪天: 原本在哪座城市}。"""
    out = {}
    for line in _rows(text):
        if (m := _TRIP.match(line)) and not_going(line[m.end():]) and (city := find_city(line[m.end():])):
            try:
                day = dt.date(int(m["y"] or m["y2"]) % 100 + 2000, int(m["m"] or m["m2"]), int(m["d"] or m["d2"])) if m["y"] or m["y2"] else _near(int(m["m"] or m["m2"]), int(m["d"] or m["d2"]), ref)
            except ValueError:
                continue
            if day and day >= ref:
                out[day.isoformat()] = city
    for m in re.finditer(r"(?:本团|团队|我们|全员|全体)[^\n\d,，。]{0,6}(\d{1,2})[/.月](\d{1,2})日?[^\n\d,，。]{0,8}?(?:无法|不能|取消)(?:前往|参加|出席|出演)([^\n\d,，。]{2,14}?)(?:的?演出|活动)", normalize(text)):  # 「由于行程安排原因,团队12/20无法前往某地演出」
        if (day := _near(int(m[1]), int(m[2]), ref)) and day >= ref and (city := find_city(m[3])):
            out[day.isoformat()] = city
    return out


@functools.lru_cache(1024)
def right_years(text: str, ref: dt.date, least: int = 1) -> str:
    """一月的行程表、排期顺手把年份写成了去年：「【一月行程】2026.1.9 上海 2026.1.10 杭州」。改成今年的。

    整张表要按日子排着、换了年份就在眼前、写了星期几的要对得上；写在「已参与活动」下面的，表里还有三到十一月的，是真去过的，不动。least：至少要有几行。"""
    text = normalize(text)
    if ref.month not in (12, 1, 2):
        return text
    year, lines, rows = ref.year - (ref.month < 3), text.split("\n"), []
    for i, line in enumerate(lines):
        if m := _TRIP.match(line):
            y = m["y"] or m["y2"]
            rows.append((i, m, int(y) % 100 + 2000 if y else None, int(m["m"] or m["m2"]), int(m["d"] or m["d2"])))
        elif len(line) < 40 and _BYGONE.search(line):
            break
    bad = [r for r in rows if r[2] == year and r[3] < 3]
    if not bad or len(rows) < least or any(r[2] in (None, year) and 3 <= r[3] <= 11 for r in rows):
        return text
    right = [r[0] for r in rows if r[2] == year + 1]
    near = [*right, *(r[0] for r in rows if r[2] == year and r[3] == 12)]
    if right and not min(near) < bad[0][0] <= bad[-1][0] < max(right):  # 今年、去年各列了一段；夹在上个月和今年中间的才是写错了
        return text
    if any(re.search(r"去年|回顾|返图|\brepo\b|年前|那年|当年|总结", l, re.I) for l in lines[: bad[-1][0]]):
        return text
    past, rows = rows[rows.index(bad[-1]) + 1:], rows[: rows.index(bad[-1]) + 1]  # 再往下是落款的日期
    if any(r[2] == year and r[3] == 12 and re.search(r"\w", lines[r[0]][r[1].end():]) for r in past) and not any(r[3] == 12 for r in rows) or any(re.match(r"\W*[✔✓✅☑]", lines[r[0]]) for r in bad):
        return text  # 「2026.1.9 北京」一路排到「2026.12.31 广州」；打了勾的：都是去过的
    try:
        days = [dt.date(year + 1 if r in bad else r[2], r[3], r[4]) if r[2] else _near(r[3], r[4], ref) for r in rows]
    except ValueError:
        return text
    if None in days or days != sorted(days):
        return text
    for r, day in zip(rows, days):
        if r not in bad:
            continue
        rest = lines[r[0]][r[1].end():]
        week = re.match(r"\s*[(\[|·,]?\s*(?:周|星期)?([一二三四五六日天])(?=[)\]\s|,]|$)", rest)
        if not -40 <= (day - ref).days <= 70 or week and "一二三四五六日".index(week[1].replace("天", "日")) != day.weekday() or re.search(r"初披露|初舞台|出道|成立|结成|去年|年前|返图|\brepo\b", rest, re.I):
            return text
    if days[-1] < ref:
        return text
    for i, m, *_ in bad:
        k = "y" if m["y"] else "y2"
        lines[i] = lines[i][: m.start(k)] + str(int(m[k]) + 1) + lines[i][m.end(k):]
    return "\n".join(lines)


@in_time(list)
def trips(text: str, ref: dt.date, today: dt.date | None = None, stale: bool = False) -> list[tuple[str, str, str | None]]:
    return [x[:3] for x in trip_rows(text, ref, today, stale)]


def _pinned(text: str) -> str:
    """「🏟️|某某会展中心」「🏠某某剧场」：行首的场馆、房子图标跟 📍 一个意思。"""
    return re.sub(r"(?m)^([^\w\n📍]{0,3}?)[🏟🏠]\ufe0f?(?=[ \t|:]{0,3}(?:\w|\())", r"\1📍", text)


def trip_rows(text: str, ref: dt.date, today: dt.date | None = None, stale: bool = False) -> list[tuple[str, str, str | None, str]]:
    """团体行程里往后两个月的每一行：[哪天, 哪座城市, 哪个场地, 场地是哪家店、哪个馆（没写是空的）]。「1.3 广州」「12.31🏷粤发LIVE」。没写年份的从写的那天（ref）算，往后两个月从今天（today）算。一天跑两个场地的，那天有两项。
    stale：只知道是哪天发的，不知道后来改没改过，见 _redone。"""
    text = one_night(re.sub(r"(?<![\d\-])(20[2-9]\d)-(1[0-2]|0?[1-9])-(3[01]|[12]\d|0?[1-9])(?![\d\-])", r"\1.\2.\3", text))  # 「日程:2027-01-01」
    text = _pinned(text)
    if re.match(r"[^\d]{0,60}?成员[^\n\d]{1,24}?(?:个人)?飞行(?:安排|行程|情报|预告|日程)", text):  # 「【本周成员💖莫莫✈️飞行安排】」：是她一个人去，不是这个团的行程
        return []
    gone, rows, part, last, lines, ticks, blank, fore, year = False, [], 0, 0, _by_the_day(_rows(right_years(text, ref))), 0, [], set(), None
    for i, line in enumerate(lines):
        if (x := re.fullmatch(r"\W*(20[2-9]\d)\s*年?(?!度?\D{0,6}(?:月|春|夏|秋|冬))(?=\D*(?:足迹|记录|纪录|总结|合集|结算|全年|全部|走过|去过|谢谢|感谢|再见|完结|报告|年报|年度))[^\d\n]{2,16}", line)) and int(x[1]) == ref.year - (ref.month < 4) and ref.month in (12, 1, 2, 3) and not _AHEAD.search(line) and (y := next((y for l in lines[i + 1:i + 6] if (y := _TRIP.match(l))), None)) and not y["y"] and not y["y2"] and int(y["m"] or y["m2"]) < 10:
            year = x[1]  # 一月一号发的「2026某某足迹」，下面从 1.1 列起：是过去那一年的
            continue
        if x := re.fullmatch(r"\W*(20[2-9]\d)\s*年?\W*", line):  # 「2027:」单独一行，下面几行都是那一年的
            if rows and year is None and all(not r[0] and 9 <= r[1] for r in rows) and int(x[1]) > ref.year:
                rows = [(str(int(x[1]) - 1), *r[1:]) for r in rows]
            year = x[1]
            continue
        line = re.sub(r"^\W*【[^】\n\d]{0,4}(?:行程|演出|活动)[^】\n\d]{0,4}】\s*(?=(?:20\d\d[年./])?\d{1,2}[月./]\d)", "", line)  # 「【行程速报】2024年7月28日 …」
        line, more = _days_on(line)
        if (m := re.fullmatch(r"\W*([\u4e00-\u9fff]{2,4})\s*((?:1[0-2]|0?[1-9])(?:月(?:3[01]|[12]\d|0?[1-9])日|\.(?:3[01]|[12]\d|0[1-9])))\W*", line)) and find_city(m[1]):  # 「⏰成都 12月31日」「重庆 12.31」
            line = f"{m[2]} {m[1]}"
        m = _TRIP.match(line)
        if m and not_going(line[m.end():]):  # 当天不去，也不拿下面几行去凑地点
            rows.append((m["y"] or m["y2"] or year, int(m["m"] or m["m2"]), int(m["d"] or m["d2"]), "取消", part))
            continue
        if not m:
            if len(line) < 40 and (_BYGONE.search(line) or rows and re.fullmatch(r"\W*(?:20\d\d年?)?[^\W\d]{0,8}(?:日记|日志|记录|纪录)(?:\s*20\d\d\w{0,4})?\W*", line) or re.search(r"(?:历史|已完成|过去|(?<!未)结束)的?(?:行程|活动|演出)", line) or re.fullmatch(r"[^\w\n]*[「【『\[][^\W\d]{0,4}(?<!待)(?<!未)(?:完成|达成|落幕)[」】』\]]\W*", line)):  # 「闪耀完成」单独一行；上面列过接下来的，再往下一个「某某观测日记」
                gone = True
            elif len(line) < 40 and _AHEAD.search(line):
                gone = False
                fore |= {len(rows)} if re.search(r"未来|接下来|即将|upcoming|next", line, re.I) else set()
            part += bool(re.search(r"[-—─=_~·✦┈]{5}", line))
        elif not gone or m["y"] or m["y2"]:  # 「往期行程」下面一路排到往后的，每行都写着年份：没到的那几天照样算
            g = m.groupdict()
            if year and any(r[0] and int(r[0]) % 100 < int(year) % 100 and r[1:3] == (int(g["m"] or g["m2"]), int(g["d"] or g["d2"])) for r in rows):
                year = None  # 「2026」「2027」各列了几天，下面又从 12.31 起一天一天细说：年份抬头管不到这里
            y, mo, d = g["y"] or g["y2"] or year, int(g["m"] or g["m2"]), int(g["d"] or g["d2"])
            at = (mo - ref.month + 1) % 12 * 31 + d  # 从上个月算起，排在一年里的第几天
            part, last = part + (at < last), at
            rest = re.sub(r"\s*网页链接", " ", line[m.end():]).rstrip()
            rest = re.sub(r"【[^】]*】|「[^」]*」|『[^』]*』", " ", rest) if len(rest) > 60 else rest  # 「5月17日 南京 【某某音乐节 地下偶像室内拼盘 某某】 1701 LIVEHOUSE」
            if re.fullmatch(r"\W*(?:暂?待定|未定|TBD)\W*", _WEEKDAY.sub("", rest), re.I):  # 「1月1日(待定)」：去不去还没定，下面几行是照抄的格式
                rest = "?"
            elif not re.search(r"\w", _WEEKDAY.sub("", rest)):  # 日期单独一行，地点写在下面几行里
                below = lines[i + 1:next((j for j in range(i + 1, min(i + 9, len(lines))) if _TRIP.match(lines[j])), i + 9)]
                at = [x[1] for x in (re.search(r"(?:(?:地点|地址|场地)\s*[:|]?|📍)\s*(.{2,60}?)\s*$", l) or _there(l) for l in below) if x]
                rest += next((x for x in at if stages(x) or find_city(x)), at[0] if at else "")  # 「📍某某之夜」是这一场的名字，再往下「演出地点|某市某馆」才是在哪
            elif len(rest) <= 40 and not stages(rest):  # 「1月3日(日) 广州」下面一行「📍SD Livehouse(南馆)」；「12月31日(四) 某某FES」下面一行「地点:广州·MAO」
                below = lines[i + 1:next((j for j in range(i + 1, min(i + 9, len(lines))) if _TRIP.match(lines[j])), i + 9)]
                rest = rest[:26] + (next((" " + _brief(x[1]) for x in (re.search(r"(?:(?:地点|地址|场地)\s*[:|]?|📍|^\W{0,2}@\s)\s*(.{2,34}?)\s*$", l) or _there(l) for l in below) if x and (stages(x[1]) or not find_city(rest) and find_city(x[1]))),
                                       "" if find_city(rest) or stages(rest) else next((" " + x[1] for l in below if (x := re.search(r"(?:(?:演出|活动)(?:地点|地址|场地)\s*[:|]?|📍)\s*([^()\n]{2,20}?)\s*\([^()\n]{6,60}\)\s*$", l)) and find_city(x[1]) and not stages(l)), "")) or rest[26:])  # 「演出地点:上海·某某馆(某市某区某路)」
            if re.match(r"\W*[✔✓✅☑]", line):
                ticks, blank = ticks + 1, []
            elif not y and not more:
                blank.append(len(rows))
            if re.fullmatch(rf"[^\w?]*(?:{'|'.join(CITIES)})市?\s*\?\s*(?:\(待定\))?", _WEEKDAY.sub("", rest)) and "网页链接" not in line:  # 「1.9 合肥 ?」：去不去还没定，不算；「???」说的是活动还没公布，照旧算
                rest = "?"
            rows += [(y, mo, x, rest, part) for x in (d, *more)]
    if stale and today and _redone(rows, lines, ref, today):
        return trip_rows(text, today)
    for i in blank if ticks > 4 else ():  # 演过的都打了勾：排在最后一个勾后面的是接下来的，哪怕上面列了一整年
        try:
            if (day := _near(rows[i][1], rows[i][2], ref)) and 0 <= (day - ref).days <= 60:
                rows[i] = (str(day.year), *rows[i][1:])
        except ValueError:
            pass
    if year := _this_year(lines, ref):
        rows = rows[_behind(year, [r[:2] for r in rows], ref):]
    slip = [i for i, r in enumerate(rows) if r[0] and r[1] < 3 and any(x[0] == r[0] and x[1] == 12 for x in rows[:i])]  # 「2026年12月31日」下面接着「2026年1月1日」：写的是明年
    if slip and (new := [(str(int(r[0]) + 1), *r[1:]) if i in slip else r for i, r in enumerate(rows)]) and (when := [(int(r[0]) % 100, r[1], r[2]) for r in new if r[0]]) == sorted(when):
        rows = new
    near = {n for n in range(part + 1) if len(ms := {(mo - ref.month) % 12 for y, mo, _, _, k in rows if k == n and not y}) and 0 in ms and max(ms - {11}) <= 4}  # 「12.31 … 2.27、3.6、3.7」：从这个月（上个月）排到明年春天的，是往后的行程
    if len(rows) > 2 and len({r[4] for r in rows}) == 1 and not any(r[0] for r in rows) and (ahead := [((r[1] - ref.month) % 12, r[2]) for r in rows]) == sorted({*ahead}) and ahead[0][0] < 2 and ahead[-1][0] < 5:
        near.add(rows[0][4])  # 十二月发的「01.10 甲市」「03.06 乙市」「03.27 乙市」：整条只有往后这几个月的，一天比一天晚
    for i in fore & {*range(len(rows))}:  # 「未来可公开行程:」下面从下个月起、一天比一天晚的几行，隔着三四个月也是接下来的
        run = [r for r in rows if r[4] == rows[i][4]]
        if run[0] is rows[i] and len(run) > 1 and all(0 < (r[1] - ref.month) % 12 <= 4 for r in run):
            near.add(rows[i][4])
    far = [n for y, mo, _, _, n in rows if not y and n not in near and 3 <= (mo - ref.month) % 12 <= 9]  # 没写年份、一整年都列着的：多半是演过的。只听最上面那一段
    only = rows[0][4] if len(far) > 1 and far.count(rows[0][4]) < 2 else -1 if len(far) > 1 else None
    soon = n if only is not None and rows[0][4] not in near and (n := rows[-1][4]) in near and (len({mo for y, mo, _, _, k in rows if k == n and not y}) > 1 or _after(rows, n)) and (next(r[1] for r in rows[::-1] if r[4] != n) - ref.month + 3) % 12 < 4 else None  # 上面列着演过的好几个月，一直排到最近，隔一条横线，最后这段从这个月排到下个月：是接下来的。新的写在上面的，最底下那段是去年冬天
    out, bare, seen, wings = {}, {}, None, {}
    for y, mo, d, rest, n in rows:
        was, seen = seen, (mo, d)
        if only not in (None, n) and n != soon and not y or len(rest) > 60 or re.match(r"[~\-–]\s*(?:\d|$)|[至到]", rest) or re.search(r"取消|延期|特典券|截止|开票|开奖|抽|贩售|发售|拍立得|投放|应援|直播|线上|上线|《[^》]{2,}》|个人音乐会|(?i:off)\s*会|线下聚会|签售|(?<!偶像)见面会|漫展", rest):  # 「1.3 广州 某某《…》个人音乐会」：去的是别处
            continue
        try:
            day = dt.date(int(y) % 100 + 2000, mo, d) if y else _near(mo, d, ref)
        except ValueError:
            continue
        spot, city = stage_at(rest), find_city(rest)
        if spot and spot[1] and city not in (None, spot[1]) or mall_only(rest) and _TREE.search(text):  # 「武汉 某某」：同名的别处；别的几行写着「世界树」，这一行只写「新世界」的，说的不一定是它
            spot = None
        halls = stages(rest)
        city = city or (next(iter(homes)) if len(homes := {c for c in halls.values() if c}) == 1 else None)  # 「1.9(聚8+新世界)」「MAO➡️聚8场」：一天两个场地，都在上海
        both = x if (x := _both_halls(rest)) and all(halls[h] in (None, city) for h in x) else [spot and spot[0]]
        for h in both if day else ():
            if h and (w := wing(rest, h)):
                wings.setdefault((day.isoformat(), h), w)
        if spot and not city and day and ref <= day <= max(ref, today or ref) + dt.timedelta(days=60):
            bare[day.isoformat()] = spot[0]  # 「1.24(mao)」：好几座城市都有的场地
        if day and city and ref <= day <= max(ref, today or ref) + dt.timedelta(days=60):
            if not (x := out.get(day.isoformat())) or both[0] and x[0][1:] == (city, None):  # 先写「1月2日-3日 上海」，下面一天一行写了场地
                out[day.isoformat()] = [(day.isoformat(), city, h) for h in both]
            elif both[0] and x[0][1] == city and was == (mo, d) and not (re.search(r"特典|物[贩販]", rest) and not re.search(r"演出|出演|上台|公演", rest)):  # 一天两行：「12.31 In广州 中大MAO」「12.31 In 广州 粤发LIVE」，隔着别的日子又写一遍的，是另一份行程
                x += [(day.isoformat(), city, h) for h in both if all(h != y[2] for y in x)]
    whole = re.sub(rf"(?<!\d)(?:{ref.year}|{ref.year + 1})\s*[年./]\s*(?=\d{{1,2}}\s*[月./]\s*\d)", " ", "\n".join(lines))
    if len(out) < 2 and not gone and len(parts := re.split(r"(?m)^\W*第[一二三四1-4]场\W*$", whole)) > 2 and len(days := {(int(a), int(b)) for a, b in re.findall(r"(?<![\d.:/~\-])(1[0-2]|0?[1-9])[月./](3[01]|[12]\d|0?[1-9])(?![\d.:%/]|\s*[-~]\s*\d)", whole)}) == 1 and not re.search(r"取消|延期|返图", whole) \
            and all(halls := [(x := re.search(r"(?m)^\W*(?:演出|活动|公演)?(?:地点|地址|场地)\W*(\S.{1,60})$", b)) and stage_at(x[1]) for b in parts[1:]]) and len(homes := {c for _, c in halls}) == 1 and None not in homes:  # 「2026.12.31」下面「第一场 … 地点:又又中心」「第二场 … 地点:1933老场坊」：一天赶两个场地
        day = _near(*days.pop(), ref)
        if day and ref <= day <= max(ref, today or ref) + dt.timedelta(days=60):
            out[day.isoformat()] = [(day.isoformat(), *homes, h) for h in dict.fromkeys(h for h, _ in halls)]
    if not out and not gone and len(days := {(int(a), int(b)) for a, b in re.findall(r"(?<![\d.:/~\-])(1[0-2]|0?[1-9])[月./](3[01]|[12]\d|0?[1-9])(?![\d.:%/]|\s*[-~]\s*\d)", whole)}) == 1 and re.search(r"(?m)^\W*(?:演出|出演|上台)时间\W*\d", whole) \
            and (x := re.search(r"(?m)^\W*(?:演出|活动|公演)(?:地点|地址|场地)\W*(\S.{1,60})$", whole)) and not re.search(r"取消|延期|返图|歌单|感谢.{0,12}(?:来|支持)|直播", whole):  # 「12.31来跟某某一起跨年吧」，下面分行写着演出地点、演出时间：全文只有这一天
        day, spot = _near(*days.pop(), ref), stage_at(x[1])
        if (city := find_city(x[1]) or spot and spot[1]) and day and ref <= day <= max(ref, today or ref) + dt.timedelta(days=60) and (not spot or spot[1] in (None, city)):
            out[day.isoformat()] = [(day.isoformat(), city, spot and spot[0])]
            wings[day.isoformat(), spot and spot[0]] = wing(x[1])
    if not out and (x := re.search(r"(?:改为|改到|变更为|调整为|更改为)[ \t]*(1[0-2]|0?[1-9])[月./](3[01]|[12]\d|0?[1-9])日?[ \t]*(?:的|在|去)?[ \t]*(%s)" % "|".join(CITIES), whole)):  # 「原定9.25/9.26西安，改为9.26郑州」
        if (day := _near(int(x[1]), int(x[2]), ref)) and ref <= day <= max(ref, today or ref) + dt.timedelta(days=60):
            out[day.isoformat()] = [(day.isoformat(), find_city(x[3]) or x[3], None)]
    for line in lines:  # 「参演:12.31 无本番 甲、乙✈️@某团」：下面又写了那天的地点，也是她们两位去别的团
        for m in re.finditer(r"(?<![\d./])(?<!\d:)(1[0-2]|0?[1-9])[月./](3[01]|[12]\d|0?[1-9])日?(?=\s*(?:[无無🈚]\ufe0f?|没有)\s*本番)", line):
            if not_going(line[m.end():]) and (day := _near(int(m[1]), int(m[2]), ref)):
                out.pop(day.isoformat(), None)
    flown = {d.isoformat() for y, mo, x, rest, _ in rows if re.search("[✈🛩]", rest) and (d := _near(mo, x, ref))}
    late = [x[0][1] for k, x in out.items() if k >= (today or ref).isoformat() and k not in flown]  # 过去的几行去过别处，不碍着往后的；去外地的都标了✈️，没标的就在本地
    bare = {k: v for k, v in bare.items() if k not in flown}
    if len(out) >= 3 and len(home := {*(late if len(late) >= 3 else [x[0][1] for x in out.values()])}) == 1:  # 别的几行都在同一座城市
        out.update({k: [(k, *home, v)] for k, v in bare.items() if k not in out})
    return [(*x, wings.get((k, x[2]), "")) for k in (sorted(out) if bare else out) for x in out[k]]


def outings(text: str, ref: dt.date | None = None) -> dict[tuple[int, int], str]:
    """行程里每一天写的是什么活动：{(月, 日): 「杭州 波浪线文化年会 参与年会汇报成员」}。认得出是哪一场，就不用另外占位。"""
    out, also_on, past, lines, year = {}, {}, {}, _rows(right_years(text, ref) if ref else text), None
    for i, line in enumerate(lines):
        year = x[1] if (x := re.fullmatch(r"\W*(20[2-9]\d)\s*年?\W*", line)) else year  # 「✔2025」单独一行，下面几行都是那一年的
        line, more = _days_on(line)
        if m := _TRIP.match(line):
            g, below = m.groupdict(), lines[i + 1:next((j for j in range(i + 1, min(i + 9, len(lines))) if _TRIP.match(lines[j])), i + 9)]
            what = "\n".join([line[m.end():], *(l for l in below if len(l) < 60 and not re.search(r"服[装饰]|衣装|规则|微店|抽奖|客服|@.*@", l))])
            k, y = (int(g["m"] or g["m2"]), int(g["d"] or g["d2"])), g["y"] or g["y2"] or year
            if ref and y and (int(y) % 100 + 2000, *k) < (ref.year, ref.month, ref.day):  # 置顶第一行「2025.12.31日初披露」，后面又列着今年的「12.31 成都」：说的是后一行
                past.setdefault(k, re.sub(r"网页链接|https?://\S+", " ", what)[:160])
            elif k not in out:
                out[k] = re.sub(r"网页链接|https?://\S+", " ", what)[:160]
                also_on |= {(k[0], d): out[k] for d in more if not re.search(r"[🎂🥚]|生[日诞誕]", line)}  # 「1.9/10 长沙 某某节」：后一天自己另有一行的，听那一行；过生日的是哪一天说不准
            elif also := stages(line[m.end():]):  # 「12.6 新世界树」下面又一行「12.6 又又中心」：一天两场，另一处记在制表符后面
                out[k] += "\t" + " ".join(also)
    return {**past, **also_on, **out}


def vowed(text: str, ref: dt.date) -> dict[str, str]:
    """行程里点了是谁主办的那几行：「12.31 夏至×宫灯百合联合主办🌿出道场」。没写城市的，trips() 不收，主催那天正好排着一场就对得上。"""
    out, gone = {}, False
    for line in normalize(text).split("\n"):
        if not (m := _TRIP.match(line)):
            gone = len(line) < 40 and bool(_BYGONE.search(line)) or gone and not (len(line) < 40 and _AHEAD.search(line))
        elif not gone and len(what := line[m.end():].strip()) < 40 and re.search("主[办辦催]", what) and not re.search("取消|延期|招募", what):
            g = m.groupdict()
            try:
                y, mo, d = g["y"] or g["y2"], int(g["m"] or g["m2"]), int(g["d"] or g["d2"])
                day = dt.date(int(y) % 100 + 2000, mo, d) if y else _near(mo, d, ref)
            except ValueError:
                continue
            if day and ref <= day <= ref + dt.timedelta(days=60):
                out[day.isoformat()] = what
    return out


_SORTS = re.compile(r"年会|漫展|嘉年华|音乐节|同人展|茶话会|游园会|园游会|文化节|美食节")
_EVERYDAY = re.compile(r"[^\u4e00-\u9fff]+|(?:地下|女子)?偶像(?:活动|演出|日|团体)?|地偶|联合|主办|主催|拼盘|跨年|元旦|新年|圣诞|活动|演出|公演|专场|特典会?|生[诞日][祭会]?|毕业|周年|成员|时间|地点|具体|地址|现场|舞台|城市|动漫|文化|" + "|".join(CITIES))


def named_in(name: str, title: str) -> bool:
    """title 里是不是写着 name 这个活动名：「某某 Vol.02」和「某某 Vol.2」是一回事，「Vol.2」和「Vol.21」不是。"""
    a, b = (re.sub(r"(?<!\d)0+(?=\d)", "", norm_name(x)) for x in (name, title))
    return bool(a) and bool(re.search(re.escape(a) + r"(?!\d)" * a[-1].isdigit(), b))


def is_the_one(what: str, title: str) -> bool:
    """行程里写的，跟这一场的名字是不是一回事：都说是「年会」，或者有三个字以上一样。"""
    if {*_SORTS.findall(what)} & {*_SORTS.findall(title)} or len(norm_name(name := billed(what)[0])) > 5 and (named_in(name, title) or len(re.sub(r"\d", "", norm_name(_PLAIN.sub(" ", title)))) > 5 and named_in(title, name)):  # 「长沙VOLT FES 3.0V」；「Nemuless IDOL World 初日」
        return True
    words = " ".join(_EVERYDAY.split(what))
    return any(w[i:i + 3] in words for w in _EVERYDAY.split(title) for i in range(len(w) - 2))


def is_the_place(what: str, venue: str | None) -> bool:
    """行程里把场地写短了：「福州 某龙中庭」就是「某龙广场1层中庭舞台」。四个字以上、开头两个字一样、后面的字顺着都找得到。"""
    at = re.sub(rf"^(?:{'|'.join(CITIES)})市?", "", norm_name(venue or ""))
    line = re.sub("|".join(CITIES), " ", next((x for x in what.split("\n") if re.search(r"\w{2}", x)), ""))
    return len(at) > 3 and any(at.startswith(w[:2]) and all(c in rest for rest in (iter(at),) for c in w) for w in re.findall(r"[\u4e00-\u9fff]{4,}", line))


_BILLED = re.compile(r"vol\W{0,2}\d|fes(?:tival)?(?![a-z])|(?<!生[诞誕])祭|only(?![a-z])|年会|专场|周年|音乐节|(?:one|two)[\s-]?man|出道场", re.I)  # 有这些字的，一个团写了就算活动名
_NO_BILL = re.compile(r"情报|信息|公[开開布]|行程|待定|未(?:解禁|定)|年末演出|即将|定档|发布|阵容|成员|全员|[出参][演席加]|时间|地[点址]|\?{2}|已(?:经|结束)|往期|安排|招募|预告|一起|迎接|我们|\d:\d\d|open|[赛賽]果|schedule", re.I)  # 栏目标题、宣传话
_PLAIN = re.compile(r"(?:地下|女子|少女)?偶像|地偶|idol|联合|主[办催]|拼盘|跨年|元旦|新年|圣诞|活动|演出|公演|专场|年会|周年|音乐节|出道场|特别[场篇]?|特典会?|限定|封箱|day\W?\d*|live(?:\s?house)?|fes(?:tival)?|(?:one|two)[\s-]?man|vol|only|special|1st|2nd|3rd|\dth|[\W\d_]", re.I)


@functools.lru_cache(20000)
def billed(what: str) -> tuple[str, bool]:
    """行程那行写的活动名，和它一眼看上去是不是活动名：「1.30 福州音企only」「(六)长沙VOLT FES 3.0V」。场地、日期的尾巴、栏目标题都不是；看不准的（False）要有两个团写得一样才用。"""
    s, towns = re.split(r"[\t\n]|网页链接|https?:|[📍🏠※]|\s@(?!\s)|\.{3}|…|—{2}|-{3}|#", what)[0], "|".join(CITIES)
    if "\n" in what and re.fullmatch(rf"\W*(?:(?:周|星期)?[一二三四五六日天]\W+|(?:周|星期)[一二三四五六日天]\W*|(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\W+)?(?:in\s*)?(?:{towns})市?\W*", s, re.I):  # 「1月3日(SUN.)广州」「12.31 in杭州———」下一行才是「Mini Starry Fes In GZ」：一眼看上去是活动名的才算
        line = next((x for x in what.split("\n")[1:] if re.search(r"\w", x)), "")
        name = billed(line) if len(line) < 40 else ("", False)
        return name if name[1] else ("", False)
    if "\n" in what and re.fullmatch(r"\W*(?:(?:周|星期)[一二三四五六日天]|(?:活动|演出)?(?:预告|情报|安排|详情))?\W*", s):  # 「1月2日·周六】」「1.2&1.3活动预告」，活动名在下一行：「📍某某乌托邦」「1️⃣ 『某某乌托邦』」。拿不准的，两个团写得一样才用
        line = next((x.strip() for x in what.split("\n")[1:] if re.search(r"\w{2}", x)), "")
        if x := re.fullmatch(r"(?:📍|[^\w\n]*\d?\W*?[《「『【])\s*([^\n《》「」『』【】:@]{4,24}?)\s*[》」』】]?", line):
            return ("", False) if stages(x[1]) or find_city(x[1]) and re.search(r"[区路号]", x[1]) else billed(x[1])
    s = re.sub(r"^\W*(?:活动|演出|公演|企划)(?:名称?|详情|内容|信息)?\W{0,3}[:：|]\s*", "", s)  # 「活动:The Asphalt World」「活动详情🔎:」
    if re.match(r"\W*(?:[待后稍]\W?[后续]?(?:通知|公布|公开|更新|定|官宣|揭晓)|敬请期待|未定|未公开|保密|tb[acd](?![a-z]))", s, re.I):
        return "", False
    s = re.sub(rf"^(\W*[<《「【][^<>《》「」【】]+[>》」】])\s*(?:{towns}).*$", lambda m: m[1] if _BILLED.search(m[1]) else m[0], s)  # 「<VOLT FES 3.0V>长沙 达丰空间」：括起来的就是活动名，后面是地点
    s = re.sub(r"[\s\-–]*[\u4e00-\u9fff]{2,3}市[\u4e00-\u9fff]{1,6}区.*$|(?<=[\d.])\s*(?:指名票|票序|整理[券号]).*$|\W*\d{1,2}[./月]\d{1,2}日?\s*场\W*$", "", s)  # 名字后面跟着的地址、票务的话、「-12.24场-」
    s = re.sub(r"^(?:\s*[-~/&、至到]\s*(?:20\d\d[./年])?\d{1,2}(?:[./月]\d{1,2})?(?!\d)\s*日?)+", "", s)
    s = re.sub(r"^\W*(?:(?:周|星期)?[一二三四五六日天休](?=[)】\]])|(?:周|星期)[一二三四五六日天]|(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*(?=\W))", "", s, flags=re.I)
    s = re.sub(r"\((?![^()]*vol)[^()]*\)|\([^()]*$", " ", s, flags=re.I)
    s = re.sub(rf"(?i)^\W*(?:in\s*)?(?:{towns})(?:市|站)?(?=[^\u4e00-\u9fff])|[\s,，](?:in|at)\s.*$|(?:in\s*)?(?:{towns})(?:市|站)?\W*$", " ", re.sub(r"^\W*[)\]】]", "", s))
    s = re.sub(r"(?i)新世界城?\s*B?\d{1,2}\s*(?:F(?![a-z])|[楼层])|(?<=新世界)城|新世界城?(?=\s*聚)|(?<![a-z])SD(?=\s*[➡→⇒])", " ", s)
    hall = rf"(?:{_PLACES})(?:店|[一二三四1-4]店)?(?:[一二三四五六1-6]号?馆)?|(?:{_PLACES})[一二](?!\w)|[一二三四五六1-6]号?馆|[南北]场?馆"  # 「太古仓MAO」「MAO中大二号馆」「SD 南场馆」：是哪个馆
    for _, _, r in _STAGES:  # 「Aunova Festival无锡mao」「星映津湾 Vol.02 梦歌音乐现场」
        s = re.sub(rf"(?i)[·・]?\s*(?:{towns})?新?(?:(?:{hall})\s*)?(?:{r.pattern.replace('[^a-z]', '(?<![a-z])')})(?:\s?(?:{towns})?[\s·]?(?:{hall})|\s?live|\s?house|\s?stage|\s?space|音乐|中心|剧[场場]|现场|空间|公[园園]|\d*号?[场場馆館厅廳店]|\d+号)*", " ", s)
    s = re.sub(r"\s+", " ", re.sub(r"(?!@ )[^\w\s&×+\-·・~:!.']+", " ", s)).strip(" \t-~·・:.&×+'")
    s = re.sub(r"(?i)^in\s+", "", s)  # 「in 世界树 某某Fes」，场馆拿掉以后剩下的
    s = re.sub(r"(?i)\s(?:in|at)$", "", re.split(r"(?<=\w)\s*@", s)[0])  # 「某某计划 @ 某某剧场」
    if len(norm_name(s)) < 4 or _NO_BILL.search(s) or _FEAST.search(s) or born(s) or len(re.sub(r"\d", "", norm_name(_PLAIN.sub(" ", s)))) < 2:
        return "", False
    sure = bool(_BILLED.search(s))
    return ("", False) if not sure and re.search(r"(?i)(?:live|house|剧[场場院]|空[间間]|[馆館]|公[园園]|广场|中心|[店城厅楼街]|mall|space|stage|club|bar)\W*$", s) else (s, sure)


def one_bill(rows: list[tuple[str, bool]]) -> tuple[str, int]:
    """几个团的行程各写了什么活动名（billed）：合起来是哪一个，几个团这样写。写法不同取写得全的；写着两样、一样多的说不准。"""
    def alike(a: str, b: str) -> bool:
        a, b = sorted((re.sub(r"(?<!\d)0+(?=\d)", "", norm_name(x)) for x in (a, b)), key=len)
        return a == b or b.endswith(a) or b.startswith(a) and not (a[-1].isdigit() and b[len(a)].isdigit())  # 「Vol.1」不是「Vol.11」
    packs: list[list[tuple[str, bool]]] = []
    for name, sure in rows:
        if name and (p := next((p for p in packs if any(alike(name, n) for n, _ in p)), None)):
            p.append((name, sure))
        elif name:
            packs.append([(name, sure)])
    town = re.compile("|".join(CITIES))
    packs = sorted((p for p in packs if any(sure for _, sure in p) or len(p) > 1 and max(len(norm_name(town.sub("", n))) for n, _ in p) > 4), key=len, reverse=True)  # 「长沙萌卡」两家都写了，也是商场
    if not packs or len(packs) > 1 and len(packs[0]) == len(packs[1]):
        return "", 0
    names = [n for n, _ in packs[0]]
    return max(names, key=lambda n: (names.count(n), len(n), n)), len(names)


def feasts(text: str, ref: dt.date, me: str, marks: dict[str, str] | None = None, stranger=None, today: dt.date | None = None, stale: bool = False) -> list[dict]:
    """团体的行程里写明了是什么场的那几行：「1.10 武汉 (多莉生日sp)」「某某生日SP定档27.1.2」。先占个位，等正式公布。me：是哪个团。

    marks：存着的成员记号 {"🍚": "饭饭Hina"}，同一条里没写成员栏时用；stranger：这几个名字是不是别的团的人（见 cast.stranger）。
    没写年份的从写的那天（ref）算，占位从今天（today）算起：一月发的「1.17 封箱」，十二月再看到，不是明年的。stale 见 trip_rows。"""
    today = today or ref
    out, gone, rows, slots, seat, me = {}, False, [], [], {}, clean_group(me)
    short = x if len(x := me.split("_")[0].strip()) > 1 else me  # 「黑匣星_SKStern」
    lines = (text := _pinned(right_years(text, ref))).split("\n")
    for i, line in enumerate(lines):
        m = _TRIP.match(line)
        if not m:
            if len(line) < 40 and _BYGONE.search(line):
                gone = True
            elif len(line) < 40 and _AHEAD.search(line):
                gone = False
            continue
        if not gone:
            rest = line[m.end():]
            below = lines[i + 1:next((j for j in range(i + 1, min(i + 14, len(lines))) if _TRIP.match(lines[j])), i + 14)]
            slot, *spot = (next((x for x in map(r.match, below) if x), None) for r in (_STINT, *_STINT_AT))
            spot = spot[0] or spot[1]
            if spot and _FEAST.search(rest) and (re.search(r"(?:one|two)\s*-?\s*man|专场|公演", rest, re.I) or stages(spot[1]) and spot.string == next((l for l in below if re.search(r"\w", l)), None)):
                seat[id(m)] = re.split(r"\s*[(\[]", spot[1])[0], find_city(spot[1]) or venue_city(spot[1]), slot and slot.groups()  # 自己的专场，下面几行写了在哪、几点
            told = next((x[1] for x in (re.match(r"[^\w📍🏠⏰🕐-🕧📅📆🎫]*(?:(?:演出|活动)(?:名称?)?|[^\w\s📍🏠⏰🕐-🕧📅📆🎫👗👘👚👕👔🧥📷📸📹]+)\s*[:|]\s*((?!.*(?:\d:\d\d|成员|[衣服]装|特典|时间|地[点址]))[^\n@]{3,30})$", l) for l in below[:4]) if x), None) or (x[1] if i and (x := _NAMED_ABOVE.match(lines[i - 1])) and not bad_title(x[1]) else None) if slot and spot else None  # 「💫:某某青年局」
            if slot and spot and re.search(r"(?m)^\W*(?:出席|参演|出演|演出|参加)(?:成员|阵容|人员)|演出(?:时间|地点)|^\W*出席[\u4e00-\u9fff]{0,3}\W{0,4}[%s]" % "".join(_HEARTS), text) and not re.search(r"取消|延期|直播|线上|待[定公]|未定|\bdm\b", " ".join([rest, *(l for l in below if not re.match(r"\W*(?:特典|[平终終后後前]特|[物贩販]|(?:演出|特典|本场|本日)?[服衣][装裝])[^\n:]{0,6}:\W*(?:待|未)", l))]), re.I):
                slots.append((m, slot.groups(), told, re.split(r"\s*[(\[](?![^()]{0,12}店\))", spot[1])[0], find_city(rest) or next(filter(None, map(find_city, [l for l in below if re.match(r"\W*(?:📍|🏠|地点)", l)])), None) or find_city(spot[1]) or venue_city(spot[1])))  # 「演出时间|13:30-14:00」「演出地点|某某会客厅」：时间地点都定了
            if len(rest) <= 16 and not _FEAST.search(rest) and (stages(rest) or find_city(rest)) and (x := next((l for l in lines[i + 1:i + 3] if re.search(r"\w", l)), "")) and len(x) <= 40 and _FEAST.search(x) and not _TRIP.match(x) and norm_name(short) in norm_name(x):
                line = f"{line} {re.sub(r'@[^ ]+', ' ', x)}"  # 「2027.01.09 聚8场」下面一行「某某@某某_甲团 生日特别公演」：写着是自己团的
            rows.append((m, line))
    part = lambda m, k: m.groupdict().get(k) or m.groupdict().get(k + "2")
    if stale and _redone([(part(m, "y"), int(part(m, "m")), int(part(m, "d"))) for m, _ in rows], lines, ref, today):
        ref = today
    whole, runs = "\n".join(lines), "|".join(re.escape(x) for x in _RUNS.findall(me) if len(norm_name(x)) > 1) or re.escape(me)
    crest = lambda c: bool(re.search(rf"(?<![@\w\-])(?:{runs})[^\w@\n]{{0,3}}{re.escape(c)}|{re.escape(c)}[^\w@\n]{{0,3}}(?:{runs})(?![_\-])", whole, re.I))  # 「🫧某团🫧」：写在团名旁边的是团徽，不是哪一位
    hers, signs = _by_heart(whole, me), {c: x for c, x in {**{c: x for c, x in (marks or {}).items() if c not in _HEARTS}, **_by_sign(whole, me)}.items() if not crest(c)}
    if year := _this_year(lines, ref):
        rows = rows[_behind(year, [(part(r[0], "y"), int(part(r[0], "m"))) for r in rows], ref):]
    loose = {int(part(m, "m")) for m, _ in rows if not part(m, "y")} & {*range(4, 11)} if ref.month in (11, 12, 1, 2) else set()  # 没写年份、一整年都列着的：多半是演过的

    same = re.compile(r"[\W_]*".join(map(re.escape, re.sub(r"[\W_]+", "", short))), re.I)  # 「心電♡SiGNAL」去掉心以后断成两截

    there: dict[str, set[str]] = {}
    for day, at, _ in trips(text, ref, today) if any(r.search(whole) for r in (_FAREWELL, _LAST_ON, _PROMISED)) else ():  # 公告里只说了哪天，「剩余场次:01.10长春」写着在哪座城市
        there.setdefault(day, set()).add(at)
    ours = lambda w: any(w in norm_name(a) and re.search(runs, a, re.I) for a in re.findall(r"@([\w·\-]+)", whole)) or bool(re.search(rf"成员\s*@?{re.escape(w)}", whole, re.I))

    def put(m: re.Match, name: str, city: str | None, tail: str = "", hall: str | None = None, full: bool = False) -> None:
        if (x := same.search(name)) and re.search(r"\W", x[0]) and not re.search(r"\W", short):
            name = f"{name[:x.start()]}{short} {name[x.end():].strip()}"
        y, mo, d = part(m, "y"), int(part(m, "m")), int(part(m, "d"))
        try:
            day = dt.date(int(y) % 100 + 2000, mo, d) if y else _near(mo, d, ref)
        except ValueError:
            return
        if day and today <= day <= today + dt.timedelta(days=120) and (y or not loose):
            away = re.match(r"(?:受邀)?(?:参演|出演|出席|参加|助演|客演)\s*(?=\w)", name)  # 「参演乙团小蓝生诞祭」：去的是别家的
            name = name[away.end():] if away else name
            name = re.sub(rf"^(?:{runs})\W*(?=om|one\s*man|[最终終]{{2}})", f"{short} ", name, flags=re.I) if norm_name(short) not in norm_name(name) else name  # 团叫「甲团Alpha」，行程里写「甲团OM最终次」
            mine, who = norm_name(short) in norm_name(name), fete(name).get(True, set())
            who |= {norm_name(w) for w in re.split(r"[_\s]+", name) if len(norm_name(w)) > 1 and not _FEAST.search(w)} if who and "_" in name else set()  # 「@小蓝_乙团 生诞祭」
            guest = bool(not mine and who and (away or stranger and not re.search("新体制|新成员|新人", whole) and not any(map(ours, who)) and stranger(who)))  # 寿星是别的团的：她们只是来参演，前面不写自己的团名
            title = name if mine or guest or full or re.search(r"[·~!&×+]|vol|fes|live", name, re.I) else f"{short} {name}"  # 去别人场子上演的，名字里不写自己
            city = city or (next(iter(at)) if len(at := there.get(day.isoformat(), ())) == 1 else None)
            out.setdefault(day.isoformat(), _blank(title=title, date=day.isoformat(), city=city, venue=hall, lineup=[me], tags=["生诞"] if born(name) or re.search("[🎂🥚]", tail) and not re.search(r"周年$", name) else [], **({"guest": 1} if guest else {})))

    ticks = [i for i, (_, l) in enumerate(rows) if re.search(r"[✔✓✅☑]", l)]
    last = max((i for i in ticks if len(ticks) < len(rows) and not part(m := rows[i][0], "y") and (x := _near(int(part(m, "m")), int(part(m, "d")), ref)) and x <= today), default=-1)
    over = {rows[i][1] for i in ticks if i < last and not part(rows[i][0], "y")}  # 演过的都打了勾：最近演过的那一行上面，打勾的是更早演的
    for m, line in rows:
        rest = line[m.end():]
        if len(rest) > 60 or rest[:1] in "の~-–至到" or re.search(r"取消|延期|特典券|截止|开票|贩售|拍立得", rest) or _DONE.search(rest) or line in over:
            continue
        if stage_at(rest):  # 「1.9 yyt 楓诞」：场地后面写着谁的诞；「圣诞」「冬诞」「国庆华诞」是过节
            rest = re.sub(r"(?<!\w)([^\W\d_]{1,4})(?<![圣聖耶冬生华華寿壽])(?<!周年)[诞誕](?=\W*$)", lambda x: x[0] if stages(x[1]) else f"{x[1]}生诞", rest)
        city, icon = find_city(rest) or venue_city(rest) or (stage_at(rest) or (None, None))[1], re.search("[🎂🎓🥚]", rest)  # 「Moka🥚」：蛋是「诞」
        shut = "封箱" in rest and not _FEAST.search(rest)
        if not (_FEAST.search(rest) or icon and city or shut):
            continue
        name, hall = re.sub(r"https?://\S+", " ", rest), None
        if (x := re.match(rf"\W*(?:{'|'.join(CITIES)})市?([\u4e00-\u9fffA-Za-z][^\W_]{{1,11}})\s*[-–—]\s*(?=[^\W\d])", name)) and (f := _FEAST.search(name, x.end())) and f.start() > x.end() and not re.search(rf"{runs}|fes|live(?!\s*house)|vol|[祭日]$|拼盘|偶像|派对|party|专场|公演|[站场]$", x[1], re.I) and not re.search(runs, name[x.end():], re.I):
            hall, name = x[1], name[x.end():]  # 「苏州南岸-Misuzu生日sp」：城市紧跟着场地，横线后面才是名字
        name = re.sub(r"网页链接|\[(?!(?:%s)\])[\u4e00-\u9fffA-Za-z]{1,5}\](?!.*\])" % "|".join(CITIES), lambda x: x[0] if x[0][0] == "[" and _FEAST.search(x[0]) else " ", name)  # 句尾的表情「[许愿星]」
        name = re.sub(r"<[^>]*>|\?{2,}|未公[开開]|敬[请請]期待|待[公定][布定开]?|即将\S*|^\s*(?:\([^)]{1,4}\)|周.|星期.)", " ", name)
        name = re.sub(r"[(\[【「『](?:%s)[)\]】」』]|^\W*(?:in\s*)?(?:%s)(?:市|站)?(?=\W|$)" % (("|".join(CITIES),) * 2), " ", name)  # 「成都最终场」只是成都这边的最后一场，城市留着
        name = re.split(r"\s*[|]\s*", re.sub(r"^[\s|]+", "", name))[0]
        name = re.sub(r"[^\w\s&×+\-·・~:!.'#]+", " ", name).strip(" \t-~·:.&×+!")
        name = re.sub(r"^.*(?:拼盘|演出|公演|活动)[中里]?(?:会?包含|含有|有)(?=.{2,12}的(?:生日|生[诞誕]|毕业|卒业))|\W*(?:[请請]大家|一起期待|(?:指名)?票序|整理[券号]).*$|(?<=sp)\W*(?:歌单|特典|指名).*$", "", name, flags=re.I)  # 「…的拼盘中包含某某的生日SP!请大家一起期待」「某某生日SP歌单&特典规则」：后面的话不是名字
        name = re.sub(r"\s+", " ", re.sub(r"(?i)生日\s*sp", "生日SP", re.sub(r"(?i)(生诞|出道|周年)\s*sp", r"\1SP", name)))
        if not hall and (x := re.search(r"(?i)(?<![^\s·])(?:[^\W_]+ ?)live ?house(?:[\u4e00-\u9fff]{2,8}[馆店])?(?: [东南西北一二]\w?馆)?(?=\s|$)", name)) and (stages(x[0]) or venue_city(x[0])) and not _FEAST.search(x[0]):
            hall, name = x[0], re.sub(rf"\s(?:{'|'.join(CITIES)})(?:市|站)?\s*$", "", f"{name[:x.start()]} {name[x.end():]}")  # 「SD Livehouse(南馆) 某某生日SP」「MAO LIVE HOUSE 某某生日SP」：中间有空格的场馆名
        spot = hall or next((w for w in name.split() if (_AT_HALL.fullmatch(w) or venue_city(w) or _hall_word(w)) and not _FEAST.search(w)), None)  # 「新世界树💙💜🎂」「1.16 柚木生日SP 迷笛」「1.9 yyt」：写的是在哪
        name, city = " ".join(w for w in name.split() if w != spot), city or spot and venue_city(f"新{spot}")
        if (x := re.fullmatch(rf"(?:(?:{'|'.join(CITIES)})市?)?\s*(\D{{0,12}}?)\s*([一二两三四五六七八九1-9])\s*(?:周?岁|周年)(?:生日|快乐|[啦了!\s])*", name)) and (not x[1] or norm_name(x[1]) in norm_name(me) or len(x[1]) > 2 and (bones := lambda w: re.sub(r"[aeiou\W_]", "", w.lower()))(x[1]) == bones(short)):
            name, icon = f"{x[2]}周年", None  # 「1.9 无锡Pnpn一岁啦!🎂」：满一岁的是团，Pnpn 是 Punipuni
        if shut:
            if not _CLOSING.fullmatch(re.sub(rf"^(?:(?:{runs})\s*)+", "", same.sub("", name).strip(), flags=re.I)):
                continue  # 「过小年包饺子(某某马年封箱)」说的是别的
            name = "封箱"
        beside = re.search(rf"(?:[{_HEARTS}]\ufe0f?\s*)+$", rest[:icon.start()]) if icon and marks else None
        heart = lambda h: hers[h] if h in hers else marks.get(h, "") if beside and h in beside[0] else ""  # 成员栏没写的，紧挨着🎂的那颗心照存着的应援色认
        if _FEAST.fullmatch(name) and (x := re.search(r"((?:[^\w\s()\[\]【】「」『』《》<>|:,.\-]\s*)+)(?=生日|生[诞誕]|毕业|卒业)", rest)):  # 「【🍚生诞】」：记号写在前面
            who = list(dict.fromkeys(n for c in x[1].replace("☘", "🍀") if (n := signs.get(c) or hers.get(c))))
            lone = [c for c in x[1] if unicodedata.category(c) == "So" and c not in _HEARTS + _GARNISH and not crest(c)] if marks is not None else []
            name = f"{'、'.join(who) or lone[0]} {name}" if who or len(lone) == 1 else name  # 查不到是谁的，照写记号
        if icon and re.fullmatch(r"\w", name) and len(full := {a for a, b in re.findall(r"@([^\W_][\w·]*?)[_\-]([\w·\-]+)", whole) if a.startswith(name) and re.search(runs, b, re.I)}) == 1:
            name = full.pop()  # 「1.23 成都 7🥚」：名单里只有「@7Nana-某团」是 7 开头的
        if icon and not re.search(r"\w", name) and (who := list(dict.fromkeys(signs[c] for c in rest[:icon.start()].replace("☘", "🍀") if c in signs))):  # 「2.21 广州 🍀🥚」：只画了她的小图标
            name = f"{'、'.join(who)} {'毕业公演' if icon[0] == '🎓' else '生诞'}"
        elif icon and icon[0] == "🥚" and not re.fullmatch(r"\w{2,12}", name) and (re.search(r"\w", name) or not any(map(heart, re.findall(f"[{_HEARTS}]", rest[:icon.start()])))):
            continue
        if icon and re.fullmatch(r"\w{2,12}", name) and not _FEAST.search(name):
            name += " 毕业公演" if icon[0] == "🎓" else " 生诞"  # 「1.9 武汉,小慎🎂」
        if not re.search(r"\w", name):
            who = "、".join(dict.fromkeys(filter(None, map(heart, re.findall(f"[{_HEARTS}]", rest)))))
            name = f"{who} {'毕业公演' if icon and icon[0] == '🎓' else '生诞'}".strip()
        if icon and "🎓" in rest and born(name) and "毕业" not in name:
            name += "・毕业"  # 「小慎🎂🎓」
        if not spot and (hall := seat.get(id(m))) and not re.search(r"全文$", hall[0]):
            before = len(out)
            put(m, name, city or hall[1], rest, hall[0])
            if len(out) > before and hall[2] and hall[2][1] and 75 <= (int(hall[2][1][:-3]) - int(hall[2][0][:-3])) * 60 + int(hall[2][1][-2:]) - int(hall[2][0][-2:]) <= 300:
                next(reversed(out.values())).update(start=hall[2][0].zfill(5), end=hall[2][1].zfill(5))
            continue
        put(m, name, city, rest, h[0] if spot and (h := stage_at(spot)) and (spot in h[0] or not (_AT_HALL.fullmatch(spot) or venue_city(spot))) else spot)  # 「世界树」「yyt」：写全名
    for m in _FIXED.finditer("\n".join(l for l in lines if not re.search(r"特典券|截止|贩售|拍立得", l))):
        who = re.sub(r"^.*(?:祝贺?|恭喜|庆祝)|[^\w]+|的$", "", re.sub(r"[^\w]+$", "", m["who"]))
        who = re.sub(r"的$", "", who)
        if m.string[:m.start("who")].endswith("@"):  # 「@小蓝_乙团 生日SP将于…」：只取名字
            who = next((x for x in re.split(r"[_\-]", who) if x and norm_name(x) not in norm_name(me)), who)
        if who:
            put(m, f"{who}{'生日SP' if '日' in m['what'] else '生诞祭'}", find_city(m.string[m.start(): (m.string + chr(10)).index(chr(10), m.end())]))
    said = "\n".join(l for l in lines if not re.search(r"特典券.{0,6}(?:有效|截止|失效)|贩售|拍立得", l))

    def leaves(m: re.Match, who: str) -> None:
        """她的生日场就是毕业那天，名字后面接上「毕业」。"""
        day = _near(int(m["m"]), int(m["d"]), ref) if not m["y"] else None
        for e in out.values():
            if e["date"][5:] == f"{int(m['m']):02d}-{int(m['d']):02d}" and (day is None or e["date"] == day.isoformat()) and "毕业" not in e["title"] and born(e["title"]) and feted(e["title"], f"{who}生日"):
                e["title"] += "・毕业"

    for m in _PROMISED.finditer(said):
        what, who = re.sub(r"\s+", "", m["what"]), "、".join(re.split("[、&]", m["who"]))
        put(m, f"{who}{'生日SP' if '日' in what else '生诞祭' if what[0] == '生' else '最终场' if what[0] in '最終' else '毕业公演'}", None)
        rest = re.match(r"[^。!\n]*", said[m.end():])[0]
        if what[0] == "生" and re.search("毕业|卒业", rest) and not re.search(r"\d\s*[月./]\s*\d|[不未没][^,]{0,4}[毕卒]业|[大高中]学|高中|学校|学业|本科|研究生", rest):  # 「1月17日生日SP专场演出结束后,正式从某团毕业」
            leaves(m, who)
    her, one = [], len({a for a in re.findall(r"@([\w·\-]+)", said) if re.search(r"[_\-]", a)}) == 1
    for line in re.split(r"(?<=\n)|[。!]", said):  # 「成员 @某某_某团 因…将于2027年1月10日从某团毕业,并定于2027年1月10日举办毕业sp」
        who = [x for a in re.findall(r"@([\w·\-]+)", line) for x in re.split(r"[_\-]", a) if x and norm_name(x) not in norm_name(me)][:1] if line.count("@") == 1 else re.findall(r"成员\s*([^\s,:@、&]{2,12}?)(?=\s|将|因|由于|,)", line)
        her = who or (her if "@" not in line else [])
        who = her if (m := _FAREWELL.search(line) or _LAST_ON.search(line)) else who
        her = her if one or not line.endswith("\n") else []  # 上一句写着是谁：「成员@某某_某团 …毕业。毕业sp设在1月10号」；只说了一个人的，隔行也算
        if len(who) == 1 and m:
            put(m, f"{who[0]} 毕业{'SP' if m['what'][0] in 'sS' else '公演'}", None)
        elif len(who) == 1 and (m := _LEAVES.search(line)):
            leaves(m, who[0])
    for m in [*_ALL_LEAVE.finditer(said), *(m for m in _OVER.finditer(said) if re.search(rf"(?m)^\W*(?:20\d\d\W)?0?{int(m['m'])}[月./]0?{int(m['d'])}日?\W*$", said))]:  # 那天还列在剩下的场次里的
        put(m, "最终场", None)
    for m in [m for r in _OWN_NIGHT for m in r.finditer(said)]:  # 一句话里公布自己的周年演出、专场：日子、城市、叫什么
        ahead = re.split(r"[\n。!]", said[:m.start()])[-1]
        if not re.search(r"取消|延期|推迟|改期|开票|开售|预售|贩售|发售|截止|上线|[发公]布|披露|直播", m["rest"]) and not re.search(r"参[演加]|出演|受邀|助演|客演|应邀|@", ahead):
            put(m, f"{short} {re.sub(r'(?i)(?<=[年场])(?=[a-z])', ' ', m['what'].strip())}" + (f"「{x.strip()}」" if (x := m.groupdict().get("name")) else ""), find_city(m["rest"]), full=True)
    for m in _COMEBACK.finditer(said):
        put(m, re.sub(r"(?<=[A-Za-z\d])(?=[\u4e00-\u9fff])", " ", m["what"].strip()), None, full=True)
    last = [e for e in out.values() if re.fullmatch(rf"{re.escape(short)} [最终終]{{2}}[场場]", e["title"])]
    bye = {re.sub(r"\s+", "", x[1]) for x in re.finditer(r"([^\s,，、。:：;；!！()\[\]【】「」『』<>《》#@的]{2,12}?)\s*(?:毕业|畢業|卒[业業])\s*sp(?![a-z])", said, re.I)}
    if len(last) == len(bye) == 1 and re.search(r"最[终後后]一?场|最[终終]场", said) and not re.search(r"解散|停止活动|活动(?:休止|终止)|现体制|全员毕业|全体(?:成员)?毕业", whole):  # 「将筹备 某某毕业SP 特别演出,作为最终场次」，下面列着「1.22 最终场」：是她的毕业场
        last[0]["title"] = f"{short} {bye.pop()} 毕业SP"
    for i, line in enumerate(lines):  # 「[ Richa2027生日拍立得 ]」下面单独一行「『 2027.01.16 』」，再下面「SP活动…将陆续解禁」
        if (m := _TRIP.match(line)) and m["y"] and not re.search(r"\w", line[m.end():]) and re.match(r"\W*(?:生日)?\s*sp(?![a-z])", next((l for l in lines[i + 1:i + 4] if re.search(r"\w", l)), ""), re.I) \
                and (x := next((x for l in lines[max(0, i - 8):i][::-1] if (x := re.search(r"([^\W\d_][^\W_]*?)\s*(?:20\d\d)?\s*(?:年)?(?:生日|生[诞誕])", l))), None)):
            put(m, f"{x[1]}生日SP", None)
    for m, (start, end), told, hall, city in slots:
        told = clean_title(re.sub(r"网页链接", " ", told or "")).strip()
        told = told if re.search(r"\w{2}", told) else None
        hall = re.sub(rf"^(?:[\u4e00-\u9fff]{{2,3}}省)?(?:{city})市?\s*[·・:]?\s*(?=\S{{2}})(?!(?:国际)?(?:体育|会展|展览|博览|会议|奥体|大剧院))", "", hall)
        if city and re.search(r"\w{2}", hall) and not re.search(r"全文$", hall) and not re.fullmatch(rf"\W*{city}市?\W*", hall):
            before = len(out)
            put(m, f"{short} {hall}演出" if len(hall) <= 14 and not re.search(r"\d+号|[区路街]", hall) else f"{short} {city}演出", city, hall=hall)
            if len(out) > before:
                next(reversed(out.values())).update(start=start.zfill(5), end=end and end.zfill(5), slot=1, **({"title": told} if told else {}))
    for m, line in rows:  # 「1月8日 成都Oneman Live」：自己的行程里只写了这几个字，是自己的专场
        rest = line[m.end():]
        if len(rest) < 60 and line not in over and (x := _ONE_MAN.search(rest)) and not re.search(r"取消|延期|截止|开票|贩售", rest) and not _DONE.search(rest):
            left = re.sub(rf"网页链接|(?:{'|'.join(CITIES)})(?:市|站)?|(?<![a-z])(?:in|at)(?![a-z])", " ", same.sub(" ", rest[:x.start()] + " " + re.split("[📍🏠]", rest[x.end():])[0]), flags=re.I)
            if not any(re.search(r"\w", w) and not (stages(w) or venue_city(w)) for w in left.split()):
                put(m, f"{short} {re.sub(r'(?i)(?<=n)(?=live)', ' ', x[0].strip())}", find_city(rest) or (stage_at(rest) or (None, None))[1], rest, (stage_at(rest) or (None,))[0])
    return list(out.values())


def _own_city(block: str, before: list[str]) -> str | None:
    """巡演：这一天自己写的场地、日期那一行、上面单独一行的「广州站」，写着哪座城市就是哪座。"""
    names = "|".join(CITIES)
    line = re.sub(r"@\S+|(?:来自|活跃[在于]|出身)[^\n,。]{0,8}|(?<=[^\s\d日号)\]】])[ \t]*[(【](?:%s)[)】]" % names, "", block.split("\n")[0])
    above = next((l for l in before[::-1] if not _DATE.search(l)), "")
    return find_city(hall := find_venue(block)) or (stage_at(hall) or (None, None))[1] or find_city(line) or (find_city(above) if _STOP.fullmatch(above) else None)


def _same_day(text: str, dates: list[tuple[int, dt.date]]) -> dict[int, str]:
    """一条帖子写了同一天的两场，各有「演出时间:」和单独一行的【演出名】。返回 {日期那行的位置: 演出名}，分不清就返回空。"""
    out: dict[int, str] = {}
    for p, _ in dates:
        start = text.rfind("\n", 0, p) + 1
        near = [l for l in text[:start].split("\n") if re.search(r"\w", l)][-3:]
        name = next((m[1] for l in near[::-1] if (m := re.fullmatch(r"\W*[【「『]([^】」』\n]{3,60})[】」』]\W*", l)) and not bad_title(m[1]) and not _COLUMN.search(m[1]) and not re.search(r"特典|[物贩]贩|贩售|注意|须知|抽奖|福利|购票|票务|阵容|合影", m[1])), None)
        name = name or next(iter(_said_names("\n".join(text[p:].split("\n")[1:3]))), None)  # 「📅日期:…」下面一行「🎫活动:某某 Fes」
        if re.search(r"时间|日期|date|[⏰🗓📅📆🕐-🕧]", text[start:p], re.I) and name and name not in out.values():
            out[start] = clean_title(name)
    return out


_DANCE = re.compile(r"宅舞|随舞|随机舞蹈|cos(?:play)?\s*(?:大赛|比赛|走秀)", re.I)
_LIVE = re.compile(r"地偶|偶像|演出|公演|出演|\blive\b", re.I)


_HALL = re.compile(r"^\W*([^\s:@]{0,5}[^\s:@入进开散退离登][场厅馆])\s*(票价|票务|时间|地点|阵容)?\s*:[ \t]*(.*)$")


def split_halls(text: str) -> list[tuple[str, str]]:
    """「聚8场: OPEN 14:15」「聚5场: OPEN 17:10」：一条帖子写了同一天几个场馆，各有各的时间、票价和阵容，拆成几份来读。"""
    lines = text.split("\n")
    marks = [_HALL.match(l) for l in lines]
    names = [n for n in dict.fromkeys(m[1] for m in marks if m) if sum(bool(m) and m[1] == n for m in marks) >= 2 and any(m and m[1] == n and re.search(_TIME, m[3]) for m in marks)]
    if len(names) < 2:
        return []
    out = []
    for n in names:
        no = lambda x: re.findall(r"(?<!\d)(\d{1,2})(?=\s*号?[场厅馆])", x)
        keep, now, rivals = [], None, {d for x in names if x != n for d in no(x)}
        for l, m in zip(lines, marks):
            if m and m[1] in names:
                now, l = m[1], (m[2] or "") + ":" * bool(m[2]) + m[3]
            elif re.match(r"\s*(?:[【#—]|[^\w\s@¥￥(（💰🎫🎟]{1,3}\s*(?:[^\W\d_]|$))", l) and "@" not in l[:4]:  # 换到下一栏了
                now = None
            if now in (None, n) and not (now is None and rivals & set(no(l)) and not set(no(n)) & set(no(l))):
                keep.append(l)
        out.append((n, "\n".join(keep)))
    return out


def _twin_halls(text: str, dates: list[tuple[int, dt.date]]) -> list[tuple[str, str]]:
    """「聚8会场 / 12.31 OPEN 14:15 / 📍…」「聚5会场 / 12.31 OPEN 17:10 / 📍…」：同一天两处各写一段，段落上面一行是哪个会场。拆成一处一份。"""
    lines, starts = text.split("\n"), []
    for p, _ in dates:
        i = text.count("\n", 0, p)
        if not re.search(r"(?:open|start|开场|开演|入场)\W{0,4}\d{1,2}:\d{2}", lines[i], re.I):
            continue
        if i and (m := re.fullmatch(r"\W*([^\s:@]{1,6}?)会?([场厅馆])\W*", lines[i - 1])):
            starts.append((i - 1, m[1] + m[2]))
        elif not starts and (x := next((j for j in range(i + 1, min(i + 4, len(lines))) if lines[j].strip()), None)) and find_venue(lines[x]):
            starts.append((i - 1, None))  # 头一处没有小标题，日期底下直接是地址，场地就写在上面：不算哪个会场
            first = x
    if len(starts) < 2 or len({n for _, n in starts}) < len(starts):
        return []
    ends = [next((j for j in range(i + 2 if n else first, len(lines)) if not lines[j].strip()), len(lines)) for i, n in starts]
    parts = ["\n".join(lines[i + 1:e]) for (i, _), e in zip(starts, ends)]
    if any(e > j for e, (j, _) in zip(ends, starts[1:])) or len({find_venue(x) for x in parts} - {None}) < len(parts):
        return []
    return [(n, "\n".join([*lines[:starts[0][0] + (not starts[0][1])], x, *lines[ends[-1]:]])) for (_, n), x in zip(starts, parts)]


def _year_slip(text: str, ref: dt.date) -> str | None:
    """年底把「2027年1月2日」顺手写成了「2026年1月2日」：整条只有这几个日期，都在一年前，换成明年就在眼前；写了星期几的，要对得上明年。"""
    hits = [(m, d) for m in _DATE.finditer(text) if m.group("y") and (d := _mk_date(m, ref)) and (ref - d).days > 250]
    if not hits or len({d for _, d in hits}) > 3 or re.search(r"去年|往期|回顾|返图|\brepo\b|年前|那年|当年|当时|总结|记录", text, re.I):
        return None
    for m, d in reversed(hits):
        try:
            then = d.replace(year=d.year + 1)
        except ValueError:
            return None
        week = re.match(r"\s*[(\[|·,]?\s*(?:周|星期)([一二三四五六日天])", text[m.end():])
        if not 0 <= (then - ref).days <= 100 or week and "一二三四五六日".index(week[1].replace("天", "日")) != then.weekday():
            return None
        text = text[:m.start("y")] + str(int(m["y"]) + 1) + text[m.end("y"):]
    return text


_WEEKLY = re.compile(r"[^\n:【「『《]{0,24}?(?:(?:20\d\d\s*[./年]\s*)?\d{1,2}\s*[./月][\d\s./月日号年&、\-~–—至到]*)?(?:活动|演出|行程|日程|公演)\W*(?:情报|安排|公告|预告|信息|资讯|一览)\W*")


_DRESS = re.compile(r"(?m)^[^\w\n]*(?:(?:演出|特典|出演|登台|当日|本场|本番|公式|舞台)[^\w\n]{0,3})*(?:服装|衣装|服饰|装备|dressing|live时间)[ \t]*[:∶|】]", re.I)
_ROLL = re.compile(r"(?m)^[^\w\n]*(?:本场)?(?:出席|参与|参演|出演|演出|登场|参加)(?:成员|队员|人员|武将)")
_SOON = re.compile(r"(?:场地|地点|时间)[^\n:]{0,6}(?:后续|稍后|另行|日后)(?:公开|公布|通知|官宣)")


def _on_day(text: str, label: str, d: dt.date) -> str:
    """「开票时间:」下面一天一行：「19日:2026/12/10 19:00」「20日:2026/12/11 19:00」；「特典时间:」下面「12.18 23:10-24:30」。"""
    head = re.search(rf"(?m)^[^\w\n]*(?:{label})(?:时间)?[^\w\n]*\n((?:[^\w\n]*(?:\d{{1,2}}[./月])?\d{{1,2}}[日号]?(?:\s*:|[ \t])[^\n]*\n?){{2,}})", text)
    m = head and re.search(rf"(?m)^[^\w\n]*(?:0?{d.month}[./月])?0?{d.day}[日号]?(?:\s*:|[ \t])(.*)$", head[1])
    return m[1] if m else ""


def _led(text: str, at: list[int]) -> list[tuple[int, str]]:
    """每一场都是「『演出名』」「地点:某某」「时间:日期…」这样排的：地点写在日期上面。返回每一场从哪儿开始、叫什么。"""
    spots = [m.start() for m in re.finditer(r"(?m)^[^\w\n]*(?:演出|活动)?(?:地点|地址|场地|会场)[ \t]*:[^\n]*\S", text)]
    if len(spots) != len(at) or any(not (at[i - 1] if i else -1) < s < p for i, (s, p) in enumerate(zip(spots, at))):
        return []
    out = []
    for i, s in enumerate(spots):
        up = text[text.find("\n", at[i - 1]) + 1 if i else 0:s]
        m = next(reversed([*re.finditer(r"(?m)^[^\w\n『《「【]*(?:『([^』]{3,90})』|《([^》]{3,80})》|「([^」]{3,80})」|【([^】]{3,80})】)[^\w『《「【]*$", up)]), None) or re.search(r"(?m)^([^\n]*\w[^\n]*)\s*\Z", up)
        if not m:
            return []
        out.append((s - len(up) + m.start(), re.sub(r"\s*[【】\n]+\s*", " ", next(filter(None, m.groups()))).strip()))
    return out


def _tail(blocks: list[str], days: list) -> str:
    """最后一天那段里，哪些是写给每一天的：前面几天都只有一行，下面的就全是共用的；前面几天各有几段，就数掉同样多的段落。"""
    rows = lambda b: [l for l in b.split("\n") if re.search(r"\w", l)]
    paras = lambda b: [p for p in re.split(r"\n(?:[^\w\n]*\n)+", b) if re.search(r"\w", p)]
    before, last = blocks[:-1], blocks[-1]
    if all(b == last or len(rows(b)) <= 1 for b in before):
        return last.partition("\n")[2]
    most = max(len(paras(b)) for b in before if b != last) if len({*days}) == len(days) else 1  # 同一天写了几栏的，一栏就是一段
    team = lambda l: (m := _LINEUP_HEAD.match(l)) and not re.search(r"\w", m["rest"] or m["rest2"] or m["rest3"] or "") and ":" in l
    if not any(team(l) for b in before for l in rows(b)) and (i := next((i for i, p in enumerate(paras(last)) if i and team(p.split("\n")[0])), 0)):
        most = min(most, i)  # 「出演团体:」另起一段，前面几天都没写过：是几天共用的名单
    rest = paras(last)[most:]
    n = max(len(rows(b)) for b in before)
    if not rest and len(rows(last)) > n and re.match(r"[^\w\n]*(?:演出|活动)?(?:地[点址]|场地|会场|票[价务]|入场方式)[^\w\n]*:", rows(last)[n]):  # 「7月13日 某市 甲」「7月14日 某市 乙」下面紧跟着「地点:…」
        rest = [rows(last)[n]]
    return last[last.find(rest[0]):] if rest else ""


def _day_cells(text: str, days: list[dt.date], ref: dt.date) -> list[str]:
    """「时间:8月2日 18:05 OPEN | 8月3日 12:55 OPEN」「入场:8月2日 预售68 | 8月3日 预售88」：几天写在一行里，用竖线隔开。拆成一天一份。"""
    rows, lines = {}, text.split("\n")
    for i, line in enumerate(lines):
        cells = re.split(r"\s*\|\s*", line)
        led = re.match(r"^[^\d|]{0,12}:\s*|^[^\w|]*", cells[0])[0]
        cells[0] = cells[0][len(led):]
        at = [m and _mk_date(m, ref) for m in map(_DATE.match, cells)]
        if len(cells) == len(days) and at == days:
            rows[i] = [led + c for c in cells]
        rest = [re.match(r"([^\d\n]{1,12}:\s*|[^\w\n]*)(\d{1,2})[日号]\s*:?\s*(?=[^\s\d])(.+)$", l) for l in lines[i:i + len(days)]]
        if len(days) > 1 and len(rest) == len(days) and all(rest) and ":" in rest[0][1] and not any(":" in x[1] for x in rest[1:]) and [int(x[2]) for x in rest] == [d.day for d in days]:  # 「场地:25日 甲馆」下面一行「26日 乙馆」
            rows.update({i + k: [rest[0][1] + x[3] if k == 0 else "" for x in rest] for k in range(len(days))})
    if not rows and len({n for l in lines if l.strip() and _SHOW_WORD.search(l) for n in re.findall(r"vol\.?\s*(\d+)", l, re.I)}) != len(days):
        return []
    split = bool(rows)
    for i, line in enumerate(lines):  # 「2025年8月2-3日 双日拼盘」
        if i not in rows and (m := _DATE.search(line)) and _mk_date(m, ref) == days[0] and [days[0], *_more_days(line, m.end(), days[0])] == days:
            end = m.end()
            while more := _MORE_DAYS.match(line, end):
                end = more.end()
            rows[i] = [f"{line[:m.start()]}{d.year}年{d.month}月{d.day}日{re.sub(r'^[日号]', '', line[end:])}" for d in days]
    vols = [i for i, l in enumerate(lines) if i not in rows and _SHOW_WORD.search(l) and re.search(r"vol\.?\s*\d", l, re.I) and not re.search(r"[抽转砖关赞]", l)][:len(days) + 1]
    if len(vols) == len(days) and vols[-1] - vols[0] == len(days) - 1:  # 紧挨着的几行各是一天的演出名
        rows = {i: [re.sub(r"\s*[双两三]日拼盘\S*", "", c) for c in r] for i, r in rows.items()}
        rows.update({i: [l if k == j else "" for j in range(len(days))] for k, i in enumerate(vols) for l in [lines[i]]})
    elif not split:
        return []
    return ["\n".join(rows[i][j] if i in rows else l for i, l in enumerate(lines)) for j in range(len(days))] if rows else []


_GOODS_NAME = re.compile(r"(?m)^\W*(?:购票|門票|门票|票务|售票)(?:方式|链接|通道|平台|入口)?\W*:\W*(?=[^\n]*[\u4e00-\u9fff]{2}·)(?![^\n]*网页链接)\S")  # 微博购的链接显示成商品名「北京·某某」


def _in_full(text: str, dates: list) -> str:
    """团体的「本周活动情报」里只写了一场、又像公告一样写全了的：给出演出名。标着「行程」的不算。"""
    if re.search("行程|日程|安排", next((l for l in text.split("\n") if re.search(r"\w", l)), "")) or not (find_venue(text) and re.search(r"\bopen\b[^\n]{0,12}\d:\d\d", text, re.I) and re.search(r"\bstart\b[^\n]{0,12}\d:\d\d", text, re.I)):
        return ""
    top = text.rfind("\n", 0, dates[0][0])
    above = next((l for l in reversed(text[:max(top, 0)].split("\n")) if re.search(r"\w", l)), "")
    name = clean_title(re.sub(r"^[^\w【「『《]+|[^\w】」』》~～]+$", "", above)) if above.strip() else ""
    return name if _SHOW_WORD.search(name) and not _SCHEDULE.search(name) and len(name) <= 40 else ""


_FRAME = re.compile(r"(?m)^([^\w\n【《「『\[]*?)([^\w\s\-~—–.·•*=_/|()（）:：,，。!！?？#@【】《》「」『』]\ufe0f?)[ \t]*((?=[^\n]*[^\W\d_])[^\n【】《》]{4,50}?)[ \t]*\2(\W*)$")


def _framed(text: str) -> str:
    """「✦ 场名 ✦」「✨ 场名 ✨」：左右一样的花边，跟【场名】一个意思。"""
    top = text.split("\n", 8)
    name = lambda s: _SHOW_WORD.search(s) and not re.search(r"解禁|公告|情报|安排|行程|通知|福利|歌单|总结|招募|定档|时间|地点|票|网页链接|签售|见面会", s)
    return "\n".join([_FRAME.sub(lambda m: f"{m[1]}【{m[3]}】{m[4]}" if name(m[3]) else m[0], l) for l in top[:8]] + top[8:])


_HER_PART = re.compile(r"(?:演出|出演|舞台|表演|登台|公演)(?:部分|环节)?(?P<why>[^\n]{0,24}?)取消|取消了?(?:本次|本场|此次|原定|今[日天晚])?的?(?:演出|表演|舞台|公演|登台)")
_HER_OWN = re.compile(r"(?:[_\-]*(?:official|官方|公式))?[\s」』】)]*(?:的|部分|方面|团体|今[日天晚]|明[日天晚]|当[日天晚]|本次|本场|此次|原定|将会?|会|已|也|都|均|全部|临时|突然|遗憾|不得不|只能|决定|[\s,，:])*", re.I)
_HER_WHY = re.compile(r"(?:因|由于)[^,，]*?(?:原因|缘故|不可抗力|不适|受伤|生病|冲突|变动|调整|故)")


def their_part(text: str, names: list[str], title: str = "") -> str:
    """「乙团的演出取消」「乙团因故取消演出」：不来的是阵容里的那一家，不是整场取消，改成「乙团无法出演」。名字写进演出名的（她自己的专场）照旧。"""
    for n in sorted({n for n in names if len(norm_name(n)) > 1 and norm_name(n) not in norm_name(title)}, key=len, reverse=True) if "取消" in text else ():
        for m in reversed(list(re.finditer(rf"(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])", text, re.I))):
            seg = re.match(r"[^\n。!！;；]{0,48}", text[m.end():])[0]
            if (q := _HER_PART.search(seg)) and all(_HER_OWN.fullmatch(_HER_WHY.sub("", x, count=1)) for x in (seg[:q.start()], q["why"] or "")):
                text = text[: m.end()] + "无法出演" + text[m.end() + q.end():]
    return text


_CLOCK = r"(?:[上中下]午|晚上?)?[ \t]*\d{1,2}(?::\d\d|[点时](?:半|\d{1,2}分?)?)"
_SAID_SO = re.compile(rf"(?<!原)(?:定于|将于|将在|计划于)[ \t]*(?P<day>(?:20\d\d[年./-])?\d{{1,2}}[月./-]\d{{1,2}}日?(?:\([^()\n]{{1,4}}\))?)[ \t]*(?P<start>{_CLOCK})?(?:[ \t]*[至到~-][ \t]*(?:当[日天])?[ \t]*(?P<end>{_CLOCK}))?"
                      r"[ \t]*[,，]?[ \t]*[于在](?P<place>[^\n,，。“”「」]{2,30}?)(?:举行|举办|开展|开催)(?P<what>[^\n“「『《\"【。]{0,12})[“「『《\"【](?P<name>[^\n“”「」『』《》\"【】]{2,40})[”」』》\"】]")


def _decided(text: str) -> str:
    """整条都是一句句的话：「定于2027年1月9日下午13点至当日18:00,于北京某某学校举行“某某off会”」。只留这一场的名字、日子、钟点和地方，下面报名的日子不算。"""
    if not (m := _SAID_SO.search(text)) or re.search(r"延期|改期|推迟|取消|无法如期", text):
        return ""
    clock = lambda x: re.sub(r"[点时](?=\d)", ":", re.sub(r"[点时]$", ":00", re.sub(r"[点时]半", ":30", x.rstrip("分")))) if x else ""
    what = re.search(r"(?i)(?:首[次场])?(?:专场|单独|主题)?(?:演出|公演|专场|派对|见面会|live)$", m["what"].strip())  # 「举办首次专场演出《星星与海》」
    return f"「{m['name'].strip()}」{what[0] if what else ''}\n日期:{m['day']}\n" + (f"时间:{clock(m['start'])}" + (f"-{clock(m['end'])}" if m["end"] else "") + "\n" if m["start"] else "") + f"地点:{m['place'].strip()}\n"


@in_time(list)
def parse_post(text: str, posted_at: dt.datetime, city_hint: str | None = None, links: list[str] | None = None,
               keep_schedule: bool = False, own: bool = False) -> list[dict]:
    """一条帖子 → 0..n 个场次。读不出场名的，再把花边里的字当场名试一回。"""
    found = _parse_post(text, posted_at, city_hint, links, keep_schedule, own)
    if own and len(found) > 1 and len(rows := re.findall(r"(?m)^[^\w\n]*(20\d\d)[./](\d{1,2})[./](\d{1,2})[ \t]+(\d{1,2}:\d\d)[ \t]*$", normalize(text))) > 1:  # 「2026.03.14 12:00」「2026.03.15 12:30」：一天一个开演时间
        starts = {f"{y}-{int(mo):02d}-{int(d):02d}": t.zfill(5) for y, mo, d, t in rows}
        found = [{**e, "start": starts[e["date"]]} if e["date"] in starts and not e["open"] else e for e in found]
    for e in found:
        if e["status"] == "cancelled" and len(e["lineup"]) > 1 and (hers := their_part(plain := normalize(text), e["lineup"], e["title"])) != plain and show_status(hers, e["title"]) != "cancelled":
            e["status"] = None
    if found or not own:
        return found
    if (framed := _framed(text := normalize(text))) != text and (found := _parse_post(framed, posted_at, city_hint, links, keep_schedule, own)):
        return found
    return _parse_post(said, posted_at, city_hint, links, keep_schedule, own) if (said := _decided(text)) else found


_LATER_ON = r"(?m)^[^\w\n]*(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?(?:[ \t]*[-~–—至到&][ \t]*(?:\d{1,2}[./月])?\d{1,2}日?)?[^\w\n]*的?(?:拼盘|演出|活动|场次)?(?:信息|情报|详情)(?:稍后|后续|之后|近日|随后|另行)(?:奉上|公布|公开|放出|解禁|发布)[^\w\n]*$"  # 「2026.09.26~09.27拼盘信息稍后奉上」
_SEASON = re.compile(r"(?m)^[^\w\n]*(?:本季|本月|后续|接下来的?)(?:日程|场次|排期)[^\w\n]*$")  # 「本季日程:」下面一行一个日子
_SPOT_ROW = r"(?m)^[^\w\n]*(?:演出|活动)?(?:地点|场地|会场)(?:[ \t]*:|[^\w\n]*$)"  # 「🏠地点:」；「🗺演出场地🗺」单独一行


def _by_place(m: re.Match) -> str:
    """「📍上海:@甲团」「📍西安:@乙团」：来的团按地方分着写，去掉前面的地名。"""
    row = rf"(?m)^([^\w\n]*)(?:{'|'.join(sorted(CITIES, key=len, reverse=True))}|泰国|日本|韩国|香港|澳门|台湾|海外)[ \t]*:[ \t]*(?=@)"
    return re.sub(row, r"\1", m[0]) if len(re.findall(row, m[0])) > 2 else m[0]


def _in_place(m: re.Match) -> str:
    """「2026.05.04 「某某」vol14.0 in 某地某馆」，一行就是一场。"""
    return f"时间:{m[1]}\n【{m[2].strip()}】\n" + (f"城市:{m[3].strip()[:2]}\n" if re.search(r"某处|待定|未定", m[3]) else f"地点:{m[3].strip()}\n")


def _short_fees(m: re.Match) -> str:
    """「预28.8💰」「现68.8💰」「V268💰」。"""
    return f"{m[1]}预售票:{m[2]}元\n现场票:{m[3]}元" + (f"\nVIP票:{m[4]}元" if m[4] else "")


def _hour_rows(m: re.Match) -> str:
    """「1030-1050甲团」「11:10-11:30 乙团」混着写的时间表：钟点都补上冒号，跟团名隔开。"""
    row = r"(?m)^([ \t]*)([01]\d|2[0-3]):?([0-5]\d)[ \t]*[-~–—][ \t]*([01]\d|2[0-3]):?([0-5]\d)[ \t]*(?=[^\W\d][^\n]*$)"
    return re.sub(row, r"\1\2:\3-\4:\5 ", m[0]) if len(re.findall(row, m[0])) > 3 else m[0]


def _season_rows(m: re.Match) -> str:
    """「📆:2026年10月22日」写全了这一场，末尾「本季日程:」又把「10月22日(四)」列了一遍：那一行去掉，免得这一场的时间、票价跟着后面的日子走。"""
    return "".join(l for l in m[0].splitlines(True) if not ((d := re.match(r"[^\w\n]*(\d{1,2})月(\d{1,2})日", l)) and re.search(rf"(?<!\d)0?{int(d[1])}月0?{int(d[2])}日", m.string[:m.start()])))


def _day_themes(m: re.Match) -> str:
    """「【某某Fes. 0912/0913】」下面「「0912·绽放·莫莫生日Special」」一天一个主题：写成「9月12日」「【某某Fes. 绽放·莫莫生日Special】」。"""
    head = re.match(r"[^\w\n]*【([^【】\n]{2,30}?)[ \t]*(?:0[1-9]|1[0-2])\d\d(?:\W(?:0[1-9]|1[0-2])\d\d)*】", m.string)
    return f"{m[1]}{m[2]}月{m[3]}日\n【{head[1] + ' ' if head else ''}{m[4]}】"


def _arrows(m: re.Match) -> str:
    """「⬆️上部入场时间」「⬆️上部开演时间」「⬇️下部入场时间」「⬇️下部开演时间」，票价另在下面按「上部」「下部」写：合成「上部」一段、「下部」一段。"""
    rest, out = m[5], []
    for part, door, start in (("上", m[1], m[2]), ("下", m[3], m[4])):
        row = rf"(?m)^[^\w\n]*{part}半?[部场][ \t]*:?[ \t]*((?:无料|免费)(?:入场|观演)?|[^\n:]{{0,4}}票[^\n]*\d[^\n]*)$\n?"
        out += [f"{part}部", f"OPEN {door} START {start}", *(x.strip() for x in re.findall(row, rest)), ""]
        rest = re.sub(row, "", rest)
    return "\n" + "\n".join(out) + rest


def _days_between(m: re.Match) -> str:
    """「@甲团 (10.2-3)」：2 日、3 日来。"""
    a, b = int(m[3]), int(m[4])
    return f"{m[1]}({'/'.join(f'{d}日' for d in range(a, b + 1))})" if 0 < b - a < 5 else m[0]


def _op(row: str) -> str:
    return re.sub(r"(?i)\bst(?:art)?[ \t]*(?=\d)", "START ", re.sub(r"(?i)\bop(?:en)?[ \t]*(?=\d)", "OPEN ", row))


def _two_named_days(m: re.Match) -> str:
    """开头「「甲 x 乙 Live」&「某某 Vol.14」情报公开!」，下面 DAY1、DAY2 各一段：第一个名字是第一天的。"""
    head = re.match(r"\s*[^\w\n「]*「([^「」\n]{4,60})」[ \t]*[&＆和][ \t]*「([^「」\n]{4,60})」[^\n]*\n", m[0])
    days = [*re.finditer(r"(?mi)^[^\w\n]*DAY[ \t]*([12])[^\w\n]*$", m[0])]
    if not head or [d[1] for d in days] != ["1", "2"] or not all(_SHOW_WORD.search(x) for x in head.groups()):
        return m[0]
    a, b = days
    return f"{m[0][:a.end()]}\n「{head[1].strip()}」{m[0][a.end():b.end()]}\n「{head[2].strip()}」{m[0][b.end():]}"


def _her_return(m: re.Match) -> str:
    """「某某检查点vol.10」下一行「莫莫&琉璃生日回」：名单里「@莫莫619生日sp加载中」「@琉璃Ruri_甲团」是这两位自己。"""
    row = re.search(r"(?m)^[^\w\n]*([^\s\d:@&,，。]{2,8})&([^\s\d:@&,，。]{2,8}?)(?:生日|生[诞誕])回[^\w\n]*$", m[0])
    return re.sub(rf"(?m)[ \t]*@(?:{'|'.join(map(re.escape, row.groups()))})[^\s@]*(?=[ \t]*(?:@|$))", "", m[0]) if row else m[0]


def _slogan_head(m: re.Match) -> str:
    """「【两日演出时间表今日发布|…】」「【某某先导宣传片正式发布】」：说的是又发了什么，演出名写在正文里「@ 某某 2026嘉年华(…)」。"""
    head = re.match(r"([^\w\n]*)【[^【】\n]*(?:发布|上线|公布|倒计时)[^【】\n]*】", m[0])
    name = head and not re.search("交通指南|接驳", head[0]) and re.search(r"(?m)(?:^|距离?|[^\w\n])(@ [^\W\d_][^\n@:,，。!！]{1,24}?(?:嘉年华|(?i:fes(?:tival)?|live|pop)|祭)(?:[ \t]*(?i:vol)\.?[ \t]*\d+)?(?:\([^()\n]{2,12}\))?)", m[0][head.end():])
    return f"{head[1]}【{name[1][1:].strip()}】{m[0][head.end():]}" if name else m[0]


def _bare_days(m: re.Match) -> str:
    """「派对时间:5月22日…5月23日」，名单里「@甲团 (23)」「@乙团 (22-23)」：只写了几号的，三位以上都这么标、又都是活动那几天，才算哪天来。"""
    days = {int(x) for x in re.findall(r"\d{1,2}月(\d{1,2})日|(?<![\d.])\d{1,2}[./](\d{1,2})(?![\d.])", m.string) for x in x if x}
    marks = re.findall(r"@[\w·\-]+[ \t]*\((\d{1,2})(?:[-~–](\d{1,2}))?\)", m.string)
    if len(marks) < 3 or not {int(x) for p in marks for x in p if x} <= days:
        return m[0]
    a, b = int(m[2]), int(m[3] or m[2])
    return f"{m[1].rstrip('-')} ({'/'.join(f'{d}日' for d in range(a, b + 1))}) "


def _day_places(m: re.Match) -> str:
    """「演出时间:」下面两行日期，「演出地址:」下面「Day1:某某(太古仓店)」「Day2:某某(中大店)」：各归各的那一天。"""
    days, spots = re.findall(_DAY_ROW, m[1]), re.findall(r"(?mi)^[^\w\n]*day[ \t]*\d[ \t]*[:|][ \t]*([^\n]+)$", m[3])
    if len(days) != len(spots):
        return m[0]
    return "".join(f"演出时间:{d.strip()}\n演出地址:{p.strip()}\n\n" for d, p in zip(days, spots))


_DAY_ROW = r"(?m)^[^\w\n]*(20\d\d[./年]\d{1,2}[./月]\d{1,2}[^\n]*)$"


def _two_parts(m: re.Match) -> str:
    """「✨【Part 01】某团周年」「✨【Part 02】地下偶像拼盘」：一天分两部，各有各的开场时间；下面「演出嘉宾团队」是两部一起的。"""
    one, two = (re.sub(r"(?m)^[^\w\n]*此?(?:部分|部|场)?[^\w\n]*无料入场[^\w\n]*$", "无料入场", m[k]).strip() for k in "ab")
    if "无料入场" not in two:  # 只有一部不收钱，另一部的票价没写：别让人以为整天都不收
        one = one.replace("无料入场", "")
    return f"\n上部\n{one}\n\n下部\n{two}\n"


def _day_columns(m: re.Match) -> str:
    """「DAY1:7月18日 OPEN …」「DAY2:7月19日 OPEN …」下面的场地、票价、名单又各自按日子分行：挪到那一天自己那行底下去。"""
    text = m[0]
    rows = [x for x in re.finditer(r"(?mi)^[^\w\n]*DAY[ \t]*(?P<n>\d)(?!\d)[^\n]*(?:open|start|入场|开场|开演|\d:\d\d)[^\n]*$", text)]
    if not 1 < len(rows) < 4 or [int(x["n"]) for x in rows] != [*range(1, len(rows) + 1)]:
        return text
    day = r"(?<![\d./])(?:20\d\d[./年-])?(\d{1,2})[./月](\d{1,2})日?(?![\d:])"
    days = [re.findall(day, x[0])[:1] for x in rows]
    if not all(days):  # 日子写在上面「日期:9月21日-9月22日」
        above = [*dict.fromkeys(re.findall(day, text[: rows[0].start()]))]
        if any(days) or len(above) != len(rows):
            return text
        days = [[d] for d in above]
    days, move = [(int(d[0][0]), int(d[0][1])) for d in days], [[] for _ in rows]
    lead = r"^[^\w\n]*(?:20\d\d[./年-])?(\d{1,2})[./月](\d{1,2})(?:日|(?![日\d]))(?![.]|:?[ \t]*\d{1,2}[:点])(?:[ \t]*\([周星期一二三四五六日天]+\))?[ \t]*:?[ \t]*"
    at = rows[-1].end()
    while head := re.compile(r"(?m)^[^\w\n]*(?:演出|活动|参演|出演)?(?P<k>地[点址]|场地|票[务价](?:信息)?|门票|嘉宾|阵容|团[体队]|名单)(?:名单|阵容|信息)*[^\w\n]*\n").search(text, at):
        at, stop, cells = head.end(), head.end(), []
        while row := re.compile(r"\s*?" + lead, re.M).match(text, stop):
            end = re.compile(r"\n[ \t]*(?:\n|\Z)|\Z|\n(?=" + lead[1:] + ")").search(text, row.end())
            cells.append(((int(row[1]), int(row[2])), text[row.end():end.start()].strip()))
            stop = end.end()
        if [d for d, _ in cells] != days or not all(c for _, c in cells):
            continue
        name = "地点" if head["k"][0] in "地场" else "票价" if "票" in head["k"] else "参演团体"
        for i, (_, c) in enumerate(cells):
            c = re.sub(r"^(?:网页链接|查看图片)[ \t]*\n?", "", c)
            move[i].append(f"{name}:" + (re.sub(r"\n[ \t]*(?=\()", "", c) if name == "地点" else "\n" + c))
        text = text[: head.start()] + "\n" + text[stop:]
        at = head.start()
    if not any(move):
        return text
    year = lambda i, x: x[0] if re.search(day, x[0]) else re.sub(r"(?i)(DAY[ \t]*\d)", lambda y: f"{y[1]}:{days[i][0]}月{days[i][1]}日", x[0], count=1)
    for i in range(len(rows) - 1, -1, -1):
        text = text[: rows[i].start()] + "\n".join([year(i, rows[i]), *move[i], ""]) + text[rows[i].end():]
    return text


_ZONED = r"(?m)^[^\w\n]*(前区|前排|优先|普通|后区|S*VIP|内场|外场)票?[^\w\n]*\n((?:[^\w\n]*(?:[单双两三四]日通?|通)票?(?:\([^()\n]*\))?[ \t]*:?[ \t]*[¥￥]?\d{2,4}[ \t]*元?[^\w\n]*(?:\n|\Z)){1,4})"  # 「🎫前区票」下面「三日通:698元」「单日:298元」，「🎫普通票」下面又是一组


def _own_slots(m: re.Match) -> str:
    """一周几场排在一起，每场都写着「演出时间:15:45-16:10」「特典时间:…」「参演成员:全员」：都是她们自己上台的时间，有一场长到一小时也是。"""
    text, slots = m[0], [(int(a) * 60 + int(b), int(c) * 60 + int(d)) for a, b, c, d in re.findall(r"(?m)^[^\w\n]*演出时间[ \t]*:[ \t]*(\d{1,2}):(\d\d)[ \t]*[-~–—][ \t]*(\d{1,2}):(\d\d)[^\w\n]*$", m[0])]
    if len(slots) < 2 or not 0 < min(b - a for a, b in slots) <= 45 < max(b - a for a, b in slots) <= 60 or min(len(re.findall(r, text)) for r in (r"(?m)^[^\w\n]*特典时间[ \t]*:", r"(?m)^[^\w\n]*(?:参演|出席)成员[ \t]*:")) < len(slots):
        return text
    return re.sub(r"(?m)^([^\w\n]*演出)时间([ \t]*:[ \t]*(\d{1,2}):(\d\d)[ \t]*[-~–—][ \t]*(\d{1,2}):(\d\d)[^\w\n]*)$", lambda x: x[1] + x[2] if (int(x[5]) - int(x[3])) * 60 + int(x[6]) - int(x[4]) > 45 else x[0], text)


def _fancy(name: str, account: str) -> bool:
    """「CutieA❤bc」是不是「CutieAobc_official」：爱心的位置是一个元音，别的字母最多错一个。"""
    a = re.sub(r"[^\w❤♥♡❥]", "", name).lower()
    b = account.lower()[:len(a)]
    return len(a) == len(b) and all(y in "aeiou" for x, y in zip(a, b) if x in "❤♥♡❥") and sum(x != y for x, y in zip(a, b) if x not in "❤♥♡❥") < 2


def _over_now(m: re.Match) -> str:
    """「某某Festival.VOL7⏎顺利结束!」下面只写着「下次战斗:⏎2026.1月2-3❓ 昆明」：这一场演完了，下一场还只有日子，没有名字、场地、时间。"""
    done = re.search(r"(?m)^[^\w\n]*(?:顺利|圆满)(?:结束|落幕|收官)[^\w\n]*$", m[0])
    then = done and re.search(r"(?m)^[^\n:]{0,6}下[次回一][^\n:\d]{0,10}:?[^\w\n]*$", m[0][done.end():])
    if not then or _DATE.search(m[0][:done.start()]):
        return m[0]
    under = m[0][done.end() + then.end():]
    return m[0] if any(len(l.strip()) > 30 or re.search(r"[@「『【]|:[^\w\n]*\w", l) for l in under.split("\n")) else m[0][:done.end()]


def _pair_below(m: re.Match) -> str:
    """「某某定期公演VOL.6」下一行「甲团 X 乙团」：没有另写名单，就是这两家；至少有一家是认得的团。"""
    if re.search(r"(?:参演|出演|演出)(?:团体|阵容|名单|嘉宾)|阵容[ \t]*:", m.string) or not any(norm_name(x) in _homes() for x in (m[2], m[3])):
        return m[0]
    return f"{m[1]}参演团体:{m[2].strip()} / {m[3].strip()}\n\n"


def _first_hall(m: re.Match) -> str:
    """「开场时间:」下面「13:15 某某剧场(一号馆)」「14:00 某某剧场(二号馆)」：两个馆一张票，按先开的算。"""
    first = min((t for t in re.findall(r"(?<![\d:])\d{1,2}:\d\d", m[2])), key=lambda t: t.zfill(5))
    return f"{m[1]}{first}\n"


def _two_floors(m: re.Match) -> str:
    """「📍某某 1号馆」「OPEN 11:40 START 12:00」「📍某某 2号馆」「OPEN 10:40 START 11:00」：时间按先开的算，票名写着是哪个馆的。"""
    if m["a"] != m["b"]:
        return m[0]
    first = min((x for x in (m["t1"], m["t2"])), key=lambda x: re.search(r"\d{1,2}:\d\d", x)[0].zfill(5))
    return f"{m['a'].rstrip()}\n{first}\n"


_OWN_WORDS = [(re.compile(a), b) for a, b in (
    (r"(?s)\A.*\Z", _over_now),
    (rf"(?m)^[^\w\n]*📍[ \t]*(?:({'|'.join(CITIES)})市?[ \t]*[·•・|][ \t]*|(?=[【「《『]))([^\n:]{{4,48}}?)[ \t]*(?:网页链接)?[ \t]*\n(?=(?:[^\n]+\n){{1,8}}?[^\w\n]*(?:演出|活动)?(?:地点|地址|场地)[ \t]*:[ \t]*\S)", lambda m: f"{m[1] or ''}\n活动名称:{m[2].strip('【】「」《》『』 ')}\n"),  # 「📍武汉· 某某Live Vol.15」隔几行「演出地点:武汉市某某路…」：图钉后面的是活动名
    (r"(?m)^(?P<a>[^\w\n]*[^\n:]{4,40}?)[一二12]号[馆厅](?:[ \t]*\n)+(?P<t1>[^\n]*(?i:open)[^\n]*\d{1,2}:\d\d[^\n]*)(?:[ \t]*\n)+(?P<b>[^\w\n]*[^\n:]{4,40}?)[一二12]号[馆厅](?:[ \t]*\n)+(?P<t2>[^\n]*(?i:open)[^\n]*\d{1,2}:\d\d[^\n]*)\n", _two_floors),
    (r"(?m)^[^\w\n]*特别企划[ \t]*:[^\n]*环节[^\w\n]*$", ""),  # 「▫️ 特别企划:48G SP 专属环节」
    (r"(?m)^[^\w\n]*(?:入场|进场|检票)时间[^\w\n]*\n((?:[^\w\n]*\d{1,2}[月./]\d{1,2}日?[ \t]*\d{1,2}:\d\d[^\w\n]*(?:\n|$)){2,5})", lambda m: re.sub(r"(?m)(\d{1,2}:\d\d)[^\w\n]*$", r"入场\1", m[1])),  # 「⏰入场时间⏰」下面「8月8日13:30」「8月9日13:45」
    (r"(?s)\A([^\w\n]*(?:20\d\d[年./-])?\d{1,2}[月./]\d{1,2}日?)[ \t]*(\d{1,2}:\d\d)[ \t]*[,，][^\n\d]{2,24}(?=\n)(?=.*地[点址][ \t]*:)(?!.*(?:开演|开场|(?i:start)|演出时间))(.*?)(\d{1,2}:\d\d)[ \t]*(入场|进场|检票)", lambda m: f"{m[1]}{m[3]}{m[4]}{m[5]} {m[2]}开演" if m[4].zfill(5) < m[2].zfill(5) else m[0]),  # 第一行「9月26日 12:35,某某LIVE」，下面「12:15 入场」
    (r"(?m)^([^\w\n]*[^\n\d:/¥￥]{0,8}票)[ \t]*/[ \t]*(\d{2,4})元(?=\W|$)", r"\1:\2元"),  # 「普通票/58元(普通入场)」
    (r"(?m)^([^\w\n]*)直售[ \t]*:?[ \t]*(\d{2,3})(?=[ \t]*(?:\(|元|$))元?", r"\1普通票:\2元"),  # 「直售38(赠酒水券*1)」
    (r"\A[^\w\n]*(?:生日|生[诞誕])?(?i:live)[ \t]*[&+/、和][ \t]*周边(?:情报|信息)[^\w\n]*\n(?=(?:[^\n]*\n){0,2}?[^\n]*生[诞誕]祭)", ""),  # 「|生日LIVE & 周边情报|」下面「莫莫·2026生誕祭」
    (r"(?m)^([^\w\n]*(?:开场|入场|开演|检票)时间[ \t]*:)[^\w\n]*\n((?:[^\w\n]*\d{1,2}:\d\d[ \t]+[^\n\d:]{2,14}\([一二三四\d]号[馆厅]\)[^\w\n]*(?:\n|$)){2,4})", _first_hall),
    (r"(?m)^([^\w\n]*)(\d{1,2})\.(\d{1,2})-(\d{1,2})[ \t]*\|[ \t]*([^\n|:]*(?i:live|fes|偶像|idol|vol)[^\n|:]*?)[ \t]*$", r"【\5】\n演出时间:\2月\3日-\2月\4日"),  # 「6.27-28|某某偶像日&某某IDOL LIVE」
    (r"(?m)^([^\w\n]*)(\d{1,2})\.(\d{1,2})日(?=[^\W\d][^\n]*(?:一起|和你|与你|相约|见面))", r"\1\2月\3日"),  # 「8.9日某某工厂与@某某bar 一起…」
    (r"(?m)^([^\w\n]*)[前后]场(?:参与|参演|出演)?(?:嘉宾|团体|阵容)(?:[ \t]*\([^()\n]{0,12}\))?[ \t]*:", r"\1参演团体:"),  # 「前场参与嘉宾(按首字母顺序):甲 / 乙」
    (r"(?m)^([^\w\n]*)(?:出演|参演)者?[ \t]*[|:][ \t]*(@[\w·\-]{2,24})[ \t]*全员[^\w\n]*$", r"\1参演团体:\2"),  # 「出演者|@甲团_Official 全员」
    (r"(?m)^([^\w\n]*)(\d{2,4})[ \t]*(S*VIP|[一普]通?般?票?)[ \t]*[|:][ \t]*(?=\S)", r"\1\3票:\2元 "),  # 「268 VIP|优先入场 + 首场限定T恤」
    (r"(?mi)\A([^\n]*(?:vol\.?[ \t]*\d+|公演|live|fes)[^\n]*\n)[ \t]*([^\n:@,，。|]{2,20}?)[ \t]+[x×✕][ \t]+([^\n:@,，。|]{2,20}?)[ \t]*\n", _pair_below),
    (r"(?m)^([^\w\n]*\d{1,2}[./月]\d{1,2}日?[ \t]*(?:in|@)[ \t]*[^\s@:][^\n@:]{2,24})\n(?=(?:[ \t]*@[\w·\-]{2,24}[ \t]*(?:\n|$)){2})", r"\1\n参演团体:\n"),  # 「7.26 in 某某幻界」下面一行一个 @
    (r"(?m)^([^\w\n]*)普通入场[ \t]*[|:][ \t]*(?:无料|免费)[^\w\n]*$", r"\1普通票:无料"),
    (r"以[「『]([^「」『』\n]{2,20})[」』]为(?=名|题|主题)", r"以\1为"),  # 「以「NEXUS」为名,连接声音…」：说的是名字的来历
    (r"(?m)^([^\w\n]*(?:入场|进场|检票|开场)[ \t]*:[ \t]*)((?:20\d\d[./年-])?\d{1,2}[./月-]\d{1,2}日?)[ \t]+(\d{1,2}:\d\d)[ \t]*/[ \t]*(?=(?:开演|开场)[ \t]*:?[ \t]*\d{1,2}:\d\d)", r"演出日期:\2\n\1\3 / "),  # 「🕰入场:2026年6月6日 19:15/开演:19:30」
    (r"(?ms)\A[^\w\n]*【[^】\n]{2,16}】[^\w\n]*\n((?:[^\n]*\n){0,2}?)([^\n:@「『【]{2,20}(?:拼|拼盘|公演))[ \t]*\n(?:[^\w\n]*[「『]([^「」『』\n]{2,20})[」』][^\w\n]*\n)?[ \t]*[暨及]([^\n:@,，。]{2,24}(?:生日|生[诞誕]|周年|毕业)[^\n:@,，。]{0,6})[ \t]*$", lambda m: f"【{m[2].strip()}{'「' + m[3].strip() + '」' if m[3] else ' '}暨{m[4].strip()}】\n{m[1]}"),  # 「【宣喽宣喽】」下面「某某周常拼」「『某某之夜』」「暨莫莫生日拼盘」
    (r"(?m)^([^\w\n]*(?:演出|活动)地[址点][^\w\n]*\n)[ \t]*([^\n:@()]{6,40}(?:层|楼|号|室|\d[fF]|[bB]\d))[ \t]*\n[ \t]*([^\n:@,，。()]{2,16}(?i:live[ \t]?house|剧场|space|空间))[ \t]*$", r"\1\3(\2)"),  # 「演出地址」下面一行地址，再下面一行是馆名
    (r"(?m)^([^\w\n]*)「([^「」\n]{6,40}?)[ \t]*\n[ \t]*([^「」\n]*(?:生[诞誕]|生日|周年)[^「」\n]{0,40}?)[ \t]*」", r"\1「\2 \3」"),  # 「某某番外篇其一 Anisong⏎時雨生誕祭 - Birthday Special -」
    (r"(?m)^[^\w\n]*([^\n:,，。@]{2,16}?[一二三四五六七八九十\d]+周年[ \t]*(?i:one[ -]?man|专场)(?:[ \t]*(?i:live))?)[^\w\n]*\n(?:[ \t]*\n)*[^\w\n]*([A-Za-z][A-Za-z ]{4,30}[A-Za-z])[^\w\n]*$", r"【\1「\2」】"),  # 「💥 甲团三周年ONE MAN LIVE 💥」下面「❤️‍🔥 FIZZING CHAPTERS ❤️‍🔥」
    (r"(?s)(VIP)权益包[ \t]*:?[ \t]*\n[^\w\n]*(?:售价|价格)[ \t]*:?[ \t]*(\d{2,4})[ \t]*元(?=.*权益包(?:已)?(?:包)?含入场)", r"\1票:\2元"),  # 「👑VIP权益包:⏎💰售价520元」「VIP权益包含入场资格」
    (r"(?s)\A[^\w\n]*([^\W\d_][^\n:,，。「」@#]{1,14}?)[^\w\n]*\n[^\w\n]*「[ \t]*([^」\n]{1,16}?)[ \t]*」[^\w\n]*\n[^\w\n]*(20\d\d\.\d{1,2}\.\d{1,2})(?!\d)[^\n]*\n(?=.*生日)(?=.*(?:演出|活动|详细)(?:情报|信息|详情)[^\n]{0,4}敬请期待)", lambda m: f"【{m[1]}生诞祭「{re.sub(chr(32), '', m[2])}」】\n{m[3]}\n"),  # 「🦋 莫莫 🦋⏎「破 茧」⏎2027.01.09 SAT…抽生日主题切1张…更多演出情报,敬请期待」
    (r"(?s)\A(?=.*(?:感谢|谢谢)[^\n]*(?:陪伴|到来|支持|一年|大家)).*?\n[^\w\n]*(?:セトリ|(?i:set[ -]?list)|歌单)[^\w\n]*\n(?:[^\n]*\n)?(?:[ \t]*\d{1,2}\.[^\n]+\n){5}.*\Z", ""),  # 演完以后的感谢和歌单
    (r"(?m)^[^\w\n]*(?:セトリ|(?i:set[ -]?list)|(?:演出|表演|今日|本场)?(?:歌单|曲目))[^\w\n]*\n(?:(?![^\n]*:|[^\n]*(?<!\d)(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])(?!\d))[^\n]*\S[^\n]*(?:\n|\Z))+", "\n"),  # 「🎵 SET LIST:⏎歌一/歌二/歌三」：歌名不是团名
    (r"\A([^\w\n|]*(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?)[ \t]*\|[ \t]*([^\s|:@][^\n|:@]{2,40}?)[ \t]*\|[^\w\n|]*\n", r"\1\n【\2】\n"),  # 「☠️12.19|某某IDOL 宁波|☠️」
    (r"\A\s*([\u2600-\u27bf\U0001F300-\U0001FAFF])\ufe0f?[ \t]*((?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?)[ \t]+(?:([^\W\d]{2,4})[ \t]*\|[ \t]*)?([^\s|:@【「『《#][^\n|:@【「『《,，。!]{4,40}?)[ \t]*\1\ufe0f?[ \t]*\n(?P<bar>[^\w\n]*[—–─━-]{4,}[^\w\n]*\n)?", lambda m: f"{m[2]} {m[3] or ''}\n【{m[4]}】\n" if (m[3] in CITIES if m[3] else m["bar"]) else m[0]),  # 「💫11.14 某某公园一场不寒冷的雨💫」「☠️12.19 宁波|某某音乐节☠️」
    (r"(?m)^[^\w\n]*(?i:time)[ \t]*[|:][ \t]*(\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d)[ \t]*\([ \t]*(\d{1,2}:\d\d)[ \t]*(?:开始演出|演出开始|开演)[ \t]*\)", r"演出时间:\1\n开演时间:\2"),  # 「TIME|13:00-13:15 (12:30开始演出)」：前面是这个团上台，括号里才是开演
    (r"(?s)\A.*\Z", _own_slots),
    (r"(?m)^([^\w\n]*20\d\d\.\d{1,2}\.\d{1,2})[ \t]+(?i:at|in)[ \t]+([^\s@:][^\n@:]{0,18}(?:剧场|剧院|馆|中心|空间|(?i:live[ ]?house)))[ \t]*$(?![\s\S]*(?:地[点址]|会[场場]|场[地所]|📍|🏠|📌))", r"\1\n地点:\2"),  # 「2026.12.30 at 某某剧场」
    (r"(?m)^[^\w\n]*(?:[^\n]{0,4}第[一二三四五1-5][弾弹][^\w\n]*)?(?:演出|出演|参演)阵容发表[^\w\n]*$", "参演团体:"),  # 「🔥 第三弾演出阵容发表 🔥」
    (r"(?m)^[^\w\n]*([A-Z][A-Za-z\d .'&\-]{5,40}?)[ \t]*\n[^\w\n]*([A-Z][A-Za-z\d .'&\-]{5,40}?)[ \t]*\n[^\w\n]*(20\d\d\.\d{1,2}\.\d{1,2})[^\w\n]*\n[^\w\n]*([^\n:@]{0,12}\d号馆[^\n:@]{0,12}|[^\n:@]{2,20}(?i:live[ ]?house)[^\n:@]{0,8})[ \t]*$", r"【\1 \2】\n日期:\3\n地点:\4"),  # 「🎸名字」「🎶几周年」「📅2026.12.06」「🔥某某1号馆&2号馆」一行一样
    (r"(?m)^[^\w\n]*(?:秀动|大麦|猫眼|票星球|纷玩岛|微博购)(?i:app)?[ \t]*:[ \t]*(?=(?:20\d\d[年./])?\d{1,2}[月./]\d{1,2}日?[ \t]*(?:\([^()\n]*\))?[ \t]*\d{1,2}:\d\d[^\w\n]*(?:$|\())", "开票时间:"),  # 「开票时间:」下一行「秀动:2026年9月29日 19:00」
    (r"(?m)^[^\w\n]*((?:@[^\s@]+[ \t]*){2,})[两二三四五六七八九十2-9]团[^\n]{0,14}(?:披露|同台|共演|集结|参演|出演)[^\w\n]*$", r"参演团体:\1"),  # 「💥@甲团 @乙团 @丙团 三团全新衣装初披露!」
    (r"(?m)^[^\w\n]*(\d{1,2}月\d{1,2}日)[ \t]*(\d{1,2}:\d\d)[,，][ \t]*[^\n,，。!]{2,16}\n[^\w\n]*([^\n,，。!:]{4,30}?)[ \t]*(?:正式|盛大|即将|隆重)*(?:拉开帷幕|开幕|启幕|登场|开演|举行)[^\w\n]*$", r"【\3】\n\1 \2开演"),  # 「8月16日 12:30,某某LIVE」下一行「某某联合生日SP 正式拉开帷幕!」
    (r"(?m)^([①-⑳][^\w\n]*(?:20)?\d\d\.\d{1,2}\.\d{1,2})[^\w\n]*\n[^\w\n]*((?:[^\n:@【】]|::){6,58}?)(?:[ \t]*(?i:with[ \t]+band)[^\n]*)?[ \t]*\n(?=网页链接)", r"\1\n【\2】\n"),  # 「④🌀26.10.06🌀」下一行名字，再下一行链接
    (r"(?m)^[^\w\n]*\d{1,2}组[^\n:]{0,24}\n((?:[^\n:|]{1,24}(?:\|[^\n:|]{1,24}){2,}(?:\n|\Z)){1,4})", lambda m: "参演团体:" + re.sub(r"\s*(?:\||\n)\s*", "/", re.sub(r"[.…]{2,}", "", m[1]).strip()) + "\n\n"),  # 「12组偶像接力演出」下面「甲团|乙团|丙团」
    (r"(?m)^([^\w\n]*\d{1,2}[月.]\d{1,2}日?[ \t]*「[^「」\n]{4,40})\n[ \t]*([^「」\n]{2,40}」)", r"\1 \2"),  # 「10.18 「某某 IDOL LIVE.29」换了行「莫莫生日SP」」
    (r"(?m)^[^\w\n]*(?:[^\n\d:,，。]{2,8}[&×+])?[ \t]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*【([^】\n]+)】[ \t]*([^\n:,，。]{1,12}生[日诞][^\W\d_]{0,4})[^\w\n]*$", r"\1.\2\n【\3 \4】"),  # 「茶会&1005【某某的下午茶】莫莫生日sp」
    (r"(?m)^[^\w\n]*([^\n:,，。]{4,20}(?:首场|专场|特别场|回归场))(?:的?(?:资讯|情报|信息))[ \t]*:[ \t]*$", r"【\1】"),  # 「某某短暂复活首场资讯:」
    (r"(?m)^[^\w\n]*【(?:活动|演出)情报】[^\n]*\n(?=[^\n@:]{4,40}20\d{6}[^\n@:\d]{0,8}\n)", ""),  # 「【活动情报】中秋特别场!」下一行才是名字「某某偶像日20260925」
    (r"(?m)^[^\n]*特典会?(?:指名)?入场[券票][ \t]*:?[ \t]*[¥￥]?\d{2,4}元?[^\n]*$", ""),  # 「特典会指名入场券98元」：看演出不要钱
    (r"(?m)^([^\w\n]*(?:活动|演出|特典会?)开始)[ \t]+:?[ \t]*(?=\d{1,2}:\d\d)", r"\1:"),
    (r"(?m)^[^\w\n]*(?:本周|本次|本场|这周|今日)(?:我们)?(?:邀请|迎来)了?(?:一位|两位|几位)?(?:飞行|支援)(?:成员|嘉宾)[^\n@:]{0,14}$", ""),  # 「本周邀请了飞行成员( ´ ▽ ` )ﾉ」
    (r"(?m)^([^\w\n]*(?:演出|活动|场次)(?:名称?)?[ \t]*:[ \t]*)待(?:宣发?|开票)[ \t]*$", r"\1待公布"),
    (rf"(?s)\A(?!.*(?:地[ \t]*[点址]|场地|会场|场馆|[📍📌]))(.*?\n[^\w\n]*[^\w\s][^\w\n]*)((?:[\u4e00-\u9fff]{{2,3}}省)?(?:{'|'.join(CITIES)})市[\u4e00-\u9fff]{{1,4}}[区县][^\n:@¥￥]{{3,50}}?)[^\w)\n]*(?=\n)", r"\1地点:\2"),  # 「🪬某市某区 某某 负一楼舞台」
    (rf"(?s)\A(?!.*(?:地[ \t]*[点址]|场地|会场|场馆|[📍📌]))(.*?\n)[^\w\n]*[^\w\s][^\w\n]*([^\s:,，。@()【】「」『』#]{{2,16}})[ \t]*\n[ \t]*((?:[\u4e00-\u9fff]{{2,3}}省)?(?:{'|'.join(CITIES)})市[^\n:@()]{{4,50}}?)(?:[ \t]*网页链接)?[ \t]*(?=\n)", r"\1地点:\2(\3)"),  # 「✟某某厂」下一行「某市某区某路13号」
    (r"(?m)^([^\n]*预售[券票]?[ \t]*:?[ \t]*[¥￥][ \t]*\d{2,4}[^\n\d]*\n[ \t]*[一二三]楼[\u4e00-\u9fff]{2,4}[位区])[ \t]*(?=[¥￥][ \t]*\d{2,4})", r"\1票:"),  # 「预售 ¥99(一楼站区)」下一行「二楼观演位 ¥129(含座位)」
    (r"(?m)(?<=[/、,，])([ \t]*)嘉宾[ \t]*(?=[^\s:/、@])", r"\1"),  # 「参演团体:甲团 /嘉宾莫莫-乙团」
    (r"\A[^\w\n]*(20\d\d\.\d{1,2}\.(?:3[01]|[12]\d|0?[1-9]))[ \t]*([^\W\d][^\n:@【】]{2,30}?)[^\w\n]*\n[^\w\n]*([^\s:@,，。/、]{1,12}[ \t]*生日[ \t]*(?i:sp))[ \t]*拼盘[^\w\n]*(?=\n)", r"【\2】\n\1\n\3"),  # 「▪️2026.9.12某某MOTO vol.7▪️」下一行「🩻莫莫 生日SP拼盘🩻」
    (r"(?m)^([^\w\n]*)【(将[于在][^】\n]*(?:售票|预售|开票))】", r"\1\2"),  # 「【将于11月4-5日漫展开启线下售票】」不是演出名
    (r"(?m)((?:\d{1,2}月\d{1,2}日[、,，与和及]*){2,})的([^\n,，。]{4,30}?)(?:的)?相关活动[ \t]*[,，]?[ \t]*$", r"\1「\2」"),  # 「12月6日、7日与8日的某某Fes vol 8.0相关活动,」
    (r"\A([^\w\n「]*)「([^」\n]{3,30})」[ \t]*[&×✕✖+][ \t]*「([^」\n]{3,30})」([^\w\n]*\n)", r"\1【\2 & \3】\4"),  # 「甲之夜·其四」&「乙之夜·第二层」：两个名字合办一场
    (r"\A([^\w\n]*)([A-Z][A-Z ]{2,20})「([^」\n]{2,20})」([^\w\n]*\n)", r"\1【\2「\3」】\4"),  # 🔥ALPHA「某某之夜」🔥
    (r"(?m)^[^\n@]*地下偶像[^\n@]*‖[^\n@]*$|^[^\w\n]*为(?:你|您|大家)带来[^\n@]{2,24}$", ""),  # 「地下偶像‖人气美少女‖…」「为你带来纯粹的…体验」：招呼的话
    (r"(?m)^([^\w\n]*(?:出演|参演|演出)(?:阵容|团体|嘉宾)[ \t]*:[ \t]*)([^\s&:/、|,@]{2,20})[ \t]*&[ \t]*([^\s&:/、|,@]{2,20})[ \t]*$", r"\1\2/\3"),  # 「出演阵容:甲团&某某乐队」：两家
    (r"(?m)^([^\w\n@]*[^\s@()]{2,20}[ \t]*\((?:限定|联合|特别)(?:团|组合|企划)\)[ \t]*@[^\s@]+)(?:[ \t]+@[^\s@]+)+[ \t]*$", r"\1"),  # 「甲团(限定团)@甲团 @莫莫 @琉璃」：后面 @ 的是她们的人
    (r"(?mi)^([^\w\n]*day[ \t]*\d[^\n]*\n)?[^\n]{0,20}(?:嘉宾|团体)?[^\s,，。]{2,20}仅(?:参加|参与|出席)[平终終]特[^\n]{0,8}时间[^\n]*$", r"\1"),  # 「嘉宾某某仅参加平特,时间13:00-15:00」：那是她一家的
    (r"(?mi)^([^\w\n]*(?:(?:活动|演出|场次)(?:名称|名)?[ \t]*:[ \t]*)?)[^\n:]{2,30}[ \t]presents?[^\w\n]*\n+(?=[^\w\n]*[^\W\d_][^\n:@]{3,40}$)[^\w\n]*", r"\1"),  # 「活动:甲企划×乙事务所 Present」，下一行「🎇某某Fes🎇」才是名字
    (rf"(?m)^[^\w\n]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*\|[ \t]*([^\W\d][^\n|:@「『【]{{3,30}}?)[ \t]+(?:{'|'.join(CITIES)})站?[^\w\n]*$(?:(?:\n[^\n:,，。]{{0,30}})?\n[^\w\n]*([^\n:,，。@]{{2,24}}(?i:vol)\.?[ \t]*\d+[^\n:,，。@]{{0,20}}))?", lambda m: f"{m[1]}月{m[2]}日\n【{m[3]}{' ' + m[4].strip() if m[4] else ''}】"),  # 「1114|某某魔法仪式 长沙」，下面一行「某某偶像日vol.25 莫莫生日SP」
    (r"(?m)^[^\w\n~]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*\|[ \t]*~[ \t]*([^~\n]{2,24}?)[ \t]*~[ \t]*([^\n|:@~]{2,24}?[ \t]+[xX×&][ \t]+[^\n|:@~]{2,24}?)[ \t]*(?:[双兩两三]团)?(?:演出|公演|专场)?[^\w\n]*$", r"\1月\2日\n【~\3~ \4】"),  # 「1024|~某某~ 甲团 x 乙团 双团演出」
    (r"(?m)^([^\w\n]*)(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*\|[^\w\n]*[「『【]([^」』】\n]{3,30})[」』】]([^\n]*)$", r"\1\2月\3日【\4】\n\5"),  # 「1122|「某某Fes 08」地下偶像拼盘」
    (r"(?m)^([^\w\n]+)(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]?([\u4e00-\u9fff]{2,8}(?:派对|祭|公演|之夜|夜|七夕)(?:[ \t]*[~·&][ \t]*[^\W\d][^\n:@,，。~]{0,10}(?:生日|生[诞誕]|毕业)[ \t]*(?i:sp))?)[^\w\n]*$", r"\2月\3日\n演出名称:\4"),  # 「🍖🍖1127感恩派对🍗🍗」「🥮0925 某某之夜~莫莫生日sp🌕」
    (rf"(?m)^[^\w\n]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*\|[ \t]*[^\w\s「『【]+[ \t]*([^\W\d][^\n|:@「『【]{{3,30}}?(?i:vol)\.?[ \t]*\d+)[^\w\n]*(?:({'|'.join(CITIES)})站?)?[^\w\n]*$", lambda m: f"{m[1]}月{m[2]}日\n【{m[3]}】\n" + (f"城市:{m[4]}\n" if m[4] else "")),  # 「1028|🔧某某协定Vol.02🔧 某地站」
    (r"(?m)^([^\w\n]*)(?:游园会|园游会)(?=时间[ \t]*:)", r"\1特典会"),
    (r"(?m)^([^\w\n]*)派对(?=(?:时间|地点|嘉宾)[ \t]*:)", r"\1演出"),
    (r"(?m)^[^\w\n]*活动时间[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d[^\w\n]*\n([^\w\n]*)舞台演出[^\w\n]*(?=\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d)", r"\1演出时间:"),  # 「活动时间 12:00-19:00」下一行「舞台演出 ~14:00-16:30」
    (r"(?s)\A([^\w\n]*#?([^#\n]{2,20}?(?:[Ll]ive[Hh]ouse|LIVEHOUSE|剧场|空间))演出预告#.*?)[ \t]+[\u4e00-\u9fff]{2,4}·\2[^\w\n]*\Z", r"\1\n地点:\2"),  # 「#某某livehouse演出预告#」，最后的定位也是它
    (r"(?s)\A(?!.*(?:出演|参演|演出|出席|登场|嘉宾|参与)(?:团体|阵容|团队|嘉宾|名单|组合|成员|偶像))(.*?\n)((?:[^\n:@/#|【】「」]{2,24}(?:/[^\n:@/#|【】「」]{2,24}){2,}\n){2,}(?:[^\n:@/#|【】「」]{2,24}/[^\n:@/#|【】「」]{2,24}\n)?)", r"\1\n出演阵容:\n\2\n"),  # 没有标签，一行四个团、写了几行
    (r"(?m)^[^\w\n]*(?:参演|出演|演出)(?:阵容|团体|名单)(?:现已|已经?|正式|全员?)*(?:公开|揭晓|解禁|发布)[^\w\n]*$(?=(?:\n[^\n@]*){0,3}\n[^\w\n]*@)", "参演团体:"),  # 「参演阵容现已公开!!🔥」下面 @ 了一串
    (r"(?i)(@[\w·\-]+)[ \t]+band[ \t]*set\b", r"\1"),  # 「@甲团_official Band Set🎸」
    (r"\((?:由于|因为?)?[^()\n]{0,6}原因,[^()\n]*特典时间[^()\n]*\)", ""),  # 「(行程原因,莫莫7月5日特典时间为:18:10 - 19:40)」
    (r"\A([^\w\n]*)(?:[A-Za-z\d]+_(?i:official))?(?=[\u4e00-\u9fff])([^\n【】]{6,80}?)[ \t]*【[一二三四终]宣[^】\n]*】[ \t]*(?=\n)", r"\1【\2】"),  # 「Jia_Official某地某某 FES VOL.6◈琉璃生日sp 【二宣更新了时间表】」
    (r"(?m)^([^\w\n]*@[^\s【】]+)[ \t]*【新披露】[ \t]*$", r"\1"),
    (r"(?s)\A.*\Z", _by_place),
    (r"(?m)^([^\n]*(?:拼盘|公演|阵容)[^\n]{0,8}(?:官宣|公开|解禁)[^\w\n]*\n)[^\w\n]*([^\s|:@][^\n|:@]{1,24}(?:\|[^\n|:@]{2,24}){3,})[ \t]*$", lambda m: f"{m[1]}参演团体:{m[2].replace('|', ' / ')}\n演出内容:"),  # 「全员拼盘公演官宣」下一行「甲团|乙团|丙团|丁团」
    (r"(?m)(预售[券票][^\d\n]{0,6}(\d{2,4})[ \t]*(?:HKD|元)?[ \t]*/[ \t]*(?:当日|现场)[券票]?)[ \t]*[✙+➕][ \t]*(\d{2,4})(?!\d)", lambda m: f"{m[1]} {int(m[2]) + int(m[3])}"),  # 「一般预售券 - 300HKD / 当日券 ✙100HKD」
    (r"(?s)\A(.*?(?:最新|近期)(?:活动|演出)(?:预定|预告|安排)[ \t]*:.*?)\n[^\w\n]*(?:往期|过往)(?:活动|演出)[ \t]*:.*\Z", r"\1"),  # 「最新活动预定:」列完了，下面是「往期活动:」
    (r"(?m)^[^\w\n]*(20\d\d[./]\d{1,2}[./]\d{1,2})[ \t]*([^\n]{0,24}「[^」\n]+」[^\n]{0,16}?)[ \t]*(?<![A-Za-z])in[ \t]+([\u4e00-\u9fff][^\n]{2,40}?)[ \t]*$", _in_place),
    (r"(?m)^[^\w\n]*【[^\w\n]*@[^】\n]*(?:情报|信息|详情)(?:更新|公开|解禁)[^】\n]*】[^\w\n]*$", ""),  # 「【❗️💙@莫莫-甲团 2026生日特别LIVE情报更新💙❗️】」：下面才是演出名
    (r"(?m)^([^\w\n]*)([A-Z][A-Z ]{5,30}?)[ \t]*\n[ \t]*&[ \t]*\n[^\w\n]*([^\n:@]{4,40}?(?i:special|live|birthday)[^\n:@]*?)[^\w\n]*$", r"\1【\2 & \3】"),  # 「ALPHA GAME」「&」「📡莫莫 Birthday Special🛸」一个名字写成三行
    (r"(?s)(20\d\d[./]\d{1,2}[./]\d{1,2})[ \t]+START[ \t]*0?0:00(?=[ \t]*\n.*?OPEN[ \t]*0?0:\d\d[ \t]*[/|]?[ \t]*START[ \t]*0?[01]:\d\d)", r"\1"),  # 「2026.08.16 START 0:00」下面写明「OPEN 0:45 START 1:00」
    (r"(?mi)^([^\w\n]*)ADV[ \t]*:?[ \t]*([¥￥$]?\d{2,4}(?!\d)[^\n:]*\n[^\w\n]*)DOOR[ \t]*:?[ \t]*(?=[¥￥$]?\d{2,4}(?![\d:]))", r"\1预售票:\2现场票:"),  # 「ADV:58元」下一行「DOOR:68元」
    (r"(?m)^([^\w\n]*)预[ \t]*(\d{2,4}(?:\.\d{1,2})?)[ \t]*(?:💰|元|r)?[^\w\n]*\n[^\w\n]*现[ \t]*(\d{2,4}(?:\.\d{1,2})?)[ \t]*(?:💰|元|r)?[^\w\n]*(?:\n[^\w\n]*V(?:IP)?[ \t]*(\d{2,4}(?:\.\d{1,2})?)[ \t]*(?:💰|元|r)?[^\w\n]*)?$", _short_fees),
    (r"(?s)\A.*\Z", _hour_rows),
    (r"(?si)\n[^\w\n]*【part[ \t]*0?1】[^\n]*\n(?P<a>(?:(?!\n[ \t]*\n).)*?开演(?:(?!\n[ \t]*\n).)*)\n[ \t]*\n[^\w\n]*【part[ \t]*0?2】[^\n]*\n(?P<b>(?:(?!\n[ \t]*\n).)*?开演(?:(?!\n[ \t]*\n).)*)", _two_parts),
    (r"(?m)^[^\w\n]*上半场[ \t]*:[ \t]*无料(?:入场)?[^\w\n]*\n[^\w\n]*下半场[ \t]*:?[ \t]*\n((?:[^\w\n]*[\u4e00-\u9fff]{1,5}票[^\n]*\n?)+)", r"上部(无料)\n\n下部\n\1"),  # 「·上半场:无料入场」「·下半场:」下面是票价
    (r"(?m)^([^\w\n]*)白场开演时间[ \t]*:[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*晚场开演时间[ \t]*:[ \t]*(\d{1,2}:\d\d)", r"\1日场开演:\2\n夜场开演:\3"),
    (r"\A([^\w\n]*【)@[ \t]*([^@】\n]{4,40}?)[ \t]*[一两三四]日[^】\n]{0,12}(?:时间表|开票预告|阵容公开)!?】", r"\1\2】"),  # 「【@ 某某 POP Vol.2 三日POP 舞台演出时间表】」
    (r"(?m)^[^\w\n]*【[^】\n]{0,10}开演时间安排】[ \t]*$", ""),
    (r"(?m)^([^\w\n]*)设有[ \t]*:[^\w\n]*\n(?=[^\w\n]*[^\s:@]{1,14}(?:生日|生[诞誕]|毕业)[ \t]*(?i:sp))", r"\1本场设有:"),  # 「设有:🎂」下一行「莫莫生日sp」
    (r"(?m)^[^\w\n]*[『「【]?(?:高校|大学|ACG)?乐队[』」】]?[ \t]*\n(?:[^\w\n]*[^\s@:『「【][^\n:@『「【]{0,24}\n)+[^\w\n]*[『「【](?:地下偶像|地偶)[』」】][ \t]*$\n?", ""),  # 「『高校乐队』」下面三支，「『地偶』」下面才是团
    (r"(?m)^[^\w\n]*待(?:披露|公布|解禁)[^\w\n]*[?？]{2,}[^\w\n]*$", ""),  # 「■待披露???」
    (r"(?m)^([^\w\n]*)权益包[ \t]*:?[ \t]*\n[^\w\n]*(\d{2,3})[ \t]*:[ \t]*入场[^\n]*$", r"\1票价:\2元"),  # 「🎫权益包:」下一行「💰48:入场(附赠三寸一张)」
    (r"(?m)(?<=\n)([^\w\n]*@[A-Za-z]{4,16})(?:偶像)事务所[ \t]*(?=\n[^\w\n]*@)", r"\1"),  # 一串 @ 里的「@ALPHA偶像事务所」：团的账号就叫这个
    (r"(?m)(?<!\d)(\d{1,2}:\d\d)[ \t]*\(入场\)[ \t]*/[ \t]*(\d{1,2}:\d\d)[ \t]*\([^()\n]{0,8}开演\)", r"入场:\1 / 开演:\2"),  # 「11:30(入场) / 11:50(某某台开演)」
    (r"(?m)^([^\w\n]*)早鸟[ \t]*[\u4e00-\u9fff]{2,4}券(\d{2,4})元[ \t]*/[ \t]*现场[ \t]*[\u4e00-\u9fff]{2,4}券(\d{2,4})元", r"\1早鸟票:\2元 / 现场票:\3元"),  # 「早鸟 未雨券127元 / 现场 现世券147元」
    (r"(?m)((?:^[^\w\n]*@[^\s@]+[ \t]*\n){3,})([^\W\d_][^\s:@#/]{3,20})[ \t]*\n(?=\s*\(?(?:以上)?排名不分先后)", r"\1@\2\n"),  # 名单最后一家没有 @
    (r"(?m)^([^\w\n]*)限定体制[ \t]*:[ \t]*(?=\S)", r"\1"),
    (r"(?m)^([^\w\n]*(?:演出)?地[点址][ \t]*:[ \t]*)([^\n]{4,40}?号[\w\-]{0,12})[ \t]*\n[ \t]*([^\n:@,，。]{2,14}(?i:live[ \t]*(?:bar|house)?|剧场|酒吧)[^\n:@,，。]{0,10})$", r"\1\3(\2)"),  # 「📍地点:某某道46号增1号」下一行才是店名
    (r"(?m)^([^\w\n]*@[^\s()]+)[ \t]*\([^()\n]{1,8}乐队\)[ \t]*$", r"\1"),  # 「@某某 (金属核乐队)」
    (r"\A([^\w\n]*)([\u4e00-\u9fff])[ \t]([\u4e00-\u9fff])[^\w\n]*\n[^\w\n]*([^\n:@]{2,20}(?:生[诞誕日]祭?))[^\w\n]*(?=\n)", r"\1【\2\3 \4】"),  # 「———朝 雪———」下一行「🩵莫莫&琉璃 2026生诞祭🧡」
    (r"\A[^\w\n]*(?:\n[^\w\n]*)*([A-Za-z][A-Za-z\d ]{1,20}?)[ \t]+(?i:presents)[^\w\n]*\n(?:[^\w\n]*\n)*[ \t]*((?i:vol)\.?[ \t]*\d[\d.]*)[ \t]*\n(?:[ \t]*([^\W\d_][^\n:@]{2,30}?)[ \t]*\n)?", lambda m: f"【{m[1]} {m[2]}{' ' + m[3] if m[3] else ''}】\n"),  # 「✦ JIA PRESENTS ✦」「VOL.17」「莫莫Momo 2026生日SP」一行一样
    (r"(?m)^([^\w\n]*)(时|地|场)[ \t]+(间|址|点)(?=[ \t]*:?[ \t]*$)", r"\1\2\3"),  # 「◉地 址:」
    (r"\A([^\w\n]*)【(?![^【】\n]*(?:活动|演出|公演|地下|地偶|偶像日|无料|免费|速[览递报]|回顾|预告|情报|公开|解禁|官宣|[一二三终]宣|票|时间|阵容|抽|福利|通知|公告))([^【】\d\n]{2,8})】[ \t]*([\w][^\n【】]{1,20}?(?i:vol)\.?[ \t]*\d[^\n【】]*)(?=\n)", r"\1【\2 \3】"),  # 「【某某社】某某的回响Vol.14/Vol.15-莫莫生日SP」
    (r"(?m)([\u4e00-\u9fff]{3,10})@\1((?i:live[ \t]*house|live|剧场))?[ \t]*。?[ \t]*$", r"\1\2"),  # 「负一楼某某骑士@某某骑士Livehouse 。」
    (r"(?m)^([^\w\n]*[仅只]限?[ \t]*\d{1,2})日?[ \t]*(?:参演|出演|出席|限定)(?:团[体队]|嘉宾|阵容)[ \t]*:", r"\1日:"),  # 「仅22参演团体:@甲团 、@乙团」
    (r"(?s)\A.*\Z", _day_columns),
    (r"\A([^\n]{2,20}?)[ \t]*[×xX✖✕&][ \t]*@\S+[ \t]*\n[ \t]*([^\w\s]{2,8})([^\n:@]{2,20}?)\2[ \t]*\n(?:[^\w\n]*([^\n:@]{1,16}(?:生日|生[诞誕]|毕业)(?:祭|会|(?i:sp))?)[^\w\n]*\n)?", lambda m: f"【{m[3].strip()}{' ' + m[4] if m[4] else ''}】\n{m[1]}\n"),  # 「甲制作 × @甲团」「🌊🌊某某降临🌊🌊」「~莫莫生诞祭~」
    (r"(?m)^([ \t]*(?:出席)?)(?:参演|出演)(成员[ \t]*:[ \t]*)(?=@)", r"出席\2"),
    (r"(?m)^([^\w\n]*(?:20\d\d年[ \t]*)?\d{1,2}月\d{1,2}日(?:\([^()\n]*\))?)[ \t]*\n[^\w\n]*(?:20\d\d年[ \t]*)?(\d{1,2}月\d{1,2}日(?:\([^()\n]*\))?)[ \t]*\n(?=[^\w\n]*(?i:open|入场|开场)[^\n]*(?i:start|开演))", r"\1、\2\n"),  # 两个日子各占一行，下面「OPEN 13:00|START 14:00」是两天一样的
    (r"(?m)^([ \t]*)[「\[]([^「」\[\]\n]{2,20})[」\]][ \t]*(?=@\S+[ \t]*$)", r"\1\2 "),  # 「[甲团]@甲团-公式」「「乙团」 @乙团_official」
    (r"(?m)^[^\w\n]*[A-Za-z]{0,4}指路[ \t]*:[ \t]*$(?=(?:\n[^\n@:]{2,24}@\S+[ \t]*){3})", "参演团体:"),
    (r"[ \t]*[|/][ \t]*([二三四]人同行)(?:特惠|优惠)?([票券])[ \t]*:?[ \t]*(?=[¥￥]?[ \t]*\d)|(?<![|/ \t])([二三四]人同行)(?:特惠|优惠)([票券])", lambda m: f"\n{m[1]}{m[2]}:" if m[1] else f"{m[3]}{m[4]}"),  # 「现场票¥88 | 三人同行特惠票¥168」
    (r"(?m)^[^\w\n]*由@\S+(?:[ \t]*[与和及&、×][ \t]*@\S+)+[ \t]*(?:联合|共同)(?:主办|举办|主催)的[ \t]*([^\n]{4,30}?)[ \t]*(?:盛大|正式|即将)?(?:开催|开幕|举行|来袭)?[^\w\n]*$", r"【\1】"),  # 「由@甲 与@乙 联合主办的某某Fes!Vol.03 in 某地 盛大开催」
    (r"\A[^\W\d][^\n#:]{1,20}#[^#\n]{2,20}#[ \t]*\n(?=[^\w\n]*[^\n#]*(?i:one[ -]?man|two[ -]?man|live|fes|vol\.?[ \t]*\d|生[诞誕]祭))", ""),  # 「AlphaRecord#甲团#」下一行才是「🎇未来 -甲团毕业ONEMAN!」
    (r"(?m)^([^\w\n]*【票[务价](?:信息)?】[ \t]*)(\d{2,3}(?:\.\d)?)(?=[ \t]*\((?:含|附))", r"\1票价:\2元"),  # 「【票务信息】29.9(含1d)」
    (r"(?mi)^([^\w\n]*)add(?:ress)?[ \t]*[|:][ \t]*(?=\S)", r"\1地点:"),  # 「❀ ADD | 某地 某某剧场」
    (r"(?s)(?<=\w)[🚏🏠🏟]\ufe0f?(?=[\u4e00-\u9fff]{2,4}[^\w\n]*\n.*?\n[^\w\n]*(?:演出)?地点[ \t]*:)", ""),  # 「莫莫 雨季🚏站台」是企划名，下面另写着「地点:」
    (rf"(?m)^([^\n]{{0,30}}?)(@\S+)[ \t]*[与和&×xX][ \t]*(@\S+)[ \t]*(?:首次|第[一二三]次|再次)?(?i:2|two)[ \t]*-?(?i:man)(?:共演|对[邦盘]|公演)?[ \t]*[,，][ \t]*就?在(20\d\d年\d{{1,2}}月\d{{1,2}}日)[,，][ \t]*((?:{'|'.join(CITIES)})市[^\n,，。@:]{{4,50}}?)[ \t]*[。.]?[ \t]*$", r"\1\n\4\n地点:\5\n参演团体:\2 \3\n"),  # 「来自某地的@甲团 与@乙团 首次2man共演,就在2026年9月25日,某市某路35号 某某 stage。」
    (r"(?m)^([^\w\n]*(?:参演|出演|演出)(?:团体|阵容|嘉宾|名单)[ \t]*(?:\([^()\n]*\))?[ \t]*:?[ \t]*\n)((?:[^\w\n]*[^\s@:|/][^\n@:|/]{0,24}?[ \t]+\d{1,2}:\d\d[ \t]*(?:\n|\Z)){3,})", lambda m: m[1] + re.sub(r"(?m)[ \t]+\d{1,2}:\d\d[ \t]*$", "", m[2])),  # 「参演团体(按出场顺序):」下面一行「甲团 19:00」
    (r"(?m)^([^\w\n]*(?:网页链接|购票链接|链接)?在?评论区?[^\w\n]*|[^\w\n]*[🔗🎫][^\w\n]*(?:在?评论区?|见评论?)[^\w\n]*)(\d{1,2}[./月]\d{1,2}日?[ \t]*\d{1,2}:\d\d)[ \t]*开(?=[^\w\n]*$)", r"\1\n\2开票\n"),  # 「(🔗在评论区↓ 12.11 12:00开 )」
    (r"(?s)\A(?!.*(?:参演|出演|演出|嘉宾|登场)(?:团体|阵容|团队|名单|[ \t]*:))([^\w\n]*「[^」\n]+」[^\n@]*(?i:vol)\.?[ \t]*\d+[ \t]*\n)([^\s@:|/×][^\n@:|/×]{1,20}?)[ \t]+[xX×][ \t]+([^\s@:|/×][^\n@:|/×]{1,20}?)[ \t]*(?=\n)", r"\1参演团体:\2/\3\n"),  # 「「某某」定期公演VOL.5」下一行「甲团 X 乙团」
    (r"(?m)^([^\w\n]*)([^\s@:|/]*[A-Za-z][❤♥♡❥]\ufe0f?[A-Za-z]+)[^\w\n@]*(?=@(\w+))", lambda m: m[1] if _fancy(m[2], m[3]) else m[0]),  # 「CutieA❤bc!!! @CutieAobc_official」：爱心顶替了一个字母，名字看账号
    (r"(?m)^[^\w\n]*[^\n]*(?:骰子|掷出|转盘|扭蛋)[^\n]*\n(?:(?![^\n]*(?:演出|活动)(?:时间|地点|日期))[^\n]*\n){1,16}?[^\n]*(?:中奖|奖[券票品])[^\n]*$", ""),  # 「“骰子返场”」「掷出2个及以上1或6:」「11.15某某活动门票 x1」…「注:中奖票不允许倒卖」
    (r"(?m)^[^\w\n]*乐队场[^\w\n]*\n(?:[^\n]*\S[^\n]*\n){1,16}\s*[^\w\n]*(?:地下)?(?:偶像|地偶)场[^\w\n]*\n", "参演团体:\n"),  # 「乐队场」下面几支，「偶像场」下面才是团
    (r"(?m)^[^\w\n]*乐队场[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d[^\w\n]*\n([^\w\n]*)(?:地下)?(?:偶像|地偶)场[ \t]*:?[ \t]*(?=\d{1,2}:\d\d[ \t]*[-~–—])", r"\1演出时间:"),
    (r"\A[^\n:@【「『]{6,30}[,，][ \t]*(\d{1,2}[./]\d{1,2})[ \t]*([\u4e00-\u9fff]{2,8}(?:偶活|拼盘|偶像日))(?:来袭)?[^\w\n]*(?=\n)", r"\1\n【\2】"),  # 「上周没爽到的必须得在这周爽到,10.31某某城偶活来袭!!」
    (r"(?m)^([^\w\n]*)入场[ \t]*:[ \t]*1[ \t]*[dD](?:rink)?[ \t]*\((\d{2,3})[ \t]*(?:r|R|元)\)[ \t]*$", r"\1票价:\2元(含1D)"),  # 「入场:1Drink(38r)」
    (r"(?m)^([^\w\n]*(?:10|[1-9]))(?=[^\W\d][^\s@]{1,20}@\S+[ \t]*\n[^\w\n]*\d{1,2}\.)", r"\1."),  # 「5.甲团@甲团」「6乙团@乙团」「7.丙团@丙团」
    (r"(?m)^[^\w\n]*(\d{1,2})\.(\d{1,2})((?:地下)?(?:偶像|地偶)(?:演出|拼盘|活动))[^\w\n]*(?:\([^()\n]*\))?[^\w\n]*\n(?=[^\w\n]*(?:地[点址]|时间)[ \t]*:)", r"\1月\2日\n演出名称:\3\n"),  # 「9.12地下偶像演出(…)」下一行「地点:」
    (r"(?m)^[^\w\n]*演出为?非盈利(?:性质)?[ \t]*(?=[^\n]*(?i:free|免费|无料))", ""),  # 「🎭演出为非盈利性质 观演Free🎭」
    (r"(?ms)^[^\w\n]*上半?[部场][ \t]*入场(?:时间)?[ \t]*:[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*上半?[部场][ \t]*开[演场](?:时间)?[ \t]*:[ \t]*(\d{1,2}:\d\d)[^\w]*\n[^\w\n]*下半?[部场][ \t]*入场(?:时间)?[ \t]*:[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*下半?[部场][ \t]*开[演场](?:时间)?[ \t]*:[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n(.*)\Z", _arrows),
    (r"(@[^\s@()]+(?:[ \t]*\([\u4e00-\u9fff]{2,4}\))?[ \t]*)\((0?[1-9]|1[0-2])[./](\d{1,2})[ \t]*[-~–—][ \t]*(?:\2[./])?(\d{1,2})日?\)", _days_between),
    (r"(?m)^[^\w\n]*(?:本季|本月|后续|接下来的?)(?:日程|场次|排期)[^\w\n]*\n(?:[^\w\n]*\d{1,2}月\d{1,2}日[^\w\n]*(?:\([^()\n]{1,4}\))?[^\w\n]*(?:\n|\Z)){2,}", _season_rows),
    (r"(?<![\d:])(\d{1,2}):[ \t]([0-5]\d)(?=[ \t]*(?:开[演场始]|入场))", r"\1:\2"),  # 「18:50入场/19: 10开演」
    (r"(?m)^((?:[^\w\n]*(?:演出|活动)?(?:时间|日期)[ \t]*:[ \t]*(?:20\d\d年)?\d{1,2}月\d{1,2}[日号][^\n]*\n[^\w\n]*(?i:open|入场)[^\n]*\n){2,})(?=[^\w\n]*(?:演出|活动)?(?:地[点址]|场地)[ \t]*:)", r"\1\n"),  # 两天各写各的时间，挨着写的「地点:」是两天一起的
    (r"(?m)^([^\w\n🎫]*)🎫\ufe0f?[ \t]*[:|]?[ \t]*(\d{2,3})[ \t]*(?:💰|💴|🧧)\ufe0f?[ \t]*(?=\(|[^\w\n]*$)", r"\1🎫门票:\2元"),  # 「🎫:68💰」
    (r"(?m)^([^\w\n「]*)「[ \t]*(0[1-9]|1[0-2])([0-2]\d|3[01])(?:[ \t]*[·・|][ \t]*|[ \t]+)([^「」\n]{2,60})」[^\w\n]*$", _day_themes),  # 「♥️「0912·绽放·某某生日Special」」
    (r"(?m)^([^\w\n]*【[^【】\n]{3,40}?)[ \t]*新(情报(?:公开|解禁)[^【】\n]{0,4}】)", r"\1 \2"),  # 「【某某Rock新情报公开!】」
    (r"(?mi)^([^\w\n]*)live[ \t]*:[ \t]*(?=[^\n:]{0,30}(?:live ?house|剧场|剧院|唐人馆|(?:空间|中心|馆|店)[^\w\n]*$))", r"\1地点:"),  # 「🦖LIVE:某某LIVEHOUSE科学城店」
    (r"(?m)^([^\w\n]*(?:活动|演出|公演)名?称?[ \t]*:[ \t]*[「『【《][^」』】》\n]{4,60}[」』】》][^\w\n]*\n)\s*\n(?=[^\w\n]*(?:演出|活动)?日期[ \t]*:)", r"\1"),  # 「活动:「某某 Vol.1」」空一行才是「日期:5月23日」
    (r"(?m)(@[^\s@()]+)[ \t]*(?:\([\u4e00-\u9fff]{2,4}\))?[ \t]*【(?:0?[1-9]|1[0-2])[./](\d{1,2})】", r"\1 (\2日)"),  # 「@甲团 (成都) 【05.16】」
    (r"(?m)(@[^\s@()]+)(?:[ \t]*\([\u4e00-\u9fff]{2,4}\)|[ \t]+[\u4e00-\u9fff]{1,2}周年[ \t]*(?i:sp)?)?[ \t]*\((?:0?[1-9]|1[0-2])[./](\d{1,2})\)[ \t]*$", r"\1 (\2日)"),  # 「@甲团_official (5.23)」「@乙团_official 两周年sp(5.23)」：只来这一天
    (r"(@[\w·\-]+)[ \t]*\((\d{1,2})(?:[-~–](\d{1,2}))?\)", _bare_days),
    (r"(?ms)^[^\w\n]*(?:演出|活动)?(?:时间|日期)[ \t]*:[ \t]*\n((?:[^\w\n]*20\d\d[./年]\d{1,2}[./月]\d{1,2}[^\n]*\n){2,})(\s*)[^\w\n]*(?:演出|活动)?(?:地[点址]|场地)[ \t]*:[ \t]*\n((?:[^\w\n]*(?i:day)[ \t]*\d[ \t]*[:|][^\n]+(?:\n|\Z)){2,})", _day_places),
    (r"(?m)^[^\w\n]*(?:冷餐会|茶话会|庆功宴|聚餐)(?:时间|地[点址])[ \t]*:[^\n]*$", ""),  # 「冷餐会地点:…屋顶花园」：不是演出的地方
    (r"(?m)^([^\w\n]*)晚[ \t]+场(?=[ \t])", r"\1晚场"),
    (r"(?ms)^[^\w\n]*前半场[^\n]*(?i:anikura|随舞|宅舞)[^\n]*\n.*?(?=^[^\w\n]*后半场[^\n]*(?i:live|演出))", ""),  # 「前半场|无料入场Anikura」「后半场|无料Live演出」：上台的是后半场
    (r"(?ms)(?<=\n)[^\w\n]*延期[^\w\n]*\n[^\w\n]*[^\n]{0,12}待定[^\w\n]*\n.*\Z", ""),  # 一帖写了两场，后面那场「🗓️延期 📍上海·待定」
    (r"(?mi)^[^\w\n]*关注[ \t]*@[^\n]*(?:第一时间|获取|了解)[^\n]*$", ""),  # 「👉 关注 @某某,第一时间获取阵容更新和观演攻略」
    (r"(?mi)^[^\w\n]*(?:(?:特邀|本场)?主持人?|(?:现场[ \t]*)?(?:staff|工作人员))[^\w\n]*\n[^\n]*$", ""),  # 「⭐ 特邀主持」下一行是名字
    (r"(?mi)^([^\w\n]*[📍🏠🏟]\ufe0f?[^\n]{2,30}\n)([^\n:,，。@【「『]{3,40}(?:one|two)[ \t]?man(?:[ \t]*live)?[^\w\n]*\n)", r"\2\1"),  # 「📍上海·某某广场」下面才是「甲团户外mini ONEMAN LIVE」
    (r"(?m)^([^\w\n]*(?:出席|参演|演出|出演)(?:团体|团队|阵容))[及&和](?:出场|演出|上场)顺序[ \t]*:", r"\1:"),  # 「出席团体及出场顺序:甲团/乙团」
    (r"(?m)^[^\n]{0,24}(?:使用期限|使用有效期|有效期限?)[ \t]*[:为至][^\n]*$", ""),  # 「特典券使用期限:11月11日 至 1月24日」
    (r"(?m)(入场|开场|开演|演出)时间[⏰🕐-🕧🔔]\ufe0f?[ \t]*(?=\d{1,2}:\d\d)", r"\1时间:"),  # 「⏰入场时间⏰12:00」
    (r"(?m)(入场时间:\d{1,2}:\d\d)[ \t]*(?:地偶|偶像)?(演出时间)[ \t]*:?[ \t]*(?=\d{1,2}:\d\d)", r"\1\n\2:"),
    (r"(?m)(?<=\d)((?:元|r)?[ \t]*[/|、,，]?[ \t]*[双两二三四五六]人)[ \t]*:?[ \t]*(?=[¥￥][ \t]*\d)", lambda m: m[1] + "票:" if re.search("预售|早鸟|现场|当日", m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()]) else m[0]),  # 「【门票】预售￥58 现场￥68 三人￥168」
    (r"(?m)^([^\w\n]*[双两三四五六]人)🎫\ufe0f?[ \t]*:[ \t]*(?=\d)", r"\1票:"),  # 「三人🎫:240」
    (r"(?m)^([^\w\n🎫]*)🎫\ufe0f?[ \t]*[\u4e00-\u9fff]{2,8}1[dD](?:rink)?[ \t]*(\d{2,3})[ \t]*元[^\w\n]*$", r"\1🎫门票:\2元(含1D)"),  # 「🎫饮品自选1D 68元」
    (r"(?m)^([^\w\n]*[\u4e00-\u9fff]{1,6}票)[ \t]*:[ \t]*([^\n\d¥￥:]{2,40}?)[ \t]*[¥￥][ \t]*(\d{2,4})[^\w\n]*$", r"\1:\3元(\2)"),  # 「优先票:优先入场+ 头饰 ¥98」
    (r"(?m)^[^\w\n]*(?:\d[^\w\s:]{1,3})?[^\n:¥￥💰]{2,24}?((?:特别|优先|限定)票)[^\w\n:]*:[ \t]*💰[ \t]*(\d{2,4})[^\w\n]*$", r"\1:\2元"),  # 「2️⃣甲团特别票✨:💰88」
    (r"(?m)^([^\w\n]*)(预售|现场|当日)票?[ \t]*:?[ \t]*\n[^\w\n]*[¥￥](\d+)[ \t]*\((?i:day)[ \t]*1\)[ \t]*\n[^\w\n]*[¥￥](\d+)[ \t]*\((?i:day)[ \t]*2\)[ \t]*$", r"\1DAY1\2票:¥\3\n\1DAY2\2票:¥\4"),
    (r"(?m)^[^\w\n]*(?:票价|门票|票务)[ \t]*:?[ \t]*\n?[^\w\n]*(?:无料|免费)[ \t]*[+＋][ \t]*1[dD](?:rink)?[^\w\n]*$", "全场无料"),  # 「票价:」「无料+1D」
    (r"(?m)^[^\w\n]*(?:所有(?:活动|演出|场次)|两天|双日)(?:全部|均|都)?(?:无料|免费)[^\w\n]*$", "全场无料"),  # 「所有活动全部无料」
    (r"(?m)^([^\w\n]*【[^【】\n]{0,12}双日)无料信息】[^\w\n]*$", r"\1信息】\n全场无料"),  # 「【718&719双日无料信息】」
    (r"(?m)^([^\w\n]*【[^\w\n]*)阵容第[一二三四五六七八九十\d]+弹[ \t]*[|:][ \t]*([^【】\n]{4,40}?)(?:[ \t]+[^\s【】]{6,24}[!！])?[ \t]*】", r"\1\2】"),  # 「【阵容第四弹|@某地 2026嘉年华 优质团体参演扩容中!】」
    (r"(?m)^([^\w\n]*(?:【活动情报】)?[^\W\d_]{4,20})20\d\d[./]?(?:0\d|1[0-2])[./]?[0-3]\d(?:[ \t]+\d{1,2}:\d\d)?[^\w\n]*$", r"\1"),  # 「IDOLDAY2026.06.26 19:30」
    (r"(?m)^([^\w\n]*(?:\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*)?[^\s:()@][^\n:()]{1,24}?)[ \t]*\((?=[^()\n]*[平终前]特)(?=[^()\n]*\d\d:?\d\d[ \t]*[-~–—])[^()\n]{6,30}\)[ \t]*$", r"\1"),  # 「甲团(仅15:00-16:00平特)」「甲团 (平特 1300-1430)」
    (r"(?m)^([^\w\n]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*[^\n【】]{2,30}?)[ \t]*【[平终前]特】[ \t]*$", r"\1"),  # 「13:05-13:20甲团(某地)【平特】」
    (r"\A(?P<a>[^\w\n]*【[^【】\n]{2,24}?[ \t])(?P<m>0[1-9]|1[0-2])(?P<d>[0-2]\d|3[01])(?P<b>】[^\n]*\n)(?!(?s:.*)\d{1,2}[ \t]*[./月][ \t]*\d{1,2})", r"\g<a>\g<b>活动日期:\g<m>月\g<d>日\n"),  # 「【某某 Fes. 0711】情报公开!」：日子只写在名字里
    (r"(?mi)^[^\w\n]*(?:演出期间[,，]?[ \t]*)?(?:无料|免费|免票)(?:演出|入场|观演)?[,，]?[ \t]*(?:免费|无料|免票)?(?:入场|观演)?[^\w\n]*\n[^\w\n]*见面会入场[,，:]?[ \t]*(?:现场)?[ \t]*\d{2,3}[ \t]*(?:r|元)[^\w\n]*$", "全场无料"),  # 「无料演出,免费入场」「见面会入场,现场58R」
    (r"(?mi)^([^\w\n]*(?:20\d\d年)?\d{1,2}月\d{1,2}日[^\w\n]*)\n[^\w\n]*day[ \t]*\d[ \t]*:?[ \t]*(?=[^\n]{2,40}$)(?=[^\n]*(?:live[ \t]*house|剧场|剧院|舞台|空间|中心|广场|馆|厅))", r"\1\n地点:"),  # 「5月2日」「▪️Day1 某某 Livehouse」
    (r"(?mi)^([^\w\n]*(?:20\d\d[./])?\d{1,2}[./]\d{1,2}[ \t]*\((?:周|星期)?[一二三四五六日天]\))[ \t]+([^\n:@,，。]{2,20}(?:live[ \t]*house|剧场|剧院|唐人馆)[^\n:@,，。]{0,8})$", r"\1\n地点:\2"),  # 「2026.04.11(六) 某某Livehouse」
    (r"(?m)^([^\w\n]*(?:预售|售卖|贩售|开售|预约)时间[^\n]*)\n[^\w\n]*[~～至到][ \t]*\d{1,2}[./月]\d{1,2}[^\n]*$", r"\1"),  # 「⏰预售时间:07月29日-21:00-」下一行「~08月03日-12:00-」
    (r"(?m)^[^\w\n]*(?:购票|优惠|票务|入场)?(?:政策|规则)(?:细则|说明)[ \t]*:?[^\w\n]*\n(?:(?![^\n]*(?:\d:\d\d|[¥￥@]|\d元))[^\n]*\S[^\n]*\n){1,8}", "\n"),  # 「政策细则:」下面几行说的是谁能免票、怎么检票
    (r"(?m)^[^\w\n]*特别(?:感谢|鸣谢)[^\w\n]*\n(?:[^\n@]{0,12}@[^\n]*\n){1,12}", "\n"),
    (r"(?s)\A.*\Z", _slogan_head),
    (r"(?m)^[^\w\n]*(?:生日|生[诞誕])LIVE[ \t]*[&与和+][ \t]*周[边邊]情[报報][^\n]*\n(?=[^\w\n]*[^\n:]{2,24}20\d\d[ \t]*生[诞誕])", ""),  # 「生日LIVE & 周边情报」下一行「莫莫·2026生誕祭」
    (r"(?ms)\A(?=.*演出时间)(.*?)^[^\w\n]*(?:[转评关赞论发注+ \t]{2,10})[抽揪][ \t]*\d{1,2}[./]\d{1,2}[^\n]{0,12}门?票[^\n]*$", r"\1"),  # 「转发评论抽3.14某某拼门票两张」：说的是另一场
    (r"(?m)^[^\w\n]*【?[一二三四五六七八九十]{1,3}月[一二三四五六七八九十]{1,3}日开票】?[^\w\n]*$", ""),
    (r"(?m)^(?=[^\n]*(?:政策|规则|福利))[^\n:]{2,24}从?\d{1,2}[./]\d{1,2}[ \t]*(?:起|开启|开始|生效|执行)[^\w\n]*$", ""),  # 「女性购票政策也从3.8开启」
    (r"(?s)\A.*\Z", _two_named_days),
    (r"(?s)\A.*\Z", _her_return),
    (r"(?m)^([^\w\n]*)V[ \t]+I[ \t]+P(?=[ \t]*(?:票|🎫|:|¥|💰))", r"\1VIP"),  # 「V I P🎫:💰198」
    (r"(?m)^((?:[^\w\n]*@[\w·\-]+[ \t]*\n){1,8})[^\w\n]*(?i:guest)[.:。]?[ \t]*(?=@)([^\n]+)$", lambda m: "参演团体:\n" + m[1] + "\n".join(re.findall(r"@[\w·\-]+", m[2]))),  # 两家 @ 下面「GUEST.@丙 @丁」
    (r"(?m)^([^\w\n]*(?:门票|票价)[ \t]*:[ \t]*)现场售票[ \t]*(\d{2,3})[ \t]*元", r"\1现场票\2元"),
    (r"(?m)^([^\w\n]*20\d\d[./]\d{1,2}[./]\d{1,2})[ \t]+(\d{1,2}:\d\d)[ \t]*\n([^\w\n]*20\d\d[./]\d{1,2}[./]\d{1,2})[ \t]+(\d{1,2}:\d\d)[ \t]*$", r"\1 开演\2\n\3 开演\4"),  # 「2026.03.14 12:00」「2026.03.15 12:30」
    (r"(?m)^([^\w\n]*【[ \t]*\d{1,2}[./]\d{1,2})日(?=[^\d\s日号])", r"\1 "),  # 「【7.25日某地地偶歌合战】」
    (r"(?m)(@[^\s@()]+)[ \t]*\([\u4e00-\u9fff]{0,2}小?分队\)", r"\1"),  # 「@甲团_Official (小分队)」
    (r"(?m)^([^\w\n]*(?:VIP|早鸟|预售|现场|普通|当日))票?[ \t]*💰\ufe0f?[ \t]*(\d{2,4})[ \t]*:[^\n]*$", r"\1票:\2元"),  # 「VIP💰188:含优先入场、…拍立得*1」
    (r"(?m)^([^\w\n]*(?:女性|学生|新规)(?:[/、](?:女性|学生|新规))*)[ \t]*:[ \t]*(?=[¥￥]\d)", lambda m: re.sub(r"[/、]?新规[/、]?", "", m[1]) + "票:"),  # 「女性/学生/新规:¥25」
    (r"(?m)^([^\w\n]*)🎫\ufe0f?[ \t]*(?:无料|免费)[ \t]*[+＋][ \t]*(?:赠送)?[ \t]*1[dD](?:rink)?[^\w\n]*$(?=\n[^\w\n]*(?:🎫\ufe0f?)?[^\w\n]*(?i:vip))", r"\1🎫普通票:无料"),  # 「🎫无料+赠送1D」下一行「🎫VIP 198」
    (r"\A([^\w\n]*(?:0?[1-9]|1[0-2])月\d{1,2}日)[ \t]+([^\n:@]{3,30}?(?i:vol\.?|sp)[ \t]*\d[\d.]*)[^\w\n]*(?=\n)", r"\1\n【\2】"),  # 「⭐5月17日 某某检查点SP4.0⭐」下一行是副标题
    (r"(?m)^[^\w\n]*本周([^\n:@]{2,12}(?:偶像|地偶)(?:活动|演出|拼盘))出炉[^\w\n]*$", r"【\1】"),  # 「本周某某城无料地偶活动出炉」
    (r"([上下]午|晚上?|中午)([一二三四五六七八九十两])点(半?)(?=[^\u4e00-\u9fff]|$|开|入|开始)", lambda m: f"{m[1]}{'零一二三四五六七八九十'.find(m[2]) if m[2] != '两' else 2}:{'30' if m[3] else '00'}"),  # 「下午一点半」
    (r"(?m)^([^\w\n]*(?:(?:活动|演出)?名称)[ \t]*:[ \t]*)[〈<]([^〈〉<>\n]{3,40})[〉>][^\w\n]*$", lambda m: m[0] if m.string.count("〈") > 1 else f"{m[1]}「{m[2]}」"),
    (r"(?<=/)([^\s/()@:]{2,20}?)(%s)\)(?=/|\(|\s|$)" % "|".join(CITIES), r"\1(\2)"),  # 「/甲团广州)/」漏了左括号
    (r"(?mi)^([^\w\n]*(?:演出|活动)?时间[ \t]*:[ \t]*)(op(?:en)?[ \t]*\d{1,2}:\d\d[ \t]*st(?:art)?[ \t]*\d{1,2}:\d\d)[ \t]*\(昼\)[^\w\n]*\n[^\w\n]*(?:(?:演出|活动)?时间[ \t]*:[ \t]*)?(op(?:en)?[ \t]*\d{1,2}:\d\d[ \t]*st(?:art)?[ \t]*\d{1,2}:\d\d)[ \t]*\(夜\)", lambda m: f"昼部 {_op(m[2])}\n夜部 {_op(m[3])}"),  # 「时间:OP 12:00 ST 12:30 (昼)」「时间:OP 17:30 ST 18:00 (夜)」
)]


_UPPER = re.compile(r"(?m)^[^\w\n]*(?:(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?[ \t]*)?(?:(上半?[部场]|上午场|[午日昼]场)|(下半?[部场]|下午场|[晚夜]场))[ \t]*[:|][ \t]*([「『【《][^」』】》\n]{2,40}[」』】》][^\n]*)$")


def _upper_and_lower(text: str) -> tuple[tuple[str, str], tuple[str, str]] | None:
    """「❄️上部:「某某」莫莫生日SP」「🐱下部:「某某」琉璃生日SP」各有各的名单、时间，票价另在下面按「上部」「下部」写；「7.12 上午场:「…」」「7.12 下午场:「…」」也是：拆成两份来读。"""
    marks = [*_UPPER.finditer(text)]
    if len(marks) != 2 or not marks[0][1] or not marks[1][2]:
        return None
    a, b = marks
    end = b.end() + (m.start() if (m := re.search(r"(?mi)^[^\w\n]*(?:ticket|票[务价])[^\n]*$", text[b.end():])) and re.search(r"(?m)^[^\w\n]*[「【]?[上下]半?[部场][」】]?[^\w\n]*$", text[b.end() + m.end():]) else len(text))
    under = text[a.end():b.start()], text[b.end():end]
    if not all(all(find_times(x)) for x in under):
        return None
    head, rest = re.sub(r"\A\s*[^\n]*", "", text[:a.start()], count=1), text[end:]
    both = "\n".join(re.findall(r"(?m)^[^\n]*(?:上下[部场]|两场|双场)通票[^\n]*$", rest))
    rest = re.sub(r"(?m)^[^\n]*(?:上下[部场]|两场|双场)通票[^\n]*$\n?", "", rest)
    part = lambda k: rf"(?m)^[^\w\n]*[「【]?{k}半?[部场][」】]?[^\w\n]*$((?:\n[^\n]*\S[^\n]*)+)"
    fees = [x[1] if (x := re.search(part(k), rest)) else "" for k in "上下"]
    rest = re.sub(part("[上下]"), "", rest)
    when = (d[0] + "\n" if (d := _DATE.search(a[0])) else "")
    names = [re.sub(r"[【】]", "", x[3]).strip() for x in marks]
    return tuple((n, f"【{n}】{head}\n{when}{x.strip()}\n{fee.strip()}\n{both}\n{rest}") for n, x, fee in zip(names, under, fees))


def _front_and_back(text: str) -> tuple[str, str] | None:
    """「某某幼稚园⏎8月16日@某某俱乐部⏎入场:10:45 开场:10:55⏎前场参与嘉宾:…」，空一行又是「某某·第二层⏎8月16日@某某俱乐部⏎入场:14:25 …⏎后场参与嘉宾:…」：同一天两场，拆成两份来读。"""
    heads = [*re.finditer(r"(?m)^[^\n:@]{2,40}\n[^\w\n]*(?:20\d\d[./年-])?(\d{1,2})[./月-](\d{1,2})日?[^\n:\d]{0,30}\n[^\w\n]*(?:入场|开场|检票|(?i:open))[^\n]*\d{1,2}:\d\d[^\n]*$", text)]
    if len(heads) != 2 or heads[0].groups() != heads[1].groups() or not all("团体" in text[h.end():h.end() + 24] for h in heads) or text[:heads[0].start()].strip():
        return None
    one, two = text[:heads[1].start()].rstrip(), text[heads[1].start():]
    spot = re.search(r"(?m)^[^\w\n]*(?:演出|活动)?(?:地[点址]|场地)[ \t]*:[^\n]*$", two)
    return one + ("\n" + spot[0].strip() if spot and not re.search(r"地[点址]|场地", one) else ""), two


def _noon_and_night(text: str) -> tuple[str, str] | None:
    """「午场|Open 11:00 & Start 11:15」一段，「晚场|『某某』某某生日专场」又一段，下面的地址、票务是两场一起的：拆成两份来读。"""
    noon = re.search(r"(?m)^[^\w\n]*(?:[上下]午|[午日昼])场(?=[ \t|:])", text)
    night = re.search(r"(?m)^[^\w\n]*[晚夜]场[ \t|:]+([^\n]*[「『【《][^「」『』【】《》\n]{2,40}[」』】》][^\n]*)$", text)
    if not noon or not night or noon.start() > night.start() or not all(find_times(text[noon.start():night.start()])):
        return None
    under = re.match(r"(?:\n[^\n]*\S[^\n]*){1,5}", text[night.end():])
    if not under or not all(find_times(under[0])):
        return None
    shared, day = text[night.end() + under.end():], text[:night.start()]
    when = next((l for l in day.split("\n") if find_times(l) != (None, None) or re.search(r"(?:时间|日期)[ \t]*:", l) if _DATE.search(l)), None) or next((l for l in day.split("\n") if _DATE.search(l)), "")
    dated = "" if _DATE.search(under[0]) else "演出时间:" + _DATE.search(when)[0].strip() + "\n" if when else ""
    return re.sub(r"(?m)^([^\w\n]*)(?:[上下]午|[午日昼])场[ \t|:]+", r"\1", day) + "\n" + shared, f"【{re.sub(r'[【】]', '', night[1]).strip()}】\n{dated}{under[0].strip()}\n{shared}"


def _parse_post(text: str, posted_at: dt.datetime, city_hint: str | None = None, links: list[str] | None = None,
                keep_schedule: bool = False, own: bool = False) -> list[dict]:
    """一条帖子 → 0..n 个场次。宁可漏报闲聊，也不把返图、招募当成场次。

    不用微博的「发布于上海」推测城市：主催常在外地发帖，实测会标错。city_hint 只接受用户手填的。own：主催、团体自己发的。"""
    text = re.sub(r"(@[\w·\-]{2,24})(?=@\w)", r"\1 ", normalize(text))  # 「@甲团_Official@乙团」：两个账号连着写
    for old, new in _OWN_WORDS if own else ():
        text = old.sub(new, text)
    if own and (m := re.search(r"(?m)^[^\w\n]*下半场[ \t]*:?[ \t]*([「『【《][^」』】》\n]{2,40}[」』】》])[^\w\n]*$", text)) and re.match(r"(?:\n[^\n]*){1,4}\d:\d\d", text[m.end():]) and all(find_times(text[:m.start()])):
        two = [parse_post(t, posted_at, city_hint, links, keep_schedule, own) for t in (text[:m.start()], f"{m[1]}{text[m.end():]}")]  # 「下半场:「某某」」下面又是自己的场地、时间、票价、阵容
        if [len(x) for x in two] == [1, 1] and two[0][0]["date"] == two[1][0]["date"]:
            return [{**x[0], "day": n} for x, n in zip(two, ("第一部", "第二部"))]
    if own and (two := _front_and_back(text)):
        each = [parse_post(t, posted_at, city_hint, links, keep_schedule, own) for t in two]
        if [len(x) for x in each] == [1, 1] and each[0][0]["date"] == each[1][0]["date"]:
            return [{**x[0], "day": n} for x, n in zip(each, ("第一部", "第二部"))]
    if own and (two := _upper_and_lower(text)):
        each = [parse_post(t, posted_at, city_hint, links, keep_schedule, own) for _, t in two]
        if [len(x) for x in each] == [1, 1] and each[0][0]["date"] == each[1][0]["date"]:
            return [{**x[0], "day": n, "title": clean_title(name)} for x, n, (name, _) in zip(each, ("第一部", "第二部") if re.search(r"(?m)^[^\w\n]*上半?[部场]", text) else ("日场", "夜场"), two)]
    if own and (two := _noon_and_night(text)):
        each = [parse_post(t, posted_at, city_hint, links, keep_schedule, own) for t in two]
        if [len(x) for x in each] == [1, 1] and each[0][0]["date"] == each[1][0]["date"]:
            return [{**x[0], "day": n} for x, n in zip(each, ("日场", "夜场"))]
    text = re.sub(r"(?m)^([^\w\n]*\d{1,2}[./月]\d{1,2}日?)[ \t]*DAY[ \t]*\d[ \t]+[¥￥]?(\d{2,3})[ \t]*元?[ \t]*$", r"\1 单日票¥\2", text)  # 票价栏里的「7.12 DAY1 88」
    text = re.sub(r"(?m)((?:日期|时间)[ \t]*:[ \t]*20\d\d\.(?:0\d|1[0-2])):(\d{2})(?=[ \t]*$)", r"\1.\2", text)  # 「活动时间:2026.06:14」是打错了的点
    text = re.sub(r"(?mi)^([^\w\n]*DAY[ \t]*\d)[ \t]*:?[ \t]*(\d{1,2}):(\d{2})([ \t]*[-~–—]+[ \t]*)(\d{1,2}):(\d{2})(?=[ \t]*$)", lambda m: f"{m[1]} 开演{m[2]}:{m[3]}{m[4]}{m[5]}:{m[6]}" if int(m[5]) * 60 + int(m[6]) - int(m[2]) * 60 - int(m[3]) >= 75 else m[0], text)  # 「Day1:14:00-17:30」
    text = re.sub(_LATER_ON, "", text)
    if own and re.match(r"\W*[^\n]{0,24}(?:韩国|日本|泰国|海外|越南|新加坡|马来西亚)远征行程(?:汇总|一览|总览)", text) or re.match(r"\W*[^\n]{0,24}(?:交通指南|接驳(?:大巴|巴士|车))", text):
        return []  # 「1.23~1.25韩国远征行程汇总」：几个团各去哪几场；「某某交通指南正式发布」卖的是车票
    text = re.sub(rf"(?mi)^([^@\n]*\((?:{'|'.join(CITIES)})\))[ \t]*[^()\s@]{{1,8}}(?:生日|生[诞誕])[ \t]*sp[ \t]*(?:\([\d./月日]+\))?[ \t]*$", r"\1", text)  # 「甲团(重庆)莫莫生日sp(11.16)」
    ref = posted_at.date()
    text = right_years(text, ref, 2) if own else text
    every = find_event_dates(text, ref)
    dates = [(p, d) for p, d in every if d >= ref - dt.timedelta(days=1)]
    if not dates:
        return parse_post(meant, posted_at, city_hint, links, keep_schedule, own) if own and (meant := _year_slip(text, ref)) else []
    rows = sorted({(text.rfind("\n", 0, p) + 1, d) for p, d in every if own and not re.search(r"\w", text[text.rfind("\n", 0, p) + 1:p])})
    if rows and max(d for _, d in rows) <= ref and re.search(r"演出歌单|歌曲\s*list|set\s*list|结算", text, re.I):
        return []  # 「演出歌单」「关卡结算」：演完了回头数的
    if (gone := [d for _, d in rows if d < ref - dt.timedelta(days=1)]) and len(gone) < len(rows) and len({a for a, _ in rows}) == len(rows):  # 每天一段、日子打头，过去那几天的先整段拿掉：剩下一天时不能拿全文当它的一段
        edges = [a for a, _ in rows] + [len(text)]
        return parse_post(text[:edges[0]] + "".join(text[a:b] for (a, d), b in zip(rows, edges[1:]) if d not in gone), posted_at, city_hint, links, keep_schedule, own)
    distinct = sorted({d for _, d in dates})
    if own and len(distinct) > 1 and (cells := _day_cells(text, distinct, ref)):
        each = [[e for e in parse_post(t, posted_at, city_hint, links, keep_schedule, own) if e["date"] == d.isoformat()] for d, t in zip(distinct, cells)]
        if one := next((e for x in each for e in x), None):  # 有一天读得出，另一天只剩个名字的也算
            days = [e for d, t, x in zip(distinct, cells, each) for e in x or [{**one, "date": d.isoformat(), "title": find_title(t), "tags": [], **dict(zip(("open", "start", "end"), (None,) * 3))}]]
            if len({e["venue"] for e in days if e["venue"]}) == 1 and (distinct[-1] - distinct[0]).days < len(distinct) and len(re.findall(_SPOT_ROW, text)) == 1:
                spot = next(e for e in days if e["venue"])
                days = [e if e["venue"] or e["city"] not in (None, spot["city"]) else {**e, "venue": spot["venue"], "city": spot["city"]} for e in days]  # 「⏰6.5·Live 时间」「⏰6.6·Live 时间」下面只写了一处「🏠地点:」
            return days
    if len(distinct) == 1 and len({m[1] for m in _SESSION.finditer(text)}) < 2 and (halls := split_halls(text)):
        return [{**e, "day": n} for n, t in halls for e in parse_post(t, posted_at, city_hint, links, keep_schedule, own)]
    if len(distinct) == 1 and (halls := _twin_halls(text, dates)):
        return [{**e, "day": n} for n, t in halls for e in parse_post(t, posted_at, city_hint, links, keep_schedule, own)]
    if halves := split_halves(text):
        day, night = ([{**e, "day": n} for e in parse_post(t, posted_at, city_hint, links, keep_schedule, own)] for n, t in halves)
        both = {(e["date"], e["open"], e["start"]) for e in day} & {(e["date"], e["open"], e["start"]) for e in night}  # 几天里只有一天分日夜的
        if day and night:
            return sorted([{**e, "day": None} if (e["date"], e["open"], e["start"]) in both else e for e in day] + [e for e in night if (e["date"], e["open"], e["start"]) not in both], key=lambda e: e["date"])
    after_date = any(re.search(r"\s" + _TIME, text[p:].split("\n")[0]) for p, _ in dates)
    labelled = any(re.search(r"(?:日期|时间|date|[⏰🗓📅📆🕐-🕧])\ufe0f?\s*[:|]?\s*$|(?:日期|时间)\s*:[^\d\n:]{0,12}$", text[:p][-16:], re.I) for p, _ in dates)
    doors = own and len(distinct) == 1 and all(find_times(text)) and bool(re.match(r"[^\w【《「『]*(?:【[^】\n]{3,40}】|《[^》\n]{3,40}》|「[^」\n]{3,40}」|『[^』\n]{3,40}』)[^\w\n]*\n", text))  # 「【某某生长计划16】」下面就是日子和 OPEN/START
    if _signals(text) + (after_date and not any(find_times(text))) + max(_first_word(text, own), doors, own and bool(_UP_DATE.search(text) or len(distinct) == 1 and find_venue(text) and any(_SHOW_WORD.search(_block_title(text[text.rfind("\n", 0, p) + 1:]) or "") for p, _ in dates)), labelled and bool(_SHOW_WORD.search(t := find_title(text)) or venue_later(text) and re.search("跨年|演出|特别", t) or own and re.search("主题日|[\u4e00-\u9fff]SP$", t) and find_venue(text))) < 2:
        return []
    if re.search(r"(?m)^[^\w\n]*投放(?:时间|地点|日期)\W*:|(?:易拉宝|花篮|应援物?)[^\n]{0,12}投放", text) and _signals(text) < 3:
        return []  # 粉丝的生日应援：「易拉宝*1、小卡*60 投放时间:4.12」
    if _MERCH_HEAD.search("\n".join([l for l in text.split("\n") if re.search(r"\w", l)][:2])) and not re.search(r"门票|票价|购票|秀动|微博购|入场|开[演场]|(?<![a-z])(?:open|start)(?![a-z])|(?:演出|活动)(?:时间|地点)", text, re.I):
        return []  # 「2nd One Man Live 周边情报」：几点上架、哪天在物贩摊位抽一番赏
    if _REPORT.search(text) and _signals(text) < 3 and not (own and _enlisting(text, distinct)) or not keep_schedule and (_FAN_LOG.search(text) or re.search(r"个人应援|无料领取|行程记录|应援公告", text)):
        return []  # 返图、粉丝发的应援帖，里面的时间不是演出时间

    if re.search(r"(?:通用|特典)券", text) and re.search(r"限购|上架时间|使用(?:期限|有效期)", text) and not re.search(r"(?i)(?:演出|活动)?(?:地[点址]|场地)[ \t]*:|\bopen|\bstart|开[演场]|入场", text):
        return []  # 「双11钜惠」「某某通用券:50元/张 限购50张」：卖特典券的
    if _signals(text) < 3 and _wanted(text, posted_at, "", []):
        return []  # 主催招团的帖子，名字、时间都还没有：由 parse_plan 先占个位
    if re.search(r"(?:参演|演出|出演)乐队", text) and "@" not in text and not re.search(r"偶像|地偶|idol|アイドル|女团|团体", text, re.I):
        return []  # 「参演乐队:甲-乙-丙」通篇没提偶像：乐队专场
    if re.search(r"(?m)^\W*(?:[^\n,，。]{0,8}(?:是|的)(?:一[条个])?)?(?:线上|微博|b站|抖音|小红书)?直播(?:预告|通知|预约|安排)\W*$", text, re.I) and not find_prices(text) and not stages(find_venue(text)):
        return []  # 「这是一条直播预告」：在网上看的
    if re.search(r"友[好情]宣传|宣传分享", next((l for l in text.split("\n") if re.search(r"\w", l)), "")):
        return []  # 「【友好宣传分享】」：替别家转的
    title = find_title(text)
    if own and re.match(r"vol\W?\s*\d", title, re.I) and (tag := re.search(r"#([^#\n]{3,30})#[ \t]*(?=" + re.escape(title[:6]) + ")", text)):
        title = f"{tag[1].strip()} {title}"  # 「#某某Fes!# vol.2地下偶像拼盘Live」
    tagged = ""
    if own and len(title) > 28 and re.search(r"\d月\d{1,2}日[^\n]*[,，]", title) and (tag := re.match(r"[^\w#\n]*#([^#\n]{4,30})#", text)) and _SHOW_WORD.search(tag[1]) and norm_name(tag[1]) in norm_name(title):
        title = tagged = tag[1].strip()  # 「#某地·某某 LIVE#」下面一长句「看过来!…某某LIVE将在…火热开启」
    title = _fair(text, _whole_title(text, title)) if own and len(distinct) == 1 else _whole_title(text, title) if own else title
    said = len(distinct) == 1 and [*dict.fromkeys(_said_names(text))] or []
    if len(said) == 1:
        title = said[0]
    elif len(distinct) == 1 and own and (_COLUMN.search(title) or title == "未命名场次" or not re.search(r"[^\W\d]", title) or norm_name(title) in norm_name(find_venue(text))):  # 第一行是「某团次回演出情报」，演出名挨着日期写
        for at in dict.fromkeys(text.rfind("\n", 0, p) + 1 for p, _ in dates):
            ahead = [l for l in text[:at].split("\n") if re.search(r"\w", l)]
            if name := _block_title(text[at:], ahead[-3:]) or _COLUMN.search(title) and len(ahead) == 2 and re.match(r"\s*[—–-]{2}", ahead[1]) and _row_name(ahead[1], loose=True):
                title, said = name, [name]
                break
    if re.match(r"\W*(?:[\d一二两三四五六七八九十]+\s*(?:周年|th|st|nd|rd)|(?:首[次场]|定期|特别)(?:专场|公演))", title) and (who := re.search(r"@([^\s@]{2,30})[ \t]+" + re.escape(title[:12]), text)):
        title = f"{clean_group(who[1])} {title}"  # 「@甲团 4周年特别公演」
    if _LEAVING.search(text) and (not _SHOW_WORD.search(title) or re.search("结束后|正式从", title)):
        return []  # 「某某将在1月17日生日SP专场演出结束后,正式从某团毕业」：那天的生日场由 feasts 去读
    if _NOTICE.fullmatch(title) and not _SHOW_WORD.search(title) and _signals(text) < 2:
        return []  # 「【病休通知】…遗憾缺席12.31跨年活动。1.1、1.2 将正常演出」：说的是人，不是新的场次
    if _GOODS.search(title) or re.search(r"摄影(?:活动|大赛|比赛|征集)|作品征集|征稿", title):
        return []
    if not keep_schedule and len(distinct) == 1 and any(re.search(r"[ \t][平终終]特(?:会)?\W*$", l[d.end():]) for l in text.split("\n") if (d := _DATE.search(l))) and not find_prices(text):
        return []  # 「2023.12.30 某某Fes 平特」：团体说自己在哪里特典
    if not keep_schedule and (_SCHEDULE.search(title) or _SCHEDULE.search(next((l for l in re.sub(r"#[^#\n]{1,40}#", " ", text).split("\n") if re.search(r"\w", l)), ""))):
        if (whole := own and len(distinct) == 1 and _in_full(text, dates)):
            title = whole  # 「本周的活动情报」底下只有一场，名字、地址、OPEN / START 都齐的
        else:
            return []  # 团体的行程汇总：每一场都有主催自己的帖子，按「本周行程」入库只会造出假场次
    if not keep_schedule and len(distinct) > 1 and any(re.fullmatch(r"\W*(?:[本这下]周末?|近期)的?(?:演出|活动|行程|公演)(?:公告|预告|安排|情报|信息|一览|导航)\W*|\W*近期(?:行程|演出)\W*(?:upcoming\s*shows?\W*)?|[^\n]{0,8}\d\W*行程\W*", l, re.I) for l in [l for l in text.split("\n") if re.search(r"\w", l)][:4]):
        return []  # 第一行是团名，第二行才写「本周演出公告」
    weekly = not keep_schedule and (re.search(r"[电留团]切[^\n]{0,8}(?:上架|开放)", title) or not _SHOW_WORD.search(title) and any(map(_WEEKLY.fullmatch, [l for l in text.split("\n") if re.search(r"\w", l)][:3])))
    if not keep_schedule and len(distinct) == 1 and not _SHOW_WORD.search(title) and re.search(r"[A-Za-z]\s*桌\W*$", find_venue(text) or "") and not find_prices(text):
        return []  # 「地点:某某门口 E 桌」：告诉大家特典在哪张桌子
    common = dict(
        title=title, sale_at=find_sale_time(text, posted_at), status=show_status(text, title or ""),
        ticket_url=next((u for u in links or [] if "showstart" in u), None) or next(filter(shop_url, sells := ticket_links(text, links)), (sells or [None])[0]),
        ticket_hint=ticket_hint(text), shop=find_shop(text),
        **({"part": t} if (two := _parts(text)) and all(find_times(two[0][2])) and all(t := find_times(two[1][2])) else {}),  # 下部几点入场、几点开演
    )
    solo = not keep_schedule and len(distinct) == 1 and any(75 <= (int(m[3]) * 60 + int(m[4]) - int(m[1]) * 60 - int(m[2])) % 1440 <= 300 for m in re.finditer(r"(?m)^[^\w\n]*演出时间\s*:\s*" + _SPAN.pattern, text)) and bool(find_venue(text))  # 「演出时间:14:00-16:00」演两个钟头的是自己的场，不是去别人那里演二十分钟
    title = "未命名场次" if solo and _COLUMN.search(title) else title
    common["title"] = title
    visit = not solo and bool(_DRESS.search(text) or not keep_schedule and _ROLL.search(text)) and not find_times(text)[0] and not find_prices(text) and not re.search(r"(?m)^[^\w\n]*(?:票价|入场方式|票务)?\W*(?:免费|[无無]料)入[场場]", text)  # 团体写自己几点上台、穿什么：别人办的场。写了怎么入场的，说的是整场
    told = bool(said) or bool(_SHOW_WORD.search(title) or re.search(r"(?<![a-z])sp(?![a-z])", title, re.I) or re.search(r"(?m)^\W*[【「『《]\s*" + re.escape(title) + r"\s*[】」』》]\W*$", text)) and not _COLUMN.search(title) and norm_name(title) not in norm_name(find_venue(text))
    marks = [m for m in _DAY_MARK.finditer(text) if not re.match(r"[ \t]*[&/、和及+][ \t]*day[ \t]*\d", text[m.end():], re.I)]  # 「DAY 1 & DAY 2 | 14:00 开演」说的是两天
    parts = [m for m in _SESSION.finditer(text)]
    if len({m[1] for m in parts}) < 2 and not marks:  # 「【午场】某某 Fes ~甲~」下面一段「OPEN 11:00 …」，「【晚场】…」另起一段
        half = [*re.finditer(r"(?:^|\n)[^\w\n]{0,6}(?:[【\[](?=[午晚日夜]场[】\]])|(?=[午晚日夜]场[ \t]*\|))(午场|晚场|日场|夜场)[ \t]*[】\]|]([^\n]*)", text)]  # 「午场|「某某」 v3」也是
        half = [m for m, n in zip(half, [*half[1:], None]) if re.search(r"(?:open|开场|入场)[^\n\d]{0,6}\d{1,2}:\d{2}", text[m.end():n.start() if n else len(text)], re.I)]
        parts = half if len({m[1] for m in half}) == len(half) == 2 else parts
    blocks: list[tuple[str | None, str, dt.date | None]] = []
    spans: list[tuple[str, dt.date]] = []  # 「10月2-3日 某某场地」：几天合写的那一行，后面每天又各有一段
    names: dict[int, str] = {}
    over: dict[int, str] = {}
    if len({m[1] for m in marks}) >= 2:
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            blocks.append((f"DAY{m[1]}", text[m.start():end], None))
        if len(marks) == len(distinct) and not any(find_event_dates(b, ref) for _, b, _ in blocks):  # 日期都写在开头「1.9-1.10」
            blocks = [(day, b, d) for (day, b, _), d in zip(blocks, distinct)]
    elif not marks and len(distinct) == 1 and len({m[1] for m in parts}) >= 2:  # 昼夜两场，各有各的时间
        for i, m in enumerate(parts):
            blocks.append(({"DAY": "日场", "NIGHT": "夜场"}.get(m[1], m[1]), text[m.start():parts[i + 1].start() if i + 1 < len(parts) else len(text)], distinct[0]))
            if m.re is not _SESSION and not bad_title(m[2].strip()):
                over[m.start()] = clean_title(m[2].strip())
    elif len(marks) == 1:
        blocks = [(f"DAY{marks[0][1]}", text, None)]
    elif len(twins := _same_day(text, dates)) >= 2 or len(distinct) >= 2:
        starts = []
        for p, d in dates:
            line_start = text.rfind("\n", 0, p) + 1
            if starts and starts[-1][0] == line_start:
                starts[-1][1].append(d)  # 一行写了两天，下面的时间场地是共用的
            elif not starts or [d] != starts[-1][1] or line_start in twins:
                starts.append((line_start, [d]))
        above = [text.rfind("\n", 0, max(p - 1, 0)) + 1 for p, _ in starts]
        if not twins and len(starts) > 1 and all(p and re.match(r"[^\w\n]*(?:演出|活动|公演)?日期[ \t]*:", text[p:]) and re.match(r"[^\w\n]*(?:公演|演出|活动)名称?[ \t]*:[^\n]{4,}\n|[^\w\n《【「]*(?:《[^》\n]{2,40}》|【[^】\n]{2,60}】|「[^」\n]{2,40}」)[^\n:]{0,10}\n", text[a:p]) for a, (p, _) in zip(above, starts)):
            over = {a: clean_title(n) for a, (p, _) in zip(above, starts) if not bad_title(n := next(filter(None, re.search(r"名称?[ \t]*:[ \t]*([^\n]+)|《([^》\n]+)》|【([^】\n]+)】|「([^」\n]+)」", text[a:p]).groups()))) and not re.fullmatch(r"未?公[開开布].*", n)}
            starts = [(a, ds) for a, (_, ds) in zip(above, starts)]
        elif own and len(twins) in (0, len(starts)) and len(starts) > 1 and len({*(put := [clean_title(re.sub(r"^\W*[『「【《][^\w『「【《]*|[ \t]*[^\w』」】》!?~)]*[』」】》]\W*$", "", text[a:p])) if p and re.fullmatch(r"[^\w\n『「【《]*(?:『[^』\n]{4,60}』|「[^」\n]{4,60}」|【[^】\n]{4,60}】|《[^》\n]{4,60}》)[^\w\n]*\n", text[a:p]) and not re.search(r"\w", text[p:next((q for q, _ in dates if q >= p), p)]) else "" for a, (p, _) in zip(above, starts)])}) == len(put) and all(map(_SHOW_WORD.search, put)) and not any(map(bad_title, put)):
            over, starts = dict(zip(above, put)), [(a, ds) for a, (_, ds) in zip(above, starts)]  # 『某某 LIVE Vol.14』下一行「📆7月24日」，隔几行『某某 LIVE Vol.15』「📆7月25日」
        elif not twins and len(led := [i for i, (a, (p, _)) in enumerate(zip(above, starts)) if p and re.match(r"[^\w\n]*(?:公演|演出|活动)名?称?[ \t]*:[ \t]*[「『【《][^」』】》\n]{4,60}[」』】》][^\w\n]*\n$", text[a:p])]) > 1:  # 三段里有两段写着「活动:「某某 Vol.2」」「日期:…」，头一段是另一种排法
            over = {above[i]: clean_title(re.search(r"[「『【《]([^」』】》\n]+)", text[above[i]:])[1]) for i in led}
            starts = [(above[i], ds) if i in led else (p, ds) for i, (p, ds) in enumerate(starts)]
        shape = lambda p: re.sub(r"\d", "0", re.sub(r"\s*网页链接.*$", "", text[p:].split("\n")[0])).strip()
        again = [text.rfind("\n", 0, p) + 1 for p, d in dates if len(starts) > 1 and d == starts[0][1][0] and len(starts[0][1]) == 1 and starts[0][0] < p < starts[1][0]]
        if again and again[-1] != starts[0][0] and shape(again[-1]) == shape(starts[1][0]) != shape(starts[0][0]) and not find_lineup(text[starts[1][0]:]):
            starts[0] = (again[-1], starts[0][1])  # 开头写着第一天和两天的名单，后面才「🕒 12.19 14:00」「🕒 12.20 14:30」一天一行
        single = [d for _, ds in starts if len(ds) == 1 for d in ds]
        if set(single) >= set(distinct):  # 开头写「8月7日~9日」，后面每天又各有一段：开头那行是共用的，不单独算
            edges = [x[0] for x in starts] + [len(text) + 1]
            spans = [(text[p:edges[i + 1] - 1], d) for i, (p, ds) in enumerate(starts) if len(ds) > 1 for d in ds]
            starts = [x for x in starts if len(x[1]) == 1]
        if not over and len(starts) > 1 and len({tuple(ds) for _, ds in starts}) == len(starts) and (led := _led(text, [p for p, _ in starts])):
            over = {a: clean_title(n) for a, n in led if not bad_title(n)}
            starts = [(a, ds) for (a, _), (_, ds) in zip(led, starts)]
        wide, narrow = [x for x in starts if len(x[1]) > 1], [x for x in starts if len(x[1]) == 1]
        if wide and narrow and re.search("漫展|动漫节|嘉年华", text) and all(len(re.findall(r"(?m)^\W*@", text[p:next((x[0] for x in starts if x[0] > p), len(text))])) >= 2 for p, _ in narrow):
            spans = [(text[p:next((x[0] - 1 for x in starts if x[0] > p), len(text))], d) for p, ds in wide for d in ds]
            starts = narrow  # 漫展开三天，写了名单的只有后两天：第一天没有演出
        if len(starts) > len({ds[0] for _, ds in starts}):  # 开头「1月1日 双场联动!」只是提一句日子
            covered = {d for p, ds in starts if p in twins for d in ds}
            pair = sum(len(ds) for p, ds in starts if p in twins) > len(covered)  # 真有一天写了两场
            starts = [x for x in starts if x[0] in twins or not set(x[1]) <= covered or not pair and x[0] > min(twins)]  # 后面「门票种类」又按天分的，是那天的另一栏
        else:
            pair = True
        for i, (p, ds) in enumerate(starts):
            end = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(text)
            blocks += [(None, text[p:end], d) for d in dict.fromkeys(ds)]
        names = twins if pair and len(starts) > len({ds[0] for _, ds in starts}) else {}
    else:
        blocks = [(None, text, None)]

    twice = [m.start() for m in re.finditer(r"(?m)^[^\w\n]*演出时间\s*:", text)] if len(blocks) == 1 and not keep_schedule else []
    if len(twice) == 2 and (cut := text.rfind("\n\n", twice[0], twice[1])) > 0 and _SHOW_WORD.search(text[cut:twice[1]]):
        blocks = [(blocks[0][0], text[:cut], blocks[0][2])]  # 同一天赶两场，第二场「无料入场」不能算到第一场头上
    head, last = (text[: text.find(blocks[0][1])], blocks[-1][1]) if len(blocks) > 1 else (text, "")
    tail = _tail([b for _, b, _ in blocks], [d for _, _, d in blocks]) if last else ""
    turn = [d for _, _, d in blocks]
    mid = _tail([b for _, b, _ in blocks[:n]], turn[:n]) if (n := len(turn) // 2) > 1 and turn[0] and turn == turn[:n] * 2 and len({*turn}) == n else ""  # 两天各一段，下面是共用的场地、名单，再往下又「3月9日 预售128」一天一行
    if len(blocks) > 1 and not blocks[0][0]:  # 整帖标题出自某一天自己那段：不能借给别的日子
        key = re.split(r"[「『【(]", title)[0].strip()[:14] or title[:14]
        spots, ends = [m.start() for m in re.finditer(re.escape(key), text)], len(text) - len(tail)
        homes = {b for p in spots for _, b, _ in blocks if (lo := text.find(b)) <= p < lo + len(b)}
        lent = bool(spots) and all(len(head) <= p < ends for p in spots) and len({b for _, b, _ in blocks}) > 1
        homes |= {b for _, b, on in blocks if on in {d for _, x, d in blocks if x in homes}}  # 同一天写了两行，标题在另一行里
    else:
        lent, homes = False, set()

    own_post = own

    def own(fn, block: str):
        """这一天自己写了就用自己的；没写就看同一天的另一段、开头和结尾共用的部分，不拿前一天的来充数。"""
        return fn(block) or next(filter(None, map(fn, kin.get((block, on), []))), None) or fn(head) or (fn(tail) if tail else None) or (fn(mid) if mid else None)

    boxed = {text.find(b): clean_title(re.sub(r"^[^\w「『《(]+|[^\w」』》)!~?]+$", "", m[1])) for day, b, _ in blocks if len(blocks) > 1 and not day and (m := _BOXED.match(b)) and not bad_title(m[1]) and not _STOP.fullmatch(m[1])}  # 每一天的日期下面都单独放着一行【演出名】
    if len({*boxed.values()}) < max(2, len(boxed)) or not any(_block_title(b) == boxed.get(text.find(b), "") for _, b, _ in blocks):
        boxed = {}
    pages, spots = [u for u in links or [] if "showstart" in u], [m.start() for m in re.finditer("网页链接", text)]
    outs = links or []
    outs = outs if len(outs) == len(spots) else [u for u in outs if "weibo.com" not in u]  # 微博小店的链接显示的是商品名，不是「网页链接」
    spots = list(zip(spots, outs)) if len(spots) == len(outs) else []  # 正文里第几个「网页链接」就是第几个外链
    out: dict[tuple, dict] = {}
    clear: dict[str, set] = {}  # 哪天的哪一段，自己写了演出名和场地
    mini = keep_schedule and len(distinct) == 1 and not (visit and re.search(r"(?m)^[^\w\n]*特典时间[ \t]*:", text) and re.search(r"出席|全员|飞行", text)) and not _SCHEDULE.search(title) and not _SCHEDULE.search(find_title(text))
    mini = mini or own_post and len(distinct) == 1 and "路演" in title  # 自己办的路演，写的钟点就是整场
    kin = {(b, on): [x for x, d in [*((x, d) for _, x, d in blocks), *spans] if d == on and x != b] for _, b, on in blocks if on and not names}  # 「12.18参演团体:…」「12.18 全场票 ￥47」：同一天的几栏
    if len(parts) > 1 and [b for _, b, _ in blocks] == [text[m.start():(parts[i + 1].start() if i + 1 < len(parts) else len(text))] for i, m in enumerate(parts)]:
        kin = {(b, on): [x for _, x, _ in blocks[i + 1:]] for i, (_, b, on) in enumerate(blocks)}  # 分了午场、晚场的：写在午场那段里的名单、票价是午场自己的；写在最后的才可能是两场共用
    ups = {}
    if len(blocks) > 1 and all(on for _, _, on in blocks) and not names:  # 每一天的「日期:」上面一行是演出名：「🏰某某之夜 Vol.2 —— 甲乙」
        for _, b, _ in blocks:
            line = next((l for l in text[:text.find(b)].split("\n")[::-1] if re.search(r"\w", l)), "")
            ups[b] = _row_name(line) if not re.search(r"\w", re.sub(r"(?:演出|活动|公演)?(?:日期|时间)|date|time", "", b[:_DATE.search(b).start()] if _DATE.search(b) else "x", flags=re.I)) else None
        ups = ups if len(ups) > 1 and all(ups.values()) and len({*ups.values()}) == len(ups) else {}
    tops = [l for l in head.split("\n") if len(re.findall(r"(?<![a-z])vol\W{0,2}\d", l, re.I)) == 1 and _SHOW_WORD.search(l) and not re.search(r"[@,，。:]", l)] if own_post and len(blocks) > 1 and not (names or over or boxed or ups) else []
    tops = {d: clean_title(re.sub(r"^[^\w【「『《]+|[^\w】」』》)!~]+$", "", l)) for d, l in zip(distinct, tops)} if len({*tops}) == len(distinct) == len(tops) else {}  # 开头一行一个「某某 Vol.04」「某某 Vol.05」，下面才是两天的日子
    if len(blocks) > 1 and all(day for day, _, _ in blocks) and len({*(told_ := [x and x[1] for _, b, _ in blocks if (x := re.match(r"\s*[^\n]*\n[^\w\n「『【《]*[「『【《]([^\n]{4,60})[」』】》][^\w\n]*(?:\n|$)", b)) and _SHOW_WORD.search(x[1]) and not bad_title(x[1])])}) == len(blocks):
        over = {text.find(b): clean_title(n) for (_, b, _), n in zip(blocks, told_)}  # 「DAY 1 / 「某某 Vol.19~ 莫莫生诞sp」 / 时间:…」一天一个名字
    season = _SEASON.search(text) if len(blocks) > 1 else None
    whole_first = len(blocks) > 1 and blocks[0][2] and find_venue(blocks[0][1]) and re.search(_TIME, blocks[0][1])
    for day, block, on in blocks:
        ds = [on] if on else [d for _, d in find_event_dates(block, ref) if d >= ref - dt.timedelta(days=1)]
        if not ds or len(blocks) > 1 and _DANCE.search(block) and not _LIVE.search(block) and any(_LIVE.search(b) for _, b, _ in blocks):
            continue  # 几天的活动里，这一天只有宅舞比赛，演出在别的日子
        if len(distinct) > 1 and (its := [l for l in text.split("\n") if (m := _DATE.search(l)) and not re.search(r"[^\W\d]", l[:m.start()]) and _mk_date(m, ref) == ds[0] and not _more_days(l, m.end(), ds[0])]) and all(re.search(r"乐队|随机舞|宅舞", l) and not re.search(r"偶像|地偶|idol|拼盘", l, re.I) for l in its):
            continue  # 「1. 8月23日(周日):乐队&随机舞蹈专场」
        if len(blocks) > 1 and re.search(r"[?？]{2,}\W*$", block.strip().split("\n")[0]) and not (re.search(_TIME, block) or find_venue(block)):
            continue  # 「12月27日 深圳???」还没有内容
        (o, s), slot = find_times(block, mini), None
        whole = text if len(blocks) == 1 or day else block  # 前一天、后一天的时间都不能套过来
        if tbd := re.search(r"(?m)^\W*(?:演出|公演|活动|开演)?时间\s*[:|]?\s*(?:待定|待公布|待通知|未定|tb[ac])", block, re.I):
            whole = block[:tbd.start()]  # 这一场写了「待定」，就不去别处找时间
            o, s = find_times(whole, mini)
        go, gs = find_times(whole, mini)
        if not (go or gs) and len(blocks) > 1 and not day and not tbd and not (visit or _SOON.search(block)):
            go, gs = next((x for t in [*kin.get((block, on), []), tail, head] if any(x := find_times("\n".join(l for l in t.split("\n") if not (at := {d for _, d in find_event_dates(l, ref)}) or ds[0] in at), mini))), (None, None))  # 「时间:5月3日 13:30」说的是另一天
        if not (go or gs) and visit and len(blocks) > 1 and not day and not tbd:  # 开头只列了哪天去哪场，下面那天自己的一段写着「活动时间 / 19:00开场」：她几点上台不算，几点开场算
            go, gs = next((x for t in kin.get((block, on), []) if any(x := find_times("\n".join(l for l in t.split("\n") if re.search(r"\d:\d\d\s*(?:开场|开演|入场)|(?:开场|开演|入场|(?<![a-z])(?:open|start))\W{0,3}\d", l, re.I)), mini))), (None, None))
        if not (o or s or go or gs):  # 「2027年1月2日(周六) 14:00」
            rows = [block[p:].split("\n")[0] for p, d in find_event_dates(block, ref) if d == ds[0]] or [block.split("\n")[0]]
            hits = [(l, re.search(r"[\s)日号🕐-🕧]\ufe0f?" + _TIME + r"(?:\s*/\s*" + _TIME + ")?", l)) for l in rows]  # 日子写了两遍的，钟点可能跟在后面那一遍上
            t = next((x for i, (l, x) in enumerate(hits) if x and not ((i or not keep_schedule) and (z := re.match(r"\s*[-~–—至到]+\s*" + _TIME, l[x.end():])) and 0 < (int(z[1]) - int(x[1])) * 60 + int(z[2]) - int(x[2]) <= 45)), None)
            slot = next((_hm(x[1], x[2]) for _, x in hits if x), None) if not t else None  # 「12.6 15:00-15:20」是团体自己上台的二十分钟，不是开演时间
            if t and t[3]:  # 「18:30/19:00」是开场和开演
                o, s = _hm(t[1], t[2]), _hm(t[3], t[4])
            elif t:
                s = _hm(t[1], t[2])
        if s and not o and day and (doors := find_times(head, mini)[0]) and doors < s:
            o = doors  # 「入场:13:45」写在上面，下面「Day1:14:00-17:30」「Day2:14:00-16:00」
        o, s = o or (None if s else go), s or (None if o else gs)
        table = find_table(block)
        if table and not s and (0 < table[0][0] - int(o[:2]) * 60 - int(o[3:]) <= 60 if o else table[0][0] >= 540):
            s = f"{table[0][0] // 60:02d}:{table[0][0] % 60:02d}"  # 只写了入场，或者只写了排期，第一组几点上台就是开演
        if o and s and o >= "20" and s < "06":
            if (z := _STARTS_ON.search(whole)) and (int(z[1]), int(z[2])) == (ds[0].month, ds[0].day):
                o = None  # 「OPEN 01.09 23:30 / START 01.10 00:00」，演出写的是 10 日：10 日零点开演，前一晚入场
            else:
                s = f"{int(s[:2]) + 24}{s[2:]}"  # 「OPEN 23:00 START 00:00」是当晚零点
        if o and s and s < o and int(s[:2]) + 12 < 24 and f"{int(s[:2]) + 12:02d}{s[2:]}" > o:
            s = f"{int(s[:2]) + 12:02d}{s[2:]}"  # 「检票 12:50，start 1:00」是下午一点
        if o and s and "06" <= s < o:
            o = None  # 「18:45入场|17:00正式开演」：入场写错了，不照着放
        if table and s and abs(table[0][0] + 720 - int(s[:2]) * 60 - int(s[3:])) <= 60:
            table = [(a + 720, b + 720, *x) for a, b, *x in table]
        before = [l for l in text[: text.find(block)].split("\n") if re.search(r"\w", l)][-3:]
        name = tops.get(ds[0]) or names.get(text.find(block)) or over.get(text.find(block)) or boxed.get(text.find(block)) or (_block_title(block, before) if len(blocks) > 1 and not day else None) or ups.get(block)
        name = title if name and title == f"{name}-" and re.fullmatch(r"[^-]*\w-[^\W\d][^-]*", name) else name  # 「【某某 in 某市-冬空焰火-】」：后面那条横线和前面的是一对
        if later := not name and not day and season and text.find(block) > season.start() and not re.search(r"[^\W\d]", re.sub(r"[年月日]|\((?:周|星期)?[一二三四五六日天]\)", "", block.split("\n")[0])) and re.match(r"(.{4,}?)\s*vol\.?\s*\d", title, re.I):
            name = later[1]  # 「某某Night Vol.03~某某专场~」是今晚这一场，后面几天只排了日子
        if not keep_schedule and len(blocks) > 1 and not name and _NAME_FIELD.search(block):
            continue  # 「活动:待更新」
        if not name and (len(blocks) > 1 and lent and block not in homes or not told and (visit or len({b for _, b, _ in blocks}) > 1 and not keep_schedule) and not day and not (o or find_prices(block))):
            if visit or not keep_schedule:
                continue  # 团体只写了自己哪天几点上台，没写演的是哪一场
            name = "未命名场次" if lent and block not in homes else None
        if weekly and len(blocks) > 1 and not day and not name:
            continue  # 团体的「Yours 2026.12.26-12.27活动情报」：一天一段，没写演的是哪一场，主催自己有帖子
        venue = None if (venue_later(block) or _SOON.search(block)) and not find_venue(block) else own(find_venue, block)  # 「地点:待通知」就是还没定
        venue = None if tagged and venue and norm_name(venue) == norm_name(title) else venue
        if not venue and len(blocks) == len(distinct) == 1 and not venue_later(text) and (x := next((x for l in text.split("\n") if (x := re.match(r"\W*(?:20\d\d[年./])?\d{1,2}[月./]\d{1,2}日?(?:\([^)\n]*\))?[\s~·|-]*([^\W\d][^\n@:,，。]{1,14}?)\W*$", l)) and _hall_word(x[1])), None)):
            venue = x[1]  # 「～2027.1.16～门空间」：日期后面同一行只剩一个认得的场馆
        city = len(blocks) > 1 and _own_city(block, before) or find_city(venue, title, re.sub(r"@\S+|(?:来自|活跃[在于]|出身)[^\n,。]{0,8}|(?<=\S)[ \t]*[(【](?:%s)[)】]" % "|".join(CITIES), "", _SPELT.sub(" ", text) if len(blocks) > 1 else text))  # 「团名(上海)」说的是团从哪来；几天的帖子里，「7.in XIAMEN」只管它那一天
        if in_japan(venue, f"{head}\n{block}" if len(blocks) > 1 else text, " ".join(links or ())):
            city = "日本"
        e = _blank(**common)
        e.update(day=day or half_day(block, ds[0], ref), date=ds[0].isoformat(), open=o, start=s, title=_even(re.sub(r"(?i)(?<=\w)[ \t]+(?:with|feat\.?)[ \t]*$|^2[2-9]([./])\d{1,2}\1\d{1,2}[ \t]+(?=[^\W\d])", "", name or title)),
                 venue=venue, prices=find_prices(block) if re.search(r"(?m)^[^\w\n]*(?:门票|票价|入场)[ \t]*:[ \t]*(?:无料|免费)", block) else own(find_prices, block) or [],
                 lineup=own(lambda t: find_lineup(_today(t, ds[0], distinct), True), block) or [],
                 city=city or (stage_at(venue) or (None, None))[1] or city_hint or None, tags=["免费"] if (is_free(_free_that_day(block, ds[0])) or len(blocks) > 1 and (is_free(_free_that_day(head, ds[0])) and not find_prices(head) or is_free(_free_that_day(tail, ds[0])) and not find_prices(tail))) and all(re.search("VIP|前区|优先", x["name"]) or x["price"] < 1 for x in find_prices(block)) else [])  # 「两天均无料入场」写在开头的，每一天都是；「入场仍需购买0.01门票」只是占名额
        if not e["lineup"] and len(blocks) > 1 and keep_schedule and (own_at := [l for l in block.split("\n")[1:] if re.search(r"\w", l)]) and len(own_at) <= 2 and all(re.fullmatch(r"\W*@\S+\s*", l) for l in own_at):
            e["lineup"] = split_names("\n".join(own_at))  # 「【7月18日】」下面只有两行 @
        if not e["lineup"] and (duo := re.search(r"(?mi)^[^\w\n@]*((?:@\S+[ \t]*[x×✕✖&][ \t]*){1,3}@\S+)[ \t]*(?:[234]|two|three)[ \-]?man(?:[ \t]*live)?\W*$", block if len(blocks) > 1 else text)):
            e["lineup"] = split_names(re.sub(r"[ \t]*[x×✕✖&][ \t]*(?=@)", "\n", duo[1]))  # 「@甲团_official x @乙团_Official 2Man Live」
        if e["lineup"] and (host := re.fullmatch(r"([^\W\d][^\n]{1,24}?)\s*专场", e["title"])) and re.search(r"(?m)^\W*(?:特邀|助演)?嘉宾(?:团[队体]|阵容|名单)?\W*(?:$|:)", block) and not re.search(r"圣诞|跨年|新年|元旦|生日|生[诞誕]|周年|偶像|地偶|首[次场]|乐队|女仆|主题", host[1]) and not any(_same_name(norm_name(host[1]), norm_name(n)) for n in e["lineup"]):
            e["lineup"].insert(0, host[1])  # 「甲团专场 / 嘉宾团队:乙团、丙团」：主角没写在名单里
        if len(e["lineup"]) > 3:  # 「某某团张文某毕业场」的名单最后一行「张文某毕业SP」：说的是今天的主角，不是一个团
            e["lineup"] = [n for n in e["lineup"] if not ((w := re.fullmatch(r"([^\s@()]{2,12}?)[ \t]*(?:毕业|卒业|生日|生[诞誕])[ \t]*sp", n, re.I)) and w[1] in e["title"])]
        if own_post and len(blocks) > 1 and not name and e["title"] == title and venue and norm_name(title) in norm_name(venue):
            e["title"] = "未命名场次"  # 「2026.12.24 / 📍某某LiveHouse」：第一行带字的是场地
        if (m := re.match(r"\W*(\d{1,2})[./](\d{1,2})[ \t]*(?=[^\W\d].{3})(?!次元)", e["title"])) and [int(m[1]), int(m[2])] == [ds[0].month, ds[0].day]:
            e["title"] = e["title"][m.end():]  # 「1.1甲团新年路演」：名字前面粘着日子
        e["tags"] += ["生诞"] * _fete_day(e["title"], text if len(blocks) < 2 else functools.reduce(lambda t, b: t.replace(b, "\n") if b not in block else t, [b for _, b, d in blocks if d and d != ds[0]], text))  # 别的日子那段里写的生日，不算这天的
        if not e["prices"] and (_CLUB.search(block) or "非公开" in block and "无门票" in block):
            e["ticket_hint"] = "会员可入场"
        elif not e["prices"] and not e["ticket_hint"] and not e["tags"][:1] == ["免费"] and (m := _DRINK.search(block if len(blocks) > 1 else text)):
            e["ticket_hint"] = f"购{m[1]}{m[2]}入场"
        elif own_post and not e["prices"] and e["tags"][:1] != ["免费"] and e["venue"] and len(e["lineup"]) > 4 and len(some := _BADGE.findall(block)) == 1:
            e["prices"] = [{"name": "票价", "price": int(some[0])}]
        if whole_first and ((ds[0] - blocks[0][2]).days > 1 or "见" in block) and not (day or name or find_venue(block) or re.search(_TIME, block) or find_prices(block) or find_lineup(block)
                or re.search(r"同|待定|待公布|待通知|(?:%s)(?!\W*(?:再|不)?见)" % "|".join(CITIES), block)):
            continue  # 前面那场时间场地写得清清楚楚，这一天什么都没写：「下次见 12.27」只是预告，不是同名的另一场
        e["sale_at"] = len(distinct) > 1 and find_sale_time("开票时间:" + _on_day(text, "开票|开售|售票|预售", ds[0]), posted_at) or e["sale_at"]
        if later or (e["sale_at"] or "")[:10] > e["date"]:
            e["sale_at"] = None
        if len(blocks) > 1:  # 只有这一天取消、售罄的，不算到别的天头上；写在开头、结尾单独一行的，和「两天均…」，才是说每一天
            both = [head, "\n".join(l for l in text.split("\n") if re.search(r"均|全部|所有|以上|[两各][天日场]", l)),
                    "\n".join(l for l in last.split("\n")[1:] if not re.search(r"本场|本日|当日|此场", l) and not find_prices(l))]
            both = ["\n".join(l for l in re.split(r"[\n,，。;；!]", x) if not city or city in l or not any(c in l for c in CITIES)) for x in both]  # 「上海站取消」不算到广州头上
            e["status"] = show_status(block, e["title"] if norm_name(e["title"]) in norm_name(block) else "") or next(filter(None, (show_status(x, e["title"]) for x in both)), None)
        if e["status"] == "postponed" and re.search(r"(?:延期|改期|调整|变更|推迟|顺延)(?:至|到|为)\s*$|新(?:的)?(?:演出)?(?:时间|日期)\s*[:|]?\s*$", text[:max(0, text.find(block)) + next((p for p, d in find_event_dates(block, ref) if d == ds[0]), 0)]):
            e["status"] = None  # 「现延期至1月17日」：这是新的日子，照常演
        if len(blocks) > 1 and pages:  # 购票页写在哪一场下面就是哪一场的；只有一个、又写在开头或结尾的，是几天共用
            lo = text.find(block)
            mine = [u for p, u in spots if lo <= p < lo + len(block) and u in pages]
            shared = len(pages) == 1 and not any(text.find(blocks[0][1]) <= p < text.rfind(last) for p, _ in spots)
            e["ticket_url"] = mine[0] if mine else pages[0] if shared else None
        elif len(blocks) > 1 and "免费" in e["tags"] and not e["prices"] and find_prices(text):
            e["ticket_url"] = None  # 「无料入场」的那一场，跟卖票的那一场写在同一条帖子里：链接是卖票那场的
        elif len(blocks) > 1 and e["ticket_url"] and (asks := [m.start() for m in _GOODS_NAME.finditer(text)]) and (lo := text.find(block)) >= 0 and all(text.find(blocks[0][1]) <= p < text.rfind(last) for p in asks) and not any(lo <= p < lo + len(block) for p in asks):
            e["ticket_url"] = None  # 一周的行程，「购票方式:北京·某某in北京」只写在 12 月 31 日那一段里：不是另一天天津那场的
        if len(blocks) > 1 and re.search(r"凭(?:第?[一上]部|[日午]场)[^\n]{0,10}(?:无料|免费)", block):  # 「第二部」「<凭第一部入场凭证【无料观演】>」：下面共用的票价是第一部的
            e.update(prices=[], ticket_url=None, tags=[*dict.fromkeys(["免费", *e["tags"]])])
        key = (e["date"], e["day"], e["start"], name if names else None)
        if len(blocks) > 1 and not day and name and find_venue(block):
            clear.setdefault(e["date"], set()).add(key)
        elif len(blocks) > 1 and not day and not name and not find_venue(block) and not o and clear.get(e["date"]):
            continue  # 「Live时间: 12.26 15:45-16:00」是上面那场里自己几点上台，不是又一场
        if e["prices"] and e["city"] == "日本" and not any(re.search(rf"(?<!\d){p['price']}\s*(?:元|r(?![a-z])|rmb|人民币)", text, re.I) for p in e["prices"]):
            e["prices"] = [{**x, "cur": "日元"} for x in e["prices"]]
        if e["prices"] and (cur := {"香港": "HK$", "澳门": "MOP$"}.get(e["city"] or "")) and not re.search(r"[¥￥]|\d\s*元|RMB|人民币", re.sub(r"\((?:RMB|人民币)\s*\d+\)", "", text, flags=re.I), re.I):  # 「ADV:300(人民币270)」：括号里是折算
            e["prices"] = [{**x, "cur": cur} for x in e["prices"]]
        e["end"] = find_end(block if len(blocks) > 1 else text, s or o, keep_schedule or bool(o))
        if own_post and e["end"] and re.search(rf"(?m)(?:^|[ \t]){e['end'][:2]}:?{e['end'][3:]}[ \t]*[~～][ \t]*$", block if len(blocks) > 1 else text):
            e["end"] = None  # 最后一团 20:20-20:40，下面还有「SPECIAL STAGE / 2040~」：没写几点完
        e["perk"] = find_perk(block if len(blocks) > 1 else text, s or o or slot, e["end"]) or len(blocks) > 1 and find_perk("特典时间:" + _on_day(text, "特典会?", ds[0]), s or o or slot, e["end"]) or None
        if one := one_perk(block if len(blocks) > 1 else text, s or o or slot):
            e["uni"] = one
        if table:
            e["table"] = [[a, b, n] for a, b, n, _ in table]
            if not e["end"] and table[0][0] >= 720 > find_table(block)[0][0]:
                late = table[-1][1]
                for x in _SPAN.finditer(block):  # 「莫莫毕业sp 4:20–5:00」不是团，排期里没有它
                    late = int(x[3]) * 60 + int(x[4]) + 720 if int(x[1]) * 60 + int(x[2]) + 720 == late else late
                e["end"] = f"{late // 60:02d}:{late % 60:02d}"  # 排期写成「1:00–1:15」「4:20–5:00」的，换成下午才看得出几点散场
        out.setdefault(key, e)
    if not (keep_schedule or _SHOW_WORD.search(title)) and any(_SCHEDULE.search(l) for l in [l for l in text.split("\n") if re.search(r"\w", l)][1:3]):
        out = {k: e for k, e in out.items() if e["title"] != title}  # 「某团 / 本周演出情报」：第一行只是团名，这一天的演出叫什么没有说
    base = lambda e: re.sub(r"\d+", "", e["title"])
    listed = re.search(r"(?m)^[^\w\n]*(?:活动|演出)时间[ \t]*:?[ \t]*\n(?:[^\w\n]*\d{1,2}[月./]\d{1,2}[^\n]*\n){2,4}[^\w\n]*(?:活动|演出)?(?:地点|场地|地址)[ \t]*:", text)  # 「活动时间:」下面一天一行，紧接着「活动地点:」只有一处
    if own_post and len({e["venue"] for e in out.values() if e["venue"]}) == 1 and (listed or (tops or len({*map(base, out.values())}) == 1) and (len({e["title"] for e in out.values()}) > 1 or re.search(r"\n[ \t]*\n[^\w\n]*(?:演出|活动)?(?:地点|场地|地址)[ \t]*:[^\n]*(?:\n[ \t]*(?:\n|$)|$)", last))) and (distinct[-1] - distinct[0]).days < len(distinct) and not re.search(r"(?:地点|场地)[^\n:]{0,4}(?:后续|待|未)", text) and len(re.findall(_SPOT_ROW, text)) == 1:
        spot = next(e for e in out.values() if e["venue"])
        for e in out.values():  # 「甲 Vol.17」「甲 Vol.18」两天，全文只写了一处「地点:」
            if not e["venue"] and e["city"] in (None, spot["city"]):
                e["venue"], e["city"] = spot["venue"], spot["city"]
    timed = {(e["date"], e["day"], e["title"]) for e in out.values() if e["start"] or e["open"]}
    done = [e for e in out.values() if e["start"] or e["open"] or (e["date"], e["day"], e["title"]) not in timed]
    full = {(e["date"], e["day"], e["title"], e["city"]): e["start"] for e in done if e["open"] and e["start"]}
    done = [e for e in done if e["open"] or not e["start"] or e["start"] <= full.get((e["date"], e["day"], e["title"], e["city"]), "99")]  # 「特典时间: 12.18 23:10」：入场、开演都写过了，同一天后面又写的钟点不是又一场
    done = [e for e in done if any(e[k] for k in ("start", "open", "venue", "prices", "sale_at", "ticket_url", "ticket_hint")) or "免费" in e["tags"] or _SHOW_WORD.search(e["title"]) or own and _BIG.search(e["title"])
            or re.search(r"[【「『《\[]\s*" + re.escape(e["title"]), text)]  # 除了日期什么都不知道，名字也只是账号名、小标题
    done = [e for e in done if e["city"] or not _ON_AIR.fullmatch(e["venue"] or "")]  # 「地点:B站直播间」：在网上看的；「某某LIVE(B站直播间同步)」照收
    if not keep_schedule:  # 「12.6 / 地点:某某门口 E 桌 / 时间:13:20-14:50」：只说在哪里见面，没说是什么演出
        done = [e for e in done if e["title"] != "未命名场次" or e["prices"] or e["tags"] or e["lineup"] or e["ticket_url"] or solo]
    if own_post and len(done) > 1 and (off := {d.isoformat() for m in re.finditer(r"((?:\d{1,2}月\d{1,2}日[、,，与和及]*)+)的?[^\n,，。\d]{0,10}(?:演出|公演|活动)[^\n,，。\d]{0,6}(?:取消|中止|停止)(?:举[办行])?", text) for _, d in find_event_dates(m[1], ref)}) and off < {e["date"] for e in done}:
        for e in done:  # 「12月7日与12月8日的演出活动决定中止举办」：6 日那天照常
            e["status"] = "cancelled" if e["date"] in off else None if e["status"] == "cancelled" else e["status"]
    if own_post and 1 < len(done) < 5 and all(e["prices"] for e in done) and len(both := [*re.finditer(r"(?m)^[^\w\n]*((?:[两双二三全](?:日|天|场)|\d日)(?:通票|联票|套票|票))[ \t]*:?[ \t]*[¥￥]?(\d{2,4})[ \t]*元?[^\w\n]*$", text)]) == 1:
        for e in done:  # 「两场通票 128」「两日票 148」只写了一处：买哪一天都能选它
            if int(both[0][2]) not in {p["price"] for p in e["prices"]}:
                e["prices"] = [*e["prices"], {"name": both[0][1], "price": int(both[0][2])}]
    if len(done) == len(pages) > 1:  # 一场一个购票页，按顺序配
        for e, u in zip(done, pages):
            e["ticket_url"] = u
    for e in done:
        if (first := e["start"] or e["open"]) and "01:00" <= first < "06:30" and first < (e["end"] or "24") and (e["end"] or first) < "10:00" and not (e["open"] or "").startswith("00:") and not re.search(r"凌晨|通宵|深夜|跨年|次日|(?<![a-z])a\.?m(?![a-z])", text, re.I):
            e.update({k: f"{int(e[k][:2]) + 12:02d}{e[k][2:]}" for k in ("open", "start", "end") if e[k]})  # 「时间:12.12 2:00-5:00」在商场中庭：说的是下午
        if kind := sale_for(text, e["sale_at"], posted_at, e["prices"], "免费" in e["tags"]):
            e["sale_for"] = kind
    return _at_fair(text, done) if _FAIR_TITLE.search(text) else done


_CALLING = re.compile(r"^\W*(?:报名|招募)(?:截止|时间|方式|要求)|招募(?:参演|出演|演出)?(?:团体|地偶|偶像)|(?:征集|招募)参演", re.M)
_PLAN_LINE = re.compile(r"^\W*(\d{1,2})[./](\d{1,2})\s+(" + "|".join(CITIES) + r")\s*[·・]\s*([^\n]*)$", re.M)
_PLAN_HEAD = re.compile(r"^\W*(?:(?:主催|主办)(?:日程|活动|演出|行程)(?:预告|安排|一览)?|(?:近期)?活动预告)\W*$", re.M)
_PLAN_NAME = re.compile(r"[^\w\n]*(?:(20\d\d)[./年])?(\d{1,2})(?:[./](\d{1,2})|月(\d{1,2})日)(?!\d)(-\d{1,2})?\s*(?:\([^)\n]*\))?\s*(.+?)\s*$")


def _untitled(author: str, head: str, spot: str | None, city: str | None, line: str) -> str:
    """日程里还没起名的一行叫什么：标题写着「主办／主催」的才说是谁主催；「近期活动预告」没说是谁办的，只写在哪，🎂 是生诞。"""
    if re.search("主[办辦催]", head):
        return f"{clean_group(author)} 主催演出（名字待公布）"
    said = next(iter(re.findall(r" ([^\W\d_]{2,10}(?:专场|派对|公演|特别场|[祭会夜]))\W*$", line)), None)  # 「12.24 广州·喜邻里 圣诞专场」
    return f"{spot or city or clean_group(author)} {said or ('生诞' if '🎂' in line else '') + '演出'}（名字待公布）"


def parse_plan(text: str, posted_at: dt.datetime, author: str, mentions: list[str] = ()) -> list[dict]:
    """主催提前一个月发的日程：「12.31 广州·喜邻里」一行一场，演出名还没定。plan 记着是谁家的（主催和旗下团体），好跟后来的官宣对上。"""
    ours, text = [norm_name(clean_group(author)), *(n for n in (norm_name(clean_group(x)) for x in mentions) if len(n) >= 3)], right_years(text, posted_at.date())
    out = _wanted(normalize(text), posted_at, author, ours)
    if out:
        return out
    for m in _PLAN_LINE.finditer(normalize(text)):
        d, above = _near(int(m[1]), int(m[2]), posted_at.date()), above if out else next((l for l in m.string[:m.start()].split("\n")[::-1] if re.search(r"[^\W\d年]", l)), "")
        if d:
            where = re.sub(r"[^\w)]+$", "", m[4].split(" ")[0])
            out.append(_blank(title=_untitled(author, above, where, m[3], m[4]), date=d.isoformat(), city=m[3], venue=where or None, tags=["生诞"] if "🎂" in m[4] else [], plan=ours))
    if out or not (m := _PLAN_HEAD.search(normalize(text))):
        return _counted(out) if len(out) >= 3 else []
    rows, bare, year = 0, 0, False
    for l in normalize(text)[m.end():].split("\n"):  # 「主催日程预告：」下面一行一场，只有日子和名字，城市按主催常驻的算
        if not re.search(r"\w", l):
            continue
        if re.fullmatch(r"\W*20\d\d年?\W*", l):  # 单独一行的年份
            year = re.search(r"20\d\d", l)[0]
            continue
        if not (x := _PLAN_NAME.match(l)):
            break
        rows, bare = rows + 1, bare + (not (x[1] or year))
        said = re.sub(r"\s*(?:网页链接.*$|T\.?B\.?A\.?)", "", x[6], flags=re.I)
        box = re.match(r"[【「『](.{4,}?)[】」』]", said)  # 「01月09日 【某某 Vol.39】林林🎂」
        name = clean_title(re.sub(r"[🎂\s]+$", "", box[1] if box else said))
        if box and (y := re.match(r"\s*(?:([^\W\d][\w、&·]{0,15}?)\s*(?:([🎂🥚🎓])|(生[诞誕]祭?|(?:生日|毕业)\s*(?:sp|公演|场)))|(封箱)\W*$)", said[box.end():], re.I)):
            name = f"{name} {y[4] or y[1] + (y[3] or ('毕业公演' if y[2] == '🎓' else '生诞'))}"  # 后面跟着这天是谁的生诞，或者「封箱」
        try:
            d = dt.date(int(x[1] or year), int(x[2]), int(x[3] or x[4])) if x[1] or year else _near(int(x[2]), int(x[3] or x[4]), posted_at.date())
        except ValueError:
            continue
        if not d or d < posted_at.date() or x[5] or re.search(r"予定|未定|待定", name):  # 「02/11-12 活动予定」还没定下来
            continue
        city = next((c for c in CITIES if re.match(rf"{c}(?:市|站)?(?=\W|$)", name)), None)  # 「1.23 太原」「1.3 太原 某某生日SP」
        name = re.sub(rf"^{city}(?:市|站)?\W*", "", name) if city else name
        hall = re.search(r"\(([^()]{2,12}?)[鼠牛虎兔龙蛇马羊猴鸡狗猪]年封箱\)", name)  # 「某某生诞祭(门空间马年封箱)」：在门空间办
        if len(norm_name(name)) >= 4 or not re.search(r"\w", name):  # 只画了几个团的记号、写「???」：名字还没公布
            out.append(_blank(title=name if re.search(r"\w", name) else _untitled(author, m[0], None, city, l), date=d.isoformat(), city=city, venue=hall[1] if hall else None, tags=["生诞"] if re.search("生诞|生日|🎂", l) else [], plan=ours))
    return _counted(out) if rows >= 3 or rows and not bare else []  # 只有一两行、又没写年份的，说不准是什么


def _wanted(text: str, posted_at: dt.datetime, author: str, ours: list[str]) -> list[dict]:
    """主催招团：「2027.1.1主催杭州某某商场地偶拼,报名私信」下面写着演出地点。日子和地方定了，名字和阵容还没有。"""
    head = "\n".join([l for l in text.split("\n") if re.search(r"\w", l)][:3])
    days = {d for _, d in find_event_dates(head, posted_at.date())}
    where = re.search(r"(?:演出|活动)?(?:地点|场地)\s*:\s*([^\n,，。]{2,40})", text)
    if len(days) != 1 or not where or not (_CALLING.search(text) or re.search(r"(?m)^\W*(?:20\d\d[./年])?\d{1,2}[./月]\d{1,2}日?\s*(?:主催|主办)", head)) or not re.search(r"主催|主办|拼盘|地偶", head):
        return []
    day, hall = days.pop(), where[1].strip()
    if not (city := find_city(hall) or venue_city(hall) or find_city(head)) or day < posted_at.date():
        return []
    hall = re.sub(rf"^{city}(?:市|站)?\s*", "", hall[:hall.index("(")] if hall.count("(") > hall.count(")") else hall)
    return [_blank(title=f"{clean_group(author)} 主催演出（名字待公布）", date=day.isoformat(), city=city, venue=hall, tags=["免费"] if re.search(r"无料场|(?:免费|无料)(?:入场|观演|演出)", text) else [], plan=ours, of=1)]


def _counted(out: list[dict]) -> list[dict]:
    for e in out:
        e["of"] = sum((x["date"], x["city"]) == (e["date"], e["city"]) for x in out)  # 这一天在这个城市排了几场
    return out


_ROUNDUP_LINE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})\s+([\u4e00-\u9fff]{2,5})\s+(.+)$|^\s*(\d{1,2})/(\d{1,2})\s*(%s)\s*[【\[](.+?)[】\]]\s*$" % "|".join([*CITIES, *TOWNS]))
_FLAGS = {"🎂": "生诞", "🆓": "免费", "🎸": "带乐队"}


def parse_roundup(raw: str, ref: dt.date) -> list[dict]:
    """揭示板置顶总表：一行一场「12/26 上海 🎂 演出名 [链接]」，链接指向那场的原帖。"""
    out: list[dict] = []
    closed = True
    for part in re.split(r"<br\s*/?>|\n", raw or ""):
        link = re.search(r"href=[\"'](https://(?:m\.)?weibo\.c(?:om|n)/[^\"']+)[\"']", part)
        line = re.sub(r"\s*网页链接\s*$", "", html_to_text(part))
        if m := _ROUNDUP_LINE.match(line):
            m = [m[0], *(m.groups()[:4] if m[1] else m.groups()[4:])]
            d = _near(int(m[1]), int(m[2]), ref)
            if not d:
                continue
            tags = [v for k, v in _FLAGS.items() if k in m[4]]
            title = re.sub(r"^[【\[]([^【】\[\]]+)[】\]]$", r"\1", m[4].strip())
            title = re.sub(r"^[^\w(（【「『\u3040-\u9fff]+|[\s\ufe0f\u20e3]+$", "", re.sub(r"\d\ufe0f?\u20e3|[🎂🆓🎸]", "", title))
            out.append(_blank(title=title, date=d.isoformat(), city=m[3], tags=tags))
        elif not (out and not closed and line):
            closed = True
            continue
        else:  # 名字太长折到了下一行
            out[-1]["title"] = f"{out[-1]['title']} {line}".strip()
        closed = bool(link) or bool(m and re.match(r"[【\[]", re.sub(r"^\s*\d{1,2}/\d{1,2}\s*[\u4e00-\u9fff]{2,5}\s*", "", line)))
        if link:
            out[-1]["detail_url"] = link[1]
    seen, uniq = set(), []
    for e in out:  # 开头「推荐」区会和正文重复
        k = (e["date"], e["city"], norm_name(e["title"]))
        if len(e["title"]) >= 2 and k not in seen:
            seen.add(k)
            uniq.append(e)
    few = "一览" in (raw or "")[:80] and len(uniq) > 1 and sum("detail_url" in e and bool(e["detail_url"]) for e in uniq) > 1  # 一个地区的一览，常常只有两三场
    return uniq if len(uniq) >= 5 or few else []


# ---------------------------------------------------------------- 审批公示

# 各地「营业性演出准予许可决定」字段大同小异，按标签取值，不依赖具体网页结构。
_APPROVAL_LABELS = {
    "title": ("演出名称", "节目名称", "项目名称", "活动名称"),
    "organizer": ("举办单位", "申请单位", "主办单位", "申报单位", "演出经纪机构", "申请人"),
    "venue": ("演出场所名称", "演出场所", "演出地点", "场所名称", "演出场地"),
    "dates": ("本地演出日期", "演出日期", "演出时间", "演出起止日期"),
    "doc_no": ("批准文号", "批文号", "许可证号", "许可文号", "备案号", "文号", "证号"),
    "performers": ("演员名单", "演出人员名单", "参演人员", "主要演员"),
    "headcount": ("演员人数", "演出人数"),
    "shows": ("演出场次", "场次"),
    "decided": ("批准日期", "决定日期", "批复日期", "发证日期", "公示日期"),
}
_ALL_LABELS = sorted((l for ls in _APPROVAL_LABELS.values() for l in ls), key=len, reverse=True)
_LABEL_RE = re.compile(r"(?:^|[\s,，;；|])(" + "|".join(_ALL_LABELS) + r")(?:[(（][^)）\n]{0,12}[)）])?\s*[:\s|]\s*")
_ID_NO = re.compile(r"(?<![A-Za-z0-9])(?:\d{17}[\dXx]|[A-Z]{1,2}\d{7,9})(?![A-Za-z0-9])")


def parse_approval(text: str) -> dict | None:
    """一份批文正文 → {title, organizer, venue, dates[], doc_no, performers[]...}。证件号一律丢弃。"""
    text = _ID_NO.sub("", normalize(text))
    hits = list(_LABEL_RE.finditer(text))
    got: dict = {}
    for i, m in enumerate(hits):
        value = text[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        key = next(k for k, ls in _APPROVAL_LABELS.items() if m[1] in ls)
        value = value.strip(" \n:|,，;；")
        if key != "performers":
            value = value.split("\n")[0].strip()
        if value and key not in got:
            got[key] = value
    if not got.get("title"):
        m = re.search(r"准予许可决定\s*[(（](.{3,60}?)[)）]\s*(?:\n|$)", text)
        if not m:
            return None
        got["title"] = m[1]
    got["title"] = got["title"].strip("“”\"' ")
    got["dates"] = _date_range(got.get("dates", ""))
    got["performers"] = split_names(got.get("performers", ""))
    got["city"] = find_city(got.get("venue"), got.get("organizer"), text)
    return got


def _date_range(s: str) -> list[str]:
    found = []
    for m in re.finditer(r"(20\d\d)\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})", s):
        try:
            found.append(dt.date(int(m[1]), int(m[2]), int(m[3])))
        except ValueError:
            pass
    if len(found) == 2 and re.search(r"至|到|~|—|-{2,}|\s-\s", s) and 0 < (found[1] - found[0]).days <= 14:
        found = [found[0] + dt.timedelta(days=i) for i in range((found[1] - found[0]).days + 1)]
    return sorted({d.isoformat() for d in found})


# 「千禧偶像回忆杀」这类怀旧拼盘、翻唱演唱会，名字里有「偶像」但不是地偶
_BAND = re.compile(r"少女乐队|乐队专场|(?<![a-z])band\s*only(?![a-z])|音乐番|rock\s*专场|摇滚专场|(?<![a-z])kuria(?![a-z])", re.I)  # 乐队的场
_NOT_IDOL = re.compile(_BAND.pattern + r"|街舞(?:赛|比赛|大赛|挑战赛)|少儿街舞|回忆杀|致敬|翻唱|华语乐团|金曲|虚拟偶像|love\s*live", re.I)


def other_night(title: str, text: str, lineup: list[str]) -> bool:
    """办地偶拼盘的主办，也办「跨年金曲晚会」这样的流行歌之夜：名字是这一类，一个团也没写，通篇没提偶像和特典。"""
    singer = "巡演" in f"{title}{text}" and len(set(re.findall(r"歌手|词曲作者|唱作人|音乐制作人|音乐人", text))) > 1  # 「某某,歌手,词曲作者…2026巡演」：一位歌手的巡演
    return (singer or bool(_NOT_IDOL.search(title))) and not lineup and not re.search(r"偶像|地偶|idol|アイドル|chika|特典|チェキ", text, re.I)


# 账号简介像主办方：既说自己做偶像，又说自己是事务所、厂牌、主办
_ORG_BIO = re.compile(r"(?=.*(?:偶像|地偶|idol))(?=.*(?:事务所|厂牌|主办|主催|制作|剧场|拼盘|运营))", re.I | re.S)
_NOT_ORG_BIO = re.compile(r"虚拟偶像|成员$|队长$|练习生|粉丝|后援|超话主持|(?:旗下|所属)[^\s:@|｜，,。]{1,12}(?:团体?|组合)")


def is_organizer_bio(bio: str) -> bool:
    return bool(_ORG_BIO.search(bio)) and not _NOT_ORG_BIO.search(bio) and not is_overground(bio)


_MERCH_HEAD = re.compile(r"(?:周[边邊]|物[贩販])\W{0,2}(?:情[报報]|信息|内容|解禁|公开|[贩販]售|预售|通[贩販]|上架|一览|介绍|开催|開催)")
_GOODS = re.compile(r"一番[赏賞]|扭蛋(?!机?姬)|盲盒|团T|T恤|周边|宿题|(?<![a-z])(?:merch|goods)(?![a-z])|通贩|贩售|物贩|写真集|应援物|[年季月]卡|Official Goods|"
                    r"(?:特典|切奇|拍立得|合影|入场|购票|观演)\S{0,6}\s*(?:安排|公告|须知|说明|规则|规定|流程|预约|提醒|通知|价目|一览)", re.I)  # 卖周边、卖年卡、讲特典会怎么排的帖子，不是演出


def is_goods(title: str) -> bool:
    return bool(_GOODS.search(title))


def is_band(title: str) -> bool:
    return bool(_BAND.search(title))


def band_night(title: str, lineup: list[str], text: str = "") -> bool:
    """乐队的场：名字就是这么起的；上台的一半以上自己写着是乐队；名字里写着乐队，通篇没提偶像和特典。"""
    bands = sum(bool(re.search(r"乐队|樂隊", n)) and len(re.sub(r"乐队|樂隊|ACG|J-?ROCK|二次元|参演|特邀|[\W_]", "", n, flags=re.I)) > 1 for n in lineup)
    if re.search(r"术力口|vocaloid|ボカロ|ボーカロイド", title, re.I) and not re.search(r"偶像|地偶|idol|アイドル|chika|特典|チェキ|女团", text, re.I):
        return True  # 「某某Live 3.0 术力口专场」：翻唱虚拟歌手的乐队夜
    return is_band(title) or bands > 1 and bands * 2 >= len(lineup) and not re.search(r"地下偶像|地偶|女团", text) or bool(text) and bool(re.search(r"乐队|樂隊", title) or re.search(r"乐队.{0,2}专场", text)) and not re.search(r"偶像|地偶|idol|アイドル|chika|特典|チェキ|女团", text, re.I)


def is_band_account(author: str, text: str = "") -> bool:
    """名字里写着乐队，或者给自己打「#某某乐队#」标签的账号。"""
    me = norm_name(author)
    tags = re.findall(r"#([^#\n]{2,20}?)[ \t]*(?:乐队|樂隊|バンド|band)#", text, re.I)
    return bool(re.search(r"乐队|樂隊", author)) or is_band(author) or any(len(n := norm_name(x)) >= 3 and n in me for x in tags)


# 团体每周发的行程汇总：标题是「本周行程」，不是场次名
_SCHEDULE = re.compile(r"^\W*(?:往期|过往|历史)(?:的)?(?:行程|活动|演出)|(?:本|这|下)(?:周末?|月)(?![一二三四五六日天]).{0,16}(?:活动|演出|行程|安排|情报|日程|公告|预告|计划)|^(?:本|这|下)周\W*$|程安排\W*$|电切预约|(?:公共|公开|行程|活动|演出)日历|行程(?:表|一览|汇总)")


# 48 系、坂道系和天偶的识别词，标题和发帖人都看
_OVERGROUND = re.compile(
    r"(?<![a-z])(?:snh|gnz|bej|ckg|shy|cgt|akb|ske|nmb|hkt|ngt|stu|jkt|bnk|cgm|mnl|klp)[\s\-]*48|48\s*系|丝芭|"
    r"(?:乃木|[樱桜櫻]|日向|[榉欅])坂|坂道系|天偶|天上偶像|时代少年团|tf\s*家族|tfboys", re.I)


def is_overground(*texts: str | None) -> bool:
    return any(_OVERGROUND.search(unicodedata.normalize("NFKC", t or "")) for t in texts)


# others.json 是核实过的另一个圈子的名录：a 账号全名，n 团名，t 场次系列
_BOOK = {k: {x for x in v if x.strip()} for k, v in json.loads((Path(__file__).parent / "others.json").read_text("utf-8")).items()}  # 空的一项谁都对得上，不要
_HE = re.compile(r"(?<!女)男(?:子|性)?(?:地下|地偶|偶像|[爱愛]豆)|(?:地下|偶像|地偶|[组組]合)\s*男(?:子|[团團]|偶像)|男(?:子|性)(?:[组組]合|[团團])|男アイドル|メンズ(?:地下|アイドル)|メン地下", re.I)
_SHE = re.compile(r"女(?:子|性)?(?:地下|地偶|偶像|[爱愛]豆|[团團]|[组組]合)|少女|女[仆僕]|女アイドル|ガールズ")
_ASKED = re.compile(r"(?:嘉[宾賓]|特邀|[诚誠]邀|ゲスト|feat\.?|guests?)[^\n,，。!！]{0,6}?女(?:子|性)?(?:地下)?(?:偶像)?(?:[团團]|[组組]合)|女[仆僕](?=之|[装裝服]|主[题題]|[风風]|day)", re.I)  # 请来的女团、穿的女仆装，说的不是主办这一边


def for_him(s: str) -> bool:
    """写明是男地偶的。同一段里也写着自己是女团的，不算。"""
    return bool(_HE.search(s)) and not _SHE.search(_ASKED.sub(" ", s))


def _his(name: str) -> bool:
    """账号全名对得上，或者写成「成员_团名」。"""
    return norm_name(name) in _BOOK["a"] or any(len(n := norm_name(x)) >= 4 and n in _BOOK["n"] for x in re.split(r"[_\-]", name)[1:])


def is_other(author: str = "", bio: str = "", text: str = "", mentions=(), names=(), title: str = "") -> bool:
    """男地偶的账号、帖子或场次：看账号名单、简介和正文的自称、请的都是谁。"""
    if norm_name(author) in _BOOK["a"] or any(t in norm_name(title) for t in _BOOK["t"]):
        return True
    if for_him(bio) or for_him(f"{title}\n{text}"):
        return True
    his, them = sum(map(_his, set(mentions))), sum(norm_name(n) in _BOOK["n"] or _his(n) for n in names)
    return bool(his) and his * 3 >= len(set(mentions)) or bool(them) and them * 2 >= len(names)


def is_hers(text: str, names: list[str], known_groups: set[str], hosts: set[str]) -> bool:
    """来路不明的场次要有凭据才收：写明是女团，阵容里有认得的团，或者名单上的主催办的。"""
    hit = sum(norm_name(n) in known_groups for n in names)
    nt = norm_name(text)
    return bool(_SHE.search(text) or "她们" in text) or bool(hit) and hit * 3 >= len(names) or any(n in nt for h in hosts for n in _own_words(h))


def _own_words(name: str) -> list[str]:
    """账号名里独有的部分：绮丽偶像日KileFestivalCity → 绮丽偶像日、kilefestivalcity。"""
    n = re.sub(r"(?:地下)?(?:偶像)?(?:事务所|团体|企划|计划)|地下偶像|地偶", " ", norm_name(clean_group(name)))
    return [w for w in re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]{4,}|[a-z0-9]{5,}", n) if w > "z" or len(re.sub("house|works|factory", "", _COMMON.sub("", w))) >= 4]


def his_names() -> set[str]:
    return _BOOK["n"]


# 明确是地偶的说法，出现就算。单独一个「偶像」「idol」「生诞」歌手和天偶也用，只算半个证据
_CHIKA = re.compile(r"地下偶像|地偶|地下アイドル|偶像\s*(?:日|祭|拼盘|纪|之夜|派对|party|live|fes)|"
                    r"idol[\s\-·]*(?:live|fes|party|world|in\s|day|night)|生诞祭.{0,12}(?:live|fes|拼盘)|(?:live|fes|拼盘).{0,12}生诞祭", re.I)
IDOL_WORDS = re.compile(r"偶像|idol|アイドル|生诞|公演祭|kawaii|卡哇伊", re.I)


def idol_score(text: str, names: list[str], known_groups: set[str], organizers: set[str], title: str | None = None) -> tuple[int, list[str]]:
    """批文、秀动里混着大量普通演出和天偶，用地偶用语、已知团体名和主催名判断。≥2 视为地偶。"""
    why = []
    score = 0
    if _NOT_IDOL.search(title or text) or is_overground(title or text) or is_other(names=names, title=text):
        return 0, ["不是地偶"]
    if _CHIKA.search(text):
        score += 2
        why.append("含地偶关键词")
    elif IDOL_WORDS.search(text):
        score += 1
        why.append("含偶像字样")
    hit = [n for n in names if norm_name(n) in known_groups]
    if hit:
        own = len(names) <= 2 and re.search(r"one\s*man|anniversary|周年|生[诞誕]|生日(?:公演|专场|live|sp|祭)", title or text, re.I) and "乐队" not in (title or text)  # 专场只写自己一个名字
        score += min(len(hit), 3) + bool(own)
        why.append("已知团体 " + "、".join(hit[:3]))
    nt = norm_name(text)
    org = [o for o in organizers if len(norm_name(o)) >= 2 and norm_name(o) in nt]
    if org:
        score += 2
        why.append("主催 " + "、".join(org[:2]))
    return score, why


# ---------------------------------------------------------------- 判重

_VARIANTS = str.maketrans("則雲軌跡時夢電極緋戀無響綺華樂團閃愛願實蘭羅聲島見異龍藍銀風葉靈絆發場號館黃潛廳樓藝楓ø", "则云轨迹时梦电极绯恋无响绮华乐团闪爱愿实兰罗声岛见异龙蓝银风叶灵绊发场号馆黄潜厅楼艺枫o")


@functools.lru_cache(50000)
def norm_name(s: str) -> str:
    """忽略大小写、标点、繁简差异。青苔法則 = 青苔法则。"""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s or "")).lower().translate(_VARIANTS)


def _title_key(t: str) -> tuple[str, set[str]]:
    t = re.sub(r"day\s*\.?\s*\d(?!\d)|20\d\d年?", "", unicodedata.normalize("NFKC", t), flags=re.I)
    return norm_name(t), {n.lstrip("0") for n in re.findall(r"\d+", t)} | {str(int(unicodedata.numeric(c))) for c in t if "Ⅰ" <= c <= "Ⅻ"}


_PART = re.compile(r"(昼|日场|第?一部(?!分)|\bday\s*time)|(夜场|(?<![安诞年])夜公演|夜の部|夜部|第?二部|\bnight\s*time|(?<=[\s【\[(~・·])夜(?=[\s】\])~]|$))", re.I)


def _vol(t: str) -> str | None:
    t = unicodedata.normalize("NFKC", t)
    m = re.search(r"\bvol\W{0,2}0*(\d+)", t, re.I) or re.search(r"第\s?0*(\d+)", t)
    return m and m[1]


def _part(t: str) -> int | None:
    m = _PART.search(unicodedata.normalize("NFKC", t))
    return m and m.lastindex


_COMMON = re.compile(r"(?:idols?|live|fes|stars?|project|studio|media|music|entertainment|production|party|more)+|偶像|偶像团体|动漫展")  # 账号名里的这些词谁都用


def _names_in(e: dict, title: str) -> bool:
    """专场：一边只写了团体名或主办名，另一边的演出名里正好有它。"""
    by = [s["author"] for s in e.get("sources") or [] if s["kind"] in ("主催", "团体")]
    who = [n for x in by for n in re.split(r"[_\s]|official", x, flags=re.I)] + (e["lineup"] if len(e["lineup"]) <= 2 else [])
    return any(len(n) >= 4 and n in title and not _COMMON.fullmatch(n) for n in map(norm_name, who))


def apart(a: dict, b: dict) -> bool:
    """名字一样，场地、开演时间和阵容全都不同：是同一晚分在几个场馆办的，各卖各的票。"""
    va, vb = norm_name(a.get("venue")), norm_name(b.get("venue"))
    la, lb = {norm_name(x) for x in a["lineup"]}, {norm_name(x) for x in b["lineup"]}
    return bool(a.get("start") and b.get("start") and a["start"] != b["start"] and va and vb and va not in vb and vb not in va
                and min(len(la), len(lb)) >= 5 and len(la & lb) * 10 <= min(len(la), len(lb)))


_CUT = r"\s&+/|~～:：,，、。.!！?？\"'“”‘’()（）\[\]【】「」『』《》<>〈〉·・×—-"
_FETE = re.compile(rf"([^{_CUT}](?:[^{_CUT}]| (?=[^{_CUT}])){{0,30}}?)[\s·・~～-]*(?:20\d\d年?|'?2\d)?\s*(?:(?P<born>生日|生诞|生誕|诞生|誕生|happy\s*birthday|birthday|b-?day)|(?:第?(?:[\d一二两三四五六七八九十]+|1st|2nd|3rd|\dth)\s*)?(?:周年|週年|anniversary|anniv))", re.I)
_WITH = re.compile(rf"([^{_CUT}、]{{1,16}})(?:\s*[&+、×]\s*|\s+[xX]\s+)$")
_LOOSE = {"合同", "联合", "双人", "联名", "特别", "个人", "首次", "成立", "结成", "出道", "team", "group", "official", "idol", "the", "live", "oneman", "special", "happy", "member"}


def fete(title: str) -> dict[bool, set[str]]:
    """「黑塔Kuroto&鱼鱼 生诞祭2027」「波子汽水 2nd Anniversary」：True 是谁的生诞，False 是哪个团的周年。"""
    if "名字待公布" in title:  # 「成都 生诞演出」：谁的生诞还没说
        return {}
    title = re.sub(r"(?<=[^\W\d_])\s*(?:1st|2nd|3rd|\dth)\s*(?=anniv)", " 1", unicodedata.normalize("NFKC", title), flags=re.I)
    title, out = re.sub(r"20\d\d年?|'2\d(?!\d)", " ", title), {}
    for m in _FETE.finditer(title):
        names, i = [m[1]], m.start(1)
        while (p := _WITH.search(title[:i])) and not re.search(r"周年|週年|anniv|生[诞誕日]|birthday|fes|live|vol", p[1], re.I):  # 几位合办的
            names.append(p[1])
            i = p.start(1)
        for n in names:
            who = re.findall(r"[a-z0-9]{3,}|[^\W\da-z_]{2,}", norm_name(re.sub(r"^\d+\s+|[\d一二两三四五六七八九十]+$", "", n.strip())))
            out.setdefault(bool(m["born"]), set()).update(w for w in who if w not in _LOOSE and not w.isdigit())
    return {k: who for k, who in out.items() if who}


def feted(a: str, b: str) -> bool | None:
    """两个名字说的是不是同一位的生诞、同一个团的周年；有一边不是这类演出的是 None。"""
    x, y = fete(a), fete(b)
    if not x or not y:
        return None
    k = next((k for k in (True, False) if k in x and k in y), None)
    return k is not None and any(p == q or min(len(p), len(q)) >= (4 if p.isascii() and q.isascii() else 2) and (p in q or q in p) for p in x[k] for q in y[k])


def _goods(e: dict) -> str | None:
    """卖的是哪一件：微博购的商品号、秀动的场次号。店铺首页、表单这些不算。"""
    m = re.search(r"shop\.sc\.weibo\.com/.*[?&]iid=(\d{9,})|showstart\.com/event/(\d+)", buy_page(e.get("ticket_url")) or "")
    return m and m[0]


def is_fair(name: str) -> bool:
    """漫展，或者漫展自己的账号。"""
    return bool(_FAIR_TITLE.search(unicodedata.normalize("NFKC", name or "")))


def fair_name(e: dict) -> str:
    """漫展叫什么：「40th广州萤火虫漫展」「萤火虫动漫游戏嘉年华·广州站 地下偶像」都是「萤火虫」。"""
    t = norm_name(re.split(r"动漫(?:\w{0,3}嘉年华|展|节)|漫展|同人展", unicodedata.normalize("NFKC", e["title"]))[0]) if _FAIR_TITLE.search(e["title"]) else ""
    return _fair_word(t, e.get("city"))


def _fair_word(t: str, city: str | None) -> str:
    return re.sub(r"第?\d+(?:st|nd|rd|th|届)|20\d\d年?|元旦|新年|跨年|国庆|五一|暑假|寒假|第一次", "", t).replace(city or " ", "")


def to_fair(words: str, name: str, city: str | None) -> bool:
    """行程里那天写的，是不是去这个漫展：「40th广州萤火虫漫展」「1月1日 萤火虫【广州】」「1/1(五)广州元旦萤火虫」。"""
    t = norm_name(re.sub(r"^\W*(?:周|星期)?[一二三四五六日天]\W+", "", words))
    return bool(re.search(re.escape(name) + r"(?:sp|\d|[\u4e00-\u9fff]){0,6}?(?:漫展|动漫|嘉年华|同人展)", t)) or _fair_word(re.sub(r"(?:互动|主|副)?舞台", "", t), city) == name


def fairs(text: str, ref: dt.date) -> list[tuple[str, str]]:
    """行程里写着去漫展的那几段：[(哪天, 那一段)]。一天一段的，日期后面、下一个日期前面是一段；全文只说了一天的，整条都算。"""
    text, out, days, block = normalize(text), [], set(), []
    if not _FAIR_TITLE.search(text):
        return []
    if len(only := days_said(text, ref)) == 1:
        return [(min(only).isoformat(), text)]
    parts = [(x, days_said(x, ref)) for x in re.split(r"(?m)^[^\w\n]{6,}$", text) if x.strip()]
    if sum(bool(d) for _, d in parts) > 1 and all(len(d) < 2 for _, d in parts):  # 一段一场、中间隔着「•·····⭑·····•」：场次的名字写在「时间:1月2日」上面，也是这一段的
        return [(min(d).isoformat(), x) for x, d in parts if d and _FAIR_TITLE.search(x)]
    for line in [*text.split("\n"), None]:
        if when := days_said(line, ref) if line is not None else {None}:
            out += [(d.isoformat(), "\n".join(block)) for d in sorted(days)]
            days, block = when, []
        block.append(line)
    return [x for x in out if _FAIR_TITLE.search(x[1])]


_ONLY_SP = re.compile(r"(?![^\n]*(?:vol|[「『《]))[^|]{1,14}(?:生日|生[诞誕]|毕业)\s*sp", re.I)  # 「莫莫生日sp」：只是整场里她们那一段
_BIG_CITIES = ("上海", "北京", "广州", "深圳", "成都", "重庆", "杭州", "武汉", "南京")  # 一家商场里几个厅同时开演也常有


def same_event(a: dict, b: dict) -> bool:
    """不同账号转发、揭示板总表、秀动上架都会提到同一场，合并成一条。"""
    if a["date"] != b["date"] or (a.get("city") and b.get("city") and a["city"] != b["city"]):
        return False
    if a.get("plan") or b.get("plan"):  # 日程里先占位的：跟正式公布的怎么对，另有规矩（engine.covers）
        return bool(a.get("plan") and b.get("plan")) and (a["title"], a["city"], norm_name(a.get("venue")), a.get("wing") or "") == (b["title"], b["city"], norm_name(b.get("venue")), b.get("wing") or "") and (a.get("act") or b.get("act") or a["plan"][0] == b["plan"][0])  # 「喜邻里 演出（名字待公布）」：两家主催都排了，各算各的
    if a.get("detail_url") and a.get("detail_url") == b.get("detail_url"):
        return True
    (ta, na), (tb, nb) = _title_key(a["title"]), _title_key(b["title"])
    va, vb = norm_name(a.get("venue")), norm_name(b.get("venue"))
    sharp = bool(a.get("start")) and a.get("start") == b.get("start")
    here = sharp and bool(va and vb) and (va in vb or vb in va)  # 同一个场地、同一分钟开演
    if na and nb and not na & nb:  # 「mini Vol.220」和「mini Vol.224」同天同城，是两场；连场地和时间都一样，才是一边把期数写错了
        return here and re.sub(r"\d", "", ta) == re.sub(r"\d", "", tb)
    if sharp and a.get("city") == b.get("city") not in (None, *_BIG_CITIES) and len(min(x := [re.sub(rf"^{a['city']}市?", "", v) for v in (va, vb)], key=len)) >= 4 and (x[0] in x[1] or x[1] in x[0]) and ({*map(norm_name, a["lineup"])} & {*map(norm_name, b["lineup"])} or not (a["lineup"] and b["lineup"]) or any(_ONLY_SP.fullmatch(x["title"]) for x in (a, b))) and not (_vol(a["title"]) and _vol(b["title"]) and _vol(a["title"]) != _vol(b["title"])):
        return True  # 小城市里同一处、同一分钟开演：「某市万达广场」「某市市万达广场2号门内舞台」，两个团各起各的名字
    for f in (_vol, _part):  # 「2周年 Vol.3」和「2周年 Vol.4」、昼公演和夜公演
        if (x := f(a["title"])) and (y := f(b["title"])) and x != y:
            return False
    if not (a.get("start") and b.get("start")) and (x := _half_of(a.get("day"))) and (y := _half_of(b.get("day"))) and x != y:
        return False  # 「1月17日(午场)」「1月17日(晚场)」各发一条，钟点都还没说：是两场
    if sharp and (_names_in(a, tb) or _names_in(b, ta)) or here and (_vol(a["title"]) and _vol(a["title"]) == _vol(b["title"]) or a["lineup"] and {*map(norm_name, a["lineup"])} == {*map(norm_name, b["lineup"])}):  # 同一处、同一分钟开演、阵容一个不差：只是名字写得不一样
        return True
    if here and va == vb and a.get("end") and a["end"] == b.get("end") and {*map(norm_name, a["lineup"])} & {*map(norm_name, b["lineup"])}:
        return True  # 同一处、同一分钟开演、同一分钟结束，又有同一个团：主催的节目单和团体自己起的名字不一样
    if all(x.get("start") and x.get("end") and is_fair(x["title"]) for x in (a, b)) and a["start"] < b["end"] and b["start"] < a["end"] and a.get("city") and a["city"] == b.get("city") and len(x := fair_name(a)) >= 2 and x == fair_name(b):
        return True  # 漫展的舞台 13:00-17:00，团体写自己在展区 09:00-17:00：同一个漫展
    if a.get("start") and b.get("start"):
        ha, hb = (int(x["start"][:2]) * 60 + int(x["start"][3:]) for x in (a, b))
        if abs(ha - hb) >= 120:  # 昼夜两场
            return False
        if apart(a, b):
            return False
        if ta == tb and na & nb and len(ta) >= 6:  # 演出名和期数都一样，只是各家写的时间场地不同
            return True
        if ha != hb and va and vb and va not in vb and vb not in va and SequenceMatcher(None, va, vb).ratio() < 0.6:
            return False  # 同名企划在同城两个场地各办一场
    if (g := _goods(a)) and g == _goods(b) and not ((x := set(stages(a.get("venue") or ""))) and (y := set(stages(b.get("venue") or ""))) and not x & y):
        return True  # 卖的是同一张票
    la, lb = {norm_name(x) for x in a["lineup"]}, {norm_name(x) for x in b["lineup"]}
    if all(re.search(r"(?i)off\s*会", x["title"]) for x in (a, b)) and {s["author"] for s in a.get("sources") or () if s["kind"] == "团体"} & {s["author"] for s in b.get("sources") or () if s["kind"] == "团体"}:
        return True  # 同一个团先说「甲×乙 Special off会」，后来又发「甲&乙包饺子OFF会」：一天只办一回
    who = feted(a["title"], b["title"])
    if who and not (la and lb and not la & lb and va and vb and va not in vb and vb not in va):
        return True  # 同一天、同一位的生诞，不管后来给公演起了什么名字
    if any(len(t) >= 4 and v != t and v.startswith(t) for t, v in ((ta, vb), (tb, va))):
        return True  # 团体说自己在「某某漫展(会展中心)」有演出，就是漫展的那一场
    if a.get("city") and a["city"] == b.get("city"):
        if len(x := fair_name(a)) >= 2 and x == fair_name(b):
            return True  # 同城同一天的同一个漫展，各家写的名字长短不一
        if any(is_fair(e.get("venue") or "") and len(k := fair_name(f)) >= 2 and to_fair(e["venue"], k, f["city"]) for e, f in ((a, b), (b, a))):
            return True  # 团体写在「某某漫展(会展中心)」的那一场；漫展那边已经改叫「某某漫展 偶像拼盘」了
    if ta and tb and (ta == tb or (min(len(ta), len(tb)) >= 5 and (ta in tb or tb in ta))):
        return True
    if any(len(x) >= 2 and x == norm_name(re.split(r"[|~:]", t["title"])[0]) for x, t in ((ta, b), (tb, a))):
        return True  # 「合群」和「合群|跨年饺子大会」
    if va and vb and (va in vb or vb in va) and a.get("start") and a.get("open") and (a["start"], a["open"]) == (b.get("start"), b.get("open")):
        return True  # 同一个场地、开场开演一分不差，只是各家起的名字不同
    if sharp and a.get("open") and a["open"] == b.get("open") and (x := set(stages(a.get("venue") or ""))) and (y := set(stages(b.get("venue") or ""))) and (x <= y or y <= x) and at_hall(a["venue"], b["venue"]):
        return True  # 「某某 5号馆(又又中心)」和「某某 5号馆」； 「某市某路2-68号某城12F 聚一场8号馆」和「上海 · 聚一场8号馆(某城12F)」：场馆名认得出是同一处
    if va == vb and len(va) >= 12 and not (la and lb and not la & lb) and not a.get("start") and not b.get("start") and not a.get("open") and not b.get("open"):
        return True
    if not (va and vb and (va in vb or vb in va or at_hall(a["venue"], b["venue"]))):  # 照团体自己的行程并进来的，一晚赶两场的两边都有她们：不在同一处的，只比主催公布的
        la, lb = (l - {norm_name(n) for k in ("came", "met") for n in x.get(k) or ()} for l, x in ((la, a), (lb, b)))
    if len(la) >= 3 and len(lb) >= 3 and len(la & lb) / min(len(la), len(lb)) >= 0.6:
        return True
    return who is not False and SequenceMatcher(None, ta, tb).ratio() >= (0.75 if na & nb else 0.8)
