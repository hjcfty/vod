# 短剧小猫 — TVBox Python 源（csp_DuanJuAiQiMiaoGuard 同后端潇洒 jar ShortQimao 七猫深挖转 py）
# 默认竖版封面 land:0 ratio:0.75；分类照服务端 tag_items 全收（196 个，去壳子自带「推荐」tag0），
#   前置「真人剧」「漫剧」两类（真人第一位）。
# 后端 qmplaylet：域名表 https://neptune.qmplaylet.com/playlet-domain-android.json
#   bc=api-store（分类/搜索） ks=api-read（详情），init 拉表刷新，类属性兜底默认值。
# 签名照 jar：参数 TreeMap 拼 k=v + 盐 d3dGiJc651gSQ8w1 -> MD5 作 sign 参数；
#   qm-params = 设备 JSON base64 后逐字换表（+/->PX，数字/大小写各一张表）；
#   头 sign = MD5(固定串含 qm-params + 盐)。设备指纹照 jar 静态值。
# 接口（2026-12-24 沙箱 live 验通）：
#   home     GET {bc}/api/v1/playlet/index?tag_id=0&playlet_privacy=1&operation=1
#            data.tag_items[] 分类 196 + data.tag_categories[] 背景/情节/角色/风格分组
#            + data.list[] 推荐 30-54 条（池子轮换）
#   category GET {bc}/api/v1/playlet/index?tag_id=&next_id=页码&playlet_privacy=1
#            data.list[] 每页约 2-20 条（小分类个位数），data.next_id 空=到底
#   detail   GET {ks}/player/api/v1/playlet/info?playlet_id=
#            data.play_list[] sort/video_url 直链 m3u8 整包选集
#   search   GET {bc}/api/v1/playlet/search?wd=&page=  data.list[] + meta.total_pages
#   player   直链 parse:0 + header JSON 字符串（UA/Referer 照 jar）
# 真人/漫剧区分（2026-12-24 live 审计）：
#   index/search 列表项没有可用区分字段（列表 ai_tag 恒 0，额外参数 ai_tag/playlet_type/
#   show_type/type/sort/order/read_preference 服务端全忽略，tag_id 逗号多值退回推荐池，
#   无 category/filter 接口）；只有详情 data.ai_tag 真区分：1=AI/漫剧、3=真人
#   （推荐池 30 部抽查 28 部 ai=3、2 部 ai=1；都市页1 13 部全 ai=3；
#    科幻页1 前 6 部 5 部 ai=1、末世 4/6 ai=1，漫剧集中在这两类）。
#   个别动态漫 ai_tag=3（如冰箱为媒动态漫版），再用标题/tags 漫剧标记兜底排除/归漫。
#   故真人剧/漫剧分类走候选池 + 详情 ai_tag 并行核验（结果类缓存复用），不拿列表字段冒充。
# 筛选逐分类对齐（2026-12-24 live 审计前 36 个主分类各前 3 页去重池）：
#   服务端只有单 tag 查询、无筛选参数；池内每部带主标签 tags，筛选=池内主标签共现过滤，
#   只给共现 >=2 部且至少 2 个值的 16 个分类挂「类型」筛选（见 _TAG_FILTERS），
#   悬疑/末世/轻松等单标签池、女性成长/马甲等小池、未审计的其余分类一律不给假筛选。
#   is_over 审计池内恒 1（全完结），不设状态筛选。真人剧筛选=背景 11 类（逐类抽查均有
#   ai=3 真人，科幻/末世较少故候选多拉页）。漫剧 2D/3D 形式在详情/列表字段里无可靠区分
#   （搜索 sub_title 随查询词变、详情 tags 是题材），不给形式假筛选，漫剧类不挂筛选。
# Python 3.8 兼容，只用标准库 urllib。双壳：继承 base.spider、no-init 类属性兜底、
#   localProxy 合法四元素、header JSON 字符串、直链 parse:0。

import base64
import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self):
            return ""

