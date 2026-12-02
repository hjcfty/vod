# -*- coding: utf-8 -*-
"""
虎牙直播 —— TVBox Python 源（零额外依赖，不需要 drpy2.min.js）

由 虎牙直播.js（drpy2 规则）解析改写。协议（2026-10-23 实测）：

  1) 分类列表  GET https://www.huya.com/cache.php?m=LiveList&do=getLiveListByPage
                &gameId={分类或筛选项}&tagAll=0&page={页码}
     → data.datas[]（profileRoom / roomName / nick / screenshot / totalCount），data.totalPage 给真分页。
  2) 房间详情  GET https://mp.huya.com/cache.php?m=Live&do=profileRoom&roomid={房间号}
     → data.liveStatus（ON=在播）、data.stream.baseSteamInfoList[]（每个 CDN 一条：
       sCdnType / sStreamName / sFlvUrl）、data.profileInfo.uid / nick。
  3) 播放地址  源侧自己算签名，拼 HTTP-FLV 直链（parse:0 直出，不经中转）：
       wsTime   = hex(now + 21600)                                  # 6 小时有效
       ss       = md5(seqid + '|' + ctype + '|' + t)
       wsSecret = md5('DWq8BcJ3h6DJt6TY_' + uid + '_' + sStreamName + '_' + ss + '_' + wsTime)
       https://{CDN 域名}/src/{sStreamName}.flv
         ?wsSecret=..&wsTime=..&ctype=huya_adr&seqid=..&uid=..&fs=bgct&ver=1&t=102&ratio={画质}
     ★ 原 js 只给 ratio=0（原画）：实测原画码率 8~20 Mbps，手机/4G 上必然卡顿甚至断流。
       本源给 4 档可切：原画(0) / 超清4M(4000) / 高清2M(2000) / 流畅500K(500)
       （ratio=1000 服务端 404，不存在这一档，勿加）
  4) 搜索      GET https://search.cdn.huya.com/?m=Search&do=getSearchContent&q={关键词}
                &uid=0&v=4&typ=-5&livestate=0&rows=40&start={偏移}
     → response['3'].docs[]（在播房间）+ numFound（总数⇒真分页）。
  5) 推荐位    GET .../cache.php?...&gameId=2168&page=1（原 js 的 homeUrl）

说明：
  · 每个房间给两条「播放源」：主 CDN(AL) / 备用 CDN(HS)，每条内含 4 档画质可原地切换；
  · 原 js 会跳过 TX 系 CDN（实测确有不稳），本源同样跳过；
  · ★ 直链怎么验的：交付前在外部实测（前 4 字节 `FLV\\x01`、Content-Type `video/x-flv`、各档稳态码率）。
    本源**刻意不实现** _probe_media / _validate_media 这类「在源里同步读一下直播流」的校验 ——
    MT 代跑日志实测：壳端对直播流做 read 会**阻塞 90 秒以上**（本地只要 1 秒），详情页会一直转圈；
    这与项目规则 B21「短时效 / 直播地址不做同步探测」一致。
  · ★ 标题字段坑位：列表接口 `roomName`、搜索接口 `game_roomName` 都**经常是空串**，
    真标题实际在 `introduction`（列表）与 `game_introduction`（搜索）里；
    回退顺序：roomName → introduction / game_introduction → nick → 游戏名。
  · 签名时间戳在点开房间时生成（6 小时有效），不缓存、不落盘，全程直链播放。

# ============================ 订阅（自愈式自我修改） ============================
本源带「自我修改」能力：第一个分类「⭐我的订阅」的内容，**写在源文件自己里面**
（就是下面那对 HUYA-SUBS-BEGIN / END 锚点之间的 HUYA_SUBS 列表）。
· 订阅入口：任意直播间详情页**第一条线路的最后一个选集**「⭐订阅 / ⭐取消订阅」——
  一个按钮，未订阅显示「⭐订阅」、已订阅显示「⭐取消订阅」，点一下即生效（不跳播放器、不二次确认）。
· ★ 绝不让动作项成为「默认项」（v3 实测踩坑后定稿）：
  ① 结构上——动作项只能当**选集**，绝不单独成一条**线路**。壳会记住上次选中的线路，
     一旦单独成线，重进该房间时会默认停在它上面并**自动执行**，用户连切线路的时间都没有
     （表现为：进已订阅的房间 → 被自动取消 → 又被踢回首页）；
  ② 位置上——动作项排在**第 1 条线路的选集末尾**，壳默认选中第 1 条线路、自动播第 1 个选集（原画），
     动作项只有用户主动点才触发；备用线路干脆不放按钮，越干净越安全；
  ③ 兜底上——详情页返回后 1.5 秒内到达的动作一律忽略（壳自动执行必然在几百毫秒内到；
     真人至少要「点开页面 → 看一眼 → 再点一下」），提示「稍等一秒再点」；
  ④ 未开播房间也一样：唯一一条线路的第一个选集是「未开播」（不可播占位），动作项排它后面。
· 写回机制：定位所有同名副本（固定文件名 虎牙直播.py，扫 /storage/emulated/0 内 5 层）→
  逐份四道闸（锚点存在 → compile 通过 → AST 结构校验 → tmp+rename 原子替换）→ 命中几份写几份；
  任一份都写不进就**明确报错**（不落 JSON 旁路，保证"一个文件带全部订阅"）。
· 订阅项里存 **房间名（标题）+ 主播昵称**：列表标题显示房间名、副标题显示主播昵称；
  房间号做唯一键；列表按订阅先后倒序（新的在前）。
· ★ 名字固定不变（用户 2026-10-24 定）：订阅那一刻存下的**房间名 + 主播名**就是永久显示值，
  之后不管直播间改名还是换标题，**都不会被自动改写**（进详情只读不写）。
  原因：订阅看的是「这个主播」，名字只是标签，用户自己清楚该主播平常播什么。
  要更新名字只有一条路：取消订阅 → 重新订阅（即取当下的名字）。
· 不联网、不登录、不写别的文件；换机/复制源文件即带走订阅。
· ★ 首页就是订阅（用户 2026-10-24 定）：首页那块「站点推荐」不再拉虎牙推荐位，
  直接显示「⭐我的订阅」—— 0 网络请求、秒开；配合「点完就刷新」，点一下订阅回到首页就是它。
  原推荐位（颜值 gameId=2168）的恢复写法留在 homeVideoContent() 里，一行就能切回。
· ★ 点完就退出（用户 2026-10-24 定）：点「订阅 / 取消订阅」成功后，源自己动手——
  0.20 秒后关掉播放页与详情页（反射 ActivityThread.mActivities 逐个 finish，主界面不动），
  0.70 秒后让壳重载当前源（在 Activity 上找 refresh / reload 类无参方法并调用）。
  这两步**只在 Chaquopy 类壳（宝盒）有效**，且全程 try/except：换到别的壳、或取不到 Activity 时
  静默跳过，退回「壳只显示一句提示」的老行为 —— 订阅数据在写盘那步就已经落好了，不受影响。
· ★ 交付命名例外（用户 2026-10-24 授权）：本源属于自愈类（订阅数据写在文件里，改名＝丢订阅），
  因此**不论改动修复多少版本，一律交付为 虎牙直播.py，不加 +1/+2，旧版本默认删除**。
"""
import ast
import hashlib
import json
import os
import time
import urllib.parse

import requests
from base.spider import Spider

