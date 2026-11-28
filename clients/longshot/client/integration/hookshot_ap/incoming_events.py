"""Compile immutable per-source incoming reward events, guarded by the saved binding.

A native event executes the effect and receipt in order. A lost request is never
replayed by the companion. Native scheduling/save atomicity still require playtests.
"""
import copy,hashlib,json,struct,binascii
from pathlib import Path
from .access_contract import require,digest
from .incoming_contract import validate_incoming
from .reward_compiler import resolve_reward

def programs(plan):
    rows=validate_incoming(plan)['placements'];result=[];pending=[]
    for row in rows:
        try:effect,amount=resolve_reward(row['item'],True)
        except ValueError:pending.append(row['item']);continue
        identity=digest(dict(seed=plan['seed'],slot=plan['slot'],contract=plan['native_rewards']['placements_sha256'],incoming=plan['native_incoming']['sha256'],row=row))
        prefix='LongshotAP_Incoming_'+identity[:32]
        result.append(dict(row,event='APD'+identity[:12],intent=prefix+'_Intent',flag=prefix+'_Receipt',permit=prefix+'_Permit',effect=effect,amount=amount))
    require(len({r['event'] for r in result})==len(result),'Incoming event-name collision')
    require(1+3*len(result)<=4096,'Incoming snapshot exceeds native capacity')
    return result,sorted(set(pending))

def pocket_program(plan):
    from .reward_compiler import receipt
    placements = [row for row in plan['placements'] if row['location'] == "Link's Pocket"]
    if not placements:
        return None
    require(len(placements) == 1, 'Duplicate starting reward')
    row = placements[0]
    require(row['id'] == 2120000001 and row['region'] == 'Menu', 'Unknown starting reward location')
    local = row['recipient'] == plan['slot']
    effect, amount = resolve_reward(row['item'], local)
    rec = receipt(plan, row)
    identity = digest(dict(seed=plan['seed'], slot=plan['slot'], pocket=rec['flag']))
    return dict(row, **rec, event='APD'+identity[:12], intent=rec['flag']+'_Intent',
                permit=rec['flag']+'_Permit', category='starting_reward', effect=effect, amount=amount,
                delivery='native_local' if local else 'remote_check_only', runtime_verified=False)


def patch_program(pouch,setter,query_data,row,bound):
    from evfl import Flow
    from .reward_events import editor_class,clone_parameters
    from .event_effects import emit_effect
    from .dungeon_items import event_grant
    from .dungeon_chest_story import rename
    ed=editor_class()(pouch);f=ed.f;s=Flow(setter);q=Flow(query_data)
    ga=ed.system_actor(s,'GameDataActor');pa=ed.system_actor(f,'PouchSystemActor')
    def mark(name,tail):return ed.add_action(ga,ed.member(ga,'EventTriggerSetGameDataBool'),
        clone_parameters(ed,s,s.event(29)['params'],{'GameDataName':name,'Value':True}),tail)
    def flag(name,yes,no):return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBoolExp',True),
        clone_parameters(ed,f,f.event(16)['params'],{'GameDataName':name+'_Exp'}),[(0,yes),(1,no)])
    def owned(name,yes,no):return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBool',True),
        clone_parameters(ed,q,q.event(24)['params'],{'GameDataName':name,'Index':-1}),[(0,yes),(1,no)])
    def give(actor,count,tail):return ed.add_action(pa,ed.member(pa,'EventTriggerAddOrRemovePouchContent'),
        clone_parameters(ed,f,f.event(0)['params'],{'Actor':actor,'Num':count,'IsGetEvent':False,
            'IsEquipDIrect':False,'IsSetMessageTargetActorName':False}),tail)
    done=mark(row['flag'],65535)
    effect=emit_effect(row['effect'],row['amount'],done,give,owned,lambda e,n:event_grant(ed,e,s,n))
    intent=mark(row['intent'],effect)
    start=flag(bound,flag(row['permit'],flag(row['flag'],65535,flag(row['intent'],65535,intent)),65535),65535)
    entry='GetPouchContentByActorName'
    original,_=f.entry_points()[entry]
    require(ed.redirect(original,start)>0,'Incoming event entry missing')
    raw=rename(ed.build(),row['event'])
    return raw,dict(guard=start,grant=effect,intent=intent,receipt=done,continuation=65535,entry=entry)