_SALT = "d3dGiJc651gSQ8w1"
_TAG_RE = re.compile(r"<[^>]+>")
_STYLE = {"type": "rect", "ratio": 0.75}
_MANJU_MARK = ("漫剧", "动态漫", "动画漫", "AI仿真人", "仿真人剧")
# 真人剧「背景」筛选：服务端 tag_categories 背景组 11 类（逐类抽查均有真人）
_BG_FILTERS = [
    ("1273", "都市情感"), ("571", "都市"), ("1272", "古装"), ("570", "奇幻"),
    ("590", "乡村"), ("1286", "玄幻仙侠"), ("572", "年代"), ("573", "民国"),
    ("556", "末世"), ("371", "武侠"), ("594", "科幻"),
]
# 逐分类共现筛选（审计前 36 主分类前 3 页池，主标签共现 >=2 部才收，见头注）
_TAG_FILTERS = {
    "1300": ["悬疑", "奇幻"],
    "1273": ["婚姻", "闪婚", "追妻火葬场", "先婚后爱", "搞笑"],
    "718": ["悬疑", "闪婚", "追妻火葬场"],
    "1272": ["权谋", "家庭", "武侠", "王妃", "宫斗", "世子", "公主", "美食"],
    "670": ["都市", "奇幻", "马甲"],
    "571": ["悬疑", "奇幻", "轻松", "美食"],
    "1290": ["都市", "乡村", "家庭", "轻松", "致富"],
    "787": ["轻松", "都市", "末世"],
    "671": ["轻松", "奇幻", "魔尊"],
    "156": ["悬疑", "嫡女"],
    "719": ["婚姻", "青梅竹马", "家庭", "追妻火葬场"],
    "909": ["闪婚", "家庭", "乡村", "都市", "轻松", "婚姻"],
    "1251": ["婚姻", "家庭"],
    "573": ["悬疑", "青梅竹马"],
    "1287": ["悬疑", "奇幻", "乡村", "都市"],
    "799": ["都市", "轻松", "王爷"],
}
# 真人剧无筛选时翻页候选主分类（都市/古装/家庭/婚姻，池大且真人占比高）
_REAL_MAIN_TAGS = ["571", "1272", "670", "718"]


