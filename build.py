#!/usr/bin/env python3
"""Build the password-protected Raylion dashboard (docs/index.html).

Inputs (raw/ is git-ignored and never committed; it holds plain data):
  raw/ads.csv        date,campaign_id,campaign_name,spend,impressions,clicks,plays,follows,profile_visits
  raw/organic.csv    date,username,followers,views,profile_views,likes,comments,shares
  raw/videos.json    [[video_id, username, created_utc_iso, views, likes, comments, shares, new_followers, caption], ...]
  raw/comments.json  [[account_username, comment_id, video_id, commenter, text], ...]  (only comments written by other people)
  raw/meta.json      {"balance": 12.34}
  raw/social.json    {"yt_daily": [[date, channel, views, likes, comments, shares, subs_gained, subs_lost]],
                      "yt_channels": [[channel, subscribers, video_count, total_views]],
                      "yt_videos": [[channel, video_id, title, published_at_utc, views, likes, comments]],
                      "fb_daily": [[date, page, page_follows, daily_follows, impressions, engagements, video_views]],
                      "fb_posts": [[page, created_utc, message, impressions, engagements, permalink]]}
Passwords come from the environment (never stored in the repo):
  DASH_PW_INTERNAL, DASH_PW_ESHINE, DASH_PW_BMAG, DASH_PW_SHINEPETS
State kept in the repo (public info only): state/posts.json = every post seen since the contract start,
so posting progress survives TikTok's 60-day data window.

Usage: python3 build.py            (writes docs/index.html)
"""
import base64, csv, datetime as dt, gzip, io, json, os, re, sys
import snap
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, 'raw')
BJ = dt.timezone(dt.timedelta(hours=8))
ITER = 150000

BRANDS = {
    'Eshine': {'user': 'eshinesleep', 'start': '2026-11-19', 'total': 153, 'color': '#2a78d6', 'emo': '🛏️'},
    'BMAG': {'user': 'bmag.magnet', 'start': '2026-11-12', 'total': 153, 'color': '#e07a2e', 'emo': '🧲'},
    'Shinepets': {'user': 'shineepetsofficia2026', 'start': '2026-11-18', 'total': 153, 'color': '#1b9aaa', 'emo': '🐾'},
}
USER2BRAND = {v['user']: k for k, v in BRANDS.items()}


def brand_of_campaign(name):
    k = re.sub(r'[^a-z]', '', (name or '').split('-')[0].lower())
    return {'eshine': 'Eshine', 'bmag': 'BMAG', 'shinepets': 'Shinepets', 'shineepets': 'Shinepets'}.get(k, (name or '').split('-')[0])


OBJ = {'VV': '播放', 'ENG': '涨粉', 'LEAD': '询盘', 'TRF': '引流', 'CONV': '转化', 'WA': 'WhatsApp'}
MKT = {'GLB': '全球', 'EMG': '新兴市场', 'T1': '欧美', 'BRTRVN': '巴西/土耳其/越南'}
MON = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}


def campaign_label(name):
    toks = (name or '').split('-')
    parts, old = [], False
    for t in toks[1:]:
        if t in OBJ: parts.append(OBJ[t])
        elif t in MKT: parts.append(MKT[t])
        elif t == 'OLD': old = True
        else:
            m = re.match(r'^(\d{1,2})([A-Z][a-z]{2})\d{2}$', t)
            if m and m.group(2) in MON: parts.append('%d/%d 起' % (MON[m.group(2)], int(m.group(1))))
    return ' · '.join(parts) + (' · 已停' if old else ''), old


def num(v):
    try: return float(v) if v not in (None, '') else None
    except ValueError: return None


def read_csv(name):
    p = os.path.join(RAW, name)
    if not os.path.exists(p): return []
    with open(p, newline='', encoding='utf-8') as f: return list(csv.DictReader(f))


def read_json(name, default):
    p = os.path.join(RAW, name)
    if not os.path.exists(p): return default
    with open(p, encoding='utf-8') as f: return json.load(f)


