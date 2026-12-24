# -*- coding: utf-8 -*-
# 独播库 py 源（csp_WexAiDuBoKuGuard 转 py，深挖版）
# 站点 api.dbokutv.com，签名 sign/token/ssid + 分段反转 base64 解码
import base64
import gzip
import json
import random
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

_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36'


def _opts(vals):
    return [{'n': v, 'v': '' if v in ('全部', '时间') else v} for v in vals]


_LETTER = _opts(['全部'] + [chr(c) for c in range(65, 91)] + ['0~9'])
_ORDER = _opts(['时间', '人气', '评分'])
_DRAMA_CLASS = ['全部', '悬疑', '武侠', '科幻', '都市', '爱情', '古装', '战争', '青春', '偶像', '喜剧', '家庭', '奇幻', '剧情', '乡村', '年代', '警匪', '谍战', '历险', '罪案', '宫廷', '经典', '动作', '惊悚', '历史', '穿越', '同性']
_DRAMA_AREA = ['全部', '大陆', '香港', '台湾', '韩国', '日本', '新加坡', '泰国']
_DRAMA_YEAR = ['全部', '2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017', '更早']
_DRAMA_LANG = ['全部', '国语', '粤语', '韩语', '泰语', '日语']


def _rows(cls, area, year, lang):
    return [
        {'key': 'class', 'name': '剧情', 'value': _opts(cls)},
        {'key': 'area', 'name': '地区', 'value': _opts(area)},
        {'key': 'year', 'name': '年份', 'value': _opts(year)},
        {'key': 'lang', 'name': '语言', 'value': _opts(lang)},
        {'key': 'letter', 'name': '字母', 'value': _LETTER},
        {'key': 'order', 'name': '排序', 'value': _ORDER},
    ]


_DRAMA_ROWS = _rows(_DRAMA_CLASS, _DRAMA_AREA, _DRAMA_YEAR, _DRAMA_LANG)


