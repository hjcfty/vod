# -*- coding: utf-8 -*-
"""
目标站: 懂片帝AI (dongpian17.com)
模板: 影视聚合搜索 / 签名 JSON API
站点类型: 综合影视 (电影/电视剧/动漫/综艺/短剧/纪录片)
核心逻辑: 调用 HMAC-SHA256 签名 JSON API, 只输出官方线路, 播放时二次解析拿 CDN 直链
分类体系 (实测 2026-09):
  - 一级分类 (kind): movie 电影 / series 电视剧 / anime 动漫 /
                     variety 综艺 / short_drama 短剧 / documentary 纪录片
  - 二级筛选 (全部实测生效):
      sort  排序: trending 热门 / newest 最新
      genre 类型: 动作/喜剧/爱情/科幻/悬疑/惊悚/恐怖/剧情/犯罪/冒险/
                  奇幻/战争/古装/武侠/家庭/动画/纪录/传记/历史/音乐/
                  歌舞/短片/灾难/西部/运动/同性/励志/青春
      area  地区: 中国大陆/中国香港/中国台湾/美国/韩国/日本/英国/法国/泰国/印度
      year  年份: 2027-2015
线路机制 (2026-10-16 改版, 联网实测):
  - 详情: GET /v1/playback/resolve/{episode_token} 返回该集全部线路 (line_options)
    * 只保留官方线路 (url_kind == "resolve_ticket", url 形如 "resolve://av_xxx")
      实测一部剧 33 条线路 = 8 条官方 + 25 条普通聚合资源; 普通线路不再输出
    * 线路名取自站点真实 label (1080P-官方S / 1080P-官方V / 1080P-官方Z /
      高清-官方B / 1080P-官方R / 海外-官方C / 4K海外-官方C / 腾讯视频)
  - 播放: 对该集 token 重新 resolve, 定位所选线路的 ticket, 再
      POST /v1/playback/resolve-line  body {"ticket": <ticket>}
    返回 line.url = CDN 直链 (实测: 6 条给出 mp4/hls 直链, 拉前 4KB 验得
    ftyp / #EXTM3U; 直链带 x-expires/x-signature 时效参数, 故不做永久缓存)
  - ★ 登录态 (2026-10-16 实测的关键一环): 站点的「电影官方线路」解析时返回
      401 {"code":"playback_user_session_required","state":"login_required","message":"该内容需要登录后播放"}
    (剧集官方线路不需要)。解法不是真账号, 而是匿名会话:
      POST /v1/users/anonymous  body {"anonymous_id": <32 hex>} → 种下 ai_movie_session cookie
    实测对比: 无会话 → 401; 携匿名会话 → 同一条线路 201 且直链可播 (206 + ftyp)。
    本源因此内置「会话自愈」: 请求遇 401/login_required 时自动建会话并重试一次。
  - 签名: 所有 /v1 接口强制校验 (缺失→"Missing request signature", 错误→"Invalid request signature"),
    签名串 = "{METHOD}\n{path}?{query}\n{ts}\n{nonce}" (换行分隔, 必须含 query), HMAC-SHA256→hex
  - 密钥动态跟随: 密钥是**明文内嵌在前端 bundle** 的 64 位 hex 常量 (movie-card-runtime-*.js),
    站点换构建时密钥与文件名一起变 (实测同后端另一马甲 kanju3.ai 就是另一把);
    签名被拒时本源自动抓当前 bundle 重新提取密钥并重试, 拿不到则回落内置密钥 (DYNAMIC_SECRET 可关)
  - 播放: 所选线路解析失败时按权重依次试其它官方线路 (单条线路不可用时自动换)
  - 全程 parse=0 直链, 不做嗅探兜底; 全部线路都取不到时返回空地址并打日志
  - 访问域名: 唯一硬编码是永久站 dongpian.ai; 运行时向 /v1/sites/home-address 取站点
    分配的"专属回家地址"(如 dongpian3.com), 取不到/未启用则回落永久站 (见 DYNAMIC_SITE)
分页策略:
  - 分类接口返回真实 pagination.total, 直接计算 pagecount, 不做伪分页
  - 搜索默认「精确模式」(total 真实、首条最相关、一页到底); 可切「宽泛模式」(见 SEARCH_MODE)
速度优化:
  - 详情优先请求 /v1/catalog/{id} (自带剧集列表, 少一次请求), 剧集超量时才补拉 /episodes
  - 详情/剧集/线路解析结果按 TTL 缓存, 避免重复请求
  - 播放时才解析所选线路 (懒解析), 避免时效直链提前过期
  - 剧集一次拉全 (limit=1000), 分页无需逐页请求
支持: 首页, 一/二级分类, 搜索, 详情, 播放 (六接口齐全)
"""
import sys
import json
import time
import hmac
import hashlib
import os
import re
import uuid
import urllib.parse

sys.path.append('..')
from base.spider import Spider

try:
    import requests
    requests.packages.urllib3.disable_warnings()
except Exception:
    requests = None

# 兜底开关: 某部作品「一条官方线路都没有」时, 是否回落到普通聚合线路 (播放仍是直链 parse=0)
#   True  = 有官方只给官方; 没有官方才给普通线路 (避免整部剧没有播放源)
#   False = 严格模式, 没有官方线路就留空
FALLBACK_NORMAL_LINE = True

