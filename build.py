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
import base64, csv, datetime as dt, json, os, re, sys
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


def main():
    pws = {'internal': os.environ.get('DASH_PW_INTERNAL'), 'Eshine': os.environ.get('DASH_PW_ESHINE'),
           'BMAG': os.environ.get('DASH_PW_BMAG'), 'Shinepets': os.environ.get('DASH_PW_SHINEPETS')}
    missing = [k for k, v in pws.items() if not v]
    if missing: sys.exit('missing passwords: ' + ', '.join(missing))
    if len(set(pws.values())) != len(pws): sys.exit('passwords must all be different')
    restored = restore_cache(pws['internal'])
    if restored: print('reused from last run:', ', '.join(restored))
    data = collect()
    save_cache(pws['internal'])
    vaults = [encrypt(view_for(data), pws['internal'])] + [encrypt(view_for(data, b), pws[b]) for b in BRANDS]
    tpl = open(os.path.join(ROOT, 'template.html'), encoding='utf-8').read()
    html = tpl.replace('/*__VAULTS__*/[]', json.dumps(vaults)).replace('__ITER__', str(ITER)).replace('__GEN__', data['gen'])
    os.makedirs(os.path.join(ROOT, 'docs'), exist_ok=True)
    open(os.path.join(ROOT, 'docs', 'index.html'), 'w', encoding='utf-8').write(html)
    print('built docs/index.html', data['gen'], 'ads', len(data['ads']), 'videos', len(data['videos']), 'comments', len(data['comments']))


if __name__ == '__main__':
    main()
