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

            # Chrome may batch localStorage writes before an abrupt process kill.
            time.sleep(10)
            open_url("http://127.0.0.1:8765/")
            time.sleep(5)
            wait_text("Sogoを選択")
            try:
                wait_missing("あなたの表示を選択", timeout=6)
                result("別タブでの表示設定保持", "PASS")
            except AssertionError as exc:
                result("別タブでの表示設定保持", "FAIL", str(exc))
            screenshot("02b-role-newtab")

            shell("am", "force-stop", "com.android.chrome")
            open_url("http://127.0.0.1:8765/")
            wait_text("Sogoを選択")
            try:
                wait_missing("あなたの表示を選択", timeout=6)
                result("再起動後の表示設定保持", "PASS")
            except AssertionError as exc:
                result("再起動後の表示設定保持", "FAIL", str(exc))
            screenshot("02b-role-reopen")

            tree = ui()
            assert tap_any(tree, ["最新データに更新"]), "refresh button not found"
            wait_text("スタートガイド")
            result("更新ボタン", "PASS")

            tree = ui()
            assert tap_any(tree, ["使い方を見る"]), "guide button not found"
            tree = wait_text("バトルの使い方")
            assert tap_any(tree, ["Rico"]), "Rico setting not found"
            tree = wait_text("バトルの使い方")
            assert tap_any(tree, ["とじる", "閉じる"]), "guide close not found"
            wait_text("Ricoを選択")
            screenshot("02c-rico")
            result("ガイドとRico表示", "PASS")

            open_url("http://127.0.0.1:8766/")
            tree = wait_text("9,150")
            screenshot("03-trades")
            result("売買後の勝敗", "PASS", "仮想データ8件。両者の総資産は画像で確認")
            tree = scroll_find("バトルの推移")
            if tap(tree, "1週間"):
                wait_text("期間増減")
                result("グラフの期間切替", "PASS")
            else:
                raise AssertionError("Graph range button was not accessible")
            tree = scroll_find("買った理由")
            assert tap_any(tree, ["仮想トヨタ", "7203"]), "Sogo test holding not visible"
            tree = wait_text("買ったときの値段")
            screenshot("04-holding")
            result("保有株の詳細表示", "PASS")

            # Allow the service worker to finish installation and take control.
            scroll_top()
            time.sleep(6)
            active_server.shutdown()
            active_server.server_close()
            active_server = None
            tree = ui()
            assert tap(tree, "最新データに更新"), "refresh button not visible"
            wait_text("オフライン")
            screenshot("05-offline")
            result("オフライン時の保存済みデータ", "PASS")

            shell("am", "force-stop", "com.android.chrome")
            open_url("http://127.0.0.1:8766/")
            tree = wait_text("オフライン")
            assert "9,150" in content(tree), content(tree)[:1200]
            screenshot("05b-offline-reopen")
            result("オフラインでの再起動", "PASS")

            active_server = serve(synthetic, 8766)
            tree = ui()
            assert tap_any(tree, ["再試行", "最新データに更新"]), "retry button not visible"
            tree = wait_text("9,150")
            time.sleep(2)
            tree = ui()
            assert "オフラインのため" not in content(tree), content(tree)[:1500]
            screenshot("06-reconnected")
            result("接続復帰後の再取得", "PASS")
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
