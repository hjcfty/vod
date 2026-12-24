# -*- coding: utf-8 -*-
# 伯伯秒播 py 源（csp_WexAiBoBoGuard 转 py，深挖版）
# 后端：农民影视（Nmys，伯伯=农民伯伯改名）同模板站 vip.wwgz.cn:5200，
# 对齐旧 jar NongMin/Wwys 机制：vod-list/detail/play 页面、mac_url 选集、
# player js 解析兜底。真机身份：UA/Referer 与 jar 一致，ext 可传 host 换镜像。
import gzip
import html as _html
import io
import json
import re
import ssl
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self, local=False):
            return ''

_UA = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
_HOSTS = ['https://vip.wwgz.cn:5200', 'https://www.wwgz.cn', 'https://www.nmdvd.com']
_CLASSES = [('12', '国产剧'), ('4', '动漫'), ('1', '电影'), ('2', '电视剧'), ('3', '综艺'), ('26', '短剧')]
_SUB = {
    '1': [('全部', '1'), ('动作片', '5'), ('喜剧片', '6'), ('爱情片', '7'), ('科幻片', '8'),
          ('恐怖片', '9'), ('剧情片', '10'), ('战争片', '11'), ('惊悚片', '16'), ('奇幻片', '17')],
    '2': [('全部', '2'), ('国产剧', '12'), ('港台剧', '13'), ('日韩剧', '14'), ('欧美剧', '15')],
}
_AREA = ['全部', '大陆', '香港', '台湾', '美国', '韩国', '日本', '泰国', '新加坡', '印度', '英国', '法国', '其它']
_YEAR = ['全部'] + [str(y) for y in range(2026, 1999, -1)] + ['更早']
_ORDER = [('时间', 'time'), ('人气', 'hits'), ('评分', 'score')]


def _opts(pairs):
    return [{'n': n, 'v': v} for n, v in pairs]


def _filters():
    out = {}
    for tid, _name in _CLASSES:
        rows = []
        if tid in _SUB:
            rows.append({'key': 'cateId', 'name': '类型', 'value': _opts(_SUB[tid])})
        rows.append({'key': 'area', 'name': '地区',
                     'value': _opts([(a, '' if a == '全部' else a) for a in _AREA])})
        rows.append({'key': 'year', 'name': '年代',
                     'value': _opts([(y, '0' if y == '全部' else y) for y in _YEAR])})
        rows.append({'key': 'order', 'name': '排序', 'value': _opts(_ORDER)})
        out[tid] = rows
    return out


def _clean(s):
    if not s:
        return ''
    s = re.sub(r'<[^>]+>', '', s)
    return _html.unescape(s).replace('\xa0', ' ').strip()


def _remarks(s):
    # sBottom 把更新状态与评分粘在一起（如「更新至14集0.0」），剥掉尾巴评分
    return re.sub(r'\s*\d+\.\d+$', '', _clean(s)).strip()


