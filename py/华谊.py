# -*- coding: utf-8 -*-
"""华谊 • APP（csp_AppDrama）py 源。

Java 原版：潇洒 jar 内 com/github/catvod/spider/AppDrama（protobuf + RSA + AES）。
API 域名取自 site 配置口（123 云盘 JSON 的 domain 字段），site 抓不到时用硬编码兜底。

协议要点（见 ~/workspace/lx_build/xiaosa_huayi/NOTE.md）：
- init：取 site 的 domain 当 host；RSA 握手 POST /api/v5/find/app/zone 换服务器公钥。
- 每次 protobuf 请求：头带 publicParams（AES-CBC hex 的设备 JSON，内含 RSA 签名 sig）；
  体是 SecureRequest protobuf（AES-ECB 加密“查询串+时间戳”后拆两段 + 随机串 + 时间戳）。
- 响应是 ApiResult protobuf（code/msg/data），data 里再套各业务 protobuf。
- 列表用 DramaBeanPage（id/name/coverImage.thumbnailPath/remark），详情用 DramaDetailBean，
  播放解析用 ParsePlayUrlBean（playUrl + headers）。
- decrypt="0" 时首页推荐不解密；非 0 时 data 要 AES-ECB 解两次（dataKey 再 dataIv）。
"""
import base64
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from base.spider import Spider

_HY_SITE = "https://1851089669.cdn.123clouddisk.com/1851089669/44107727"
_HY_FALLBACK_HOST = "http://43.241.18.119:18004"
_HY_CKEY = "ed5fdsgucxumegqa"
_HY_TIMEOUT = 15
_HY_DIRECT_RE = re.compile(r"(?i).*\.(mp4|m3u8|flv|mkv|avi|ts|mov|mpd|m4a|wmv)(\?.*)?$")
_HY_ALNUM = "1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_HY_FILTER_KEYS = ["class", "lang", "area", "year", "extend_sort"]

# ---------------------------------------------------------------- AES（纯 Python，抄自 guazi.py 的 T-table 实现）
_HY_SBOX_HEX = (
    '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
    'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
    '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
    'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
    'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
    'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
    'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
    'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
)
_HY_SBOX = bytes.fromhex(_HY_SBOX_HEX)
_HY_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_HY_SBOX):
    _HY_INV_SBOX[_v] = _i
_HY_INV_SBOX = bytes(_HY_INV_SBOX)
_HY_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _HY_xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a


def _HY_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _HY_xtime(a)
        b >>= 1
    return r


