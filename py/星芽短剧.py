# 星芽短剧 — TVBox Python 源（由潇洒 jar 内 com/github/catvod/spider/ShortXingya 改写）
# jar：___0_a2nz.jar（MD5 32b8a984bb4b303504fcf552c76fbbfc）
# smali：out_smali/com/github/catvod/spider/ShortXingya.smali（1026 行，方法全抠）
#
# 站点：https://app.whjzjx.cn（业务接口）、https://u.shytkjgs.com（登录）
# 登录：POST /user/v3/account/login，body 是整段登录 JSON 经 AES/ECB/PKCS5Padding
#   加密（密钥见 _AES_KEY）再 Base64（不换行）后的裸字符串；头带 platform=1、
#   user_agent=桌面 Chrome、content-type=application/json; charset=utf-8。
#   回包 data.token 即 authorization，后续接口头带 authorization + platform=1
#   + version_name=3.8.3.1。登录 JSON 里 device / android_id / package_name /
#   first_install_time 都是 jar 写死的常量，照原样带上。
# 业务接口：全部 GET（除搜索是 POST），无额外签名、无时间戳签名，直接请求。
#   列表  GET /v1/theater/home_page?theater_class_id={tid}&page_num={pg}&page_size=24
#   首页  GET /v1/theater/home_page?theater_class_id=1&class2_id=4&page_num=1&page_size=24
#   详情  GET /v2/theater_parent/detail?theater_parent_id={id}
#   搜索  POST /v3/search，body {"text": "关键词"}，头同登录后接口头
# 播放：详情 theaters[].son_video_url 即直链（num$son_video_url 拼 #）；无选集
#   且有 video_url 时播单条 "1$video_url"。playerContent 只原样回传地址 + UA 头。
# 分类：jar 写死 5 个（1=剧场、3=新剧、2=热播、7=星选、5=时光），无筛选参数；
#   home_page 只认 theater_class_id / page_num / page_size，categoryContent
#   收到筛选字典也只做防御式消化（不编造不存在的筛选键）。
# 备注：play_amount_str 是播放量文案（如“1.2万次播放”），列表 remark 优先取
#   theme（分类页）/ play_amount_str（首页推荐），取不到互为兜底。
# Python 3.8 兼容：不用 match、X|Y 类型、zoneinfo、tomllib、removeprefix；
#   加密只用标准库（纯 Python AES-ECB 加密，改自 guazi.py 的 T-table 实现）。

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from base.spider import Spider

APP_BASE = "https://app.whjzjx.cn"
LOGIN_URL = "https://u.shytkjgs.com/user/v3/account/login"
SEARCH_URL = "https://app.whjzjx.cn/v3/search"

LOGIN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
VERSION_NAME = "3.8.3.1"
# jar 原文照抄（注意开头没有 "Mozilla/5.0 ("，就是这串）
PLAY_UA = ("Linux; Android 12; Pixel 3 XL) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/98.0.4758.101 Mobile Safari/537.36")

_AES_KEY = b"B@ecf920Od8A4df7"
_LOGIN_DEVICE = "2a50580e69d38388c94c93605241fb306"
_LOGIN_ANDROID_ID = "ec1280db12795506"
_LOGIN_PKG = "com.jz.xydj"
_LOGIN_FIRST_INSTALL = 1752505243345  # 0x1980973d6d1，jar 写死

TIMEOUT = 20
PAGE_SIZE = 24

# jar homeContent 写死的 5 个分类（顺序照 smali）
CATS = [
    ("1", "剧场"),
    ("3", "新剧"),
    ("2", "热播"),
    ("7", "星选"),
    ("5", "时光"),
]


# ---------------------------------------------------------------- AES-ECB 加密（纯标准库）
_XY_SBOX_HEX = (
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
)
_XY_SBOX = bytes.fromhex(_XY_SBOX_HEX)
_XY_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]


def _XY_xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a


def _XY_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _XY_xtime(a)
        b >>= 1
    return r


def _XY_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]]
         for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_XY_SBOX[b] for b in t]
            t[0] ^= _XY_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_XY_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _XY_rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


_XY_TE = [[0] * 256 for _ in range(4)]
for _x in range(256):
    _s = _XY_SBOX[_x]
    _te0 = _XY_mul(_s, 2) | (_s << 8) | (_s << 16) | (_XY_mul(_s, 3) << 24)
    _XY_TE[0][_x] = _te0 & 0xFFFFFFFF
    _XY_TE[1][_x] = _XY_rotl32(_te0, 8)
    _XY_TE[2][_x] = _XY_rotl32(_te0, 16)
    _XY_TE[3][_x] = _XY_rotl32(_te0, 24)


