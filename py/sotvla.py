import json
import re
import time
from urllib.parse import quote, urljoin

import requests
from base.spider import Spider

UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
MIRRORS = [
    "https://www.sotvla.cc",
    "https://www.sotvla6.cc",
    "https://www.sotvla2.cc",
    "https://www.sotvla3.cc",
]
PER_PAGE = 16
HOST_TTL = 1800
HOT_TTL = 600
FALLBACK_WORDS = ["庆余年", "流浪地球", "甄嬛传"]
_SESSION = requests.Session()


def _clean(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", str(text))
    text = text.replace("&amp;", "&").replace("&nbsp;", " ").replace("&quot;", '"')
    text = text.replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", text).strip()


def _json_obj(text, marker):
    i = text.find(marker)
    if i < 0:
        return None
    i = text.find("{", i)
    if i < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for j in range(i, len(text)):
        ch = text[j]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[i:j + 1])
                    except Exception:
                        return None
    return None


def _validate_media(url):
    if not url or not url.startswith("http"):
        return ""
    low = url.lower()
    if ".m3u8" in low or ".mp4" in low or ".flv" in low:
        return url
    return ""


class Spider(Spider):

    def getName(self):
        return "搜TV啦"

    def init(self, extend=""):
        host = ""
        if isinstance(extend, str) and extend.strip():
            try:
                data = json.loads(extend)
                host = data.get("host", "") if isinstance(data, dict) else ""
            except Exception:
                host = extend.strip()
        if host.startswith("http"):
            type(self)._HOST = host.rstrip("/")
            type(self)._HOST_TS = time.time()

    def _headers(self, referer=""):
        h = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
        if referer:
            h["Referer"] = referer
        return h

    def _fetch(self, url, referer=""):
        try:
            r = _SESSION.get(url, headers=self._headers(referer), timeout=20)
            if r.status_code == 200 and r.text:
                return r.text
        except Exception:
            pass
        return ""

    def _host(self):
        now = time.time()
        host = type(self)._HOST
        if host and now - type(self)._HOST_TS < HOST_TTL:
            return host
        for m in MIRRORS:
            html = self._fetch(m + "/", "")
            if html and "SOTVLA" in html and "search.php" in html:
                type(self)._HOST = m
                type(self)._HOST_TS = now
                return m
        type(self)._HOST = MIRRORS[0]
        type(self)._HOST_TS = now
        return MIRRORS[0]

    def _hot_words(self):
        now = time.time()
        if type(self)._HOT and now - type(self)._HOT_TS < HOT_TTL:
            return type(self)._HOT
        host = self._host()
        words = []
        try:
            r = _SESSION.get(host + "/api/hot_movie.php", headers=self._headers(host + "/"), timeout=15)
            data = r.json()
            for it in data.get("items", []):
                t = (it.get("title") or "").strip()
                if t:
                    words.append(t)
        except Exception:
            words = []
        if not words:
            words = list(FALLBACK_WORDS)
        type(self)._HOT = words[:12]
        type(self)._HOT_TS = now
        return type(self)._HOT

    def _item(self, it):
        return {
            "vod_id": "%s:%s" % (it.get("_api_id", ""), it.get("vod_id", "")),
            "vod_name": it.get("vod_name", ""),
            "vod_pic": it.get("vod_pic", ""),
            "vod_year": it.get("vod_year", ""),
            "vod_area": it.get("vod_area", ""),
            "vod_actor": it.get("vod_actor", ""),
            "vod_director": it.get("vod_director", ""),
            "vod_content": it.get("vod_blurb", ""),
            "vod_remarks": it.get("_api_name", ""),
        }

    def _search_items(self, host, key):
        url = host + "/search.php?q=" + quote(key)
        html = self._fetch(url, host + "/")
        if not html:
            return [], None
        data = _json_obj(html, "SOTV_SEARCH_PROGRESS")
        if data and data.get("items"):
            return [self._item(it) for it in data["items"]], data.get("jobId")
        items = []
        cards = re.findall(
            r'detail\.php\?api_id=(\d+)&amp;vod_id=(\d+)"[^>]*class="sr-poster".*?'
            r'<img[^>]+src="(https?://[^"]+)".*?class="sr-title"[^>]*>([^<]+)<',
            html, re.S)
        for api_id, vod_id, pic, name in cards:
            items.append({
                "vod_id": "%s:%s" % (api_id, vod_id),
                "vod_name": _clean(name),
                "vod_pic": pic,
                "vod_remarks": "",
            })
        return items, None

    def _page(self, key, pg):
        host = self._host()
        items, job_id = self._search_items(host, key)
        total = len(items)
        tries = 0
        while job_id and total < pg * PER_PAGE and tries < 3:
            tries += 1
            try:
                r = _SESSION.post(
                    host + "/api/search_continue.php",
                    headers={"User-Agent": UA, "Referer": host + "/search.php?q=" + quote(key),
                             "Content-Type": "application/json; charset=UTF-8"},
                    data=json.dumps({"job_id": job_id, "q": key}), timeout=30)
                data = r.json()
            except Exception:
                break
            if not data.get("ok"):
                break
            more = data.get("items") or []
            if not more:
                break
            items.extend(self._item(it) for it in more)
            total = len(items)
            if data.get("done"):
                break
        pagecount = max(1, (total + PER_PAGE - 1) // PER_PAGE)
        start = (pg - 1) * PER_PAGE
        return {
            "list": items[start:start + PER_PAGE],
            "page": pg,
            "pagecount": pagecount,
            "limit": PER_PAGE,
            "total": total,
        }

    def homeContent(self, filter):
        words = self._hot_words()
        classes = [{"type_id": w, "type_name": w} for w in words]
        return {"class": classes, "list": [], "filters": {}}

    def homeVideoContent(self):
        words = self._hot_words()
        key = words[0] if words else FALLBACK_WORDS[0]
        return self._page(key, 1)

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        key = str(tid) if tid else ""
        if not key:
            words = self._hot_words()
            key = words[0] if words else FALLBACK_WORDS[0]
        return self._page(key, pg)

    def detailContent(self, ids):
        if isinstance(ids, list):
            vid = ids[0] if ids else ""
        else:
            vid = ids
        api_id, _, vod_id = str(vid).partition(":")
        host = self._host()
        html = self._fetch(
            host + "/detail.php?api_id=" + api_id + "&vod_id=" + vod_id,
            host + "/search.php")
        if not html:
            return {"list": []}
        title = ""
        m = re.search(r'<div class="detail-info">\s*<h1>([^<]+)</h1>', html)
        if m:
            title = _clean(m.group(1))
        pic = ""
        m = re.search(r'<div class="detail-poster">\s*<img[^>]+src="(https?://[^"]+)"', html)
        if m:
            pic = m.group(1)
        meta = {}
        for label, val in re.findall(r"<strong>([^<]+)</strong>\s*([^<]*?)(?=<strong>|</div>)", html):
            meta[_clean(label)] = _clean(val)
        blurb = ""
        m = re.search(r'<p class="blurb">(.*?)</p>', html, re.S)
        if m:
            blurb = _clean(m.group(1))
        tabs = dict(re.findall(
            r'<button[^>]+class="play-source-tab[^"]*"[^>]+data-src="(\d+)">([^<]+)</button>', html))
        panels = {}
        for tag, ep_name in re.findall(r'(<a\b[^>]*>)([^<]+)</a>', html):
            if "play-ep-pill" not in tag:
                continue
            m = re.search(r'play\.php\?api_id=\d+&amp;vod_id=\d+&amp;src=(\d+)&amp;ep=(\d+)', tag)
            if m:
                panels.setdefault(m.group(1), []).append((m.group(2), ep_name))
        if not panels:
            m = re.search(
                r'id="detail-btn-play" href="/play\.php\?api_id=(\d+)&amp;vod_id=(\d+)&amp;src=(\d+)&amp;ep=(\d+)"',
                html)
            if m:
                tabs = {m.group(3): "播放"}
                panels = {m.group(3): [(m.group(4), "正片")]}
        play_from = []
        play_url = []
        for src, eps in panels.items():
            play_from.append(_clean(tabs.get(src, "线路" + src)))
            play_url.append("#".join(
                "%s$%s|%s|%s|%s" % (_clean(ep_name), api_id, vod_id, src, ep)
                for ep, ep_name in eps))
        vod = {
            "vod_id": str(vid),
            "vod_name": title,
            "vod_pic": pic,
            "type_name": meta.get("分类", ""),
            "vod_year": meta.get("年代", "").split()[0] if meta.get("年代") else "",
            "vod_area": meta.get("地区", ""),
            "vod_lang": meta.get("语言", ""),
            "vod_actor": meta.get("演员", ""),
            "vod_director": meta.get("导演", ""),
            "vod_content": blurb,
            "vod_remarks": meta.get("集数", ""),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        return self._page(str(key), pg)

    def playerContent(self, flag, id, vipFlags):
        parts = str(id).split("|")
        if len(parts) != 4:
            return {"parse": 1, "url": str(id), "header": json.dumps({"User-Agent": UA})}
        api_id, vod_id, src, ep = parts
        host = self._host()
        play_url = host + "/play.php?api_id=%s&vod_id=%s&src=%s&ep=%s" % (api_id, vod_id, src, ep)
        html = self._fetch(play_url, host + "/detail.php?api_id=" + api_id + "&vod_id=" + vod_id)
        iframes = re.findall(r'<iframe[^>]+src="([^"]+)"', html)
        iframe = ""
        for f in iframes:
            f = f.replace("&amp;", "&")
            if "url=" in f:
                iframe = f
                break
        if not iframe and iframes:
            iframe = iframes[0].replace("&amp;", "&")
        if not iframe:
            return {"parse": 1, "url": play_url, "header": json.dumps({"User-Agent": UA})}
        if iframe.startswith("/"):
            iframe = urljoin(host, iframe)
        phtml = self._fetch(iframe, play_url)
        video_url = ""
        m = re.search(r'videoUrl:\s*"([^"]+)"', phtml)
        if m:
            video_url = m.group(1)
        token = ""
        m = re.search(r'apiToken:\s*"([^"]+)"', phtml)
        if m:
            token = m.group(1)
        header = json.dumps({"User-Agent": UA, "Referer": iframe})
        if token:
            origin = iframe.split("?")[0].rsplit("/", 1)[0] + "/"
            try:
                r = _SESSION.get(origin + "api/resolve.php?token=" + quote(token),
                                 headers=self._headers(iframe), timeout=20)
                data = r.json()
            except Exception:
                data = {}
            media = _validate_media(data.get("url", ""))
            if data.get("code") == 200 and media:
                return {"parse": 0, "url": media, "header": header}
        media = _validate_media(video_url)
        if media:
            return {"parse": 0, "url": media, "header": header}
        return {"parse": 1, "url": iframe, "header": header}


Spider._HOST = ""
Spider._HOST_TS = 0
Spider._HOT = []
Spider._HOT_TS = 0
