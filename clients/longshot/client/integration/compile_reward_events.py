"""Stage reviewed event rewards from an AP plan; never installs or launches them.

Run after native settings/QoL composition, with --profile-romfs pointing at that
staged profile. Output stays separate because full-world playback is not ready.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import argparse
import json
from pathlib import Path
from hookshot_ap.world_settings import compiler
from hookshot_ap.reward_compiler import compile_events


def stage(romfs,plan_path,output,profile=None,with_shops=None,allow_missing_vendor_text=False):
    if output.exists():raise ValueError('Output already exists; choose a new development staging folder')
    reader=compiler().Reader(romfs);plan=json.loads(plan_path.read_text(encoding='utf-8'))
    if any('vendor_price' in r for r in plan['placements']) and not allow_missing_vendor_text and not any((romfs/'Mals').glob('*.sarc.zs')):
        raise ValueError('Vendor dialogue needs the Mals language archives. Choose the complete game romfs folder.')
    outputs={p.relative_to(profile).as_posix():p.read_bytes() for p in profile.rglob('*') if p.is_file()} if profile else {}
    inputs={};shops=None
    from hookshot_ap.additional_features import compile_features
    features=compile_features(romfs,reader,outputs,inputs,plan)
    from hookshot_ap.ice_traps import compile_traps
    traps=compile_traps(romfs,reader,outputs,inputs,plan)
    if with_shops is None:with_shops=bool(plan.get('shops'))
    if with_shops:
        from hookshot_ap.shop_purchases import compile_shops
        shops=compile_shops(romfs,reader,outputs,inputs,plan)
    report=compile_events(romfs,reader,outputs,inputs,plan)
    from hookshot_ap.vendor_purchases import compile_vendors
    vendors=compile_vendors(romfs,reader,outputs,inputs,plan)
    report['vendors']=vendors
    report['compiled'].extend(vendors['compiled'])
    if features:report['additional_features']=features
    if traps:report['ice_traps']=traps
    from hookshot_ap.reward_chests import compile_chests
    chests=compile_chests(romfs,reader,outputs,inputs,plan)
    report['chests']=chests
    report['compiled'].extend(chests['compiled'])
    from hookshot_ap.dungeon_chests import compile_dungeon_chests
    dungeon_chests=compile_dungeon_chests(romfs,reader,outputs,inputs,plan,already_compiled={r['location'] for r in report['compiled']},allow_added_chests=False)
    report['dungeon_chests']=dungeon_chests
    report['compiled'].extend(dungeon_chests['compiled'])
    from hookshot_ap.collectible_rewards import compile_collectibles
    collectibles=compile_collectibles(romfs,reader,outputs,inputs,plan,refill_pots=True)
    report['collectibles']=collectibles
    report['compiled'].extend(collectibles['compiled'])
    from hookshot_ap.cow_rewards import compile_cows
    cows=compile_cows(romfs,reader,outputs,inputs,plan)
    report['cows']=cows
    report['compiled'].extend(cows['compiled'])
    if shops is not None:
        report['shops']=shops
        report['compiled'].extend(shops.get('compiled',[]))
    from hookshot_ap.world_displays import compile_displays
    report['displays']=compile_displays(romfs,reader,outputs,report['compiled'],plan=plan)
    from hookshot_ap.pickup_followup import compose as compose_pickups
    report['pickup_effects_and_delays']=compose_pickups(romfs,reader,outputs,report['compiled'])
    report.update(input_sha256=inputs,native_installable=False,runtime_verified=False)
    if 'native_victory' in plan:
        from hookshot_ap.full_checks_assets import compile_reporting
        report['reporting']=compile_reporting(romfs,reader,outputs,inputs,plan)
        report['input_sha256']=inputs
        if 'native_incoming' in plan:
            from hookshot_ap.incoming_events import compile_incoming
            incoming=compile_incoming(romfs,reader,outputs,inputs,plan)
            report['incoming_events']=incoming
            if incoming.get('pocket'):
                report['compiled'].append(incoming['pocket'])
            elif incoming.get('pocket_pending'):
                for row in report['pending']:
                    if row['location'] == "Link's Pocket":
                        row['reason']=incoming['pocket_pending']
    if 'native_starting' in plan:
        from hookshot_ap.bomb_use import compile_bomb_use
        report['bomb_use'] = compile_bomb_use(romfs, reader, outputs, inputs)
    completed={r['location'] for r in report['compiled']}
    report['pending']=[r for r in report['pending'] if r['location'] not in completed]
    if 'native_incoming' in plan:
        from hookshot_ap.full_plan_bridge import runtime_manifest
        report['runtime_manifest']=runtime_manifest(plan,report['compiled'])
    # Keep precise adapter failures instead of the generic unmapped-location text.
    reasons={r['location']:r for block in (chests,dungeon_chests,collectibles,cows,vendors) for r in block['pending']}
    report['pending']=[reasons.get(r['location'],r) for r in report['pending']]
    from hookshot_ap.castle_descent import compile_descent
    report["castle_descent"] = compile_descent(romfs, reader, outputs, inputs, plan)
    from hookshot_ap.light_arrow_key import compile_light_arrow_key
    report["light_arrow_key"] = compile_light_arrow_key(romfs, reader, outputs, inputs, plan, report)
    from hookshot_ap.save_layout import finalize as finalize_save_layout
    finalize_save_layout(romfs, reader, outputs)
    from hookshot_ap.area_intros import compile_intros
    report['area_intros'] = compile_intros(romfs,reader,outputs,inputs)
    from hookshot_ap.quick_lessons import compile_skips
    report['quick_lessons'] = compile_skips(romfs,reader,outputs,inputs,report)
    from hookshot_ap.child_castle import compile_castle
    report["child_castle"] = compile_castle(romfs,reader,outputs,inputs,plan,report)
    from hookshot_ap.gossip_hints import compile_hints
    report['gossip_hints'] = compile_hints(romfs, reader, outputs, plan)
    # Compile completely before writing; never replace a working profile.
    staging=output.with_name(output.name+'.preparing')
    if staging.exists():raise ValueError('Interrupted staging folder exists; preserve it for review')
    staging.mkdir(parents=True)
    for rel,raw in outputs.items():
        path=staging/'romfs'/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
    (staging/'reward-report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    staging.rename(output)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--romfs',required=True,type=Path);p.add_argument('--plan',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path);p.add_argument('--profile-romfs',type=Path)
    p.add_argument('--with-shops',action='store_true',default=None,help='Compile ordinary and paid shop assets; input profile must not already contain generated shop shelves')
    p.add_argument('--allow-missing-vendor-text',action='store_true',help='Offline asset audit with partial game inputs only')
    a=p.parse_args();r=stage(a.romfs,a.plan,a.output,a.profile_romfs,a.with_shops,a.allow_missing_vendor_text)
    print(f"Compiled {len(r['compiled'])} reward locations; {len(r['pending'])} placements pending other adapters.")
    print('Development assets only. Do not install over the working game. Native gameplay has not been verified.')
