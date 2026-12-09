"""GUI-only MCP server. The transport to the browser is supplied by the Harness."""
from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from pydantic import BaseModel, Field


class TimedClick(BaseModel):
    x: int
    y: int
    after_ms: int = Field(default=200, ge=0, le=1500)


def create_server(dispatch):
    server = FastMCP("Game GUI", instructions=(
        "First call screenshot. Coordinates are CSS pixels from the top left of the returned "
        "1100x850 image. Each action returns a fresh JPEG of the same live browser."))

    async def call(tool, args):
        return Image(data=await dispatch(tool, args), format="jpeg")

    @server.tool
    async def screenshot():
        """Observe the current game screen."""
        return await call("screenshot", {})

    @server.tool
    async def click(x: int, y: int, button: str = "left", hold_ms: int = 50):
        """Press and release a mouse button at (x,y). Buttons: left, middle, right."""
        return await call("click", dict(x=x, y=y, button=button, hold_ms=hold_ms))

    @server.tool
    async def click_sequence(points: list[TimedClick]):
        """Perform 1–12 left clicks in order. after_ms waits after each release. Returns the final frame."""
        return await call("click_sequence", {"points": [point.model_dump() for point in points]})

    @server.tool
    async def move(x: int, y: int):
        """Move the mouse to the specified coordinates."""
        return await call("move", dict(x=x, y=y))

    @server.tool
    async def drag(x: int, y: int, end_x: int, end_y: int, button: str = "left",
                   duration_ms: int = 320, steps: int = 16):
        """Drag continuously between two screen coordinates and release the button."""
        return await call("drag", dict(x=x, y=y, end_x=end_x, end_y=end_y, button=button, duration_ms=duration_ms, steps=steps))

    @server.tool
    async def scroll(dx: int, dy: int):
        """Scroll at the current mouse position by signed pixel amounts."""
        return await call("scroll", dict(dx=dx, dy=dy))

    @server.tool
    async def key_press(key: str):
        """Press and release a key or chord, for example ArrowLeft, Space or Shift+a."""
        return await call("key_press", dict(key=key))

    @server.tool
    async def key_down(key: str):
        """Hold a single key until a later key_up call."""
        return await call("key_down", dict(key=key))

    @server.tool
    async def key_up(key: str):
        """Release a held key."""
        return await call("key_up", dict(key=key))

    @server.tool
    async def wait(ms: int):
        """Wait 0–5000 milliseconds, allowing the game clock and animations to advance."""
        return await call("wait", dict(ms=ms))

    return server
