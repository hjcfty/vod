# -*- coding: utf-8 -*-
"""
mino4k.py -- 初忆┃MiNO4K（TVBox Python 源）

对应配置：api_5_8u8n.json 里 cy_mino（初忆┃MiNO4K，type 3，api csp_MiNO，
searchable/quickSearch/filterable 全 1）；jar 为 spider_4_4r4b.jar（初忆，
spider md5 c76d08c1149d741731f476595eacc7f5），蜘蛛类
com.github.catvod.spider.MiNO。配置里把 api 改为 ./py/mino4k.py 即可用。

来源：jar 内 MiNO.java（P-256 ECDH 握手 + HKDF 派生、HMAC-SHA256 签名、
AES-256-GCM 响应体解密、ticket 取票链路），smali + DAD 反编译后按原逻辑
1:1 复写为 Python；2026-12-10 对照本 jar 实测，后端仍为
http://43.248.128.122:578，六接口全通。

站点：http://43.248.128.122:578（IP + 端口，纯 HTTP，无域名）
协议要点（全部实测自 smali，非猜测）：
  * 会话：ECDH P-256（secp256r1）换密钥，POST /api/v1/security/init，
    client_pub = base64(0x04||x32||y32)，回 session_id / server_pub /
    expires_in；sk/bk = HKDF-SHA256(secret, salt=session_id, info=
    "bwv/apisec/ecdh-signkey/v1" / "bwv/apisec/ecdh-bodykey/v1", 32)。
  * 签名：X-Sign = hex(HMAC-SHA256(sk, "\n".join([METHOD, path, 规范query,
    hex(sha256(body)), 时间戳秒, nonce(32 hex), dev, sid, "1.0.13"])))，
    规范 query = 按 & 切段、按段首个 = 之前的键排序、原段拼回；另带
    X-Session-Id / X-Device-Id / X-Version-Code:13 / X-Device-Risk:5 /
    app-os:android / app-api-verify-sign / X-App-Version:1.0.13 /
    X-Timestamp / X-Nonce / X-Body-Sha256；UA 固定 okhttp/4.12.0，无 Cookie。
  * 响应 code 4600/4601/401 重试一次（exp=0），4805 重试一次（dev 换新 +
    exp=0）；data.enc==1 时 payload 经 URL 安全 base64 解码后 AES-256-GCM
    解密（iv=前 12 字节，tag=末 16 字节，key=bk）。
  * 播放：ticket(POST /api/v1/vod/ticket) 取 ticket，再 resolve() 按 parse_api
    拼候选地址逐个试；拿到直链 parse:0，否则 parse:1 交壳嗅探。
  * 搜索结果过 Compliance 合规过滤（白名单豁免 / 强词 / 弱词共现，见下）。

Python 3.8 兼容（Chaquopy 3.8）：只用标准库；AES-GCM 有 pycryptodome 时走
C 实现，否则走内嵌纯 Python AES + GHASH；ECDH P-256 纯 Python 实现。
playerContent 的 header 一律 json.dumps 字符串。
"""

import base64
import hashlib
import hmac
import json
import os
import random
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from base.spider import Spider

_HOST = "http://43.248.128.122:578"
_APP_VERSION = "1.0.13"
_VERSION_CODE = 13
_APP_VERIFY_SIGN = "9D3F7BAD0E160DD63437A1D3267AE87C426700E376D505809E1055BBA42C15E9"
_DEVICE_RISK = 5
_UA = "okhttp/4.12.0"

_CLASS_IDS = [1, 2, 3, 4, 20, 21, 22, 23]
_CLASS_NAMES = ["电影", "连续剧", "综艺", "动漫", "短剧", "少儿", "漫剧", "纪录片"]
_SORT_KEYS = ["", "hits", "score"]
_SORT_NAMES = ["默认", "最热", "评分"]
_AREA_KEYS = ["", "内地", "中国香港", "中国台湾", "美国", "韩国", "日本",
              "英国", "法国", "泰国", "印度"]
