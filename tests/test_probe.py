import tempfile
import unittest
from pathlib import Path

from rpclat import probe, store


class ParseEndpointsTest(unittest.TestCase):
    def test_skips_blanks_and_comments(self):
        text = "\n# provider list\nhttps://rpc-a.test/rpc\n\n"
        endpoints = probe.parse_endpoints(text)
        self.assertEqual([item.url for item in endpoints], ["https://rpc-a.test/rpc"])

    def test_reads_label_prefix(self):
        endpoints = probe.parse_endpoints("primary=https://rpc-a.test/rpc")
        self.assertEqual(endpoints[0].label, "primary")

    def test_deduplicates_urls(self):
        text = "https://rpc-a.test/rpc\nhttps://rpc-a.test/rpc\n"
        self.assertEqual(len(probe.parse_endpoints(text)), 1)

    def test_rejects_non_http_url(self):
        with self.assertRaises(probe.ProbeError):
            probe.parse_endpoints("ftp://rpc-a.test/rpc")


class ProbeEndpointTest(unittest.TestCase):
    def setUp(self):
        self.endpoint = probe.Endpoint(url="https://rpc-a.test/rpc", label="a")
        self.original = probe._post

    def tearDown(self):
        probe._post = self.original

    def test_collects_latencies_and_block(self):
        probe._post = lambda url, payload, timeout: ({"result": "0x10"}, 12.0)
        result = probe.probe_endpoint(self.endpoint, samples=3)
        self.assertTrue(result.ok)
        self.assertEqual(result.block_number, 16)
        self.assertEqual(len(result.latencies_ms), 3)
        self.assertEqual(result.median_ms, 12.0)

    def test_failed_calls_keep_the_error(self):
        def boom(url, payload, timeout):
            raise probe.ProbeError("connection refused")

        probe._post = boom
        result = probe.probe_endpoint(self.endpoint, samples=2)
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "connection refused")
        self.assertIsNone(result.median_ms)


class FreshnessTest(unittest.TestCase):
    def make(self, label, block):
        endpoint = probe.Endpoint(url="https://" + label + ".test/rpc", label=label)
        return probe.ProbeResult(endpoint=endpoint, ok=True, latencies_ms=[1.0], block_number=block)

    def test_lag_is_relative_to_best_block(self):
        results = [self.make("a", 100), self.make("b", 98)]
        self.assertEqual(probe.freshness(results), {"a": 0, "b": 2})

    def test_endpoints_without_blocks_are_skipped(self):
        failed = probe.ProbeResult(
            endpoint=probe.Endpoint(url="https://c.test/rpc", label="c"), ok=False
        )
        self.assertEqual(probe.freshness([self.make("a", 50), failed]), {"a": 0})


class StoreTest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "runs.sqlite3"
            connection = store.connect(path)
            try:
                endpoint = probe.Endpoint(url="https://rpc-a.test/rpc", label="a")
                result = probe.ProbeResult(
                    endpoint=endpoint, ok=True, latencies_ms=[4.0, 6.0], block_number=7
                )
                store.record_run(connection, "2024-05-01T00:00:00+00:00", result)
                rows = store.latest_by_label(connection)
            finally:
                connection.close()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["median_ms"], 5.0)
            self.assertEqual(rows[0]["block_number"], 7)

    def test_recent_runs_is_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = store.connect(Path(tmp) / "runs.sqlite3")
            try:
                endpoint = probe.Endpoint(url="https://rpc-a.test/rpc", label="a")
                for block in (1, 2):
                    result = probe.ProbeResult(
                        endpoint=endpoint, ok=True, latencies_ms=[1.0], block_number=block
                    )
                    store.record_run(connection, "2024-05-01T00:00:00+00:00", result)
                rows = store.recent_runs(connection)
            finally:
                connection.close()
            self.assertEqual([row["block_number"] for row in rows], [2, 1])
