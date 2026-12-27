"""Structured answers from Claude through the command line, on your Claude subscription.

Every answer is cached by its full question, so a rerun only pays for what is missing.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-6"
CACHE = Path("data/cache/llm")
WORKERS = int(os.environ.get("HISTORY_WORKERS", "32"))
SYSTEM = (
    "You are a careful world historian building a causal graph of events. An event is any "
    "datable change that altered many lives: wars, epidemics, famines, inventions, religions, "
    "laws, migrations, economic shocks, movements, ideas put into practice. Give every part of "
    "the world the same attention. Leave out what a historian would dispute. "
    "Answer only through the schema."
)
stats = {"calls": 0, "cached": 0, "failed": 0, "list_price_usd": 0.0}
_lock = threading.Lock()


def _binary() -> str:
    found = os.environ.get("CLAUDE_BIN") or shutil.which("claude")
    if found:
        return found
    bundled = Path.home().glob(
        ".vscode*/extensions/anthropic.claude-code-*/resources/native-binary/claude"
    )
    newest = max(bundled, key=lambda p: p.stat().st_mtime, default=None)
    if newest is None:
        raise RuntimeError("Claude CLI not found: install it, or set CLAUDE_BIN.")
    return str(newest)


def ask(
    prompt: str, schema: dict, *, model: str = HAIKU, effort: str | None = None, run: int = 0
) -> dict[str, Any]:
    """One structured answer. `run` separates repeated askings of the same question."""
    key = hashlib.sha256(
        json.dumps([SYSTEM, prompt, schema, model, effort, run], sort_keys=True).encode()
    ).hexdigest()[:24]
    cache = CACHE / f"{key}.json"
    if cache.exists():
        with _lock:
            stats["cached"] += 1
        return json.loads(cache.read_text())["answer"]
    cmd = [_binary(), "-p", "--model", model, "--system-prompt", SYSTEM, "--tools", ""]
    cmd += ["--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
    cmd += ["--output-format", "json", "--json-schema", json.dumps(schema)]
    if effort:
        cmd += ["--effort", effort]
    error = ""
    for attempt in range(3):
        try:
            done = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=240,
                cwd=tempfile.gettempdir(),
            )
            reply = json.loads(done.stdout)
            answer = reply.get("structured_output")
            if answer is not None:
                with _lock:
                    stats["calls"] += 1
                    stats["list_price_usd"] += reply.get("total_cost_usd") or 0.0
                CACHE.mkdir(parents=True, exist_ok=True)
                cache.write_text(
                    json.dumps({"prompt": prompt, "answer": answer}, ensure_ascii=False)
                )
                return answer
            error = str(reply.get("result"))[:300]
        except (json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(error)


def ask_all(items: Iterable[Any], fn: Callable[[Any], Any], label: str) -> list[tuple[Any, Any]]:
    """fn over items in parallel. Failures are reported and left out, never hidden."""
    items = list(items)
    done: list[tuple[Any, Any]] = []
    if not items:
        return done
    start = time.time()
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(fn, item): item for item in items}
        for future in as_completed(futures):
            try:
                done.append((futures[future], future.result()))
            except RuntimeError as exc:
                with _lock:
                    stats["failed"] += 1
                print(f"  [{label}] failed: {exc}", file=sys.stderr, flush=True)
    print(f"  [{label}] {len(done)}/{len(items)} in {time.time() - start:.0f}s", flush=True)
    return done
