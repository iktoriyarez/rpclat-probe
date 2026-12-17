# rpclat-probe

Probe a list of JSON-RPC endpoints for latency and block freshness, then keep
every run in a local SQLite file so provider drift shows up in the data.

## Quick start

    python -m rpclat.cli endpoints.txt --samples 5

Sample output on a three-provider list:

    endpoint  ok   median  p95     block     lag
    rpc-a     yes  41.2ms  58.0ms  21884312  0
    rpc-b     yes  88.7ms  104.1ms 21884311  1
    rpc-c     no   -       -       -         -

Exit code is `0` when every endpoint answered, `1` when at least one failed,
and `2` for bad input such as an unreadable file or `--samples 0`.

## Endpoints file

One endpoint per line. `#` starts a comment, and an optional `label=` prefix
keeps the table short:

    # primary providers
    rpc-a=https://rpc-a.internal/rpc
    rpc-b=https://rpc-b.internal/rpc
    https://rpc-c.internal/rpc

## How it works

Each sample is one `eth_blockNumber` call over HTTP. The CLI records the
wall-clock round trip and reports the median plus a nearest-rank p95 across
the successful samples. The highest block number in the run is the reference
point, and `lag` is how many blocks each endpoint sits behind it.

## Options

| Flag | Default | Meaning |
| --- | --- | --- |
| `--samples` | `5` | calls per endpoint |
| `--timeout` | `4.0` | per-call timeout in seconds |
| `--db` | `rpclat.sqlite3` | SQLite file for stored runs |
| `--json` | off | print JSON instead of the table |
| `--no-store` | off | skip the database write |

## Stored data

Every run lands in the `runs` table with the timestamp, endpoint, sample
count, median, p95, block number and error text:

    sqlite3 rpclat.sqlite3 "select label, median_ms, block_number from runs order by id desc limit 10"

## Development

    python -m unittest discover -s tests -v

The package is standard library only: `argparse`, `pathlib`, `sqlite3`,
`json`, `urllib` and `unittest`. No network access is needed to run the tests.

## Limitations

Latency includes DNS, TLS and server queueing, so the numbers are useful for
spotting drift between providers rather than for absolute benchmarking. Runs
are sequential by design; probing endpoints in parallel would change the
timings the tool reports.
