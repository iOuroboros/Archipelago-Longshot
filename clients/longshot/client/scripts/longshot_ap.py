"""Launch a separately built Longshot AP game and its menu companion.

    python -I scripts/longshot_ap.py --game PATH_TO_AP_GAME --data PATH_TO_AP_DATA

The default companion connects read-only. The explicit remote_plan pilot enables
bounded indexed item delivery; DeathLink remains inactive. --profile reuses a
verified existing QoL overlay.
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration"))
from hookshot_ap.panel import serve_panel


def profile_path(path):
    root = path.resolve()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    from hookshot_ap.core import BUILD
    if manifest.get("schema") != 1 or manifest.get("build") != BUILD:
        raise ValueError("QoL profile is for a different game build")
    romfs = root / "Access/romfs"
    actual = {p.relative_to(romfs).as_posix() for p in romfs.rglob("*") if p.is_file()}
    if actual != set(manifest["files"]):
        raise ValueError("QoL profile has missing or unexpected files")
    for name, expected in manifest["files"].items():
        candidate = (romfs / name).resolve()
        if not candidate.is_relative_to(romfs.resolve()) or hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
            raise ValueError("QoL profile does not match its manifest")
    return root


async def launch(game_dir, data, profile=None, romfs=None, pipe_name=None, pilot_plan=None, completion_marker=None, remote_plan=None, diagnostic_memory=False, forest_plan=None, deku_plan=None, collection_plan=None, linked_plan=None, victory_plan=None, full_world=None):
    # Resolve dependencies before starting a game window.
    from websockets.asyncio.client import connect  # noqa: F401
    source = ROOT / "scripts/hookshot_ap.py"
    spec = importlib.util.spec_from_file_location("longshot_legacy_ap", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    exe = game_dir / ("longshot.exe" if os.name == "nt" else "longshot")
    if not exe.is_file():
        raise ValueError("Choose the separately built Longshot AP game folder")
    data.mkdir(parents=True, exist_ok=True)
    identifier = pipe_name or "longshot-ap-" + uuid.uuid4().hex
    if not identifier or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in identifier):
        raise ValueError("Invalid local bridge identifier")
    pipe = identifier if os.name == "nt" else str(data / (identifier + ".sock"))
    env = os.environ.copy()
    env.update(HOS_CONTROL=pipe, HOS_CONTROL_AP="ro")
    env.pop("HOS_CONTROL_MEM", None)
    env.pop("HOS_AP_REMOTE_PILOT", None)
    if sum(x is not None for x in (pilot_plan, remote_plan, forest_plan, deku_plan, collection_plan, linked_plan, victory_plan, full_world)) > 1:
        raise ValueError('Choose one integration profile')
    if full_world is not None:
        if profile is not None or not (data / 'mods').is_dir():
            raise ValueError('Full-world launch needs its own prepared mods and save directory')
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('HOS_', 'OOT_', 'RX_', 'HOOKSHOT_', 'LONGSHOT_', 'A64_'))}
        env.update(HOS_CONTROL=pipe, HOS_CONTROL_AP='rw', HOS_AP_FULL_EVENTS='1', HOS_AP_REMOTE_PILOT='1',
                   HOS_MODS=str(data/'mods'), HOS_OPTIONS_FILE=str(data/'user/longshot_options.ini'),
                   HOS_ENV_FILE=str(data/'native.env'))
    if victory_plan is not None:
        from hookshot_ap.victory_profile import verify
        prepared=verify(data,victory_plan)
        if profile is None or profile.resolve()!=prepared.resolve():
            raise ValueError('Victory observer requires its separate prepared profile')
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('HOS_','OOT_','RX_','HOOKSHOT_','LONGSHOT_','A64_'))}
        env.update(HOS_CONTROL=pipe,HOS_CONTROL_AP='rw',HOS_AP_REMOTE_PILOT='1',HOS_ENV_FILE=str(data/'native.env'))
    if linked_plan is not None:
        from hookshot_ap.linked_overlay import verify
        prepared=verify(data,linked_plan)
        if profile is None or profile.resolve()!=prepared.resolve():
            raise ValueError('Linked profile must match its seed and slot')
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('HOS_','OOT_','RX_','HOOKSHOT_','LONGSHOT_','A64_'))}
        env.update(HOS_CONTROL=pipe,HOS_CONTROL_AP='rw',HOS_AP_REMOTE_PILOT='1',HOS_ENV_FILE=str(data/'native.env'))
    if collection_plan is not None:
        from hookshot_ap.collection_overlay import verify
        prepared=verify(data,collection_plan)
        if profile is None or profile.resolve()!=prepared.resolve():
            raise ValueError('Collection profile must match its seed')
        # Explicit environment policy: no inherited cheats, memory writes or old overlays.
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('HOS_','OOT_','RX_','HOOKSHOT_','LONGSHOT_','A64_'))}
        env.update(HOS_CONTROL=pipe,HOS_CONTROL_AP='ro',HOS_ENV_FILE=str(data/'native.env'))
    if deku_plan is not None:
        from hookshot_ap.deku_data import validate_plan as validate_deku
        validate_deku(deku_plan)
    if forest_plan is not None:
        from hookshot_ap.forest_data import validate_plan as validate_forest
        validate_forest(forest_plan)
    if remote_plan:
        from hookshot_ap.remote_data import validate_plan
        validate_plan(remote_plan)
        env.update(HOS_CONTROL_AP='rw', HOS_AP_REMOTE_PILOT='1')
    if diagnostic_memory:
        if not remote_plan:raise ValueError('Read-only diagnostics require the isolated remote profile')
        env.update(HOS_CONTROL_MEM='ro', HOS_CONTROL_AP='ro')
    if pilot_plan or remote_plan or forest_plan or deku_plan or collection_plan or linked_plan or victory_plan:
        env["HOS_OPTIONS_FILE"] = str(data / "user/longshot_options.ini")
    if profile:
        env["HOS_MODS"] = str(profile_path(profile))
        env.pop("HOS_FS_OVERLAY", None)
    command = [str(exe), "--user", str(data / "user")]
    if romfs is not None:
        romfs = romfs.resolve()
        if not romfs.is_dir():
            raise ValueError("Original extracted romfs folder is missing; restore it before playing")
        command += ["--romfs", str(romfs)]
    process = subprocess.Popen(command, cwd=game_dir, env=env)
    pilot = None
    reader = None
    bridge = None
    deadline = time.monotonic() + 90
    try:
        while process.poll() is None:
            try:
                bridge = module.Game(pipe)
                await bridge.call("ap_panel_poll")
                break
            except Exception:
                if bridge:
                    bridge.close()
                    bridge = None
                if time.monotonic() >= deadline:
                    raise RuntimeError("AP menu bridge did not start. Confirm this game was built from the AP branch.")
                await asyncio.sleep(0.25)
        if bridge:
            if full_world is not None:
                from hookshot_ap.full_checks import FullWorldClient
                from hookshot_ap.reader import FullWorldReader
                reader = FullWorldReader(module.Game(pipe))
                pilot = FullWorldClient(*full_world, data, reader)
            elif victory_plan is not None:
                from hookshot_ap.victory_client import VictoryClient
                from hookshot_ap.reader import VictoryReader
                reader=VictoryReader(module.Game(pipe))
                pilot=VictoryClient(victory_plan,data,reader)
            elif linked_plan is not None:
                from hookshot_ap.linked_client import LinkedClient
                from hookshot_ap.reader import RemoteReader
                reader=RemoteReader(module.Game(pipe))
                pilot=LinkedClient(linked_plan,data,reader)
            elif collection_plan is not None:
                from hookshot_ap.collection_client import CollectionClient
                from hookshot_ap.reader import PilotReader
                reader=PilotReader(module.Game(pipe))
                pilot=CollectionClient(collection_plan,data,reader)
            elif deku_plan is not None:
                from hookshot_ap.deku import DekuEquipment
                from hookshot_ap.reader import PilotReader
                reader = PilotReader(module.Game(pipe))
                pilot = DekuEquipment(deku_plan, data, reader)
            elif forest_plan is not None:
                from hookshot_ap.forest import ForestSlice
                from hookshot_ap.reader import PilotReader
                reader = PilotReader(module.Game(pipe))
                pilot = ForestSlice(forest_plan, data, reader)
            elif remote_plan and not diagnostic_memory:
                from hookshot_ap.remote import RemotePilot
                from hookshot_ap.reader import RemoteReader
                reader=RemoteReader(module.Game(pipe))
                pilot=RemotePilot(remote_plan,data,reader)
            elif pilot_plan:
                from hookshot_ap.pilot import ChestPilot
                from hookshot_ap.reader import PilotReader
                reader = PilotReader(module.Game(pipe))
                pilot = ChestPilot(pilot_plan, data, reader)
                if completion_marker is not None:
                    from hookshot_ap.pilot import COMPLETION_MARKER
                    if completion_marker != COMPLETION_MARKER:raise ValueError("Unsupported chest completion marker")
                    pilot.completion_flag = completion_marker["hash"]
            print("Full-world public test. Connect in the Archipelago tab. Save, use /bind, save again and restart when prompted." if full_world is not None else
                  "VICTORY OBSERVER ONLY: vanilla rewards, no item delivery or check reporting. Connect, save, /bind, then save and restart. This is not the full randomizer." if victory_plan else
                  "Linked collections: connect, save, /bind, then save and restart. Two remote items per slot; no DeathLink or Ganon completion." if linked_plan else
                  "Generated collection seed: ten local checks. Connect in the AP tab; pots refill normally after completion. No remote delivery or victory reporting in this milestone." if collection_plan else
                  "Deku equipment: 11 chests, Gohma heart, 4 pots and 3 native token checks. Native local rewards; no DeathLink or victory reporting." if deku_plan else
                  "Forest/Deku slice: eight shuffled local chests. Connect in the AP tab. No DeathLink or victory reporting." if forest_plan else
                  "Read-only save diagnostic: load the existing test save; do not bind. AP delivery is disabled." if diagnostic_memory else
                  "Remote item pilot: use the Archipelago tab; /bind enrolls the isolated test save. DeathLink inactive." if remote_plan else
                  "Use the Archipelago tab. Chest pilot: native local reward; remote delivery and DeathLink unavailable." if pilot else "Use the Archipelago tab in the game's settings. Native item delivery and DeathLink remain unavailable.")
            await serve_panel(bridge, lambda: process.poll() is not None, pilot=pilot)
    finally:
        try:
            if reader: await reader.close()
        finally:
            try:
                if pilot: pilot.close()
            finally:
                if bridge:
                    bridge.close()
        # Keep the public session lock until the game's save handles are closed.
        if full_world is not None and process.poll() is None:
            print('AP companion stopped. Save and close the game before relaunching.', flush=True)
            await asyncio.to_thread(process.wait)
        # A companion error must not force-close a game with unsaved progress.


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game", required=True, type=Path)
    p.add_argument("--data", required=True, type=Path)
    p.add_argument("--profile", type=Path)
    p.add_argument("--romfs", type=Path, help="existing extracted assets for a romfs-in-place build")
    args = p.parse_args()
    try:
        asyncio.run(launch(args.game.resolve(), args.data.resolve(), args.profile, args.romfs))
    except KeyboardInterrupt:
        print("AP companion stopped; the game was not force-closed.")
    except (ValueError, RuntimeError, OSError) as error:
        print("AP launcher stopped:", error, file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
