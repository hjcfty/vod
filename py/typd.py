# -*- coding: utf-8 -*-
"""
腾讯聚合 - 聚合搜索 Python Spider 源
============================================================
片单：腾讯视频 (v.qq.com) —— 首页/分类/详情只做片单展示。
      分类只留电视剧/电影/动漫/少儿（综艺/纪录片/短剧已去掉，连筛选一起）。
搜索：并行聚合 5 路 —— 瓜子 / 独播库 / 荐片 / 茶杯狐 / 电影天堂采集，
      同名去重，只留一条，点开即见各源线路。
播放：详情页线路按固定优先级排 —— 瓜子 > 独播库 > 荐片 > 茶杯狐 > 电影天堂，
      排第一的就是首选；某源没这片就依次往下走，电影天堂兜底。
      点哪条就走哪家的播放解析，单条线路挂了也不影响其它线路。
效率：搜索与详情一律多线程并行 + 单源超时熔断，任一源挂掉/超时都
      不拖垮整源；Python 3.8 兼容（OK 壳 Chaquopy 3.8）。

源代码前缀（vod_id / 播放 id 里用）：
  tx   腾讯视频片单    gz   瓜子（首选）  dbku 独播库
  jp   荐片             cbh  茶杯狐       dy   电影天堂采集（兜底）
vod_id 格式：
  腾讯片单项： tx|{cid}
  搜索结果：   {src}|{origin_id}|{title}
播放 id 格式（detail 的 vod_play_url 里每集 $ 后面）：
  {src}:{源内播放标识}，playerContent 按前缀分发到各源解析。
"""
import base64
import concurrent.futures
import copy
import hashlib
import json
import random
import re
import ssl
import time
import urllib.parse
import urllib3

import requests

from base.spider import Spider

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


# ---------------- 通用工具 ----------------

# 括号对：用 unicode 转义写，避免字面量在传输中被吞
_BRACKET_PAIRS = [("（", "）"), ("(", ")"), ("\u3010", "\u3011"),
                  ("[", "]"), ("\u3014", "\u3015")]
_SUFFIX_WORDS = ["HD", "BD", "高清", "超清", "蓝光", "国语", "粤语", "普通话",
                 "中文字幕", "双语", "抢先版", "TC", "TS", "DVD", "VCD", "MP4",
                 "mkv", "avi"]


def _strip_brackets(text):
    """去掉各种括号及内部内容。"""
    t = str(text)
    for left, right in _BRACKET_PAIRS:
        while left in t and right in t:
            start = t.find(left)
            end = t.find(right, start)
            if start < 0 or end < 0:
                break
            t = t[:start] + t[end + 1:]
    return t


def _norm_title(title):
    """归一化片名：去括号内容/空白/标点/常见后缀，转小写，用于去重比对。"""
    if not title:
        return ""
    t = _strip_brackets(str(title).strip())
    for w in _SUFFIX_WORDS:
        t = t.replace(w, "")
    t = re.sub(r"第[一二三四五六七八九十0-9]+季", "", t)
    t = re.sub(r"第[0-9]+部", "", t)
    for w in ["特别版", "加长版", "导演剪辑版"]:
        t = t.replace(w, "")
    t = re.sub(r"[\s\-_·.,'\"!?:;/\\|]+", "", t)
    t = re.sub(r"[“”‘’！？：；]", "", t)
    return t.lower()


def _clean_bracket(title):
    """展示用片名：只去括号后缀，保留原貌（原版逻辑）。"""
    if not title:
        return ""
    t = _strip_brackets(str(title).strip())
    for w in _SUFFIX_WORDS:
        t = re.sub(re.escape(w) + r"(?![a-zA-Z0-9\u4e00-\u9fff])", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def _base_title(title):
    """去括号/季/部/特别版等后缀后的可读片名，用于跨源搜索。"""
    if not title:
        return ""
    t = _strip_brackets(str(title).strip())
    t = re.sub(r"第[一二三四五六七八九十0-9]+季", "", t)
    t = re.sub(r"第[0-9]+部", "", t)
    for w in ["特别版", "加长版", "导演剪辑版"]:
        t = t.replace(w, "")
    return t.strip()


_CJK_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
            "七": 7, "八": 8, "九": 9, "十": 10}


def _season_num(title):
    """提取季号：第一季/第1季=1，第二季/第2季=2，无季号=0。"""
    if not title:
        return 0
    m = re.search(r"第([一二三四五六七八九十0-9]+)季", str(title))
    if not m:
        return 0
    s = m.group(1)
    if s.isdigit():
        return int(s)
    return _CJK_NUM.get(s, 0)


def _fix_url(url):
    if not url:
        return ""
    url = str(url).strip()
    if url.startswith("//"):
        return "https:" + url
    return url


def _join_list(arr):
    if not arr:
        return ""
    if isinstance(arr, (list, tuple)):
        return "/".join(str(x) for x in arr if x)
    return str(arr)


def _is_video_url(url):
    if not url or not isinstance(url, str):
        return False
    u = url.lower()
    if any(ext in u for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".html", ".htm")):
        return False
    return u.startswith("http")


def _is_media_url(url):
    """直链媒体地址（m3u8/mp4 等），可 parse:0 直出。"""
    if not url or not isinstance(url, str):
        return False
    u = url.lower().split("?")[0].split("#")[0]
    return u.endswith((".m3u8", ".mp4", ".mkv", ".flv", ".ts", ".mov", ".avi", ".webm"))


# ============================================================
# 腾讯视频片单适配器（只做列表/详情展示，不出播放线路）
# ============================================================
# -*- coding: utf-8 -*-
# _Tencent: 腾讯视频当片单（只留电视剧/电影/动漫/少儿；综艺/纪录片/短剧已去掉）
# 移植自老楚发的腾讯视频源 _____8_n1bg.py（getName 腾讯视频）
# 本适配器只负责片单浏览（首页/分类/详情信息），播放线由聚合的 5 个搜索源出。
# 注意：不用 pyquery（壳内未必有），首页用正则取 INITIAL_STATE，详情介绍用正则去标签。

