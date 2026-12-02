#!/usr/bin/python
# -*- coding: utf-8 -*-
"""家常菜做法大全（cn.ecook.jiachangcai 6.8.9）→ 宝盒 py 源

数据链路（2026-11-01 全量实测，L3 联网接口级）：
  分类组 / 标签   GET  /public/getRecipeHomeData.shtml                   11 组（本源取 10 组，「热门分类」不要）
  标签下的菜谱    GET  /public/getContentsBySubClassid.shtml?id=&page=N  10 条/页，无总数，空页即到底
  菜谱详情        GET  /pub/recipe/details/{cid}                        配料 / 步骤 / 标签 / 视频 url
  热门推荐        GET  /pub/hot/recipe/recommend?size=N
  搜索            POST /pub/recipe/synthesize/search/v2                 菜谱名搜（searchType=2 + keyword），单链路
  封面            https://img.xiaochushuo.com/web/{imageid}.jpg
  视频            https://video.ecook.xiaochushuo.com/{file}.mp4

分类（二级，folder 路由，见 strategies/folder_routing.md）：
  一级分类 = 10 个组（★ 用户 2026-11-01 定：取消「源设置」伪分类与搜索类型筛选条，搜索只留一条链路）
  组页    categoryContent("g0")        → 该组标签卡（vod_tag="folder"，vod_id="tag:7136465"）
  标签页  categoryContent("tag:7136465") → 菜谱卡（★ 每张卡都是 action(browser)）

播放（★ 用户 2026-11-01 定：走 B 方案，不进壳播放器）：
  菜谱卡直接是 action(browser) 卡（照老胡包 _fm_cards 写法），点一下壳弹自己的网页容器
  打开本地服务渲染的图文页；因为从头到尾没进详情页 / 播放页，关掉网页就在分类列表上。
"""

import html as _html
import json
import threading
import time
import traceback
import urllib.parse
import urllib.request

from base.spider import Spider

try:
    import requests
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
except Exception:
    requests = None

API = "https://api.ecook.xiaochushuo.com"
IMGB = "https://img.xiaochushuo.com/web/"
UA = ("Mozilla/5.0 (Linux; Android 13; SM-S9110) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Version/4.0 Chrome/120.0.0.0 Mobile Safari/537.36")

PORT_RANGE = (8926, 8946)      # 避开老胡包 8899~8925 / 8961~8990
PAGE_SIZE = 10                 # 接口实测 10 条/页（改 size 会改变召回排序，别动）

