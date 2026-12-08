# -*- coding: utf-8 -*-
# 看剧影视 py 源
# 来源：潇洒 jar（___0_a2nz.jar，MD5 32b8a984bb4b303504fcf552c76fbbfc）里的
# csp KanJuAI（com/github/catvod/spider/KanJuAI），站点 https://kanju18.com。
# 签名：HMAC-SHA256。签名字串 = METHOD大写 + "\n" + path（含查询串） + "\n" +
# 时间戳毫秒 + "\n" + nonce（16 随机字节小写 hex）；密钥取
# "557d0e4ae929f438da6bd84412374e6086b8af09b3fed54bf22601d5bf8c54a0" 的
# UTF-8 字节（注意：不是 hex 解码）；签名取小写 hex。请求头：
# User-Agent、x-ai-movie-timestamp、x-ai-movie-nonce、x-ai-movie-signature、
# x-ai-movie-client-name=movie-search-frontend、x-ai-movie-client-version=1.0.0、
# x-ai-movie-protocol-version=2026-07-05.library-v2.playback-v1；POST 体是 JSON，
# Content-Type: application/json; charset=utf-8。
# 播放前懒建立匿名会话：POST /v1/users/anonymous（体 "{}"），取响应
# Set-Cookie 里 ai_movie_session= 的值当 Cookie，后续请求都带上。
# 分类 7 个（剧集/电影/短剧/动漫/综艺/纪录片/体育）；Java 蜘蛛不定义筛选行，
# catalog 接口参数写死 sort=trending&window=week，只认 kind/page/limit，
# 故本源不设筛选行，categoryContent 收到筛选字典也只做防御式忽略。
# 线路：详情调 /v1/playback/resolve/<token>?view=compact 取 line_options，
# 按 preference_weight 降序；播放调同一接口取线路，resolve:// 开头的票
# 再 POST /v1/playback/resolve-line?view=compact（体 {"ticket": ...}）换直链。
# 线路名命中 init ext 的 blockedFroms 关键词时跳过（无关键词表时不过滤）。
import hashlib
import hmac
import json
import os
import re
import time
import urllib.parse

import requests

from base.spider import Spider


_KJ_HOST = 'https://kanju18.com'
_KJ_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36'
_KJ_SIGN_KEY = '557d0e4ae929f438da6bd84412374e6086b8af09b3fed54bf22601d5bf8c54a0'
_KJ_CLIENT_NAME = 'movie-search-frontend'
_KJ_CLIENT_VERSION = '1.0.0'
_KJ_PROTOCOL_VERSION = '2026-07-05.library-v2.playback-v1'
_KJ_HOME_FEED = '/v1/feed/home?scope=public&mode=preview&sections=8&cards=12'
_KJ_PAGE_SIZE = 24
_KJ_CATS = [
    ('series', '剧集'),
    ('movie', '电影'),
    ('short_drama', '短剧'),
    ('anime', '动漫'),
    ('variety', '综艺'),
    ('documentary', '纪录片'),
    ('sports', '体育'),
]


def _first_n(val, n=6):
    out = []
    if isinstance(val, list):
        for s in val[:n]:
            s = str(s or '').strip()
            if s:
                out.append(s)
    return out


def _opt_int(obj, key):
    try:
        return int(obj.get(key) or 0)
    except Exception:
        return 0


