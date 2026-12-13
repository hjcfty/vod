# -*- coding: utf-8 -*-
# 天扬MV py 源（网易云+酷狗合并版）
# 网易云全部MV三维筛选/排行/搜索/1080取链，酷狗12频道/搜索/最高档取链。
# 坑：网易云筛选必须 POST 表单装 tags JSON 串；预置 X-Real-IP 中国IP头
# 兜底地区版权；直链升 https。酷狗源带酷狗水印、直链 http。
import base64
import hashlib
import json
import re
import ssl
import urllib.parse
import urllib.request

from base.spider import Spider

_PAGE = 30
_UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
_WY_HEADERS = {"User-Agent": _UA, "Referer": "https://music.163.com/",
               "X-Real-IP": "114.114.114.114",
               "Content-Type": "application/x-www-form-urlencoded"}
_KG_NAMES = ["MV", "现场", "翻唱", "舞蹈", "儿童", "TME LIVE", "影视",
             "首唱会", "华语", "韩国", "日本", "欧美"]
_KG_IDS = [91, 22, 67, 54, 29, 117, 40, 82, 34, 75, 74, 39]
_KG_SORTWAY = [5, 5, 7, 5, 5, 5, 5, 7, 5, 5, 5, 5]

_CATS = [("网易全部", "wy_all"), ("网易排行", "wy_rank")] + \
        [("酷狗·" + n, "kg_" + str(i)) for n, i in zip(_KG_NAMES, _KG_IDS)]


def _filters():
    def row(key, name, vals):
        return {"key": key, "name": name,
                "value": [{"n": v, "v": v} for v in vals]}
    f = {
        "wy_all": [
            row("area", "地区", ["全部", "华语", "港台", "欧美", "日本", "韩国"]),
            row("type", "类型", ["全部", "官方版", "现场版", "网易出品"]),
            row("order", "排序", ["最热", "上升最快", "最新"]),
        ],
        "wy_rank": [
            row("area", "地区", ["内地", "港台", "欧美", "日本", "韩国"]),
        ],
    }
    for i in _KG_IDS:
        f["kg_" + str(i)] = [row("sort", "排序", ["推荐", "热门"])]
    return f


def _http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", "ignore")
    except Exception:
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
            return r.read().decode("utf-8", "ignore")


def _get_json(url, headers=None):
    return json.loads(_http(url, headers=headers) or "{}")


def _post_form(url, body):
    return json.loads(_http(url, data=body.encode("utf-8"),
                            headers=_WY_HEADERS) or "{}")


def _enc(s):
    return urllib.parse.quote(str(s), safe="")


