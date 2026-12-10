# -*- coding: utf-8 -*-
# v24（2026-12-10）：播放主路翻转——先走酷我（多档次 高品质320K → 标准128K，
# 逐档试，第一档取到即停；无损 FLAC 已略过，从 320K 起播更快、切歌更快），酷我搜不到或两档都取不到链时才回落哔哩；哔哩只留作兜底，不删。
# 歌词仍走 QQ/酷狗并行取 lrc（酷我源的 SSA 字幕不搬）。其余（分类、榜单、搜索、歌手详情、歌单、
# 详情页选集拼法、bili:/bili_aid: 播放串形态）一律不动。
import re
import os
import json
import time
import requests
from datetime import datetime
from urllib.parse import quote, unquote
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        import sys as _sys
        _sys.path.append("..")
        from base.spider import Spider as _BaseSpider
    except Exception:
        class _BaseSpider:
            pass

# ===================== QQ 音乐索引 v2 =====================
# 榜单与搜索走 QQ 音乐公开接口（无需登录）；播放走酷我（多档次），哔哩只作兜底。
# 榜单：fcg_myqq_toplist.fcg 官方列表共 25 个，MV 榜（201，无歌单）与有声榜（75，无歌曲字段）除外，实留 23 个。
# 歌手分类：v8.fcg 歌手列表，key={地区}_{性别}_all；实测有效的只有华语 cn 与欧美 eu 两区、男/女/组合（team）三类，
#   共 6 个（kr/jp/as/na 地区码与 group 写法均回空；genre 只能是 all）。
# 歌手歌曲：歌手详情接口 fcg_v8_singer_track_cp.fcg 在本机 404，改用搜索歌手名 + 歌手名过滤兜底。
# 封面拼法：歌曲 https://y.qq.com/music/photo_new/T002R300x300M000{albummid}.jpg；
#           歌手 https://y.qq.com/music/photo_new/T001R300x300M000{singermid}.jpg

_QQ_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Referer": "https://y.qq.com/",
}
_QQ_TOP_URL = ("https://c.y.qq.com/v8/fcg-bin/fcg_v8_toplist_cp.fcg?tpl=3&page=detail"
               "&topid=%s&num=100&song_begin=0&format=json&inCharset=utf8&outCharset=utf-8"
               "&notice=0&platform=yqq.json&needNewCode=0")
_QQ_SEARCH_URL = ("https://c.y.qq.com/soso/fcgi-bin/search_for_qq_cp?g_tk=5381&uin=0&format=json"
                  "&inCharset=utf-8&outCharset=utf-8&notice=0&platform=h5&needNewCode=1"
                  "&w=%s&zhidaqu=1&catZhida=1&t=0&flag=1&ie=utf-8&sem=1&aggr=0"
                  "&perpage=%d&n=%d&p=%d&remoteplace=txt.yqq.song")
_QQ_SINGER_URL = ("https://c.y.qq.com/v8/fcg-bin/v8.fcg?channel=singer&page=list&key=%s"
                  "&pagesize=%d&pagenum=%d&g_tk=5381&loginUin=0&hostUin=0&format=json"
                  "&inCharset=utf8&outCharset=utf-8&notice=0&platform=yqq.json&needNewCode=0")

_QQ_CHARTS = [
    ("流行指数榜", "4"),
    ("热歌榜", "26"),
    ("国乐榜", "78"),
    ("新歌榜", "27"),
    ("飙升榜", "62"),
    ("说唱榜", "58"),
    ("电音榜", "57"),
    ("网络歌曲榜", "28"),
    ("内地榜", "5"),
    ("欧美榜", "3"),
    ("香港地区榜", "59"),
    ("韩国榜", "16"),
    ("抖音热歌榜", "60"),
    ("影视金曲榜", "29"),
    ("日本榜", "17"),
    ("K歌金曲榜", "36"),
    ("台湾地区榜", "61"),
    ("DJ舞曲榜", "63"),
    ("综艺新歌榜", "64"),
    ("国风热歌榜", "65"),
    ("听歌识曲榜", "67"),
    ("动漫音乐榜", "72"),
    ("游戏音乐榜", "73"),
]
_QQ_SINGERS = [
    ("华语男歌手", "cn_man_all"),
    ("华语女歌手", "cn_woman_all"),
    ("华语组合", "cn_team_all"),
    ("欧美男歌手", "eu_man_all"),
    ("欧美女歌手", "eu_woman_all"),
    ("欧美组合", "eu_team_all"),
]

# 酷狗日韩歌手：QQ 歌手接口只给华语/欧美，日韩从酷狗补。
# 酷狗 singer/list：type=3 是日韩（type=0 全部/1 华语/2 欧美），sextype 1=男/2=女/3=组合；
# 酷狗把日本和韩国并成一个“日韩”区，接口分不开，所以这里是日韩男/女/组合 3 类，不是日本/韩国各 3 类。
_KG_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
}
_KG_SINGER_URL = ("http://mobilecdnbj.kugou.com/api/v5/singer/list?version=9108&showtype=1&plat=0"
                  "&sextype=%d&sort=1&pagesize=%d&type=3&page=%d&musician=0")
_KG_SINGERS = [
    ("日韩男歌手", "jpkr_man"),
    ("日韩女歌手", "jpkr_woman"),
    ("日韩组合", "jpkr_team"),
]
_KG_SEXTYPE = {"jpkr_man": 1, "jpkr_woman": 2, "jpkr_team": 3}

# 酷狗精选专区（歌单）：v13 补了 5 个，2026-11-29 老楚划掉其中 4 个（睡前推荐/纯音精选/运动必备/网络伤感），
# 只留国语经典。分类→歌单→歌曲三级。
_KG_TAGS = [
    ("国语经典", 1150),
]
_KG_SPECIAL_LIST_URL = ("http://mobilecdnbj.kugou.com/api/v3/tag/specialList?plat=0"
                        "&page=%d&tagid=%d&pagesize=%d&sort=2")
_KG_SPECIAL_SONG_URL = ("http://mobilecdnbj.kugou.com/api/v3/special/song?"
                        "specialid=%d&page=%d&pagesize=%d")

# 酷我播放主路（v24：多档次 320 → 128，从 320K 起，略过无损 FLAC）：搜歌与取链的接口与请求头照老楚发的酷我源（______128k_6_w3f2.py / ___0_lep6.py）。
_KW_UA = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Referer": "http://www.kuwo.cn/",
}
_KW_PLAY_UA = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10)",
    "Referer": "http://www.kuwo.cn/",
}
_KW_SEARCH_URL = ("https://search.kuwo.cn/r.s?all=%s&ft=music&itemset=web_2013"
                  "&client=kt&pn=0&rn=30&rformat=json&encoding=utf8")
# v24：酷我取链两档（照酷我源 playerContent 的写法）：高品质320K → 标准128K，
# 逐档试，第一档取到即停。无损 FLAC 2000 已略过（2026-12-10 他定：从 320K 起播更快、切歌更快、网络不好也友好）。
_KW_QUALITIES = [
    ("高品质320K", 320, "mp3"),
    ("标准128K", 128, "mp3"),
]
_KW_RESOLVE_TMPL = ("https://nmobi.kuwo.cn/mobi.s?f=web&user=0&source=kwplayer_ar_4.4.2.7_B_nuoweida_vh.apk"
                    "&type=convert_url_with_sign&rid=%s&bitrate=%d&format=%s")
# 酷我搜索条目在返回文本里的字段顺序是 ARTIST → DURATION → MUSICRID → SONGNAME，
# 必须按这个顺序抓。之前按 SONGNAME → ARTIST → MUSICRID 抓，抓到的 rid 全是下一首的歌
# （2026-12-10 薛之谦实测：显示“演员 (Live片段)”实际播的是 DJ 版，点“丑八怪”播的是“演员”）。
# [,\{] 是为了不把 AARTIST 认成 ARTIST。DURATION 顺手抓来，<60 秒的片段直接扣分。
_KW_SONG_RE = re.compile(r"[,\{]'ARTIST':'(.*?)'.*?'DURATION':'(\d+)'.*?'MUSICRID':'MUSIC_(\d+)'.*?'SONGNAME':'(.*?)'", re.S)
_QQ_PAGE = 30


def _qq_json(url, timeout=12):
    try:
        r = requests.get(url, headers=_QQ_UA, timeout=timeout)
        if r.status_code != 200:
            return {}
        return r.json() or {}
    except Exception:
        return {}


def _qq_tracks(topid):
    """榜单详情 -> 歌曲原始列表（songlist[].data）。"""
    d = _qq_json(_QQ_TOP_URL % str(topid))
    out = []
    for item in (d.get("songlist") or []):
        if isinstance(item, dict) and isinstance(item.get("data"), dict):
            out.append(item["data"])
    return out


def _qq_search(keyword, limit=30, page=1):
    """QQ 音乐搜索歌曲 -> 歌曲原始列表。"""
    url = _QQ_SEARCH_URL % (quote(str(keyword)), int(limit), int(limit), int(page))
    d = _qq_json(url)
    return (((d.get("data") or {}).get("song") or {}).get("list") or [])


def _qq_search_total(keyword, limit=30, page=1):
    """QQ 音乐搜索歌曲 -> (歌曲原始列表, 总数 totalnum)。总数用来算搜索翻页的 pagecount。"""
    url = _QQ_SEARCH_URL % (quote(str(keyword)), int(limit), int(limit), int(page))
    d = _qq_json(url)
    song = (d.get("data") or {}).get("song") or {}
    try:
        total = int(song.get("totalnum") or 0)
    except Exception:
        total = 0
    return (song.get("list") or []), total


_QQ_LYRIC_URL = ("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg"
                 "?songmid=%s&format=json&nobase64=1&g_tk=5381")


def _qq_lyric(songmid):
    """QQ 歌词 -> LRC 明文（带时间轴与 [ti]/[ar] 头）。取不到回空串，不影响播。
    nobase64=1 直接给明文，不用再解 base64。"""
    mid = str(songmid or "").strip()
    if not mid:
        return ""
    try:
        d = _qq_json(_QQ_LYRIC_URL % mid)
        try:
            rc = int(d.get("retcode"))
        except Exception:
            rc = -1
        if rc != 0:
            return ""
        return str(d.get("lyric") or "").strip()
    except Exception:
        return ""


_KG_LYRIC_URL = "http://m.kugou.com/app/i/krc.php?cmd=100&hash=%s&timelength=%d"


def _kg_lyric(song_hash, dur_sec):
    """酷狗歌词 -> LRC 明文。KRC 接口返回的就是 [mm:ss.xx] 时间轴格式，与 LRC 兼容，
    只是开头有个 BOM 要去掉。须带正确的 timelength（毫秒），不带或为 0 时回空。
    取不到回空串，不影响播。"""
    h = str(song_hash or "").strip()
    try:
        ms = int(dur_sec or 0) * 1000
    except Exception:
        ms = 0
    if not h or ms <= 0:
        return ""
    try:
        r = requests.get(_KG_LYRIC_URL % (h, ms), headers=_KG_UA, timeout=12)
        if r.status_code != 200:
            return ""
        # 用原始字节按 utf-8-sig 解（自动去掉开头的 BOM）；直接用 r.text 会因编码猜错把 BOM 变成 ï»¿
        try:
            t = (r.content or b"").decode("utf-8-sig")
        except Exception:
            t = r.text or ""
        t = t.strip()
        if "[00:" not in t:
            return ""
        return t
    except Exception:
        return ""