def _md5(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _qm_params():
    m = {
        "static_score": "0.8",
        "uuid": "00000000-6f7c-e347-0000-000000000000",
        "device-id": "202504012213236fa2ed536aed584e0cc8a6a09fe2f2d4016cdc5bc74f2d5f",
        "mac": "",
        "sourceuid": "9494817a02a93435",
        "refresh-type": "0",
        "model": "M2012K10C",
        "wlb-imei": "",
        "AUTHORIZATION": "6bcc46919d10d06a",
        "brand": "Redmi",
        "oaid": "",
        "oaid-no-cache": "",
        "sys-ver": "11",
        "trusted-id": "",
        "phone-level": "H",
        "imei": "",
        "wlb-uid": "6bcc46919d10d06a",
        "session-id": str(int(time.time() * 1000)),
    }
    b = base64.b64encode(json.dumps(m, separators=(",", ":")).encode("utf-8")).decode("ascii")
    out = []
    for ch in b:
        if ch == "+":
            out.append("P")
        elif ch == "/":
            out.append("X")
        elif "0" <= ch <= "9":
            out.append("MUlErYWbdJ"[ord(ch) - 48])
        elif "A" <= ch <= "Z":
            out.append("9saI0oy_HGitgNA8Fk3hfRqC4p"[ord(ch) - 65])
        elif "a" <= ch <= "z":
            out.append("mBOuc6Kx5T-2zSZ1VvjQ7DwnLe"[ord(ch) - 97])
        else:
            out.append(ch)
    return "".join(out)


def _is_manju_mark(title, tags):
    text = (title or "") + " " + (tags or "")
    for mark in _MANJU_MARK:
        if mark in text:
            return True
    return False


class Spider(_BaseSpider):
    # 类属性兜底：聚合搜索可能不调 init 直调 searchContent
    store_host = "https://api-store.qmplaylet.com"
    read_host = "https://api-read.qmplaylet.com"
    _ai_cache = {}          # playlet_id -> ai_tag 字符串（详情核验结果跨页复用）
    _ai_lock = threading.Lock()

    def init(self, extend=""):
        try:
            if extend and isinstance(extend, str) and extend.strip().startswith("{"):
                cfg = json.loads(extend)
                if cfg.get("host"):
                    self.store_host = str(cfg["host"]).rstrip("/")
                if cfg.get("read_host"):
                    self.read_host = str(cfg["read_host"]).rstrip("/")
        except Exception:
            pass
        # 拉域名表刷新（失败保留默认，jar 同款）
        try:
            req = urllib.request.Request(
                "https://neptune.qmplaylet.com/playlet-domain-android.json",
                headers={"User-Agent": "okhttp/4.10.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "ignore"))
            d = data.get("data") or {}
            if d.get("bc"):
                self.store_host = str(d["bc"]).rstrip("/")
            if d.get("ks"):
                self.read_host = str(d["ks"]).rstrip("/")
        except Exception:
            pass

    def getName(self):
        return "短剧小猫"

    # ---------- 网络 ----------
    def _call(self, host, path, params, timeout=12, tries=2):
        p = dict(params)
        sb = "".join(k + "=" + str(p[k]) for k in sorted(p.keys())) + _SALT
        p["sign"] = _md5(sb)
        qp = _qm_params()
        headers = {
            "authorization": "",
            "reg": "",
            "is-white": "",
            "user-agent": "webviewversion/0",
            "net-env": "1",
            "channel": "va-vivo_lf",
            "platform": "android",
            "application-id": "com.duoduo.read",
            "app-version": "10001",
            "qm-params": qp,
            "no-permiss": "3",
            "sign": _md5(
                "AUTHORIZATION=app-version=10001application-id=com.duoduo.read"
                "channel=va-vivo_lfis-white=net-env=1platform=androidqm-params=%sreg=" % qp + _SALT),
        }
        url = host + path + "?" + urllib.parse.urlencode(p)
        last = None
        for _ in range(max(1, tries)):
            try:
                req = urllib.request.Request(url, headers=headers)
                raw = urllib.request.urlopen(req, timeout=timeout).read()
                return json.loads(raw.decode("utf-8", "ignore"))
            except Exception as e:
                last = e
        raise last

    def _parallel(self, func, jobs, workers=10):
        # 每任务独立连接（_call 内新建 Request），结果按 jobs 顺序回；失败位回 None
        if not jobs:
            return []
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(workers, len(jobs))) as ex:
                return list(ex.map(func, jobs))
        except Exception:
            return [func(j) for j in jobs]

    def _index_page(self, job):
        tid, pg = job
        try:
            r = self._call(self.store_host, "/api/v1/playlet/index", {
                "tag_id": str(tid), "next_id": str(pg), "playlet_privacy": "1",
            }, timeout=10, tries=1)
            return (r.get("data") or {}).get("list") or []
        except Exception:
            return []

    def _search_page(self, job):
        wd, pg = job
        try:
            r = self._call(self.store_host, "/api/v1/playlet/search", {
                "extend": "", "page": str(pg), "wd": wd, "read_preference": "0",
                "0": "6bcc46919d10d06a" + str(int(time.time() * 1000)),
            }, timeout=10, tries=1)
            return (r.get("data") or {}).get("list") or []
        except Exception:
            return []

    def _ai_tag(self, vid):
        with Spider._ai_lock:
            if vid in Spider._ai_cache:
                return Spider._ai_cache[vid]
        ai = ""
        try:
            r = self._call(self.read_host, "/player/api/v1/playlet/info",
                           {"playlet_id": vid}, timeout=8, tries=1)
            ai = str((r.get("data") or {}).get("ai_tag") or "")
        except Exception:
            ai = ""
        if ai:
            with Spider._ai_lock:
                if len(Spider._ai_cache) > 2000:
                    Spider._ai_cache.clear()
                Spider._ai_cache[vid] = ai
        return ai

    def _verify_form(self, items, want_manju, cap=40):
        # items: 原始列表项；详情 ai_tag 核验后只留真人（ai=3 且无漫标记）
        # 或漫剧（ai=1 或有漫标记）。核验失败（ai 空）不冒充，丢弃。
        seen = set()
        cand = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            vid = str(it.get("playlet_id") or it.get("id") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            cand.append(it)
            if len(cand) >= cap:
                break

        def check(it):
            vid = str(it.get("playlet_id") or it.get("id") or "")
            title = _TAG_RE.sub("", str(it.get("title") or ""))
            tags = str(it.get("tags") or it.get("sub_title") or "")
            mark = _is_manju_mark(title, tags)
            if want_manju and mark:
                return it
            ai = self._ai_tag(vid)
            if want_manju:
                return it if ai == "1" else None
            return it if (ai == "3" and not mark) else None

        return [it for it in self._parallel(check, cand, workers=12) if it]

    # ---------- 卡片 ----------
    def _cards(self, items):
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            vid = str(it.get("playlet_id") or it.get("id") or "")
            if not vid:
                continue
            title = _TAG_RE.sub("", str(it.get("title") or "")).strip()
            pic = ""
            for k in ("image_link", "image", "cover", "vertical_cover", "playlet_cover"):
                if it.get(k):
                    pic = str(it[k])
                    break
            remarks = str(it.get("total_episode_num") or it.get("total_num") or it.get("sub_title") or "")
            if remarks.isdigit():
                remarks = remarks + "集" + ("全" if str(it.get("is_over")) == "1" else "")
            out.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": remarks,
                "land": 0,
                "ratio": 0.75,
                "style": dict(_STYLE),
            })
        return out

    @staticmethod
    def _ext(extend, filter_arg=None):
        # 筛选值两种放法都认：extend dict / JSON 字符串，filter dict
        for src in (extend, filter_arg):
            if isinstance(src, dict) and src:
                return src
            if isinstance(src, str) and src.strip().startswith("{"):
                try:
                    d = json.loads(src)
                    if isinstance(d, dict) and d:
                        return d
                except Exception:
                    pass
        return {}

    # ---------- 六接口 ----------
    def homeContent(self, filter=False):
        classes = [
            {"type_id": "real", "type_name": "真人剧", "land": 0, "ratio": 0.75, "style": dict(_STYLE)},
            {"type_id": "manju", "type_name": "漫剧", "land": 0, "ratio": 0.75, "style": dict(_STYLE)},
        ]
        try:
            r = self._call(self.store_host, "/api/v1/playlet/index",
                           {"tag_id": "0", "playlet_privacy": "1", "operation": "1"})
            d = r.get("data") or {}
            for t in d.get("tag_items") or []:
                tid = str(t.get("tag_id") or "")
                name = str(t.get("tag_name") or "")
                if not tid or tid == "0" or not name:
                    continue
                classes.append({
                    "type_id": tid,
                    "type_name": name,
                    "land": 0,
                    "ratio": 0.75,
                    "style": dict(_STYLE),
                })
        except Exception:
            pass
        filters = {
            "real": [{"key": "bg", "name": "背景", "value":
                      [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for v, n in _BG_FILTERS]}],
        }
        for tid, vals in _TAG_FILTERS.items():
            filters[tid] = [{"key": "tag", "name": "类型", "value":
                             [{"n": "全部", "v": ""}] + [{"n": v, "v": v} for v in vals]}]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            r = self._call(self.store_host, "/api/v1/playlet/index",
                           {"tag_id": "0", "playlet_privacy": "1", "operation": "1"})
            d = r.get("data") or {}
            return {"list": self._cards(d.get("list"))}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        tid = str(tid)
        ext = self._ext(extend, filter)
        if tid == "real":
            return self._real_category(page, str(ext.get("bg") or ""))
        if tid == "manju":
            return self._manju_category(page)
        tag_val = str(ext.get("tag") or "")
        if tag_val and tid in _TAG_FILTERS:
            return self._tag_filter_category(tid, page, tag_val)
        try:
            r = self._call(self.store_host, "/api/v1/playlet/index", {
                "tag_id": tid,
                "next_id": str(page),
                "playlet_privacy": "0" if tid == "0" else "1",
            })
            d = r.get("data") or {}
            cards = self._cards(d.get("list"))
            has_next = bool(str(d.get("next_id") or "").strip())
        except Exception:
            cards, has_next = [], False
        pagecount = page + 1 if (cards and has_next) else page
        return {
            "list": cards,
            "page": page,
            "pagecount": pagecount,
            "limit": 20,
            "total": pagecount * 20,
        }

    def _real_category(self, page, bg):
        if bg:
            # 背景筛选：该 tag 三页一窗（不重叠翻页），科幻/末世真人少靠多拉页凑
            start = (page - 1) * 3 + 1
            jobs = [(bg, start + i) for i in range(3)]
            items = []
            for lst in self._parallel(self._index_page, jobs, workers=3):
                items.extend(lst or [])
        elif page == 1:
            try:
                r = self._call(self.store_host, "/api/v1/playlet/index",
                               {"tag_id": "0", "playlet_privacy": "1", "operation": "1"})
                items = (r.get("data") or {}).get("list") or []
            except Exception:
                items = []
        else:
            jobs = [(t, page - 1) for t in _REAL_MAIN_TAGS]
            items = []
            for lst in self._parallel(self._index_page, jobs, workers=4):
                items.extend(lst or [])
        cards = self._cards(self._verify_form(items, want_manju=False, cap=28))
        return {
            "list": cards,
            "page": page,
            "pagecount": page + 1 if cards else page,
            "limit": 30,
            "total": (page + 1) * 30 if cards else len(cards),
        }

    def _manju_category(self, page):
        jobs = [(wd, page) for wd in ("动画漫剧", "动态漫版")]
        items = []
        for lst in self._parallel(self._search_page, jobs, workers=3):
            items.extend(lst or [])
        cards = self._cards(self._verify_form(items, want_manju=True, cap=18))
        return {
            "list": cards,
            "page": page,
            "pagecount": page + 1 if cards else page,
            "limit": 20,
            "total": (page + 1) * 20 if cards else len(cards),
        }

    def _tag_filter_category(self, tid, page, tag_val):
        # 固定前 5 页池去重后按主标签共现过滤再切片，翻页不重不漏（池内范围）
        jobs = [(tid, p) for p in range(1, 6)]
        seen = set()
        pool = []
        for lst in self._parallel(self._index_page, jobs, workers=5):
            for it in lst or []:
                vid = str(it.get("playlet_id") or "")
                if vid and vid not in seen:
                    seen.add(vid)
                    pool.append(it)
        hit = [it for it in pool if str(it.get("tags") or "") == tag_val]
        total = len(hit)
        pagecount = (total + 19) // 20 if total else 1
        cards = self._cards(hit[(page - 1) * 20: page * 20])
        return {
            "list": cards,
            "page": page,
            "pagecount": pagecount,
            "limit": 20,
            "total": total,
        }

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = str(vid)
        vod = {
            "vod_id": vid,
            "vod_name": vid,
            "vod_pic": "",
            "vod_remarks": "",
            "vod_content": "",
            "vod_play_from": "",
            "vod_play_url": "",
            "land": 0,
            "ratio": 0.75,
            "style": dict(_STYLE),
        }
        try:
            r = self._call(self.read_host, "/player/api/v1/playlet/info", {"playlet_id": vid})
            d = r.get("data") or {}
        except Exception:
            d = {}
        if not d:
            return {"list": [vod]}
        vod["vod_name"] = _TAG_RE.sub("", str(d.get("title") or vid)).strip()
        for k in ("image_link", "image", "cover"):
            if d.get(k):
                vod["vod_pic"] = str(d[k])
                break
        vod["vod_content"] = str(d.get("intro") or "")
        ai = str(d.get("ai_tag") or "")
        if ai:
            with Spider._ai_lock:
                Spider._ai_cache[vid] = ai
        form = "漫剧" if (ai == "1" or _is_manju_mark(vod["vod_name"], str(d.get("tags") or ""))) else (
            "真人剧" if ai == "3" else "")
        cls = [x for x in (form, str(d.get("tags") or "")) if x]
        if cls:
            vod["vod_class"] = " ".join(cls)
        eps = []
        for i, ep in enumerate(d.get("play_list") or []):
            if not isinstance(ep, dict):
                continue
            url = str(ep.get("video_url") or "")
            if not url:
                continue
            sort = str(ep.get("sort") or (i + 1))
            eps.append("第%s集$%s" % (sort, url.replace("#", "%23").replace("$", "%24")))
        if eps:
            vod["vod_remarks"] = "%d集" % len(eps) + ("全" if str(d.get("is_over")) == "1" else "")
            vod["vod_play_from"] = "天扬小猫"
            vod["vod_play_url"] = "#".join(eps)
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 20, "total": 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        total_pages = page
        try:
            r = self._call(self.store_host, "/api/v1/playlet/search", {
                "extend": "",
                "page": str(page),
                "wd": key,
                "read_preference": "0",
                "0": "6bcc46919d10d06a" + str(int(time.time() * 1000)),
            })
            d = r.get("data") or {}
            try:
                total_pages = max(page, int((d.get("meta") or {}).get("total_pages") or page))
            except Exception:
                pass
            # 无结果时站方回推荐冒充（标志位恒 1 没用），按片名相关性过滤：
            # 关键词字符至少一半出现在片名里才算命中
            def _hit(name):
                if key in name or name in key:
                    return True
                chars = [ch for ch in key if ch.isalnum()]
                if not chars:
                    return False
                return sum(1 for ch in chars if ch in name) * 2 >= len(chars)
            cards = [c for c in self._cards(d.get("list")) if _hit(c["vod_name"])]
        except Exception:
            cards = []
        return {
            "list": cards,
            "page": page,
            "pagecount": total_pages if cards else page,
            "limit": 20,
            "total": len(cards),
        }

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "")
        header = {
            "User-Agent": "webviewversion/0",
            "Referer": "Dalvik/2.1.0 (Linux; U; Android 11; M2012K10C Build/RP1A.200720.011)",
        }
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": json.dumps(header),
        }

    def localProxy(self, param):
        return [404, "text/plain", b"not found", {}]
