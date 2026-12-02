import base64
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path

import backup
from store import League, LeagueError


class _Body:
    def __init__(self, status, payload):
        self.status = status
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _Opener:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, request, timeout=30):
        self.calls.append(request)
        status, payload = self.replies.pop(0)
        if isinstance(payload, Exception):
            raise payload
        if status >= 400:
            raise urllib.error.HTTPError(
                request.full_url, status, "no", hdrs=None, fp=io.BytesIO(b"{}")
            )
        return _Body(status, payload)


def _encoded(raw: bytes) -> str:
    text = base64.b64encode(raw).decode("ascii")
    return "\n".join(text[i : i + 60] for i in range(0, len(text), 60))


class BackupTests(unittest.TestCase):
    def setUp(self):
        self._old = {
            "LEAGUE_GITHUB_TOKEN": os.environ.get("LEAGUE_GITHUB_TOKEN"),
            "LEAGUE_GITHUB_REPO": os.environ.get("LEAGUE_GITHUB_REPO"),
        }
        os.environ["LEAGUE_GITHUB_TOKEN"] = "test-token"
        os.environ["LEAGUE_GITHUB_REPO"] = "Joshyoung26/golf-league-data"
        self.dir = tempfile.TemporaryDirectory()
        self.data = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_restore_writes_the_card_and_skips_a_missing_file(self):
        card = b"sqlite-bytes"
        opener = _Opener(
            [
                (200, {"content": _encoded(card), "sha": "abc"}),
                (404, {}),
            ]
        )
        backup.restore(self.data, opener)
        self.assertEqual((self.data / "league.sqlite").read_bytes(), card)
        self.assertFalse((self.data / "secret.key").exists())

    def test_save_sends_the_old_sha_and_omits_it_for_a_new_file(self):
        (self.data / "league.sqlite").write_bytes(b"card")
        (self.data / "secret.key").write_bytes(b"key-bytes")
        opener = _Opener(
            [
                (200, {"sha": "cardsha", "content": _encoded(b"card")}),
                (200, {"content": {"sha": "ignored"}}),
                (404, {}),
                (201, {"content": {"sha": "new"}}),
            ]
        )
        backup.save(self.data, opener)
        card_put = json.loads(opener.calls[1].data.decode("utf-8"))
        key_put = json.loads(opener.calls[3].data.decode("utf-8"))
        self.assertEqual(card_put["sha"], "cardsha")
        self.assertNotIn("sha", key_put)
        self.assertEqual(card_put["content"], base64.b64encode(b"card").decode("ascii"))
        self.assertTrue(opener.calls[0].get_header("Authorization").startswith("Bearer "))

    def test_a_storage_failure_is_a_backup_error(self):
        opener = _Opener([(500, {})])
        with self.assertRaises(backup.BackupError):
            backup.restore(self.data, opener)
        (self.data / "league.sqlite").write_bytes(b"card")
        down = _Opener([(200, {"sha": "abc"}), (422, {})])
        with self.assertRaises(backup.BackupError):
            backup.save(self.data, down)
        offline = _Opener([(200, urllib.error.URLError("down"))])
        with self.assertRaises(backup.BackupError):
            backup.restore(self.data, offline)

    def test_unconfigured_storage_does_not_call_github(self):
        os.environ.pop("LEAGUE_GITHUB_TOKEN")
        called = []
        backup.save(self.data, lambda *_args, **_kwargs: called.append(1))
        backup.restore(self.data, lambda *_args, **_kwargs: called.append(1))
        self.assertEqual(called, [])

    def test_writes_notify_backup_and_a_refused_join_does_not(self):
        calls = []
        league = League(self.data / "league.sqlite", on_save=lambda: calls.append("saved"))
        ada = league.add_player("Ada", "fairway1")
        league.players()
        league.authenticate("Ada", "fairway1")
        with self.assertRaises(LeagueError):
            league.add_player("ada", "another12")
        league.save_score(ada["id"], 1, 80)
        league.save_priors(ada["id"], {slot: 80 for slot in range(1, 11)})
        self.assertEqual(calls, ["saved", "saved", "saved"])


if __name__ == "__main__":
    unittest.main()