def compile_incoming(romfs,reader,outputs,inputs,plan):
    from .reward_sources import SOURCES
    from .collectible_sources import SOURCES as COMMON
    from .dungeon_chests import SOURCES as CHEST
    from .victory_client import marker_names
    from .reward_receipts import add_receipts
    from .collection_effects import validate_effect_fields
    from .chest_marker import patch_sizes
    from bymlw import loads,dumps
    from hashes import murmur3
    root=Path(romfs);rows,pending=programs(plan)
    meta=dict(programs=rows,pending=pending,native_installable=False,runtime_verified=False)
    try:
        pocket = pocket_program(plan)
    except ValueError as error:
        meta['pocket_pending'] = str(error)
        pocket = None
    if pocket:
        require(all(row['event'] != pocket['event'] for row in rows), 'Pocket event name collision')
        meta['pocket'] = pocket
        rows = [*rows, pocket]
    if not rows:return meta
    changes={};hashes={};growth={};added={};routes={}
    def read(rel,pin=None):
        original=reader.decompress((root/rel).read_bytes())
        if pin:require(hashlib.sha256(original).hexdigest()==pin,'Incoming source changed: '+rel)
        hashes[rel]=hashlib.sha256(original).hexdigest()
        return reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    def event(name):
        paths=[p for p in ('EventFlow/'+name+'.bfevfl.zs','Event/EventFlow/'+name+'.bfevfl.zs') if (root/p).is_file()]
        require(len(paths)==1,'Missing incoming donor '+name)
        return paths[0],read(paths[0],SOURCES.get('EventFlow/'+name+'.bfevfl.zs') or COMMON['EventFlow/'+name+'.bfevfl.zs'])
    pouch_rel,pouch=event('GetPouchContent');_,setter=event('Defeat_Ganon');_,query=event('DisplayShop')
    gd=next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix()
    original_gd=read(gd);validate_effect_fields(original_gd,[r['effect'] for r in rows])
    marks=[]
    for row in rows:
        for name in (row['intent'],row['flag'],row['permit']):marks.append(dict(flag=name,expression=name+'_Exp',hash=murmur3(name.encode())))
    changes[gd]=add_receipts(original_gd,marks);growth[gd.removesuffix('.zs')]=len(changes[gd])-len(original_gd)
    table=next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    budget=read(table);sizes=dict(struct.unpack_from('<II',budget,22+8*i) for i in range(struct.unpack_from('<I',budget,14)[0]))
    basepath=('Event/'+pouch_rel if pouch_rel.startswith('EventFlow/') else pouch_rel).removesuffix('.zs')
    base=sizes.get(binascii.crc32(basepath.encode()));require(base is not None,'Incoming event budget missing')
    registries={}
    for table_name in ('EventSetting','GameAnalyzedEventInfo'):
        rel='RSDB/'+table_name+'.Product.111.rstbl.byml.zs';raw=read(rel,CHEST[rel]);data,fmt=loads(raw)
        donors=[x for x in data if x['__RowId']=='Dm_SY_TreasureboxSmall'];require(len(donors)==1,'Incoming event registration donor changed')
        registries[table_name]=(rel,raw,data,fmt,donors[0])
    bound=marker_names(plan)[0]
    for row in rows:
        changed,route=patch_program(pouch,setter,query,row,bound);name=row['event']
        rel=pouch_rel.replace('GetPouchContent',name)
        require(rel not in outputs and not (root/rel).exists(),'Incoming event collision')
        changes[rel]=changed;routes[name]=route
        native=('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')
        added[native]=base+max(0,len(changed)-len(pouch))+65536
        for table_name,(_,_,data,_,donor) in registries.items():
            require(all(x['__RowId']!=name for x in data),'Incoming event registry collision')
            entry=copy.deepcopy(donor);entry['__RowId']=name
            if table_name=='EventSetting':
                entry['FlowchartFileName']='Work/Event/EventFlow/'+name+'.evfc';entry['EntryPointName']=route['entry']
            else:entry['SubFlowList']=[]
            data.append(entry)
    for rel,raw,data,fmt,_ in registries.values():
        data.sort(key=lambda row:row['__RowId'].encode())
        changed=dumps(data,**fmt);require(loads(changed)[0]==data,'Incoming registry roundtrip failed')
        changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
    changes[table]=patch_sizes(budget,growth,added)
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Incoming event compression failed')
    outputs.update(packed);inputs.update(hashes);meta['routes']=routes
    return meta
