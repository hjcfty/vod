import json
import re
from urllib.parse import quote
from base.spider import Spider


class Spider(Spider):
    def getName(self):
        return "摔跤网"

    def init(self, extend=""):
        self.host = "https://www.shuaijiao.cn"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/50.0.2661.87 Safari/537.36"
        }
        self.wx_headers = {
            "Host": "mpvideo.qpic.cn",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0",
            "Referer": "https://mp.weixin.qq.com/",
            "Origin": "https://mp.weixin.qq.com"
        }
        if isinstance(extend, dict):
            if extend.get("host"):
                self.host = extend.get("host").rstrip("/")
            elif extend.get("sites"):
                self.host = str(extend.get("sites")).split(",")[0].split("|")[0].strip().rstrip("/")
        elif isinstance(extend, str) and extend:
            try:
                obj = json.loads(extend)
                if isinstance(obj, dict):
                    if obj.get("host"):
                        self.host = obj.get("host").rstrip("/")
                    elif obj.get("sites"):
                        self.host = str(obj.get("sites")).split(",")[0].split("|")[0].strip().rstrip("/")
                elif isinstance(obj, str) and obj.startswith("http"):
                    self.host = obj.rstrip("/")
            except Exception:
                if extend.startswith("http"):
                    self.host = extend.rstrip("/")

    def homeContent(self, filter):
        classes = [
            {"type_id": "wwe", "type_name": "WWE"},
            {"type_id": "tna", "type_name": "TNA"},
            {"type_id": "aew", "type_name": "AEW"}
        ]
        years = [{"n": "全部", "v": ""}]
        for y in range(2026, 2017, -1):
            years.append({"n": str(y), "v": str(y)})
        filters = {}
        for c in classes:
            filters[c["type_id"]] = [
                {"key": "年代", "name": "年代", "value": years}
            ]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        items = []
        pagecount = 0
        try:
            rsp = self.fetch(self.host + "/video/wwe/", headers=self.headers, timeout=10)
            if rsp and rsp.status_code == 200:
                items = self._parse_list(rsp.text)
                pages = re.findall(r"/video/wwe/(?:\d+/)?(\d+)\.html", rsp.text)
                if pages:
                    try:
                        pagecount = max(int(p) for p in pages)
                    except Exception:
                        pagecount = 0
        except Exception:
            items = []
        return {"list": items, "page": 1, "pagecount": max(1, pagecount), "limit": 20, "total": len(items)}

    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid)
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        year = self._get_year(filter, extend)
        if year:
            if pg == 1:
                url = "{0}/video/{1}/{2}/".format(self.host, tid, year)
            else:
                url = "{0}/video/{1}/{2}/{3}.html".format(self.host, tid, year, pg)
        else:
            if pg == 1:
                url = "{0}/video/{1}/".format(self.host, tid)
            else:
                url = "{0}/video/{1}/{2}.html".format(self.host, tid, pg)
        items = []
        pagecount = 0
        try:
            rsp = self.fetch(url, headers=self.headers, timeout=10)
            if rsp and rsp.status_code == 200:
                html = rsp.text
                items = self._parse_list(html)
                pages = re.findall(r"/video/{0}/(?:\d+/)?(\d+)\.html".format(re.escape(tid)), html)
                if pages:
                    try:
                        pagecount = max(int(p) for p in pages)
                    except Exception:
                        pagecount = 0
        except Exception:
            items = []
        return {"page": pg, "pagecount": max(1, pagecount), "limit": 20, "total": len(items), "list": items}

    def detailContent(self, ids):
        if isinstance(ids, list):
            url = ids[0] if ids else ""
        else:
            url = str(ids)
        if not url:
            return {"list": []}
        if not url.startswith("http"):
            url = self.host + url
        vod = {"vod_id": url, "vod_name": "", "vod_pic": "", "vod_actor": "", "vod_remarks": "", "vod_content": "", "vod_play_from": "", "vod_play_url": ""}
        try:
            rsp = self.fetch(url, headers=self.headers, timeout=10)
            if not rsp or rsp.status_code != 200:
                return {"list": [vod]}
            html = rsp.text
            m = re.search(r"<h1[^>]*>([^<]+)</h1>", html)
            if m:
                vod["vod_name"] = m.group(1).strip()
            if not vod["vod_name"]:
                m = re.search(r"<title>([^<]+)</title>", html)
                if m:
                    vod["vod_name"] = m.group(1).split("-")[0].strip()
            m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
            if m:
                vod["vod_pic"] = m.group(1)
            series = self._field(html, "赛事系列")
            update = self._field(html, "更新时间")
            actor = self._field(html, "解说员")
            venue = self._field(html, "举办场地")
            if actor:
                vod["vod_actor"] = actor
            if series:
                vod["vod_remarks"] = series
            parts = []
            if series:
                parts.append("赛事系列：" + series)
            if actor:
                parts.append("解说员：" + actor)
            if update:
                parts.append("更新时间：" + update)
            if venue:
                parts.append("举办场地：" + venue)
            vod["vod_content"] = "；".join(parts)
            eps = []
            for u, name in re.findall(r"openUrl\(\\?'([^']+?)\\?'\).*?<span>([^<]+)</span>", html, re.S):
                name = name.strip()
                u = u.strip()
                if name and u:
                    eps.append("{0}${1}".format(name, u))
            if eps:
                vod["vod_play_from"] = "格斗专线"
                vod["vod_play_url"] = "#".join(eps)
        except Exception:
            pass
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        return {"page": 1, "pagecount": 0, "limit": 20, "total": 0, "list": []}

    def playerContent(self, flag, id, vipFlags):
        url = str(id)
        if "weixin" in url:
            try:
                rsp = self.fetch(url, headers=self.headers, timeout=10)
                html = rsp.text if rsp and rsp.status_code == 200 else ""
                m = re.search(r"url: \('([^']+)'\)", html)
                if m:
                    real = m.group(1).replace("\\x26amp;", "&").replace("x26amp;", "&").replace("&amp;", "&").replace("http:", "https:")
                    if self._probe_media(real, self.wx_headers):
                        return {"parse": 0, "url": real, "header": json.dumps(self.wx_headers)}
            except Exception:
                pass
            parse_url = "https://jx.xmflv.com/?url=" + quote(url, safe="")
            return {"parse": 1, "url": parse_url, "header": json.dumps(self.headers)}
        parse_url = "https://jx.xmflv.com/?url=" + quote(url, safe="")
        return {"parse": 1, "url": parse_url, "header": json.dumps(self.headers)}

    def _probe_media(self, url, headers):
        try:
            h = dict(headers)
            h["Range"] = "bytes=0-1023"
            rsp = self.fetch(url, headers=h, timeout=8)
            if rsp is None or rsp.status_code not in (200, 206):
                return False
            ct = ""
            try:
                ct = rsp.headers.get("Content-Type", "") or ""
            except Exception:
                ct = ""
            if "video" in ct or "mp4" in ct:
                return True
            try:
                head = rsp.content[:16]
            except Exception:
                head = b""
            return b"ftyp" in head
        except Exception:
            return False

    def _get_year(self, filter, extend):
        for src in (filter, extend):
            if isinstance(src, dict) and src.get("年代"):
                return str(src.get("年代")).strip()
            if isinstance(src, str) and src:
                try:
                    obj = json.loads(src)
                    if isinstance(obj, dict) and obj.get("年代"):
                        return str(obj.get("年代")).strip()
                except Exception:
                    pass
        return ""

    def _field(self, html, key):
        m = re.search(key + "：\\s*([^<\\n]+)", html)
        if m:
            v = m.group(1).strip()
            if v and v != "未知":
                return v
        return ""

    def _parse_list(self, html):
        items = []
        for block in re.findall(r"<dl[^>]*>(.*?)</dl>", html, re.S):
            if "/video/view/" not in block or 'class="tit"' not in block:
                continue
            m = re.search(r'<p class="tit"><a href="([^"]+)"[^>]*>([^<]+)</a></p>', block)
            if not m:
                continue
            link = m.group(1).strip()
            name = m.group(2).strip()
            pic = ""
            im = re.search(r'<img[^>]+src="([^"]+)"', block)
            if im:
                pic = im.group(1).strip()
            remarks = "▶️欢迎观看"
            sm = re.search(r'<p class="share">([^<]*)</p>', block)
            if sm and sm.group(1).strip():
                remarks = sm.group(1).strip()
            items.append({"vod_id": link, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks})
        return items