def bj_date(iso):
    try:
        t = dt.datetime.fromisoformat(iso.replace('Z', '')).replace(tzinfo=dt.timezone.utc)
        return t.astimezone(BJ).strftime('%Y-%m-%d')
    except Exception: return ''


def id_time(cid):
    try: return dt.datetime.fromtimestamp(int(cid) >> 32, BJ).strftime('%Y-%m-%d %H:%M')
    except Exception: return ''


def collect():
    now = dt.datetime.now(BJ)
    today = now.strftime('%Y-%m-%d')
    ads = []
    for r in read_csv('ads.csv'):
        if not (num(r['impressions']) or num(r['spend'])): continue
        label, old = campaign_label(r['campaign_name'])
        ads.append([r['date'][:10], brand_of_campaign(r['campaign_name']), r['campaign_id'], label, old,
                    num(r['spend']) or 0, int(num(r['impressions']) or 0), int(num(r['clicks']) or 0), int(num(r['plays']) or 0),
                    int(num(r['follows']) or 0), int(num(r['profile_visits']) or 0)])
    organic = []
    for r in read_csv('organic.csv'):
        b = USER2BRAND.get(r['username'])
        if not b: continue
        f = num(r['followers'])
        organic.append([r['date'][:10], b, f if f else None, num(r['views']), num(r['profile_views']), num(r['likes']), num(r['comments']), num(r['shares'])])
    # posts registry (persists beyond TikTok's 60-day window)
    sp = os.path.join(ROOT, 'state', 'posts.json')
    posts = json.load(open(sp, encoding='utf-8')) if os.path.exists(sp) else {}
    videos = []
    for v in read_json('videos.json', []):
        vid, user, created, views, likes, comments, shares, nf, cap = (v + [None] * 9)[:9]
        b = USER2BRAND.get(user)
        if not b: continue
        d = bj_date(created or '') or id_time(vid)[:10]
        posts[str(vid)] = {'brand': b, 'date': d}
        videos.append({'b': b, 'id': str(vid), 'd': d, 'cap': (cap or '')[:140], 'v': views or 0, 'l': likes or 0, 'c': comments or 0, 's': shares or 0, 'nf': nf or 0,
                       'url': 'https://www.tiktok.com/@%s/video/%s' % (user, vid)})
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    json.dump(dict(sorted(posts.items())), open(sp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    progress = []
    for b, cfg in BRANDS.items():
        ds = sorted(p['date'] for p in posts.values() if p['brand'] == b and cfg['start'] <= p['date'] <= today)
        elapsed = (now.date() - dt.date.fromisoformat(cfg['start'])).days + 1
        done = len(ds)
        per_week = round(done / elapsed * 7, 1) if elapsed > 0 else None
        remaining = max(0, cfg['total'] - done)
        eta = (now.date() + dt.timedelta(days=int(remaining / per_week * 7 + 0.999))).isoformat() if per_week and remaining else None
        last7 = sum(1 for d in ds if d > (now.date() - dt.timedelta(days=7)).isoformat())
        last = ds[-1] if ds else None
        progress.append({'b': b, 'user': cfg['user'], 'total': cfg['total'], 'start': cfg['start'], 'done': done, 'per_week': per_week,
                         'remaining': remaining, 'eta': eta, 'last7': last7, 'last': last,
                         'since': (now.date() - dt.date.fromisoformat(last)).days if last else None})
    L = re.compile(r'custom|wholesale|oem|odm|bulk|moq|quote|supplier|distributor|factory|sample|price|how much|catalog|catalogue|dm me|n5\d', re.I)
    Q = re.compile(r'\?|？|price|how much|cost|buy|where|ship|size|custom|wholesale|oem|bulk|sample|sell|order|catalog', re.I)
    comments = []
    for c in read_json('comments.json', []):
        user, cid, vid, by, text = (c + [None] * 5)[:5]
        b = USER2BRAND.get(user)
        if not b or not (text or '').strip() or by == user: continue
        comments.append({'b': b, 't': id_time(cid), 'by': by or '', 'text': text[:400], 'lead': bool(L.search(text)), 'q': bool(Q.search(text)),
                         'url': 'https://www.tiktok.com/@%s/video/%s' % (user, vid) if vid else None})
    comments.sort(key=lambda x: x['t'], reverse=True)
    social = collect_social(read_json('social.json', {}))
    meta = read_json('meta.json', {})
    return {'gen': now.strftime('%Y-%m-%d %H:%M'), 'today': today, 'ads': ads, 'organic': organic, 'videos': videos,
            'progress': progress, 'comments': comments[:150], 'balance': meta.get('balance'), 'social': social,
            'colors': {k: v['color'] for k, v in BRANDS.items()}, 'emo': {k: v['emo'] for k, v in BRANDS.items()}}


def key4(s):
    return re.sub(r'[^a-z]', '', (s or '').lower())[:4]


def brand_of_account(name):
    k = key4(name)
    return next((b for b in BRANDS if key4(b) == k), None)


def collect_social(raw):
    """YouTube and Facebook, per brand. Accounts whose name matches no brand are left out."""
    yt, fb = {}, {}
    for name, subs, vcount, views in raw.get('yt_channels', []):
        b = brand_of_account(name)
        if b: yt[b] = {'name': name, 'f': subs, 'total_views': views, 'video_count': vcount, 'daily': [], 'items': []}
    for d, name, v, l, c, sh, g, lo in raw.get('yt_daily', []):
        b = brand_of_account(name)
        if b in yt: yt[b]['daily'].append([d[:10], v or 0, (l or 0) + (c or 0) + (sh or 0), (g or 0) - (lo or 0)])
    for name, vid, title, pub, v, l, c in raw.get('yt_videos', []):
        b = brand_of_account(name)
        if b in yt: yt[b]['items'].append({'d': bj_date(pub or ''), 't': (title or '')[:140], 'v': v or 0, 'e': (l or 0) + (c or 0), 'url': 'https://www.youtube.com/watch?v=' + vid})
    for d, name, follows, dfol, imp, eng, vv in raw.get('fb_daily', []):
        b = brand_of_account(name)
        if not b: continue
        o = fb.setdefault(b, {'name': name, 'f': None, 'daily': [], 'items': []})
        o['daily'].append([d[:10], imp or 0, eng or 0, dfol or 0])
        if follows is not None: o['f'] = follows
    for name, created, msg, imp, eng, url in raw.get('fb_posts', []):
        b = brand_of_account(name)
        if not b: continue
        o = fb.setdefault(b, {'name': name, 'f': None, 'daily': [], 'items': []})
        o['items'].append({'d': bj_date(created or ''), 't': (msg or '')[:140], 'v': imp or 0, 'e': eng or 0, 'url': url})
    for p in (yt, fb):
        for o in p.values():
            o['daily'].sort(); o['items'].sort(key=lambda x: x['d'], reverse=True); o['items'] = o['items'][:20]
    return {'yt': yt, 'fb': fb}


def view_for(data, brand=None):
    """Internal view = everything. Client view = one brand, no money anywhere."""
    if brand is None:
        d = dict(data); d['mode'] = 'internal'; d['brands'] = list(BRANDS); return d
    keep = lambda rows, i: [r for r in rows if r[i] == brand]
    ads = [[r[0], r[1], r[2], r[3], r[4], None] + r[6:] for r in keep(data['ads'], 1) if '询盘' not in r[3]]
    return {'mode': 'client', 'brands': [brand], 'gen': data['gen'], 'today': data['today'], 'ads': ads,
            'organic': keep(data['organic'], 1), 'videos': [v for v in data['videos'] if v['b'] == brand],
            'progress': [p for p in data['progress'] if p['b'] == brand],
            'comments': [c for c in data['comments'] if c['b'] == brand], 'balance': None,
            'social': {p: {k: v for k, v in data['social'][p].items() if k == brand} for p in data['social']},
            'colors': data['colors'], 'emo': data['emo']}


def encrypt(obj, password):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(password.encode('utf-8'))
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), None)
    b64 = lambda x: base64.b64encode(x).decode()
    return {'s': b64(salt), 'i': b64(iv), 'c': b64(ct)}


