"""Host-side replay of an automatically discovered witness. Never shipped in the game image."""
import json
import os
from pathlib import Path

from fastmcp import Client
from game_agent import CodexGame


class Replay(CodexGame):
    @staticmethod
    def name():
        return "arcade-witness"

    async def play(self, url, instruction, context):
        report = Path(os.environ.get("ARCADE_REPORT", Path(__file__).with_name("results.json")))
        rows = json.loads(report.read_text(encoding="utf8"))
        key = os.environ["ARCADE_INSTANCE"]
        row, = [r for r in rows if r["qualified"] and f"{r['game']}-{r['seed']}" == key]
        async with Client(url) as client:
            for tool, args in row["witness"]:
                result = await client.call_tool(tool, args)
                if not any(block.type == "image" for block in result.content):
                    raise RuntimeError(f"No frame returned for {tool}")