# ---------------------------------------------------------------------------
# 密钥动态跟随 (2026-10-16, 抗「站点换构建」失效)
#   站点的 API 签名密钥是**明文内嵌在前端 bundle** 里的 64 位 hex 常量
#   (实测 movie-card-runtime-*.js 里 Jo="8b9a908a…"; 同后端另一马甲 kanju3.ai 是
#    另一个构建、另一个密钥 ci="557d0e4a…") ⇒ 站点换构建时, 密钥与文件名 hash 一起变,
#   硬编码密钥的源会全站 401 (Invalid request signature)。
#   对策: 签名被拒时自动抓一次当前前端 bundle, 重新提取密钥并重试;
#   拿不到就继续用内置密钥 (回落), 不影响原有行为。
#   True 开启 / False 关闭 (只信内置密钥)
# ---------------------------------------------------------------------------
DYNAMIC_SECRET = True
# 内置密钥 (从前端 JS 提取, 作为基线与兜底)
DEFAULT_API_SECRET = "8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666"
# bundle 里的密钥形态: 引号包起来的 64 位小写 hex
SECRET_PATTERN = re.compile(r"""["']([0-9a-f]{64})["']""")
# 用候选密钥验证时打的探针接口 (必须签名, 200 即密钥有效)
SECRET_PROBE_PATH = "/v1/browse/catalog?kind=movie&page=1&limit=1"
# 动态刷新时最多下载几个 bundle (控制开销)
SECRET_MAX_BUNDLES = 4

# ---------------------------------------------------------------------------
# 访问域名自动获取 (阉割版: 只做运行时获取, 不写回源码、不做域名池)
#   永久站 dongpian.ai 硬编码为唯一入口; 站点会为访客分配"专属回家地址"
#   (实测接口: GET /v1/sites/home-address?host=<当前域> + 头
#    x-ai-movie-home-address-id: <访客UUID>, 返回 {"domain":"dongpian3.com",
#    "valid_from":..., "valid_until":...}, 无需签名/无需登录)。
#   实测: 分配域与永久站是同一构建 (movie-card-runtime-DSGpZH3f)、同一把签名密钥,
#   catalog/feed/users-anonymous 全部一致 ⇒ 可直接当 API 主机。
#   策略: 首次 API 调用前解析一次(惰性, 不阻塞 homeContent), 进程内缓存;
#        解析失败/未启用/域名不合法 ⇒ 回落永久站本身 (它同样能跑全部接口)。
#   True 开启 / False 只用永久站
# ---------------------------------------------------------------------------
DYNAMIC_SITE = True
# 唯一硬编码入口 (永久站)
PERMANENT_SITE = "https://dongpian.ai"
# 分配接口 (host 取永久站的 host)
HOME_ADDRESS_PATH = "/v1/sites/home-address?host=dongpian.ai"
# 域名缓存时长 (秒); 分配本身按周轮换 (valid_from/valid_until), 30 分钟重新确认一次
SITE_CACHE_TTL = 1800
# 域名合法性 (只接受这种形态, 防止被注入奇怪值)
SITE_HOST_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,60}\.[a-z]{2,10}$")

# 搜索模式 (实测 2026-10-16):
#   "exact" 精确匹配 —— total 真实(如 16/11)、首条最相关、一页到底;
#   "fuzzy" 宽泛匹配(query_mode=fast_v3 + search_fields=all) —— 召回更多(含同名衍生),
#           但 total 恒为上限值 200(不可信)、第 2 页起相关性明显下降
SEARCH_MODE = "exact"