class _Tencent:
    CATS = [
        ("电视剧", "100113"),
        ("电影", "100173"),
        ("动漫", "100119"),
        ("少儿", "100150"),
    ]
    host = "https://v.qq.com"
    apihost = "https://pbaccess.video.qq.com"
    _LIST_URL = (apihost + "/trpc.universal_backend_service.page_server_rpc.PageServer/GetPageData"
                 "?video_appid=1000005&vplatform=2&vversion_name=8.9.10&new_mark_label_enabled=1")
    _DETAIL_URL = (apihost + "/trpc.universal_backend_service.page_server_rpc.PageServer/GetPageData"
                   "?video_appid=3000010&vplatform=2&vversion_name=8.2.96")

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/109.0.5410.0 Safari/537.36",
            "origin": self.host,
            "referer": self.host + "/",
        })
        self.dbody = {
            "page_params": {
                "channel_id": "",
                "filter_params": "sort=75",
                "page_type": "channel_operation",
                "page_id": "channel_list_second_page",
            }
        }
        self.classes = [{"type_name": n, "type_id": cid} for n, cid in self.CATS]
        self.filters = {}
        self._cat_ctx = {}

    # ---- 筛选：取某分类的筛选组 ----
    def _get_filter_data(self, cid):
        try:
            body = copy.deepcopy(self.dbody)
            body["page_params"]["channel_id"] = cid
            r = self.session.post(self._LIST_URL, json=body, timeout=15)
            return cid, r.json()
        except Exception:
            return cid, {}

    def _parse_filters(self, data):
        filter_dict = {}
        try:
            module_list = data.get("data", {}).get("module_list_datas") or []
            if not module_list:
                return []
            last_module = module_list[-1]
            module_datas = last_module.get("module_datas") or []
            if not module_datas:
                return []
            item_lists = module_datas[-1].get("item_data_lists", {}).get("item_datas", [])
            for item in item_lists:
                params = item.get("item_params") or {}
                if not params.get("index_item_key"):
                    continue
                # “即将上线”那项去掉：还没上线的片子点进去播不了
                if (params.get("option_name") or "").strip() == "即将上线":
                    continue
                fk = params["index_item_key"]
                if fk not in filter_dict:
                    filter_dict[fk] = {
                        "key": fk,
                        "name": params.get("index_name", ""),
                        "value": [],
                    }
                filter_dict[fk]["value"].append({
                    "n": params.get("option_name", ""),
                    "v": params.get("option_value", ""),
                })
        except Exception:
            pass
        return list(filter_dict.values())

    def home(self, filter):
        filters = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(self._get_filter_data, cid): cid for _n, cid in self.CATS}
            for fut in concurrent.futures.as_completed(futs, timeout=20):
                try:
                    cid, data = fut.result()
                except Exception:
                    continue
                fts = self._parse_filters(data)
                if fts:
                    filters[cid] = fts
        self.filters = filters
        return {"class": self.classes, "filters": filters}

    # ---- 首页推荐：先抓 v.qq.com 首页 window.__INITIAL_STATE__ ----
    # 腾讯首页已改版（INITIAL_STATE 没了，改走 __vikor__context__ 且键未加引号），
    # 抓不到就退回用电影分类第 1 页当推荐，首页不至于空着。
    def home_video(self):
        vlist = []
        try:
            r = self.session.get(self.host, timeout=15)
            html = r.text or ""
            m = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html)
            if m:
                start = m.end()
                depth = 0
                end = -1
                in_str = False
                esc = False
                for i in range(start, len(html)):
                    ch = html[i]
                    if in_str:
                        if esc:
                            esc = False
                        elif ch == "\\":
                            esc = True
                        elif ch == '"':
                            in_str = False
                        continue
                    if ch == '"':
                        in_str = True
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            end = i + 1
                            break
                if end > 0:
                    sd = json.loads(html[start:end])
                    channels_map = sd.get("storeModulesData", {}).get("channelsModulesMap", {})
                    choice_data = channels_map.get("choice", {})
                    if choice_data and choice_data.get("cardListData"):
                        for its in choice_data["cardListData"]:
                            if its and its.get("children_list", {}).get("list", {}).get("cards"):
                                for it in its["children_list"]["list"]["cards"]:
                                    if it and it.get("params"):
                                        p = it["params"]
                                        tag = {}
                                        try:
                                            tag_str = p.get("uni_imgtag") or p.get("imgtag", "{}")
                                            if tag_str:
                                                tag = json.loads(tag_str)
                                        except Exception:
                                            tag = {}
                                        vid = it.get("id") or p.get("cid")
                                        name = p.get("mz_title") or p.get("title")
                                        if name and vid and "http" not in str(vid):
                                            vlist.append({
                                                "vod_id": "tx|" + str(vid),
                                                "vod_name": name,
                                                "vod_pic": p.get("image_url"),
                                                "vod_year": tag.get("tag_2", {}).get("text", ""),
                                                "vod_remarks": tag.get("tag_4", {}).get("text", ""),
                                            })
        except Exception:
            vlist = []
        if vlist:
            return {"list": vlist}
        # 兜底：电影分类第 1 页
        try:
            cat = self.category("100173", "1", None, {})
            return {"list": cat.get("list", [])}
        except Exception:
            return {"list": []}

    # ---- 分类 ----
    def _params_str(self, params):
        return "&".join("%s=%s" % (k, v) for k, v in params.items())

    def category(self, cid, pg, filter, ext):
        pg = str(pg or "1")
        ext = ext or {}
        params = {
            "sort": ext.get("sort", "75"),
            "attr": ext.get("attr", "-1"),
            "itype": ext.get("itype", "-1"),
            "ipay": ext.get("ipay", "-1"),
            "iarea": ext.get("iarea", "-1"),
            "iyear": ext.get("iyear", "-1"),
            "theater": ext.get("theater", "-1"),
            "award": ext.get("award", "-1"),
            "recommend": ext.get("recommend", "-1"),
        }
        fkey = self._params_str(params)
        ctx_key = (str(cid), fkey)
        body = copy.deepcopy(self.dbody)
        body["page_params"]["channel_id"] = str(cid)
        body["page_params"]["filter_params"] = fkey
        if pg != "1":
            ctx = self._cat_ctx.get(ctx_key)
            if ctx:
                body["page_context"] = ctx
        try:
            r = self.session.post(self._LIST_URL, json=body, timeout=15)
            data = r.json()
        except Exception:
            return {"list": [], "page": pg, "pagecount": 0, "limit": 90, "total": 0}
        ndata = data.get("data", {}) or {}
        if not ndata:
            return {"list": [], "page": pg, "pagecount": 0, "limit": 90, "total": 0}
        if ndata.get("has_next_page"):
            pagecount = 9999
            self._cat_ctx[ctx_key] = ndata.get("next_page_context", "")
        else:
            pagecount = int(pg) if str(pg).isdigit() else 1
        vlist = []
        try:
            module_list = ndata.get("module_list_datas", []) or []
            if module_list and module_list[-1].get("module_datas"):
                item_datas = module_list[-1]["module_datas"][-1].get("item_data_lists", {}).get("item_datas", [])
                for its in item_datas:
                    pid = its.get("item_params", {}).get("cid")
                    if not pid:
                        continue
                    p = its["item_params"]
                    tag = {}
                    try:
                        tag_str = p.get("uni_imgtag") or p.get("imgtag", "{}")
                        if tag_str:
                            tag = json.loads(tag_str)
                    except Exception:
                        tag = {}
                    name = p.get("mz_title") or p.get("title")
                    pic = p.get("new_pic_hz") or p.get("new_pic_vt")
                    vlist.append({
                        "vod_id": "tx|" + str(pid),
                        "vod_name": name,
                        "vod_pic": pic,
                        "vod_year": tag.get("tag_2", {}).get("text", ""),
                        "vod_remarks": tag.get("tag_4", {}).get("text", ""),
                    })
        except Exception:
            pass
        return {"list": vlist, "page": pg, "pagecount": pagecount, "limit": 90, "total": 999999}

    # ---- 详情：只取影片信息（不带腾讯自己的播放线，播放由聚合源出） ----
    def _get_vdata(self, body):
        try:
            r = self.session.post(self._DETAIL_URL, json=body, timeout=15)
            return r.json()
        except Exception:
            return {"data": {"module_list_datas": []}}

    def detail_info(self, cid):
        cid = str(cid)
        vbody = {
            "page_params": {
                "req_from": "web",
                "cid": cid,
                "vid": "",
                "lid": "",
                "page_type": "detail_operation",
                "page_id": "detail_page_introduction",
            },
            "has_cache": 1,
        }
        vdata = self._get_vdata(vbody)
        info = {
            "vod_id": "tx|" + cid,
            "vod_name": "",
            "type_name": "",
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": "",
            "vod_actor": "",
            "vod_content": "",
        }
        try:
            d = vdata["data"]["module_list_datas"][0]["module_datas"][0]["item_data_lists"]["item_datas"][0]["item_params"]
            info.update({
                "type_name": d.get("sub_genre", ""),
                "vod_name": d.get("title", ""),
                "vod_year": d.get("year", ""),
                "vod_area": d.get("area_name", ""),
                "vod_remarks": d.get("holly_online_time", "") or d.get("hotval", ""),
                "vod_content": d.get("cover_description", ""),
            })
        except Exception:
            pass
        # 演员
        try:
            star_list = vdata.get("data", {}).get("module_list_datas", [{}])[0].get("module_datas", [{}])[0].get("item_data_lists", {}).get("item_datas", [{}])[0].get("sub_items", {}).get("star_list", {}).get("item_datas", [])
            actors = [s.get("item_params", {}).get("name", "") for s in star_list if s.get("item_params", {}).get("name")]
            info["vod_actor"] = ",".join(actors)
        except Exception:
            pass
        return info, info.get("vod_name", "")


