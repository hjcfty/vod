# -*- coding: utf-8 -*-
# 搜云盘 py 版（2026-12-25 老楚令写）：接口 souyunpan.cc 每日最新
# 实时拉取（分类顺序照老楚定：最新/夸克/UC/百度/迅雷/移动/阿里/
# 天翼/115/123），搜索同接口；响应 hex AES-256-CBC 纯 Python 解密。
# 播放：夸克「天扬无限」+ UC「天扬UC无限」免登解析（复用盘搜双
# 无限引擎），其余网盘卡片 push:// 交 vox 兜底。ext 留空即可；
# 可传 {"host":"https://新域名","key":"...","iv":"...",
# "quark_cookie":"...","uc_cookie":"...","accel":"1",
# "only_video":"1"}。只看影视默认开（标题黑名单筛书籍/软件/
# 压缩包等，与 html 版同词表），ext only_video 传 "0" 关。
# 搜索阶梯：洗词（去括号后缀/版本词、罗马数字转阿拉伯、季号留
# 空格）-> 精确模式（不带 mode=seg，total 真）变体重试（季号中阿
# 互换/去季号/去副标题）-> seg 模糊搜+相关性打分兜底，与 html 同口径。
# 双壳：urllib 联网、no-init 兜底、localProxy 合法四元素、
# header JSON 字符串、Python 3.8 兼容、列表式排版。
import base64
import copy
import gzip
import html as _html
import http.client as _lsp_http
import http.cookiejar
import io
import json
import re
import ssl
import ssl as _lsp_ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlsplit as _lsp_urlsplit

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self, local=False):
            return ''

_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
       '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
GUEST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
PC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
         "uc-cloud-drive/2.5.20 Chrome/100.0.4896.160 Electron/18.3.5.4-b478491100 "
         "Safari/537.36 Channel/pckk_other_ch")
VIDEO_EXT = ('.mp4', '.mkv', '.ts', '.iso', '.rmvb', '.avi', '.mov', '.mpeg', '.mpg',
             '.wmv', '.3gp', '.asf', '.m4v', '.flv', '.vob', '.strm', '.tp', '.f4v',
             '.webm', '.m2ts', '.ogv')
_HOST = 'https://souyunpan.cc'
_SYP_KEY = b'2398d27ca1bfb1befb9c2d0a4aa06af9'
_SYP_IV = b'a1c4656d2c1806e1'
_CATS = [('all', '最新', ''), ('quark', '夸克', '夸克网盘'),
         ('uc', 'UC', 'UC网盘'), ('baidu', '百度', '百度网盘'),
         ('xunlei', '迅雷', '迅雷云盘'), ('mobile', '移动', '移动云盘'),
         ('ali', '阿里', '阿里云盘'), ('tianyi', '天翼', '天翼云盘'),
         ('115', '115', '115网盘'), ('123', '123', '123云盘')]
_CAT_NAME = dict((c[0], c[2]) for c in _CATS)
_CAT_LABEL = dict((c[2], c[1]) for c in _CATS if c[2])
# 只看影视黑名单（与 souyunpan.html 同一套）：硬词直接隐藏，
# 软词带影视标记时保留，防误杀「小说改」「鱿鱼游戏」。
_NV_HARD = ('电子书', '有声剧', '有声书', '有声小说', '听书', '安装包',
            '破解版', '激活码', '注册机', '压缩包', '解压密码', '小说合集',
            '小说全集', '连环画', '讲义', '课件', '网课', '学习资料',
            '原声带', '无损音乐', '安卓游戏', '手机游戏', '电脑游戏',
            '单机游戏', '游戏合集', '漫画合集', '漫画全集', '资料包',
            '素材包', '表情包', '壁纸包', '字体包', '模板包', '文档合集',
            'epub', 'mobi', 'azw3', 'flac', '24-bit', '24bit',
            '.pdf', '.apk', '.exe', '.dmg', '.zip', '.rar', '.7z')
_NV_SOFT = ('小说', '漫画', '游戏', '软件', '教程', '课程', '音乐',
            '专辑', '古籍', '画册', '壁纸', '素材', '模板', '文档',
            '培训', '考研', '公考', '考试', '学习')
_V_MARK = ('集', '季', '4k', '1080', '720', 'hdr', '中字', '短剧',
           '漫剧', '真人剧', '真人', '电影', '电视剧', '综艺', '纪录片',
           '动漫', '国漫', '年番', 'web-dl', 'bluray', '蓝光', '修复版',
           '更新至', '更至', '全集', '完结')
_FUKIT = ('https://pic7.fukit.cn/autoupload/'
          'gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260503/')
_PIC = _FUKIT + 'LX2y/1200X800/quark.jpg'
_UC_PIC = _FUKIT + 'kbEn/1200X800/uc.jpg'
# 三重标识（2026-12-25 老楚令）：九盘专属封面 + 混合列表标题
# 【盘名】前缀 + remarks 缩短。七盘用现成图床图；阿里/115 无
# 真图，内嵌竖版 WebP 经 localProxy 出图，绝不借别盘图冒充。
_PAN_PICS = {
    'quark': _PIC, 'uc': _UC_PIC,
    'baidu': _FUKIT + 'dyXZ/1200X800/baidu.jpg',
    'xunlei': ('https://img.51shazhu.com/autoupload/'
               'gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260623/'
               '4oPO/1200X800/xunlei.jpg/webp'),
    'mobile': _FUKIT + 'D9nT/1200X800/139.jpg',
    'tianyi': _FUKIT + 'n1b9/1200X800/189.jpg',
    '123': _FUKIT + 'N1l5/1200X800/123.jpg',
}
_PAN_PIC_B64 = {
    'ali': (
        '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'
        'AAAAAAAAAAAAAAAA'),
    '115': (
        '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'
        'AAAA'),
}
_PAN_LABEL = dict((c[0], c[1]) for c in _CATS if c[0] != 'all')
_CAT_PAN = dict((c[2], c[0]) for c in _CATS if c[2])
_PAN_DOMAINS = [
    ('quark', ('pan.quark.cn',)),
    ('uc', ('drive.uc.cn',)),
    ('baidu', ('pan.baidu.com',)),
    ('xunlei', ('pan.xunlei.com',)),
    ('mobile', ('yun.139.com', 'caiyun.139.com',
                'caiyun.feixin.10086.cn')),
    ('ali', ('aliyundrive.com', 'alipan.com')),
    ('tianyi', ('cloud.189.cn',)),
    ('115', ('115.com', '115cdn.com', 'anxia.com')),
    ('123', ('123pan.com', '123pan.cn', '123684.com', '123865.com',
             '123912.com', '123592.com')),
]
_DEAD_PIC = 'http://159.75.152.41:99?id=sx5.png'
_STYLE = {'style': {'type': 'list'}}
_CTX = ssl._create_unverified_context()


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p & 0xFF


def _build_sbox():
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _gmul(x, 3)
    for j in range(255, 512):
        exp[j] = exp[j - 255]
    sbox = [0] * 256
    inv = [0] * 256
    for i in range(256):
        v = 0 if i == 0 else exp[255 - log[i]]
        s = v
        for n in range(1, 5):
            s ^= ((v << n) | (v >> (8 - n))) & 0xFF
        s = (s ^ 0x63) & 0xFF
        sbox[i] = s
        inv[s] = i
    return sbox, inv


_SBOX, _INV_SBOX = _build_sbox()