# 10 组： (组名, 组封面 imageid, [(标签名, 标签id, 标签封面 imageid)])
GROUPS = [
    ("一日三餐", "257352113", [
        ("早餐", "7136465", "257352113"),
        ("午餐", "7136466", "257352185"),
        ("晚餐", "246877422", "260673621"),
        ("宵夜", "246877600", "260673623"),
    ]),
    ("时令美食", "257353412", [
        ("秋季时令", "257353364", "257353412"),
        ("夏季时令", "257353359", "260673739"),
        ("春季时令", "257353357", "260673771"),
        ("冬季时令", "257353370", "260673773"),
    ]),
    ("烘焙甜品", "257354320", [
        ("披萨", "257354234", "257354320"),
        ("饼干", "257354227", "257771010"),
        ("烘焙", "257354226", "260673552"),
        ("面包", "257354223", "260673855"),
        ("蛋糕", "257354222", "257354271"),
        ("甜点", "257354219", "260673859"),
    ]),
    ("主食小吃", "260673693", [
        ("点心", "257353317", "260673693"),
        ("粥品", "257353301", "257353310"),
        ("面食", "234457618", "257353247"),
        ("米食", "234457427", "260673699"),
        ("饮品", "257353329", "260673705"),
    ]),
    ("美容养生", "257354506", [
        ("补血益气", "257354397", "257354506"),
        ("健脾开胃", "257354393", "260673866"),
        ("清肺止咳", "257354387", "257354486"),
        ("温补驱寒", "257354386", "260673875"),
        ("食疗养生", "257354383", "260673617"),
        ("减脂健身", "257354379", "260673879"),
        ("经期食谱", "257354376", "260673886"),
        ("美容养颜", "257354375", "260673893"),
        ("滋阴补肾", "257354402", "260673896"),
    ]),
    ("食材", "260673781", [
        ("禽蛋", "257353507", "260673781"),
        ("奶制品", "257353502", "260673789"),
        ("鱼虾水产", "257353487", "260673793"),
        ("粗粮", "257353464", "260673797"),
        ("蔬菜", "257353457", "260673799"),
        ("肉类", "257353447", "260673811"),
        ("水果", "257353509", "260673816"),
    ]),
    ("家常菜谱", "257352844", [
        ("快手菜", "7136487", "257352844"),
        ("汤羹", "257352866", "260673629"),
        ("素食", "257352874", "260673637"),
        ("川菜", "257352920", "260673639"),
        ("粤菜", "257352988", "260673641"),
        ("下酒菜", "7136545", "260673651"),
        ("下饭菜", "7136544", "260673656"),
        ("家常菜", "7136536", "260673662"),
        ("凉菜沙拉", "257353007", "260673678"),
    ]),
    ("孕婴食谱", "260673546", [
        ("宝宝辅食", "257353790", "260673546"),
        ("通乳", "257353785", "257354167"),
        ("月子", "257353777", "260673820"),
        ("孕期", "257353775", "260673839"),
        ("备孕", "257353774", "257354157"),
        ("孕产食谱", "257353795", "260673841"),
    ]),
    ("场景", "260673903", [
        ("宴客聚会", "257354571", "260673903"),
        ("一人食", "257354574", "260673905"),
        ("二人世界", "257354575", "257354624"),
        ("便当", "257354577", "260673907"),
        ("亲子派对", "257354579", "260673923"),
        ("宿舍", "257354580", "260673933"),
        ("下午茶", "257490384", "257490388"),
    ]),
    ("奇趣发现", "260673937", [
        ("风味小吃", "257354592", "260673937"),
        ("火锅", "257354595", "260673939"),
        ("寿司", "257354597", "260673944"),
        ("煲仔饭", "257354603", "257354725"),
        ("地方特色", "257354604", "260673948"),
        ("节日美食", "257354605", "260673950"),
        ("异国风情", "257354608", "260673955"),
    ]),
]

_ST = {
    "port": 0,
    "starting": False,
    "err": "",
    "refs": [],
}


# ============================ 网络 ============================
def _hdrs():
    return {"User-Agent": UA, "Referer": API + "/"}


_SESSION = [None]


def _sess():
    """复用同一个 Session（裸 requests 多连接易被限流）。"""
    if requests is None:
        return None
    if _SESSION[0] is None:
        try:
            s = requests.Session()
            s.headers.update(_hdrs())
            _SESSION[0] = s
        except Exception:
            return None
    return _SESSION[0]


def _get_json(path, params=None, timeout=12):
    url = API + path
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    sess = _sess()
    if sess is not None:
        try:
            return sess.get(url, headers=_hdrs(), timeout=timeout, verify=True).json()
        except Exception:
            try:
                return sess.get(url, headers=_hdrs(), timeout=timeout, verify=False).json()
            except Exception:
                return {}
    try:
        req = urllib.request.Request(url, headers=_hdrs())
        raw = urllib.request.urlopen(req, timeout=timeout).read()
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return {}


def _post_json(path, body, timeout=15):
    url = API + path
    raw = json.dumps(body).encode("utf-8")
    hdrs = _hdrs()
    hdrs["Content-Type"] = "application/json; charset=utf-8"
    sess = _sess()
    if sess is not None:
        try:
            return sess.post(url, data=raw, headers=hdrs, timeout=timeout, verify=True).json()
        except Exception:
            try:
                return sess.post(url, data=raw, headers=hdrs, timeout=timeout, verify=False).json()
            except Exception:
                return {}
    try:
        req = urllib.request.Request(url, data=raw, headers=hdrs)
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace"))
    except Exception:
        return {}


# ============================ 小工具 ============================
def _img(imageid):
    i = str(imageid or "").strip()
    if not i:
        return ""
    if i.startswith("http"):
        return i
    return IMGB + i + ".jpg"