class _Jianpian:
    def __init__(self):
        self.host = "https://api.ztcgi.com"
        self.imghost = "https://img.jgsfnl.com"
        self.headers = {"User-Agent": UA_PC}
        self.session = requests.Session()
        self.line_remove = ["广告", "666", "mymv"]
        self.line_order = ["蓝光", "ft", "官", "ace", "1080p", "dytt"]

    def init_imghost(self):
        try:
            r = self.session.get(self.host + "/api/v2/settings/resourceDomainConfig", headers=self.headers, timeout=10)
            d = r.json()
            if d.get("code") == 1 and (d.get("data") or {}).get("imgDomain"):
                domains = [x.strip() for x in d["data"]["imgDomain"].split(",") if x.strip()]
                if domains:
                    self.imghost = "https://" + random.choice(domains)
        except Exception:
            pass

    def _pic(self, thumb):
        if not thumb:
            return ""
        if thumb.startswith("http"):
            return thumb
        return self.imghost + thumb

    def _get_json(self, url, timeout=10):
        r = self.session.get(url, headers=self.headers, timeout=timeout)
        if r.status_code == 200:
            return r.json()
        return None

    def search(self, key):
        """荐片原版一次拉 5 页再按片名过滤；这里只拉第 1 页（聚合时速度优先）。"""
        url = self.host + "/api/v2/search/videoV2?key=" + urllib.parse.quote(key) + "&category_id=88&page=1&pageSize=20"
        data = self._get_json(url)
        out = []
        if not data:
            return out
        res = data.get("data") or []
        if not isinstance(res, list):
            return out
        pat = re.compile(re.escape(key), re.I)
        for item in res:
            if not item or not item.get("id"):
                continue
            if not pat.search(item.get("title") or ""):
                continue
            out.append({
                "vod_id": str(item["id"]),
                "vod_name": item.get("title") or "未知标题",
                "vod_pic": self._pic(item.get("thumbnail")),
                "vod_remarks": item.get("mask", ""),
            })
        return out

    def detail(self, oid):
        data = self._get_json(self.host + "/api/video/detailv2?id=" + urllib.parse.quote(str(oid)))
        if not data:
            return None, []
        res = data.get("data") or {}
        if not res:
            return None, []
        lines = []
        src_list = res.get("source_list_source") or []
        combined = []
        for item in src_list:
            if not item:
                continue
            form = item.get("name") or "未知线路"
            if (item.get("source_list") or []) and (item["source_list"][0] or {}).get("url"):
                dom = self._domain((item["source_list"][0] or {}).get("url") or "")
                if len(dom) > 8:
                    dom = dom[:8]
                form = "%s(%s)" % (form, dom)
            if any(p.lower() in form.lower() for p in self.line_remove):
                continue
            eps = []
            for s in item.get("source_list") or []:
                if s and s.get("source_name") and s.get("url"):
                    eps.append((s["source_name"], "jp:" + s["url"]))
            if eps:
                combined.append((form, eps))
        def _pri(name):
            for i, k in enumerate(self.line_order):
                if k.lower() in name.lower():
                    return i
            return 999
        combined.sort(key=lambda x: _pri(x[0]))
        for form, eps in combined:
            lines.append((form.replace("常规线路", "边下边播"), eps))
        vod = {
            "vod_name": res.get("title") or "未知标题",
            "vod_year": str(res.get("year") or ""),
            "vod_area": res.get("area", ""),
            "vod_remarks": res.get("mask", ""),
            "vod_content": res.get("description", ""),
            "vod_pic": self._pic(res.get("thumbnail")),
        }
        return vod, lines

    def _domain(self, url):
        if not url:
            return ""
        clean = re.sub(r"^(https?://)?", "", url)
        part = clean.split("/")[0]
        if "-" in part:
            return part.split("-")[0]
        if "." in part:
            dots = part.split(".")
            if len(dots) > 2:
                return dots[-2]
            if len(dots) == 2:
                return dots[0]
        return part

    def play(self, url):
        """荐片播放地址本身就是直链：m3u8 直出，否则走 tvbox-xg 解析。"""
        if not url:
            return 0, "", ""
        if ".m3u8" in url:
            return 0, url, ""
        return 0, "tvbox-xg:" + url, ""


# ============================================================
# 电影天堂采集适配器（AppleCMS，caiji.dyttzyapi.com，需浏览器 UA 过 WAF）
# ============================================================
class _Dyttzy:
    def __init__(self):
        self.api = "http://caiji.dyttzyapi.com/api.php/provide/vod"
        self.headers = {"User-Agent": UA_PC, "Referer": "http://caiji.dyttzyapi.com/"}
        self.session = requests.Session()

    def _get_json(self, url, timeout=10):
        r = self.session.get(url, headers=self.headers, timeout=timeout)
        if r.status_code == 200:
            return r.json()
        return None

    def search(self, key):
        data = self._get_json(self.api + "?ac=list&wd=" + urllib.parse.quote(key) + "&pg=1")
        out = []
        if not data:
            return out
        for it in data.get("list") or []:
            if not it.get("vod_id"):
                continue
            out.append({
                "vod_id": str(it["vod_id"]),
                "vod_name": it.get("vod_name", ""),
                "vod_pic": _fix_url(it.get("vod_pic")),
                "vod_remarks": it.get("vod_remarks", ""),
                "vod_year": str(it.get("vod_year") or ""),
                "vod_actor": it.get("vod_actor", ""),
                "vod_score": str(it.get("vod_score") or ""),
            })
        return out

    def detail(self, oid):
        data = self._get_json(self.api + "?ac=detail&ids=" + urllib.parse.quote(str(oid)))
        if not data:
            return None, []
        lst = data.get("list") or []
        if not lst:
            return None, []
        it = lst[0]
        vod = {
            "vod_name": it.get("vod_name", ""),
            "vod_pic": _fix_url(it.get("vod_pic")),
            "vod_content": re.sub(r"<[^>]+>", "", it.get("vod_content") or ""),
            "vod_actor": it.get("vod_actor", ""),
            "vod_director": it.get("vod_director", ""),
            "vod_year": str(it.get("vod_year") or ""),
            "vod_area": it.get("vod_area", ""),
            "vod_remarks": it.get("vod_remarks", ""),
            "vod_score": str(it.get("vod_score") or ""),
            "type_name": it.get("type_name", ""),
        }
        lines = []
        pfrom = (it.get("vod_play_from") or "").split("$$$")
        purl = (it.get("vod_play_url") or "").split("$$$")
        for i, form in enumerate(pfrom):
            if i >= len(purl) or not purl[i]:
                continue
            eps = []
            for ep in purl[i].split("#"):
                if "$" not in ep:
                    continue
                name, u = ep.split("$", 1)
                if u:
                    eps.append((name, "dy:" + u))
            if eps:
                lines.append((form or "电影天堂", eps))
        return vod, lines

    def play(self, url):
        """dyttm3u8 直链 parse:0；dytt 分享页走壳解析 parse:1。"""
        if not url:
            return 0, "", ""
        if _is_media_url(url):
            return 0, url, ""
        return 1, url, ""


