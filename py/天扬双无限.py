# -*- coding: utf-8 -*-
# 盘搜双无限版（2026-12-24 老楚拍板）：搜索用咱们盘搜多实例
# 合并（只留夸克+UC 两盘，其余盘全删），播放夸克「天扬无限」+
# UC「天扬UC无限」免登解析，彻底摆脱 vox 推送（不走推送）。
# ext 留空免登可播；可传 {"host":"https://新域名",
# "quark_cookie":"...","uc_cookie":"...","accel":"1",
# "accel_thread":96}。双壳：urllib 联网、no-init 兜底、
# localProxy 合法四元素、header JSON 字符串、Python 3.8 兼容。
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
_HOST = 'https://so.252035.xyz'
_JOBS = [
    ('https://so.252035.xyz', ''),
    ('https://so.252035.xyz', '&res=merge&src=tg'),
    ('http://47.108.129.71:57081', ''),
]
_JOBS2 = _JOBS[:2]
_PIC = ('https://pic7.fukit.cn/autoupload/'
        'gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260503/'
        'LX2y/1200X800/quark.jpg')
_UC_PIC = ('https://pic7.fukit.cn/autoupload/'
           'gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260503/'
           'kbEn/1200X800/uc.jpg')
_DEAD_PIC = 'http://159.75.152.41:99?id=sx5.png'
_STYLE = {'style': {'type': 'list'}}
_CTX = ssl._create_unverified_context()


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
            return _Resp(e.code, dict(e.headers.items()) if e.headers else {}, body)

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
        try:
            stoken = self._get_stoken(pwd_id, pc)
        except Exception:
            return []
        if not stoken:
            return []
        out = []
        self._walk(pwd_id, stoken, "0", out, depth=0, limit=limit)
        return out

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
        try:
            stoken = self._get_stoken(pwd_id, pc)
        except Exception:
            return []
        if not stoken:
            return []
        out = []
        self._walk(pwd_id, stoken, "0", out, depth=0, limit=limit, pdir_token="")
        return out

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
    _ext_host = ''
    _cookie = ''
    _uc_cookie = ''
    _slow_cache = {}
    _proxy_ok_at = 0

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
                    self.accel_on = str(d.get('accel', '1')).strip().lower() \
                        not in ('0', 'false', 'no', 'off')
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
        return '盘搜┃综合'

    # ---- 盘搜搜索（夸克+UC 双无限）----
    def _get_json(self, url, timeout=8):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': _UA, 'Accept': 'application/json',
                'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                data = r.read()
                if (r.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            return json.loads(data.decode('utf-8', 'ignore'), strict=False)
        except Exception:
            return None

    def _add_item(self, out, seen, item, pan='quark'):
        link = str(item.get('url') or '').strip()
        host = 'pan.quark.cn' if pan == 'quark' else 'drive.uc.cn'
        if host not in link.lower():
            return
        dedupe = re.sub(r'([?&])(pwd|password)=[^&#]*&?', r'\1',
                        link.split('#')[0]).rstrip('?&')
        if dedupe in seen:
            return
        seen.add(dedupe)
        out.append(item)

    def _parse_merged(self, j, outs, seens, kw=''):
        if not isinstance(j, dict) or j.get('code') not in (None, 0, '0'):
            return
        data = j.get('data') if isinstance(j.get('data'), dict) else j
        merged = data.get('merged_by_type') or data.get('merged') or {}
        got = 0
        if isinstance(merged, dict):
            for raw_key, arr in merged.items():
                pan = str(raw_key).strip().lower()
                if pan in ('quark', 'uc') and isinstance(arr, list):
                    for item in arr:
                        if isinstance(item, dict):
                            got += 1
                            self._add_item(outs[pan], seens[pan], item, pan)
        if got:
            return
        for res in data.get('results') or []:
            if not isinstance(res, dict):
                continue
            title = str(res.get('title') or res.get('note') or '')
            if kw and kw not in title:
                continue
            for lk in res.get('links') or []:
                if not isinstance(lk, dict):
                    continue
                pan = str(lk.get('type') or '').strip().lower()
                if pan not in ('quark', 'uc'):
                    continue
                item = dict(lk)
                item.setdefault('note', title)
                self._add_item(outs[pan], seens[pan], item, pan)

    def _run_jobs(self, jobs, kw, deadline, outs, seens):
        results = []
        lock = threading.Lock()

        def worker(idx, host, suffix):
            url = (host.rstrip('/') + '/api/search?kw='
                   + urllib.parse.quote(kw) + suffix)
            timeout = max(2, min(12, deadline - time.time()))
            j = self._get_json(url, timeout=timeout)
            with lock:
                results.append((idx, j))

        threads = []
        for idx, (host, suffix) in enumerate(jobs):
            t = threading.Thread(target=worker, args=(idx, host, suffix))
            t.daemon = True
            t.start()
            threads.append(t)
        for t in threads:
            t.join(max(0.1, deadline - time.time()))
        ok_big = 0
        with lock:
            snapshot = list(results)
        for idx, j in snapshot:
            if idx < 2 and isinstance(j, dict) and j.get('code') in (None, 0, '0'):
                ok_big += 1
            self._parse_merged(j, outs, seens, kw)
        return ok_big

    def _search_pans(self, kw):
        self._ensure()
        if getattr(self, '_ext_host', ''):
            jobs = [(self.host, ''), (self.host, '&res=merge&src=tg')]
            jobs2 = jobs
        else:
            jobs, jobs2 = list(_JOBS), list(_JOBS2)
        deadline = time.time() + 14
        outs = {'quark': [], 'uc': []}
        seens = {'quark': set(), 'uc': set()}
        ok_big = self._run_jobs(jobs, kw, deadline, outs, seens)
        total = len(outs['quark']) + len(outs['uc'])
        if total < 40 and time.time() < deadline - 3 \
                and (total > 0 or ok_big == 0):
            self._run_jobs(jobs2, kw, deadline, outs, seens)
        for pan in outs:
            outs[pan].sort(key=lambda x: 0 if kw in str(x.get('note') or '')
                           or kw in str(x.get('title') or '') else 1)
            outs[pan] = outs[pan][:500]
        return outs

    def _search_quark(self, kw):
        return self._search_pans(kw).get('quark') or []

    def _item_card(self, item, pan='quark'):
        link = str(item.get('url') or '').strip()
        pwd = str(item.get('password') or item.get('pwd') or '').strip()
        if pwd and 'pwd=' not in link:
            link += ('&' if '?' in link else '?') + 'pwd=' + pwd
        title = _clean(item.get('note')) or _clean(item.get('title')) \
            or _clean(item.get('name')) or ('夸克分享' if pan == 'quark' else 'UC分享')
        invalid = item.get('valid') is False or str(
            item.get('status') or '').lower() in (
            'invalid', 'banned', 'dead', 'expired')
        Spider._titles[link] = title
        card = {'vod_id': link, 'vod_name': title,
                'vod_pic': _DEAD_PIC if invalid else (_PIC if pan == 'quark' else _UC_PIC),
                'vod_remarks': '资源已失效' if invalid else ('夸克' if pan == 'quark' else 'UC')}
        card.update(_STYLE)
        return card

    def homeContent(self, filter=False):
        return {'class': [], 'list': [], 'filters': {}}

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        pan = 'uc' if str(tid or '').strip().lower() == 'uc' else 'quark'
        cache = Spider._cache if isinstance(Spider._cache, dict) else {}
        items = cache.get(pan) or []
        if not cache and Spider._last_kw:
            cache = self._search_pans(Spider._last_kw)
            Spider._cache = cache
            items = cache.get(pan) or []
        cards = [self._item_card(x, pan) for x in items]
        per = 90
        total = len(cards)
        pagecount = max(1, (total + per - 1) // per)
        if pg > pagecount:
            return {'list': [], 'page': pg, 'pagecount': pagecount,
                    'limit': per, 'total': total}
        return {'list': cards[(pg - 1) * per:pg * per], 'page': pg,
                'pagecount': pagecount, 'limit': per, 'total': total}

    def searchContent(self, key, quick=False, pg='1'):
        kw = str(key or '').strip()
        if not kw:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20,
                    'total': 0}
        outs = self._search_pans(kw)
        Spider._cache = outs
        Spider._last_kw = kw
        cards = []
        for pan, label in (('quark', '夸克'), ('uc', 'UC')):
            items = outs.get(pan) or []
            if items:
                card = {'vod_id': pan, 'vod_name': '%s (%d)' % (label, len(items)),
                        'vod_pic': _PIC if pan == 'quark' else _UC_PIC,
                        'vod_remarks': label,
                        'vod_tag': 'folder', 'type_flag': '1'}
                card.update(_STYLE)
                cards.append(card)
        return {'list': cards, 'page': 1, 'pagecount': 1,
                'limit': len(cards) or 20, 'total': len(cards)}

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
        try:
            items = drive.list_videos(link, limit=500)
        except Exception:
            items = []
        prefix = 'Q~' if pan == 'quark' else 'U~'
        line = '天扬无限' if pan == 'quark' else '天扬UC无限'
        if items:
            eps = []
            for i, it in enumerate(items):
                lb = self._ep_display(it['file_name'], i + 1, it.get('size'))
                eps.append('%s$%s%s__%s+%s+%s' % (
                    lb, prefix, it['file_name'], it['fid'], it['pwd_id'],
                    it['share_fid_token']))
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
        if play_id == 'none' or not play_id:
            return {'parse': 0, 'url': '',
                    'msg': '该分享解析失败，请重试或换一条',
                    'header': json.dumps({'User-Agent': GUEST_UA})}
        if play_id.startswith('Q~'):
            try:
                rest = play_id[2:]
                head, pwd_id, fid_token = rest.rsplit('+', 2)
                fid = head.split('__', 1)[-1] if '__' in head else head
                return self._quark_play(pwd_id, fid, fid_token)
            except Exception as e:
                return {'parse': 0, 'url': '', 'msg': '夸克解析失败: %s' % e,
                        'header': json.dumps({'User-Agent': GUEST_UA})}
        if play_id.startswith('U~'):
            try:
                rest = play_id[2:]
                head, pwd_id, fid_token = rest.rsplit('+', 2)
                fid = head.split('__', 1)[-1] if '__' in head else head
                rst = self.uc.play_anonymous(pwd_id, fid, fid_token)
                if rst.get('url'):
                    return {'parse': 0, 'url': rst['url'],
                            'header': json.dumps(rst.get('header') or {})}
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
        return [404, 'text/plain', b'not found', {}]
