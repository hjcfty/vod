# -*- coding: utf-8 -*-
# 爱看采集（爱看机器人 ikanbot）py 源
# 由配置站「WexAiIkanBot / 🎇爱看┃采集🎇」csp_WexAiIkanBotGuard 等价移植：
# jar 为 Guard 加密壳，站无 ext；同源站为 v.ikanbot.com。分类/搜索抓站内
# HTML，详情先取 play 页的 current_id/e_token/mtype，按站内脚本算法算 token，
# 再调 /api/getResN 拿多线路选集（resData 为 flag + name$url#... 串）。
# 线路名统一加「天扬」前缀（如天扬xiguam3u8），含 xigua 的线路置顶，
# 其余保持接口原序。init(extend) 可选 JSON 覆盖 url/host，默认不需要 ext。
# 封面多为豆瓣图链：新图无 Referer 直拉返回 418、带站内 Referer 403，
# 只有带豆瓣 Referer 才 200（首页 30 张实测 29 张 200、1 张原图 404）。
# vod_pic 用壳子图片加载的 @Referer= 后缀约定带头（ImgUtil 解析后给
# Glide 加 Referer 头，壳子对 doubanio 域名本也有自动 Referer 策略）；
# 不走本地代理：?do=py 靠 recent 定位 spider，本地临时站/聚合搜索后
# recent 易被别的 py 源顶掉，代理请求落空整页没图。
import html as _html
import json
import re
import urllib.parse
import urllib.request

from base.spider import Spider

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")
_MOVIE_TAGS = ["热门", "最新", "经典", "豆瓣高分", "冷门佳片", "华语", "欧美",
               "韩国", "日本", "动作", "喜剧", "爱情", "科幻", "悬疑", "恐怖",
               "文艺", "豆瓣top250"]
_TV_TAGS = ["热门", "美剧", "英剧", "韩剧", "日剧", "国产剧", "港剧",
            "日本动画", "综艺", "纪录片"]


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    return " ".join(_html.unescape(s).split()).strip()


