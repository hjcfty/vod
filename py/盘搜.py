# -*- coding: utf-8 -*-
# 盘搜综合 py 源（csp_SoAiHaiYinGuard 转 py，搜索型：照 jar 无分类、直接搜索）
# 后端对齐同包旧 jar SoAiHaiYin（PanMergedTypeSearch）：GET
# 原域名 pan.199333.xyz 已 502 宕机（jar guard 应已换新域名/动态下发，
# 静态拿不到）；改走同为 fish2018/pansou 后端的多公共实例并行合并。
# 2026-12-24 翘楚实测坑：统一 res=all&src=all 会把大实例 so.252035.xyz
# 打成 400/超时（其 res=merge&src=all 只回 1~2 条），只剩小实例
# 47.108.129.71 秒回夸克 7 条，旧版首结果后等 4 秒就交卷，远少于
# jar 的夸克 137 条。大实例须 kw 原样（默认 merge）+ res=merge&src=tg
# 双路，单路实测夸克 51~88 条且每轮是不同部分集，量少再跑第二轮
# 累积去重；不再 4 秒早退。results[].links[] 是生消息杂链（实测
# 一次灌入 281 条无关夸克链），jar 只认 merged_by_type，故只在
# merged 为空时按标题含关键词兜底收 results。
# 按夸克/UC/百度/115/123/迅雷/天翼/移动顺序分盘文件夹，过滤阿里与磁力。
# 排版照 jar 截图：单列横条列表（小图标+标题+盘名），style type=list。
# 播放走 push:// 分享链交壳 push_agent（vox）解析，py 不硬解网盘直链。
# ext 留空；可传 {"host":"https://新域名"} 或裸 URL 换镜像。
import gzip
import html as _html
import io
import json
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self, local=False):
            return ''

_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
       '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
_HOST = 'https://so.252035.xyz'
# 同 pansou 后端公共实例任务表 (host, 查询后缀)：大实例 so 双路在前，
# 小实例 47 垫量。pansou.app 503、s.panhunt.com 401、pan.199333.xyz
# 502 三个死实例已摘掉（偶发挂满预算拖慢无结果搜索），恢复靠 ext 换。
_JOBS = [
    ('https://so.252035.xyz', ''),
    ('https://so.252035.xyz', '&res=merge&src=tg'),
    ('http://47.108.129.71:57081', ''),
]
# 第二轮只重跑大实例双路（每轮部分集不同，累积去重补量）
_JOBS2 = _JOBS[:2]
_DEAD_PIC = 'http://159.75.152.41:99?id=sx5.png'
_FUKIT = 'https://pic7.fukit.cn/autoupload/gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260503/'
# jar SoAiHaiYin.a 顺序：quark uc baidu 115 123 xunlei tianyi mobile
_TYPES = [
    ('quark', '夸克', _FUKIT + 'LX2y/1200X800/quark.jpg'),
    ('uc', 'UC', _FUKIT + 'kbEn/1200X800/uc.jpg'),
    ('baidu', '百度', _FUKIT + 'dyXZ/1200X800/baidu.jpg'),
    # jar 的 jk.catvod.site/jk/t4/115.jpg 实测 404，暂借夸克图保出图
    ('115', '115', _FUKIT + 'LX2y/1200X800/quark.jpg'),
    ('123', '123', _FUKIT + 'N1l5/1200X800/123.jpg'),
    ('xunlei', '迅雷', 'https://img.51shazhu.com/autoupload/gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260623/4oPO/1200X800/xunlei.jpg/webp'),
    ('tianyi', '天翼', _FUKIT + 'n1b9/1200X800/189.jpg'),
    ('mobile', '移动', _FUKIT + 'D9nT/1200X800/139.jpg'),
    ('guangya', '光鸭', 'https://img.51shazhu.com/autoupload/gE6Y0Af2tjXBCNig6CtNDI12_FRYNb81z6UPhMWD8iI/20260625/kqrL/1200X800/guangya.jpg/webp'),
]
_LABEL = dict((k, n) for k, n, _p in _TYPES)
_PIC = dict((k, p) for k, _n, p in _TYPES)
_ALIAS = {
    'quark': 'quark', 'uc': 'uc', 'baidu': 'baidu', 'baidupan': 'baidu',
    'baiduyun': 'baidu', '115': '115', '115pan': '115', 'cloud115': '115',
    'a115': '115', '123': '123', '123pan': '123', '123yun': '123',
    'a123': '123', 'xunlei': 'xunlei', 'xunleipan': 'xunlei',
    'thunder': 'xunlei', 'tianyi': 'tianyi', 'tianyiyun': 'tianyi',
    '189': 'tianyi', 'cloud189': 'tianyi', 'mobile': 'mobile',
    'yidong': 'mobile', 'yidongcloud': 'mobile', '139': 'mobile',
    'caiyun': 'mobile', 'guangya': 'guangya', 'guangyapan': 'guangya',
    'guangya_pan': 'guangya',
}
# jar I8 认链正则（只放行已知网盘分享链）
_LINK_RE = re.compile(
    r'(pan\.quark\.cn|drive\.uc\.cn|pan\.baidu\.com|'
    r'123(?:\d{3}|pan[a-z0-9]*)\.(?:com|cn)|share\.123pan\.cn|'
    r'cloud\.189\.cn|yun\.139\.com|caiyun\.139\.com|'
    r'caiyun\.feixin\.10086\.cn|pan\.xunlei\.com|guangyapan\.com|'
    r'(?:115\.com|115cdn\.com|anxia\.com)/s/)', re.I)
