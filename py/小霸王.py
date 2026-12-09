# -*- coding: utf-8 -*-
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from base.spider import Spider

_BASE = "https://www.yikm.net"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://www.yikm.net/",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
_DEFAULT_PIC = "https://www.yikm.net/f.png"

_CATS = [
    ("FC", "/nes?tag=0&e=0&page="),
    ("SFC", "/nes?tag=&e=5&page="),
    ("街机", "/nes?tag=9&e=&page="),
    ("GBA", "/nes?tag=&e=2&page="),
    ("NDS", "/nes?tag=&e=7&page="),
    ("MD", "/nes?tag=&e=3&page="),
    ("DOS", "/nes?tag=&e=6&page="),
]

_FILTERS = {
    "FC": [
        ("全部", "/nes?tag=0&e=0&page="),
        ("FC高清", "/nes?tag=&e=4&page="),
        ("动作冒险", "/nes?tag=2&e=0&page="),
        ("小游戏", "/nes?tag=8&e=0&page="),
        ("飞行射击", "/nes?tag=3&e=0&page="),
        ("格斗", "/nes?tag=4&e=0&page="),
        ("棋牌", "/nes?tag=5&e=0&page="),
        ("射击", "/nes?tag=6&e=0&page="),
        ("运动比赛", "/nes?tag=7&e=0&page="),
        ("角色扮演", "/nes?tag=10&e=0&page="),
    ],
    "SFC": [
        ("全部", "/nes?tag=&e=5&page="),
        ("汉化", "/nes?tag=汉化&e=5&page="),
        ("平台", "/nes?tag=平台&e=5&page="),
        ("策略", "/nes?tag=策略&e=5&page="),
        ("混合", "/nes?tag=混合&e=5&page="),
        ("动作", "/nes?tag=动作&e=5&page="),
        ("角色扮演", "/nes?tag=角色扮演&e=5&page="),
        ("射击", "/nes?tag=射击&e=5&page="),
        ("运动", "/nes?tag=运动&e=5&page="),
        ("格斗", "/nes?tag=格斗&e=5&page="),
        ("休闲", "/nes?tag=休闲&e=5&page="),
        ("冒险", "/nes?tag=冒险&e=5&page="),
        ("教育", "/nes?tag=教育&e=5&page="),
        ("赛车", "/nes?tag=赛车&e=5&page="),
        ("模拟", "/nes?tag=模拟&e=5&page="),
        ("其他", "/nes?tag=其他&e=5&page="),
    ],
    "街机": [
        ("全部", "/nes?tag=9&e=&page="),
        ("动作冒险", "/nes?tag=动作&e=1&page="),
        ("射击", "/nes?tag=射击&e=1&page="),
        ("赛车", "/nes?tag=赛车&e=1&page="),
        ("格斗", "/nes?tag=格斗&e=1&page="),
        ("体育", "/nes?tag=体育&e=1&page="),
        ("益智游戏", "/nes?tag=益智&e=1&page="),
        ("其他", "/nes?tag=其他&e=1&page="),
    ],
    "GBA": [
        ("全部", "/nes?tag=&e=2&page="),
        ("动作", "/nes?tag=动作&e=2&page="),
        ("冒险", "/nes?tag=冒险&e=2&page="),
        ("角色扮演", "/nes?tag=角色扮演&e=2&page="),
        ("运动", "/nes?tag=运动&e=2&page="),
        ("策略", "/nes?tag=策略&e=2&page="),
        ("格斗", "/nes?tag=格斗&e=2&page="),
        ("射击", "/nes?tag=射击&e=2&page="),
        ("赛车", "/nes?tag=赛车&e=2&page="),
        ("体育", "/nes?tag=体育&e=2&page="),
        ("益智游戏", "/nes?tag=益智&e=2&page="),
        ("模拟", "/nes?tag=模拟&e=2&page="),
    ],
    "NDS": [
        ("全部", "/nes?tag=&e=7&page="),
        ("角色扮演", "/nes?tag=角色扮演&e=7&page="),
        ("动作角色扮演", "/nes?tag=动作角色扮演&e=7&page="),
        ("模拟角色扮演", "/nes?tag=模拟角色扮演&e=7&page="),
        ("动作游戏", "/nes?tag=动作游戏&e=7&page="),
        ("冒险游戏", "/nes?tag=冒险游戏&e=7&page="),
        ("冒险解谜", "/nes?tag=冒险解谜&e=7&page="),
        ("策略战棋", "/nes?tag=策略战棋&e=7&page="),
        ("模拟经营", "/nes?tag=模拟经营&e=7&page="),
        ("体育竞技", "/nes?tag=体育竞技&e=7&page="),
        ("赛车竞速", "/nes?tag=赛车竞速&e=7&page="),
        ("格斗游戏", "/nes?tag=格斗游戏&e=7&page="),
        ("大乱斗游戏", "/nes?tag=大乱斗游戏&e=7&page="),
        ("射击游戏", "/nes?tag=射击游戏&e=7&page="),
        ("第一人称射击", "/nes?tag=第一人称射击&e=7&page="),
        ("益智游戏", "/nes?tag=益智游戏&e=7&page="),
        ("养成游戏", "/nes?tag=养成游戏&e=7&page="),
        ("音乐游戏", "/nes?tag=音乐游戏&e=7&page="),
        ("恋爱游戏", "/nes?tag=恋爱游戏&e=7&page="),
        ("卡片游戏", "/nes?tag=卡片游戏&e=7&page="),
        ("桌面游戏", "/nes?tag=桌面游戏&e=7&page="),
    ],
    "MD": [
        ("全部", "/nes?tag=&e=3&page="),
        ("角色扮演", "/nes?tag=角色扮演&e=3&page="),
        ("动作冒险", "/nes?tag=动作冒险&e=3&page="),
        ("策略", "/nes?tag=策略&e=3&page="),
        ("棋牌", "/nes?tag=棋牌&e=3&page="),
        ("射击", "/nes?tag=射击&e=3&page="),
        ("模拟经营", "/nes?tag=模拟经营&e=3&page="),
        ("战棋", "/nes?tag=战棋&e=3&page="),
        ("格斗", "/nes?tag=格斗&e=3&page="),
        ("动作", "/nes?tag=动作&e=3&page="),
        ("解谜", "/nes?tag=解谜&e=3&page="),
        ("模拟", "/nes?tag=模拟&e=3&page="),
        ("休闲益智", "/nes?tag=休闲益智&e=3&page="),
        ("体育", "/nes?tag=体育&e=3&page="),
        ("音乐", "/nes?tag=音乐&e=3&page="),
    ],
}

