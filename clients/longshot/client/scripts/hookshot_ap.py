"""Experimental Hookshot / Archipelago development client. Not a playable randomizer release.

    python -I scripts/hookshot_ap.py inspect --pipe hookshot-ap
    python -I scripts/hookshot_ap.py monitor --server ws://localhost:38281 --slot Link

Monitor only receives server data. Experimental live mode additionally needs a fully mapped,
locally tested profile and patched game with HOS_CONTROL_AP=rw. No such profile ships here.
The receipt journal refuses a new game process or any uncertain grant. See docs/archipelago.md.
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import uuid


class APError(Exception):
    pass


def integer(value, lo=0, hi=2**53 - 1):
    if type(value) is not int or not lo <= value <= hi:
        raise APError("expected an integer in %d..%d" % (lo, hi))
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def safe_text(value):
    return "".join(c if c.isprintable() else "?" for c in str(value))


def atomic_json(path, value):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    try:
        with tmp.open("x", encoding="utf-8") as out:
            json.dump(value, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if tmp.exists():
            tmp.unlink()


class Profile:
    def __init__(self, data):
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise APError("unsupported profile schema")
        self.data = data
        self.game = data.get("game")
        if not isinstance(self.game, str) or not self.game:
            raise APError("profile needs the exact Archipelago game name")
        if not re.fullmatch(r"[0-9a-f]{8,64}", data.get("build_prefix", "")):
            raise APError("profile needs a game build prefix")
        self.locations = {}
        self.items = {}
        for key, flag in data.get("locations", {}).items():
            loc = self._id(key)
            self.locations[loc] = integer(flag, 1, 2**32 - 1)
        if len(set(self.locations.values())) != len(self.locations):
            raise APError("multiple locations cannot use the same flag in this prototype")
        for key, entry in data.get("items", {}).items():
            item = self._id(key)
            if not isinstance(entry, dict) or entry.get("kind") not in ("unique", "count", "progressive"):
                raise APError("item needs kind unique, count or progressive")
            names = entry.get("actors")
            if not isinstance(names, list) or not names or len(names) > 16 or any(
                not isinstance(n, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,95}", n) for n in names
            ):
                raise APError("item needs 1..16 actor names")
            if len(set(names)) != len(names):
                raise APError("progressive tiers must be distinct")
            if entry["kind"] != "progressive" and len(names) != 1:
                raise APError("unique/count items have exactly one actor")
            integer(entry.get("amount", 1), 1, 99)
            if entry["kind"] != "count" and entry.get("amount", 1) != 1:
                raise APError("unique/progressive items have amount 1")
            self.items[item] = entry

    @staticmethod
    def _id(key):
        if not isinstance(key, str) or not re.fullmatch(r"0|-?[1-9][0-9]*", key):
            raise APError("ID keys must be canonical decimal strings")
        return integer(int(key), -(2**53 - 1))

    def validate_live(self, connected):
        if self.data.get("live_ready") is not True:
            raise APError("this profile is not verified for live play; use monitor")
        if digest(connected.get("slot_data", {})) != self.data.get("slot_data_sha256"):
            raise APError("slot settings differ from the exact settings validated by this profile")
        locations = set(connected.get("missing_locations", [])) | set(connected.get("checked_locations", []))
        if not locations or locations != set(self.locations):
            raise APError("profile must map every location in this slot, with no extras")
        if not self.items:
            raise APError("no item mappings")


class Received:
    """Indexed AP item history: duplicate overlap is checked, gaps request a full Sync."""
    def __init__(self):
        self.items = []
        self.synced = False

    def accept(self, packet):
        index = integer(packet.get("index"))
        raw = packet.get("items")
        if not isinstance(raw, list):
            raise APError("ReceivedItems.items must be an array")
        items = []
        for entry in raw:
            # NetUtils.encode serializes NetworkItem NamedTuples as tagged objects on the wire.
            if isinstance(entry, dict):
                if entry.get("class", "NetworkItem") != "NetworkItem":
                    raise APError("invalid NetworkItem class")
                entry = [entry.get("item"), entry.get("location"), entry.get("player"), entry.get("flags", 0)]
            if not isinstance(entry, (list, tuple)) or len(entry) != 4:
                raise APError("invalid NetworkItem")
            items.append([integer(entry[0], -(2**53 - 1)), integer(entry[1], -(2**53 - 1)),
                          integer(entry[2]), integer(entry[3], 0, 7)])
        if index > len(self.items) or (not self.synced and index != 0):
            self.synced = False
            return False
        if index == 0 and len(items) < len(self.items):
            raise APError("server item history became shorter")
        overlap = min(len(items), len(self.items) - index)
        if self.items[index:index + overlap] != items[:overlap]:
            raise APError("server item history changed; refusing to give different items for old indexes")
        self.items.extend(items[overlap:])
        if index == 0:
            self.synced = True
        return self.synced


class Journal:
    """Write intent before grant. No automatic recovery from uncertain outcomes or save reloads."""
    def __init__(self, path, identity):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if self.data.get("identity") != identity:
                raise APError("receipt journal belongs to another room, profile or game process; save-bound resume is not implemented")
            if self.data.get("pending") is not None:
                raise APError("an earlier grant has an uncertain outcome; automatic retry is disabled")
            if not isinstance(self.data.get("delivered"), list):
                raise APError("invalid receipt journal")
        else:
            self.data = {"schema": 1, "identity": identity, "delivered": [], "pending": None}
            atomic_json(self.path, self.data)

    def check_history(self, received):
        old = self.data["delivered"]
        if len(received) < len(old) or received[:len(old)] != old:
            raise APError("server history does not match the receipt journal")

    def begin(self, item):
        if self.data["pending"] is not None:
            raise APError("an item delivery is already pending")
        self.data["pending"] = {"index": len(self.data["delivered"]), "item": item}
        atomic_json(self.path, self.data)

    def finish(self):
        pending = self.data["pending"]
        if pending is None:
            raise APError("no pending delivery")
        self.data["delivered"].append(pending["item"])
        self.data["pending"] = None
        atomic_json(self.path, self.data)


def load_bridge():
    path = Path(__file__).with_name("longshot_bridge.py")
    spec = importlib.util.spec_from_file_location("hookshot_ctl", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Game:
    def __init__(self, pipe):
        self.bridge = load_bridge().Bridge(pipe)
        self.lock = asyncio.Lock()

    async def call(self, cmd, **fields):
        async with self.lock:
            worker = asyncio.create_task(asyncio.to_thread(self.bridge.request, cmd, **fields))
            try:
                reply = await asyncio.shield(worker)
            except asyncio.CancelledError:
                # Cancellation does not stop the OS pipe worker. Keep exclusive
                # ownership until it finishes; a later poll must not steal its reply.
                while not worker.done():
                    try:
                        await asyncio.shield(worker)
                    except asyncio.CancelledError:
                        continue
                    except Exception:
                        break
                if not worker.cancelled():
                    worker.exception()
                raise
        if not reply.get("ok"):
            raise APError("Hookshot: " + reply.get("message", "request refused"))
        return reply

    def close(self):
        self.bridge.close()


class Live:
    def __init__(self, profile, game, journal):
        self.profile, self.game, self.journal = profile, game, journal

    def verify(self, reply):
        expected = self.journal.data["identity"]
        if reply.get("ap_protocol") != 1 or reply.get("instance") != expected["instance"] or \
                not reply.get("build", "").startswith(self.profile.data["build_prefix"]):
            raise APError("game process or build changed")

    async def deliver(self, items):
        self.journal.check_history(items)
        while len(self.journal.data["delivered"]) < len(items):
            index = len(self.journal.data["delivered"])
            item = items[index]
            entry = self.profile.items.get(item[0])
            if not entry:
                raise APError("unmapped item ID %d at index %d; nothing after it will be granted" % (item[0], index))
            names = entry["actors"]
            tier = sum(old[0] == item[0] for old in items[:index]) if entry["kind"] == "progressive" else 0
            if tier >= len(names):
                self.journal.begin(item)
                self.journal.finish()   # An explicitly configured progressive item beyond its last tier.
                continue
            name = names[tier]
            result = await self.game.call("oot_ap_read", items=[name])
            self.verify(result)
            counts = result.get("counts")
            if not isinstance(counts, list) or len(counts) != 1 or type(counts[0]) is not int or counts[0] < 0:
                raise APError("game does not recognize actor " + name)
            amount = entry.get("amount", 1)
            skip = entry["kind"] != "count" and counts[0] > 0
            self.journal.begin(item)
            if not skip:
                spec = importlib.util.spec_from_file_location("ap_delivery", Path(__file__).with_name("ap_delivery.py"))
                delivery = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(delivery)
                try:
                    result = await delivery.grant_verified(self.game, result, name, amount)
                except delivery.DeliveryError as error:
                    raise APError(str(error)) from error
                # grant_verified checks the same process/build through the follow-up reads.
                if result.get("instance") != self.journal.data["identity"]["instance"]:
                    raise APError("game process changed; receipt left pending")
            self.journal.finish()

    async def checks(self):
        pairs = list(self.profile.locations.items())
        checked = set()
        for start in range(0, len(pairs), 64):
            batch = pairs[start:start + 64]
            reply = await self.game.call("oot_ap_read", flags=[flag for _, flag in batch])
            self.verify(reply)
            values = reply.get("flags")
            if not isinstance(values, list) or len(values) != len(batch) or any(type(v) is not int or v not in (0, 1) for v in values):
                raise APError("a mapped check flag is missing or invalid; no checks in this poll will be sent")
            checked.update(loc for (loc, _), value in zip(batch, values) if value)
        return checked


async def session(ws, args, profile=None, game=None):
    received = Received()
    connected = None
    seed = None
    live = None
    last_sent = set()
    async def send(packet):
        await ws.send(json.dumps([packet]))

    while True:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=0.5 if live else 30)
        except asyncio.TimeoutError:
            raw = None
        if raw is not None:
            packets = json.loads(raw)
            if not isinstance(packets, list):
                raise APError("server message is not an array")
            for packet in packets:
                if not isinstance(packet, dict):
                    raise APError("server packet is not an object")
                cmd = packet.get("cmd")
                if cmd == "RoomInfo":
                    seed = packet.get("seed_name")
                    if not isinstance(seed, str) or not seed:
                        raise APError("room has no seed name")
                    await send({"cmd": "Connect", "password": args.password, "game": args.game,
                                "name": args.slot, "uuid": args.uuid,
                                "version": {"major": 0, "minor": 6, "build": 7, "class": "Version"},
                                "items_handling": 7, "tags": ["AP"] if args.live else ["Tracker"], "slot_data": True})
                elif cmd == "ConnectionRefused":
                    raise APError("connection refused: " + safe_text(packet.get("errors")))
                elif cmd == "Connected":
                    if seed is None:
                        raise APError("Connected arrived before RoomInfo")
                    connected = packet
                    print("Connected to %s, team %s slot %s. %s" %
                          (safe_text(seed), packet.get("team"), packet.get("slot"),
                           "EXPERIMENTAL live mode." if args.live else "MONITOR ONLY: no game writes or location reports."), flush=True)
                    print("slot_data_sha256=" + digest(packet.get("slot_data", {})), flush=True)
                    if args.live:
                        profile.validate_live(packet)
                        status = await game.call("oot_ap_read")
                        if status.get("ap_protocol") != 1 or not status.get("instance") or not status.get("build", "").startswith(profile.data["build_prefix"]):
                            raise APError("patched game/build does not match profile")
                        identity = {"seed": seed, "team": integer(packet.get("team")), "slot": integer(packet.get("slot")),
                                    "game": args.game, "profile": digest(profile.data), "instance": status["instance"]}
                        live = Live(profile, game, Journal(args.journal, identity))
                        last_sent = set(packet.get("checked_locations", []))
                    await send({"cmd": "Sync"})
                elif cmd == "ReceivedItems":
                    if connected is None:
                        raise APError("items arrived before authentication")
                    if not received.accept(packet):
                        await send({"cmd": "Sync"})
                    else:
                        print("Received history: %d items%s" % (len(received.items), " (queued only)" if not args.live else ""), flush=True)
                elif cmd == "PrintJSON":
                    print(safe_text("".join(str(p.get("text", "")) for p in packet.get("data", []) if isinstance(p, dict))), flush=True)
                elif cmd == "InvalidPacket":
                    raise APError("server rejected a packet: " + safe_text(packet.get("text", "")))
        if live and received.synced:
            await live.deliver(received.items)
            checked = await live.checks()
            new = checked - last_sent
            if new:
                await send({"cmd": "LocationChecks", "locations": sorted(new)})
                last_sent.update(new)


async def run(args):
    if args.command == "inspect":
        game = Game(args.pipe)
        try:
            reply = await game.call("oot_ap_read", flags=args.flag, items=args.item)
            print(json.dumps(reply, indent=2))
        finally:
            game.close()
        return
    profile = Profile(json.loads(Path(args.profile).read_text(encoding="utf-8"))) if args.profile else None
    if args.live and (not profile or not args.pipe or not args.journal):
        raise APError("live mode needs --profile, --pipe and --journal")
    if profile and profile.game != args.game:
        raise APError("profile game differs from requested slot game")
    if args.live and profile.data.get("live_ready") is not True:
        raise APError("profile is not verified for live use")
    try:
        from websockets.asyncio.client import connect
    except ImportError as e:
        raise APError("install the optional client dependency: python -m pip install 'websockets>=14,<17'") from e
    if not args.server.startswith(("ws://", "wss://")):
        raise APError("--server must start with ws:// or wss://")
    game = Game(args.pipe) if args.live else None
    lock = None
    lock_path = Path(str(args.journal) + ".lock") if args.live else None
    try:
        if lock_path:
            try:
                lock = lock_path.open("x")
            except FileExistsError as e:
                raise APError("journal is locked; another client or an interrupted run needs investigation") from e
        async with connect(args.server, max_size=8 << 20, ping_interval=20, open_timeout=15) as ws:
            await session(ws, args, profile, game)
    finally:
        if game:
            game.close()
        if lock:
            lock.close()
            lock_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="read the patched game's state; no writes")
    inspect.add_argument("--pipe", required=True, help="Windows pipe name or Linux socket path")
    inspect.add_argument("--flag", action="append", default=[], type=lambda v: int(v, 0))
    inspect.add_argument("--item", action="append", default=[])
    monitor = sub.add_parser("monitor", help="observe an AP slot; no game connection by default")
    monitor.add_argument("--server", required=True)
    monitor.add_argument("--slot", required=True)
    monitor.add_argument("--game", default="Ship of Harkinian")
    monitor.add_argument("--password", default=os.environ.get("HOOKSHOT_AP_PASSWORD"))
    monitor.add_argument("--uuid", default=str(uuid.uuid4()))
    monitor.add_argument("--experimental-live", dest="live", action="store_true")
    monitor.add_argument("--profile")
    monitor.add_argument("--pipe")
    monitor.add_argument("--journal")
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        print("Stopped: " + safe_text(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
