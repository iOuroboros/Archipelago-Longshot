"""A saved Ganon-defeat receipt on the real final-boss death path.

Castle entry, Ganondorf, dream rematches and credits entry never set this flag.
Reporting it to AP still requires the full-world save-binding/client adapter.
"""
import copy
import hashlib
from pathlib import Path
from .access_contract import require
from .victory_contract import GANON_FLAG, MEDAL_FLAGS, contract

FLAG=GANON_FLAG
FLOW='EventFlow/Defeat_Ganon.bfevfl.zs'


def add_flag(data):
    from bymlw import loads,dumps
    from hashes import murmur3
    root,meta=loads(data);before=copy.deepcopy(root);h=murmur3(FLAG.encode())
    require(not any(isinstance(r,dict) and r.get('Hash')==h for rows in root['Data'].values()
                    if isinstance(rows,list) for r in rows),'Victory flag collision')
    rows=root['Data']['Bool'];templates=[r for r in rows if r['Hash']==murmur3(b'IsGet.Item_Boomerang')]
    require(len(templates)==1 and templates[0]['SaveFileIndex']==0 and templates[0]['ResetTypeValue']==8,
            'Victory saved-flag template changed')
    row=copy.deepcopy(templates[0]);row['Hash']=type(row['Hash'])(h);row['DefaultValue']=False;rows.append(row)
    out=dumps(root,**meta);decoded,_=loads(out)
    require(decoded==root,'Victory flag roundtrip failed')
    decoded['Data']['Bool'].pop();require(decoded==before,'Victory schema changed existing state')
    return out


def patch_flow(data):
    from evfl import Flow
    from evfledit import FlowEditor
    ed=FlowEditor(data);f=ed.f;actors=f.actors()
    require(f.name=='Defeat_Ganon','Unexpected final-boss flow')
    death=f.event(66);complete=f.event(27);dream=f.event(72)
    require(death['type']=='action' and actors[death['actor']]['name']=='Enemy_DungeonBoss_Ganon_SecondHalfBattle'
            and actors[death['actor']]['actions'][death['action']]=='EventTriggerDeathSignal'
            and death['next']==27,'Final Ganon death action changed')
    params=f.params(complete['params'])
    require(actors[complete['actor']]['actions'][complete['action']]=='EventExecuteProgressChallengeStep'
            and params['ChallengeName']=='Defeat_Ganon' and params['StepName']=='Complete'
            and complete['next']==39,'Final-boss quest completion changed')
    require(dream['type']=='switch' and actors[dream['actor']]['queries'][dream['query']]=='EventQueryIsDreamWorld'
            and [(v,n) for v,n,_ in dream['cases']]==[(0,71),(1,83)]
            and f.event(71)['entry']=='Rematch_Ganon_demo','Dream rematch isolation changed')
    template=f.event(29)
    require(actors[template['actor']]['name']=='GameDataActor' and
            actors[template['actor']]['actions'][template['action']]=='EventTriggerSetGameDataBool',
            'Victory flag action template changed')
    p=ed.params_like(29,{'GameDataName':FLAG,'Value':True})
    index=ed.add_action(template['actor'],template['action'],p,27)
    ed.set_next(66,index)
    out=ed.build();verify_patch(data,out)
    return out


def verify_patch(original,changed):
    from evfl import Flow
    import struct
    a=Flow(original);b=Flow(changed)
    require(b.n_events==a.n_events+1 and b.entry_points()==a.entry_points() and b.actors()==a.actors(),
            'Victory patch changed entries or actors')
    for i in range(a.n_events):
        old=bytearray(original[a.events_ptr+48*i:a.events_ptr+48*(i+1)])
        new=changed[b.events_ptr+48*i:b.events_ptr+48*(i+1)]
        if i==66:struct.pack_into('<H',old,10,a.n_events)
        require(bytes(old)==new,'Victory patch changed unrelated event: '+str(i))
        e=a.event(i)
        if 'params' in e:require(b.params(e['params'])==a.params(e['params']),'Existing event parameters changed')
    e=b.event(a.n_events)
    require(e['type']=='action' and e['next']==27 and
            b.params(e['params'])['GameDataName']==FLAG and
            b.params(e['params'])['Value']=={'type_code':3,'raw_u32':2147483649},
            'Victory receipt action is incorrect')
    require(b.event(66)['next']==a.n_events,'Victory receipt not linked to final death')


