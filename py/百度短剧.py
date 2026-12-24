
import json
import time
import urllib.parse
import urllib.request
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self):
            return "" 

UA = ("Mozilla/5.0 (Linux; Android 11; M2012K10C Build/RP1A.200720.011; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/87.0.4280.141 "
      "Mobile Safari/537.36 haokan/7.80.0.18 (Baidu; P1 11)/imoaiX_03_11_C01K2102M"
      "/1043677m/5ACDB023CFB9D64743B08E51953F7C76%7CVSAJ32AVA/1/7.80.0.18/780001/1"
      "/immersiveMode/modeV4PlusWhite/isFirstInstall/bbqMode/bbqModeV2/blackStyle"
      "/isPlaylet Talos/1.8.7")
TIMEOUT = 12
HOST = "https://sv.baidu.com"
PAGECOUNT = 9999


def _headers():
    return {
        "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        "User-Agent": UA,
        "Cookie": "BAIDUCUID=giHCu0azv80G8SfQ0avU8gaaH8jfiv86ju2MugiR2i8-k3a35avAa1_mA",
        "Talos-Module-Version": "1.0.71.1",
        "Talos-Module-Name": "shortDrama",
    }


def _post(url, params):
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(), method="POST")
    raw = ""
    for _i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", "ignore")
            break
        except Exception:
            if _i == 2:
                raise
            time.sleep(0.4)
    try:
        return json.loads(raw)
    except Exception:
        return {}


def _vod_item(vid, title, pic, remark):
    return {
        "vod_id": str(vid or ""),
        "vod_name": str(title or ""),
        "vod_pic": str(pic or ""),
        "vod_remarks": str(remark or ""),
        "land": 0, "ratio": 0.75, "style": {"type": "rect", "ratio": 0.75},
    }


def _shelf():
    return _post(HOST + "/haokan/ui-feed/playletShelfFeed?osbranch=a0",
                 {"from": "feed"})


def _panels(data):
    panels = []
    if isinstance(data, dict):
        raw = data.get("playlet_shelf_filter_panel")
        if isinstance(raw, list):
            for p in raw:
                if not isinstance(p, dict):
                    continue
                head = str(p.get("head_title") or "")
                tags = []
                tl = p.get("tag_list")
                if isinstance(tl, list):
                    for t in tl:
                        if not isinstance(t, dict):
                            continue
                        tid = str(t.get("tag_id") or "")
                        name = str(t.get("name") or "")
                        if tid and name:
                            tags.append((tid, name))
                if tags:
                    panels.append((head, tags))
    return panels


_FALLBACK_PANELS = [
    ("受众", [("3", "男频"), ("4", "女频")]),
    ("题材", [("2013", "都市"), ("2009", "玄幻"), ("2014", "年代"),
             ("2015", "科幻"), ("2010", "历史架空"), ("2017", "武侠武打"),
             ("2011", "古代言情"), ("2008", "现代言情"), ("2018", "青春校园")]),
    ("情节", [("2019", "鉴宝"), ("2005", "异能"), ("1006", "虐恋"),
             ("2007", "闪婚"), ("2020", "种田"), ("2006", "宫斗宅斗")]),
    ("角色", [("1001", "战神"), ("2001", "神豪"), ("1002", "神医"),
             ("1003", "赘婿"), ("2002", "王妃")]),
]


