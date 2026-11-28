"""Once-only AP reward at the uniquely identified Link's House cow milk event.

The native song/horse-record access paths remain unchanged. The first AP reward
does not require an empty bottle. Subsequent visits execute the original milk
flow, including its bottle checks. Other cows need per-instance event routing.
"""
import hashlib
from pathlib import Path
from .access_contract import require
from .reward_contract import validate_rewards
from .reward_compiler import receipt
from .collection_effects import native_reward,reward_amount,with_initial_capacity,validate_effect_fields
from .reward_events import editor_class,clone_parameters

LOCATION='KF Links House Cow'
FLOW='EventFlow/Animal_Cow.bfevfl.zs'
# Pinned source for the supported build; runtime gameplay remains unverified.
FLOW_SHA='c0fa850b1071775c479ef6bade3617cfb928eb56785ea741468a79876042cbe7'
MAP='Banc/KokiriForest/KokiriForest_Adult_Dynamic.bcett.byml.zs'
ACTOR='11142894434822030727'


def patch_cow(raw,row,pouch_data,setter_data,entry="PushToBottleMilk_LinkHouse"):
    from evfl import Flow
    ed=editor_class()(raw);f=ed.f;pouch=Flow(pouch_data);setter=Flow(setter_data)
    require(f.name=='Animal_Cow' and f.entry_points()['PushToBottleMilk_LinkHouse'][0]==136,'Cow milk entry changed')
    start, cases = {
        'PushToBottleMilk_LinkHouse': (136, [(0,46),(1,49)]),
        'PushToBottleMilk': (135, [(0,7),(1,13)]),
        'PushToBottleMilk_LinkHouse0': (106, [(0,108),(1,111)]),
    }[entry]
    require(f.entry_points()[entry][0] == start, 'Cow reward entry changed')
    old=f.event(start)
    require(old['type']=='switch' and f.actors()[old['actor']]['queries'][old['query']]==('EventQueryIsAnyBottleEmpty' if start==106 else 'EventQueryIsExistBottleTypeInPouch') and
            [(c,n) for c,n,_ in old['cases']]==cases,'Cow bottle gate changed')
    ga=ed.system_actor(setter,'GameDataActor');pa=ed.system_actor(pouch,'PouchSystemActor')
    def flag(name,yes,no):return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBoolExp',True),clone_parameters(ed,pouch,pouch.event(16)['params'],{'GameDataName':name+'_Exp'}),[(0,yes),(1,no)])
    def mark(name,nxt):return ed.add_action(ga,ed.member(ga,'EventTriggerSetGameDataBool'),clone_parameters(ed,setter,setter.event(29)['params'],{'GameDataName':name,'Value':True}),nxt)
    def give(actor,count,nxt):return ed.add_action(pa,ed.member(pa,'EventTriggerAddOrRemovePouchContent'),clone_parameters(ed,pouch,pouch.event(0)['params'],{'Actor':actor,'Num':count,'IsGetEvent':False,'IsEquipDIrect':False,'IsSetMessageTargetActorName':False}),nxt)
    def owned(name,yes,no):return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBool',True),clone_parameters(ed,f,f.event(35)['params'],{'GameDataName':name}),[(0,yes),(1,no)])
    done=mark(row['flag'],65535);effect=row['actor'];first=done
    if isinstance(effect,dict):
        from .dungeon_items import event_grant
        first=event_grant(ed,effect,setter,done)
    elif isinstance(effect,str):first=with_initial_capacity(effect,give(effect,row['amount'],done),give,owned)
    elif isinstance(effect,list):
        require(effect,'Empty progressive cow reward');first=give(effect[0][1],1,done)
        for i,(name,actor) in enumerate(effect):first=owned(name,give(effect[i+1][1],1,done) if i+1<len(effect) else done,first)
    else:require(effect is None,'Unknown cow reward effect')
    first=mark(row['intent'],first)
    guard=flag(row['flag'],start,flag(row['intent'],65535,first))
    require(ed.redirect(start,guard)==1,'Cow milk entry has unexpected callers')
    return ed.build(),dict(entry=guard,receipt=done,native_refill=start,first=first)


