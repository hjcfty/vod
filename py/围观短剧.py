# 短剧小薇（围观短剧后端）— TVBox Python 源
# 由潇洒 jar 内 com/github/catvod/spider/ShortWeiguan 改写深挖；
# wex guard 包（csp_DuanJuAiWeiGuanGuard）真实代码加密扒不到，同后端旧源即此。
# 接口：https://api.drama.9ddm.com
#   分类 GET /drama/home/shortVideoTags（tags/styles/plots/audiences/orders/
#        shortPlayTypes/ages/episodeCounts；ages 在 search 里无对应字段生效，不收）
#   列表/搜索 POST /drama/home/search {audience,order,page,pageSize,searchWord,
#        subject,shortPlayType,style,plot,episodeCount}（后四者 2026-12-24 实测生效，
#        shortPlayType=真人剧/漫剧/AI剧 三类互斥；subject 另有不在 tags 里的「动漫」）
#   详情 GET /drama/home/shortVideoDetail?...&oneId=&page=1&pageSize=1000&userId=0&queryAll=true
# 分类：真人剧置顶，其后漫剧/AI剧/动漫，再接 32 个题材 tag。
# 筛选逐分类对齐：_AUDIT 为 2026-12-24 逐组合 live 审计结果（每类×每筛选值
#   实测有片才留，值存主表下标）；筛选行之间壳子不联动，叠加两行仍可能为空，
#   这是壳子筛选机制的上限。新增 tag（审计表外）给全量筛选行兜底。
# 公共 query 照 jar：version_code=1600&version_name=1.6.0&device_name=Build.MODEL
#   &device_owning_firm=Build.BRAND&clientInfo=MD5(随机10位)；头 User-Agent: okhttp/5.1.0
# 播放：详情 data[].videoClarityList 多档 mp4 直链，第一行最高清。
# 搜索无结果站方回推荐冒充，源内按片名相关性过滤。
# Python 3.8 兼容，urllib，继承 base.spider，双壳 no-init 兜底，竖版 0.75。

import base64
import hashlib
import json
import random
import string
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self):
            return ""

HOST = "https://api.drama.9ddm.com"
UA = "okhttp/5.1.0"
PAGE_SIZE = 30
TIMEOUT = 15

_TYPES = ["真人剧", "漫剧", "AI剧"]
_TAGS = ["情感", "异能", "复仇", "乡村", "修仙", "古装", "正能量", "都市",
         "爱情", "家庭", "玄幻", "喜剧", "年代", "末世", "悬疑", "言情",
         "高武", "职场", "神豪", "科幻", "灵异", "仙侠", "诡异", "奇幻",
         "民国", "虐恋", "青春", "娱乐圈", "传统文化", "游戏", "宫斗", "宅斗"]
_SUBJECTS = _TAGS + ["动漫"]
_STYLES = ["强爽感", "现实向", "高甜", "强反转", "热血", "治愈", "脑洞",
           "虐心", "爆笑", "古风", "烧脑", "暗黑"]
_PLOTS = ["反击翻盘", "女性成长", "示弱反制", "金手指", "经营", "智斗",
          "马甲", "现实", "励志", "豪门恩怨", "先婚后爱", "报恩", "系统升级",
          "神医救人", "商战", "求生", "退婚", "权谋", "真假千金", "冒险",
          "团宠", "追妻", "破镜重圆", "美食", "种田", "无敌流", "欢喜冤家",
          "暗恋成真", "穿书"]
_EPISODES = ["1-30集", "30集以上", "60集以上", "90集以上"]
_AUDIENCES = ["男频", "女频"]
_ORDERS = ["最新", "最热", "最多收藏", "高分"]
_DIM_TABLES = {"subject": _SUBJECTS, "type": _TYPES, "style": _STYLES,
               "plot": _PLOTS, "episodeCount": _EPISODES,
               "audience": _AUDIENCES}

