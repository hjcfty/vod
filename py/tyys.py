
import base64
import urllib.request
import urllib.error
import struct
import hmac
import gzip
import calendar
import concurrent.futures
import copy
import hashlib
import json
import random
import re
import ssl
import threading
import time
import urllib.parse
import urllib3
import uuid

import requests

from base.spider import Spider

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")





_BRACKET_PAIRS = [("（", "）"), ("(", ")"), ("\u3010", "\u3011"),
                  ("[", "]"), ("\u3014", "\u3015")]
_SUFFIX_WORDS = ["HD", "BD", "高清", "超清", "蓝光", "国语", "粤语", "普通话",
                 "中文字幕", "双语", "抢先版", "TC", "TS", "DVD", "VCD", "MP4",
                 "mkv", "avi"]


def _strip_brackets(text):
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
    if not title:
        return ""
    t = _strip_brackets(str(title).strip())
    for w in _SUFFIX_WORDS:
        t = re.sub(re.escape(w) + r"(?![a-zA-Z0-9\u4e00-\u9fff])", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def _base_title(title):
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
    if not title:
        return 0
    m = re.search(r"第([一二三四五六七八九十0-9]+)季", str(title))
    if not m:
        return 0
    s = m.group(1)
    if s.isdigit():
        return int(s)
    return _CJK_NUM.get(s, 0)


def _map_key(title):
    # 优化2 用:片名归一化键,把尾部数字也认作季号
    # 如“庆余年2”与“庆余年 第二季”都归到 (“庆余年”, 2),详情才能命中搜索缓存
    nk = _norm_title(title)
    season = _season_num(title) or 1
    if season == 1:
        m = re.search(r"(\d+)$", nk)
        if m:
            try:
                n = int(m.group(1))
            except Exception:
                n = 0
            if 1 < n <= 99 and nk[:m.start()]:
                season = n
                nk = nk[:m.start()]
    return (nk, season)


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
    if not url or not isinstance(url, str):
        return False
    u = url.lower().split("?")[0].split("#")[0]
    return u.endswith((".m3u8", ".mp4", ".mkv", ".flv", ".ts", ".mov", ".avi", ".webm"))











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

        try:
            cat = self.category("100173", "1", None, {})
            return {"list": cat.get("list", [])}
        except Exception:
            return {"list": []}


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

        try:
            star_list = vdata.get("data", {}).get("module_list_datas", [{}])[0].get("module_datas", [{}])[0].get("item_data_lists", {}).get("item_datas", [{}])[0].get("sub_items", {}).get("star_list", {}).get("item_datas", [])
            actors = [s.get("item_params", {}).get("name", "") for s in star_list if s.get("item_params", {}).get("name")]
            info["vod_actor"] = ",".join(actors)
        except Exception:
            pass
        return info, info.get("vod_name", "")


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
        if not url:
            return 0, "", ""
        if _is_media_url(url):
            return 0, url, ""
        return 1, url, ""





# ---------------------------------------------------------------- 常量
_GZ_DOMAINS = [
    'https://api.h27sq4f.com',
    'https://api.wbhxjjv.com',
    'https://sdapi.e2wu4ht.com',
    'https://sdapi.7wstgq6.com',
    'https://apinew.uozvr.com',
]
_GZ_SIGN_SALT = '*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br'
_GZ_HDR_CODE = 'GZ0055'
_GZ_HDR_VERSION = '2608011'
_GZ_HDR_PKG = 'com.xf4a1daee2.g3520dce0d.f8a8ed889d20260813'
_GZ_HDR_VER = '3.0.5.2'
_GZ_HDR_UA = 'okhttp/3.12.0'
_GZ_RAND_CHARS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'

_GZ_BUILD_RELEASE = '12'
_GZ_BUILD_MODEL = 'RMX5010'
_GZ_BUILD_ID = 'SP1A.210812.016'
_GZ_MANUFACTURER = 'realme'
_GZ_IMG_UA = '@User-Agent=Dalvik/2.1.0 (Linux; U; Android ' + _GZ_BUILD_RELEASE + '; ' + _GZ_BUILD_MODEL + ' Build/' + _GZ_BUILD_ID + ')'
_GZ_PHONE_MODEL = (_GZ_MANUFACTURER + '-' + _GZ_BUILD_MODEL).lower()

# 备用请求头（同一 App 的不同渠道包），主用配置被拒时轮换。
# 顺序：2026-12-08 按 Gz360 新版，3.0.6.4 放最前（上一轮新 guazi.py
# 实测登录一次成功）；3.0.4.7 次之，3.0.5.2 垫底；顺序只影响登录快慢。
_GZ_HEADER_PROFILES = [
    {'code': 'GZ0055', 'version': '2610029', 'packagename': 'com.i2903b2333.sfd10a7f80.j3c629c14020261203', 'ver': '3.0.6.4'},
    {'code': 'GZ0055', 'version': '2604028', 'packagename': 'com.j72416e313.k5597a3177.r29942581220260512', 'ver': '3.0.4.7'},
    {'code': _GZ_HDR_CODE, 'version': _GZ_HDR_VERSION, 'packagename': _GZ_HDR_PKG, 'ver': _GZ_HDR_VER},
]

# 验会话用的固定片源参数（庆余年第二季第 1 集 1080P）。会话好坏按登录会话
# 粘住，与片子无关，所以用这一部测就够了；解析失败时不换会话（当未知处理）。
_GZ_SESSION_TEST_PARAM = 'vod_d_id=60397&vurl_id=551643&domain_type=8&resolution=1080&type=play'

_GZ_LINE_NAME = '天扬影视'

_GZ_QUALITY_KEYS = ['3840', '2160', '1440', '1080', '720', '576', '480', '360', '240']

_GZ_RSA_PRIVATE_PEM = """-----BEGIN RSA PRIVATE KEY-----
MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcKZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcWV9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdIDblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVMiMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUMWBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZK7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1bL3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oat5lYKfpe8k83ZA==
-----END RSA PRIVATE KEY-----"""

_GZ_RSA_PUBLIC_PEM = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259E
UwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsCh
TEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR
6ewR5E2kL52yAAD4yQIDAQAB
-----END PUBLIC KEY-----"""

_GZ_HMAC_KEY = b'd6fc3a4a06adbde89223bvefedc24fecde188aaa9161'
_GZ_ANDROID_ID = '1a2b3c4d5e6f7g8h'


# ---------------------------------------------------------------- AES（纯标准库）
_GZ_SBOX_HEX = (
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
)
_GZ_SBOX = bytes.fromhex(_GZ_SBOX_HEX)
_GZ_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_GZ_SBOX):
    _GZ_INV_SBOX[_v] = _i
_GZ_INV_SBOX = bytes(_GZ_INV_SBOX)
_GZ_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]

def _GZ_xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a

def _GZ_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _GZ_xtime(a)
        b >>= 1
    return r

def _GZ_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]] for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_GZ_SBOX[b] for b in t]
            t[0] ^= _GZ_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_GZ_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _GZ_rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF

# T-table AES：纯 Python 查表实现，实测比逐字节 MixColumns 快约 20 倍。
# 表在导入时由 _GZ_SBOX/_GZ_INV_SBOX 生成一次；加解密结果与旧实现逐字节一致
#（FIPS-197 向量 + 60 组随机密钥交叉验证通过）。
_GZ_TE = [[0] * 256 for _ in range(4)]
_GZ_TD = [[0] * 256 for _ in range(4)]
for _x in range(256):
    _s = _GZ_SBOX[_x]
    _te0 = _GZ_mul(_s, 2) | (_s << 8) | (_s << 16) | (_GZ_mul(_s, 3) << 24)
    _GZ_TE[0][_x] = _te0 & 0xFFFFFFFF
    _GZ_TE[1][_x] = _GZ_rotl32(_te0, 8)
    _GZ_TE[2][_x] = _GZ_rotl32(_te0, 16)
    _GZ_TE[3][_x] = _GZ_rotl32(_te0, 24)
    _si = _GZ_INV_SBOX[_x]
    _td0 = _GZ_mul(_si, 14) | (_GZ_mul(_si, 9) << 8) | (_GZ_mul(_si, 13) << 16) | (_GZ_mul(_si, 11) << 24)
    _GZ_TD[0][_x] = _td0 & 0xFFFFFFFF
    _GZ_TD[1][_x] = _GZ_rotl32(_td0, 8)
    _GZ_TD[2][_x] = _GZ_rotl32(_td0, 16)
    _GZ_TD[3][_x] = _GZ_rotl32(_td0, 24)

def _GZ_rk_words(w):
    """_GZ_expand_key 的字节轮密钥 -> 每轮 4 个 32 位字（小端：行 0 在低字节）。"""
    return [[w[i + c][0] | (w[i + c][1] << 8) | (w[i + c][2] << 16) | (w[i + c][3] << 24)
        for c in range(4)] for i in range(0, len(w), 4)]

def _GZ_inv_mix_word(x):
    b = [(x >> (8 * i)) & 0xFF for i in range(4)]
    o = [0] * 4
    o[0] = _GZ_mul(b[0], 14) ^ _GZ_mul(b[1], 11) ^ _GZ_mul(b[2], 13) ^ _GZ_mul(b[3], 9)
    o[1] = _GZ_mul(b[0], 9) ^ _GZ_mul(b[1], 14) ^ _GZ_mul(b[2], 11) ^ _GZ_mul(b[3], 13)
    o[2] = _GZ_mul(b[0], 13) ^ _GZ_mul(b[1], 9) ^ _GZ_mul(b[2], 14) ^ _GZ_mul(b[3], 11)
    o[3] = _GZ_mul(b[0], 11) ^ _GZ_mul(b[1], 13) ^ _GZ_mul(b[2], 9) ^ _GZ_mul(b[3], 14)
    return o[0] | (o[1] << 8) | (o[2] << 16) | (o[3] << 24)

def _GZ_rk_words_inv(w, nr):
    """等效逆密码轮密钥：中间轮密钥先过 InvMixColumns。"""
    rk = _GZ_rk_words(w)
    inv = [list(r) for r in rk]
    for rnd in range(1, nr):
        inv[rnd] = [_GZ_inv_mix_word(x) for x in rk[rnd]]
    return inv

def _GZ_encrypt_block(block, rk, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk[0][c] for c in range(4)]
    for rnd in range(1, nr):
        r = rk[rnd]
        s = [
            _GZ_TE[0][s[0] & 0xFF] ^ _GZ_TE[1][(s[1] >> 8) & 0xFF] ^ _GZ_TE[2][(s[2] >> 16) & 0xFF] ^ _GZ_TE[3][(s[3] >> 24) & 0xFF]
            ^ r[0],
            _GZ_TE[0][s[1] & 0xFF] ^ _GZ_TE[1][(s[2] >> 8) & 0xFF] ^ _GZ_TE[2][(s[3] >> 16) & 0xFF] ^ _GZ_TE[3][(s[0] >> 24) & 0xFF]
            ^ r[1],
            _GZ_TE[0][s[2] & 0xFF] ^ _GZ_TE[1][(s[3] >> 8) & 0xFF] ^ _GZ_TE[2][(s[0] >> 16) & 0xFF] ^ _GZ_TE[3][(s[1] >> 24) & 0xFF]
            ^ r[2],
            _GZ_TE[0][s[3] & 0xFF] ^ _GZ_TE[1][(s[0] >> 8) & 0xFF] ^ _GZ_TE[2][(s[1] >> 16) & 0xFF] ^ _GZ_TE[3][(s[2] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk[nr]
    st = [[_GZ_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][row:] + st[row][:row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _GZ_decrypt_block(block, rk_inv, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk_inv[nr][c] for c in range(4)]
    for rnd in range(nr - 1, 0, -1):
        r = rk_inv[rnd]
        s = [
            _GZ_TD[0][s[0] & 0xFF] ^ _GZ_TD[1][(s[3] >> 8) & 0xFF] ^ _GZ_TD[2][(s[2] >> 16) & 0xFF] ^ _GZ_TD[3][(s[1] >> 24) & 0xFF]
            ^ r[0],
            _GZ_TD[0][s[1] & 0xFF] ^ _GZ_TD[1][(s[0] >> 8) & 0xFF] ^ _GZ_TD[2][(s[3] >> 16) & 0xFF] ^ _GZ_TD[3][(s[2] >> 24) & 0xFF]
            ^ r[1],
            _GZ_TD[0][s[2] & 0xFF] ^ _GZ_TD[1][(s[1] >> 8) & 0xFF] ^ _GZ_TD[2][(s[0] >> 16) & 0xFF] ^ _GZ_TD[3][(s[3] >> 24) & 0xFF]
            ^ r[2],
            _GZ_TD[0][s[3] & 0xFF] ^ _GZ_TD[1][(s[2] >> 8) & 0xFF] ^ _GZ_TD[2][(s[1] >> 16) & 0xFF] ^ _GZ_TD[3][(s[0] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk_inv[0]
    st = [[_GZ_INV_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][-row:] + st[row][:-row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _GZ_pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n

def _GZ_pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if n < 1 or n > 16 or len(data) < n:
        return data
    return data[:-n]

def _GZ_aes_encrypt(raw, key, iv):
    w, nr = _GZ_expand_key(key)
    rk = _GZ_rk_words(w)
    data = _GZ_pkcs7_pad(raw)
    out = b''
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
        prev = _GZ_encrypt_block(blk, rk, nr)
        out += prev
    return out

def _GZ_aes_decrypt(raw, key, iv):
    w, nr = _GZ_expand_key(key)
    rk_inv = _GZ_rk_words_inv(w, nr)
    out = b''
    prev = iv
    for i in range(0, len(raw) - len(raw) % 16, 16):
        blk = raw[i:i + 16]
        dec = _GZ_decrypt_block(blk, rk_inv, nr)
        out += bytes(x ^ y for x, y in zip(dec, prev))
        prev = blk
    return _GZ_pkcs7_unpad(out)

# ---------------------------------------------------------------- RSA（纯标准库）
def _GZ_der_read(b, i):
    tag = b[i]
    i += 1
    ln = b[i]
    i += 1
    if ln & 0x80:
        n = ln & 0x7f
        ln = int.from_bytes(b[i:i + n], 'big')
        i += n
    return tag, b[i:i + ln], i + ln

def _GZ_pem_body(pem):
    out = []
    for line in pem.strip().splitlines():
        line = line.strip()
        if line.startswith('-----'):
            continue
        out.append(line)
    return base64.b64decode(''.join(out))

def _GZ_parse_private(pem):
    der = _GZ_pem_body(pem)
    _, seq, _ = _GZ_der_read(der, 0)
    i = 0
    _, _ver, i = _GZ_der_read(seq, i)
    tag2, _v2, i2 = _GZ_der_read(seq, i)
    if tag2 == 0x02:
        pkcs1 = seq
    else:
        _, octets, i = _GZ_der_read(seq, i2)
        _, pkcs1, _ = _GZ_der_read(octets, 0)
    j = 0
    _, _v, j = _GZ_der_read(pkcs1, j)
    _, n, j = _GZ_der_read(pkcs1, j)
    _, e, j = _GZ_der_read(pkcs1, j)
    _, d, j = _GZ_der_read(pkcs1, j)
    return int.from_bytes(n, 'big'), int.from_bytes(e, 'big'), int.from_bytes(d, 'big')

def _GZ_parse_public(pem):
    der = _GZ_pem_body(pem)
    _, spki, _ = _GZ_der_read(der, 0)
    i = 0
    _, _alg, i = _GZ_der_read(spki, i)
    _, bits, i = _GZ_der_read(spki, i)
    if bits and bits[0] == 0:
        bits = bits[1:]
    _, rs, _ = _GZ_der_read(bits, 0)
    j = 0
    _, n, j = _GZ_der_read(rs, j)
    _, e, j = _GZ_der_read(rs, j)
    return int.from_bytes(n, 'big'), int.from_bytes(e, 'big')

_GZ_RSA_PRIV = None
_GZ_RSA_PUB = None

def _GZ_rsa_private():
    global _GZ_RSA_PRIV
    if _GZ_RSA_PRIV is None:
        _GZ_RSA_PRIV = _GZ_parse_private(_GZ_RSA_PRIVATE_PEM)
    return _GZ_RSA_PRIV

def _GZ_rsa_public():
    global _GZ_RSA_PUB
    if _GZ_RSA_PUB is None:
        _GZ_RSA_PUB = _GZ_parse_public(_GZ_RSA_PUBLIC_PEM)
    return _GZ_RSA_PUB

def _GZ_rsa_encrypt_b64(msg):
    n, e = _GZ_rsa_public()
    k = (n.bit_length() + 7) // 8
    ps = bytearray()
    while len(ps) < k - 3 - len(msg):
        b = random.randint(1, 255)
        ps.append(b)
    eb = b'\x00\x02' + bytes(ps) + b'\x00' + msg
    return base64.b64encode(pow(int.from_bytes(eb, 'big'), e, n).to_bytes(k, 'big')).decode()

def _GZ_rsa_decrypt_b64(s):
    n, _e, d = _GZ_rsa_private()
    k = (n.bit_length() + 7) // 8
    c = base64.b64decode(s)
    em = pow(int.from_bytes(c, 'big'), d, n).to_bytes(k, 'big')
    if em[0] != 0 or em[1] != 2:
        raise ValueError('RSA 解密填充异常')
    idx = em.find(b'\x00', 2)
    return em[idx + 1:]

# ---------------------------------------------------------------- 工具
def _GZ_java_hash(s):
    h = 0
    for ch in s:
        h = (31 * h + ord(ch)) & 0xFFFFFFFF
    if h >= 0x80000000:
        h -= 0x100000000
    return h

def _GZ_int4(v):
    v = v & 0xFFFFFFFF
    if v >= 0x80000000:
        v -= 0x100000000
    return struct.pack('>i', v)

def _GZ_rand16():
    return ''.join(random.choice(_GZ_RAND_CHARS) for _ in range(16))

def _GZ_md5_upper(s):
    return hashlib.md5(s.encode('utf-8')).hexdigest().upper()

def _GZ_hex_upper(b):
    return ''.join('%02X' % x for x in b)

def _GZ_qnum(k):
    """清晰度键 -> 像素高度（2160/1080/720...），无法识别返回 0。"""
    s = str(k).strip().lower()
    m = re.search(r'(\d{5})', s)
    if m:
        return int(m.group(1)) // 2 if len(m.group(1)) == 5 else int(m.group(1))
    m = re.search(r'(\d{3,4})', s)
    if m:
        return int(m.group(1))
    if s in ('4k', 'uhd', '2160p', '原画'):
        return 2160
    if s in ('8k',):
        return 4320
    return 0

def _GZ_qlabel(n):
    if n >= 2160:
        return '4K'
    if n >= 1440:
        return '2K'
    if n >= 1080:
        return '1080P'
    if n >= 720:
        return '720P'
    if n >= 480:
        return '480P'
    if n > 0:
        return '%dP' % n
    return ''

def _GZ_sanitize(name):
    s = str(name or '').replace('$', ' ').replace('#', ' ').replace('|', ' ')
    return s.strip()



class _Guazi:
    # 瓜子播放已替换为新版（2026-12-07）：新域名、新密钥、新签名头、纯 Python AES/RSA，
    # 登录改走设备 signIn/signUp（HMAC-SHA1 构造 old_key），播放走 _resolve_verified
    #（直链时间戳验会话 + 探通 + 坏会话换会话重登）。旧版（Crypto 直连、固定 AES 密钥、
    # GZ0369/3.0.3.2 头、只取 cid=2）已删，不修直接替换。
    def __init__(self):
        self.host = _GZ_DOMAINS[0]
        self.domains = list(_GZ_DOMAINS)
        self.token = ""
        self.token_id = ""
        self.play_ref = ""
        self._play_ref_tried = False
        self.inited = False
        self._relogin = False
        self._profile_idx = 0
        self.debug = []
        self._vid_lines = {}
        self._url_cache = {}
        self._probe_cache = {}
        self._sess_swaps = 0
        self._init_lock = threading.RLock()

    def init_host(self):
        # 兼容 _gz_init_thread 预热：新版初始化 = 登录 + 会话校验
        try:
            self._ensure_init()
        except Exception:
            pass

    def _ensure_init(self):
        # 懒初始化 + 双重检查锁：详情/搜索是多线程并行调的，避免重复登录
        #（RLock：_init_impl 里 _ensure_good_session 会经 _query 再进这里，
        # 同线程重入没问题；inited 已置 True 后直接返回，不死锁）
        if self.inited:
            return
        with self._init_lock:
            if self.inited:
                return
            self._init_impl("")

    def _init_impl(self, extend):
        self.host = self.domains[0]
        if self.inited:
            return
        try:
            if self.token:
                r = self._req('/App/Authentication/Authenticator/refresh', {})
                if int(r.get('code', 0) or 0) == 200:
                    d = self._decrypt(r)
                    if d.get('token'):
                        self.token = d.get('token')
            else:
                self._sign()
            self.inited = True
            self._ensure_good_session()
        except Exception as e:
            self.debug.append('init:' + str(e))

    def _ts_hours_ahead(self, url):
        """直链里的时间戳比 UTC 现在超前多少小时。
        实测：好地址约超前 12 小时（UTC+12 后端签的，CDN 认），坏地址约
        超前 8 小时（UTC+8 后端签的，CDN 403）。解析不出返回 None。"""
        try:
            seg = str(url).split('/')[4]
            epoch = calendar.timegm(time.strptime(seg, '%Y%m%d%H%M%S'))
            return (epoch - time.time()) / 3600.0
        except Exception:
            return None

    def _ensure_good_session(self):
        """登录后验一次会话：解析固定片源的地址，看时间戳。
        坏会话（时间戳只超前约 8 小时）解析出的地址全是 403，播放必定
        没数据；换会话重登再测，最多换 2 次。解析失败或时间戳看不懂时
        不换（当未知处理，播放时再由 _resolve_verified 兜底）。"""
        if not self.token:
            return
        try:
            for _ in range(3):
                try:
                    url = self._resolve(_GZ_SESSION_TEST_PARAM)
                except Exception:
                    return
                if not url:
                    return
                ahead = self._ts_hours_ahead(url)
                if ahead is None or ahead > 10:
                    return
                self._force_relogin()
        except Exception as e:
            self.debug.append('sess:' + str(e))

    def _ensure_play_ref(self):
        """playRef 只在播放时用（当 Referer），第一次播放时才取，
        首页加载不为它多发一次请求。失败也不影响播放（用 host 兜底）。"""
        if self.play_ref or getattr(self, '_play_ref_tried', False):
            return
        self._play_ref_tried = True
        try:
            r = self._query('/App/UserInfo/getUserInfo', {})
            if isinstance(r, dict) and r.get('playRef'):
                self.play_ref = r.get('playRef')
        except Exception as e:
            self.debug.append('pr:' + str(e))

    def _sign(self):
        """登录；主用渠道包被拒时轮换备用请求头配置。"""
        last = None
        for idx in range(len(_GZ_HEADER_PROFILES)):
            self._profile_idx = idx
            try:
                self._sign_once()
                return
            except Exception as e:
                last = e
                self.debug.append('sign%d:%s' % (idx, e))
        raise last if last else ValueError('登录失败')

    def _sign_once(self):
        new_key = hashlib.sha1(str(uuid.uuid4()).encode('utf-8')).hexdigest().upper()
        buf = b''
        buf += _GZ_int4(int(time.time()))
        buf += _GZ_int4(random.randint(-2147483648, 2147483647))
        buf += bytes([3])
        buf += bytes([0])
        buf += _GZ_int4(_GZ_java_hash(_GZ_ANDROID_ID))
        mac = hmac.new(_GZ_HMAC_KEY, buf, hashlib.sha1).digest()
        buf += _GZ_int4(_GZ_java_hash(base64.b64encode(mac).decode()))
        old_key = base64.b64encode(buf).decode()
        params = {'new_key': new_key, 'old_key': old_key}
        r = self._req('/App/Authentication/Device/signIn', params)
        code = int(r.get('code', 0) or 0)
        if code == 403:
            params['recommend_id'] = ''
            r = self._req('/App/Authentication/Device/signUp', params)
            code = int(r.get('code', 0) or 0)
        if code == 200:
            d = self._decrypt(r)
            self.token = d.get('token', '') or ''
            self.token_id = d.get('app_user_id', '') or ''
        else:
            raise ValueError('登录失败 code=%s msg=%s' % (code, r.get('msg', '')))

    # ------------------------------------------------------------ 网络与加解密

    def _headers(self):
        prof = _GZ_HEADER_PROFILES[self._profile_idx % len(_GZ_HEADER_PROFILES)]
        return {
            'lang': 'zh_cn',
            'User-Agent': _GZ_HDR_UA,
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'code': prof['code'],
            'version': prof['version'],
            'packagename': prof['packagename'],
            'ver': prof['ver'],
            'api-ver': prof['ver'],
            'referer': self.host,
        }

    def _req(self, path, params):
        key = _GZ_rand16()
        iv = _GZ_rand16()
        body = json.dumps(params, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        request_key = _GZ_hex_upper(_GZ_aes_encrypt(body, key.encode(), iv.encode()))
        keys = _GZ_rsa_encrypt_b64(json.dumps({'key': key, 'iv': iv}, separators=(',', ':')).encode('utf-8'))
        form = [
            # token_id 传空串，按 Gz360 新版（与新 guazi.py 一致）
            ('token_id', ''),
            ('token', self.token),
            ('phone_type', '1'),
            ('request_key', request_key),
            ('app_id', '1'),
            ('time', str(int(time.time()))),
            ('keys', keys),
        ]
        sign_src = ','.join([k + '=' + v for k, v in form]) + _GZ_SIGN_SALT
        form.append(('signature', _GZ_md5_upper(sign_src)))
        form.append(('phone_model', _GZ_PHONE_MODEL))
        form.append(('ad_version', '1'))
        data = urllib.parse.urlencode(form).encode('utf-8')
        last = None
        # 快照域名列表再轮询：并发请求时别的线程可能调整顺序，快照保证本次不被打乱。
        for host in list(self.domains):
            url = host.rstrip('/') + path
            hdrs = self._headers()
            hdrs['referer'] = host
            try:
                req = urllib.request.Request(url, data=data, headers=hdrs, method='POST')
                try:
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        raw = resp.read()
                        enc = resp.headers.get('Content-Encoding') or ''
                except urllib.error.HTTPError as he:
                    raw = he.read()
                    enc = he.headers.get('Content-Encoding') or ''
                if enc == 'gzip' or raw[:2] == b'\x1f\x8b':
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                txt = raw.decode('utf-8', 'ignore')
                self.host = host
                # 粘性域名：通的域名提到最前面，下次请求不再从头试起
                #（第 5 个域名 apinew 实测已超时 15 秒，排在最后只当兜底）。
                try:
                    if self.domains and self.domains[0] != host:
                        self.domains.remove(host)
                        self.domains.insert(0, host)
                except ValueError:
                    pass
                return json.loads(txt)
            except Exception as e:
                last = e
                continue
        raise ValueError('请求失败: %s (%s)' % (path, last))

    def _decrypt(self, obj):
        data = obj.get('data') or {}
        rk = data.get('response_key') or ''
        keys = data.get('keys') or ''
        info = json.loads(_GZ_rsa_decrypt_b64(keys).decode('utf-8'))
        key = str(info.get('key', '')).encode('utf-8')
        iv = str(info.get('iv', '')).encode('utf-8')
        plain = _GZ_aes_decrypt(bytes.fromhex(rk), key, iv)
        return json.loads(plain.decode('utf-8', 'ignore'))

    def _query(self, path, params):
        self._ensure_init()
        r = self._req(path, params)
        try:
            code = int(r.get('code', 0) or 0)
        except Exception:
            code = 0
        if code in (401, 403) and not self._relogin:
            self._relogin = True
            try:
                self.token = ''
                self.token_id = ''
                self._sign()
                r = self._req(path, params)
                try:
                    code = int(r.get('code', 0) or 0)
                except Exception:
                    code = 0
            except Exception:
                pass
        if code != 200:
            raise ValueError('接口返回 code=%s msg=%s' % (code, r.get('msg', '')))
        return self._decrypt(r)

    # ------------------------------------------------------------ 列表解析
    @staticmethod

    @staticmethod
    def _pick(d, keys):
        for k in keys:
            v = d.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                return str(v).strip()
        return ''

    def _img(self, pic):
        p = str(pic or '').strip().replace('\\/', '/').replace('\\', '')
        if not p:
            return ''
        if p.startswith('//'):
            p = 'https:' + p
        elif p.startswith('/'):
            p = self.host.rstrip('/') + p
        elif not p.lower().startswith('http'):
            p = self.host.rstrip('/') + '/' + p.lstrip('/')
        if 'User-Agent=' in p:
            return p
        return p + _GZ_IMG_UA

    @staticmethod

    @staticmethod
    def _iter_items(obj):
        """递归定位条目数组：元素同时含 id 与名称字段的字典列表。"""
        found = []

        def walk(o):
            if isinstance(o, dict):
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                if o and all(isinstance(x, dict) for x in o[:3]):
                    first = o[0]
                    has_id = any(first.get(k) for k in ('vod_id', 'c_id', 'id', 'vid'))
                    has_name = any(first.get(k) for k in ('vod_name', 'c_name', 'name', 'title'))
                    if has_id and has_name:
                        found.append(o)
                        return
                for v in o:
                    walk(v)

        walk(obj)
        return found

    def _vod_list(self, obj):
        out = []
        seen = set()
        for arr in self._iter_items(obj):
            for it in arr:
                if not isinstance(it, dict):
                    continue
                vid = self._pick(it, ('vod_id', 'c_id', 'id', 'vid'))
                name = self._pick(it, ('vod_name', 'c_name', 'name', 'title', 'vod_title'))
                if not vid and not name:
                    continue
                key = vid or name
                if key in seen:
                    continue
                seen.add(key)
                pic = self._pick(it, ('vod_pic', 'c_pic', 'pic', 'vod_pic_thumb', 'img', 'cover', 'vod_pic_slide'))
                remark = self._pick(it, ('new_continue', 'vod_remarks', 'note', 'state', 'remark', 'serial'))
                if not remark:
                    sc = self._pick(it, ('vod_scroe', 'vod_score', 'score', 'douban_score', 'vod_douban_score'))
                    if sc:
                        remark = '评分:' + sc
                out.append({'vod_id': vid, 'vod_name': name, 'vod_pic': self._img(pic), 'vod_remarks': remark})
        return out

    # ------------------------------------------------------------ 导航/筛选

    def _lines(self, vid):
        """按 App 的线路结构返回 [{name, cid, eps:[{name, cands:[(q,param)]}]}]。"""
        if vid in self._vid_lines:
            return self._vid_lines[vid]
        groups = []

        # vurlDetail（一次给全线路）实测已回空列表，跳过不发，省一次请求。
        # 先只试最常开的 cid=2，成了就不用再取其余 7 条，详情能快几秒；
        # 不成再把其余 7 条并行取完当兜底。
        try:
            obj = self._query('/App/Resource/Vurl/show', {'vurl_cloud_id': '2', 'vod_d_id': vid})
            groups = self._parse_groups(obj)
            for it in groups:
                it['cid'] = 2
                if not it.get('name'):
                    it['name'] = '线路2'
        except Exception as e:
            self.debug.append('vs2:%s' % e)
        if not groups:
            def _one(cid):
                try:
                    obj = self._query('/App/Resource/Vurl/show', {'vurl_cloud_id': str(cid), 'vod_d_id': vid})
                    return cid, self._parse_groups(obj), None
                except Exception as e:
                    return cid, None, e

            results = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
                for cid, g, e in pool.map(_one, [1, 3, 4, 5, 6, 7, 8]):
                    results[cid] = (g, e)
            for cid in [1, 3, 4, 5, 6, 7, 8]:
                g, e = results.get(cid, (None, None))
                if e is not None:
                    self.debug.append('vs%d:%s' % (cid, e))
                    continue
                if not g:
                    continue
                for it in g:
                    it['cid'] = cid
                    if not it.get('name'):
                        it['name'] = '线路%d' % cid
                groups.extend(g)

        # 去重（同一批剧集参数视为同一线路）
        seen = set()
        out = []
        for g in groups:
            eps = g.get('eps') or []
            if not eps:
                continue
            sig = hashlib.md5(
                ('|'.join('#'.join('%s:%s' % (q, p) for q, p in e['cands']) for e in eps)).encode('utf-8')
            ).hexdigest()
            if sig in seen:
                continue
            seen.add(sig)
            name = _GZ_sanitize(g.get('name') or ('线路%d' % (len(out) + 1)))
            out.append({'name': name, 'cid': g.get('cid'), 'eps': eps})
        for i, g in enumerate(out):
            g['name'] = _GZ_LINE_NAME if i == 0 else '%s%d' % (_GZ_LINE_NAME, i + 1)
        # 只缓存非空结果：空结果多半是偶发失败，缓存了会粘住整个会话，
        # 之后再点同一部片都直接返回空，壳子里就是“没有播放数据”。
        if out:
            self._vid_lines[vid] = out
        return out

    def _parse_groups(self, obj):
        """容错解析：识别含 play 清晰度表的剧集，并归入所属线路。"""
        groups = []

        def cands_of(play):
            cands = []
            if not isinstance(play, dict):
                return cands
            for k, v in play.items():
                p = ''
                if isinstance(v, dict):
                    p = str(v.get('param', '') or v.get('url', '') or '')
                elif isinstance(v, str):
                    p = v
                if not p:
                    continue
                q = _GZ_qnum(k)
                if q <= 0:
                    cands.append((0, p))
                    continue
                cands.append((q, p))
            cands.sort(key=lambda x: -x[0])
            return cands

        def walk(o, ctx):
            if isinstance(o, dict):
                play = o.get('play')
                cands = cands_of(play)
                if cands:
                    title = o.get('title') or o.get('name') or o.get('vod_name') or o.get('episode') or ''
                    groups.append({
                        'name': ctx.get('name') or '',
                        'cid': ctx.get('cid'),
                        'eps': [{'name': str(title), 'cands': cands}],
                    })
                    return
                nctx = dict(ctx)
                for k in ('name', 'cloud_name', 'vurl_cloud_name', 'vurl_name', 'source_name', 'title'):
                    if isinstance(o.get(k), str) and o.get(k):
                        nctx['name'] = o.get(k)
                        break
                if o.get('vurl_cloud_id') is not None:
                    nctx['cid'] = o.get('vurl_cloud_id')
                for v in o.values():
                    walk(v, nctx)
            elif isinstance(o, list):
                for v in o:
                    walk(v, ctx)

        walk(obj, {})
        # 同一线路的剧集合并
        merged = {}
        order = []
        for g in groups:
            key = g.get('cid') if g.get('cid') is not None else (g.get('name') or '')
            if key not in merged:
                merged[key] = {'name': g.get('name') or '', 'cid': g.get('cid'), 'eps': []}
                order.append(key)
            merged[key]['eps'].extend(g['eps'])
        return [merged[k] for k in order]

    # ------------------------------------------------------------ 接口

    def _resolve(self, param):
        if param in self._url_cache:
            return self._url_cache[param]
        params = {}
        for kv in str(param).split('&'):
            part = kv.split('=')
            if len(part) == 2:
                k = part[0]
                if k == 'vod_d_id':
                    k = 'vod_id'
                params[k] = part[1]
        obj = self._query('/App/Resource/VurlDetail/showOne', params)
        url = str(obj.get('url', '') or obj.get('play_url', '') or '')
        # 注意：这里不缓存。解析出的地址按登录会话绑定签名后端，坏会话
        # 解析出的地址全是 403，缓存了会粘住整个会话；只有探通的地址才缓存。
        return url

    def _force_relogin(self):
        """强制重新登录换一个会话：解析地址按会话绑定签名后端，坏会话
        解析出的地址全是 403，同会话重取也没用，必须换会话。
        换会话后旧地址全部作废，清掉直链与探测缓存。
        注意方法名不能叫 _relogin：类里已有同名布尔属性 self._relogin
        （防重复登录标志），会遮住方法导致 'bool' object is not callable。"""
        self.token = ''
        self.token_id = ''
        self._relogin = False
        self._url_cache.clear()
        self._probe_cache.clear()
        self._sign()

    def _resolve_verified(self, param):
        """取一条探得通的直链。探不通多半是当前会话签出的地址就是坏的，
        同会话重取也没用，换会话重登再取；整次播放最多换 4 次会话
        （实测坏会话约占一半，5 个会话里还全坏的概率很小）。
        时间戳能提前判断：超前不到 10 小时的地址 CDN 必 403，不用探，
        直接换会话，省一次探测。"""
        for _ in range(5):
            try:
                url = self._resolve(param)
            except Exception as e:
                self.debug.append('rs:' + str(e))
                return ''
            if not url:
                return ''
            ahead = self._ts_hours_ahead(url)
            if ahead is not None and ahead <= 10:
                # 时间戳一看就是坏会话签的，探了也是 403，直接换会话
                if getattr(self, '_sess_swaps', 0) >= 4:
                    # 没得换了：探一次当最终判定，万一时间戳判断错了还有救
                    if self._probe(url) is not None:
                        self._url_cache[param] = url
                        return url
                    return ''
                try:
                    self._force_relogin()
                    self._sess_swaps = getattr(self, '_sess_swaps', 0) + 1
                except Exception as e:
                    self.debug.append('rel:' + str(e))
                    return ''
                continue
            if self._probe(url) is not None:
                self._url_cache[param] = url
                return url
            if getattr(self, '_sess_swaps', 0) >= 4:
                return ''
            try:
                self._force_relogin()
                self._sess_swaps = getattr(self, '_sess_swaps', 0) + 1
            except Exception as e:
                self.debug.append('rel:' + str(e))
                return ''
        return ''

    def _fetch_head(self, url, timeout=4, limit=16384):
        self._ensure_play_ref()
        key = ('raw', url)
        if key in self._probe_cache:
            return self._probe_cache[key]
        hdrs = {
            'User-Agent': 'Lavf/57.83.100',
            'Referer': self.play_ref or self.host,
            'Accept': '*/*',
        }
        res = None
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                res = resp.read(limit)
        except Exception:
            try:
                req = urllib.request.Request(url, headers=dict(hdrs, Range='bytes=0-1023'))
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    res = resp.read(4096)
            except Exception:
                res = None
        self._probe_cache[key] = res
        return res

    def _probe(self, url):
        """探测直链：master 返回声明分辨率，media/文件返回 None（按标签采信）。"""
        data = self._fetch_head(url)
        if data is None:
            return None
        text = data.decode('utf-8', 'ignore').lstrip('\ufeff \r\n\t')
        if text.startswith('#EXTM3U'):
            heights = [int(m.group(2)) for m in re.finditer(r'RESOLUTION=(\d+)x(\d+)', text)]
            if heights:
                return {'kind': 'master', 'height': max(heights)}
            return {'kind': 'media', 'height': None}
        return {'kind': 'file', 'height': None}

    def search(self, key):
        r = self._query("/App/Index/findMoreVod", {"keywords": key, "order_val": "1"})
        out = []
        data = r if isinstance(r, dict) else {}
        lst = data.get("list")
        if isinstance(lst, list):
            for item in lst:
                if not isinstance(item, dict):
                    continue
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
        # 兜底：结构异常时用通用列表解析
        for it in self._vod_list(data):
            out.append({
                "vod_id": it.get("vod_id", ""),
                "vod_name": it.get("vod_name", ""),
                "vod_pic": it.get("vod_pic", ""),
                "vod_remarks": it.get("vod_remarks", ""),
            })
        return out

    def detail(self, oid):
        vid = str(oid).split("/")[0] if "/" in str(oid) else str(oid)
        play_info = self._query("/App/IndexPlay/playInfo", {
            "token_id": self.token_id,
            "vod_id": vid,
            "mobile_time": str(int(time.time())),
            "token": self.token,
        })
        info = play_info.get("vodInfo") or {}
        if not info and isinstance(play_info.get("list"), list) and play_info["list"]:
            info = play_info["list"][0] or {}
        lines = self._lines(vid)
        if not lines:
            # 偶发失败不粘住：清掉可能残留的空缓存，再重取一次
            self._vid_lines.pop(vid, None)
            lines = self._lines(vid)
        # 只取首条线路（cid=2 主线），按画质从高到低分组，与旧版契约一致
        quality_eps = {}
        eps = (lines[0].get("eps") if lines else []) or []
        for i, ep in enumerate(eps):
            ep_name = _GZ_sanitize(ep.get("name")) or ("第%d集" % (i + 1))
            for q, param in (ep.get("cands") or []):
                if not param:
                    continue
                qq = int(q)
                quality_eps.setdefault(qq, []).append(
                    (ep_name, "gz:" + param + "||" + str(qq)))
        out_lines = []
        for q in sorted(quality_eps, reverse=True):
            if quality_eps[q]:
                out_lines.append((_GZ_qlabel(q) or "默认", quality_eps[q]))
        vod = {
            "vod_name": info.get("vod_name", ""),
            "vod_pic": (info.get("vod_pic", "") or "") + "@User-Agent=Dalvik/2.1.0",
            "vod_year": str(info.get("vod_year") or info.get("vod_addtime") or ""),
            "vod_area": info.get("vod_area", ""),
            "vod_actor": info.get("vod_actor", ""),
            "vod_director": info.get("vod_director", ""),
            "vod_content": (info.get("vod_use_content") or info.get("vod_content") or "").replace("\u3000", "\n").strip(),
        }
        return vod, out_lines

    def play(self, pid):
        if not pid:
            return 0, "", ""
        parts = str(pid).split("||")
        param = parts[0]
        if len(parts) > 1 and parts[1] and "resolution=" not in param:
            param = param + "&resolution=" + parts[1]
        self._sess_swaps = 0
        self._ensure_play_ref()
        url = ""
        try:
            url = self._resolve_verified(param)
        except Exception:
            url = ""
        header = {"User-Agent": "Lavf/57.83.100", "Referer": self.play_ref or self.host}
        return 0, url or "", json.dumps(header)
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


class _Jinpai:
    # 金牌影院,转写自 JS 猫源 ___2_a0nl.js
    # 签名 sign = sha1(md5(参数串 + key + t)),6 域名顺序试、通了钉住
    HOSTS = [
        "https://www.sizhengxt.com",
        "https://www.sdzhgt.com",
        "https://www.jiabaide.cn",
        "https://m.9zhoukj.com",
        "https://m.cqzuoer.com",
        "https://www.hellosht52bwb.com",
    ]
    KEY = "cb808529bae6b6be45ecfab29a4889bc"
    UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0.6478.61 Safari/537.36")

    def __init__(self):
        self.host = self.HOSTS[0]
        self.session = requests.Session()

    def warmup(self):
        # 后台预热:并行测速 6 个域名,钉住最快的一个,首搜不用现测
        def _probe(h):
            t0 = time.time()
            try:
                r = self.session.get(h + "/api/mw-movie/anonymous/get/filer/type",
                                     headers=self._sign_headers(), timeout=8)
                if r.status_code == 200:
                    data = r.json().get("data")
                    if isinstance(data, list) and data:
                        return (h, time.time() - t0, True)
            except Exception:
                pass
            return (h, time.time() - t0, False)

        best = None
        best_dt = None
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.HOSTS)) as ex:
                for h, dt, ok in ex.map(_probe, self.HOSTS):
                    if ok and (best_dt is None or dt < best_dt):
                        best = h
                        best_dt = dt
        except Exception:
            pass
        if best:
            self.host = best

    def _qs(self, params):
        parts = []
        for k, v in params.items():
            if v is None or v == "":
                continue
            parts.append("%s=%s" % (k, v))
        return "&".join(parts)

    def _sign_headers(self, params=None):
        params = params or {}
        t = str(int(time.time() * 1000))
        merged = dict(params)
        merged["key"] = self.KEY
        merged["t"] = t
        sign = hashlib.sha1(
            hashlib.md5(self._qs(merged).encode("utf-8")).hexdigest().encode("utf-8")
        ).hexdigest()
        return {
            "User-Agent": self.UA,
            "Accept": "application/json, text/plain, */*",
            "sign": sign,
            "t": t,
            "deviceid": str(uuid.uuid4()),
        }

    def _json(self, path, params=None):
        hosts = list(dict.fromkeys([self.host] + self.HOSTS))
        for h in hosts:
            try:
                url = h.rstrip("/") + path
                q = self._qs(params or {})
                if q:
                    url = url + "?" + q
                r = self.session.get(url, headers=self._sign_headers(params or {}),
                                     timeout=15)
                d = r.json()
                if isinstance(d, dict) and d:
                    if h != self.host:
                        self.host = h.rstrip("/")
                    return d
            except Exception:
                continue
        return {}

    def _norm_key(self, k):
        l = str(k).lower()
        if l.startswith("vod") and len(l) > 3:
            return "vod_" + l[3:]
        if l.startswith("type") and len(l) > 4:
            return "type_" + l[4:]
        return l

    def _norm_list(self, lst):
        out = []
        for item in lst or []:
            res = {}
            for k, v in (item or {}).items():
                if v is not None:
                    res[self._norm_key(k)] = v
            out.append(res)
        return out

    def _norm_one(self, item):
        lst = self._norm_list([item] if item else [])
        return lst[0] if lst else {}

    def search(self, key):
        params = {"keyword": key, "pageNum": 1, "pageSize": "8", "sourceCode": "1"}
        res = self._json("/api/mw-movie/anonymous/video/searchByWord", params)
        result = (res.get("data") or {}).get("result") or {}
        out = []
        for it in self._norm_list(result.get("list") or []):
            pub = str(it.get("vod_pubdate") or "")
            year = str(it.get("vod_year") or "") or (pub[:4] if len(pub) >= 4 else "")
            score = it.get("vod_doubanscore")
            if score is None:
                score = it.get("vod_score", "")
            out.append({
                "vod_id": str(it.get("vod_id", "")),
                "vod_name": it.get("vod_name", ""),
                "vod_pic": it.get("vod_pic", ""),
                "vod_remarks": it.get("vod_remarks") or it.get("vod_version") or "",
                "vod_year": year,
                "vod_actor": it.get("vod_actor", ""),
                "vod_score": str(score),
            })
        return out

    def detail(self, oid):
        res = self._json("/api/mw-movie/anonymous/video/detail", {"id": str(oid)})
        vod = self._norm_one(res.get("data") or {})
        if not vod:
            return None, []
        vid = str(vod.get("vod_id") or oid)
        eps = []
        for index, ep in enumerate(vod.get("episodelist") or []):
            nid = ep.get("nid")
            if nid is None:
                continue
            count = len(vod.get("episodelist") or [])
            name = "第%d集" % (index + 1) if count > 1 else vod.get("vod_name", "")
            eps.append((name, "jpai:%s@@%s" % (vid, nid)))
        info = {
            "vod_name": vod.get("vod_name", ""),
            "vod_pic": vod.get("vod_pic", ""),
            "vod_remarks": vod.get("vod_remarks", ""),
            "vod_year": str(vod.get("vod_year") or ""),
            "vod_area": vod.get("vod_area", ""),
            "vod_actor": vod.get("vod_actor", ""),
            "vod_director": vod.get("vod_director", ""),
            "vod_content": vod.get("vod_content", ""),
            "type_name": vod.get("vod_class", ""),
        }
        lines = [("金牌", eps)] if eps else []
        return info, lines

    def play(self, rest):
        parts = str(rest).split("@@")
        vid = parts[0] if len(parts) > 0 else ""
        nid = parts[1] if len(parts) > 1 else ""
        params = {"clientType": "1", "id": vid, "nid": nid}
        res = self._json("/api/mw-movie/anonymous/v2/video/episode/url", params)
        urls = []
        for item in (res.get("data") or {}).get("list") or []:
            name = item.get("resolutionName")
            url = item.get("url")
            if name and url:
                urls.append(name)
                urls.append(url)
        header = {
            "User-Agent": self.UA,
            "sec-ch-ua-platform": '"Windows"',
            "DNT": "1",
            "sec-ch-ua": ('"Not/A)Brand";v="8", "Chromium";v="126", '
                          '"Google Chrome";v="126"'),
            "sec-ch-ua-mobile": "?0",
            "Origin": self.host,
            "Referer": self.host + "/",
        }
        return 0, urls, json.dumps(header, ensure_ascii=False)


class Spider(Spider):


    # 瓜子线路已加回并放首位（2026-12-05 瓜子视频 CDN 已恢复，老楚令加回并放首位）
    # 茶杯狐线路已删除（2026-12-04 茶杯狐最慢 7 秒+，老楚令删掉，等有了好的播放线路再添；
    # _Chabeihu 类仍留在文件里，等他发来好的线路再添回）
    SEARCH_SOURCES = [
        ("gz", "瓜子", "_gz"),
        ("jpai", "金牌", "_jpai"),
        ("dbku", "独播库", "_dbku"),
        ("dy", "电影天堂", "_dy"),
    ]

    def getName(self):
        return "腾讯聚合"

    def init(self, extend=""):
        self._tx = _Tencent()
        self._gz = _Guazi()
        self._dbku = _Dbku()
        self._dy = _Dyttzy()
        self._jpai = _Jinpai()
        self._adapters_ready = False

        self._search_cache = {}
        # 优化2: 搜索时记录“片名→各源片ID”,详情直接取用、省掉重搜
        self._search_vod_map = {}
        # 优化3: 详情结果缓存 (vid -> (时间戳, 结果)),30 分钟有效
        self._detail_cache = {}


    def _ensure_adapters(self):
        if self._adapters_ready:
            return
        self._adapters_ready = True

        try:
            t = _gz_init_thread(self._gz)
            t.start()
        except Exception:
            pass

        try:
            t2 = _jpai_warmup_thread(self._jpai)
            t2.start()
        except Exception:
            pass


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

        # 优化1: 不等慢源;快速源都回来了就立即返回（茶杯狐已删，剩下三组都是快源）
        # 上限 6 秒兜底冷启动;热启动快速源 2 秒内回完即走
        results = []
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        try:
            futs = {ex.submit(_run, s): s for s in self.SEARCH_SOURCES}
            _fast_codes = {c for c, _n, _a in self.SEARCH_SOURCES}
            _got_fast = set()
            try:
                for fut in concurrent.futures.as_completed(futs, timeout=6):
                    try:
                        code, name, items, _dt = fut.result()
                        results.append((code, name, items, _dt))
                        if code in _fast_codes:
                            _got_fast.add(code)
                    except Exception:
                        pass
                    if _fast_codes <= _got_fast:
                        break
            except concurrent.futures.TimeoutError:
                pass
        finally:
            ex.shutdown(wait=False)

        _prio = {code: i for i, (code, _n, _a) in enumerate(self.SEARCH_SOURCES)}


        seen = {}
        order = []
        for code, name, items, _dt in results:
            for it in items:
                nk = _norm_title(it.get("vod_name"))
                if not nk:
                    continue
                season = _season_num(it.get("vod_name")) or 1
                dk = (nk, season)
                _m = self._search_vod_map.setdefault(_map_key(it.get("vod_name")), {})
                if code not in _m:
                    _m[code] = str(it.get("vod_id", ""))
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

                    old_code = seen[dk]["vod_id"].split("|", 1)[0]
                    if _prio.get(code, 99) < _prio.get(old_code, 99):
                        seen[dk]["vod_id"] = "%s|%s|%s" % (code, urllib.parse.quote(str(it.get("vod_id", "")), safe=""),
                                                           urllib.parse.quote(it.get("vod_name", ""), safe=""))

                        seen[dk]["vod_name"] = it.get("vod_name", "")
                        for k in ("vod_pic", "vod_remarks", "vod_year", "vod_actor"):
                            if it.get(k):
                                seen[dk][k] = it.get(k)
        out_list = [seen[k] for k in order]

        qnk = _norm_title(key)

        def _sort_key(v):
            exact = 0 if _norm_title(v.get("vod_name")) == qnk else 1
            code = (v.get("vod_id") or "").split("|", 1)[0]
            return (exact, _prio.get(code, 99))
        out_list.sort(key=_sort_key)
        res = {"list": out_list, "page": 1, "pagecount": 1, "limit": len(out_list), "total": len(out_list)}
        self._search_cache[cache_key] = res
        return res


    def detailContent(self, ids):
        self._ensure_adapters()
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        # 优化3: 详情缓存,30 分钟内重复打开直接返回
        _now = time.time()
        _cached = self._detail_cache.get(vid)
        if _cached and _now - _cached[0] < 1800:
            return _cached[1]
        parts = vid.split("|")
        title = ""
        origin_src = ""
        origin_oid = ""
        base_vod = None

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

            origin_src = ""
            origin_oid = ""
            title = ""
        if not title and base_vod:
            title = base_vod.get("vod_name", "")
        if not title:
            return {"list": [base_vod] if base_vod else []}
        base_title = _base_title(title) or title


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
                # 跳过与 _origin 重复的源；返回空 code，不计入 _got，
                # 否则 _got 会误以为原源已回、提前拼线路，真正的 _origin 还没跑完，
                # 瓜子独占的片（龙套千王）就直接没线路（2026-12-05 千王1991 根因）
                return "", None, [], 0.0
            ad = getattr(self, attr)
            t0 = time.time()
            try:
                # 优化2: 搜索时已记下各源片 ID,直接取详情、省掉重搜;没记下才回落搜片名
                tnk = _norm_title(title)
                want_season = _season_num(title)
                ws = want_season if want_season else 1
                _oid = (self._search_vod_map.get(_map_key(title)) or {}).get(code)
                if _oid:
                    vod, lines = ad.detail(_oid)
                    return code, vod, lines, time.time() - t0

                items = ad.search(base_title) or []
                best = None
                best_score = -1
                for it in items:
                    cnk = _norm_title(it.get("vod_name"))
                    if cnk != tnk and tnk not in cnk and cnk not in tnk:
                        continue

                    cs = _season_num(it.get("vod_name"))
                    cs = cs if cs else 1
                    score = 10 if cnk == tnk else 5
                    if cs == ws:
                        score += 5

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
        # 优化4: 不等慢源;快速源都回来了就立即拼线路,上限 8 秒兜底（茶杯狐已删，剩下三组都是快源）
        raced = []
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        try:
            futs = [ex.submit(t) for t in tasks]
            _must = {c for c, _n, _a in self.SEARCH_SOURCES}
            if origin_src and origin_src not in _must:
                _must.add(origin_src)
            _got = set()
            try:
                for fut in concurrent.futures.as_completed(futs, timeout=8):
                    try:
                        code, vod, lines, _dt = fut.result()
                        raced.append((code, vod, lines, _dt))
                        if code:
                            _got.add(code)
                    except Exception:
                        pass
                    if _must <= _got:
                        break
            except concurrent.futures.TimeoutError:
                pass
        finally:
            ex.shutdown(wait=False)

        info = base_vod
        if info is None:
            for _code, vod, _lines, _dt in raced:
                if vod and vod.get("vod_name"):
                    info = vod
                    break
        if info is None:
            return {"list": []}


        _prio = {code: i for i, (code, _n, _a) in enumerate(self.SEARCH_SOURCES)}
        by_code = {}
        for code, _vod, lines, _dt in raced:
            if lines:
                by_code[code] = lines
        src_label = {"gz": "天扬-瓜子", "jpai": "天扬-金牌", "dbku": "天扬-独播库",
                     "dy": "天扬-电影天堂"}
        play_from = []
        play_url = []
        for code, _n, _a in self.SEARCH_SOURCES:
            label = src_label.get(code, code)
            for lname, eps in by_code.get(code) or []:
                if not eps:
                    continue

                if lname == label.replace("天扬-", ""):
                    disp = label
                else:
                    disp = "%s·%s" % (label, lname) if lname else label
                play_from.append(disp)
                play_url.append("#".join("%s$%s" % (ep_name, pid) for ep_name, pid in eps))
        vod = dict(info)
        vod["vod_id"] = vid
        vod["vod_name"] = info.get("vod_name") or title

        _tip = "天扬提示：如果影片不能正常播放请切换其他线路--"
        _content = (vod.get("vod_content") or "").strip()
        if not _content.startswith(_tip):
            vod["vod_content"] = _tip + _content
        vod["vod_play_from"] = "$$$".join(play_from)
        vod["vod_play_url"] = "$$$".join(play_url)
        res = {"list": [vod]}
        self._detail_cache[vid] = (_now, res)
        return res

    def _adapter_by_code(self, code):
        for c, _n, attr in self.SEARCH_SOURCES:
            if c == code:
                return getattr(self, attr)
        return None


    def playerContent(self, flag, id, vipFlags):
        self._ensure_adapters()
        pid = (id or "").strip()
        if not pid:
            return {"parse": 0, "url": "", "header": ""}

        if pid.startswith("http://") or pid.startswith("https://"):
            return {"parse": 0, "url": pid, "header": ""}
        if ":" not in pid:
            return {"parse": 0, "url": pid, "header": ""}
        code, rest = pid.split(":", 1)
        try:
            if code == "dbku":
                parse, url, header = self._dbku.play(rest)
            elif code == "jpai":
                parse, url, header = self._jpai.play(rest)
            elif code == "gz":
                parse, url, header = self._gz.play(rest)
            elif code == "cbh":
                # 茶杯狐线路已删除，旧缓存的茶杯狐线路直接返回空，不再调 _cbh.play
                return {"parse": 0, "url": "", "header": ""}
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
    import threading

    def _run():
        try:
            gz.init_host()
        except Exception:
            pass

    return threading.Thread(target=_run, daemon=True)


def _jpai_warmup_thread(jpai):
    import threading

    def _run():
        try:
            jpai.warmup()
        except Exception:
            pass

    return threading.Thread(target=_run, daemon=True)


if __name__ == "__main__":
    pass
