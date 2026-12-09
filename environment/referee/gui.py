"""Player-facing framebuffer and virtual keyboard/mouse. No script execution endpoint."""
import asyncio
import base64
import json
import os
import re
from pathlib import Path

SOCKET = "/run/game-gui.sock"
KEY = re.compile(r"(?:[a-zA-Z0-9]|Arrow(?:Up|Down|Left|Right)|Space|Enter|Escape|Tab|Backspace|Delete|Home|End|Shift|Control|Alt)")
BUTTONS = {"left", "middle", "right"}


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer between {low} and {high}")
    return value


def action_driver(page, clock=None):
    width, height = page.viewport_size.values()
    sleep = clock or asyncio.sleep

    async def click(x, y, button, hold):
        if clock is None:
            await page.mouse.click(x, y, button=button, delay=hold)
            return
        await page.mouse.down(button=button)
        try:
            await sleep(hold / 1000)
        finally:
            await page.mouse.up(button=button)

    async def act(tool, args):
        def point(x, y):
            return integer(args[x], 0, width - 1), integer(args[y], 0, height - 1)

        if tool in {"click", "drag", "move"}:
            xy = point("x", "y")
            button = args.get("button", "left")
            if button not in BUTTONS:
                raise ValueError("Unknown mouse button")
            if tool == "click":
                await page.mouse.move(*xy)
                await sleep(0.25)
                await click(*xy, button, integer(args.get("hold_ms", 50), 0, 2000))
            elif tool == "move":
                await page.mouse.move(*xy)
            else:
                end = point("end_x", "end_y")
                steps = integer(args.get("steps", 16), 2, 60)
                duration = integer(args.get("duration_ms", 320), 0, 2000)
                await page.mouse.move(*xy)
                await page.mouse.down(button=button)
                try:
                    for i in range(1, steps + 1):
                        await page.mouse.move(*(a + (b-a)*i/steps for a,b in zip(xy, end)))
                        await sleep(duration / (1000 * steps))
                finally:
                    await page.mouse.up(button=button)
        elif tool == "click_sequence":
            points = args["points"]
            if not isinstance(points, list) or not 1 <= len(points) <= 12:
                raise ValueError("A sequence requires 1–12 clicks")
            checked = [(integer(p["x"], 0, width - 1), integer(p["y"], 0, height - 1),
                        integer(p["after_ms"], 0, 1500)) for p in points]
            if sum(p[2] for p in checked) > 10000:
                raise ValueError("Total sequence waits exceed 10 seconds")
            for x, y, after_ms in checked:
                # Let frame-polled games observe pointer movement before the button press.
                await page.mouse.move(x, y)
                await sleep(0.25)
                await click(x, y, "left", 120)
                await sleep(after_ms / 1000)
        elif tool == "scroll":
            await page.mouse.wheel(integer(args["dx"], -2000, 2000), integer(args["dy"], -2000, 2000))
        elif tool in {"key_press", "key_down", "key_up"}:
            key = args["key"]
            parts = key.split("+")
            if len(parts) > 4 or any(not KEY.fullmatch(k) for k in parts):
                raise ValueError("Unsupported key name")
            if tool != "key_press" and len(parts) != 1:
                raise ValueError("Hold and release take a single key")
            await {"key_press": page.keyboard.press, "key_down": page.keyboard.down,
                   "key_up": page.keyboard.up}[tool](key)
        elif tool == "wait":
            await sleep(integer(args["ms"], 0, 5000) / 1000)
        elif tool != "screenshot":
            raise ValueError("Unknown GUI action")
        if tool not in {"wait", "screenshot"}:
            await sleep(0.18)

    return act


async def start_gui(page):
    lock = asyncio.Lock()
    count = 0
    clock = None
    if Path(__file__).with_name("game_clock.py").is_file():
        from game_clock import make_clock
        clock = make_clock(page, animated=True)
    act = action_driver(page, clock)

    async def handle(reader, writer):
        nonlocal count
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 3))
            async with lock:
                if count >= 40:
                    raise ValueError("Trial budget of 40 GUI calls exhausted")
                await act(request["tool"], request["args"])
                count += 1
                frame = await page.screenshot(type="jpeg", quality=82, timeout=6000)
                reply = {"jpeg": base64.b64encode(frame).decode(), "step": count}
        except Exception as exc:
            reply = {"error": str(exc)}
        try:
            writer.write(json.dumps(reply).encode())
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_unix_server(handle, SOCKET, limit=8192)
    import grp
    os.chown(SOCKET, 0, grp.getgrnam("player").gr_gid)
    Path(SOCKET).chmod(0o660)
    return server
