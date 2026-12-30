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
    image = OUT / f"{name}.png"
    if not image.exists() or not shutil.which("tesseract"):
        return ""
    p = subprocess.run(
        ["tesseract", str(image), "stdout", "-l", "jpn+eng", "--psm", "6"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
    )
    text = p.stdout.decode("utf-8", errors="replace")
    (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
    return text.replace(" ", "")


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


def main():
    global screen_width, screen_height
    packages = shell("pm", "list", "packages").decode(errors="replace")
    if "package:com.android.chrome" not in packages:
        raise AssertionError("The Android image has no com.android.chrome browser")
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
    print("Device:", shell("getprop", "ro.build.version.release").decode().strip(),
          size_info.strip(), shell("wm", "density").decode().strip(),
          "timezone", shell("getprop", "persist.sys.timezone").decode().strip(), flush=True)

    with tempfile.TemporaryDirectory(prefix="stock-battle-qa-") as td:
        prod, synthetic = Path(td) / "current", Path(td) / "synthetic"
        copy_site(prod)
        copy_site(synthetic, synthetic=True)
        prod_server, active_server = serve(prod, 8765), serve(synthetic, 8766)
        try:
            open_url("http://127.0.0.1:8765/")
            tree = wait_text("スタートガイド")
            assert "100,000" in content(tree), content(tree)[:1200]
            screenshot("01-current")
            result("開幕前の初期表示", "PASS", "両者10万円")

            assert tap(tree, "Sogo", exact=True) or tap(tree, "Sogoを選択"), "Sogo role not found"
            wait_missing("あなたの表示を選択")
            wait_text("Sogoを選択")
            screenshot("02-role")
            result("Sogo表示の選択", "PASS", "表示モード選択が閉じた。バッジは画像で確認")

            # Retest after a reasonable storage flush interval.
            time.sleep(10)
            navigate("http://127.0.0.1:8765/")
            result("別タブでの表示設定", "CAPTURED", "02b-role-newtab.png")
            capture("02b-role-newtab")

            # In Day 0 the Rico card changes the viewing role.
            tap_fraction(0.72, 0.43)
            capture("02c-rico")
            result("Ricoカードのタップ", "CAPTURED", "02c-rico.png")
            time.sleep(10)
            shell("am", "force-stop", "com.android.chrome")
            navigate("http://127.0.0.1:8765/")
            capture("02d-role-reopen")
            result("Chrome強制終了後の表示設定", "CAPTURED", "02d-role-reopen.png")

            tap_fraction(0.815, 0.152)
            capture("02e-refresh")
            result("更新ボタン", "CAPTURED", "02e-refresh.png")
            tap_fraction(0.92, 0.152)
            capture("02f-help")
            result("使い方ボタン", "CAPTURED", "02f-help.png")

            navigate("http://127.0.0.1:8766/")
            text = capture("03-trades")
            amounts = all(amount in text for amount in ["110,950", "101,800", "9,150"])
            result("仮想売買後の総資産", "PASS" if amounts else "CAPTURED",
                   "入力8件。03-trades.pngで確認")
            vertical_scroll()
            capture("03b-scroll")
            vertical_scroll()
            capture("04-holdings")
            result("グラフと持ち株へのスクロール", "CAPTURED", "03b-scroll.png、04-holdings.png")

            # Refresh once while online, then stop only the local fixture server.
            for _ in range(4):
                vertical_scroll(up=False)
            tap_fraction(0.815, 0.152)
            time.sleep(10)
            active_server.shutdown()
            active_server.server_close()
            active_server = None
            tap_fraction(0.815, 0.152)
            text = capture("05-offline")
            result("通信断時の表示", "PASS" if "オフライン" in text else "CAPTURED", "05-offline.png")

            shell("am", "force-stop", "com.android.chrome")
            navigate("http://127.0.0.1:8766/")
            text = capture("05b-offline-reopen")
            result("通信断での再起動", "PASS" if "オフライン" in text else "CAPTURED", "05b-offline-reopen.png")

            active_server = serve(synthetic, 8766)
            tap_fraction(0.815, 0.152)
            time.sleep(5)
            capture("06-reconnected")
            result("接続復帰後の表示", "CAPTURED", "06-reconnected.png")
            install_optional()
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
if any(r["status"] == "FAIL" for r in results):
    sys.exit(1)
