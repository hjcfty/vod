# -*- coding: utf-8 -*-
# 韩圈 py 源
# 来源：潇洒 jar（___0_a2nz.jar）里的 csp_Hxq（com/github/catvod/spider/Hxq），
# 韩剧 TV（HanjuTV 6.9，com.babycloud.hanju）官方 App 的站源。
# API 域名 https://hxqapi.hiyun.tv；鉴权为设备 JSON 的 AES-CBC 签名（sign/uk/said），
# 部分回包 data 字段 AES 加密；播放经 rslvV4 + AES 解密取 m3u8 直链，
# 再包进自有 py 本地代理（?do=py&type=hls&siteKey=&url=编码）才播得动：
# localProxy 拉 m3u8 给分片补签名查询串（Java Hxq.U 同款）；不能用 Java 的
# do=hxq，那是 jar 蜘蛛处理器，py 单独装没人处理。取不到基址回直接地址。
# 5 分类：排行榜/韩剧/综艺/电影/明星；筛选：榜单 rid、类型（仅全部）、排序、年份、明星模式。
# 详见 ~/workspace/lx_build/xiaosa_hanquan/NOTE.md。
import base64
import hashlib
import json
import random
import re
import string
import time
import urllib.error
import urllib.parse
import urllib.request

from base.spider import Spider


# ---------------------------------------------------------------- 常量
_HX_HOST = "https://hxqapi.hiyun.tv"
_HX_IMG = "https://voldn-ser01.51touxiang.com"
_HX_UA = "HanjuTV/6.9 (25128PNA1C; Android 17; Scale/2.00)"
_HX_VERSION = "6.9"
_HX_VC = "a_8350"
_HX_CH = "qq"
_HX_PKG = "com.babycloud.hanju"
_HX_MD = "25128PNA1C"
_HX_MAKER = "Xiaomi"
_HX_OSV = "17"
_HX_REFER = "rSwCIIUMYCiHZXIVfgxlxylE9eGqfmwMg5V8mRSBB55vN8P3bNpXkUrv9MFhYOvm"
_HX_KEY_J = b"f349wghhe784tqwh"
_HX_KEY_K = b"d3w8hf94fidk38lk"
_HX_KEY_L = "34F9Q53w/HJW8E6Q"
_HX_KEY_O = b"e2320a0c5c7320a9"
_HX_KEY_P = b"cf99167f1f087475"
_HX_SIGN_SALT = "2E159Q/Z8979WckQ"
_HX_PLAY_UA = "tdc.8350"
_HX_CARRIERS = ["npHKizhZnQPBj4i_b07o", "MexJZ4EcjqR8Yn1uw_i3", "PIeNuuJuDVVutWUwycHi"]
_HX_SURNAMES = "金李朴崔郑姜赵尹张申黄安宋柳车全高许洪文河白权元徐蔡成罗裴朱"
_HX_CATS = [("rank", "排行榜"), ("1", "韩剧"), ("2", "综艺"), ("3", "电影"), ("star", "明星")]
_HX_YEARS = [("全部", "-1"), ("2027", "2027"), ("2026", "2026"), ("2025", "2025"),
             ("2024", "2024"), ("2023", "2023"), ("2022", "2022"), ("2021", "2021"),
             ("2020", "2020"), ("2015-2019", "2015-2019"), ("更早", "1-2014")]
_HX_SORTS = [("最新", "new"), ("最热", "hot"), ("好评", "score")]
_HX_TIMEOUT = 15
# ---------------------------------------------------------------- AES（纯标准库）
_HX_SBOX_HEX = (
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
)
_HX_SBOX = bytes.fromhex(_HX_SBOX_HEX)
_HX_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_HX_SBOX):
    _HX_INV_SBOX[_v] = _i
_HX_INV_SBOX = bytes(_HX_INV_SBOX)
_HX_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]

def _HX_xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a

def _HX_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _HX_xtime(a)
        b >>= 1
    return r

def _HX_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]] for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_HX_SBOX[b] for b in t]
            t[0] ^= _HX_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_HX_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _HX_rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF

# T-table AES：纯 Python 查表实现，实测比逐字节 MixColumns 快约 20 倍。
# 表在导入时由 _HX_SBOX/_HX_INV_SBOX 生成一次；加解密结果与旧实现逐字节一致
#（FIPS-197 向量 + 60 组随机密钥交叉验证通过）。
_HX_TE = [[0] * 256 for _ in range(4)]
_HX_TD = [[0] * 256 for _ in range(4)]
for _x in range(256):
    _s = _HX_SBOX[_x]
    _te0 = _HX_mul(_s, 2) | (_s << 8) | (_s << 16) | (_HX_mul(_s, 3) << 24)
    _HX_TE[0][_x] = _te0 & 0xFFFFFFFF
    _HX_TE[1][_x] = _HX_rotl32(_te0, 8)
    _HX_TE[2][_x] = _HX_rotl32(_te0, 16)
    _HX_TE[3][_x] = _HX_rotl32(_te0, 24)
    _si = _HX_INV_SBOX[_x]
    _td0 = _HX_mul(_si, 14) | (_HX_mul(_si, 9) << 8) | (_HX_mul(_si, 13) << 16) | (_HX_mul(_si, 11) << 24)
    _HX_TD[0][_x] = _td0 & 0xFFFFFFFF
    _HX_TD[1][_x] = _HX_rotl32(_td0, 8)
    _HX_TD[2][_x] = _HX_rotl32(_td0, 16)
    _HX_TD[3][_x] = _HX_rotl32(_td0, 24)

def _HX_rk_words(w):
    """_HX_expand_key 的字节轮密钥 -> 每轮 4 个 32 位字（小端：行 0 在低字节）。"""
    return [[w[i + c][0] | (w[i + c][1] << 8) | (w[i + c][2] << 16) | (w[i + c][3] << 24)
        for c in range(4)] for i in range(0, len(w), 4)]

def _HX_inv_mix_word(x):
    b = [(x >> (8 * i)) & 0xFF for i in range(4)]
    o = [0] * 4
    o[0] = _HX_mul(b[0], 14) ^ _HX_mul(b[1], 11) ^ _HX_mul(b[2], 13) ^ _HX_mul(b[3], 9)
    o[1] = _HX_mul(b[0], 9) ^ _HX_mul(b[1], 14) ^ _HX_mul(b[2], 11) ^ _HX_mul(b[3], 13)
    o[2] = _HX_mul(b[0], 13) ^ _HX_mul(b[1], 9) ^ _HX_mul(b[2], 14) ^ _HX_mul(b[3], 11)
    o[3] = _HX_mul(b[0], 11) ^ _HX_mul(b[1], 13) ^ _HX_mul(b[2], 9) ^ _HX_mul(b[3], 14)
    return o[0] | (o[1] << 8) | (o[2] << 16) | (o[3] << 24)