CACHE = os.path.join(ROOT, 'state', 'raw_cache.enc')
RAW_FILES = ['ads.csv', 'organic.csv', 'videos.json', 'comments.json', 'meta.json', 'social.json']


def _key(pw, salt):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode('utf-8'))


def restore_cache(pw):
    """Fill in any raw/ file that this run did not fetch from the encrypted cache of the last run."""
    if not os.path.exists(CACHE): return []
    blob = json.load(open(CACHE, encoding='utf-8'))
    try:
        files = json.loads(AESGCM(_key(pw, base64.b64decode(blob['s']))).decrypt(base64.b64decode(blob['i']), base64.b64decode(blob['c']), None))
    except Exception:
        print('cache could not be opened with this password (password changed?); skipping it')
        return []
    os.makedirs(RAW, exist_ok=True); restored = []
    for name, text in files.items():
        p = os.path.join(RAW, name)
        if not os.path.exists(p):
            open(p, 'w', encoding='utf-8').write(text); restored.append(name)
    return restored


def save_cache(pw):
    files = {n: open(os.path.join(RAW, n), encoding='utf-8').read() for n in RAW_FILES if os.path.exists(os.path.join(RAW, n))}
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(pw, salt)).encrypt(iv, json.dumps(files, ensure_ascii=False).encode('utf-8'), None)
    b64 = lambda x: base64.b64encode(x).decode()
    json.dump({'s': b64(salt), 'i': b64(iv), 'c': b64(ct)}, open(CACHE, 'w', encoding='utf-8'))

