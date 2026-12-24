# -*- coding: utf-8 -*-
# 闪电秒播（悦悦|秒播）py 源
# 由配置站 WexAiYueYue / csp_WexAiYueYueGuard（无 ext、无 jar 字段、靠顶层 spider jar）
# 等价移植：接口、签名、AES 解密、选集与播放取链均按同源实现复刻，本地真实请求已测。
# 与 jar 版差异：jar 版播放走本地 proxy 给 m3u8 逐段加 wsSecret 签名；py 版优先用
# 接口返回的 out_vod_url + ck 直链（实测 200 且分片可拉），无 out 时退 m3u8_json
# 备用线路，再退 vod_url + ck。线路名固定「闪电秒播」。
import base64
import hashlib
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from base.spider import Spider

_HOST = "https://u.yyxdmn.com/api"
_AES_KEY = b"aZ9$kU5%qI7=yC2=zH2#gM0@pX7^wF3a"
_AES_IV = b"hY2&tN3]kF7,dL7="
_SIGN_SALT = "zD9[bM4~sF4~uY2)"
_UA_INIT = ("Mozilla/5.0 (Linux; Android 11; M2012K10C Build/RP1A.200720.011; wv) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
            "Chrome/116.0.0.0 Mobile Safari/537.36")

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


def _md5(s):
    return hashlib.md5(str(s).encode("utf-8")).hexdigest()