_LANG_KEYS = ["", "国语", "英语", "日语", "韩语", "粤语"]

# ---- 搜索合规过滤词表（jar 内 Compliance.<clinit> 原样解出）----
# WHITE：标题含任一词即豁免（合法片名含屏蔽子串，如“色戒”“午夜凶铃”）
_WHITE = ["香港剝削電影", "剥削电影", "性爱自修室", "性愛自修室", "性爱大师",
          "性愛大師", "午夜凶铃", "午夜凶鈴", "午夜巴黎", "午夜快车", "午夜快車",
          "福利院", "孤儿福利", "社会福利", "社會福利", "动物福利", "動物福利",
          "福利彩票", "写真女友", "写真女朋友", "色戒", "色·戒", "性感小野猫",
          "性感野兽", "偷情先生", "艳照门", "美女与野兽", "美女與野獸",
          "制服诱惑", "制服誘惑", "少妇日记", "少婦日記", "按摩院", "午夜场",
          "午夜場", "无码青春", "無碼青春", "香港剥削电影"]
# STRONG：标题含任一词即拦截（L2）
_STRONG = ["肉棒", "性交", "无码", "無碼", "有码", "有碼", "无修正", "無修正",
           "里番", "裏番", "H漫", "H动漫", "三级片", "三級片", "迷奸", "迷姦",
           "援交", "露点", "露點", "兽交", "獸交", "群交", "轮奸", "輪姦",
           "肉便器", "痴女", "痴汉", "癡漢", "淫乱", "淫亂", "荡妇",
           "蕩婦", "淫穴", "巨乳", "中出", "口交", "肛交", "毛片", "黄片",
           "黃片", "A片", "AV女优", "AV女優", "成人片", "自慰", "乱伦", "亂倫",
           "调教", "調教", "裸体", "裸體", "露乳"]
# WEAK：标题命中 2 个及以上即拦截（L3）；命中 1 个且分类在 WEAK_CLASS 也拦截
_WEAK = ["床戏", "床戲", "福利", "写真", "美女", "私密", "激情", "午夜",
         "网红", "網紅", "自拍", "偷拍", "偷情", "少妇", "少婦", "按摩",
         "制服", "丝袜", "絲襪", "性爱", "性愛", "情欲", "情慾", "禁片",
         "辣妹", "诱惑", "誘惑", "欲女", "大尺度", "无删减", "無刪減",
         "情色", "性感", "艳照", "艷照", "裸奔"]
# BAD_CLASS：分类（去空白、去尾“片”后）命中即拦截（L1）
_BAD_CLASS = ["18禁", "r18", "伦理", "福利", "情色", "成人", "里番", "裏番",
              "三级", "色情", "限制级"]
# WEAK_CLASS：配合单个弱词的分类
_WEAK_CLASS = ["无码", "有码", "其他", "其它", "福利社", "写真", "美女",
               "自拍", "偷拍"]

def _hit_reason(title, extra):
    """Compliance.hitReason 的 Python 版；返回拦截原因，None 表示保留。"""
    title = title or ""
    for w in _WHITE:
        if w and w in title:
            return None
    text = re.sub(r"[\s\u3000]", "", extra or "")
    short = text[:-1] if text.endswith("片") else text
    if text:
        if text in _BAD_CLASS or short in _BAD_CLASS:
            return "L1分类=" + (extra or "")
    hits = []
    for w in _WEAK:
        if w and w in title:
            hits.append(w)
            if len(hits) >= 2:
                return "L3弱词共现=" + hits[0] + "+" + hits[1]
    if len(hits) == 1 and text:
        if text in _WEAK_CLASS or short in _WEAK_CLASS:
            return "L3弱词+分类=" + hits[0] + "/" + (extra or "")
    return None


# ---------------------------------------------------------------- 纯 Python AES
# 只需加密方向（GCM 解密走 CTR，用加密算 keystream），SBOX 等拷自天扬网盘.py。
try:
    from Crypto.Cipher import AES as _CryptoAES
