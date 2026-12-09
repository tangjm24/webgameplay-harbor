"""Shared network boundary and clean browser context for candidate validation."""
import mimetypes
from contextlib import asynccontextmanager
from urllib.parse import urlsplit


@asynccontextmanager
async def offline_page(browser, assets, ready):
    context = await browser.new_context(viewport={"width": 1100, "height": 850}, service_workers="block")
    try:
        page = await context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        async def serve(route):
            addr = urlsplit(route.request.url)
            key = addr.path.lstrip("/")
            if addr.netloc != "game.test" or key not in assets:
                errors.append("unexpected request: " + route.request.url)
                await route.abort()
                return
            mime = "text/javascript" if key.endswith(".js") else mimetypes.guess_type(key)[0]
            await route.fulfill(body=assets[key], content_type=mime or "application/octet-stream")

        await context.route("**/*", serve)
        await page.goto("http://game.test/index.html")
        await page.wait_for_function(ready, timeout=4500)
        yield page
        if errors:
            raise ValueError("; ".join(errors)[:400])
    finally:
        await context.close()
