"""Host-side Harbor agents: run an MCP protocol smoke test or a GUI-only Codex CLI session."""
import asyncio
import base64
import json
import os
import secrets
import shutil
import socket
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastmcp import Client
from harbor.agents.base import BaseAgent

from game_mcp import create_server


def codex_command():
    binary = shutil.which("codex")
    if not binary:
        raise RuntimeError("Codex CLI unavailable")
    if not binary.lower().endswith((".cmd", ".bat")):
        return [binary]
    package = Path(binary).parent / "node_modules/@openai/codex"
    native = list(package.glob("node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe"))
    if len(native) == 1:
        # Harbor cancellation must terminate the process that owns the working directory.
        return [str(native[0])]
    return [shutil.which("node") or "node", str(package / "bin/codex.js")]


class GuiAgent(BaseAgent):
    def record_lifecycle(self, event):
        with (self.logs_dir / "lifecycle.jsonl").open("a", encoding="utf-8") as stream:
            print(json.dumps({"time": time.time(), "event": event}), file=stream)

    async def on_agent_loop(self, coroutine):
        if asyncio.get_running_loop() is self.agent_loop:
            return await coroutine
        future = asyncio.run_coroutine_threadsafe(coroutine, self.agent_loop)
        return await asyncio.wrap_future(future)

    @asynccontextmanager
    async def tools_for_trial(self, dispatch):
        yield create_server(dispatch)

    @staticmethod
    def version():
        return "1"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        self.agent_loop = asyncio.get_running_loop()
        # Keep loopback MCP traffic local while preserving the model and Modal proxies.
        bypass = os.environ.get("NO_PROXY", os.environ.get("no_proxy", ""))
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = ",".join(filter(None, [bypass, "127.0.0.1", "localhost"]))
        frames = self.logs_dir / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        actions = []
        lock = asyncio.Lock()

        async def dispatch(tool, args):
            async with lock:
                packet = base64.b64encode(json.dumps({"tool": tool, "args": args}).encode()).decode()
                started = time.time()
                result = await environment.exec(
                    command="python3 /usr/local/lib/game_gui_client.py " + packet,
                    user="player", timeout_sec=int(os.environ.get("GAME_GUI_TRANSPORT_TIMEOUT","25")))
                if result.return_code:
                    raise RuntimeError("GUI transport failed: " + str(result.stderr)[:300])
                response = json.loads(result.stdout)
                if "error" in response:
                    raise ValueError(response["error"])
                frame = base64.b64decode(response["jpeg"], validate=True)
                if not frame.startswith(b"\xff\xd8"):
                    raise ValueError("Malformed JPEG frame")
                step = response["step"]
                (frames / f"{step:03d}.jpg").write_bytes(frame)
                actions.append(tool)
                with (self.logs_dir / "actions.jsonl").open("a", encoding="utf-8") as out:
                    print(json.dumps(dict(step=step, tool=tool, args=args, started=started,
                                          finished=time.time(), frame=f"frames/{step:03d}.jpg")), file=out)
                return frame

        path = "/" + secrets.token_urlsafe(24) + "/mcp"
        async def gui_call(tool, args):
            return await self.on_agent_loop(dispatch(tool, args))

        async with self.tools_for_trial(gui_call) as mcp:
            await self.serve(mcp, path, actions, instruction, context)

    async def serve(self, mcp, path, actions, instruction, context):
        app = mcp.http_app(path=path, stateless_http=True)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            url = f"http://127.0.0.1:{port}{path}"
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False,
                                                  timeout_graceful_shutdown=20))
            if sys.platform == "win32":
                # Windows Proactor can skip Server._detach() on a reset socket,
                # leaving wait_closed() pending. Keep subprocesses on Proactor
                # and use Selector only for the loopback HTTP listener.
                def serve_http():
                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        runner.run(server.serve(sockets=[listener]))

                task = asyncio.create_task(asyncio.to_thread(serve_http))
            else:
                task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("MCP server did not start")
                    await asyncio.sleep(0.05)
                async with Client(url) as client:
                    schemas = {tool.name: tool.inputSchema for tool in await client.list_tools()}
                (self.logs_dir / "tools.json").write_text(
                    json.dumps(schemas, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
                await self.play(url, instruction, context)
                if not actions:
                    raise RuntimeError("Harness finished without a successful GUI observation")
            finally:
                self.record_lifecycle("mcp_shutdown_started")
                server.should_exit = True
                await task
                self.record_lifecycle("mcp_shutdown_finished")


class Smoke(GuiAgent):
    @staticmethod
    def name():
        return "game-gui-smoke"

    async def play(self, url, instruction, context):
        async with Client(url) as client:
            calls = [("screenshot", {}), ("click", {"x": 850, "y": 700}),
                     ("wait", {"ms": 5000}), ("wait", {"ms": 5000}),
                     ("move", {"x": 540, "y": 420}),
                     ("drag", {"x": 540, "y": 420, "end_x": 658, "end_y": 435}),
                     ("key_down", {"key": "Shift"}), ("key_press", {"key": "ArrowLeft"}),
                     ("key_up", {"key": "Shift"}), ("scroll", {"dx": 0, "dy": 60}),
                     ("click_sequence", {"points": [{"x": 160, "y": 470, "after_ms": 80},
                                                    {"x": 170, "y": 470, "after_ms": 0}]})]
            for name, args in calls:
                result = await client.call_tool(name, args)
                if not any(block.type == "image" for block in result.content):
                    raise RuntimeError(f"{name} returned no MCP image")
            bad = await client.call_tool("click", {"x": -1, "y": 0}, raise_on_error=False)
            if not bad.is_error:
                raise AssertionError("Out-of-range click accepted")
            bad_batch = await client.call_tool("click_sequence", {"points": []}, raise_on_error=False)
            if not bad_batch.is_error:
                raise AssertionError("Empty click sequence accepted")
            await client.call_tool("screenshot", {})


class CodexGame(GuiAgent):
    @asynccontextmanager
    async def tools_for_trial(self, dispatch):
        server = create_server(dispatch)
        runner = Path(__file__).parent / "harness/scratch.cjs"
        with tempfile.TemporaryDirectory() as work:
            proc = await asyncio.create_subprocess_exec(
                "node", str(runner), cwd=work, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, limit=256 * 1024)
            lock = asyncio.Lock()

            @server.tool
            async def run_javascript(source: str):
                """Run your own JavaScript in an empty persistent trial VM. Return the last expression as text (use JSON.stringify for objects). Standard JS only. No filesystem, network, browser, or GUI access. Each evaluation has 5 seconds and does not consume a GUI call."""
                return await self.on_agent_loop(evaluate(source))

            async def evaluate(source):
                if len(source.encode("utf-8")) > 128000:
                    raise ValueError("Program exceeds 128 KB")
                async with lock:
                    proc.stdin.write((json.dumps(source) + "\n").encode())
                    await proc.stdin.drain()
                    line = await asyncio.wait_for(proc.stdout.readline(), timeout=10)
                    result = json.loads(line)
                    with (self.logs_dir / "programs.jsonl").open("a", encoding="utf-8") as log:
                        print(json.dumps({"source": source, **result}), file=log)
                    return result

            try:
                yield server
            finally:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()
                self.record_lifecycle("javascript_process_reaped")

    @staticmethod
    def name():
        return "codex-game"

    async def play(self, url, instruction, context):
        command = codex_command()
        model = self.model_name or "gpt-6.1-terra"
        effort = os.environ.get("GAME_REASONING_EFFORT", "low")
        if effort not in {"low", "medium", "high", "xhigh"}:
            raise ValueError("Invalid GAME_REASONING_EFFORT")
        (self.logs_dir / "prompt.txt").write_text(instruction, encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as profile:
            source_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
            auth = source_home / "auth.json"
            api_providers = {
                "deepseek-flash": ("deepseek", "https://api.deepseek.com", "DEEPSEEK_API_KEY"),
                "kimi-k3.1-pro": ("moonshot", "https://api.moonshot.cn/v1", "MOONSHOT_API_KEY"),
            }
            if auth.is_file() and model not in api_providers:
                shutil.copyfile(auth, Path(profile) / "auth.json")
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CODEX_", "DAYTONA_"))}
            env["CODEX_HOME"] = profile
            provider_args = []
            if model in api_providers:
                provider, endpoint, key_var = api_providers[model]
                if not env.get(key_var):
                    raise RuntimeError(f"{key_var} is required for {model}")
                provider_args = [
                    "-c", f'model_provider="{provider}"',
                    "-c", f'model_providers.{provider}.name="{provider}"',
                    "-c", f'model_providers.{provider}.base_url="{endpoint}"',
                    "-c", f'model_providers.{provider}.wire_api="responses"',
                    "-c", f'model_providers.{provider}.env_key="{key_var}"',
                ]
            args = [*command, "exec", "--json", "--ephemeral", "--ignore-user-config",
                    "--skip-git-repo-check", "--sandbox", "read-only", "-m", model,
                    "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "plugins",
                    "--disable", "computer_use", "--disable", "multi_agent",
                    "-c", "project_doc_max_bytes=0",
                    "-c", 'web_search="disabled"', "-c", f'model_reasoning_effort="{effort}"',
                    "-c", f'mcp_servers.game.url="{url}"', "-c", "mcp_servers.game.required=true",
                    "-c", 'mcp_servers.game.default_tools_approval_mode="approve"',
                    "-c", "mcp_servers.game.startup_timeout_sec=40", *provider_args, "-"]
            with (self.logs_dir / "codex.jsonl").open("wb") as out, (self.logs_dir / "codex-stderr.log").open("wb") as err:
                proc = await asyncio.create_subprocess_exec(*args, cwd=tmp, env=env, stdin=asyncio.subprocess.PIPE,
                                                           stdout=out, stderr=err)
                try:
                    await proc.communicate(instruction.encode("utf-8"))
                except asyncio.CancelledError:
                    self.record_lifecycle("codex_cancelled")
                    raise
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
                    self.record_lifecycle("codex_process_reaped")
            if proc.returncode:
                raise RuntimeError("Codex CLI failed; consult codex.jsonl and codex-stderr.log")
            context.metadata = {"harness": "Codex CLI", "model": model, "effort": effort}
