/* ============================================================
   懂片帝 App 播放增强 v1.9.0
   用法：放进 WebHome 配置 ext.json 里 dongpian 站点的 extensions，
         js 路径写 "./dongpian/dongpian.js"，与 sotvla/sotvla.js 同理。
   原理（与 sotvla 增强同款机制，针对懂片帝改写）：
     1. 壳子打开懂片帝播放页时，本脚本以 document-start 注入；
     2. 往页面里插一个桥脚本，钩住 fetch / XHR，抓页面自己调
        POST /v1/playback/resolve-line 时返回的直链（line.url）；
     3. 在播放器右上角覆盖一个“App 播放”按钮；
     4. 点按钮就把当前集的直链推给壳子 window.fm.play() 原生播放。
   v1.2 改动（针对真机“播放地址加载失败”）：
     a. 直链带时间戳：钩到的签名地址有效期只有几十分钟到十几小时，
        点击时若已超过 10 分钟就丢弃、改走自解析拿新鲜地址，
        不再把放久了的过期地址推给壳子。
     b. 推给壳子时带上 format（sotvla 同款字段）：火山地址常带
        .image 尾巴或根本无后缀，壳子按后缀猜类型会认错；
        format 优先取 resolve-line 的 url_kind（mp4/hls/dash），
        其次按地址后缀推断，自解析又推断不出时默认 video/mp4。
   v1.3 改动（针对真机“直连与嗅探都不能播”）：
     a. 嗅探失败是预期的：壳里视频走 MSE/blob 流，壳子嗅探器天生
        抓不到，战场只在直连。
     b. 选线逻辑与 py 源对齐：只认 _validate_media 验过的真媒体
        地址（地址含 .m3u8/.mp4/mime_type=video//video/），火山
        .image 地址直接跳过；钩到的地址先验，验过零花销直推，
        验不过再按 selected→权重顺序逐条解析、只推验过的地址
        （票据上限 8 条，与 py 源同一花销模型），实在没有验过的
        才把原地址兜底推出去。
     c. 按钮会显示推出的是哪种地址（m3u8/mp4/原地址），方便反馈。
   v1.4 改动（针对真机“已推 mp4 仍不能播”）：
     a. m3u8 优先：实测官方R（zshtys888）等线就是真 m3u8；mp4 文件
        在壳子里屡次失败（moov/Range 或类型识别问题），降为兜底。
     b. 钩到 m3u8 零花销直推；钩到 mp4 不急着推，先逐条找 m3u8，
        找不到才推 mp4；搜索上限仍为 8 张票。
   v1.5 改动（针对真机“还是不能播”，对照测试）：
     a. 实测 m3u8 是 AES-128 加密，但清单、分片、密钥不带头全能
        拉到 200，地址链本身通；此前“py 源证实 m3u8 能播”的说法
        并不准确——py 源 e2e 只验了地址形态，未在壳子里实播过。
     b. 加两个对照测试按钮（走同一条 fm.play 通路，只换地址）：
        “测 m3u8”推 Mux 公开 HLS 样本，“测 mp4”推谷歌公开 mp4
        样本；哪个能播、哪个不能播，一次定性是通路问题还是
        懂片帝地址问题。测完可删。
   v1.6 改动（根因：调错了方法）：
     a. 把 sotvla 混淆脚本的调用点实锤解码：它调的是
        window.fm.vodInline，不是 window.fm.play；SDK 里 fm.play
        是单地址方法（要顶层 url/title），fm.vodInline 才是整包
        vod 负载方法（读 vod_name + episodes）。之前整包负载走
        fm.play，根本没进直接播放那条路，推什么都播不了。
     b. 推送与测试按钮一律改走 fm.vodInline，vodInline 不存在
        时回落 fm.play；成功时应直接进播放器，不再经过线路页。
   v1.7 改动（v1.6 真机确认可播，清理）：
     a. 删两个对照测试按钮与 pushTest，正式版只留 App 播放。
     c. 只推当前集：每集解析扣 6 万 token，全量推 35 集会爆当日额度；
        切集请回网页点下一集，再按一次 App 播放。
   v1.8 改动（全集推送 + 按集解析，取代 v1.7 的只推当前集）：
     a. 点 App 播放时一次推全集列表：剧集列表接口免费不扣票，
        只有切过去的那集才现解析扣票，35 集全推也不爆额度。
     b. 当前集沿用 v1.7 路径（钩子/自解析现成地址直推）；
        其余集 resolve:true，壳子切集时回调页面里的
        __fmWebHomeInlineResolver 按需解析（m3u8 优先、验线、
        票据上限 5 条、须在壳子 20 秒超时内完成），解析成功
        壳子会缓存，重复切不重复扣票。
     c. 全集 = 当前季：多季在站里是不同 variant，分开推；
        列表取不到时退回只推当前集；切集时网页必须还开着。
   v1.9 改动（电影推不出、偶尔串台到别的内容）：
     a. 电影单集没有 number 字段（只有 title“正片”+ token）：
        按集号匹配 token 永远匹配不上，自解析直接失败。
        改为：翻页后无匹配且全集只有 1 集时，直接用这一集
        的 token；列表里缺 number 的集按位置补号。
     b. 串台根因：钩子地址（10 分钟 TTL）在 SPA 切页后不清，
        新页推送前若新页自己还没出直链，会把旧片地址推出去。
        改为：切 variant/集号时清掉钩子与解析器缓存；无
        ?episode= 参数时集号默认 1，不继承上个片的集号。
     c. 迟到的旧响应也拦：桥在请求发起时钉住当时页面，
        回包时页面已变直接丢弃，不再污染新页的钩子。
   ============================================================ */
