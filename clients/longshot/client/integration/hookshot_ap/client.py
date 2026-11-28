"""Real AP networking, with a guarded native adapter and an explicit test simulator."""

import asyncio, json, os, sys
from pathlib import Path
from .core import Journal, IntegrationError
from .registry import GAME, CHEST_ID, BY_ID, slot_contract, digest
from .victory_reporter import VictoryReporter


def integer(value):
    if type(value) is not int:
        raise IntegrationError("Expected an integer")
    return value


def network_item(value, allowed_ids=None):
    if isinstance(value, dict):
        value = {k: value[k] for k in ("item", "location", "player", "flags")}
    elif isinstance(value, (list, tuple)) and len(value) == 4:
        value = dict(zip(("item", "location", "player", "flags"), value))
    else:
        raise IntegrationError("Malformed NetworkItem")
    for n in value.values():
        integer(n)
    if value["item"] not in (BY_ID if allowed_ids is None else allowed_ids):
        raise IntegrationError("Item has no tested adapter mapping")
    return value


class Client:
    def __init__(self, adapter, journal, slot, password=None, log=print):
        self.adapter = adapter
        self.path = Path(journal)
        self.slot_name = slot
        self.password = password
        self.log = log
        self.journal = None
        self.contract = None
        self.binding = None
        self.history = []
        self.synced = False
        self.connected = asyncio.Event()
        self.received_count = 0
        self.goal_sent = False
        self.victory = None

    def close(self):
        if self.journal:
            self.journal.close()
            self.journal = None

    async def authenticate(self, packet, seed):
        contract = packet.get("slot_data", {})
        if contract != slot_contract(contract.get("goal")):
            raise IntegrationError("Unsupported slot settings or registry")
        known = set(packet.get("checked_locations", [])) | set(
            packet.get("missing_locations", [])
        )
        if known != {CHEST_ID}:
            raise IntegrationError("Server location registry mismatch")
        binding = {
            "seed": seed,
            "team": integer(packet["team"]),
            "slot": integer(packet["slot"]),
        }
        if not isinstance(seed, str) or not seed:
            raise IntegrationError("Missing seed identity")
        status = await self.adapter.bind(binding, contract)
        current = {**binding, "save_id": status["save_id"], "build": status["build"]}
        if self.binding is not None and self.binding != current:
            raise IntegrationError("Connected room/save changed")
        if self.journal is None:
            self.journal = Journal(self.path, **current)
        encoded = digest(contract)
        with self.journal.db:
            self.journal.db.execute(
                "INSERT OR IGNORE INTO meta VALUES (?,?)", ("contract", encoded)
            )
        if (
            self.journal.db.execute(
                "SELECT value FROM meta WHERE key='contract'"
            ).fetchone()[0]
            != encoded
        ):
            raise IntegrationError("Journal settings changed")
        self.binding = current
        self.contract = contract
        self.victory = VictoryReporter(self.journal, contract['goal'])
        self.journal.acknowledge_checks(packet.get("checked_locations", []))
        self.connected.set()
        self.log("Connected: " + seed + " / " + self.slot_name)

    async def received(self, packet, send):
        index = integer(packet["index"])
        items = [network_item(x) for x in packet["items"]]
        if index < 0:
            raise IntegrationError("Negative history index")
        if index > len(self.history):
            self.synced = False
            await send({"cmd": "Sync"})
            return
        for offset, item in enumerate(items, index):
            if offset < len(self.history):
                if self.history[offset] != item:
                    raise IntegrationError("Received history changed")
            else:
                self.history.append(item)
        if index == 0:
            if len(items) < len(self.history):
                raise IntegrationError("Server history was truncated")
            self.synced = True

    async def tick(self, send):
        if not self.journal:
            return
        s = await self.adapter.snapshot()
        if s["save_id"] != self.binding["save_id"]:
            raise IntegrationError("Save identity changed")
        revision = integer(s["revision"])
        previous = self.journal.db.execute(
            "SELECT value FROM meta WHERE key='game_revision'"
        ).fetchone()
        if previous and revision < int(previous[0]):
            raise IntegrationError("Game save rolled back; reconcile before continuing")
        # Persist outgoing observations before sending. Re-send until AP acknowledges.
        for location in s["checks"]:
            if location != CHEST_ID:
                raise IntegrationError("Unknown collected check")
            self.journal.check(location)
        packet = self.journal.checks_packet()
        if packet:
            await send(packet)
        with self.journal.db:
            self.journal.db.execute(
                "INSERT OR REPLACE INTO meta VALUES (?,?)",
                ("game_revision", str(revision)),
            )
        # AP does not send an empty ReceivedItems packet. Checks must still be
        # reported before the first item exists, or a fresh room deadlocks.
        if not self.synced:
            # Completion is based on the bound game observations, not on whether
            # this connection has received a nonempty item-history packet.
            await self.report_goal(s, send)
            return
        rows = list(
            self.journal.db.execute(
                "SELECT idx,payload,state FROM deliveries ORDER BY idx"
            )
        )
        if len(rows) > len(self.history):
            raise IntegrationError("Server lost persisted item history")
        for index, payload, state in rows:
            if json.loads(payload) != self.history[index]:
                raise IntegrationError("Persisted item history changed")
            if (
                state == "verified"
                and await self.adapter.receipt(index) != self.history[index]
            ):
                raise IntegrationError(
                    "Verified item lost its saved receipt; reconcile the save before continuing"
                )
        for index, item in enumerate(self.history):
            row = self.journal.db.execute(
                "SELECT state FROM deliveries WHERE idx=?", (index,)
            ).fetchone()
            if row and row[0] == "verified":
                continue
            if row:
                receipt = await self.adapter.receipt(index)
                if receipt != item:
                    raise IntegrationError(
                        "Uncertain delivery: no matching saved receipt; no resend"
                    )
            else:
                self.journal.begin_delivery(index, item)
                await self.adapter.deliver(index, item)
                receipt = await self.adapter.receipt(index)
                if receipt != item:
                    raise IntegrationError(
                        "No durable game receipt; delivery remains pending"
                    )
            self.journal.confirm_delivery(index)
            self.received_count = index + 1
            self.log(
                "Received "
                + BY_ID[item["item"]]["name"]
                + " from player "
                + str(item["player"])
            )
        await self.report_goal(s, send)

    async def report_goal(self, s, send):
        if self.victory and await self.victory.report(s, send):
            self.goal_sent = True
            self.log('Victory complete: Ganon' + (' and all three Master Medals' if self.contract['goal'] == 'ganon_and_medals' else '') + '.')

    async def session(self, ws, stop):
        seed = None
        authenticated = False
        self.history = []
        self.synced = False
        self.goal_sent = False
        self.connected.clear()

        async def send(packet):
            await ws.send(json.dumps([packet]))

        while not stop.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), 0.1)
            except asyncio.TimeoutError:
                raw = None
            if raw is not None:
                packets = json.loads(raw)
                if not isinstance(packets, list):
                    raise IntegrationError("Expected packet array")
                for packet in packets:
                    cmd = packet.get("cmd")
                    if cmd == "RoomInfo":
                        seed = packet["seed_name"]
                        await send(
                            {
                                "cmd": "Connect",
                                "game": GAME,
                                "name": self.slot_name,
                                "password": self.password,
                                "uuid": "hookshot-development-" + self.slot_name,
                                "version": {
                                    "major": 0,
                                    "minor": 6,
                                    "build": 7,
                                    "class": "Version",
                                },
                                "tags": ["AP"],
                                "items_handling": 7,
                                "slot_data": True,
                            }
                        )
                    elif cmd == "Connected":
                        await self.authenticate(packet, seed)
                        authenticated = True
                        await send({"cmd": "Sync"})
                    elif cmd == "ConnectionRefused":
                        raise IntegrationError(
                            "Connection refused: " + str(packet.get("errors"))
                        )
                    elif cmd == "ReceivedItems":
                        if not authenticated:
                            raise IntegrationError(
                                "Items arrived before authentication"
                            )
                        await self.received(packet, send)
                    elif cmd == "RoomUpdate" and authenticated:
                        locations = packet.get("checked_locations", [])
                        if any(x != CHEST_ID for x in locations):
                            raise IntegrationError("Unknown server check")
                        self.journal.acknowledge_checks(locations)
                    elif cmd == "PrintJSON":
                        text = "".join(
                            str(x.get("text", ""))
                            for x in packet.get("data", [])
                            if isinstance(x, dict)
                        )
                        self.log(
                            "Server: " + "".join(c for c in text if c.isprintable())
                        )
                    elif cmd == "InvalidPacket":
                        raise IntegrationError(
                            "Server rejected packet: " + str(packet.get("text"))
                        )
            if authenticated:
                await self.tick(send)

    async def run(self, url, stop):
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed

        if not url.startswith(("ws://", "wss://")):
            raise IntegrationError("Use ws:// or wss:// server address")
        delay = 0.25
        while not stop.is_set():
            try:
                async with connect(url, max_size=8 << 20, open_timeout=10) as ws:
                    delay = 0.25
                    await self.session(ws, stop)
            except (ConnectionClosed, OSError, asyncio.TimeoutError) as e:
                self.connected.clear()
                self.log("Disconnected; reconnecting: " + type(e).__name__)
                try:
                    await asyncio.wait_for(stop.wait(), delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(10, delay * 2)


def main():
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--server", required=True)
    p.add_argument("--slot", required=True)
    p.add_argument("--journal", required=True, type=Path)
    p.add_argument("--kit", type=Path)
    p.add_argument("--simulator-save", type=Path)
    a = p.parse_args()
    a.journal.parent.mkdir(parents=True, exist_ok=True)

    async def run():
        native = None
        if a.simulator_save:
            from .simulator import SimulatedGame

            adapter = SimulatedGame(a.simulator_save)
            print("SIMULATOR ONLY: no Hookshot game connected.")
        else:
            if not a.kit:
                p.error("--kit is required for native mode")
            import importlib.util

            source = a.kit / "source/scripts/hookshot_ap.py"
            spec = importlib.util.spec_from_file_location("hookshot_legacy_ap", source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            from .adapter import NativeAdapter

            native = module.Game("hookshot-ap-test")
            adapter = NativeAdapter(native)
        lock = Path(str(a.journal) + ".lock")
        try:
            handle = lock.open("x")
        except FileExistsError:
            raise IntegrationError(
                "Journal already in use or interrupted; inspect lock before retrying"
            )
        client = Client(
            adapter, a.journal, a.slot, os.environ.get("HOOKSHOT_AP_PASSWORD")
        )
        try:
            await client.run(a.server, asyncio.Event())
        finally:
            client.close()
            handle.close()
            lock.unlink()
            if native:
                native.close()

    asyncio.run(run())


if __name__ == "__main__":
    main()