# ============================================================
# 瓜子适配器（AES+RSA+MD5 签名 + token 鉴权，原版逻辑直译）
# ============================================================
try:
    from Crypto.Cipher import AES as _GZ_AES
    from Crypto.Util.Padding import pad as _gz_pad, unpad as _gz_unpad
    from Crypto.PublicKey import RSA as _GZ_RSA
    from Crypto.Cipher import PKCS1_v1_5 as _GZ_PKCS1
    _GZ_CRYPTO_OK = True
except Exception:
    _GZ_CRYPTO_OK = False


class _Guazi:
    def __init__(self):
        self.hosts = [
            "https://apinew.uozvr.com",
            "https://api.w32z7vtd.com",
            "https://api.6a7nnf7.com",
            "https://api.umygrx3.com",
            "https://api.rmedphk.com",
        ]
        self.host = self.hosts[0]
        self.aes_key = "OITxa5OqAYjhswxx"
        self.aes_iv = "rCMNwZASNBKZ8mXV"
        self.device_old_key = "aLFBMWpxBrIDAD1Si/KVvm41"
        self.rsa_public_key = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259EUwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsChTEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR6ewR5E2kL52yAAD4yQIDAQAB"
        self.rsa_private_key = """-----BEGIN RSA PRIVATE KEY-----
MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1
ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU
1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcK
ZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7
HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcW
V9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdI
DblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34
saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVM
iMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUM
WBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8
jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZ
K7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1b
L3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oa
t5lYKfpe8k83ZA==
-----END RSA PRIVATE KEY-----"""
        self.token = ""
        self.token_id = ""
        self.device_id = str(864150060000000 + random.randint(0, 9999))
        self.device_key = "".join(random.choices("0123456789ABCDEF", k=40))
        self.registered = False
        self.token_ready = False
        self.header = {
            "User-Agent": "Lavf/57.83.100",
            "code": "GZ0369",
            "deviceId": self.device_id,
            "lang": "zh_cn",
            "Cache-Control": "no-cache",
            "Content-Type": "application/x-www-form-urlencoded",
            "Version": "2604028",
            "PackageName": "com.ae06aebdbb.y286327f5a.ofe849883320260517",
            "Ver": "3.0.3.2",
            "api-ver": "3.0.3.2",
        }
        self.session = requests.Session()
        self.cache = {}
        self.cache_timeout = 300

    # ---- 鉴权 ----
    def init_host(self):
        for h in self.hosts:
            try:
                r = self.session.get(h, headers={"User-Agent": UA_PC}, timeout=5)
                if r and r.status_code == 200:
                    self.host = h
                    break
            except Exception:
                continue
        try:
            self.ensure_token()
        except Exception:
            pass

    def ensure_token(self):
        if self.token_ready and self.token:
            return
        if not self.token:
            if self.registered:
                self.sign_in()
            else:
                self.sign_up()
        try:
            result = self.api_request("/App/Authentication/Authenticator/refresh", {}, 0)
            self.apply_auth(result)
        except Exception:
            if not self.registered:
                raise
            self.sign_in()
        self.token_ready = True

    def sign_up(self):
        params = {"new_key": self.device_key, "old_key": self.device_old_key, "phone_type": 1, "code": ""}
        result = self.api_request("/App/Authentication/Device/signUp", params, 0)
        self.apply_auth(result)
        self.registered = True

    def sign_in(self):
        params = {"new_key": self.device_key, "old_key": self.device_old_key}
        result = self.api_request("/App/Authentication/Device/signIn", params, 0)
        self.apply_auth(result)

    def apply_auth(self, result):
        new_token = result.get("token", "")
        if not new_token:
            raise Exception("Token获取失败")
        self.token = new_token
        new_token_id = result.get("app_user_id", "")
        if new_token_id:
            self.token_id = new_token_id

    # ---- 加解密 ----
    def _aes_enc(self, data, key, iv):
        cipher = _GZ_AES.new(key, _GZ_AES.MODE_CBC, iv)
        return cipher.encrypt(_gz_pad(data, _GZ_AES.block_size))

    def _aes_dec(self, data, key, iv):
        cipher = _GZ_AES.new(key, _GZ_AES.MODE_CBC, iv)
        return _gz_unpad(cipher.decrypt(data), _GZ_AES.block_size)

    def _rsa_enc(self, data, public_key):
        key_bytes = base64.b64decode(public_key)
        pub = _GZ_RSA.import_key(key_bytes)
        cipher = _GZ_PKCS1.new(pub)
        return base64.b64encode(cipher.encrypt(data.encode("utf-8"))).decode("utf-8")

    def _rsa_dec(self, encrypted_data, private_key):
        enc = base64.b64decode(encrypted_data)
        rsa_key = _GZ_RSA.import_key(private_key)
        cipher = _GZ_PKCS1.new(rsa_key)
        dec = cipher.decrypt(enc, None)
        return dec.decode("utf-8") if dec else ""

    def api_request(self, path, params, retry=0):
        if not _GZ_CRYPTO_OK:
            raise Exception("缺少 Crypto 模块")
        auth_path = path.startswith("/App/Authentication/")
        if not auth_path:
            self.ensure_token()
        req_params = dict(params)
        if "token" in req_params:
            req_params["token"] = self.token
        if "token_id" in req_params:
            req_params["token_id"] = self.token_id
        json_params = json.dumps(req_params, ensure_ascii=False)
        encrypted = self._aes_enc(json_params.encode("utf-8"), self.aes_key.encode("utf-8"), self.aes_iv.encode("utf-8"))
        request_key = encrypted.hex().upper()
        timestamp = str(int(time.time()))
        keys = self._rsa_enc(json.dumps({"iv": self.aes_iv, "key": self.aes_key}), self.rsa_public_key)
        sign_str = "token_id=,token=%s,phone_type=1,request_key=%s,app_id=1,time=%s,keys=%s*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br" % (self.token, request_key, timestamp, keys)
        signature = hashlib.md5(sign_str.encode("utf-8")).hexdigest().upper()
        body = {
            "token": self.token, "token_id": "", "phone_type": "1", "time": timestamp,
            "phone_model": "xiaomi-25031", "keys": keys, "request_key": request_key,
            "signature": signature, "app_id": "1", "ad_version": "1",
        }
        r = self.session.post(self.host + path, headers=self.header, data=body, timeout=10)
        if r.status_code != 200:
            raise Exception("请求失败: %s" % r.status_code)
        resp = r.json()
        if resp.get("code") != 200:
            if retry < 1 and not auth_path:
                self.token_ready = False
                self.ensure_token()
                return self.api_request(path, params, retry + 1)
            raise Exception("API错误: %s" % resp)
        data = resp.get("data", {})
        enc_data = data.get("response_key", "")
        key_data = data.get("keys", "")
        key_info = json.loads(self._rsa_dec(key_data, self.rsa_private_key))
        dec = self._aes_dec(bytes.fromhex(enc_data), key_info["key"].encode("utf-8"), key_info["iv"].encode("utf-8"))
        return json.loads(dec.decode("utf-8"))

    # ---- 业务 ----
    def _quality_value(self, quality):
        if not quality:
            return 0
        q = quality.upper()
        if "4K" in q or "2160" in q:
            return 2160
        if "1080" in q:
            return 1080
        if "720" in q:
            return 720
        if "480" in q:
            return 480
        if "360" in q:
            return 360
        nums = re.findall(r"\d+", q)
        return int(nums[0]) if nums else 0

    def search(self, key):
        data = self.api_request("/App/Index/findMoreVod", {"keywords": key, "order_val": "1"}, 0)
        out = []
        if not data or "list" not in data:
            return out
        for item in data["list"]:
            continu = item.get("vod_continu", 0)
            total = item.get("d_total", 0)
            if total and str(total) != "0" and continu and str(continu) != "0":
                remarks = "全%s集" % total if str(continu) == str(total) else "更新至%s集" % continu
            else:
                remarks = item.get("vod_year", item.get("vod_scroe", ""))
            out.append({
                "vod_id": "%s/%s" % (item.get("vod_id", ""), continu),
                "vod_name": item.get("vod_name", ""),
                "vod_pic": (item.get("vod_pic", "") or "") + "@User-Agent=Dalvik/2.1.0",
                "vod_remarks": remarks,
            })
        return out

    def detail(self, oid):
        vod_id = oid.split("/")[0] if "/" in oid else oid
        params1 = {"token_id": self.token_id, "vod_id": vod_id, "mobile_time": str(int(time.time())), "token": self.token}
        play_info = self.api_request("/App/IndexPlay/playInfo", params1, 0)
        params2 = {"vurl_cloud_id": "2", "vod_d_id": vod_id}
        vurl_info = self.api_request("/App/Resource/Vurl/show", params2, 0)
        vod_info = play_info.get("vodInfo", {})
        quality_eps = {}
        quality_order = []
        vurl_list = vurl_info.get("list", [])
        if isinstance(vurl_list, list):
            for i, item in enumerate(vurl_list):
                play_obj = item.get("play", {})
                ep_name = vod_info.get("vod_name", "") if len(vurl_list) == 1 else str(i + 1)
                for quality, ep in play_obj.items():
                    if isinstance(ep, dict) and ep.get("param"):
                        param = ep.get("param", "")
                        if param:
                            if quality not in quality_eps:
                                quality_eps[quality] = []
                                quality_order.append(quality)
                            quality_eps[quality].append((ep_name, "gz:" + param + "||" + quality))
        quality_order.sort(key=lambda q: self._quality_value(q), reverse=True)
        lines = []
        for quality in quality_order:
            if quality_eps.get(quality):
                lines.append((quality, quality_eps[quality]))
        vod = {
            "vod_name": vod_info.get("vod_name", ""),
            "vod_pic": (vod_info.get("vod_pic", "") or "") + "@User-Agent=Dalvik/2.1.0",
            "vod_year": vod_info.get("vod_year", ""),
            "vod_area": vod_info.get("vod_area", ""),
            "vod_actor": vod_info.get("vod_actor", ""),
            "vod_director": vod_info.get("vod_director", ""),
            "vod_content": (vod_info.get("vod_use_content", "") or "").replace("\u3000", "\n").strip(),
        }
        return vod, lines

    def play(self, pid):
        """pid 为 param||quality，返回 (parse, url, header_json)。"""
        parts = pid.split("||")
        params_str = parts[0]
        resolution = parts[1] if len(parts) > 1 else ""
        param_map = {}
        for param in params_str.split("&"):
            kv = param.split("=")
            if len(kv) == 2:
                key = "vod_id" if kv[0] == "vod_d_id" else kv[0]
                param_map[key] = kv[1]
        param_map["resolution"] = resolution
        result = self.api_request("/App/Resource/VurlDetail/showOne", param_map, 0)
        url = result.get("url", "")
        header = {"User-Agent": "Lavf/57.83.100", "Referer": "http://WJiZxLXA2.com/"}
        return 0, url, json.dumps(header)