class Spider(_BaseSpider):
    _cache = {}
    host = 'https://api.dbokutv.com'
    headers = {'User-Agent': _UA, 'Referer': 'https://www.dbku.tv/', 'Accept-Encoding': 'gzip'}

    def init(self, extend=''):
        if extend and isinstance(extend, str) and extend.startswith('http'):
            self.host = extend.rstrip('/')

    # ---------- 基础 ----------
    def _sign(self, raw):
        rnd = random.Random(int(time.time() * 1000) % 2147483647)
        rn = rnd.randint(0, 800000000)
        a = '%d%d' % (rn + 100000000, 900000000 - rn)
        b = str(int(time.time()))
        inter = []
        for i in range(min(len(a), len(b))):
            inter.append(a[i]); inter.append(b[i])
        inter.append(a[min(len(a), len(b)):])
        ssid = base64.b64encode(''.join(inter).encode()).decode().replace('=', '.')
        chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
        sign = ''.join(rnd.choice(chars) for _ in range(60))
        token = ''.join(rnd.choice(chars) for _ in range(38))
        sep = '&' if '?' in raw else '?'
        return '%s%ssign=%s&token=%s&ssid=%s' % (raw, sep, sign, token, ssid)

    def _get(self, path, timeout=12, retries=5):
        hit = self._cache.get(path)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        # 站方偶发截断响应（IncompleteRead），重试
        last = None
        for attempt in range(retries):
            try:
                url = self._sign(self.host + path)
                req = urllib.request.Request(url, headers=self.headers)
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                    data = r.read()
                    if r.headers.get('Content-Encoding') == 'gzip':
                        data = gzip.decompress(data)
                result = json.loads(data.decode('utf-8', 'ignore'))
                self._cache[path] = (time.time(), result)
                return result
            except Exception as e:
                last = e
                time.sleep(1.2 * (attempt + 1))
        raise last

    @staticmethod
    def _decode(data):
        if not data or not isinstance(data, str):
            return ''
        s = data.strip('\'"')
        if not s:
            return ''
        p = ''.join(s[i:i + 10][::-1] for i in range(0, len(s), 10)).replace('.', '=')
        p += '=' * ((4 - len(p) % 4) % 4)
        try:
            return base64.b64decode(p).decode('utf-8', 'ignore')
        except Exception:
            return ''

    @staticmethod
    def _pic(url):
        if url and 'image.tmdb.org/t/p/w300/' in url:
            return url.replace('/t/p/w300/', '/t/p/w500/', 1)
        return url or ''

    def _card(self, i):
        return {
            'vod_id': self._decode(i.get('DId') or i.get('DuId')),
            'vod_name': i.get('Name', ''),
            'vod_pic': self._pic(self._decode(i.get('TnId'))),
            'vod_remarks': i.get('Tag', ''),
            'vod_actor': i.get('Actor', ''),
        }

    # ---------- 六接口 ----------
    def homeContent(self, filter):
        classes = [
            (1, '电影'), (2, '连续剧'), (13, '陆剧'), (15, '日韩剧'),
            (14, '台泰剧'), (20, '港剧'), (21, '短剧'), (3, '综艺'), (4, '动漫'),
        ]
        result = {'class': [{'type_id': t, 'type_name': n} for t, n in classes]}
        if filter:
            result['filters'] = {
                '1': _rows(
                    ['全部', '喜剧', '爱情', '恐怖', '动作', '科幻', '剧情', '警匪', '战争', '犯罪', '动画', '奇幻', '武侠', '冒险', '悬疑', '惊悚', '古装', '同性'],
                    ['全部', '大陆', '香港', '台湾', '韩国', '英国', '法国', '加拿大', '澳大利亚'],
                    ['全部', '2026', '2025', '2024', '2023', '2022', '2020', '2019'],
                    ['全部', '国语', '粤语', '韩语', '英语', '法语']),
                '2': _DRAMA_ROWS, '13': _DRAMA_ROWS, '15': _DRAMA_ROWS,
                '14': _DRAMA_ROWS, '20': _DRAMA_ROWS, '21': _DRAMA_ROWS,
                '3': _rows(
                    ['全部', '真人秀', '选秀', '竞演', '情感', '旅游', '音乐', '美食', '纪实', '生活', '游戏互动', '竞技', '搞笑', '脱口秀'],
                    ['全部', '大陆', '韩国'],
                    ['全部', '2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '更早'],
                    ['全部', '国语', '韩语']),
                '4': _rows(
                    ['全部', '武侠', '科幻', '热血', '推理', '爆笑', '冒险', '校园', '动作', '机战', '竞技', '少女', '格斗', '恋爱', '魔幻'],
                    ['全部', '大陆', '日本', '法国', '美国'],
                    ['全部', '2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017', '2015'],
                    ['全部', '国语', '日语', '英语']),
            }
        return result

    def homeVideoContent(self):
        try:
            data = self._get('/home')
        except Exception:
            return {'list': []}
        videos, seen = [], set()
        for sec in data if isinstance(data, list) else []:
            for j in sec.get('VodList', []) or []:
                card = self._card(j)
                if card['vod_id'] and card['vod_id'] not in seen:
                    seen.add(card['vod_id'])
                    videos.append(card)
        return {'list': videos}

    def categoryContent(self, tid, pg, filter, extend):
        extend = extend if isinstance(extend, dict) else {}
        q = lambda k: urllib.parse.quote(str(extend.get(k, '') or ''))
        pg_str = '' if str(pg) == '1' else str(pg)
        path = '/vodshow/%s-%s-%s-%s-%s-%s---%s---%s' % (
            tid, q('area'), q('order'), q('class'), q('lang'), q('letter'), pg_str, q('year'))
        try:
            data = self._get(path)
        except Exception:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 48, 'total': 0}
        videos = [self._card(i) for i in data.get('VodList', []) or []]
        pagecount = 1
        for j in data.get('PaginationList', []) or []:
            if j.get('Type') == 'ShortPage' and '/' in str(j.get('Name', '')):
                try:
                    pagecount = int(str(j['Name']).split('/')[1]) or 1
                except Exception:
                    pass
        return {'list': videos, 'page': pg, 'pagecount': pagecount,
                'limit': 48, 'total': pagecount * 48}

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        data = self._get(str(vid))
        play = []
        for i in data.get('Playlist', []) or []:
            name = str(i.get('EpisodeName', '正片')).replace('$', ' ').replace('#', ' ')
            play.append('%s$%s' % (name, self._decode(i.get('VId') or i.get('VuId'))))
        actor = data.get('Actor') or []
        video = {
            'vod_id': str(vid),
            'vod_name': data.get('Name', ''),
            'vod_pic': self._pic(self._decode(data.get('TnId'))),
            'vod_remarks': '评分：%s' % data.get('Rating', ''),
            'vod_year': str(data.get('ReleaseYear', '')),
            'vod_area': data.get('Region', ''),
            'vod_actor': ','.join(actor) if isinstance(actor, list) else str(actor),
            'vod_director': data.get('Director', ''),
            'vod_content': data.get('Description', ''),
            'vod_play_from': '天扬独播库',
            'vod_play_url': '#'.join(play),
            'type_name': ','.join([str(data.get(k, '')) for k in ('Genre', 'Scenario', 'Language') if data.get(k)]),
        }
        return {'list': [video]}

    def searchContent(self, key, quick, pg='1'):
        try:
            data = self._get('/vodsearch?wd=' + urllib.parse.quote(str(key)), timeout=6, retries=2)
        except Exception:
            return {'list': [], 'page': pg}
        videos = []
        for i in data if isinstance(data, list) else []:
            card = self._card(i)
            card['vod_score'] = str(i.get('Rating', ''))
            videos.append(card)
        return {'list': videos, 'page': pg, 'pagecount': 1, 'limit': len(videos), 'total': len(videos)}

    def playerContent(self, flag, video_id, vip_flags):
        data = self._get(str(video_id))
        url = self._decode(data.get('HId'))
        header = {'User-Agent': _UA, 'Referer': 'https://w.duboku.io/', 'Origin': 'https://w.duboku.io'}
        return {'jx': 0, 'parse': 0, 'url': url, 'header': json.dumps(header)}

    def localProxy(self, param):
        return [404, 'text/plain', b'not found', {}]

    def getName(self):
        return '独播库'

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