def _probe_media(url, timeout=4):
    """真拉流门禁：Range 取前 4KB，验 mp4 的 ftyp 魔数 / m3u8 的 #EXTM3U。"""
    u = str(url or "").strip()
    if not u.lower().startswith("http"):
        return ""
    data = b""
    final = u
    hdrs = {"User-Agent": UA, "Range": "bytes=0-4095"}
    sess = _sess()
    try:
        if sess is not None:
            r = sess.get(u, headers=hdrs, timeout=timeout, verify=False, stream=True)
            if r.status_code >= 400:
                return ""
            data = next(r.iter_content(4096), b"") or b""
            final = str(r.url or u)
        else:
            req = urllib.request.Request(u, headers=hdrs)
            resp = urllib.request.urlopen(req, timeout=timeout)
            data = resp.read(4096) or b""
            final = str(getattr(resp, "geturl", lambda: u)())
    except Exception:
        return ""
    if not data:
        return ""
    if b"#EXTM3U" in data[:2048]:
        return final
    if b"ftyp" in data[4:16]:
        return final
    return ""


def _num(n):
    try:
        v = int(float(n))
    except Exception:
        return ""
    if v <= 0:
        return ""
    if v >= 10000:
        return "%.1f万" % (v / 10000.0)
    return str(v)


def _clean(s):
    return " ".join(str(s or "").split()).strip()


def _remark_of(it):
    """副标题只放有效数据（时长/更新时间 > 集数 > 观看 > 收藏，最多两个）。"""
    marks = []
    if it.get("hasVideo") or it.get("videoid"):
        marks.append("视频")
    steps = str(it.get("stepCount") or "").strip()
    if steps and steps.isdigit():
        marks.append(steps + "步")
    hot = _num(it.get("viewCount") or it.get("viewNum") or 0)
    if hot:
        marks.append(hot + "浏览")
    else:
        col = _num(it.get("collectCount") or it.get("collectNum") or 0)
        if col:
            marks.append(col + "收藏")
    return " · ".join(marks[:2])


# ============================ 卡片构造 ============================
def _build(vid, name, pic="", remark="", tag=""):
    d = {"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_remarks": remark}
    if tag:
        d["vod_tag"] = tag
    return d


def _folder(vid, name, pic="", remark=""):
    """二级目录卡（点进去继续 categoryContent）。"""
    return _build(vid, name, pic, remark, "folder")


def _browser_card(url, title, name, pic="", remark=""):
    """action(browser) 卡 —— 照老胡包 _fm_cards() 的字段：
    vod_id 放 {"type":"browser","url":...,"title":...}，vod_tag 必须是 "action"。
    点一下壳直接弹自己的网页容器，不进详情页、不进播放器。"""
    return _build(json.dumps({"type": "browser", "url": url, "title": title},
                             ensure_ascii=False), name, pic, remark, "action")


def _recipe_card(it, port):
    """菜谱卡 → action(browser)。服务没起来时退化成不可点提示卡。"""
    cid = str(it.get("id") or it.get("cid") or "").strip()
    name = _clean(it.get("name") or it.get("recipeName") or "") or ("菜谱 " + cid)
    pic = _img(it.get("imageid") or it.get("cover") or "")
    remark = _remark_of(it)
    if not cid:
        return None
    if not port:
        return _build("", name, pic, "本地服务没起来，稍后重进")
    url = "http://127.0.0.1:%d/c?id=%s" % (port, urllib.parse.quote(cid))
    return _browser_card(url, name, name, pic, remark)


# ============================ 图文页渲染 ============================
_CSS = (
    "body{margin:0;padding:14px 14px 60px;background:#fff;color:#222;"
    "font:16px/1.65 -apple-system,'PingFang SC','Microsoft YaHei',sans-serif;"
    "-webkit-text-size-adjust:100%}"
    "h1{font-size:21px;line-height:1.4;margin:6px 0 8px}"
    ".meta{color:#999;font-size:13px;margin-bottom:6px}"
    ".desc{background:#faf7f2;border-radius:10px;padding:10px 12px;color:#666;"
    "font-size:14px;margin:12px 0}"
    "h2{font-size:17px;margin:24px 0 10px;border-left:4px solid #ff8a3d;"
    "padding-left:8px;line-height:1.1}"
    "table.mat{width:100%;border-collapse:collapse}"
    "table.mat td{padding:11px 2px;border-bottom:1px dashed #eee;font-size:16px;"
    "vertical-align:top}"
    "table.mat td.r{text-align:right;color:#666;white-space:nowrap;padding-left:10px}"
    ".step{margin:20px 0 26px}"
    ".step .idx{color:#888;font-size:14px;margin-bottom:8px}"
    ".step img{width:100%;border-radius:12px;display:block;background:#f3f3f3}"
    ".step p{margin:10px 0 0}"
    ".tip{background:#fff8e6;border-radius:10px;padding:10px 12px;font-size:14px;"
    "color:#8a6d3b;margin-top:10px}"
    ".foot{color:#bbb;font-size:12px;text-align:center;margin-top:26px}"
)


