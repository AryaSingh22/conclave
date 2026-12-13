"""Failure cases for the local epoch monitor, independent of a running chain."""

import base64
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import epoch_guard as guard


def status(node, height=10):
    return {
        "node_info": {"network": "dev", "id": node},
        "sync_info": {
            "latest_block_height": str(height),
            "catching_up": False,
            "latest_block_time": "2026-01-01T00:00:00.123456789Z",
        },
    }


def active():
    key = base64.b64encode(b"x" * 96).decode()
    return {
        "epoch": {
            "id": "2",
            "status": "EPOCH_STATUS_ACTIVE",
            "epoch_pub_key": key,
            "committee": [1, 2, 3, 4],
            "threshold": 3,
            "commits": [key, "Ag==", "Aw=="],
        }
    }


class EpochGuardTest(unittest.TestCase):
    def test_plaintext(self):
        with patch.object(guard, "get", return_value={"epoch": {"id": "0"}}) as read:
            self.assertEqual(guard.inspect_epoch(1, 10)["state"], "plaintext")
            read.assert_called_once()

    def test_successor(self):
        for phase, state in [
            ("FAILED", "degraded"),
            ("FORMING", "active"),
            (None, "active"),
        ]:
            nxt = (
                {"epoch": {"id": "3", "status": "EPOCH_STATUS_" + phase}}
                if phase
                else None
            )
            with patch.object(guard, "get", side_effect=[active(), nxt]) as read:
                self.assertEqual(guard.inspect_epoch(1, 10)["state"], state)
                read.assert_called_with(1, guard.EPOCH + "epochs/3", 10, optional=True)

    def test_invalid_current(self):
        for change in [
            {"status": "EPOCH_STATUS_FAILED"},
            {"epoch_pub_key": ""},
            {"threshold": 2},
            {"commits": ["AA=="] * 3},
            {"committee": []},
        ]:
            current = active()
            current["epoch"].update(change)
            with (
                patch.object(guard, "get", return_value=current),
                self.assertRaises(ValueError),
            ):
                guard.inspect_epoch(1, 10)

    def test_fresh_and_synced(self):
        now = 1767225600
        self.assertEqual(guard.block_height(status("a"), "dev", now, 30), 10)
        for chain, age, syncing in [
            ("other", 0, False),
            ("dev", 31, False),
            ("dev", -6, False),
            ("dev", 0, True),
        ]:
            node = status("a")
            node["sync_info"]["catching_up"] = syncing
            with self.assertRaises(ValueError):
                guard.block_height(node, chain, now + age, 30)

    def test_duplicate_lag_or_disagreement(self):
        for node in [status("a"), status("b", 20), status("b", 11)]:
            replies = [
                {"result": status("a")},
                {"result": node},
                active(),
                None,
                {"epoch": {"id": "0"}},
            ]
            with (
                patch.object(guard, "get", side_effect=replies),
                patch.object(guard.time, "time", return_value=1767225600),
                self.assertRaises(ValueError),
            ):
                guard.probe([(1, 2), (3, 4)], "dev", 30)

    def test_reads_common_height(self):
        replies = [
            {"result": status("a", 12)},
            {"result": status("b")},
            active(),
            None,
            active(),
            None,
        ]
        with (
            patch.object(guard, "get", side_effect=replies) as read,
            patch.object(guard.time, "time", return_value=1767225600),
        ):
            report = guard.probe([(1, 2), (3, 4)], "dev", 30)
            self.assertEqual((report["state"], report["height"]), ("active", 10))
            self.assertTrue(all(call.args[2] == 10 for call in read.call_args_list[2:]))

    def test_no_silent_fallback_on_wrong_height_or_server_error(self):
        for code in [200, 302, 401, 500]:
            response = Mock(status=code)
            response.getheader.return_value = "9"
            response.read.return_value = b"{}"
            with (
                patch.object(guard.http.client, "HTTPConnection") as conn,
                self.assertRaises(ValueError),
            ):
                conn.return_value.getresponse.return_value = response
                guard.get(1, "/epoch", 10, optional=True)

    def test_only_pinned_missing_successor_is_normal(self):
        response = Mock(status=404)
        response.getheader.side_effect = {
            "x-cosmos-block-height": None,
            "grpc-metadata-x-cosmos-block-height": "10",
        }.get
        with patch.object(guard.http.client, "HTTPConnection") as conn:
            conn.return_value.getresponse.return_value = response
            response.read.return_value = b'{"code":5}'
            self.assertIsNone(guard.get(1, "/epoch", 10, optional=True))
            with self.assertRaises(ValueError):
                guard.get(1, "/epoch", 9, optional=True)
            with self.assertRaises(ValueError):
                guard.get(1, "/epoch", 10)
            response.read.return_value = b'{"code":2}'
            with self.assertRaises(ValueError):
                guard.get(1, "/epoch", 10, optional=True)

    def test_unavailable_is_never_healthy(self):
        for args in [[], ["--metrics"]]:
            out = io.StringIO()
            with (
                patch.object(guard.sys, "argv", ["guard", *args]),
                patch.object(guard, "probe", side_effect=TimeoutError()),
                redirect_stdout(out),
                patch.object(guard.sys, "stderr", io.StringIO()),
            ):
                self.assertEqual(guard.main(), 3)
            if args:
                self.assertIn('conclave_epoch_state{state="unknown"} 1', out.getvalue())
                self.assertIn('conclave_epoch_state{state="active"} 0', out.getvalue())
            else:
                self.assertEqual(json.loads(out.getvalue())["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
