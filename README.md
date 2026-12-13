# rpclat-probe

Probe JSON-RPC endpoints for latency and block freshness, then keep each run
in a local SQLite file.

    python -m rpclat.cli endpoints.txt --samples 5