# ===== HUYA-SUBS-BEGIN（勿删｜订阅数据区，由源自己读写）=====
HUYA_SUBS = [
    {"r": "607911", "t": "【预言】狙神4排欢乐带妹妹", "n": "忆玖-一晨【狙神】", "p": "http://live-cover.msstatic.com/huyalive/1199517266693-1199517266693-5245834868780171264-2399034656842-10057-A-0-1-imgplus/20261106035651.jpg"},
    {"r": "11342412", "t": "【周星星】星爷经典不间断", "n": "周星星", "p": "http://live-cover.msstatic.com/huyalive/1394575534-1394575534-5989656310331736064-2789274524-10057-A-0-1/20261024165557.jpg"},
    {"r": "11352940", "t": "康熙大帝的传奇一生", "n": "Wang-我的女人", "p": "http://live-cover.msstatic.com/huyalive/1448737923-1448737923-6222281999759966208-2847699110-10057-A-0-1/20261024165826.jpg", "top": 1793012500},
    {"r": "11342384", "t": "新水浒传·在下正是西公子！", "n": "鱼塘塘主张年年", "p": "http://live-cover.msstatic.com/huyalive/1394565188-1394565188-5989611874600091648-2789253832-10057-A-0-1/20261026175751.jpg"},
    {"r": "14363949", "t": "【YES小哥】《天天吃吃吃吃吃，吃个头》", "n": "YeShi小哥", "p": "https://tx-live-cover.msstatic.com/huyalive/94525224-2656999522-11411726052477632512-3724460598-10057-A-0-1/20261026175827.jpg?sign=AOpn4IHaxzxaBRFW1KAqOlZTfsVhPTEyNTM0OTg3MDEmYj1odXlhLXNjcmVlbnNob3RzLXJldmlldy0xMjUzNDk4NzAxJms9QUtJRFFpcTNSbEJtV0p6ZUxKTVZrMklWdVEybm1pY2RkRWdEJmU9MTgwODU2MDcwNyZ0PTE3OTMwMDg3MDcmcj0xMjM0NTY3OCZmPS9odXlhbGl2ZS85NDUyNTIyNC0yNjU2OTk5NTIyLTExNDExNzI2MDUyNDc3NjMyNTEyLTM3MjQ0NjA1OTgtMTAwNTctQS0wLTEvMjAyNjEwMjYxNzU4MjcuanBn"},
    {"r": "11336726", "t": "大家好 我曾小咸又回来啦", "n": "武林萌主唐小姐", "p": "http://live-cover.msstatic.com/huyalive/1388474069-1388474069-5963450717699047424-2777071594-10057-A-0-1/20261026190053.jpg", "top": 1793012491},
    {"r": "21674665", "t": "香港电影第一反派李子雄，仙人之下我无敌，仙人之上一换一", "n": "非凡武林", "p": "https://tx-live-cover.msstatic.com/huyalive/1279520922847-1279520922847-16817528283867381760-2559041969150-10057-A-0-1/20261026192618.jpg?sign=VEAfRLFyajYsTKvZD0D26YQUMpthPTEyNTM0OTg3MDEmYj1odXlhLXNjcmVlbnNob3RzLXJldmlldy0xMjUzNDk4NzAxJms9QUtJRFFpcTNSbEJtV0p6ZUxKTVZrMklWdVEybm1pY2RkRWdEJmU9MTgwODU2NTk3OCZ0PTE3OTMwMTM5Nzgmcj0xMjM0NTY3OCZmPS9odXlhbGl2ZS8xMjc5NTIwOTIyODQ3LTEyNzk1MjA5MjI4NDctMTY4MTc1MjgyODM4NjczODE3NjAtMjU1OTA0MTk2OTE1MC0xMDA1Ny1BLTAtMS8yMDI2MTAyNjE5MjYxOC5qcGc=", "top": 1793014016},
    {"r": "29982677", "t": "天龙1：乔峰登场便是满级，降龙掌力祭出十八条金龙，力挽狂澜", "n": "非凡武林2", "p": "https://tx-live-cover.msstatic.com/huyalive/1239543150755-1239543150755-11135001245171843072-2479086424966-10057-A-0-1/20261026192625.jpg?sign=PEV9DO//KiIRzejT/xkx+IUxmnJhPTEyNTM0OTg3MDEmYj1odXlhLXNjcmVlbnNob3RzLXJldmlldy0xMjUzNDk4NzAxJms9QUtJRFFpcTNSbEJtV0p6ZUxKTVZrMklWdVEybm1pY2RkRWdEJmU9MTgwODU2NTk4NSZ0PTE3OTMwMTM5ODUmcj0xMjM0NTY3OCZmPS9odXlhbGl2ZS8xMjM5NTQzMTUwNzU1LTEyMzk1NDMxNTA3NTUtMTExMzUwMDEyNDUxNzE4NDMwNzItMjQ3OTA4NjQyNDk2Ni0xMDA1Ny1BLTAtMS8yMDI2MTAyNjE5MjYyNS5qcGc=", "top": 1793014026},
    {"r": "16028551", "t": "《牧马人》你要老婆不要？那个年代爱情纯粹、有信仰、有希望", "n": "扁豆看电影", "p": "https://v-huya-img2.msstatic.com/process/1734513129411/690777383/99.jpg", "top": 1793016706},
    {"r": "13303478", "t": "越狱小队首战，全程紧张到窒息！美剧《越狱》第一季12-15集", "n": "阿斗归来了", "p": "http://live-cover.msstatic.com/huyalive/94525224-2583571962-11096357083652554752-3503038830-10057-A-0-1/20261026201139.jpg", "top": 1793016754},
    {"r": "17269326", "t": "【鬼灭第三季06】炭治郎单挑上弦之六？不论如何，我都要赢！", "n": "狗哥吃火锅", "p": "https://v-huya-img2.msstatic.com/process/1770039218705/1094082888/99.jpg", "top": 1793017998},
    {"r": "21059624", "t": "斑：我把你当兄弟！你捅我？！——主线44", "n": "狗哥吃火锅2", "p": "http://live-cover.msstatic.com/huyalive/1099531752812-1099531752812-86436371450822656-2199063629080-10057-A-0-1/20261026203302.jpg", "top": 1793018007},
    {"r": "16162176", "t": "史上最骚最燃解说！进来一起燃！", "n": "哀是麦子的球迷", "p": "http://v-huya-img2.msstatic.com/screenshot/2411/968379762/99.jpg", "top": 1793018340},
    {"r": "11342386", "t": "成龙经典武打动作片", "n": "偷心大盗ヽ龍宝", "p": "http://live-cover.msstatic.com/huyalive/1394565191-1394565191-5989611887484993536-2789253838-10057-A-0-1/20261026204340.jpg", "top": 1793018668},
    {"r": "11352903", "t": "si神来了系列  好怕怕", "n": "胖次过肩摔", "p": "https://tx-live-cover.msstatic.com/huyalive/1423782074-1423782074-6115097444461051904-2847687604-10057-A-0-1/20261026204410.jpg?sign=Bds2PZYxrD1xzsg7qZ8ZnupUk8FhPTEyNTM0OTg3MDEmYj1odXlhLXNjcmVlbnNob3RzLXJldmlldy0xMjUzNDk4NzAxJms9QUtJRFFpcTNSbEJtV0p6ZUxKTVZrMklWdVEybm1pY2RkRWdEJmU9MTgwODU3MDY1MCZ0PTE3OTMwMTg2NTAmcj0xMjM0NTY3OCZmPS9odXlhbGl2ZS8xNDIzNzgyMDc0LTE0MjM3ODIwNzQtNjExNTA5NzQ0NDQ2MTA1MTkwNC0yODQ3Njg3NjA0LTEwMDU3LUEtMC0xLzIwMjYxMDI2MjA0NDEwLmpwZw==", "top": 1793018706},
    {"r": "11352946", "t": "成龍历险记·社会我阿福乌鸦坐飞机", "n": "老司机", "p": "http://live-cover.msstatic.com/huyalive/1423787836-1423787836-6115122192062611456-2847699128-10057-A-0-1/20261026204614.jpg", "top": 1793018845},
    {"r": "30627334", "t": "雍正王朝，年羹尧四爷八爷抢皇位李卫当官", "n": "偶看见常威在打来福", "p": "http://live-cover.msstatic.com/huyalive/1199652466064-1199652466064-5826511745664942080-2399305055584-10057-A-0-1/20261026204709.jpg", "top": 1793018865},
    {"r": "17693860", "t": "荒野挨饿德三天饿九顿", "n": "39为菜", "p": "http://live-cover.msstatic.com/huyalive/1199511935666-1199511935666-5222938282161078272-2399023994788-10057-A-0-1/20261026204803.jpg", "top": 1793018904},
    {"r": "20985807", "t": "原始技术·小哥徒手建造温馨家园", "n": "ByDiy", "p": "http://live-cover.msstatic.com/huyalive/1099531752668-1099531752668-86435752975532032-2199063628792-10057-A-0-1/20261026204800.jpg"},
    {"r": "660002", "t": "【预告】27日北京JDG vs 广州TTG KPL年度总决赛淘汰赛", "n": "王者荣耀赛事", "p": "http://live-cover.msstatic.com/huyalive/78941969-2558924260-10990496009641000960-3143878788-10057-A-0-1-imgplus/20261026204859.jpg"},
    {"r": "660164", "t": "2027KPL资格赛", "n": "王者荣耀甲级职业联赛", "p": "https://anchorpost.msstatic.com/cdnimage/anchorpost/1051/e3/e82730b8f47f8718299bbf676a5f34_2336_1789627870.jpg?spformat=png,webp"},
]
# ===== HUYA-SUBS-END =====

WEB_HOST = "https://www.huya.com"
MP_HOST = "https://mp.huya.com"
SEARCH_HOST = "https://search.cdn.huya.com"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15"

# 画质档（ratio 实测有效值；1000 服务端 404，勿加）
QUALITIES = [("原画", "0"), ("超清4M", "4000"), ("高清2M", "2000"), ("流畅500K", "500")]

# 两条播放源分别取哪个 CDN（原 js 跳过 TX 系）
CDN_MAIN = "AL"
CDN_BACKUP = "HS"

# 签名常量（原 js 里的魔数，注意结尾带下划线）
WS_CONST = "DWq8BcJ3h6DJt6TY_"

# 分类（与原 js class_name / class_url 一字不差，顺序不变）
CATEGORIES = [("娱乐", "8"), ("网游", "1"), ("单机", "2"), ("手游", "3")]

