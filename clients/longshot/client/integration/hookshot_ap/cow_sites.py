"""Give each physical cow its own song route and first-reward receipt."""
import binascii
import copy
import hashlib
import json
import struct
from pathlib import Path
from .access_contract import require
from .cow_rewards import FLOW, FLOW_SHA, patch_cow
from .reward_compiler import receipt, resolve_reward
from .shop_shelves import component, TABLES, table_rows
from .native_resources import replace_pack_members

SITES = json.loads(Path(__file__).with_name('cow_sites.json').read_text())


def private_flow(raw, name, milk):
    """Split the chart-name pointer from the NPC's name and actor arguments."""
    from evfledit import FlowEditor
    ed=FlowEditor(raw)
    ptr=ed.string(name)
    patches={ed.fc+32:ptr}
    dictionary=struct.unpack_from('<Q',raw,0x30)[0]
    require(raw[dictionary:dictionary+8]==b'DIC \x01\x00\x00\x00' and
            struct.unpack_from('<I',raw,dictionary+24)[0]==0 and ord(name[-1]) & 1,
            'Private cow flow needs a compatible single-key chart dictionary')
    patches[dictionary+32]=ptr
    if milk:
        event=ed.f.event(44)
        params=event['params']
        require(event['entry']=='Cow_GiveMilk' and
                ed.f.params(params)['EventName']=='Animal_Cow_PushToBottleMilk','Cow song no longer requests milk')
        # Change precisely one scalar literal. The Actor identifier is a native
        # two-string argument and must retain both original pointers.
        for i in range(struct.unpack_from('<H',raw,params+2)[0]):
            val=struct.unpack_from('<Q',raw,params+16+i*8)[0]
            if raw[val]==5 and ed.f.s(struct.unpack_from('<Q',raw,val+16)[0])=='Animal_Cow_PushToBottleMilk':
                patches[val+16]=ed.string(milk)
        require(len(patches)==3,'Expected one cow milk event request')
    result=bytearray(ed.build())
    for pos,value in patches.items():struct.pack_into('<Q',result,pos,value)
    struct.pack_into('<I',result,16,ptr+2)
    from evfl import Flow
    f=Flow(result)
    require(f.name==name and f.actors()==ed.f.actors(),'Private cow flow changed participating actors')
    return bytes(result)


def clone_cow(raw,source,name,event):
    from bymlw import loads,dumps
    from reader import parse_sarc
    files=parse_sarc(raw)
    own='Actor/'+source+'.engine__actor__ActorParam.bgyml'
    gpt=component(files,own,'GameParameterTableRef')
    replace=component(files,gpt,'ReplaceEventParam')
    new={n:n.replace('/'+source+'.','/'+name+'.') for n in (own,gpt,replace)}
    require(len(set(new.values()) & set(files))==0,'Cow private component collision')
    additions={}
    for n in (own,gpt,replace):
        data,fmt=loads(files[n])
        if n==own:data['Components']['GameParameterTableRef']='?'+new[gpt]
        elif n==gpt:data['Components']['ReplaceEventParam']='?'+new[replace]
        else:
            require(data['EventName'].endswith('/Animal_Cow_GiveMilk.engine__event__EventSettingParam.gyml'),'Unknown cow song opener')
            data['EventName']='Work/Event/EventSetting/'+event+'.engine__event__EventSettingParam.gyml'
        additions[new[n]]=dumps(data,**fmt)
    return replace_pack_members(raw,{},additions),{new[n]:n for n in new}


