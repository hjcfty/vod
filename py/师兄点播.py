# -*- coding: utf-8 -*-
# 师兄点播（大师兄）py 源
# 由配置站「AppV7 | 大师兄」/ csp_WexAppV7Guard（ext.config=AppV7Dsx）等价移植：
# jar 内层逻辑为 AppV7 通用模板——先拉远程 api.txt 解出作者站点，取
# /wexfnwshinidie/appv7/crypto.php?action=config&key=AppV7Dsx 的应用配置
# （host/version/pk_id/sign_md5 等），请求体经同一 crypto.php 的 encrypt 加密后
# POST 到 host + /v7/logs，方法 nav/video_list/video_detail/search/
# secret_parse_api_url；播放走详情给的 parse_api/extra_parse_api 解析，
# 解析返回加密串时再经 crypto.php 的 parse_decrypt 还原。本地真实请求已测。
# 与 jar 版差异：jar 版同样依赖作者 crypto.php 做加解密（不是本地算法），
# py 版照此走同一通道，作者服务器挂了两边一起受影响；jar 版集 id 用
# core_params 加密串，py 版用 base64 JSON 自带解析参数。线路名统一加
# 「天扬」前缀（如天扬大师兄、天扬师兄、天扬TX）。
import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from base.spider import Spider

# 远程站点配置（jar 内置）：api.txt 内容 AES-128-CBC 加密，解密后首行是作者站点
_API_TXT = [
    "http://ossduo.baicanuc.cn/ossfiles/1768320816/api.txt",
    "https://9280.kstore.vip/api.txt",
    "http://upload.baicanuc.cn/ossfiles/1768320816/api.txt",
]
_REMOTE_AES_KEY = b"nifanbianyikeyia"
_REMOTE_AES_IV = b"keyijiangjiudian"
_SITE_SUFFIX = "/wexfnwshinidie"
_FALLBACK_SITE = "http://103.36.222.35:9595/"
_REMOTE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")
_APK_PREFIX = "/data/app/~~mLGfF_Nezy4R4TqUevJVlg==/"
_APK_SUFFIX = "-NlNuzFF6p4657CBJv-ue4Q==/base.apk"

# ---------------------------------------------------------------- AES（纯标准库）
_SD_SBOX_HEX = (
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
)
_SD_SBOX = bytes.fromhex(_SD_SBOX_HEX)
_SD_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_SD_SBOX):
    _SD_INV_SBOX[_v] = _i
_SD_INV_SBOX = bytes(_SD_INV_SBOX)
_SD_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]

def _SD_xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a

def _SD_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _SD_xtime(a)
        b >>= 1
    return r

def _SD_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]] for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SD_SBOX[b] for b in t]
            t[0] ^= _SD_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SD_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _SD_rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF

# T-table AES：纯 Python 查表实现，实测比逐字节 MixColumns 快约 20 倍。
# 表在导入时由 _SD_SBOX/_SD_INV_SBOX 生成一次；加解密结果与旧实现逐字节一致
#（FIPS-197 向量 + 60 组随机密钥交叉验证通过）。
_SD_TE = [[0] * 256 for _ in range(4)]
_SD_TD = [[0] * 256 for _ in range(4)]
for _x in range(256):
    _s = _SD_SBOX[_x]
    _te0 = _SD_mul(_s, 2) | (_s << 8) | (_s << 16) | (_SD_mul(_s, 3) << 24)
    _SD_TE[0][_x] = _te0 & 0xFFFFFFFF
    _SD_TE[1][_x] = _SD_rotl32(_te0, 8)
    _SD_TE[2][_x] = _SD_rotl32(_te0, 16)
    _SD_TE[3][_x] = _SD_rotl32(_te0, 24)
    _si = _SD_INV_SBOX[_x]
    _td0 = _SD_mul(_si, 14) | (_SD_mul(_si, 9) << 8) | (_SD_mul(_si, 13) << 16) | (_SD_mul(_si, 11) << 24)
    _SD_TD[0][_x] = _td0 & 0xFFFFFFFF
    _SD_TD[1][_x] = _SD_rotl32(_td0, 8)
    _SD_TD[2][_x] = _SD_rotl32(_td0, 16)
    _SD_TD[3][_x] = _SD_rotl32(_td0, 24)

def _SD_rk_words(w):
    """_SD_expand_key 的字节轮密钥 -> 每轮 4 个 32 位字（小端：行 0 在低字节）。"""
    return [[w[i + c][0] | (w[i + c][1] << 8) | (w[i + c][2] << 16) | (w[i + c][3] << 24)
        for c in range(4)] for i in range(0, len(w), 4)]

