"""Connect the reviewed chest IDs to full-world AP placements.

Uses the same native open-signal markers as the passed pilot. It does not guess
Mido orientations or assign ambiguous chest actors. Remote/progressive/dungeon
items remain pending until their physical pickup adapters are implemented.
"""
import copy
import hashlib
from pathlib import Path
from .access_contract import require
from .reward_contract import validate_rewards
from .reward_compiler import ACTORS,receipt


def compile_chests(romfs,reader,outputs,inputs,plan):
    from .deku_data import LOCATIONS
    from .forest_overlay import MAPS,module_name,group_id
    from .chest_marker import TEMPLATE,INSTANCE,make_module,patch_sizes
    from .pilot_overlay import sword_wrapper,EXPECTED
    from .reward_receipts import add_receipts
    from bymlw import loads,dumps,U64
    from hashes import murmur3
    from evfl import Flow
    validate_rewards(plan);root=Path(romfs);changes={};growth={};added={};hashes={};compiled=[];pending=[]
    specs={n:s for n,s in LOCATIONS.items() if s['category']=='chest' and 'Mido' not in n}
    rows={r['location']:r for r in plan['placements']};selected={}
    for name,spec in specs.items():
        if name not in rows:continue
        row=rows[name]
        if row['recipient']!=plan['slot'] or row['item'] not in ACTORS:
            pending.append(dict(location=name,reason='physical remote/progressive/dungeon item adapter pending'));continue
        rec=receipt(plan,row);selected[name]=(spec,row,rec)
        compiled.append(dict(**row,category='chest',**rec,hash=murmur3(rec['flag'].encode()),
                             delivery='native_local',runtime_verified=False))
    if not compiled:return dict(compiled=[],pending=pending,runtime_verified=False)
    template=(root/TEMPLATE).read_bytes()
    for spec,row,rec in selected.values():
        rel='Logic/'+module_name(spec['actor'])+'.logic.module.ainb'
        require(rel not in outputs and not (root/rel).exists(),'Chest marker module collision')
        changes[rel]=make_module(template,module_name(spec['actor']),rec['flag']);added[rel]=len(changes[rel])
    for rel,(group,expected) in MAPS.items():
        applicable=[s for s in selected.values() if s[0]['group']==group]
        if not applicable:continue
        original=reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(original).hexdigest()==expected,'Original chest map changed')
        raw=reader.decompress(outputs.get(rel,(root/rel).read_bytes()));data,meta=loads(raw);before=copy.deepcopy(data)
        originals,_=loads(original)
        for spec,row,rec in applicable:
            candidates=[a for a in data['Actors'] if str(a['Hash'])==spec['actor']]
            require(len(candidates)==1,'Chest mapping missing or ambiguous');target=candidates[0]
            source=next(a for a in originals['Actors'] if str(a['Hash'])==spec['actor'])
            require(target==source,'Chest already edited; review composition before replacing its reward')
            require(target['Gyaml'] in ('Obj_TBox_A_01','Obj_TBox_A_02') and target['Dynamic']['Drop__DropActor']==spec['vanilla'],'Native chest reward differs')
            target['Dynamic']['Drop__DropActor']=ACTORS[row['item']]
            if 'event' in spec:
                require(target['Dynamic'].get('GetEventName')==spec['event'],'Named chest wrapper changed')
                del target['Dynamic']['GetEventName']
            groups=data.setdefault('AiGroups',[]);g=group_id(spec['actor'])
            require(all(int(x['Hash'])!=g for x in groups),'Chest group collision')
            groups.append(dict(Hash=U64(g),Logic='Logic/Module/AP_Forest/'+module_name(spec['actor'])+'.logic.module.ain',
                               References=[dict(Id=INSTANCE,Path=INSTANCE,Reference=U64(int(spec['actor'])))]))
        changed=dumps(data,**meta);decoded,_=loads(changed);require(decoded==data,'Chest map roundtrip failed')
        del decoded['AiGroups'][-len(applicable):]
        if 'AiGroups' not in before:del decoded['AiGroups']
        for spec,_,_ in applicable:
            idx=next(i for i,a in enumerate(decoded['Actors']) if str(a['Hash'])==spec['actor'])
            decoded['Actors'][idx]=next(a for a in before['Actors'] if str(a['Hash'])==spec['actor'])
        require(decoded==before,'Unrelated chest map fields changed')
        changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw);hashes[rel]=expected
    if 'KF Kokiri Sword Chest' in selected:
        paths=list(root.glob('**/Get_StoneOfForest.bfevfl.zs'));require(len(paths)==1,'Missing Kokiri sword wrapper')
        rel=paths[0].relative_to(root).as_posix();original=reader.decompress(paths[0].read_bytes())
        require(hashlib.sha256(original).hexdigest()==EXPECTED['Get_StoneOfForest.bfevfl.zs'],'Sword wrapper original differs')
        raw=reader.decompress(outputs.get(rel,paths[0].read_bytes()));f=Flow(raw)
        # Keep the existing QoL skip if already applied.
        if f.event(47)['next']==88:changed=sword_wrapper(raw)
        else:
            require(f.event(47)['next']==211,'Unreviewed sword wrapper composition');changed=raw
        changes[rel]=changed;growth[('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')]=len(changed)-len(raw)
        hashes[rel]=hashlib.sha256(original).hexdigest()
    for pattern,patch in [('GameData/GameDataList.Product.*.byml.zs',lambda raw:add_receipts(raw,compiled)),
                          ('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs',lambda raw:patch_sizes(raw,growth,added))]:
        paths=list(root.glob(pattern));require(len(paths)==1,'Missing chest resource: '+pattern)
        rel=paths[0].relative_to(root).as_posix();raw=reader.decompress(outputs.get(rel,paths[0].read_bytes()))
        changed=patch(raw);changes[rel]=changed
        if rel.startswith('GameData/'):growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
        hashes[rel]=hashlib.sha256(reader.decompress(paths[0].read_bytes())).hexdigest()
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) if k.endswith('.zs') else v for k,v in changes.items()}
    require(all((reader.decompress(packed[k]) if k.endswith('.zs') else packed[k])==v for k,v in changes.items()),'Chest compression failed')
    outputs.update(packed);inputs.update(hashes)
    return dict(compiled=compiled,pending=pending,resource_growth=growth,runtime_verified=False)
