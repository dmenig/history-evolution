"""Structured answers from Claude through the command line, on your Claude subscription.

Every answer is cached by its full question, so a rerun only pays for what is missing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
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

MODEL = "claude-sonnet-5-6"
WEB = "WebSearch,WebFetch"
CACHE = Path("data/cache/llm")
WORKERS = int(os.environ.get("HISTORY_WORKERS", "32"))
SYSTEM = (
    "You are a careful world historian building a causal graph of events. An event is any "
    "datable change that altered many lives: wars, epidemics, famines, inventions, religions, "
    "laws, elections, migrations, economic shocks, movements, and also ideas, books that changed how people "
    "thought or ruled, the birth of social and economic systems, "
    "and slow changes in how people live. Give every part of "
    "the world the same attention. Say nothing that serious historians would reject. "
    "Answer only through the schema."
)
# The week's subscription limit is shared with everything else you do with Claude: past this part
# of it, a run stops. Run it again later and it goes on from the saved answers.
STOP_AT = float(os.environ.get("HISTORY_STOP_AT", "0.8"))
CHECK_EVERY = 180
_checked = {"at": 0.0}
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


class LimitReached(SystemExit):
    pass


# With HISTORY_WAIT=1 a run does not stop at the limit. It waits until the limit resets or until you
# log in with another account (`claude`, then /login), and goes on by itself.
WAIT = os.environ.get("HISTORY_WAIT") == "1"
WAIT_EVERY = 60
_gate = threading.Lock()
# Answers that say nothing about the question: the account is out of use, or being switched.
_NOT_NOW = re.compile(
    r"limit|log ?in|logged out|authenticat|unauthori[sz]ed|oauth|credential|token.*expired|\b(401|403|429|529)\b|overloaded",
    re.I,
)


WINDOWS = ("seven_day", "five_hour")


def used_so_far() -> float | None:
    """The part already used of the subscription limit closest to full, of the week's and the
    five-hour one. None when no account answers, or when it does not say how much is used."""
    cmd = [_binary(), "-p", "--model", MODEL, "--tools", "", "--setting-sources", ""]
    cmd += ["--strict-mcp-config", "--no-session-persistence", "--verbose"]
    cmd += ["--output-format", "stream-json", "Say ok"]
    try:
        done = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120, cwd=tempfile.gettempdir()
        )
    except subprocess.TimeoutExpired:
        return None
    used, answered = None, False
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        info = event.get("rate_limit_info")
        if isinstance(info, dict):
            windows = info.get("unifiedWindows") or {}
            parts = [(windows.get(name) or {}).get("utilization") for name in WINDOWS]
            if info.get("isUsingOverage"):
                parts.append(1.0)  # past the subscription, answers cost real money
            used = max((p for p in [used, *parts] if p is not None), default=None)
        elif event.get("type") == "result":
            answered = not event.get("is_error")
    return used if answered else None


def _stay_within_limit() -> None:
    with _gate:  # one worker looks, the others wait here with it
        if time.time() - _checked["at"] <= CHECK_EVERY:
            return
        while True:
            used = used_so_far()
            if used is not None and used < STOP_AT:
                break
            state = "no account says how much is left" if used is None else f"{used:.0%} of the limit used"
            if not WAIT:
                raise LimitReached(f"Stopped: {state}. Run again later.")
            print(f"  [waiting] {state}, for a reset or another account", flush=True)
            time.sleep(WAIT_EVERY)
        _checked["at"] = time.time()
        print(f"  (limit: {used:.0%} used)", flush=True)


def ask(
    prompt: str,
    schema: dict,
    *,
    model: str = MODEL,
    effort: str | None = None,
    run: int = 0,
    web: bool = False,
) -> dict[str, Any]:
    """One structured answer. `run` separates repeated askings of the same question.

    With `web` the model can search and read pages. It never gets files or a shell: a page could
    hold instructions meant for it.
    """
    question = [SYSTEM, prompt, schema, model, effort, run] + (["web"] if web else [])
    key = hashlib.sha256(json.dumps(question, sort_keys=True).encode()).hexdigest()[:24]
    cache = CACHE / f"{key}.json"
    if cache.exists():
        with _lock:
            stats["cached"] += 1
        return json.loads(cache.read_text())["answer"]
    cmd = [_binary(), "-p", "--model", model, "--system-prompt", SYSTEM]
    cmd += ["--tools", WEB, "--allowedTools", WEB] if web else ["--tools", ""]
    cmd += ["--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
    cmd += ["--output-format", "json", "--json-schema", json.dumps(schema)]
    if effort:
        cmd += ["--effort", effort]
    error, attempt = "", 0
    while attempt < 3:
        _stay_within_limit()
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
            if WAIT and reply.get("is_error") and _NOT_NOW.search(error):
                time.sleep(20)
                _checked["at"] = 0.0
                continue
        except (json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
        attempt += 1
        time.sleep(3 * attempt)
    raise RuntimeError(error)


def ask_all(items: Iterable[Any], fn: Callable[[Any], Any], label: str) -> list[tuple[Any, Any]]:
    """fn over items in parallel. Failures are reported and left out, never hidden."""
    items = list(items)
    done: dict[int, Any] = {}
    if not items:
        return []
    start = time.time()
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(fn, item): i for i, item in enumerate(items)}
        for future in as_completed(futures):
            try:
                done[futures[future]] = future.result()
            except RuntimeError as exc:
                with _lock:
                    stats["failed"] += 1
                print(f"  [{label}] failed: {exc}", file=sys.stderr, flush=True)
    print(f"  [{label}] {len(done)}/{len(items)} in {time.time() - start:.0f}s", flush=True)
    # In the order asked, not answered, so that a rerun builds the same next questions.
    return [(items[i], done[i]) for i in sorted(done)]