def _SD_inv_mix_word(x):
    b = [(x >> (8 * i)) & 0xFF for i in range(4)]
    o = [0] * 4
    o[0] = _SD_mul(b[0], 14) ^ _SD_mul(b[1], 11) ^ _SD_mul(b[2], 13) ^ _SD_mul(b[3], 9)
    o[1] = _SD_mul(b[0], 9) ^ _SD_mul(b[1], 14) ^ _SD_mul(b[2], 11) ^ _SD_mul(b[3], 13)
    o[2] = _SD_mul(b[0], 13) ^ _SD_mul(b[1], 9) ^ _SD_mul(b[2], 14) ^ _SD_mul(b[3], 11)
    o[3] = _SD_mul(b[0], 11) ^ _SD_mul(b[1], 13) ^ _SD_mul(b[2], 9) ^ _SD_mul(b[3], 14)
    return o[0] | (o[1] << 8) | (o[2] << 16) | (o[3] << 24)

def _SD_rk_words_inv(w, nr):
    """等效逆密码轮密钥：中间轮密钥先过 InvMixColumns。"""
    rk = _SD_rk_words(w)
    inv = [list(r) for r in rk]
    for rnd in range(1, nr):
        inv[rnd] = [_SD_inv_mix_word(x) for x in rk[rnd]]
    return inv

