"""Atomically prepare generated collection rewards without touching the offline test."""
import hashlib,json,tempfile
from pathlib import Path
from .access_contract import BUILD,digest,require
from .collection_data import validate_plan,native_plan,LOCATIONS,markers
from .world_settings import compiler,verified_qol,plain_tree
from .collection_trial import write_json,ENV_FILE


def compile_outputs(romfs,plan,profile=None):
    native=native_plan(plan);_,outputs,source=verified_qol(profile);r=compiler().Reader(romfs);inputs={}
    from .shop_purchases import compile_shops
    from .reward_chests import compile_chests
    from .collectible_rewards import compile_collectibles
    from .reward_visuals import compile_visuals
    shops=compile_shops(romfs,r,outputs,inputs,native)
    chests=compile_chests(romfs,r,outputs,inputs,native)
    drops=compile_collectibles(romfs,r,outputs,inputs,native,refill_pots=True)
    rows=shops['compiled']+chests['compiled']+drops['compiled']
    require(not chests['pending'] and not drops['pending'] and {x['location'] for x in rows}==set(LOCATIONS),
            'Incomplete collection reward coverage')
    visuals=compile_visuals(romfs,r,outputs,[x for x in rows if x['category']!='chest'])
    from .save_layout import finalize
    finalize(romfs, r, outputs)
    return outputs,dict(plan_sha256=digest(plan),native_rewards=native['native_rewards'],compiled=rows,
                        visuals=visuals,pot_refills=True,runtime_verified=False,source_profile_sha256=digest(source))


def prepare(romfs,folder,plan,profile=None,settings=None):
    validate_plan(plan);folder=Path(folder);plain_tree(folder)
    if folder.exists():verify(folder,plan);return False
    outputs,report=compile_outputs(romfs,plan,profile)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='collection-seed-',dir=folder.parent) as tmp:
        stage=Path(tmp)/'prepared'
        for rel,raw in outputs.items():
            path=stage/'Profile/Access/romfs'/rel
            require(path.resolve().is_relative_to((stage/'Profile/Access/romfs').resolve()),'Unsafe collection resource path')
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        manifest=dict(schema=1,build=BUILD,collection_plan=digest(plan),report_sha256=digest(report),
                      files={p:hashlib.sha256(raw).hexdigest() for p,raw in outputs.items()})
        write_json(stage/'Profile/manifest.json',manifest);write_json(stage/'plan.json',plan);write_json(stage/'report.json',report)
        (stage/'native.env').write_text(ENV_FILE,encoding='utf-8');(stage/'user').mkdir()
        write_json(stage/'user/mods.json',dict(mods=[dict(id='local/Access',enabled=True)],cheats={}))
        if settings is not None:(stage/'user/longshot_options.ini').write_bytes(settings)
        verify(stage,plan);stage.rename(folder)
    return True


def verify(folder,plan):
    validate_plan(plan);folder=Path(folder);plain_tree(folder)
    require(json.loads((folder/'plan.json').read_text())==plan,'Prepared collection plan changed')
    m=compiler().verify_profile(folder/'Profile');report=json.loads((folder/'report.json').read_text())
    require(m.get('collection_plan')==digest(plan) and m.get('report_sha256')==digest(report) and
            report['plan_sha256']==digest(plan),'Collection profile belongs to another seed')
    require((folder/'native.env').read_text()==ENV_FILE,'Seed environment override changed')
    mods=json.loads((folder/'user/mods.json').read_text(encoding='utf-8-sig'))
    require([x.get('id') for x in mods.get('mods',[]) if x.get('enabled',True)]==['local/Access'] and not mods.get('cheats'),
            'Use only the prepared seed mod without cheats')
    return folder/'Profile'