_CO_OCCUR = {"zhenren": {"受众": ["3", "4"], "题材": ["2013", "2009", "2014", "2010", "2017", "2011", "2008", "2018"], "情节": ["2019", "2005", "1006", "2007", "2006"], "角色": ["1001", "2001", "1002", "1003", "2002"]}, "3": {"题材": ["2013", "2009", "2014", "2010", "2017", "2011"], "情节": ["2019", "2005"], "角色": ["1001", "2001", "1002", "1003"]}, "4": {"题材": ["2013", "2009", "2014", "2010", "2011", "2008", "2018"], "情节": ["2005", "1006", "2007", "2006"], "角色": ["1001", "2001", "1002", "2002"]}, "2013": {"受众": ["3", "4"], "题材": ["2009", "2008"], "情节": ["2005", "1006", "2007", "2006"], "角色": ["1001", "2001", "1002", "1003"]}, "2009": {"受众": ["3", "4"], "题材": ["2013", "2014", "2010", "2017", "2011", "2008"], "情节": ["2019", "2005"], "角色": ["1001", "2001", "1002", "1003"]}, "2014": {"受众": ["3", "4"], "题材": ["2009", "2017"], "情节": ["2019", "2005", "1006", "2006"], "角色": ["1001", "2001"]}, "2010": {"受众": ["3", "4"], "题材": ["2009", "2011"], "情节": ["2005", "1006", "2006"], "角色": ["1001", "2001", "1002", "1003", "2002"]}, "2017": {"受众": ["3"], "题材": ["2009", "2014"], "情节": ["2005"], "角色": ["1001"]}, "2011": {"受众": ["3", "4"], "题材": ["2009", "2010"], "情节": ["2005", "1006", "2006"], "角色": ["2001", "1002", "2002"]}, "2008": {"受众": ["4"], "题材": ["2013", "2009"], "情节": ["2005", "1006", "2007"], "角色": ["1001", "2001"]}, "2018": {"受众": ["4"], "情节": ["2005"], "角色": ["2001"]}, "2019": {"受众": ["3"], "题材": ["2009", "2014"], "情节": ["2005"]}, "2005": {"受众": ["3", "4"], "题材": ["2013", "2009", "2014", "2010", "2017", "2011", "2008", "2018"], "情节": ["2019", "1006", "2006"], "角色": ["1001", "2001", "1002", "1003", "2002"]}, "1006": {"受众": ["4"], "题材": ["2013", "2014", "2010", "2011", "2008"], "情节": ["2005", "2006"], "角色": ["2001", "2002"]}, "2007": {"受众": ["4"], "题材": ["2013", "2008"], "角色": ["2001", "1002"]}, "2006": {"受众": ["4"], "题材": ["2013", "2014", "2010", "2011"], "情节": ["2005", "1006"], "角色": ["1002", "1003", "2002"]}, "1001": {"受众": ["3", "4"], "题材": ["2013", "2009", "2014", "2010", "2017", "2008"], "情节": ["2005"], "角色": ["2001", "1002", "1003"]}, "2001": {"受众": ["3", "4"], "题材": ["2013", "2009", "2014", "2010", "2011", "2008", "2018"], "情节": ["2005", "1006", "2007"], "角色": ["1001", "1002", "1003"]}, "1002": {"受众": ["3", "4"], "题材": ["2013", "2009", "2010", "2011"], "情节": ["2005", "2007", "2006"], "角色": ["1001", "2001", "1003", "2002"]}, "1003": {"受众": ["3"], "题材": ["2013", "2009", "2010"], "情节": ["2005", "2006"], "角色": ["1001", "2001", "1002"]}, "2002": {"受众": ["4"], "题材": ["2010", "2011"], "情节": ["2005", "1006", "2006"], "角色": ["1002"]}}
_GROUP_KEYS = {"受众": "aud", "题材": "theme", "情节": "plot", "角色": "role"}
_POOL_PAGES = 8
_POOL_CACHE = {}
import threading as _threading
_POOL_LOCK = _threading.Lock()


def _home_from_panels(panels):
    """分类真人剧第一；筛选逐分类对应：每类只挂 _CO_OCCUR 里该类有片的档。"""
    def cls(tid, name):
        return {"type_id": tid, "type_name": name, "land": 0, "ratio": 0.75,
                "style": {"type": "rect", "ratio": 0.75}}
    classes = [cls("zhenren", "真人剧"), cls("1", "热播剧"),
               cls("5", "漫剧"), cls("2", "新剧")]
    name_of = {}
    for head, tags in panels:
        for tid, name in tags:
            classes.append(cls(tid, name))
            name_of[tid] = name
    filters = {}
    for c in classes:
        rows = []
        for head, tag_ids in _CO_OCCUR.get(c["type_id"], {}).items():
            values = [{"n": "全部", "v": ""}]
            for tid in tag_ids:
                if tid in name_of:
                    values.append({"n": name_of[tid], "v": tid})
            if len(values) > 1:
                rows.append({"key": _GROUP_KEYS.get(head, head),
                             "name": head, "value": values})
        if rows:
            filters[c["type_id"]] = rows
    return classes, filters


