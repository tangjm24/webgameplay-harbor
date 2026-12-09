"""Private positive control. This host module is never copied into the task image."""
from fastmcp import Client
from game_agent import CodexGame


class KnownSolution(CodexGame):
    @staticmethod
    def name():
        return "sokoban-known-solution"

    async def play(self, url, instruction, context):
        async with Client(url) as client:
            for direction in "Right Down Down Right Right Up Right Down Down".split():
                result = await client.call_tool("key_press", {"key": "Arrow" + direction})
                if not any(block.type == "image" for block in result.content):
                    raise RuntimeError("Key press returned no image")
