# -*- coding: utf-8 -*-
# 电影侠 dyx00.com TVBox Python 源
# 站点有 cdndefend SHA1 工作量盾：解出 cdndefend_js_cookie 后同 IP 访问放行，
# 源内纯计算过盾并复用同一条连接（cookie 绑出口 IP）。
import hashlib
import html as html_lib
import http.client
import json
import os
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request

import sys
sys.path.append('..')
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    _BaseSpider = object

UA = ("Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Mobile Safari/537.36")
HOSTS = ["www.dyx00.com", "www.dyx02.com"]

GENRES = {
    "1": ["剧情", "喜剧", "动作", "爱情", "恐怖", "惊悚", "犯罪", "科幻", "悬疑",
          "奇幻", "冒险", "战争", "历史", "古装", "家庭", "传记", "武侠", "歌舞",
          "短片", "动画", "儿童", "职场"],
    "2": ["剧情", "爱情", "喜剧", "犯罪", "悬疑", "古装", "动作", "家庭", "惊悚",
          "奇幻", "美剧", "科幻", "历史", "战争", "韩剧", "武侠", "言情", "恐怖",
          "冒险", "都市", "职场"],
    "3": ["动态漫画", "剧情", "动画", "喜剧", "冒险", "动作", "奇幻", "科幻", "儿童",
          "搞笑", "爱情", "家庭", "短片", "热血", "益智", "悬疑", "经典", "校园",
          "Anime", "运动", "亲子", "青春", "恋爱", "武侠", "惊悚"],
    "4": ["纪录", "真人秀", "记录", "脱口秀", "剧情", "历史", "喜剧", "传记", "相声",
          "节目", "歌舞", "冒险", "运动", "Season", "犯罪", "短片", "搞笑", "晚会"],
    "6": ["王爷太子", "霸道总裁", "屌丝逆袭", "赘婿系列", "重生系列", "穿越短剧",
          "美女总裁", "娇妻系列", "龙王系列", "都市言情", "逆袭", "甜宠", "虐恋",
          "穿越", "重生", "剧情", "科幻", "武侠", "爱情", "动作", "战争", "冒险", "其它"],
}
AREAS = {
    "1": ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "英国", "法国",
          "德国", "印度", "泰国", "丹麦", "瑞典", "巴西", "加拿大", "俄罗斯", "意大利",
          "比利时", "爱尔兰", "西班牙", "澳大利亚", "其他"],
    "2": ["中国大陆", "中国香港", "韩国", "美国", "日本", "法国", "英国", "德国",
          "中国台湾", "泰国", "印度", "其他"],
    "3": ["日本", "中国大陆", "中国台湾", "美国", "中国香港", "韩国", "英国", "法国",
          "德国", "印度", "泰国", "丹麦", "瑞典", "巴西", "加拿大", "俄罗斯", "意大利",
          "比利时", "爱尔兰", "西班牙", "澳大利亚", "其他"],
    "4": ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "其他"],
}
LANGS = ["国语", "粤语", "英语", "日语", "韩语", "法语", "其他"]
YEARS = [("2027", "2027"), ("2026", "2026"), ("2025", "2025"), ("2024", "2024"),
         ("2023", "2023"), ("2022", "2022"), ("2021", "2021"), ("2020", "2020"),
         ("10年代", "2010_2019"), ("00年代", "2000_2009"), ("90年代", "1990_1999"),
         ("80年代", "1980_1989"), ("更早", "0_1979")]
SORTS = [("综合", "1"), ("最新", "2"), ("最热", "3"), ("评分", "4")]
CLASSES = [("1", "电影"), ("2", "连续剧"), ("3", "动漫"), ("4", "综艺纪录"),
           ("6", "短剧"), ("new", "今日更新")]


