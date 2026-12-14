"""Endpoint parsing and JSON-RPC latency sampling."""

from __future__ import annotations

import json
import statistics
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

BLOCK_METHOD = "eth_blockNumber"


class ProbeError(RuntimeError):
    """Raised when an endpoint cannot be reached or answers with an error."""


@dataclass(frozen=True)
class Endpoint:
    """A single JSON-RPC HTTP endpoint from the endpoints file."""

    url: str
    label: str


@dataclass
class ProbeResult:
    """Latency samples and block height for one endpoint."""

    endpoint: Endpoint
    ok: bool
    latencies_ms: list[float] = field(default_factory=list)
    block_number: int | None = None
    error: str | None = None

    @property
    def median_ms(self) -> float | None:
        if not self.latencies_ms:
            return None
        return round(statistics.median(self.latencies_ms), 2)

    @property
    def p95_ms(self) -> float | None:
        if not self.latencies_ms:
            return None
        ordered = sorted(self.latencies_ms)
        index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
        return round(ordered[index], 2)


def parse_endpoints(text: str) -> list[Endpoint]:
    """Turn file contents into endpoints, skipping blanks and comments."""
    endpoints: list[Endpoint] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" in line:
            label, url = (part.strip() for part in line.split("=", 1))
        else:
            label, url = "", line
        if not url.startswith(("http://", "https://")):
            raise ProbeError(f"endpoint is not an http url: {url}")
        if url in seen:
            continue
        seen.add(url)
        endpoints.append(Endpoint(url=url, label=label or url))
    return endpoints


def load_endpoints(path: Path) -> list[Endpoint]:
    """Read an endpoints file from disk."""
    return parse_endpoints(Path(path).read_text(encoding="utf-8"))


def _post(url: str, payload: dict, timeout: float) -> tuple[dict, float]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except (urllib.error.URLError, OSError) as exc:
        raise ProbeError(str(exc)) from exc
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProbeError(f"invalid json: {exc}") from exc
    if not isinstance(decoded, dict):
        raise ProbeError("json-rpc response is not an object")
    if decoded.get("error"):
        raise ProbeError(str(decoded["error"]))
    return decoded, elapsed_ms


def _block_number(value) -> int:
    try:
        return int(value, 16)
    except (TypeError, ValueError) as exc:
        raise ProbeError("block number is not hex") from exc


def probe_endpoint(endpoint: Endpoint, samples: int = 5, timeout: float = 4.0) -> ProbeResult:
    """Send block-number calls and keep the successful round trips."""
    result = ProbeResult(endpoint=endpoint, ok=False)
    payload = {"jsonrpc": "2.0", "id": 1, "method": BLOCK_METHOD, "params": []}
    for _ in range(max(1, samples)):
        try:
            decoded, elapsed_ms = _post(endpoint.url, payload, timeout)
            result.block_number = _block_number(decoded.get("result"))
        except ProbeError as exc:
            result.error = str(exc)
            continue
        result.latencies_ms.append(elapsed_ms)
    result.ok = bool(result.latencies_ms)
    if result.ok:
        result.error = None
    return result


def freshness(results: list[ProbeResult]) -> dict[str, int]:
    """Blocks behind the highest observed height, keyed by endpoint label."""
    heights = [item.block_number for item in results if item.block_number is not None]
    if not heights:
        return {}
    best = max(heights)
    return {
        item.endpoint.label: best - item.block_number
        for item in results
        if item.block_number is not None
    }
