"""One-shot delayed delivery test for the existing Hookshot AP kit. No rebuild.
Place beside setup_ap.py. Commands: play, inspect, grant, status.
The grant command adds ONE Deku Nut, once per receipt file. Never auto-resends.
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import runpy
import os
import subprocess
import sys
import time

BUILD = "e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348"


class DeliveryError(RuntimeError):
    pass


def check_read(reply, identity=None):
    if reply.get("ap_protocol") != 1 or not reply.get("instance") or not reply.get("build"):
        raise DeliveryError("Invalid bridge identity")
    current = (reply["instance"], reply["build"])
    if identity is not None and current != identity:
        raise DeliveryError("Game process/build changed; outcome uncertain, do not resend")
    counts = reply.get("counts")
    if not isinstance(counts, list) or len(counts) != 1 or type(counts[0]) is not int or counts[0] < 0:
        raise DeliveryError("Invalid inventory response")
    return counts[0], current


async def grant_verified(game, before, name, amount, *, timeout=20, interval=0.25):
    """Caller must persist intent BEFORE calling. Only reads may be retried.
    Supports the existing protocol-1 host's premature 'grant not confirmed' reply.
    No transport failure or other refusal is interpreted as a confirmed delivery.
    Inventory deltas cannot prove causality if the player collects/uses items during this test.
    """
    count, identity = check_read(before)
    if type(amount) is not int or not 1 <= amount <= 99:
        raise DeliveryError("Invalid grant amount")
    expected = count + amount
    try:
        result = await game.call("oot_ap_grant", item=name, amount=amount)
    except Exception as error:
        # Exact legacy diagnostic, NOT a blanket swallowing of game/transport errors.
        match = re.fullmatch(r"Hookshot: grant not confirmed: before=(\d+) after=(\d+) status=(\d+); do not retry automatically", str(error))
        if not match or tuple(map(int, match.groups())) != (count, count, 2):
            raise DeliveryError("Grant outcome uncertain; do not resend: " + str(error)) from error
    else:
        if (result.get("ap_protocol") != 1 or
                (result.get("instance"), result.get("build")) != identity or
                result.get("before") != count or result.get("after") != expected):
            raise DeliveryError("Unexpected grant response; outcome uncertain, do not resend")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await asyncio.sleep(interval)
        try:
            result = await game.call("oot_ap_read", items=[name])
        except Exception as error:
            # Paused gameplay can time out; retry only the read, within the bounded window.
            if str(error) == "Hookshot: no result from Link's update; a grant's outcome may be uncertain, do not retry":
                continue
            raise DeliveryError("Verification interrupted; do not resend: " + str(error)) from error
        actual, _ = check_read(result, identity)
        if actual == expected:
            return {"ok": True, "delivery": "verified", "before": count, "after": actual,
                    "instance": identity[0], "build": identity[1], "frame": result.get("frame")}
        if actual != count:
            raise DeliveryError("Unexpected inventory change; outcome uncertain, do not resend")
    raise DeliveryError("Verification timed out. Receipt remains pending; do not resend")


def save_receipt(path, data, exclusive=False):
    if exclusive:
        with path.open("x", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
    else:
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["play", "inspect", "grant", "status"])
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    kit = args.kit.resolve()
    receipt = kit / "ap-delivery-test-receipt.json"
    if args.action == "status":
        print(receipt.read_text(encoding="utf-8") if receipt.exists() else "No delivery attempted with this helper.")
        return
    h = runpy.run_path(str(kit / "setup_ap.py"))
    if args.action == "play":
        _, tools = h["configuration"]()
        exe = h["OUTPUT"] / "hookshot.exe"
        saved = json.loads(h["BUILT"].read_text(encoding="utf-8"))
        h["require"](h["sha"](exe) == saved["exe_sha256"], "Test executable changed")
        env = h["child_environment"](tools)
        env.update(HOS_CONTROL=h["PIPE"], HOS_CONTROL_AP="rw")
        subprocess.Popen([str(exe)], cwd=h["OUTPUT"], env=env)
        print("Started Game-AP with delivery enabled. Use only the disposable test save.")
        return
    if args.action == "inspect":
        h["inspect"]()
        return
    if receipt.exists():
        raise DeliveryError("A delivery receipt already exists. No grant sent. Run 'status'; do not delete the receipt to retry.")
    m = runpy.run_path(str(kit / "source/scripts/hookshot_ap.py"))

    async def test():
        game = m["Game"](h["PIPE"])
        try:
            before = await game.call("oot_ap_read", items=["Item_DekuNut"])
            count, identity = check_read(before)
            if identity[1] != BUILD or count >= 20:
                raise DeliveryError("Wrong build or nut count at/above 20; nothing sent")
            record = {"state": "pending", "item": "Item_DekuNut", "amount": 1,
                      "before": count, "instance": identity[0], "build": identity[1]}
            save_receipt(receipt, record, exclusive=True)
            print("Sending ONE nut. Stay unpaused and do not collect or use nuts while verifying.", flush=True)
            result = await grant_verified(game, before, "Item_DekuNut", 1)
            save_receipt(receipt, dict(record, state="verified", result=result))
            print(json.dumps(result, indent=2))
        finally:
            game.close()
    asyncio.run(test())


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("STOPPED:", error, file=sys.stderr)
        print("No automatic retry. If a receipt exists, keep it and send the output.", file=sys.stderr)
        sys.exit(1)