# ---------------- 订阅相关常量 ----------------
SUBS_TID = "subs"                        # 「我的订阅」分类的 type_id
SUBS_CATE_NAME = "⭐我的订阅"            # 分类显示名
SUBS_LINE_NAME = "⭐订阅管理"            # 详情页里当按钮用的线路名
SUBS_ACT_PREFIX = "hyact:"               # 动作串前缀（壳把整串交给 playerContent / action）

# ★ 指纹标识（字面量，勿改）：多副本定位靠它，改了就再也找不到自己
SUBS_SELF_ID = "huya-live-subself-6f3a91"
# ★ 固定文件名（勿改）：定位的唯一依据（不用 __file__，壳端不可靠）
SUBS_FILENAME = "虎牙直播.py"

# 扫描范围：/storage/emulated/0 内 5 层（实测 927 目录 / 6942 文件 / 1.7 秒，会话级缓存只扫一次）
SUBS_SCAN_ROOT = "/storage/emulated/0"
SUBS_SCAN_DEPTH = 5
SUBS_SCAN_MAX_DIRS = 30000

# 模块级状态（不落盘）
SUBS_PATHS_CACHE = []      # 定位命中的副本路径（会话级缓存）
LAST_DETAIL = {}           # 房间号 -> (房间名, 主播昵称, 头像)，订阅时直接取，免二次请求
LAST_DETAIL_MAX = 300
_SHELL_REFS = []           # 壳交互用的 Timer / Runnable 引用，防止被 GC 提前回收
_DETAIL_TS = {}            # 房间号 -> 最近一次进详情页的时间戳（防壳端「自动执行动作项」）
_ACT_GUARD_SEC = 1.5       # 详情页返回后这段时间内到达的订阅动作一律忽略（正常人点不了这么快）

# 空订阅时给的说明卡（点开看说明，不当真去请求虎牙）
HELP_CARDS = [
    ("hyhelp:1", "① 先去任意分类点开一个直播间"),
    ("hyhelp:2", "② 在「选集」最后点「⭐订阅」"),
    ("hyhelp:3", "③ 回到这里就能看到他了"),
    ("hyhelp:4", "不看了：再进那间点「⭐取消订阅」"),
]


