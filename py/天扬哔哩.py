# -*- coding: utf-8 -*-
"""哔哩合集 py 源（csp_Bili 复刻）
配置：key 哔哩合集 / name 💙合集[哔哩] / type 3 / api csp_Bili
      searchable 1 / quickSearch 0 / filterable 1 / changeable 0
      style rect ratio 1.433 / ext {"json": "./ext/bili_home.json"}

底本：潇洒 jar aidaox-20260911-111534_6_t3zy.jar 内 com/github/catvod/spider/Bili。
分类与筛选内嵌自用户 2026-12-09 上传的 bili_home.json（39 分类；tid 子筛 20 个分类）。
与原 jar 的两处不同（原 jar 的 bug，已按合理版修正）：
  1. 清晰度过滤：原 jar 写反（登录反而只剩 480P）。py 按合理版：未登录≤64(720P)、
     已登录非 VIP≤80(1080P)、VIP 不限。服务端 accept_quality 本身已按账号裁剪，此为兜底。
  2. remarks 覆盖：原 jar 条件写反。py 按合理版：探测 message 非空→"需登录Cookie:"+message；
     message 为空且未登录→"未登录B站，请在哔哩｜配置登录"。
播放：未登录走 playurl fnval=1 的 durl 直链（单段 mp4，按 qn 从高到低逐档试、
取到即停；durl 最高只到 720P，但比未登录 DASH 的 480P 高）；已登录走壳子本地代理
MPD（?do=py&siteKey=&aid=&cid=&qn=&type=mpd，localProxy 回 DASH 的 MPD），能到
1080P/4K（按账号权限）。未登录 durl 能到 720P（qn=64）。
登录 Cookie：ext 里给 "cookie" 键（如 {"json": "...", "cookie": "SESSDATA=...; bili_jct=..."}）。
扫码登录：分类里有“哔哩登录”，点进去扫 B 站 App 二维码，扫完点“检查登录状态”，
Cookie 存到 py 文件旁的 bili_cookie.txt，下次启动自动读出来（ext 里的 Cookie 优先）。
Python 3.8 兼容（OK 单源版 Chaquopy 3.8）；联网只用 urllib，不用 requests。
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
import uuid
from base.spider import Spider

# ---------------------------------------------------------------- 固定量
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
# jar 里写死的 buvid3 是所有用户共用的“设备号”，B 站风控一盯就一片全拦；
# py 改成每台设备自己生成一个、存 bili_buvid.txt 复用，撞号的概率就没了。
# 兜底仍用 jar 那个值（文件写不进去时）。
BUVID3 = "buvid3=84B0395D-C9F2-C490-E92E-A09AB48FE26E71636infoc"
BUVID_FILE = "bili_buvid.txt"
API_SEARCH = ("https://api.bilibili.com/x/web-interface/search/type"
              "?search_type=video&keyword={}&order={}&duration={}&page={}")
API_POPULAR = "https://api.bilibili.com/x/web-interface/popular?ps=20"
API_VIEW = "https://api.bilibili.com/x/web-interface/view?aid={}"
API_RELATED = "https://api.bilibili.com/x/web-interface/archive/related?bvid={}"
API_PLAYURL = ("https://api.bilibili.com/x/player/playurl?avid={}&cid={}"
               "&qn={}&fnval=4048&fourk=1")
API_NAV = "https://api.bilibili.com/x/web-interface/nav"
API_DM = "https://api.bilibili.com/x/v1/dm/list.so?oid={}"

# DASH 音频轨 id -> 标称码率（原 jar 把它当 sampleRate 用，照搬）
AUDIO_BANDWIDTH = {30280: 192000, 30232: 132000, 30216: 64000}
AUDIO_PRIORITY = (30280, 30232, 30216)

MPD_TEMPLATE = (
    '<MPD xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xmlns="urn:mpeg:dash:schema:mpd:2011" '
    'xsi:schemaLocation="urn:mpeg:dash:schema:mpd:2011 DASH-MPD.xsd" type="static" '
    'mediaPresentationDuration="PT{duration}S" minBufferTime="PT{minbuf}S" '
    'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011">\n'
    '<Period duration="PT{duration}S" start="PT0S">\n{video}\n{audio}\n</Period>\n</MPD>'
)
ADAPT_TEMPLATE = (
    '<AdaptationSet>\n'
    '<ContentComponent contentType="{ctype}"/>\n'
    '<Representation id="{rid}" bandwidth="{bw}" codecs="{codecs}" '
    'mimeType="{mime}" {extra} startWithSAP="{sap}">\n'
    '<BaseURL>{baseurl}</BaseURL>\n'
    '<SegmentBase indexRange="{indexrange}">\n'
    '<Initialization range="{init}"/>\n'
    '</SegmentBase>\n'
    '</Representation>\n'
    '</AdaptationSet>'
)
API_QR_GEN = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
API_QR_POLL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll?qrcode_key={}"
QR_IMG = "https://api.qrserver.com/v1/create-qr-code/?size=800x800&data={}"
QR_CACHE_TTL = 150
LOGIN_TID = "哔哩登录"
COOKIE_FILE = "bili_cookie.txt"
QR_FILE = "bili_qr.txt"
REFERER_WWW = "https://www.bilibili.com"
REFERER_SEARCH = "https://search.bilibili.com"

# order / duration 全分类共用（与 bili_home.json 一致；"0" 折成 totalrank）
ORDER_FILTER = [
    {"n": "综合排序", "v": "0"},
    {"n": "最多点击", "v": "click"},
    {"n": "最新发布", "v": "pubdate"},
    {"n": "最多弹幕", "v": "dm"},
    {"n": "最多收藏", "v": "stow"},
]
DURATION_FILTER = [
    {"n": "全部时长", "v": "0"},
    {"n": "60分钟以上", "v": "4"},
    {"n": "30~60分钟", "v": "3"},
    {"n": "10~30分钟", "v": "2"},
    {"n": "10分钟以下", "v": "1"},
]

BILI_CLASSES = [
    ('沙雕动漫', '一口气沙雕动漫'),
    ('纪录片', '纪录片超清'),
    ('演唱会', '演唱会超清'),
    ('美食', '美食超清'),
    ('食谱', '食谱'),
    ('体育', '体育超清'),
    ('球星', '球星'),
    ('旅游', '旅游'),
    ('风景', '风景4K'),
    ('说案', '说案'),
    ('知名UP主', '知名UP主'),
    ('探索发现', '探索发现超清'),
    ('鬼畜', '鬼畜'),
    ('搞笑', '搞笑超清'),
    ('儿童', '儿童超清'),
    ('动物世界', '动物世界超清'),
    ('相声小品', '相声小品超清'),
    ('戏曲', '戏曲'),
    ('解说', '解说'),
    ('演讲', '演讲'),
    ('小姐姐', '小姐姐超清'),
    ('荒野求生', '荒野求生超清'),
    ('健身', '健身'),
    ('帕梅拉', '帕梅拉'),
    ('太极拳', '太极拳'),
    ('广场舞', '广场舞'),
    ('舞蹈', '舞蹈'),
    ('音乐', '音乐'),
    ('歌曲', '歌曲'),
    ('MV', 'MV4K'),
    ('舞曲', '舞曲超清'),
    ('老电影修复', '老电影修复'),
    ('4K', '4K'),
    ('电影', '电影'),
    ('电视剧', '电视剧'),
    ('白噪音', '白噪音超清'),
    ('考公考证', '考公考证'),
    ('平面设计教学', '平面设计教学'),
    ('软件教程', '软件教程'),
    ('Windows', 'Windows'),
]

BILI_TID = {
    '演唱会超清': [
        ('全部', '演唱会超清'),
        ('A阿杜', '阿杜演唱会超清'),
        ('A阿黛尔', '阿黛尔演唱会超清'),
        ('BBeyond', 'Beyond演唱会超清'),
        ('BBy2', 'By2演唱会超清'),
        ('BBIGBANG', 'BIGBANG演唱会超清'),
        ('B布兰妮', '布兰妮演唱会超清'),
        ('B坂井泉水', '坂井泉水演唱会超清'),
        ('C陈奕迅', '陈奕迅演唱会超清'),
        ('C蔡依林', '蔡依林演唱会超清'),
        ('C初音未来', '初音未来演唱会超清'),
        ('C蔡健雅', '蔡健雅演唱会超清'),
        ('C陈小春', '陈小春演唱会超清'),
        ('C草蜢', '草蜢演唱会超清'),
        ('C陈慧娴', '陈慧娴演唱会超清'),
        ('C崔健', '崔健演唱会超清'),
        ('C仓木麻衣', '仓木麻衣演唱会超清'),
        ('D戴荃', '戴荃演唱会超清'),
        ('D动力火车', '动力火车演唱会超清'),
        ('D邓丽君', '邓丽君演唱会超清'),
        ('D丁当', '丁当演唱会超清'),
        ('D刀郎', '刀郎演唱会超清'),
        ('D邓紫棋', '邓紫棋演唱会超清'),
        ('D戴佩妮', '戴佩妮演唱会超清'),
        ('D邓丽君', '邓丽君演唱会超清'),
        ('F飞儿乐队', '飞儿乐队演唱会超清'),
        ('F费玉清', '费玉清演唱会超清'),
        ('F费翔', '费翔演唱会超清'),
        ('F方大同', '方大同演唱会超清'),
        ('F房东的猫', '房东的猫演唱会超清'),
        ('F凤飞飞', '凤飞飞演唱会超清'),
        ('F凤凰传奇', '凤凰传奇演唱会超清'),
        ('G郭采洁', '郭采洁演唱会超清'),
        ('G光良', '光良演唱会超清'),
        ('G郭静', '郭静演唱会超清'),
        ('G郭富城', '郭富城演唱会超清'),
        ('H胡彦斌', '胡彦斌演唱会超清'),
        ('H胡夏', '胡夏演唱会超清'),
        ('H韩红', '韩红演唱会超清'),
        ('H黄品源', '黄品源演唱会超清'),
        ('H黄小琥', '黄小琥演唱会超清'),
        ('H花儿乐队', '花儿乐队演唱会超清'),
        ('H黄家强', '黄家强演唱会超清'),
        ('H后街男孩', '后街男孩演唱会超清'),
        ('J经典老歌', '经典老歌演唱会超清'),
        ('J贾斯丁比伯', '贾斯丁比伯演唱会超清'),
        ('J金池', '金池演唱会超清'),
        ('J金志文', '金志文演唱会超清'),
        ('J焦迈奇', '焦迈奇演唱会超清'),
        ('K筷子兄弟', '筷子兄弟演唱会超清'),
        ('L李玟', '李玟演唱会超清'),
        ('L林忆莲', '林忆莲演唱会超清'),
        ('L李克勤', '李克勤演唱会超清'),
        ('L刘宪华', '刘宪华演唱会超清'),
        ('L李圣杰', '李圣杰演唱会超清'),
        ('L林宥嘉', '林宥嘉演唱会超清'),
        ('L梁静茹', '梁静茹演唱会超清'),
        ('L李健', '李健演唱会超清'),
        ('L林俊杰', '林俊杰演唱会超清'),
        ('L李玉刚', '李玉刚演唱会超清'),
        ('L林志炫', '林志炫演唱会超清'),
        ('L李荣浩', '李荣浩演唱会超清'),
        ('L李宇春', '李宇春演唱会超清'),
        ('L洛天依', '洛天依演唱会超清'),
        ('L林子祥', '林子祥演唱会超清'),
        ('L李宗盛', '李宗盛演唱会超清'),
        ('L黎明', '黎明演唱会超清'),
        ('L刘德华', '刘德华演唱会超清'),
        ('L罗大佑', '罗大佑演唱会超清'),
        ('L林肯公园', '林肯公园演唱会超清'),
        ('LLadyGaga', 'LadyGaga演唱会超清'),
        ('L旅行团乐队', '旅行团乐队演唱会超清'),
        ('M莫文蔚', '莫文蔚演唱会超清'),
        ('M毛不易', '毛不易演唱会超清'),
        ('M梅艳芳', '梅艳芳演唱会超清'),
        ('M迈克尔杰克逊', '迈克尔杰克逊演唱会超清'),
        ('N南拳妈妈', '南拳妈妈演唱会超清'),
        ('P朴树', '朴树演唱会超清'),
        ('Q齐秦', '齐秦演唱会超清'),
        ('Q青鸟飞鱼', '青鸟飞鱼演唱会超清'),
        ('R容祖儿', '容祖儿演唱会超清'),
        ('R任贤齐', '任贤齐演唱会超清'),
        ('S水木年华', '水木年华演唱会超清'),
        ('S孙燕姿', '孙燕姿演唱会超清'),
        ('S苏打绿', '苏打绿演唱会超清'),
        ('SSHE', 'SHE演唱会超清'),
        ('S孙楠', '孙楠演唱会超清'),
        ('T陶喆', '陶喆演唱会超清'),
        ('T谭咏麟', '谭咏麟演唱会超清'),
        ('T田馥甄', '田馥甄演唱会超清'),
        ('T谭维维', '谭维维演唱会超清'),
        ('T逃跑计划', '逃跑计划演唱会超清'),
        ('T田震', '田震演唱会超清'),
        ('T谭晶', '谭晶演唱会超清'),
        ('T屠洪刚', '屠洪刚演唱会超清'),
        ('T泰勒·斯威夫特', '泰勒·斯威夫特演唱会超清'),
        ('W王力宏', '王力宏演唱会超清'),
        ('W王杰', '王杰演唱会超清'),
        ('W吴克群', '吴克群演唱会超清'),
        ('W王心凌', '王心凌演唱会超清'),
        ('W王靖雯', '好声音王靖雯演唱会超清'),
        ('W汪峰', '汪峰演唱会超清'),
        ('W伍佰', '伍佰演唱会超清'),
        ('W王菲', '王菲演唱会超清'),
        ('W五月天', '五月天演唱会超清'),
        ('W汪苏泷', '汪苏泷演唱会超清'),
        ('X徐佳莹', '徐佳莹演唱会超清'),
        ('X弦子', '弦子演唱会超清'),
        ('X萧亚轩', '萧亚轩演唱会超清'),
        ('X许巍', '许巍演唱会超清'),
        ('X薛之谦', '薛之谦演唱会超清'),
        ('X许嵩', '许嵩演唱会超清'),
        ('X小虎队', '小虎队演唱会超清'),
        ('X萧敬腾', '萧敬腾演唱会超清'),
        ('X谢霆锋', '谢霆锋演唱会超清'),
        ('X徐小凤', '徐小凤演唱会超清'),
        ('X信乐队', '信乐队演唱会超清'),
        ('Y夜愿乐队', '夜愿乐队演唱会超清'),
        ('Y羽泉', '羽泉演唱会超清'),
        ('Y郁可唯', '郁可唯演唱会超清'),
        ('Y叶倩文', '叶倩文演唱会超清'),
        ('Y杨坤', '杨坤演唱会超清'),
        ('Y庾澄庆', '庾澄庆演唱会超清'),
        ('Y尤长靖', '尤长靖演唱会超清'),
        ('Y易烊千玺', '易烊千玺演唱会超清'),
        ('Y袁娅维', '袁娅维演唱会超清'),
        ('Y杨丞琳', '杨丞琳演唱会超清'),
        ('Y杨千嬅', '杨千嬅演唱会超清'),
        ('Y杨宗纬', '杨宗纬演唱会超清'),
        ('Z郑秀文', '郑秀文演唱会超清'),
        ('Z周杰伦', '周杰伦演唱会超清'),
        ('Z张学友', '张学友演唱会超清'),
        ('Z张信哲', '张信哲演唱会超清'),
        ('Z张宇', '张宇演唱会超清'),
        ('Z周华健', '周华健演唱会超清'),
        ('Z张韶涵', '张韶涵演唱会超清'),
        ('Z周深', '周深演唱会超清'),
        ('Z纵贯线', '纵贯线演唱会超清'),
        ('Z赵雷', '赵雷演唱会超清'),
        ('Z周传雄', '周传雄演唱会超清'),
        ('Z张国荣', '张国荣演唱会超清'),
        ('Z周慧敏', '周慧敏演唱会超清'),
        ('Z张惠妹', '张惠妹演唱会超清'),
        ('Z周笔畅', '周笔畅演唱会超清'),
        ('Z郑中基', '郑中基演唱会超清'),
        ('Z张艺兴', '张艺兴演唱会超清'),
        ('Z张震岳', '张震岳演唱会超清'),
        ('Z张雨生', '张雨生演唱会超清'),
        ('Z郑智化', '郑智化演唱会超清'),
        ('Z卓依婷', '卓依婷演唱会超清'),
        ('Z中岛美雪', '中岛美雪演唱会超清'),
    ],
    '美食超清': [
        ('全部', '美食超清'),
        ('舌尖上的中国', '舌尖上的中国超清'),
        ('老字号', '老字号美食超清'),
        ('家常菜', '家常菜美食超清'),
        ('香港美食探店', '香港美食探店超清'),
        ('澳门美食探店', '澳门美食探店超清'),
        ('上海美食探店', '上海美食探店超清'),
        ('北京美食探店', '北京美食探店超清'),
        ('重庆美食探店', '重庆美食探店超清'),
        ('南京美食探店', '南京美食探店超清'),
        ('广州美食探店', '广州美食探店超清'),
        ('杭州美食探店', '杭州美食探店超清'),
        ('成都美食探店', '成都美食探店超清'),
        ('苏州美食探店', '苏州美食探店超清'),
        ('武汉美食探店', '武汉美食探店超清'),
        ('台湾美食探店', '台湾美食探店超清'),
        ('川菜', '川菜美食超清'),
        ('豫菜', '豫菜美食超清'),
        ('淮扬菜', '淮扬菜美食超清'),
        ('湘菜', '湘菜美食超清'),
        ('鲁菜', '鲁菜美食超清'),
        ('粤菜', '粤菜美食超清'),
        ('潮菜', '潮菜美食超清'),
        ('浙菜', '浙菜美食超清'),
        ('徽菜', '徽菜美食超清'),
        ('闽菜', '闽菜美食超清'),
        ('东北菜', '东北菜美食超清'),
        ('客家菜', '客家菜美食超清'),
        ('苏菜', '苏菜美食超清'),
        ('火锅', '火锅'),
        ('面食', '面食'),
        ('炒菜', '炒菜'),
        ('点心', '点心'),
        ('日料', '日料'),
        ('小吃', '小吃'),
        ('素食', '素食'),
        ('蒸菜', '蒸菜'),
        ('凉菜', '凉菜'),
        ('早餐', '早餐'),
        ('披萨', '披萨'),
        ('烤鱼', '烤鱼'),
        ('海鲜', '海鲜美食超清'),
        ('汉堡', '汉堡'),
        ('韩国菜', '韩国菜'),
        ('泰国菜', '泰国菜'),
        ('穆斯林菜', '穆斯林菜'),
        ('法国菜', '法国菜'),
        ('意大利菜', '意大利菜'),
        ('西班牙菜', '西班牙菜'),
        ('土耳其菜', '土耳其菜系'),
        ('阿拉伯菜', '阿拉伯菜'),
        ('德国菜', '德国菜'),
    ],
    '食谱': [
        ('全部', '食谱'),
        ('川菜食谱', '川菜食谱'),
        ('豫菜食谱', '豫菜食谱'),
        ('淮扬菜食谱', '淮扬菜食谱'),
        ('湘菜食谱', '湘菜食谱'),
        ('鲁菜食谱', '鲁菜食谱'),
        ('粤菜食谱', '粤菜食谱'),
        ('潮菜食谱', '潮菜食谱'),
        ('浙菜食谱', '浙菜食谱'),
        ('徽菜食谱', '徽菜食谱'),
        ('闽菜食谱', '闽菜食谱'),
        ('苏菜食谱', '苏菜食谱'),
    ],
    '球星': [
        ('全部', '球星'),
        ('梅西', '梅西'),
        ('C罗', 'C罗'),
        ('天下足球', '天下足球'),
        ('罗纳尔多', '罗纳尔多'),
        ('亨利', '亨利'),
        ('小罗', '小罗'),
        ('齐达内', '齐达内'),
        ('贝克汉姆', '贝克汉姆'),
        ('内马尔', '内马尔'),
        ('德布劳内', '德布劳内'),
        ('欧冠', '欧冠'),
        ('世界杯', '世界杯'),
        ('西甲', '西甲'),
        ('英超', '英超'),
        ('意甲', '意甲'),
        ('德甲', '德甲'),
        ('国米', '国米'),
        ('皇马', '皇马'),
        ('巴萨', '巴萨'),
        ('巴黎圣日耳曼', '巴黎圣日耳曼'),
        ('曼联', '曼联'),
        ('曼城', '曼城'),
        ('NBA', 'NBA'),
        ('詹姆斯', '詹姆斯'),
        ('库里', '库里'),
        ('杜兰特', '杜兰特'),
        ('UFC', 'UFC'),
        ('斯诺克', '斯诺克'),
        ('网球', '网球'),
        ('F1', 'F1'),
        ('高尔夫', '高尔夫'),
    ],
    '风景4K': [
        ('全部', '风景4K'),
        ('A澳门', '澳门风景4K'),
        ('A安徽', '安徽风景4K'),
        ('B布达拉宫', '布达拉宫风景4K'),
        ('B北京', '北京风景4K'),
        ('C重庆', '重庆风景4K'),
        ('C草原', '草原风景4K'),
        ('D大海', '大海风景4K'),
        ('F福建', '福建风景4K'),
        ('G广东', '广东风景4K'),
        ('G广西', '广西风景4K'),
        ('G贵州', '贵州风景4K'),
        ('G甘肃', '甘肃风景4K'),
        ('H海南', '海南风景4K'),
        ('H河北', '河北风景4K'),
        ('H河南', '河南风景4K'),
        ('H湖北', '湖北风景4K'),
        ('H湖南', '湖南风景4K'),
        ('H黑龙江', '黑龙江风景4K'),
        ('J吉林', '吉林风景4K'),
        ('J江苏', '江苏风景4K'),
        ('J江西', '江西风景4K'),
        ('L辽宁', '辽宁风景4K'),
        ('M民宿', '民宿风景4K'),
        ('N内蒙古', '内蒙古风景4K'),
        ('N宁夏', '宁夏风景4K'),
        ('Q青海', '青海风景4K'),
        ('S上海', '上海风景4K'),
        ('S陕西', '陕西风景4K'),
        ('S四川', '四川风景4K'),
        ('S山西', '山西风景4K'),
        ('S山东', '山东风景4K'),
        ('T天津', '天津风景4K'),
        ('T台湾', '台湾风景4K'),
        ('T天空', '天空风景4K'),
        ('X西湖', '西湖风景4K'),
        ('X西藏', '西藏风景4K'),
        ('X新疆', '新疆风景4K'),
        ('X香港', '香港风景4K'),
        ('Y云南', '云南风景4K'),
        ('Z浙江', '浙江风景4K'),
    ],
    '说案': [
        ('全部', '说案'),
        ('汤圆', '汤圆说案'),
        ('唐唐', '唐唐说案'),
        ('罗翔', '罗翔说刑法'),
        ('何家弘', '何家弘说案'),
        ('韩诺', '韩诺说案'),
        ('老V', '老V说案'),
        ('禁播档案‼️', '禁播档案'),
    ],
    '知名UP主': [
        ('全部', '知名UP主'),
        ('菠萝赛东', '菠萝赛东'),
        ('冯提莫', '冯提莫'),
        ('林延秋', '林延秋'),
        ('-LKs-', '-LKs-'),
        ('小约翰可汗', '小约翰可汗'),
        ('low馆长', 'low馆长'),
        ('自说自话的总裁', '自说自话的总裁'),
        ('所长林超', '所长林超'),
        ('世界未解之谜M', '世界未解之谜M'),
        ('李永乐老师官方', '李永乐老师官方'),
        ('罗兹', '罗兹'),
        ('回到2049', '回到2049'),
        ('二次元的中科院物理所', '二次元的中科院物理所'),
        ('毕导THU', '毕导THU'),
        ('罗翔讲刑法', '罗翔讲刑法'),
        ('戴博士实验室', '戴博士实验室'),
        ('芳斯塔芙', '芳斯塔芙'),
        ('参赛者网', '参赛者网'),
        ('三维地图看世界', '三维地图看世界'),
        ('有机社会', '有机社会'),
        ('乌鸦校尉CaptainWuya', '乌鸦校尉CaptainWuya'),
        ('果壳', '果壳'),
        ('严伯钧', '严伯钧'),
        ('是你们的康康', '是你们的康康'),
        ('老爸评测', '老爸评测'),
        ('硬核的半佛仙人', '硬核的半佛仙人'),
        ('盗月社食遇记', '盗月社食遇记'),
        ('我是郭杰瑞', '我是郭杰瑞'),
        ('无穷小亮的科普日常', '无穷小亮的科普日常'),
        ('papi酱', 'papi酱'),
        ('老番茄', '老番茄'),
        ('绵羊料理', '绵羊料理'),
        ('老师好我叫何同学', '老师好我叫何同学'),
        ('敬汉卿', '敬汉卿'),
        ('周六野Zoey', '周六野Zoey'),
        ('木鱼水心', '木鱼水心'),
        ('凉风Kaze', '凉风Kaze'),
        ('小潮院长', '小潮院长'),
        ('中国BOY超级大猩猩', '中国BOY超级大猩猩'),
        ('李子柒', '李子柒'),
        ('敖厂长', '敖厂长'),
    ],
    '相声小品超清': [
        ('全部', '相声小品'),
        ('单口相声', '单口相声'),
        ('群口相声', '群口相声'),
        ('德云社', '德云社'),
        ('青曲社', '青曲社'),
        ('郭德纲', '郭德纲'),
        ('岳云鹏', '岳云鹏'),
        ('曹云金', '曹云金'),
        ('评书', '评书'),
        ('小曲', '小曲'),
        ('二人转', '二人转'),
        ('春晚小品', '春晚小品'),
        ('赵本山', '赵本山'),
        ('陈佩斯', '陈佩斯'),
        ('冯巩', '冯巩'),
        ('宋小宝', '宋小宝'),
        ('赵丽蓉', '赵丽蓉'),
        ('郭达', '郭达'),
        ('潘长江', '潘长江'),
        ('郭冬临', '郭冬临'),
        ('严顺开', '严顺开'),
        ('文松', '文松'),
        ('开心麻花', '开心麻花'),
        ('屌丝男士', '屌丝男士'),
        ('喜剧综艺', '喜剧综艺'),
    ],
    '戏曲': [
        ('全部', '戏曲'),
        ('京剧', '京剧'),
        ('越剧', '越剧'),
        ('黄梅戏', '黄梅戏'),
        ('评剧', '评剧'),
        ('豫剧', '豫剧'),
        ('昆曲', '昆曲'),
        ('高腔', '高腔'),
        ('梆子腔', '梆子腔'),
        ('河北梆子', '河北梆子'),
        ('晋剧', '晋剧'),
        ('蒲剧', '蒲剧'),
        ('雁剧', '雁剧'),
        ('上党梆子', '上党梆子'),
        ('秦腔', '秦腔'),
        ('武安平调', '武安平调'),
        ('二人台', '二人台'),
        ('吉剧', '吉剧'),
        ('龙江剧', '龙江剧'),
        ('越调', '越调'),
        ('河南曲剧', '河南曲剧'),
        ('山东梆子', '山东梆子'),
        ('淮剧', '淮剧'),
        ('沪剧', '沪剧'),
        ('滑稽戏', '滑稽戏'),
        ('婺剧', '婺剧'),
        ('绍剧', '绍剧'),
        ('徽剧', '徽剧'),
        ('闽剧', '闽剧'),
        ('莆仙戏', '莆仙戏'),
        ('梨园戏', '梨园戏'),
        ('高甲戏', '高甲戏'),
        ('赣剧', '赣剧'),
        ('采茶戏', '采茶戏'),
        ('汉剧', '汉剧'),
        ('湘剧', '湘剧'),
        ('祁剧', '祁剧'),
        ('湖南花鼓戏', '湖南花鼓戏'),
        ('粤剧', '粤剧'),
        ('潮剧', '潮剧'),
        ('桂剧', '桂剧'),
        ('彩调', '彩调'),
        ('壮剧', '壮剧'),
        ('川剧', '川剧'),
        ('黔剧', '黔剧'),
        ('滇剧', '滇剧'),
        ('傣剧', '傣剧'),
        ('藏剧', '藏剧'),
        ('皮影戏', '皮影戏'),
    ],
    '解说': [
        ('全部', '解说'),
        ('电影', '电影解说'),
        ('电视', '电视解说'),
        ('历史', '历史解说'),
        ('动漫', '动漫解说'),
        ('小说', '小说解说'),
    ],
    '演讲': [
        ('全部', '全部演讲4K'),
        ('A艾跃进', '艾跃进演讲4K'),
        ('C超级演说家', '超级演说家4K'),
        ('D电影', '电影演讲4K'),
        ('D典籍里的中国', '典籍里的中国4K'),
        ('G感动中国', '感动中国4K'),
        ('G郭继承', '郭继承演讲4K'),
        ('H华春莹', '华春莹演讲4K'),
        ('L雷军', '雷军演讲4K'),
        ('L罗翔', '罗翔演讲4K'),
        ('R任正非', '任正非演讲4K'),
        ('TED', 'TED演讲4K'),
        ('W汪文斌', '汪文斌演讲4K'),
        ('Y一刻', '一刻演讲4K'),
        ('Z赵立坚', '赵立坚演讲4K'),
        ('Z郑强', '郑强演讲4K'),
    ],
    '健身': [
        ('全部', '健身'),
        ('瘦腿', '瘦腿'),
        ('腹部', '腹部'),
        ('手臂', '手臂'),
        ('热身', '热身'),
        ('帕梅拉', '帕梅拉'),
        ('燃脂', '燃脂'),
        ('有氧', '有氧'),
        ('拉伸', '拉伸'),
    ],
    '帕梅拉': [
        ('全部', '帕梅拉'),
        ('瘦腿', '帕梅拉瘦腿'),
        ('腹部', '帕梅拉腹部'),
        ('手臂', '帕梅拉手臂'),
        ('热身', '帕梅拉热身'),
        ('舞蹈', '帕梅拉舞蹈'),
        ('燃脂', '帕梅拉燃脂'),
        ('有氧', '帕梅拉有氧'),
        ('拉伸', '帕梅拉拉伸'),
    ],
    '太极拳': [
        ('全部', '太极拳'),
        ('邱慧芳', '太极拳邱慧芳'),
        ('陈氏', '太极拳陈氏'),
        ('武当', '太极拳武当'),
        ('二十四式', '太极拳二十四式'),
        ('三十六式', '太极拳三十六式'),
        ('五禽戏', '五禽戏'),
        ('八段锦', '八段锦'),
    ],
    '舞蹈': [
        ('全部', '舞蹈'),
        ('宅舞', '宅舞'),
        ('街舞', '街舞'),
        ('中国舞', '中国舞'),
        ('广场舞', '广场舞'),
        ('交谊舞', '交谊舞'),
        ('教程', '舞蹈教程'),
    ],
    '音乐': [
        ('全部', '音乐'),
        ('钢琴曲', '钢琴曲'),
        ('协奏曲', '协奏曲r'),
        ('中国古风音乐', '中国古风音乐'),
        ('背景音乐', '背景音乐'),
        ('助眠音乐r', '助眠音乐'),
        ('胎教音乐', '胎教音乐'),
    ],
    '歌曲': [
        ('全部', '歌曲'),
        ('香港歌曲', '香港歌曲'),
        ('台湾歌曲', '台湾歌曲'),
        ('内地歌曲', '内地歌曲'),
        ('英文歌曲', '英文歌曲'),
        ('日文歌曲', '日文歌曲'),
        ('小语种歌曲', '小语种歌曲'),
    ],
    'MV4K': [
        ('全部', 'MV4K'),
        ('A阿杜', '阿杜MV4K'),
        ('A阿黛尔', '阿黛尔MV4K'),
        ('BBeyond', 'BeyondMV4K'),
        ('BBy2', 'By2MV4K'),
        ('BBIGBANG', 'BIGBANGMV4K'),
        ('B布兰妮', '布兰妮MV4K'),
        ('C陈奕迅', '陈奕迅MV4K'),
        ('C蔡依林', '蔡依林MV4K'),
        ('C初音未来', '初音未来MV4K'),
        ('C蔡健雅', '蔡健雅MV4K'),
        ('C陈小春', '陈小春MV4K'),
        ('C草蜢', '草蜢MV4K'),
        ('C陈慧娴', '陈慧娴MV4K'),
        ('C崔健', '崔健MV4K'),
        ('C仓木麻衣', '仓木麻衣MV4K'),
        ('D戴荃', '戴荃MV4K'),
        ('D动力火车', '动力火车MV4K'),
        ('D邓丽君', '邓丽君MV4K'),
        ('D丁当', '丁当MV4K'),
        ('D刀郎', '刀郎MV4K'),
        ('D邓紫棋', '邓紫棋MV4K'),
        ('D戴佩妮', '戴佩妮MV4K'),
        ('D邓丽君', '邓丽君MV4K'),
        ('F飞儿乐队', '飞儿乐队MV4K'),
        ('F费玉清', '费玉清MV4K'),
        ('F费翔', '费翔MV4K'),
        ('F方大同', '方大同MV4K'),
        ('F房东的猫', '房东的猫MV4K'),
        ('F凤飞飞', '凤飞飞MV4K'),
        ('F凤凰传奇', '凤凰传奇MV4K'),
        ('G古风歌曲', '古风歌曲4K'),
        ('G国乐大典', '国乐大典4K'),
        ('G郭采洁', '郭采洁MV4K'),
        ('G光良', '光良MV4K'),
        ('G郭静', '郭静MV4K'),
        ('G郭富城', '郭富城MV4K'),
        ('H胡彦斌', '胡彦斌MV4K'),
        ('H胡夏', '胡夏MV4K'),
        ('H韩红', '韩红MV4K'),
        ('H黄品源', '黄品源MV4K'),
        ('H黄小琥', '黄小琥MV4K'),
        ('H花儿乐队', '花儿乐队MV4K'),
        ('H黄家强', '黄家强MV4K'),
        ('H后街男孩', '后街男孩MV4K'),
        ('J经典老歌', '经典老歌4K'),
        ('J贾斯丁比伯', '贾斯丁比伯MV4K'),
        ('J金池', '金池MV4K'),
        ('J金志文', '金志文MV4K'),
        ('J焦迈奇', '焦迈奇MV4K'),
        ('K筷子兄弟', '筷子兄弟MV4K'),
        ('L李玟', '李玟MV4K'),
        ('L林忆莲', '林忆莲MV4K'),
        ('L李克勤', '李克勤MV4K'),
        ('L刘宪华', '刘宪华MV4K'),
        ('L李圣杰', '李圣杰MV4K'),
        ('L林宥嘉', '林宥嘉MV4K'),
        ('L梁静茹', '梁静茹MV4K'),
        ('L李健', '李健MV4K'),
        ('L林俊杰', '林俊杰MV4K'),
        ('L李玉刚', '李玉刚MV4K'),
        ('L林志炫', '林志炫MV4K'),
        ('L李荣浩', '李荣浩MV4K'),
        ('L李宇春', '李宇春MV4K'),
        ('L洛天依', '洛天依MV4K'),
        ('L林子祥', '林子祥MV4K'),
        ('L李宗盛', '李宗盛MV4K'),
        ('L黎明', '黎明MV4K'),
        ('L刘德华', '刘德华MV4K'),
        ('L罗大佑', '罗大佑MV4K'),
        ('L林肯公园', '林肯公园MV4K'),
        ('LLadyGaga', 'LadyGagaMV4K'),
        ('L旅行团乐队', '旅行团乐队MV4K'),
        ('M莫文蔚', '莫文蔚MV4K'),
        ('M毛不易', '毛不易MV4K'),
        ('M梅艳芳', '梅艳芳MV4K'),
        ('M迈克尔杰克逊', '迈克尔杰克逊MV4K'),
        ('N南拳妈妈', '南拳妈妈MV4K'),
        ('P朴树', '朴树MV4K'),
        ('Q齐秦', '齐秦MV4K'),
        ('Q青鸟飞鱼', '青鸟飞鱼MV4K'),
        ('R容祖儿', '容祖儿MV4K'),
        ('R热歌', '热歌MV4K'),
        ('R任贤齐', '任贤齐MV4K'),
        ('S水木年华', '水木年华MV4K'),
        ('S孙燕姿', '孙燕姿MV4K'),
        ('S苏打绿', '苏打绿MV4K'),
        ('SSHE', 'SHEMV4K'),
        ('S孙楠', '孙楠MV4K'),
        ('T陶喆', '陶喆MV4K'),
        ('T谭咏麟', '谭咏麟MV4K'),
        ('T田馥甄', '田馥甄MV4K'),
        ('T谭维维', '谭维维MV4K'),
        ('T逃跑计划', '逃跑计划MV4K'),
        ('T田震', '田震MV4K'),
        ('T谭晶', '谭晶MV4K'),
        ('T屠洪刚', '屠洪刚MV4K'),
        ('T泰勒·斯威夫特', '泰勒·斯威夫特MV4K'),
        ('W王力宏', '王力宏MV4K'),
        ('W王杰', '王杰MV4K'),
        ('W吴克群', '吴克群MV4K'),
        ('W王心凌', '王心凌MV4K'),
        ('W汪峰', '汪峰MV4K'),
        ('W伍佰', '伍佰MV4K'),
        ('W王菲', '王菲MV4K'),
        ('W五月天', '五月天MV4K'),
        ('W汪苏泷', '汪苏泷MV4K'),
        ('X徐佳莹', '徐佳莹MV4K'),
        ('X弦子', '弦子MV4K'),
        ('X萧亚轩', '萧亚轩MV4K'),
        ('X许巍', '许巍MV4K'),
        ('X薛之谦', '薛之谦MV4K'),
        ('X许嵩', '许嵩MV4K'),
        ('X小虎队', '小虎队MV4K'),
        ('X萧敬腾', '萧敬腾MV4K'),
        ('X谢霆锋', '谢霆锋MV4K'),
        ('X徐小凤', '徐小凤MV4K'),
        ('X信乐队', '信乐队MV4K'),
        ('Y夜愿乐队', '夜愿乐队MV4K'),
        ('Y原创音乐', '原创音乐MV4K'),
        ('Y羽泉', '羽泉MV4K'),
        ('Y粤语', '粤语MV4K'),
        ('Y郁可唯', '郁可唯MV4K'),
        ('Y叶倩文', '叶倩文MV4K'),
        ('Y杨坤', '杨坤MV4K'),
        ('Y庾澄庆', '庾澄庆MV4K'),
        ('Y尤长靖', '尤长靖MV4K'),
        ('Y易烊千玺', '易烊千玺MV4K'),
        ('Y袁娅维', '袁娅维MV4K'),
        ('Y杨丞琳', '杨丞琳MV4K'),
        ('Y杨千嬅', '杨千嬅MV4K'),
        ('Y杨宗纬', '杨宗纬MV4K'),
        ('Z周杰伦', '周杰伦MV4K'),
        ('Z张学友', '张学友MV4K'),
        ('Z张信哲', '张信哲MV4K'),
        ('Z张宇', '张宇MV4K'),
        ('Z周华健', '周华健MV4K'),
        ('Z张韶涵', '张韶涵MV4K'),
        ('Z周深', '周深MV4K'),
        ('Z纵贯线', '纵贯线MV4K'),
        ('Z赵雷', '赵雷MV4K'),
        ('Z周传雄', '周传雄MV4K'),
        ('Z张国荣', '张国荣MV4K'),
        ('Z周慧敏', '周慧敏MV4K'),
        ('Z张惠妹', '张惠妹MV4K'),
        ('Z周笔畅', '周笔畅MV4K'),
        ('Z郑中基', '郑中基MV4K'),
        ('Z张艺兴', '张艺兴MV4K'),
        ('Z张震岳', '张震岳MV4K'),
        ('Z中国好声音', '中国好声音MV4K'),
        ('Z张雨生', '张雨生MV4K'),
        ('Z郑智化', '郑智化MV4K'),
        ('Z卓依婷', '卓依婷MV4K'),
        ('Z中岛美雪', '中岛美雪MV4K'),
    ],
    '平面设计教学': [
        ('全部', '平面设计教学'),
        ('Adobe Photoshop', 'Adobe Photoshop教程'),
        ('Adobe Illustrator', 'Adobe Illustrator教程'),
        ('CorelDRAW', 'CorelDRAW教程'),
        ('Adobe InDesign', 'Adobe InDesign教程'),
        ('Adobe Pagermaker', 'Adobe Pagermaker教程'),
        ('SAI', 'SAI教程'),
        ('Adobe Bridge', 'Adobe Bridge教程'),
        ('Adobe Pagermaker', 'Adobe Pagermake教程r'),
        ('3D Studio Max', '3D Studio Max教程'),
        ('PR', 'PR教程'),
        ('AE', 'AE教程'),
        ('CINEMA 4D', 'CINEMA 4D教程'),
    ],
    '软件教程': [
        ('全部', '软件教程'),
        ('MT管理器', 'MT管理器'),
        ('NP管理器', 'NP管理器'),
        ('mixplorer', 'mixplorer'),
        ('脱壳', '脱壳'),
        ('爬虫', '爬虫'),
        ('json&jar', 'json&jar'),
        ('网盘挂载', '网盘挂载'),
        ('alist+WebDav', 'alist+WebDav'),
        ('TVBox修改', 'TVBox修改教程'),
        ('EXCEL', 'EXCEL教程'),
        ('Git入门到精通', 'Git入门到精通'),
        ('java', 'java教程'),
        ('phyton', 'phyton教程'),
        ('xml', 'xml教程'),
    ],
}

# ---------------------------------------------------------------- 工具
def _clean_title(s):
    """去搜索标题里的 <em class="keyword"> 等 HTML 标签与实体。"""
    s = re.sub(r"<[^>]+>", "", s or "")
    s = (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " "))
    return s.strip()


def _xml_escape(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Spider(Spider):
    def __init__(self):
        self._cookie = ""
        self._login = None      # (is_login, is_vip)，懒加载
        self._headers_cache = {}

    # ------------------------------------------------------------ init
    def init(self, extend=""):
        ext = (extend or "").strip()
        if not ext:
            return
        # ext 可能是 JSON（{"json": "...", "cookie": "..."}）或裸 cookie 串
        if ext.startswith("{"):
            try:
                obj = json.loads(ext)
            except Exception:
                obj = {}
            if isinstance(obj, dict):
                ck = obj.get("cookie") or ""
                if isinstance(ck, str):
                    self._cookie = ck.strip()
                # json 键若为内联对象则覆盖内嵌数据（路径串 ./ext/... 读不到，仍用内嵌）
                j = obj.get("json")
                if isinstance(j, dict):
                    self._apply_json(j)
        else:
            # 裸 cookie 串
            self._cookie = ext
        self._login = None

    def _apply_json(self, j):
        """ext 里 json 为内联对象时，用它覆盖内嵌分类/筛选。"""
        global BILI_CLASSES, BILI_TID
        try:
            cls = j.get("class") or []
            new_cls = []
            for c in cls:
                tid = (c.get("type_id") or "").strip()
                name = (c.get("type_name") or "").strip()
                if tid:
                    new_cls.append((name, tid))
            if not new_cls:
                return
            BILI_CLASSES = new_cls
            filters = j.get("filters") or {}
            new_tid = {}
            for _name, tid in new_cls:
                rows = filters.get(tid) or []
                for r in rows:
                    if r.get("key") == "tid":
                        new_tid[tid] = [(x.get("n", ""), x.get("v", ""))
                                        for x in (r.get("value") or [])]
                        break
            BILI_TID = new_tid
        except Exception:
            pass

    # ------------------------------------------------------------ 请求
    def _cookie_file_path(self):
        """扫码登录的 Cookie 文件：放 py 文件旁边；取不到路径回空。"""
        try:
            base = os.path.dirname(os.path.abspath(__file__))
        except Exception:
            base = ""
        if not base:
            try:
                base = os.getcwd()
            except Exception:
                base = ""
        return os.path.join(base, COOKIE_FILE) if base else ""

    def _read_file_cookie(self):
        p = self._cookie_file_path()
        if not p:
            return ""
        try:
            with open(p, "r", encoding="utf-8") as f:
                return (f.read() or "").strip()
        except Exception:
            return ""

    def _write_file_cookie(self, cookie):
        p = self._cookie_file_path()
        if not p:
            return False
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write((cookie or "").strip())
            return True
        except Exception:
            return False

    def _delete_file_cookie(self):
        p = self._cookie_file_path()
        if not p:
            return False
        try:
            os.remove(p)
            return True
        except Exception:
            return False

    def _qr_cache_path(self):
        base = os.path.dirname(self._cookie_file_path() or "")
        return os.path.join(base, QR_FILE) if base else ""

    def _read_qr_cache(self):
        """读缓存的二维码：{key, url, ts}，150 秒内有效，过期回 ("", "")。"""
        p = self._qr_cache_path()
        if not p:
            return ("", "")
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.loads(f.read() or "{}")
            key = str(d.get("key") or "").strip()
            url = str(d.get("url") or "").strip()
            ts = float(d.get("ts") or 0)
            if key and url and (time.time() - ts) < QR_CACHE_TTL:
                return (key, url)
        except Exception:
            pass
        return ("", "")

    def _write_qr_cache(self, key, url):
        p = self._qr_cache_path()
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "url": url, "ts": time.time()},
                                   ensure_ascii=False))
        except Exception:
            pass

    def _clear_qr_cache(self):
        p = self._qr_cache_path()
        if not p:
            return
        try:
            os.remove(p)
        except Exception:
            pass

    def _buvid(self):
        """本机专属 buvid3：读 bili_buvid.txt，没有就生成一个存下来复用。
        格式照 B 站的 UUID 大写 + infoc；写不进文件就回 jar 的固定值兜底。"""
        if getattr(self, "_buvid_cache", ""):
            return self._buvid_cache
        p = ""
        try:
            base = os.path.dirname(os.path.abspath(__file__))
            p = os.path.join(base, BUVID_FILE) if base else ""
        except Exception:
            p = ""
        val = ""
        if p:
            try:
                with open(p, "r", encoding="utf-8") as f:
                    val = (f.read() or "").strip()
            except Exception:
                val = ""
        if not val:
            try:
                val = str(uuid.uuid4()).upper() + "infoc"
            except Exception:
                val = ""
        if val and p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(val)
            except Exception:
                pass
        self._buvid_cache = val or BUVID3.split("=", 1)[1]
        return self._buvid_cache

    def _cookie_header(self):
        # 优先 ext 里的 Cookie，其次扫码登录存的文件，都没有只剩 buvid3
        ck = (self._cookie or "").strip() or self._read_file_cookie()
        buvid = "buvid3=" + self._buvid()
        if not ck:
            return buvid
        return ck if "buvid3=" in ck else ck + ";" + buvid

    def _headers(self, referer):
        if referer not in self._headers_cache:
            self._headers_cache[referer] = {
                "User-Agent": UA,
                "Referer": referer,
                "Cookie": self._cookie_header(),
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9",
            }
        return self._headers_cache[referer]

    def _get_json(self, url, referer):
        req = urllib.request.Request(url, headers=self._headers(referer))
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    def _login_state(self):
        """调 nav 取登录态：(is_login, is_vip)。失败按未登录算，结果缓存。"""
        if self._login is not None:
            return self._login
        is_login, is_vip = False, False
        try:
            d = self._get_json(API_NAV, REFERER_WWW)
            data = d.get("data") or {}
            is_login = bool(data.get("isLogin"))
            vip = data.get("vipStatus")
            is_vip = bool(vip) and int(vip) != 0
        except Exception:
            pass
        self._login = (is_login, is_vip)
        return self._login

    # ------------------------------------------------------------ 扫码登录
    def _qr_url(self, key):
        """由 qrcode_key 拼登录链接（generate 回的 url 就是这个格式）。"""
        return ("https://account.bilibili.com/h5/account-h5/auth/scan-web"
                "?navhide=1&callback=close&qrcode_key=" + key + "&from=")

    def _qr_generate(self):
        """取登录二维码：回 (qrcode_key, 登录链接)，失败回 ("", "")。"""
        try:
            d = self._get_json(API_QR_GEN, REFERER_WWW)
            data = d.get("data") or {}
            return (str(data.get("qrcode_key") or "").strip(),
                    str(data.get("url") or "").strip())
        except Exception:
            return ("", "")

    def _qr_poll(self, key):
        """轮询扫码状态。回 (状态, cookie串, 备注)：
        ok=登录成功，waiting_scan=未扫码，waiting_confirm=已扫码待确认，
        expired=二维码过期，error=请求失败。"""
        try:
            req = urllib.request.Request(
                API_QR_POLL.format(urllib.parse.quote(key, safe="")),
                headers=self._headers(REFERER_WWW))
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read().decode("utf-8")
                cookies = r.headers.get_all("Set-Cookie") or []
        except Exception as e:
            return ("error", "", "请求失败：" + str(e))
        try:
            d = json.loads(raw)
        except Exception:
            return ("error", "", "返回解析失败")
        data = d.get("data") or {}
        code = data.get("code")
        if code == 0:
            # 成功：从 Set-Cookie 里取 SESSDATA / bili_jct / DedeUserID
            keep = {}
            for c in cookies:
                first = (c or "").split(";", 1)[0].strip()
                if "=" in first:
                    k, v = first.split("=", 1)
                    k = k.strip()
                    if k in ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5"):
                        keep[k] = v.strip()
            if "SESSDATA" not in keep:
                return ("error", "", "登录成功但没拿到 SESSDATA，请重试")
            cookie = "; ".join(k + "=" + v for k, v in keep.items())
            return ("ok", cookie, "")
        if code == 86101:
            return ("waiting_scan", "", "还未扫码，请用 B 站 App 扫码")
        if code == 86090:
            return ("waiting_confirm", "", "已扫码，请在 B 站 App 上点确认登录")
        if code == 86038:
            return ("expired", "", "二维码已过期，请返回重新进入登录页")
        return ("error", "", str(data.get("message") or ("未知状态 " + str(code))))

    def _login_vods(self):
        """“哔哩登录”分类的列表：未登录给二维码+检查，已登录给状态+退出。
        二维码 150 秒内复用同一张（避免返回列表重进就换码、检查对不上号）。
        扫码后不用再点“检查”：进列表时先轮询缓存的二维码，扫完已确认就
        直接存 Cookie、改回已登录状态。"""
        is_login, is_vip = self._login_state()
        if is_login:
            return [{"vod_id": "login_status",
                     "vod_name": "当前已登录" + ("（大会员）" if is_vip else ""),
                     "vod_pic": "",
                     "vod_remarks": "Cookie 有效"},
                    {"vod_id": "login_logout",
                     "vod_name": "退出登录",
                     "vod_pic": "",
                     "vod_remarks": "点我清除保存的 Cookie"}]
        key, url = self._read_qr_cache()
        if key and url:
            # 有缓存的二维码：先轮询一次，扫完确认就直接登录成功
            status, cookie, _msg = self._qr_poll(key)
            if status == "ok":
                self._write_file_cookie(cookie)
                self._clear_qr_cache()
                self._login = None
                self._headers_cache = {}
                is_login, is_vip = self._login_state()
                if is_login:
                    return [{"vod_id": "login_status",
                             "vod_name": "当前已登录" + ("（大会员）" if is_vip else ""),
                             "vod_pic": "",
                             "vod_remarks": "Cookie 有效"},
                            {"vod_id": "login_logout",
                             "vod_name": "退出登录",
                             "vod_pic": "",
                             "vod_remarks": "点我清除保存的 Cookie"}]
            elif status == "expired":
                self._clear_qr_cache()
                key, url = "", ""
        if not key or not url:
            key, url = self._qr_generate()
            if key and url:
                self._write_qr_cache(key, url)
        if not key or not url:
            return [{"vod_id": "login_status",
                     "vod_name": "获取二维码失败，请返回重试",
                     "vod_pic": "",
                     "vod_remarks": "网络或接口异常"}]
        qr_img = QR_IMG.format(urllib.parse.quote(url, safe=""))
        # 二维码卡点开直接进壳内浏览器全屏看大图（列表小图和详情页海报都太小，没法扫）
        qr_action = json.dumps({"type": "browser", "url": qr_img,
                                "title": "B站扫码登录",
                                "header": {"User-Agent": UA},
                                "textZoom": 100}, ensure_ascii=False)
        return [{"vod_id": qr_action,
                 "vod_tag": "action",
                 "vod_name": "1. 点我全屏显示二维码扫码",
                 "vod_pic": qr_img,
                 "vod_remarks": "扫完确认后返回本页自动登录"},
                {"vod_id": "login_check@" + key,
                 "vod_name": "2. 检查登录状态",
                 "vod_pic": "",
                 "vod_remarks": "扫完还没自动变已登录时点我"}]

    def _login_detail(self, sid):
        """扫码登录卡片的详情页。回 {"list": [vod]}，无选集（只展示信息）。"""
        def vod(name, pic, remarks, content):
            return {"list": [{"vod_id": sid, "vod_name": name, "vod_pic": pic,
                             "vod_remarks": remarks, "vod_content": content,
                             "vod_play_from": "", "vod_play_url": ""}]}
        if sid == "login_logout":
            ok = self._delete_file_cookie()
            self._login = None
            self._headers_cache = {}
            return vod("退出登录", "",
                       "已清除" if ok else "没有已保存的 Cookie",
                       "保存的登录 Cookie 已清除。下次进哔哩合集按未登录跑，"
                       "要登录再进“哔哩登录”扫码。")
        if sid == "login_status":
            is_login, is_vip = self._login_state()
            if is_login:
                return vod("当前已登录" + ("（大会员）" if is_vip else ""),
                           "", "Cookie 有效",
                           "登录态正常。播片按账号权限给清晰度，"
                           "大会员能到更高档。想换号先点“退出登录”再重新扫码。")
            return vod("当前未登录", "", "Cookie 无效或已过期",
                       "保存的 Cookie 无效或已过期。返回“哔哩登录”重新扫码。")
        if sid.startswith("login_qr@"):
            key = sid[len("login_qr@"):]
            # 由 key 直接拼登录链接（与 generate 回的同一格式），不再重新取码
            qr_img = QR_IMG.format(urllib.parse.quote(self._qr_url(key), safe="")) if key else ""
            return vod("用 B 站 App 扫码登录", qr_img, "二维码 3 分钟内有效",
                       "1. 打开 B 站 App，扫上面的二维码。\n"
                       "2. 在 App 上点确认登录。\n"
                       "3. 回到列表，点“检查登录状态”。\n"
                       "二维码 3 分钟过期，过期了返回重新进“哔哩登录”。")
        if sid.startswith("login_check@"):
            key = sid[len("login_check@"):]
            if not key:
                return vod("检查登录状态", "", "二维码 key 为空",
                           "请返回“哔哩登录”重新获取二维码。")
            status, cookie, msg = self._qr_poll(key)
            if status == "ok":
                saved = self._write_file_cookie(cookie)
                self._clear_qr_cache()
                self._login = None
                self._headers_cache = {}
                is_login, is_vip = self._login_state()
                if is_login:
                    return vod("登录成功" + ("（大会员）" if is_vip else ""),
                               "", "Cookie 已保存" if saved else "登录成功但保存失败",
                               "登录成功，Cookie 已保存，下次进哔哩合集直接按登录态跑。"
                               if saved else
                               "登录成功，但 Cookie 文件写不进去（目录不可写），"
                               "重启后会掉登录，只能用 ext 手动贴 Cookie。")
                return vod("登录成功，但登录态校验没过", "", "请重试",
                           "已拿到 Cookie，但调 nav 校验没通过，可能网络抖动，"
                           "返回重新进“哔哩登录”看一眼状态。")
            return vod("检查登录状态", "", msg, msg + "。")
        return {}

    # ------------------------------------------------------------ 首页
    def homeContent(self, filter):
        all_classes = [{"type_id": tid, "type_name": name} for name, tid in BILI_CLASSES]
        # 排序：登录第1，演唱会第2，其他音乐类随后，老电影跟在音乐类后，
        # 沙雕动漫最后，其余保持原顺序
        music_names = ["演唱会", "音乐", "歌曲", "MV", "舞曲"]
        login_item = {"type_id": LOGIN_TID, "type_name": "🔑哔哩登录"}
        music = [c for c in all_classes if c.get("type_name") in music_names]
        music.sort(key=lambda c: 0 if c.get("type_name") == "演唱会" else 1)
        old_movie = [c for c in all_classes if c.get("type_name") == "老电影修复"]
        shadiao = [c for c in all_classes if c.get("type_name") == "沙雕动漫"]
        rest = [c for c in all_classes
                if c.get("type_name") not in music_names
                and c.get("type_name") != "老电影修复"
                and c.get("type_name") != "沙雕动漫"]
        classes = [login_item] + music + old_movie + rest + shadiao
        filters = {}
        for name, tid in BILI_CLASSES:
            rows = [
                {"key": "order", "name": "排序", "value": ORDER_FILTER},
                {"key": "duration", "name": "时长", "value": DURATION_FILTER},
            ]
            tid_items = BILI_TID.get(tid)
            if tid_items:
                rows.insert(1, {"key": "tid", "name": "分类",
                                "value": [{"n": n, "v": v} for n, v in tid_items]})
            else:
                rows.append({"key": "tid", "name": "分类",
                             "value": [{"n": "全部", "v": tid}]})
            filters[tid] = rows
        filters[LOGIN_TID] = []
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            d = self._get_json(API_POPULAR, REFERER_WWW)
            items = (d.get("data") or {}).get("list") or []
            return {"list": [self._vod_from_item(it) for it in items
                             if self._vod_from_item(it)]}
        except Exception:
            return {"list": []}

    # ------------------------------------------------------------ 分类/搜索
    def _keyword(self, tid, extend):
        """原 jar i()：tid 子筛值含 tid 子串时直接当 keyword 用。"""
        tid = tid or ""
        if not extend:
            return tid
        v = extend.get("tid")
        if v is None:
            return tid
        v = str(v).strip()
        if not v or v == tid:
            return tid
        if tid and tid in v:
            return v
        if "超清" in tid and "超清" in v and len(v) <= len(tid):
            return v
        return tid

    def _norm_order(self, extend):
        o = ""
        if extend:
            o = str(extend.get("order") or "").strip()
        if not o or o == "0":
            return "totalrank"
        return o

    def _norm_duration(self, extend):
        d = ""
        if extend:
            d = str(extend.get("duration") or "").strip()
        return d if d else "0"

    def _search(self, keyword, order, duration, page):
        url = API_SEARCH.format(urllib.parse.quote(keyword, safe=""),
                                order, duration, page)
        d = self._get_json(url, REFERER_SEARCH)
        if d.get("code") != 0:
            msg = d.get("message") or ("搜索失败 code=" + str(d.get("code")))
            raise Exception(msg)
        items = (d.get("data") or {}).get("result") or []
        out = []
        for it in items:
            # 只留视频（type 为空或 "video"）
            t = it.get("type")
            if t is not None and t != "video":
                continue
            vod = self._vod_from_item(it)
            if vod:
                out.append(vod)
        return out

    def _vod_from_item(self, it):
        try:
            bvid = it.get("bvid") or ""
            aid = it.get("aid")
            if not bvid or aid is None:
                return None
            pic = it.get("pic") or ""
            if pic.startswith("//"):
                pic = "https:" + pic
            return {
                "vod_id": bvid + "@" + str(aid),
                "vod_name": _clean_title(it.get("title") or ""),
                "vod_pic": pic,
                "vod_remarks": str(it.get("duration") or ""),
            }
        except Exception:
            return None

    def categoryContent(self, tid, pg, filter, extend):
        tid = (tid or "").strip()
        page = str(pg or "1").strip() or "1"
        # 扫码登录分类：不走搜索，直接给登录列表；只第 1 页出两张卡，
        # 第 2 页起回空，否则壳子一翻页就把同一张卡又追加一遍（满屏重复）
        if tid == LOGIN_TID:
            return {"list": self._login_vods() if page == "1" else []}
        # WBI 路（tid 以 /{pg} 结尾，UP 主空间）：当前配置走不到，留空
        if tid.endswith("/{pg}"):
            return {"list": []}
        if not isinstance(extend, dict):
            extend = {}
        keyword = self._keyword(tid, extend)
        order = self._norm_order(extend)
        duration = self._norm_duration(extend)
        try:
            lst = self._search(keyword, order, duration, page)
        except Exception:
            lst = []
        # 第 1 页空再试一次
        if not lst and page == "1":
            try:
                lst = self._search(keyword, order, duration, page)
            except Exception:
                lst = []
        # 含“相声”且 ≤6 字时，keyword 后拼 " 相声" 再试一次
        if not lst and "相声" in keyword and len(keyword) <= 6:
            try:
                lst = self._search(keyword + " 相声", order, duration, page)
            except Exception:
                lst = []
        return {"list": lst}

    def searchContent(self, key, quick, pg="1"):
        # 原 jar：直接调 categoryContent(key, pg, True, {})，quick 忽略
        return self.categoryContent(key, pg, True, {})

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        # 壳子传的是 List<String>（SiteApi 用 Arrays.asList(id)），取首元素；兼容直接传字符串。
        try:
            sid = ids[0] if isinstance(ids, (list, tuple)) else ids
        except Exception:
            sid = ""
        sid = (sid or "").strip() if isinstance(sid, str) else str(sid or "").strip()
        # 扫码登录的卡片（login_qr@key / login_check@key / login_status / login_logout）
        if sid.startswith("login_"):
            return self._login_detail(sid)
        parts = sid.split("@")
        if len(parts) < 2:
            return {}
        bvid, aid = parts[0].strip(), parts[1].strip()
        try:
            view = self._get_json(API_VIEW.format(aid), REFERER_WWW)
        except Exception:
            return {}
        if view.get("code") != 0:
            return {}
        data = view.get("data") or {}
        cid = data.get("cid")
        # 播放探测：拿 accept_quality / accept_description
        qn_list, desc_list = [], []
        probe_msg = ""
        if cid:
            try:
                p = self._get_json(API_PLAYURL.format(aid, cid, 127), REFERER_WWW)
                if p.get("code") == 0:
                    pd = p.get("data") or {}
                    aq = pd.get("accept_quality") or []
                    ad = pd.get("accept_description") or []
                    qn_list = [int(x) for x in aq]
                    desc_list = [str(x) for x in ad]
                else:
                    probe_msg = p.get("message") or ""
            except Exception as e:
                probe_msg = str(e)
        # 按合理版过滤清晰度（原 jar 写反，已修正；durl 路未登录能到 720P）
        is_login, is_vip = self._login_state()
        if not is_login:
            cap = 64
        elif not is_vip:
            cap = 80
        else:
            cap = None
        pairs = []
        for i, qn in enumerate(qn_list):
            if cap is not None and qn > cap:
                continue
            desc = desc_list[i] if i < len(desc_list) else str(qn)
            pairs.append((qn, desc))
        if not pairs:
            pairs = [(64, "720P"), (32, "480P"), (16, "360P")]
        qn_str = ":".join(str(q) for q, _ in pairs)
        desc_str = ":".join(d for _, d in pairs)
        # remarks：按合理版（原 jar 写反，已修正）
        duration = data.get("duration")
        if isinstance(duration, (int, float)):
            remarks = str(int(duration // 60)) + "分鐘"
        else:
            remarks = str(duration or "")
        if probe_msg:
            remarks = "需登录Cookie:" + probe_msg
        elif not is_login:
            remarks = "未登录B站，请在哔哩｜配置登录"
        owner = data.get("owner") or {}
        vod = {
            "vod_id": sid,
            "vod_name": data.get("title") or "",
            "vod_pic": data.get("pic") or "",
            "vod_type_name": data.get("tname") or "",
            "vod_content": data.get("desc") or "",
            "vod_director": (owner.get("name") or ""),
            "vod_remarks": remarks,
        }
        # 分 P（B站）+ 相关视频（相关），选集 id：aid+cid+qn列表+描述列表
        play_from = []
        play_url = []
        eps = []
        for pg in (data.get("pages") or []):
            p_cid = pg.get("cid")
            if p_cid is None:
                continue
            eps.append(str(pg.get("part") or "") + "$" + str(aid) + "+" + str(p_cid)
                       + "+" + qn_str + "+" + desc_str)
        if eps:
            play_from.append("天扬出品")
            play_url.append("#".join(eps))
        rel = []
        try:
            r = self._get_json(API_RELATED.format(bvid), REFERER_WWW)
            items = r.get("data") or []
            for it in items:
                r_aid = it.get("aid")
                r_cid = it.get("cid")
                if r_aid is None or r_cid is None:
                    continue
                rel.append(str(it.get("title") or "") + "$" + str(r_aid) + "+"
                           + str(r_cid) + "+" + qn_str + "+" + desc_str)
        except Exception:
            pass
        if rel:
            play_from.append("相关")
            play_url.append("#".join(rel))
        vod["vod_play_from"] = "$$$".join(play_from)
        vod["vod_play_url"] = "$$$".join(play_url)
        return {"list": [vod]}

    # ------------------------------------------------------------ 播放
    def _durl(self, aid, cid, qn):
        """playurl fnval=1 取 durl 直链（单段 mp4）；返回 (url, size字节)。
        拿不到回 ("", 0)。"""
        url = ("https://api.bilibili.com/x/player/playurl?avid={}&cid={}&qn={}"
               "&fnval=1&fnver=0&fourk=1&_={}").format(
                   aid, cid, qn, int(time.time() * 1000))
        try:
            p = self._get_json(url, REFERER_WWW)
        except Exception:
            return "", 0
        if p.get("code") != 0:
            return "", 0
        durl = (p.get("data") or {}).get("durl") or []
        if not durl:
            return "", 0
        d0 = durl[0] or {}
        try:
            size = int(d0.get("size") or 0)
        except Exception:
            size = 0
        return (d0.get("url") or ""), size

    # 超长视频单文件 mp4 超过这个体积时，播片器起播慢、看着像卡住；
    # 改走 MPD 分段流（未登录只有 480P/360P，但能立刻起播）。
    BIG_FILE = 500 * 1024 * 1024

    def _proxy_base(self):
        """壳子本地代理裸基址：getProxyUrl() 返回“基址?do=py”，剥掉后缀。"""
        try:
            u = self.getProxyUrl(True) or ""
        except Exception:
            return ""
        if u.endswith("?do=py"):
            u = u[:-len("?do=py")]
        return u.strip()

    def _mpd_url(self, aid, cid, qn):
        base = self._proxy_base()
        if not base:
            return ""
        # 带 siteKey 按站路由，不依赖 recent 指针
        site_key = ""
        try:
            site_key = getattr(self, "siteKey", "") or ""
        except Exception:
            site_key = ""
        sep = "&" if "?" in base else "?"
        url = base + sep + "do=py"
        if site_key:
            url += "&siteKey=" + urllib.parse.quote(str(site_key), safe="")
        return (url + "&aid=" + str(aid) + "&cid=" + str(cid)
                + "&qn=" + str(qn) + "&type=mpd")

    def playerContent(self, flag, id, vipFlags):
        # 已登录走 MPD 代理（DASH，能到 1080P/4K）；未登录走 durl 直链（最高 720P）。
        pid = (id or "").strip()
        header = json.dumps(self._headers(REFERER_WWW))
        if not pid or "+" not in pid:
            return {"parse": 0, "url": "", "header": header}
        seg = pid.split("+")
        if len(seg) < 4:
            return {"parse": 0, "url": "", "header": header}
        aid, cid = seg[0].strip(), seg[1].strip()
        qns = [x for x in (seg[2] or "").split(":") if x.strip()] or ["64"]
        descs = [x for x in (seg[3] or "").split(":") if x.strip()] or ["720P"]
        is_login, _ = self._login_state()
        if is_login:
            urls = []
            n = min(len(qns), len(descs))
            for i in range(n):
                mpd = self._mpd_url(aid, cid, qns[i])
                if not mpd:
                    continue
                urls.append(descs[i])
                urls.append(mpd)
            if urls:
                return {
                    "parse": 0,
                    "url": urls,
                    "header": header,
                    "format": "application/dash+xml",
                    "danmaku": API_DM.format(cid),
                }
            # MPD 基址拿不到，退回 durl
        url = ""
        big = False
        for qn in qns:
            url, sz = self._durl(aid, cid, qn)
            if url:
                big = sz > self.BIG_FILE
                break
        if not url:
            # 兜底再试 64/32/16
            for qn in ("64", "32", "16"):
                if qn in qns:
                    continue
                url, sz = self._durl(aid, cid, qn)
                if url:
                    big = sz > self.BIG_FILE
                    break
        if url and big:
            # 超大单文件改走 MPD 分段流，立刻能起播（未登录 480P/360P）
            mpd = self._mpd_url(aid, cid, "32")
            if mpd:
                return {
                    "parse": 0,
                    "url": mpd,
                    "header": header,
                    "format": "application/dash+xml",
                    "danmaku": API_DM.format(cid),
                }
        return {
            "parse": 0,
            "url": url,
            "header": header,
            "danmaku": API_DM.format(cid),
        }

    # ------------------------------------------------------------ 本地代理（MPD）
    def localProxy(self, param):
        try:
            params = json.loads(param) if isinstance(param, str) else (param or {})
        except Exception:
            params = {}
        aid = str(params.get("aid") or "").strip()
        cid = str(params.get("cid") or "").strip()
        qn = str(params.get("qn") or "").strip()
        ptype = str(params.get("type") or "").strip()
        err_ct = "text/plain; charset=utf-8"
        if ptype != "mpd" or not aid or not cid or not qn:
            return [400, err_ct, "missing aid/cid/qn"]
        try:
            p = self._get_json(API_PLAYURL.format(aid, cid, qn), REFERER_WWW)
        except Exception as e:
            return [502, err_ct, "playurl失败 code=" + str(e)]
        if p.get("code") != 0:
            msg = p.get("message") or ("playurl失败 code=" + str(p.get("code")))
            return [502, err_ct, msg]
        dash = (p.get("data") or {}).get("dash") or {}
        # 视频轨：id==qn，优先 avc(H.264)，其次第一条
        video = None
        for v in (dash.get("video") or []):
            if str(v.get("id")) == qn:
                if (v.get("codecs") or "").startswith("avc"):
                    video = v
                    break
                if video is None:
                    video = v
        # 音频轨：按 30280 > 30232 > 30216 取
        audio = None
        audios = {str(a.get("id")): a for a in (dash.get("audio") or [])}
        for aid_key in AUDIO_PRIORITY:
            if str(aid_key) in audios:
                audio = audios[str(aid_key)]
                break
        if video is None or audio is None:
            return [502, err_ct, "无DASH音视频轨，请在哔哩｜配置登录Cookie"]
        try:
            duration = dash.get("duration")
            minbuf = dash.get("minBufferTime")
            mpd = MPD_TEMPLATE.format(
                duration=int(duration) if duration is not None else 0,
                minbuf=(minbuf if minbuf is not None else 1.5),
                video=self._adapt(video, True),
                audio=self._adapt(audio, False),
            )
        except Exception as e:
            return [502, err_ct, "proxy error: " + str(e)]
        return [200, "application/dash+xml", mpd]

    def _adapt(self, media, is_video):
        sb = media.get("SegmentBase") or media.get("segment_base") or {}
        init_range = sb.get("Initialization") or sb.get("initialization") or ""
        index_range = sb.get("indexRange") or sb.get("index_range") or ""
        mime = media.get("mimeType") or media.get("mime_type") or ""
        ctype = mime.split("/")[0] if "/" in mime else mime
        mid = media.get("id")
        codecid = media.get("codecid")
        if is_video:
            extra = ("height='{h}' width='{w}' frameRate='{f}' sar='{s}'".format(
                h=media.get("height", ""), w=media.get("width", ""),
                f=media.get("frameRate") or media.get("frame_rate") or "",
                s=media.get("sar") or ""))
        else:
            # 原 jar 把标称码率当 sampleRate 用，照搬（实测可播）
            sr = AUDIO_BANDWIDTH.get(int(mid), 0) if str(mid).isdigit() else 0
            extra = "numChannels='2' sampleRate='{sr}'".format(sr=sr)
        return ADAPT_TEMPLATE.format(
            ctype=ctype,
            rid="{}_{}".format(mid, codecid),
            bw=media.get("bandwidth") or media.get("bandWidth") or "",
            codecs=media.get("codecs") or "",
            mime=mime,
            extra=extra,
            sap=media.get("startWithSap") if media.get("startWithSap") is not None
                else media.get("start_with_sap", ""),
            baseurl=_xml_escape(media.get("baseUrl") or media.get("base_url") or ""),
            indexrange=index_range,
            init=init_range,
        )