def _HY_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]] for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_HY_SBOX[b] for b in t]
            t[0] ^= _HY_RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_HY_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _HY_rotl32(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


_HY_TE = [[0] * 256 for _ in range(4)]
_HY_TD = [[0] * 256 for _ in range(4)]
for _x in range(256):
    _s = _HY_SBOX[_x]
    _te0 = _HY_mul(_s, 2) | (_s << 8) | (_s << 16) | (_HY_mul(_s, 3) << 24)
    _HY_TE[0][_x] = _te0 & 0xFFFFFFFF
    _HY_TE[1][_x] = _HY_rotl32(_te0, 8)
    _HY_TE[2][_x] = _HY_rotl32(_te0, 16)
    _HY_TE[3][_x] = _HY_rotl32(_te0, 24)
    _si = _HY_INV_SBOX[_x]
    _td0 = _HY_mul(_si, 14) | (_HY_mul(_si, 9) << 8) | (_HY_mul(_si, 13) << 16) | (_HY_mul(_si, 11) << 24)
    _HY_TD[0][_x] = _td0 & 0xFFFFFFFF
    _HY_TD[1][_x] = _HY_rotl32(_td0, 8)
    _HY_TD[2][_x] = _HY_rotl32(_td0, 16)
    _HY_TD[3][_x] = _HY_rotl32(_td0, 24)


def _HY_rk_words(w):
    return [[w[i + c][0] | (w[i + c][1] << 8) | (w[i + c][2] << 16) | (w[i + c][3] << 24)
             for c in range(4)] for i in range(0, len(w), 4)]


def _HY_inv_mix_word(x):
    b = [(x >> (8 * i)) & 0xFF for i in range(4)]
    o = [0] * 4
    o[0] = _HY_mul(b[0], 14) ^ _HY_mul(b[1], 11) ^ _HY_mul(b[2], 13) ^ _HY_mul(b[3], 9)
    o[1] = _HY_mul(b[0], 9) ^ _HY_mul(b[1], 14) ^ _HY_mul(b[2], 11) ^ _HY_mul(b[3], 13)
    o[2] = _HY_mul(b[0], 13) ^ _HY_mul(b[1], 9) ^ _HY_mul(b[2], 14) ^ _HY_mul(b[3], 11)
    o[3] = _HY_mul(b[0], 11) ^ _HY_mul(b[1], 13) ^ _HY_mul(b[2], 9) ^ _HY_mul(b[3], 14)
    return o[0] | (o[1] << 8) | (o[2] << 16) | (o[3] << 24)


def _HY_rk_words_inv(w, nr):
    rk = _HY_rk_words(w)
    inv = [list(r) for r in rk]
    for rnd in range(1, nr):
        inv[rnd] = [_HY_inv_mix_word(x) for x in rk[rnd]]
    return inv


def _HY_encrypt_block(block, rk, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk[0][c] for c in range(4)]
    for rnd in range(1, nr):
        r = rk[rnd]
        s = [
            _HY_TE[0][s[0] & 0xFF] ^ _HY_TE[1][(s[1] >> 8) & 0xFF] ^ _HY_TE[2][(s[2] >> 16) & 0xFF] ^ _HY_TE[3][(s[3] >> 24) & 0xFF] ^ r[0],
            _HY_TE[0][s[1] & 0xFF] ^ _HY_TE[1][(s[2] >> 8) & 0xFF] ^ _HY_TE[2][(s[3] >> 16) & 0xFF] ^ _HY_TE[3][(s[0] >> 24) & 0xFF] ^ r[1],
            _HY_TE[0][s[2] & 0xFF] ^ _HY_TE[1][(s[3] >> 8) & 0xFF] ^ _HY_TE[2][(s[0] >> 16) & 0xFF] ^ _HY_TE[3][(s[1] >> 24) & 0xFF] ^ r[2],
            _HY_TE[0][s[3] & 0xFF] ^ _HY_TE[1][(s[0] >> 8) & 0xFF] ^ _HY_TE[2][(s[1] >> 16) & 0xFF] ^ _HY_TE[3][(s[2] >> 24) & 0xFF] ^ r[3],
        ]
    r = rk[nr]
    st = [[_HY_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][row:] + st[row][:row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))


def _HY_decrypt_block(block, rk_inv, nr):
    s = [int.from_bytes(block[4 * c:4 * c + 4], 'little') ^ rk_inv[nr][c] for c in range(4)]
    for rnd in range(nr - 1, 0, -1):
        r = rk_inv[rnd]
        s = [
            _HY_TD[0][s[0] & 0xFF] ^ _HY_TD[1][(s[3] >> 8) & 0xFF] ^ _HY_TD[2][(s[2] >> 16) & 0xFF] ^ _HY_TD[3][(s[1] >> 24) & 0xFF] ^ r[0],
            _HY_TD[0][s[1] & 0xFF] ^ _HY_TD[1][(s[0] >> 8) & 0xFF] ^ _HY_TD[2][(s[3] >> 16) & 0xFF] ^ _HY_TD[3][(s[2] >> 24) & 0xFF] ^ r[1],
            _HY_TD[0][s[2] & 0xFF] ^ _HY_TD[1][(s[1] >> 8) & 0xFF] ^ _HY_TD[2][(s[0] >> 16) & 0xFF] ^ _HY_TD[3][(s[3] >> 24) & 0xFF] ^ r[2],
            _HY_TD[0][s[3] & 0xFF] ^ _HY_TD[1][(s[2] >> 8) & 0xFF] ^ _HY_TD[2][(s[1] >> 16) & 0xFF] ^ _HY_TD[3][(s[3] >> 24) & 0xFF] ^ r[3],
        ]
    r = rk_inv[0]
    st = [[_HY_INV_SBOX[(s[c] >> (8 * row)) & 0xFF] for c in range(4)] for row in range(4)]
    for row in range(1, 4):
        st[row] = st[row][-row:] + st[row][:-row]
    return bytes(st[row][c] ^ ((r[c] >> (8 * row)) & 0xFF) for c in range(4) for row in range(4))


def _HY_pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def _HY_pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if n < 1 or n > 16 or len(data) < n:
        return data
    return data[:-n]


def _HY_aes_cbc_encrypt(raw, key, iv):
    w, nr = _HY_expand_key(key)
    rk = _HY_rk_words(w)
    data = _HY_pkcs7_pad(raw)
    out = b''
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
        prev = _HY_encrypt_block(blk, rk, nr)
        out += prev
    return out


def _HY_aes_ecb_encrypt_b64(plain_bytes, key_bytes):
    """AES/ECB/PKCS7 加密，返回 Base64（Java b() 非 CBC 分支）。"""
    w, nr = _HY_expand_key(key_bytes)
    rk = _HY_rk_words(w)
    data = _HY_pkcs7_pad(plain_bytes)
    out = b''
    for i in range(0, len(data), 16):
        out += _HY_encrypt_block(data[i:i + 16], rk, nr)
    return base64.b64encode(out).decode()


def _HY_aes_ecb_decrypt_str(b64str, key_bytes):
    """AES/ECB/PKCS7 解密（Java a()），返回 UTF-8 字符串。"""
    raw = base64.b64decode(b64str)
    w, nr = _HY_expand_key(key_bytes)
    rk_inv = _HY_rk_words_inv(w, nr)
    out = b''
    for i in range(0, len(raw) - len(raw) % 16, 16):
        out += _HY_decrypt_block(raw[i:i + 16], rk_inv, nr)
    return _HY_pkcs7_unpad(out).decode('utf-8', 'replace')


# ---------------------------------------------------------------- RSA（纯标准库大数运算）
def _HY_der_read(b, i):
    tag = b[i]
    i += 1
    ln = b[i]
    i += 1
    if ln & 0x80:
        n = ln & 0x7f
        ln = int.from_bytes(b[i:i + n], 'big')
        i += n
    return tag, b[i:i + ln], i + ln


def _HY_rsa_pub_from_b64(b64):
    """Base64 的 X509 SPKI 公钥 -> (n, e)。"""
    der = base64.b64decode(b64)
    _, spki, _ = _HY_der_read(der, 0)
    i = 0
    _, _alg, i = _HY_der_read(spki, i)
    _, bits, i = _HY_der_read(spki, i)
    if bits and bits[0] == 0:
        bits = bits[1:]
    _, rs, _ = _HY_der_read(bits, 0)
    j = 0
    _, n, j = _HY_der_read(rs, j)
    _, e, j = _HY_der_read(rs, j)
    return int.from_bytes(n, 'big'), int.from_bytes(e, 'big')


def _HY_rsa_encrypt_b64(msg_bytes, n, e):
    """RSA/ECB/PKCS1Padding 加密，返回 Base64（Java i()）。"""
    k = (n.bit_length() + 7) // 8
    ps = bytearray()
    while len(ps) < k - 3 - len(msg_bytes):
        ps.append(random.randint(1, 255))
    eb = b'\x00\x02' + bytes(ps) + b'\x00' + msg_bytes
    return base64.b64encode(pow(int.from_bytes(eb, 'big'), e, n).to_bytes(k, 'big')).decode()


# ---------------------------------------------------------------- protobuf（最小编解码）
def _HY_pb_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _HY_pb_field_varint(num, v):
    return _HY_pb_varint((num << 3) | 0) + _HY_pb_varint(v)


def _HY_pb_field_bytes(num, data):
    if isinstance(data, str):
        data = data.encode('utf-8')
    return _HY_pb_varint((num << 3) | 2) + _HY_pb_varint(len(data)) + data


def _HY_pb_read_varint(data, i):
    r = 0
    s = 0
    while True:
        b = data[i]
        i += 1
        r |= (b & 0x7F) << s
        if not (b & 0x80):
            return r, i
        s += 7


def _HY_pb_parse(data):
    """返回 {field_num: [(wire_type, value), ...]}。wire 0=varint，2=bytes，5=32bit，1=64bit。"""
    fields = {}
    i = 0
    n = len(data)
    while i < n:
        tag, i = _HY_pb_read_varint(data, i)
        num = tag >> 3
        wt = tag & 7
        if wt == 0:
            v, i = _HY_pb_read_varint(data, i)
            fields.setdefault(num, []).append((0, v))
        elif wt == 2:
            ln, i = _HY_pb_read_varint(data, i)
            v = data[i:i + ln]
            i += ln
            fields.setdefault(num, []).append((2, v))
        elif wt == 5:
            v = data[i:i + 4]
            i += 4
            fields.setdefault(num, []).append((5, v))
        elif wt == 1:
            v = data[i:i + 8]
            i += 8
            fields.setdefault(num, []).append((1, v))
        else:
            raise ValueError('unknown wire type %d' % wt)
    return fields


def _HY_pb_str(fields, num, default=''):
    v = fields.get(num)
    if not v:
        return default
    return v[0][1].decode('utf-8', 'replace')


def _HY_pb_int(fields, num, default=0):
    v = fields.get(num)
    if not v:
        return default
    return v[0][1]


def _HY_pb_bytes(fields, num, default=b''):
    v = fields.get(num)
    if not v:
        return default
    return v[0][1]


def _HY_rand_str(n):
    """Java f(n)：n-1 个随机字母数字 + "="。"""
    return ''.join(random.choice(_HY_ALNUM) for _ in range(n - 1)) + '='


# 分类接口空回包时的硬编码兜底（照抄 Java safeCategoryResp）
_HY_FALLBACK_CATEGORIES = [
    {"id": 20, "name": "电影", "converUrl": json.dumps({"class": "喜剧,爱情,恐怖,动作,科幻,剧情,战争,警匪,犯罪,动画,奇幻,武侠,冒险,枪战,恐怖,悬疑,惊悚,经典,青春,文艺,微电影,古装,历史,运动,农村,儿童,网络电影", "area": "大陆,香港,台湾,美国,法国,英国,日本,韩国,德国,法国,印度,意大利,西班牙,加拿大,其他", "lang": "国语,英语,粤语,闽南语,韩语,日语,法语,德语,其它", "year": "2027,2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010", "extend_sort": "最新,最热,好评"}, ensure_ascii=False)},
    {"id": 21, "name": "剧集", "converUrl": json.dumps({"class": "古装,战争,青春,偶像,喜剧,家庭,犯罪,动作,奇幻,剧情,历史,经典,乡村,情景,商战,网剧,其他", "area": "内地,韩国,香港,台湾,日本,美国,法国,英国,新加坡,其他", "lang": "国语,英语,粤语,闽南语,韩语,日语,其它", "year": "2027,2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010,2009,2008,2007,2006,2005,2004,2003,2002,2001,2000", "extend_sort": "最新,最热,好评"}, ensure_ascii=False)},
    {"id": 22, "name": "综艺", "converUrl": json.dumps({"class": "选秀,情感,访谈,播报,旅游,音乐,美食,纪实,曲艺,生活,游戏互动,财经,求职", "area": "内地,港台,日韩,欧美", "lang": "国语,英语,粤语,闽南语,韩语,日语,其它", "year": "2027,2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016,2015,2014,2013,2012,2011,2010", "extend_sort": "最新,最热,好评"}, ensure_ascii=False)},
    {"id": 23, "name": "动漫", "converUrl": json.dumps({"year": "2027,2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016", "extend_sort": "最新,最热,好评"}, ensure_ascii=False)},
    {"id": 24, "name": "短剧", "converUrl": json.dumps({"class": "重生民国,穿越年代,现代言情,反转爽文,女恋总裁,闪婚离婚,都市脑洞,古装仙侠,其它", "year": "2027,2026,2025,2024,2023,2022,2021,2020,2019,2018,2017,2016", "extend_sort": "最新,最热,好评"}, ensure_ascii=False)},
    {"id": 26, "name": "漫剧", "converUrl": "{}", "typeMid": 1, "typeSort": 5, "typePid": 0},
]


class Spider(Spider):
    def __init__(self):
        self.host = ""
        self.pubkey = ""
        self.data_key = ""
        self.data_iv = ""
        self.pkg = ""
        self.app_name = ""
        self.version = ""
        self.decrypt = "0"
        self.site = ""
        self.server_pubkey = ""
        self._rsa_cache = {}

    # ---------------------------------------------------------------- init
    def init(self, extend=""):
        try:
            ext = (extend or "").strip()
            if ext.startswith("{"):
                obj = json.loads(ext)
                self.host = obj.get("host", "") or ""
                self.pubkey = obj.get("publicKey", "") or ""
                self.data_key = obj.get("dataKey", "") or ""
                self.data_iv = obj.get("dataIv", "") or ""
                self.pkg = obj.get("pkg", "") or ""
                self.app_name = obj.get("appName", "") or ""
                self.version = obj.get("version", "") or ""
                self.decrypt = str(obj.get("decrypt", "0"))
                self.site = obj.get("site", "") or ""
        except Exception:
            pass
        if not self.pubkey:
            self.pubkey = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCr8SzZhjYy+rsya1K09t8d2K50pWFoBkgUqMpKOiW+3IEVKd4eTdvg9RSOjQ82kypL6R9BnsmrS1V8s4PVDwjQbUtYhTPPC9Hz16qY7rpD6m0d2vr09/UpWQ5uOy9PR0QTrsioveZ+DIe9jc3C+zBCu/kZSY/R8stwJoiitki3gwIDAQAB"
        if not self.data_key:
            self.data_key = "V04XQZNYRWN6T0JODZFIAG5CTZB3PT0="
        if not self.data_iv:
            self.data_iv = "OC1A06E197EF10CF3F6058CA7A803B5E"
        if not self.pkg:
            self.pkg = "com.lxf.sncgtzxyx"
        if not self.app_name:
            self.app_name = "华谊"
        if not self.version:
            self.version = "6.0.0.1"
        if not self.site:
            self.site = _HY_SITE
        self._resolve_host()
        self._handshake()

    def getName(self):
        return "华谊"

    # ---------------------------------------------------------------- 联网
    def _get(self, url, headers):
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=_HY_TIMEOUT) as r:
                return r.read()
        except Exception:
            return None

    def _post(self, url, body, headers):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=_HY_TIMEOUT) as r:
                return r.read()
        except Exception:
            return None

    # ---------------------------------------------------------------- host 与握手
    def _resolve_host(self):
        """取 site 的 domain 当 host；site 抓不到（它约三分之一概率回空）就用硬编码兜底。"""
        if self.host:
            return
        try:
            raw = self._get(self.site, {"User-Agent": "okhttp/3.12.1"})
            if raw:
                obj = json.loads(raw.decode("utf-8", "replace"))
                domain = (obj.get("domain") or "").strip()
                if domain:
                    self.host = domain
                    return
        except Exception:
            pass
        self.host = _HY_FALLBACK_HOST

    def _rsa(self, b64):
        if b64 not in self._rsa_cache:
            self._rsa_cache[b64] = _HY_rsa_pub_from_b64(b64)
        return self._rsa_cache[b64]

    def _handshake(self):
        """RSA 握手换服务器公钥（POST /api/v5/find/app/zone）。失败不抛错，后续调用会懒重试。"""
        if self.server_pubkey or not self.host:
            return
        try:
            n, e = self._rsa(self.pubkey)
            ts = int(time.time() * 1000)
            rs = _HY_rand_str(16)
            sign = _HY_rsa_encrypt_b64((str(ts) + rs).encode("utf-8"), n, e)
            body = b""
            body += _HY_pb_field_varint(1, ts)
            body += _HY_pb_field_bytes(2, sign)
            body += _HY_pb_field_bytes(3, _HY_rand_str(16))
            body += _HY_pb_field_bytes(4, rs)
            body += _HY_pb_field_bytes(5, _HY_rand_str(16))
            raw = self._post(self.host + "/api/v5/find/app/zone", body, self._headers_c(self.pubkey))
            if not raw:
                return
            code, _msg, data = self._api_result(raw)
            if code != 200 or not data:
                return
            rf = _HY_pb_parse(data)
            srv = _HY_pb_str(rf, 2) + _HY_pb_str(rf, 3) + _HY_pb_str(rf, 4) + _HY_pb_str(rf, 5)
            if srv:
                self.server_pubkey = srv
        except Exception:
            pass

    def _ensure_handshake(self):
        if not self.server_pubkey:
            self._handshake()

    # ---------------------------------------------------------------- 设备 JSON 与请求头
    def _device_json(self):
        u = str(uuid.uuid4()).replace("-", "").upper()
        return {
            "country": "CN", "vName": self.version, "cpuId": "MT6893Z%2FCZA", "young": 0,
            "facturer": "Xiaomi", "pkg": self.pkg, "uuid": u, "resolution": "1080x2272",
            "mac": "02%3A00%3A00%3A00%3A00%3A00", "abid": "397", "model": "Redmi Note 9 Pro",
            "plat": "android", "udid": u, "dpi": "440", "net": "1", "lang": "zh",
            "brand": "Redmi", "density": "2.75", "appName": self.app_name, "cpu": "arm64-v8a",
            "chid": "10000", "carrier": "%E8%81%94%E9%80%9A", "_vOsCode": 30,
            "vOs": "11", "v": 1, "tenantId": "", "vApp": self.version.replace(".", ""),
            "device": 0, "androidID": "a1b2c3d4e5f60708",
        }

    def _params_data(self, dj):
        raw = json.dumps(dj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        key = _HY_CKEY.encode("utf-8")
        return _HY_aes_cbc_encrypt(raw, key, key).hex()

    def _headers_c(self, pubkey_b64=None):
        """protobuf 接口的头：publicParams 里是带 RSA 签名的设备 JSON（AES-CBC hex）。"""
        pub = pubkey_b64 or self.server_pubkey or self.pubkey
        dj = self._device_json()
        try:
            n, e = self._rsa(pub)
            ts = int(time.time() * 1000)
            rs = _HY_rand_str(16)
            vapp = dj.get("vApp", "3019")
            sig = _HY_rsa_encrypt_b64((str(ts) + rs + vapp).encode("utf-8"), n, e)
            enc = _HY_aes_ecb_encrypt_b64((str(ts) + rs).encode("utf-8"), self.data_iv.encode("utf-8"))
            dj["sig"] = sig
            dj["random_str"] = rs
            dj["timestamp"] = ts
            dj["sig2"] = enc[:8]
            dj["sig3"] = enc[8:]
        except Exception:
            pass
        return {
            "User-Agent": "okhttp/3.12.1",
            "Accept": "application/x-protobuf",
            "Content-Type": "application/x-protobuf",
            "publicParams": json.dumps({"paramsData": self._params_data(dj)}, separators=(",", ":")),
        }

    def _headers_e(self):
        """JSON 接口的头：publicParams 里只有设备 JSON（AES-CBC hex），无签名。"""
        return {
            "User-Agent": "okhttp/3.12.1",
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "publicParams": json.dumps({"paramsData": self._params_data(self._device_json())}, separators=(",", ":")),
        }

    # ---------------------------------------------------------------- protobuf 请求体与回包
    def _secure(self, params):
        """SecureRequest protobuf：查询串+时间戳 AES-ECB 加密后拆两段。"""
        ts = int(time.time() * 1000)
        r8 = _HY_rand_str(8)
        f20 = _HY_rand_str(20)
        qs = "&".join("%s=%s" % (k, v) for k, v in params.items() if v is not None and v != "")
        plain = (qs + str(ts)).encode("utf-8")
        enc = _HY_aes_ecb_encrypt_b64(plain, self.data_key.encode("utf-8"))
        combined = r8 + enc
        body = b""
        body += _HY_pb_field_bytes(1, combined[:20])
        body += _HY_pb_field_bytes(2, combined[20:])
        body += _HY_pb_field_bytes(3, f20)
        body += _HY_pb_field_varint(4, ts)
        body += _HY_pb_field_bytes(5, r8)
        return body

    def _api_result(self, raw):
        """ApiResult protobuf -> (code, msg, data)。"""
        f = _HY_pb_parse(raw)
        return _HY_pb_int(f, 1, 0), _HY_pb_str(f, 2, ""), _HY_pb_bytes(f, 3, b"")

    def _proto_post(self, path, params):
        """protobuf 接口通用 POST，返回 data 字节；失败回 None。"""
        self._ensure_handshake()
        if not self.host:
            return None
        body = self._secure(params)
        raw = self._post(self.host + path, body, self._headers_c())
        if not raw:
            return None
        try:
            code, _msg, data = self._api_result(raw)
        except Exception:
            return None
        if code != 200:
            return None
        return data

    # ---------------------------------------------------------------- 列表解析
    def _bean_to_vod(self, bean_bytes):
        """DramaBean protobuf -> 壳子卡片。"""
        bf = _HY_pb_parse(bean_bytes)
        pic = ""
        if 2 in bf:
            cf = _HY_pb_parse(bf[2][0][1])
            pic = _HY_pb_str(cf, 2)
        return {
            "vod_id": str(_HY_pb_int(bf, 3, 0)),
            "vod_name": _HY_pb_str(bf, 5),
            "vod_pic": pic,
            "vod_remarks": _HY_pb_str(bf, 13),
        }

    def _page_to_list(self, data):
        """DramaBeanPage protobuf -> (vod 列表, total)。"""
        pf = _HY_pb_parse(data)
        total = _HY_pb_int(pf, 16, 0)
        lst = []
        for b in pf.get(1, []):
            try:
                lst.append(self._bean_to_vod(b[1]))
            except Exception:
                continue
        return lst, total

    # ---------------------------------------------------------------- 六接口
    def homeContent(self, filter):
        cats = []
        filters = {}
        try:
            raw = self._get(self.host + "/api/v3/drama/getCategory?orderBy=type_id", self._headers_e())
            data = []
            if raw:
                try:
                    obj = json.loads(raw.decode("utf-8", "replace"))
                    data = obj.get("data") or []
                except Exception:
                    data = []
            if not data:
                data = _HY_FALLBACK_CATEGORIES
            for c in data:
                name = str(c.get("name", ""))
                if name == "公告":
                    continue
                tid = str(c.get("id", ""))
                cats.append({"type_id": tid, "type_name": name})
                cv = c.get("converUrl", "") or ""
                try:
                    cvj = json.loads(cv) if isinstance(cv, str) else cv
                except Exception:
                    cvj = {}
                rows = []
                for key in _HY_FILTER_KEYS:
                    val = cvj.get(key, "") or ""
                    if not val:
                        continue
                    opts = [{"n": x, "v": x} for x in str(val).split(",") if x]
                    if opts:
                        rows.append({"key": key, "name": key, "value": opts})
                if rows:
                    filters[tid] = rows
        except Exception:
            pass
        return {"class": cats, "filters": filters}

    def homeVideoContent(self):
        try:
            raw = self._get(self.host + "/api/ex/v3/security/tag/list", self._headers_e())
            if not raw:
                return {"list": []}
            obj = json.loads(raw.decode("utf-8", "replace"))
            data = obj.get("data")
            if not data:
                return {"list": []}
            if isinstance(data, str):
                if self.decrypt != "0":
                    try:
                        data = _HY_aes_ecb_decrypt_str(data, self.data_key.encode("utf-8"))
                        data = _HY_aes_ecb_decrypt_str(data, self.data_iv.encode("utf-8"))
                    except Exception:
                        return {"list": []}
                data = json.loads(data)
            lst = []
            for g in data:
                for s in (g.get("sections") or []):
                    for v in (s.get("vodList") or []):
                        try:
                            ci = v.get("coverImage") or {}
                            lst.append({
                                "vod_id": str(v.get("id", "")),
                                "vod_name": v.get("name", ""),
                                "vod_pic": ci.get("path", "") or "",
                                "vod_remarks": v.get("remark", "") or "",
                            })
                        except Exception:
                            continue
            return {"list": lst}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        ext = extend or {}
        params = {
            "pagesize": "21",
            "typeId1": str(tid),
            "page": str(pg),
            "vodOrderBy": ext.get("extend_sort", "最新") or "最新",
            "vodArea": ext.get("area", "") or "",
            "vodLang": ext.get("lang", "") or "",
            "vodClass": ext.get("class", "") or "",
            "vodYear": ext.get("year", "") or "",
        }
        data = self._proto_post("/api/proto/v5/drama/category", params)
        if not data:
            return {"list": [], "page": int(pg or 1), "pagecount": 1}
        try:
            lst, total = self._page_to_list(data)
        except Exception:
            return {"list": [], "page": int(pg or 1), "pagecount": 1}
        page = int(pg or 1)
        pagecount = (total + 20) // 21 if total > 0 else 1
        return {"list": lst, "page": page, "pagecount": pagecount}

    def detailContent(self, ids):
        try:
            vid = ids[0]
        except Exception:
            return {"list": []}
        data = self._proto_post("/api/proto/v5/drama/getDetail", {"id": str(vid)})
        if not data:
            return {"list": []}
        try:
            df = _HY_pb_parse(data)
        except Exception:
            return {"list": []}
        pic = ""
        if 2 in df:
            try:
                cf = _HY_pb_parse(df[2][0][1])
                pic = _HY_pb_str(cf, 2)
            except Exception:
                pic = ""
        groups = {}
        order = []
        for v in df.get(29, []):
            try:
                vf = _HY_pb_parse(v[1])
            except Exception:
                continue
            src_cn = _HY_pb_str(vf, 10) or "模糊"
            src = _HY_pb_str(vf, 9)
            title = _HY_pb_str(vf, 2)
            path = _HY_pb_str(vf, 4)
            if not path:
                continue
            if _HY_DIRECT_RE.match(path):
                play_id = path
            else:
                play_id = base64.b64encode(json.dumps(
                    {"vodPlayFrom": src, "playUrl": path}, ensure_ascii=False).encode("utf-8")).decode()
            if src_cn not in groups:
                groups[src_cn] = []
                order.append(src_cn)
            groups[src_cn].append("%s$%s" % (title, play_id))
        play_from = "$$$".join(order)
        play_url = "$$$".join("#".join(groups[k]) for k in order)
        vod = {
            "vod_id": str(vid),
            "vod_name": _HY_pb_str(df, 9),
            "vod_pic": pic,
            "vod_actor": _HY_pb_str(df, 25),
            "vod_director": "",
            "vod_area": _HY_pb_str(df, 1),
            "vod_year": str(_HY_pb_int(df, 18, 0)),
            "vod_remarks": _HY_pb_str(df, 26),
            "vod_content": _HY_pb_str(df, 6),
            "vod_tag": _HY_pb_str(df, 13),
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        data = self._proto_post("/api/proto/v5/drama/search", {
            "searchKeys": key, "page": str(pg), "pagesize": "21",
        })
        if not data:
            return {"list": []}
        try:
            lst, _total = self._page_to_list(data)
        except Exception:
            return {"list": []}
        return {"list": lst}

    def playerContent(self, flag, id, vipFlags):
        if _HY_DIRECT_RE.match(id or ""):
            return {"parse": 0, "url": id, "header": "{}"}
        try:
            obj = json.loads(base64.b64decode(id).decode("utf-8", "replace"))
        except Exception:
            return {"parse": 0, "url": "", "header": "{}"}
        params = {}
        for k, v in obj.items():
            params[str(k)] = str(v)
        data = self._proto_post("/api/proto/v5/videoUsableUrl", params)
        if not data:
            return {"parse": 0, "url": "", "header": "{}"}
        try:
            pf = _HY_pb_parse(data)
        except Exception:
            return {"parse": 0, "url": "", "header": "{}"}
        play_url = _HY_pb_str(pf, 1)
        headers = {}
        for h in pf.get(6, []):
            try:
                ef = _HY_pb_parse(h[1])
                k = _HY_pb_str(ef, 1)
                v = _HY_pb_str(ef, 2)
                if k:
                    headers[k] = v
            except Exception:
                continue
        return {"parse": 0, "url": play_url, "header": json.dumps(headers, ensure_ascii=False)}
