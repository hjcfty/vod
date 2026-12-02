import html
import json
import math
import requests
from urllib.parse import quote, unquote
from base.spider import Spider


SINGERS = [
    ('周杰伦', 'https://img4.kuwo.cn/star/albumcover/240/s3s94/93/211513640.jpg'),
    ('林俊杰', 'https://img4.kuwo.cn/star/albumcover/240/s4s60/86/1922632933.jpg'),
    ('陈奕迅', 'https://img4.kuwo.cn/star/albumcover/240/s4s66/70/1259603879.jpg'),
    ('薛之谦', 'https://img4.kuwo.cn/star/albumcover/240/82/10/1723937125.jpg'),
    ('李荣浩', 'https://img4.kuwo.cn/star/albumcover/240/s4s24/50/1914774364.jpg'),
    ('邓紫棋', 'https://img4.kuwo.cn/star/albumcover/240/s4s45/56/2321607745.jpg'),
    ('周深', 'https://img4.kuwo.cn/star/albumcover/240/s4s36/70/1803310586.jpg'),
    ('毛不易', 'https://img4.kuwo.cn/star/albumcover/240/s4s16/35/3505030198.jpg'),
    ('蔡依林', 'https://img4.kuwo.cn/star/albumcover/240/s4s26/76/2333532971.jpg'),
    ('五月天', 'https://img4.kuwo.cn/star/albumcover/240/45/72/3826466451.jpg'),
    ('张杰', 'https://img4.kuwo.cn/star/albumcover/240/s4s45/88/2992154346.jpg'),
    ('王菲', 'https://img4.kuwo.cn/star/albumcover/240/s4s18/56/611967730.jpg'),
]
CATEGORIES = [
    ('bang', '排行榜', '热歌'),
    ('yueyu', '粤语', '粤语'),
    ('hanyu', '韩语', '韩语歌'),
    ('riyu', '日语', '日语歌'),
]