class Spider(Spider):
    def __init__(self):
        self.host = "https://v.ikanbot.com"

    def getName(self):
        return "爱看采集"

    def init(self, extend=""):
        try:
            if extend:
                cfg = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(cfg, dict):
                    host = cfg.get("url") or cfg.get("host") or ""
                    if host:
                        self.host = str(host).rstrip("/")
                elif isinstance(cfg, str) and cfg.startswith("http"):
                    self.host = cfg.rstrip("/")
        except Exception:
            pass

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|mkv|flv|avi|mov|ts)(\?|$)",
                              str(url or ""), re.I))

    # ------------------------------------------------------------ http
    def _get(self, url, referer=None, timeout=25):
        headers = {"User-Agent": _UA, "Referer": referer or (self.host + "/")}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "ignore")

    # ------------------------------------------------------------ pic
    def _pic(self, pic):
        pic = str(pic or "").strip()
        if not pic:
            return ""
        if pic.startswith("//"):
            pic = "https:" + pic
        if "doubanio.com" not in pic or "@Referer=" in pic:
            return pic
        return pic + "@Referer=https://movie.douban.com"

    def localProxy(self, param):
        url = ""
        if isinstance(param, dict):
            url = str(param.get("url") or "")
        if not url.startswith("http"):
            return [404, "text/plain", b""]
        headers = {"User-Agent": _UA,
                   "Referer": "https://movie.douban.com/"}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read()
                mime = resp.headers.get_content_type() or "image/jpeg"
            return [200, mime, body]
        except Exception:
            return [502, "text/plain", b""]

    # ------------------------------------------------------------ parse
    def _parse_items(self, page_html):
        out, seen = [], set()
        for m in re.finditer(r'<a[^>]+href="(/play/(\d+))"[^>]*>(.*?)</a>',
                             page_html, re.S):
            vid, inner = m.group(2), m.group(3)
            if vid in seen:
                continue
            img = re.search(r"<img[^>]+>", inner)
            name, pic = "", ""
            if img:
                tag = img.group(0)
                am = re.search(r'alt="([^"]*)"', tag)
                dm = re.search(r'data-src="([^"]*)"', tag)
                name = _html.unescape(am.group(1)) if am else ""
                pic = _html.unescape(dm.group(1)) if dm else ""
            if not name:
                name = _clean(inner)
                name = re.sub(r"\s*(19|20)\d{2}\s*$", "", name).strip()
            if not name:
                continue
            seen.add(vid)
            out.append({"vod_id": vid, "vod_name": name,
                        "vod_pic": self._pic(pic), "vod_remarks": ""})
        return out

    # ------------------------------------------------------------ home
    def homeContent(self, filter):
        classes = [{"type_id": "movie", "type_name": "电影"},
                   {"type_id": "tv", "type_name": "剧集"}]
        filters = {}
        if filter:
            filters = {
                "movie": [{"key": "tag", "name": "分类",
                           "value": [{"n": t, "v": t} for t in _MOVIE_TAGS]}],
                "tv": [{"key": "tag", "name": "分类",
                        "value": [{"n": t, "v": t} for t in _TV_TAGS]}],
            }
        result = {"class": classes, "filters": filters}
        try:
            result["list"] = self._parse_items(
                self._get(self.host + "/billboard.html"))[:30]
        except Exception:
            result["list"] = []
        return result

    def homeVideoContent(self):
        try:
            return {"list": self._parse_items(
                self._get(self.host + "/billboard.html"))[:30]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, ext):
        pg = int(pg or 1)
        tag = "热门"
        if isinstance(ext, dict) and ext.get("tag"):
            tag = str(ext["tag"])
        kind = "tv" if str(tid) == "tv" else "movie"
        path = "/hot/index-%s-%s" % (kind, urllib.parse.quote(tag))
        if pg > 1:
            path += "-p-%d" % pg
        try:
            items = self._parse_items(self._get(self.host + path + ".html"))
        except Exception:
            items = []
        return {"list": items, "page": pg, "pagecount": pg + 1,
                "limit": len(items) or 24, "total": (pg + 1) * 24}

    # ------------------------------------------------------------ detail
    @staticmethod
    def _token(current_id, e_token):
        if not current_id or not e_token:
            return ""
        parts, rest = [], e_token
        for ch in str(current_id)[-4:]:
            if not ch.isdigit():
                return ""
            begin = int(ch) % 3 + 1
            parts.append(rest[begin:begin + 8])
            rest = rest[begin + 8:]
        return "".join(parts)

    @staticmethod
    def _clean_episodes(flag, url_str):
        eps = []
        for chunk in str(url_str or "").split("#"):
            chunk = chunk.strip()
            if not chunk or "$" not in chunk:
                continue
            name, url = chunk.split("$", 1)
            url = url.strip()
            # 个别线路每集尾巴带 $flag（如 ...m3u8$yhm3u8），去掉
            if flag and url.endswith("$" + flag):
                url = url[:-(len(flag) + 1)]
            name = _clean(name) or "正片"
            if url:
                eps.append("%s$%s" % (name.replace("#", " ").replace("$", " "), url))
        return "#".join(eps)

    def detailContent(self, ids):
        vid = str(ids[0]).strip() if ids else ""
        vid = vid.rstrip("/").split("/")[-1]
        page_url = "%s/play/%s" % (self.host, vid)
        page = self._get(page_url)
        name_m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        name = _clean(name_m.group(1)) if name_m else ""
        pic_m = re.search(r'property="og:image"[^>]*content="([^"]*)"', page)
        pic = _html.unescape(pic_m.group(1)) if pic_m else ""
        metas = [_clean(x) for x in
                 re.findall(r'<h3 class="meta">(.*?)</h3>', page, re.S)]
        year = metas[1] if len(metas) > 1 else ""
        area = metas[2] if len(metas) > 2 else ""
        actor = metas[3] if len(metas) > 3 else ""

        def _input(iid):
            m = re.search(r'id="%s"[^>]*value="([^"]*)"' % iid, page)
            return m.group(1) if m else ""

        current_id = _input("current_id") or vid
        token = self._token(current_id, _input("e_token"))
        mtype = _input("mtype") or "2"
        api = "%s/api/getResN?videoId=%s&mtype=%s&token=%s" % (
            self.host, urllib.parse.quote(vid), urllib.parse.quote(mtype), token)
        data = json.loads(self._get(api, referer=page_url))
        rows = ((data.get("data") or {}).get("list") or [])

        lines = []  # (flag, episodes_str)
        for row in rows:
            res = row.get("resData") if isinstance(row, dict) else None
            try:
                parsed = json.loads(res) if isinstance(res, str) else res
            except Exception:
                parsed = None
            if isinstance(parsed, dict):
                parsed = [parsed]
            for item in (parsed or []):
                if not isinstance(item, dict):
                    continue
                flag = str(item.get("flag") or "").strip()
                eps = self._clean_episodes(flag, item.get("url"))
                if flag and eps:
                    lines.append((flag, eps))

        # xigua 线路置顶，其余保持接口原序（稳定排序）
        lines.sort(key=lambda x: 0 if "xigua" in x[0].lower() else 1)

        play_from, play_url, counts = [], [], {}
        for flag, eps in lines:
            counts[flag] = counts.get(flag, 0) + 1
            label = "天扬" + flag
            if counts[flag] > 1:
                label += str(counts[flag])
            play_from.append(label)
            play_url.append(eps)

        vod = {
            "vod_id": vid, "vod_name": name, "vod_pic": self._pic(pic),
            "vod_year": year, "vod_area": area, "vod_actor": actor,
            "vod_director": "", "vod_content": "", "type_name": "",
            "vod_remarks": "", "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ------------------------------------------------------------ search
    def searchContent(self, key, quick, pg="1"):
        url = self.host + "/search?q=" + urllib.parse.quote(str(key))
        try:
            items = self._parse_items(self._get(url))
        except Exception:
            items = []
        return {"list": items, "page": 1, "pagecount": 1,
                "limit": len(items), "total": len(items)}

    # ------------------------------------------------------------ player
    def playerContent(self, flag, id, vipFlags):
        url = str(id or "").strip()
        if url.startswith("http"):
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": _UA,
                               "Referer": self.host + "/"}}
        return {"parse": 1, "playUrl": "", "url": url,
                "header": {"User-Agent": _UA}}

    def destroy(self):
        pass