def verify_medals(root, reader, outputs):
    """Read existing saved award flags; never grant medals or rewrite rematches."""
    from evfl import Flow
    from bymlw import loads
    from hashes import murmur3
    path = Path(root)/'EventFlow/SubEvent_AllBossBattle.bfevfl.zs'
    if not path.is_file():
        path = Path(root)/'Event/EventFlow/SubEvent_AllBossBattle.bfevfl.zs'
    original = reader.decompress(path.read_bytes())
    require(hashlib.sha256(original).hexdigest() ==
            '0b4ce8deec0a067cc98d5311629b40e9953d3f9827b64e3ae83528805f9a74eb',
            'Unsupported rematch result flow')
    rel = path.relative_to(root).as_posix()
    require(reader.decompress(outputs.get(rel, path.read_bytes())) == original,
            'Rematch awards changed by another patch; review before using extended victory')
    f = Flow(original); actors = f.actors()
    routes = {'spiritual_stone': (260, 110, 3), 'five_sages': (261, 113, 5),
              'hero_of_time': (165, 112, 10)}
    for name, (award, timer, count) in routes.items():
        e = f.event(award); p = f.params(e['params'])
        require(actors[e['actor']]['name'] == 'GameDataActor' and
                actors[e['actor']]['actions'][e['action']] == 'EventTriggerSetGameDataBool' and
                p['GameDataName'] == MEDAL_FLAGS[name] and
                p['Value'] == {'type_code': 3, 'raw_u32': 2147483649} and e['next'] == 157,
                'Rematch award route changed')
        require(f.params(f.event(timer)['params'])['LastBossRushBossCount']['raw_u32'] == count,
                'Rematch boss count changed')
    gd = next(Path(root).glob('GameData/GameDataList.Product.*.byml.zs'))
    rows = loads(reader.decompress(outputs.get(gd.relative_to(root).as_posix(), gd.read_bytes())))[0]['Data']['Bool']
    for name in MEDAL_FLAGS.values():
        matches = [r for r in rows if r['Hash'] == murmur3(name.encode())]
        require(len(matches) == 1 and matches[0]['DefaultValue'] is False and
                matches[0]['SaveFileIndex'] == 0 and matches[0]['ResetTypeValue'] == 8,
                'Rematch completion must be an unchanged saved flag: '+name)
    return dict(flags=dict(MEDAL_FLAGS), source_sha256=hashlib.sha256(original).hexdigest(),
                saved=True, runtime_verified=False, unlock_logic_gameplay_verified=False)


def compile_victory(romfs,reader,outputs,inputs,goal='ganon'):
    from .chest_marker import patch_sizes
    from .victory_sources import SOURCES
    spec=contract(goal)
    root=Path(romfs);changes={};hashes={};growth={}
    medals=verify_medals(root,reader,outputs) if spec['medal_flags'] else None
    for canonical,patch in [(FLOW,patch_flow),('GameData',add_flag)]:
        paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs')) if canonical=='GameData' else list(root.glob(canonical))
        if not paths and canonical==FLOW:paths=list(root.glob('Event/'+canonical))
        require(len(paths)==1,'Missing victory resource: '+canonical)
        path=paths[0];rel=path.relative_to(root).as_posix();original=reader.decompress(path.read_bytes())
        require(hashlib.sha256(original).hexdigest()==SOURCES[rel.removeprefix('Event/')],'Unsupported victory input')
        raw=reader.decompress(outputs.get(rel,path.read_bytes()));changed=patch(raw)
        changes[rel]=changed;hashes[rel]=hashlib.sha256(original).hexdigest()
        budget_path=('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')
        growth[budget_path]=len(changed)-len(raw)
    tables=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables)==1,'Missing victory resource budget')
    rel=tables[0].relative_to(root).as_posix();original=reader.decompress(tables[0].read_bytes())
    changes[rel]=patch_sizes(reader.decompress(outputs.get(rel,tables[0].read_bytes())),growth,{})
    hashes[rel]=hashlib.sha256(original).hexdigest()
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Victory compression failed')
    outputs.update(packed);inputs.update(hashes)
    from hashes import murmur3
    return dict(flag=FLAG,hash=murmur3(FLAG.encode()),normal_ganon_only=True,contract=spec,medals=medals,
                runtime_verified=False,server_reporting_bound=False,save_after_credits_verified=False)
