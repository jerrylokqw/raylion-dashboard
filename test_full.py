#!/usr/bin/env python3
"""Local check of docs/index.html: log in with a password, click every tab and platform, collect page errors.
d3 is served from a local copy because this machine cannot reach the CDN.
Usage: python3 test_full.py PASSWORD OUTDIR [preset ...]"""
import os, sys, http.server, threading, functools
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
pw, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 8765), functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.join(ROOT, 'docs')))
threading.Thread(target=srv.serve_forever, daemon=True).start()
D3 = open('/tmp/d3t/node_modules/d3/dist/d3.min.js', 'rb').read()
errors = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') else None)
    pg = b.new_page(viewport={'width': 1300, 'height': 900})
    pg.route('**/d3.min.js', lambda r: r.fulfill(status=200, body=D3, content_type='application/javascript'))
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)[:300]))
    pg.on('console', lambda m: m.type == 'error' and errors.append('console: ' + m.text[:300]))
    pg.goto('http://127.0.0.1:8765/index.html')
    pg.fill('#pw', pw); pg.click('#lbtn')
    pg.wait_for_timeout(4000)
    pg.screenshot(path=out + '/0-overview.png', full_page=True)
    tabs = pg.eval_on_selector_all('.tk-tab', 'els => els.map(e => e.dataset.tab)')
    for t in tabs:
        pg.click('.tk-tab[data-tab=%s]' % t); pg.wait_for_timeout(700)
        pg.screenshot(path='%s/tab-%s.png' % (out, t), full_page=True)
    pg.click('.tk-tab[data-tab=overview]')
    for q in ['yesterday', '7', '14', '30', 'month', 'today']:
        pg.click('#tk-datebtn'); pg.click('[data-quick="%s"]' % q); pg.wait_for_timeout(600)
        txt = pg.inner_text('#tk-hero-ads')
        print('range', q, '|', ' '.join(txt.split())[:160])
    for plat in ['tt', 'yt', 'fb', 'ig', 'ads']:
        pg.click('.tk-plat[data-plat=%s]' % plat); pg.wait_for_timeout(500)
        pg.screenshot(path='%s/plat-%s.png' % (out, plat), full_page=False)
    errs = pg.eval_on_selector_all('.tk-err', 'els => els.map(e => (e.closest("[id]")||{}).id + ": " + e.textContent)')
    print('error boxes:', errs[:20])
    b.close()
srv.shutdown()
print('page errors:', len(errors))
for e in errors[:30]: print(' ', e)