def _XY_encrypt_block(block, rk, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk[0][c]
         for c in range(4)]
    for rnd in range(1, nr):
        r = rk[rnd]
        s = [
            _XY_TE[0][s[0] & 0xFF] ^ _XY_TE[1][(s[1] >> 8) & 0xFF]
            ^ _XY_TE[2][(s[2] >> 16) & 0xFF] ^ _XY_TE[3][(s[3] >> 24) & 0xFF] ^ r[0],
            _XY_TE[0][s[1] & 0xFF] ^ _XY_TE[1][(s[2] >> 8) & 0xFF]
            ^ _XY_TE[2][(s[3] >> 16) & 0xFF] ^ _XY_TE[3][(s[0] >> 24) & 0xFF] ^ r[1],
            _XY_TE[0][s[2] & 0xFF] ^ _XY_TE[1][(s[3] >> 8) & 0xFF]
            ^ _XY_TE[2][(s[0] >> 16) & 0xFF] ^ _XY_TE[3][(s[1] >> 24) & 0xFF] ^ r[2],
            _XY_TE[0][s[3] & 0xFF] ^ _XY_TE[1][(s[0] >> 8) & 0xFF]
            ^ _XY_TE[2][(s[1] >> 16) & 0xFF] ^ _XY_TE[3][(s[2] >> 24) & 0xFF] ^ r[3],
        ]
    r = rk[nr]
    st = [[_XY_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)]
          for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][row:] + st[row][:row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF)
                 for c in range(4) for row in range(4))


def _XY_aes_ecb_encrypt(raw, key):
    """AES/ECB/PKCS5Padding 加密，返回密文 bytes（只加密，登录用）。"""
    w, nr = _XY_expand_key(key)
    rk = [[w[i + c][0] | (w[i + c][1] << 8) | (w[i + c][2] << 16)
           | (w[i + c][3] << 24) for c in range(4)]
          for i in range(0, len(w), 4)]
    n = 16 - len(raw) % 16
    data = raw + bytes([n]) * n
    out = b''
    for i in range(0, len(data), 16):
        out += _XY_encrypt_block(data[i:i + 16], rk, nr)
    return out


