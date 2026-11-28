"""Persistent test double. This is NOT Hookshot and never changes a game save."""

import asyncio, json, os, tempfile, uuid
from pathlib import Path
from .core import BUILD, IntegrationError, TRIAL_MEDALS
from .registry import CHEST_ID, BY_ID, digest


class SimulatedGame:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = asyncio.Lock()
        self.drop_reply = False
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
        else:
            self.state = {
                "save_id": str(uuid.uuid4()),
                "binding": None,
                "revision": 0,
                "checks": [],
                "receipts": {},
                "inventory": {},
                "ganon": False,
                "medals": {},
                "vanilla_sword_grants": 0,
            }
            self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, delete=False
        ) as f:
            temp = Path(f.name)
            json.dump(self.state, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.path)

    async def bind(self, binding, contract):
        expected = {"room": binding, "contract": digest(contract)}
        if self.state["binding"] not in (None, expected):
            raise IntegrationError(
                "Simulator save belongs to another room/slot/settings"
            )
        self.state["binding"] = expected
        self._save()
        return {"save_id": self.state["save_id"], "build": BUILD}

    async def snapshot(self):
        return {
            k: json.loads(json.dumps(self.state[k]))
            for k in ["save_id", "revision", "checks", "ganon", "medals"]
        }

    async def collect(self, location=CHEST_ID):
        if location != CHEST_ID:
            raise IntegrationError("Unknown simulated location")
        async with self.lock:
            if location not in self.state["checks"]:
                self.state["checks"].append(location)
                self.state["revision"] += 1
                self._save()

    async def receipt(self, index):
        return self.state["receipts"].get(str(index))

    async def deliver(self, index, payload):
        async with self.lock:
            old = await self.receipt(index)
            if old:
                if old != payload:
                    raise IntegrationError("Conflicting game receipt")
                return old
            if index != len(self.state["receipts"]):
                raise IntegrationError("Noncontiguous game receipt")
            spec = BY_ID.get(payload["item"])
            if spec is None:
                raise IntegrationError("Unknown received item")
            name = spec["actor"]
            self.state["inventory"][name] = (
                self.state["inventory"].get(name, 0) + spec["amount"]
            )
            self.state["receipts"][str(index)] = payload
            self.state["revision"] += 1
            self._save()
            if self.drop_reply:
                self.drop_reply = False
                raise ConnectionError("Simulated lost reply after commit")
            return payload

    async def set_goal(self, *, ganon=False, medals=()):
        if any(m not in TRIAL_MEDALS for m in medals):
            raise IntegrationError("Unknown medal")
        self.state["ganon"] = ganon
        self.state["medals"] = {m: True for m in medals}
        self.state["revision"] += 1
        self._save()
