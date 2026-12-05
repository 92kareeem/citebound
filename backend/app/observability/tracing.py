"""Per-request trace: what every node did, what it cost, how long it took.

Role in architecture: nodes only ever call record_step() and add_cost(); the
persistence (an append-only file, below) can change without touching any
node. The stored shape is TraceRecord in schemas.py, and it is
what the trace inspector, the telemetry aggregation and the eval harness all
read, so a field added here reaches all three.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TraceRecorder:
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str = "local"
    tenant_id: str = ""
    query_redacted: str = ""
    model_path: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    critic_scores: list[dict[str, float]] = field(default_factory=list)
    repair_count: int = 0
    est_cost_usd: float = 0.0
    provider: str = ""
    cache_hit: bool = False
    _t0: float = field(default_factory=time.monotonic)

    def record_step(
        self, name: str, duration_ms: int, tokens_in: int = 0, tokens_out: int = 0, **meta: object
    ) -> None:
        self.steps.append(
            {
                "name": name,
                "started_ms": int((time.monotonic() - self._t0) * 1000) - duration_ms,
                "duration_ms": duration_ms,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "meta": {k: str(v) for k, v in meta.items()},
            }
        )

    def add_cost(self, usd: float, provider: str) -> None:
        self.est_cost_usd = round(self.est_cost_usd + usd, 8)
        self.provider = provider

    def total_tokens(self) -> int:
        return sum(s["tokens_in"] + s["tokens_out"] for s in self.steps)

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self._t0) * 1000)

    def to_dict(self, final_status: str) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "user_id": self.user_id,
            "tenant_id": self.tenant_id,
            "query_redacted": self.query_redacted,
            "model_path": self.model_path,
            "provider": self.provider,
            "steps": self.steps,
            "critic_scores": self.critic_scores,
            "repair_count": self.repair_count,
            "final_status": final_status,
            "total_tokens": self.total_tokens(),
            "est_cost_usd": self.est_cost_usd,
            "cache_hit": self.cache_hit,
            "latency_ms": self.elapsed_ms(),
        }

    def dump(self, final_status: str) -> str:
        return json.dumps(self.to_dict(final_status), indent=2)


# ------------------------------------------------------------ trace store
# One append at request end (never partial mid-request writes), to an
# append-only traces.jsonl beside the registry, mirrored in a bounded
# in-memory map so reads never touch the disk after the first.
#
# The file is bounded too: once it holds _COMPACT_AT lines it is rewritten
# with only the traces still kept in memory. Appends stay O(1) and the
# rewrite happens once per _COMPACT_AT - _LOCAL_MAX requests.

_local_traces: dict[str, dict[str, Any]] = {}
_LOCAL_MAX = 5_000  # bounded: a long-running compose instance must not grow forever
_COMPACT_AT = 2 * _LOCAL_MAX
_LOCAL_FILE = "traces.jsonl"
_loaded_from: str | None = None
_file_lines = 0  # lines in the current file, so compaction needs no re-read
_local_lock = threading.Lock()


def _local_path() -> Path:
    from app.config import get_settings

    return Path(get_settings().index_dir) / _LOCAL_FILE


def _ensure_loaded() -> None:
    """Load the append-only trace log for the current INDEX_DIR, once.

    Reloaded when INDEX_DIR changes, which is what keeps tests isolated. A
    torn last line after a crash is skipped rather than failing the load.
    """
    global _loaded_from, _file_lines
    path = _local_path()
    if _loaded_from == str(path):
        return
    _local_traces.clear()
    _file_lines = 0
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                _file_lines += 1
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                _local_traces[row["trace_id"]] = row
        while len(_local_traces) > _LOCAL_MAX:
            _local_traces.pop(next(iter(_local_traces)))
    _loaded_from = str(path)


def _compact(path: Path) -> None:
    """Rewrite the log with only the kept traces. Written to a temp file and
    swapped in with os.replace, so a crash leaves the old log or the new one,
    never a truncated file. Caller holds _local_lock."""
    global _file_lines
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for row in _local_traces.values():
            f.write(json.dumps(row, default=str) + "\n")
    os.replace(tmp, path)
    _file_lines = len(_local_traces)


def put_trace(record: dict[str, Any]) -> None:
    global _file_lines
    created = record.get("created_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    record = {**record, "created_at": created}
    with _local_lock:
        _ensure_loaded()
        _local_traces[record["trace_id"]] = record
        while len(_local_traces) > _LOCAL_MAX:
            _local_traces.pop(next(iter(_local_traces)))
        path = _local_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
        _file_lines += 1
        if _file_lines >= _COMPACT_AT:
            _compact(path)


def get_trace(trace_id: str) -> dict[str, Any] | None:
    with _local_lock:
        _ensure_loaded()
        return _local_traces.get(trace_id)


def list_traces(limit: int = 20, *, user_id: str | None = None) -> list[dict[str, Any]]:
    """Most recent traces, newest first, optionally for one user."""
    with _local_lock:
        _ensure_loaded()
        rows = list(_local_traces.values())
    if user_id is not None:
        rows = [r for r in rows if r.get("user_id") == user_id]
    return rows[-limit:][::-1]


def reset_local() -> None:
    """Test helper."""
    global _loaded_from
    with _local_lock:
        _local_traces.clear()
        _loaded_from = None