_FILTERS_BY_TID = {}
for _name, _path in _CATS:
    _FILTERS_BY_TID[_path] = _FILTERS.get(_name, [])

def _fetch(url, timeout=30):
    """urllib 拉页面，失败回空串（绝不抛异常）。"""
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as rsp:
            raw = rsp.read()
        try:
            return raw.decode("utf-8")
        except Exception:
            return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""

def _encode_url(url):
    """按 Yikm 的 categoryContent：URL 含中文时把 ? 后每段 = 右边的值
    做 UTF-8 URL 编码（空格编成 %20）。"""
    if "?" not in url:
        return url
    base, query = url.split("?", 1)
    parts = []
    for seg in query.split("&"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts.append(k + "=" + urllib.parse.quote(v, safe=""))
        else:
            parts.append(seg)
    return base + "?" + "&".join(parts)

def _abs_url(href):
    """相对链接补成绝对链接（Jsoup abs:href 的做法）。"""
    href = (href or "").strip()
    if not href:
        return ""
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return _BASE + href
    return _BASE + "/" + href

def _browser_action(url, title):
    """工具类 py 的浏览器动作卡 JSON（BrowserActivity.startForAction 认的格式）：
    {"type":"browser","url":"...","title":"...","header":{...},"textZoom":100}。
    壳子点 vod_tag="action" 的卡时，直接拿 vod_id 当这个 JSON 打开壳内浏览器。"""
    return json.dumps({
        "type": "browser",
        "url": url,
        "title": title,
        "header": _HEADERS,
        "textZoom": 100,
    }, ensure_ascii=False)

def _extract_play_url(vod_id):
    """从 vod_id 里取出游戏页 URL。vod_id 可能是 browser JSON、
    yikm_open: 前缀的旧格式，也可能就是纯 URL，三种都认。"""
    s = (vod_id or "").strip()
    if not s:
        return ""
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and obj.get("url"):
                return _abs_url(str(obj.get("url")))
        except Exception:
            pass
        return ""
    if s.startswith("yikm_open:"):
        s = s[len("yikm_open:"):]
    return _abs_url(s)

def _parse_cards(html):
    """Yikm.f() 的翻版：选 .card.card-blog 逐卡解析。
    标题取 h4.card-caption a（兜底 h4 a，再兜底 a[href*=/play]）；
    图取 .card-image img；角标取 .table 里的第一个 .label；
    链接必须含 /play，否则跳过。"""
    if not html:
        return []
    vods = []
    parts = re.split(r'<div\s+class="card card-blog">', html)
    for chunk in parts[1:]:
        m = re.search(
            r'<h4[^>]*class="card-caption"[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            chunk, re.S)
        if not m:
            m = re.search(
                r'<h4[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                chunk, re.S)
        if m:
            href, name = m.group(1), m.group(2)
        else:
            m2 = re.search(r'<a[^>]*href="([^"]*/play[^"]*)"[^>]*>', chunk, re.S)
            if not m2:
                continue
            href, name = m2.group(1), ""
        name = re.sub(r"<[^>]+>", "", name or "").strip()
        href = _abs_url(href)
        if not href or "/play" not in href:
            continue
        if not name:
            name = "未命名游戏"
        pic = ""
        im = re.search(
            r'<div[^>]*class="card-image"[^>]*>.*?<img[^>]*src="([^"]+)"',
            chunk, re.S)
        if im:
            pic = (im.group(1) or "").strip()
        if not pic:
            pic = _DEFAULT_PIC
        remarks = ""
        lb = re.search(r'<span[^>]*class="label[^"]*"[^>]*>(.*?)</span>', chunk, re.S)
        if lb:
            remarks = re.sub(r"<[^>]+>", "", lb.group(1) or "").strip()
        if not remarks:
            remarks = "点开即玩"
        vods.append({
            "vod_id": _browser_action(href, name),
            "vod_tag": "action",
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": remarks,
        })
    return vods

def _resolve_filter_path(tid, got):
    """壳子传来的筛选值可能是显示名（如“汉化”）也可能是路径
    （如 /nes?tag=汉化&e=5&page=），都归一化成路径；对不上就回 None
    （用分类默认路径），绝不让脏值进 URL。"""
    try:
        v = str(got if got is not None else "").strip()
        if not v:
            return None
        if v.startswith("/nes?"):
            return v
        for name, path in _FILTERS_BY_TID.get(tid, []):
            if v == name or v == path:
                return path
        return None
    except Exception:
        return None

class Spider(Spider):
    def getName(self):
        return "小霸王"

    def init(self, extend=""):
        pass

    def isVideoFormat(self, url):
        if not url:
            return False
        u = url.lower()
        return (u.endswith(".m3u8") or u.endswith(".mp4") or u.endswith(".avi")
            or u.endswith(".mkv") or u.endswith(".flv") or u.endswith(".ts"))

    def homeContent(self, filter):
        classes = [{"type_name": n, "type_id": cid} for n, cid in _CATS]
        filters = {}
        for name, cid in _CATS:
            rows = _FILTERS.get(name)
            if not rows:
                continue
            filters[cid] = [{
                "key": "class",
                "name": "分类",
                "value": [{"n": n, "v": v} for n, v in rows],
            }]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            return self.categoryContent(_CATS[0][1], "1", False, {})
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            pg = int(pg) if str(pg).isdigit() else 1
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        path = (tid or "").strip()
        try:
            f = ext
            if isinstance(f, str):
                try:
                    f = json.loads(f)
                except Exception:
                    f = {}
            if not isinstance(f, dict):
                f = {}
            got = f.get("class")
            resolved = _resolve_filter_path(path, got)
            if resolved:
                path = resolved
        except Exception:
            pass
        if not path:
            path = _CATS[0][1]
        url = _encode_url(_BASE + path + str(pg))
        try:
            vods = _parse_cards(_fetch(url))
        except Exception:
            vods = []
        if len(vods) >= 20:
            pagecount = pg + 1
        else:
            pagecount = pg
        return {
            "list": vods,
            "page": pg, "pagecount": pagecount, "limit": 20,
            "total": pagecount * 20,
        }

    def detailContent(self, args):
        ids = args or []
        if not ids:
            return {"list": []}
        url = _extract_play_url(ids[0])
        if not url:
            return {"list": []}
        name = ""
        content = ""
        try:
            html = _fetch(url)
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = re.sub(r"<[^>]+>", "", m.group(1)).strip()
                if name.endswith(" 在线玩"):
                    name = name[:-4].strip()
            d = re.search(
                r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html)
            if d:
                content = (d.group(1) or "").strip()
        except Exception:
            pass
        if not name:
            name = "小霸王游戏"
        vod = {
            "vod_id": url,
            "vod_name": name,
            "vod_pic": "",
            "vod_content": content,
            "vod_play_from": "小霸王",
            "vod_play_url": "点开即玩$" + url,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        if quick:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        url = _BASE + "/search?name=" + urllib.parse.quote_plus(key)
        try:
            vods = _parse_cards(_fetch(url))
        except Exception:
            vods = []
        return {
            "list": vods, "page": 1, "pagecount": 1,
            "limit": len(vods), "total": len(vods),
        }

    def playerContent(self, flag, id, vipFlags):
        url = _extract_play_url(id)
        if not url:
            return {"parse": 0, "playUrl": "", "url": "", "header": "{}"}
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": json.dumps(_HEADERS, ensure_ascii=False),
        }
