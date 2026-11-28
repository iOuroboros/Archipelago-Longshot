"""Separate linked seed profile: local/remote pickups, refill pots and native enrollment."""
import hashlib,json,tempfile
from pathlib import Path
from .access_contract import BUILD,digest,require
from .linked_data import validate_plan,native_plan,LOCATIONS,markers
from .world_settings import compiler,verified_qol,plain_tree
from .collection_trial import write_json,ENV_FILE

NUT_UPGRADE='Nut-Capacity-v1'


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
    visuals=compile_visuals(romfs,r,outputs,[x for x in rows if x['category']!='chest'],allow_remote=True)
    add_remote_receipts(romfs,r,outputs,plan)
    from .save_layout import finalize
    finalize(romfs, r, outputs)
    return outputs,dict(plan_sha256=digest(plan),native_rewards=native['native_rewards'],compiled=rows,
                        visuals=visuals,pot_refills=True,nut_capacity_revision=1,runtime_verified=False,source_profile_sha256=digest(source))


def prepare(romfs,folder,plan,profile=None,settings=None):
    validate_plan(plan);folder=Path(folder);plain_tree(folder)
    if folder.exists():verify(folder,plan);return False
    outputs,report=compile_outputs(romfs,plan,profile)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='linked-seed-',dir=folder.parent) as tmp:
        stage=Path(tmp)/'prepared'
        for rel,raw in outputs.items():
            path=stage/'Profile/Access/romfs'/rel
            require(path.resolve().is_relative_to((stage/'Profile/Access/romfs').resolve()),'Unsafe collection resource path')
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        manifest=dict(schema=1,build=BUILD,linked_plan=digest(plan),report_sha256=digest(report),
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
    require(m.get('linked_plan')==digest(plan) and m.get('report_sha256')==digest(report) and
            report['plan_sha256']==digest(plan),'Collection profile belongs to another seed')
    require((folder/'native.env').read_text()==ENV_FILE,'Seed environment override changed')
    mods=json.loads((folder/'user/mods.json').read_text(encoding='utf-8-sig'))
    require([x.get('id') for x in mods.get('mods',[]) if x.get('enabled',True)]==['local/Access'] and not mods.get('cheats'),
            'Use only the prepared seed mod without cheats')
    upgraded=folder/NUT_UPGRADE
    if upgraded.exists():
        um=compiler().verify_profile(upgraded/'Profile')
        ur=json.loads((upgraded/'report.json').read_text())
        require(um.get('linked_plan')==digest(plan) and um.get('parent_manifest_sha256')==digest(m) and
                um.get('report_sha256')==digest(ur) and ur.get('nut_capacity_revision')==1 and
                ur.get('plan_sha256')==digest(plan),'Nut upgrade belongs to another profile')
        from .nut_recovery import verify_recovery
        return verify_recovery(folder,plan,upgraded/'Profile')
    return folder/'Profile'


def upgrade_nuts(romfs,folder,plan,profile=None):
    """Publish a new asset directory; never change save/journal/seed identity."""
    folder=Path(folder);active=verify(folder,plan)
    old_report=json.loads((folder/'report.json').read_text())
    if active!=folder/'Profile' or old_report.get('nut_capacity_revision')==1:return False
    before=json.loads((folder/'Profile/manifest.json').read_text())
    outputs,report=compile_outputs(romfs,plan,profile)
    allowed={r for r in outputs if r.startswith('System/Resource/ResourceSizeTable.')}
    for row in report['compiled']:
        if row['item'] not in ('Deku Nuts (5)','Deku Nuts (10)') or row['delivery']!='native_local':continue
        if row['category'] in ('pot','gold_skulltula'):allowed.add('Pack/Actor/'+row['pickup']+'.pack.zs')
        if row['category']=='shop':allowed.update(r for r in outputs if r.endswith('EventFlow/DisplayShop.bfevfl.zs'))
    require(set(outputs)==set(before['files']) and all(hashlib.sha256(raw).hexdigest()==before['files'][rel]
            for rel,raw in outputs.items() if rel not in allowed),
            'Nut upgrade would alter other rewards, QoL or save fields; nothing installed')
    require(report['native_rewards']==old_report['native_rewards'],'Nut upgrade changed reward identities')
    with tempfile.TemporaryDirectory(prefix='nut-upgrade-',dir=folder) as tmp:
        stage=Path(tmp)/'prepared'
        for rel,raw in outputs.items():
            path=stage/'Profile/Access/romfs'/rel
            require(path.resolve().is_relative_to((stage/'Profile/Access/romfs').resolve()),'Unsafe upgrade path')
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        manifest=dict(schema=1,build=BUILD,linked_plan=digest(plan),parent_manifest_sha256=digest(before),
            report_sha256=digest(report),files={rel:hashlib.sha256(raw).hexdigest() for rel,raw in outputs.items()})
        write_json(stage/'Profile/manifest.json',manifest);write_json(stage/'report.json',report)
        compiler().verify_profile(stage/'Profile');stage.rename(folder/NUT_UPGRADE)
    verify(folder,plan)
    return True


def add_remote_receipts(romfs,reader,outputs,plan):
    from .linked_data import remote_marker_names,remote_hashes
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    names=remote_marker_names(plan);hashes=remote_hashes(plan)
    rows=[dict(flag=n,expression=n+'_Exp',hash=h) for n,h in zip(names,hashes)]
    gd=next(k for k in outputs if k.startswith('GameData/'))
    table=next(k for k in outputs if k.startswith('System/Resource/ResourceSizeTable.'))
    raw=reader.decompress(outputs[gd]);changed=add_receipts(raw,rows)
    budgets=patch_sizes(reader.decompress(outputs[table]),{gd.removesuffix('.zs'):len(changed)-len(raw)},{})
    for rel,data in ((gd,changed),(table,budgets)):
        outputs[rel]=reader.zstd.ZstdCompressor(level=10).compress(data)
        require(reader.decompress(outputs[rel])==data,'Linked receipt compression failed')
