"""Prepare a separate, offline profile for testing both named Ocarinas from the fixed AP seed."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from compile_reward_events import stage
from courtyard_pickups import pickup_assets
from hookshot_ap.item_rules import compile_item_rules
from hookshot_ap.starting_inventory import compile_starting
from hookshot_ap.world_settings import compile_outputs, compiler


def prepare(romfs, plan_path, output, mod_name='AP Ocarina Test', *, preview_multiworld=False, public_seed=False):
    plan = json.loads(plan_path.read_text(encoding='utf-8-sig'))
    if output.exists():
        raise ValueError('Choose a fresh test folder to preserve the existing save')
    if not preview_multiworld and any(r['recipient'] != plan['slot'] for r in plan['placements']):
        raise ValueError('This offline test needs local single-player placements')
    assets, meta = compile_outputs(romfs, plan)
    assets.update(pickup_assets(romfs))
    reader = compiler().Reader(romfs)
    compile_item_rules(romfs, reader, assets, meta['inputs'])
    startup = compile_starting(romfs, reader, assets, meta['inputs'], plan)
    if public_seed:
        from hookshot_ap.native_stages import validate_plan_policy
        from hookshot_ap.wallet_refills import compile_refills
        from hookshot_ap.fountain_access import compile_fountain
        from hookshot_ap.fortress_access import compile_fortress
        from hookshot_ap.trial_doors import compile_trial_doors
        validate_plan_policy(plan)
        for stage_fn in (compile_refills, compile_fountain, compile_fortress, compile_trial_doors):
            stage_fn(romfs, reader, assets, meta['inputs'], plan)
    if not startup['compiled']:
        raise ValueError(', '.join(startup['pending']))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        base = root/'base'
        for name, contents in assets.items():
            target = base/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(contents)
        profile = root/'profile'
        mod = profile/'mods'/mod_name
        report = stage(romfs, plan_path, mod, profile=base)
        if report['pending']:
            raise ValueError('Pending native rewards: '+str(report['pending']))
        (profile/'user').mkdir()
        (profile/'user/mods.json').write_text(json.dumps({'mods':[{'id':'local/'+mod_name,'enabled':True}]}))
        if 'adult_start' in startup:
            (profile/'arrival.json').write_text(json.dumps(startup,indent=2)+'\n')
        profile.rename(output)
    print('Prepared the Longshot slot profile.' if public_seed else 'Prepared the offline Longshot test. Start a new game in the test profile.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('romfs','plan','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    prepare(args.romfs,args.plan,args.output)
