# -*- coding: utf-8 -*-
import base64
import calendar
import concurrent.futures
import gzip
import hashlib
import hmac
import json
import os
import random
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from base.spider import Spider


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

_GZ_HEADER_PROFILES = [
    {'code': 'GZ0055', 'version': '2610029', 'packagename': 'com.i2903b2333.sfd10a7f80.j3c629c14020261203', 'ver': '3.0.6.4'},
]

_GZ_PLAY_REF_DEFAULT = 'http://WJiZxLXA2.com/'

_GZ_LINE_NAME = '天扬瓜子'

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

_GZ_IDENTITY = None
_GZ_IDENTITY_LOCK = threading.RLock()
_GZ_BAD_ANDROID_IDS = ('', '0', '0000000000000000', '9774d56d682e549c',
                       '1a2b3c4d5e6f7g8h')


def _gz_valid_android_id(v):
    s = str(v or '').strip()
    if s in _GZ_BAD_ANDROID_IDS or len(s) < 8 or len(s) > 64:
        return ''
    if not re.match(r'^[0-9A-Za-z_-]+$', s):
        return ''
    return s


def _gz_java_app():
    try:
        from com.chaquo.python import Python
        return Python.getPlatform().getApplication()
    except Exception:
        return None


def _gz_java_identity():
    """Chaquopy 里读真机 Build + Settings.Secure android_id，失败回 {}。"""
    out = {}
    try:
        from android.os import Build
        for key, val in (('manufacturer', Build.MANUFACTURER),
                         ('model', Build.MODEL),
                         ('release', Build.VERSION.RELEASE),
                         ('build_id', Build.ID)):
            if val:
                out[key] = str(val)
    except Exception:
        pass
    try:
        from android.provider import Settings
        app = _gz_java_app()
        if app is not None:
            aid = Settings.Secure.getString(app.getContentResolver(),
                                            'android_id')
            aid = _gz_valid_android_id(aid)
            if aid:
                out['android_id'] = aid
    except Exception:
        pass
    return out


def _gz_identity_paths(ext_path=''):
    paths = []
    if ext_path:
        paths.append(str(ext_path))
    app = _gz_java_app()
    if app is not None:
        for getter in ('getFilesDir', 'getCacheDir'):
            try:
                d = getattr(app, getter)().getAbsolutePath()
                if d:
                    paths.append(os.path.join(str(d), 'guazi_identity.json'))
            except Exception:
                pass
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here:
            paths.append(os.path.join(here, 'guazi_identity.json'))
    except Exception:
        pass
    paths.append(os.path.join(os.getcwd(), 'guazi_identity.json'))
    paths.append('/sdcard/Download/guazi_identity.json')
    seen, out = set(), []
    for p in paths:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _gz_load_identity_file(ext_path=''):
    paths = [str(ext_path)] if ext_path else _gz_identity_paths('')
    for path in paths:
        try:
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data:
                    data['_path'] = path
                    return data
        except Exception:
            continue
    return {}


def _gz_save_identity(ident):
    """原子落盘到第一个可写候选路径；全失败也不抛（内存身份继续用）。"""
    data = dict((k, v) for k, v in ident.items() if not k.startswith('_'))
    for path in _gz_identity_paths(ident.get('_ext_path', '')):
        try:
            d = os.path.dirname(path)
            if d:
                os.makedirs(d, exist_ok=True)
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False)
            try:
                os.chmod(tmp, 0o600)
            except Exception:
                pass
            os.replace(tmp, path)
            ident['_path'] = path
            return path
        except Exception:
            continue
    return ''