# 逐分类筛选审计表：类 -> 维度 -> 有片值在主表中的下标列表
_AUDIT = {
    "真人剧": {"subject": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "漫剧": {"subject": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "AI剧": {"subject": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "动漫": {"type": [1, 2], "audience": [0, 1], "episodeCount": [0, 1, 2, 3]},
    "情感": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "异能": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "复仇": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "乡村": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "修仙": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "古装": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "正能量": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "都市": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "爱情": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "家庭": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "玄幻": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "喜剧": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "年代": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 10], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "末世": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "悬疑": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "言情": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "高武": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "职场": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "神豪": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "科幻": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "灵异": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "仙侠": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "诡异": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "奇幻": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "民国": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "虐恋": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "青春": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 18, 19, 20, 21, 22, 23, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "娱乐圈": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "传统文化": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "游戏": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "宫斗": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
    "宅斗": {"type": [0, 1, 2], "audience": [0, 1], "style": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "plot": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28], "episodeCount": [0, 1, 2, 3]},
}


def _client_info():
    rand = "".join(random.choice(string.ascii_letters + string.digits)
                   for _ in range(10))
    return hashlib.md5(rand.encode("utf-8")).hexdigest()


def _device():
    model, brand = "Pixel 8", "google"
    try:
        from java import jclass
        build = jclass("android.os.Build")
        model = str(build.MODEL or model)
        brand = str(build.BRAND or brand)
    except Exception:
        pass
    return model, brand


def _row(key, name, values, all_value=""):
    vals = [{"n": "全部", "v": all_value}]
    vals += [{"n": v, "v": v} for v in values]
    return {"key": key, "name": name, "value": vals}


def _filters_for(cls):
    audit = _AUDIT.get(cls)
    rows = []
    if cls in _TYPES:
        head = ("subject", "题材")
    else:
        head = ("type", "类型")
    dims = [head, ("audience", "受众"), ("style", "风格"),
            ("plot", "情节"), ("episodeCount", "集数")]
    for key, name in dims:
        table = _DIM_TABLES[key]
        if audit is not None and key in audit:
            values = [table[i] for i in audit[key] if 0 <= i < len(table)]
        elif audit is not None:
            values = []
        else:
            values = list(table)
        if not values:
            continue
        rows.append(_row(key, name, values,
                         "全部" if key == "audience" else ""))
    rows.append({"key": "order", "name": "排序",
                 "value": [{"n": o, "v": o} for o in _ORDERS]})
    return rows


class Spider(_BaseSpider):
    host = HOST
    _client = ""
    _model = ""
    _brand = ""
    _live_tags = None

    def init(self, extend=""):
        try:
            if extend:
                ext = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(ext, dict) and ext.get("host"):
                    self.host = str(ext["host"]).rstrip("/")
                elif isinstance(extend, str) and extend.startswith("http"):
                    self.host = extend.rstrip("/")
        except Exception:
            pass
        self._ensure()

    def _ensure(self):
        if not self._client:
            self._client = _client_info()
            self._model, self._brand = _device()

    def _query(self):
        self._ensure()
        return ("?version_code=1600&version_name=1.6.0&device_name="
                + urllib.parse.quote(self._model)
                + "&device_type=phone&is_first_day=true&is_first_24h=true"
                + "&app_launch_way=icon&default_homepage=homepage_interaction"
                + "&device_owning_firm=" + urllib.parse.quote(self._brand)
                + "&font_scale=default&os_type=1&clientInfo=" + self._client)

    def _get(self, path):
        req = urllib.request.Request(self.host + path + self._query(),
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))

    def _post(self, path, body, timeout=TIMEOUT):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.host + path + self._query(), data=data,
            headers={"User-Agent": UA,
                     "Content-Type": "application/json; charset=utf-8"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))

    def _search_api(self, audience, order, page, word, subject,
                    extra=None, timeout=TIMEOUT):
        body = {"audience": audience if audience is not None else "全部",
                "order": order or "最新",
                "page": int(page), "pageSize": PAGE_SIZE,
                "searchWord": word or "", "subject": subject or ""}
        if extra:
            for k, v in extra.items():
                if v:
                    body[k] = v
        last = None
        for _ in range(2):
            try:
                resp = self._post("/drama/home/search", body,
                                  timeout=timeout)
                return resp.get("data") or []
            except Exception as exc:
                last = exc
        if last:
            raise last
        return []

    @staticmethod
    def _card(item):
        count = item.get("episodeCount") or 0
        remarks = ("%s集" % count) if count else ""
        return {"vod_id": str(item.get("oneId") or ""),
                "vod_name": item.get("title") or "",
                "vod_pic": item.get("vertPoster") or item.get("horzPoster") or "",
                "vod_remarks": remarks,
                "land": 0, "ratio": 0.75,
                "style": {"type": "rect", "ratio": 0.75}}

    def _extra_tags(self):
        # 后端新增 tag（审计表外）追加到分类尾部，筛选给全量行兜底
        if self._live_tags is not None:
            return self._live_tags
        extra = []
        try:
            resp = self._get("/drama/home/shortVideoTags")
            for t in resp.get("tags") or []:
                if t and t not in _SUBJECTS and t not in _TYPES:
                    extra.append(t)
        except Exception:
            pass
        self._live_tags = extra
        return extra

    def homeContent(self, filter=False):
        names = _TYPES + ["动漫"] + _TAGS + self._extra_tags()
        classes = [{"type_id": t, "type_name": t, "land": 0, "ratio": 0.75,
                    "style": {"type": "rect", "ratio": 0.75}} for t in names]
        filters = dict((t, _filters_for(t)) for t in names)
        result = {"class": classes, "filters": filters}
        try:
            items = self._search_api("全部", "最新", 1, "", "",
                                     {"shortPlayType": "真人剧"})
            result["list"] = [self._card(i) for i in items if i.get("oneId")]
        except Exception:
            result["list"] = []
        return result

    def homeVideoContent(self):
        try:
            items = self._search_api("全部", "最热", 1, "", "")
            return {"list": [self._card(i) for i in items if i.get("oneId")]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(filter, dict):
            ext = filter
        tid = str(tid or "")
        audience = ext.get("audience") or "全部"
        if audience not in ("全部", "男频", "女频"):
            audience = "全部"
        order = ext.get("order") or "最新"
        if order not in _ORDERS:
            order = "最新"
        if tid in _TYPES:
            spt = tid
            subject = ext.get("subject") or ""
        else:
            subject = ext.get("cateId") or tid
            spt = ext.get("type") or ext.get("shortPlayType") or ""
        if subject in ("全部", "推荐"):
            subject = ""
        extra = {}
        if spt in _TYPES:
            extra["shortPlayType"] = spt
        for key, table in (("style", _STYLES), ("plot", _PLOTS),
                           ("episodeCount", _EPISODES)):
            val = ext.get(key) or ""
            if val in table:
                extra[key] = val
        page = int(pg or 1)
        try:
            items = self._search_api(audience, order, page, "", subject,
                                     extra)
        except Exception:
            items = []
        cards = [self._card(i) for i in items if i.get("oneId")]
        pagecount = page + 1 if len(cards) >= PAGE_SIZE else page
        return {"list": cards, "page": page, "pagecount": pagecount,
                "limit": PAGE_SIZE, "total": pagecount * PAGE_SIZE}

    def detailContent(self, ids):
        vod_id = ids[0] if isinstance(ids, (list, tuple)) else ids
        vod_id = str(vod_id or "")
        url = ("/drama/home/shortVideoDetail" + self._query()
               + "&oneId=" + urllib.parse.quote(vod_id)
               + "&page=1&pageSize=1000&userId=0&queryAll=true")
        # _get 已拼 query，这里直接请求完整地址
        req = urllib.request.Request(self.host + url,
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            detail = json.loads(resp.read().decode("utf-8", "ignore"))
        episodes = detail.get("data") or []
        # 按画质分线路：第一行最高清
        lines = {}
        order_names = []
        for ep in episodes:
            play_order = ep.get("playOrder") or 0
            for clarity in ep.get("videoClarityList") or []:
                name = clarity.get("name") or ""
                play_url = clarity.get("url") or ""
                if not play_url:
                    continue
                if name not in lines:
                    lines[name] = []
                    order_names.append(name)
                ep_id = base64.b64encode(
                    json.dumps([clarity], ensure_ascii=False)
                    .encode("utf-8")).decode("ascii")
                lines[name].append("第%s集$%s" % (play_order, ep_id))

        def _score(name):
            digits = "".join(ch for ch in name if ch.isdigit())
            return int(digits) if digits else 0

        order_names.sort(key=_score, reverse=True)
        play_from = []
        play_url_parts = []
        for name in order_names:
            play_from.append("天扬小薇" + name)
            play_url_parts.append("#".join(lines[name]))
        tags = detail.get("shortPlayTag") or []
        vod = {"vod_id": vod_id,
               "vod_name": detail.get("title") or "",
               "vod_pic": detail.get("vertPoster") or "",
               "vod_remarks": ("%s集" % len(episodes)) if episodes else "",
               "vod_content": detail.get("description") or "",
               "vod_type": " ".join(tags) if isinstance(tags, list) else str(tags),
               "vod_play_from": "$$$".join(play_from),
               "vod_play_url": "$$$".join(play_url_parts),
               "land": 0, "ratio": 0.75,
               "style": {"type": "rect", "ratio": 0.75}}
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        word = (key or "").strip()
        if not word:
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": PAGE_SIZE, "total": 0}
        try:
            # 聚合搜索封顶：单趟 7 秒、最多两趟，总耗时压在 16 秒内
            items = self._search_api("", "最新", 1, word, "", timeout=7)
        except Exception:
            items = []
        cards = []
        for item in items:
            title = item.get("title") or ""
            # 无结果回推荐冒充且 wordType/highLight 亦有假阳性；
            # 真命中认标题/简介/标签含词，或 wordType=TAG（标签搜索）
            tags = item.get("shortPlayTag") or []
            genuine = bool(word in title
                           or word in (item.get("description") or "")
                           or word in tags
                           or item.get("wordType") == "TAG")
            if genuine and item.get("oneId"):
                cards.append(self._card(item))
        return {"list": cards[:50], "page": 1, "pagecount": 1,
                "limit": PAGE_SIZE, "total": len(cards[:50])}

    def playerContent(self, flag, id, vipFlags=None):
        play_id = str(id or "")
        url = ""
        try:
            decoded = base64.b64decode(play_id).decode("utf-8", "ignore")
            clarity = json.loads(decoded)
            if isinstance(clarity, list) and clarity:
                url = clarity[0].get("url") or ""
        except Exception:
            url = ""
        if not url and play_id.startswith("http"):
            url = play_id
        return {"parse": 0, "playUrl": "", "url": url,
                "header": json.dumps({"User-Agent": UA})}

    def localProxy(self, param):
        return [404, "text/plain", b"not found", {}]

    def isVideoFormat(self, url):
        return ".mp4" in (url or "") or ".m3u8" in (url or "")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