(function () {
    'use strict';

    /* 仅顶层页面、仅运行一次 */
    if (window.self !== window.top) return;
    if (window.__fmDongpianExtensionLoaded) return;
    window.__fmDongpianExtensionLoaded = true;

    var MEDIA_EVENT = 'fm-dongpian-media';
    var BTN_CLASS = 'fm-dongpian-native-play';
    var HOOK_TTL = 10 * 60 * 1000;   /* 钩到的地址 10 分钟后视为过期 */

    /* 与 py 源一致的签名常量（站内公开 JS 里的值） */
    var SIGN_KEY = '8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666';
    var BUILD = 'dongpiandi-v2026.10.21.6-redis-lifecycle-b85b39a9cc04-web';
    var PROTOCOL = '2026-07-05.library-v2.playback-v1';

    var state = {
        media: null,   /* {url, format, ts}：桥抓到的直链 */
        variant: '',
        episode: '1',
        scanTimer: 0,
        currentMedia: null,  /* 当前集已解析地址（resolver 快捷返回用） */
        currentNumber: '',
        episodeTokens: null  /* {集号: token}：全集列表缓存 */
    };

    /* ================= 1. page-world 桥：钩 fetch / XHR ================= */
    function installPageBridge() {
        if (window.__fmDongpianPageBridge) return;
        window.__fmDongpianPageBridge = true;
        var bridge = function () {
            if (window.__fmDongpianPageBridge) return;
            window.__fmDongpianPageBridge = true;
            function emit(url, kind, page) {
                try {
                    url = String(url || '');
                    if (!url || !/^https?:\/\//i.test(url)) return;
                    window.dispatchEvent(new CustomEvent('fm-dongpian-media', {
                        detail: { url: url, kind: kind || '', base: page || location.href }
                    }));
                } catch (e) {}
            }
            function fromResolveLineText(text, page) {
                try {
                    var j = JSON.parse(text || '{}');
                    if (j && j.line && j.line.url) emit(j.line.url, j.line.url_kind, page);
                } catch (e) {}
            }
            /* fetch：页面调 resolve-line 时，克隆响应取直链 */
            var oldFetch = window.fetch;
            if (typeof oldFetch === 'function') {
                window.fetch = function () {
                    var reqPage = location.href;
                    var p = oldFetch.apply(this, arguments);
                    try {
                        var u = '';
                        var a0 = arguments[0];
                        if (a0) u = String(a0.url || a0);
                        if (/\/v1\/playback\/resolve-line/i.test(u)) {
                            p.then(function (r) {
                                try {
                                    r.clone().text().then(function (t) { fromResolveLineText(t, reqPage); }).catch(function () {});
                                } catch (e) {}
                            }).catch(function () {});
                        }
                    } catch (e) {}
                    return p;
                };
            }
            /* XHR：同理 */
            var oldOpen = XMLHttpRequest.prototype.open;
            var oldSend = XMLHttpRequest.prototype.send;
            XMLHttpRequest.prototype.open = function (m, u) {
                try { this.__fmDpUrl = u; this.__fmDpPage = location.href; } catch (e) {}
                return oldOpen.apply(this, arguments);
            };
            XMLHttpRequest.prototype.send = function () {
                try {
                    var self = this;
                    if (/\/v1\/playback\/resolve-line/i.test(String(self.__fmDpUrl || ''))) {
                        self.addEventListener('load', function () {
                            fromResolveLineText(self.responseText, self.__fmDpPage);
                        });
                    }
                } catch (e) {}
                return oldSend.apply(this, arguments);
            };
        };
        var script = document.createElement('script');
        script.textContent = '(' + bridge.toString() + ')();';
        var parent = document.head || document.documentElement;
        if (parent) {
            parent.appendChild(script);
            script.remove();
        }
    }

    /* 桥事件：resolve-line 的地址就是媒体地址，不验后缀直接收 */
    window.addEventListener(MEDIA_EVENT, function (e) {
        var d = (e && e.detail) || {};
        if (d.url && /^https?:\/\//i.test(d.url)) {
            /* 请求发起后页面已变（SPA 切片/切集）：迟到的旧响应直接丢弃 */
            if (d.base && d.base !== location.href) return;
            state.media = { url: d.url, kind: d.kind || '', ts: Date.now() };
            refreshButtonLabel();
        }
    });

    /* ================= 2. 小工具 ================= */
    function clean(s) {
        return String(s || '').replace(/\s+/g, ' ').trim();
    }
    function isHttp(u) {
        return !!u && /^https?:\/\//i.test(u);
    }
    function formatFromKind(kind) {
        kind = String(kind || '').toLowerCase();
        if (kind === 'mp4') return 'video/mp4';
        if (kind === 'm3u8' || kind === 'hls') return 'application/x-mpegURL';
        if (kind === 'mpd' || kind === 'dash') return 'application/dash+xml';
        return '';
    }
    /* py 源 _validate_media 同款：只认真媒体地址，火山 .image 地址验不过 */
    function isValidMedia(url) {
        if (!isHttp(url)) return false;
        var low = String(url).toLowerCase();
        return low.indexOf('.m3u8') !== -1 || low.indexOf('.mp4') !== -1 ||
            low.indexOf('mime_type=video') !== -1 || low.indexOf('/video/') !== -1;
    }
    function formatFromUrl(url) {
        var path = String(url || '').split('?')[0].toLowerCase();
        if (/\.m3u8$/.test(path)) return 'application/x-mpegURL';
        if (/\.mpd$/.test(path)) return 'application/dash+xml';
        if (/\.mp4$/.test(path)) return 'video/mp4';
        return '';
    }
    function toast(msg) {
        try {
            if (window.fm && window.fm.ext && window.fm.ext.toast) {
                window.fm.ext.toast(msg);
                return;
            }
        } catch (e) {}
        var t = document.querySelector('.fm-dongpian-toast');
        if (!t) {
            t = document.createElement('div');
            t.className = 'fm-dongpian-toast';
            t.style.cssText = 'position:fixed;bottom:30px;left:50%;transform:translateX(-50%);background:rgba(20,22,28,.95);color:#fff;padding:11px 22px;border-radius:12px;font-size:14px;z-index:2147483647;white-space:nowrap;max-width:92vw;overflow:hidden;text-overflow:ellipsis;';
            document.body.appendChild(t);
        }
        t.textContent = msg;
        t.style.display = 'block';
        clearTimeout(t.__timer);
        t.__timer = setTimeout(function () { t.style.display = 'none'; }, 2500);
    }
    function parsePage() {
        var m = location.pathname.match(/^\/player\/([^\/\?#]+)/);
        var v = m ? decodeURIComponent(m[1]) : state.variant;
        var ep = '1';
        try {
            var q = new URLSearchParams(location.search);
            ep = q.get('episode') || '1';
        } catch (e) {}
        /* 切片/切集后旧钩子与解析器缓存一律作废，否则新页会推出旧片 */
        if (v !== state.variant || ep !== state.episode) {
            state.media = null;
            state.currentMedia = null;
            state.episodeTokens = null;
        }
        state.variant = v;
        state.episode = ep;
    }
    function pageTitle() {
        var h1 = document.querySelector('h1');
        var t = clean(h1 && h1.textContent) || clean(document.title);
        return t.replace(/\s*-\s*懂片帝.*$/i, '').replace(/\s*·\s*懂片帝.*$/i, '') || '懂片帝';
    }
    function pagePoster() {
        var meta = document.querySelector('meta[property="og:image"]');
        if (meta && meta.getAttribute('content')) return meta.getAttribute('content');
        var v = document.querySelector('video');
        if (v && v.poster) return v.poster;
        return '';
    }
    function currentVideoUrl() {
        var v = document.querySelector('video');
        if (!v) return '';
        var u = v.currentSrc || v.src || '';
        if (!u || /^blob:/i.test(u) || !isHttp(u)) return '';
        return u;
    }
    function freshHookedMedia() {
        if (!state.media) return null;
        if (Date.now() - state.media.ts > HOOK_TTL) return null;
        return state.media;
    }
    function hookedMedia() {
        var hooked = freshHookedMedia();
        if (!hooked) return null;
        return {
            url: hooked.url,
            format: formatFromKind(hooked.kind) || formatFromUrl(hooked.url)
        };
    }
    function isM3u8Media(media) {
        if (!media) return false;
        if (media.format === 'application/x-mpegURL') return true;
        return String(media.url || '').toLowerCase().indexOf('.m3u8') !== -1;
    }
    /* 验过的才算可用：钩子地址验过 > video 地址验过，否则 null */
    function bestValidatedMedia() {
        var hooked = hookedMedia();
        if (hooked && isValidMedia(hooked.url)) return hooked;
        var vurl = currentVideoUrl();
        if (vurl && isValidMedia(vurl)) return { url: vurl, format: formatFromUrl(vurl) };
        return null;
    }

    /* ================= 3. 自解析：签名 + 取 token + resolve（py 源同款） ================= */
    function bytesToHex(bytes) {
        var out = '';
        for (var i = 0; i < bytes.length; i++) {
            var h = bytes[i].toString(16);
            out += (h.length === 1 ? '0' : '') + h;
        }
        return out;
    }
    function randomNonceHex() {
        var b = new Uint8Array(16);
        if (window.crypto && window.crypto.getRandomValues) {
            window.crypto.getRandomValues(b);
        } else {
            for (var i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
        }
        return bytesToHex(b);
    }
    function signedHeaders(method, path) {
        var ts = String(Date.now());
        var nonce = randomNonceHex();
        var msg = method + '\n' + path + '\n' + ts + '\n' + nonce;
        var keyData = new TextEncoder().encode(SIGN_KEY);
        return window.crypto.subtle.importKey(
            'raw', keyData, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
        ).then(function (key) {
            return window.crypto.subtle.sign('HMAC', key, new TextEncoder().encode(msg));
        }).then(function (sig) {
            return {
                'Accept': 'application/json',
                'x-ai-movie-client-name': 'movie-search-frontend',
                'x-ai-movie-client-version': '1.0.0',
                'x-ai-movie-build-version': BUILD,
                'x-ai-movie-protocol-version': PROTOCOL,
                'x-ai-movie-timestamp': ts,
                'x-ai-movie-nonce': nonce,
                'x-ai-movie-signature': bytesToHex(new Uint8Array(sig))
            };
        });
    }
    function apiFetch(method, path, body) {
        return signedHeaders(method, path).then(function (headers) {
            var opt = { method: method, headers: headers, credentials: 'include' };
            if (body !== undefined) {
                headers['Content-Type'] = 'application/json';
                opt.body = JSON.stringify(body);
            }
            return fetch(location.origin + path, opt);
        }).then(function (r) {
            if (r.status !== 200 && r.status !== 201) throw new Error('api ' + r.status);
            return r.json();
        });
    }
    /* 翻页取当集 token（按 number 匹配） */
    function fetchEpisodeToken(variant, episode) {
        var offset = 0;
        var seen = [];
        function nextPage() {
            var path = '/v1/catalog/' + encodeURIComponent(variant) +
                '/episodes?offset=' + offset + '&limit=48';
            return apiFetch('GET', path).then(function (data) {
                var eps = (data && data.episodes) || [];
                for (var i = 0; i < eps.length; i++) {
                    if (eps[i].token) seen.push(eps[i]);
                    if (String(eps[i].number) === String(episode) && eps[i].token) {
                        return eps[i].token;
                    }
                }
                var page = (data && data.episode_pagination) || {};
                if (page.has_more && eps.length && offset < 2000) {
                    offset += eps.length;
                    return nextPage();
                }
                /* 电影只有 1 集且没有 number 字段：按集号永远匹配不上，单集直接用它的 token */
                if (seen.length === 1 && seen[0].token) return seen[0].token;
                return null;
            });
        }
        return nextPage();
    }
    /* 全集列表（免费接口，不扣票）：按 offset 翻页取齐，返回 [{number, token, title}] */
    function fetchEpisodeList(variant) {
        var list = [];
        var offset = 0;
        function nextPage() {
            var path = '/v1/catalog/' + encodeURIComponent(variant) +
                '/episodes?offset=' + offset + '&limit=48';
            return apiFetch('GET', path).then(function (data) {
                var eps = (data && data.episodes) || [];
                for (var i = 0; i < eps.length; i++) {
                    if (eps[i].token) {
                        var num = eps[i].number;
                        if (num === undefined || num === null || num === '') num = String(list.length + 1);
                        else num = String(num);
                        list.push({ number: num, token: eps[i].token, title: eps[i].title || '' });
                    }
                }
                var page = (data && data.episode_pagination) || {};
                if (page.has_more && eps.length && list.length < 300) {
                    offset += eps.length;
                    return nextPage();
                }
                return list;
            });
        }
        return nextPage();
    }
    /* 按 selected→权重顺序逐条解析，m3u8 优先：
       遇到验过的 m3u8 立刻返回；验过的 mp4/其他先记下来继续找 m3u8；
       票据上限 8 条；实在没有验过的，返回首个解析出的地址作兜底 */
    function resolveMediaSearch(token, maxTries, hookOrder) {
        if (maxTries === undefined) maxTries = 8;
        if (hookOrder === undefined) hookOrder = true;
        var path = '/v1/playback/resolve/' + encodeURIComponent(token) + '?view=compact';
        return apiFetch('GET', path).then(function (data) {
            var lines = (data && data.line_options) || [];
            if (!lines.length) throw new Error('no lines');
            var ordered = [];
            var rest = [];
            for (var i = 0; i < lines.length; i++) {
                if (lines[i].selected) ordered.push(lines[i]);
                else rest.push(lines[i]);
            }
            rest.sort(function (a, b) {
                return (b.preference_weight || 0) - (a.preference_weight || 0);
            });
            /* 钩子已有一条未验过的地址时，selected 很可能就是它，挪到最后省一张票；
               解析非当前集时钩子与该集无关，不挪（hookOrder=false） */
            if (hookOrder && hookedMedia()) ordered = rest.concat(ordered);
            else ordered = ordered.concat(rest);
            var fallback = null;
            var mp4Candidate = null;
            function terminal() {
                if (mp4Candidate) return Promise.resolve({ media: mp4Candidate, validated: true, isM3u8: false });
                if (fallback) return Promise.resolve({ media: fallback, validated: false, isM3u8: false });
                throw new Error('no media');
            }
            function tryLine(idx, tries) {
                if (idx >= ordered.length) return terminal();
                var line = ordered[idx];
                var url = line.url || '';
                if (isHttp(url)) {
                    var direct = {
                        url: url,
                        format: formatFromKind(line.url_kind) || formatFromUrl(url)
                    };
                    if (isValidMedia(url)) {
                        if (isM3u8Media(direct)) return Promise.resolve({ media: direct, validated: true, isM3u8: true });
                        if (!mp4Candidate) mp4Candidate = direct;
                    } else if (!fallback) fallback = direct;
                    return tryLine(idx + 1, tries);
                }
                if (url.indexOf('resolve://') !== 0) return tryLine(idx + 1, tries);
                if (tries >= maxTries) return terminal();
                var ticket = url.substring('resolve://'.length);
                return apiFetch('POST', '/v1/playback/resolve-line?view=compact', { ticket: ticket })
                    .then(function (done) {
                        var mediaUrl = done && done.line && done.line.url;
                        var kind = done && done.line && done.line.url_kind;
                        if (isHttp(mediaUrl)) {
                            var media = {
                                url: mediaUrl,
                                format: formatFromKind(kind) || formatFromUrl(mediaUrl) || 'video/mp4'
                            };
                            if (isValidMedia(mediaUrl)) {
                                if (isM3u8Media(media)) return { media: media, validated: true, isM3u8: true };
                                if (!mp4Candidate) mp4Candidate = media;
                            } else if (!fallback) fallback = media;
                        }
                        return tryLine(idx + 1, tries + 1);
                    })
                    .catch(function () { return tryLine(idx + 1, tries + 1); });
            }
            return tryLine(0, 0);
        });
    }
    function selfResolve() {
        if (!window.crypto || !window.crypto.subtle) {
            return Promise.reject(new Error('no subtle crypto'));
        }
        parsePage();
        if (!state.variant) return Promise.reject(new Error('no variant'));
        return fetchEpisodeToken(state.variant, state.episode).then(function (token) {
            if (!token) throw new Error('no token');
            return resolveMediaSearch(token);
        });
    }

    /* ================= 4. 注入 App 播放按钮（覆盖在播放器右上角） ================= */
    function injectStyle() {
        if (document.getElementById('fm-dongpian-style')) return;
        var st = document.createElement('style');
        st.id = 'fm-dongpian-style';
        st.textContent =
            '.' + BTN_CLASS + '{position:absolute;top:12px;right:12px;z-index:9999;' +
            'padding:10px 18px;border:1px solid #ff5a5a;border-radius:10px;' +
            'background:rgba(194,12,12,.92);color:#fff;font-size:15px;font-weight:700;' +
            'cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.4);}' +
            '.' + BTN_CLASS + ':focus{outline:3px solid #ffd166!important;outline-offset:2px!important;}';
        (document.head || document.documentElement).appendChild(st);
    }
    function refreshButtonLabel() {
        var btn = document.querySelector('.' + BTN_CLASS);
        if (btn && !btn.__busy && !btn.__pushed) btn.textContent = '📺 App 播放';
    }
    function ensureButton() {
        if (document.querySelector('.' + BTN_CLASS)) return true;
        var video = document.querySelector('video');
        if (!video || !video.parentElement) return false;
        var box = video.parentElement;
        try {
            if (getComputedStyle(box).position === 'static') box.style.position = 'relative';
        } catch (e) {}
        injectStyle();
        var btn = document.createElement('button');
        btn.className = BTN_CLASS;
        btn.type = 'button';
        btn.textContent = '📺 App 播放';
        btn.addEventListener('click', function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            pushToApp();
        });
        box.appendChild(btn);
        return true;
    }

    /* ================= 5. 推送到壳子原生播放 ================= */
    function waitForValidatedMedia(ms) {
        if (bestValidatedMedia()) return Promise.resolve(bestValidatedMedia());
        return new Promise(function (resolve) {
            var done = false;
            var timer = setTimeout(function () {
                if (done) return;
                done = true;
                resolve(bestValidatedMedia());
            }, ms);
            function onMedia() {
                if (done) return;
                if (!bestValidatedMedia()) return;
                done = true;
                clearTimeout(timer);
                window.removeEventListener(MEDIA_EVENT, onMedia);
                resolve(bestValidatedMedia());
            }
            window.addEventListener(MEDIA_EVENT, onMedia);
        });
    }
    function pushPayload(media, kindLabel, epNameOverride) {
        if (!window.fm || (typeof window.fm.vodInline !== 'function' && typeof window.fm.play !== 'function')) {
            toast('当前壳子不支持 App 播放');
            return;
        }
        var epName = epNameOverride || ('第' + state.episode + '集');
        var episode = {
            name: epName,
            url: media.url,
            pageUrl: location.href,
            mediaUrl: media.url,
            resolve: false,
            active: true,
            referer: location.href,
            credentials: 'include'
        };
        if (media.format) episode.format = media.format;
        var payload = {
            vod_id: 'dongpian-' + (state.variant || 'play'),
            vod_name: pageTitle(),
            vod_pic: pagePoster(),
            vod_play_from: 'App 播放',
            mark: epName,
            headers: { Referer: location.href },
            credentials: 'include',
            episodes: [episode]
        };
        fmPush(payload);
        /* 按钮上留个痕：推出的是哪种地址，方便反馈 */
        var btn = document.querySelector('.' + BTN_CLASS);
        if (btn) {
            btn.__pushed = true;
            btn.textContent = '📺 已推 ' + (kindLabel || '原地址');
        }
    }
    /* 从 episode 对象反推集号：pageUrl ?episode=N 优先，名字里的数字兜底 */
    function episodeNumberOf(ep) {
        var u = (ep && (ep.pageUrl || ep.url)) || '';
        var m = u.match(/[?&]episode=(\d+)/);
        if (m) return m[1];
        var n = (ep && ep.name) || '';
        var m2 = n.match(/(\d+)/);
        return m2 ? m2[1] : '';
    }
    /* 按集解析器：壳子切集时回调（20 秒超时），必须在推送前注册；
       当前集直接返回已解析地址（0 花销）；其他集查 token 现解析 */
    function registerInlineResolver() {
        window.__fmWebHomeInlineResolver = function (episode) {
            var num = episodeNumberOf(episode);
            if (num && num === state.currentNumber && state.currentMedia) {
                return Promise.resolve({
                    url: state.currentMedia.url,
                    format: state.currentMedia.format || 'video/mp4',
                    headers: { Referer: location.href },
                    credentials: 'include'
                });
            }
            function tokenFor() {
                if (state.episodeTokens && state.episodeTokens[num]) {
                    return Promise.resolve(state.episodeTokens[num]);
                }
                if (!state.variant) return Promise.reject(new Error('no variant'));
                return fetchEpisodeList(state.variant).then(function (list) {
                    var map = {};
                    for (var i = 0; i < list.length; i++) map[list[i].number] = list[i].token;
                    state.episodeTokens = map;
                    if (!map[num]) throw new Error('episode token not found');
                    return map[num];
                });
            }
            if (!num) return Promise.reject(new Error('no episode number'));
            return tokenFor().then(function (token) {
                return resolveMediaSearch(token, 5, false);
            }).then(function (found) {
                if (found && found.validated) {
                    return {
                        url: found.media.url,
                        format: found.media.format || 'video/mp4',
                        headers: { Referer: location.href },
                        credentials: 'include'
                    };
                }
                if (found && found.media) {
                    return {
                        url: found.media.url,
                        format: found.media.format || 'video/mp4',
                        headers: { Referer: location.href },
                        credentials: 'include'
                    };
                }
                throw new Error('no media');
            });
        };
    }
    /* 全集推送：当前集带现成地址直推，其余集 resolve:true 走解析器；
       列表只有 1 集或取不到时退回只推当前集（v1.7 行为） */
    function pushEpisodeList(media, kindLabel) {
        if (!window.fm || (typeof window.fm.vodInline !== 'function' && typeof window.fm.play !== 'function')) {
            toast('当前壳子不支持 App 播放');
            return;
        }
        parsePage();
        var current = String(state.episode);
        var epName = '第' + current + '集';
        function pageUrlFor(num) {
            return location.origin + '/player/' + encodeURIComponent(state.variant) + '?episode=' + num;
        }
        fetchEpisodeList(state.variant).then(function (list) {
            if (!list || list.length <= 1) { pushPayload(media, kindLabel, list && list[0] ? list[0].title : null); return; }
            var map = {};
            var eps = [];
            var seen = {};
            for (var i = 0; i < list.length; i++) {
                var num = list[i].number;
                if (seen[num]) continue;
                seen[num] = true;
                map[num] = list[i].token;
                var isCurrent = (num === current);
                var ep = {
                    name: list[i].title || ('第' + num + '集'),
                    url: pageUrlFor(num),
                    pageUrl: pageUrlFor(num),
                    active: isCurrent,
                    referer: location.href,
                    credentials: 'include'
                };
                if (isCurrent) {
                    ep.mediaUrl = media.url;
                    if (media.format) ep.format = media.format;
                    ep.resolve = false;
                } else {
                    ep.resolve = true;
                }
                eps.push(ep);
            }
            if (!seen[current]) { pushPayload(media, kindLabel); return; }
            state.episodeTokens = map;
            state.currentMedia = media;
            state.currentNumber = current;
            registerInlineResolver();
            var payload = {
                vod_id: 'dongpian-' + (state.variant || 'play'),
                vod_name: pageTitle(),
                vod_pic: pagePoster(),
                vod_play_from: 'App 播放',
                mark: epName,
                headers: { Referer: location.href },
                credentials: 'include',
                episodes: eps
            };
            fmPush(payload);
            var btn = document.querySelector('.' + BTN_CLASS);
            if (btn) {
                btn.__pushed = true;
                btn.textContent = '📺 已推全集' + eps.length + '集';
            }
        }).catch(function () {
            pushPayload(media, kindLabel);
        });
    }
    /* 推送入口：sotvla 同款走 vodInline（整包 vod 负载方法）；
       老 SDK 没有 vodInline 时回落 play（单地址方法） */
    function fmPush(payload) {
        var fn = null;
        if (window.fm) {
            if (typeof window.fm.vodInline === 'function') fn = window.fm.vodInline;
            else if (typeof window.fm.play === 'function') fn = window.fm.play;
        }
        if (!fn) {
            toast('当前壳子不支持 App 播放');
            return null;
        }
        var r;
        try {
            r = fn(payload);
        } catch (e) {
            toast('App 播放失败，已保留网页播放');
            return null;
        }
        if (r && typeof r.catch === 'function') {
            r.catch(function () { toast('App 播放失败，已保留网页播放'); });
        }
        return r;
    }
    function pushToApp() {
        parsePage();
        var btn = document.querySelector('.' + BTN_CLASS);
        if (btn) { btn.__busy = true; btn.__pushed = false; btn.textContent = '解析中…'; }
        function finish() {
            if (btn) { btn.__busy = false; btn.textContent = '📺 App 播放'; }
        }
        function kindLabelOf(media) {
            if (!media) return '原地址';
            if (media.format === 'application/x-mpegURL') return 'm3u8';
            if (media.format === 'video/mp4') return 'mp4';
            if (media.format === 'application/dash+xml') return 'mpd';
            return '原地址';
        }
        function pushFallback() {
            var hooked = hookedMedia();
            if (hooked) { pushPayload(hooked, '原地址'); return true; }
            var vurl = currentVideoUrl();
            if (vurl) { pushPayload({ url: vurl, format: formatFromUrl(vurl) }, '原地址'); return true; }
            return false;
        }
        /* 1) 钩子或 video 已有验过的 m3u8：零花销直推 */
        waitForValidatedMedia(2000).then(function (media) {
            if (media && isM3u8Media(media)) {
                finish();
                pushEpisodeList(media, 'm3u8');
                return;
            }
            /* 2) 否则自解析：m3u8 优先，mp4 兜底 */
            return selfResolve().then(function (found) {
                finish();
                if (found && found.validated && found.isM3u8) {
                    pushEpisodeList(found.media, 'm3u8');
                    return;
                }
                if (found && found.validated) {
                    pushEpisodeList(found.media, kindLabelOf(found.media));
                    return;
                }
                if (found && found.media) { pushEpisodeList(found.media, '原地址'); return; }
                if (!pushFallback()) toast('解析失败，请先在网页点播放再试一次');
            }).catch(function () {
                finish();
                if (!pushFallback()) toast('解析失败，请先在网页点播放再试一次');
            });
        });
    }

    /* ================= 6. 启动与 SPA 跟踪 ================= */
    function isPlayPage() {
        return /^\/player\//.test(location.pathname);
    }
    function scan() {
        if (!isPlayPage()) return;
        parsePage();
        ensureButton();
    }
    function scheduleScan() {
        clearTimeout(state.scanTimer);
        state.scanTimer = setTimeout(scan, 500);
    }
    function ready(fn) {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', fn, { once: true });
        } else {
            fn();
        }
    }
    ready(function () {
        installPageBridge();
        scan();
        /* SPA 切集不刷新整页：监听路由变化 + DOM 变化，补回按钮 */
        var oldPush = history.pushState;
        var oldReplace = history.replaceState;
        history.pushState = function () {
            var r = oldPush.apply(this, arguments);
            scheduleScan();
            return r;
        };
        history.replaceState = function () {
            var r = oldReplace.apply(this, arguments);
            scheduleScan();
            return r;
        };
        window.addEventListener('popstate', scheduleScan);
        if (window.MutationObserver && document.body) {
            new MutationObserver(scheduleScan).observe(document.body, {
                childList: true,
                subtree: true
            });
        }
        /* 直链轮询：video 出 http 直链时也收下（blob 除外，仅作兜底） */
        setInterval(function () {
            if (isPlayPage()) {
                ensureButton();
                if (!freshHookedMedia()) {
                    var u = currentVideoUrl();
                    if (u) state.media = { url: u, kind: '', ts: Date.now() };
                }
            }
        }, 2000);
    });
})();