def _is_kg_hash(s):
    """32 位十六进制 = 酷狗 hash；14 位 = QQ songmid。播放串里第 3 段用它区分走哪家取词。"""
    s = str(s or "").strip()
    if len(s) != 32:
        return False
    try:
        int(s, 16)
        return True
    except Exception:
        return False


def _qq_singers(key, page=1, pagesize=100):
    """歌手列表 -> (歌手原始列表, 总页数)。原始项字段为 Fsinger_mid / Fsinger_name。
    注意：接口固定每页 100 条，pagesize 参数实际不生效，pagecount 按 100 条/页算。"""
    url = _QQ_SINGER_URL % (quote(str(key)), int(pagesize), int(page))
    d = _qq_json(url)
    data = d.get("data") or {}
    lst = data.get("list") or []
    try:
        total_page = int(data.get("total_page") or 0)
    except Exception:
        total_page = 0
    if not total_page:
        try:
            total = int(data.get("total") or 0)
            total_page = (total + int(pagesize) - 1) // int(pagesize) if total else 1
        except Exception:
            total_page = 1
    return lst, total_page


def _kg_singers(key, page=1, pagesize=100):
    """酷狗日韩歌手列表 -> (歌手原始列表, 总页数)。原始项字段为 singerid / singername / imgurl。
    接口每页最多 100 条，total_page 按 total / pagesize 算。"""
    sextype = _KG_SEXTYPE.get(str(key), 0)
    url = _KG_SINGER_URL % (int(sextype), int(pagesize), int(page))
    try:
        r = requests.get(url, headers=_KG_UA, timeout=12)
        if r.status_code != 200:
            return [], 1
        d = r.json() or {}
    except Exception:
        return [], 1
    data = d.get("data") or {}
    lst = data.get("info") or []
    try:
        total = int(data.get("total") or 0)
        total_page = (total + int(pagesize) - 1) // int(pagesize) if total else 1
    except Exception:
        total_page = 1
    return lst, total_page


def _fmt_playcount(n):
    """播放量 -> “播放 157万” / “播放 800”。"""
    try:
        n = int(n)
    except Exception:
        return ""
    if n <= 0:
        return ""
    if n >= 10000:
        return "播放 %d万" % (n // 10000)
    return "播放 %d" % n


def _parse_kg_filename(fn):
    """酷狗歌单内歌曲 filename 形如“歌手 - 歌名” -> (歌手, 歌名)；没有“ - ”时歌手为空。"""
    fn = str(fn or "").strip()
    if " - " in fn:
        singer, name = fn.split(" - ", 1)
        return singer.strip(), name.strip()
    return "", fn


def _kg_specials(tagid, page=1, pagesize=30):
    """某精选专区分类下的歌单 -> (歌单原始列表, 总页数)。
    接口按 tagid（special_tag_id）取，sort=2 是默认排序。"""
    url = _KG_SPECIAL_LIST_URL % (int(page), int(tagid), int(pagesize))
    try:
        r = requests.get(url, headers=_KG_UA, timeout=12)
        if r.status_code != 200:
            return [], 1
        d = r.json() or {}
    except Exception:
        return [], 1
    data = d.get("data") or {}
    lst = data.get("info") or []
    try:
        total = int(data.get("total") or 0)
        total_page = (total + int(pagesize) - 1) // int(pagesize) if total else 1
    except Exception:
        total_page = 1
    return lst, total_page


def _kg_special_songs(specialid, limit=300):
    """某歌单内的歌 -> [{name, singer, dur}]，按顺序取，最多 limit 首（每页 100，最多 3 页）。
    歌曲 filename 是“歌手 - 歌名”，duration 是秒数；封面用歌单封面，由调用方补。"""
    out = []
    pagesize = 100
    for pg in range(1, 4):
        url = _KG_SPECIAL_SONG_URL % (int(specialid), int(pg), int(pagesize))
        try:
            r = requests.get(url, headers=_KG_UA, timeout=12)
            if r.status_code != 200:
                break
            d = r.json() or {}
        except Exception:
            break
        lst = ((d.get("data") or {}).get("info") or [])
        if not lst:
            break
        for it in lst:
            singer, name = _parse_kg_filename(it.get("filename"))
            if not name:
                continue
            try:
                dur = int(it.get("duration") or 0)
            except Exception:
                dur = 0
            out.append({"name": name, "singer": singer, "dur": dur,
                        "hash": str(it.get("hash") or "")})
            if len(out) >= int(limit):
                return out
        if len(lst) < pagesize:
            break
    return out


def _kg_special_to_vod(s):
    """酷狗歌单原始项 -> 壳子 vod（点开详情出歌单里的歌，歌走酷我主路播，哔哩兜底）。
    vod_id 带 4 段：kgspecial||{specialid}||{歌单名}||{封面地址}，详情页用第 4 段当封面；
    imgurl 里的 {size} 占位换成 400。"""
    if not isinstance(s, dict):
        return None
    sid = str(s.get("specialid") or "").strip()
    name = str(s.get("specialname") or "").strip()
    if not sid or not name:
        return None
    img = str(s.get("imgurl") or "").strip().replace("{size}", "400")
    remarks = _fmt_playcount(s.get("playcount"))
    if not remarks:
        remarks = str(s.get("publishtime") or "").strip()
    return {
        "vod_id": "kgspecial||%s||%s||%s" % (sid, _clean_id_piece(name), img),
        "vod_name": name,
        "vod_pic": img,
        "vod_actor": str(s.get("username") or ""),
        "vod_remarks": remarks,
        "vod_content": str(s.get("intro") or ""),
    }


def _kw_search(name, singer):
    """酷我搜歌 -> [(歌名, 歌手, rid, 时长秒)]。搜“歌名 歌手”，取前 30 条。
    接口与解析照老楚发的酷我源（______128k_6_w3f2.py）：search.kuwo.cn/r.s，本机实测通。
    返回的 rid 与歌名、歌手是同一条的（正则按 ARTIST → DURATION → MUSICRID → SONGNAME 顺序抓）。"""
    kw = (str(name or "") + " " + str(singer or "")).strip()
    if not kw:
        return []
    try:
        r = requests.get(_KW_SEARCH_URL % quote(kw), headers=_KW_UA, timeout=12)
        txt = r.text or ""
    except Exception:
        return []
    out = []
    for m in _KW_SONG_RE.finditer(txt):
        rid = str(m.group(3) or "").strip()
        if not rid:
            continue
        sname = re.sub(r"<[^>]+>", "", str(m.group(4) or "")).replace("&nbsp;", " ").strip()
        sartist = re.sub(r"<[^>]+>", "", str(m.group(1) or "")).replace("&nbsp;", " ").strip()
        try:
            dur = int(m.group(2) or 0)
        except Exception:
            dur = 0
        if sname:
            out.append((sname, sartist, rid, dur))
    return out


# 酷我挑歌时要扣掉的版本词：Live/现场/DJ/翻唱/片段/伴奏等都不是原版录音室版，播出来版本就不对。
# 注意：弹唱版不扣（“离别开出花 (弹唱版)”是他认的版本），完整版不扣（完整版是好事）。
_KW_BAD_VERSION = ("live", "现场", "dj", "cover", "翻唱", "片段", "伴奏", "纯音乐",
                   "remix", "混音", "钢琴", "吉他", "治愈", "助眠", "车载", "咚鼓",
                   "hifi", "发烧", "饭制", "饭拍", "抖音版", "快手", "封神", "混剪",
                   "串烧", "合集", "盘点", "试听", "教学", "教程", "弹奏", "鼓谱",
                   "琴谱", "伪唱", "翻跳")


def _kw_clean_name(s):
    """歌名去括号后缀与标点：把“演员 (Live片段)”“演员---（薛之谦）”“绅.士”都收成“演员”“绅士”，供精确比对。"""
    s = str(s or "")
    s = re.sub(r"[(\[（【][^)\]）】]*[)\]）】]", "", s)
    s = re.sub(r"[\s\-–—_.,。·]+", "", s)
    return s.lower()


def _kw_pick_best(results, name, singer):
    """酷我搜歌结果里挑最像原版的一条 -> rid。
    歌名去括号标点后精确对上 +60、含歌名 +50；歌手完全一致 +30、含任一歌手名 +20，
    歌名对不上或歌手对不上直接不要（避免播成别人的歌或讲书的章节）；
    带 Live/现场/DJ/cover/翻唱/片段/伴奏等版本词的扣 60，时长 <60 秒的片段扣 60；
    扣完 <50 分的不硬推，交回哔哩兜底，别播错版本。"""
    if not results:
        return ""
    target = _norm_singer(str(name or ""))
    target_clean = _kw_clean_name(name)
    singer_norm = _norm_singer(str(singer or ""))
    singer_parts = [p for p in re.split(r"[/、,，&]", str(singer or "")) if _norm_singer(p)]
    tgt_low = str(name or "").lower()
    best_rid = ""
    best_score = -1
    for idx, item in enumerate(results):
        sname, sartist, rid = item[0], item[1], item[2]
        dur = item[3] if len(item) > 3 else 0
        sn_norm = _norm_singer(sname)
        sn_clean = _kw_clean_name(sname)
        sa_norm = _norm_singer(sartist)
        if target_clean and sn_clean == target_clean:
            name_score = 60
        elif target and target in sn_norm:
            name_score = 50
        else:
            continue
        if not singer_norm:
            artist_score = 20
        elif sa_norm == singer_norm:
            artist_score = 30
        elif any(_norm_singer(p) and _norm_singer(p) in sa_norm for p in singer_parts):
            artist_score = 20
        else:
            continue
        score = max(0, 10 - idx) + name_score + artist_score
        low = str(sname or "").lower()
        for w in _KW_BAD_VERSION:
            if w in low and w not in tgt_low:
                score -= 60
                break
        if dur and dur < 60:
            score -= 60
        if score > best_score:
            best_score = score
            best_rid = rid
    if best_score < 50:
        return ""
    return best_rid


# 酷我歌手页取歌：通用搜歌（r.s ft=music）前 30 条全是 Live/DJ/翻唱/片段/用户上传，
# 热门歌的原版录音室版根本不在里面（翻 4 页 120 条也只有有声书章节），所以主路改走歌手页。
_KW_ARTIST_SEARCH_URL = ("https://search.kuwo.cn/r.s?client=kt&pn=0&rn=10&all=%s"
                         "&vipver=1&ft=artist&encoding=utf8&rformat=json&mobi=1")
_KW_ARTIST_MUSIC_URL = ("http://wapi.kuwo.cn/api/www/artist/artistMusic?"
                        "artistid=%s&pn=%d&rn=30")
_KW_ARTIST_ID_CACHE = {}
_KW_ARTIST_SONGS_CACHE = {}


def _kw_artist_id(singer):
    """歌手名 -> 酷我 artistid。搜歌手（ft=artist），取 ARTIST 完全一致的那条；结果缓存。
    多歌手时只取第一位（如“薛之谦/张婉清”只搜薛之谦）。"""
    singer = str(singer or "").strip()
    if not singer:
        return ""
    if singer in _KW_ARTIST_ID_CACHE:
        return _KW_ARTIST_ID_CACHE[singer]
    first = re.split(r"[/、,，&]", singer)[0].strip()
    if not first:
        return ""
    try:
        r = requests.get(_KW_ARTIST_SEARCH_URL % quote(first), headers=_KW_UA, timeout=12)
        d = r.json() or {}
    except Exception:
        return ""
    aid = ""
    for it in (d.get("abslist") or []):
        if not isinstance(it, dict):
            continue
        if str(it.get("ARTIST") or "").strip() == first:
            aid = str(it.get("ARTISTID") or "").strip()
            break
    if not aid:
        for it in (d.get("abslist") or []):
            if not isinstance(it, dict):
                continue
            if first in str(it.get("ARTIST") or ""):
                aid = str(it.get("ARTISTID") or "").strip()
                break
    if aid:
        _KW_ARTIST_ID_CACHE[singer] = aid
    return aid


def _kw_artist_songs(aid, max_pages=5):
    """某歌手的歌单 -> [(歌名, rid, 时长秒)]。按 artistid 翻页取（每页 30 首，最多 5 页 150 首）；结果缓存。"""
    aid = str(aid or "").strip()
    if not aid:
        return []
    if aid in _KW_ARTIST_SONGS_CACHE:
        return _KW_ARTIST_SONGS_CACHE[aid]
    out = []
    for pg in range(1, int(max_pages) + 1):
        try:
            r = requests.get(_KW_ARTIST_MUSIC_URL % (aid, pg), headers=_KW_UA, timeout=12)
            d = r.json() or {}
        except Exception:
            break
        lst = ((d.get("data") or {}).get("list") or [])
        if not lst:
            break
        for s in lst:
            if not isinstance(s, dict):
                continue
            nm = str(s.get("name") or "").strip()
            rid = str(s.get("rid") or "").strip()
            try:
                dur = int(s.get("duration") or 0)
            except Exception:
                dur = 0
            if nm and rid:
                out.append((nm, rid, dur))
        if len(lst) < 30:
            break
    _KW_ARTIST_SONGS_CACHE[aid] = out
    return out


def _kw_artist_song_rid(name, singer):
    """歌手页里找原版 -> rid。歌名去括号标点后精确对上、无版本词、时长 >=60 秒的第一条；
    找不到返回 ""。"""
    target_clean = _kw_clean_name(name)
    if not target_clean:
        return ""
    aid = _kw_artist_id(singer)
    if not aid:
        return ""
    tgt_low = str(name or "").lower()
    for sname, rid, dur in _kw_artist_songs(aid):
        if _kw_clean_name(sname) != target_clean:
            continue
        if dur and dur < 60:
            continue
        low = str(sname or "").lower()
        bad = False
        for w in _KW_BAD_VERSION:
            if w in low and w not in tgt_low:
                bad = True
                break
        if bad:
            continue
        return rid
    return ""


def _kw_resolve_all(rid):
    """酷我取链多档次 -> (档次名, 直链 URL)，两档都拿不到返回 ("", "")。
    照酷我源 playerContent 的写法：高品质320K 320/mp3 → 标准128K 128/mp3，
    逐档试（每档 code==200 且有 url 即取到），第一档取到即停。无损 FLAC 已略过。
    注意：mobi.s 在本机服务器上回 code 407（疑似要签名或拦机房 IP），未在本机验通直链；须老楚手机上验。"""
    rid = str(rid or "").strip()
    if not rid:
        return "", ""
    for qname, bitrate, fmt in _KW_QUALITIES:
        try:
            url = _KW_RESOLVE_TMPL % (rid, int(bitrate), fmt)
            r = requests.get(url, headers=_KW_PLAY_UA, timeout=12)
            d = r.json() or {}
        except Exception:
            continue
        if d.get("code") == 200:
            u = str((d.get("data") or {}).get("url") or "")
            if u:
                return qname, u
    return "", ""


def _kw_resolve_url(rid):
    """酷我取链（单档调用）-> 直链 URL，拿不到返回 ''。走 _kw_resolve_all 取第一条（最高档），
    逐档回落；只想要某固定档时直接调 _kw_resolve_all 再按档名挑。"""
    qname, url = _kw_resolve_all(rid)
    return url


_KG_SINGER_SONG_URL = ("http://mobilecdnbj.kugou.com/api/v3/singer/song?"
                        "singerid=%s&page=%d&pagesize=30")


def _kg_singer_songs(singerid, limit=300, pic=""):
    """酷狗某歌手的歌 -> [vod, ...]（与 _qq_song_to_vod 同形）。按酷狗 singerid 直接取歌，
    不搜名字：酷狗日韩名是假名（如宇多田ヒカル），QQ 搜假名只出 2 首，认不出。
    filename 形如“歌手 - 歌名”，duration 是秒数；3 线程并行取 10 页，每页 30 首，最多 300 首。"""
    sid = str(singerid or "").strip()
    if not sid:
        return []
    try:
        from concurrent.futures import ThreadPoolExecutor
    except Exception:
        ThreadPoolExecutor = None

    def _one_page(pg):
        try:
            r = requests.get(_KG_SINGER_SONG_URL % (sid, int(pg)), headers=_KG_UA, timeout=12)
            if r.status_code != 200:
                return []
            d = r.json() or {}
        except Exception:
            return []
        return ((d.get("data") or {}).get("info") or [])

    if ThreadPoolExecutor is not None:
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                pages = list(ex.map(_one_page, range(1, 11)))
        except Exception:
            pages = [_one_page(pg) for pg in range(1, 11)]
    else:
        pages = [_one_page(pg) for pg in range(1, 11)]
    out = []
    seen = set()
    for batch in pages:
        for it in batch:
            fn = str(it.get("filename") or "").strip()
            if not fn:
                continue
            singer, name = _parse_kg_filename(fn)
            name = name.strip()
            # 有的 filename 末尾多一个 " - "（如 "… - Merry Christmas Mr. Lawrence - "），去掉
            while name.endswith(" - "):
                name = name[:-3].strip()
            name = name.rstrip(" -").strip()
            if not name:
                continue
            singer = (singer or "").strip()
            try:
                dur = int(it.get("duration") or 0)
            except Exception:
                dur = 0
            key = name + "|" + singer
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "vod_id": _pack_song(name, singer, dur, pic or "", str(it.get("hash") or "")),
                "vod_name": name,
                "vod_pic": pic or "",
                "vod_remarks": singer,
            })
            if len(out) >= int(limit):
                return out
    return out