# 筛选（与原 js filter 完全对齐：key=cateId，值=虎牙二级分类 gameId）
FILTER_DATA = {
    "1": [
        ("英雄联盟", "1"), ("CS2", "862"), ("穿越火线", "4"), ("lol云顶之弈", "5485"), ("无畏契约", "5937"), ("CFHD", "6079"), ("逆战", "135"), ("炉石传说", "393"),
        ("问道", "107"), ("命运方舟", "3058"), ("QQ飞车", "9"), ("星际争霸", "5"), ("网游竞技", "100023"), ("射击综合游戏", "100141"), ("暴雪专区", "100043"), ("彩虹岛Online", "683"),
        ("剑灵", "897"), ("军事游戏", "100133"), ("冒险岛", "2243"), ("暗黑破坏神", "1123"), ("诛仙3", "1646"), ("热血江湖", "387"), ("英魂之刃", "1830"), ("武林外传一世琴缘", "1661"),
        ("神武4电脑版", "3227"), ("龙之谷", "15"), ("炉石战棋", "5751"), ("御龙在天", "675"), ("逆水寒", "2952"), ("千年3", "878"), ("永恒之塔", "446"), ("体育游戏", "100135"),
        ("寻仙", "734"), ("战舰世界", "1947"), ("QQ三国", "1090"), ("流放之路", "427"), ("反恐精英Online", "1918"), ("反恐行动online", "861"), ("征途", "2715"), ("战争雷霆", "624"),
        ("丝路传说2", "1026"), ("星际战甲", "627"), ("NBA2KOL系列", "3959"), ("九阴真经", "1009"), ("跑跑卡丁车", "162"), ("诛仙世界", "7749"), ("QQ华夏", "1878"), ("天涯明月刀", "1219"),
        ("大话西游：归来", "8239"), ("荒野行动PC版", "3185"), ("新剑侠情缘", "586"), ("剑网3", "900"), ("生死狙击2", "6091"), ("全球使命", "939"), ("梦想世界3", "486"), ("枪神纪", "496"),
        ("新天龙八部", "5671"), ("铁甲雄兵", "2765"), ("神泣", "2531"), ("斗战神", "591"), ("造梦西游OL", "6815"), ("天堂", "1966"), ("大话西游2", "2975"), ("使命召唤：战区", "5911"),
        ("希望OL", "1161"), ("极光世界 弑神传", "514"), ("守望先锋归来", "2174"), ("QQ自由幻想", "1862"), ("命运2", "2942"), ("奇迹世界2", "766"), ("生死狙击", "2471"), ("天翼决", "779"),
        ("QQ幻想", "2419"), ("新飞飞(FlyFF)", "1582"), ("刀剑英雄", "915"), ("FIFA Online系列", "100079"), ("全球使命3", "2953"), ("完美端游系列", "3034"), ("战意", "2599"), ("泡泡堂", "440"),
        ("赛尔号", "2755"), ("大唐无双零", "1584"), ("QQ炫舞", "2440"), ("007：传奇", "1135"), ("天下", "1597"), ("天谕", "1899"), ("新倩女幽魂", "1579"), ("传世无双", "984"),
        ("剑侠世界", "903"), ("Warhaven", "9053"), ("诺亚传说", "190"), ("新挑战", "583"), ("超激斗梦境", "5691"), ("QQ音速", "1085"), ("征途2", "677"), ("征程", "678"),
        ("蜀门", "4711"), ("完美世界：诸神之战", "7217"), ("战之刃：幸存者", "8627"), ("黎明之光", "41"), ("天命西游", "1086"), ("炫舞时代", "3353"), ("荣誉空间", "225"), ("卡拉彼丘", "9073"),
        ("成吉思汗怀旧版", "640"), ("英雄年代3", "1232"), ("天书奇谈", "2225"), ("劲舞团", "2420"), ("远征Online梦想版", "142"), ("奇迹：传奇", "3917"), ("封印者", "2294"), ("上古世纪", "1046"),
        ("梦幻诛仙2", "488"), ("TERA Online", "1072"), ("倚天Ⅱ", "959"), ("街头篮球", "206"), ("永恒轮回：无限", "7847"), ("火线精英", "2550"), ("忍者村大战2", "2369"), ("领地人生", "2282"),
        ("仙侠世界", "995"), ("洛奇英雄传", "432"), ("KARDS", "8261"), ("无限法则", "3189"), ("全面战争：竞技场", "5901"), ("自由篮球", "243"), ("FC Online4", "3683"), ("战地之王", "618"),
        ("古剑奇谭OL", "1892"), ("QQ仙侠传", "2291"), ("300英雄", "1132"),
    ],
    "2": [
        ("天天吃鸡", "2793"), ("永劫无间", "6219"), ("主机游戏", "100032"), ("猛兽派对", "6165"), ("互动点播", "5907"), ("我的世界", "1732"), ("方舟", "1997"), ("单机热游", "100002"),
        ("怀旧游戏", "100125"), ("逃离塔科夫", "3493"), ("俄罗斯钓鱼4", "5495"), ("部落：上升", "1318"), ("Dark and Darker", "7905"), ("The Front", "9497"), ("Apex英雄", "5011"), ("生化危机4重制版", "8013"),
        ("DayZ独立版", "1125"), ("星空", "7857"), ("互动剧游", "6919"), ("艾尔登法环", "5801"), ("恐惧之间", "6679"), ("SCUM", "4245"), ("Dread Hunger", "7601"), ("塞尔达传说：王国之泪", "7883"),
        ("欧洲卡车模拟", "475"), ("洛克王国", "2864"), ("卧龙：苍天陨落", "7859"), ("无人深空", "2566"), ("帝国神话", "6821"), ("饥荒", "74"), ("森林之子", "7943"), ("星球大战系列", "554"),
        ("极限竞速：地平线", "2634"), ("最终幻想16", "7869"), ("Among Us", "6163"), ("怪物猎人：崛起", "6479"), ("怪物猎人物语", "7101"), ("骑马与砍杀系列", "4783"), ("荒野大镖客2", "4319"), ("太荒初境", "7685"),
        ("罗布乐思", "5771"), ("只狼：影逝二度", "4505"), ("双人成行", "6737"), ("重生边缘", "6201"), ("海贼王 寻秘世界", "5097"), ("战神：诸神黄昏", "7771"), ("恐鬼症", "6205"), ("鬼谷八荒", "6571"),
        ("霍格沃茨之遗", "7881"), ("全面战争", "3521"), ("仁王2", "5795"), ("奥拉星", "2846"), ("甜蜜之家", "6739"), ("仙剑奇侠传七", "6509"), ("消逝的光芒2", "7581"), ("渡神记", "6231"),
        ("归家异途", "2949"), ("博德之门3", "6147"), ("看门狗：军团", "6155"), ("使命召唤系列", "100137"), ("育碧游戏", "100139"), ("帝国时代4", "4835"), ("英灵神殿", "6609"), ("蛮荒志异：起源", "9709"),
        ("岛", "3019"), ("沙盒与副本", "9151"), ("扫雷", "2349"), ("街机游戏", "5999"), ("幽灵线：东京", "7669"), ("怪物猎人世界", "3519"), ("盗贼之海", "3641"), ("纸人", "5257"),
        ("黑色像素人", "28"), ("对马岛之魂", "6039"), ("瑞奇与叮当", "2455"), ("港诡实录", "5853"), ("剑士", "1467"), ("魔法门之英雄无敌系列", "2096"), ("星露谷物语", "2443"), ("仙剑奇侠传四", "1659"),
        ("伤害世界", "2337"), ("禁闭求生", "6065"), ("真三国无双", "1599"), ("恐怖黎明", "3435"), ("其他单机", "3069"), ("幽灵行动：荒野", "2794"), ("边缘", "151"), ("阿凡达", "106"),
        ("全面战争：三国", "3004"), ("黎明之星", "40"), ("翼星求生", "7463"), ("黎明传说", "39"), ("恶魔之魂", "6151"), ("艾兰岛", "3855"), ("龙与地下城：秘影历代记HD", "17"), ("龙与地下城：匕首谷", "18"),
        ("沙石镇时光", "7687"), ("三国志曹操传", "2592"), ("FIFA足球", "1888"), ("最终幻想7：重制版", "5809"), ("四海兄弟", "5995"), ("最终幻想：起源", "7653"), ("摔跤城大乱斗", "7773"), ("音乐游戏", "2761"),
        ("精灵与萤火意志", "5895"), ("桥梁建造师", "3275"), ("哈迪斯", "6153"), ("小缇娜的奇幻之地", "7647"), ("宝可梦：剑盾", "5715"), ("边境", "4779"), ("人类一败涂地", "3289"), ("糖豆人：终极淘汰赛", "6083"),
        ("精灵宝可梦Let's Go", "4375"), ("战锤40K：暗潮", "3016"), ("石油骚动", "2585"), ("紫塞秋风", "6045"), ("阿尔比恩", "8115"), ("猎人：荒野的召唤", "2906"), ("FIFA 23", "7789"), ("都市：天际线", "2201"),
        ("乐高大电影：游戏版", "1439"), ("全面战争：阿提拉", "2383"), ("斩妖行", "6105"), ("马里奥赛车8", "5947"), ("复仇者联盟", "6121"), ("霓虹深渊", "5743"),
    ],
    "3": [
        ("王者荣耀", "2336"), ("和平精英", "3203"), ("英雄联盟手游", "6203"), ("CF手游", "2413"), ("金铲铲之战", "7185"), ("三国杀", "1669"), ("原神", "5489"), ("棋牌桌游", "100036"),
        ("综合手游", "100029"), ("劲乐幻想", "7691"), ("新游广场", "100052"), ("崩坏：星穹铁道", "7349"), ("火影忍者手游", "2429"), ("第五人格", "3115"), ("问道手游", "2477"), ("暗区突围", "7209"),
        ("QQ飞车手游", "2928"), ("球球大作战", "2411"), ("明日之后", "3483"), ("皇室战争", "2439"), ("COD手游", "4769"), ("手游休闲", "100004"), ("二次元手游", "100091"), ("摸了个鱼", "9283"),
        ("MMORPG", "100273"), ("动作游戏", "100197"), ("战争冲突", "7449"), ("王者模拟战", "5699"), ("逆水寒手游", "7725"), ("幻塔", "6437"), ("欢乐斗地主", "1749"), ("神武4", "2598"),
        ("欢乐麻将", "1751"), ("英雄联盟电竞经理", "7177"), ("狼人杀手游", "100049"), ("新天龙八部手游", "6945"), ("中国象棋", "1671"), ("天天象棋", "4997"), ("传奇世界3D", "3961"), ("御龙在天手游", "2568"),
        ("高能英雄", "8359"), ("天龙八部手游", "2852"), ("三国志战略版", "5619"), ("忍者必须死3", "4041"), ("SKY光遇", "3719"), ("虎牙领主争霸", "7529"), ("云上城之歌", "5977"), ("晶核", "7279"),
        ("仙境传说RO", "2675"), ("天天狼人", "2774"), ("JJ棋牌", "3841"), ("奇迹MU：觉醒", "3116"), ("指尖四川麻将", "7215"), ("部落冲突", "1797"), ("新剑侠情缘手游", "6259"), ("萌宠远征", "9385"),
        ("暗黑破坏神：不朽", "6385"), ("英雄杀", "2688"), ("热血江湖手游", "2817"), ("蛋仔派对", "6909"), ("完美世界手游", "4237"), ("巅峰战舰", "2502"), ("狼人杀", "2785"), ("斗罗大陆：魂师对决", "6745"),
        ("武侠乂手游", "4929"), ("诛仙手游", "2647"), ("斗破苍穹手游", "4337"), ("迷你世界", "2683"), ("风云", "3061"), ("妄想山海", "6007"), ("曙光英雄", "6169"), ("三国战纪2", "6049"),
        ("梦幻新诛仙", "5975"), ("黎明觉醒：生机", "6131"), ("远征", "7837"), ("航海王：燃烧意志", "3943"), ("火炬之光：无限", "6399"), ("巅峰极速", "6979"), ("圣境之塔", "7055"), ("魔力宝贝", "2891"),
        ("香肠派对", "2891"), ("创造与魔法", "2931"), ("JJ斗地主", "6271"), ("永恒纪元：戒", "2646"), ("天涯明月刀手游", "5115"), ("狼人杀官方", "3679"), ("混沌起源", "5985"), ("多多自走棋", "5133"),
        ("梦幻诛仙手游", "2672"), ("鸿图之下", "6027"), ("新笑傲江湖", "5669"), ("凡人修仙传：人界篇", "8297"), ("多乐棋牌", "6209"), ("口袋觉醒", "5953"), ("跑跑卡丁车手游", "2620"), ("奶块", "2775"),
        ("月圆之夜", "4339"), ("率土之滨", "2691"), ("征途2手游", "2811"), ("英魂之刃口袋版", "2760"), ("精灵盛典：黎明", "6123"), ("方舟手游", "4035"), ("掼蛋", "6225"), ("绝世仙王", "6619"),
        ("流星群侠传", "3927"), ("寻仙手游", "2979"), ("一梦江湖", "3082"), ("Lost Light（萤火突击国际服）", "6859"), ("弹幕云游戏", "7001"), ("猎魂觉醒", "3071"), ("冒险岛：枫之传说", "8005"), ("征途手游", "2556"),
        ("海岛奇兵", "2624"), ("倩女幽魂手游", "2503"), ("超凡先锋", "6507"), ("龙之谷2手游", "2736"), ("崩坏3", "2639"), ("猫和老鼠", "2758"), ("七人传奇：光与暗之交战", "8125"), ("JJ麻将", "9487"),
        ("拉轰西游", "9543"), ("三国战纪", "6047"), ("自由幻想手游", "4015"), ("秦时明月世界", "5279"), ("新斗罗大陆", "6657"), ("新神魔大陆", "5939"), ("逃跑吧！少年", "4137"), ("太古神王2", "6649"),
        ("剑侠世界3", "7183"), ("天天吃鸡手机版", "4341"), ("时空猎人3", "6411"), ("合金弹头：觉醒", "6931"), ("明日方舟", "4925"), ("原始征途", "7713"), ("奇迹：最强者", "3215"), ("天天酷跑", "1715"),
        ("FC 足球世界", "3873"), ("万国觉醒", "6159"), ("机动都市阿尔法", "5411"), ("航海王热血航线", "6181"), ("幻世九歌", "7199"), ("植物大战僵尸", "485"), ("无悔华夏", "7063"), ("时空猎人", "1742"),
        ("荒野乱斗", "4613"), ("拳皇98终极之战OL", "2687"), ("蛇蛇争霸", "2680"), ("王牌竞速", "6463"), ("重返帝国", "6955"), ("吞噬星空：黎明", "6651"), ("口袋妖怪", "2541"), ("QQ炫舞手游", "2991"),
        ("一拳超人：最强之男", "4629"), ("荣耀新三国", "6125"), ("少年三国志2", "6125"), ("我的起源", "5365"), ("我的使命", "3064"), ("剑灵2", "7223"), ("开心消消乐", "1712"), ("小小蚁国", "7803"),
        ("最强NBA", "2988"), ("剑侠情缘手游", "2621"), ("长安幻想", "6727"), ("我叫MT4", "4087"), ("全明星街球派对", "8401"), ("大话西游手游", "2626"), ("荣耀大天使", "6477"), ("镇魂街：天生为王", "6557"),
        ("摩尔庄园", "5981"), ("游戏王：决斗链接", "4451"), ("剑侠世界2手游", "3150"), ("青云诀2", "6009"), ("战地无疆", "7909"), ("一念逍遥", "6419"), ("永劫无间手游", "7579"), ("尘白禁区", "7297"),
        ("元梦之星", "9521"), ("不良人3", "5891"), ("剑灵：革命", "4545"), ("魔力宝贝：旅人", "7573"), ("米加小镇", "7269"), ("龙武手游", "5219"), ("斗罗大陆2：绝世唐门", "6581"), ("西行纪燃魂", "8303"),
        ("坦克世界闪击战", "4977"), ("军棋", "2561"), ("饥荒：新家", "6491"), ("拳皇命运", "3379"), ("实况足球", "3741"), ("战舰世界闪击战", "4101"), ("时空召唤", "2551"), ("王牌战争：文明重启", "5479"),
        ("雀魂麻将", "7107"), ("欢乐升级", "3925"), ("绿色征途", "4227"), ("弹弹堂手游", "2857"), ("太极熊猫3：猎龙", "2778"), ("哈利波特：魔法觉醒", "5835"), ("天地劫：幽城再临", "5987"), ("热血街篮", "5859"),
        ("神雕侠侣手游", "1781"), ("山海镜花", "5089"), ("三国志战棋版", "7937"), ("神雕侠侣2", "4209"), ("仙魔决", "1674"), ("王者荣耀星之破晓", "7927"), ("我在江湖之神魔道", "7699"), ("梦幻模拟战", "3481"),
        ("单机手游", "2777"), ("斗罗大陆-斗神再临", "6631"), ("未来之役", "6831"), ("风云岛行动", "4695"), ("新游推荐", "3160"), ("火影忍者OL", "3901"), ("九灵神域", "7719"), ("武动乾坤", "3829"),
        ("秦时明月2", "1784"), ("文明与征服", "7071"), ("战双：帕弥什", "4133"), ("大航海时代：海上霸主", "6929"), ("剑网1：归来", "7361"), ("绝区零", "7711"), ("黑色沙漠手游", "7287"), ("虎牙吃鸡", "7465"),
        ("一剑斩仙", "6843"), ("传奇天下", "6927"), ("斗斗堂", "7133"), ("斗罗大陆", "6119"), ("天谕手游", "5925"), ("坎公骑冠剑", "6641"), ("最终幻想觉醒", "2721"), ("神将三国", "6621"),
        ("灌篮高手正版授权手游", "5399"), ("剑与家园", "2838"), ("极无双2", "7825"), ("光明大陆", "2832"), ("荒野行动", "3084"), ("战斗法则", "9513"), ("疯狂原始人", "4619"), ("逆战手游", "7575"),
        ("石器时代：觉醒", "9159"),
    ],
    "8": [
        ("星秀", "1663"), ("户外", "2165"), ("一起看", "2135"), ("二次元", "2633"), ("虚拟偶像", "6055"), ("旅游", "6791"), ("放映厅", "6245"), ("娱乐天地", "100022"),
        ("交友", "4079"), ("组队", "5367"), ("吃喝玩乐", "100044"), ("原创", "6861"), ("虎牙文化", "4089"), ("体育", "2356"), ("虎牙地方", "5123"), ("颜值", "2168"),
        ("科技", "2408"), ("音乐", "3793"), ("趣分享", "5883"), ("一起买", "7759"), ("派对", "7785"),
    ],
}