def compile_house(romfs,reader,outputs,inputs,plan):
    from bymlw import loads
    from .collectible_sources import SOURCES
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    from hashes import murmur3
    validate_rewards(plan);selected=[r for r in plan['placements'] if r['location']==LOCATION]
    if not selected:return dict(compiled=[],pending=[])
    require(len(selected)==1,'Duplicate cow location');source=selected[0]
    try:effect=native_reward(source['item']) if source['recipient']==plan['slot'] else None
    except ValueError as error:return dict(compiled=[],pending=[dict(location=LOCATION,reason=str(error))])
    root=Path(romfs);changes={};hashes={};growth={}
    def read(rel,sha=None):
        raw=reader.decompress((root/rel).read_bytes());actual=hashlib.sha256(raw).hexdigest()
        require(sha is None or actual==sha,'Cow input changed: '+rel);hashes[rel]=actual
        return reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    scene=loads(read(MAP))[0];actors=[a for a in scene['Actors'] if str(a['Hash'])==ACTOR]
    require(len(actors)==1 and actors[0]['Gyaml']=='Animal_Cow_LinkHouse' and actors[0]['Presence']==dict(FlagName='MiniGame_HorseRace_IsNewRecord',IsCheckLazy=False,IsNegation=False),'Link house cow identity/access changed')
    rec=receipt(plan,source);row=dict(**source,**rec,intent=rec['flag']+'_Intent',actor=effect,amount=reward_amount(source['item']),category='cow',delivery='native_local' if source['recipient']==plan['slot'] else 'remote_check_only',runtime_verified=False)
    flow_paths=[rel for rel in (FLOW,'Event/'+FLOW) if (root/rel).is_file()]
    require(len(flow_paths)==1,'Expected one cow event flow')
    flow_rel=flow_paths[0]
    raw=read(flow_rel,FLOW_SHA)
    require(hashlib.sha256(raw).hexdigest()==FLOW_SHA,'Cow event already modified; compose explicitly')
    def donor(name):
        canonical='EventFlow/'+name+'.bfevfl.zs'
        paths=[rel for rel in (canonical,'Event/'+canonical) if (root/rel).is_file()]
        require(len(paths)==1,'Expected one cow event donor: '+name)
        return read(paths[0],SOURCES[canonical])
    changes[flow_rel],route=patch_cow(raw,row,donor('GetPouchContent'),donor('Defeat_Ganon'))
    growth['Event/EventFlow/Animal_Cow.bfevfl']=len(changes[flow_rel])-len(raw)
    gd=next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix();raw=read(gd)
    validate_effect_fields(raw,[effect]);marks=[dict(flag=n,expression=n+'_Exp',hash=murmur3(n.encode())) for n in (row['flag'],row['intent'])]
    changes[gd]=add_receipts(raw,marks);growth[gd.removesuffix('.zs')]=len(changes[gd])-len(raw)
    table=next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    changes[table]=patch_sizes(read(table),growth,{})
    packed={p:reader.zstd.ZstdCompressor(level=10).compress(b) for p,b in changes.items()}
    require(all(reader.decompress(packed[p])==b for p,b in changes.items()),'Cow output roundtrip failed')
    outputs.update(packed);inputs.update(hashes)
    return dict(compiled=[row],pending=[],routes={LOCATION:route},original_milk_after_receipt=True,native_installable=False,runtime_verified=False)

def compile_cows(romfs,reader,outputs,inputs,plan):
    from .cow_sites import compile_field_cows
    work, source_hashes = dict(outputs), dict(inputs)
    house = compile_house(romfs,reader,work,source_hashes,plan)
    fields = compile_field_cows(Path(romfs),reader,work,source_hashes,plan)
    house['compiled'].extend(fields['compiled'])
    house['pending'].extend(fields['pending'])
    house.setdefault('routes',{}).update(fields['routes'])
    outputs.update(work)
    inputs.update(source_hashes)
    return house