def _HX_rk_words_inv(w, nr):
    """等效逆密码轮密钥：中间轮密钥先过 InvMixColumns。"""
    rk = _HX_rk_words(w)
    inv = [list(r) for r in rk]
    for rnd in range(1, nr):
        inv[rnd] = [_HX_inv_mix_word(x) for x in rk[rnd]]
    return inv

def _HX_encrypt_block(block, rk, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk[0][c] for c in range(4)]
    for rnd in range(1, nr):
        r = rk[rnd]
        s = [
            _HX_TE[0][s[0] & 0xFF] ^ _HX_TE[1][(s[1] >> 8) & 0xFF] ^ _HX_TE[2][(s[2] >> 16) & 0xFF] ^ _HX_TE[3][(s[3] >> 24) & 0xFF]
            ^ r[0],
            _HX_TE[0][s[1] & 0xFF] ^ _HX_TE[1][(s[2] >> 8) & 0xFF] ^ _HX_TE[2][(s[3] >> 16) & 0xFF] ^ _HX_TE[3][(s[0] >> 24) & 0xFF]
            ^ r[1],
            _HX_TE[0][s[2] & 0xFF] ^ _HX_TE[1][(s[3] >> 8) & 0xFF] ^ _HX_TE[2][(s[0] >> 16) & 0xFF] ^ _HX_TE[3][(s[1] >> 24) & 0xFF]
            ^ r[2],
            _HX_TE[0][s[3] & 0xFF] ^ _HX_TE[1][(s[0] >> 8) & 0xFF] ^ _HX_TE[2][(s[1] >> 16) & 0xFF] ^ _HX_TE[3][(s[2] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk[nr]
    st = [[_HX_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][row:] + st[row][:row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _HX_decrypt_block(block, rk_inv, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk_inv[nr][c] for c in range(4)]
    for rnd in range(nr - 1, 0, -1):
        r = rk_inv[rnd]
        s = [
            _HX_TD[0][s[0] & 0xFF] ^ _HX_TD[1][(s[3] >> 8) & 0xFF] ^ _HX_TD[2][(s[2] >> 16) & 0xFF] ^ _HX_TD[3][(s[1] >> 24) & 0xFF]
            ^ r[0],
            _HX_TD[0][s[1] & 0xFF] ^ _HX_TD[1][(s[0] >> 8) & 0xFF] ^ _HX_TD[2][(s[3] >> 16) & 0xFF] ^ _HX_TD[3][(s[2] >> 24) & 0xFF]
            ^ r[1],
            _HX_TD[0][s[2] & 0xFF] ^ _HX_TD[1][(s[1] >> 8) & 0xFF] ^ _HX_TD[2][(s[0] >> 16) & 0xFF] ^ _HX_TD[3][(s[3] >> 24) & 0xFF]
            ^ r[2],
            _HX_TD[0][s[3] & 0xFF] ^ _HX_TD[1][(s[2] >> 8) & 0xFF] ^ _HX_TD[2][(s[1] >> 16) & 0xFF] ^ _HX_TD[3][(s[0] >> 24) & 0xFF]
            ^ r[3],
        ]
    r = rk_inv[0]
    st = [[_HX_INV_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][-row:] + st[row][:-row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))

def _HX_pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n

def _HX_pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if n < 1 or n > 16 or len(data) < n:
        return data
    return data[:-n]

def _HX_aes_encrypt(raw, key, iv):
    w, nr = _HX_expand_key(key)
    rk = _HX_rk_words(w)
    data = _HX_pkcs7_pad(raw)
    out = b''
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
        prev = _HX_encrypt_block(blk, rk, nr)
        out += prev
    return out

def _HX_aes_decrypt(raw, key, iv):
    w, nr = _HX_expand_key(key)
    rk_inv = _HX_rk_words_inv(w, nr)
    out = b''
    prev = iv
    for i in range(0, len(raw) - len(raw) % 16, 16):
        blk = raw[i:i + 16]
        dec = _HX_decrypt_block(blk, rk_inv, nr)
        out += bytes(x ^ y for x, y in zip(dec, prev))
        prev = blk
    return _HX_pkcs7_unpad(out)



# ---------------------------------------------------------------- 小工具
def _md5hex(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _rand_hex(n=16):
    return "".join(random.choice("0123456789abcdef") for _ in range(n))


def _rand_alnum(n=20):
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(n))


def _aes_b64_enc(key, iv, plaintext):
    raw = _HX_aes_encrypt(plaintext.encode("utf-8"), key, iv)
    return base64.b64encode(raw).decode("ascii")


def _aes_b64_dec(key, iv, b64data):
    raw = base64.b64decode(b64data)
    return _HX_aes_decrypt(raw, key, iv)


def _first(*vals):
    for v in vals:
        if v is None:
            continue
        s = v if isinstance(v, str) else str(v)
        if s and s != "null":
            return s
    return ""


def _q(s):
    return urllib.parse.quote(s or "", safe="")


def _qplus(s):
    return urllib.parse.quote_plus(s or "", safe="")


def _is_m3u8(url):
    """Java Hxq.G()：小写、去查询串后以 .m3u8 结尾或含 /m3u8/。"""
    if not url:
        return False
    u = url.lower().split("?", 1)[0]
    return u.endswith(".m3u8") or "/m3u8/" in u


def _b64_urlencode(s):
    """Java Hxq.P() 的编码：Base64(NO_WRAP，UTF-8) 再 URLEncoder.encode；
    Base64 字母表里只有 +/= 需编码，quote_plus 与 Java 逐字符一致。"""
    return _qplus(base64.b64encode((s or "").encode("utf-8")).decode("ascii"))


def _strip_html(s):
    if not s:
        return ""
    s = re.sub(r"(?is)<script[^>]*>.*?</script>", "", s)
    s = re.sub(r"(?is)<style[^>]*>.*?</style>", "", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\s+\n", "\n", s)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'"),
                 ("&lt;", "<"), ("&gt;", ">")):
        s = s.replace(a, b)
    return s.strip()


def _norm_url(url):
    """L()：播放地址归一化。"""
    if not url:
        return ""
    u = url.strip()
    if not u:
        return ""
    if u.startswith("/m3u8/") or u.startswith("/video/"):
        u = _HX_IMG.rstrip("/") + u
    try:
        p = urllib.parse.urlparse(u)
        scheme = p.scheme or "https"
        host = p.netloc
        path = p.path or ""
        query = p.query or ""
        if host and "51touxiang.com" in host:
            host = urllib.parse.urlparse(_HX_IMG).netloc
        m = re.search(r"/m3u8/([A-Za-z0-9_]+)(?:\.m3u8)?", path)
        if m:
            out = "%s://%s/m3u8/%s.m3u8" % (scheme, host, m.group(1))
            return out + ("?" + query if query else "")
        if re.search(r"/video/[A-Za-z0-9_]+\.mp4$", path):
            out = "%s://%s%s" % (scheme, host, path)
            return out + ("?" + query if query else "")
        if re.match(r"^[A-Za-z0-9_]{20,}$", u):
            return _HX_IMG.rstrip("/") + "/m3u8/" + u + ".m3u8"
        if u.startswith("http") and (".m3u8" in u or ".mp4" in u):
            out = "%s://%s%s" % (scheme, host, path)
            return out + ("?" + query if query else "")
    except Exception:
        pass
    return u


def _pic(obj):
    if not isinstance(obj, dict):
        return ""
    img = obj.get("image")
    if isinstance(img, dict):
        for k in ("thumb", "poster", "url"):
            v = img.get(k) or ""
            if v:
                return v
    for k in ("thumb", "poster", "posterThumb", "pic"):
        v = obj.get(k) or ""
        if v:
            return v
    return ""


def _remarks(obj):
    if not isinstance(obj, dict):
        return ""
    parts = []
    cnt = _first(obj.get("count"), obj.get("lastSerialNo"), obj.get("totalEpisode"))
    if cnt:
        parts.append(str(cnt) + "集")
    if "isFinished" in obj:
        parts.append("完结" if obj.get("isFinished") else "更新中")
    sc = _first(obj.get("score"), obj.get("rankScore"))
    if sc:
        parts.append(sc)
    return " · ".join(parts)


def _parse_crew(text):
    """f1()：简介文本按行解析导演/主演/地区，其余行作简介。"""
    director = ""
    actor = ""
    area = ""
    lines = []
    if text:
        for raw in text.split("\n"):
            line = raw.strip()
            if not line:
                continue
            if line.startswith("导演:") or line.startswith("导演："):
                director = line[3:].strip()
            elif line.startswith("主演:") or line.startswith("主演："):
                actor = line[3:].strip()
            elif line.startswith("制片国家/地区:") or line.startswith("制片国家/地区："):
                area = line[8:].strip()
            elif line.startswith(("编剧:", "编剧：", "类型:", "类型：", "语言:", "语言：",
                                  "集数:", "集数：", "又名:", "又名：")):
                continue
            else:
                lines.append(line)
    return director, actor, area, "\n".join(lines).strip()


def _vod(item):
    """h0()：列表项转壳子 vod dict。"""
    if not isinstance(item, dict):
        return None
    vid = _first(item.get("sid"), item.get("seriesId"), item.get("id"))
    name = _first(item.get("name"), item.get("title"))
    if not vid or not name:
        return None
    return {"vod_id": vid, "vod_name": name, "vod_pic": _pic(item),
            "vod_remarks": _remarks(item)}


def _vod_star(item):
    """d0()：明星项转壳子 vod dict，id 形如 star|<sid>|<姓名>。"""
    if not isinstance(item, dict):
        return None
    sid = item.get("sid") if "sid" in item else item.get("id")
    sid = "" if sid is None else str(sid)
    name = (item.get("name") or "").strip()
    if not sid or not name:
        return None
    try:
        fans = int(str(item.get("fansCount") or "0"))
    except Exception:
        fans = 0
    remarks = "粉丝 %d" % fans if fans > 0 else "明星"
    pic = _first(item.get("thumb"), _pic(item))
    return {"vod_id": "star|%s|%s" % (sid, name), "vod_name": name,
            "vod_pic": pic, "vod_remarks": remarks}


def _year_str(obj):
    v = obj.get("publishTime") if isinstance(obj, dict) else None
    if v is None or v == "":
        return ""
    s = str(v)
    try:
        n = int(float(s))
    except Exception:
        return s[:4]
    if n > 1000000000000:
        try:
            return time.strftime("%Y-%m-%d", time.localtime(n / 1000.0))
        except Exception:
            return s[:4]
    return s[:4]


# ---------------------------------------------------------------- Spider
class Spider(Spider):
    def init(self, extend=""):
        self.host = _HX_HOST
        self.uid = _rand_alnum(20)
        self.said = _rand_hex(16)
        self.oa = _rand_hex(16)
        self.b = int(time.time() * 1000) - 1212411904
        self.g = _md5hex(self.uid)
        self.f = _aes_b64_enc(_HX_KEY_J, _HX_KEY_K, self.uid)
        self.refer = _HX_REFER
        self.sq = "10"
        self.use_proxy = True
        self.split_parts = True
        self.carriers = list(_HX_CARRIERS)
        self._config_done = False
        self._rank_cache = None
        self._rank_all_cache = None
        self._star_cache = {}
        self._resolve_cache = {}
        if extend:
            try:
                ext = json.loads(extend) if isinstance(extend, str) and extend.strip().startswith("{") else {}
            except Exception:
                ext = {}
            if isinstance(ext, dict):
                if ext.get("uid"):
                    self.uid = str(ext["uid"])
                    self.g = _md5hex(self.uid)
                    self.f = _aes_b64_enc(_HX_KEY_J, _HX_KEY_K, self.uid)
                if ext.get("said"):
                    self.said = str(ext["said"])
                if ext.get("refer"):
                    self.refer = str(ext["refer"])
                v = ext.get("use_proxy")
                if v is not None and str(v) in ("0", "false", "False"):
                    self.use_proxy = False
                v = ext.get("split_parts")
                if v is not None:
                    self.split_parts = str(v) not in ("0", "false", "False")
                if ext.get("sq"):
                    self.sq = str(ext["sq"])
                if ext.get("carrier"):
                    self.carriers = [str(ext["carrier"])] + [c for c in self.carriers
                                                             if c != str(ext["carrier"])]

    def getName(self):
        return "韩圈"

    # -- 身份与请求 --
    def _refresh_identity(self):
        """X()：重新生成设备身份（said/oa/时间戳/uid/g/f），并重置配置标志。"""
        self.said = _rand_hex(16)
        self.oa = _rand_hex(16)
        self.b = int(time.time() * 1000) - 1212411904
        self.uid = _rand_alnum(20)
        self.g = _md5hex(self.uid)
        self.f = _aes_b64_enc(_HX_KEY_J, _HX_KEY_K, self.uid)
        self._config_done = False
        return True

    def _base_headers(self):
        return {"vc": _HX_VC, "vn": _HX_VERSION, "ch": _HX_CH, "app": "hj",
                "User-Agent": _HX_UA, "Accept-Encoding": "gzip",
                "Connection": "Keep-Alive"}

    def _auth_headers(self):
        now = int(time.time() * 1000)
        dev = ('{"emu":0,"ou":0,"it":%d,"iit":%d,"bs":0,"uid":"%s","pc":0,"tm":81,'
               '"d8m":"0,0,0,0,0,0,0,4","md":"%s","maker":"%s","osv":"%s",'
               '"br":95,"rpc":0,"scc":2,"plc":6,"toc":19,"tsc":10,"ts":%d,"pa":1,'
               '"crec":0,"nw":2,"px":"0","isp":"","ai":"%s","oa":"%s","dpc":0,"dsc":0,'
               '"qpc":0,"apad":0,"pk":"%s"}'
               % (self.b, self.b, self.uid, _HX_MD, _HX_MAKER, _HX_OSV,
                  now, self.said, self.oa, _HX_PKG))
        sign = _aes_b64_enc(self.g[0:16].encode("utf-8"), self.g[16:32].encode("utf-8"), dev)
        h = self._base_headers()
        h["said"] = self.said
        h["uk"] = self.f
        h["sign"] = sign
        return h

    def _http_get(self, url, headers):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=_HX_TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            try:
                return e.read()
            except Exception:
                return b""
        except Exception:
            return b""

    def _decrypt_data(self, obj):
        data = obj.get("data")
        if not isinstance(data, str) or not data:
            return obj
        key = obj.get("key") or ""
        if not key:
            ts = obj.get("ts")
            if ts is None or ts == "":
                return obj
            key = _md5hex(self.uid + str(ts))
        if not key:
            return obj
        derive = _md5hex(key + _HX_KEY_L)
        try:
            raw = _aes_b64_dec(derive[0:16].encode("utf-8"), derive[16:32].encode("utf-8"), data)
            text = raw.decode("utf-8", "replace")
            text = "".join(ch for ch in text if ord(ch) >= 0x20 and not (0x7F <= ord(ch) <= 0x9F))
            return json.loads(text)
        except Exception:
            return obj

    def _F(self, path, use_auth=False, decrypt=False):
        """F()：GET 域名+路径；鉴权时首次先调一次 /api/common/configs。"""
        if use_auth and not self._config_done:
            try:
                self._http_get(self.host + "/api/common/configs", self._auth_headers())
            except Exception:
                pass
            self._config_done = True
        headers = self._auth_headers() if use_auth else self._base_headers()
        body = self._http_get(self.host + path, headers)
        if not body:
            return {}
        try:
            obj = json.loads(body)
        except Exception:
            return {}
        if not isinstance(obj, dict):
            return {}
        if decrypt and isinstance(obj.get("data"), str):
            return self._decrypt_data(obj)
        return obj

    # -- 列表类接口 --
    def _cate_page(self, page, stype, cate="-1", sort="hot", year="-1"):
        """p()：/api/series/cate 单页。返回 (vod 列表, hasMore)。"""
        page = max(1, int(page or 1))
        stype = (stype or "1").strip() or "1"
        sort = (sort or "hot").strip() or "hot"
        cate = (cate or "-1").strip()
        year = (year or "-1").strip()
        qs = "stype=%s&sort=%s&page=%d" % (_q(stype), _q(sort), page)
        has_year = year not in ("", "-1", "None", "全部")
        has_cate = cate not in ("", "-1", "None", "全部")
        if has_year:
            qs += "&year=" + _q(year)
        if has_cate:
            qs += ("&cate=" if has_year else "&cid=") + _q(cate)
        r = self._F("/api/series/cate?" + qs, use_auth=False, decrypt=False)
        arr = r.get("seriesList") or []
        items = []
        for it in arr:
            v = _vod(it)
            if v:
                items.append(v)
        has_more = bool(r.get("more")) or len(arr) >= 12
        return items, has_more

    def _search_api(self, page, keyword, srefer):
        """x()：/api/search/s5。返回原始 JSON。"""
        page = max(1, int(page or 1))
        path = ("/api/search/s5?k=%s&srefer=%s&type=0&page=%d"
                % (_qplus(keyword or ""), _qplus(srefer or "search_input"), page))
        return self._F(path, use_auth=True, decrypt=True)

    def _star_page(self, page, letter):
        """A()：按姓搜明星。返回 (vod 列表, hasMore)。"""
        r = self._search_api(page, letter or "金", "star")
        arr = r.get("starList") or []
        items = []
        for it in arr:
            v = _vod_star(it)
            if v:
                if not v["vod_remarks"].startswith("明星"):
                    v["vod_remarks"] = "明星 · " + v["vod_remarks"]
                items.append(v)
        has_more = bool(r.get("more")) or len(arr) >= 15
        return items, has_more

    def _star_board(self, mode):
        """z()：明星榜。首次对前 16 个姓氏逐个调星搜，按 fansCount 去重合并后排序，会话内缓存。"""
        mode = "rank" if mode == "rank" else "hot"
        if mode in self._star_cache:
            return self._star_cache[mode]
        merged = {}
        for ch in _HX_SURNAMES[:16]:
            try:
                items, _ = self._star_page(1, ch)
            except Exception:
                continue
            for v in items:
                key = v["vod_id"]
                old = merged.get(key)
                if old is None:
                    merged[key] = v
        items = list(merged.values())
        # rank 按粉丝数降序；hot 保持姓氏顺序的合并结果
        if mode == "rank":
            def _fans(v):
                m = re.search(r"(\d+)", v.get("vod_remarks") or "")
                return int(m.group(1)) if m else 0
            items.sort(key=_fans, reverse=True)
        self._star_cache[mode] = items
        return items

    def _rank_list(self):
        """I() + Q()：/api/series/rank 的 rankings，返回 [(rid, title)]。"""
        if self._rank_cache is not None:
            return self._rank_cache
        out = []
        try:
            r = self._F("/api/series/rank", use_auth=False, decrypt=False)
            for rk in r.get("rankings") or []:
                rid = rk.get("rid")
                if rid is None:
                    continue
                title = (rk.get("title") or "").strip()
                if title == "年榜":
                    title = "%s年榜" % time.strftime("%Y", time.localtime())
                if not title:
                    title = "榜%s" % rid
                out.append((str(rid), title))
        except Exception:
            out = []
        self._rank_cache = out
        return out

    def _rank_items(self, rid):
        """u()：某榜单全页拉取去重。"""
        items = []
        seen = set()
        for pg in range(1, 21):
            r = self._F("/api/series/rank?rid=%s&page=%d" % (_q(str(rid)), pg),
                        use_auth=False, decrypt=False)
            arr = r.get("seriesList") or []
            added = 0
            for it in arr:
                v = _vod(it)
                if v and v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    items.append(v)
                    added += 1
            has_more = bool(r.get("more")) or len(arr) >= 8
            if not arr or added == 0 or not has_more:
                break
        return items

    def _rank_all(self):
        """v()：全部榜单合并去重，会话内缓存。"""
        if self._rank_all_cache is not None:
            return self._rank_all_cache
        items = []
        seen = set()
        for rid, _title in self._rank_list():
            try:
                for v in self._rank_items(rid):
                    if v["vod_id"] not in seen:
                        seen.add(v["vod_id"])
                        items.append(v)
            except Exception:
                continue
        self._rank_all_cache = items
        return items

    def _updating(self, page, size=20):
        """C()：追剧不能停。1/2/3 类各取 sort=new 的前 2 页，取未完结的去重、按更新时间倒序，分页。"""
        page = max(1, int(page or 1))
        pool = {}
        for stype in ("1", "2", "3"):
            for pg in (1, 2):
                r = self._F("/api/series/cate?stype=%s&sort=new&page=%d" % (stype, pg),
                            use_auth=False, decrypt=False)
                arr = r.get("seriesList") or []
                for it in arr:
                    if "isFinished" not in it or it.get("isFinished"):
                        continue
                    sid = it.get("sid") or it.get("seriesId") or it.get("id") or ""
                    if sid and sid not in pool:
                        pool[sid] = it
                if not r.get("more") and len(arr) < 12:
                    break
        items = list(pool.values())

        def _ut(it):
            for k in ("updateTime", "publishTime"):
                try:
                    return int(float(it.get(k) or 0))
                except Exception:
                    continue
            return 0
        items.sort(key=_ut, reverse=True)
        vods = []
        for it in items:
            v = _vod(it)
            if v:
                vods.append(v)
        total = len(vods)
        start = (page - 1) * size
        page_items = vods[start:start + size] if start < total else []
        return page_items, total, (start + size) < total

    def _featured(self):
        """t()：精选。/api/series/index?offset=0。"""
        r = self._F("/api/series/index?offset=0", use_auth=False, decrypt=False)
        arr = r.get("seriesList") or []
        items = []
        for it in arr:
            v = _vod(it)
            if v:
                items.append(v)
        return items


    # -- 六接口 --
    def homeContent(self, filter):
        classes = [{"type_id": tid, "type_name": name} for tid, name in _HX_CATS]
        filters = {}
        # 排行榜：rid
        vals = [{"n": "全部", "v": "-1"}]
        for rid, title in self._rank_list():
            vals.append({"n": title, "v": rid})
        filters["rank"] = [{"key": "rid", "name": "榜单", "value": vals}]
        # 韩剧/综艺/电影：类型（仅全部）、排序、年份
        for tid in ("1", "2", "3"):
            filters[tid] = [
                {"key": "cid", "name": "类型",
                 "value": [{"n": "全部", "v": "-1"}]},
                {"key": "sort", "name": "排序",
                 "value": [{"n": n, "v": v} for n, v in _HX_SORTS]},
                {"key": "year", "name": "年份",
                 "value": [{"n": n, "v": v} for n, v in _HX_YEARS]},
            ]
        # 明星：筛选模式
        vals = [{"n": "热门明星", "v": "hot"}, {"n": "人气明星", "v": "rank"}]
        for ch in _HX_SURNAMES:
            vals.append({"n": ch, "v": "name:" + ch})
        filters["star"] = [{"key": "smode", "name": "筛选", "value": vals}]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        out = []
        seen = set()

        def _add(items):
            for v in items:
                if v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    out.append(v)

        try:
            _add(self._featured())
        except Exception:
            pass
        try:
            items, _ = self._cate_page(1, "1", "-1", "hot", "-1")
            _add(items)
        except Exception:
            pass
        try:
            items, _ = self._cate_page(1, "1", "-1", "new", "-1")
            _add(items)
        except Exception:
            pass
        try:
            items, _ = self._cate_page(1, "2", "-1", "hot", "-1")
            _add(items)
        except Exception:
            pass
        try:
            items, _total, _more = self._updating(1, 16)
            _add(items)
        except Exception:
            pass
        return {"list": out[:48]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(str(pg or "1").strip()))
        except Exception:
            page = 1
        tid = (tid or "1").strip() or "1"
        flt = filter if isinstance(filter, dict) else {}

        def _fval(*keys, default=""):
            for k in keys:
                v = flt.get(k)
                if v is not None and str(v) != "":
                    return str(v)
            return default

        # tid 归一化（与 Java categoryContent 开头一致）
        sort = _fval("sort")
        if tid == "new":
            tid = "1"
            if not sort:
                sort = "new"
        elif tid in ("variety", "热播综艺"):
            tid = "2"
            if not sort:
                sort = "hot"
        elif tid in ("c1", "精选", "热门推荐", "jx"):
            tid = "1"
            if not sort:
                sort = "hot"
        elif tid == "c2":
            tid = "2"
        elif tid == "c3":
            tid = "3"
        elif tid == "新剧速递":
            tid = "1"
            if not sort:
                sort = "new"
        elif tid == "追剧不能停":
            tid = "updating"

        if tid == "updating":
            items, total, has_more = self._updating(page, 20)
            pagecount = (total + 19) // 20 if total else (page + 1 if has_more else page)
            return {"list": items, "page": page, "pagecount": max(1, pagecount),
                    "limit": 20, "total": total}

        if tid == "star":
            smode = _fval("smode", default="hot").strip() or "hot"
            if smode.startswith("name:"):
                letter = smode[5:] or "金"
                items, has_more = self._star_page(page, letter)
                return {"list": items, "page": page,
                        "pagecount": page + 1 if has_more else page,
                        "limit": 20, "total": len(items)}
            items = self._star_board("rank" if smode in ("rank", "人气", "人气明星") else "hot")
            total = len(items)
            start = (page - 1) * 20
            page_items = items[start:start + 20] if start < total else []
            return {"list": page_items, "page": page,
                    "pagecount": max(1, (total + 19) // 20), "limit": 20, "total": total}

        if tid == "rank":
            rid = _fval("rid", default="").strip()
            if rid in ("", "-1", "全部", "all"):
                items = self._rank_all()
            else:
                items = self._rank_items(rid)
            total = len(items)
            start = (page - 1) * 24
            page_items = items[start:start + 24] if start < total else []
            return {"list": page_items, "page": page,
                    "pagecount": max(1, (total + 23) // 24), "limit": 24, "total": total}

        if tid in ("1", "2", "3"):
            cid = _fval("cid", "cate", default="-1").strip() or "-1"
            sort = sort or "new"
            year = _fval("year", default="-1").strip() or "-1"
            items, has_more = self._cate_page(page, tid, cid, sort, year)
            return {"list": items, "page": page,
                    "pagecount": page + 1 if has_more else page,
                    "limit": 24, "total": len(items)}

        # 兜底：韩剧最新
        items, has_more = self._cate_page(page, "1", "-1", "new", "-1")
        return {"list": items, "page": page,
                "pagecount": page + 1 if has_more else page,
                "limit": 24, "total": len(items)}


    # -- 详情 --
    def _detail_series(self, sid):
        """q()：/api/series/detail?sid=，取 series 对象。"""
        r = self._F("/api/series/detail?sid=%s" % _q(sid), use_auth=False, decrypt=False)
        s = r.get("series")
        return s if isinstance(s, dict) else {}

    def _detail_normal(self, sid):
        """y()：/api/series2/detail/normal?sid=&refer=，鉴权+解密。"""
        return self._F("/api/series2/detail/normal?sid=%s&refer=%s" % (_q(sid), _q(self.refer)),
                       use_auth=True, decrypt=True)

    def _episodes(self, sid, detail_json=None):
        """s()：取某 sid 的选集列表。[{pid, num, title, locked}]，按序号升序。"""
        items = []
        src = detail_json if isinstance(detail_json, dict) else {}
        arr = src.get("playItems")
        if not isinstance(arr, list) or not arr:
            try:
                d = self._detail_normal(sid)
                arr = d.get("playItems")
                if isinstance(arr, list) and arr:
                    src = d
            except Exception:
                arr = None
        if not isinstance(arr, list) or not arr:
            try:
                d = self._F("/api/series2/episodes?sid=%s" % _q(sid),
                            use_auth=True, decrypt=True)
                arr = d.get("playItems") or []
            except Exception:
                arr = []
        for idx, it in enumerate(arr or []):
            if not isinstance(it, dict):
                continue
            pid = _first(it.get("pid"), it.get("programId"), it.get("id"))
            if not pid:
                continue
            try:
                num = int(float(it.get("serialNo"))) if it.get("serialNo") is not None else None
            except Exception:
                num = None
            if num is None:
                try:
                    num = int(float(it.get("sort"))) if it.get("sort") is not None else None
                except Exception:
                    num = None
            if num is None:
                num = idx + 1
            title = _first(it.get("title"), it.get("name"))
            perm = it.get("permission") if isinstance(it.get("permission"), dict) else {}
            try:
                allow = int(perm.get("allowPlay", 1))
            except Exception:
                allow = 1
            try:
                ptype = int(perm.get("type", 0))
            except Exception:
                ptype = 0
            locked = (allow == 0) or (ptype == 101)
            items.append({"pid": pid, "num": num, "title": title, "locked": locked})
        items.sort(key=lambda e: e["num"])
        return items

    def _buckets(self, sid):
        """n()：y() 的 buckets → [{sid, title}]，空则 [{sid, 正片}]。返回 (列表, y 结果)。"""
        try:
            d = self._detail_normal(sid)
        except Exception:
            d = {}
        out = []
        seen = set()
        for b in d.get("buckets") or []:
            if not isinstance(b, dict):
                continue
            bs = (b.get("sid") or "").strip()
            if not bs or bs in seen:
                continue
            seen.add(bs)
            title = (b.get("title") or "正片").strip() or "正片"
            title = re.sub(r"[$#]+", " ", title).strip() or "正片"
            out.append({"sid": bs, "title": title})
        if not out:
            out = [{"sid": sid, "title": "正片"}]
        return out, d

    def _play_url_str(self, episodes):
        """g() 的简化版：单条 "第N集[ 标题]$pid"，用 # 连接。"""
        parts = []
        for e in episodes:
            num = e["num"] if e["num"] > 0 else 1
            name = "第%d集" % num
            t = re.sub(r"[$#]+", " ", e["title"] or "").strip()
            if t:
                name = "第%d集 %s" % (num, t)
            parts.append("%s$%s" % (name, e["pid"]))
        return "#".join(parts)

    def detailContent(self, ids):
        sid = ""
        try:
            sid = str((ids or [""])[0] or "").strip()
        except Exception:
            sid = ""
        if not sid:
            return {"list": []}
        if sid.startswith("star|"):
            return self._star_detail(sid)
        series = self._detail_series(sid)
        if not series:
            return {"list": []}
        name = _first(series.get("name"), sid)
        pic = _pic(series)
        remarks = _remarks(series)
        year = _year_str(series)
        content = _first(series.get("intro"), series.get("shorthand"))
        director, actor, area, content = _parse_crew(_strip_html(content))
        try:
            count = int(float(series.get("count") or 0))
        except Exception:
            count = 0
        buckets, normal = self._buckets(sid)
        lines = []
        for b in buckets:
            if b["sid"] == sid:
                eps = self._episodes(b["sid"], normal)
            else:
                eps = self._episodes(b["sid"])
            if not eps:
                continue
            for e in eps:
                if not e["locked"]:
                    self.carriers.append(e["pid"])
            lines.append((b["title"], self._play_url_str(eps), len(eps)))
        # carrier 池去重（详情收集的非锁定 pid 在前，默认 token 在后）
        seen = set()
        pool = []
        for c in self.carriers:
            if c and c not in seen:
                seen.add(c)
                pool.append(c)
        for c in _HX_CARRIERS:
            if c not in seen:
                seen.add(c)
                pool.append(c)
        self.carriers = pool
        if not lines:
            if count > 0:
                url = "#".join("第%d集$ep_%d" % (i, i) for i in range(1, count + 1))
                lines = [("正片", url, count)]
            else:
                nm = re.sub(r"[$#]+", " ", name).strip()
                lines = [("正片", "%s$%s" % (nm, sid), 1)]
        flags = "$$$".join(t for t, _u, _n in lines)
        urls = "$$$".join(u for _t, u, _n in lines)
        play_from = []
        for t, _u, n in lines:
            play_from.append("%s%d集" % (t, n))
        vod = {"vod_id": sid, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks,
               "vod_year": year, "vod_director": director, "vod_actor": actor,
               "vod_area": area, "vod_content": content,
               "vod_play_from": " · ".join(play_from) if len(play_from) > 1 else flags,
               "vod_play_url": urls}
        # 壳子用 vod_play_from $$$ 分隔多线路；单线路时与上面一致
        vod["vod_play_from"] = flags
        return {"list": [vod]}

    def _star_detail(self, sid):
        """k()：明星详情。id = star|<sid>|<姓名>。"""
        parts = sid.split("|", 2)
        ssid = parts[1] if len(parts) > 1 else ""
        sname = parts[2] if len(parts) > 2 else ""
        if not sname and ssid:
            sname = ssid
        r = self._search_api(1, sname, "star")
        stars = r.get("starList") or []
        series_list = r.get("seriesList") or []
        thumb = ""
        fans = ""
        for st in stars:
            if not isinstance(st, dict):
                continue
            sid_v = st.get("sid")
            sid_s = "" if sid_v is None else str(sid_v)
            if (ssid and sid_s == ssid) or (sname and (st.get("name") or "") == sname):
                thumb = _first(st.get("thumb"), _pic(st))
                try:
                    fans = str(int(float(st.get("fansCount") or 0)))
                except Exception:
                    fans = ""
                if not sname:
                    sname = st.get("name") or ""
                break
        if not thumb and stars:
            thumb = _first(stars[0].get("thumb"), _pic(stars[0]))
        remarks = ("粉丝 %s" % fans) if fans else "明星"
        lines = []
        works = []
        for it in series_list[:6]:
            if not isinstance(it, dict):
                continue
            wsid = _first(it.get("sid"), it.get("seriesId"), it.get("id"))
            wname = _first(it.get("name"), it.get("title")).strip()
            if not wsid or not wname:
                continue
            eps = self._episodes(wsid)
            if not eps:
                continue
            works.append(wname)
            parts = []
            for e in eps:
                nm = "[%s]第%d集" % (wname, e["num"] if e["num"] > 0 else 1)
                t = re.sub(r"[$#]+", " ", e["title"] or "").strip()
                if t:
                    nm = "%s %s" % (nm, t)
                parts.append("%s$%s" % (nm, e["pid"]))
                if not e["locked"]:
                    self.carriers.append(e["pid"])
            lines.append("#".join(parts))
        if works:
            remarks = remarks + " · %d部可播" % len(works)
            content = "韩小圈明星 · %s\n作品：%s" % (sname, "、".join(works))
            play_url = "#".join(lines)
        else:
            names = []
            for it in series_list[:15]:
                if isinstance(it, dict):
                    nm = _first(it.get("name"), it.get("title")).strip()
                    if nm:
                        names.append(nm)
            play_url = "暂无直链，请搜索剧名$"
            content = "韩小圈明星 · %s\n%s" % (sname, " / ".join(names))
        vod = {"vod_id": sid, "vod_name": sname or sid, "vod_pic": thumb,
               "vod_remarks": remarks, "vod_actor": sname, "vod_content": content,
               "vod_play_from": "韩小圈", "vod_play_url": play_url}
        return {"list": [vod]}

    # -- 搜索 --
    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(str(pg or "1").strip()))
        except Exception:
            page = 1
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        r = self._search_api(page, key, "search_input")
        series = []
        for it in r.get("seriesList") or []:
            v = _vod(it)
            if v:
                series.append(v)
        stars = []
        for it in r.get("starList") or []:
            v = _vod_star(it)
            if v:
                if not v["vod_remarks"].startswith("明星"):
                    v["vod_remarks"] = "明星 · " + v["vod_remarks"]
                stars.append(v)
        if page <= 1:
            merged = stars + series
        else:
            merged = series + stars
        seen = set()
        out = []
        for v in merged:
            if v["vod_id"] not in seen:
                seen.add(v["vod_id"])
                out.append(v)
        sl = r.get("seriesList") or []
        has_more = bool(r.get("more")) or len(sl) >= 15
        return {"list": out, "page": page, "pagecount": page + 1 if has_more else page,
                "limit": 20, "total": len(out)}


    # -- 播放 --
    def _episode_scid(self, pid):
        """r()：单集详情取 scid 与 smid。返回 (scid, smid, 原始 JSON)。"""
        d = self._F("/api/series2/episode/detail?pid=%s&refer=%s" % (_q(pid), _q(self.refer)),
                    use_auth=True, decrypt=True)
        if not isinstance(d, dict):
            return "", "", {}
        play_item = d.get("playItem") if isinstance(d.get("playItem"), dict) else {}
        sources = play_item.get("sources") if isinstance(play_item.get("sources"), list) else []
        data = ""
        if sources and isinstance(sources[0], dict):
            data = sources[0].get("data") or ""
        scid = play_item.get("scid") or sources[0].get("scid") if sources else ""
        if not scid and sources and isinstance(sources[0], dict):
            scid = sources[0].get("scid") or ""
        smid = ""
        if data:
            try:
                raw = _aes_b64_dec(_HX_KEY_O, _HX_KEY_P, data)
                arr = json.loads(raw.decode("utf-8", "replace"))
                if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                    smid = arr[0].get("smid") or ""
            except Exception:
                pass
        return scid or "", smid or "", d

    def _rslv(self, pid, scid):
        """w()：/api/series/rslvV4，签名走 MD5 兜底（rpc 未配）。返回原始 JSON。"""
        t = str(int(time.time()))
        uuid = _rand_alnum(32)
        udid = self.g
        params = [("t", t), ("dt", "android"), ("version", _HX_VERSION), ("uuid", uuid),
                  ("udid", udid), ("pid", pid), ("scid", scid), ("re", "1"),
                  ("sq", self.sq)]
        params.sort(key=lambda kv: kv[0], reverse=True)
        # 注意：签名字串以 & 开头（"&k=v" 逐个拼），与探针 probe5.py 的写法一致
        signed = "".join("&%s=%s" % kv for kv in params)
        sign = _md5hex(signed + "&" + _HX_SIGN_SALT)
        qs = ("t=%s&dt=android&version=%s&uuid=%s&pid=%s&scid=%s&re=1&sq=%s&sign=%s"
              % (_q(t), _q(_HX_VERSION), _q(uuid), _q(pid), _q(scid), _q(self.sq), _q(sign)))
        return self._F("/api/series/rslvV4?" + qs, use_auth=True, decrypt=False)

    def _pick_play_url(self, datas):
        """Z()：从 datas[] 解密取直链并 L() 归一化；无则返回 None。"""
        if not isinstance(datas, list):
            return None
        # 1. AES 解密 datas[].data
        for it in datas:
            if not isinstance(it, dict):
                continue
            d = it.get("data")
            if not d:
                continue
            try:
                derive = _md5hex(self.g + _HX_KEY_L)
                raw = _aes_b64_dec(derive[0:16].encode("utf-8"), derive[16:32].encode("utf-8"), d)
                text = raw.decode("utf-8", "replace")
                text = "".join(ch for ch in text if ord(ch) >= 0x20 and not (0x7F <= ord(ch) <= 0x9F))
                obj = json.loads(text)
                for k in ("playUrl", "url", "page", "m3u8"):
                    v = _first(obj.get(k)) if isinstance(obj, dict) else ""
                    if v:
                        return _norm_url(v)
            except Exception:
                continue
        # 2. 正则提 m3u8/video 链接
        for it in datas:
            if not isinstance(it, dict):
                continue
            for v in (it.get("data"), it.get("url")):
                if not v:
                    continue
                m = re.search(r"https?://[^\s\"']+/(?:m3u8|video)/[A-Za-z0-9_]+(?:\.m3u8|\.mp4)?", str(v))
                if m:
                    return _norm_url(m.group(0))
                m = re.search(r"/m3u8/([A-Za-z0-9_]{20,})", str(v))
                if m:
                    return _HX_IMG.rstrip("/") + "/m3u8/" + m.group(1) + ".m3u8"
        return None

    def _resolve_pid(self, pid, quick=False):
        """T() + S()：r(pid) → w(pid, scid) → Z()；失败按 Java 顺序重试。"""
        if not pid or pid.startswith("ep_"):
            return ""
        if pid in self._resolve_cache:
            return self._resolve_cache[pid]
        url = ""
        try:
            scid, _smid, _d = self._episode_scid(pid)
            if scid:
                r = self._rslv(pid, scid)
                if isinstance(r, dict):
                    url = self._pick_play_url(r.get("datas")) or ""
                    if not url and r.get("rescode") == 10401:
                        # 锁定集：尝试 carrier 池
                        for c in (self.carriers[:2] if quick else self.carriers):
                            rr = self._rslv(c, scid)
                            if isinstance(rr, dict) and rr.get("rescode") != 10401:
                                url = self._pick_play_url(rr.get("datas")) or ""
                                if url:
                                    break
            if not url:
                # X() 刷新身份后重调，最多 3 次
                for _i in range(3):
                    self._refresh_identity()
                    scid, _smid, _d = self._episode_scid(pid)
                    if not scid:
                        break
                    r = self._rslv(pid, scid)
                    if isinstance(r, dict):
                        url = self._pick_play_url(r.get("datas")) or ""
                        if url:
                            break
        except Exception:
            url = ""
        if url:
            self._resolve_cache[pid] = url
        return url

    def _proxy_base(self):
        """取壳子本地代理裸基址（Java spider Proxy.getUrl() 的等价物）。
        base.Spider.getProxyUrl(local=True) 返回“基址?do=py”，剥掉后缀才是裸基址；
        沙箱里没有该方法或返回空时回空串。"""
        try:
            fn = getattr(self, "getProxyUrl", None)
            if fn is None:
                return ""
            u = fn(True) or ""
        except Exception:
            return ""
        if u.endswith("?do=py"):
            u = u[:-len("?do=py")]
        return u.strip()

    def _proxy_hls(self, url):
        """包进自有 py 本地代理：基址 + ?do=py&type=hls&siteKey=&url=URL编码。
        不能用 Java 的 do=hxq：那是潇洒 jar 蜘蛛的处理器，py 源单独装时
        壳子里没人处理 do=hxq，播放器拉代理地址直接失败。改走 do=py
        路由回本源 localProxy 自己改写 m3u8（同 sanji91 封面代理定式）。
        取不到基址回空串，playerContent 回直接地址。"""
        base = self._proxy_base()
        if not base:
            return ""
        sep = "&" if "?" in base else "?"
        out = base + sep + "do=py&type=hls"
        site_key = getattr(self, "siteKey", "") or ""
        if site_key:
            out += "&siteKey=" + urllib.parse.quote(str(site_key), safe="")
        return out + "&url=" + urllib.parse.quote(url or "", safe="")

    def _rewrite_hls(self, url):
        """拉 m3u8 并改写：分片/key 相对地址补全为绝对地址，并把 m3u8
        自身的签名查询串（pid/utk/uk/spl/t/sign/ip）补到分片上——Java
        Hxq.U() 就是这么干的，CDN 按签名+IP 验分片，裸分片在手机上
        拉不到。嵌套 m3u8 行再包一层自有代理。"""
        req = urllib.request.Request(
            url, headers={"User-Agent": _HX_PLAY_UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=_HX_TIMEOUT) as r:
            text = r.read().decode("utf-8", "replace")
        if "#EXTM3U" not in text:
            raise Exception("not m3u8")
        query = urllib.parse.urlparse(url).query
        out = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                m = re.search(r'URI="([^"]+)"', s)
                if m:
                    uri = urllib.parse.urljoin(url, m.group(1))
                    if query and "?" not in uri:
                        uri = uri + "?" + query
                    s = s[:m.start(1)] + uri + s[m.end(1):]
                out.append(s)
            else:
                seg = urllib.parse.urljoin(url, s)
                # 分片路径也含 /m3u8/，不能用 _is_m3u8 判嵌套，只认 .m3u8 结尾
                if urllib.parse.urlparse(seg).path.lower().endswith(".m3u8"):
                    proxied = self._proxy_hls(seg)
                    out.append(proxied or seg)
                else:
                    if query and "?" not in seg:
                        seg = seg + "?" + query
                    out.append(seg)
        return "\n".join(out) + "\n"

    def localProxy(self, param):
        try:
            params = json.loads(param) if isinstance(param, str) else (param or {})
        except Exception:
            params = {}
        err_ct = "text/plain; charset=utf-8"
        if str(params.get("type") or "") != "hls":
            return [400, err_ct, "missing type=hls"]
        url = str(params.get("url") or "")
        if not url.startswith("http"):
            # 兼容旧 Base64 包法
            try:
                url = base64.b64decode(url).decode("utf-8")
            except Exception:
                url = ""
        if not url.startswith("http"):
            return [400, err_ct, "missing url"]
        try:
            body = self._rewrite_hls(url)
        except Exception as e:
            return [502, err_ct, "韩圈 m3u8 改写失败：" + str(e)]
        return [200, "application/vnd.apple.mpegurl", body]

    def playerContent(self, flag, id, vipFlags):
        pid = (id or "").strip()
        if pid.startswith("http://") or pid.startswith("https://"):
            return {"parse": 0, "url": pid, "header": json.dumps(
                {"User-Agent": _HX_PLAY_UA, "Accept": "*/*"})}
        index = -1
        m = re.search(r"~~(\d+)$", pid)
        if m:
            index = int(m.group(1))
            pid = pid[:m.start()]
        if "|" in pid:
            pid = pid.split("|")[-1].strip()
        if "$" in pid:
            pid = pid.split("$")[-1].strip()
        url = self._resolve_pid(pid, quick=bool(vipFlags) or bool(flag))
        if not url:
            return {"parse": 0, "url": "",
                    "header": json.dumps({"User-Agent": _HX_PLAY_UA, "Accept": "*/*"})}
        # 直链一般已是单条；若解出多条（以逗号分隔），按 mp4 优先、index 钳制取一条
        urls = [u for u in url.split(",") if u.strip()]
        if len(urls) > 1:
            if 0 <= index < len(urls):
                url = urls[index]
            else:
                mp4s = [u for u in urls if u.endswith(".mp4") or "/video/" in u]
                url = mp4s[0] if mp4s else urls[0]
        # Java 原版：n 为真（默认）且是 m3u8 时走壳子本地代理（P(url, "hls")）；
        # 直链在手机壳子播放器走不通，代理才能播。取不到代理基址（沙箱）时回直接地址。
        if _is_m3u8(url):
            proxied = self._proxy_hls(url)
            if proxied:
                url = proxied
        return {"parse": 0, "url": url, "header": json.dumps(
            {"User-Agent": _HX_PLAY_UA, "Accept": "*/*"})}
