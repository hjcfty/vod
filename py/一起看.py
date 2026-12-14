# -*- coding: utf-8 -*-
# 一起影视 AppYQK TVBox/Drpy 源 (type 3)
# 站点: https://yqk1.app (一起看 APP)
# 2026-12-14 修复打开没数据:
#   旧版 version=1.2.7.104 + User-Agent=Dart/3.1 已被服务器拒绝,
#   分类/详情接口返回「服务器繁忙」, 搜索返回 YQK.APP 占位名/占位图。
#   按 yqk1.app 网页版现行参数更新: version=1.2.7.194 + 浏览器 UA,
#   deviceInfo 为空(签名时跳过空值), 参数按 key 排序签名,
#   API 域名换成网页版 baseUrlList.js 的现行列表并自动轮换重试。
import hashlib, json, random, string, time, uuid
from collections import OrderedDict
import urllib.request

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider:
        pass

class Spider(BaseSpider):
    # yqk1.app/js/baseUrlList.js 现行 API 域名 (2026-12-14 实测)
    HOSTS = [
        "https://yz260324.bzy42ezt.com",
        "https://yz250907.zazy3mc5.com",
        "https://yz250907.7k5jb8t9.com",
        "https://yz250907.3nyk7h9o.com",
        "https://yz250907.jba2yo1c.com",
        "https://yz250907.hzkeka49.com",
        "https://yzy0916.q8nsderug.com",
        "https://yz1018.o5r52at9v.com",
        "https://yz1018.tgs2hl4ut.com",
        "https://yz1018.goi6lhmry.com",
        "https://yz1018.6vh3qyu9x.com",
        "https://yzy0916.n0z6fkpuk.com",
    ]
    HOST = HOSTS[0]
    APP = "e6ddefe09e0349739874563459f56c54"
    KEY = "3359de478f8d45638125e446a10ec541"
    VERSION = "1.2.7.194"
    UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/126.0.0.0 Safari/537.36")

    # 首页分类 (channelId -> 分类名), 短剧/体育被 Java 原版跳过
    # 65 奈飞Netflix 为站点新增分类, 2026-12-14 实测有数据, 一并加上
    CH = [("2", "电影"), ("3", "电视剧"), ("8", "动漫"),
          ("10", "综艺"), ("56", "高清韩剧"), ("65", "奈飞Netflix")]

    def __init__(self):
        self._host = self.HOSTS[0]
        self._udid = str(uuid.uuid4()) + "-" + format(int(time.time() * 1000), "x")
        self._home_cache = None
        self._home_cache_time = 0

    def init(self, extend=""):
        pass

    def getName(self):
        return "一起影视"

    # ── 签名 POST ─────────────────────────────
    def _payload(self, extra):
        # 网页版 forMatData: 补公共参数 -> 按 key 排序 -> 跳过空值拼串
        # -> 末尾加 &appKey=KEY -> md5
        params = dict(extra)
        params.update({
            "appId": self.APP,
            "reqDomain": "yqk1.app",
            "deviceInfo": "",
            "version": self.VERSION,
            "requestId": "".join(random.choice(
                string.ascii_letters + string.digits) for _ in range(32)),
            "cus1tom": "aabbcc",
            "udid": self._udid,
        })
        x = OrderedDict((k, params[k]) for k in sorted(params.keys()))
        raw = "&".join("%s=%s" % (k, v) for k, v in x.items() if v != "")
        raw += "&appKey=" + self.KEY
        x["sign"] = hashlib.md5(raw.encode()).hexdigest()
        return x

    def _post(self, host, path, payload):
        headers = {
            "User-Agent": self.UA,
            "Origin": "https://yqk1.app",
            "Referer": "https://yqk1.app/",
            "Content-Type": "application/json",
        }
        if requests is not None:
            r = requests.post(host + path, json=payload,
                              headers=headers, timeout=12)
            return r.json()
        req = urllib.request.Request(
            host + path,
            data=json.dumps(payload, separators=(",", ":")).encode(),
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))

    def _req(self, path, extra):
        # 先用上次成功的域名, 失败/服务器繁忙时轮换下一个, 最多试 4 个
        hosts = [self._host] + [h for h in self.HOSTS if h != self._host]
        last = {}
        for host in hosts[:4]:
            try:
                data = self._post(host, path, self._payload(extra))
            except Exception:
                continue
            if isinstance(data, dict) and data.get("result"):
                self._host = host
                return data
            last = data if isinstance(data, dict) else {}
            msg = str(last.get("msg") or "")
            if "繁忙" not in msg and "服务器忙" not in msg:
                return last
        return last

    @staticmethod
    def _card(x):
        flags = x.get("flags") or ""
        year = flags.split("/")[0].strip() if flags else ""
        return {
            "vod_id": str(x.get("vodId", x.get("id", ""))),
            "vod_name": x.get("vodName", x.get("title", "")),
            "vod_pic": x.get("coverImg", x.get("appCoverUrl", "")),
            "vod_remarks": x.get("remark", x.get("updateRemark", "")) or "",
            "vod_year": year if year.isdigit() else "",
            "vod_score": str(x.get("score", "") or ""),
        }

    @classmethod
    def _vod_list(cls, topics, limit=0):
        out, seen = [], set()
        for t in topics or []:
            for v in (t.get("vodList") or []):
                c = cls._card(v)
                if c["vod_id"] and c["vod_id"] not in seen:
                    seen.add(c["vod_id"])
                    out.append(c)
                    if limit and len(out) >= limit:
                        return out
        return out

    def _home_list(self):
        now = time.time()
        if self._home_cache is not None and now - self._home_cache_time < 300:
            return self._home_cache
        x = self._req("/v2/api/home/body", {})
        out = self._vod_list((x.get("data") or {}).get("vodTopicList"), limit=36)
        if out:
            self._home_cache = out
            self._home_cache_time = now
        return out

    # ── 接口 ──────────────────────────────────
    def homeContent(self, filter):
        return {"class": [{"type_id": a, "type_name": b} for a, b in self.CH],
                "list": self._home_list()}

    def homeVideoContent(self):
        return {"list": self._home_list()}

    def categoryContent(self, tid, pg, filter, extend):
        x = self._req("/v2/api/channel/topicListView",
                      {"channelId": int(tid)})
        out = self._vod_list((x.get("data") or {}).get("topicList"))
        return {"list": out, "page": int(pg or 1),
                "pagecount": 1,
                "limit": len(out) or 1, "total": len(out)}

    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, list) else ids).split(",")[0]
        try:
            vid_param = int(vid)
        except Exception:
            vid_param = vid
        d = (self._req("/v2/api/vodInfo/index",
                       {"vodId": vid_param}).get("data") or {})
        fs, us = [], []
        for pl in (d.get("playerList") or []):
            eps = []
            for ep in (pl.get("epList") or []):
                eps.append("%s$%s|%s|%s" % (
                    ep.get("epName", "正片"), ep.get("epId"),
                    d.get("vodName", ""), len(eps)))
            if eps:
                fs.append(pl.get("playerName", "线路"))
                us.append("#".join(eps))
        if not fs:
            return {"list": []}
        actors = ",".join(a.get("vodWorkerName", "")
                           for a in (d.get("actorList") or [])
                           if a.get("vodWorkerName"))
        directors = ",".join(a.get("vodWorkerName", "")
                              for a in (d.get("directorList") or [])
                              if a.get("vodWorkerName"))
        return {"list": [{
            "vod_id": vid,
            "vod_name": d.get("vodName", vid),
            "vod_pic": d.get("coverImg", ""),
            "vod_year": str(d.get("year", "")),
            "vod_area": d.get("areaName", ""),
            "vod_actor": actors,
            "vod_director": directors,
            "type_name": ",".join(d.get("tagList") or []),
            "vod_remarks": d.get("updateRemark", "") or "",
            "vod_score": str(d.get("score", "") or ""),
            "vod_content": d.get("intro", ""),
            "vod_play_from": "$$$".join(fs),
            "vod_play_url": "$$$".join(us),
        }]}

    def playerContent(self, flag, id, vipFlags):
        # id 格式: epId|vodName|epIndex
        ep = str(id).split("|")[0]
        try:
            ep_param = int(ep)
        except Exception:
            ep_param = ep
        # 1) 先查可播清晰度 (canPlay 为布尔值)
        x = self._req("/v2/api/vodInfo/epDetail", {"vodEpId": ep_param})
        res = ""
        for r in ((x.get("data") or []) if isinstance(x.get("data"), list) else []):
            if r.get("canPlay") is True or \
                    str(r.get("canPlay", "")).lower() == "true":
                res = r.get("vodResolution", "")
                break
        # 2) 取播放地址; 不带 vodResolution 服务器会返回「服务器忙」,
        #    查不到清晰度时兜底用 2 (标清)
        u = ""
        for resolution in ([res] if res != "" else []) + [2]:
            y = self._req("/v2/api/vodInfo/playUrl",
                          {"epId": ep_param, "vodResolution": resolution})
            data = y.get("data") or {}
            u = data.get("playUrl", "") if isinstance(data, dict) else ""
            if u.startswith("http"):
                break
        return {"parse": 0 if u.startswith("http") else 1,
                "playUrl": "", "url": u or id, "jx": 0,
                "header": {"Referer": "https://yqk1.app/",
                           "User-Agent": self.UA}}

    def searchContent(self, key, quick, pg):
        x = self._req("/v1/api/search/search",
                      {"keyword": key, "nextCount": "15"})
        out = []
        for v in ((x.get("data") or {}).get("items") or []):
            if "短剧" not in (v.get("flags") or ""):
                out.append(self._card(v))
        return {"list": out, "page": int(pg or 1), "pagecount": 1,
                "limit": len(out) or 1, "total": len(out)}

    def isVideoFormat(self, url):
        return any(s in str(url).lower() for s in (".m3u8", ".mp4"))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return ""
