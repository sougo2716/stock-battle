#!/usr/bin/env python3
"""Exercise a disposable Android emulator using only local synthetic data."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa-results"
OUT.mkdir(exist_ok=True)
results = []
screen_width, screen_height = 1080, 1920


def run(*args, check=True, timeout=40):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f"{args!r}: {p.stderr.decode(errors='replace')}")
    return p.stdout


def adb(*args, check=True, timeout=40):
    return run("adb", *args, check=check, timeout=timeout)


def shell(*args, check=True):
    return adb("shell", *args, check=check)


def result(name, status, detail=""):
    results.append({"name": name, "status": status, "detail": detail})
    print(f"{status}: {name} {detail}", flush=True)


def screenshot(name):
    data = adb("exec-out", "screencap", "-p", timeout=45)
    if data.startswith(b"\x89PNG"):
        (OUT / f"{name}.png").write_bytes(data)


def capture(name):
    screenshot(name)
    return ""


def navigate(url):
    shell("am", "start", "-a", "android.intent.action.VIEW", "-d", url, "com.android.chrome")
    time.sleep(10)


def tap_fraction(x, y):
    shell("input", "tap", str(round(screen_width * x)), str(round(screen_height * y)))
    time.sleep(2)


def vertical_scroll(up=True):
    start, end = (0.80, 0.30) if up else (0.27, 0.82)
    shell("input", "swipe", str(screen_width//2), str(round(screen_height*start)),
          str(screen_width//2), str(round(screen_height*end)), "450")
    time.sleep(2)


def ui(name=None):
    last_error = None
    for _ in range(8):
        try:
            shell("uiautomator", "dump", "/sdcard/stock_battle_ui.xml")
            data = adb("exec-out", "cat", "/sdcard/stock_battle_ui.xml")
            root = ET.fromstring(data)
            if name:
                (OUT / f"{name}.xml").write_bytes(data)
            return root
        except (ET.ParseError, RuntimeError, subprocess.TimeoutExpired) as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"Could not capture Android UI: {last_error}")


def content(root):
    return " ".join(
        f"{node.attrib.get('text', '')} {node.attrib.get('content-desc', '')}"
        for node in root.iter()
    ).replace("\xa0", " ")


def node_label(node):
    return f"{node.attrib.get('text', '')} {node.attrib.get('content-desc', '')}".strip()


def tap(root, label, exact=False):
    candidates = []
    for node in root.iter():
        name = node_label(node)
        found = name.casefold() == label.casefold() if exact else label.casefold() in name.casefold()
        bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.attrib.get("bounds", ""))
        if found and bounds:
            x1, y1, x2, y2 = map(int, bounds.groups())
            if x2 > x1 and y2 > y1:
                candidates.append((x1, y1, x2, y2))
    if not candidates:
        return False
    x1, y1, x2, y2 = candidates[0]
    shell("input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    time.sleep(1)
    return True


def wait_text(text, timeout=35):
    deadline = time.monotonic() + timeout
    latest = ""
    while time.monotonic() < deadline:
        tree = ui()
        latest = content(tree)
        if text in latest:
            return tree
        time.sleep(1)
    raise AssertionError(f"Could not see {text!r}. Visible: {latest[:1400]}")


def wait_missing(text, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        tree = ui()
        if text not in content(tree):
            return tree
        time.sleep(1)
    raise AssertionError(f"{text!r} remained on screen")


def is_visible(tree, label):
    for node in tree.iter():
        bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.attrib.get("bounds", ""))
        if label in node_label(node) and bounds:
            x1, y1, x2, y2 = map(int, bounds.groups())
            if x2 > x1 and y2 > y1 and x1 < screen_width and y1 < screen_height:
                return True
    return False


def tap_any(tree, labels):
    for label in labels:
        if tap(tree, label):
            return label
    return None


def open_url(url):
    shell("am", "start", "-a", "android.intent.action.VIEW", "-d", url, "com.android.chrome")
    for _ in range(12):
        time.sleep(1)
        tree = ui()
        text = content(tree)
        if "Sogo vs Rico" in text or "バトルの準備中" in text:
            return
        # The emulator is disposable and has no signed-in account.
        tap_any(tree, ["Use without an account", "Accept & continue", "Accept and continue",
                       "No thanks", "Not now", "Skip", "Got it", "Continue as"])
    raise AssertionError(f"Chrome did not open {url}: {content(ui())[:1200]}")


class ReuseServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(directory, port):
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    server = ReuseServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def copy_site(dest, synthetic=False):
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", ".github", "qa", "qa-results", "tests", "scripts"))
    if synthetic:
        shutil.copyfile(ROOT / "qa" / "synthetic_dashboard.json", dest / "data" / "dashboard.json")


def scroll_find(label, tries=6):
    for _ in range(tries):
        tree = ui()
        if is_visible(tree, label):
            return tree
        shell("input", "swipe", str(screen_width//2), str(int(screen_height*0.82)),
              str(screen_width//2), str(int(screen_height*0.33)), "450")
        time.sleep(0.6)
    raise AssertionError(f"Cannot find {label!r} after scrolling: {content(ui())[:1400]}")


def scroll_top():
    for _ in range(4):
        shell("input", "swipe", str(screen_width//2), str(int(screen_height*0.25)),
              str(screen_width//2), str(int(screen_height*0.83)), "280")
    time.sleep(1)


def install_optional():
    scroll_top()
    tree = ui("before-install")
    if not tap_any(tree, ["Customize and control Google Chrome", "More options", "その他のオプション", "その他"]):
        result("ホーム画面への追加", "SKIP", "Chromeメニューを検出できません")
        return
    tree = ui("chrome-menu")
    if not tap_any(tree, ["Add to home screen", "Add to Home screen", "ホーム画面に追加", "Install app", "アプリをインストール"]):
        result("ホーム画面への追加", "SKIP", "メニューに追加項目が見つかりません")
        shell("input", "keyevent", "4")
        return
    for _ in range(4):
        tree = ui()
        if not tap_any(tree, ["Install", "インストール", "Add", "追加"]):
            break
        time.sleep(1)
    screenshot("install")
    packages = shell("pm", "list", "packages").decode(errors="replace")
    if "org.chromium.webapk" in packages:
        result("ホーム画面への追加", "PASS", "WebAPKパッケージを確認")
    else:
        result("ホーム画面への追加", "INCONCLUSIVE", "インストール操作後のAndroid確認は未確定")


def chrome_focused():
    info = shell("dumpsys", "window", "windows", check=False).decode(errors="replace")
    focus = next((line.strip() for line in info.splitlines() if "mCurrentFocus=" in line), "")
    print("FOCUS:", focus, flush=True)
    return "com.android.chrome" in focus


def open_chrome(url):
    out = shell("am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", url, "com.android.chrome")
    print("OPEN:", out.decode(errors="replace").replace("\n", " ")[:500], flush=True)
    time.sleep(15)
    assert chrome_focused(), "Chrome is not in the foreground; skipping further taps"


def back_if_chrome_banner():
    tree = ui()
    visible = content(tree)
    if "Translate page?" in visible or "Install Sogo vs Rico" in visible:
        shell("input", "keyevent", "4")
        time.sleep(3)
        assert chrome_focused(), "Chrome banner dismissal left Chrome"


def main():
    global screen_width, screen_height
    shell("wm", "size", "1080x2400")
    shell("wm", "density", "420")
    shell("cmd", "alarm", "set-timezone", "Asia/Tokyo", check=False)
    size_info = shell("wm", "size").decode()
    sizes = re.findall(r"(\d+)x(\d+)", size_info)
    if sizes:
        screen_width, screen_height = map(int, sizes[-1])
    shell("input", "keyevent", "82")
    adb("reverse", "tcp:8765", "tcp:8765")
    adb("reverse", "tcp:8766", "tcp:8766")
    print("DEVICE:", shell("getprop", "ro.build.version.release").decode().strip(), size_info.strip(), flush=True)
    with tempfile.TemporaryDirectory(prefix="stock-battle-qa-") as td:
        prod, synthetic = Path(td) / "current", Path(td) / "synthetic"
        copy_site(prod)
        copy_site(synthetic, synthetic=True)
        prod_server, active_server = serve(prod, 8765), serve(synthetic, 8766)
        try:
            open_url("http://127.0.0.1:8765/")
            tree = wait_text("あなたの表示を選択")
            assert tap(tree, "Rico", exact=True) or tap(tree, "Ricoを選択")
            time.sleep(15)
            screenshot("11-rico-selected")
            result("Ricoを選択", "CAPTURED", "11-rico-selected.png")

            open_chrome("http://127.0.0.1:8765/")
            screenshot("12-rico-newtab")
            result("通常の再表示での選択", "CAPTURED", "12-rico-newtab.png")
            shell("am", "force-stop", "com.android.chrome")
            time.sleep(2)
            open_chrome("http://127.0.0.1:8765/")
            screenshot("13-rico-force-reopen")
            result("強制終了後の選択", "CAPTURED", "13-rico-force-reopen.png")

            open_chrome("http://127.0.0.1:8766/")
            time.sleep(15)
            back_if_chrome_banner()
            screenshot("14-synthetic-online")
            result("仮想売買データのオンライン表示", "CAPTURED", "14-synthetic-online.png")
            # Allow the service worker to install and store the page and its dashboard.
            time.sleep(15)
            active_server.shutdown()
            active_server.server_close()
            active_server = None
            assert chrome_focused(), "Chrome left foreground before offline refresh"
            tap_fraction(0.815, 0.152)
            time.sleep(7)
            screenshot("15-offline-refresh")
            ui("15-offline-refresh")
            result("サーバー停止後の更新", "CAPTURED", "15-offline-refresh.png")

            # Reopen without force-stopping Chrome, first; then test a cold browser launch.
            open_chrome("http://127.0.0.1:8766/")
            screenshot("16-offline-newtab")
            ui("16-offline-newtab")
            result("サーバー停止中の新規表示", "CAPTURED", "16-offline-newtab.png")
            shell("am", "force-stop", "com.android.chrome")
            time.sleep(3)
            open_chrome("http://127.0.0.1:8766/")
            screenshot("17-offline-cold")
            ui("17-offline-cold")
            result("サーバー停止中の再起動", "CAPTURED", "17-offline-cold.png")

            active_server = serve(synthetic, 8766)
            open_chrome("http://127.0.0.1:8766/")
            screenshot("18-reconnected")
            result("サーバー再開後", "CAPTURED", "18-reconnected.png")

            # Test installation against the actual public HTTPS origin, on this disposable emulator.
            open_chrome("https://sougo2716.github.io/stock-battle/")
            time.sleep(12)
            screenshot("19-public-site")
            tree = ui("19-public-site")
            print("PUBLIC VISIBLE:", content(tree)[:1200], flush=True)
            # Chrome's native menu lives in the top-right system toolbar.
            shell("input", "tap", str(round(screen_width * 0.94)), str(round(screen_height * 0.087)))
            time.sleep(3)
            screenshot("20-chrome-menu")
            tree = ui("20-chrome-menu")
            print("MENU VISIBLE:", content(tree)[:1600], flush=True)
            if tap_any(tree, ["Add to home screen", "Add to Home screen", "ホーム画面に追加", "Install app", "アプリをインストール"]):
                time.sleep(3)
                screenshot("21-install-dialog")
                tree = ui("21-install-dialog")
                print("INSTALL VISIBLE:", content(tree)[:1200], flush=True)
                if tap_any(tree, ["Install", "インストール", "Add", "追加"]):
                    time.sleep(20)
                    screenshot("22-install-result")
                    ui("22-install-result")
                    packages = shell("pm", "list", "packages").decode(errors="replace")
                    webapks = [p for p in packages.splitlines() if "org.chromium.webapk" in p]
                    print("WEBAPK:", webapks, flush=True)
                    result("公開サイトのホーム画面への追加", "CAPTURED", "21-install-dialog.png, 22-install-result.png; " + str(webapks))
                else:
                    result("公開サイトのホーム画面への追加", "INCONCLUSIVE", "確認ボタンを検出できません")
            else:
                result("公開サイトのホーム画面への追加", "INCONCLUSIVE", "Chromeメニューの内容は20-chrome-menu.png参照")
        finally:
            prod_server.shutdown()
            prod_server.server_close()
            if active_server is not None:
                active_server.shutdown()
                active_server.server_close()


try:
    main()
except Exception as exc:
    result("実行", "FAIL", str(exc))
    traceback.print_exc()
    try:
        ui("failure")
        screenshot("failure")
    except Exception:
        traceback.print_exc()
    (OUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1)
(OUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