class Spider(Spider):
    def getName(self):
        return '看剧影视'

    def init(self, extend=''):
        self.host = _KJ_HOST
        self.name = '看剧AI'
        self.hosts = []
        self.cookie = ''
        self.blocked = []
        self.session = requests.Session()
        try:
            ext = (extend or '').strip()
            if ext:
                if ext.startswith('{'):
                    obj = json.loads(ext)
                    sites = obj.get('site')
                    if isinstance(sites, list):
                        for s in sites:
                            self._add_host(s)
                    elif isinstance(sites, str):
                        for s in re.split(r'[,;]', sites):
                            self._add_host(s)
                    name = obj.get('name')
                    if isinstance(name, str) and name.strip():
                        self.name = name.strip()
                    self._set_blocked(obj.get('blockedFroms'))
                else:
                    for s in re.split(r'[,;]', ext):
                        self._add_host(s)
        except Exception:
            pass
        if self.host not in self.hosts:
            self.hosts.append(self.host)
        self.host = self.hosts[0]

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def getDependence(self):
        return []

    def destroy(self):
        pass

    # ---------------------------------------------------------- 内部工具
    def _add_host(self, url):
        try:
            u = str(url or '').strip().rstrip('/')
            if u and u.startswith('http') and u not in self.hosts:
                self.hosts.append(u)
        except Exception:
            pass

    def _set_blocked(self, obj):
        self.blocked = []
        try:
            if isinstance(obj, list):
                for s in obj:
                    s = str(s or '').strip()
                    if s:
                        self.blocked.append(s)
            elif isinstance(obj, str) and obj.strip():
                for s in re.split(r'[,，]', obj):
                    s = str(s or '').strip()
                    if s:
                        self.blocked.append(s)
        except Exception:
            self.blocked = []

    def _blocked_line(self, label):
        if not self.blocked or not label:
            return False
        low = str(label).lower()
        for kw in self.blocked:
            if kw and str(kw).lower() in low:
                return True
        return False

    def _headers(self, method, path):
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        sign_str = '%s\n%s\n%s\n%s' % (method.upper(), path, ts, nonce)
        sig = hmac.new(_KJ_SIGN_KEY.encode('utf-8'),
                       sign_str.encode('utf-8'),
                       hashlib.sha256).hexdigest()
        headers = {
            'User-Agent': _KJ_UA,
            'x-ai-movie-timestamp': ts,
            'x-ai-movie-nonce': nonce,
            'x-ai-movie-signature': sig,
            'x-ai-movie-client-name': _KJ_CLIENT_NAME,
            'x-ai-movie-client-version': _KJ_CLIENT_VERSION,
            'x-ai-movie-protocol-version': _KJ_PROTOCOL_VERSION,
        }
        if self.cookie:
            headers['Cookie'] = self.cookie
        return headers

    def _req(self, base, method, path, body=None):
        try:
            url = base + path
            headers = self._headers(method, path)
            if method == 'POST':
                headers['Content-Type'] = 'application/json; charset=utf-8'
                r = self.session.post(url, data=body, headers=headers, timeout=15)
            else:
                r = self.session.get(url, headers=headers, timeout=15)
            text = r.text or ''
            if not text.startswith('{'):
                return None
            obj = json.loads(text)
            if not isinstance(obj, dict):
                return None
            if 'error' in obj or 'errorCode' in obj:
                return None
            return obj
        except Exception:
            return None

    def _get(self, path):
        obj = self._req(self.host, 'GET', path)
        if obj is not None:
            return obj
        for h in list(self.hosts):
            if h == self.host:
                continue
            obj = self._req(h, 'GET', path)
            if obj is not None:
                self.host = h
                return obj
        return None

    def _post(self, path, body):
        obj = self._req(self.host, 'POST', path, body)
        if obj is not None:
            return obj
        for h in list(self.hosts):
            if h == self.host:
                continue
            obj = self._req(h, 'POST', path, body)
            if obj is not None:
                self.host = h
                return obj
        return None

    def _anonymous(self):
        if self.cookie:
            return True
        try:
            url = self.host + '/v1/users/anonymous'
            headers = self._headers('POST', '/v1/users/anonymous')
            headers['Content-Type'] = 'application/json; charset=utf-8'
            r = self.session.post(url, data='{}', headers=headers, timeout=15)
            cookies = []
            try:
                raw = r.raw.headers
                if raw is not None:
                    cookies = raw.getlist('Set-Cookie') or []
            except Exception:
                cookies = []
            if not cookies:
                sc = r.headers.get('Set-Cookie') or ''
                if sc:
                    cookies = [sc]
            for c in cookies:
                c = (c or '').strip()
                if c.startswith('ai_movie_session=') and not c.startswith('ai_movie_session=;'):
                    self.cookie = c.split(';', 1)[0].strip()
        except Exception:
            pass
        return bool(self.cookie)

    def _vod_item(self, card):
        if not isinstance(card, dict):
            return None
        return {
            'vod_id': str(card.get('id') or ''),
            'vod_name': str(card.get('title') or ''),
            'vod_pic': str(card.get('poster_url') or ''),
            'vod_remarks': str(card.get('remarks') or ''),
        }

    def _line_names(self, token):
        lines = []
        try:
            obj = self._get('/v1/playback/resolve/%s?view=compact' % token)
            if not obj:
                return lines
            opts = [o for o in (obj.get('line_options') or []) if isinstance(o, dict)]
            opts.sort(key=lambda o: _opt_int(o, 'preference_weight'), reverse=True)
            for o in opts:
                label = str(o.get('label') or '') or str(o.get('id') or '')
                if not label or label in lines:
                    continue
                if self._blocked_line(label):
                    continue
                lines.append(label)
            if not lines and self.blocked:
                for o in opts:
                    label = str(o.get('label') or '') or str(o.get('id') or '')
                    if label:
                        lines.append(label)
                        break
        except Exception:
            pass
        return lines

    # ---------------------------------------------------------- 六接口
    def homeContent(self, filter):
        cats = [{'type_id': tid, 'type_name': name} for tid, name in _KJ_CATS]
        return {'class': cats, 'filters': {}}

    def homeVideoContent(self):
        vods = []
        try:
            obj = self._get(_KJ_HOME_FEED)
            sections = (obj or {}).get('sections') or []
            seen = set()
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                cards = sec.get('cards') or []
                for card in cards:
                    if not isinstance(card, dict):
                        continue
                    vid = str(card.get('id') or '')
                    if not vid or vid in seen:
                        continue
                    seen.add(vid)
                    item = self._vod_item(card)
                    if item:
                        vods.append(item)
        except Exception:
            pass
        return {'list': vods}

    def categoryContent(self, tid, pg, filter, ext):
        try:
            page = int(str(pg).strip())
        except Exception:
            page = 1
        if page < 1:
            page = 1
        # 后端 catalog 只认 kind/page/limit，sort/window 写死；
        # 壳子传来的筛选字典一律防御式忽略，不崩、不误用。
        try:
            if isinstance(filter, dict):
                _ = filter.get('sort') or filter.get('area') or filter.get('year')
        except Exception:
            pass
        path = '/v1/browse/catalog?sort=trending&window=week&kind=%s&page=%d&limit=%d' % (
            urllib.parse.quote(str(tid), safe=''), page, _KJ_PAGE_SIZE)
        vods = []
        pagecount = 1
        total = 0
        try:
            obj = self._get(path)
            if obj:
                cards = obj.get('cards') or []
                for card in cards:
                    item = self._vod_item(card)
                    if item and item.get('vod_id'):
                        vods.append(item)
                pagination = obj.get('pagination') or {}
                try:
                    total = int(pagination.get('total') or 0)
                except Exception:
                    total = 0
                if total > 0:
                    pagecount = -(-total // _KJ_PAGE_SIZE)
        except Exception:
            pass
        return {'list': vods, 'page': page, 'pagecount': pagecount,
                'limit': _KJ_PAGE_SIZE, 'total': total}

    def detailContent(self, args):
        vid = ''
        try:
            vid = str(args[0])
        except Exception:
            return {'list': []}
        if not vid:
            return {'list': []}
        obj = self._get('/v1/catalog/%s/detail' % vid)
        if not obj:
            return {'list': []}
        year = obj.get('year')
        try:
            year_s = str(int(year)) if year else ''
        except Exception:
            year_s = str(year or '')
        vod = {
            'vod_id': vid,
            'vod_name': str(obj.get('title') or ''),
            'vod_pic': str(obj.get('poster_url') or ''),
            'vod_remarks': str(obj.get('remarks') or ''),
            'vod_content': str(obj.get('description') or ''),
            'vod_year': year_s,
            'vod_area': str(obj.get('area') or ''),
            'vod_actor': '/'.join(_first_n(obj.get('actors'), 6)),
            'vod_director': '/'.join(_first_n(obj.get('directors'), 6)),
        }
        episodes = obj.get('episodes') or []
        if not episodes:
            ep_obj = self._get('/v1/catalog/%s/episodes?limit=500&offset=0' % vid)
            if ep_obj:
                episodes = ep_obj.get('episodes') or []
        plays = []
        for idx, ep in enumerate(episodes):
            if not isinstance(ep, dict):
                continue
            token = str(ep.get('token') or '')
            if not token:
                continue
            title = str(ep.get('title') or '')
            if not title:
                try:
                    num = int(ep.get('number') or (idx + 1))
                except Exception:
                    num = idx + 1
                title = '第%d集' % num
            plays.append('%s$%s' % (title, token))
        if not plays:
            return {'list': []}
        token0 = plays[0].rsplit('$', 1)[-1]
        lines = self._line_names(token0)
        if len(lines) > 1:
            vod['vod_play_from'] = '$$$'.join(lines)
            vod['vod_play_url'] = '$$$'.join(['#'.join(plays)] * len(lines))
        else:
            vod['vod_play_from'] = lines[0] if lines else self.name
            vod['vod_play_url'] = '#'.join(plays)
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        vods = []
        try:
            path = '/v1/suggest?q=%s&limit=20&mode=home&scope=public' % (
                urllib.parse.quote(str(key), safe=''))
            obj = self._get(path)
            suggestions = (obj or {}).get('suggestions') or []
            for item in suggestions:
                if not isinstance(item, dict):
                    continue
                target = item.get('target') or {}
                if not isinstance(target, dict):
                    continue
                vid = str(target.get('variant_id') or '')
                if not vid:
                    continue
                vods.append({
                    'vod_id': vid,
                    'vod_name': str(item.get('label') or ''),
                    'vod_pic': '',
                    'vod_remarks': str(item.get('subtitle') or ''),
                })
        except Exception:
            pass
        return {'list': vods}

    def playerContent(self, flag, id, vipFlags):
        token = str(id or '')
        if not token:
            return {'parse': 0, 'url': '', 'msg': '播放解析失败：无可用线路'}
        self._anonymous()
        obj = self._get('/v1/playback/resolve/%s?view=compact' % token)
        if not obj:
            return {'parse': 0, 'url': '', 'msg': '播放解析失败：无可用线路'}
        opts = [o for o in (obj.get('line_options') or []) if isinstance(o, dict)]
        if not opts:
            return {'parse': 0, 'url': '', 'msg': '播放解析失败：无可用线路'}
        opts.sort(key=lambda o: _opt_int(o, 'preference_weight'), reverse=True)
        if flag:
            for idx, o in enumerate(opts):
                if str(o.get('label') or '') == str(flag):
                    opts.insert(0, opts.pop(idx))
                    break
        tried = 0
        for o in opts:
            label = str(o.get('label') or '')
            if self._blocked_line(label):
                continue
            tried += 1
            if tried > 6:
                break
            url = str(o.get('url') or '')
            url_kind = str(o.get('url_kind') or '')
            if url.startswith('resolve://'):
                ticket = url[10:]
                body = json.dumps({'ticket': ticket})
                res = self._post('/v1/playback/resolve-line?view=compact', body)
                if not res:
                    continue
                line = res.get('line') or {}
                if not isinstance(line, dict):
                    continue
                url = str(line.get('url') or '')
                url_kind = str(line.get('url_kind') or '')
            if not url or not url.startswith('http'):
                continue
            if '.jpg' in url or '.png' in url:
                continue
            result = {'parse': 0, 'url': url}
            if '.m3u8' in url or url_kind == 'm3u8':
                result['format'] = 'application/x-mpegURL'
            return result
        return {'parse': 0, 'url': '', 'msg': '播放地址获取失败'}