def _gz_identity(ext=None):
    """解析并缓存设备身份：ext > 真机 Java > 落盘 > 生成落盘。
    指纹只在真机/ext 给出时才锁定落盘，兜底假机型不写死。"""
    global _GZ_IDENTITY
    ext = ext if isinstance(ext, dict) else {}
    with _GZ_IDENTITY_LOCK:
        if _GZ_IDENTITY is not None and not ext:
            return _GZ_IDENTITY
        saved = _gz_load_identity_file(ext.get('identity_path', ''))
        java = _gz_java_identity()
        ident = {}
        for key, fallback in (('manufacturer', _GZ_MANUFACTURER),
                              ('model', _GZ_BUILD_MODEL),
                              ('release', _GZ_BUILD_RELEASE),
                              ('build_id', _GZ_BUILD_ID)):
            ident[key] = str(ext.get(key) or java.get(key)
                             or saved.get(key) or fallback)
        ident['fingerprint_real'] = bool(
            ext.get('model') or java.get('model') or saved.get('model'))
        ident['phone_model'] = str(ext.get('phone_model') or (
            ident['manufacturer'] + '-' + ident['model']).lower())
        aid = (_gz_valid_android_id(ext.get('android_id')
                                    or ext.get('device_id'))
               or _gz_valid_android_id(java.get('android_id'))
               or _gz_valid_android_id(saved.get('android_id')))
        ident['android_id_source'] = (
            'ext' if _gz_valid_android_id(ext.get('android_id')
                                          or ext.get('device_id'))
            else 'java' if _gz_valid_android_id(java.get('android_id'))
            else 'file' if aid else 'generated')
        if not aid:
            aid = ''.join(random.choice('0123456789abcdef')
                          for _ in range(16))
        ident['android_id'] = aid
        same_device = _gz_valid_android_id(saved.get('android_id')) == aid
        for key in ('token', 'token_id', 'host', 'play_ref', 'play_key',
                    'start_domain', 'app_new_phone_new_user'):
            ident[key] = str(saved.get(key) or '') if same_device else ''
        if ext.get('play_ref'):
            ident['play_ref'] = str(ext['play_ref'])
        ident['_ext_path'] = str(ext.get('identity_path') or '')
        ident['_path'] = str(saved.get('_path') or '')
        _GZ_IDENTITY = ident
        _gz_persist_identity()
        return ident


def _gz_persist_identity():
    """把当前身份+会话落盘；兜底假指纹不锁定，其余全存。"""
    ident = _GZ_IDENTITY
    if not ident:
        return ''
    keep = dict(ident)
    if not ident.get('fingerprint_real'):
        for key in ('manufacturer', 'model', 'release', 'build_id',
                    'phone_model'):
            keep.pop(key, None)
    return _gz_save_identity(keep)


