"""Run one structured scientist decision through the signed-in Codex CLI."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .decisions import decision_schema, parse_decision


class CodexDecision:
    model = "Codex CLI"
    configured = True

    def decide(self, prompt, context, properties):
        instructions = (
            f"{prompt}\nUse only the observations below. Return the decision directly.\n"
            f"{json.dumps(context, allow_nan=False)}"
        )
        with TemporaryDirectory(prefix="lab-codex-") as directory:
            workdir = Path(directory)
            schema = workdir / "schema.json"
            answer = workdir / "answer.json"
            schema.write_text(json.dumps(decision_schema(properties)), encoding="utf-8")
            args = [
                "codex", "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
                "--sandbox", "read-only", "--disable", "shell_tool",
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                "--output-schema", str(schema), "--output-last-message", str(answer), "-",
            ]
            try:
                result = subprocess.run(
                    args, cwd=workdir, input=instructions, text=True,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
                )
            except FileNotFoundError as error:
                raise ValueError("Codex CLI was not found on PATH.") from error
            except subprocess.TimeoutExpired as error:
                raise ValueError("Codex did not return a decision within 60 seconds.") from error
            if result.returncode:
                raise ValueError(f"Codex exited with code {result.returncode}. Check Codex CLI access and login status.")
            try:
                return parse_decision(answer.read_text(encoding="utf-8"), properties)
            except (OSError, ValueError) as error:
                raise ValueError("Codex did not return a valid experiment decision.") from error