# ============================================================
# 独播库适配器（api.dbokutv.com，签名 + 分段倒序 base64）
# ============================================================
class _Dbku:
    def __init__(self):
        self.host = "https://api.dbokutv.com"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Connection": "Keep-Alive",
            "Accept-Encoding": "gzip",
            "Referer": "https://www.dbku.tv/",
        }
        self.session = requests.Session()

    def _interleave(self, a, b):
        out = []
        n = min(len(a), len(b))
        for i in range(n):
            out.append(a[i])
            out.append(b[i])
        out.append(a[n:])
        out.append(b[n:])
        return "".join(out)

    def _rand_str(self, length):
        chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        return "".join(random.choice(chars) for _ in range(length))

    def _sign(self, raw):
        random.seed(int(time.time()))
        rn = random.randint(0, 800000000)
        va = rn + 100000000
        vb = 900000000 - rn
        ts = str(int(time.time()))
        inter = self._interleave(str(va) + str(vb), ts)
        ssid = base64.b64encode(inter.encode()).decode().replace("=", ".")
        return "%s?sign=%s&token=%s&ssid=%s" % (raw, self._rand_str(60), self._rand_str(38), ssid)

    def _decode(self, data):
        if not data or not isinstance(data, str):
            return ""
        s = data.strip("'\"")
        if not s:
            return ""
        try:
            seg = 10
            rev = "".join(s[i:i + seg][::-1] for i in range(0, len(s), seg))
            b64 = rev.replace(".", "=")
            pad = 4 - len(b64) % 4
            if pad != 4:
                b64 += "=" * pad
            return base64.b64decode(b64, validate=True).decode("utf-8")
        except Exception:
            return ""

    def _fix_pic(self, url):
        if url and "image.tmdb.org/t/p/w300/" in url:
            return url.replace("/t/p/w300/", "/t/p/w500/", 1)
        return url

    def _get_json(self, url, timeout=10):
        r = self.session.get(url, headers=self.headers, verify=False, timeout=timeout)
        if r.status_code == 200:
            return r.json()
        return None

    def search(self, key):
        """返回 [{vod_id, vod_name, vod_pic, vod_remarks, vod_actor, vod_score}]，vod_id 为站内路径。"""
        data = self._get_json(self._sign(self.host + "/vodsearch") + "&wd=" + urllib.parse.quote(key))
        out = []
        if not isinstance(data, list):
            return out
        for i in data:
            oid = self._decode(i.get("DId", i.get("DuId")))
            if not oid:
                continue
            out.append({
                "vod_id": oid,
                "vod_name": i.get("Name", ""),
                "vod_pic": self._fix_pic(self._decode(i.get("TnId"))),
                "vod_remarks": i.get("Tag", ""),
                "vod_actor": i.get("Actor", ""),
                "vod_score": str(i.get("Rating", "")),
            })
        return out

    def detail(self, oid):
        """返回 (vod_dict, play_lines)，play_lines=[(line_name, [(ep_name, play_id)])]。"""
        data = self._get_json(self._sign(self.host + oid))
        if not data:
            return None, []
        eps = []
        for i in data.get("Playlist") or []:
            vid = self._decode(i.get("VId"))
            if vid:
                eps.append((i.get("EpisodeName", ""), "dbku:" + vid))
        vod = {
            "vod_name": data.get("Name", ""),
            "vod_pic": self._fix_pic(self._decode(data.get("TnId"))),
            "vod_remarks": "评分：%s" % data.get("Rating", ""),
            "vod_year": str(data.get("ReleaseYear", "")),
            "vod_area": data.get("Region", ""),
            "vod_actor": ",".join(data.get("Actor") or []),
            "vod_director": data.get("Director", ""),
            "vod_content": data.get("Description", ""),
            "type_name": "%s,%s,%s" % (data.get("Genre", ""), data.get("Scenario", ""), data.get("Language", "")),
        }
        lines = [("独播库", eps)] if eps else []
        return vod, lines

    def play(self, vid):
        """vid 为站内播放路径，返回 (parse, url, header_json)。"""
        data = self._get_json(self._sign(self.host + vid))
        if not data:
            return 0, "", ""
        url = self._decode(data.get("HId"))
        header = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
            "Accept-Encoding": "gzip, deflate",
            "origin": "https://w.duboku.io",
            "referer": "https://w.duboku.io/",
            "priority": "u=1, i",
        }
        return 0, url, json.dumps(header)