def _gz_img_ua():
    ident = _gz_identity()
    return ('@User-Agent=Dalvik/2.1.0 (Linux; U; Android '
            + ident['release'] + '; ' + ident['model']
            + ' Build/' + ident['build_id'] + ')')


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
    _shared = None
    _shared_lock = threading.RLock()

    def __init__(self, extend=""):
        ext = extend
        if isinstance(ext, str) and ext.strip().startswith('{'):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        ident = _gz_identity(ext if isinstance(ext, dict) else {})
        self.identity = ident
        self.domains = list(_GZ_DOMAINS)
        start_domain = str(ident.get('start_domain') or '').rstrip('/')
        if start_domain.startswith('http') \
                and start_domain not in self.domains:
            self.domains.insert(1, start_domain)
        self.host = ident.get('host') or self.domains[0]
        if self.host not in self.domains:
            self.domains.insert(0, self.host)
        self.token = ident.get('token') or ""
        self.token_id = ident.get('token_id') or ""
        self.play_ref = ident.get('play_ref') or _GZ_PLAY_REF_DEFAULT
        self.play_key = ident.get('play_key') or ""
        self.inited = False
        self._relogin = False
        self._profile_idx = 0
        self.debug = []
        self._vid_lines = {}
        self._init_lock = threading.RLock()

    def _persist_session(self):
        """token/token_id/host/playRef 绑定当前 android_id 落盘，
        冷启动 refresh 续用同一账号，不再每进程新设备新账号。"""
        try:
            ident = _gz_identity()
            ident['token'] = self.token or ''
            ident['token_id'] = str(self.token_id or '')
            ident['host'] = self.host or ''
            ident['play_ref'] = self.play_ref or ''
            ident['play_key'] = getattr(self, 'play_key', '') or ''
            self.identity = ident
            _gz_persist_identity()
        except Exception:
            pass

    @classmethod
    def shared(cls, extend=""):
        with cls._shared_lock:
            if cls._shared is None:
                cls._shared = cls(extend)
            gz = cls._shared
        gz.apply_extend(extend)
        return gz

    def apply_extend(self, extend):
        try:
            ext = extend
            if isinstance(ext, str) and ext.strip().startswith('{'):
                ext = json.loads(ext)
            if isinstance(ext, dict):
                ident_keys = ('android_id', 'device_id', 'phone_model',
                              'manufacturer', 'model', 'release',
                              'build_id', 'identity_path', 'play_ref')
                if any(ext.get(k) for k in ident_keys) and not self.inited:
                    self.identity = _gz_identity(ext)
                    if self.identity.get('token'):
                        self.token = self.identity['token']
                        self.token_id = self.identity.get('token_id') or ''
                        if self.identity.get('host'):
                            self.host = self.identity['host']
                    if self.identity.get('play_ref'):
                        self.play_ref = self.identity['play_ref']
                    if ext.get('play_ref'):
                        self.play_ref = str(ext['play_ref'])
                sites = ext.get('sites') or ext.get('host') or ''
                if isinstance(sites, str) and sites.strip():
                    ds = [x.strip().rstrip('/') for x in sites.split(',') if x.strip()]
                    if ds and not self.inited:
                        self.domains = ds
                        self.host = ds[0]
        except Exception:
            pass

    def init_host(self):
        try:
            self._ensure_init()
        except Exception:
            pass

    def _ensure_init(self):
        if self.inited:
            return
        with self._init_lock:
            if self.inited:
                return
            self._init_impl("")

    def _init_impl(self, extend):
        self.apply_extend(extend)
        if self.inited:
            return
        try:
            if self.token:
                refreshed = False
                try:
                    r = self._req('/App/Authentication/Authenticator/refresh', {})
                    if int(r.get('code', 0) or 0) == 200:
                        d = self._decrypt(r)
                        if d.get('token'):
                            self.token = d.get('token')
                            self.token_id = d.get('app_user_id', '') or self.token_id
                            refreshed = True
                except Exception as e:
                    self.debug.append('refresh:' + str(e))
                if not refreshed:
                    self.token = ''
                    self.token_id = ''
            if not self.token:
                self._sign()
            try:
                r = self._decrypt(self._req('/App/UserInfo/getUserInfo', {}))
                if isinstance(r, dict):
                    if r.get('playRef'):
                        self.play_ref = r.get('playRef')
                    self.play_key = str(r.get('playKey') or '')
                    ident = _gz_identity()
                    if r.get('start_domain'):
                        ident['start_domain'] = str(r['start_domain'])
                    if r.get('app_new_phone_new_user') is not None:
                        ident['app_new_phone_new_user'] = str(
                            r['app_new_phone_new_user'])
            except Exception as e:
                self.debug.append('pr:' + str(e))
            self._persist_session()
            self.inited = True
        except Exception as e:
            self.debug.append('init:' + str(e))

    def _sign(self):
        """登录：一套头、固定域名。仅连接层失败时才换下一个域名登录，
        且登录成功后 host 就粘住不再换（token 与签链必须同一域名）。"""
        last = None
        for host in list(self.domains):
            self.host = host
            try:
                self._sign_once()
                return
            except Exception as e:
                last = e
                self.debug.append('sign %s:%s' % (host, e))
                if '登录失败 code=' in str(e):
                    raise
        raise last if last else ValueError('登录失败')

    def _sign_once(self):
        new_key = hashlib.sha1(str(uuid.uuid4()).encode('utf-8')).hexdigest().upper()
        buf = b''
        buf += _GZ_int4(int(time.time()))
        buf += _GZ_int4(random.randint(-2147483648, 2147483647))
        buf += bytes([3])
        buf += bytes([0])
        buf += _GZ_int4(_GZ_java_hash(_gz_identity()['android_id']))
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
            self._persist_session()
        else:
            raise ValueError('登录失败 code=%s msg=%s' % (code, r.get('msg', '')))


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
        form.append(('phone_model', _gz_identity()['phone_model']))
        form.append(('ad_version', '1'))
        data = urllib.parse.urlencode(form).encode('utf-8')
        url = self.host.rstrip('/') + path
        hdrs = self._headers()
        hdrs['referer'] = self.host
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
        return json.loads(raw.decode('utf-8', 'ignore'))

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

    def index_list(self, tid, pg, area="0", year="0", sort="d_id", sub="0"):
        params = {
            "tid": str(tid), "area": str(area), "year": str(year),
            "sort": str(sort), "sub": str(sub), "page": str(pg), "pageSize": "30",
        }
        return self._query("/App/IndexList/indexList", params)

    def choice_list(self, pid="1"):
        return self._query("/App/IndexList/choiceList", {"pid": str(pid)})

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
        return p + _gz_img_ua()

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


    def _lines(self, vid):
        """按 App 的线路结构返回 [{name, cid, eps:[{name, cands:[(q,param)]}]}]。"""
        if vid in self._vid_lines:
            return self._vid_lines[vid]
        groups = []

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
        merged = {}
        order = []
        for g in groups:
            key = g.get('cid') if g.get('cid') is not None else (g.get('name') or '')
            if key not in merged:
                merged[key] = {'name': g.get('name') or '', 'cid': g.get('cid'), 'eps': []}
                order.append(key)
            merged[key]['eps'].extend(g['eps'])
        return [merged[k] for k in order]


    def _resolve(self, param):
        params = {}
        for kv in str(param).split('&'):
            part = kv.split('=')
            if len(part) == 2:
                k = part[0]
                if k == 'vod_d_id':
                    k = 'vod_id'
                params[k] = part[1]
        obj = self._query('/App/Resource/VurlDetail/showOne', params)
        return str(obj.get('url', '') or obj.get('play_url', '') or '')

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
            self._vid_lines.pop(vid, None)
            lines = self._lines(vid)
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
            return 0, "", json.dumps(
                {"User-Agent": "Lavf/57.83.100", "Referer": self.play_ref})
        parts = str(pid).split("||")
        param = parts[0]
        if len(parts) > 1 and parts[1] and "resolution=" not in param:
            param = param + "&resolution=" + parts[1]
        url = self._resolve(param)
        header = {"User-Agent": "Lavf/57.83.100", "Referer": self.play_ref}
        return 0, url or "", json.dumps(header)

