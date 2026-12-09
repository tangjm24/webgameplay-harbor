"""Regression for a Windows peer reset during MCP shutdown. No cloud or model required."""
import asyncio
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastmcp import Client

from game_agent import CodexGame


@unittest.skipUnless(sys.platform == "win32", "Windows Proactor regression")
class TimeoutHandoff(unittest.IsolatedAsyncioTestCase):
    async def test_peer_reset_then_agent_deadline(self):
        class Probe(CodexGame):
            async def play(self, url, instruction, context):
                endpoint = urlsplit(url)
                addr = (endpoint.hostname, endpoint.port)
                shutdown = socket.socket.shutdown

                def reset_on_server_shutdown(sock, how):
                    if sock.getsockname() == addr:
                        raise ConnectionResetError(10054, "peer reset during shutdown")
                    return shutdown(sock, how)

                # Emulate the same exception recorded by Windows on the old path.
                with patch.object(socket.socket, "shutdown", reset_on_server_shutdown):
                    reader, writer = await asyncio.open_connection(*addr)
                    writer.write(b"GET /missing HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                    await writer.drain()
                    await asyncio.wait_for(reader.read(), 5)
                    writer.close()
                    await writer.wait_closed()
                    async with Client(url) as client:
                        result = await client.call_tool("run_javascript", {"source": "6*7"})
                        assert not result.is_error and "42" in result.content[0].text
                    ready.set()
                    await asyncio.Event().wait()

        ready = asyncio.Event()
        with tempfile.TemporaryDirectory() as work:
            task = asyncio.create_task(Probe(Path(work)).run("", None, None))
            try:
                await asyncio.wait_for(ready.wait(), 15)
            finally:
                task.cancel()
            done, _ = await asyncio.wait({task}, timeout=5)
            self.assertIn(task, done, "HTTP listener did not release the Harbor agent")
            with self.assertRaises(asyncio.CancelledError):
                await task
            log = (Path(work) / "lifecycle.jsonl").read_text()
            self.assertIn("mcp_shutdown_finished", log)
            self.assertIn("javascript_process_reaped", log)


if __name__ == "__main__":
    unittest.main()