SNAP_CACHE = os.path.join(ROOT, 'state', 'snap_cache.enc')
DASH = os.path.join(ROOT, 'dash')


def _open_blob(path, pw):
    blob = json.load(open(path, encoding='utf-8'))
    raw = AESGCM(_key(pw, base64.b64decode(blob['s']))).decrypt(base64.b64decode(blob['i']), base64.b64decode(blob['c']), None)
    return json.loads(gzip.decompress(raw) if blob.get('z') else raw)


def _seal(obj, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    data = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)
    ct = AESGCM(_key(pw, salt)).encrypt(iv, data, None)
    b64 = lambda x: base64.b64encode(x).decode()
    return {'s': b64(salt), 'i': b64(iv), 'c': b64(ct), 'z': 1}


def load_answers(pw, today):
    """This run's answers (raw/mcp) over the cached ones; keeps only what today's page can use."""
    answers = {}
    if os.path.exists(SNAP_CACHE):
        try: answers = _open_blob(SNAP_CACHE, pw)
        except Exception: print('snapshot cache could not be opened with this password; starting fresh')
    fresh = []
    if os.path.isdir(snap.MCP):
        for f in sorted(os.listdir(snap.MCP)):
            if not f.endswith('.json'): continue
            name = f[:-5]
            try: a = json.load(open(os.path.join(snap.MCP, f), encoding='utf-8'))
            except Exception as e: print('skipping unreadable', f, e); continue
            bad = snap.ok(name, a)
            if bad: print('skipping', name, '-', bad); continue
            answers[name] = a; fresh.append(name)
    for name in sorted([k for k in answers if re.search(r'\.p\d+$', k)], key=lambda k: int(k.rsplit('.p', 1)[1])):
        base = name.rsplit('.p', 1)[0]  # later pages of a TikTok report go onto page 1
        if base in answers and name in fresh:
            answers[base]['data']['list'] = answers[base]['data']['list'] + answers[name]['data']['list']
        answers.pop(name)
    fast, slow = snap.calls(today)
    keep = {c['name'] for c in fast + slow}
    answers = {k: v for k, v in answers.items() if k in keep}
    os.makedirs(os.path.dirname(SNAP_CACHE), exist_ok=True)
    json.dump(_seal(answers, pw), open(SNAP_CACHE, 'w', encoding='utf-8'))
    json.dump({'slow': sorted(k for k in answers if k.split('.')[0] in {c['name'].split('.')[0] for c in slow})},
              open(os.path.join(ROOT, 'state', 'snap_index.json'), 'w', encoding='utf-8'))
    missing = sorted(keep - set(answers))
    print('snapshot: %d answers (%d new this run)%s' % (len(answers), len(fresh), ('; missing: ' + ', '.join(missing)) if missing else ''))
    return answers