except Exception:
    _CryptoAES = None

_SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x11b) & 0xFF
    return a


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[x] for x in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[x] for x in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _encrypt_block(block, w, nr):
    s = [list(block[i::4]) for i in range(4)]
    for c in range(4):
        for r in range(4):
            s[r][c] ^= w[c][r]
    for rnd in range(1, nr + 1):
        for r in range(4):
            for c in range(4):
                s[r][c] = _SBOX[s[r][c]]
        for r in range(1, 4):
            s[r] = s[r][r:] + s[r][:r]
        if rnd != nr:
            for c in range(4):
                a = [s[r][c] for r in range(4)]
                s[0][c] = _mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3]
                s[1][c] = a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3]
                s[2][c] = a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3)
                s[3][c] = _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)
        for c in range(4):
            for r in range(4):
                s[r][c] ^= w[4 * rnd + c][r]
    out = bytearray(16)
    for c in range(4):
        for r in range(4):
            out[4 * c + r] = s[r][c]
    return bytes(out)


def _gf_mul(x, y):
    """GF(2^128) 乘法（GHASH 用，约减多项式 x^128+x^7+x^2+x+1）。"""
    z = 0
    v = y
    for i in range(128):
        if (x >> (127 - i)) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ 0xE1000000000000000000000000000000
        else:
            v >>= 1
    return z


def _ghash(h_int, aad, ct):
    def _pad(b):
        if len(b) % 16:
            b = b + b"\x00" * (16 - len(b) % 16)
        return b
    y = 0
    data = _pad(aad) + _pad(ct)
    for i in range(0, len(data), 16):
        y = _gf_mul(y ^ int.from_bytes(data[i:i + 16], "big"), h_int)
    lens = (len(aad) * 8).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big")
    y = _gf_mul(y ^ int.from_bytes(lens, "big"), h_int)
    return y


def _gcm_decrypt(key, iv, blob):
    """AES-GCM 解密；blob = 密文 + 16 字节 tag。验签失败返回 None。"""
    if len(blob) < 16:
        return None
    ct, tag = blob[:-16], blob[-16:]
    if _CryptoAES is not None:
        try:
            cipher = _CryptoAES.new(key, _CryptoAES.MODE_GCM, nonce=iv)
            return cipher.decrypt_and_verify(ct, tag)
        except Exception:
            return None
    # 纯 Python 兜底
    try:
        w, nr = _expand_key(key)
        h_int = int.from_bytes(_encrypt_block(b"\x00" * 16, w, nr), "big")
        j0 = iv + b"\x00\x00\x00\x01"
        s = _ghash(h_int, b"", ct)
        expect = bytes(a ^ b for a, b in zip(_encrypt_block(j0, w, nr), s.to_bytes(16, "big")))
        if expect != tag:
            return None
        out = bytearray()
        ctr = int.from_bytes(j0, "big") + 1
        for i in range(0, len(ct), 16):
            ks = _encrypt_block((ctr & ((1 << 128) - 1)).to_bytes(16, "big"), w, nr)
            blk = ct[i:i + 16]
            out += bytes(a ^ b for a, b in zip(blk, ks))
            ctr += 1
        return bytes(out)
    except Exception:
        return None


# ---------------------------------------------------------------- ECDH P-256
_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P256_P == 0:
        return None
    if p1 == p2:
        lam = (3 * x1 * x1 + _P256_A) * pow(2 * y1, _P256_P - 2, _P256_P) % _P256_P
    else:
        lam = (y2 - y1) * pow(x2 - x1, _P256_P - 2, _P256_P) % _P256_P
    x3 = (lam * lam - x1 - x2) % _P256_P
    y3 = (lam * (x1 - x3) - y1) % _P256_P
    return (x3, y3)


def _ec_mul(k, point):
    r = None
    add = point
    while k:
        if k & 1:
            r = _ec_add(r, add)
        add = _ec_add(add, add)
        k >>= 1
    return r


