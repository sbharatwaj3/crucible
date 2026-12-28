"""GPT through the Codex CLI. Flags: docs/cli-flags-verified.md."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from crucible.contracts import AgentId, AgentVisualState, WorkspaceTurnResult

from .base import CliProvider, ProcessResult, Turn, scratch_home

# In its sandbox on Windows a program may start another one but not read what that prints (EPERM). `node --test` does
# exactly that for every file unless it is told to stay in one process.
_BLOCKED = """

On this computer a program you run cannot read the output of another program that it starts: that ends in EPERM. The test command above allows for it. If anything else, such as a build, fails with EPERM, it is this limit and no fault of the project; leave it and say so at the end."""


class CodexTurn(Turn):
    last_error: str | None = None

    def feed(self, obj: dict) -> None:
        item = obj.get("item", {})
        match obj.get("type"), item.get("type"):
            case "item.started", "web_search":
                self.state(AgentVisualState.SEARCHING_WEB)  # the query is still empty here
            case "item.completed", "web_search":
                action = item.get("action") or {}
                if action.get("url"):
                    self.search("fetch", action["url"])
                elif query := item.get("query") or action.get("query"):
                    self.search("search", query)
            case "item.completed", ("agent_message" | "reasoning"):
                self.new_block()
                self.say(item.get("text", ""))
                self.flush()
            case "item.completed", "file_change":
                for change in item.get("changes", []):
                    self.tool("edit", change["path"], item.get("status") != "failed")
            case "item.started", "command_execution":
                self.tool("run", item["command"])
            case "item.completed", "command_execution":
                self.tool("run", item["command"], item.get("exit_code") == 0)
            case "turn.completed", _:
                self.ended = True
                used = obj.get("usage") or {}
                again = used.get("cached_input_tokens", 0)  # counted as input too
                self.usage = used.get("input_tokens", 0) - again, again, used.get("output_tokens", 0)
            case "turn.failed", _:
                self.error = str((obj.get("error") or {}).get("message") or self.last_error or "the turn failed")
            case "error", _:
                self.last_error = obj.get("message")  # may be a retry notice; only fatal if the run is

    def complaint(self) -> str | None:
        return self.error or self.last_error

    def raw_answer(self, proc: ProcessResult, files: Path) -> Any:
        out = files / "answer.json"
        if proc.returncode == 0 and out.is_file():
            return out.read_text(encoding="utf-8", errors="replace").strip()
        self.error = self.last_error
        return None


class GptProvider(CliProvider):
    agent_id = AgentId.GPT
    binary = "codex"
    install = "npm install -g @openai/codex"
    login = "codex login"
    model_env = "CRUCIBLE_GPT_MODEL"
    turn_class = CodexTurn
    scratch: Path | None = None  # its temp folder during a turn with write access; the system's own is closed to it

    async def invoke_workspace(self, *, prompt: str, **how: Any) -> WorkspaceTurnResult:
        if os.name == "nt":
            prompt = prompt.replace("node --test ", "node --test --test-isolation=none ") + _BLOCKED
        self.scratch = scratch_home() / f"gpt-{uuid.uuid4().hex[:12]}"
        self.scratch.mkdir(parents=True)
        try:
            return await super().invoke_workspace(prompt=prompt, **how)
        finally:
            shutil.rmtree(self.scratch, ignore_errors=True)
            self.scratch = None

    def build_command(self, files: Path, schema: dict, *, web_research: bool, effort: str) -> list[str]:
        schema_file = files / "schema.json"
        schema_file.write_text(json.dumps(schema), encoding="utf-8")
        level = {"standard": "medium", "max": "xhigh"}.get(effort, effort)
        return [
            "exec", "-", "--json", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral",
            "--ignore-user-config",
            "--disable", "apps", "--disable", "plugins", "--disable", "shell_tool",
            "-c", f'web_search="{"live" if web_research else "disabled"}"',
            "-c", f'model_reasoning_effort="{level}"',
            *(["-m", self.model] if self.model else []),
            "--output-schema", str(schema_file), "-o", str(files / "answer.json"),
        ]

    def build_workspace_command(
        self, files: Path, *, cwd: str, commands: Sequence[list[str]], max_turns: int, effort: str
    ) -> list[str]:
        level = {"standard": "medium", "max": "xhigh"}.get(effort, effort)
        # Without its own sandbox setting, `workspace-write` is silently read-only on Windows.
        sandbox = ["-c", 'windows.sandbox="unelevated"'] if os.name == "nt" else []
        return [
            "exec", "-", "--json", "--skip-git-repo-check", "-C", cwd, "--sandbox", "workspace-write", "--ephemeral",
            "--ignore-user-config", "--disable", "apps", "--disable", "plugins", "-c", 'web_search="disabled"',
            *sandbox,
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
            *self._own_temp(),
            "-c", f'model_reasoning_effort="{level}"',
            *(["-m", self.model] if self.model else []),
            "-o", str(files / "answer.json"),
        ]

    def _own_temp(self) -> list[str]:
        if not self.scratch:
            return []
        place = json.dumps(self.scratch.as_posix())
        names = ", ".join(f"{name}={place}" for name in ("TEMP", "TMP", "TMPDIR"))
        return ["-c", f"sandbox_workspace_write.writable_roots=[{place}]", "-c", f"shell_environment_policy.set={{{names}}}"]