def _make_badci():
    t = int(time.time() * 1000)
    n = t % 1000 * 1000
    s = random.randint(100000000, 2147483647)
    c = random.randint(7000, 14999)
    l = n + c
    return _md5("10-%d-%d-%d-%d-%d-%d-%d" % (s, t // 1000, n, t // 1000, l, t // 1000, l + c))


def _clean_html(s):
    return re.sub(r"<[^>]*>", "", str(s or "")).strip()


class Spider(Spider):
    def __init__(self):
        self.token = ""
        self.app_id = "dieyingshipin"
        self.channel_code = "dysp_sp01"
        self.badci = ""
        self.device_id = hashlib.sha256(b"wexfnw-yueyue-device").hexdigest()[:22]
        self._inited = False

    def getName(self):
        return "闪电秒播"

    def init(self, extend=""):
        # extend 可选：JSON 字符串，可覆盖 host/deviceId（配置里闪电站无 ext，默认即可）
        try:
            if extend:
                cfg = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(cfg, dict):
                    if cfg.get("url"):
                        globals()["_HOST"] = str(cfg["url"]).rstrip("/")
                    if cfg.get("deviceId"):
                        self.device_id = str(cfg["deviceId"])
        except Exception:
            pass
        try:
            self._ensure_init()
        except Exception:
            pass

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return ".m3u8" in u or u.endswith(".mp4") or ".mp4?" in u

    # ---------- 接口层 ----------
    def _headers(self):
        t = str(int(time.time() * 1000))
        return {
            "User-Agent": "okhttp/4.12.0",
            "sys_platform": "2",
            "device_id": self.device_id,
            "sysrelease": "11",
            "sign": _md5(_SIGN_SALT + self.device_id + t).upper(),
            "cur_time": t,
            "channel_code": self.channel_code,
            "mobmodel": "M2012K10C",
            "version": "50000",
            "token": self.token,
            "log-header": "I am the log request header.",
            "mob_mfr": "xiaomi",
            "package_name": "com.pathrecall.gj",
            "app_id": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
        }

    def _post(self, path, data):
        if isinstance(data, dict):
            body = urllib.parse.urlencode(
                {k: "" if v is None else str(v) for k, v in data.items()}).encode("utf-8")
        else:
            body = str(data or "").encode("utf-8")
        req = urllib.request.Request(_HOST + path, data=body, headers=self._headers(), method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8", "replace")
        raw = base64.b64decode(text)
        plain = _SD_aes_decrypt(raw, _AES_KEY, _AES_IV).decode("utf-8", "replace")
        return json.loads(plain)

    def _ensure_init(self):
        if self._inited and self.token and self.badci:
            return
        try:
            data = self._post("/new_public/init_v2",
                              {"invited_by": "", "ua": _UA_INIT, "is_install": "0"})
            ui = ((data.get("result") or {}).get("user_info") or {})
            self.token = str(ui.get("token") or self.token or "")
            self.app_id = str(ui.get("app_id") or self.app_id)
            self.channel_code = str(ui.get("channel_code") or self.channel_code)
        except Exception:
            pass
        if not self.badci:
            self.badci = _make_badci()
        self._inited = True

    def _api(self, path, data):
        self._ensure_init()
        return self._post(path, data)

    @staticmethod
    def _vod_list(result):
        out = []
        for it in result or []:
            if not isinstance(it, dict):
                continue
            vid = str(it.get("id") or "").strip()
            name = str(it.get("vod_name") or "").strip()
            if not vid or not name:
                continue
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": str(it.get("vod_pic") or ""),
                "vod_remarks": str(it.get("remarks") or it.get("collection_new_title") or ""),
                "vod_year": str(it.get("vod_year") or ""),
            })
        return out

    # ---------- 壳子接口 ----------
    def homeContent(self, filter):
        classes = []
        filters = {}
        try:
            data = self._api("/new_type/list_v2", "")
            for c in data.get("result") or []:
                cid = str(c.get("id") or "").strip()
                name = str(c.get("name") or "").strip()
                if not cid or not name:
                    continue
                classes.append({"type_id": cid, "type_name": name})
                rows = []
                for msg in c.get("msg") or []:
                    mname = str(msg.get("name") or "")
                    keymap = {"type": ("class", "类型"), "area": ("area", "地区"),
                              "year": ("year", "年份"), "sort": ("sort", "排序")}
                    if mname not in keymap:
                        continue
                    vals = []
                    for v in msg.get("data") or []:
                        v = str(v or "").strip()
                        if v and v not in ("全部", "排序"):
                            vals.append({"n": v, "v": v})
                    if vals:
                        k, label = keymap[mname]
                        rows.append({"key": k, "name": label, "value": vals})
                if rows:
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
        try:
            data = self._api("/new_search/screen_v2", {
                "area": str(f.get("area") or ""),
                "sort": str(f.get("sort") or ""),
                "type": str(f.get("class") or f.get("type") or ""),
                "year": str(f.get("year") or ""),
                "pn": str(pg),
                "type_id": str(tid or ""),
            })
            vods = self._vod_list(data.get("result"))
        except Exception:
            vods = []
        return {"list": vods, "page": pg,
                "pagecount": pg + 1 if vods else pg,
                "limit": 20, "total": 0}

    def detailContent(self, ids):
        out = []
        for vid in ids or []:
            vid = str(vid or "").strip()
            if not vid:
                continue
            try:
                data = self._api("/new_video/result_v2", {
                    "sig": "", "nc_token": "", "code": "", "phone": "",
                    "session_id": "", "vod_id": vid})
                s = data.get("result") or {}
                if not s:
                    continue
                eps = []
                for ep in s.get("vod_collection") or []:
                    title = str(ep.get("title") or "").strip()
                    eid = str(ep.get("id") or "").strip()
                    if not title or not eid:
                        continue
                    title = title.replace("$", " ").replace("#", " ")
                    eps.append("%s$%s|||%s|||%s|||%s" % (
                        title, eid, ep.get("vod_token") or "",
                        ep.get("cur_time") or "", vid))
                out.append({
                    "vod_id": vid,
                    "vod_name": str(s.get("vod_name") or ""),
                    "vod_pic": str(s.get("vod_pic") or ""),
                    "vod_year": str(s.get("vod_year") or ""),
                    "vod_area": str(s.get("vod_area") or ""),
                    "vod_remarks": str(s.get("remarks") or ""),
                    "type_name": str(s.get("vod_tag") or ""),
                    "vod_actor": str(s.get("vod_actor") or ""),
                    "vod_director": str(s.get("vod_director") or ""),
                    "vod_content": _clean_html(s.get("vod_blurb") or ""),
                    "vod_play_from": "天扬闪电秒播",
                    "vod_play_url": "#".join(eps),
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
            return {"list": [], "page": pg, "pagecount": pg, "limit": 20, "total": 0}
        try:
            data = self._api("/new_search/result_v2", {"kw": key, "pn": str(pg)})
            vods = self._vod_list(data.get("result"))
        except Exception:
            vods = []
        return {"list": vods, "page": pg,
                "pagecount": pg + 1 if vods else pg,
                "limit": 20, "total": 0}

    def playerContent(self, flag, id, vipFlags):
        parts = str(id or "").split("|||")
        if len(parts) < 4:
            return {"parse": 0, "playUrl": "", "url": "", "header": "{}"}
        try:
            data = self._api("/new_video/collection_v2", {
                "sig": "", "nc_token": "", "code": "", "phone": "",
                "session_id": "", "vod_id": parts[3],
                "collection_id": parts[0], "vod_token": parts[1],
                "cur_time": parts[2]})
            r = data.get("result") or {}
            ck = str(r.get("ck") or "").strip()
            ck_qs = ""
            if ck:
                try:
                    ck_qs = base64.b64decode(ck).decode("utf-8", "replace").strip()
                except Exception:
                    ck_qs = ""
            url = ""
            out_url = str(r.get("out_vod_url") or "").strip()
            vod_url = str(r.get("vod_url") or "").strip()
            if out_url and ck_qs:
                url = out_url + ("&" if "?" in out_url else "?") + ck_qs
            if not url:
                try:
                    mj = json.loads(r.get("m3u8_json") or "[]")
                    if mj and isinstance(mj, list) and mj[0].get("url"):
                        url = str(mj[0]["url"])
                except Exception:
                    pass
            if not url and vod_url:
                url = vod_url + (("?" + ck_qs) if ck_qs and "?" not in vod_url else "")
            header = {"User-Agent": "Mozi", "Accept": "*/*",
                      "Badci": self.badci or _make_badci()}
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": json.dumps(header, ensure_ascii=False)}
        except Exception:
            return {"parse": 0, "playUrl": "", "url": "", "header": "{}"}

    def destroy(self):
        pass