def _fmt_dur(ms):
    try:
        ms = int(ms)
    except Exception:
        return ""
    if ms <= 0:
        return ""
    sec = ms // 1000
    return "%02d:%02d" % (sec // 60, sec % 60)


def _title(artist, name):
    artist = (artist or "").strip()
    name = (name or "").strip()
    if not artist:
        return name
    if not name or artist in name:
        return name or artist
    return artist + " - " + name


def _vod_id(plat, pid, name, artist, cover, dur):
    meta = json.dumps({"p": plat, "id": str(pid), "n": name, "a": artist,
                       "c": cover, "d": dur}, ensure_ascii=False)
    return plat + "." + base64.urlsafe_b64encode(meta.encode("utf-8")).decode("ascii")


def _parse_vod_id(vid):
    try:
        plat, b64 = str(vid).split(".", 1)
        meta = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        meta["p"] = plat
        return meta
    except Exception:
        return None


def _item(plat, pid, name, artist, cover, dur_ms, tag):
    remarks = tag
    d = _fmt_dur(dur_ms)
    if d:
        remarks = tag + " · " + d
    return {"vod_id": _vod_id(plat, pid, name, artist, cover, d),
            "vod_name": _title(artist, name),
            "vod_pic": cover or "",
            "vod_remarks": remarks}


# ---------------- 网易云 ----------------
def _wy_items(arr):
    out = []
    for o in arr or []:
        if not isinstance(o, dict) or not o.get("id"):
            continue
        cover = (o.get("cover") or "").replace("http://", "https://")
        if cover and "?" not in cover:
            cover += "?param=640y360"
        out.append(_item("wy", o["id"], o.get("name", ""),
                         o.get("artistName", ""), cover,
                         o.get("duration", 0), "网易云"))
    return out


def _wy_all(area, typ, order, pg):
    tags = json.dumps({"地区": area, "类型": typ, "排序": order},
                      ensure_ascii=False)
    body = "tags=" + _enc(tags) + "&limit=" + str(_PAGE) + \
           "&offset=" + str((pg - 1) * _PAGE)
    root = _post_form("https://music.163.com/api/mv/all", body)
    if root.get("code") == 400:
        return [], 0
    items = _wy_items(root.get("data"))
    # 服务端只在第1页回 count，第2页起 count 为空、只有 hasMore；
    # hasMore 时 total 至少报到下一页，否则壳子看 pagecount==page 停翻
    if root.get("hasMore"):
        total = max(root.get("count") or 0, (pg + 1) * _PAGE)
    else:
        total = (pg - 1) * _PAGE + len(items)
    return items, total


def _wy_rank(area):
    url = "https://music.163.com/api/mv/toplist?limit=50&offset=0&area=" + _enc(area)
    root = _get_json(url, _WY_HEADERS)
    items = _wy_items(root.get("data"))
    return items, len(items)


def _wy_search(kw, pg):
    body = "s=" + _enc(kw) + "&type=1004&limit=" + str(_PAGE) + \
           "&offset=" + str((pg - 1) * _PAGE)
    root = _post_form("https://music.163.com/api/cloudsearch/pc", body)
    result = root.get("result") or {}
    return _wy_items(result.get("mvs")), result.get("mvCount") or 0


def _wy_play(mv_id):
    body = "id=" + _enc(mv_id) + "&r=1080"
    root = _post_form("https://music.163.com/api/song/enhance/play/mv/url", body)
    data = root.get("data") or {}
    if data.get("code") == 200 and data.get("url"):
        return data["url"].replace("http://", "https://")
    return ""


# ---------------- 酷狗 ----------------
def _kg_channel(channel_id, sort, pg):
    url = ("https://mobileservice.kugou.com/api/v5/video/list?version=9108"
           "&plat=0&short=0&id=" + str(channel_id) + "&page=" + str(pg) +
           "&pagesize=" + str(_PAGE) + "&sort=" + str(sort))
    root = _get_json(url)
    arr = ((root.get("data") or {}).get("info")) or []
    out = []
    for o in arr:
        if not isinstance(o, dict) or not o.get("mvhash"):
            continue
        cover = (o.get("img") or "").replace("{size}", "400")
        name = o.get("videoname") or o.get("title") or ""
        out.append(_item("kg", o["mvhash"], name, o.get("singername", ""),
                         cover, o.get("duration", 0), "酷狗"))
    # 频道服务端 page*pagesize<=2000，无总量；单页可能被服务端过滤少于30
    total = 2000 if out else (pg - 1) * _PAGE
    return out, total


def _kg_search(kw, pg):
    url = ("https://mobileservice.kugou.com/api/v3/search/mv?keyword=" +
           _enc(kw) + "&page=" + str(pg) + "&pagesize=" + str(_PAGE))
    root = _get_json(url)
    data = root.get("data") or {}
    out = []
    for o in data.get("info") or []:
        if not isinstance(o, dict) or not o.get("hash"):
            continue
        cover = (o.get("imgurl") or "").replace("{size}", "400")
        out.append(_item("kg", o["hash"], o.get("filename", ""),
                         o.get("singername", ""), cover,
                         (o.get("duration") or 0) * 1000, "酷狗"))
    total = min(data.get("total") or 0, 500)
    return out, total


def _kg_play(mv_hash):
    h = str(mv_hash).upper()
    key = hashlib.md5((h + "kugoumvcloud").encode("utf-8")).hexdigest()
    url = ("https://trackermv.kugou.com/interface/index/cmd=100&hash=" + h +
           "&key=" + key + "&ext=mp4")
    root = _get_json(url)
    mvdata = root.get("mvdata") or {}
    for tier in ("rq", "sq", "hd", "sd"):
        down = ((mvdata.get(tier) or {}).get("downurl")) or ""
        if down:
            return down
    return ""


def _norm(s):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (s or "").lower())


def _cross_match(meta):
    """另一平台搜同名MV，歌名歌手都对上才给线，匹配不到不出线。"""
    name, artist = meta.get("n", ""), meta.get("a", "")
    kw = (artist + " " + name).strip() or name
    if not kw:
        return None
    try:
        if meta["p"] == "wy":
            items, _t = _kg_search(kw, 1)
        else:
            items, _t = _wy_search(kw, 1)
    except Exception:
        return None
    nn, na = _norm(name), _norm(artist)
    for it in items:
        m = _parse_vod_id(it["vod_id"])
        if not m:
            continue
        mn, ma = _norm(m.get("n", "")), _norm(m.get("a", ""))
        # 酷狗 filename 常带歌手名，歌名包含判定放宽
        name_ok = nn and (nn == mn or nn in mn or mn in nn)
        artist_ok = (not na) or na in ma or na in mn or ma in na
        if name_ok and artist_ok:
            return m
    return None


