"""Use ordinary Chromium against an isolated Pages-shaped local site."""
import json
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "browser-results"
OUT.mkdir(exist_ok=True)


class Server(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, *args):
        pass


def run(browser, path, url):
    context = browser.new_context(viewport={"width": 412, "height": 865}, has_touch=True,
                                  is_mobile=True, locale="ja-JP", timezone_id="America/New_York")
    context.route("https://**/*", lambda r: r.abort())
    errors = []
    context.on("page", lambda page: page.on('pageerror', lambda err: errors.append(str(err))))
    p = context.new_page()
    p.set_default_timeout(8000)
    p.clock.install(time=datetime(2026, 12, 31, 14, 58, tzinfo=timezone.utc))
    p.goto(url + 'start.html')
    p.evaluate("async () => {await caches.open('unrelated-v1'); await caches.open('stock-battle-v8')}")
    p.goto(url)
    expect(p.locator('.day0-kickoff-badge')).to_have_text('開幕まであと1日')
    expect(p.locator('.arena-card__equity')).to_have_text(['¥100,000', '¥100,000'])
    p.wait_for_function('!!navigator.serviceWorker.controller')
    keys = p.evaluate("caches.keys()")
    assert 'unrelated-v1' in keys and 'stock-battle-v9' in keys and 'stock-battle-v8' not in keys, keys
    print("PASS pre-launch and scoped cache cleanup", flush=True)
    p.locator('[data-quick-role="sogo"]').tap()
    q = context.new_page()
    q.goto(url)
    expect(q.locator('.arena-card[data-player=sogo] .me-pill')).to_have_text('あなた')
    q.locator('#btn-open-guide').tap()
    q.locator('[data-role-pick=rico]').tap()
    expect(p.locator('.arena-card[data-player=rico] .me-pill')).to_have_text('あなた')
    q.close()
    p.bring_to_front()
    print("PASS cross-tab role change", flush=True)
    context.set_offline(True)
    p.locator('#btn-refresh-top').tap()
    expect(p.locator('.health-banner')).to_contain_text('オフライン')
    p.clock.fast_forward(125000)
    expect(p.locator('.day0-kickoff-badge')).to_have_text('シーズン開幕')
    expect(p.locator('.top-header')).to_contain_text('Day 1')
    expect(p.locator('.app-footer')).to_contain_text('初取引待ち')
    expect(p.locator('.app-footer')).not_to_contain_text('終値')
    p.screenshot(path=OUT/'01-midnight.png', full_page=True)
    p.reload()
    expect(p.locator('.health-banner')).to_contain_text('オフライン')
    expect(p.locator('.arena-card[data-player=rico] .me-pill')).to_have_text('あなた')
    expect(p.locator('.day0-kickoff-badge')).to_have_text('シーズン開幕')
    print("PASS Japan midnight, timer while offline, offline reload and saved role", flush=True)
    context.set_offline(False)
    expect(p.locator(".health-banner")).to_have_count(0)
    expect(p.locator('.day0-kickoff-badge')).to_have_text('シーズン開幕')
    path.write_text('{}')
    p.locator('#btn-refresh-top').tap()
    expect(p.locator('.health-banner')).to_contain_text('更新エラー')
    expect(p.locator('.arena-card__equity')).to_have_text(['¥100,000', '¥100,000'])
    print("PASS automatic reconnection and malformed snapshot fallback", flush=True)
    shutil.copyfile(ROOT/'qa/synthetic_dashboard.json', path)
    p.locator('#btn-health-reload').tap()
    expect(p.locator('.lead-hero__amount')).to_contain_text('¥9,150')
    expect(p.locator('.arena-card__equity')).to_have_text(['¥110,950', '¥101,800'])
    expect(p.locator('.player-tab.is-active')).to_contain_text('Rico')
    p.locator('.arena-card[data-player=sogo]').tap()
    expect(p.locator('.player-tab.is-active')).to_contain_text('Sogo')
    p.locator('[data-holding-key]').first.tap()
    expect(p.locator('.holding-card__details').first).to_be_visible()
    p.locator('[data-range="1W"]').tap()
    expect(p.locator('[data-range="1W"]')).to_have_class(__import__('re').compile('is-active'))
    p.locator('#btn-toggle-trades').tap()
    p.locator('[data-feed-tab=reports]').tap()
    expect(p.locator('[data-feed-tab=reports].is-active')).to_be_visible()
    p.locator('[data-feed-tab=trades]').tap()
    print("PASS eight trades, totals, gap, player, holding, range, log and report", flush=True)
    p.evaluate('window.scrollTo(0,0)')
    for width in [320, 360, 393, 412]:
        p.set_viewport_size({"width": width, "height": 820})
        p.screenshot(path=OUT/f'02-active-{width}.png', full_page=True)
        bad = p.evaluate("""() => Array.from(document.querySelectorAll('.top-header, .btn-help, .arena-card, .arena-card__equity, .me-pill, .player-tag, .chart-svg, .player-tab, .holding-card, .section-head, .role-onboard__btn')).filter(el=> {
          const r = el.getBoundingClientRect(); return r.right>innerWidth+1 || r.left < -1 || el.scrollWidth>el.clientWidth+2
        }).map(el=>[el.getAttribute('class'), el.clientWidth, el.scrollWidth])""")
        assert not bad, (width,bad)
    print('PASS 320, 360, 393 and 412 px widths', flush=True)
    context.set_offline(True)
    p.reload()
    expect(p.locator('.lead-hero__amount')).to_contain_text('¥9,150')
    expect(p.locator('.health-banner')).to_contain_text('オフライン')
    assert not errors, errors
    print("PASS active season offline restart; no JS exceptions", flush=True)
    context.close()


with tempfile.TemporaryDirectory() as td, sync_playwright() as automation:
    site = Path(td)/'stock-battle'
    (site/'data').mkdir(parents=True)
    shutil.copytree(ROOT/'assets', site/'assets')
    for name in ['sw.js','manifest.webmanifest','index.html','data/dashboard.json']:
        shutil.copyfile(ROOT/name,site/name)
    (site/'start.html').write_text('<title>QA setup</title>')
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Server,directory=td)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        chrome = shutil.which('google-chrome') or shutil.which('chromium')
        browser = automation.chromium.launch(executable_path=chrome,headless=True)
        try:
            run(browser, site/'data/dashboard.json', f'http://127.0.0.1:{server.server_port}/stock-battle/')
        except Exception:
            for ctx in browser.contexts:
                for page in ctx.pages:
                    page.screenshot(path=OUT/'failure.png', full_page=True, timeout=5000)
                    print(page.locator('body').inner_text()[:1200], flush=True)
            raise
        finally:
            browser.close()
            server.shutdown()
