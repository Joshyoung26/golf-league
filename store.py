"""Players and weekly scores on this computer."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from scoring import PRIOR_SLOTS, SEASON_LENGTH

_NAME = re.compile(r"^[\w][\w .'\-]{0,39}$", re.UNICODE)


def clean_name(name: str) -> str:
    name = " ".join(str(name).split())
    if not _NAME.match(name) or len(name) < 2:
        raise ValueError("Use a name, 2 to 40 characters.")
    return name


def clean_score(raw) -> int:
    try:
        strokes = int(str(raw).strip())
    except (TypeError, ValueError):
        raise ValueError("Enter the score as a whole number.") from None
    if not 30 <= strokes <= 200:
        raise ValueError("Enter a score from 30 to 200.")
    return strokes


def _hash(password: str, salt: bytes) -> str:
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return digest.hex()


class LeagueError(Exception):
    pass


class League:
    def __init__(self, path, on_save=None):
        self.path = str(path)
        self._lock = threading.Lock()
        self.on_save = on_save
        with self._db() as conn:
            conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS players (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    salt BLOB NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    admin INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS scores (
                    player_id INTEGER NOT NULL REFERENCES players(id),
                    week INTEGER NOT NULL CHECK (week BETWEEN 1 AND {int(SEASON_LENGTH)}),
                    strokes INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (player_id, week)
                );
                CREATE TABLE IF NOT EXISTS prior_scores (
                    player_id INTEGER NOT NULL REFERENCES players(id),
                    slot INTEGER NOT NULL CHECK (slot BETWEEN 1 AND 10),
                    strokes INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (player_id, slot)
                );
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(players)")}
            if "admin" not in columns:
                conn.execute("ALTER TABLE players ADD COLUMN admin INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                """
                UPDATE players SET admin = 1
                WHERE NOT EXISTS (SELECT 1 FROM players WHERE admin = 1)
                  AND id = (SELECT id FROM players ORDER BY id LIMIT 1)
                """
            )
            self._widen_season(conn)

    def _widen_season(self, conn):
        """Older cards only allowed weeks 1 to 10. The season now runs to 25."""
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'scores'"
        ).fetchone()
        if row is None or "BETWEEN 1 AND 10" not in row[0]:
            return
        conn.executescript(
            f"""
            CREATE TABLE scores_next (
                player_id INTEGER NOT NULL REFERENCES players(id),
                week INTEGER NOT NULL CHECK (week BETWEEN 1 AND {int(SEASON_LENGTH)}),
                strokes INTEGER NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (player_id, week)
            );
            INSERT INTO scores_next (player_id, week, strokes, updated_at)
                SELECT player_id, week, strokes, updated_at FROM scores;
            DROP TABLE scores;
            ALTER TABLE scores_next RENAME TO scores;
            """
        )

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _db(self, save=False):
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            if save and self.on_save:
                self.on_save()

    def player_count(self) -> int:
        with self._db() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])

    def player(self, player_id: int) -> dict | None:
        with self._db() as conn:
            row = conn.execute(
                "SELECT id, name, admin FROM players WHERE id = ?", (int(player_id),)
            ).fetchone()
        if row is None:
            return None
        return {"id": row["id"], "name": row["name"], "admin": bool(row["admin"])}

    def players(self) -> list[dict]:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT id, name, admin FROM players ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [
            {"id": row["id"], "name": row["name"], "admin": bool(row["admin"])}
            for row in rows
        ]

    def golfers(self) -> list[dict]:
        """People on the card. The admin account does not play."""
        return [person for person in self.players() if not person["admin"]]

    def scores(self) -> dict[tuple[int, int], int]:
        with self._db() as conn:
            rows = conn.execute("SELECT player_id, week, strokes FROM scores").fetchall()
        return {(row["player_id"], row["week"]): row["strokes"] for row in rows}

    def add_player(self, name: str, password: str) -> dict:
        name = clean_name(name)
        if not isinstance(password, str) or not 8 <= len(password) <= 80:
            raise ValueError("Use a password of 8 to 80 characters.")
        salt = os.urandom(16)
        digest = _hash(password, salt)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._db(save=True) as conn:
            count = int(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0])
            is_admin = count == 0
            try:
                cur = conn.execute(
                    """
                    INSERT INTO players (name, salt, password_hash, created_at, admin)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (name, salt, digest, now, 1 if is_admin else 0),
                )
            except sqlite3.IntegrityError as exc:
                raise LeagueError("That name is already in the league.") from exc
            conn.commit()
            player_id = int(cur.lastrowid)
        return {"id": player_id, "name": name, "admin": is_admin}

    def authenticate(self, name: str, password: str) -> dict | None:
        try:
            name = clean_name(name)
        except ValueError:
            return None
        if not isinstance(password, str):
            return None
        with self._db() as conn:
            row = conn.execute(
                "SELECT id, name, admin, salt, password_hash FROM players WHERE name = ? COLLATE NOCASE",
                (name,),
            ).fetchone()
        if row is None:
            return None
        digest = _hash(password, bytes(row["salt"]))
        if not hmac_equal(digest, row["password_hash"]):
            return None
        return {"id": row["id"], "name": row["name"], "admin": bool(row["admin"])}

    def priors(self) -> dict[tuple[int, int], int]:
        with self._db() as conn:
            rows = conn.execute("SELECT player_id, slot, strokes FROM prior_scores").fetchall()
        return {(row["player_id"], row["slot"]): row["strokes"] for row in rows}

    def save_priors(self, player_id: int, slots: dict[int, int | None]) -> None:
        """slots 1 to 10. None clears that score. Slot 1 is the oldest."""
        if set(slots) != set(PRIOR_SLOTS):
            raise ValueError("Enter a score for each of last year's 10 rounds.")
        cleaned: dict[int, int | None] = {}
        for slot, raw in slots.items():
            if raw is None or str(raw).strip() == "":
                cleaned[slot] = None
            else:
                cleaned[slot] = clean_score(raw)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._db(save=True) as conn:
            owner = conn.execute("SELECT id FROM players WHERE id = ?", (player_id,)).fetchone()
            if owner is None:
                raise LeagueError("Log in again.")
            for slot, strokes in cleaned.items():
                if strokes is None:
                    conn.execute(
                        "DELETE FROM prior_scores WHERE player_id = ? AND slot = ?",
                        (player_id, slot),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO prior_scores (player_id, slot, strokes, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(player_id, slot) DO UPDATE SET
                            strokes = excluded.strokes,
                            updated_at = excluded.updated_at
                        """,
                        (player_id, slot, strokes, now),
                    )
            conn.commit()

    def save_score(self, player_id: int, week: int, strokes: int) -> None:
        week = int(week)
        strokes = clean_score(strokes)
        if not 1 <= week <= SEASON_LENGTH:
            raise ValueError(f"Pick a week from 1 to {SEASON_LENGTH}.")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._db(save=True) as conn:
            owner = conn.execute("SELECT id FROM players WHERE id = ?", (player_id,)).fetchone()
            if owner is None:
                raise LeagueError("Log in again.")
            conn.execute(
                """
                INSERT INTO scores (player_id, week, strokes, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(player_id, week) DO UPDATE SET
                    strokes = excluded.strokes,
                    updated_at = excluded.updated_at
                """,
                (player_id, week, strokes, now),
            )
            conn.commit()

    def clear_score(self, player_id: int, week: int) -> None:
        """Take one week off the card. The admin uses this to undo a mistake."""
        week = int(week)
        if not 1 <= week <= SEASON_LENGTH:
            raise ValueError(f"Pick a week from 1 to {SEASON_LENGTH}.")
        with self._db(save=True) as conn:
            owner = conn.execute("SELECT id FROM players WHERE id = ?", (player_id,)).fetchone()
            if owner is None:
                raise LeagueError("That golfer is not on the card.")
            conn.execute(
                "DELETE FROM scores WHERE player_id = ? AND week = ?",
                (player_id, week),
            )
            conn.commit()


def hmac_equal(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)