# ============================================================
# 茶杯狐适配器（chabeihuvideo.com，Next.js 站，RSC 取集 + 直链）
# ============================================================
# -*- coding: utf-8 -*-
# _Chabeihu: 茶杯狐（chabeihuvideo.com，Next.js 站）
# 移植自老楚发的 ____10_mlue.py。搜+详情+播放。
# 搜：GET /search?q= 或 /search?wd=，解析 RSC 与列表链接。
# 详情：抓详情页 og 信息，再由 RSC 的 project_id/resource_id 调
#   /fronted/sys_video_resource/detail_list_v2 取全集直链；无则用 RSC 的 mv_url。
# 播放：详情给的即直链（m3u8/mp4），parse:0 直出。
# 封面：.bnc 图是 AES-ECB 加密图，需先取 img_key 解密成 data URI；解不出就用原地址。

class _Chabeihu:
    HOST = "https://chabeihuvideo.com"
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.UA})
        self.host = self.HOST
        self._host_checked = False
        self._img_key = ""
        self._img_cache = {}

    def _ensure_host(self):
        if self._host_checked:
            return
        self._host_checked = True
        try:
            r = self.session.get(self.host, timeout=(3, 15), verify=False, allow_redirects=True)
            if getattr(r, "url", "") and r.url.rstrip("/") != self.host.rstrip("/"):
                self.host = r.url.rstrip("/")
        except Exception:
            pass

    def _rsc(self, html):
        txt = ""
        for seg in re.findall(r'self\.__next_f\.push\(\[1,\s*"((?:[^"\\]|\\.)*)"\]\)', html or ""):
            try:
                txt += json.loads('"' + seg + '"')
            except Exception:
                pass
        return txt

    def _get_img_key(self):
        if self._img_key:
            return self._img_key
        try:
            r = self.session.get(self.host + "/fronted/dictionary/by_key?key=img_key",
                                 timeout=10, verify=False)
            d = json.loads(r.text)
            self._img_key = (d.get("data") or [{}])[0].get("value", "") or ""
        except Exception:
            pass
        return self._img_key

    def _ppic(self, url):
        if not url or ".bnc" not in url:
            return url
        if url in self._img_cache:
            return self._img_cache[url]
        try:
            r = self.session.get(url, timeout=(3, 8), verify=False)
            data = r.content
            key = self._get_img_key()
            dec = b""
            try:
                from Crypto.Cipher import AES as _AES
                from Crypto.Util.Padding import unpad as _unpad
                if key and data and len(data) % 16 == 0:
                    dec = _unpad(_AES.new(key.encode(), _AES.MODE_ECB).decrypt(data), 16)
            except Exception:
                dec = b""
            if not dec:
                return url
            mime = "image/jpeg"
            if dec[:4] == b"\x89PNG":
                mime = "image/png"
            elif dec[:3] == b"GIF":
                mime = "image/gif"
            elif dec[:4] == b"RIFF":
                mime = "image/webp"
            uri = "data:%s;base64,%s" % (mime, base64.b64encode(dec).decode())
            self._img_cache[url] = uri
            return uri
        except Exception:
            return url

    def _items(self, html, txt=None):
        self._ensure_host()
        items, seen = [], set()
        pics = {}
        if txt is None:
            txt = self._rsc(html)
        for m in re.finditer(r'"id":"([0-9a-f]{20,40})"[^}]{0,400}?"cover_image":"(https?://[^"]+)"', txt):
            pics[m.group(1)] = m.group(2)
        for m in re.finditer(r'<a[^>]*title="([^"]*)"[^>]*href="(/video-player/[^"]+)"[^>]*>', html or ""):
            vid = m.group(2)
            if vid in seen:
                continue
            name = m.group(1).strip()
            if not name or len(name) > 100:
                continue
            cover = ""
            if vid.count("/") >= 2:
                cover = pics.get(vid.split("/")[2], "")
            seen.add(vid)
            items.append({
                "vod_id": vid,
                "vod_name": name[:50],
                "vod_pic": self._ppic(cover) if cover else "",
                "vod_remarks": "",
            })
        for m in re.finditer(r'"id":"([0-9a-f]{20,40})","is_ad":false,"resource_id":"[^"]*","detail_id":"","name":"((?:[^"\\]|\\.)*)","cat_id":"9"[^}]{0,800}?"cover_image":"(https?://[^"]+)"', txt):
            hid, nm, cov = m.group(1), m.group(2), m.group(3)
            try:
                nm = json.loads('"' + nm + '"')
            except Exception:
                pass
            vid = "/video-player/" + hid + "/" + urllib.parse.quote(nm, safe="")
            if vid in seen:
                continue
            seen.add(vid)
            items.append({
                "vod_id": vid,
                "vod_name": nm[:50],
                "vod_pic": self._ppic(cov) if cov else "",
                "vod_remarks": "",
            })
        return items

    def search(self, key):
        self._ensure_host()
        for p in ("%s/search?q=%s" % (self.host, urllib.parse.quote(key)),
                  "%s/search?wd=%s" % (self.host, urllib.parse.quote(key))):
            try:
                r = self.session.get(p, timeout=30, verify=False)
                h = r.text if hasattr(r, "text") else str(r)
                items = self._items(h)
                if items:
                    return items
            except Exception:
                continue
        return []

    def detail(self, oid):
        self._ensure_host()
        vid = urllib.parse.unquote(urllib.parse.unquote(str(oid)))
        url = vid if vid.startswith("http") else urllib.parse.urljoin(self.host + "/", vid)
        try:
            r = self.session.get(url, timeout=(3, 25), verify=False)
            h = r.text if hasattr(r, "text") else str(r)
        except Exception:
            return {}, []
        vod = {
            "vod_name": "",
            "vod_pic": "",
            "vod_year": "",
            "vod_area": "",
            "vod_class": "",
            "vod_director": "",
            "vod_actor": "",
            "vod_content": "",
            "vod_remarks": "",
        }
        tn = re.search(r'property="og:title"[^>]*content="([^"]*)"', h or "")
        if tn:
            vod["vod_name"] = tn.group(1).strip()
        p = re.search(r'property="og:image"[^>]*content="([^"]*)"', h or "")
        if not p:
            p = re.search(r'<img[^>]*(?:src|data-original)="(https?://[^"]+\.(?:jpg|jpeg|png|webp))"', h or "", re.I)
        if p:
            vod["vod_pic"] = self._ppic(p.group(1))
        dm = re.search(r'property="og:description"[^>]*content="([^"]*)"', h or "")
        if dm:
            vod["vod_content"] = dm.group(1).strip()[:500]
        lines = []
        try:
            txt = self._rsc(h)
            pid = ""
            m = re.search(r'"project_id":"([^"]+)"', txt)
            if m:
                pid = m.group(1)
            rid = ""
            m = re.search(r'"resource_id":"([^"]+)"', txt)
            if m:
                rid = m.group(1)
            eps = []
            if pid and rid:
                try:
                    r2 = self.session.get(
                        "%s/fronted/sys_video_resource/detail_list_v2?project_id=%s&resource_id=%s"
                        % (self.host, pid, rid), timeout=(3, 15), verify=False)
                    data = json.loads(r2.text) if hasattr(r2, "text") else json.loads(str(r2))
                    for ep in (data.get("data") or {}).get("video_details") or []:
                        u = ep.get("url") or ep.get("preview") or ""
                        if u:
                            eps.append((ep.get("name") or "", "cbh:" + u))
                except Exception:
                    pass
            if not eps:
                m = re.search(r'"mv_url":"(https?://[^"]+)"', txt)
                if m:
                    eps.append(("1", "cbh:" + m.group(1)))
            if eps:
                lines.append(("茶杯狐", eps))
        except Exception:
            pass
        return vod, lines

    def play(self, url):
        url = (url or "").strip()
        if not url:
            return 0, "", "{}"
        return 0, url, "{}"