def _clean(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    text = html_lib.unescape(text)
    text = re.sub(r"\s*/\s*", "/", text)
    return re.sub(r"\s+", " ", text).strip()


def _opts(pairs):
    return [{"n": n, "v": v} for n, v in pairs]


class Spider(_BaseSpider):
    def __init__(self):
        self.host = HOSTS[0]
        self._local = threading.local()
        self._lock = threading.RLock()
        self._cookie = ""
        self._search_token = ""
        self._cache = {}

    def getName(self):
        return "电影侠"

    def init(self, extend=""):
        try:
            if isinstance(extend, str) and extend.startswith("http"):
                h = urllib.parse.urlparse(extend).netloc
                if h:
                    self.host = h
            elif isinstance(extend, dict) and extend.get("host"):
                self.host = urllib.parse.urlparse(
                    str(extend["host"])).netloc or self.host
        except Exception:
            pass

    # ---------------- 网络：同连接复用 + cdndefend 过盾 ----------------
    def _connect(self):
        proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or ""
        if proxy:
            import base64
            import socket
            p = urllib.parse.urlparse(proxy)
            sock = socket.create_connection((p.hostname, p.port), timeout=30)
            auth = base64.b64encode(
                ((p.username or "") + ":" + (p.password or "")).encode()).decode()
            sock.sendall(("CONNECT %s:443 HTTP/1.1\r\nHost: %s:443\r\n"
                          "Proxy-Authorization: Basic %s\r\n\r\n"
                          % (self.host, self.host, auth)).encode())
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
            ctx = ssl.create_default_context()
            raw = ctx.wrap_socket(sock, server_hostname=self.host)
            conn = http.client.HTTPSConnection(self.host, timeout=30)
            conn.sock = raw
            return conn
        return http.client.HTTPSConnection(
            self.host, timeout=30, context=ssl.create_default_context())

    def _raw_get_bytes(self, path):
        # 每线程一条独立连接：三开壳子分类与封面并发请求，共用一条
        # http.client 连接会串话（动漫空、封面占位甚至 native 崩溃）。
        # cookie 绑 IP 不绑连接，手机单 IP 下各连接共用同一 cookie。
        last = None
        for _ in range(2):
            try:
                conn = getattr(self._local, "conn", None)
                if conn is None:
                    with self._lock:
                        conn = self._connect()
                    self._local.conn = conn
                headers = {"User-Agent": UA, "Accept": "text/html,*/*",
                           "Accept-Language": "zh-CN,zh;q=0.9",
                           "Referer": "https://" + self.host + "/"}
                if self._cookie:
                    headers["Cookie"] = self._cookie
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                body = resp.read()
                if resp.status in (301, 302, 303, 307, 308):
                    loc = resp.getheader("Location") or ""
                    if loc:
                        u = urllib.parse.urlparse(loc)
                        if u.netloc and u.netloc != self.host:
                            self.host = u.netloc
                            self._local.conn = None
                            self._cookie = ""
                        path = u.path + (("?" + u.query) if u.query else "")
                        continue
                return body
            except Exception as e:
                last = e
                try:
                    conn = getattr(self._local, "conn", None)
                    if conn:
                        conn.close()
                except Exception:
                    pass
                self._local.conn = None
        raise last if last else RuntimeError("request failed")

    def _raw_get(self, path):
        return self._raw_get_bytes(path).decode("utf-8", "ignore")

    def _solve_shield(self, page):
        m = re.search(r"'([0-9A-F]{40})'", page)
        if not m:
            return False
        c = m.group(1)
        n1 = int(c[0], 16)
        i = 0
        while i < 3000000:
            d = hashlib.sha1((c + str(i)).encode()).digest()
            if d[n1] == 0xB0 and d[n1 + 1] == 0x0B:
                self._cookie = "cdndefend_js_cookie=" + c + str(i)
                return True
            i += 1
        return False

    def _get(self, path):
        page = self._raw_get(path)
        if "cdndefend" in page:
            with self._lock:
                if self._solve_shield(page):
                    time.sleep(0.9)
            page = self._raw_get(path)
            if "cdndefend" in page and self._solve_shield(page):
                time.sleep(0.9)
                page = self._raw_get(path)
        m = re.search(r'name="t" value="([^"]+)"', page)
        if m:
            self._search_token = m.group(1)
        return page

    def _get_cached(self, path):
        now = time.time()
        with self._lock:
            hit = self._cache.get(path)
            if hit and now - hit[0] < 300:
                return hit[1]
        page = self._get(path)
        if len(page) > 1000 and "cdndefend" not in page:
            with self._lock:
                if len(self._cache) > 60:
                    self._cache.clear()
                self._cache[path] = (now, page)
        return page

    def _prefetch(self, path):
        def run():
            try:
                self._get_cached(path)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    # ---------------- 解析 ----------------
    def _pic(self, block):
        pics = re.findall(r'data-original="([^"]+)"', block)
        for p in pics:
            if "placeholder" not in p and "logo" not in p:
                # 封面真域名是资源域 vres.jzxjlj.com（站方 LazyImageLoader
                # 用 resourceDomainChecker 拼），主站 /vod1/ 直拉恒 403。
                if p.startswith("/vod1/"):
                    return "https://vres.jzxjlj.com" + p
                return urllib.parse.urljoin("https://" + self.host + "/", p)
        return ""

    def _cards(self, page):
        items = []
        seen = set()
        for block in page.split('<div class="module-item')[1:]:
            m = re.search(r'href="/detail/(\d+)\.html" class="v-item"', block)
            if not m or m.group(1) in seen:
                continue
            titles = re.findall(
                r'<div class="v-item-title"( style="display: none")?>([^<]+)</div>',
                block)
            name = ""
            for hidden, t in titles:
                if not hidden and "kekys" not in t:
                    name = _clean(t)
                    break
            if not name:
                continue
            seen.add(m.group(1))
            rem = re.search(r'v-item-bottom">\s*<span>([^<]+)</span>', block)
            items.append({"vod_id": m.group(1), "vod_name": name,
                          "vod_pic": self._pic(block),
                          "vod_remarks": _clean(rem.group(1)) if rem else ""})
        return items

    def _has_next(self, page):
        return "page-item-next" in page

    def _result(self, items, pg, has_next, limit):
        pagecount = pg + 1 if has_next else pg
        return {"page": pg, "pagecount": pagecount, "limit": limit,
                "total": pagecount * limit, "list": items}

    # ---------------- 六接口 ----------------
    def homeContent(self, filter=False):
        filters = {}
        for tid, _name in CLASSES:
            if tid == "new":
                continue
            rows = [{"key": "genre", "name": "类型",
                     "value": _opts([("全部", "")] +
                                    [(g, g) for g in GENRES.get(tid, [])])}]
            if tid in AREAS:
                rows.append({"key": "area", "name": "地区",
                             "value": _opts([("全部", "")] +
                                            [(a.replace("中国", ""), a)
                                             for a in AREAS[tid]])})
                rows.append({"key": "lang", "name": "语言",
                             "value": _opts([("全部", "")] +
                                            [(x, x) for x in LANGS])})
                rows.append({"key": "year", "name": "年份",
                             "value": _opts([("全部", "")] + YEARS)})
            rows.append({"key": "sort", "name": "排序", "value": _opts(SORTS)})
            filters[tid] = rows
        items = []
        try:
            items = self._cards(self._get("/"))[:36]
        except Exception:
            items = []
        return {"class": [{"type_id": t, "type_name": n} for t, n in CLASSES],
                "filters": filters, "list": items}

    def homeVideoContent(self):
        try:
            items = self._cards(self._get("/"))[:36]
        except Exception:
            items = []
        return {"page": 1, "pagecount": 1, "limit": 36,
                "total": len(items), "list": items}

    def _extend(self, filter_value, extend):
        data = {}
        for src in (filter_value, extend):
            if isinstance(src, dict):
                data.update(src)
            elif isinstance(src, str) and src.strip().startswith("{"):
                try:
                    data.update(json.loads(src))
                except Exception:
                    pass
        return data

    def categoryContent(self, tid, pg, filter=False, extend=None):
        tid = str(tid)
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        ext = self._extend(filter, extend)
        try:
            if tid == "new":
                path = "/label/new.html" if pg == 1 else "/new/%d.html" % pg
                page = self._get_cached(path)
                if self._has_next(page):
                    self._prefetch("/new/%d.html" % (pg + 1))
                return self._result(self._cards(page), pg,
                                    self._has_next(page), 24)
            genre = str(ext.get("genre") or ext.get("class") or "")
            area = str(ext.get("area") or "")
            lang = str(ext.get("lang") or "")
            year = str(ext.get("year") or "")
            sort = str(ext.get("sort") or ext.get("order") or "3")
            q = urllib.parse.quote
            path = "/show/%s-%s-%s-%s-%s-%s-%d.html" % (
                tid, q(genre), q(area), q(lang), q(year), sort, pg)
            page = self._get_cached(path)
            if self._has_next(page):
                nxt = "/show/%s-%s-%s-%s-%s-%s-%d.html" % (
                    tid, q(genre), q(area), q(lang), q(year), sort, pg + 1)
                self._prefetch(nxt)
            return self._result(self._cards(page), pg,
                                self._has_next(page), 18)
        except Exception:
            return {"page": pg, "pagecount": pg, "limit": 18,
                    "total": 0, "list": []}

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = str(vid).strip()
        page = self._get("/detail/%s.html" % vid)
        title_m = re.search(r"<title>([^<]+?)(?:-高清|-电影侠)", page)
        name = _clean(title_m.group(1)) if title_m else vid
        pic_block = re.search(r'detail-pic">(.*?)</div>', page, re.S)
        pic = self._pic(pic_block.group(1)) if pic_block else ""
        info = {}
        for k, v in re.findall(
                r'detail-info-row-side">([^<:]+):?</div>\s*'
                r'<div class="detail-info-row-main">(.*?)</div>', page, re.S):
            info[k.strip()] = _clean(v).strip("/")
        desc_m = re.search(r'<meta name="description"\s+content="([^"]*)"', page)
        desc = ""
        if desc_m:
            desc = html_lib.unescape(desc_m.group(1))
            desc = re.sub(r"<br\s*/?>", "\n", desc)
            if desc.startswith(name + "："):
                desc = desc[len(name) + 1:]
        tags = [(_clean(t), u) for u, t in re.findall(
            r'href="(/show/[^"]+)"[^>]*>([^<]+)</a>', page)]
        labels = re.findall(r'source-item-label">([^<]+)</span>', page)
        # 按 sid 分组选集（顺序即线路顺序），跳过立即播放重复项
        groups = []
        group_map = {}
        for u, sid, _eid, ep in re.findall(
                r'href="(/play/%s-(\d+)-(\d+)\.html)"\s+class="episode-item"[^>]*><span>([^<]+)</span>' % vid, page):
            ep = _clean(ep)
            if ep == "立即播放":
                continue
            if sid not in group_map:
                group_map[sid] = []
                groups.append(group_map[sid])
            if (ep, u) not in group_map[sid]:
                group_map[sid].append((ep, u))
        play_from = []
        play_url = []
        used = set()
        for idx, eps in enumerate(groups):
            if not eps:
                continue
            label = labels[idx] if idx < len(labels) else "线路%d" % (idx + 1)
            line = "天扬" + label
            if line in used:
                line = line + str(idx + 1)
            used.add(line)
            play_from.append(line)
            play_url.append("#".join("%s$%s" % (ep, u) for ep, u in eps))
        vod = {"vod_id": vid, "vod_name": name, "vod_pic": pic,
               "vod_remarks": info.get("备注", ""),
               "vod_year": (info.get("首映", "")[:4]),
               "vod_area": "", "vod_actor": info.get("演员", ""),
               "vod_director": info.get("导演", ""),
               "vod_content": desc.strip(),
               "vod_play_from": "$$$".join(play_from),
               "vod_play_url": "$$$".join(play_url)}
        for t, u in tags:
            if re.match(r"^\d{4}$", t):
                vod["vod_year"] = t
            elif t and t not in (name,):
                if not vod["vod_area"] and ("大陆" in t or "香港" in t):
                    vod["vod_area"] = t
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        try:
            if not self._search_token:
                self._get("/")
            q = urllib.parse.quote(str(key))
            path = "/search?k=%s&t=%s" % (
                q, urllib.parse.quote(self._search_token))
            if pg > 1:
                path = "/search?k=%s&page=%d&t=%s" % (
                    q, pg, urllib.parse.quote(self._search_token))
            page = self._get(path)
            items = []
            total_m = re.search(r"找到<span[^>]*>\s*(\d+)\s*</span>部影片", page)
            total = int(total_m.group(1)) if total_m else 0
            for m in re.finditer(
                    r'<a href="/detail/(\d+)\.html" class="search-result-item">'
                    r'(.*?)</a>', page, re.S):
                block = m.group(2)
                t = re.search(r'<div class="title">([^<]+)</div>', block)
                if not t:
                    continue
                tags = re.search(r'<div class="tags">(.*?)</div>', block, re.S)
                items.append({"vod_id": m.group(1),
                              "vod_name": _clean(t.group(1)),
                              "vod_pic": self._pic(block),
                              "vod_remarks": _clean(tags.group(1)) if tags else ""})
            limit = 18
            pagecount = (total + limit - 1) // limit if total else (
                pg + 1 if self._has_next(page) else pg)
            if not items:
                pagecount = pg
            return {"page": pg, "pagecount": pagecount, "limit": limit,
                    "total": total, "list": items}
        except Exception:
            return {"page": pg, "pagecount": pg, "limit": 18,
                    "total": 0, "list": []}

    # ---------------- 播放 ----------------
    def _proxy_prefix(self):
        try:
            fn = getattr(self, "getProxyUrl", None)
            base = (fn(True) or "") if fn else ""
        except Exception:
            base = ""
        if base.endswith("?do=py"):
            base = base[:-len("?do=py")]
        if not base:
            return ""
        sep = "&" if "?" in base else "?"
        prefix = base + sep + "do=py"
        site_key = getattr(self, "siteKey", "") or ""
        if site_key:
            prefix += "&siteKey=" + urllib.parse.quote(str(site_key))
        return prefix

    def _play_src(self, play_path):
        page = self._get(play_path)
        m = re.search(r'playSource\s*=\s*\{\s*src:\s*"([^"]*)"', page)
        return m.group(1) if m else ""

    def playerContent(self, flag, id, vipFlags=None):
        play_path = str(id)
        headers = {"User-Agent": UA, "Referer": "https://" + self.host + "/"}
        try:
            src = self._play_src(play_path)
            if not src:
                # 该线路无直链（如 4K 线），回退同集第一条线路
                m = re.match(r"/play/(\d+)-(\d+)-(\d+)\.html", play_path)
                if m:
                    detail = self.detailContent([m.group(1)])["list"][0]
                    # 按集名序号对齐：找原线路集序
                    page = self._get("/detail/%s.html" % m.group(1))
                    same = [u for u, sid in re.findall(
                        r'href="(/play/%s-(%s)-\d+\.html)"' % (m.group(1), m.group(2)),
                        page)]
                    idx = same.index(play_path) if play_path in same else 0
                    # 逐条线路试同集，第一条本身可能就是无直链的 4K 线
                    for line in detail["vod_play_url"].split("$$$"):
                        eps = line.split("#") if line else []
                        if idx < len(eps):
                            src = self._play_src(eps[idx].split("$", 1)[1])
                            if src:
                                break
            if src:
                # 直链交播放器（header 带 UA/Referer）：三开壳子对 py 代理
                # m3u8 兼容差，OK 能播三开不能播，故不再包代理。
                url = src
                return {"parse": 0, "url": url,
                        "header": json.dumps(headers)}
        except Exception:
            pass
        return {"parse": 1, "url": "https://" + self.host + play_path,
                "header": json.dumps(headers)}

    def localProxy(self, param):
        try:
            params = json.loads(param) if isinstance(param, str) else (param or {})
        except Exception:
            params = {}
        url = str(params.get("url") or "")
        if not url.startswith("http"):
            return [404, "text/plain", "", ""]
        try:
            if params.get("type") == "img":
                u = urllib.parse.urlparse(url)
                if u.netloc == self.host:
                    path = u.path + (("?" + u.query) if u.query else "")
                    body = self._raw_get_bytes(path)
                    if b"cdndefend" in body[:2000]:
                        if self._solve_shield(body.decode("utf-8", "ignore")):
                            time.sleep(0.9)
                            body = self._raw_get_bytes(path)
                    if body[:3] not in (b"\xff\xd8\xff", b"\x89PN", b"GIF") \
                            and body[:4] != b"RIFF":
                        return [404, "text/plain", "", ""]
                    ext = u.path.rsplit(".", 1)[-1].lower()
                    ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
                             "png": "image/png", "webp": "image/webp",
                             "gif": "image/gif"}.get(ext, "image/jpeg")
                    return [200, ctype, body, {}]
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": "https://" + self.host + "/"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read()
                ctype = resp.headers.get("Content-Type", "")
            if params.get("type") == "hls" or ".m3u8" in url:
                text = body.decode("utf-8", "ignore")
                if "#EXTM3U" not in text:
                    return [404, "text/plain", "", ""]
                prefix = self._proxy_prefix()
                out = []
                for line in text.splitlines():
                    s = line.strip()
                    if s and not s.startswith("#"):
                        seg = urllib.parse.urljoin(url, s)
                        if prefix:
                            seg = (prefix + "&type=seg&url=" +
                                   urllib.parse.quote(seg, safe=""))
                        out.append(seg)
                    elif 'URI="' in line:
                        mm = re.search(r'URI="([^"]+)"', line)
                        if mm and prefix:
                            seg = urllib.parse.urljoin(url, mm.group(1))
                            line = line.replace(
                                mm.group(1),
                                prefix + "&type=seg&url=" +
                                urllib.parse.quote(seg, safe=""))
                        out.append(line)
                    else:
                        out.append(line)
                return [200, "application/vnd.apple.mpegurl",
                        "\n".join(out), {}]
            return [200, ctype or "video/MP2T", body, {}]
        except Exception:
            return [404, "text/plain", "", ""]