def _aes_expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    total = 4 * (nr + 1)
    w = list(key)
    rcon = 1
    for j in range(nk, total):
        base = (j - 1) * 4
        t = [w[base], w[base + 1], w[base + 2], w[base + 3]]
        if j % nk == 0:
            t = [_SBOX[t[1]] ^ rcon, _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
            rcon = _gmul(rcon, 2)
        elif nk > 6 and j % nk == 4:
            t = [_SBOX[t[0]], _SBOX[t[1]], _SBOX[t[2]], _SBOX[t[3]]]
        prev = (j - nk) * 4
        for k in range(4):
            w.append(w[prev + k] ^ t[k])
    return w, nr


def _aes_add_rk(s, w, rnd):
    for i in range(16):
        s[i] ^= w[rnd * 16 + i]


def _aes_dec_block(w, nr, block):
    s = list(block)
    _aes_add_rk(s, w, nr)
    for rnd in range(nr - 1, 0, -1):
        t = s[:]
        for r in range(4):
            for c in range(4):
                s[r + 4 * c] = t[r + 4 * ((c - r + 4) % 4)]
        s = [_INV_SBOX[b] for b in s]
        _aes_add_rk(s, w, rnd)
        for c in range(4):
            p = 4 * c
            a0, a1, a2, a3 = s[p], s[p + 1], s[p + 2], s[p + 3]
            s[p] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
            s[p + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
            s[p + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
            s[p + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
    t = s[:]
    for r in range(4):
        for c in range(4):
            s[r + 4 * c] = t[r + 4 * ((c - r + 4) % 4)]
    s = [_INV_SBOX[b] for b in s]
    _aes_add_rk(s, w, 0)
    return s


def _aes_cbc_decrypt(key, iv, data):
    n = len(data) - (len(data) % 16)
    if n <= 0:
        return b""
    w, nr = _aes_expand_key(key)
    out = []
    prev = list(iv)
    for off in range(0, n, 16):
        blk = list(data[off:off + 16])
        dec = _aes_dec_block(w, nr, blk)
        for i in range(16):
            out.append(dec[i] ^ prev[i])
        prev = blk
    if out:
        pad = out[-1]
        if 1 <= pad <= 16 and all(b == pad for b in out[-pad:]):
            out = out[:-pad]
    return bytes(bytearray(out))


# ---------------------------------------------------------------------------


class _Resp(object):
    def __init__(self, status, headers, body):
        self.status_code = status
        self.headers = headers or {}
        self.content = body or b''
        self.encoding = 'utf-8'

    @property
    def text(self):
        return self.content.decode('utf-8', 'ignore')

    def json(self):
        return json.loads(self.text)

    def close(self):
        pass

    def iter_content(self, n=32768):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class _Session(object):
    # urllib 版 Session 替身：CookieJar 持久、每请求新连接（防并发串话）
    def __init__(self):
        self.headers = {}
        self._jar = http.cookiejar.CookieJar()
        self._lock = threading.Lock()

    @property
    def cookies(self):
        return list(self._jar)

    def _open(self, url, data=None, headers=None, timeout=15):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # 单次请求被截断（IncompleteRead）/断连就静默回空会让详情误报
        # 「失效或未找到视频」：JSON 接口整包重试 3 次，每次新连接。
        last = None
        for attempt in range(3):
            req = urllib.request.Request(url, data=data, headers=h)
            opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self._jar),
                urllib.request.HTTPSHandler(context=_CTX))
            try:
                with self._lock:
                    r = opener.open(req, timeout=timeout)
                    body = r.read()
                    return _Resp(r.getcode(), dict(r.headers.items()), body)
            except urllib.error.HTTPError as e:
                try:
                    body = e.read()
                except Exception:
                    body = b''
                return _Resp(e.code,
                             dict(e.headers.items()) if e.headers else {},
                             body)
            except Exception as e:
                last = e
                if attempt < 2:
                    time.sleep(0.4 * (attempt + 1))
        raise last

    def get(self, url, params=None, headers=None, timeout=15):
        if params:
            url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
        return self._open(url, headers=headers, timeout=timeout)

    def post(self, url, json=None, headers=None, timeout=20):
        data = globals()['json'].dumps(json or {}).encode('utf-8')
        return self._open(url, data=data, headers=headers, timeout=timeout)


def _http_get(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=_CTX)
        return _Resp(r.getcode(), dict(r.headers.items()), r.read(262144))
    except urllib.error.HTTPError as e:
        return _Resp(e.code, {}, b'')


def _clean(s):
    if s is None:
        return ''
    s = re.sub(r'<[^>]+>', '', str(s))
    return _html.unescape(s).replace('\xa0', ' ').strip()

# ---- 搜索阶梯（与 souyunpan.html 同口径）----
_CN_DIG = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
           '六': 6, '七': 7, '八': 8, '九': 9}
_ROMAN = {'Ⅰ': '1', 'Ⅱ': '2', 'Ⅲ': '3', 'Ⅳ': '4', 'Ⅴ': '5',
          'Ⅵ': '6', 'Ⅶ': '7', 'Ⅷ': '8', 'Ⅸ': '9', 'Ⅹ': '10'}


def _cn_to_num(s):
    s = str(s or '')
    if s.isdigit():
        return int(s)
    i = s.find('十')
    if i < 0:
        return _CN_DIG.get(s, 0)
    a = 1 if i == 0 else _CN_DIG.get(s[i - 1], 0)
    b = 0 if i == len(s) - 1 else _CN_DIG.get(s[i + 1], 0)
    return a * 10 + b


def _num_to_cn(n):
    d = '零一二三四五六七八九'
    if n < 10:
        return d[n]
    if n == 10:
        return '十'
    if n < 20:
        return '十' + d[n - 10]
    t, o = n // 10, n % 10
    return d[t] + '十' + (d[o] if o else '')


def _full_half(s):
    out = []
    for c in str(s or ''):
        o = ord(c)
        if 0xFF01 <= o <= 0xFF5E:
            out.append(chr(o - 0xFEE0))
        elif o == 0x3000:
            out.append(' ')
        else:
            out.append(c)
    return ''.join(out)


def _roman_norm(s):
    return ''.join(_ROMAN.get(c, c) for c in str(s or ''))


def _clean_kw(q):
    t = _roman_norm(_full_half(q))
    t = re.sub(r'\[[^\]]*\]', ' ', t)
    t = re.sub(r'【[^】]*】', ' ', t)
    t = re.sub(r'\([^)]*\)', ' ', t)
    t = re.sub(r'（[^）]*）', ' ', t)
    t = re.sub(r'[：:·•\-—_/|]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'\s*(日语版|国语版|粤语版|普通话版|中文版|中字版)$', '', t)
    t = re.sub(r'\s*Season\s*(\d+)', r' 第\1季', t, flags=re.I)
    t = re.sub(r'\s+S(\d{1,2})$', r' 第\1季', t, flags=re.I)
    t = re.sub(r'\s*第([0-9一二三四五六七八九十百]+)季', r' 第\1季', t)
    return re.sub(r'\s+', ' ', t).strip()


def _season_swap(t):
    def _r(m):
        g = m.group(1)
        n = _cn_to_num(g)
        if not n:
            return m.group(0)
        return '第' + (_num_to_cn(n) if g.isdigit() else str(n)) + '季'
    return re.sub(r'第([0-9一二三四五六七八九十百]+)季', _r, str(t or ''), count=1)


def _kw_variants(q):
    core = _clean_kw(q)
    out = []

    def add(v):
        v = re.sub(r'\s+', ' ', str(v or '')).strip()
        if len(v) >= 2 and v not in out:
            out.append(v)

    add(core)
    add(_season_swap(core))
    add(re.sub(r'\s*第[0-9一二三四五六七八九十百]+季', '', core))
    parts = core.split(' ')
    if len(parts) > 1:
        add(parts[0])
    base = re.sub(r'\s*第[0-9一二三四五六七八九十百]+季', '', core)
    if len(out) < 4 and len(base) >= 8:
        add(base[:-2])
    return out[:4]


def _norm_score(s):
    t = _roman_norm(_full_half(s)).lower()

    def _r(m):
        n = _cn_to_num(m.group(1))
        return ('第%d季' % n) if n else m.group(0)

    t = re.sub(r'第([0-9一二三四五六七八九十百]+)季', _r, t)
    t = re.sub(r'season\s*(\d+)', r'第\1季', t)
    return re.sub(r'[^0-9a-z\u4e00-\u9fa5]', '', t)


def _rel_score(note, q):
    a, b = _norm_score(note), _norm_score(q)
    if not b:
        return 0.0
    if b in a:
        return 1.0
    if len(b) <= 2:
        return 0.0
    grams = set(b[i:i + 2] for i in range(len(b) - 1))
    if not grams:
        return 0.0
    return len([g for g in grams if g in a]) / float(len(grams))


def _is_video_name(name):
    return str(name or '').lower().endswith(VIDEO_EXT)


class UCDrive(object):
    # UC 免登无限引擎（移植自全网盘聚合框架，requests 换 urllib _Session）
    PC_API = "https://pc-api.uc.cn/1/clouddrive"
    SHARE_RE = re.compile(r"https?://drive\.uc\.cn/s/([0-9a-zA-Z]+)(?:\?pwd=(\w+))?")

    def __init__(self, cookie=""):
        self.cookie = cookie or ""
        self._stoken_cache = {}
        self._session = _Session()

    def _headers_common(self):
        return {"Referer": "https://drive.uc.cn", "Cookie": self.cookie or "", "User-Agent": PC_UA}

    def _headers_anon(self):
        return {"User-Agent": PC_UA, "Accept-Encoding": "identity", "Referer": "https://drive.uc.cn"}

    def _post_json(self, url, body, headers=None, timeout=20):
        hdrs = {"User-Agent": PC_UA, "Content-Type": "application/json; charset=utf-8"}
        if headers:
            hdrs.update(headers)
        resp = self._session.post(url, json=body, headers=hdrs, timeout=timeout)
        return resp.text

    def share_token(self, pwd_id, passcode=""):
        url = "%s/share/sharepage/token?__t=%d" % (self.PC_API, int(time.time() * 1000))
        body = {"pwd_id": pwd_id, "passcode": passcode or ""}
        text = self._post_json(url, body, self._headers_common())
        data = json.loads(text)
        stoken = (data.get("data") or {}).get("stoken", "")
        if stoken:
            self._stoken_cache[pwd_id] = stoken
        return data, stoken

    def _get_stoken(self, pwd_id, passcode=""):
        if pwd_id in self._stoken_cache:
            return self._stoken_cache[pwd_id]
        _, stoken = self.share_token(pwd_id, passcode)
        return stoken

    def list_videos(self, share_url, passcode="", limit=0):
        m = self.SHARE_RE.search(share_url or "")
        if not m:
            return []
        pwd_id, url_pwd = m.group(1), m.group(2)
        pc = passcode or url_pwd or ""
        # 空结果先清缓存 token 换新 token 再走一遍：旧 token 失效/
        # 中途截断都会表现为整表为空，不能直接判分享失效。
        for attempt in range(2):
            try:
                stoken = self._get_stoken(pwd_id, pc)
            except Exception:
                stoken = ""
            if stoken:
                out = []
                self._walk(pwd_id, stoken, "0", out, depth=0, limit=limit)
                if out:
                    return out
            self._stoken_cache.pop(pwd_id, None)
        return []

    def _walk(self, pwd_id, stoken, pdir_fid, out, depth, limit=0):
        if depth > 12 or (limit and len(out) >= limit):
            return
        page = 1
        while True:
            url = ("%s/share/sharepage/detail?pr=UCBrowser&fr=pc"
                   "&pwd_id=%s&stoken=%s&pdir_fid=%s"
                   "&force=0&_page=%d&_size=50&_sort=file_type:asc,file_name:asc"
                   % (self.PC_API, pwd_id, urllib.parse.quote(stoken), pdir_fid, page))
            try:
                r = self._session.get(url, headers=self._headers_common(), timeout=10)
                data = r.json()
            except Exception:
                break
            items = (data.get("data") or {}).get("list") or []
            if not items:
                break
            for it in items:
                if it.get("dir"):
                    self._walk(pwd_id, stoken, it.get("fid", "0"), out, depth + 1, limit)
                elif it.get("file") and (it.get("category") in (1, 2)
                                         or _is_video_name(it.get("file_name"))):
                    out.append({"fid": it.get("fid", ""),
                                "file_name": it.get("file_name", "未命名"),
                                "size": it.get("size", 0),
                                "share_fid_token": it.get("share_fid_token", ""),
                                "pwd_id": pwd_id, "stoken": stoken})
                if limit and len(out) >= limit:
                    return
            if len(items) < 50:
                break
            page += 1

    def download_url_anon(self, pwd_id, fid, fid_token):
        try:
            stoken = self._get_stoken(pwd_id) or ""
        except Exception:
            stoken = ""
        body = {"fids": [fid], "fids_token": [fid_token], "pwd_id": pwd_id,
                "stoken": stoken, "speedup_session": ""}
        url = "%s/file/download?pr=UCBrowser&fr=wechat" % self.PC_API
        text = self._post_json(url, body, self._headers_anon())
        data = json.loads(text)
        arr = data.get("data") or []
        if not arr:
            return ""
        return arr[0].get("download_url", "") or ""

    def play_anonymous(self, pwd_id, fid, fid_token):
        dl = self.download_url_anon(pwd_id, fid, fid_token)
        if not dl:
            return {"parse": 0, "url": "", "header": self._headers_anon()}
        return {"parse": 0, "url": dl,
                "header": {"User-Agent": PC_UA, "Accept-Encoding": "identity",
                           "Referer": dl + "\\"}}



class QuarkDrive:
    PC_API = "https://drive-pc.quark.cn/1/clouddrive"
    RICH_PREVIEW_URL = "https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview"
    VIDEO_ATTEMPTS = [
        ("https://drive.quark.cn/1/clouddrive", "h5", "https://vt.quark.cn"),
        ("https://drive.quark.cn/1/clouddrive", "pc", "https://pan.quark.cn"),
        ("https://drive-h.quark.cn/1/clouddrive", "h5", "https://pan.quark.cn"),
    ]
    SHARE_RE = re.compile(r"https?://pan\.quark\.cn/s/([0-9a-zA-Z]+)")
    DL_PR = "pc"

    def __init__(self, cookie=""):
        self.cookie = cookie
        self.session = _Session()
        self.session.headers.update({
            "User-Agent": PC_UA if cookie else GUEST_UA,
            "Referer": "https://pan.quark.cn/",
            "Accept": "application/json, text/plain, */*",
        })
        self._stoken_cache = {}

    @staticmethod
    def _parse_share(share_url, passcode=""):
        s = (share_url or "").strip()
        m = QuarkDrive.SHARE_RE.search(s)
        if not m:
            return "", ""
        pwd_id = m.group(1)
        url_pwd = ""
        if "pwd=" in s:
            url_pwd = s.split("pwd=", 1)[1].split("&", 1)[0].split("#", 1)[0]
        return pwd_id, (passcode or url_pwd or "")

    def _headers(self):
        h = {
            "Referer": "https://pan.quark.cn/",
            "User-Agent": PC_UA if self.cookie else GUEST_UA,
            "Accept": "application/json, text/plain, */*",
        }
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _cdn_clean_headers(self):
        return {"User-Agent": GUEST_UA, "Accept": "*/*", "Accept-Encoding": "identity"}

    def cookie_header(self):
        parts = []
        ck = getattr(self.session, "cookies", None)
        try:
            if isinstance(ck, dict):
                parts += ["%s=%s" % (k, v) for k, v in ck.items()]
            else:
                for c in ck:
                    parts.append("%s=%s" % (c.name, c.value))
        except Exception:
            pass
        if self.cookie:
            parts.append(self.cookie)
        return "; ".join(parts)

    def _post_json(self, url, body, headers=None, timeout=20):
        hdrs = {"User-Agent": PC_UA if self.cookie else GUEST_UA,
                "Content-Type": "application/json; charset=utf-8"}
        if headers:
            hdrs.update(headers)
        resp = self.session.post(url, json=body, headers=hdrs, timeout=timeout)
        resp.encoding = "utf-8"
        return resp.text

    def share_token(self, pwd_id, passcode=""):
        url = f"{self.PC_API}/share/sharepage/token?__t={int(time.time() * 1000)}"
        body = {"pwd_id": pwd_id, "passcode": passcode or ""}
        try:
            text = self._post_json(url, body, self._headers())
            data = json.loads(text)
        except Exception:
            return {}, ""
        if data.get("code") != 0:
            return data, ""
        stoken = (data.get("data") or {}).get("stoken", "")
        if stoken:
            self._stoken_cache[pwd_id] = stoken
        return data, stoken

    def _get_stoken(self, pwd_id, passcode=""):
        if pwd_id in self._stoken_cache:
            return self._stoken_cache[pwd_id]
        _, stoken = self.share_token(pwd_id, passcode)
        return stoken

    def list_videos(self, share_url, passcode="", limit=0):
        pwd_id, pc = self._parse_share(share_url, passcode)
        if not pwd_id:
            return []
        # 同 UC：空结果清缓存 token 换新再走一遍，不直接判失效。
        for attempt in range(2):
            try:
                stoken = self._get_stoken(pwd_id, pc)
            except Exception:
                stoken = ""
            if stoken:
                out = []
                self._walk(pwd_id, stoken, "0", out, depth=0,
                           limit=limit, pdir_token="")
                if out:
                    return out
            self._stoken_cache.pop(pwd_id, None)
        return []

    def _walk(self, pwd_id, stoken, pdir_fid, out, depth, limit=0, pdir_token=""):
        if depth > 12 or (limit and len(out) >= limit):
            return
        page = 1
        while True:
            params = {
                "pr": "ucpro", "fr": "pc",
                "pwd_id": pwd_id, "stoken": stoken,
                "pdir_fid": pdir_fid, "force": 0,
                "_fetch_banner": 0, "_fetch_share": 0, "_fetch_total": 1,
                "_sort": "file_type:asc,file_name:asc",
                "share_fid_token": pdir_token,
                "_page": page, "_size": 50,
            }
            try:
                r = self.session.get(f"{self.PC_API}/share/sharepage/detail",
                                     params=params, headers=self._headers(), timeout=15)
                r.encoding = "utf-8"
                data = r.json()
            except Exception:
                break
            if data.get("code") != 0:
                break
            items = (data.get("data") or {}).get("list") or []
            if not items:
                break
            for it in items:
                is_dir = bool(it.get("dir")) or it.get("file_type") == 0
                if is_dir:
                    self._walk(pwd_id, stoken, it.get("fid", "0"), out, depth + 1,
                               limit, pdir_token=it.get("share_fid_token", "") or "")
                else:
                    fname = it.get("file_name", "未命名")
                    is_video = (it.get("category") in (1, 2)
                                or fname.lower().endswith(VIDEO_EXT))
                    if (it.get("file") or it.get("file_type") == 1) and is_video:
                        out.append({"fid": it.get("fid", ""),
                                    "file_name": fname,
                                    "size": it.get("size", 0) or 0,
                                    "share_fid_token": it.get("share_fid_token", "") or "",
                                    "pwd_id": pwd_id, "stoken": stoken})
                if limit and len(out) >= limit:
                    return
            meta = data.get("metadata") or {}
            size = meta.get("_size", 50)
            count = meta.get("_count", len(items))
            total = meta.get("_total", len(items))
            if count < size or page * size >= total:
                break
            page += 1

    @staticmethod
    def _iter_video_urls(data):
        if isinstance(data, dict):
            for v in data.values():
                yield from QuarkDrive._iter_video_urls(v)
        elif isinstance(data, list):
            for v in data:
                yield from QuarkDrive._iter_video_urls(v)
        elif isinstance(data, str) and data.startswith("http"):
            yield data

    def _rich_preview(self, pwd_id, stoken, fid, fid_token):
        headers = {
            "User-Agent": GUEST_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://vt.quark.cn/",
            "Origin": "https://vt.quark.cn",
            "x-clouddrive-st": "null",
        }
        params = {
            "fid": fid, "fid_token": fid_token,
            "fr": "h5", "pr": "ucpro",
            "pwd_id": pwd_id, "stoken": stoken,
        }
        try:
            r = self.session.get(self.RICH_PREVIEW_URL, params=params,
                                 headers=headers, timeout=15)
            if "text/html" in r.headers.get("Content-Type", "").lower():
                return ""
            d = r.json()
            if d.get("code") != 0:
                return ""
            return (d.get("data") or {}).get("download_url") or ""
        except Exception:
            return ""

    def _video_preview(self, pwd_id, stoken, fid, fid_token):
        fallback_m3u8 = ""
        for base, fr, site in self.VIDEO_ATTEMPTS:
            headers = {
                "User-Agent": GUEST_UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": site + "/",
                "Origin": site,
                "x-clouddrive-st": "null",
            }
            params = {
                "fid": fid, "fid_token": fid_token,
                "fr": fr, "pr": "ucpro",
                "pwd_id": pwd_id, "stoken": stoken,
                "resolution": "low,normal,high,super,2k,4k",
                "supports": "fmp4,m3u8,dolby_vision",
            }
            try:
                r = self.session.get(base + "/share/sharepage/video/preview",
                                     params=params, headers=headers, timeout=15)
                if "text/html" in r.headers.get("Content-Type", "").lower():
                    continue
                d = r.json()
                if d.get("code") != 0:
                    continue
                data = d.get("data") or {}
                for v in self._iter_video_urls(data):
                    if "drive.quark.cn" in v or "dl-c-" in v:
                        if ".m3u8" not in v.lower():
                            return v
                        if not fallback_m3u8:
                            fallback_m3u8 = v
            except Exception:
                continue
        return fallback_m3u8

    def _warm_session(self, pwd_id, stoken):
        names = set()
        ck = getattr(self.session, "cookies", None)
        try:
            if isinstance(ck, dict):
                names = set(ck.keys())
            else:
                names = {c.name for c in ck}
        except Exception:
            pass
        if "__pugs" in names:
            return
        try:
            self._walk(pwd_id, stoken, "0", [], depth=0, limit=1)
        except Exception:
            pass

    def _file_download(self, pwd_id, stoken, fid, fid_token):
        self._warm_session(pwd_id, stoken)
        body = {"fids": [fid], "fids_token": [fid_token], "pwd_id": pwd_id, "stoken": stoken}
        url = f"{self.PC_API}/file/download?pr={self.DL_PR}&fr=pc"
        try:
            text = self._post_json(url, body, self._headers())
            data = json.loads(text)
        except Exception:
            return {}
        arr = data.get("data") or []
        if not arr:
            return {}
        it = arr[0]
        dl = it.get("download_url", "") or ""
        if not dl:
            return {}
        h = {"User-Agent": PC_UA, "Accept-Encoding": "identity", "Referer": "https://pan.quark.cn"}
        ck = self.cookie_header()
        if ck:
            h["Cookie"] = ck
        return {"url": dl, "size": int(it.get("size") or 0),
                "name": it.get("file_name", ""), "headers": h}

    def download_info(self, pwd_id, fid, fid_token):
        try:
            stoken = self._get_stoken(pwd_id) or ""
        except Exception:
            stoken = ""
        if not stoken:
            return {}
        if self.cookie:
            res = self._file_download(pwd_id, stoken, fid, fid_token)
            if res.get("url"):
                return res
        dl = self._rich_preview(pwd_id, stoken, fid, fid_token)
        if not dl:
            dl = self._video_preview(pwd_id, stoken, fid, fid_token)
        if dl:
            return {"url": dl, "size": 0, "name": "", "headers": self._cdn_clean_headers()}
        if not self.cookie:
            return self._file_download(pwd_id, stoken, fid, fid_token)
        return {}

    def download_url_anon(self, pwd_id, fid, fid_token):
        return self.download_info(pwd_id, fid, fid_token).get("url", "") or ""

    def play_anonymous(self, pwd_id, fid, fid_token):
        info = self.download_info(pwd_id, fid, fid_token)
        dl = info.get("url", "") or ""
        if not dl:
            return {"parse": 0, "url": "", "header": self._headers()}
        return {"parse": 0, "url": dl, "header": info.get("headers") or self._cdn_clean_headers()}

    def stream_alive(self, dl, timeout=6, headers=None):
        if not dl:
            return False
        h = dict(headers or self._cdn_clean_headers())
        h["Range"] = "bytes=0-0"
        try:
            r = _http_get(dl, headers=h, timeout=timeout)
            ok = r.status_code in (200, 206)
            try:
                r.close()
            except Exception:
                pass
            return ok
        except Exception:
            return False


_LSP_TL = threading.local()


class LocalStreamProxy:
    _inst = None
    _tls_ctx = None
    _tls_lock = threading.Lock()

    @classmethod
    def instance(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    def __init__(self):
        self._srv = None
        self._port = 0
        self._items = {}
        self._seq = 0
        self._lock = threading.Lock()
        self.thread = 128
        self.block = 256 << 10
        self.preload = 4 << 20
        self.cache_max = 24 << 20
        self._pool = ThreadPoolExecutor(max_workers=192)
        self._warm_pool = ThreadPoolExecutor(max_workers=16)

    def _ensure_server(self):
        if self._srv is not None:
            return True
        try:
            import http.server as _hs
            import socketserver as _ss
            outer = self

            class _Handler(_hs.BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"
                timeout = 30

                def log_message(self, *a):
                    pass

                def do_HEAD(self):
                    self.do_GET()

                def do_GET(self):
                    outer._handle(self)

            class _Server(_ss.ThreadingMixIn, _hs.HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

                def handle_error(self, request, client_address):
                    pass

            self._srv = _Server(("127.0.0.1", 0), _Handler)
            self._port = self._srv.server_address[1]
            threading.Thread(target=self._srv.serve_forever,
                             kwargs={"poll_interval": 0.3}, daemon=True).start()
            return True
        except Exception:
            self._srv = None
            return False

    def base_url(self):
        return "http://127.0.0.1:%d" % self._port

    def register(self, url, headers=None, size=0, refresh=None):
        if not url or not self._ensure_server():
            return ""
        it = {"url": url, "headers": dict(headers or {}), "size": int(size or 0),
              "refresh": refresh, "cache": {}, "corder": [], "csize": 0, "busy": {}}
        with self._lock:
            self._seq += 1
            sid = "%08x" % ((self._seq * 2654435761) & 0xFFFFFFFF)
            self._items[sid] = it
            if len(self._items) > 96:
                for k in list(self._items.keys())[:48]:
                    self._items.pop(k, None)
        self._start_warm(it)
        return sid

    @staticmethod
    def _tls():
        if LocalStreamProxy._tls_ctx is None:
            with LocalStreamProxy._tls_lock:
                if LocalStreamProxy._tls_ctx is None:
                    try:
                        LocalStreamProxy._tls_ctx = _lsp_ssl._create_unverified_context()
                    except Exception:
                        ctx = _lsp_ssl.create_default_context()
                        ctx.check_hostname = False
                        ctx.verify_mode = _lsp_ssl.CERT_NONE
                        LocalStreamProxy._tls_ctx = ctx
        return LocalStreamProxy._tls_ctx

    @staticmethod
    def _split(url):
        u = _lsp_urlsplit(url)
        scheme = (u.scheme or "https").lower()
        host = u.hostname or ""
        port = u.port or (443 if scheme == "https" else 80)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        return scheme, host, port, path

    def _conn(self, url):
        scheme, host, port, _p = self._split(url)
        key = (scheme, host, port)
        c = getattr(_LSP_TL, "c", None)
        if c is not None and getattr(_LSP_TL, "k", None) == key:
            return c
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        if scheme == "https":
            c = _lsp_http.HTTPSConnection(host, port, timeout=30, context=self._tls())
        else:
            c = _lsp_http.HTTPConnection(host, port, timeout=30)
        _LSP_TL.c = c
        _LSP_TL.k = key
        return c

    @staticmethod
    def _drop():
        c = getattr(_LSP_TL, "c", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        _LSP_TL.c = None
        _LSP_TL.k = None

    def _maybe_refresh(self, it):
        if not it.get("refresh"):
            return False
        lock = it.setdefault("_rlock", threading.Lock())
        with lock:
            if time.time() - it.get("_refreshed_at", 0) < 15:
                return bool(it.get("url"))
            it["_refreshed_at"] = time.time()
            try:
                url, headers = it["refresh"]() or ("", {})
                if url:
                    it["url"] = url
                    it["headers"] = dict(headers or {})
                    return True
            except Exception:
                pass
            return False

    def _fetch_block(self, it, start, end):
        sh = int(it.get("shift") or 0)
        want = end - start + 1
        if want <= 0:
            return b""
        for attempt in range(3):
            url = it.get("url") or ""
            if not url:
                return b""
            h = dict(it.get("headers") or {})
            h["Range"] = "bytes=%d-%d" % (start + sh, end + sh)
            h["Accept-Encoding"] = "identity"
            h.setdefault("User-Agent", "Mozilla/5.0")
            try:
                _scheme, _host, _port, path = self._split(url)
                c = self._conn(url)
                c.request("GET", path, headers=h)
                r = c.getresponse()
                if r.status not in (200, 206):
                    try:
                        r.read(8192)
                    except Exception:
                        pass
                    self._drop()
                    if self._maybe_refresh(it):
                        continue
                    return b""
                buf, got = [], 0
                while got < want:
                    d = r.read(min(131072, want - got))
                    if not d:
                        break
                    buf.append(d)
                    got += len(d)
                if got >= want:
                    return b"".join(buf)[:want]
                self._drop()
            except Exception:
                self._drop()
                if attempt < 2 and self._maybe_refresh(it):
                    continue
        return b""

    def _total_size(self, it):
        if it.get("size"):
            return it["size"]
        lock = it.setdefault("_slock", threading.Lock())
        with lock:
            if it.get("size"):
                return it["size"]
            sh = int(it.get("shift") or 0)
            url = it.get("url") or ""
            try:
                h = dict(it.get("headers") or {})
                h["Range"] = "bytes=%d-%d" % (sh, sh)
                h["Accept-Encoding"] = "identity"
                h.setdefault("User-Agent", "Mozilla/5.0")
                _scheme, _host, _port, path = self._split(url)
                c = self._conn(url)
                c.request("GET", path, headers=h)
                r = c.getresponse()
                m = re.search(r"/(\d+)\s*$", r.getheader("Content-Range") or "")
                if m:
                    it["size"] = int(m.group(1))
                ct = r.getheader("Content-Type")
                if ct:
                    it["ctype"] = ct
                try:
                    r.read(4096)
                except Exception:
                    pass
                self._drop()
            except Exception:
                self._drop()
        return it.get("size") or 0

    @staticmethod
    def _parse_range(hdr, total):
        start, end = 0, (total - 1 if total else 0)
        if hdr:
            m = re.search(r"bytes=(\d*)-(\d*)", hdr)
            if m:
                s, e = m.group(1), m.group(2)
                if s == "" and e:
                    n = int(e)
                    start = max(0, total - n)
                    end = total - 1
                else:
                    start = int(s or 0)
                    end = int(e) if e else (total - 1 if total else start)
        if total and end >= total:
            end = total - 1
        if end < start:
            end = start
        return start, end

    def _sniff(self, it):
        lock = it.setdefault("_slock", threading.Lock())
        with lock:
            if "_sniffed" in it:
                return
            it["_sniffed"] = True
            head = b""
            try:
                head = self._fetch_range(it, 0, 511) or b""
            except Exception:
                pass
            it["shift"], it["ctype"] = self._sniff_head(head, it.get("url") or "")

    @staticmethod
    def _sniff_head(head, url):
        shift, ctype = 0, ""
        if head:
            i = head.find(b"\x1a\x45\xdf\xa3", 0, 48)
            j = head.find(b"ftyp", 0, 48)
            if j >= 4 and not (8 <= int.from_bytes(head[j - 4:j], "big") <= 64):
                j = -1
            if i >= 0 and (j < 4 or i <= j - 4):
                shift, ctype = i, "video/x-matroska"
            elif j >= 4:
                shift = j - 4
                ctype = "video/quicktime" if head[j + 4:j + 6] == b"qt" else "video/mp4"
            elif head[:3] == b"FLV":
                ctype = "video/x-flv"
            elif len(head) >= 377 and head[0] == 0x47 and head[188] == 0x47 and head[376] == 0x47:
                ctype = "video/mp2t"
            elif head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
                ctype = "audio/mpeg"
        if not ctype:
            ctype = LocalStreamProxy._ext_mime(url)
        return shift, ctype

    @staticmethod
    def _ext_mime(url):
        ext = os.path.splitext((url or "").split("?")[0].lower())[1]
        return {".mp4": "video/mp4", ".mkv": "video/x-matroska", ".flv": "video/x-flv",
                ".ts": "video/mp2t", ".m3u8": "application/vnd.apple.mpegurl",
                ".avi": "video/x-msvideo", ".mov": "video/quicktime"}.get(ext, "video/mp4")

    def _fetch_range(self, it, start, end):
        return self._fetch_block(it, start, end)

    def _chunk(self, off):
        if off < (16 << 20):
            return 64 << 10
        if off < (64 << 20):
            return 128 << 10
        return max(65536, int(self.block or (256 << 10)))

    def _cache_put(self, it, p, d):
        cache = it.get("cache")
        if cache is None or p in cache:
            return
        cache[p] = d
        it["csize"] = it.get("csize", 0) + len(d)
        order = it.setdefault("corder", [])
        order.append(p)
        cap = max(4 << 20, int(self.cache_max or (24 << 20)))
        while it["csize"] > cap and order:
            k = order.pop(0)
            old = cache.pop(k, None)
            if old is not None:
                it["csize"] -= len(old)

    def _queue_block(self, it, p, b, pool=None):
        hit = it.get("cache", {}).get(p)
        if hit is not None and len(hit) == b - p + 1:
            return None
        busy = it.setdefault("busy", {})
        cur = busy.get(p)
        if cur is not None and cur[0] == b:
            return cur[1]
        f = (pool or self._pool).submit(self._fetch_block, it, p, b)
        busy[p] = (b, f)

        def _done(ff, p=p, b=b):
            try:
                d = ff.result()
            except Exception:
                d = b""
            if d and len(d) == b - p + 1:
                self._cache_put(it, p, d)
            cur2 = busy.get(p)
            if cur2 is not None and cur2[1] is ff:
                busy.pop(p, None)

        f.add_done_callback(_done)
        return f

    def _start_warm(self, it):
        if it.get("warm") or self.preload <= 0:
            return
        it["warm"] = True

        def run():
            try:
                self._sniff(it)
                total = self._total_size(it) - int(it.get("shift") or 0)
                if total <= 0:
                    return
                top = min(total, self.preload)
                jobs, p = [], 0
                while p < top:
                    b = min(top - 1, p + self._chunk(p) - 1)
                    jobs.append((p, b))
                    p = b + 1
                for a, b in jobs:
                    self._queue_block(it, a, b, pool=self._warm_pool)
            except Exception:
                pass

        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            pass

    def _pump(self, it, handler, start, end):
        total = end - start + 1
        if total <= 0:
            return True
        wfile = handler.wfile
        bounds, pos = [], start
        while pos <= end:
            b = min(end, pos + self._chunk(pos - start) - 1)
            bounds.append((pos, b))
            pos = b + 1
        n = len(bounds)
        W = max(1, int(self.thread or 128))
        look = min(n, W * 2)
        cache = it.setdefault("cache", {})
        pending = {}
        idx = 0

        def push(i):
            p, b = bounds[i]
            hit = cache.get(p)
            if hit is not None and len(hit) == b - p + 1:
                pending[p] = hit
                return
            pending[p] = self._queue_block(it, p, b)

        while idx < look:
            push(idx)
            idx += 1

        ok = True
        for k in range(n):
            p, b = bounds[k]
            v = pending.pop(p, None)
            if v is None:
                hit = cache.get(p)
                if hit is not None and len(hit) == b - p + 1:
                    v = hit
                else:
                    v = self._queue_block(it, p, b) or self._pool.submit(self._fetch_block, it, p, b)
            if isinstance(v, bytes):
                d = v
            else:
                try:
                    d = v.result(timeout=90)
                except Exception:
                    d = b""
            if not d:
                ok = False
                break
            try:
                wfile.write(d)
                wfile.flush()
            except Exception:
                ok = False
                break
            while idx < n and len(pending) < look:
                push(idx)
                idx += 1
        return ok

    @staticmethod
    def _empty(handler, code):
        try:
            handler.send_response(code)
            handler.send_header("Content-Length", "0")
            handler.end_headers()
        except Exception:
            pass

    def _handle(self, handler):
        try:
            path = handler.path.split("?")[0].strip("/")
            parts = path.split("/")
            if len(parts) != 2 or parts[0] not in ("s", "probe"):
                self._empty(handler, 404)
                return
            mode, sid = parts
            with self._lock:
                it = self._items.get(sid)
            if not it:
                self._empty(handler, 404)
                return
            if mode == "probe":
                body = self._fetch_range(it, 0, 255)
                handler.send_response(200 if body else 502)
                handler.send_header("Content-Type", "application/octet-stream")
                handler.send_header("Content-Length", str(len(body)))
                handler.end_headers()
                if body:
                    handler.wfile.write(body)
                return
            self._sniff(it)
            total = self._total_size(it) - int(it.get("shift") or 0)
            if total <= 0:
                self._empty(handler, 502)
                return
            raw = handler.headers.get("Range") or ""
            first = re.search(r"bytes=(\d+)", raw)
            if first and total and int(first.group(1)) >= total:
                handler.send_response(416)
                handler.send_header("Content-Range", "bytes */%d" % total)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
                return
            start, end = self._parse_range(raw, total)
            length = end - start + 1
            has_range = bool(handler.headers.get("Range"))
            handler.send_response(206 if has_range else 200)
            handler.send_header("Content-Type", it.get("ctype") or self._ext_mime(it.get("url") or ""))
            handler.send_header("Accept-Ranges", "bytes")
            handler.send_header("Content-Length", str(length))
            if has_range:
                handler.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
            handler.end_headers()
            if handler.command == "HEAD":
                return
            if not self._pump(it, handler, start, end):
                handler.close_connection = True
        except Exception:
            try:
                handler.send_response(500)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            except Exception:
                pass




class Spider(_BaseSpider):
    host = _HOST
    headers = {'User-Agent': _UA}
    _cache = {}
    _last_kw = ''
    _titles = {}
    quark = None
    uc = None
    proxy = None
    accel_on = True
    only_video = True
    _ext_host = ''
    _cookie = ''
    _uc_cookie = ''
    _syp_key = _SYP_KEY
    _syp_iv = _SYP_IV
    _slow_cache = {}
    _proxy_ok_at = 0
    _page_cache = {}
    _detail_cache = {}
    _play_cache = {}
    _search_map = {}
    _cache_lock = threading.Lock()

    def __init__(self):
        self._slow_cache = {}
        self._proxy_ok_at = 0

    def _ensure(self):
        if getattr(self, 'quark', None) is None:
            self.quark = QuarkDrive(getattr(self, '_cookie', '') or '')
        if getattr(self, 'uc', None) is None:
            self.uc = UCDrive(getattr(self, '_uc_cookie', '') or '')
        if getattr(self, 'proxy', None) is None:
            try:
                self.proxy = LocalStreamProxy.instance()
            except Exception:
                self.proxy = None
        if not getattr(self, 'host', ''):
            self.host = _HOST
        if not hasattr(self, '_slow_cache') or self._slow_cache is None:
            self._slow_cache = {}

    def init(self, extend=''):
        self.only_video = True
        try:
            e = str(extend or '').strip()
            d = {}
            if e.startswith('http'):
                self.host = e.rstrip('/')
            elif e:
                d = json.loads(e)
                if isinstance(d, dict):
                    h = d.get('host') or d.get('api') or d.get('url')
                    if h:
                        self.host = str(h).rstrip('/')
                    self._cookie = d.get('quark_cookie') or d.get('cookie') or ''
                    self._uc_cookie = d.get('uc_cookie') or ''
                    if d.get('key'):
                        self._syp_key = str(d['key']).encode('utf-8')
                    if d.get('iv'):
                        self._syp_iv = str(d['iv']).encode('utf-8')
                    self.accel_on = str(d.get('accel', '1')).strip().lower() \
                        not in ('0', 'false', 'no', 'off')
                    if 'only_video' in d:
                        self.only_video = str(d.get('only_video')).strip().lower() \
                            not in ('0', 'false', 'no', 'off', 'none', '')
            self._ext_host = self.host if self.host not in ('', _HOST) else ''
            self.quark = QuarkDrive(self._cookie or '')
            self.uc = UCDrive(getattr(self, '_uc_cookie', '') or '')
            self.proxy = LocalStreamProxy.instance()
            if isinstance(d, dict) and d.get('accel_thread'):
                try:
                    self.proxy.thread = max(1, min(128, int(d['accel_thread'])))
                except Exception:
                    pass
        except Exception:
            pass
        self._ensure()
        self.headers = {'User-Agent': _UA}

    def getName(self):
        return '搜云盘┃最新'

    # ---- 搜云盘最新/搜索（souyunpan.cc，AES 解密）----
    @classmethod
    def _cache_get(cls, store, key, ttl):
        try:
            with cls._cache_lock:
                ent = store.get(key)
                if ent and time.time() - ent[1] < ttl:
                    return copy.deepcopy(ent[0])
        except Exception:
            pass
        return None

    @classmethod
    def _cache_put(cls, store, key, val, cap=120):
        try:
            with cls._cache_lock:
                store[key] = (copy.deepcopy(val), time.time())
                while len(store) > cap:
                    store.pop(next(iter(store)), None)
        except Exception:
            pass

    def _syp(self, params, timeout=8, budget=14):
        self._ensure()
        host = (getattr(self, 'host', '') or _HOST).rstrip('/')
        url = host + '/api/search.php?' + urllib.parse.urlencode(params)
        key = getattr(self, '_syp_key', None) or _SYP_KEY
        iv = getattr(self, '_syp_iv', None) or _SYP_IV
        uas = ('okhttp/4.9.0',
               'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 '
               'Chrome/120.0.0.0 Mobile Safari/537.36')
        deadline = time.time() + max(3, budget)
        for _try in range(6):
            remain = deadline - time.time()
            if remain < 0.8:
                break
            raw = None
            try:
                # 桌面 UA 会被站方掐连接；okhttp/移动 UA 轮换重试，
                # 截断（IncompleteRead）的 partial 若已是完整密文
                # 照样解密采纳，不整包丢弃。
                req = urllib.request.Request(url, headers={
                    'User-Agent': uas[_try % len(uas)], 'Accept': '*/*'})
                with urllib.request.urlopen(req, timeout=min(timeout, remain),
                                            context=_CTX) as r:
                    raw = r.read()
            except Exception as e:
                raw = getattr(e, 'partial', None)
                if not raw:
                    if deadline - time.time() > 1:
                        time.sleep(min(0.4, 0.15 * (_try + 1)))
                    continue
            try:
                txt = raw.decode('utf-8', 'ignore').strip()
                if txt.startswith('{'):
                    return json.loads(txt)
                txt = re.sub(r'[^0-9a-fA-F]', '', txt)
                if len(txt) % 2:
                    txt = txt[:-1]
                dec = _aes_cbc_decrypt(key, iv, bytes.fromhex(txt))
                j = json.loads(dec.decode('utf-8', 'ignore'))
                if isinstance(j, dict) and j.get('items') is not None:
                    return j
            except Exception:
                continue
        return None

    @staticmethod
    def _fmt_dt(v):
        try:
            return time.strftime('%m-%d', time.localtime(int(v)))
        except Exception:
            return ''

    @staticmethod
    def _pan_of(link, cat=''):
        # 盘判定以链接域名为准（决定实际播放路），category 兜底
        low = (link or '').lower()
        for pan, domains in _PAN_DOMAINS:
            for d in domains:
                if d in low:
                    return pan
        return _CAT_PAN.get(str(cat or '').strip(), '')

    def _pan_pic(self, pan):
        pic = _PAN_PICS.get(pan)
        if pic:
            return pic
        if pan not in _PAN_PIC_B64:
            return ''
        # 阿里/115 内嵌图经本地代理出图；取不到代理基址回空，
        # 标题前缀+remarks 仍可分盘，不借别盘图。
        try:
            u = self.getProxyUrl(True) or ''
        except Exception:
            try:
                u = self.getProxyUrl() or ''
            except Exception:
                u = ''
        u = str(u).strip()
        if u.endswith('?do=py'):
            u = u[:-6]
        if not u:
            return ''
        sep = '&' if '?' in u else '?'
        out = u + sep + 'do=py&type=panpic&pan=' + pan
        sk = getattr(self, 'siteKey', '') or ''
        if sk:
            out += '&siteKey=' + urllib.parse.quote(str(sk), safe='')
        return out

    @staticmethod
    def _is_non_video(note):
        t = str(note or '').lower()
        for w in _NV_HARD:
            if w in t:
                return True
        if not any(w in t for w in _NV_SOFT):
            return False
        if any(w in t for w in _V_MARK):
            return False
        if re.search(r'(^|[^a-z])ep\d|s\d+e\d', t):
            return False
        return True

    def _only_video(self):
        return bool(getattr(self, 'only_video', True))

    def _filter_video(self, items):
        if not self._only_video():
            return list(items or [])
        return [it for it in (items or [])
                if isinstance(it, dict)
                and not self._is_non_video(it.get('note'))]

    def _card(self, item, show_pan=False):
        link = str(item.get('url') or '').strip()
        if not link:
            return None
        pwd = str(item.get('password') or '').strip()
        if pwd and 'pwd=' not in link and 'password=' not in link:
            link += ('&' if '?' in link else '?') + 'pwd=' + pwd
        cat = str(item.get('category') or '').strip()
        pan = self._pan_of(link, cat)
        label = _PAN_LABEL.get(pan) or _CAT_LABEL.get(cat, cat or '网盘')
        title = _clean(item.get('note')) or _clean(item.get('title')) \
            or (label + '分享')
        title = re.sub(r'^名称[：:]\s*', '', title)
        if pan == 'quark':
            vod_id = link
            Spider._titles[link] = title
        elif pan == 'uc':
            vod_id = link
            Spider._titles[link] = title
        else:
            vod_id = 'push://' + link
        pic = self._pan_pic(pan)
        # 混合列表（搜索/最新 all）标题带【盘名】前缀，图挂了也在；
        # 单盘分类页不加。详情标题仍用 _titles 里的干净标题。
        name = ('【%s】%s' % (label, title)) if show_pan else title
        remarks = label
        dt = self._fmt_dt(item.get('datetime'))
        if dt:
            remarks += ' · ' + dt
        card = {'vod_id': vod_id, 'vod_name': name, 'vod_pic': pic,
                'vod_remarks': remarks}
        card.update(_STYLE)
        return card

    def _cards(self, items, show_pan=False):
        out, seen = [], set()
        for it in items or []:
            if not isinstance(it, dict):
                continue
            c = self._card(it, show_pan=show_pan)
            if c and c['vod_id'] not in seen:
                seen.add(c['vod_id'])
                out.append(c)
        return out

    def _latest(self, tid, pg):
        cat = _CAT_NAME.get(str(tid or 'all').strip().lower(), '')
        # 只看影视时多拉补量：size 40 筛掉非影视后一页仍约 30+ 条
        size = 40 if self._only_video() else 30
        ckey = ('new4', str(tid or 'all').lower(), pg, size,
                (getattr(self, 'host', '') or _HOST))
        hit = self._cache_get(Spider._page_cache, ckey, 45 if pg == 1 else 180)
        if hit is not None:
            return hit
        params = {'u': 'new', 'page': pg, 'size': size}
        if cat:
            params['category'] = cat
        j = self._syp(params, budget=15)
        if not isinstance(j, dict):
            stale = self._cache_get(Spider._page_cache, ckey, 1800)
            if stale is not None:
                return stale
            return {'list': [], 'page': pg, 'pagecount': pg,
                    'limit': size, 'total': 0}
        raw = j.get('items') or []
        cards = self._cards(self._filter_video(raw),
                            show_pan=(cat == ''))
        total = int(j.get('total') or 0)
        if not cards and pg > 1:
            # 接口越界回 total=0；最新池封顶 1000，尾页据此报
            return {'list': [], 'page': pg, 'pagecount': pg - 1,
                    'limit': size, 'total': min(1000, (pg - 1) * size)}
        pagecount = max(1, (total + size - 1) // size) if total else pg
        # total 按过滤后比例估算，pagecount 按原始池算保证能翻到底
        total_est = int(total * len(cards) / float(len(raw))) \
            if total and raw else (total or len(cards))
        out = {'list': cards, 'page': pg, 'pagecount': pagecount,
               'limit': size, 'total': total_est}
        self._cache_put(Spider._page_cache, ckey, out)
        return out

    def homeContent(self, filter=False):
        classes = []
        for tid, name, _full in _CATS:
            c = {'type_id': tid, 'type_name': name}
            c.update(_STYLE)
            classes.append(c)
        return {'class': classes,
                'list': self._latest('all', 1).get('list') or [],
                'filters': {}}

    def homeVideoContent(self):
        return {'list': self._latest('all', 1).get('list') or []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        return self._latest(tid, pg)

    def searchContent(self, key, quick=False, pg='1'):
        kw0 = str(key or '').strip()
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        size = 40 if self._only_video() else 30
        if not kw0:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': size,
                    'total': 0}
        ckey = ('search5', kw0.lower(), pg, size, self._only_video(),
                (getattr(self, 'host', '') or _HOST))
        hit = self._cache_get(Spider._page_cache, ckey, 60)
        if hit is not None:
            return hit
        variants = _kw_variants(kw0) or [kw0]
        start = time.time()
        # 翻页沿用第一页命中的变体词与模式，不重复试原词；
        # 新进程直调第 2 页时用清洗词精确搜
        mapped = Spider._search_map.get(kw0.lower())
        if pg > 1 and mapped:
            tries = [(mapped[0], mapped[1])]
        elif pg > 1:
            tries = [(variants[0], False)]
        else:
            tries = [(v, False) for v in variants]
            tries.append((variants[-1], True))  # 最后 seg 模糊兜底
        j = None
        actual, seg, var_idx = variants[0], False, 0
        relevant, hidden = [], 0
        for ti, (cand_kw, cand_seg) in enumerate(tries):
            remain = 13 - (time.time() - start)
            if ti > 0 and remain < 2:
                break
            params = {'u': 'wpapi', 'action': 'search', 'kw': cand_kw,
                      'page': pg, 'size': size}
            if cand_seg:
                params['mode'] = 'seg'
            # 精确模式不带 mode：total 真、结果全相关（实测）；
            # seg 分词模糊搜 total 封顶 1000 混池，只作最后兜底
            budget = 13 if len(tries) == 1 else max(3, min(6, remain))
            jj = self._syp(params, timeout=8, budget=budget)
            if not isinstance(jj, dict):
                if ti == 0:
                    j = None
                break  # 网络失败不放宽阶梯，避免连环重试拖超时
            thr = 0.6 if cand_seg else 0.5
            rel, hid = [], 0
            for it in jj.get('items') or []:
                if not isinstance(it, dict):
                    continue
                sc = _rel_score(it.get('note'), cand_kw)
                if sc < thr:
                    continue
                it = dict(it)
                it['_score'] = sc
                if self._only_video() and self._is_non_video(it.get('note')):
                    hid += 1
                    continue
                rel.append(it)
            j, actual, seg, var_idx = jj, cand_kw, cand_seg, ti
            relevant, hidden = rel, hid
            # 相关结果（含被只看影视隐藏）即命中，不再放宽；
            # 第一页相关为 0 才换下一变体
            if rel or hid or pg > 1:
                break
        if not isinstance(j, dict):
            stale = self._cache_get(Spider._page_cache, ckey, 1800)
            if stale is not None:
                return stale
            return {'list': [], 'page': pg, 'pagecount': pg,
                    'limit': size, 'total': 0}
        if pg == 1:
            Spider._search_map[kw0.lower()] = (actual, seg)
            while len(Spider._search_map) > 60:
                Spider._search_map.pop(next(iter(Spider._search_map)), None)
        # 放宽变体/模糊结果：带原季号排前面，其次相关性分，防串季
        if (seg or var_idx > 0) and len(relevant) > 1:
            m = re.search(r'第[0-9一二三四五六七八九十百]+季', kw0)
            sp = _norm_score(m.group(0)) if m else ''
            relevant.sort(key=lambda it: (
                0 if sp and sp in _norm_score(it.get('note')) else 1,
                -it.get('_score', 0)))
        cards = self._cards(relevant, show_pan=True)
        total = int(j.get('total') or 0)
        raw_n = len(j.get('items') or [])
        if not cards:
            # 相关但全被只看影视隐藏：报真 total 与下一页，
            # 与真搜空（total 0）分开，不误导
            if hidden and total > pg * size:
                return {'list': [], 'page': pg, 'pagecount': pg + 1,
                        'limit': size, 'total': total}
            return {'list': [], 'page': pg,
                    'pagecount': pg if pg == 1 else pg - 1,
                    'limit': size, 'total': 0}
        if raw_n < size:
            pagecount = pg
            total_est = (pg - 1) * size + len(cards)
        elif seg:
            ratio = (len(relevant) + hidden) / float(raw_n or 1)
            total_est = max((pg - 1) * size + len(cards),
                            int(total * ratio)) if total else len(cards)
            pagecount = max(pg, (total_est + size - 1) // size)
            if ratio < 0.34:
                pagecount = min(pagecount, pg + 1)
        else:
            # 精确 total 真值：pagecount 按原始池算翻到底，
            # total 按可见比例估算
            pagecount = max(pg, (total + size - 1) // size) if total else pg
            total_est = int(total * len(cards) / float(raw_n)) \
                if total and raw_n else (total or len(cards))
            total_est = max(total_est, (pg - 1) * size + len(cards))
        out = {'list': cards, 'page': pg, 'pagecount': pagecount,
               'limit': size, 'total': total_est}
        self._cache_put(Spider._page_cache, ckey, out)
        return out

    # ---- 双无限播放（夸克天扬无限 / UC天扬UC无限）----
    @staticmethod
    def _fmt_size(sz):
        try:
            sz = int(sz or 0)
        except Exception:
            sz = 0
        if sz >= 1073741824:
            return '%.1fG' % (sz / 1073741824)
        if sz > 0:
            return '%.0fM' % (sz / 1048576)
        return ''

    def _ep_display(self, fname, idx, size=0):
        raw = (fname or '').strip()
        m = re.search(r'\.(mp4|mkv|avi|ts|m2ts|flv|wmv|mov|rmvb|rm|webm|m4v|mpg|mpeg|iso|m3u8)$', raw, re.I)
        ext = m.group(1).upper() if m else ''
        base = raw[:m.start()] if m else raw
        parts = [base or str(idx)]
        sz = self._fmt_size(size)
        if sz:
            parts.append(sz)
        if ext:
            parts.append(ext)
        return ' · '.join(parts)

    @staticmethod
    def _ep_id(prefix, it):
        payload = json.dumps([it.get('fid') or '', it.get('pwd_id') or '',
                              it.get('share_fid_token') or ''],
                             ensure_ascii=False).encode('utf-8')
        return prefix + base64.urlsafe_b64encode(payload).decode('ascii').rstrip('=')

    @staticmethod
    def _ep_decode(rest):
        if '__' in rest and '+' in rest:  # 旧版收藏兼容
            head, pwd_id, fid_token = rest.rsplit('+', 2)
            return head.split('__', 1)[-1], pwd_id, fid_token
        raw = base64.urlsafe_b64decode(rest + '=' * (-len(rest) % 4))
        fid, pwd_id, fid_token = json.loads(raw.decode('utf-8'))
        return fid, pwd_id, fid_token

    def detailContent(self, ids):
        self._ensure()
        if isinstance(ids, (list, tuple)):
            vod_id = str(ids[0]) if ids else ''
        else:
            vod_id = str(ids or '')
        mq = re.search(r'(https?://pan\.quark\.cn/s/[^\s"\'<>]+)', vod_id)
        mu = re.search(r'(https?://drive\.uc\.cn/s/[^\s"\'<>]+)', vod_id)
        if not mq and not mu:
            return {'list': [{'vod_id': vod_id, 'vod_name': '提示',
                              'vod_pic': _PIC, 'vod_play_from': '天扬无限',
                              'vod_play_url': '仅支持夸克/UC分享链接$none'}]}
        pan = 'quark' if mq else 'uc'
        link = (mq or mu).group(1).rstrip(',，;；)）')
        mp = re.search(r'(?:提取码|访问码|密码)\s*[：:]?\s*([A-Za-z0-9]{4,8})', vod_id)
        if mp and 'pwd=' not in link:
            link += ('&' if '?' in link else '?') + 'pwd=' + mp.group(1)
        title = Spider._titles.get(link) or Spider._titles.get(vod_id) or \
            ('夸克分享' if pan == 'quark' else 'UC分享')
        drive = self.quark if pan == 'quark' else self.uc
        items = self._cache_get(Spider._detail_cache, link, 600)
        if items is None:
            try:
                items = drive.list_videos(link, limit=500)
            except Exception:
                items = []
            if items:
                self._cache_put(Spider._detail_cache, link, items, cap=60)
        prefix = 'Q~' if pan == 'quark' else 'U~'
        line = '天扬无限' if pan == 'quark' else '天扬UC无限'
        if items:
            eps = []
            for i, it in enumerate(items):
                lb = self._ep_display(it['file_name'], i + 1, it.get('size'))
                lb = lb.replace('$', '＄').replace('#', '＃')
                eps.append('%s$%s' % (lb, self._ep_id(prefix, it)))
            play_from = '%s%d集' % (line, len(eps))
            play_url = '#'.join(eps)
        else:
            play_from = line
            play_url = '%s分享已失效或未找到视频，请返回换一条$none' % \
                ('夸克' if pan == 'quark' else 'UC')
        vod = {'vod_id': link, 'vod_name': title,
               'vod_pic': _PIC if pan == 'quark' else _UC_PIC,
               'vod_remarks': '夸克' if pan == 'quark' else 'UC',
               'vod_content': link,
               'vod_play_from': play_from, 'vod_play_url': play_url}
        vod.update(_STYLE)
        if items:
            first_id = self._ep_id(prefix, items[0])
            if self._cache_get(Spider._play_cache, first_id, 600) is None:
                def _pre(fid=first_id):
                    try:
                        self.playerContent('', fid)
                    except Exception:
                        pass
                t = threading.Thread(target=_pre)
                t.daemon = True
                t.start()
        return {'list': [vod]}

    def _slow_link(self, url, headers, probe=98304, budget=0.35):
        ent = self._slow_cache.get(url)
        if ent and time.time() - ent[1] < 1800:
            return ent[0]
        slow = True
        try:
            h = dict(headers)
            h['Range'] = 'bytes=0-%d' % (probe - 1)
            t0 = time.time()
            r = _http_get(url, headers=h, timeout=10)
            if r.status_code in (200, 206) and r.content:
                slow = (time.time() - t0) > budget
        except Exception:
            pass
        self._slow_cache[url] = (slow, time.time())
        return slow

    def _proxy_alive(self, sid, timeout=5):
        if time.time() - getattr(self, '_proxy_ok_at', 0) < 300:
            return True
        try:
            r = _http_get('%s/probe/%s' % (self.proxy.base_url(), sid),
                          timeout=timeout)
            ok = r.status_code == 200
            if ok:
                self._proxy_ok_at = time.time()
            return ok
        except Exception:
            return False

    def _quark_fresh_link(self, pwd_id, fid, fid_token=''):
        info = self.quark.download_info(pwd_id, fid, fid_token) if fid_token else {}
        if not info:
            try:
                for it in self.quark.list_videos(
                        'https://pan.quark.cn/s/%s' % pwd_id, limit=300):
                    if it.get('fid') == fid:
                        info = self.quark.download_info(
                            pwd_id, fid, it['share_fid_token'])
                        break
            except Exception:
                pass
        dl = (info or {}).get('url') or ''
        if not dl:
            return '', {}, 0
        h = (info or {}).get('headers') or self.quark._cdn_clean_headers()
        return dl, h, int((info or {}).get('size') or 0)

    def _quark_play(self, pwd_id, fid, fid_token):
        dl, headers, size = self._quark_fresh_link(pwd_id, fid, fid_token)
        if not dl:
            return {'parse': 0, 'url': '', 'msg': '夸克直链获取失败，请重试或换集',
                    'header': json.dumps(headers or {})}
        direct = {'parse': 0, 'url': dl, 'header': json.dumps(headers)}
        if not self.accel_on or '.m3u8' in dl.lower() or not self.proxy:
            return direct
        try:
            if self.quark.cookie and not self._slow_link(dl, headers):
                return direct
            refresh = lambda: self._quark_fresh_link(pwd_id, fid)[:2]
            sid = self.proxy.register(dl, headers, size, refresh=refresh)
            if not sid or not self._proxy_alive(sid):
                return direct
            return {'parse': 0,
                    'url': '%s/s/%s' % (self.proxy.base_url(), sid),
                    'header': json.dumps(
                        {'User-Agent': headers.get('User-Agent', GUEST_UA)})}
        except Exception:
            return direct

    def playerContent(self, flag, id, vipFlags=None):
        self._ensure()
        play_id = str(id or '').strip()
        if play_id[:2] in ('Q~', 'U~'):
            hit = self._cache_get(Spider._play_cache, play_id, 600)
            if hit is not None and hit.get('url'):
                return hit
        if play_id == 'none' or not play_id:
            return {'parse': 0, 'url': '',
                    'msg': '该分享解析失败，请重试或换一条',
                    'header': json.dumps({'User-Agent': GUEST_UA})}
        if play_id.startswith('Q~'):
            try:
                fid, pwd_id, fid_token = self._ep_decode(play_id[2:])
                out = self._quark_play(pwd_id, fid, fid_token)
                if out.get('url'):
                    self._cache_put(Spider._play_cache, play_id, out, cap=80)
                return out
            except Exception as e:
                return {'parse': 0, 'url': '', 'msg': '夸克解析失败: %s' % e,
                        'header': json.dumps({'User-Agent': GUEST_UA})}
        if play_id.startswith('U~'):
            try:
                fid, pwd_id, fid_token = self._ep_decode(play_id[2:])
                rst = self.uc.play_anonymous(pwd_id, fid, fid_token)
                if rst.get('url'):
                    out = {'parse': 0, 'url': rst['url'],
                           'header': json.dumps(rst.get('header') or {})}
                    self._cache_put(Spider._play_cache, play_id, out, cap=80)
                    return out
                return {'parse': 0, 'url': '', 'msg': 'UC直链获取失败，请重试或换集',
                        'header': json.dumps({'User-Agent': PC_UA})}
            except Exception as e:
                return {'parse': 0, 'url': '', 'msg': 'UC解析失败: %s' % e,
                        'header': json.dumps({'User-Agent': PC_UA})}
        if re.search(r'https?://drive\.uc\.cn/s/', play_id):
            try:
                items = self.uc.list_videos(play_id)
            except Exception:
                items = []
            if items:
                it = items[0]
                rst = self.uc.play_anonymous(it['pwd_id'], it['fid'],
                                              it['share_fid_token'])
                if rst.get('url'):
                    return {'parse': 0, 'url': rst['url'],
                            'header': json.dumps(rst.get('header') or {})}
            return {'parse': 0, 'url': '', 'msg': 'UC分享解析失败，请重试',
                    'header': json.dumps({'User-Agent': PC_UA})}
        if re.search(r'https?://pan\.quark\.cn/s/', play_id):
            try:
                items = self.quark.list_videos(play_id)
            except Exception:
                items = []
            if items:
                it = items[0]
                return self._quark_play(it['pwd_id'], it['fid'],
                                        it['share_fid_token'])
            return {'parse': 0, 'url': '', 'msg': '夸克分享解析失败，请重试',
                    'header': json.dumps({'User-Agent': GUEST_UA})}
        return {'parse': 0, 'url': '', 'msg': '仅支持夸克/UC分享免登播放',
                'header': json.dumps({'User-Agent': GUEST_UA})}

    def localProxy(self, param):
        try:
            if isinstance(param, dict) and param.get('type') == 'panpic':
                b64 = _PAN_PIC_B64.get(str(param.get('pan') or ''))
                if b64:
                    return [200, 'image/webp',
                            base64.b64decode(b64), {}]
        except Exception:
            pass
        return [404, 'text/plain', b'not found', {}]
