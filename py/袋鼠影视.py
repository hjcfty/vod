# -*- coding: utf-8 -*-
import gzip
import http.client
import json
import re
import ssl
import urllib.parse
import urllib.request
from urllib.parse import quote, unquote

from base.spider import Spider

class Spider(Spider):
    def init(self, extend=""):
        self.host = "https://dsystv.com"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 11; SAMSUNG SM-G973U) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.141 Mobile Safari/537.36",
            "Referer": self.host + "/",
            "Origin": self.host
        }

    def getName(self):
        return "袋鼠影视"

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv|avi|mkv|mov|ts)(\?|$)', url or "", re.I))

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        classes = [
            {"type_id": "1", "type_name": "电影"},
            {"type_id": "2", "type_name": "电视剧"},
            {"type_id": "3", "type_name": "综艺"},
            {"type_id": "4", "type_name": "动漫"},
            {"type_id": "44", "type_name": "短剧"}
        ]
        def vals(items):
            return [{"n": n, "v": v} for n, v in items]
        genre = ["剧情", "喜剧", "动作", "爱情", "科幻", "动画", "悬疑", "惊悚",
                 "恐怖", "犯罪", "音乐", "歌舞", "传记", "历史", "西部", "奇幻",
                 "冒险", "灾难", "武侠", "旅游"]
        area = ["大陆", "香港", "台湾", "日本", "韩国", "美国", "英国", "法国",
                "泰国", "印度", "加拿大", "西班牙"]
        years = [(str(y), str(y)) for y in range(2026, 2012, -1)]
        years += [("其他年份", "more"), ("年份未知", "unknown")]
        lang = ["国语", "粤语", "英语", "日语", "韩语", "泰语", "法语", "西班牙语"]
        rows = [
            {"key": "order", "name": "排序", "value": vals([
                ("最新", "time"), ("最热", "hit"), ("周热", "weekhit"),
                ("推荐", "commend"), ("豆瓣", "douban"), ("评分", "score")])},
            {"key": "jq", "name": "剧情", "value": vals(
                [("全部", "")] + [(g, g) for g in genre])},
            {"key": "area", "name": "地区", "value": vals(
                [("全部", "")] + [(a, a) for a in area])},
            {"key": "year", "name": "年份", "value": vals(
                [("全部", "")] + years)},
            {"key": "yuyan", "name": "语言", "value": vals(
                [("全部", "")] + [(l, l) for l in lang])},
        ]
        filters = dict((c["type_id"], rows) for c in classes)
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        return {"list": self.parseList(self.get(self.host + "/"))}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        flt = {}
        for src in (extend, filter):
            if isinstance(src, dict):
                for k, v in src.items():
                    if v not in (None, ""):
                        flt[k] = v
        params = {"searchtype": "5", "tid": str(tid), "page": str(page)}
        for k in ("order", "jq", "area", "year", "yuyan", "letter", "state"):
            if flt.get(k):
                params[k] = str(flt[k])
        url = self.host + "/search.php?" + urllib.parse.urlencode(params)
        html = self.get(url)
        data = self.parseList(html)
        if not data and page == 1 and not flt:
            # search.php 偶发回 0 字节，第一页无筛选时走分类静态页兜底
            html = self.get(self.host + "/frim/index" + str(tid) + ".html")
            data = self.parseList(html)
        pagecount = self.pageCount(html, page, bool(data))
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": len(data) or 24,
            "total": pagecount * (len(data) or 24),
            "list": data
        }

    def pageCount(self, html, page, has_data):
        # 站方分页带“尾页”链接，取其 page 参数为总页数；取不到时按有无数据判定还有没有下一页
        m = re.search(r'href="[^"]*[?&]page=(\d+)[^"]*"[^>]*>\s*(?:尾页|末页|最后一页)\s*<', html or "")
        if m:
            return max(page, int(m.group(1)))
        pages = [int(x) for x in re.findall(r'[?&]page=(\d+)', html or "")]
        if pages:
            return max(page, max(pages))
        return page + 1 if has_data else page

    def detailContent(self, ids):
        vid = ids[0]
        html = self.get(self.host + "/movie/index" + vid + ".html")
        name = self.clean(self.match(html, r'<h1[^>]*>(.*?)</h1>') or self.match(html, r'<meta property="og:title" content="(.*?)"'))
        name = name.replace("全集在线观看 - 国产剧 | 袋鼠影视", "").replace("全集在线观看 - 袋鼠影视", "").replace("《", "").replace("》", "").strip()
        pic = self.fix(self.match(html, r'<meta property="og:image" content="(.*?)"') or self.match(html, r'<a[^>]+class="[^"]*videopic[^"]*"[\s\S]*?<img[^>]+(?:data-original|data-src)=["\']([^"\']+)') or self.match(html, r'<a[^>]+class="[^"]*videopic[^"]*"[\s\S]*?<img[^>]+src=["\']([^"\']+)'))
        desc = self.clean(self.match(html, r'<div class="plot"[^>]*>\s*<p>(.*?)</p>') or self.match(html, r'<meta property="og:description" content="(.*?)"'))
        actor = self.match(html, r'<li[^>]+data-video-meta=["\']([^"\']*)["\'][^>]*><span class="text-muted">主演：')
        director = self.match(html, r'<li[^>]+data-video-meta=["\']([^"\']*)["\'][^>]*><span class="text-muted">导演：')
        year = self.clean(self.match(html, r'年份：</span>([^<]+)'))
        area = self.clean(self.match(html, r'地区：</span>([^<]+)'))
        lang = self.clean(self.match(html, r'语言：</span>([^<]+)'))
        cate = self.clean(self.match(html, r'类型：</span><a[^>]*>(.*?)</a>'))
        remarks = self.clean(self.match(html, r'<span class="note textbg">(.*?)</span>'))
        # 现站结构：每条线路一个 div.panel(data-playlist-name=线路名)，
        # 选集在其中 ul.playlistlink 的 li>a(title=集名, href=/play/<id>-<线路>-<集序>.html)。
        # 旧正则认 class="option"/class="playlist" 精确值，与现站
        # class="option collapsed"/class="playlist collapse" 对不上，走了全页兜底，
        # 把封面角标（完结/HD）和“立即播放”按钮误收成选集第一项、各线路还混成一条。
        play_from = []
        play_url = []
        panels = re.split(r'(?=<div[^>]+class="panel[^"]*"[^>]+data-playlist-name=)', html)
        for panel in panels:
            mname = re.search(r'data-playlist-name="([^"]+)"', panel)
            if not mname:
                continue
            line = self.clean(mname.group(1)) or ("线路" + str(len(play_from) + 1))
            eps = []
            seen = set()
            for m in re.finditer(
                    r'<li[^>]*>\s*<a[^>]+title=["\']([^"\']+)["\'][^>]+href=["\'](/play/'
                    + re.escape(str(vid)) + r'-\d+-\d+\.html)["\']', panel):
                t = self.clean(m.group(1))
                u = self.fix(m.group(2))
                if t and u and u not in seen:
                    seen.add(u)
                    eps.append(t + "$" + u)
            if eps and line not in play_from:
                play_from.append(line)
                play_url.append("#".join(eps))
        if not play_url:
            # 兜底也只认带 title 的选集链接并按 href 去重，不收封面/立即播放按钮
            eps = []
            seen = set()
            for m in re.finditer(
                    r'<a[^>]+title=["\']([^"\']+)["\'][^>]+href=["\'](/play/'
                    + re.escape(str(vid)) + r'-\d+-\d+\.html)["\']', html):
                t = self.clean(m.group(1))
                u = self.fix(m.group(2))
                if t and t not in ("立即播放",) and u not in seen:
                    seen.add(u)
                    eps.append(t + "$" + u)
            if eps:
                play_from.append("默认")
                play_url.append("#".join(eps))
        return {
            "list": [{
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remarks,
                "type_name": cate,
                "vod_year": year,
                "vod_area": area,
                "vod_lang": lang,
                "vod_actor": actor,
                "vod_director": director,
                "vod_content": desc,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url)
            }]
        }

    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        html = self.post(self.host + "/search.php", {"searchword": key})
        data = self.parseList(html)
        if not data:
            html = self.get(self.host + "/search.php?searchword=" + quote(key) + "&page=" + str(page))
            data = self.parseList(html)
        return {"list": data, "page": page,
                "pagecount": self.pageCount(html, page, bool(data)),
                "limit": len(data) or 24, "total": len(data)}

    def playerContent(self, flag, id, vipFlags):
        html = self.get(id)
        url = self.match(html, r'var\s+now\s*=\s*["\']([^"\']+)["\']')
        url = unquote(url) if url else id
        return {"parse": 0 if self.isVideoFormat(url) else 1, "playUrl": "", "url": url, "header": json.dumps(self.headers)}

    def localProxy(self, param):
        return [404, "text/plain", "", ""]

    def destroy(self):
        return "正在Destroy"

    def _fetch(self, url, data=None):
        # urllib 联网：requests 在壳子 VPN/代理下会挂起转圈
        headers = dict(self.headers)
        headers["Accept-Encoding"] = "identity"  # gzip 时站方直接断连回 0 字节
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        # 站方 chunked 传输常截断：IncompleteRead 的 partial 往往已含完整页面，
        # 取最长一份重试，拿到完整 html 就停
        raw = b""
        ctx = ssl._create_unverified_context()
        for _try in range(5):
            req = urllib.request.Request(url, data=body, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
                    cur = r.read()
                    if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                        cur = gzip.decompress(cur)
            except http.client.IncompleteRead as e:
                cur = e.partial or b""
                try:
                    if headers.get("Accept-Encoding") == "gzip" and cur[:2] == b"\x1f\x8b":
                        cur = gzip.decompress(cur)
                except Exception:
                    pass
            except Exception:
                cur = b""
            if len(cur) > len(raw):
                raw = cur
            if b"</html>" in raw[-2048:].lower():
                break
        if not raw:
            return ""
        for enc in ("utf-8", "gb18030"):
            try:
                return raw.decode(enc)
            except Exception:
                continue
        return raw.decode("utf-8", "ignore")

    def get(self, url):
        return self._fetch(url)

    def post(self, url, data):
        return self._fetch(url, data)

    def match(self, text, rule):
        m = re.search(rule, text or "", re.S)
        return m.group(1) if m else ""

    def clean(self, text):
        return re.sub(r"\s+", " ", re.sub(r"<.*?>", "", text or "").replace("&nbsp;", " ")).strip()

    def fix(self, url):
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return self.host + url
        return url

    def parseList(self, html):
        res = []
        seen = set()
        for m in re.finditer(r'<a[^>]+class=["\'][^"\']*videopic[^"\']*["\'][^>]+href=["\']/movie/index(\d+)\.html["\'][^>]*title=["\']([^"\']+)["\']([\s\S]{0,1200}?)</a>', html or "", re.S):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            item = m.group(0) + m.group(3)
            name = self.clean(m.group(2))
            pics = re.findall(r'(?:data-original|data-src)=["\']([^"\']+\.(?:jpg|jpeg|png|webp|gif)[^"\']*)["\']', item, re.I)
            if not pics:
                pics = re.findall(r'src=["\']([^"\']+\.(?:jpg|jpeg|png|webp|gif)[^"\']*)["\']', item, re.I)
            pic = ""
            for p in pics:
                if "load.gif" not in p and "nopic" not in p and "logo" not in p and "templets" not in p:
                    pic = self.fix(p)
                    break
            remarks = self.clean(self.match(item, r'<span[^>]+class=["\'][^"\']*note[^"\']*["\'][^>]*>(.*?)</span>') or self.match(item, r'<span[^>]+class=["\'][^"\']*textbg[^"\']*["\'][^>]*>(.*?)</span>'))
            if name:
                res.append({
                    "vod_id": vid,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remarks
                })
        if not res:
            for m in re.finditer(r'href=["\']/movie/index(\d+)\.html["\'][^>]*title=["\']([^"\']+)["\'][\s\S]{0,1200}?<img[^>]+([^>]+)>', html or "", re.S):
                vid = m.group(1)
                if vid in seen:
                    continue
                seen.add(vid)
                img = m.group(3)
                pic = self.match(img, r'(?:data-original|data-src)=["\']([^"\']+)["\']') or self.match(img, r'src=["\']([^"\']+)["\']')
                if "load.gif" in pic or "templets" in pic:
                    pic = ""
                res.append({
                    "vod_id": vid,
                    "vod_name": self.clean(m.group(2)),
                    "vod_pic": self.fix(pic),
                    "vod_remarks": ""
                })
        return res