class Spider(_BaseSpider):
    host = _HOSTS[0]
    headers = {'User-Agent': _UA, 'Referer': _HOSTS[0] + '/', 'Accept-Encoding': 'gzip'}

    def init(self, extend=''):
        if extend and isinstance(extend, str):
            e = extend.strip()
            if e.startswith('http'):
                self.host = e.rstrip('/')
            else:
                try:
                    d = json.loads(e)
                    if isinstance(d, dict) and d.get('host'):
                        self.host = str(d['host']).rstrip('/')
                except Exception:
                    pass
        self.headers = {'User-Agent': _UA, 'Referer': self.host + '/', 'Accept-Encoding': 'gzip'}

    def getName(self):
        return '伯伯秒播'

    # ---------- 基础 ----------
    def _get(self, url, data=None, timeout=12):
        ctx = ssl._create_unverified_context()
        last = None
        hosts = [self.host] + [h for h in _HOSTS if h != self.host]
        for h in hosts:
            u = url
            if u.startswith('/'):
                u = h + u
            elif self.host in u and h != self.host:
                u = u.replace(self.host, h, 1)
            try:
                req = urllib.request.Request(u, data=data, headers=self.headers)
                r = urllib.request.urlopen(req, timeout=timeout, context=ctx)
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
                txt = raw.decode('utf-8', 'ignore')
                if '缺少文件' in txt:
                    last = txt
                    continue
                if h != self.host and len(txt) > 1000:
                    self.host = h
                    self.headers['Referer'] = h + '/'
                return txt
            except Exception as e:
                last = e
                continue
        return '' if last is None else (last if isinstance(last, str) else '')

    def _parse_list(self, page):
        # 只取主列表 globalPicList / data_list，排除侧栏推荐
        region = page
        for mark in ('globalPicList', 'id="data_list"', "id='data_list'"):
            i = page.find(mark)
            if i >= 0:
                region = page[i:]
                break
        items = []
        seen = set()
        for m in re.finditer(r'<li>((?:(?!</li>).)*?)</li>', region, re.S):
            li = m.group(1)
            hm = re.search(r'href="[^"]*vod-detail-id-(\d+)[^"]*"', li)
            if not hm or hm.group(1) in seen:
                continue
            seen.add(hm.group(1))
            tm = re.search(r'<a[^>]+title="([^"]+)"', li) or re.search(r'class="sTit"[^>]*>([\s\S]*?)</span>', li)
            pm = (re.search(r'data-echo="([^"]+)"', li) or re.search(r'data-src="([^"]+)"', li)
                  or re.search(r'<img[^>]+src="([^"]+)"', li))
            rm = re.search(r'class="sBottom"[^>]*>([\s\S]*?)</span>\s*</span>', li)
            pic = pm.group(1) if pm else ''
            if pic.startswith('//'):
                pic = 'https:' + pic
            items.append({
                'vod_id': hm.group(1),
                'vod_name': _clean(tm.group(1)) if tm else '',
                'vod_pic': pic,
                'vod_remarks': _remarks(rm.group(1)) if rm else '',
                # 默认竖版海报 ratio=0.75 三列
                'land': 0, 'ratio': 0.75, 'style': {'type': 'rect', 'ratio': 0.75},
            })
            if len(items) >= 60:
                break
        return items

    # ---------- 六接口 ----------
    def homeContent(self, filter=False):
        page = self._get('/')
        return {
            'class': [{'type_id': t, 'type_name': n, 'land': 0, 'ratio': 0.75,
                       'style': {'type': 'rect', 'ratio': 0.75}} for t, n in _CLASSES],
            'filters': _filters(),
            'list': self._parse_list(page)[:30],
        }

    def homeVideoContent(self):
        return {'list': self._parse_list(self._get('/'))[:30]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        extend = extend or {}
        cate = str(extend.get('cateId') or tid)
        area = urllib.parse.quote(str(extend.get('area') or ''))
        year = str(extend.get('year') or '0')
        order = str(extend.get('order') or 'time')
        if order not in ('time', 'hits', 'score'):
            order = 'time'
        try:
            page_no = max(1, int(pg))
        except Exception:
            page_no = 1
        url = ('/vod-list-id-%s-pg-%d-order--by-%s-class-0-year-%s-letter--area-%s-lang-.html'
               % (cate, page_no, order, year, area))
        page = self._get(url)
        items = self._parse_list(page)
        pc = page_no
        nums = [int(x) for x in re.findall(r'vod-list-id-%s-pg-(\d+)-' % re.escape(cate), page)]
        if nums:
            pc = max(nums)
        if items and pc <= page_no and len(items) >= 30:
            pc = page_no + 1
        return {'list': items, 'page': page_no, 'pagecount': pc,
                'limit': 30, 'total': pc * 30}

    def detailContent(self, ids):
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        page = self._get('/vod-detail-id-%s.html' % vid)
        name_m = re.search(r'class="title"[^>]*>.*?<a[^>]*title="([^"]+)"', page, re.S) \
            or re.search(r'<title>《([^》]+)》', page)
        pic_m = re.search(r'class="page-hd".*?<img[^>]+src="([^"]+)"', page, re.S) \
            or re.search(r'<img[^>]+src="(https?://[^"]+\.(?:jpg|png)[^"]*)"', page)
        desc = {}
        for m in re.finditer(r'class="desc_item"[^>]*>([\s\S]*?)</div>', page):
            txt = _clean(m.group(1))
            if '：' in txt or ':' in txt:
                k, _, v = txt.replace(':', '：').partition('：')
                desc[k.strip()] = v.strip()
        intro_m = re.search(r'简\s*介：([\s\S]*?)(?:</p>|<script)', page)
        # 线路与选集：numList 分组，播放页 mac_url 补全整包
        froms, urls = [], []
        tabs = re.findall(r'class="hd"[^>]*>.*?</ul>', page, re.S)
        tab_names = []
        for t in tabs:
            tab_names += [_clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', t)]
        blocks = re.findall(r'class="numList"[^>]*>([\s\S]*?)</ul>', page)
        if not blocks:
            blocks = [page]
        for idx, block in enumerate(blocks):
            eps = re.findall(r'href="(/vod-play-id-%s-src-(\d+)-num-(\d+)\.html)"[^>]*>([^<]+)</a>' % vid, block)
            if not eps:
                continue
            src = eps[0][1]
            play_page = self._get(eps[0][0])
            mac = re.search(r"mac_url='([^']*)'", play_page)
            line_eps = []
            if mac and '$' in mac.group(1):
                for part in mac.group(1).split('#'):
                    if '$' in part:
                        en, eu = part.split('$', 1)
                        line_eps.append('%s$%s' % (_clean(en) or '播放', eu.strip()))
            if not line_eps:
                line_eps = ['%s$%s' % (_clean(n) or ('第%s集' % num), 'play:%s:%s:%s' % (vid, src, num))
                            for _u, _s, num, n in eps]
            lname = tab_names[idx] if idx < len(tab_names) and tab_names[idx] else ('线路%s' % (idx + 1))
            froms.append('天扬伯伯' + lname)
            urls.append('#'.join(line_eps))
        vod = {
            'vod_id': vid,
            'vod_name': _clean(name_m.group(1)) if name_m else '',
            'vod_pic': pic_m.group(1) if pic_m else '',
            'vod_remarks': _remarks(desc.get('状态', '')),
            'vod_actor': desc.get('主演', ''),
            'vod_director': desc.get('导演', ''),
            'vod_year': desc.get('年代', ''),
            'vod_content': _clean(intro_m.group(1)) if intro_m else '',
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def searchContent(self, key, quick=False, pg='1'):
        key = (key or '').strip()
        if not key:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}
        deadline = time.time() + 12
        page = self._get('/index.php?m=vod-search&wd=' + urllib.parse.quote(key), timeout=8)
        items = self._parse_list(page) if page and '缺少文件' not in page else []
        if not items:
            # 站方搜索模板缺失：并行扫各分类最新页按片名匹配兜底
            import concurrent.futures
            urls = ['/vod-list-id-%s-pg-%d-order--by-time-class-0-year-0-letter--area--lang-.html' % (tid, pg_no)
                    for tid, _n in _CLASSES for pg_no in (1, 2, 3)]
            found, seen = [], set()
            with concurrent.futures.ThreadPoolExecutor(max_workers=18) as ex:
                futs = [ex.submit(self._get, u, None, 8) for u in urls]
                try:
                    for fut in concurrent.futures.as_completed(futs, timeout=max(1, deadline - time.time())):
                        try:
                            c = fut.result()
                        except Exception:
                            continue
                        for it in self._parse_list(c):
                            if key in it['vod_name'] and it['vod_id'] not in seen:
                                seen.add(it['vod_id'])
                                found.append(it)
                except Exception:
                    pass
            items = found
        return {'list': items[:50], 'page': 1, 'pagecount': 1, 'limit': 50, 'total': len(items)}

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or '')
        if url.startswith('play:'):
            parts = url.split(':')
            if len(parts) == 4:
                page = self._get('/vod-play-id-%s-src-%s-num-%s.html' % (parts[1], parts[2], parts[3]))
                mac = re.search(r"mac_url='([^']*)'", page)
                if mac:
                    for part in mac.group(1).split('#'):
                        if '$' in part:
                            url = part.split('$', 1)[1].strip()
                            break
        if url.startswith('http') and ('.m3u8' in url or '.mp4' in url):
            return {'parse': 0, 'playUrl': '', 'url': url,
                    'header': json.dumps({'User-Agent': _UA, 'Referer': self.host + '/'})}
        # player js 解析兜底（对齐 NongMin：player/<code>.js -> 解析页 -> url）
        if '@' in url:
            code, real = url.split('@', 1)
            js = self._get('/player/%s.js' % code)
            m = re.search(r'(https?://[^\s"\'<>]*?url=)', js)
            if m:
                page = self._get(m.group(1) + real)
                m2 = re.search(r"url='([^']+)'", page) or re.search(r'"url"\s*:\s*"(https?://[^"]+)"', page)
                if m2:
                    return {'parse': 0, 'playUrl': '', 'url': m2.group(1),
                            'header': json.dumps({'User-Agent': _UA, 'Referer': self.host + '/'})}
                m3 = re.search(r'src="([^"]+)"', page)
                if m3 and m3.group(1).startswith('http'):
                    return {'parse': 0, 'playUrl': '', 'url': m3.group(1),
                            'header': json.dumps({'User-Agent': _UA, 'Referer': self.host + '/'})}
        return {'parse': 1, 'playUrl': '', 'url': url,
                'header': json.dumps({'User-Agent': _UA, 'Referer': self.host + '/'})}

    def localProxy(self, param):
        return [404, 'text/plain', b'not found', {}]
