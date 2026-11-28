"""Apply the existing quick-pickup QoL to prepared Temple Rewards test profiles."""
import argparse
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hookshot_ap.world_settings import compiler


def pickup_assets(romfs):
    api = compiler()
    assets, _, _ = api.make_outputs(romfs, {
        'forest_exit': 'vanilla', 'door_of_time': 'vanilla',
        'deku_tree': 'vanilla', 'quick_pickup': 'on',
    })
    return assets


def install(romfs, profile):
    mod = profile / 'mods' / 'AP Ocarina Test'
    if not (mod / 'reward-report.json').is_file():
        raise ValueError('Could not find the prepared AP Ocarina Test in ' + str(profile))
    outputs = pickup_assets(romfs)
    reader = compiler().Reader(romfs)
    missing = []
    for relative, data in outputs.items():
        target = mod / 'romfs' / relative
        if target.exists():
            if reader.decompress(target.read_bytes()) != reader.decompress(data):
                raise ValueError('Another edit already exists at ' + str(target))
        else:
            missing.append((target, data))

    # Stage each complete file on the destination volume. A retry after
    # interruption can reuse any identical file published by an earlier run.
    for target, data in missing:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / 'pickup.tmp'
            staged.write_bytes(data)
            staged.replace(target)
    return len(missing)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--romfs', type=Path, required=True)
    parser.add_argument('--profile', type=Path, required=True)
    args = parser.parse_args()
    try:
        count = install(args.romfs, args.profile)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'Stopped: {exc}\n')
    print(f'Quick pickups ready ({count} event files added). Use your usual Play command.')