# 列表式：壳子 Vod.style type=list -> 单列横条（VodListHolder）；
# 不带 land/ratio，带了会把文件夹默认 list 覆盖回 rect 网格
_STYLE = {'style': {'type': 'list'}}


def _clean(s):
    if s is None:
        return ''
    s = re.sub(r'<[^>]+>', '', str(s))
    return _html.unescape(s).replace('\xa0', ' ').strip()


def _fmt_time(s):
    s = _clean(s)
    if not s:
        return ''
    # ISO 带 Z/时区：转北京时间（jar formatShareTimeLocal 同路）
    m = re.match(r'(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})', s)
    if m and (s.endswith('Z') or re.search(r'[+-]\d{2}:?\d{2}$', s)):
        try:
            base = time.mktime(time.strptime(m.group(1) + ' ' + m.group(2),
                                             '%Y-%m-%d %H:%M:%S'))
            off = 0
            mo = re.search(r'([+-])(\d{2}):?(\d{2})$', s)
            if mo:
                off = (int(mo.group(2)) * 3600 + int(mo.group(3)) * 60)
                if mo.group(1) == '-':
                    off = -off
            # mktime 按沙箱/手机本地时区解释，先归一到 UTC 再加 8 小时
            utc = base - time.timezone - off
            return time.strftime('%Y-%m-%d %H:%M:%S',
                                 time.gmtime(utc + 8 * 3600))
        except Exception:
            pass
    s = s.replace('T', ' ')
    if '.' in s:
        s = s.split('.')[0]
    return s[:19]