def _rows(a):
    if not a: return []
    if 'status' in a: return a.get('data') or []
    return ((a.get('data') or {}).get('list')) or []


def derive_legacy(answers):
    """Write the client page's raw files from the same answers, where this run has none."""
    os.makedirs(RAW, exist_ok=True)
    made = []
    def want(n): return not os.path.exists(os.path.join(RAW, n))
    if want('ads.csv') and 'daily' in answers:
        start = (dt.datetime.now(BJ).date() - dt.timedelta(days=13)).isoformat()
        with open(os.path.join(RAW, 'ads.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['date', 'campaign_id', 'campaign_name', 'spend', 'impressions', 'clicks', 'plays', 'follows', 'profile_visits'])
            for r in _rows(answers['daily']):
                m, d = r.get('metrics') or {}, r.get('dimensions') or {}
                day = str(d.get('stat_time_day') or '')[:10]
                if day < start or not ((num(m.get('impressions')) or 0) > 0 or (num(m.get('spend')) or 0) > 0): continue
                w.writerow([day, d.get('campaign_id'), m.get('campaign_name'), m.get('spend'), m.get('impressions'), m.get('clicks'),
                            m.get('video_play_actions'), m.get('follows'), m.get('profile_visits', 0)])
        made.append('ads.csv')
    if want('meta.json') and 'accounts' in answers:
        bal = [num(x.get('balance')) for x in _rows(answers['accounts']) if str(x.get('advertiser_id')) == snap.MAIN]
        json.dump({'balance': bal[0] if bal else None}, open(os.path.join(RAW, 'meta.json'), 'w')); made.append('meta.json')
    if want('organic.csv') and 'organic' in answers:
        with open(os.path.join(RAW, 'organic.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['date', 'username', 'followers', 'views', 'profile_views', 'likes', 'comments', 'shares'])
            for r in _rows(answers['organic']):
                fo = r.get('daily_total_followers_count')
                w.writerow([str(r.get('date') or '')[:10], r.get('username'), fo if fo else '', r.get('video_views'), r.get('profile_views'), r.get('likes'), r.get('comments'), r.get('shares')])
        made.append('organic.csv')
    if want('videos.json') and 'videos' in answers:
        vs = [[str(r.get('video_id')), r.get('username'), r.get('video_create_datetime'), r.get('video_views_count'), r.get('video_likes'), r.get('video_comments'),
               r.get('video_shares'), r.get('video_new_followers'), (r.get('video_caption') or '')[:120]] for r in _rows(answers['videos']) if r.get('video_id')]
        json.dump(vs, open(os.path.join(RAW, 'videos.json'), 'w', encoding='utf-8'), ensure_ascii=False); made.append('videos.json')
    if want('comments.json') and 'tt_comments' in answers:
        cs = []
        for r in _rows(answers['tt_comments']):
            t = r.get('comment_text') or ''
            if not re.sub(r'[\W_]+', '', t) or r.get('comment_username') == r.get('username'): continue
            cs.append([r.get('username'), str(r.get('comment_id')), str(r.get('comment_video_id') or ''), r.get('comment_username'), t])
        json.dump(cs, open(os.path.join(RAW, 'comments.json'), 'w', encoding='utf-8'), ensure_ascii=False); made.append('comments.json')
    if want('social.json') and any(k in answers for k in ('yt_daily', 'yt_channels', 'yt_videos', 'fb_daily', 'fb_posts')):
        R = lambda k: _rows(answers.get(k))
        soc = {
            'yt_daily': [[r.get('date'), r.get('account_name'), r.get('views'), r.get('likes'), r.get('comments'), r.get('shares'), r.get('subscribers_gained_channel'), r.get('subscribers_lost_channel')] for r in R('yt_daily')],
            'yt_channels': [[r.get('account_name'), r.get('subscriber_count'), r.get('video_count'), r.get('view_count')] for r in R('yt_channels')],
            'yt_videos': [[r.get('account_name'), r.get('video'), (r.get('video_title') or '')[:120], r.get('published_at'), r.get('video_view_count'), r.get('video_like_count'), r.get('video_comment_count')] for r in R('yt_videos') if r.get('video')],
            'fb_daily': [[r.get('date'), r.get('account_name'), r.get('page_follows'), r.get('page_daily_follows'), r.get('page_impressions'), r.get('page_post_engagements'), r.get('page_video_views')] for r in R('fb_daily')],
            'fb_posts': [[r.get('account_name'), str(r.get('post_created_time') or '')[:19], (r.get('post_message_oneline') or '')[:120], r.get('post_impressions'), r.get('post_engagements'), r.get('permalink_url')] for r in R('fb_posts')],
        }
        json.dump(soc, open(os.path.join(RAW, 'social.json'), 'w', encoding='utf-8'), ensure_ascii=False); made.append('social.json')
    return made


TEXT_METRICS = {'campaign_name', 'objective_type', 'campaign_budget', 'currency', 'timezone', 'advertiser_id'}


def _agg(ans, keys, start, end, keep_all=False):
    """Add up a by-day TikTok report over [start, end], one row per keys; rates are worked out again from the sums."""
    groups = {}
    for r in _rows(ans):
        dims, m = r.get('dimensions') or {}, r.get('metrics') or {}
        day = str(dims.get('stat_time_day') or '')[:10]
        k = tuple(str(dims.get(x)) for x in keys)
        inside = start <= day <= end
        if not inside and not keep_all: continue
        g = groups.get(k)
        if g is None:
            g = groups[k] = {'dimensions': {x: dims.get(x) for x in keys}, 'm': {}, 'last': '', 'w': 0.0}
        if day >= g['last']:
            g['last'] = day
            for x in TEXT_METRICS:
                if x in m: g['m'][x] = m[x]
        if not inside: continue
        for x, v in m.items():
            if x in TEXT_METRICS: continue
            g['m'][x] = (g['m'].get(x) or 0) + (num(v) or 0)
        g['w'] += (num(m.get('average_video_play')) or 0) * (num(m.get('video_play_actions')) or 0)
    out = []
    for g in groups.values():
        m = g['m']
        sp, imp, cl, pl = m.get('spend', 0), m.get('impressions', 0), m.get('clicks', 0), m.get('video_play_actions', 0)
        if 'ctr' in m: m['ctr'] = round(cl / imp * 100, 2) if imp else 0
        if 'cpc' in m: m['cpc'] = round(sp / cl, 2) if cl else 0
        if 'cpm' in m: m['cpm'] = round(sp / imp * 1000, 2) if imp else 0
        if 'average_video_play' in m: m['average_video_play'] = round(g['w'] / pl, 2) if pl else 0
        for x, v in list(m.items()):
            if isinstance(v, float) and x not in TEXT_METRICS: m[x] = round(v, 4)
        out.append({'dimensions': g['dimensions'], 'metrics': m})
    return {'code': 0, 'message': 'OK', 'data': {'list': out, 'page_info': {'page': 1, 'total_page': 1, 'total_number': len(out), 'page_size': len(out)}}}


def page_answers(answers, today):
    """The answers in the shape each dataset of the page asks for (keyed by its date range)."""
    out = {k: v for k, v in answers.items() if k not in ('cday', 'age_day', 'country_day')}
    d = snap.days(today)
    if 'cday' in answers:
        out['daily'] = answers['cday']
        for s, e in d['presets']:
            out['campaigns__%s__%s' % (s, e)] = _agg(answers['cday'], ['campaign_id'], s, e, keep_all=True)
        for e in (d['T'], d['Y']):
            out['mtd__%s__%s' % (e[:8] + '01', e)] = _agg(answers['cday'], ['campaign_id'], e[:8] + '01', e)
    for src, name, keys in (('age_day', 'age', ['campaign_id', 'age', 'gender']), ('country_day', 'country', ['campaign_id', 'country_code'])):
        if src in answers:
            for s, e in d['presets']:
                out['%s__%s__%s' % (name, s, e)] = _agg(answers[src], keys, s, e)
    # each account's video list, from every post seen so far (state/posts.json) and this run's captions
    sp = os.path.join(ROOT, 'state', 'posts.json')
    posts = json.load(open(sp, encoding='utf-8')) if os.path.exists(sp) else {}
    caps = {str(r.get('video_id')): r.get('video_caption') or '' for r in _rows(answers.get('videos'))}
    for key, brand in (('posts_e', 'Eshine'), ('posts_b', 'BMAG'), ('posts_s', 'Shinepets')):
        vl = [{'item_id': vid, 'text': caps.get(vid, '')} for vid, p in sorted(posts.items(), key=lambda kv: kv[1].get('date') or '', reverse=True)
              if p.get('brand') == brand and re.match(r'^\d+$', vid)]
        out[key + '.1'] = {'code': 0, 'message': 'OK', 'data': {'video_list': vl, 'has_more': False}}
    return out


APP_ENC = os.path.join(ROOT, 'state', 'app.enc')
APP_FILES = ['index.html', 'style.css', 'data.js', 'actions.js', 'draw.js', 'ui.js', 'targets.json', 'mkt_calendar.json']


def app_files(pw):
    """The Claude dashboard's own files. The repo is public, so they are kept encrypted in state/app.enc;
    a plain copy in dash/ (git-ignored) wins when present and is sealed again."""
    if all(os.path.exists(os.path.join(DASH, n)) for n in APP_FILES):
        files = {n: open(os.path.join(DASH, n), encoding='utf-8').read() for n in APP_FILES}
        json.dump(_seal(files, pw), open(APP_ENC, 'w', encoding='utf-8'))
        return files
    return _open_blob(APP_ENC, pw)


def full_payload(answers, today, gen, pw):
    files = app_files(pw)
    rd = lambda n: files[n]
    return {'mode': 'full', 'today': today, 'gen': gen, 'answers': page_answers(answers, today),
            'stores': {'targets': json.loads(rd('targets.json')), 'mkt_calendar': json.loads(rd('mkt_calendar.json'))},
            'app': {'html': rd('index.html'), 'css': rd('style.css'), 'js': [rd('data.js'), rd('actions.js'), rd('draw.js'), rd('ui.js')]}}


def main():
    pws = {'internal': os.environ.get('DASH_PW_INTERNAL'), 'Eshine': os.environ.get('DASH_PW_ESHINE'),
           'BMAG': os.environ.get('DASH_PW_BMAG'), 'Shinepets': os.environ.get('DASH_PW_SHINEPETS')}
    missing = [k for k, v in pws.items() if not v]
    if missing: sys.exit('missing passwords: ' + ', '.join(missing))
    if len(set(pws.values())) != len(pws): sys.exit('passwords must all be different')
    today = dt.datetime.now(BJ).strftime('%Y-%m-%d')
    answers = load_answers(pws['internal'], today)
    made = derive_legacy(answers)
    if made: print('client files from the snapshot:', ', '.join(made))
    restored = restore_cache(pws['internal'])
    if restored: print('reused from last run:', ', '.join(restored))
    data = collect()
    save_cache(pws['internal'])
    vaults = [_seal(full_payload(answers, today, data['gen'], pws['internal']), pws['internal'])] + [encrypt(view_for(data, b), pws[b]) for b in BRANDS]
    tpl = open(os.path.join(ROOT, 'template.html'), encoding='utf-8').read()
    tpl = tpl.replace('/*__FULL__*/', open(os.path.join(ROOT, 'full.js'), encoding='utf-8').read())
    html = tpl.replace('/*__VAULTS__*/[]', json.dumps(vaults)).replace('__ITER__', str(ITER)).replace('__GEN__', data['gen'])
    os.makedirs(os.path.join(ROOT, 'docs'), exist_ok=True)
    open(os.path.join(ROOT, 'docs', 'index.html'), 'w', encoding='utf-8').write(html)
    print('built docs/index.html', data['gen'], 'ads', len(data['ads']), 'videos', len(data['videos']), 'comments', len(data['comments']))


if __name__ == '__main__':
    main()