def _SD_encrypt_block(block, rk, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk[0][c] for c in range(4)]
    for rnd in range(1, nr):
        r = rk[rnd]
        s = [
            _SD_TE[0][s[0] & 0xFF] ^ _SD_TE[1][(s[1] >> 8) & 0xFF] ^ _SD_TE[2][(s[2] >> 16) & 0xFF] ^ _SD_TE[3][(s[3] >> 24) & 0xFF]
            ^ r[0],
            _SD_TE[0][s[1] & 0xFF] ^ _SD_TE[1][(s[2] >> 8) & 0xFF] ^ _SD_TE[2][(s[3] >> 16) & 0xFF] ^ _SD_TE[3][(s[0] >> 24) & 0xFF]
            ^ r[1],
            _SD_TE[0][s[2] & 0xFF] ^ _SD_TE[1][(s[3] >> 8) & 0xFF] ^ _SD_TE[2][(s[0] >> 16) & 0xFF] ^ _SD_TE[3][(s[1] >> 24) & 0xFF]
            ^ r[2],
            _SD_TE[0][s[3] & 0xFF] ^ _SD_TE[1][(s[0] >> 8) & 0xFF] ^ _SD_TE[2][(s[1] >> 16) & 0xFF] ^ _SD_TE[3][(s[2] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk[nr]
    st = [[_SD_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][row:] + st[row][:row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _SD_decrypt_block(block, rk_inv, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk_inv[nr][c] for c in range(4)]
    for rnd in range(nr - 1, 0, -1):
        r = rk_inv[rnd]
        s = [
            _SD_TD[0][s[0] & 0xFF] ^ _SD_TD[1][(s[3] >> 8) & 0xFF] ^ _SD_TD[2][(s[2] >> 16) & 0xFF] ^ _SD_TD[3][(s[1] >> 24) & 0xFF]
            ^ r[0],
            _SD_TD[0][s[1] & 0xFF] ^ _SD_TD[1][(s[0] >> 8) & 0xFF] ^ _SD_TD[2][(s[3] >> 16) & 0xFF] ^ _SD_TD[3][(s[2] >> 24) & 0xFF]
            ^ r[1],
            _SD_TD[0][s[2] & 0xFF] ^ _SD_TD[1][(s[1] >> 8) & 0xFF] ^ _SD_TD[2][(s[0] >> 16) & 0xFF] ^ _SD_TD[3][(s[3] >> 24) & 0xFF]
            ^ r[2],
            _SD_TD[0][s[3] & 0xFF] ^ _SD_TD[1][(s[2] >> 8) & 0xFF] ^ _SD_TD[2][(s[1] >> 16) & 0xFF] ^ _SD_TD[3][(s[0] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk_inv[0]
    st = [[_SD_INV_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][-row:] + st[row][:-row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _SD_pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n

def _SD_pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if n < 1 or n > 16 or len(data) < n:
        return data
    return data[:-n]

def _SD_aes_encrypt(raw, key, iv):
    w, nr = _SD_expand_key(key)
    rk = _SD_rk_words(w)
    data = _SD_pkcs7_pad(raw)
    out = b''
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
        prev = _SD_encrypt_block(blk, rk, nr)
        out += prev
    return out

def _SD_aes_decrypt(raw, key, iv):
    w, nr = _SD_expand_key(key)
    rk_inv = _SD_rk_words_inv(w, nr)
    out = b''
    prev = iv
    for i in range(0, len(raw) - len(raw) % 16, 16):
        blk = raw[i:i + 16]
        dec = _SD_decrypt_block(blk, rk_inv, nr)
        out += bytes(x ^ y for x, y in zip(dec, prev))
        prev = blk
    return _SD_pkcs7_unpad(out)




def _clean_html(s):
    return re.sub(r"<[^>]*>", "", str(s or "")).strip()


class Spider(Spider):
    def __init__(self):
        self.config_key = "AppV7Dsx"
        self.crypto_url = ""
        self._cfg = None
        self._crypto = ""

    def getName(self):
        return "师兄点播"

    def init(self, extend=""):
        # extend 可选：JSON 字符串，认配置里 ext 的 config / crypto 字段
        try:
            if extend:
                cfg = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(cfg, dict):
                    if cfg.get("config"):
                        self.config_key = str(cfg["config"])
                    if cfg.get("crypto"):
                        self.crypto_url = str(cfg["crypto"])
        except Exception:
            pass

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return ".m3u8" in u or u.endswith(".mp4") or ".mp4?" in u

    # ---------- 基础请求（瞬时超时自动重试一次） ----------
    @staticmethod
    def _http(url, data=None, headers=None, timeout=25):
        last = None
        for _ in range(2):
            try:
                req = urllib.request.Request(
                    url, data=data, headers=headers or {},
                    method="POST" if data is not None else "GET")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.read().decode("utf-8", "replace")
            except Exception as e:
                last = e
        raise last

    # ---------- 作者站点与应用配置 ----------
    def _site_url(self):
        for url in _API_TXT:
            try:
                text = self._http(url, headers={"User-Agent": _REMOTE_UA,
                                                "Accept": "application/json,text/plain,*/*"},
                                  timeout=15).strip()
                if text.startswith("http"):
                    return text.splitlines()[0].strip()
                plain = _SD_aes_decrypt(base64.b64decode(text),
                                        _REMOTE_AES_KEY, _REMOTE_AES_IV)
                site = plain.decode("utf-8", "replace").strip().splitlines()[0].strip()
                if site.startswith("http"):
                    return site
            except Exception:
                continue
        return _FALLBACK_SITE

    def _crypto_base(self):
        if self.crypto_url:
            return self.crypto_url
        if not self._crypto:
            site = self._site_url().rstrip("/")
            self._crypto = site + _SITE_SUFFIX + "/appv7/crypto.php"
        return self._crypto

    def _config(self):
        if self._cfg and self._cfg.get("host"):
            return self._cfg
        url = self._crypto_base() + "?action=config&key=" + urllib.parse.quote(self.config_key)
        text = self._http(url, headers={"User-Agent": "okhttp/4.12.0",
                                        "Accept": "application/json,*/*"})
        doc = json.loads(text)
        cfg = doc.get("data") if isinstance(doc, dict) else None
        if not isinstance(cfg, dict) or not cfg.get("host"):
            raise RuntimeError("AppV7 config not found: " + self.config_key)
        self._cfg = cfg
        return cfg

    def _crypto_call(self, action, obj):
        url = self._crypto_base() + "?action=" + action
        text = self._http(url, data=json.dumps(obj).encode("utf-8"),
                          headers={"Content-Type": "application/json",
                                   "User-Agent": "okhttp/4.12.0",
                                   "Accept": "application/json"})
        doc = json.loads(text)
        if isinstance(doc, dict) and isinstance(doc.get("data"), dict):
            return doc["data"]
        return doc if isinstance(doc, dict) else {}

    # ---------- AppV7 接口 ----------
    def _call(self, method, data):
        cfg = self._config()
        raw = json.dumps({"method": method, "data": data,
                          "csrf": int(time.time() * 1000)}, ensure_ascii=False)
        enc = self._crypto_call("encrypt", {"key": self.config_key, "raw": raw})
        body = str(enc.get("body") or enc.get("raw") or "")
        if not body:
            raise RuntimeError("AppV7 encrypt empty")
        headers = {
            "Content-Type": "text/plain; charset=utf-8",
            "User-Agent": str(cfg.get("user_agent") or "Dart/3.11 (dart:io)"),
            "version": str(cfg.get("version") or ""),
            "version-number": str(cfg.get("version_number") or ""),
            "pk-id": str(cfg.get("pk_id") or ""),
            "build-time": str(cfg.get("build_time") or ""),
            "platform": str(cfg.get("platform") or "android"),
            "platform-version": str(cfg.get("platform_version") or ""),
        }
        text = self._http(str(cfg["host"]).rstrip("/") + "/v7/logs",
                          data=body.encode("utf-8"), headers=headers)
        text = text.strip()
        if text.startswith("{"):
            return json.loads(text)
        dec = self._crypto_call("decrypt", {"key": self.config_key, "raw": text})
        plain = str(dec.get("raw") or dec.get("body") or dec.get("text") or "")
        return json.loads(plain)

    @staticmethod
    def _vod_list(rows):
        out = []
        for it in rows or []:
            if not isinstance(it, dict):
                continue
            vid = str(it.get("vod_id") or it.get("id") or "").strip()
            name = str(it.get("vod_name") or "").strip()
            if not vid or not name:
                continue
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": str(it.get("vod_pic") or ""),
                "vod_remarks": str(it.get("vod_remarks") or ""),
                "vod_year": str(it.get("vod_year") or ""),
            })
        return out

    # ---------- 壳子接口 ----------
    def homeContent(self, filter):
        classes = []
        filters = {}
        try:
            data = self._call("nav", {})
            for c in data.get("data") or []:
                cid = str(c.get("type_id") or "").strip()
                name = str(c.get("type_name") or "").strip()
                if not cid or not name:
                    continue
                classes.append({"type_id": cid, "type_name": name})
                ext = c.get("type_extend") or {}
                rows = []
                for key, label in (("class", "类型"), ("area", "地区"),
                                   ("lang", "语言"), ("year", "年份")):
                    vals = []
                    for v in str(ext.get(key) or "").split(","):
                        v = v.strip()
                        if v and v != "全部" and v not in [x["v"] for x in vals]:
                            vals.append({"n": v, "v": v})
                    if vals:
                        rows.append({"key": key, "name": label, "value": vals})
                rows.append({"key": "order", "name": "排序",
                             "value": [{"n": v, "v": v} for v in ("最新", "最热", "评分")]})
                filters[cid] = rows
        except Exception:
            pass
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            home = self.homeContent(False)
            if home["class"]:
                return self.categoryContent(home["class"][0]["type_id"], "1", False, {})
        except Exception:
            pass
        return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        f = ext
        if isinstance(f, str):
            try:
                f = json.loads(f)
            except Exception:
                f = {}
        if not isinstance(f, dict):
            f = {}
        vods, pagecount, total = [], pg, 0
        try:
            data = self._call("video_list", {
                "pg": pg,
                "tid": int(tid) if str(tid or "").isdigit() else str(tid or ""),
                "class": str(f.get("class") or ""),
                "area": str(f.get("area") or ""),
                "lang": str(f.get("lang") or ""),
                "year": str(f.get("year") or ""),
                "order": str(f.get("order") or "最新"),
            })
            vods = self._vod_list(data.get("data"))
            pagecount = int(data.get("pagecount") or pg)
            total = int(data.get("total") or 0)
        except Exception:
            pass
        return {"list": vods, "page": pg, "pagecount": pagecount,
                "limit": 21, "total": total}

    def detailContent(self, ids):
        out = []
        for vid in ids or []:
            vid = str(vid or "").strip()
            if not vid:
                continue
            try:
                cfg = self._config()
                data = self._call("video_detail", {
                    "id": int(vid) if vid.isdigit() else vid,
                    "sign_md5": str(cfg.get("sign_md5") or ""),
                    "apk_path": _APK_PREFIX + str(cfg.get("pk_id") or "") + _APK_SUFFIX,
                    "apk_length": cfg.get("apk_length") or 0,
                })
                info = ((data.get("data") or {}).get("vod_info") or {})
                if not info:
                    continue
                froms, urls, seen = [], [], set()
                for pl in info.get("vod_url_with_player") or []:
                    if not isinstance(pl, dict):
                        continue
                    eps = []
                    for item in str(pl.get("url") or "").split("#"):
                        if "$" not in item:
                            continue
                        title, raw = item.split("$", 1)
                        title = title.strip().replace("$", " ").replace("#", " ") or "正片"
                        raw = raw.strip()
                        if not raw:
                            continue
                        payload = {
                            "u": raw,
                            "c": str(pl.get("code") or ""),
                            "pa": str(pl.get("parse_api") or ""),
                            "epa": str(pl.get("extra_parse_api") or ""),
                            "h": str(pl.get("headers") or ""),
                            "ps": bool(pl.get("parse_secret")),
                        }
                        eid = "sx1:" + base64.urlsafe_b64encode(
                            json.dumps(payload, ensure_ascii=False).encode("utf-8")
                        ).decode("ascii").rstrip("=")
                        eps.append("%s$%s" % (title, eid))
                    if not eps:
                        continue
                    name = "天扬" + str(pl.get("name") or pl.get("code") or "师兄").strip()
                    if name in seen:
                        name = name + str(pl.get("code") or len(froms) + 1)
                    seen.add(name)
                    froms.append(name)
                    urls.append("#".join(eps))
                out.append({
                    "vod_id": vid,
                    "vod_name": str(info.get("vod_name") or ""),
                    "vod_pic": str(info.get("vod_pic") or ""),
                    "vod_year": str(info.get("vod_year") or ""),
                    "vod_area": str(info.get("vod_area") or ""),
                    "vod_remarks": str(info.get("vod_remarks") or ""),
                    "type_name": str(info.get("vod_class") or ""),
                    "vod_actor": str(info.get("vod_actor") or ""),
                    "vod_director": str(info.get("vod_director") or ""),
                    "vod_content": _clean_html(info.get("vod_content") or info.get("vod_blurb") or ""),
                    "vod_play_from": "$$$".join(froms),
                    "vod_play_url": "$$$".join(urls),
                })
            except Exception:
                continue
        return {"list": out}

    def searchContent(self, key, quick, pg="1"):
        key = str(key or "").strip()
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        if not key:
            return {"list": [], "page": pg, "pagecount": pg, "limit": 21, "total": 0}
        vods, pagecount = [], pg
        try:
            data = self._call("search", {"pg": pg, "text": key})
            vods = self._vod_list(data.get("data"))
            pagecount = int(data.get("pagecount") or pg)
        except Exception:
            pass
        return {"list": vods, "page": pg, "pagecount": pagecount,
                "limit": 21, "total": 0}

    # ---------- 播放取链 ----------
    def _parse_once(self, api, raw):
        text = self._http(api + urllib.parse.quote(raw, safe=""),
                          headers={"User-Agent": "Dart/3.11 (dart:io)"}).strip()
        if not text:
            return ""
        if not text.startswith("{"):
            dec = self._crypto_call("parse_decrypt",
                                    {"key": self.config_key, "raw": text})
            text = str(dec.get("text") or dec.get("raw") or "").strip()
        if text.startswith("{"):
            doc = json.loads(text)
            url = str(doc.get("url") or "").strip()
            if url.startswith("http"):
                return url
            return ""
        return text if text.startswith("http") else ""

    def playerContent(self, flag, id, vipFlags):
        raw_id = str(id or "")
        payload = {}
        if raw_id.startswith("sx1:"):
            try:
                s = raw_id[4:]
                s += "=" * (-len(s) % 4)
                payload = json.loads(base64.urlsafe_b64decode(s).decode("utf-8"))
            except Exception:
                payload = {}
        raw = str(payload.get("u") or raw_id)
        header = {"User-Agent": "Dart/3.11 (dart:io)"}
        for line in str(payload.get("h") or "").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip():
                    header[k.strip()] = v.strip()
        apis = []
        if payload.get("pa"):
            apis.append(str(payload["pa"]))
        for line in str(payload.get("epa") or "").splitlines():
            if line.strip():
                apis.append(line.strip())
        # 先走线路自带解析（直链也可能要解析去广告/加速），再退秘密解析与直链
        for api in apis:
            try:
                url = self._parse_once(api, raw)
                if url:
                    return {"parse": 0, "playUrl": "", "url": url,
                            "header": json.dumps(header, ensure_ascii=False)}
            except Exception:
                continue
        try:
            sec = self._call("secret_parse_api_url", {
                "token": "", "url": raw,
                "player_code": str(payload.get("c") or "")})
            surl = str(sec.get("data") or "").strip()
            if surl.startswith("http") and surl != raw:
                for api in apis:
                    try:
                        url = self._parse_once(api, surl)
                        if url:
                            return {"parse": 0, "playUrl": "", "url": url,
                                    "header": json.dumps(header, ensure_ascii=False)}
                    except Exception:
                        continue
                raw = surl
        except Exception:
            pass
        if raw.startswith("http"):
            if self.isVideoFormat(raw):
                return {"parse": 0, "playUrl": "", "url": raw,
                        "header": json.dumps(header, ensure_ascii=False)}
            return {"parse": 1, "playUrl": "", "url": raw,
                    "header": json.dumps(header, ensure_ascii=False)}
        return {"parse": 0, "playUrl": "", "url": "", "header": "{}"}

    def destroy(self):
        pass