def _filter_dict(raw):
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {}


def _picked_tags(tid, filt, extend):
    """读筛选选择：aud/theme/plot/role 四行（filter 优先、extend 兜底）；
    旧版 cateId 残留选择不再覆盖分类，改作单个筛选 tag 与分类求交。"""
    picked = []
    for src in (_filter_dict(filt), _filter_dict(extend)):
        for key in ("aud", "theme", "plot", "role"):
            v = str(src.get(key) or "").strip()
            if v and v != tid and v not in picked:
                picked.append(v)
        if picked:
            break
    if not picked:
        for src in (_filter_dict(filt), _filter_dict(extend)):
            v = str(src.get("cateId") or src.get("cate_id") or "").strip()
            if v and v != tid:
                picked.append(v)
                break
    return picked


def _fetch_page(tid, pg):
    try:
        d = _post(HOST + "/haokan/ui-feed/playletTagsFeed?osbranch=a0",
                  {"tag_id": tid, "rn": "30", "pn": str(pg)})
        lst = d.get("data", {}).get("list")
        return lst if isinstance(lst, list) else []
    except Exception:
        return []


def _pool(tid):
    """tag 前 _POOL_PAGES 页池子（id->item，有序去重），10 分钟缓存；
    zhenren 池 = 男频+女频合并滤 AI。"""
    now = time.time()
    with _POOL_LOCK:
        hit = _POOL_CACHE.get(tid)
        if hit and now - hit[0] < 600:
            return hit[1]
    real = ("3", "4") if tid == "zhenren" else (tid,)
    jobs = [(t, pg) for t in real for pg in range(1, _POOL_PAGES + 1)]
    results = {}

    def work(job):
        results[job] = _fetch_page(job[0], job[1])

    threads = []
    for job in jobs:
        th = _threading.Thread(target=work, args=(job,))
        th.daemon = True
        th.start()
        threads.append(th)
    deadline = time.time() + 14
    for th in threads:
        th.join(max(0, deadline - time.time()))
    pool = {}
    for job in jobs:
        for it in results.get(job, []):
            if not isinstance(it, dict):
                continue
            if tid == "zhenren" and it.get("unhuman_playlet_for_c") == 1:
                continue
            pid = str(it.get("playlet_id") or "")
            if pid and pid not in pool:
                pool[pid] = it
    with _POOL_LOCK:
        _POOL_CACHE[tid] = (now, pool)
    return pool


