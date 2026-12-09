"""Keep one browser alive across agent and verifier phases; serve a private read socket."""
import asyncio
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.async_api import async_playwright
from gui import start_gui

ROOT = Path("/opt/webgame")
LOG = Path("/logs/verifier")
NATIVE = Path(__file__).with_name("native.js").read_text()


async def local_asset(route):
    url = urlsplit(route.request.url)
    if url.netloc != "127.0.0.1" or route.request.method != "GET":
        await route.abort()
        return
    asset = (ROOT / unquote(url.path).lstrip("/")).resolve()
    if not asset.is_relative_to(ROOT) or not asset.is_file():
        await route.fulfill(status=404, body="")
        return
    await route.fulfill(path=asset)


async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=["--disable-dev-shm-usage", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        viewport = {"width": 1100, "height": 850}
        context = await browser.new_context(viewport=viewport, service_workers="block",
                                            record_video_dir="/run/webgame", record_video_size=viewport)
        await context.route(re.compile(r"^https?://"), local_asset)
        page = await context.new_page()
        await page.add_init_script("""{
          const counts = Object.create(null);
          for (const type of ['mousedown','mousemove','mouseup','keydown','keyup','wheel']) {
            window.addEventListener(type, event => {
              if (event.isTrusted) counts[type] = (counts[type] || 0) + 1;
            }, {capture:true, passive:true});
          }
          window.__observedGUIEvents = () => ({...counts});
        }""")
        failures = []
        page.on("pageerror", lambda error: failures.append(str(error)))
        fixture = Path(__file__).with_name("known_state.py").exists()
        if fixture:
            from known_state import install, exercise
            await install(page, ROOT)
        await page.goto("http://127.0.0.1/index.html?key=y8&value=default")
        await page.wait_for_function(NATIVE, timeout=60000)
        # Only the private positive-test image supplies this module.
        if fixture:
            await exercise(page, NATIVE, LOG)

        gui = await start_gui(page)
        final = None
        async def snapshot(reader, writer):
            nonlocal final
            try:
                if final is None:
                    gui.close()
                    if failures:
                        raise RuntimeError("; ".join(failures))
                    await page.evaluate("() => new Promise(resolve => requestAnimationFrame(resolve))")
                    state = await page.evaluate(NATIVE)
                    if not state:
                        raise RuntimeError("Game state unavailable")
                    await page.screenshot(path=LOG / "final.png")
                    events = await page.evaluate("window.__observedGUIEvents()")
                    (LOG / "input-events.json").write_text(json.dumps(events))
                    video = page.video
                    await context.close()
                    await video.save_as(LOG / "gameplay.webm")
                    final = {"state": state}
                reply = final
            except Exception as error:
                reply = {"error": str(error)}
            try:
                writer.write(json.dumps(reply).encode())
                await writer.drain()
            finally:
                writer.close()
        server = await asyncio.start_unix_server(snapshot, "/run/webgame/state.sock")
        async with server:
            await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