class Spider(Spider):
    def getName(self):
        return "天扬MV"

    def init(self, extend=""):
        pass

    def homeContent(self, filter):
        return {"class": [{"type_name": n, "type_id": cid}
                           for n, cid in _CATS],
                "filters": _filters()}

    def homeVideoContent(self):
        try:
            items, _t = _wy_rank("内地")
            return {"list": items[:_PAGE]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        # 筛选值有的壳子放 filter、有的放 ext，两边合并 ext 优先
        f = {}
        for src in (filter, ext):
            if isinstance(src, str):
                try:
                    src = json.loads(src)
                except Exception:
                    src = {}
            if isinstance(src, dict):
                f.update(src)
        tid = str(tid)
        try:
            if tid == "wy_all":
                items, total = _wy_all(f.get("area") or "全部",
                                       f.get("type") or "全部",
                                       f.get("order") or "最热", pg)
            elif tid == "wy_rank":
                if pg > 1:
                    items, total = [], 50
                else:
                    items, total = _wy_rank(f.get("area") or "内地")
            elif tid.startswith("kg_"):
                cid = int(tid[3:])
                sortway = _KG_SORTWAY[_KG_IDS.index(cid)] \
                    if cid in _KG_IDS else 5
                sort = 6 if f.get("sort") == "热门" else sortway
                items, total = _kg_channel(cid, sort, pg)
            else:
                items, total = [], 0
        except Exception:
            items, total = [], 0
        if tid == "wy_rank":
            pagecount = 1
        else:
            pagecount = (total + _PAGE - 1) // _PAGE if total else pg
        if pagecount < pg:
            pagecount = pg
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": _PAGE, "total": total}

    def detailContent(self, args):
        ids = args if isinstance(args, list) else [args]
        if not ids:
            return {"list": []}
        meta = _parse_vod_id(ids[0])
        if not meta:
            return {"list": []}
        lines = []
        own_flag = "天扬网易" if meta["p"] == "wy" else "天扬酷狗"
        lines.append((own_flag, meta))
        other = _cross_match(meta)
        if other:
            other_flag = "天扬酷狗" if meta["p"] == "wy" else "天扬网易"
            # 网易云线排前面
            if meta["p"] == "wy":
                lines.append((other_flag, other))
            else:
                lines.insert(0, (other_flag, other))
        play_from, play_url = [], []
        for flag, m in lines:
            play_from.append(flag)
            play_url.append("MV$" + m["p"] + ":" + str(m["id"]))
        vod = {"vod_id": str(ids[0]),
               "vod_name": _title(meta.get("a", ""), meta.get("n", "")),
               "vod_pic": meta.get("c", ""),
               "vod_remarks": meta.get("d", ""),
               "vod_actor": meta.get("a", ""),
               "vod_content": "天扬网易与天扬酷狗双源MV，点播现取最高画质。",
               "vod_play_from": "$$$".join(play_from),
               "vod_play_url": "$$$".join(play_url)}
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        key = (key or "").strip()
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        if not key:
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": 0, "total": 0}
        wy, wy_total, kg, kg_total = [], 0, [], 0
        try:
            wy, wy_total = _wy_search(key, pg)
        except Exception:
            pass
        try:
            kg, kg_total = _kg_search(key, pg)
        except Exception:
            pass
        merged = []
        for i in range(max(len(wy), len(kg))):
            if i < len(wy):
                merged.append(wy[i])
            if i < len(kg):
                merged.append(kg[i])
        total = wy_total + kg_total
        pagecount = max((wy_total + _PAGE - 1) // _PAGE,
                        (kg_total + _PAGE - 1) // _PAGE, pg)
        return {"list": merged, "page": pg, "pagecount": pagecount,
                "limit": len(merged), "total": total}

    def playerContent(self, flag, id, vipFlags):
        pid = str(id or "")
        url, header = "", {}
        try:
            if pid.startswith("wy:"):
                url = _wy_play(pid[3:])
                header = {"User-Agent": _UA,
                          "Referer": "https://music.163.com/",
                          "X-Real-IP": "114.114.114.114"}
            elif pid.startswith("kg:"):
                url = _kg_play(pid[3:])
                header = {"User-Agent": _UA}
        except Exception:
            url = ""
        return {"parse": 0, "playUrl": "", "url": url,
                "header": json.dumps(header)}