_CATS = [('电影', '1'), ('剧集', '2'), ('综艺', '3'), ('动漫', '4'), ('短剧', '64')]

_FILTERS = {
    '1': [
        {'key': 'area', 'name': '地区', 'value': [
            {'n': '全部', 'v': '0'}, {'n': '大陆', 'v': '大陆'}, {'n': '香港', 'v': '香港'},
            {'n': '台湾', 'v': '台湾'}, {'n': '美国', 'v': '美国'}, {'n': '日本', 'v': '日本'},
            {'n': '韩国', 'v': '韩国'}]},
        {'key': 'year', 'name': '年份', 'value': [
            {'n': '全部', 'v': '0'},
            {'n': '2027', 'v': '2027'}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'},
            {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'},
            {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'},
            {'n': '2018', 'v': '2018'}]},
        {'key': 'sort', 'name': '排序', 'value': [
            {'n': '最新', 'v': 'd_id'}, {'n': '最热', 'v': 'd_hits'}, {'n': '评分', 'v': 'd_score'}]},
    ],
    '2': [
        {'key': 'area', 'name': '地区', 'value': [
            {'n': '全部', 'v': '0'}, {'n': '大陆', 'v': '大陆'}, {'n': '韩国', 'v': '韩国'},
            {'n': '香港', 'v': '香港'}, {'n': '台湾', 'v': '台湾'}, {'n': '日本', 'v': '日本'},
            {'n': '美国', 'v': '美国'}, {'n': '泰国', 'v': '泰国'}, {'n': '英国', 'v': '英国'}]},
        {'key': 'year', 'name': '年份', 'value': [
            {'n': '全部', 'v': '0'},
            {'n': '2027', 'v': '2027'}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'},
            {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'},
            {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'},
            {'n': '2018', 'v': '2018'}]},
        {'key': 'sort', 'name': '排序', 'value': [
            {'n': '最新', 'v': 'd_id'}, {'n': '最热', 'v': 'd_hits'}, {'n': '评分', 'v': 'd_score'}]},
    ],
    '3': [
        {'key': 'area', 'name': '地区', 'value': [
            {'n': '全部', 'v': '0'}, {'n': '大陆', 'v': '大陆'}, {'n': '香港', 'v': '香港'},
            {'n': '台湾', 'v': '台湾'}, {'n': '日本', 'v': '日本'}, {'n': '韩国', 'v': '韩国'},
            {'n': '欧美', 'v': '欧美'}]},
        {'key': 'year', 'name': '年份', 'value': [
            {'n': '全部', 'v': '0'},
            {'n': '2027', 'v': '2027'}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'},
            {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'},
            {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'},
            {'n': '2018', 'v': '2018'}]},
        {'key': 'sort', 'name': '排序', 'value': [
            {'n': '最新', 'v': 'd_id'}, {'n': '最热', 'v': 'd_hits'}, {'n': '评分', 'v': 'd_score'}]},
    ],
    '4': [
        {'key': 'area', 'name': '地区', 'value': [
            {'n': '全部', 'v': '0'}, {'n': '大陆', 'v': '大陆'}, {'n': '日本', 'v': '日本'},
            {'n': '欧美', 'v': '欧美'}]},
        {'key': 'year', 'name': '年份', 'value': [
            {'n': '全部', 'v': '0'},
            {'n': '2027', 'v': '2027'}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'},
            {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'},
            {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'},
            {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}]},
        {'key': 'sort', 'name': '排序', 'value': [
            {'n': '最新', 'v': 'd_id'}, {'n': '最热', 'v': 'd_hits'}, {'n': '评分', 'v': 'd_score'}]},
    ],
    '64': [
        {'key': 'sort', 'name': '排序', 'value': [
            {'n': '最新', 'v': 'd_id'}, {'n': '最热', 'v': 'd_hits'}, {'n': '评分', 'v': 'd_score'}]},
    ],
}


def _build_filters():
    filters = {}
    for _n, cid in _CATS:
        rows = []
        for f in _FILTERS.get(cid, []):
            rows.append({
                "key": f["key"], "name": f["name"],
                "value": [{"n": v["n"], "v": v["v"]} for v in f["value"]],
            })
        filters[cid] = rows
    return filters


def _filter_value(cid, key, got, default):
    """壳子传来的筛选值可能是显示名（如“全部/最新”）也可能是接口值（如“0/d_id”），
    都归一化成接口值；解析不出就回落默认，绝不抛异常。"""
    try:
        v = str(got if got is not None else "").strip()
        if not v:
            return default
        for f in _FILTERS.get(str(cid), []):
            if f["key"] != key:
                continue
            for item in f["value"]:
                if v == item["v"] or v == item["n"]:
                    return item["v"]
        return v if v else default
    except Exception:
        return default


def _vod_item(item):
    """indexList / choiceList 的条目 -> 壳子卡片。
    按 Gz360 的 a()：tags 含伦理/成人/三级直接跳过；remarks 取 new_continue，
    空了取“评分:”+ vod_scroe（choiceList 是 vod_douban_score），再空取 vod_year。"""
    if not isinstance(item, dict):
        return None
    tags = str(item.get("tags") or "")
    if "伦理" in tags or "成人" in tags or "三级" in tags:
        return None
    vid = str(item.get("vod_id") or item.get("c_id") or "")
    name = str(item.get("vod_name") or item.get("c_name") or "")
    if not vid and not name:
        return None
    pic = str(item.get("vod_pic") or item.get("c_pic") or "")
    continu = item.get("new_continue", "")
    remarks = str(continu).strip() if continu is not None else ""
    if not remarks:
        sc = str(item.get("vod_scroe") or item.get("vod_douban_score") or "").strip()
        if sc:
            remarks = "评分:" + sc
    if not remarks:
        remarks = str(item.get("vod_year") or "")
    if pic and "User-Agent=" not in pic:
        pic = pic + _gz_img_ua()
    return {
        "vod_id": vid,
        "vod_name": name,
        "vod_pic": pic,
        "vod_remarks": remarks,
        "land": 1, "ratio": 1.78, "style": {"type": "rect", "ratio": 1.78},
    }


_GZ_PROXY_BASE = ''
_GZ_SITE_KEY = ''


class Spider(Spider):
    _gz = None

    def _refresh_proxy(self):
        global _GZ_PROXY_BASE, _GZ_SITE_KEY
        try:
            u = self.getProxyUrl(True) or ''
        except Exception:
            u = ''
        if u.endswith('?do=py'):
            u = u[:-6]
        if u.strip():
            _GZ_PROXY_BASE = u.strip()
        try:
            _GZ_SITE_KEY = getattr(self, 'siteKey', '') or _GZ_SITE_KEY
        except Exception:
            pass

    def _proxy_url(self, typ, **kw):
        if not _GZ_PROXY_BASE:
            return ''
        sep = '&' if '?' in _GZ_PROXY_BASE else '?'
        u = _GZ_PROXY_BASE + sep + 'do=py&type=' + typ
        if _GZ_SITE_KEY:
            u += '&siteKey=' + urllib.parse.quote(str(_GZ_SITE_KEY), safe='')
        for k, v in kw.items():
            u += '&' + k + '=' + urllib.parse.quote(str(v), safe='')
        return u

    def _ensure_gz(self):
        if getattr(self, '_gz', None) is None:
            self.init('')
        return self._gz

    def _fetch_cdn(self, url, referer):
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Lavf/57.83.100', 'Referer': referer})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read(), (resp.headers.get('Content-Type') or '')

    def localProxy(self, param):
        try:
            if not isinstance(param, dict):
                return [404, 'text/plain', b'not found', {}]
            typ = str(param.get('type') or '')
            gz = _Guazi.shared('')
            if typ == 'gzplay':
                pid = str(param.get('pid') or '')
                if pid.startswith('gz:'):
                    pid = pid[3:]
                parts = pid.split('||')
                p = parts[0]
                if len(parts) > 1 and parts[1] and 'resolution=' not in p:
                    p = p + '&resolution=' + parts[1]
                last = None
                for _ in range(3):
                    try:
                        url = gz._resolve(p)
                        body, _ct = self._fetch_cdn(url, gz.play_ref)
                        if b'#EXTM3U' in body[:64]:
                            break
                        last = ValueError('not m3u8')
                    except Exception as e:
                        last = e
                else:
                    raise last or ValueError('resolve failed')
                text = body.decode('utf-8', 'ignore')
                out = []
                for line in text.splitlines():
                    ls = line.strip()
                    if not ls:
                        continue
                    if ls.startswith('#'):
                        m = re.search(r'URI="([^"]+)"', ls)
                        if m:
                            seg = urllib.parse.urljoin(url, m.group(1))
                            ls = ls[:m.start(1)] + self._proxy_url('gzseg', u=seg) + ls[m.end(1):]
                        out.append(ls)
                    else:
                        seg = urllib.parse.urljoin(url, ls)
                        out.append(self._proxy_url('gzseg', u=seg))
                return [200, 'application/vnd.apple.mpegurl',
                        ('\n'.join(out) + '\n').encode('utf-8'), {}]
            if typ == 'gzseg':
                u = str(param.get('u') or '')
                if not u.lower().startswith('http'):
                    return [404, 'text/plain', b'not found', {}]
                body, ct = self._fetch_cdn(u, gz.play_ref)
                if not ct or 'text/html' in ct:
                    ct = 'video/mp2t'
                return [200, ct, body, {}]
            return [404, 'text/plain', b'not found', {}]
        except Exception:
            return [404, 'text/plain', b'not found', {}]

    def getName(self):
        return "瓜子影视"

    def init(self, extend=""):
        self._refresh_proxy()
        self._gz = _Guazi.shared(extend)
        if not self._gz.inited:
            try:
                t = threading.Thread(target=self._gz.init_host, daemon=True)
                t.start()
            except Exception:
                pass

    def isVideoFormat(self, url):
        if not url:
            return False
        u = url.lower()
        return (u.endswith(".m3u8") or u.endswith(".mp4") or u.endswith(".avi")
                or u.endswith(".mkv") or u.endswith(".flv") or u.endswith(".ts"))

    def homeContent(self, filter):
        classes = [{"type_name": n, "type_id": cid, "land": 1, "ratio": 1.78, "style": {"type": "rect", "ratio": 1.78}} for n, cid in _CATS]
        return {"class": classes, "filters": _build_filters()}

    def homeVideoContent(self):
        try:
            data = self._ensure_gz().choice_list("1")
            lst = data.get("list", []) if isinstance(data, dict) else []
            out = []
            for it in lst:
                v = _vod_item(it)
                if v:
                    out.append(v)
            return {"list": out}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            pg = int(pg) if str(pg).isdigit() else 1
        except Exception:
            pg = 1
        try:
            f = filter
            if isinstance(f, str):
                try:
                    f = json.loads(f)
                except Exception:
                    f = {}
            if not isinstance(f, dict):
                f = {}
            area = _filter_value(tid, "area", f.get("area"), "0")
            year = _filter_value(tid, "year", f.get("year"), "0")
            sort = _filter_value(tid, "sort", f.get("sort"), "d_id")
            sub = _filter_value(tid, "sub", f.get("sub"), "0")
            sort = {"hits": "d_hits", "score": "d_score"}.get(sort, sort)
            if sort not in ("d_id", "d_hits", "d_score"):
                sort = "d_id"
            area = {"内地": "大陆", "国产": "大陆",
                    "港台": "0", "日韩": "0", "欧洲": "0"}.get(area, area)
            if sub != "0" and not str(sub).isdigit():
                sub = "0"
        except Exception:
            area, year, sort, sub = "0", "0", "d_id", "0"
        try:
            data = self._ensure_gz().index_list(tid, str(pg), area, year, sort, sub)
            lst = data.get("list", []) if isinstance(data, dict) else []
            total = data.get("total", 0) if isinstance(data, dict) else 0
            try:
                total = int(total)
            except Exception:
                total = 0
            pagecount = (total + 29) // 30 if total else 1
            out = []
            for it in lst:
                v = _vod_item(it)
                if v:
                    continu = it.get("vod_continu", 0)
                    v["vod_id"] = "%s/%s" % (v["vod_id"], continu)
                    out.append(v)
            return {
                "list": out,
                "page": pg, "pagecount": pagecount, "limit": 30, "total": total,
            }
        except Exception:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 30, "total": 0}

    def detailContent(self, args):
        ids = args or []
        if not ids:
            return {"list": []}
        oid = ids[0]
        try:
            vod, lines = self._ensure_gz().detail(oid)
        except Exception:
            return {"list": []}
        play_from = []
        play_url = []
        for quality, eps in lines:
            play_from.append("天扬瓜子" + quality)
            play_url.append("#".join("%s$%s" % (ep_name, pid) for ep_name, pid in eps))
        vod["vod_id"] = oid
        vod["vod_play_from"] = "$$$".join(play_from)
        vod["vod_play_url"] = "$$$".join(play_url)
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        try:
            items = self._ensure_gz().search(key) or []
            _k = key.replace(' ', '')
            items = [it for it in items if _k in str(it.get('vod_name', '')).replace(' ', '')][:50]
        except Exception:
            items = []
        return {"list": items, "page": 1, "pagecount": 1, "limit": len(items), "total": len(items)}

    def playerContent(self, flag, id, vipFlags):
        pid = id or ""
        if pid.startswith("gz:"):
            pid = pid[3:]
        elif "=" not in pid:
            try:
                dec = base64.b64decode(pid).decode('utf-8')
                if "vurl_id=" in dec:
                    pid = dec
            except Exception:
                pass
        self._refresh_proxy()
        proxy = self._proxy_url('gzplay', pid=pid)
        if proxy:
            return {"parse": 0, "playUrl": "", "url": proxy,
                    "header": json.dumps({"User-Agent": "Lavf/57.83.100",
                                           "Referer": _GZ_PLAY_REF_DEFAULT})}
        try:
            code, url, header = self._ensure_gz().play(pid)
            return {"parse": code, "playUrl": "", "url": url, "header": header}
        except Exception:
            return {"parse": 0, "playUrl": "", "url": "",
                    "header": json.dumps({"User-Agent": "Lavf/57.83.100",
                                           "Referer": _GZ_PLAY_REF_DEFAULT})}
