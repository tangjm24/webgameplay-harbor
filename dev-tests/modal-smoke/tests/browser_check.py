"""Check blocked egress, the menu and an active game. This is not a game score."""
import io
import socket
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait

LOG = Path("/logs/verifier")
for address in ("1.1.1.1", "8.8.8.8"):
    try:
        with socket.create_connection((address, 443), timeout=3):
            raise AssertionError(f"Public TCP connection succeeded: {address}")
    except OSError:
        pass

options = webdriver.ChromeOptions()
for flag in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
             "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
             "--window-size=1200,1000", "--force-device-scale-factor=1"):
    options.add_argument(flag)


def region_matches(canvas, box, predicate, minimum):
    frame = Image.open(io.BytesIO(canvas.screenshot_as_png)).convert("RGB")
    return sum(predicate(*pixel) for pixel in frame.crop(box).getdata()) > minimum


handler = partial(SimpleHTTPRequestHandler, directory="/opt/webgame")
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with webdriver.Chrome(service=Service("/usr/bin/chromedriver"), options=options) as browser:
        browser.get(f"http://127.0.0.1:{server.server_port}/index.html?key=y8&value=default")
        wait = WebDriverWait(browser, 75)
        canvas = wait.until(lambda d: d.find_elements("css selector", "canvas") or False)[0]
        try:
            # White play triangle in the original 1024 x 768 canvas.
            wait.until(lambda _: region_matches(canvas, (785, 630, 855, 702),
                                                lambda r, g, b: min(r, g, b) > 220, 650))
            canvas.screenshot(str(LOG / "menu.png"))
            ActionChains(browser).move_to_element_with_offset(canvas, 300, 295).click().perform()
            # The top-left gear is visible once the opening shuffle has finished.
            wait.until(lambda _: region_matches(canvas, (4, 4, 80, 84),
                                                lambda r, g, b: min(r, g, b) > 140, 650))
            canvas.screenshot(str(LOG / "playing.png"))
            time.sleep(1)
            canvas.screenshot(str(LOG / "playing-later.png"))
        except Exception:
            browser.save_screenshot(str(LOG / "failure.png"))
            raise
