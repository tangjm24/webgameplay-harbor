"""Independent Claude Code and Kimi Code clients for the existing Harbor GUI server."""
import asyncio
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from contextlib import AsyncExitStack

from game_agent import CodexGame
from messages_bridge import messages_bridge


def cli_command(name, npm_entry):
    binary = shutil.which(name)
    if not binary:
        raise RuntimeError(f"{name} is not installed")
    if Path(binary).suffix.lower() not in {".bat", ".cmd", ".ps1"}:
        return [binary]
    entry = Path(binary).parent / "node_modules" / npm_entry
    return [str(entry)] if entry.suffix == ".exe" else ["node", str(entry)]


class MatrixAgent(CodexGame):
    async def play(self, url, instruction, context):
        model = self.model_name
        sources = {
            "kimi-k3.1-pro": ("MOONSHOT_API_KEY", "https://api.moonshot.cn"),
            "deepseek-flash": ("DEEPSEEK_API_KEY", "https://api.deepseek.com"),
            "gpt-6-astra": ("OPENAI_API_KEY", "https://api.openai.com"),
            "gpt-6-sol": ("OPENAI_API_KEY", "https://api.openai.com"),
        }
        key_name, endpoint = sources[model]
        mirror_responses = model.startswith("gpt-") and bool(os.environ.get("SORUX_API_KEY"))
        if mirror_responses:
            key_name = "SORUX_API_KEY"
        token = os.environ.get(key_name)
        if not token:
            raise RuntimeError(f"Missing {key_name}")
        env = {k: v for k,v in os.environ.items() if not k.startswith(
            ("CLAUDE", "CODEX", "ANTHROPIC", "KIMI", "MOONSHOT", "DEEPSEEK", "OPENAI", "SORUX", "MODAL_TOKEN", "DAYTONA_"))}
        (self.logs_dir/"prompt.txt").write_text(instruction, encoding="utf-8")
        async with AsyncExitStack() as cleanup:
            work = cleanup.enter_context(tempfile.TemporaryDirectory())
            profile = cleanup.enter_context(tempfile.TemporaryDirectory())
            home = Path(profile)
            config = {"mcpServers":{"game":{"type":"http","url":url}}}
            if self.name() == "dsh-game":
                entry = Path(os.environ["DSH_CLI_ENTRY"]).resolve(strict=True)
                base = entry.parents[2] / "dsh-base" / "cordis.patch.yml"
                ids = re.findall(r"^\s*- id: ([\w-]+)\s*$", base.read_text(encoding="utf-8"), re.M)
                if not ids:
                    raise RuntimeError("Cannot inspect the installed DSH base profile")
                disabled = [i for i in ids if (i.startswith("tool-") and not i.startswith(("tool-registry", "tool-executor")))
                            or i in {"agent-instructions", "skill-filesystem", "web-search-deepseek", "web-fetch-http"}]
                overlay = [{"id": i, "disabled": True} for i in disabled]
                overlay.append({"id": "agent-default-model", "config": {
                    "provider": "deepseek-official", "model": model}})
                overlay.append({"insert": [{"id": "game-mcp", "name": "@deepseek-ai/dsh-mcp-client",
                    "config": {"serverName": "game", "transport": "streamable-http", "url": url}}]})
                patch = home / "game.yml"
                patch.write_text(json.dumps(overlay), encoding="utf-8")
                env.update(DSH_HOME=profile, DEEPSEEK_API_KEY=token)
                cmd = ["node", str(entry), "headless", "--patch", str(patch), "--json", "-"]
                prompt = instruction.encode()
            elif self.name() == "claude-game":
                if mirror_responses:
                    base_url, token = await cleanup.enter_async_context(
                        messages_bridge(model, token, self.logs_dir/"bridge.jsonl"))
                elif model.startswith("gpt-"):
                    raise ValueError("An Anthropic-compatible GPT endpoint is required for Claude Code")
                else:
                    base_url = endpoint+"/anthropic"
                env.update(CLAUDE_CONFIG_DIR=profile, ANTHROPIC_BASE_URL=base_url,
                           ANTHROPIC_API_KEY=token, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
                mcp = home/"mcp.json"
                mcp.write_text(json.dumps(config))
                cmd = [*cli_command("claude", "@anthropic-ai/claude-code/bin/claude.exe"),
                       "-p", "--bare", "--model", model, "--output-format", "stream-json","--verbose",
                       "--no-session-persistence","--setting-sources","","--strict-mcp-config",
                       "--mcp-config",str(mcp),"--permission-mode","dontAsk","--tools","",
                       "--allowedTools","mcp__game__*"]
                prompt = instruction.encode()
            else:
                protocol = "openai" if model.startswith("gpt-") else "anthropic"
                base_url = endpoint+("/anthropic" if protocol=="anthropic" else "/v1")
                if mirror_responses:
                    protocol, base_url = "openai_responses", "https://app.soruxgpt.com/api/codex"
                env.update(KIMI_CODE_HOME=profile,KIMI_DISABLE_TELEMETRY="1",KIMI_MODEL_NAME=model,
                           KIMI_MODEL_API_KEY=token,KIMI_MODEL_CAPABILITIES="image_in,thinking",
                           KIMI_MODEL_PROVIDER_TYPE=protocol,
                           KIMI_MODEL_BASE_URL=base_url,
                           KIMI_MODEL_THINKING_EFFORT="high")
                config["mcpServers"]["game"]={"url":url,"transport":"http","deferred":False}
                (home/"mcp.json").write_text(json.dumps(config))
                (home/"config.toml").write_text(
                    '[[permission.rules]]\ndecision = "allow"\npattern = "mcp__game__*"\n')
                agent=home/"game.md"
                agent.write_text("---\nname: game\ndescription: Independent GUI player\ntools: ['mcp__game__*']\nsubagents: []\n---\nFollow the user's task using the supplied tools.\n")
                skills=home/"empty-skills"
                skills.mkdir()
                cmd=[*cli_command("kimi","@moonshot-ai/kimi-code/dist/main.mjs"),
                     "--agent-file",str(agent),"--skills-dir",str(skills),"--output-format","stream-json","-p",instruction]
                prompt=None
            with (self.logs_dir/"harness.jsonl").open("wb") as out,(self.logs_dir/"harness-stderr.log").open("wb") as err:
                proc=await asyncio.create_subprocess_exec(*cmd,cwd=work,env=env,stdin=asyncio.subprocess.PIPE,
                                                          stdout=out,stderr=err)
                try:
                    await proc.communicate(prompt)
                finally:
                    if proc.returncode is None:
                        proc.kill()
                    await proc.wait()
            if proc.returncode:
                raise RuntimeError(f"{self.name()} exited {proc.returncode}; consult harness logs")
            context.metadata={"harness":self.name(),"model":model}


class ClaudeGame(MatrixAgent):
    @staticmethod
    def name():
        return "claude-game"


class KimiGame(MatrixAgent):
    @staticmethod
    def name():
        return "kimi-game"


class DeepSeekGame(MatrixAgent):
    @staticmethod
    def name():
        return "dsh-game"