class Spider(_BaseSpider):
    host = _HOST
    headers = {'User-Agent': _UA}
    _cache = {}
    _last_kw = ''

    def init(self, extend=''):
        try:
            e = str(extend or '').strip()
            if e.startswith('http'):
                self.host = e.rstrip('/')
            elif e:
                d = json.loads(e)
                if isinstance(d, dict):
                    h = d.get('host') or d.get('api') or d.get('url')
                    if h:
                        self.host = str(h).rstrip('/')
        except Exception:
            pass
        self._ext_host = self.host if getattr(self, 'host', '') not in ('', _HOST) else ''
        if not getattr(self, 'host', ''):
            self.host = _HOST
        self.headers = {'User-Agent': _UA}

    def getName(self):
        return '盘搜┃综合'

    def _get_json(self, url, timeout=8):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': _UA, 'Accept': 'application/json',
                'Accept-Encoding': 'gzip'})
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                data = r.read()
                if (r.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            return json.loads(data.decode('utf-8', 'ignore'), strict=False)
        except Exception:
            return None

    def _parse_merged(self, j, out, seen, kw=''):
        if not isinstance(j, dict):
            return
        if j.get('code') not in (None, 0, '0'):
            return
        data = j.get('data') if isinstance(j.get('data'), dict) else j
        merged = data.get('merged_by_type') or data.get('merged') or {}
        got = 0
        if isinstance(merged, dict):
            for raw_key, arr in merged.items():
                key = _ALIAS.get(str(raw_key).strip().lower())
                if key and isinstance(arr, list):
                    for item in arr:
                        if isinstance(item, dict):
                            got += 1
                            self._add_item(out, seen, key, item)
        if got:
            return
        # merged 为空才兜底 results，且只收标题含关键词的（防杂链灌水）
        for res in data.get('results') or []:
            if not isinstance(res, dict):
                continue
            title = str(res.get('title') or res.get('note') or '')
            if kw and kw not in title:
                continue
            for lk in res.get('links') or []:
                if not isinstance(lk, dict):
                    continue
                key = _ALIAS.get(str(lk.get('type') or '').strip().lower())
                if not key:
                    continue
                item = dict(lk)
                item.setdefault('note', title)
                item.setdefault('datetime', res.get('datetime'))
                item.setdefault('source', res.get('source'))
                self._add_item(out, seen, key, item)

    def _add_item(self, out, seen, key, item):
        link = str(item.get('url') or '').strip()
        low = link.lower()
        # 去重键剥 pwd/password 参数与片段：同分享链不同提取码写法只留一条
        dedupe = re.sub(r'([?&])(pwd|password)=[^&#]*&?', r'\1',
                        link.split('#')[0]).rstrip('?&')
        # jar filterMergedArray：过滤阿里与磁力
        if not link or dedupe in seen or 'alipan' in low \
                or 'aliyundrive' in low or 'magnet:?xt' in low \
                or not _LINK_RE.search(link):
            return
        seen.add(dedupe)
        out.setdefault(key, []).append(item)

    def _run_jobs(self, jobs, kw, deadline, out, seen):
        # 并行跑一轮任务，等全部回来或到总截止（不再首结果后早退，
        # 小实例秒回、大实例慢回时早退正是结果少的根因）
        results = []
        lock = threading.Lock()

        def worker(idx, host, suffix):
            url = (host.rstrip('/') + '/api/search?kw='
                   + urllib.parse.quote(kw) + suffix)
            timeout = max(2, min(12, deadline - time.time()))
            j = self._get_json(url, timeout=timeout)
            with lock:
                results.append((idx, j))

        threads = []
        for idx, (host, suffix) in enumerate(jobs):
            t = threading.Thread(target=worker, args=(idx, host, suffix))
            t.daemon = True
            t.start()
            threads.append(t)
        for t in threads:
            t.join(max(0.1, deadline - time.time()))
        ok_big = 0
        with lock:
            snapshot = list(results)
        for idx, j in snapshot:
            if idx < 2 and isinstance(j, dict) \
                    and j.get('code') in (None, 0, '0'):
                ok_big += 1
            self._parse_merged(j, out, seen, kw)
        return ok_big

    def _search_merged(self, kw):
        # ext 指定 host 时只认它（双路）；否则任务表多实例并行合并。
        # 总预算 14 秒封顶（聚合 16 秒内）；第一轮总量 <40 且还有
        # 时间时，大实例再跑第二轮累积去重（每轮部分集不同）。
        if getattr(self, '_ext_host', ''):
            jobs = [(self.host, ''), (self.host, '&res=merge&src=tg')]
            jobs2 = jobs
        else:
            jobs, jobs2 = list(_JOBS), list(_JOBS2)
        deadline = time.time() + 14
        out, seen = {}, set()
        ok_big = self._run_jobs(jobs, kw, deadline, out, seen)
        total = sum(len(v) for v in out.values())
        # 无结果词且大实例已成功回空就不空转第二轮
        if total < 40 and time.time() < deadline - 3 \
                and (total > 0 or ok_big == 0):
            self._run_jobs(jobs2, kw, deadline, out, seen)
        # 片名含关键词的排前；每盘封顶 500 防大实例结果淹没列表
        for k in out:
            out[k].sort(key=lambda x: 0 if kw in str(x.get('note') or '')
                        or kw in str(x.get('title') or '') else 1)
            out[k] = out[k][:500]
        return dict((k, v) for k, v in out.items() if v)

    def _folder_card(self, key, count):
        card = {'vod_id': key, 'vod_name': '%s (%d)' % (_LABEL[key], count),
                'vod_pic': _PIC[key], 'vod_remarks': _LABEL[key],
                'vod_tag': 'folder', 'type_flag': '1'}
        card.update(_STYLE)
        return card

    def _item_card(self, key, item):
        link = str(item.get('url') or '').strip()
        pwd = str(item.get('password') or item.get('pwd') or '').strip()
        vod_id = link
        if pwd and 'pwd=' not in link and '访问码' not in link:
            vod_id = link + ('&' if '?' in link else '?') + 'pwd=' + pwd
        title = _clean(item.get('note')) or _clean(item.get('title')) \
            or _clean(item.get('name')) or _LABEL[key]
        invalid = False
        if item.get('valid') is False:
            invalid = True
        if str(item.get('status') or '').lower() in (
                'invalid', 'banned', 'dead', 'expired'):
            invalid = True
        # 照截图：标题不带盘名前缀，备注只写盘名（失效标失效）
        remarks = '资源已失效' if invalid else _LABEL[key]
        # 卡片直达 push://：三壳详情层 checkId 切 push_agent 交 vox
        card = {'vod_id': 'push://' + vod_id, 'vod_name': title,
                'vod_pic': _DEAD_PIC if invalid else _PIC[key],
                'vod_remarks': remarks}
        card.update(_STYLE)
        return card

    def homeContent(self, filter=False):
        # 照 jar：搜索型源不带分类，首页空、直接搜索出片
        return {'class': [], 'list': [], 'filters': {}}

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        key = _ALIAS.get(str(tid or '').strip().lower(), '')
        items = Spider._cache.get(key) or []
        if key and not items and Spider._last_kw:
            Spider._cache = self._search_merged(Spider._last_kw)
            items = Spider._cache.get(key) or []
        cards = [self._item_card(key, x) for x in items] if key else []
        per = 90
        total = len(cards)
        pagecount = max(1, (total + per - 1) // per)
        if pg > pagecount:
            return {'list': [], 'page': pg, 'pagecount': pagecount,
                    'limit': per, 'total': total}
        return {'list': cards[(pg - 1) * per:pg * per], 'page': pg,
                'pagecount': pagecount, 'limit': per, 'total': total}

    def searchContent(self, key, quick=False, pg='1'):
        kw = str(key or '').strip()
        if not kw:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20,
                    'total': 0}
        merged = self._search_merged(kw)
        Spider._cache = merged
        Spider._last_kw = kw
        lst = [self._folder_card(k, len(merged[k]))
               for k, _n, _p in _TYPES if merged.get(k)]
        return {'list': lst, 'page': 1, 'pagecount': 1,
                'limit': max(len(lst), 1), 'total': len(lst)}

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple)):
            vod_id = str(ids[0]) if ids else ''
        else:
            vod_id = str(ids or '')
        link = vod_id.strip()
        # 提取分享链与提取码（jar processExtractionCode 同路简化）
        m = re.search(r'(https?://[^\s"\'<>]+)', link)
        if m:
            link = m.group(1).rstrip(',，;；)）')
            mp = re.search(r'(?:提取码|访问码|密码)\s*[：:]?\s*([A-Za-z0-9]{4,8})',
                           vod_id)
            if mp and 'pwd=' not in link:
                link += ('&' if '?' in link else '?') + 'pwd=' + mp.group(1)
        key = ''
        for k, _n, _p in _TYPES:
            if k in link.lower() or _LABEL[k] in link:
                key = k
                break
        if not key:
            if 'pan.quark' in link:
                key = 'quark'
            elif 'drive.uc' in link:
                key = 'uc'
            elif 'pan.baidu' in link:
                key = 'baidu'
            elif 'cloud.189' in link:
                key = 'tianyi'
            elif '139.com' in link or '10086' in link:
                key = 'mobile'
            elif 'xunlei' in link:
                key = 'xunlei'
            elif '123' in link:
                key = '123'
            elif '115' in link or 'anxia' in link:
                key = '115'
        label = _LABEL.get(key, '网盘')
        vod = {'vod_id': vod_id, 'vod_name': label + '分享链接',
               'vod_pic': _PIC.get(key, _PIC['quark']),
               'vod_remarks': label, 'vod_content': link,
               'vod_play_from': '天扬盘搜·' + label,
               'vod_play_url': '正片$push://' + link}
        vod.update(_STYLE)
        return {'list': [vod]}

    def playerContent(self, flag, id, vipFlags=None):
        play_id = str(id or '').strip()
        if play_id.startswith('push://'):
            url = play_id
        else:
            url = 'push://' + play_id
        return {'parse': 0, 'url': url,
                'header': json.dumps({'User-Agent': _UA})}

    def localProxy(self, param):
        return [404, 'text/plain', b'not found', {}]