# ---------------------------------------------------------------- Spider
class Spider(Spider):

    def __init__(self):
        self._token = ""

    def init(self, extend=""):
        pass

    def getName(self):
        return "星芽短剧"

    # -- HTTP ------------------------------------------------------
    def _http(self, url, method="GET", body=None, headers=None):
        req = urllib.request.Request(url, data=body, method=method)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            try:
                return e.read().decode("utf-8", "ignore")
            except Exception:
                return ""

    def _json(self, text):
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    # -- 登录 / 接口头 ----------------------------------------------
    def _login(self):
        payload = {
            "device": _LOGIN_DEVICE,
            "package_name": _LOGIN_PKG,
            "android_id": _LOGIN_ANDROID_ID,
            "install_first_open": True,
            "first_install_time": _LOGIN_FIRST_INSTALL,
            "last_update_time": _LOGIN_FIRST_INSTALL,
            "report_link_url": "",
            "authorization": "",
            "timestamp": int(time.time() * 1000),
        }
        raw = json.dumps(payload, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
        body = base64.b64encode(_XY_aes_ecb_encrypt(raw, _AES_KEY))
        headers = {
            "platform": "1",
            "user_agent": LOGIN_UA,
            "content-type": "application/json; charset=utf-8",
        }
        resp = self._json(self._http(LOGIN_URL, "POST", body, headers))
        token = ((resp.get("data") or {}).get("token") or "").strip() \
            if isinstance(resp.get("data"), dict) else ""
        if not token:
            raise Exception("星芽登录失败")
        self._token = token
        return token

    def _headers(self):
        if not self._token:
            self._login()
        return {
            "authorization": self._token,
            "platform": "1",
            "version_name": VERSION_NAME,
        }

    def _api_get(self, path):
        return self._json(self._http(APP_BASE + path, "GET",
                                     headers=self._headers()))

    # -- 列表解析（jar 私有方法 c 的 1:1 写法）-----------------------
    def _parse_list(self, arr, remark_key):
        out = []
        if not isinstance(arr, list):
            return out
        for item in arr:
            if not isinstance(item, dict):
                continue
            th = item.get("theater")
            if not isinstance(th, dict):
                continue
            vid = th.get("id")
            vid = "" if vid is None else str(vid)
            remark = th.get(remark_key) or ""
            if not remark:
                remark = th.get("play_amount_str") or ""
            out.append({
                "vod_id": vid,
                "vod_name": th.get("title") or "",
                "vod_pic": th.get("cover_url") or "",
                "vod_remarks": remark,
            })
        return out

    # -- 六接口 ------------------------------------------------------
    def homeContent(self, filter):
        result = {
            "class": [{"type_id": tid, "type_name": name}
                      for tid, name in CATS],
            "filters": {},
        }
        return result

    def homeVideoContent(self):
        try:
            resp = self._api_get(
                "/v1/theater/home_page?theater_class_id=1&class2_id=4"
                "&page_num=1&page_size=24")
            data = resp.get("data") or {}
            lst = self._parse_list(data.get("list"), "play_amount_str")
        except Exception:
            lst = []
        return {"list": lst}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = max(1, int(str(pg).strip()))
        except Exception:
            pg = 1
        # jar 原生无筛选：home_page 只认 theater_class_id/page_num/page_size。
        # 收到筛选字典只做防御式消化（类型判断 + try 兜底），不编造筛选键。
        try:
            if isinstance(filter, dict):
                for _k in list(filter.keys()):
                    pass
            if isinstance(extend, dict):
                for _k in list(extend.keys()):
                    pass
        except Exception:
            pass
        try:
            path = ("/v1/theater/home_page?theater_class_id=%s"
                    "&page_num=%d&page_size=%d"
                    % (urllib.parse.quote(str(tid), safe=""), pg, PAGE_SIZE))
            resp = self._api_get(path)
            data = resp.get("data") or {}
            lst = self._parse_list(data.get("list"), "theme")
        except Exception:
            lst = []
        result = {
            "list": lst,
            "page": pg,
            "pagecount": pg + 1,
            "limit": 90,
            "total": 9999,
        }
        return result

    def detailContent(self, ids):
        try:
            vid = str(ids[0]) if ids else ""
        except Exception:
            vid = ""
        vod = {
            "vod_id": vid,
            "vod_name": vid,
            "vod_pic": "",
            "vod_remarks": "",
            "vod_content": "",
            "vod_area": "",
            "vod_play_from": "无播放源",
            "vod_play_url": "",
        }
        if not vid:
            return {"list": [vod]}
        try:
            path = ("/v2/theater_parent/detail?theater_parent_id=%s"
                    % urllib.parse.quote(vid, safe=""))
            resp = self._api_get(path)
            data = resp.get("data") or {}
            if isinstance(data, dict) and data:
                vod["vod_name"] = data.get("title") or vid
                vod["vod_pic"] = data.get("cover_url") or ""
                vod["vod_remarks"] = data.get("filing") or ""
                vod["vod_content"] = data.get("introduction") or ""
                tags = data.get("desc_tags")
                if isinstance(tags, list) and tags:
                    vod["vod_area"] = str(tags[0])
                eps = []
                theaters = data.get("theaters")
                if isinstance(theaters, list) and theaters:
                    for th in theaters:
                        if not isinstance(th, dict):
                            continue
                        num = th.get("num")
                        num = "" if num is None else str(num)
                        url = th.get("son_video_url") or ""
                        if url:
                            eps.append("%s$%s" % (num, url))
                if eps:
                    vod["vod_play_from"] = "星芽"
                    vod["vod_play_url"] = "#".join(eps)
                else:
                    url = data.get("video_url") or ""
                    if url:
                        vod["vod_play_from"] = "星芽"
                        vod["vod_play_url"] = "1$%s" % url
        except Exception:
            pass
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        word = (key or "").strip()
        if not word:
            return {"list": []}
        try:
            body = json.dumps({"text": word}, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8")
            # jar 的 k/c 给 String body 默认挂 application/json（搜索本身不另设头，
            # 但不带 content-type 服务端会把 text 判空、报 VALIDATOR 400）
            headers = dict(self._headers())
            headers["content-type"] = "application/json; charset=utf-8"
            resp = self._json(self._http(SEARCH_URL, "POST", body, headers))
            data = resp.get("data") or {}
            theater = data.get("theater") or {}
            arr = theater.get("search_data") or []
            lst = []
            if isinstance(arr, list):
                for item in arr:
                    if not isinstance(item, dict):
                        continue
                    vid = item.get("id")
                    vid = "" if vid is None else str(vid)
                    if not vid or vid == "0":
                        continue
                    lst.append({
                        "vod_id": vid,
                        "vod_name": item.get("title") or "",
                        "vod_pic": item.get("cover_url") or "",
                        "vod_remarks": item.get("score_str") or "",
                    })
        except Exception:
            lst = []
        return {"list": lst}

    def playerContent(self, flag, id, vipFlags):
        url = (id or "").strip()
        if not url:
            return {"parse": 0, "playUrl": "", "url": "",
                    "header": json.dumps({})}
        header = json.dumps({"User-Agent": PLAY_UA}, ensure_ascii=False)
        return {"parse": 0, "playUrl": "", "url": url,
                "header": header}
