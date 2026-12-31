#!/usr/bin/env python3
"""Smoke-test the candidate on loopback and launch the public read-only PWA on a disposable Pixel."""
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
        if "127.0.0.1:8765" in text or "Sogo vs Rico" in text or "バトルの準備中" in text:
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


def chrome_focused():
    tree = ui()
    packages = [node.attrib.get("package", "") for node in tree]
    print("FOCUS PACKAGES:", packages, flush=True)
    return "com.android.chrome" in packages


def open_chrome(url):
    out = shell("am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", url, "com.android.chrome")
    print("OPEN:", out.decode(errors="replace").replace("\n", " ")[:500], flush=True)
    time.sleep(15)
    assert chrome_focused(), "Chrome is not in the foreground"


def confirm_add(tree):
    for label in ("Add to Home screen", "Add to home screen", "Add automatically", "Add", "ホーム画面に追加", "追加"):
        if tap(tree, label, exact=True):
            time.sleep(3)
            return True
    return False


def open_home_icon(prefix):
    shell("input", "keyevent", "3")
    time.sleep(4)
    for index in range(3):
        name = f"{prefix}-home-{index}"
        screenshot(name)
        tree = ui(name)
        print("HOME CONTENT:", content(tree)[:750], flush=True)
        if tap_any(tree, ["Sogo", "Rico", "10万円株式運用バトル"]):
            time.sleep(12)
            screenshot(prefix + "-launched")
            print("LAUNCHED:", content(ui(prefix + "-launched"))[:750], flush=True)
            return True
        shell("input", "swipe", "945", "1180", "110", "1180", "450")
        time.sleep(2)
    return False


def menu():
    shell("input", "tap", str(round(screen_width * 0.94)), str(round(screen_height * 0.087)))
    time.sleep(3)
    tree = ui("32-menu")
    found = tap_any(tree, ["Add to home screen", "Add to Home screen", "ホーム画面に追加", "Install app"])
    if not found:
        return None
    time.sleep(3)
    return ui("33-install-chooser")


def main():
    global screen_width, screen_height
    shell("wm", "size", "1080x2400")
    shell("wm", "density", "420")
    shell("cmd", "alarm", "set-timezone", "Asia/Tokyo", check=False)
    sizes = re.findall(r"(\d+)x(\d+)", shell("wm", "size").decode())
    if sizes:
        screen_width, screen_height = map(int, sizes[-1])
    shell("input", "keyevent", "82")
    adb("reverse", "tcp:8765", "tcp:8765")
    with tempfile.TemporaryDirectory(prefix="stock-battle-calendar-qa-") as td:
        candidate = Path(td) / "candidate"
        copy_site(candidate)
        server = serve(candidate, 8765)
        try:
            open_url("http://127.0.0.1:8765/")
            time.sleep(10)
            screenshot("31-candidate-calendar")
            ui("31-candidate-calendar")
            result("修正版の開幕日表示", "CAPTURED", "31-candidate-calendar.png")

            # Exercise installation on the already deployed public HTTPS site.
            open_chrome("https://sougo2716.github.io/stock-battle/")
            time.sleep(10)
            screenshot("32-public")
            tree = menu()
            assert tree is not None, "No app installation menu"
            screenshot("33-install-chooser")
            if "Create shortcut" in content(tree):
                assert tap(tree, "Install", exact=True), "No install option"
                time.sleep(3)
                tree = ui("34-install-confirm")
                screenshot("34-install-confirm")
            assert "Sogo" in content(tree) and tap(tree, "Install", exact=True), "No app confirmation"
            time.sleep(12)
            screenshot("35-after-install")
            tree = ui("35-after-install")
            if "Sogo" in content(tree) and "home screen" in content(tree).lower():
                confirm_add(tree)
            packages = []
            for _ in range(8):
                pkgs = shell("pm", "list", "packages").decode(errors="replace")
                packages = [p.split(":", 1)[-1] for p in pkgs.splitlines() if "org.chromium.webapk" in p]
                if packages:
                    break
                time.sleep(5)
            print("WEBAPK:", packages, flush=True)
            tree = ui("36-before-home")
            if "Sogo" in content(tree) and "home screen" in content(tree).lower():
                confirm_add(tree)
            if open_home_icon("37"):
                result("公開版をホーム画面から起動", "CAPTURED", "37-launched.png " + str(packages))
            elif len(packages) == 1:
                shell("monkey", "-p", packages[0], "-c", "android.intent.category.LAUNCHER", "1")
                time.sleep(10)
                screenshot("38-app-launch")
                ui("38-app-launch")
                result("WebAPKを起動", "CAPTURED", "38-app-launch.png " + str(packages))
            else:
                open_chrome("https://sougo2716.github.io/stock-battle/")
                tree = menu()
                if tree is not None and tap(tree, "Create shortcut", exact=True):
                    for i in range(3):
                        time.sleep(3)
                        screenshot(f"39-add-{i}")
                        tree = ui(f"39-add-{i}")
                        if not confirm_add(tree):
                            break
                if open_home_icon("40"):
                    result("ホーム画面のショートカットを起動", "CAPTURED", "40-launched.png")
                else:
                    result("ホーム画面から起動", "INCONCLUSIVE", "See launcher captures")
        finally:
            server.shutdown()
            server.server_close()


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