# ============================================================
# 聚合主源
# ============================================================
class Spider(Spider):
    # 搜索源：(代码, 中文名, 适配器属性名)，顺序即播放优先级：
    # 瓜子首选，独播库、荐片、茶杯狐随后，电影天堂兜底
    SEARCH_SOURCES = [
        ("gz", "瓜子", "_gz"),
        ("dbku", "独播库", "_dbku"),
        ("jp", "荐片", "_jp"),
        ("cbh", "茶杯狐", "_cbh"),
        ("dy", "电影天堂", "_dy"),
    ]

    def getName(self):
        return "腾讯聚合"

    def init(self, extend=""):
        self._tx = _Tencent()
        self._dbku = _Dbku()
        self._cbh = _Chabeihu()
        self._jp = _Jianpian()
        self._gz = _Guazi()
        self._dy = _Dyttzy()
        self._adapters_ready = False
        # 搜索结果缓存：key=(query, pg) -> list（壳内连续翻页/重复搜不再重复请求）
        self._search_cache = {}

    # ---- 适配器惰性初始化（单源失败不拖垮整源） ----
    def _ensure_adapters(self):
        if self._adapters_ready:
            return
        self._adapters_ready = True
        try:
            self._jp.init_imghost()
        except Exception:
            pass
        # 瓜子选最快 host + 拿 token 比较慢，单独线程跑，不阻塞本次调用
        try:
            t = _gz_init_thread(self._gz)
            t.start()
        except Exception:
            pass

    # ---- 片单（腾讯视频） ----
    def homeContent(self, filter):
        try:
            return self._tx.home(filter)
        except Exception:
            return {"class": self._tx.classes, "list": [], "filters": self._tx.filters}

    def homeVideoContent(self):
        try:
            return self._tx.home_video()
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            return self._tx.category(tid, pg, filter, ext)
        except Exception:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 90, "total": 0}

    # ---- 聚合搜索 ----
    def searchContent(self, key, quick, pg="1"):
        self._ensure_adapters()
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        cache_key = (key, str(pg))
        if cache_key in self._search_cache:
            return self._search_cache[cache_key]

        def _run(src):
            code, name, attr = src
            ad = getattr(self, attr)
            t0 = time.time()
            try:
                items = ad.search(key) or []
                return code, name, items, time.time() - t0
            except Exception:
                return code, name, [], time.time() - t0

        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
            futs = {ex.submit(_run, s): s for s in self.SEARCH_SOURCES}
            for fut in concurrent.futures.as_completed(futs, timeout=12):
                try:
                    results.append(fut.result())
                except Exception:
                    pass
        # 优先级：SEARCH_SOURCES 的顺序即优先级（瓜子 0 最高，电影天堂 4 兜底）
        _prio = {code: i for i, (code, _n, _a) in enumerate(self.SEARCH_SOURCES)}
        # 去重：同名只留一条，主源=优先级最高的那家（不是最快那家）。
        # 键 =（归一化片名，季号）：不同季是不同条目，别把第二季并进第一季
        seen = {}
        order = []
        for code, name, items, _dt in results:
            for it in items:
                nk = _norm_title(it.get("vod_name"))
                if not nk:
                    continue
                season = _season_num(it.get("vod_name")) or 1
                dk = (nk, season)
                if dk not in seen:
                    seen[dk] = {
                        "vod_id": "%s|%s|%s" % (code, urllib.parse.quote(str(it.get("vod_id", "")), safe=""),
                                                urllib.parse.quote(it.get("vod_name", ""), safe="")),
                        "vod_name": it.get("vod_name", ""),
                        "vod_pic": it.get("vod_pic", ""),
                        "vod_remarks": it.get("vod_remarks", ""),
                        "vod_year": it.get("vod_year", ""),
                        "vod_actor": it.get("vod_actor", ""),
                        "vod_score": it.get("vod_score", ""),
                    }
                    order.append(dk)
                else:
                    # 已有一条：若新来的源优先级更高，换成它当主源
                    old_code = seen[dk]["vod_id"].split("|", 1)[0]
                    if _prio.get(code, 99) < _prio.get(old_code, 99):
                        seen[dk]["vod_id"] = "%s|%s|%s" % (code, urllib.parse.quote(str(it.get("vod_id", "")), safe=""),
                                                           urllib.parse.quote(it.get("vod_name", ""), safe=""))
                        # 主源换了，片名与信息一并换成新主源那条，避免名实不符
                        seen[dk]["vod_name"] = it.get("vod_name", "")
                        for k in ("vod_pic", "vod_remarks", "vod_year", "vod_actor"):
                            if it.get(k):
                                seen[dk][k] = it.get(k)
        out_list = [seen[k] for k in order]
        # 精确片名优先，其次按主源优先级排
        qnk = _norm_title(key)

        def _sort_key(v):
            exact = 0 if _norm_title(v.get("vod_name")) == qnk else 1
            code = (v.get("vod_id") or "").split("|", 1)[0]
            return (exact, _prio.get(code, 99))
        out_list.sort(key=_sort_key)
        res = {"list": out_list, "page": 1, "pagecount": 1, "limit": len(out_list), "total": len(out_list)}
        self._search_cache[cache_key] = res
        return res

    # ---- 详情：主源 + 其它源按片名搜，线路按固定优先级排 ----
    def detailContent(self, ids):
        self._ensure_adapters()
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        parts = vid.split("|")
        title = ""
        origin_src = ""
        origin_oid = ""
        base_vod = None
        # 腾讯片单项：tx|cid
        if len(parts) >= 2 and parts[0] == "tx":
            try:
                base_vod, title = self._tx.detail_info(parts[1])
            except Exception:
                base_vod, title = None, ""
        elif len(parts) >= 3:
            origin_src = parts[0]
            origin_oid = urllib.parse.unquote(parts[1])
            title = urllib.parse.unquote(parts[2])
        elif len(parts) == 2:
            # 兼容：老格式 src|oid
            origin_src = ""
            origin_oid = ""
            title = ""
        if not title and base_vod:
            title = base_vod.get("vod_name", "")
        if not title:
            return {"list": [base_vod] if base_vod else []}
        base_title = _base_title(title) or title

        # 并行：主源详情 + 其余各源按片名搜+取详情
        tasks = []

        def _origin():
            t0 = time.time()
            if origin_src:
                ad = self._adapter_by_code(origin_src)
                if ad is not None:
                    try:
                        vod, lines = ad.detail(origin_oid)
                        return origin_src, vod, lines, time.time() - t0
                    except Exception:
                        pass
            return origin_src, None, [], time.time() - t0

        def _other(src):
            code, name, attr = src
            if code == origin_src:
                return code, None, [], 0.0
            ad = getattr(self, attr)
            t0 = time.time()
            try:
                # 按去季后缀的基名搜（各源对“第一季”的写法不一，搜全名会漏）
                items = ad.search(base_title) or []
                tnk = _norm_title(title)
                want_season = _season_num(title)
                best = None
                best_score = -1
                for it in items:
                    cnk = _norm_title(it.get("vod_name"))
                    if cnk != tnk and tnk not in cnk and cnk not in tnk:
                        continue
                    # 季号优先匹配：无季号当第 1 季
                    cs = _season_num(it.get("vod_name"))
                    cs = cs if cs else 1
                    ws = want_season if want_season else 1
                    score = 10 if cnk == tnk else 5
                    if cs == ws:
                        score += 5
                    # 候选带“特别版/加长版”但原片名没有时降权，别把特别版当成正片
                    _extra = ("特别版" in (it.get("vod_name") or "")) or ("加长版" in (it.get("vod_name") or ""))
                    _want_extra = ("特别版" in title) or ("加长版" in title)
                    if _extra and not _want_extra:
                        score -= 8
                    if score > best_score:
                        best_score = score
                        best = it
                if best is None:
                    return code, None, [], time.time() - t0
                vod, lines = ad.detail(str(best.get("vod_id", "")))
                return code, vod, lines, time.time() - t0
            except Exception:
                return code, None, [], time.time() - t0

        tasks.append(_origin)
        for s in self.SEARCH_SOURCES:
            tasks.append(lambda s=s: _other(s))
        raced = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(t) for t in tasks]
            for fut in concurrent.futures.as_completed(futs, timeout=15):
                try:
                    raced.append(fut.result())
                except Exception:
                    pass
        # 影片信息：优先主源，其次腾讯片单，再取第一家有信息的
        info = base_vod
        if info is None:
            for _code, vod, _lines, _dt in raced:
                if vod and vod.get("vod_name"):
                    info = vod
                    break
        if info is None:
            return {"list": []}
        # 线路：按固定优先级排（瓜子 > 独播库 > 荐片 > 茶杯狐 > 电影天堂），
        # 某源没这片就跳过，电影天堂兜底；源内保持原顺序
        _prio = {code: i for i, (code, _n, _a) in enumerate(self.SEARCH_SOURCES)}
        by_code = {}
        for code, _vod, lines, _dt in raced:
            if lines:
                by_code[code] = lines
        src_label = {"gz": "天扬-瓜子", "dbku": "天扬-独播库", "jp": "天扬-荐片",
                     "cbh": "天扬-茶杯狐", "dy": "天扬-电影天堂"}
        play_from = []
        play_url = []
        for code, _n, _a in self.SEARCH_SOURCES:
            label = src_label.get(code, code)
            for lname, eps in by_code.get(code) or []:
                if not eps:
                    continue
                # 独播库/茶杯狐本身只有一条同名线，直接用“天扬-独播库”不再重复加后缀
                if lname == label.replace("天扬-", ""):
                    disp = label
                else:
                    disp = "%s·%s" % (label, lname) if lname else label
                play_from.append(disp)
                play_url.append("#".join("%s$%s" % (ep_name, pid) for ep_name, pid in eps))
        vod = dict(info)
        vod["vod_id"] = vid
        vod["vod_name"] = info.get("vod_name") or title
        # 简介前面加天扬提示（防重复加）
        _tip = "天扬提示：如果影片不能正常播放请切换其他线路--"
        _content = (vod.get("vod_content") or "").strip()
        if not _content.startswith(_tip):
            vod["vod_content"] = _tip + _content
        vod["vod_play_from"] = "$$$".join(play_from)
        vod["vod_play_url"] = "$$$".join(play_url)
        return {"list": [vod]}

    def _adapter_by_code(self, code):
        for c, _n, attr in self.SEARCH_SOURCES:
            if c == code:
                return getattr(self, attr)
        return None

    # ---- 播放：按播放 id 前缀分发到各源解析 ----
    def playerContent(self, flag, id, vipFlags):
        self._ensure_adapters()
        pid = (id or "").strip()
        if not pid:
            return {"parse": 0, "url": "", "header": ""}
        # 直链本身直接播
        if pid.startswith("http://") or pid.startswith("https://"):
            return {"parse": 0, "url": pid, "header": ""}
        if ":" not in pid:
            return {"parse": 0, "url": pid, "header": ""}
        code, rest = pid.split(":", 1)
        try:
            if code == "dbku":
                parse, url, header = self._dbku.play(rest)
            elif code == "jp":
                parse, url, header = self._jp.play(rest)
            elif code == "gz":
                parse, url, header = self._gz.play(rest)
            elif code == "cbh":
                parse, url, header = self._cbh.play(rest)
            elif code == "dy":
                parse, url, header = self._dy.play(rest)
            else:
                return {"parse": 0, "url": pid, "header": ""}
        except Exception:
            return {"parse": 0, "url": "", "header": ""}
        return {"parse": parse, "url": url, "header": header}

    def isVideoFormat(self, url):
        return _is_media_url(url)

    def manualVideoCheck(self):
        pass

    def localProxy(self, param):
        return None

    def destroy(self):
        pass


def _gz_init_thread(gz):
    """瓜子选 host + 拿 token 放后台线程，不阻塞首次调用。"""
    import threading

    def _run():
        try:
            gz.init_host()
        except Exception:
            pass

    return threading.Thread(target=_run, daemon=True)


if __name__ == "__main__":
    pass