def _page_from_info(info):
    name = _clean(info.get("name")) or "菜谱"
    e = _html.escape
    out = []
    out.append("<!DOCTYPE html><html><head><meta charset='utf-8'>")
    out.append("<meta name='viewport' content='width=device-width,initial-scale=1,"
               "maximum-scale=3,user-scalable=yes'>")
    out.append("<title>" + e(name) + "</title><style>" + _CSS + "</style></head><body>")
    out.append("<h1>" + e(name) + "</h1>")

    meta = []
    if _clean(info.get("authorname")):
        meta.append(e(_clean(info.get("authorname"))))
    if _clean(info.get("gettime")):
        meta.append(e(_clean(info.get("gettime"))))
    tags = " / ".join([x.strip() for x in _clean(info.get("tags")).split(",") if x.strip()])
    if tags:
        meta.append(e(tags))
    if meta:
        out.append("<div class='meta'>" + " · ".join(meta) + "</div>")

    if _clean(info.get("description")):
        out.append("<div class='desc'>" + e(_clean(info.get("description"))) + "</div>")

    mat = info.get("materialList") or []
    if mat:
        out.append("<h2>用料</h2><table class='mat'>")
        for m in mat:
            nm = _clean(m.get("name"))
            ds = _clean(m.get("dosage"))
            if not nm:
                continue
            out.append("<tr><td>" + e(nm) + "</td><td class='r'>" + e(ds) + "</td></tr>")
        out.append("</table>")

    steps = info.get("stepList") or []
    if steps:
        total = len(steps)
        out.append("<h2>烹饪步骤</h2>")
        for i, st in enumerate(steps, 1):
            txt = _clean(st.get("details"))
            pic = _img(st.get("imageid"))
            out.append("<div class='step'><div class='idx'>步骤 %d/%d</div>" % (i, total))
            if pic:
                out.append("<img src='" + e(pic) + "' loading='lazy' referrerpolicy='no-referrer'>")
            if txt:
                out.append("<p>" + e(txt) + "</p>")
            out.append("</div>")

    tip_txt = []
    for t in info.get("tipList") or []:
        s = _clean(t.get("details") or t.get("content") or t.get("text") or "")
        if s:
            tip_txt.append(s)
    if tip_txt:
        out.append("<h2>小贴士</h2><div class='tip'>" + "<br>".join(e(x) for x in tip_txt) + "</div>")

    video = _clean(info.get("url"))
    if video:
        out.append("<h2>视频做法</h2>")
        out.append("<video src='" + e(video) + "' controls playsinline "
                   "style='width:100%;border-radius:12px;background:#000'></video>")

    out.append("<div class='foot'>家常菜做法大全 · 图文做法</div>")
    out.append("</body></html>")
    return "".join(out)


def _render_cook(cid):
    d = _get_json("/pub/recipe/details/" + urllib.parse.quote(str(cid)))
    info = (d or {}).get("data")
    if not isinstance(info, dict) or not info:
        note = info.strip() if isinstance(info, str) and info.strip() else \
            "菜谱没有加载出来，检查一下网络再重进。"
        return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<style>body{font:16px/1.7 -apple-system,sans-serif;padding:24px;color:#666}"
                "</style></head><body>" + _html.escape(note) + "</body></html>")
    return _page_from_info(info)


# ============================ 本地 HTTP 小服务 ============================
def _make_handler():
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        server_version = "JccCook/1.0"

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            if isinstance(body, str):
                body = body.encode("utf-8")
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except Exception:
                pass

        def do_GET(self):
            try:
                path = self.path.split("?", 1)[0]
                if path in ("/", "/c", "/cook"):
                    qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    cid = (qs.get("id") or [""])[0]
                    self._send(200, _render_cook(cid))
                    return
                if path == "/ping":
                    self._send(200, "ok", "text/plain; charset=utf-8")
                    return
                self._send(404, "not found", "text/plain; charset=utf-8")
            except Exception:
                self._send(500, "server error", "text/plain; charset=utf-8")

    return Handler


