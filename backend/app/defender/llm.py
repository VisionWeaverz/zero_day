"""Small Ollama JSON client for the defender's two LLM jobs (investigator, rule tuner).

Kept deliberately cheap for a laptop CPU: short prompts, structured output, a hard cap on output
tokens, streamed so a stall is noticed, and a wall-clock timeout per call. Every caller has a
heuristic fallback, so a slow or missing Ollama never stops a round.

Settings (env):
  DEFENDER_LLM            auto (default: use Ollama if it answers, else heuristic) | ollama | off
  DEFENDER_OLLAMA_URL     default $OLLAMA_URL or http://localhost:11434
  DEFENDER_MODEL          default $OLLAMA_MODEL or granite4
  DEFENDER_LLM_TIMEOUT    seconds one call may take in total (default 60)
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger("zeroleak.defender")

ERRORS = (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, json.JSONDecodeError)


class DefenderLLM:
    def __init__(self, mode: str | None = None, url: str | None = None, model: str | None = None,
                 timeout: float | None = None):
        self.mode = (mode or os.getenv("DEFENDER_LLM", "auto")).lower()
        self.url = (url or os.getenv("DEFENDER_OLLAMA_URL") or os.getenv("OLLAMA_URL")
                    or "http://localhost:11434").rstrip("/")
        self.model = model or os.getenv("DEFENDER_MODEL") or os.getenv("OLLAMA_MODEL") or "granite4"
        self.timeout = float(timeout or os.getenv("DEFENDER_LLM_TIMEOUT", "60"))
        self.available = False
        self.calls = 0
        self.failures = 0
        self.seconds = 0.0

    def check(self) -> bool:
        """Is the model reachable? Called once per run; 'off' never calls the network."""
        if self.mode == "off":
            self.available = False
            return False
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=3) as r:
                names = [m["name"] for m in json.load(r).get("models", [])]
            self.available = any(n == self.model or n.split(":")[0] == self.model for n in names)
            if not self.available:
                log.warning("defender LLM: model %s not pulled on %s; using heuristics", self.model, self.url)
        except ERRORS as exc:
            self.available = False
            log.warning("defender LLM: Ollama not reachable at %s (%s); using heuristics", self.url, exc)
        if self.mode == "ollama" and not self.available:
            log.warning("DEFENDER_LLM=ollama but the model is not available; rounds continue on heuristics")
        return self.available

    @property
    def label(self) -> str:
        return f"ollama:{self.model}" if self.available else "heuristic"

    def ask(self, system: str, user: str, schema: dict[str, Any], max_tokens: int, seed: int = 0) -> dict:
        """One structured call. Raises on any failure; callers fall back to their heuristic."""
        if not self.available:
            raise ValueError("defender LLM not available")
        body = {"model": self.model, "stream": True, "format": schema, "keep_alive": "30m",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": 0.1, "seed": seed, "num_predict": max_tokens, "num_ctx": 4096}}
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.monotonic()
        self.calls += 1
        parts: list[str] = []
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                for line in r:
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise ValueError(f"Ollama error: {chunk['error']}")
                    parts.append(chunk.get("message", {}).get("content", ""))
                    if chunk.get("done"):
                        break
                    if time.monotonic() - t0 > self.timeout:
                        raise TimeoutError(f"defender LLM call took longer than {self.timeout:.0f}s")
            out = json.loads("".join(parts))
            if not isinstance(out, dict):
                raise ValueError("LLM answer is not an object")
            return out
        except ERRORS:
            self.failures += 1
            if self.failures >= 3:  # stop waiting on a broken model for the rest of the run
                log.warning("defender LLM failed 3 times; heuristics for the rest of this run")
                self.available = False
            raise
        finally:
            self.seconds += time.monotonic() - t0
            log.info("defender LLM call %d: %.0fs", self.calls, time.monotonic() - t0)