def compile_field_cows(root, reader, outputs, inputs, plan):
    from bymlw import loads,dumps
    from hashes import murmur3
    from reader import parse_sarc
    from .chest_marker import patch_sizes
    from .reward_receipts import add_receipts
    from .collection_effects import validate_effect_fields
    from .reward_sources import SOURCES
    from .dungeon_chests import SOURCES as EVENT_TABLES
    from .collectible_sources import SOURCES as ACTOR_TABLES
    report=dict(compiled=[],pending=[],routes={})
    selected=[]
    for item in plan['placements']:
        if item['location'] not in SITES:continue
        local=item['recipient']==plan['slot']
        try:effect,amount=resolve_reward(item['item'],local)
        except ValueError as exc:
            report['pending'].append(dict(location=item['location'],reason=str(exc)))
            continue
        rec=receipt(plan,item)
        selected.append(dict(item,**rec,intent=rec['flag']+'_Intent',actor=effect,amount=amount,
                             category='cow',delivery='native_local' if local else 'remote_check_only',runtime_verified=False))
    if not selected:return report
    sources,changes,growth,added={},{},{},{}
    def read(rel,pin=None):
        original=reader.decompress((root/rel).read_bytes())
        sources[rel]=hashlib.sha256(original).hexdigest()
        require(pin is None or sources[rel]==pin,'Cow native source changed: '+rel)
        return reader.decompress(outputs[rel]) if rel in outputs else original
    def change(rel,old,new):
        growth[rel.removesuffix('.zs')]=len(new)-len(old)
        changes[rel]=new
    def eventrel(rel):
        return rel if (root/rel).exists() else 'Event/'+rel
    flow_rel=eventrel(FLOW)
    # Start from the pristine chart even when the shared house entry was patched.
    pristine=reader.decompress((root/flow_rel).read_bytes())
    require(hashlib.sha256(pristine).hexdigest()==FLOW_SHA,'Cow event source changed')
    sources[flow_rel]=FLOW_SHA
    pouch,setter=[read(eventrel(rel),SOURCES[rel]) for rel in ('EventFlow/GetPouchContent.bfevfl.zs','EventFlow/Defeat_Ganon.bfevfl.zs')]
    budget_rel=next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    budget=read(budget_rel)
    sizes=dict(struct.iter_unpack('<II',budget[22:22+8*struct.unpack_from('<I',budget,14)[0]]))
    def allocate(name,source,gain):
        require(name not in added,'Duplicate private cow resource')
        added[name]=sizes[binascii.crc32(source.encode())]+max(0,gain)+65536
    maps,regs,actors,marks={},{},[],[]
    for typ in ('EventSetting','GameAnalyzedEventInfo'):
        rel='RSDB/'+typ+'.Product.111.rstbl.byml.zs'
        raw=read(rel,EVENT_TABLES[rel]);data,fmt=loads(raw)
        regs[typ]=(rel,raw,data,fmt)
    for row in selected:
        spec=SITES[row['location']];source=spec['source'];generic=source=='Animal_Cow'
        ident=str(row['id'])
        chart='APCow'+ident+'w'
        opener='GiveMilk_'+source.removeprefix('Animal_Cow_') if not generic else 'APSong'+ident
        milk='APMilk'+ident if generic else None
        entry='PushToBottleMilk' if generic else 'PushToBottleMilk_LinkHouse0'
        blob,route=patch_cow(pristine,row,pouch,setter,entry)
        route['chart']=chart
        newrel=flow_rel.replace('Animal_Cow',chart)
        require(newrel not in outputs and not (root/newrel).exists(),'Private cow event collision')
        changes[newrel]=private_flow(blob,chart,milk)
        allocate('Event/EventFlow/'+chart+'.bfevfl','Event/EventFlow/Animal_Cow.bfevfl',len(changes[newrel])-len(pristine))
        for typ,(_,_,rows,_) in regs.items():
            index={v['__RowId']:v for v in rows}
            if generic:
                for new,old in ((opener,'Animal_Cow_GiveMilk'),(milk,'Animal_Cow_PushToBottleMilk')):
                    require(new not in index,'Cow registration collision')
                    clone=copy.deepcopy(index[old]);clone['__RowId']=new
                    if typ=='EventSetting':clone['FlowchartFileName']='Work/Event/EventFlow/'+chart+'.evfc'
                    elif new==opener:
                        children=clone['ChildEventList'];children[children.index('Animal_Cow_PushToBottleMilk')]=milk
                    rows.append(clone)
            elif typ=='EventSetting':
                original=index[opener]
                require(original['EntryPointName']==opener and original['FlowchartFileName'].endswith('/Animal_Cow.evfc'),'Gerudo cow opener changed')
                original['FlowchartFileName']='Work/Event/EventFlow/'+chart+'.evfc'
        actor='Animal_APCow'+ident
        pack='Pack/Actor/'+source+'.pack.zs';raw=read(pack,spec['pack_sha256'])
        if generic:
            rel='Pack/Actor/'+actor+'.pack.zs'
            require(rel not in outputs and not (root/rel).exists(),'Private cow actor collision')
            changes[rel],members=clone_cow(raw,source,actor,opener)
            allocate(rel[:-3],pack[:-3],len(changes[rel])-len(raw))
            old=parse_sarc(raw);new=parse_sarc(changes[rel])
            for path,parent in members.items():allocate(path,parent,len(new[path])-len(old[parent]))
            actors.append((actor,source,0))
        for instance in spec['instances']:
            rel=instance['map']
            if rel not in maps:
                raw=read(rel,instance['map_sha256']);data,fmt=loads(raw)
                maps[rel]=(raw,data,fmt)
            _,data,_=maps[rel]
            found=[a for a in data['Actors'] if str(a['Hash'])==instance['hash']]
            require(len(found)==1 and found[0]['Gyaml']==source and found[0]['Translate']==instance['position'],'Cow map identity changed')
            if generic:found[0]['Gyaml']=actor
        marks.extend(dict(flag=n,expression=n+'_Exp',hash=murmur3(n.encode())) for n in (row['flag'],row['intent']))
        report['compiled'].append(row);report['routes'][row['location']]=route
    for rel,(raw,data,fmt) in maps.items():
        if any(i['map']==rel for r in selected if SITES[r['location']]['source']=='Animal_Cow' for i in SITES[r['location']]['instances']):
            change(rel,raw,dumps(data,**fmt))
    for rel,raw,data,fmt in regs.values():
        data.sort(key=lambda x:x['__RowId'].encode())
        change(rel,raw,dumps(data,**fmt))
    if actors:
        for rel in TABLES[:2]:
            raw=read(rel,ACTOR_TABLES[rel]);change(rel,raw,table_rows(raw,rel,actors))
    gd=next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix()
    raw=read(gd);validate_effect_fields(raw,[r['actor'] for r in selected]);change(gd,raw,add_receipts(raw,marks))
    changes[budget_rel]=patch_sizes(budget,growth,added)
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Cow compression failed')
    outputs.update(packed);inputs.update(sources)
    return report