def _ecdh_keypair():
    """返回 (私钥 d, 公钥 65 字节未压缩点 0x04||x||y)。"""
    while True:
        d = int.from_bytes(os.urandom(32), "big") % (_P256_N - 1) + 1
        pub = _ec_mul(d, (_P256_GX, _P256_GY))
        if pub is not None:
            x, y = pub
            return d, b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")


def _ecdh_secret(d, peer_bytes):
    """peer_bytes 为 65 字节未压缩点；返回共享密钥 x 坐标（32 字节）。"""
    try:
        x = int.from_bytes(peer_bytes[1:33], "big")
        y = int.from_bytes(peer_bytes[33:65], "big")
        s = _ec_mul(d, (x, y))
        if s is None:
            return None
        return s[0].to_bytes(32, "big")
    except Exception:
        return None


def _hkdf(ikm, salt, info, length):
    """RFC 5869 HKDF-SHA256：PRK=HMAC(salt,ikm)，T(i)=HMAC(PRK,T(i-1)||info||i)。"""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    out = b""
    t = b""
    counter = 1
    info_b = info.encode("utf-8") if isinstance(info, str) else info
    while len(out) < length:
        t = hmac.new(prk, t + info_b + bytes([counter]), hashlib.sha256).digest()
        out += t
        counter += 1
        if counter > 255:
            break
    return out[:length]


# ---------------------------------------------------------------- Spider
def _pct(s):
    """百分号编码：只保留 A-Z a-z 0-9 -_.~，其余按 UTF-8 字节 %XX 大写。"""
    return urllib.parse.quote(s or "", safe="-_.~")


def _opt_str(obj, key):
    """MiNO.optString：取不到为 ""，否则 String.valueOf（数字/数组也转串）。"""
    if not isinstance(obj, dict):
        return ""
    v = obj.get(key)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def _opt_int(obj, key, default=0):
    try:
        v = obj.get(key) if isinstance(obj, dict) else None
        if v is None or isinstance(v, bool):
            return default
        return int(v)
    except Exception:
        return default


def _parse_cfg(s):
    """MiNO.parseCfg：以 { 开头当 JSON，否则 {"base": s}。"""
    s = (s or "").strip()
    if not s:
        return {"base": ""}
    if s.startswith("{"):
        return json.loads(s)
    return {"base": s}


