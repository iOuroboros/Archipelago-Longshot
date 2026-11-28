"""Isolated native goal observer profile; never installs full-world randomization."""
import hashlib
import json
from pathlib import Path
import tempfile
from .access_contract import BUILD,digest,require,validate_plan
from .victory_contract import validate
from .world_settings import compiler,verified_qol,plain_tree
from .collection_trial import write_json
ENV_FILE='# Isolated victory observer: no extra runtime overrides.\n'


def compile_outputs(romfs,plan,profile=None):
    validate_plan(plan);validate(plan)
    _,outputs,source=verified_qol(profile);reader=compiler().Reader(romfs);inputs={}
    from .victory_marker import compile_victory
    report=compile_victory(romfs,reader,outputs,inputs,plan['goal'])
    from .victory_client import marker_names,hashes
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    names=marker_names(plan)
    rows=[dict(flag=n,expression=n+'_Exp',hash=h) for n,h in zip(names,hashes(names))]
    gd=next(k for k in outputs if k.startswith('GameData/'))
    table=next(k for k in outputs if k.startswith('System/Resource/ResourceSizeTable.'))
    before=reader.decompress(outputs[gd]);after=add_receipts(before,rows)
    budgets=patch_sizes(reader.decompress(outputs[table]),{gd.removesuffix('.zs'):len(after)-len(before)},{})
    for rel,data in ((gd,after),(table,budgets)):
        outputs[rel]=reader.zstd.ZstdCompressor(level=10).compress(data)
        require(reader.decompress(outputs[rel])==data,'Victory profile compression failed')
    report.update(scope='victory_observer_only',plan_sha256=digest(plan),source_profile_sha256=digest(source),
                  rewards_randomized=False,item_delivery=False,server_reporting_bound=True,
                  binding_gameplay_verified=False)
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    return outputs,report


def prepare(romfs,folder,plan,profile=None):
    folder=Path(folder);plain_tree(folder)
    if folder.exists():verify(folder,plan);return False
    outputs,report=compile_outputs(romfs,plan,profile)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='victory-profile-',dir=folder.parent) as tmp:
        stage=Path(tmp)/'prepared'
        for rel,raw in outputs.items():
            p=stage/'Profile/Access/romfs'/rel
            require(p.resolve().is_relative_to((stage/'Profile/Access/romfs').resolve()),'Unsafe victory resource path')
            p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        write_json(stage/'Profile/manifest.json',dict(schema=1,build=BUILD,victory_plan=digest(plan),
            report_sha256=digest(report),files={k:hashlib.sha256(v).hexdigest() for k,v in outputs.items()}))
        write_json(stage/'plan.json',plan);write_json(stage/'report.json',report)
        (stage/'native.env').write_text(ENV_FILE,encoding='utf-8')
        (stage/'user').mkdir();write_json(stage/'user/mods.json',dict(mods=[dict(id='local/Access',enabled=True)],cheats={}))
        verify(stage,plan);stage.rename(folder)
    return True


def verify(folder,plan):
    validate_plan(plan);validate(plan);folder=Path(folder);plain_tree(folder)
    require((folder/'native.env').read_text()==ENV_FILE,'Victory runtime environment changed')
    require(json.loads((folder/'plan.json').read_text())==plan,'Victory profile plan changed')
    manifest=compiler().verify_profile(folder/'Profile');report=json.loads((folder/'report.json').read_text())
    require(manifest.get('victory_plan')==digest(plan) and manifest.get('report_sha256')==digest(report) and
            report.get('scope')=='victory_observer_only' and report.get('plan_sha256')==digest(plan),
            'Victory profile identity differs')
    mods=json.loads((folder/'user/mods.json').read_text(encoding='utf-8-sig'))
    require([m.get('id') for m in mods.get('mods',[]) if m.get('enabled',True)]==['local/Access'] and not mods.get('cheats'),
            'Use only the isolated victory profile without cheats')
    return folder/'Profile'