def _serve():
    try:
        handler = _make_handler()
        try:
            from http.server import ThreadingHTTPServer as _Base
        except Exception:
            from http.server import HTTPServer as _Base

        class Srv(_Base):
            allow_reuse_address = True
            daemon_threads = True

        for port in range(PORT_RANGE[0], PORT_RANGE[1]):
            try:
                srv = Srv(("127.0.0.1", port), handler)
            except Exception:
                continue
            _ST["port"] = port
            _ST["starting"] = False
            try:
                srv.serve_forever(poll_interval=0.3)
            except Exception:
                _ST["port"] = 0
            return
        _ST["err"] = "%d~%d 端口全被占用" % (PORT_RANGE[0], PORT_RANGE[1] - 1)
    except Exception:
        _ST["err"] = traceback.format_exc()[-200:]
    _ST["starting"] = False


def _boot():
    port = _ST.get("port")
    if port:
        return port
    if not _ST.get("starting"):
        _ST["starting"] = True
        _ST["err"] = ""
        t = threading.Thread(target=_serve, name="jcc-http")
        t.setDaemon(True)
        t.start()
    for _ in range(100):
        if _ST.get("port") or _ST.get("err"):
            break
        time.sleep(0.05)
    return _ST.get("port") or 0


def _info(msg):
    return {"parse": 0, "url": "", "header": {}, "msg": str(msg)}


def _noop_detail():
    """兜底占位详情（返回空 list 壳会弹「资源已失效」）。"""
    return {"code": 0, "list": [_build("__noop__", "\u00b7", "", "", "")]}