class Spider(Spider):
    def init(self, extend=""):
        self.site_url = PERMANENT_SITE
        # 访问域名: 首次 API 调用前惰性解析站点分配的"专属回家地址" (见 DYNAMIC_SITE)
        self._site_ready = False
        self._site_ts = 0.0
        self._site_host = ""
        self._visitor_id = str(uuid.uuid4())
        # API 签名密钥 (内置基线; 失效时由 _refresh_secret() 从前端 bundle 动态跟随)
        self.api_secret = DEFAULT_API_SECRET
        self._secret_refreshing = False
        self.headers = {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/120.0.0.0 Safari/537.36'
            ),
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': self.site_url + "/",
            'Origin': self.site_url,
        }
        self.default_pic = "https://pic.rmb.bdstatic.com/bjh/user/default.png"
        # 一级分类映射: content_kind -> 中文名 (全部经接口实测有效)
        self.categories = {
            "movie": "电影",
            "series": "电视剧",
            "anime": "动漫",
            "variety": "综艺",
            "short_drama": "短剧",
            "documentary": "纪录片",
        }
        # 二级筛选选项 (均已实测, 站点按中文自由文本过滤)
        self.sort_options = [
            ("热门", "trending"),
            ("最新", "newest"),
            ("年份", "year_desc"),
        ]
        self.genre_options = [
            ("全部", ""), ("动作", "动作"), ("喜剧", "喜剧"), ("爱情", "爱情"),
            ("科幻", "科幻"), ("悬疑", "悬疑"), ("惊悚", "惊悚"), ("恐怖", "恐怖"),
            ("剧情", "剧情"), ("犯罪", "犯罪"), ("冒险", "冒险"), ("奇幻", "奇幻"),
            ("战争", "战争"), ("古装", "古装"), ("武侠", "武侠"), ("家庭", "家庭"),
            ("动画", "动画"), ("纪录", "纪录"), ("传记", "传记"), ("历史", "历史"),
            ("音乐", "音乐"), ("歌舞", "歌舞"), ("短片", "短片"), ("灾难", "灾难"),
            ("西部", "西部"), ("运动", "运动"), ("同性", "同性"), ("励志", "励志"),
            ("青春", "青春"),
        ]
        self.area_options = [
            ("全部", ""), ("中国大陆", "中国大陆"), ("中国香港", "中国香港"),
            ("中国台湾", "中国台湾"), ("美国", "美国"), ("韩国", "韩国"),
            ("日本", "日本"), ("英国", "英国"), ("法国", "法国"),
            ("泰国", "泰国"), ("印度", "印度"),
        ]
        self.year_options = [("全部", "")] + [(str(y), str(y)) for y in range(2027, 2014, -1)]

        # 缓存: 详情/剧集/线路解析 (TTL 秒), 避免重复请求
        self._cache = {}
        self._cache_ttl_detail = 600
        # 线路 ticket 为时效凭证, 缓存取短 TTL (播放路径不使用缓存)
        self._cache_ttl_resolve = 120

        self._sess = None
        # 匿名会话状态: 电影官方线路需要登录态, 由 _ensure_session() 惰性建立
        self._session_ready = False

        # 一级分类 + 二级筛选的静态结构 (纯本地构建, 不请求网络):
        # init 最先可用, homeContent 直接返回, 保证任何壳端加载分类瞬时成功,
        # 不受 feed/home 慢接口(实测偶发超时10s+)影响而整源空白。
        self._class_list = [
            {"type_id": kind, "type_name": name}
            for kind, name in self.categories.items()
        ]
        self._filters_map = {
            kind: [
                {
                    "key": "sort",
                    "name": "排序",
                    "value": [{"n": n, "v": v} for n, v in self.sort_options],
                },
                {
                    "key": "genre",
                    "name": "类型",
                    "value": [{"n": n, "v": v} for n, v in self.genre_options],
                },
                {
                    "key": "area",
                    "name": "地区",
                    "value": [{"n": n, "v": v} for n, v in self.area_options],
                },
                {
                    "key": "year",
                    "name": "年份",
                    "value": [{"n": n, "v": v} for n, v in self.year_options],
                },
            ]
            for kind in self.categories
        }

    def getName(self):
        return "懂片帝AI"

    # ========== 基础请求 ==========

    def _headers(self):
        """当前主机的请求头

        ⚠ Referer/Origin 必须与「实际请求的域名」一致 —— 实测站点的 POST 会校验来源,
        带会话时若 Origin 与目标域不符, 会返回 403 {"message":"Untrusted user request origin."};
        因此这里按 self.site_url 动态生成, 不能用 init 时的静态值。
        """
        headers = dict(self.headers)
        headers['Referer'] = self.site_url + "/"
        headers['Origin'] = self.site_url
        return headers

    def _sign_headers(self, method, path_with_search, secret=None):
        """生成 API 签名请求头

        签名串格式: {METHOD}\n{pathname}{search}\n{timestamp}\n{nonce}
        算法: HMAC-SHA256(密钥, 签名串) -> hex
        (实测钉死: 必须含 query; 分隔符是换行 —— 前端 JS 字面写的是空格, 照抄反而 401)
        secret: 可选, 用于验证候选密钥; 默认用当前密钥
        """
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        msg = "{0}\n{1}\n{2}\n{3}".format(method, path_with_search, ts, nonce)
        sig = hmac.new((secret or self.api_secret).encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
        headers = self._headers()
        headers.update({
            'x-ai-movie-timestamp': ts,
            'x-ai-movie-nonce': nonce,
            'x-ai-movie-signature': sig,
        })
        return headers

    def _ensure_site(self):
        """确保有一个可用的 API 主机: 优先站点分配的"专属回家地址", 失败回落永久站

        实测契约(无需签名/无需登录): GET /v1/sites/home-address?host=<当前域>
        头 x-ai-movie-home-address-id: <访客 UUID> → {"domain":"dongpian3.com", …}
        解析结果进程内缓存 SITE_CACHE_TTL 秒; 任何异常都不影响主流程(继续用现有主机)。
        """
        if not DYNAMIC_SITE or requests is None:
            return self.site_url
        now = time.time()
        if self._site_ready and (now - self._site_ts) < SITE_CACHE_TTL:
            return self.site_url
        self._site_ready = True
        self._site_ts = now
        try:
            headers = self._headers()
            headers['x-ai-movie-home-address-id'] = self._visitor_id
            resp = self._session().get(PERMANENT_SITE + HOME_ADDRESS_PATH, headers=headers,
                                       timeout=10, verify=False)
            data = resp.json() if resp.status_code in (200, 201) else None
        except Exception:
            data = None
        if isinstance(data, dict) and data.get("enabled") and data.get("domain"):
            host = str(data.get("domain")).strip().lower()
            if SITE_HOST_PATTERN.match(host) and host != self._site_host:
                candidate = "https://" + host
                if self._site_probe(candidate):
                    self._site_host = host
                    self.site_url = candidate
                    print("[懂片帝] 访问域名已分配: {0}".format(host))
                else:
                    print("[懂片帝] 分配域不可用, 保留当前主机: {0}".format(host))
        return self.site_url

    def _site_probe(self, base):
        """用一次「必须签名」的最低成本请求验证候选主机是否可用

        通过才切换过去; 不通过就继续用当前主机(一般是永久站), 避免落到坏节点上。
        """
        try:
            headers = self._sign_headers("GET", SECRET_PROBE_PATH)
            resp = self._session().get(base + SECRET_PROBE_PATH, headers=headers,
                                       timeout=10, verify=False)
            return resp.status_code in (200, 201)
        except Exception:
            return False

    def _session(self):
        """惰性创建请求会话 (GET/POST 共用, 自动保持 cookie)

        只放与域名无关的基头; Referer/Origin 一律由 _headers() 按当前主机动态给出
        (写死会在切换域名后被判「Untrusted user request origin」)
        """
        if self._sess is None:
            s = requests.Session()
            s.headers.update({k: v for k, v in self.headers.items()
                              if k not in ('Referer', 'Origin')})
            self._sess = s
        return self._sess

    def _ensure_session(self, force=False):
        """建立/复用匿名会话 (解锁「电影官方线路」的登录态要求)

        站点对电影类官方线路返回 401 login_required, 匿名会话即可解锁 (无需真账号);
        剧集线路不依赖会话, 带上无副作用。cookie 由 requests.Session 自动保持。
        """
        if requests is None:
            return False
        if self._session_ready and not force:
            return True
        if force and self._sess is not None:
            try:
                self._sess.cookies.clear()
            except Exception:
                pass
            self._session_ready = False
        try:
            sess = self._session()
            path = "/v1/users/anonymous"
            headers = self._sign_headers("POST", path)
            headers['Content-Type'] = 'application/json'
            body = json.dumps({"anonymous_id": os.urandom(16).hex()}).encode('utf-8')
            resp = sess.post(self.site_url + path, headers=headers, data=body, timeout=20, verify=False)
            if resp.status_code in (200, 201):
                self._session_ready = True
                return True
            print("[懂片帝] 匿名会话建立失败: {0}".format(resp.status_code))
        except Exception as e:
            print("[懂片帝] 匿名会话异常: {0}".format(e))
        self._session_ready = False
        return False

    @staticmethod
    def _needs_session(resp):
        """判断响应是否表示「需要登录态」"""
        try:
            text = resp.text or ""
        except Exception:
            return False
        return ("login_required" in text) or ("playback_user_session_required" in text)

    @staticmethod
    def _needs_secret_refresh(resp):
        """判断响应是否表示「签名不被接受」(多见于站点换构建换了密钥)"""
        try:
            text = resp.text or ""
        except Exception:
            return False
        return ("invalid_request_signature" in text) or ("Invalid request signature" in text)

    # ========== 密钥动态跟随 ==========

    def _fetch_text(self, url, timeout=15):
        """下载文本 (首页 / 前端 bundle), 失败返回空串"""
        if requests is None:
            return ""
        try:
            resp = self._session().get(url, timeout=timeout, verify=False)
            if resp.status_code == 200:
                return resp.text or ""
        except Exception:
            pass
        return ""

    @staticmethod
    def _extract_secret_candidates(text, limit=8):
        """从 bundle 文本里提取 64 位 hex 密钥候选 (去重保序)"""
        out = []
        for m in SECRET_PATTERN.finditer(text or ""):
            value = m.group(1)
            if value not in out:
                out.append(value)
            if len(out) >= limit:
                break
        return out

    def _secret_works(self, secret):
        """用候选密钥签一次「必须签名」的接口, 200 即该密钥有效"""
        if requests is None or not secret:
            return False
        try:
            headers = self._sign_headers("GET", SECRET_PROBE_PATH, secret=secret)
            resp = self._session().get(self.site_url + SECRET_PROBE_PATH, headers=headers,
                                       timeout=15, verify=False)
            return resp.status_code in (200, 201)
        except Exception:
            return False

    def _refresh_secret(self):
        """签名被拒时: 抓当前前端 bundle, 重新提取密钥并采纳

        流程: 首页 HTML → 取 .js 列表 (签名所在的 movie-card-runtime-* 优先, 最多下 4 个)
              → 正则提 64 位 hex 候选 → 逐个用探针接口验证 → 采纳第一个可用的
        成功返回 True 并更新 self.api_secret; 失败/拿不到一律回落内置密钥 (原行为不变)。
        同一次请求链只跑一遍 (由 self._secret_refreshing 兜住)。
        """
        if not DYNAMIC_SECRET or requests is None or self._secret_refreshing:
            return False
        self._secret_refreshing = True
        try:
            html = self._fetch_text(self.site_url + "/")
            if not html:
                print("[懂片帝] 动态密钥: 首页拉取失败, 回落内置密钥")
                return False
            js_urls = re.findall(r'(?:src|href)="([^"]+\.js)"', html)
            js_urls.sort(key=lambda u: 0 if "movie-card-runtime" in u else 1)
            tried = 0
            for u in js_urls:
                if tried >= SECRET_MAX_BUNDLES:
                    break
                tried += 1
                full = u if u.startswith("http") else self.site_url + u
                text = self._fetch_text(full)
                if not text:
                    continue
                for cand in self._extract_secret_candidates(text):
                    if cand == self.api_secret:
                        continue
                    if self._secret_works(cand):
                        self.api_secret = cand
                        print("[懂片帝] 动态密钥刷新成功 (来源 {0})".format(u.split("/")[-1]))
                        return True
            print("[懂片帝] 动态密钥刷新失败, 回落内置密钥")
            return False
        except Exception as e:
            print("[懂片帝] 动态密钥异常: {0}".format(e))
            return False
        finally:
            self._secret_refreshing = False

    def _http(self, method, path, json_body=None, allow_session_retry=True, allow_secret_retry=True):
        """带签名的一次请求; 返回解析后的 JSON, 失败返回 None

        401 时按响应内容自愈一次:
          - login_required            → 建立匿名会话后重试 (电影官方线路路径)
          - invalid_request_signature  → 动态跟随前端密钥后重试 (站点换构建路径)
        """
        if requests is None:
            return None
        self._ensure_site()
        url = self.site_url + path
        try:
            headers = self._sign_headers(method, path)
            sess = self._session()
            if json_body is not None:
                headers['Content-Type'] = 'application/json'
                resp = sess.request(
                    method, url, headers=headers,
                    data=json.dumps(json_body, ensure_ascii=False).encode('utf-8'),
                    timeout=20, verify=False,
                )
            else:
                resp = sess.request(method, url, headers=headers, timeout=20, verify=False)
            if resp.status_code in (200, 201):
                return resp.json()
            if resp.status_code == 401:
                if allow_session_retry and self._needs_session(resp):
                    if self._ensure_session(force=True):
                        return self._http(method, path, json_body,
                                          allow_session_retry=False,
                                          allow_secret_retry=allow_secret_retry)
                elif allow_secret_retry and self._needs_secret_refresh(resp):
                    if self._refresh_secret():
                        return self._http(method, path, json_body,
                                          allow_session_retry=allow_session_retry,
                                          allow_secret_retry=False)
            return None
        except Exception:
            return None

    def _api_get(self, path):
        """调用签名 GET API 并返回解析后的 JSON 字典

        站点接口存在偶发空响应/超时 (实测同请求偶发返回空), 失败自动重试一次(重新签名)
        """
        for attempt in range(2):
            parsed = self._http("GET", path)
            if parsed:
                return parsed
        return {}

    def _api_post(self, path, body):
        """调用签名 POST API (用于官方线路 ticket 二次解析)"""
        for attempt in range(2):
            parsed = self._http("POST", path, body)
            if parsed:
                return parsed
        return {}

    # ========== 缓存（速度优化） ==========

    def _cache_get(self, key):
        item = self._cache.get(key)
        if not item:
            return None
        if item[0] < time.time():
            self._cache.pop(key, None)
            return None
        return item[1]

    def _cache_set(self, key, value, ttl):
        self._cache[key] = (time.time() + ttl, value)

    # ========== 卡片解析 ==========

    def _parse_card(self, card):
        """将 API 卡片对象转换为 vod 字典 (列表页通用)"""
        vid = card.get("id", "") or ""
        name = card.get("title", "") or ""
        pic = card.get("poster_url", "") or ""
        remark = card.get("remarks", "") or ""
        year = card.get("year", "")
        if year is not None:
            year = str(year)
        else:
            year = ""
        area = card.get("area", "") or ""
        genres = card.get("genres", [])
        type_name = " / ".join(genres[:3]) if genres else ""
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic if pic else self.default_pic,
            "vod_remarks": remark,
            "vod_year": year,
            "vod_area": area,
            "vod_type": type_name,
        }

    # ========== 工具方法 ==========

    def _normalize_vid(self, vid):
        vid = (vid or "").strip()
        if "/v1/catalog/" in vid:
            vid = vid.split("/v1/catalog/")[-1]
        if vid.startswith("variant:"):
            vid = vid.split(":", 1)[-1]
        return vid

    def _get_detail(self, vid):
        """获取详情 + 全部剧集 (带缓存)

        接口选择(实测): /v1/catalog/{id} 直接带回剧集列表(最多 30 集) ⇒ 优先, 少一次请求;
                       /v1/catalog/{id}/detail 的 episodes 为空(仅作品元信息);
                       剧集数超过本次返回量时, 用 /episodes?limit=1000 一次拉全
        """
        vid = self._normalize_vid(vid)
        cache_key = "detail:{0}".format(vid)
        cached = self._cache_get(cache_key)
        if cached:
            return cached

        quoted = urllib.parse.quote(vid)
        detail = self._api_get("/v1/catalog/{0}".format(quoted))
        if not detail or "id" not in detail:
            detail = self._api_get("/v1/catalog/{0}/detail".format(quoted))
        if not detail or "id" not in detail:
            return None

        episodes = detail.get("episodes") or []
        total_eps = detail.get("episode_count")
        if not isinstance(total_eps, int):
            total_eps = detail.get("available_episode_count")
        if not isinstance(total_eps, int):
            total_eps = 0
        pag = detail.get("episode_pagination") or {}
        need_more = (not episodes) or bool(pag.get("has_more")) or (total_eps > len(episodes))
        if need_more:
            ep_data = self._api_get(
                "/v1/catalog/{0}/episodes?limit=1000&offset=0".format(quoted)
            )
            more = ep_data.get("episodes") or []
            if more:
                episodes = more

        result = (detail, episodes)
        self._cache_set(cache_key, result, self._cache_ttl_detail)
        return result

    def _get_line_options(self, token, use_cache=True):
        """获取某集可用的全部播放线路

        token: 剧集凭证 (episodes[].token)
        同一部剧的各集线路基本一致, 详情页取首集即可(短 TTL 缓存);
        播放路径传 use_cache=False, 保证拿到新鲜的 ticket (时效凭证不缓存)
        """
        cache_key = "resolve:{0}".format(token)
        if use_cache:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        resolve_data = self._api_get(
            "/v1/playback/resolve/{0}".format(urllib.parse.quote(token))
        )
        line_options = resolve_data.get("line_options", []) or []
        valid = [opt for opt in line_options if opt.get("url")]

        # 失败结果不入缓存 (只有拿到有效数据才写)
        if use_cache and valid:
            self._cache_set(cache_key, valid, self._cache_ttl_resolve)
        return valid

    def _official_lines(self, line_options):
        """只保留站点「官方线路」(url_kind=resolve_ticket / url 形如 resolve://)

        按 preference_weight 降序排列, 同名线路只保留权重最高的一条。
        普通聚合资源线路 (m3u8/mp4 直给) 按用户要求不再输出。
        """
        official = []
        for opt in line_options:
            url = opt.get("url", "") or ""
            if opt.get("url_kind") == "resolve_ticket" or url.startswith("resolve://"):
                official.append(opt)
        official.sort(key=lambda x: -x.get("preference_weight", 0))
        seen = set()
        unique = []
        for opt in official:
            name = opt.get("label") or opt.get("display_label") or opt.get("provider_name") or "官方线路"
            if name in seen:
                continue
            seen.add(name)
            unique.append(opt)
        return unique

    def _select_lines(self, line_options):
        """选线: 官方线路优先; 一条官方线路都没有时, 按开关回落到普通线路

        详情与播放共用同一套选线逻辑, 保证两端看到的线路一致
        """
        official = self._official_lines(line_options)
        if official:
            return official
        if FALLBACK_NORMAL_LINE:
            return self._normal_lines(line_options)
        return []

    def _normal_lines(self, line_options):
        """普通聚合资源线路 (url_kind=m3u8/mp4/hls, url 即 http 直链)

        仅在「一条官方线路都没有」时作兜底使用 (见 FALLBACK_NORMAL_LINE)
        """
        direct = []
        for opt in line_options:
            kind = opt.get("url_kind", "")
            url = opt.get("url", "") or ""
            if kind in ("m3u8", "mp4", "hls") and url.startswith("http"):
                if self._is_valid_video_url(url):
                    direct.append(opt)
        direct.sort(key=lambda x: -x.get("preference_weight", 0))
        seen = set()
        unique = []
        for opt in direct:
            name = opt.get("label") or opt.get("display_label") or opt.get("provider_name") or "普通线路"
            if name in seen:
                continue
            seen.add(name)
            unique.append(opt)
        return unique

    def _is_valid_video_url(self, url):
        """过滤掉明显不是视频直链的地址（如封面图片）"""
        if not url:
            return False
        url_lower = url.lower()
        for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"]:
            if ext in url_lower:
                return False
        return True

    def _line_id(self, opt):
        """线路的唯一标识 (用于播放时精确匹配)"""
        return opt.get("id") or opt.get("playback_source_id") or ""

    def _resolve_ticket(self, opt):
        """把一条官方线路的 ticket 解析成真实播放直链

        POST /v1/playback/resolve-line  body {"ticket": <ticket>}
        返回 line.url (CDN 直链, 带时效签名参数); 失败返回空串
        """
        ticket = opt.get("url", "") or ""
        # 普通线路 (无官方线路时的兜底) 本身就是 CDN 直链, 直接返回
        if ticket.startswith("http://") or ticket.startswith("https://"):
            return ticket if self._is_valid_video_url(ticket) else ""
        if ticket.startswith("resolve://"):
            ticket = ticket[len("resolve://"):]
        if not ticket:
            return ""

        data = self._api_post("/v1/playback/resolve-line", {"ticket": ticket})
        if not data:
            # 兜底: 部分部署要求同时带线路标识
            data = self._api_post("/v1/playback/resolve-line", {
                "playback_source_id": opt.get("playback_source_id") or opt.get("id") or "",
                "ticket": ticket,
            })
        if not isinstance(data, dict):
            return ""
        line_obj = data.get("line") or {}
        if not isinstance(line_obj, dict):
            return ""
        url = line_obj.get("url") or ""
        if url.startswith("http://") or url.startswith("https://"):
            return url
        return ""

    def _play_header(self):
        return {
            'User-Agent': self.headers['User-Agent'],
            'Referer': self.site_url + "/",
        }

    # ========== 首页 ==========

    def homeContent(self, filter):
        """获取首页: 一级分类 + 二级筛选。

        纯静态返回 (不请求网络, 毫秒级完成):
          - class:    只含 type_id/type_name, 兼容影视仓/OK影视/羊壳/海阔等全部 T4 壳
          - list:     留空, 首页推荐由 homeVideoContent 独立拉取;
                      feed/home 接口实测偶发超时 10s+, 若在 homeContent 同步请求,
                      壳端单次调用超时会导致整个源加载失败、分类栏空白。
          - filters:  顶层 dict 按 type_id 分组存放各分类的筛选定义
        """
        return {
            "class": [dict(item) for item in self._class_list],
            "list": [],
            "filters": {k: [dict(f) for f in v] for k, v in self._filters_map.items()},
        }

    def homeVideoContent(self):
        """获取首页推荐视频列表"""
        data = self._api_get("/v1/feed/home?scope=public&mode=page&sections=20&cards=20")
        videos = []
        seen = set()
        for sec in data.get("sections", []):
            for card in sec.get("cards", []):
                vid = card.get("id", "")
                if not vid or vid in seen:
                    continue
                seen.add(vid)
                videos.append(self._parse_card(card))
                if len(videos) >= 40:
                    break
            if len(videos) >= 40:
                break
        # 首页是推荐位、非分页接口: 分页元字段给默认值 (部分严格壳对返回体完整性敏感)
        page = 1
        return {"list": videos, "page": page, "pagecount": page}

    # ========== 分类(含二级筛选) ==========

    def _tid_to_kind(self, tid):
        """TVBox 可能传中文 type_name 作为 tid, 映射回站点 kind 参数"""
        mapping = {
            "电影": "movie",
            "电视剧": "series",
            "动漫": "anime",
            "综艺": "variety",
            "短剧": "short_drama",
            "纪录片": "documentary",
        }
        return mapping.get(tid, tid)

    def _apply_filters(self, params, extend):
        """从 extend 字典中提取有效筛选参数, 过滤掉 '全部' / 空字符串 / None"""
        if not extend:
            return
        for fk in ("sort", "genre", "area", "year"):
            fv = extend.get(fk)
            if fv and str(fv).strip() and str(fv).strip() != "全部":
                params[fk] = str(fv).strip()

    def categoryContent(self, tid, pg, filter, extend):
        """获取分类列表

        tid:     一级分类标识 (TVBox 可能传中文 type_name, 如 "电影")
        pg:      页码
        filter:  TVBox 框架传入的布尔值/字典, 此处不直接使用
        extend:  筛选字典, 如 {"sort":"newest","genre":"动作","area":"中国大陆","year":"2026"}
        """
        page = int(pg) if pg else 1
        limit = 30
        kind = self._tid_to_kind(tid)
        params = {
            "kind": kind,
            "page": str(page),
            "limit": str(limit),
        }
        self._apply_filters(params, extend)
        path = "/v1/browse/catalog?" + urllib.parse.urlencode(params)
        data = self._api_get(path)

        cards = data.get("cards", []) or []
        videos = [self._parse_card(c) for c in cards if c.get("id")]

        # 用接口返回的真实 total 计算 pagecount, 不做伪分页
        pag = data.get("pagination") or {}
        total = pag.get("total")
        pagecount = page
        if isinstance(total, int) and total > 0:
            pagecount = (total + limit - 1) // limit
        else:
            pagecount = page if len(cards) < limit else page + 1

        return {
            "list": videos,
            "page": page,
            "pagecount": max(pagecount, page),
            "limit": limit,
            "total": total if isinstance(total, int) and total > 0 else len(videos),
        }

    # ========== 搜索 ==========

    def searchContent(self, key, quick, pg="1"):
        """搜索内容

        key: 搜索关键词
        pg: 页码
        使用站点真实搜索: query_mode=fast_v3 + search_fields=all
        """
        page = int(pg) if pg else 1
        limit = 30
        params = {
            "q": key,
            "page": str(page),
            "limit": str(limit),
        }
        # 搜索模式见模块顶部 SEARCH_MODE (实测: 精确模式 total 真实、相关性最好)
        if SEARCH_MODE == "fuzzy":
            params["query_mode"] = "fast_v3"
            params["search_fields"] = "all"
        path = "/v1/browse/catalog?" + urllib.parse.urlencode(params)
        data = self._api_get(path)

        cards = data.get("cards", []) or []
        videos = [self._parse_card(c) for c in cards if c.get("id")]

        pag = data.get("pagination") or {}
        total = pag.get("total")
        if SEARCH_MODE == "fuzzy":
            # 宽泛模式的 total 恒为上限值(实测 200), 不可信 ⇒ 只看本页是否满页
            pagecount = page + 1 if len(cards) >= limit else page
            reported_total = total if (isinstance(total, int) and total > 0 and len(cards) >= limit) else len(videos)
        else:
            if isinstance(total, int) and total > 0:
                pagecount = (total + limit - 1) // limit
            else:
                pagecount = page if len(cards) < limit else page + 1
            reported_total = total if isinstance(total, int) and total > 0 else len(videos)

        return {
            "list": videos,
            "page": page,
            "pagecount": max(pagecount, page),
            "limit": limit,
            "total": reported_total,
        }

    # ========== 详情 ==========

    def detailContent(self, ids):
        """获取视频详情 (只输出官方线路)

        ids[0]: 卡片 ID (av_ 开头长字符串)
        播放源: 取剧集 resolve 结果里的官方线路 (resolve_ticket), 线路名用站点 label,
                8 条官方线路 = 8 个播放源, 全部写出
        剧集地址: 每集以 "集序号$token@@线路id" 形式占位, 播放时按所选线路解析直链
        """
        if not ids:
            return {"list": []}

        vid = ids[0]
        got = self._get_detail(vid)
        if not got:
            return {"list": []}
        detail, episodes = got

        title = detail.get("title", "") or ""
        pic = detail.get("poster_url", "") or self.default_pic
        content = detail.get("description", "") or ""
        actors = detail.get("actors", [])
        actor = " / ".join(actors[:20]) if actors else ""
        directors = detail.get("directors", [])
        director = " / ".join(directors[:10]) if directors else ""
        year = str(detail.get("year", "")) if detail.get("year") else ""
        area = detail.get("area", "") or ""
        genres = detail.get("genres", [])
        type_name = " / ".join(genres[:5]) if genres else ""

        play_from = []
        play_url = []

        # 官方线路以「集」为单位提供 ticket; 取首集 (必要时前几集) 定位线路清单
        candidates = []
        for ep in episodes[:5]:
            tk = ep.get("token")
            if not tk:
                continue
            candidates = self._select_lines(self._get_line_options(tk))
            if candidates:
                break

        def extract_episodes(line_id):
            """按线路 id 生成 "集序号$token@@线路id" 播放列表"""
            ep_list = []
            suffix = "@@{0}".format(line_id) if line_id else ""
            for index, ep in enumerate(episodes):
                token = ep.get("token", "")
                if not token:
                    continue
                # 多集作品统一纯数字集名 (壳端自动分组; 亦避免集名带 $ / # 撕裂线路)
                ep_list.append("{0}${1}{2}".format(index + 1, token, suffix))
            return ep_list

        for line in candidates:
            line_name = line.get("label") or line.get("display_label") or "线路"
            ep_list = extract_episodes(self._line_id(line))
            if ep_list:
                play_from.append(line_name)
                play_url.append("#".join(ep_list))

        result = [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_type": type_name,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]
        return {"list": result}

    # ========== 播放 ==========

    def playerContent(self, flag, id, vipFlags):
        """获取播放链接 (官方线路直链)

        id 格式: 集序号$episode_token@@线路id (从 vod_play_url 拆分而来)
        flag: 当前选中的播放源名称 (官方线路 label)
        逻辑:
          1) 从 id 中拆出 episode token 与线路 id
          2) GET /v1/playback/resolve/{token} 取该集线路 (播放路径不用缓存, 保证 ticket 新鲜)
          3) 按线路 id 精确定位; 定位不到再按 flag(label) 匹配
          4) POST /v1/playback/resolve-line 把 ticket 换成 CDN 直链 → parse=0 直出
        取不到直链时返回空地址并打日志 (不做嗅探兜底)
        """
        raw_id = id
        if "$" in raw_id:
            raw_id = raw_id.split("$")[-1]
        raw_id = (raw_id or "").strip()

        token = raw_id
        selected_line = ""
        if "@@" in token:
            token, selected_line = token.split("@@", 1)
        token = token.strip()
        selected_line = selected_line.strip()

        if not token:
            print("[懂片帝] playerContent: 空 token")
            return {"parse": 0, "url": "", "header": self._play_header()}

        # 万一直链透传 (非本流程, 保险)
        if token.startswith("http://") or token.startswith("https://"):
            return {"parse": 0, "url": token, "header": self._play_header()}

        line_options = self._get_line_options(token, use_cache=False)
        candidates = self._select_lines(line_options)
        if not candidates:
            print("[懂片帝] playerContent: 该集无可用线路 token={0}".format(token[:24]))
            return {"parse": 0, "url": "", "header": self._play_header()}

        target = None
        if selected_line:
            for opt in candidates:
                if self._line_id(opt) == selected_line:
                    target = opt
                    break
        if target is None and flag:
            for opt in candidates:
                name = (opt.get("label") or opt.get("display_label") or "").strip()
                if name and name == flag.strip():
                    target = opt
                    break
        if target is None:
            target = candidates[0]

        # 所选线路优先, 失败则按权重依次试其它线路 (单条线路不可用时自动换, 避免点了就播不了)
        ordered = [target] + [opt for opt in candidates if opt is not target]
        for opt in ordered:
            url = self._resolve_ticket(opt)
            if url:
                return {
                    "parse": 0,
                    "url": url,
                    "header": self._play_header(),
                }

        print("[懂片帝] playerContent: {0} 条线路均解析失败 token={1}".format(len(ordered), token[:24]))
        return {"parse": 0, "url": "", "header": self._play_header()}