# 每个分类的默认筛选项（原 js filter_def）
FILTER_DEFAULT = {"1": "1", "2": "1732", "3": "2336", "8": "2135"}


class Spider(Spider):
    def getName(self):
        return "虎牙直播"

    def init(self, extend=""):
        self.extend = extend
        self.timeout = 12
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Referer": WEB_HOST + "/"})

    # ==================== 首页 / 分类 ====================
    def homeContent(self, filter):
        # 「⭐我的订阅」固定放最后（用户 2026-10-24 定：不抢第一个位置）
        classes = [{"type_id": cid, "type_name": name} for name, cid in CATEGORIES]
        classes.append({"type_id": SUBS_TID, "type_name": SUBS_CATE_NAME})
        filters = {}
        for _name, cid in CATEGORIES:
            opts = [{"n": n, "v": v} for n, v in FILTER_DATA.get(cid, [])]
            if opts:
                filters[cid] = [{"key": "cateId", "name": "分类", "value": opts}]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        # 首页「站点推荐」位改成直接显示「⭐我的订阅」（用户 2026-10-24 定：一进来就看到自己订了谁）。
        # 好处：0 网络请求、秒开；而且点完订阅→刷新后，首页立刻就是最新的订阅列表。
        # 想恢复成原来的虎牙推荐位：把下面一行改成
        #   st, data = self._json(self._list_url("2168", 1)); return self._result(self._rooms(data))
        # （"2168" = 颜值分类，即原 js 的 homeUrl）
        return self._subs_page(1)

    def categoryContent(self, tid, pg, filter, extend):
        if str(tid or "") == SUBS_TID:
            return self._subs_page(pg)
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        cate = self._pick_cate(tid, extend, filter)
        st, data = self._json(self._list_url(cate, page))
        vods = self._rooms(data)
        try:
            total_page = int((data.get("data") or {}).get("totalPage") or 0)
        except Exception:
            total_page = 0
        pagecount = max(page, total_page, 1)
        return {"list": vods, "page": page, "pagecount": pagecount, "limit": len(vods), "total": len(vods)}

    # ==================== 搜索 ====================
    def searchContent(self, key, quick, pg=1):
        kw = str(key or "").strip()
        if not kw:
            return self._result([])
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        rows = 40
        url = ("%s/?m=Search&do=getSearchContent&q=%s&uid=0&v=4&typ=-5&livestate=0&rows=%d&start=%d"
               % (SEARCH_HOST, urllib.parse.quote(kw), rows, (page - 1) * rows))
        st, data = self._json(url)
        seg = ((data or {}).get("response") or {}).get("3") or {}
        vods = []
        for it in (seg.get("docs") or []):
            if not isinstance(it, dict) or not it.get("room_id"):
                continue
            name = (str(it.get("game_roomName") or "").strip()
                    or str(it.get("game_introduction") or "").strip()
                    or str(it.get("game_nick") or "").strip()
                    or str(it.get("gameName") or "").strip()
                    or "虎牙直播")
            vods.append({
                "vod_id": str(it.get("room_id")),
                "vod_name": name,
                "vod_pic": it.get("game_screenshot") or it.get("game_imgUrl") or "",
                # 副标题＝主播名（用户 2026-10-24 定：搜「康熙」→ 标题是房间名、副标题是主播 Wang-我的女人）
                "vod_remarks": str(it.get("game_nick") or "").strip(),
            })
        try:
            found = int(seg.get("numFound") or 0)
        except Exception:
            found = 0
        pagecount = max(1, (found + rows - 1) // rows) if found else page
        return {"list": vods, "page": page, "pagecount": pagecount, "limit": len(vods), "total": found or len(vods)}

    # ==================== 详情（含订阅按钮） ====================
    def detailContent(self, ids):
        raw = ids[0] if ids else ""
        if str(raw or "").startswith("hyhelp"):
            return self._help_detail()
        room = self._room_id(raw)
        st, data = self._json("%s/cache.php?m=Live&do=profileRoom&roomid=%s" % (MP_HOST, room))
        info = (data or {}).get("data") or {}
        live = info.get("liveData") or {}
        prof = info.get("profileInfo") or {}
        nick = str(prof.get("nick") or live.get("nick") or "虎牙主播")
        room_name = str(live.get("introduction") or "").strip() or nick
        title = room_name
        pic = live.get("screenshot") or prof.get("avatar180") or ""
        is_live = str(info.get("liveStatus") or "") == "ON"
        # 记住房间名/昵称/头像：点订阅时直接用，不再发第二次请求
        # ★ 只写内存，不回写源文件：订阅时的名字就是永久显示值（用户 2026-10-24 定）
        if room:
            if len(LAST_DETAIL) >= LAST_DETAIL_MAX:
                LAST_DETAIL.clear()
            LAST_DETAIL[str(room)] = (room_name, nick, pic)
            # 记录进详情页的时间：playerContent 用它挡「壳端自动执行动作项」（不是用户点的）
            if len(_DETAIL_TS) >= LAST_DETAIL_MAX:
                _DETAIL_TS.clear()
            _DETAIL_TS[str(room)] = time.time()
        vod = {
            "vod_id": room,
            "vod_name": title,
            "vod_pic": pic,
            "vod_actor": "%s (房间号:%s)" % (nick, room),
            "vod_remarks": "直播中" if is_live else "未开播",
            "vod_content": "主播：%s\n热度：%s\n状态：%s" % (nick, self._hot(live.get("totalCount")) or "-", "直播中" if is_live else "未开播"),
            "vod_play_from": "",
            "vod_play_url": "",
        }
        if not is_live:
            # 未开播也能订阅（「我的订阅」不区分在播/关播）。
            # ★ 第一个选集故意放「未开播」这个不可播占位：万一壳自动播第一个选集，也只是无源可播，
            #   绝不会误触发订阅（v3 的坑，见文件头「绝不让动作项成为默认项」）。
            vod["vod_play_from"] = SUBS_LINE_NAME
            vod["vod_play_url"] = "未开播$#" + self._sub_button(room)
            return {"list": [vod]}
        hosts = {}
        for s in ((info.get("stream") or {}).get("baseSteamInfoList") or []):
            if not isinstance(s, dict):
                continue
            cdn = str(s.get("sCdnType") or "")
            sname = s.get("sStreamName")
            flv = str(s.get("sFlvUrl") or "")
            if not cdn or not sname or not flv:
                continue
            if cdn.startswith("TX"):  # 原 js 同样跳过 TX 系
                continue
            host = flv.replace("https://", "").replace("http://", "").split("/")[0]
            if host:
                hosts.setdefault(cdn, (sname, host))
        picked = []
        for prefix, label in ((CDN_MAIN, "虎牙主线路"), (CDN_BACKUP, "虎牙备用线路")):
            for cdn in sorted(hosts.keys()):
                if cdn.startswith(prefix):
                    picked.append((label, hosts[cdn]))
                    break
        if not picked:
            for cdn in sorted(hosts.keys()):
                picked.append(("虎牙直播", hosts[cdn]))
                break
        uid = str(prof.get("uid") or 12340000)
        lines = []
        for line_no, (label, item) in enumerate(picked):
            sname, host = item
            eps = ["%s$%s" % (qname, self._flv(host, sname, uid, ratio, line_no, qi))
                   for qi, (qname, ratio) in enumerate(QUALITIES)]
            lines.append((label, eps))
        # ★ 订阅按钮挂进「第一条（默认）线路」的选集末尾，**绝不单独成一条线路**：
        #   壳会记住上次选中的线路 —— 单独成线会导致一进详情页就自动执行订阅/取消
        #   （v3 实测踩到：点了订阅的房间里，下次进去默认停在订阅线上，又被取消一次）。
        #   挂成选集后：壳默认选中第 1 条线路、自动播第 1 个选集（原画），动作项只有用户主动点才触发。
        btn = self._sub_button(room)
        first = list(lines[0][1]) + [btn] if lines else [btn]
        vod["vod_play_from"] = "$$$".join([x[0] for x in lines])
        vod["vod_play_url"] = "$$$".join(["#".join(first)] + ["#".join(x[1]) for x in lines[1:]])
        return {"list": [vod]}

    # ==================== 播放 / 动作 ====================
    def playerContent(self, flag, id, vipFlags):
        pid = str(id or "")
        if "$" in pid and "://" not in pid.split("$", 1)[0]:
            pid = pid.split("$", 1)[1]
        act = self._norm_act(pid)
        if act:
            # ★ 兜底闸：详情页刚打开就来动作 = 壳端自动执行（或选了默认项），不是用户点的 → 不执行
            if self._act_too_soon(act):
                return {"parse": 0, "jx": 0, "url": "", "header": {},
                        "msg": "⏳ 刚进这个页面，请稍等一秒再点「⭐订阅 / ⭐取消订阅」"}
            # 订阅按钮：只写回、不播 → url 留空，壳端显示 msg 提示
            try:
                msg = self._do_action(act)
            except Exception as exc:
                msg = "操作失败：%s" % str(exc)[:80]
            # ★ 成功才做「退出播放页 + 刷新源」；失败留在原地，让用户看见失败原因
            if self._act_changed(msg):
                self._shell_after_action()
            return {"parse": 0, "jx": 0, "url": "", "header": {}, "msg": msg}
        url = pid
        if "#" in url and "://" not in url.split("#", 1)[0]:
            url = url.split("#", 1)[0]
        return {"parse": 0, "jx": 0, "url": url, "header": {"User-Agent": UA}}

    def action(self, action):
        """壳若走 action 通道（宝盒的另一种点法），同样接住订阅动作。"""
        act = self._norm_act(action)
        if not act:
            return {"code": 0, "msg": ""}
        try:
            return {"code": 0, "msg": self._do_action(act)}
        except Exception as exc:
            return {"code": 0, "msg": "操作失败：%s" % str(exc)[:80]}

    # ==================== 壳交互：点完退出播放页 + 刷新源 ====================
    @staticmethod
    def _act_changed(msg):
        """这次点击有没有真的改动订阅数据。
        ★ 只有「真改动」才动壳界面：重复点订阅（已在订阅中）、取消不存在的项（不在订阅中）
          都只是提示一下，别把用户的页面关掉 —— 它们也以 ✅ / ℹ️ 开头，不能只看前缀。"""
        m = str(msg or "")
        if "已在订阅中" in m or "不在订阅中" in m:
            return False
        return m[:1] in ("✅", "🗑")

    def _shell_after_action(self):
        """订阅/取消成功之后：先关掉播放页与详情页，再让壳重载当前源。
        ★ 全程「尽力而为」：任何一步失败都静默退回「壳只显示提示」的老行为——
          订阅数据在写盘那一步就已经落好了，这里的壳操作只影响界面观感。
        两步分开延时：
          0.20s 关页面  —— 先躲开壳端「正在检索影片」的转圈（它会给这次点击走一遍播放流程）
          0.70s 刷新源  —— 等页面关掉、壳回到主界面，再重载源，列表里就能看到最新订阅
        """
        try:
            import threading
            for delay, fn in ((0.20, self._shell_kick_close), (0.70, self._shell_kick_refresh)):
                t = threading.Timer(delay, fn)
                t.daemon = True
                t.start()
                _SHELL_REFS.append(t)
            del _SHELL_REFS[:-8]          # 只留最近 8 个引用，防被 GC 提前回收
        except Exception:
            return

    def _shell_kick_close(self):
        try:
            self._close_non_main()
        except Exception:
            return

    def _shell_kick_refresh(self):
        try:
            self._shell_refresh()
        except Exception:
            return

    def _ctx(self):
        """取当前 Activity。只有在 Chaquopy 类壳（宝盒）里才有 java 模块；
        别的壳取不到就返回 None，上层静默跳过 —— 保证换壳可用。"""
        try:
            from java import jclass
        except Exception:
            return None
        act = self._activity_via_thread(jclass)
        if act is not None:
            return act
        try:
            platform = jclass("com.chaquo.python.Python").getPlatform()
            for m in ("getActivity", "getApplication"):
                try:
                    v = getattr(platform, m)
                    v = v() if callable(v) else v
                    if v is not None:
                        return v
                except Exception:
                    continue
        except Exception:
            pass
        return None

    @staticmethod
    def _activity_via_thread(jclass):
        """反射 ActivityThread.mActivities 拿 Activity；优先主界面（MainActivity）。"""
        try:
            thread = jclass("android.app.ActivityThread").currentActivityThread()
            if thread is None:
                return None
            f = thread.getClass().getDeclaredField("mActivities")
            f.setAccessible(True)
            amap = f.get(thread)
            if amap is None:
                return None
            it = amap.values().iterator()
            best, main = None, None
            while it.hasNext():
                rec = it.next()
                try:
                    act = None
                    for fn in ("activity", "mActivity"):
                        try:
                            af = rec.getClass().getDeclaredField(fn)
                            af.setAccessible(True)
                            act = af.get(rec)
                            if act is not None:
                                break
                        except Exception:
                            continue
                    if act is None:
                        continue
                    try:
                        if act.isFinishing() or act.isDestroyed():
                            continue
                    except Exception:
                        pass
                    try:
                        cname = str(act.getClass().getName())
                    except Exception:
                        cname = ""
                    # ★ 只在内存里记录、绝不中途 return —— 否则前台那个页面先被返回，主界面永远轮不到
                    if Spider._is_main_activity(cname):
                        main = act
                        continue
                    try:
                        paused, stopped = bool(rec.paused), bool(rec.stopped)
                    except Exception:
                        paused = stopped = False
                    if not paused and not stopped and best is None:
                        best = act
                except Exception:
                    continue
            return main if main is not None else best
        except Exception:
            return None

    @staticmethod
    def _is_main_activity(cname):
        """主界面判定：命中任一关键词就当成「不能关」的页面。
        宁可少关（大不了用户自己点一下返回），也绝不把整个壳关掉。"""
        n = str(cname or "").lower()
        for k in ("mainactivity", "splash", "launch", "homepage", ".home"):
            if k in n:
                return True
        return False

    def _close_non_main(self):
        """把 ActivityThread 里所有非主界面的页面关掉（播放页 / 详情页）。
        Activity 是从非 UI 线程 finish 也合法的，所以这里可以直接调。"""
        killed = []
        try:
            from java import jclass
            thread = jclass("android.app.ActivityThread").currentActivityThread()
            if thread is None:
                return killed
            f = thread.getClass().getDeclaredField("mActivities")
            f.setAccessible(True)
            amap = f.get(thread)
            if amap is None:
                return killed
            it = amap.values().iterator()
            while it.hasNext():
                rec = it.next()
                try:
                    act = None
                    for fn in ("activity", "mActivity"):
                        try:
                            af = rec.getClass().getDeclaredField(fn)
                            af.setAccessible(True)
                            act = af.get(rec)
                            if act is not None:
                                break
                        except Exception:
                            continue
                    if act is None:
                        continue
                    try:
                        cname = str(act.getClass().getName())
                    except Exception:
                        cname = ""
                    if self._is_main_activity(cname):
                        continue
                    try:
                        if act.isFinishing():
                            continue
                    except Exception:
                        pass
                    act.finish()
                    killed.append(cname)
                except Exception:
                    continue
        except Exception:
            return killed
        return killed

    def _shell_refresh(self):
        """让壳重新加载当前源（等价于点右上角那颗刷新/换源按钮）。
        做法：在它的 Activity 上找无参方法，按 refresh → reload →其它 的优先级逐个试。"""
        act = self._ctx()
        if act is None:
            return ""
        cands = []
        try:
            for m in act.getClass().getMethods():
                try:
                    if len(m.getParameterTypes()) != 0:
                        continue
                    n = str(m.getName())
                    if n.startswith(("set", "get", "on", "is", "has")):
                        continue
                    ln = n.lower()
                    if any(k in ln for k in ("refresh", "reload", "recreate", "reinit",
                                             "changesite", "loadsite", "updata", "update")):
                        cands.append(n)
                except Exception:
                    continue
        except Exception:
            return ""
        seen = set()
        cands = [x for x in cands if not (x in seen or seen.add(x))]

        def rank(n):
            ln = n.lower()
            if "refresh" in ln:
                return 0
            if "reload" in ln:
                return 1
            if "recreate" in ln:
                return 9
            return 5

        cands.sort(key=rank)
        if not cands:
            return ""
        holder = {}

        def _call():
            for n in cands:
                try:
                    getattr(act, n)()
                    holder["ok"] = n
                    return
                except Exception:
                    continue

        try:
            from java import dynamic_proxy, jclass

            class _R(dynamic_proxy(jclass("java.lang.Runnable"))):
                def run(self):
                    try:
                        _call()
                    except Exception:
                        return

            r = _R()
            _SHELL_REFS.append(r)
            del _SHELL_REFS[:-8]
            act.runOnUiThread(r)
            time.sleep(0.08)
        except Exception:
            return ""
        return holder.get("ok") or ""

    # ==================== 订阅：动作分发 ====================
    @staticmethod
    def _norm_act(raw):
        """从壳给的串里抠出 hyact:xxx（壳可能带 $ / # 前后缀）"""
        s = str(raw or "")
        i = s.find(SUBS_ACT_PREFIX)
        if i < 0:
            return ""
        s = s[i:]
        for ch in ("$", "#", "?", " "):
            j = s.find(ch)
            if j > 0:
                s = s[:j]
        return s

    def _do_action(self, act):
        parts = str(act or "").split(":")
        if len(parts) < 3:
            return "无法识别的操作"
        op = parts[1]
        room = self._room_id(parts[2])
        if op == "noop":
            return "这是说明条目，不能播放"
        if op == "sub":
            return self._act_subscribe(room)
        if op == "unsub":
            return self._act_unsubscribe(room)
        return "无法识别的操作：%s" % op

    @staticmethod
    def _act_too_soon(act):
        """动作串是不是「紧接着详情页返回」来的。
        壳会自动选中上次的线路/选集并执行它 —— 这种情况下动作会在进详情页后几百毫秒内到达，
        而真人至少要点开页面、看一眼、再点一下，不可能这么快。用它当自动执行的判据。"""
        try:
            parts = str(act or "").split(":")
            if len(parts) < 3:
                return False
            room = Spider._room_id(parts[2])
            ts = _DETAIL_TS.get(str(room))
            if not ts:
                return False
            return (time.time() - ts) < _ACT_GUARD_SEC
        except Exception:
            return False

    def _sub_button(self, room):
        """方案①：一个按钮，未订阅→「⭐订阅」，已订阅→「⭐取消订阅」
        （带 ⭐ 前缀，让用户在选集列表里一眼认出它是动作项、不是画质档）"""
        if self._sub_idx(room) >= 0:
            return "⭐取消订阅$%sunsub:%s" % (SUBS_ACT_PREFIX, room)
        return "⭐订阅$%ssub:%s" % (SUBS_ACT_PREFIX, room)

    def _act_subscribe(self, room):
        room = str(room or "")
        if not room:
            return "❌ 房间号无效"
        idx = self._sub_idx(room)
        if idx >= 0:
            # 幂等：重复点「订阅」只提示，绝不误删
            it = HUYA_SUBS[idx]
            shown = str(it.get("t") or it.get("n") or room)
            return "✅ 已在订阅中：%s（房间号 %s）" % (shown, room)
        rec = self._sub_record(room)
        new = [dict(rec)] + [dict(x) for x in HUYA_SUBS]
        ok, info = self._sub_write(new)
        if not ok:
            return "❌ 订阅失败：%s" % info
        HUYA_SUBS[:] = new          # 本次会话立即可见（源只 exec 一次）
        return "✅ 已订阅：%s%s（房间号 %s）· %s" % (
            rec.get("t") or rec.get("n") or room,
            ("｜" + rec["n"]) if (rec.get("n") and rec.get("t") and rec["n"] != rec["t"]) else "",
            room, info)

    def _act_unsubscribe(self, room):
        room = str(room or "")
        idx = self._sub_idx(room)
        if idx < 0:
            return "ℹ️ 不在订阅中（房间号 %s）" % room
        name = (str(HUYA_SUBS[idx].get("t") or "")
                or str(HUYA_SUBS[idx].get("n") or "")
                or room)
        new = [dict(x) for i, x in enumerate(HUYA_SUBS) if i != idx]
        ok, info = self._sub_write(new)
        if not ok:
            return "❌ 取消失败：%s" % info
        HUYA_SUBS[:] = new
        return "🗑 已取消订阅：%s（房间号 %s）· %s" % (name, room, info)

    def _sub_record(self, room):
        """订阅项：房间号 + 房间名 + 主播昵称 + 头像（标题用房间名、副标题用昵称）"""
        item = LAST_DETAIL.get(str(room)) or ("", "", "")
        room_name, nick, pic = item
        if not room_name and not nick:
            info = self._room_info(room)
            if info:
                room_name, nick, pic = info
        return {"r": str(room), "t": room_name or "", "n": nick or "", "p": pic or ""}

    def _room_info(self, room):
        st, data = self._json("%s/cache.php?m=Live&do=profileRoom&roomid=%s" % (MP_HOST, room))
        info = (data or {}).get("data") or {}
        live = info.get("liveData") or {}
        prof = info.get("profileInfo") or {}
        nick = str(prof.get("nick") or live.get("nick") or "")
        room_name = str(live.get("introduction") or "").strip()
        pic = live.get("screenshot") or prof.get("avatar180") or ""
        return (room_name, nick, pic) if (room_name or nick or pic) else None

    @staticmethod
    def _sub_idx(room):
        r = str(room or "")
        if not r:
            return -1
        for i, it in enumerate(HUYA_SUBS):
            try:
                if str(it.get("r")) == r:
                    return i
            except Exception:
                continue
        return -1

    # ==================== 「我的订阅」列表 ====================
    def _subs_page(self, pg):
        try:
            page = int(pg or 1)
        except Exception:
            page = 1
        if page != 1:
            return {"list": [], "page": page, "pagecount": 1, "limit": 0, "total": len(HUYA_SUBS)}
        vods = []
        for it in HUYA_SUBS:
            try:
                r = str(it.get("r") or "")
                if not r:
                    continue
                # 兼容早期只存昵称的旧订阅项（没有 t 就退化用 n）
                t = str(it.get("t") or "").strip()
                n = str(it.get("n") or "").strip()
                vods.append({
                    "vod_id": r,
                    "vod_name": t or n or ("房间 %s" % r),   # 标题＝房间名
                    "vod_pic": str(it.get("p") or ""),
                    "vod_remarks": n or "已订阅",            # 副标题＝主播昵称
                })
            except Exception:
                continue
        if not vods:
            vods = [{"vod_id": hid, "vod_name": txt, "vod_pic": "", "vod_remarks": "说明"}
                    for hid, txt in HELP_CARDS]
        return {"list": vods, "page": 1, "pagecount": 1, "limit": len(vods), "total": len(vods)}

    def _help_detail(self):
        return {"list": [{
            "vod_id": "hyhelp",
            "vod_name": "⭐我的订阅 · 用法",
            "vod_pic": "",
            "vod_remarks": "说明",
            "vod_content": ("1. 去任意分类，点开一个喜欢的直播间\n"
                            "2. 在页面下方「选集」里点最后那个「⭐订阅」\n"
                            "3. 回到「⭐我的订阅」（或首页）就能看到他\n"
                            "4. 不想看了：再进那个直播间 → 点「⭐取消订阅」\n\n"
                            "订阅项记的是主播昵称，房间号是唯一标识。\n"
                            "数据写在源文件自己里面，不联网、不登录、不写别的文件；\n"
                            "复制源文件到别的设备，订阅一起带走。"),
            "vod_play_from": "说明",
            "vod_play_url": "知道了$%snoop" % SUBS_ACT_PREFIX,
        }]}

    # ==================== 订阅：写回（自我定位 + 四道闸） ====================
    def _sub_write(self, subs):
        paths = self._locate_all()
        if not paths:
            return False, "没找到源文件（%s），写不回去" % SUBS_FILENAME
        block = self._subs_block(subs)
        done, errs = 0, []
        for p in paths:
            try:
                self._write_one(p, block)
                done += 1
            except Exception as exc:
                errs.append("%s: %s" % (p.rsplit("/", 1)[-1] if "/" in p else p, str(exc)[:50]))
        if not done:
            return False, "全部副本写入失败（%s）" % ("; ".join(errs[:2]) or "未知原因")
        if errs:
            return True, "已写 %d 份，%d 份失败（%s）" % (done, len(errs), errs[0])
        return True, ("%d 份副本已更新" % done) if done > 1 else "已写入源文件"

    @staticmethod
    def _subs_block(subs):
        lines = ["HUYA_SUBS = ["]
        for it in subs:
            lines.append("    " + json.dumps(it, ensure_ascii=False) + ",")
        lines.append("]")
        return "\n".join(lines)

    def _write_one(self, path, block):
        with open(path, "rb") as f:
            src = f.read().decode("utf-8", "ignore")
        lines = src.split("\n")
        b = e = -1
        for i, ln in enumerate(lines):
            s = ln.strip()
            if b < 0:
                if s.startswith("# ===== HUYA-SUBS-BEGIN") and s.endswith("====="):
                    b = i
            elif s.startswith("# ===== HUYA-SUBS-END") and s.endswith("====="):
                e = i
                break
        if b < 0 or e < 0 or e <= b:
            raise RuntimeError("订阅锚点缺失")          # 闸1：锚点
        new_src = "\n".join(lines[:b + 1] + block.split("\n") + lines[e:])
        compile(new_src, path, "exec")                 # 闸2：语法（compile 不落盘，不会生 __pycache__）
        if not self._check_structure(new_src):         # 闸3：AST 结构
            raise RuntimeError("结构校验没通过")
        tmp = path + ".hytmp"                          # 闸4：原子替换
        try:
            with open(tmp, "wb") as f:
                f.write(new_src.encode("utf-8"))
            os.replace(tmp, path)
        finally:
            if os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass

    @staticmethod
    def _check_structure(src):
        try:
            tree = ast.parse(src)
        except Exception:
            return False
        has_spider = False
        has_subs = False
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "Spider":
                has_spider = True
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id == "HUYA_SUBS":
                        if not isinstance(node.value, ast.List):
                            return False
                        for el in node.value.elts:
                            if not isinstance(el, ast.Dict):
                                return False
                        has_subs = True
        return has_spider and has_subs

    def _locate_all(self):
        """固定文件名定位（会话级缓存：命中过一次就不再全盘扫）"""
        global SUBS_PATHS_CACHE
        if SUBS_PATHS_CACHE:
            alive = []
            for p in SUBS_PATHS_CACHE:
                try:
                    if os.path.isfile(p):
                        alive.append(p)
                except Exception:
                    pass
            if alive:
                SUBS_PATHS_CACHE = alive
                return alive
        SUBS_PATHS_CACHE = self._scan_all()
        return SUBS_PATHS_CACHE

    def _scan_all(self):
        root = getattr(self, "SUBS_SCAN_ROOT", SUBS_SCAN_ROOT) or SUBS_SCAN_ROOT
        fname = getattr(self, "SUBS_FILENAME", SUBS_FILENAME) or SUBS_FILENAME
        depth_max = int(getattr(self, "SUBS_SCAN_DEPTH", SUBS_SCAN_DEPTH) or 5)
        cap = int(getattr(self, "SUBS_SCAN_MAX_DIRS", SUBS_SCAN_MAX_DIRS) or 30000)
        hits, seen = [], set()
        stack = [(root, 0)]
        visited = 0
        while stack and visited < cap:
            d, depth = stack.pop()
            try:
                it = os.scandir(d)
            except Exception:
                continue
            visited += 1
            try:
                with it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                n = e.name
                                if n.startswith(".") or n == "__pycache__":
                                    continue
                                if depth + 1 <= depth_max:
                                    stack.append((e.path, depth + 1))
                            elif e.is_file(follow_symlinks=False) and e.name == fname:
                                real = os.path.realpath(e.path)
                                if real in seen:
                                    continue
                                seen.add(real)
                                if self._looks_like_self(e.path):
                                    hits.append(os.path.abspath(e.path))
                        except Exception:
                            continue
            except Exception:
                continue
        return hits

    @staticmethod
    def _looks_like_self(path):
        """指纹三要素（缺一不可）：自证标识 + 文件名声明 + 订阅结构锚"""
        try:
            with open(path, "rb") as f:
                # 读 64KB：本源注释区就有 ~7KB，4096 会读不到指纹（实测踩过）
                head = f.read(65536).decode("utf-8", "ignore")
        except Exception:
            return False
        return (SUBS_SELF_ID in head
                and '_SUBS_FILENAME = "虎牙直播.py"' in head
                and "HUYA_SUBS = [" in head)

    # ==================== 工具 ====================
    def _json(self, url):
        try:
            r = self.session.get(url, timeout=self.timeout)
            r.encoding = "utf-8"
            return r.status_code, json.loads(r.text)
        except Exception:
            return 0, {}

    @staticmethod
    def _result(vods, page=1):
        return {"list": vods, "page": page, "pagecount": 1, "limit": len(vods), "total": len(vods)}

    @staticmethod
    def _list_url(cate, page):
        return ("%s/cache.php?m=LiveList&do=getLiveListByPage&gameId=%s&tagAll=0&page=%d"
                % (WEB_HOST, urllib.parse.quote(str(cate)), page))

    @staticmethod
    def _pick_cate(tid, extend, filt=None):
        for src in (extend, filt):
            if isinstance(src, dict):
                v = src.get("cateId")
                if isinstance(v, (list, tuple)):
                    v = v[0] if v else ""
                v = str(v or "").strip()
                if v:
                    return v
        return FILTER_DEFAULT.get(str(tid), "") or str(tid)

    @staticmethod
    def _room_id(vid):
        raw = str(vid or "")
        tail = raw.split("$")[-1].strip()
        if tail.isdigit():
            return tail
        run = ""
        for ch in raw:
            if ch.isdigit():
                run += ch
            elif run:
                break
        return run or raw

    @staticmethod
    def _hot(count):
        try:
            n = int(count or 0)
        except Exception:
            n = 0
        if n <= 0:
            return ""
        if n >= 10000:
            return "%.1f万" % (n / 10000.0)
        return "%d人" % n

    @staticmethod
    def _hot_nick(count, nick):
        """列表副标题：「热度|主播名」。任一项为空就只显示另一项（不露孤立竖线）"""
        hot = Spider._hot(count)
        nk = str(nick or "").strip()
        if hot and nk:
            return hot + "|" + nk
        return hot or nk

    @staticmethod
    def _rooms(data):
        vods = []
        for it in (((data or {}).get("data") or {}).get("datas") or []):
            if not isinstance(it, dict):
                continue
            room = it.get("profileRoom")
            if not room:
                continue
            name = (str(it.get("roomName") or "").strip()
                    or str(it.get("introduction") or "").strip()
                    or str(it.get("nick") or "").strip()
                    or "虎牙直播")
            vods.append({
                "vod_id": str(room),
                "vod_name": name,
                "vod_pic": it.get("screenshot") or "",
                # 副标题＝「热度|主播名」（用户 2026-10-24 定）；任一项缺就只显示另一项，不露竖线
                "vod_remarks": Spider._hot_nick(it.get("totalCount"), it.get("nick")),
            })
        return vods

    @staticmethod
    def _flv(host, sname, uid, ratio, line_no, qi):
        """按原 js 的公式现算签名，返回一条 HTTP-FLV 直链"""
        try:
            base_uid = int(uid)
        except Exception:
            base_uid = 12340000
        v_uid = str(base_uid + line_no * 1000 + qi + 37)
        seqid = str(base_uid + int(time.time() * 1000) + line_no * 1000 + qi + 71)
        ctype = "huya_adr"
        t = "102"
        ws_time = format(int(time.time() + 21600), "x")
        ss = hashlib.md5((seqid + "|" + ctype + "|" + t).encode("utf-8")).hexdigest()
        ws_secret = hashlib.md5((WS_CONST + v_uid + "_" + sname + "_" + ss + "_" + ws_time).encode("utf-8")).hexdigest()
        return ("https://%s/src/%s.flv?wsSecret=%s&wsTime=%s&ctype=%s&seqid=%s&uid=%s&fs=bgct&ver=1&t=%s&ratio=%s"
                % (host, sname, ws_secret, ws_time, ctype, seqid, v_uid, t, ratio))