"""Command line entry point for the JSON-RPC latency probe."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .probe import ProbeError, freshness, load_endpoints, probe_endpoint
from .store import connect, record_run

DEFAULT_DB = Path("rpclat.sqlite3")
HEADER = ("endpoint", "ok", "median", "p95", "block", "lag")


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the rpclat command."""
    parser = argparse.ArgumentParser(
        prog="rpclat",
        description="Measure JSON-RPC latency and block freshness across endpoints.",
    )
    parser.add_argument("endpoints", type=Path, help="file with one endpoint per line")
    parser.add_argument("--samples", type=int, default=5, help="calls per endpoint (default: 5)")
    parser.add_argument("--timeout", type=float, default=4.0, help="per-call timeout in seconds")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="sqlite file for stored runs")
    parser.add_argument("--json", action="store_true", help="print machine readable output")
    parser.add_argument("--no-store", action="store_true", help="skip the sqlite write")
    return parser


def _cell(value, suffix: str = "") -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.1f}{suffix}"
    return f"{value}{suffix}"


def render_table(results, lags) -> str:
    """Render the aligned table printed by default."""
    rows = [HEADER]
    for result in results:
        rows.append(
            (
                result.endpoint.label,
                "yes" if result.ok else "no",
                _cell(result.median_ms, "ms"),
                _cell(result.p95_ms, "ms"),
                _cell(result.block_number),
                _cell(lags.get(result.endpoint.label)),
            )
        )
    widths = [max(len(row[index]) for row in rows) for index in range(len(HEADER))]
    return "\n".join(
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in rows
    )


def render_json(results, lags) -> str:
    """Render the payload printed with --json."""
    payload = [
        {
            "label": result.endpoint.label,
            "url": result.endpoint.url,
            "ok": result.ok,
            "samples": len(result.latencies_ms),
            "median_ms": result.median_ms,
            "p95_ms": result.p95_ms,
            "block_number": result.block_number,
            "lag": lags.get(result.endpoint.label),
            "error": result.error,
        }
        for result in results
    ]
    return json.dumps(payload, indent=2)


def main(argv=None) -> int:
    """Run the probe and return a shell exit code."""
    args = build_parser().parse_args(argv)
    if args.samples < 1:
        print("samples must be at least 1", file=sys.stderr)
        return 2
    try:
        endpoints = load_endpoints(args.endpoints)
    except (OSError, ProbeError) as exc:
        print(f"cannot read endpoints: {exc}", file=sys.stderr)
        return 2
    if not endpoints:
        print("no endpoints found", file=sys.stderr)
        return 2
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = [
        probe_endpoint(endpoint, samples=args.samples, timeout=args.timeout)
        for endpoint in endpoints
    ]
    lags = freshness(results)
    if not args.no_store:
        connection = connect(args.db)
        try:
            for result in results:
                record_run(connection, started_at, result)
        finally:
            connection.close()
    print(render_json(results, lags) if args.json else render_table(results, lags))
    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