def _filtered_category(tid, pg, picked):
    """分类池 ∩ 各筛选 tag 池；叠加交集为空时逐个放宽，最后回分类池，绝不空白。"""
    got = {}

    def load(t):
        got[t] = _pool(t)

    threads = []
    for t in [tid] + picked:
        th = _threading.Thread(target=load, args=(t,))
        th.daemon = True
        th.start()
        threads.append(th)
    deadline = time.time() + 14
    for th in threads:
        th.join(max(0, deadline - time.time()))
    base = got.get(tid) or {}
    pools = [got.get(t) or {} for t in picked]
    items = []
    for keep in range(len(pools), -1, -1):
        items = [it for pid, it in base.items()
                 if all(pid in pools[i] for i in range(keep))]
        if items:
            break
    total = len(items)
    pagecount = max(1, (total + 14) // 15)
    chunk = items[(pg - 1) * 15: pg * 15]
    out = []
    for it in chunk:
        v = _vod_item(it.get("playlet_id"), it.get("playlet_title"),
                      it.get("playlet_poster"), it.get("episodes_num_text") or "")
        if v["vod_id"]:
            out.append(v)
    return {"list": out, "page": pg, "pagecount": pagecount,
            "limit": 15, "total": total}


def _extract_video_url(clarity):
    if not isinstance(clarity, list) or not clarity:
        return ""
    by_key = {}
    for c in clarity:
        if isinstance(c, dict) and c.get("key") is not None:
            by_key.setdefault(str(c.get("key")), str(c.get("url") or ""))
    for k in ("1080p", "sc"):
        if by_key.get(k):
            return by_key[k]
    first = clarity[0]
    if isinstance(first, dict):
        return str(first.get("url") or "")
    return ""


class Spider(_BaseSpider):

    def init(self, extend=""):
        pass

    def localProxy(self, param):
        return [404, "text/plain", b"", {}]

    def getName(self):
        return "拜拜短剧"

    def homeContent(self, filter):
        try:
            data = _shelf().get("data", {})
            panels = _panels(data)
        except Exception:
            panels = []
        classes, filters = _home_from_panels(panels)
        if not classes:
            classes, filters = _home_from_panels(_FALLBACK_PANELS)
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            data = _shelf().get("data", {})
            banner = data.get("playlet_banner")
            out = []
            if isinstance(banner, list):
                for b in banner:
                    if not isinstance(b, dict):
                        continue
                    v = _vod_item(b.get("playlet_id"), b.get("playlet_title"),
                                  b.get("playlet_poster"),
                                  b.get("episodes_num_text") or b.get("description") or "")
                    if v["vod_id"]:
                        out.append(v)
            return {"list": out}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg) if str(pg).isdigit() else 1
        except Exception:
            pg = 1
        tid = str(tid or "")
        if not tid:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 30, "total": 0}
        picked = _picked_tags(tid, filter, extend)
        if picked:
            try:
                return _filtered_category(tid, pg, picked)
            except Exception:
                pass
        if tid == "zhenren":
            out, seen, has = [], set(), False
            for real_tid in ("3", "4"):
                try:
                    d = _post(HOST + "/haokan/ui-feed/playletTagsFeed?osbranch=a0",
                              {"tag_id": real_tid, "rn": "30", "pn": str(pg)})
                    if d.get("data", {}).get("has_more"):
                        has = True
                    for it in (d.get("data", {}).get("list") or []):
                        if not isinstance(it, dict) or it.get("unhuman_playlet_for_c") == 1:
                            continue
                        v = _vod_item(it.get("playlet_id"), it.get("playlet_title"),
                                      it.get("playlet_poster"),
                                      it.get("episodes_num_text") or "")
                        if v["vod_id"] and v["vod_id"] not in seen:
                            seen.add(v["vod_id"]); out.append(v)
                except Exception:
                    pass
            return {"list": out, "page": pg,
                    "pagecount": (pg + 1 if (out and has) else pg),
                    "limit": 30, "total": 0}
        try:
            d = _post(HOST + "/haokan/ui-feed/playletTagsFeed?osbranch=a0",
                      {"tag_id": tid, "rn": "30", "pn": str(pg)})
            lst = d.get("data", {}).get("list", [])
            out = []
            if isinstance(lst, list):
                for it in lst:
                    if not isinstance(it, dict):
                        continue
                    v = _vod_item(it.get("playlet_id"), it.get("playlet_title"),
                                  it.get("playlet_poster"),
                                  it.get("episodes_num_text") or "")
                    if v["vod_id"]:
                        out.append(v)
            has = d.get("data", {}).get("has_more")
            return {"list": out, "page": pg,
                    "pagecount": (pg + 1 if (out and has) else pg),
                    "limit": 30, "total": 0}
        except Exception:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 30, "total": 0}

    def detailContent(self, ids):
        ids = ids or []
        if not ids:
            return {"list": []}
        pid = str(ids[0])
        try:
            qs = ("enable_enter_playlet=0&seek_time=0&hotspot=0"
                  "&auto_show_hot_point_panel=0&type=playlet"
                  "&commonlist_id=%s&scene=&vid=&enable_atlas=0&mark_pn=&uk="
                  "&ctime=0&from=playlet_new&id=%s&rn=10&pn=1&direction=3"
                  % (int(time.time() * 1000), pid))
            d1 = _post(HOST + "/appui/api?osbranch=a0",
                       {"video/commonlist": qs})
            content = d1["video/commonlist"]["data"]["results"][0]["content"]
            vid = str(content.get("vid") or "")
            if not vid:
                return {"list": []}
            d2 = _post(HOST + "/haokan/ui-video/playlet/rec/detail?osbranch=a0",
                       {"vid": vid, "playlet_id": pid})
            data = d2.get("data", {})
            vid_list = data.get("vid_list")
            eps = []
            if isinstance(vid_list, list):
                for i, v in enumerate(vid_list):
                    eps.append("第%d集$%s|||%s" % (i + 1, str(v), pid))
            vod = {
                "vod_id": pid,
                "vod_name": str(data.get("playlet_title") or ""),
                "vod_pic": str(data.get("playlet_poster") or ""),
                "vod_content": str(data.get("description") or ""),
                "vod_play_from": "天扬百度",
                "land": 0, "ratio": 0.75, "style": {"type": "rect", "ratio": 0.75},
                "vod_play_url": "#".join(eps),
            }
            return {"list": [vod]}
        except Exception:
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        try:
            d = _post(HOST + "/haokan/ui-interact/playlet/search/sugs?osbranch=a0",
                      {"search_word": key})
            raw = d.get("data")
            out = []
            if isinstance(raw, list):
                for it in raw:
                    if not isinstance(it, dict):
                        continue
                    v = _vod_item(it.get("id"), it.get("title"),
                                  it.get("cover_url"), it.get("tag") or "")
                    if v["vod_id"]:
                        out.append(v)
            if not out:
                out = self._scan_search(key)
            return {"list": out, "page": 1, "pagecount": 1,
                    "limit": len(out), "total": len(out)}
        except Exception:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

    def _scan_search(self, key):
        import threading
        found = {}
        lock = threading.Lock()
        def work(tid, pg):
            try:
                d = _post(HOST + "/haokan/ui-feed/playletTagsFeed?osbranch=a0",
                          {"tag_id": tid, "rn": "30", "pn": str(pg)})
                for it in (d.get("data", {}).get("list") or []):
                    if isinstance(it, dict) and key in str(it.get("playlet_title") or ""):
                        v = _vod_item(it.get("playlet_id"), it.get("playlet_title"),
                                      it.get("playlet_poster"), it.get("episodes_num_text") or "")
                        with lock:
                            if v["vod_id"]:
                                found[v["vod_id"]] = v
            except Exception:
                pass
        ths = []
        for tid in ("1", "2", "3", "4"):
            for pg in (1, 2, 3):
                t = threading.Thread(target=work, args=(tid, pg)); t.daemon = True
                t.start(); ths.append(t)
        deadline = time.time() + 12
        for t in ths:
            t.join(max(0, deadline - time.time()))
        return list(found.values())[:50]

    def playerContent(self, flag, id, vipFlags):
        pid = id or ""
        try:
            parts = str(pid).split("|||")
            vid = parts[0]
            playlet_id = parts[1] if len(parts) > 1 else ""
            body = ("method=post&vid=%s&immersive_mode=v4_5"
                    "&tplname=feed_small_video&tag=playlet_talos&tab=detail"
                    "&external_from=&is_dp_video=0&immersive_square_type=3"
                    "&video_set_id=%s&play_screen_type=1&play_volume_type=2"
                    "&play_external_device_type=1" % (vid, playlet_id))
            d = _post(HOST + "/appui/api?osbranch=a0",
                      {"video/relate": body})
            cur = d["video/relate"]["data"]["cur_video"]
            url = _extract_video_url(cur.get("clarityUrl"))
            header = json.dumps({"User-Agent": UA}, ensure_ascii=False)
            return {"parse": 0, "playUrl": "", "url": url, "header": header}
        except Exception:
            return {"parse": 0, "playUrl": "", "url": "",
                    "header": json.dumps({"User-Agent": UA}, ensure_ascii=False)}
