"""Hookshot AP integration core. No live game adapter or playable world ships yet."""

import hashlib
import json
from pathlib import Path
import sqlite3

BUILD = "e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348"
CATEGORIES = ("chest", "pot", "crate", "grass", "tree", "beehive", "gold_skulltula")
SWORD = "chest:16757992849254467386"
TRIAL_MEDALS = {
    "spiritual_stone": "Trial of the Spiritual Stone",
    "five_sages": "Trial of the Five Sages",
    "hero_of_time": "Trial of the Hero of Time",
}


class IntegrationError(ValueError):
    pass


def stable_id(candidate):
    # Private namespace: stable across catalog order, unlike positional IDs.
    return 2_000_000_000 + int.from_bytes(
        hashlib.blake2b(
            ("Hookshot/AP/v1/" + candidate).encode(), digest_size=6
        ).digest(),
        "big",
    )


class Journal:
    """Seed/slot/save-bound, durable checks and delivery intents.

    A pending delivery after interruption is ambiguous. It is NEVER automatically
    resent: a future game-side transactional receipt is required for reconciliation.
    AP LocationChecks may be resent until acknowledged; the server deduplicates IDs.
    """

    def __init__(self, path, *, seed, team, slot, save_id, build=BUILD):
        if not all(isinstance(v, str) and v for v in (seed, save_id, build)):
            raise IntegrationError("Seed, save identity and build required")
        if build != BUILD:
            raise IntegrationError("Unsupported build")
        if any(type(v) is not int or v < 0 for v in (team, slot)):
            raise IntegrationError("Invalid AP slot identity")
        self.db = sqlite3.connect(Path(path), timeout=10)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY,ack INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS deliveries (idx INTEGER PRIMARY KEY,payload TEXT NOT NULL,state TEXT NOT NULL);
        """
        )
        binding = json.dumps([seed, team, slot, save_id, build])
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO meta VALUES (?,?)", ("binding", binding)
            )
        if (
            self.db.execute(
                "SELECT value FROM meta WHERE key=?", ("binding",)
            ).fetchone()[0]
            != binding
        ):
            self.db.close()
            raise IntegrationError(
                "Journal belongs to another seed, slot, save or build"
            )

    def close(self):
        self.db.close()

    @staticmethod
    def location_id(value):
        if type(value) is not int or not 0 < value < 2**53:
            raise IntegrationError("Invalid AP location ID")
        return value

    def check(self, location):
        with self.db:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO checks(id) VALUES (?)",
                (self.location_id(location),),
            )
        return cur.rowcount == 1

    def checks_packet(self):
        ids = [
            r[0]
            for r in self.db.execute("SELECT id FROM checks WHERE ack=0 ORDER BY id")
        ]
        return {"cmd": "LocationChecks", "locations": ids} if ids else None

    def acknowledge_checks(self, ids):
        ids = [self.location_id(i) for i in ids]
        with self.db:
            self.db.executemany(
                "UPDATE checks SET ack=1 WHERE id=?", [(i,) for i in ids]
            )

    def begin_delivery(self, index, item):
        if type(index) is not int or index < 0:
            raise IntegrationError("Invalid received-item index")
        # Store the complete AP item identity; overlapping ReceivedItems must agree.
        if (
            not isinstance(item, dict)
            or set(item) != {"item", "location", "player", "flags"}
            or any(type(v) is not int for v in item.values())
        ):
            raise IntegrationError("Invalid NetworkItem")
        payload = json.dumps(item, sort_keys=True)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "SELECT payload,state FROM deliveries WHERE idx=?", (index,)
            ).fetchone()
            if row:
                if row[0] != payload:
                    raise IntegrationError("Received item history changed")
                if row[1] == "pending":
                    raise IntegrationError(
                        "Uncertain delivery; reconcile game receipt, do not retry"
                    )
                self.db.commit()
                return False
            if (
                index
                != self.db.execute(
                    "SELECT COUNT(*) FROM deliveries WHERE state=?", ("verified",)
                ).fetchone()[0]
            ):
                raise IntegrationError(
                    "Received item gap or pending delivery; request full Sync"
                )
            self.db.execute(
                "INSERT INTO deliveries VALUES (?,?,?)", (index, payload, "pending")
            )
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise

    def confirm_delivery(self, index):
        with self.db:
            cur = self.db.execute(
                "UPDATE deliveries SET state='verified' WHERE idx=? AND state='pending'",
                (index,),
            )
            if cur.rowcount != 1:
                raise IntegrationError("No pending delivery at this index")
