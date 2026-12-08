# 好看短剧 — TVBox Python 源（由潇洒 jar 内 com/github/catvod/spider/ShortHaokan 改写）
# 站点：https://sv.baidu.com（唯一 host），全部接口 POST form 表单。
# 无签名、无加密、无登录：请求头照搬 jar 内静态方法 a()（haokan 7.80.0.18 UA、
# Content-Type、写死的 BAIDUCUID 设备号、Talos-Module-Version/Name），直接请求。
# 接口（smali 逐段抠出，2026-12-08 沙箱 live 验通）：
#   homeContent    POST /haokan/ui-feed/playletShelfFeed?osbranch=a0  {from: feed}
#                  data.playlet_shelf_filter_panel[].tag_list[] -> 分类（tag_id/name）
#   categoryContent POST /haokan/ui-feed/playletTagsFeed?osbranch=a0 {tag_id, rn: 9, pn}
#                  data.list[] -> playlet_id / playlet_title / playlet_poster / episodes_num_text
#   detailContent  ① POST /appui/api?osbranch=a0 {video/commonlist: 查询串}
#                     -> video/commonlist.data.results[0].content.vid
#                  ② POST /haokan/ui-video/playlet/rec/detail?osbranch=a0 {vid, playlet_id}
#                     -> data.playlet_title / playlet_poster / description / vid_list[]
#                  选集串：第N集$vid|||playlet_id，# 连接，播放源名“短剧”
#   searchContent  POST /haokan/ui-interact/playlet/search/sugs?osbranch=a0 {search_word}
#                  data[] -> id / title / cover_url / tag（Java 原版只回一页，页码忽略）
#   playerContent  POST /appui/api?osbranch=a0 {video/relate: 查询串}
#                  -> video/relate.data.cur_video.clarityUrl[]
#                  取链优先级：key=1080p > key=sc > 首条（Java extractVideoUrl 原样）
# Java 原版没有 homeVideoContent：本源用首页 playlet_banner（10 条轮播推荐）当推荐。
# 播放地址是 bdstatic 直链 mp4，parse:0 交壳直播，header 只带 UA（json 字符串）。
# Python 3.8 兼容写法（OK 壳 Chaquopy 3.8），只用标准库。

import json
import time
import urllib.parse
import urllib.request
from base.spider import Spider

UA = ("Mozilla/5.0 (Linux; Android 11; M2012K10C Build/RP1A.200720.011; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/87.0.4280.141 "
      "Mobile Safari/537.36 haokan/7.80.0.18 (Baidu; P1 11)/imoaiX_03_11_C01K2102M"
      "/1043677m/5ACDB023CFB9D64743B08E51953F7C76%7CVSAJ32AVA/1/7.80.0.18/780001/1"
      "/immersiveMode/modeV4PlusWhite/isFirstInstall/bbqMode/bbqModeV2/blackStyle"
      "/isPlaylet Talos/1.8.7")
TIMEOUT = 20
HOST = "https://sv.baidu.com"
# Java 原版 categoryContent 的 pagecount 写法：ceil(2147483647 / 9)
PAGECOUNT = (2147483647 + 8) // 9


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
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read().decode("utf-8", "ignore")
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
    }


def _shelf():
    return _post(HOST + "/haokan/ui-feed/playletShelfFeed?osbranch=a0",
                 {"from": "feed"})


def _panels(data):
    # data.playlet_shelf_filter_panel: [{head_title, tag_list: [{tag_id, name}]}]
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


# homeContent 兜底分类（服务端动态、个数会变；联网失败或服务端没给分类时用这 22 个）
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


def _home_from_panels(panels):
    """按 (分组名, [(tid, name), ...]) 生成分类列表与筛选行（筛选显示名带分组前缀）。"""
    classes = []
    filter_values = [{"n": "全部", "v": ""}]
    for head, tags in panels:
        for tid, name in tags:
            classes.append({"type_id": tid, "type_name": name})
            # 筛选显示名带分组前缀（题材·都市），值就是 tag_id，
            # 选后经 cateId 覆盖当前分类（Java 原版 categoryContent 的机制）。
            disp = (head + "·" + name) if head else name
            filter_values.append({"n": disp, "v": tid})
    filters = {}
    if classes:
        row = [{"key": "cateId", "name": "类型", "value": filter_values}]
        for c in classes:
            filters[c["type_id"]] = row
    return classes, filters


def _filter_value(raw):
    # 防御式取值：filter/extend 可能是 dict，也可能是 JSON 字符串；
    # 值也可能是显示名而不是接口值，都归一化；任何问题都回落 ""（= 不覆盖分类）。
    if raw is None:
        return ""
    if isinstance(raw, dict):
        for k in ("cateId", "cate_id", "tag_id"):
            if k in raw:
                raw = raw.get(k)
                break
        else:
            return ""
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return ""
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                return _filter_value(obj)
        except Exception:
            pass
        return s
    try:
        return str(raw)
    except Exception:
        return ""


def _pick_cate_id(tid, filt, extend):
    # Java 原版只从 extend 读 cateId 覆盖 tid；py 壳有的把筛选值放 filter 里，
    # 两边都认，filter 优先，extend 兜底；空值/脏值一律回落分类 tid。
    for src in (filt, extend):
        v = _filter_value(src)
        if v:
            return v
    return tid


def _extract_video_url(clarity):
    # Java extractVideoUrl 原样：1080p > sc > 首条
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


class Spider(Spider):

    def init(self, extend=""):
        pass

    def getName(self):
        return "好看短剧"

    def homeContent(self, filter):
        try:
            data = _shelf().get("data", {})
            panels = _panels(data)
        except Exception:
            panels = []
        # 联网失败或服务端没给分类时，用硬编码的 22 个兜底；联网成功时仍以服务端为准
        classes, filters = _home_from_panels(panels)
        if not classes:
            classes, filters = _home_from_panels(_FALLBACK_PANELS)
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        # Java 原版没有 homeVideoContent；首页 playlet_banner 是 10 条轮播推荐，
        # 直接当推荐列表（与 homeContent 同一次接口，不多发请求）。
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
        tid = _pick_cate_id(str(tid or ""), filter, extend)
        if not tid:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 9, "total": 0}
        try:
            d = _post(HOST + "/haokan/ui-feed/playletTagsFeed?osbranch=a0",
                      {"tag_id": tid, "rn": "9", "pn": str(pg)})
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
            return {"list": out, "page": pg, "pagecount": PAGECOUNT,
                    "limit": 9, "total": 0}
        except Exception:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 9, "total": 0}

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
                "vod_play_from": "短剧",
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
            # Java 原版只回一页，页码忽略；sugs 接口回 data[]，空时 data 为 []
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
            return {"list": out, "page": 1, "pagecount": 1,
                    "limit": len(out), "total": len(out)}
        except Exception:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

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
