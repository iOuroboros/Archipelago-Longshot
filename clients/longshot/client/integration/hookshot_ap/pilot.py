"""Single-player native chest pilot. Native chests award items; this client never grants."""
import asyncio
import json
from pathlib import Path
import time
from .core import BUILD, Journal
from .registry import CHEST_ID, CHEST_NAME, CHEST_HASH, digest
from .notifications import Notifications

GAME = "Longshot (Chest Pilot)"
COMPLETION_MARKER = {"schema":1,"name":"HookshotAP_Pilot_KokiriSwordOpened","hash":0xbe07cf68,"actor":CHEST_HASH}
ITEMS = {
    "Rupees (5)": {"id": 2_100_000_077, "actor": "Obj_Rupee_Blue", "value": 5, "classification": "filler"},
    "Rupees (20)": {"id": 2_100_000_078, "actor": "Obj_Rupee_Red", "value": 20, "classification": "filler"},
}


def contract():
    return {"schema": 1, "game": GAME, "build": BUILD, "scope": "local_kokiri_chest_pilot",
            "locations": {str(CHEST_ID): CHEST_HASH}, "native_reward": "placed_chest",
            "remote_delivery": False, "victory_reporting": False}


def validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) != {"schema", "game", "build", "seed", "slot", "slot_name", "location", "item", "recipient", "contract"}:
        raise ValueError("Invalid chest pilot plan fields")
    if any(type(plan[k]) is not int for k in ("schema", "slot", "location", "item", "recipient")):
        raise ValueError("Pilot identifiers must be integers")
    if plan["schema"] != 1 or plan["game"] != GAME or plan["build"] != BUILD or plan["contract"] != contract():
        raise ValueError("Unsupported chest pilot plan")
    if type(plan["slot"]) is not int or plan["slot"] != 1 or plan["recipient"] != plan["slot"]:
        raise ValueError("The chest pilot supports one local player only")
    if plan["location"] != CHEST_ID or type(plan["item"]) is not int or plan["item"] not in {x["id"] for x in ITEMS.values()}:
        raise ValueError("Unsupported pilot placement")
    for key in ("seed", "slot_name"):
        if not isinstance(plan[key], str) or not plan[key] or len(plan[key]) > 128 or not plan[key].isprintable():
            raise ValueError("Invalid pilot " + key)
    return plan


class ChestPilot:
    validate_plan = staticmethod(validate_plan)

    def __init__(self, plan, directory, game):
        self.plan = self.validate_plan(plan)
        self.notifications = Notifications()
        self.game = game
        self.path = Path(directory) / "checks.sqlite3"
        self.journal = Journal(self.path, seed=plan["seed"], team=0, slot=plan["slot"],
                               save_id="pilot-" + digest(plan))
        self.validated = False
        self.last_sent = 0.0
        self.completion_flag = None
        self.last_scan = None
        self.status_path = Path(directory) / "pilot-status.json"

    def close(self):
        self.journal.close()

    def authenticate(self, packet, seed):
        self.validated = False
        if seed != self.plan["seed"] or packet.get("team") != 0 or packet.get("slot") != self.plan["slot"]:
            raise ValueError("Server seed/team/slot differs from the prepared pilot")
        if packet.get("slot_data") != contract():
            raise ValueError("Server settings differ from the prepared pilot")
        if set(packet.get("checked_locations", [])) | set(packet.get("missing_locations", [])) != {CHEST_ID}:
            raise ValueError("Server locations differ from the prepared pilot")
        self.acknowledge(packet.get("checked_locations", []))
        return {"cmd": "LocationScouts", "locations": [CHEST_ID], "create_as_hint": 0}

    def placement(self, packet):
        entries = packet.get("locations", [])
        if len(entries) != 1:
            raise ValueError("Expected one server placement")
        entry = entries[0]
        if not isinstance(entry, dict):
            entry = dict(zip(("item", "location", "player", "flags"), entry))
        if any(entry.get(k) != self.plan[p] for k,p in (("item","item"),("location","location"),("player","recipient"))):
            raise ValueError("Server reward differs from the prepared native chest")
        self.validated = True
        self.last_sent = 0.0

    def acknowledge(self, ids):
        if any(type(x) is not int or x != CHEST_ID for x in ids):
            raise ValueError("Unexpected acknowledged location")
        self.journal.acknowledge_checks(ids)

    async def scan_status(self, state, detail, log, reply=None):
        signature = (state, detail)
        if signature == self.last_scan:
            return
        self.last_scan = signature
        status = {"state": state, "detail": detail, "seed": self.plan["seed"],
                  "location": CHEST_NAME, "actor_hash": CHEST_HASH}
        if reply is not None:
            status["sample"] = {key: reply.get(key) for key in
                                ("build", "instance", "frame", "capabilities", "flags", "flags64")}
        temporary = self.status_path.with_suffix('.json.new')
        temporary.write_text(json.dumps(status, indent=2) + '\n', encoding='utf-8')
        temporary.replace(self.status_path)
        await log("Chest scanner: " + detail)

    async def tick(self, send, log):
        if not self.validated:
            return
        # Previously recorded checks can be resent even on the title screen.
        pending = self.journal.checks_packet()
        if pending and time.monotonic() - self.last_sent >= 2:
            await send(pending)
            self.last_sent = time.monotonic()
        try:
            fields = {"flags64":[CHEST_HASH]}
            if self.completion_flag is not None:fields["flags"]=[self.completion_flag]
            reply = await self.game.call("oot_ap_read", **fields)
        except Exception as error:
            detail = str(error).replace('\r', ' ').replace('\n', ' ')[:360]
            if "no result from Link" in detail:
                detail = "waiting for a gameplay update"
            await self.scan_status("waiting", "waiting for a readable save (" + detail + "). AP stays connected.", log)
            return
        if reply.get("build") != BUILD or "flags64" not in reply.get("capabilities", []):
            await self.scan_status("unsupported", "exact-build native64 bridge required; no check sent.", log, reply)
            return
        flags = reply.get("flags" if self.completion_flag is not None else "flags64")
        source = "saved chest-open marker" if self.completion_flag is not None else "native chest flag"
        if flags not in ([0], [1], [-1]) or any(type(v) is not int for v in flags):
            await self.scan_status("invalid", "invalid chest flag response; no check sent.", log, reply)
            return
        if flags == [-1]:
            await self.scan_status("unknown", source + " unavailable (-1); no check sent.", log, reply)
        elif flags == [0]:
            await self.scan_status("unopened", source + " is 0 (not marked yet).", log, reply)
        else:
            await self.scan_status("opened", source + " is 1 (opened).", log, reply)
            if self.journal.check(CHEST_ID):
                name = next(name for name, item in ITEMS.items() if item['id'] == self.plan['item'])
                self.notifications.add('check:' + str(CHEST_ID), name)
                await log("Checked: " + CHEST_NAME + ". Reward handled by the native chest.")
            pending = self.journal.checks_packet()
            if pending and time.monotonic() - self.last_sent >= 2:
                await send(pending)
                self.last_sent = time.monotonic()
        # No grant calls, ReceivedItems application, or StatusUpdate in this pilot.
