"""Keep the card in a private GitHub repo.

Render's free instance forgets its own files when it sleeps. The sqlite
file and the session key are stored with the GitHub contents API.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

FILES = ("league.sqlite", "secret.key")


class BackupError(Exception):
    pass


def configured() -> bool:
    return bool(_token() and _repo())


def restore(data: Path, opener=None) -> None:
    """Download the card into data. Missing files mean a new card."""
    if not configured():
        return
    opener = opener or urllib.request.urlopen
    for name in FILES:
        body = _download(name, opener)
        if body is not None:
            (data / name).write_bytes(body)


def save(data: Path, opener=None) -> None:
    """Upload the card. Does nothing when storage is not configured."""
    if not configured():
        return
    opener = opener or urllib.request.urlopen
    for name in FILES:
        path = data / name
        if path.exists():
            _upload(name, path.read_bytes(), opener)


def _token() -> str:
    return os.environ.get("LEAGUE_GITHUB_TOKEN", "").strip()


def _repo() -> str:
    return os.environ.get("LEAGUE_GITHUB_REPO", "").strip().strip("/")


def _download(name: str, opener) -> bytes | None:
    status, payload = _call("GET", name, None, opener)
    if status == 404:
        return None
    if status != 200 or not isinstance(payload, dict) or "content" not in payload:
        raise BackupError("Storage did not answer.")
    return base64.b64decode(payload["content"])


def _upload(name: str, raw: bytes, opener) -> None:
    status, payload = _call("GET", name, None, opener)
    sha = ""
    if status == 404:
        sha = ""
    elif status == 200 and isinstance(payload, dict) and payload.get("sha"):
        sha = str(payload["sha"])
    else:
        raise BackupError("Storage did not answer.")
    body = {
        "message": "Save the league card",
        "content": base64.b64encode(raw).decode("ascii"),
    }
    if sha:
        body["sha"] = sha
    put_status, _put_body = _call("PUT", name, body, opener)
    if put_status not in (200, 201):
        raise BackupError("Storage did not take that change.")


def _call(method: str, name: str, payload: dict | None, opener):
    url = f"https://api.github.com/repos/{_repo()}/contents/{name}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", "Bearer " + _token())
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", "golf-league")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with opener(request, timeout=30) as response:
            raw = response.read()
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
            return int(response.status), parsed
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return 404, None
        raise BackupError("Storage did not answer.") from None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise BackupError("Storage did not answer.") from None