class Spider(Spider):

    def getName(self):
        return "家常菜做法大全"

    def init(self, extend=""):
        self.host = API
        return True

    # ---------------- 首页 ----------------
    def homeContent(self, filter=None):
        classes = []
        for i, g in enumerate(GROUPS):
            classes.append({"type_id": "g%d" % i, "type_name": g[0]})
        return {"class": classes, "list": self._hot()}

    def homeVideoContent(self):
        lst = self._hot()
        return {"list": lst, "page": 1, "pagecount": 1, "limit": len(lst), "total": len(lst)}

    def _hot(self):
        port = _boot()
        d = _get_json("/pub/hot/recipe/recommend", {"size": 12})
        out = []
        for it in (d or {}).get("data") or []:
            card = _recipe_card(it, port)
            if card:
                out.append(card)
        return out

    # ---------------- 分类（二级 folder 路由） ----------------
    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or "").strip()
        if tid.startswith("tag:"):
            return self._tag_page(tid[4:], pg)
        return self._group_page(tid)

    @staticmethod
    def _one_page(videos):
        return {"list": videos, "page": 1, "pagecount": 1,
                "limit": len(videos), "total": len(videos)}

    def _group_page(self, tid):
        """一级：返回该组的标签卡（folder，点进去才是菜谱列表）。"""
        idx = 0
        if tid.startswith("g") and tid[1:].isdigit():
            idx = int(tid[1:])
        if idx < 0 or idx >= len(GROUPS):
            idx = 0
        gname, _gimg, tags = GROUPS[idx]
        out = []
        for name, tagid, img in tags:
            out.append(_folder("tag:" + tagid, name, _img(img), gname))
        return self._one_page(out)

    def _tag_page(self, tagid, pg):
        """二级：某标签下的菜谱 —— 每张卡都是 action(browser)，点了直接出图文页。"""
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        tagid = str(tagid or "").strip()
        if not tagid:
            return {"list": [], "page": page, "pagecount": page,
                    "limit": PAGE_SIZE, "total": 0}

        port = _boot()
        d = _get_json("/public/getContentsBySubClassid.shtml", {"id": tagid, "page": page})
        lst = (d or {}).get("list") or []
        videos = []
        for it in lst:
            card = _recipe_card(it, port)
            if card:
                videos.append(card)
        n = len(lst)
        return {
            "list": videos,
            "page": page,
            "pagecount": page + 1 if n >= PAGE_SIZE else page,
            "limit": n or PAGE_SIZE,
            "total": n,
        }

    # ---------------- 详情（★ 卡片都是 action，正常不会走到这里） ----------------
    def detailContent(self, ids):
        cid = ""
        if isinstance(ids, (list, tuple)) and ids:
            cid = str(ids[0])
        else:
            cid = str(ids or "")
        cid = cid.strip()

        # 收藏 / 历史点进来：id 是 action JSON 串，或 cook: 前缀
        if cid.startswith("{"):
            return _noop_detail()
        if cid.startswith("cook:"):
            cid = cid[5:]
        if not cid or not cid.isdigit():
            return _noop_detail()

        # 兜底：万一有入口进了详情页，给文字版做法 + 一个「打开图文」按钮
        d = _get_json("/pub/recipe/details/" + urllib.parse.quote(cid))
        info = (d or {}).get("data")
        if not isinstance(info, dict) or not info:
            return {"list": [_build(cid, "加载失败", "", "", "")]}
        name = _clean(info.get("name")) or ("菜谱 " + cid)
        return {"list": [{
            "vod_id": cid,
            "vod_name": name,
            "vod_pic": _img(info.get("imageid")),
            "vod_remarks": "",
            "vod_content": self._text_of(info),
            "vod_play_from": "做法",
            "vod_play_url": "打开图文$cook:" + cid,
        }]}

    @staticmethod
    def _text_of(info):
        lines = []
        tags = " / ".join([x.strip() for x in _clean(info.get("tags")).split(",") if x.strip()])
        if tags:
            lines.append("标签：" + tags)
        if _clean(info.get("description")):
            lines.append("简介：" + _clean(info.get("description")))
        mats = info.get("materialList") or []
        if mats:
            lines += ["", "【用料】"]
            for m in mats:
                nm = _clean(m.get("name"))
                ds = _clean(m.get("dosage"))
                if nm:
                    lines.append("· " + nm + (("  " + ds) if ds else ""))
        steps = info.get("stepList") or []
        if steps:
            lines += ["", "【做法】"]
            for i, st in enumerate(steps, 1):
                txt = _clean(st.get("details"))
                if txt:
                    lines.append("%d. %s" % (i, txt))
        tips = []
        for t in info.get("tipList") or []:
            s = _clean(t.get("details") or t.get("content") or t.get("text") or "")
            if s:
                tips.append(s)
        if tips:
            lines += ["", "【小贴士】"] + tips
        return "\n".join(lines)

    # ---------------- 搜索（单链路：菜谱名搜索，用户 2026-11-01 定） ----------------
    def searchContent(self, key, quick=False, pg=1):
        if isinstance(quick, (int, str)) and not isinstance(quick, bool):
            try:
                int(str(quick))
                pg = quick
            except Exception:
                pass
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page < 1:
            page = 1

        kw = str(key or "").strip()
        if "%" in kw:
            dec = urllib.parse.unquote(kw)
            if dec and dec != kw:
                kw = dec
        kw = " ".join(kw.split())
        if not kw:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

        port = _boot()
        videos = self._do_search(kw, page, port)
        if not videos and page == 1 and " " in kw:
            head = kw.split(" ")[0]
            if head:
                videos = self._do_search(head, 1, port)

        pagecount = page + 1 if len(videos) >= PAGE_SIZE else page
        return {
            "list": videos,
            "page": page,
            "pagecount": max(1, pagecount),
            "limit": len(videos) or PAGE_SIZE,
            "total": len(videos),
        }

    def _do_search(self, kw, page, port):
        body = {
            "page": page,
            "size": PAGE_SIZE,
            "keyword": kw,
            "searchType": "2",
            "cookingWay": None,
            "orderType": None,
        }
        d = _post_json("/pub/recipe/synthesize/search/v2", body)
        data = (d or {}).get("data") or {}
        out = []
        for it in (data.get("recipeResultList2") or []):
            card = _recipe_card(it, port)
            if card:
                out.append(card)
        return out

    # ---------------- 播放（★ 主路径不走这里；只留 cook: 兜底） ----------------
    def playerContent(self, flag, id, vipFlags=None):
        s = str(id or "").strip()
        if s.startswith("cook:"):
            cid = s[5:]
            port = _boot()
            if not port:
                return _info("本地图文服务没起来：%s" % (_ST.get("err") or "端口被占用"))
            return _info("请从列表直接点菜谱卡打开图文（http://127.0.0.1:%d/c?id=%s）" % (port, cid))
        if s.startswith("http"):
            return {"parse": 0, "jx": 0, "url": s, "header": {"User-Agent": UA}}
        return _info("这个条目不能播放")