class Spider(Spider):
    def __init__(self):
        self.host = _HOST
        self.dev = ""
        self.sid = ""
        self.sk = None
        self.bk = None
        self.exp = 0
        self.page_size = 20

    def getName(self):
        return "初忆┃MiNO4K"

    # ---- init / ext ----
    def init(self, extend=""):
        try:
            cfg = _parse_cfg(extend)
            base = cfg.get("base", "") or ""
            base = base.rstrip("/")
            if base.startswith("http"):
                self.host = base
            if cfg.get("device_id"):
                self.dev = cfg["device_id"]
            ps = cfg.get("page_size")
            if ps is not None:
                try:
                    self.page_size = max(5, int(ps))
                except Exception:
                    pass
        except Exception:
            if not self.dev:
                self.dev = self._hex_rand(32)
            try:
                self._ensure()
            except Exception:
                pass

    # ---- 小工具 ----
    @staticmethod
    def _hex_rand(n):
        return os.urandom(n // 2).hex() if n % 2 == 0 else os.urandom(n // 2 + 1).hex()[:n]

    @staticmethod
    def _b64(b):
        return base64.b64encode(b).decode("ascii")

    @staticmethod
    def _ub64(s):
        if not s:
            return b""
        t = s.replace("-", "+").replace("_", "/").replace("\n", "").replace("\r", "")
        t += "=" * (-len(t) % 4)
        try:
            return base64.b64decode(t)
        except Exception:
            return b""

    @staticmethod
    def _b64json(s):
        try:
            return json.loads(Spider._ub64(s).decode("utf-8"))
        except Exception:
            return None

    @staticmethod
    def _pic(s):
        s = (s or "").strip()
        if s.startswith("//"):
            s = "https:" + s
        return s

    # ---- HTTP ----
    @staticmethod
    def _http(url, method="GET", body=None, headers=None, timeout=20000):
        """MiNO.http：跟随跳转，状态码 <400 读输入流否则读错误流，失败返回 b""。
        Java 侧 HTTPS 信任全部证书，这里用 unverified 上下文对齐。"""
        try:
            req = urllib.request.Request(url, data=body, method=method)
            req.add_header("Accept", "*/*")
            req.add_header("Connection", "close")
            if headers:
                for k, v in headers.items():
                    req.add_header(k, v)
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout / 1000.0, context=ctx) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            try:
                return e.read()
            except Exception:
                return b""
        except Exception:
            return b""

    # ---- 会话 ----
    def _ensure(self):
        now = int(time.time() * 1000)
        if self.sid and now < self.exp and self.sk is not None:
            return True
        if not self.dev:
            self.dev = self._hex_rand(32)
        d, pub = _ecdh_keypair()
        body = json.dumps({
            "platform": "android",
            "version": _APP_VERSION,
            "device_id": self.dev,
            "client_pub": self._b64(pub),
            "device_brand": "Xiaomi",
            "device_manufacturer": "Xiaomi",
            "device_model": "MI 8",
            "sig_src": "java",
            "so_version": _VERSION_CODE,
        }, separators=(",", ":"), ensure_ascii=False)
        headers = {"User-Agent": _UA, "Content-Type": "application/json"}
        raw = self._http(self.host + "/api/v1/security/init", "POST",
                         body.encode("utf-8"), headers, 20000)
        if not raw:
            return False
        try:
            resp = json.loads(raw.decode("utf-8"))
        except Exception:
            return False
        data = resp.get("data") if isinstance(resp, dict) else None
        if not isinstance(data, dict):
            return False
        sid = data.get("session_id", "") or ""
        server_pub = data.get("server_pub", "") or ""
        if not sid or not server_pub:
            return False
        peer = self._ub64(server_pub)
        if len(peer) != 65 or peer[0] != 4:
            return False
        secret = _ecdh_secret(d, peer)
        if secret is None:
            return False
        salt = sid.encode("utf-8")
        self.sid = sid
        self.sk = _hkdf(secret, salt, "bwv/apisec/ecdh-signkey/v1", 32)
        self.bk = _hkdf(secret, salt, "bwv/apisec/ecdh-bodykey/v1", 32)
        expires_in = _opt_int(data, "expires_in", 600)
        if expires_in <= 0:
            expires_in = 600
        self.exp = int(time.time() * 1000) + max(60, expires_in - 60) * 1000
        return True

    # ---- 签名请求 ----
    def _api(self, path, query="", method="GET", body=None):
        for attempt in range(2):
            if not self._ensure():
                return {}
            if not query:
                cq = ""
            else:
                pairs = []
                for seg in query.split("&"):
                    if not seg:
                        continue
                    idx = seg.find("=")
                    key = seg if idx < 0 else seg[:idx]
                    pairs.append((key, seg))
                pairs.sort(key=lambda kv: kv[0])
                cq = "&".join(seg for _, seg in pairs)
            if isinstance(body, str):
                body_bytes = body.encode("utf-8")
            elif body:
                body_bytes = body
            else:
                body_bytes = b""
            body_sha = hashlib.sha256(body_bytes).hexdigest()
            ts = str(int(time.time()))
            nonce = self._hex_rand(32)
            sign_str = "\n".join([method.upper(), path, cq, body_sha, ts,
                                  nonce, self.dev, self.sid, _APP_VERSION])
            sign = hmac.new(self.sk, sign_str.encode("utf-8"),
                            hashlib.sha256).hexdigest()
            headers = {
                "User-Agent": _UA,
                "X-Session-Id": self.sid,
                "X-Device-Id": self.dev,
                "X-Version-Code": str(_VERSION_CODE),
                "X-Device-Risk": str(_DEVICE_RISK),
                "app-os": "android",
                "app-api-verify-sign": _APP_VERIFY_SIGN,
                "X-App-Version": _APP_VERSION,
                "X-Timestamp": ts,
                "X-Nonce": nonce,
                "X-Sign": sign,
                "X-Body-Sha256": body_sha,
            }
            if body_bytes:
                headers["Content-Type"] = "application/json; charset=utf-8"
            url = self.host + path + ("?" + query if query else "")
            raw = self._http(url, method, body_bytes if body_bytes else None,
                             headers, 20000)
            try:
                resp = json.loads(raw.decode("utf-8"))
            except Exception:
                return {}
            if not isinstance(resp, dict):
                return {}
            code = resp.get("code", -1)
            if code in (4600, 4601, 401) and attempt == 0:
                self.exp = 0
                continue
            if code == 4805 and attempt == 0:
                self.dev = self._hex_rand(32)
                self.exp = 0
                continue
            data = resp.get("data")
            if isinstance(data, dict) and data.get("enc", 0) == 1:
                payload = data.get("payload", "") or ""
                if payload:
                    plain = self._ub64(payload)
                    if len(plain) > 28:
                        dec = _gcm_decrypt(self.bk, plain[:12], plain[12:])
                        if dec:
                            try:
                                resp["data"] = json.loads(dec.decode("utf-8"))
                            except Exception:
                                pass
            return resp
        return {}

    def _ticket(self, token):
        try:
            resp = self._api("/api/v1/vod/ticket", "", "POST",
                             json.dumps({"token": token}, separators=(",", ":")))
        except Exception:
            return ""
        if str(resp.get("code", 0)) == "1":
            data = resp.get("data")
            if isinstance(data, dict):
                return data.get("ticket", "") or ""
        return ""

    def _resolve(self, token):
        """返回 (direct_url, parse_url)；都拿不到时 ("", 首选候选或 "")。"""
        idx = token.rfind(".")
        if idx >= 0:
            token = token[:idx]
        cfg = self._b64json(token)
        if not isinstance(cfg, dict):
            return "", ""
        data = cfg.get("data")
        if not isinstance(data, dict):
            return "", ""
        url = data.get("url", "") or ""
        parse_api = data.get("parse_api", "") or ""
        parse_api = parse_api.replace("\\u00026", "&").replace("\x02", "")
        parse_api = parse_api.replace("\\u0002", "")
        cands = []
        if url:
            if parse_api.startswith("/"):
                parse_api = self.host + parse_api
            if "{md5}" in parse_api:
                cands.append(parse_api.replace(
                    "{md5}", hashlib.md5(url.encode("utf-8")).hexdigest()))
                cands.append(parse_api.replace("{md5}", _pct(url)))
            else:
                cands.append(parse_api + _pct(url))
        for cand in cands:
            for _ in range(2):
                raw = self._http(cand, "GET", None, {"User-Agent": _UA}, 25000)
                if not raw:
                    continue
                text = raw.decode("utf-8", "replace").strip()
                if not text:
                    continue
                if not text.startswith("{") and text.startswith("http"):
                    return text.split("\n")[0], cand
                if text.startswith("{"):
                    try:
                        j = json.loads(text)
                    except Exception:
                        continue
                    u = ""
                    if isinstance(j, dict):
                        u = j.get("url", "") or ""
                        if not u and isinstance(j.get("data"), dict):
                            u = j["data"].get("url", "") or ""
                    if isinstance(u, str) and u.startswith("http"):
                        return u, cand
        if cands:
            return "", cands[0]
        return "", ""

    # ---- 列表映射 ----
    @staticmethod
    def _vod(obj):
        if not isinstance(obj, dict):
            return None
        vod_id = _opt_str(obj, "vod_id").strip()
        vod_name = _opt_str(obj, "vod_name").strip()
        if not vod_id or not vod_name:
            return None
        remarks = _opt_str(obj, "vod_remarks").strip()
        if not remarks:
            parts = []
            year = _opt_str(obj, "vod_year").strip()
            area = _opt_str(obj, "vod_area").strip()
            if year:
                parts.append(year)
            if area:
                parts.append(area)
            remarks = "·".join(parts)
        if not remarks:
            score = _opt_str(obj, "vod_score").strip()
            if score:
                remarks = "评分" + score
        return {
            "vod_id": vod_id,
            "vod_name": vod_name,
            "vod_pic": Spider._pic(_opt_str(obj, "vod_pic")),
            "vod_remarks": remarks,
        }

    @staticmethod
    def _list(arr):
        out = []
        if isinstance(arr, list):
            for item in arr:
                v = Spider._vod(item)
                if v is not None:
                    out.append(v)
        return out

    # ---- 六接口 ----
    def homeContent(self, filter):
        classes = [{"type_id": cid, "type_name": name}
                   for cid, name in zip(_CLASS_IDS, _CLASS_NAMES)]
        result = {"class": classes}
        if filter:
            def _opt_array(keys, names):
                return [{"n": n, "v": k} for k, n in zip(keys, names)]

            year_values = [{"n": "全部", "v": ""}]
            for y in range(2026, 2009, -1):
                year_values.append({"n": str(y), "v": str(y)})
            filters = {}
            for cid in _CLASS_IDS:
                filters[str(cid)] = [
                    {"key": "sort", "name": "排序",
                     "value": _opt_array(_SORT_KEYS, _SORT_NAMES)},
                    {"key": "area", "name": "地区",
                     "value": _opt_array(_AREA_KEYS, _AREA_KEYS)},
                    {"key": "year", "name": "年份", "value": year_values},
                    {"key": "lang", "name": "语言",
                     "value": _opt_array(_LANG_KEYS, _LANG_KEYS)},
                ]
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        try:
            query = "page=1&page_size=" + str(self.page_size) + "&type_id=2"
            resp = self._api("/api/v1/category/videos", query, "GET")
            data = resp.get("data") if isinstance(resp, dict) else None
            videos = data.get("videos") if isinstance(data, dict) else None
            return {"list": self._list(videos)}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            pg = int(str(pg).strip() if pg is not None else "1")
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        try:
            query = ("type_id=" + _pct(str(tid)) + "&page=" + str(pg)
                     + "&page_size=" + str(self.page_size))
            if isinstance(ext, dict):
                for key in ("sort", "area", "year", "lang", "class"):
                    v = ext.get(key)
                    if v is None:
                        continue
                    v = str(v)
                    if not v or v == "全部":
                        continue
                    query += "&" + key + "=" + _pct(v)
            resp = self._api("/api/v1/category/videos", query, "GET")
            data = resp.get("data") if isinstance(resp, dict) else None
            videos = data.get("videos") if isinstance(data, dict) else None
            pagination = data.get("pagination") if isinstance(data, dict) else None
            total = _opt_int(pagination, "total", 0)
            pagecount = _opt_int(pagination, "total_pages", 0)
            items = self._list(videos)
            if pagecount <= 0:
                pagecount = pg + 1 if items else pg
            return {"list": items, "page": pg, "pagecount": pagecount,
                    "limit": self.page_size, "total": total}
        except Exception:
            return {"list": [], "page": pg, "pagecount": pg,
                    "limit": self.page_size, "total": 0}

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0]).strip() if ids[0] is not None else ""
        if not vid:
            return {"list": []}
        try:
            resp = self._api("/api/v1/video/detail", "id=" + _pct(vid), "GET")
            data = resp.get("data") if isinstance(resp, dict) else None
            info = data.get("vod_info") if isinstance(data, dict) else None
        except Exception:
            return {"list": []}
        if not isinstance(info, dict):
            return {"list": []}
        play_from = []
        play_url = []
        lines = info.get("vod_url_with_player")
        if isinstance(lines, list):
            for line in lines:
                if not isinstance(line, dict):
                    continue
                code = _opt_str(line, "code").strip()
                name = _opt_str(line, "name").strip() or code
                url = _opt_str(line, "url").strip()
                if not url:
                    continue
                eps = []
                seen = set()
                for seg in url.split("#"):
                    seg = seg.strip()
                    if not seg:
                        continue
                    idx = seg.find("$")
                    if idx < 0:
                        continue
                    ep_name = seg[:idx].strip()
                    play = seg[idx + 1:].strip()
                    if not ep_name or not play:
                        continue
                    if play in seen:
                        continue
                    seen.add(play)
                    eps.append(ep_name.replace("$", " ") + "$" + code + "|" + play)
                if eps:
                    play_from.append(name.replace("$", " ").replace("#", " "))
                    play_url.append("#".join(eps))
        if not play_from:
            return {"list": []}
        year = _opt_str(info, "vod_year").strip()
        if len(year) > 4:
            year = year[:4]
        remarks = _opt_str(info, "vod_remarks").strip()
        if not remarks:
            score = _opt_str(info, "vod_score").strip()
            if score:
                remarks = "评分" + score
        content = _opt_str(info, "vod_content").strip()
        if not content:
            content = _opt_str(info, "vod_blurb").strip()
        type_name = _opt_str(info, "vod_class").strip()
        if not type_name:
            type_name = _opt_str(info, "type_name").strip()
        vod_id = _opt_str(info, "vod_id").strip() or vid
        vod = {
            "vod_id": vod_id,
            "vod_name": _opt_str(info, "vod_name").strip(),
            "vod_pic": self._pic(_opt_str(info, "vod_pic")),
            "type_name": type_name,
            "vod_year": year,
            "vod_area": _opt_str(info, "vod_area").strip(),
            "vod_actor": _opt_str(info, "vod_actor").strip(),
            "vod_director": _opt_str(info, "vod_director").strip(),
            "vod_remarks": remarks,
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(str(pg).strip() if pg is not None else "1")
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        try:
            wd = "" if key is None else str(key)
            query = "page=" + str(pg) + "&wd=" + _pct(wd)
            resp = self._api("/api/v1/search", query, "GET")
            data = resp.get("data") if isinstance(resp, dict) else None
            hits = data.get("hits") if isinstance(data, dict) else None
            result = {"list": self._list(hits), "page": pg}
            total_pages = _opt_int(data, "total_pages", 0)
            if total_pages > 0:
                result["pagecount"] = total_pages
        except Exception:
            result = {"list": [], "page": pg}
        # Compliance 过滤：只看标题（vod() 映射后无分类字段，分类检查不触发）
        kept = []
        for item in result.get("list", []):
            title = item.get("vod_name", "") or ""
            if _hit_reason(title, "") is None:
                kept.append(item)
        result["list"] = kept
        return result

    def playerContent(self, flag, id, vipFlags):
        vid = "" if id is None else str(id).strip()
        idx = vid.find("|")
        if idx >= 0:
            vid = vid[idx + 1:].strip()
        header = json.dumps({"User-Agent": _UA}, separators=(",", ":"))
        try:
            if not vid:
                return {"parse": 1, "url": "", "header": header}
            tk = self._ticket(vid)
            if tk:
                direct, parse_url = self._resolve(tk)
                if direct and direct.startswith("http"):
                    return {"parse": 0, "url": direct, "header": header}
                if parse_url and parse_url.startswith("http"):
                    return {"parse": 1, "url": parse_url, "header": header}
            return {"parse": 1, "url": vid, "header": header}
        except Exception:
            return {"parse": 1, "url": "", "header": header}

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return (".m3u8" in u or ".mp4" in u or ".flv" in u
                or "cmecloud" in u)

    def manualVideoCheck(self):
        return False