class Spider(Spider):
    def init(self, extend):
        self.search_host = 'http://search.kuwo.cn'
        self.play_host = 'https://music.nxinxz.com/kw.php'
        if extend:
            try:
                ext = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(ext, dict) and ext.get('host'):
                    self.search_host = ext['host'].rstrip('/')
                elif isinstance(extend, str) and extend.startswith('http'):
                    self.search_host = extend.rstrip('/')
            except Exception:
                pass
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36',
            'Referer': 'http://www.kuwo.cn/',
        })

    def getName(self):
        return '酷我音乐搜索'

    def _artwork(self, short):
        if not short:
            return ''
        idx = short.find('/')
        if idx == -1:
            return ''
        return 'https://img4.kuwo.cn/star/albumcover/240' + short[idx:]

    def _item(self, v, origin, pg):
        sid = str(v.get('MUSICRID', '')).replace('MUSIC_', '')
        name = html.unescape(v.get('NAME', '') or '')
        artist = html.unescape(v.get('ARTIST', '') or '')
        return {
            'vod_id': sid + '|' + quote(name, safe='') + '|' + quote(artist, safe='') + '|' + quote(origin, safe='') + '|' + str(pg),
            'vod_name': name,
            'vod_pic': self._artwork(v.get('web_albumpic_short', '') or ''),
            'vod_actor': artist,
            'vod_remarks': html.unescape(v.get('ALBUM', '') or ''),
        }

    def _decode_id(self, vid):
        parts = str(vid or '').split('|')
        if len(parts) >= 5:
            try:
                return parts[0], unquote(parts[1]), unquote(parts[2]), unquote(parts[3]), int(parts[4]) if parts[4].isdigit() else 1
            except Exception:
                return parts[0], '', '', '', 1
        return str(vid or ''), '', '', '', 1

    def _origin_key(self, origin):
        if not origin:
            return ''
        if origin.startswith('singer:'):
            return origin[len('singer:'):]
        if origin.startswith('cat:'):
            tid = origin[len('cat:'):]
            for cid, name, ckey in CATEGORIES:
                if tid == cid:
                    return ckey
            return tid
        if origin.startswith('search:'):
            return origin[len('search:'):]
        return origin

    def _search(self, key, pg, origin=''):
        if not key:
            return [], 0, 0
        params = {
            'client': 'kt',
            'all': key,
            'pn': pg - 1,
            'rn': 30,
            'uid': '2574109560',
            'ver': 'kwplayer_ar_8.5.4.2',
            'vipver': '1',
            'ft': 'music',
            'cluster': '0',
            'strategy': '2012',
            'encoding': 'utf8',
            'rformat': 'json',
            'vermerge': '1',
            'mobi': '1',
        }
        try:
            r = self.session.get(self.search_host + '/r.s', params=params, timeout=15)
            text = r.text.strip()
            if text.startswith('callback(') or text.startswith('jsonp('):
                text = text[text.index('(') + 1:text.rindex(')')]
            d = json.loads(text)
        except Exception:
            return [], 0, 0
        items = d.get('abslist') or []
        try:
            total = int(d.get('TOTAL') or 0)
        except Exception:
            total = 0
        pagecount = int(math.ceil(total / 30)) if total > 0 else 0
        return [self._item(v, origin, pg) for v in items if str(v.get('MUSICRID', ''))], total, pagecount

    def _songinfo(self, sid):
        try:
            r = self.session.get(
                'http://m.kuwo.cn/newh5/singles/songinfoandlrc',
                params={'musicId': sid, 'httpStatus': '1'},
                headers={'Referer': 'http://m.kuwo.cn/play_detail/' + sid},
                timeout=15,
            )
            d = json.loads(r.text.strip())
        except Exception:
            return {}
        if not isinstance(d, dict):
            return {}
        data = d.get('data') or {}
        if not isinstance(data, dict):
            return {}
        info = data.get('songinfo') or {}
        return info if isinstance(info, dict) else {}

    def homeContent(self, filter):
        classes = [{'type_id': tid, 'type_name': name} for tid, name, key in CATEGORIES]
        singers = [{
            'vod_id': 'singer_' + name,
            'vod_name': name,
            'vod_pic': pic,
            'vod_actor': '',
            'vod_remarks': '歌手',
            'vod_tag': 'folder',
        } for name, pic in SINGERS]
        return {'class': classes, 'list': singers}

    def homeVideoContent(self):
        singers = [{
            'vod_id': 'singer_' + name,
            'vod_name': name,
            'vod_pic': pic,
            'vod_actor': '',
            'vod_remarks': '歌手',
            'vod_tag': 'folder',
        } for name, pic in SINGERS]
        return {'list': singers, 'page': 1, 'pagecount': int(math.ceil(len(singers) / 30)) if singers else 0, 'limit': 30, 'total': len(singers)}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        if pg < 1:
            pg = 1
        tid = str(tid or '')
        key = ''
        origin = ''
        if tid.startswith('singer_'):
            key = tid[len('singer_'):]
            origin = 'singer:' + key
        else:
            for cid, name, ckey in CATEGORIES:
                if tid == cid:
                    key = ckey
                    origin = 'cat:' + cid
                    break
            if not key and tid:
                key = tid
                origin = 'cat:' + tid
        if not key:
            return {'page': pg, 'pagecount': 0, 'limit': 30, 'total': 0, 'list': []}
        items, total, pagecount = self._search(key, pg, origin)
        return {'page': pg, 'pagecount': pagecount, 'limit': 30, 'total': total, 'list': items}

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, list) else ids
        sid, fallback_name, fallback_artist, origin, origin_pg = self._decode_id(raw)
        info = self._songinfo(sid) if sid else {}
        playlist = []
        current = {}
        if origin:
            okey = self._origin_key(origin)
            if okey:
                playlist, total, pagecount = self._search(okey, origin_pg, origin)
                for it in playlist:
                    if it['vod_id'].split('|')[0] == sid:
                        current = it
                        break
        name = info.get('songName') or ''
        artist = info.get('artist') or ''
        album = info.get('album') or ''
        pic = info.get('pic') or ''
        minutes = info.get('songTimeMinutes') or ''
        if not name:
            name = (current.get('vod_name') or '') if current else ''
        if not name:
            name = fallback_name
        if not name:
            name = sid
        if not artist:
            artist = (current.get('vod_actor') or '') if current else ''
        if not artist:
            artist = fallback_artist
        if not album:
            album = (current.get('vod_remarks') or '') if current else ''
        if not pic:
            pic = (current.get('vod_pic') or '') if current else ''
        if minutes == '00:00':
            minutes = ''
        content = '歌手：' + str(artist) + '\n专辑：' + str(album)
        if minutes:
            content = content + '\n时长：' + str(minutes)
        if playlist and current:
            episodes = []
            for it in playlist:
                ename = str(it['vod_name']).replace('$', ' ').replace('#', ' ').replace('\n', ' ') or '播放'
                episodes.append(ename + '$' + it['vod_id'].split('|')[0])
            episode_url = '#'.join(episodes)
        else:
            episode = str(name).replace('$', ' ').replace('#', ' ').replace('\n', ' ') or '播放'
            episode_url = episode + '$' + sid
        lines = [('标准', 'standard'), ('高品质', 'exhigh'), ('无损', 'lossless')]
        play_from = '$$$'.join([x[0] for x in lines])
        play_url = '$$$'.join([episode_url for x in lines])
        vod = {
            'vod_id': str(raw or sid),
            'vod_name': str(name),
            'vod_pic': pic,
            'vod_actor': str(artist),
            'vod_remarks': str(album),
            'vod_content': content,
            'vod_play_from': play_from,
            'vod_play_url': play_url,
        }
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        pg = int(pg) if str(pg).isdigit() else 1
        if pg < 1:
            pg = 1
        items, total, pagecount = self._search(key, pg, 'search:' + str(key or ''))
        return {'page': pg, 'pagecount': pagecount, 'limit': 30, 'total': total, 'list': items}

    def _validate_media(self, url):
        u = str(url or '')
        if not u.startswith('http'):
            return False
        if 'kw.php' in u:
            return True
        return u.split('?')[0].lower().endswith(('.mp3', '.flac', '.m4a'))

    def playerContent(self, flag, id, vipFlags):
        sid = str(id or '')
        levels = {'标准': 'standard', '高品质': 'exhigh', '无损': 'lossless', 'standard': 'standard', 'exhigh': 'exhigh', 'lossless': 'lossless'}
        if sid.startswith('http'):
            url = sid
        else:
            sid = sid.split('|')[0]
            level = levels.get(str(flag or ''), 'standard')
            url = self.play_host + '?id=' + sid + '&level=' + level + '&type=mp3'
        header = json.dumps({
            'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36',
            'Referer': 'https://www.kuwo.cn/',
        })
        if self._validate_media(url):
            return {'parse': 0, 'url': url, 'header': header}
        return {'parse': 1, 'url': url, 'header': header}