def _norm_singer(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def _qq_singer_songs(name, limit=300):
    """某歌手的歌：3 线程并行取 10 页（每页 30 首），按页码顺序合并，过滤出歌手栏里确实有该歌手的歌，去重后取前 limit 首。
    搜索接口每页固定 30 首（perpage 写 100 也只回 30），要更多只能翻页。
    并行只提速、不减量：顺序取约 14 秒，3 线程约 5~6 秒；线程数钉在 3，图稳不图快。"""
    target = _norm_singer(name)
    try:
        from concurrent.futures import ThreadPoolExecutor
    except Exception:
        ThreadPoolExecutor = None

    def _one_page(pg):
        try:
            return _qq_search(name, limit=30, page=pg) or []
        except Exception:
            return []

    if ThreadPoolExecutor is not None:
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                pages = list(ex.map(_one_page, range(1, 11)))
        except Exception:
            pages = [_one_page(pg) for pg in range(1, 11)]
    else:
        pages = [_one_page(pg) for pg in range(1, 11)]
    out = []
    seen = set()
    for batch in pages:
        for s in batch:
            singers = s.get("singer") or []
            ok = False
            for a in singers:
                an = _norm_singer(a.get("name") if isinstance(a, dict) else "")
                if an and target and (target in an or an in target):
                    ok = True
                    break
            if not ok:
                continue
            sname = str(s.get("songname") or s.get("name") or "").strip()
            if not sname:
                continue
            s_singer = "/".join(str(a.get("name") or "") for a in singers if isinstance(a, dict) and a.get("name"))
            key = sname + "|" + s_singer
            if key in seen:
                continue
            seen.add(key)
            out.append(s)
            if len(out) >= int(limit):
                return out
    return out


def _clean_id_piece(s):
    return str(s or "").replace("||", " ").replace("$", " ").replace("#", " ").strip()


def _clean_play_name(s):
    """播放串里显示用的歌名：$ 与 # 会切断播放串，必须去掉。"""
    return str(s or "").replace("$", " ").replace("#", " ").replace("\n", " ").strip()


def _pack_song(name, singer, dur, pic, mid=""):
    """歌曲 vod_id：歌名||歌手||时长秒||封面||songmid（5 段；酷狗歌无 songmid 时第 5 段为空）。
    songmid 用来在播放时按 id 取 QQ 歌词，不用再搜一遍。"""
    return "||".join([_clean_id_piece(name), _clean_id_piece(singer), str(int(dur or 0)),
                      _clean_id_piece(pic), _clean_id_piece(mid)])


def _song_mid(vod_id):
    """从歌曲 vod_id 取第 5 段 songmid；4 段旧 id 或无 mid 时回空串。"""
    parts = str(vod_id or "").split("||")
    return parts[4].strip() if len(parts) > 4 else ""


def _unpack_song(vod_id):
    parts = str(vod_id or "").split("||")
    name = parts[0].strip() if len(parts) > 0 else ""
    singer = parts[1].strip() if len(parts) > 1 else ""
    try:
        dur = int(parts[2]) if len(parts) > 2 else 0
    except Exception:
        dur = 0
    pic = parts[3].strip() if len(parts) > 3 else ""
    return name, singer, dur, pic


def _fmt_dur(sec):
    try:
        sec = int(sec)
    except Exception:
        return ""
    if sec <= 0:
        return ""
    return "%02d:%02d" % (sec // 60, sec % 60)


def _qq_song_to_vod(t):
    """QQ 音乐歌曲（榜单 data / 搜索 song 同构）-> 壳子 vod。"""
    if not isinstance(t, dict):
        return None
    name = str(t.get("songname") or t.get("name") or "").strip()
    if not name:
        return None
    singers = t.get("singer") or []
    singer = "/".join(str(a.get("name") or "") for a in singers if isinstance(a, dict) and a.get("name"))
    albummid = str(t.get("albummid") or "")
    pic = "https://y.qq.com/music/photo_new/T002R300x300M000%s.jpg" % albummid if albummid else ""
    try:
        dur = int(t.get("interval") or 0)
    except Exception:
        dur = 0
    album = t.get("albumname") or ""
    if not album and isinstance(t.get("album"), dict):
        album = str(t.get("album").get("name") or "")
    return {
        "vod_id": _pack_song(name, singer, dur, pic, str(t.get("songmid") or "")),
        "vod_name": name,
        "vod_pic": pic,
        "vod_actor": singer,
        "vod_remarks": _fmt_dur(dur),
        "vod_content": str(album),
    }


def _qq_singer_to_vod(s):
    """歌手原始项 -> 壳子 vod（点开详情出他的歌）。"""
    if not isinstance(s, dict):
        return None
    mid = str(s.get("Fsinger_mid") or "").strip()
    name = str(s.get("Fsinger_name") or "").strip()
    if not mid or not name:
        return None
    pic = "https://y.qq.com/music/photo_new/T001R300x300M000%s.jpg" % mid
    return {
        "vod_id": "singer||%s||%s" % (mid, _clean_id_piece(name)),
        "vod_name": name,
        "vod_pic": pic,
        "vod_actor": "",
        "vod_remarks": "歌手",
        "vod_content": "",
    }


def _kg_singer_to_vod(s):
    """酷狗歌手原始项 -> 壳子 vod（点开详情出他的歌，歌仍走 QQ 搜歌手名）。
    vod_id 带 4 段：singer||kg{singerid}||{名字}||{酷狗头像地址}，详情页用第 4 段当头像；
    imgurl 里的 {size} 占位换成 400。"""
    if not isinstance(s, dict):
        return None
    sid = str(s.get("singerid") or "").strip()
    name = str(s.get("singername") or "").strip()
    if not sid or not name:
        return None
    img = str(s.get("imgurl") or "").strip().replace("{size}", "400")
    return {
        "vod_id": "singer||kg%s||%s||%s" % (sid, _clean_id_piece(name), img),
        "vod_name": name,
        "vod_pic": img,
        "vod_actor": "",
        "vod_remarks": "歌手",
        "vod_content": "",
    }


# ===================== 哔哩 11 合 1（原码，只改类名） =====================
CATS_ORDER = ['演唱會', '演出现场', 'MV', '歌曲', '粤语歌曲', '老电影', '4k修复', '白噪音', '帕梅拉', '太極拳', '廣場舞', '健身', '舞蹈', '電影', '电影解说', '電視劇', '4K8K', '沙雕', '漫剧', '短剧', '模特', '小姐姐', '时尚', '潮流', '科技', '探索', '搞笑', 'AI', '人工智能', '宇宙', '路由器', '软件', '動物世界']
CATS = {'白噪音': ['白噪音4K', '窗白噪音4K', '环境白噪音4K', '自然白噪音4K', '助眠白噪音4K'], '帕梅拉': ['帕梅拉', '合集', 'Pamela Reif'], '太極拳': ['太極拳', '合集', '五連鞭'], '廣場舞': ['廣場舞'], '健身': ['健身', '瘦腿', '腹部', '手臂', '热身', '帕梅拉', '燃脂', '有氧', '拉伸'], '舞蹈': ['舞蹈', '宅舞', '街舞', '中国舞', '广场舞', '交谊舞', '舞蹈教程'], '電影': ['電影'], '电影解说': ['电影解说'], '電視劇': ['電視劇'], '4K8K': ['4K8K'], '沙雕': ['沙雕'], '漫剧': ['漫剧'], '短剧': ['短剧'], '模特': ['模特'], '小姐姐': ['小姐姐'], '时尚': ['时尚'], '潮流': ['潮流'], '科技': ['科技'], '探索': ['探索'], '搞笑': ['搞笑'], 'AI': ['AI'], '人工智能': ['人工智能'], '宇宙': ['宇宙'], '路由器': ['路由器'], '软件': ['软件'], '演唱會': ['演唱会', '邓紫棋', '鱼蛋', '何仟仟', '吴若希', '菊梓乔', '周杰伦', '陈奕迅', 'Beyond', '刘德华', '郭富城', '张学友', '黎明', '李宗盛', '邓丽君', '朴树', '林子祥', '任贤齐', '张信哲', '孙楠', '张宇', '周华健', '蔡依林', '薛之谦', '洛天依', '初音未来', '许嵩', '戴佩妮', '邓紫棋', '张韶涵', '蔡健雅', '莫文蔚', '刘若英', '周深', '毛不易', '汪苏泷', '李宇春', '徐佳莹', '杨宗纬', '胡彦斌', '杨千嬅', '张靓颖', '李荣浩', '杨丞琳', '林志炫', '陶喆', '胡夏', '李玉刚', '弦子', '陈小春', '萧亚轩', '鹿晗', '纵贯线', '许巍', '林俊杰', '赵雷', '谭咏麟', '凤凰传奇', '容祖儿', '周传雄', 'SHE', '苏打绿', '五月天', '张国荣', '梅艳芳', '孙燕姿', '李健', '华晨宇', '袁娅维', '大张伟', 'TFBOYS', '王俊凯', '易烊千玺', '王源', '田馥甄', '小虎队', '张杰', '王菲', '伍佰', '刀郎', '草蜢', '潘玮柏', '梁静茹', '林宥嘉', '蔡徐坤', '周慧敏', '李圣杰', '张惠妹', '萧敬腾', '周笔畅', '焦迈奇', '尤长靖', '郑中基', '谭维维', '陈慧娴', '张艺兴', '王嘉尔', '刘宪华', '张敬轩', '李克勤', '阿杜', '郭静', '崔健', '庾澄庆', '汪峰', '那英', '杨坤', '叶倩文', '王心凌', '张震岳', '韩红', '齐秦', '张雨生', '黄品源', '林忆莲', '丁当', '郑智化', '李玟', '谢霆锋', '黄小琥', '徐小凤', '任嘉伦', '卓依婷', '逃跑计划', '青鸟飞鱼', '飞儿乐队', '花儿乐队', '南拳妈妈', '水木年华', '动力火车', '筷子兄弟', '鹿先森乐队', '信乐队', '旅行团乐队', 'By2', '郁可唯', '宋亚森', '费玉清', '费翔', '金志文', '黄家强', '方大同', '吴克群', '罗大佑', '光良', '田震', '凤飞飞', '谭晶', '王杰', '羽泉', '金池', '屠洪刚', '戴荃', '郭采洁', '罗志祥', '王力宏', '林肯公园', '迈克尔杰克逊', '泰勒·斯威夫特', '阿黛尔', 'BIGBANG', 'LadyGaga', '贾斯丁比伯', '李贞贤', '酒井法子', '中岛美雪', '仓木麻衣', '后街男孩', '布兰妮', '夜愿乐队'], '動物世界': ['動物世界'], 'MV': ['MV'], '歌曲': ['歌曲'], '粤语歌曲': ['粤语歌曲'], '老电影': ['老电影'], '演出现场': ['演出现场'], '4k修复': ['4k修复']}
FILTERS = {'白噪音': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '白噪音4K'}, {'n': '窗白噪音', 'v': '窗白噪音4K'}, {'n': '环境白噪音', 'v': '环境白噪音4K'}, {'n': '自然白噪音', 'v': '自然白噪音4K'}, {'n': '助眠白噪音', 'v': '助眠白噪音4K'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '帕梅拉': [{'key': 'order', 'name': '排序', 'value': [{'n': '綜合排序', 'v': 'totalrank'}, {'n': '最多點擊', 'v': 'click'}, {'n': '最新發布', 'v': 'pubdate'}, {'n': '最多彈幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '時長', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分鐘以上', 'v': '4'}, {'n': '30~60分鐘', 'v': '3'}, {'n': '10~30分鐘', 'v': '2'}, {'n': '10分鐘以下', 'v': '1'}]}, {'key': 'tid', 'name': '分類', 'value': [{'n': '全部', 'v': ''}, {'n': '合集', 'v': '合集'}, {'n': 'Pamela Reif', 'v': 'Pamela Reif'}]}], '太極拳': [{'key': 'order', 'name': '排序', 'value': [{'n': '綜合排序', 'v': 'totalrank'}, {'n': '最多點擊', 'v': 'click'}, {'n': '最新發布', 'v': 'pubdate'}, {'n': '最多彈幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '時長', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分鐘以上', 'v': '4'}, {'n': '30~60分鐘', 'v': '3'}, {'n': '10~30分鐘', 'v': '2'}, {'n': '10分鐘以下', 'v': '1'}]}, {'key': 'tid', 'name': '分類', 'value': [{'n': '全部', 'v': ''}, {'n': '合集', 'v': '合集'}, {'n': '五連鞭', 'v': '五連鞭'}]}], '廣場舞': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '健身': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '健身'}, {'n': '瘦腿', 'v': '瘦腿'}, {'n': '腹部', 'v': '腹部'}, {'n': '手臂', 'v': '手臂'}, {'n': '热身', 'v': '热身'}, {'n': '帕梅拉', 'v': '帕梅拉'}, {'n': '燃脂', 'v': '燃脂'}, {'n': '有氧', 'v': '有氧'}, {'n': '拉伸', 'v': '拉伸'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '舞蹈': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '舞蹈'}, {'n': '宅舞', 'v': '宅舞'}, {'n': '街舞', 'v': '街舞'}, {'n': '中国舞', 'v': '中国舞'}, {'n': '广场舞', 'v': '广场舞'}, {'n': '交谊舞', 'v': '交谊舞'}, {'n': '教程', 'v': '舞蹈教程'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '電影': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '电影解说': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '電視劇': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '4K8K': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '沙雕': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '漫剧': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '短剧': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '模特': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '小姐姐': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '时尚': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '潮流': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '科技': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '探索': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '搞笑': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], 'AI': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '人工智能': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '宇宙': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '路由器': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '软件': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '演唱會': [{'key': 'tid', 'name': '分类', 'value': [{'n': '全部', 'v': '演唱会'}, {'n': '邓紫棋', 'v': '邓紫棋'}, {'n': '鱼蛋', 'v': '鱼蛋'}, {'n': '何仟仟', 'v': '何仟仟'}, {'n': '吴若希', 'v': '吴若希'}, {'n': '菊梓乔', 'v': '菊梓乔'}, {'n': '周杰伦', 'v': '周杰伦'}, {'n': '陈奕迅', 'v': '陈奕迅'}, {'n': 'Beyond', 'v': 'Beyond'}, {'n': '刘德华', 'v': '刘德华'}, {'n': '郭富城', 'v': '郭富城'}, {'n': '张学友', 'v': '张学友'}, {'n': '黎明', 'v': '黎明'}, {'n': '李宗盛', 'v': '李宗盛'}, {'n': '邓丽君', 'v': '邓丽君'}, {'n': '朴树', 'v': '朴树'}, {'n': '林子祥', 'v': '林子祥'}, {'n': '任贤齐', 'v': '任贤齐'}, {'n': '张信哲', 'v': '张信哲'}, {'n': '孙楠', 'v': '孙楠'}, {'n': '张宇', 'v': '张宇'}, {'n': '周华健', 'v': '周华健'}, {'n': '蔡依林', 'v': '蔡依林'}, {'n': '薛之谦', 'v': '薛之谦'}, {'n': '洛天依', 'v': '洛天依'}, {'n': '初音未来', 'v': '初音未来'}, {'n': '许嵩', 'v': '许嵩'}, {'n': '戴佩妮', 'v': '戴佩妮'}, {'n': '邓紫棋', 'v': '邓紫棋'}, {'n': '张韶涵', 'v': '张韶涵'}, {'n': '蔡健雅', 'v': '蔡健雅'}, {'n': '莫文蔚', 'v': '莫文蔚'}, {'n': '刘若英', 'v': '刘若英'}, {'n': '周深', 'v': '周深'}, {'n': '毛不易', 'v': '毛不易'}, {'n': '汪苏泷', 'v': '汪苏泷'}, {'n': '李宇春', 'v': '李宇春'}, {'n': '徐佳莹', 'v': '徐佳莹'}, {'n': '杨宗纬', 'v': '杨宗纬'}, {'n': '胡彦斌', 'v': '胡彦斌'}, {'n': '杨千嬅', 'v': '杨千嬅'}, {'n': '张靓颖', 'v': '张靓颖'}, {'n': '李荣浩', 'v': '李荣浩'}, {'n': '杨丞琳', 'v': '杨丞琳'}, {'n': '林志炫', 'v': '林志炫'}, {'n': '陶喆', 'v': '陶喆'}, {'n': '胡夏', 'v': '胡夏'}, {'n': '李玉刚', 'v': '李玉刚'}, {'n': '弦子', 'v': '弦子'}, {'n': '陈小春', 'v': '陈小春'}, {'n': '萧亚轩', 'v': '萧亚轩'}, {'n': '鹿晗', 'v': '鹿晗'}, {'n': '纵贯线', 'v': '纵贯线'}, {'n': '许巍', 'v': '许巍'}, {'n': '林俊杰', 'v': '林俊杰'}, {'n': '赵雷', 'v': '赵雷'}, {'n': '谭咏麟', 'v': '谭咏麟'}, {'n': '凤凰传奇', 'v': '凤凰传奇'}, {'n': '容祖儿', 'v': '容祖儿'}, {'n': '周传雄', 'v': '周传雄'}, {'n': 'SHE', 'v': 'SHE'}, {'n': '苏打绿', 'v': '苏打绿'}, {'n': '五月天', 'v': '五月天'}, {'n': '张国荣', 'v': '张国荣'}, {'n': '梅艳芳', 'v': '梅艳芳'}, {'n': '孙燕姿', 'v': '孙燕姿'}, {'n': '李健', 'v': '李健'}, {'n': '华晨宇', 'v': '华晨宇'}, {'n': '袁娅维', 'v': '袁娅维'}, {'n': '大张伟', 'v': '大张伟'}, {'n': 'TFBOYS', 'v': 'TFBOYS'}, {'n': '王俊凯', 'v': '王俊凯'}, {'n': '易烊千玺', 'v': '易烊千玺'}, {'n': '王源', 'v': '王源'}, {'n': '田馥甄', 'v': '田馥甄'}, {'n': '小虎队', 'v': '小虎队'}, {'n': '张杰', 'v': '张杰'}, {'n': '王菲', 'v': '王菲'}, {'n': '伍佰', 'v': '伍佰'}, {'n': '刀郎', 'v': '刀郎'}, {'n': '草蜢', 'v': '草蜢'}, {'n': '潘玮柏', 'v': '潘玮柏'}, {'n': '梁静茹', 'v': '梁静茹'}, {'n': '林宥嘉', 'v': '林宥嘉'}, {'n': '蔡徐坤', 'v': '蔡徐坤'}, {'n': '周慧敏', 'v': '周慧敏'}, {'n': '李圣杰', 'v': '李圣杰'}, {'n': '张惠妹', 'v': '张惠妹'}, {'n': '萧敬腾', 'v': '萧敬腾'}, {'n': '周笔畅', 'v': '周笔畅'}, {'n': '焦迈奇', 'v': '焦迈奇'}, {'n': '尤长靖', 'v': '尤长靖'}, {'n': '郑中基', 'v': '郑中基'}, {'n': '谭维维', 'v': '谭维维'}, {'n': '陈慧娴', 'v': '陈慧娴'}, {'n': '张艺兴', 'v': '张艺兴'}, {'n': '王嘉尔', 'v': '王嘉尔'}, {'n': '刘宪华', 'v': '刘宪华'}, {'n': '张敬轩', 'v': '张敬轩'}, {'n': '李克勤', 'v': '李克勤'}, {'n': '阿杜', 'v': '阿杜'}, {'n': '郭静', 'v': '郭静'}, {'n': '崔健', 'v': '崔健'}, {'n': '庾澄庆', 'v': '庾澄庆'}, {'n': '汪峰', 'v': '汪峰'}, {'n': '那英', 'v': '那英'}, {'n': '杨坤', 'v': '杨坤'}, {'n': '叶倩文', 'v': '叶倩文'}, {'n': '王心凌', 'v': '王心凌'}, {'n': '张震岳', 'v': '张震岳'}, {'n': '韩红', 'v': '韩红'}, {'n': '齐秦', 'v': '齐秦'}, {'n': '张雨生', 'v': '张雨生'}, {'n': '黄品源', 'v': '黄品源'}, {'n': '林忆莲', 'v': '林忆莲'}, {'n': '丁当', 'v': '丁当'}, {'n': '郑智化', 'v': '郑智化'}, {'n': '李玟', 'v': '李玟'}, {'n': '谢霆锋', 'v': '谢霆锋'}, {'n': '黄小琥', 'v': '黄小琥'}, {'n': '徐小凤', 'v': '徐小凤'}, {'n': '任嘉伦', 'v': '任嘉伦'}, {'n': '卓依婷', 'v': '卓依婷'}, {'n': '逃跑计划', 'v': '逃跑计划'}, {'n': '青鸟飞鱼', 'v': '青鸟飞鱼'}, {'n': '飞儿乐队', 'v': '飞儿乐队'}, {'n': '花儿乐队', 'v': '花儿乐队'}, {'n': '南拳妈妈', 'v': '南拳妈妈'}, {'n': '水木年华', 'v': '水木年华'}, {'n': '动力火车', 'v': '动力火车'}, {'n': '筷子兄弟', 'v': '筷子兄弟'}, {'n': '鹿先森乐队', 'v': '鹿先森乐队'}, {'n': '信乐队', 'v': '信乐队'}, {'n': '旅行团乐队', 'v': '旅行团乐队'}, {'n': 'By2', 'v': 'By2'}, {'n': '郁可唯', 'v': '郁可唯'}, {'n': '宋亚森', 'v': '宋亚森'}, {'n': '费玉清', 'v': '费玉清'}, {'n': '费翔', 'v': '费翔'}, {'n': '金志文', 'v': '金志文'}, {'n': '黄家强', 'v': '黄家强'}, {'n': '方大同', 'v': '方大同'}, {'n': '吴克群', 'v': '吴克群'}, {'n': '罗大佑', 'v': '罗大佑'}, {'n': '光良', 'v': '光良'}, {'n': '田震', 'v': '田震'}, {'n': '凤飞飞', 'v': '凤飞飞'}, {'n': '谭晶', 'v': '谭晶'}, {'n': '王杰', 'v': '王杰'}, {'n': '羽泉', 'v': '羽泉'}, {'n': '金池', 'v': '金池'}, {'n': '屠洪刚', 'v': '屠洪刚'}, {'n': '戴荃', 'v': '戴荃'}, {'n': '郭采洁', 'v': '郭采洁'}, {'n': '罗志祥', 'v': '罗志祥'}, {'n': '王力宏', 'v': '王力宏'}, {'n': '林肯公园', 'v': '林肯公园'}, {'n': '迈克尔杰克逊', 'v': '迈克尔杰克逊'}, {'n': '泰勒·斯威夫特', 'v': '泰勒·斯威夫特'}, {'n': '阿黛尔', 'v': '阿黛尔'}, {'n': 'BIGBANG', 'v': 'BIGBANG'}, {'n': 'LadyGaga', 'v': 'LadyGaga'}, {'n': '贾斯丁比伯', 'v': '贾斯丁比伯'}, {'n': '李贞贤', 'v': '李贞贤'}, {'n': '酒井法子', 'v': '酒井法子'}, {'n': '中岛美雪', 'v': '中岛美雪'}, {'n': '仓木麻衣', 'v': '仓木麻衣'}, {'n': '后街男孩', 'v': '后街男孩'}, {'n': '布兰妮', 'v': '布兰妮'}, {'n': '夜愿乐队', 'v': '夜愿乐队'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '動物世界': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], 'MV': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '歌曲': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '粤语歌曲': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '老电影': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '演出现场': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}], '4k修复': [{'key': 'order', 'name': '排序', 'value': [{'n': '综合排序', 'v': '0'}, {'n': '最多点击', 'v': 'click'}, {'n': '最新发布', 'v': 'pubdate'}, {'n': '最多弹幕', 'v': 'dm'}, {'n': '最多收藏', 'v': 'stow'}]}, {'key': 'duration', 'name': '时长', 'value': [{'n': '全部', 'v': '0'}, {'n': '60分钟以上', 'v': '4'}, {'n': '30~60分钟', 'v': '3'}, {'n': '10~30分钟', 'v': '2'}, {'n': '10分钟以下', 'v': '1'}]}]}
_LAST = [0.0]      # 上次 B站请求时刻（模块级，节流用）



class BiliSpider(_BaseSpider):
    def getName(self):
        return "B站视频"

    def init(self, extend):
        try:
            self.extendDict = json.loads(extend)
        except:
            self.extendDict = {}
        
        self.header = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/94.0.4606.54 Safari/537.36",
            "Referer": "https://www.bilibili.com",
        }

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeContent(self, filter=None):
        classes = [{'type_id': n, 'type_name': n} for n in CATS_ORDER]
        filters = {}
        for n in CATS_ORDER:
            filters[n] = FILTERS.get(n, [])
        return {'class': classes, 'filters': filters, 'list': []}

    def homeVideoContent(self):
        result = {}
        url = 'https://api.bilibili.com/x/web-interface/index/top/feed/rcmd?y_num=1&fresh_type=3&feed_version=SEO_VIDEO&fresh_idx_1h=1&fetch_row=1&fresh_idx=1&brush=0&homepage_ver=1&ps=20'
        r = requests.get(url, headers=self.header, timeout=5)
        data = json.loads(self.cleanText(r.text))
        try:
            result['list'] = []
            vodList = data['data']['item']
            for vod in vodList:
                aid = str(vod['id']).strip()
                title = self.removeHtmlTags(vod['title']).strip()
                img = vod['pic'].strip()
                remark = time.strftime('%H:%M:%S', time.gmtime(vod['duration']))
                if remark.startswith('00:'):
                    remark = remark[3:]
                if remark == '00:00':
                    continue
                result['list'].append({
                    'vod_id': aid,
                    'vod_name': title,
                    'vod_pic': img,
                    'vod_remarks': remark
                })
        except:
            pass
        return result

    def categoryContent(self, cid, page, filter, ext):
        """大类 cid + 子类型（tid/kw 关键词）+ 排序 order + 时长 duration；未选则落回该大类第一个关键词"""
        try:
            page = int(page)
        except Exception:
            page = 1
        cid = str(cid or '')
        kws = CATS.get(cid) or []
        kw = ''
        order = ''
        duration = ''
        if isinstance(ext, dict):
            kw = str(ext.get('tid') or ext.get('kw') or '').strip()
            order = str(ext.get('order') or '').strip()
            duration = str(ext.get('duration') or '').strip()
        if isinstance(filter, dict):
            if not kw:
                kw = str(filter.get('tid') or filter.get('kw') or '').strip()
            if not order:
                order = str(filter.get('order') or '').strip()
            if not duration:
                duration = str(filter.get('duration') or '').strip()
        if not kw:
            kw = kws[0] if kws else cid
        return self._search(kw, page, order, duration)

    def detailContent(self, did):
        aid = did[0]
        if aid.startswith('UP主&&&'):
            bizId = aid[6:]
            oid = ''
            url = f'https://api.bilibili.com/x/v2/medialist/resource/list?mobi_app=web&type=1&oid={oid}&biz_id={bizId}&otype=1&ps=100&direction=false&desc=true&sort_field=1&tid=0&with_current=false'
            r = self.fetch(url, headers=self.header, timeout=5)
            videoList = r.json()['data']['media_list']
            vod = {
                "vod_id": aid,
                "vod_name": '播放列表',
                'vod_play_from': 'B站视频'
            }
            playUrl = ''
            for video in videoList:
                remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
                name = self.removeHtmlTags(video['title']).strip().replace("#", "-").replace('$', '*')
                if remark.startswith('00:'):
                    remark = remark[3:]
                playUrl += f"[{remark}]/{name}$bvid&&&{video['bv_id']}#"
            vod['vod_play_url'] = playUrl.strip('#')
            result = {'list': [vod]}
            return result
        url = f"https://api.bilibili.com/x/web-interface/view?aid={aid}"
        r = self.fetch(url, headers=self.header, timeout=10)
        data = json.loads(self.cleanText(r.text))
        if "staff" in data['data']:
            director = ''
            for staff in data['data']['staff']:
                director += '[a=cr:{{"id":"UP主&&&{}","name":"{}"}}/]{}[/a],'.format(staff['mid'], staff['name'], staff['name'])
        else:
            director = '[a=cr:{{"id":"UP主&&&{}","name":"{}"}}/]{}[/a]'.format(data['data']['owner']['mid'], data['data']['owner']['name'], data['data']['owner']['name'])
        vod = {
            "vod_id": aid,
            "vod_name": self.removeHtmlTags(data['data']['title']),
            "vod_pic": data['data']['pic'],
            "type_name": data['data']['tname'],
            "vod_year": datetime.fromtimestamp(data['data']['pubdate']).strftime('%Y-%m-%d %H:%M:%S'),
            "vod_content": data['data']['desc'].replace('\xa0', ' ').replace('\n\n', '\n').strip(),
            "vod_director": director
        }
        videoList = data['data']['pages']
        playUrl = ''
        for video in videoList:
            remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
            name = self.removeHtmlTags(video['part']).strip().replace("#", "-").replace('$', '*')
            if remark.startswith('00:'):
                remark = remark[3:]
            playUrl = playUrl + f"[{remark}]/{name}${aid}_{video['cid']}#"
        url = f'https://api.bilibili.com/x/web-interface/archive/related?aid={aid}'
        r = self.fetch(url, headers=self.header, timeout=5)
        data = json.loads(self.cleanText(r.text))
        videoList = data['data']
        playUrl = playUrl.strip('#') + '$$$'
        for video in videoList:
            remark = time.strftime('%H:%M:%S', time.gmtime(video['duration']))
            if remark.startswith('00:'):
                remark = remark[3:]
            name = self.removeHtmlTags(video['title']).strip().replace("#", "-").replace('$', '*')
            playUrl = playUrl + '[{}]/{}${}_{}#'.format(remark, name, video['aid'], video['cid'])
        vod['vod_play_from'] = 'B站视频$$$相关视频'
        vod['vod_play_url'] = playUrl.strip('#')
        result = {
            'list': [
                vod
            ]
        }
        return result

    def searchContent(self, key, quick, pg=1):
        if quick:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        return self._search(key, page)

    def _throttle(self):
        """同实例两次 B站请求至少间隔 0.6s，降低被风控概率"""
        now = time.time()
        gap = now - _LAST[0]
        if gap < 0.6:
            time.sleep(0.6 - gap)
        _LAST[0] = time.time()

    def _search(self, kw, page, order='', duration=''):
        """搜索/分类统一出口：412、空响应、非 JSON 一律返回空列表，绝不抛异常；
        order/duration 对应 B站搜索参数（0/空 = 默认，省略不传）"""
        result = {'list': [], 'page': page, 'pagecount': 1, 'limit': 0, 'total': 0}
        try:
            self._throttle()
            url = ('https://api.bilibili.com/x/web-interface/wbi/search/type'
                   '?search_type=video&keyword={}&page={}').format(quote(str(kw)), page)
            if order and order != '0':
                url += '&order=' + quote(str(order))
            if duration and duration != '0':
                url += '&duration=' + quote(str(duration))
            r = self.fetch(url, headers=self.header, timeout=10)
            txt = self.cleanText(r.text or '')
            jo = json.loads(txt) if txt.strip() else {}
        except Exception as e:
            print('[bili] search kw={} page={} err={}'.format(kw, page, repr(e)))
            return result
        data = jo.get('data') or {}
        if jo.get('code') != 0 or 'result' not in data:
            tag = '风控(v_voucher)' if 'v_voucher' in data else '无结果'
            print('[bili] search kw={} page={} {} code={} msg={}'.format(
                kw, page, tag, jo.get('code'), jo.get('message')))
            return result
        videos = []
        for vod in (data.get('result') or []):
            if vod.get('type') != 'video':
                continue
            aid = str(vod.get('aid', '')).strip()
            if not aid:
                continue
            title = self.removeHtmlTags(self.cleanText(str(vod.get('title', ''))))
            pic = str(vod.get('pic', '') or '').strip()
            img = 'https:' + pic if pic else ''
            videos.append({'vod_id': aid, 'vod_name': title,
                           'vod_pic': img,
                           'vod_remarks': self._fmtDur(str(vod.get('duration', '') or ''))})
        numPages = data.get('numPages') or 1
        result['list'] = videos
        result['pagecount'] = int(numPages)
        result['limit'] = len(videos)
        result['total'] = data.get('numResults') or len(videos)
        return result

    def _fmtDur(self, s):
        """时长格式化：兼容 MM:SS / H:MM:SS / 纯秒数"""
        s = str(s or '').strip()
        if not s:
            return ''
        if ':' not in s:
            if not s.isdigit():
                return ''
            sec = int(s)
            h, m, r = sec // 3600, (sec % 3600) // 60, sec % 60
            if h:
                return '{:02d}:{:02d}:{:02d}'.format(h, m, r)
            return '{:02d}:{:02d}'.format(m, r)
        nums = []
        for p in s.split(':'):
            p = p.strip()
            nums.append(int(p) if p.isdigit() else 0)
        if len(nums) >= 3:
            return '{:02d}:{:02d}:{:02d}'.format(nums[0], nums[1], nums[2])
        if len(nums) == 2:
            m, r = nums[0], nums[1]
            if m >= 60:
                return '{:02d}:{:02d}:{:02d}'.format(m // 60, m % 60, r)
            return '{:02d}:{:02d}'.format(m, r)
        return ''

    def playUrlJson(self, aid, cid, qn):
        """请求 playurl（fnval=1 → durl 直链形态；B站现返回单段 mp4），失败返回 {}"""
        url = ('https://api.bilibili.com/x/player/playurl?avid={}&cid={}&qn={}'
               '&fnval=1&fnver=0&fourk=1&_={}').format(aid, cid, qn, int(time.time() * 1000))
        try:
            r = self.fetch(url, headers=self.header, timeout=8)
            return json.loads(self.cleanText(r.text))
        except:
            return {}

    def playUrlDashAudio(self, aid, cid):
        """fnval=16 取 DASH 纯音频：取 dash.audio 里 bandwidth 最大的一条（30280 约 192k）；失败返回 ''。
        实测未签名的 playurl 也回 code 0，WBI 签名不是必需的；拿不到就回 '' 走 mp4 兜底。"""
        url = ('https://api.bilibili.com/x/player/playurl?avid={}&cid={}&qn=0'
               '&fnval=16&fnver=0&fourk=1&_={}').format(aid, cid, int(time.time() * 1000))
        try:
            r = self.fetch(url, headers=self.header, timeout=8)
            jd = json.loads(self.cleanText(r.text))
        except Exception:
            return ''
        audios = ((jd.get('data') or {}).get('dash') or {}).get('audio') or []
        best = None
        for a in audios:
            if a.get('baseUrl') and (best is None or (a.get('bandwidth') or 0) > (best.get('bandwidth') or 0)):
                best = a
        return (best or {}).get('baseUrl') or ''

    def playerContent(self, flag, pid, vipFlags):
        result = {}

        # 1. 解析aid和cid
        if pid.startswith('bvid&&&'):
            url = "https://api.bilibili.com/x/web-interface/view?bvid={}".format(pid[7:])
            r = self.fetch(url, headers=self.header, timeout=10)
            data = r.json()['data']
            aid = data['aid']
            cid = data['cid']
        else:
            idList = pid.split("_")
            aid = idList[0]
            cid = idList[1]

        # 2. 照一键的方法：720p优先，逐档取单条直链（64=720p → 32=480p → 16=360p），
        #    取到即停，不再返回多清晰度列表（多清晰度时壳默认的那档容易偏低）。
        #    直链带 deadline 时效，一律实时解析、不缓存。
        # 2a. 纯音频优先：先试 fnval=16 取 DASH 音频流（.m4s，30280 约 192k），
        #     拿到直接返回；拿不到再走下面 fnval=1 的 mp4 兜底。
        url = self.playUrlDashAudio(aid, cid)
        if url:
            result["parse"] = 0
            result["url"] = url
            result["header"] = self.header
            result['danmaku'] = 'https://api.bilibili.com/x/v1/dm/list.so?oid={}'.format(cid)
            return result
        url = ""
        for qn in (64, 32, 16):
            jd = self.playUrlJson(aid, cid, qn)
            durl = ((jd.get('data') or {}).get('durl')) or []
            if durl and durl[0].get('url'):
                url = durl[0]['url']
                break

        if not url:
            print('[bili] 未取到直链 aid={} cid={}'.format(aid, cid))
            return result

        result["parse"] = 0
        result["url"] = url
        result["header"] = self.header
        result['danmaku'] = 'https://api.bilibili.com/x/v1/dm/list.so?oid={}'.format(cid)
        return result

    def destroy(self):
        pass

    def removeHtmlTags(self, src):
        from re import sub, compile
        clean = compile('<.*?>')
        return sub(clean, '', src)


# ===================== 搭配层：QQ 音乐索引 + 酷我播放 v24（哔哩兜底） =====================
# 首页/分类/详情/搜索走 QQ 音乐；点歌只在哔哩搜“歌名 歌手”，挑最像的一条取直链。
# 歌曲 vod_id 形如“歌名||歌手||时长秒||封面||songmid/hash”（5 段；QQ 歌第 5 段是 songmid，酷狗歌是 hash，无时为空）；歌手 vod_id 形如“singer||mid||歌手名”，点开详情出他的歌。
# 播放串形如“播放$bili:歌名||歌手||songmid/hash||时长秒”，单首歌多版本是“标题$bili_aid:aid||歌名||歌手||songmid/hash||时长秒”。播的时候按第 3 段区分走 QQ 还是酷狗取词（32 位十六进制是酷狗 hash，须带时长），写进 playerContent 的 lrc/lyric/lyrics。


def _dur_seconds(s):
    """'MM:SS' / 'HH:MM:SS' / 纯秒数 → 秒数，解析失败返回 -1。"""
    s = str(s or "").strip()
    if not s:
        return -1
    try:
        if ":" in s:
            sec = 0
            for p in s.split(":"):
                sec = sec * 60 + int(p)
            return sec
        if s.isdigit():
            return int(s)
    except Exception:
        pass
    return -1


def _norm_title(s):
    return re.sub(r"[《》〈〉\[\]【】\s·.]", "", str(s or ""))


class Spider(_BaseSpider):
    """QQ 音乐索引 + 酷我播放（哔哩兜底）。"""

    def __init__(self):
        self._bili = BiliSpider()

    def getName(self):
        return "天扬音乐"

    def init(self, extend=""):
        try:
            self._bili.init(extend)
        except Exception:
            pass

    def destroy(self):
        try:
            self._bili.destroy()
        except Exception:
            pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # ---- QQ 音乐索引 ----
    def _all_classes(self):
        # 歌手分类全部放最前面，榜单排后面；酷狗精选专区 5 类追加在最后，不动已有的顺序。
        classes = []
        for name, key in _QQ_SINGERS:
            classes.append({"type_id": "sg:" + key, "type_name": name})
        for name, key in _KG_SINGERS:
            classes.append({"type_id": "kg:" + key, "type_name": name})
        for name, pid in _QQ_CHARTS:
            classes.append({"type_id": pid, "type_name": name})
        for name, tagid in _KG_TAGS:
            classes.append({"type_id": "kgtag:%d" % tagid, "type_name": name})
        return classes

    def homeContent(self, filter):
        classes = self._all_classes()
        try:
            tracks = _qq_tracks(_QQ_CHARTS[0][1])[:20]
            vods = [v for v in (_qq_song_to_vod(t) for t in tracks) if v]
        except Exception:
            vods = []
        return {"class": classes, "list": vods, "filters": {}}

    def homeVideoContent(self):
        try:
            tracks = _qq_tracks(_QQ_CHARTS[0][1])[:20]
            vods = [v for v in (_qq_song_to_vod(t) for t in tracks) if v]
        except Exception:
            vods = []
        return {"list": vods}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        tid = str(tid or "")
        if tid.startswith("sg:"):
            # 歌手列表接口固定每页 100 条
            singers, pagecount = _qq_singers(tid[3:], page=page, pagesize=100)
            vods = [v for v in (_qq_singer_to_vod(s) for s in singers) if v]
            return {"page": page, "pagecount": pagecount, "limit": 100, "total": 0, "list": vods}
        if tid.startswith("kg:"):
            # 酷狗日韩歌手列表，每页 100 条
            singers, pagecount = _kg_singers(tid[3:], page=page, pagesize=100)
            vods = [v for v in (_kg_singer_to_vod(s) for s in singers) if v]
            return {"page": page, "pagecount": pagecount, "limit": 100, "total": 0, "list": vods}
        if tid.startswith("kgtag:"):
            # 酷狗精选专区分类下的歌单列表，每页 30 个歌单
            try:
                tagid = int(tid[6:])
            except Exception:
                return {"page": page, "pagecount": 1, "limit": 30, "total": 0, "list": []}
            specials, pagecount = _kg_specials(tagid, page=page, pagesize=30)
            vods = [v for v in (_kg_special_to_vod(s) for s in specials) if v]
            return {"page": page, "pagecount": pagecount, "limit": 30, "total": 0, "list": vods}
        tracks = _qq_tracks(tid)
        total = len(tracks)
        pagecount = (total + _QQ_PAGE - 1) // _QQ_PAGE if total else 1
        start = (page - 1) * _QQ_PAGE
        vods = [v for v in (_qq_song_to_vod(t) for t in tracks[start:start + _QQ_PAGE]) if v]
        return {"page": page, "pagecount": pagecount, "limit": _QQ_PAGE, "total": total, "list": vods}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) else ids
        raw = str(raw or "")
        if raw.startswith("singer||"):
            return self._singer_detail(raw)
        if raw.startswith("kgspecial||"):
            return self._special_detail(raw)
        name, singer, dur, pic = _unpack_song(raw)
        mid = _song_mid(raw)
        if not name:
            return {"list": []}
        # 单首歌详情：先在哔哩搜“歌名 歌手”，把多个版本（原唱/现场/MV/翻唱…）都列出来让用户挑；
        # 搜不到才退回原来的单条默认播放串。播放串里带上 songmid，播的时候按 id 取 QQ 歌词。
        versions = self._bili_versions(name, singer, limit=20)
        if versions:
            entries = []
            for v in versions:
                aid = str(v.get("vod_id") or "").strip()
                if not aid:
                    continue
                title = _clean_play_name(str(v.get("vod_name") or "").strip())
                if len(title) > 50:
                    title = title[:50]
                if not title:
                    title = name
                entries.append("%s$bili_aid:%s||%s||%s||%s||%s" % (
                    title, aid, _clean_play_name(name), _clean_play_name(singer), mid, dur))
            if entries:
                vod = {
                    "vod_id": raw,
                    "vod_name": name,
                    "vod_actor": singer,
                    "vod_pic": pic,
                    "vod_remarks": _fmt_dur(dur),
                    "vod_content": "",
                    "vod_play_from": "天扬音乐",
                    "vod_play_url": "#".join(entries),
                }
                return {"list": [vod]}
        vod = {
            "vod_id": raw,
            "vod_name": name,
            "vod_actor": singer,
            "vod_pic": pic,
            "vod_remarks": _fmt_dur(dur),
            "vod_content": "",
            "vod_play_from": "天扬音乐",
            "vod_play_url": "播放$bili:%s||%s||%s||%s" % (name, singer, mid, dur),
        }
        return {"list": [vod]}

    def _singer_detail(self, raw):
        """歌手详情：搜歌手名、过滤出他的歌，做成播放列表（每首都是 bili: 播放串；
        前缀是路由标记，v24 实际先走酷我播）。"""
        parts = raw.split("||")
        name = parts[2].strip() if len(parts) > 2 else ""
        mid = parts[1].strip() if len(parts) > 1 else ""
        if not name:
            return {"list": []}
        if len(parts) > 3 and parts[3].strip():
            # 酷狗歌手：第 4 段就是酷狗头像地址
            pic = parts[3].strip()
        elif mid:
            pic = "https://y.qq.com/music/photo_new/T001R300x300M000%s.jpg" % mid
        else:
            pic = ""
        songs = []
        entries = []
        if mid.startswith("kg"):
            # 酷狗歌手（日韩）：按酷狗 singerid 直接取歌，不搜名字。
            # 酷狗日韩名是假名（如宇多田ヒカル），QQ 搜假名只出 2 首，认不出；按 id 取能出满 300 首。
            vods = _kg_singer_songs(mid[2:], limit=300, pic=pic)
            for v in vods:
                sname, ssinger, sdur, _ = _unpack_song(v["vod_id"])
                if not sname:
                    continue
                entries.append("%s$bili:%s||%s||%s||%s" % (
                    _clean_play_name(sname), sname, ssinger, _song_mid(v["vod_id"]), sdur))
        else:
            songs = _qq_singer_songs(name, limit=300)
            for s in songs:
                v = _qq_song_to_vod(s)
                if not v:
                    continue
                sname, ssinger, sdur, _ = _unpack_song(v["vod_id"])
                if not sname:
                    continue
                entries.append("%s$bili:%s||%s||%s||%s" % (
                    _clean_play_name(sname), sname, ssinger, _song_mid(v["vod_id"]), sdur))
        vod = {
            "vod_id": raw,
            "vod_name": name,
            "vod_actor": name,
            "vod_pic": pic,
            "vod_remarks": "歌手",
            "vod_content": "",
            "vod_play_from": "天扬音乐",
            "vod_play_url": "#".join(entries),
        }
        return {"list": [vod]}

    def _special_detail(self, raw):
        """酷狗歌单详情：取歌单里的歌（最多 300 首），做成播放列表（每首都是 bili: 播放串；
        前缀是路由标记，v24 实际先走酷我播）。vod_id 4 段：kgspecial||{specialid}||{歌单名}||{封面}，
        封面直接当歌单封面与歌的封面。"""
        parts = raw.split("||")
        try:
            specialid = int(parts[1])
        except Exception:
            return {"list": []}
        name = parts[2].strip() if len(parts) > 2 else ""
        pic = parts[3].strip() if len(parts) > 3 else ""
        if not name:
            return {"list": []}
        songs = _kg_special_songs(specialid, limit=300)
        entries = []
        for s in songs:
            sname = str(s.get("name") or "").strip()
            ssinger = str(s.get("singer") or "").strip()
            if not sname:
                continue
            entries.append("%s$bili:%s||%s||%s||%s" % (
                _clean_play_name(sname), sname, ssinger,
                str(s.get("hash") or ""), int(s.get("dur") or 0)))
        vod = {
            "vod_id": raw,
            "vod_name": name,
            "vod_actor": "",
            "vod_pic": pic,
            "vod_remarks": "歌单",
            "vod_content": "",
            "vod_play_from": "天扬音乐",
            "vod_play_url": "#".join(entries),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if quick:
            # 快搜只要快：只取 1 页 30 首
            songs = _qq_search(kw, limit=30, page=page)
            vods = [v for v in (_qq_song_to_vod(t) for t in songs) if v]
            return {"list": vods}
        # 正常搜：壳子 1 页 = QQ 3 页（90 首），3 线程并行取；返回 pagecount 让壳子能翻页看到全量
        base = (page - 1) * 3 + 1
        try:
            from concurrent.futures import ThreadPoolExecutor
        except Exception:
            ThreadPoolExecutor = None

        def _one(p):
            try:
                return _qq_search_total(kw, limit=30, page=p)
            except Exception:
                return [], 0

        if ThreadPoolExecutor is not None:
            try:
                with ThreadPoolExecutor(max_workers=3) as ex:
                    results = list(ex.map(_one, (base, base + 1, base + 2)))
            except Exception:
                results = [_one(p) for p in (base, base + 1, base + 2)]
        else:
            results = [_one(p) for p in (base, base + 1, base + 2)]
        songs = []
        total = 0
        for lst, t in results:
            songs.extend(lst or [])
            if t and not total:
                total = t
        vods = []
        seen = set()
        for t in songs:
            v = _qq_song_to_vod(t)
            if not v:
                continue
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            vods.append(v)
        try:
            pagecount = (int(total) + 89) // 90 if total else (page + 1 if vods else page)
        except Exception:
            pagecount = page + 1 if vods else page
        return {"list": vods, "page": page, "pagecount": pagecount, "limit": 90, "total": total}

    # ---- 播放：酷我主路 + 哔哩兜底 ----
    def playerContent(self, flag, id, vipFlags=None):
        # 播放地址包 mp3:// 前缀：壳子的 NonVideoRouter 会把它送进黑胶音乐播放器后台播，
        # 整单（详情页选集列表）自动连播，不用一首一首返回再点。
        # 歌词：播放串里带了 QQ songmid 就并行取 QQ 歌词（LRC 明文），和取链同时跑、不拖慢起播；
        # 取到就同时写 lyric 与 lyrics 两个键（壳子用哪个键读不确定，两个都给），取不到就只播不带词。
        pid = str(id or "")
        mid = ""
        dur = 0
        try:
            if pid.startswith("bili_aid:"):
                pp = pid[9:].split("||")
                mid = pp[3].strip() if len(pp) > 3 else ""
                dur = int(pp[4]) if len(pp) > 4 else 0
            elif pid.startswith("bili:"):
                pp = pid[5:].split("||")
                mid = pp[2].strip() if len(pp) > 2 else ""
                dur = int(pp[3]) if len(pp) > 3 else 0
        except Exception:
            mid = ""
            dur = 0
        lyric_box = {}
        th = None
        if mid:
            try:
                import threading

                def _fetch_lyric():
                    try:
                        # 32 位十六进制是酷狗 hash（须带时长取词），14 位是 QQ songmid
                        if _is_kg_hash(mid):
                            lyric_box["lyric"] = _kg_lyric(mid, dur)
                        else:
                            lyric_box["lyric"] = _qq_lyric(mid)
                    except Exception:
                        lyric_box["lyric"] = ""

                th = threading.Thread(target=_fetch_lyric, daemon=True)
                th.start()
            except Exception:
                th = None
        res = {}
        if pid.startswith("bili_aid:"):
            res = self._play_bili_aid(pid[9:], flag, vipFlags)
        elif pid.startswith("bili:"):
            res = self._play_bili(pid[5:], flag, vipFlags)
        elif pid.startswith("bvid&&&"):
            res = self._norm_header(self._safe_bili_player(flag, pid, vipFlags))
        elif pid.startswith("BV"):
            res = self._norm_header(self._safe_bili_player(flag, "bvid&&&" + pid, vipFlags))
        elif "_" in pid:
            a0 = pid.split("_", 1)[0]
            if a0.isdigit():
                res = self._norm_header(self._safe_bili_player(flag, pid, vipFlags))
        if th is not None:
            try:
                th.join(timeout=8)
            except Exception:
                pass
            lyc = str(lyric_box.get("lyric") or "").strip()
            if lyc and isinstance(res, dict) and res.get("url"):
                # 壳子认的键是 lrc（Result bean @SerializedName("lrc")，经 NonVideoRouter 传给黑胶播放器）；
                # lyric/lyrics 也一起给，别的壳子/路子可能认这两个。
                res["lrc"] = lyc
                res["lyric"] = lyc
                res["lyrics"] = lyc
        return self._to_audio(res)

    def _to_audio(self, res):
        """播放地址加 mp3:// 前缀，走音乐播放器。"""
        if isinstance(res, dict):
            url = str(res.get("url") or "")
            if url.startswith("http://") or url.startswith("https://"):
                res["url"] = "mp3://" + url
        return res

    def _safe_bili_player(self, flag, pid, vipFlags):
        try:
            return self._bili.playerContent(flag, pid, vipFlags) or {}
        except Exception:
            return {}

    def _norm_header(self, res):
        # playerContent 的 header 必须用 json 字符串，dict 在 OK 壳上是已知失效形态
        if isinstance(res, dict) and isinstance(res.get("header"), dict):
            try:
                res["header"] = json.dumps(res["header"], ensure_ascii=False)
            except Exception:
                pass
        return res

    def _bili_cid(self, aid):
        """取首个分 P 的 cid：先走 x/player/pagelist（风控最松，沙箱也能通），失败再走 view 接口。"""
        try:
            url = "https://api.bilibili.com/x/player/pagelist?aid=%s&jsonp=jsonp" % aid
            r = self._bili.fetch(url, headers=self._bili.header, timeout=10)
            data = (r.json() or {}).get("data") or []
            if data and data[0].get("cid"):
                return str(data[0]["cid"])
        except Exception:
            pass
        try:
            url = "https://api.bilibili.com/x/web-interface/view?aid=%s" % aid
            r = self._bili.fetch(url, headers=self._bili.header, timeout=10)
            data = (r.json() or {}).get("data") or {}
            cid = data.get("cid")
            if cid:
                return str(cid)
            pages = data.get("pages") or []
            if pages and pages[0].get("cid"):
                return str(pages[0]["cid"])
        except Exception:
            pass
        return ""

    def _play_bili_aid(self, payload, flag, vipFlags):
        """播指定的哔哩视频：payload 是 'aid'、'aid||歌名||歌手' 或 'aid||歌名||歌手||songmid'。
        v24 主路翻转：先走酷我（多档次取链），酷我搜不到或三档都取不到链时才回落哔哩取该视频的直链。
        cid 只在用户真点这一条时才取，不提前取全部。
        songmid 不在这里用（歌词由 playerContent 并行取），只取前三段。"""
        parts = str(payload or "").split("||")
        aid = parts[0].strip() if len(parts) > 0 else ""
        name = parts[1].strip() if len(parts) > 1 else ""
        singer = parts[2].strip() if len(parts) > 2 else ""
        if not aid and not name:
            return {}
        # 主路：酷我先行
        if name:
            res = self._play_kuwo(name, singer)
            if res.get("url"):
                return res
        if not aid:
            return {}
        cid = self._bili_cid(aid)
        if cid:
            try:
                res = self._bili.playerContent(flag, "%s_%s" % (aid, cid), vipFlags) or {}
            except Exception:
                res = {}
            if res.get("url"):
                return self._norm_header(res)
        return {}

    def _play_bili(self, payload, flag, vipFlags):
        """payload: '歌名||歌手' 或 '歌名||歌手||songmid'。
        v24 主路翻转：先走酷我（多档次取链），酷我搜不到或三档都取不到链时才回落哔哩：
        搜“歌名 歌手”，按标题 + 歌手 + 时长挑最像的一条取直链（前 3 条逐个试）。
        songmid 不在这里用（歌词由 playerContent 并行取），只取前两段。"""
        parts = str(payload or "").split("||")
        name = parts[0].strip() if len(parts) > 0 else ""
        singer = parts[1].strip() if len(parts) > 1 else ""
        kw = (name + " " + singer).strip()
        if not kw:
            return {}
        # 主路：酷我先行
        res = self._play_kuwo(name, singer)
        if res.get("url"):
            return res
        # 兜底：哔哩三条逐个试
        try:
            sres = self._bili.searchContent(kw, False, "1")
            videos = (sres or {}).get("list") or []
        except Exception:
            videos = []
        # 按打分取前 3 条逐个试：最好那条取不到链就顺延下一条，别一首歌直接判死刑。
        for best in (self._rank_music(videos, name, singer, limit=3) if videos else []):
            aid = str(best.get("vod_id") or "")
            if not aid:
                continue
            cid = self._bili_cid(aid)
            if not cid:
                continue
            try:
                res = self._bili.playerContent(flag, "%s_%s" % (aid, cid), vipFlags) or {}
            except Exception:
                res = {}
            if res.get("url"):
                return self._norm_header(res)
        return {}

    def _play_kuwo(self, name, singer):
        """酷我播放主路（v24）：先走歌手页（歌手名 -> artistid -> 歌单里按歌名精确找原版），
        找不到再走通用搜歌；搜到 rid 后按 320K → 128K 逐档取链，第一档取到即停（无损已略过）；
        搜不到或三档都拿不到返回 {}。返回单条 url 形态（不改 _to_audio）。"""
        rid = ""
        try:
            rid = _kw_artist_song_rid(name, singer)
        except Exception:
            rid = ""
        if not rid:
            try:
                results = _kw_search(name, singer)
            except Exception:
                results = []
            rid = _kw_pick_best(results, name, singer)
        if not rid:
            return {}
        try:
            qname, url = _kw_resolve_all(rid)
        except Exception:
            return {}
        if not url:
            return {}
        return self._norm_header({"parse": 0, "url": url, "header": dict(_KW_PLAY_UA)})

    def _title_matches(self, t, vt):
        """歌名（去括号后缀后）是否出现在视频标题里：全中，或前 4 字中。
        单字歌名（如“枫”）也算：len<2 的旧关卡会把所有单字歌名挡在外面。"""
        if not t:
            return False
        if t in vt:
            return True
        if len(t) >= 4 and t[:4] in vt:
            return True
        return False

    def _score_music(self, v, name, singer):
        """音乐挑歌打分：歌名对上 +50 / 前 4 字 +30，歌手（任一片段）在标题里 +20，时长 30-600 秒 +10，超长 -10，非原唱形态 -15，靠前 +0~10。"""
        base = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", str(name or ""))
        t = _norm_title(base)
        vt_raw = str(v.get("vod_name") or "")
        vt = _norm_title(vt_raw)
        score = 0
        if t and t in vt:
            score += 50
        elif t and len(t) >= 4 and t[:4] in vt:
            score += 30
        if singer:
            for one in re.split(r"[/_ ]", str(singer)):
                one = _norm_title(one)
                if one and len(one) >= 2 and one in vt:
                    score += 20
                    break
        dur = _dur_seconds(str(v.get("vod_remarks") or ""))
        if 30 <= dur <= 600:
            score += 10
        if dur > 1800:
            score -= 10
        for bad in ("鼓谱", "琴谱", "伴奏", "教学", "教程", "弹奏", "翻唱", "合集", "盘点", "混剪", "剪辑", "试听", "伪唱跳", "伪唱", "饭制", "翻跳"):
            if bad in vt_raw:
                score -= 15
                break
        if "dj" in vt_raw.lower():
            score -= 15
        return score

    def _bili_versions(self, name, singer, limit=20):
        """单首歌的哔哩多版本：搜“歌名 歌手”，只留标题确实含歌名的，按打分排好，取前 limit 条。"""
        kw = (str(name or "") + " " + str(singer or "")).strip()
        if not kw:
            return []
        try:
            sres = self._bili.searchContent(kw, False, "1")
            videos = (sres or {}).get("list") or []
        except Exception:
            videos = []
        if not videos:
            return []
        base = re.sub(r"[\(\[（【][^\)\]）】]*[\)\]）】]", "", str(name or ""))
        t = _norm_title(base)
        scored = []
        for idx, v in enumerate(videos):
            vt = _norm_title(str(v.get("vod_name") or ""))
            if not self._title_matches(t, vt):
                continue
            score = self._score_music(v, name, singer) + max(0, 10 - idx)
            scored.append((score, v))
        scored.sort(key=lambda x: -x[0])
        return [v for _, v in scored[:int(limit)]]

    def _pick_best_music(self, videos, name, singer):
        """音乐挑歌：取打分最高的一条；歌名对不上（分 <50）直接不要。"""
        ranked = self._rank_music(videos, name, singer, limit=1)
        return ranked[0] if ranked else None

    def _rank_music(self, videos, name, singer, limit=3):
        """音乐挑歌：按打分排好，取前 limit 条（分 >=50 的才要）。
        供 _play_bili 逐个重试：最好那条取不到链时顺延下一条，别一首歌直接判死刑。"""
        scored = []
        for idx, v in enumerate(videos or []):
            score = self._score_music(v, name, singer) + max(0, 10 - idx)
            if score >= 50:
                scored.append((score, idx, v))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [v for _, _, v in scored[:int(limit)]]
