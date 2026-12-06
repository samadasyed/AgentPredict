#!/usr/bin/env python3
"""
Screenshot a URL after a REAL wait via Chrome DevTools Protocol.

Unlike `chromium --screenshot --virtual-time-budget=...` (which freezes the clock
before a WebSocket app finishes connecting), this navigates, waits real seconds so
the live data renders, then captures.

  python scripts/shoot.py <url> <out.png> <wait_seconds> [--width N] [--height N]
                          [--mobile] [--full] [--dark]

--mobile emulates a 390x844 phone (DPR 3, touch); --full captures the whole
scrollable page instead of just the viewport.
Needs chromium-browser + the `websockets` package.
"""
import asyncio
import base64
import json
import subprocess
import sys
import time
import urllib.request

import websockets

import argparse

_ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
_ap.add_argument("url", nargs="?", default="http://localhost:5173")
_ap.add_argument("out", nargs="?", default="/tmp/shot.png")
_ap.add_argument("wait", nargs="?", type=float, default=8.0)
_ap.add_argument("--width", type=int, default=1440)
_ap.add_argument("--height", type=int, default=1200)
_ap.add_argument("--mobile", action="store_true", help="emulate a 390x844 touch phone")
_ap.add_argument("--full", action="store_true", help="capture the full scrollable page")
_ap.add_argument("--dark", action="store_true", help="emulate prefers-color-scheme: dark")
_ap.add_argument("--port", type=int, default=9222)
ARGS = _ap.parse_args()

URL, OUT, WAIT, PORT = ARGS.url, ARGS.out, ARGS.wait, ARGS.port
WIDTH, HEIGHT = (390, 844) if ARGS.mobile else (ARGS.width, ARGS.height)


def chromium_bin() -> str:
    for b in ("chromium-browser", "chromium", "google-chrome", "google-chrome-stable"):
        from shutil import which
        if which(b):
            return b
    raise SystemExit("no chromium found")


async def capture(ws_url: str) -> bytes:
    async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
        counter = 0

        async def cmd(method, params=None):
            nonlocal counter
            counter += 1
            mid = counter
            await ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == mid:
                    return msg

        await cmd("Page.enable")
        await cmd("Emulation.setDeviceMetricsOverride", {
            "width": WIDTH, "height": HEIGHT,
            "deviceScaleFactor": 3 if ARGS.mobile else 1,
            "mobile": ARGS.mobile,
        })
        if ARGS.mobile:
            await cmd("Emulation.setTouchEmulationEnabled", {"enabled": True})
        if ARGS.dark:
            await cmd("Emulation.setEmulatedMedia", {
                "features": [{"name": "prefers-color-scheme", "value": "dark"}]})
        await cmd("Page.navigate", {"url": URL})
        await asyncio.sleep(WAIT)  # real time → WS connects + replay renders
        res = await cmd("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": ARGS.full})
        return base64.b64decode(res["result"]["data"])


def main():
    proc = subprocess.Popen(
        [chromium_bin(), "--headless=new", "--no-sandbox", "--disable-gpu",
         "--disable-dev-shm-usage", f"--remote-debugging-port={PORT}",
         f"--window-size={WIDTH},{HEIGHT}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        targets = None
        for _ in range(60):
            try:
                targets = json.load(urllib.request.urlopen(f"http://localhost:{PORT}/json/list", timeout=1))
                if any(t.get("type") == "page" for t in targets):
                    break
            except Exception:
                time.sleep(0.25)
        page = next(t for t in targets if t.get("type") == "page")
        data = asyncio.run(capture(page["webSocketDebuggerUrl"]))
        with open(OUT, "wb") as f:
            f.write(data)
        print(f"wrote {OUT} ({len(data)} bytes)")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
