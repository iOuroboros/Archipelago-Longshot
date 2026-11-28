"""Private chest events for dungeon-specific rewards, preserving native opening.

The common chest flows are never changed globally. Every possible native grant
route in a private copy is replaced by the same saved receipt/intent gate. The
display actor supplies the model only; its current-dungeon grant is bypassed.
This stage remains gated pending native gameplay verification.
"""
import base64, binascii, copy, hashlib, json, struct
from pathlib import Path
from .access_contract import require
from .added_chests import insert_added_chest, add_open_states
from .trap_chests import trap_request, compile_actor as compile_trap_actor
from .dungeon_items import event_grant
from .reward_events import editor_class, clone_parameters
from .reward_compiler import receipt
from .dungeon_chest_story import rename, patch_story, route as story_route, SOURCES as STORY_SOURCES

FLOW_SITES={'Dm_SY_Treasurebox':(21,22,23,24,75,84),'Dm_SY_TreasureboxSmall':(45,86)}
SMALL_CLASSES=('Obj_TBox_A_01','Obj_TBox_A_01_NoBake','Obj_TBox_GlassTruth_A_01',
               'Obj_TBox_A_06','Obj_TBox_A_06_NoBake')
LARGE_CLASSES=('Obj_TBox_A_02','Obj_TBox_A_02_NoBake','Obj_TBox_A_03','Obj_TBox_A_03_NoBake')
CHEST_PACK_SOURCES={
    'Obj_TBox_A_01':'6790bc9916332f99dc5838783d09b63e375f64a15194bda0a976f9d515082824',
    'Obj_TBox_GlassTruth_A_01':'583cf41ddfab1b7878bc61993e161a84794a2a8c29a2e3d5abeb2fffe8e0d692',
    'Obj_TBox_A_06':'483a9877cc319d3d6ae25b0adc077186fca963336e761cb952da81e6d4eeb6af',
    'Obj_TBox_A_06_NoBake':'eeb7376f348e8080fed3e9c9d1eadce2ca9c4feeb16dbd0ed86356b95404b7b3',
}
SOURCES={
    'EventFlow/Dm_SY_Treasurebox.bfevfl.zs':'0eb2adedafabd2bf2db088988e9c049691813172f11190391af4e3820df3fed4',
    'EventFlow/Dm_SY_TreasureboxSmall.bfevfl.zs':'47e346b561e12ab826314c8ef4cdcd8f7caea9baf25c57d184c8abbc35531fde',
    'RSDB/EventSetting.Product.111.rstbl.byml.zs':'278a5a533991884058b102334f351184c92f523dbd4b8e5dcf29c2e008c16f73',
    'RSDB/GameAnalyzedEventInfo.Product.111.rstbl.byml.zs':'3675b4aeaf94e66baa581b1b20329195df20b97cf899e34e9383c86151f7fe00',
}


def chest_shape(actor,spec,model,event):
    """Return only reviewed instance overrides; never replace a chest's class.

    A_06 selects its display actor based on ownership of the vanilla item. Both
    branches must show the AP reward. Invisible chests retain their native AI,
    visibility and appearance gates. A_04 traps use a different actor interface
    and must not be treated as ordinary chests.
    """
    kind=actor['Gyaml'];d=actor.get('Dynamic',{})
    require(kind in SMALL_CLASSES+LARGE_CLASSES,'Unreviewed native chest class: '+kind)
    require('native_class' not in spec or kind==spec['native_class'],'Chest class no longer matches its location')
    require('room' not in spec or d.get('DefaultDungeonRoomIndex')==spec['room'],'Chest room no longer matches its location')
    require(d.get('Drop__DropActor')==spec['vanilla'],'Dungeon chest already changed')
    require(not d.get('Drop__DropTable') and not d.get('Drop__DropTableOverWrite'),
            'Chest drop-table routing is not supported')
    require(d.get('GetEventName')==spec.get('event'),'Unreviewed chest story event: '+str(d.get('GetEventName')))
    changes={'Drop__DropActor':model,'GetEventName':event}
    if kind in ('Obj_TBox_A_06','Obj_TBox_A_06_NoBake'):
        changes['Drop__DropActor_Substitute']=model
    return ('Dm_SY_TreasureboxSmall' if kind in SMALL_CLASSES else 'Dm_SY_Treasurebox'),changes


def patch_flow(raw,name,effect,rec,pouch_data,setter_data,*,query_data=None,amount=1,trap=False):
    from evfl import Flow
    ed=editor_class()(raw);f=ed.f;pouch=Flow(pouch_data);setter=Flow(setter_data)
    require(f.name in FLOW_SITES and len(name)==len(f.name),'Unsupported private chest flow')
    ga=ed.system_actor(setter,'GameDataActor')
    mark=ed.member(ga,'EventTriggerSetGameDataBool');query=ed.member(ga,'EventQueryIsGameDataBoolExp',True)
    def flag(value,yes,no):
        return ed.add_switch(ga,query,clone_parameters(ed,pouch,pouch.event(16)['params'],
                    {'GameDataName':value+'_Exp'}),[(0,yes),(1,no)])
    def set_flag(value,next_):
        return ed.add_action(ga,mark,clone_parameters(ed,setter,setter.event(29)['params'],
                    {'GameDataName':value,'Value':True}),next_)
    require(type(amount) is int and amount>0,'Invalid chest reward quantity')
    def give(actor,count,next_):
        pa=ed.system_actor(pouch,'PouchSystemActor');donor=pouch.event(0)
        require(pouch.actors()[donor['actor']]['actions'][donor['action']]=='EventTriggerAddOrRemovePouchContent','Chest pouch donor changed')
        return ed.add_action(pa,ed.member(pa,'EventTriggerAddOrRemovePouchContent'),
            clone_parameters(ed,pouch,donor['params'],{'Actor':actor,'Num':count,
                'IsGetEvent':False,'IsEquipDIrect':False,'IsSetMessageTargetActorName':False}),next_)
    def owned(name,yes,no):
        require(query_data is not None,'Chest acquisition flag query donor required')
        src=Flow(query_data);e=src.event(24)
        require(e['type']=='switch' and src.actors()[e['actor']]['queries'][e['query']]=='EventQueryIsGameDataBool','Chest ownership query changed')
        return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBool',True),
            clone_parameters(ed,src,e['params'],{'GameDataName':name,'Index':-1}),[(0,yes),(1,no)])
    def grant_effect(next_):
        if effect is None:return next_ # Remote reward: receipt only, no vanilla filler.
        from .collection_effects import with_initial_capacity
        if isinstance(effect,dict):return event_grant(ed,effect,setter,next_)
        if isinstance(effect,str):
            return with_initial_capacity(effect,give(effect,amount,next_),give,owned)
        require(isinstance(effect,list) and effect and amount==1,'Unsupported private chest effect')
        result=give(effect[0][1],1,next_)
        # The highest owned tier wins even when earlier acquisition flags are
        # absent (for example a starting upgrade); a max tier grants nothing.
        for i,(flag_name,actor) in enumerate(effect):
            yes=give(effect[i+1][1],1,next_) if i+1<len(effect) else next_
            result=owned(flag_name,yes,result)
        return result
    if trap:
        require(f.name=='Dm_SY_TreasureboxSmall' and f.entry_points()['TrapOpen'][0]==15,
                'Trap entry changed')
        for index,actor,action,next_ in ((15,'EventRequestActor','EventTriggerSetEventBool',14),
                                       (14,'Player_Event','EventPlayerPlayASForFlowchart',16),
                                       (16,'GameSystemActor','EventWait',65535)):
            e=f.event(index);a=f.actors()[e['actor']]
            require(e['type']=='action' and a['name']==actor and a['actions'][e['action']]==action and
                    e['next']==next_,'Trap opening sequence changed')
    if trap:
        # Native EventBool persists the open marker. Defer it until the AP
        # receipt; an interruption during the opening animation must not
        # consume an ungranted check. The trap keeps the same controller.
        signal=f.event(15)
        opened=ed.add_action(signal['actor'],signal['action'],signal['params'],65535)
        require(ed.redirect(15,14)>0,'Trap opening entry unreachable')
    routes=[]
    for index in ((16,) if trap else FLOW_SITES[f.name]):
        old=f.event(index);p=f.params(old.get('params',0))
        if trap:pass  # TrapOpen has no native item-grant node.
        elif old['type']=='action':
            require(f.actors()[old['actor']]['actions'][old['action']] in
                    ('EventGetDungeonMap','EventGetDungeonCompass','EventGetDungeonBossKey','EventGetDungeonSmallKey'),
                    'Native chest dungeon grant changed')
        else:
            require(old['type']=='subflow' and old['flowchart']=='GetPouchContent' and
                    old['entry'] in ('GetPouchContentByActorNameForTreasureBox','GetPouchContentByActorNameForShowPickUpWindow') and
                    p=={'ActorName':{'argument':'ContentName'}},'Native chest pouch grant changed')
        tail=opened if trap else old['next'];done=set_flag(rec['flag'],tail)
        grant=grant_effect(done)
        intent=set_flag(rec['intent'],grant)
        guard=flag(rec['flag'],tail,flag(rec['intent'],65535 if trap else tail,intent))
        start=ed.add_action(old['actor'],old['action'],old['params'],guard) if trap else guard
        require(ed.redirect(index,start)>0,'Unreachable chest grant route')
        routes.append(dict(original=index,guard=guard,grant=grant,intent=intent,receipt=done,continuation=tail))
    out=rename(ed.build(),name)
    return out,routes


def single_race_prize(raw, flag, chest_event):
    """Offer the first chest until claimed, then send finished runs to RetryCheck."""
    ed = editor_class()(raw)
    f = ed.f
    # Preserve the public race flow and its challenge ID. Redirect only the
    # first-prize chest transition into the generated, receipt-gated award.
    native = f.event(82)
    require(f.params(native['params'])['EventName'] == 'Dm_SY_Treasurebox' and native['next'] == 88,
            'Unexpected first-prize chest transition')
    target = ed.add_action(native['actor'], native['action'],
                           ed.params_like(82, {'EventName': chest_event}), native['next'])
    require(ed.redirect(82, target) == 2, 'Unexpected race chest open paths')
    result = f.entry_points()['Result'][0]
    donor = f.event(198)
    require(result == 196 and f.params(f.event(result)['params'])['GameDataName'] ==
            'MiniGame_DampeRace_ClearCount', 'Unexpected race result selector')
    require(f.params(f.event(144)['params'])['StepName'] == 'RetryCheck' and
            f.params(f.event(209)['params'])['Value'] == 'AppearHookShot',
            'Unexpected race result continuations')
    # Repeat the first chest offer if a player finished but left it behind.
    offer = ed.add_switch(donor['actor'], donor['query'], donor['params'], [(0, 207), (1, 197)])
    claimed = ed.add_switch(donor['actor'], donor['query'],
                            ed.params_like(198, {'GameDataName': flag}), [(0, 144), (1, offer)])
    require(ed.redirect(result, claimed) > 0, 'Race result is unreachable')
    show = f.event(94)
    require(f.actors()[show['actor']]['actions'][show['action']] == 'EventTriggerShowTimerUI'
            and ed.redirect(94, show['next']) == 1, 'Unexpected retry clock display')
    return ed.build()


def bindings():
    from .deku_data import LOCATIONS
    from .forest_overlay import MAPS
    result=json.loads(Path(__file__).with_name('dungeon_chest_bindings.json').read_text())
    for name,spec in LOCATIONS.items():
        if spec['category']!='chest' or 'Mido' in name:continue
        rel,(_,sha)=next((p,v) for p,v in MAPS.items() if v[0]==spec['group'])
        result[name]=dict(spec,map=rel,map_sha256=sha,evidence='existing chest pilot binding')
    overworld=json.loads(Path(__file__).with_name('overworld_chest_bindings.json').read_text())
    require(not set(result)&set(overworld),'Duplicate overworld chest binding')
    result.update(overworld)
    from .added_chests import definitions
    additions=definitions()
    require(not set(result)&set(additions),'Added chest duplicates an existing AP location')
    result.update(additions)
    result['KF Kokiri Sword Chest']['event']='Get_StoneOfForest_GetSword'
    return result


def compile_dungeon_chests(romfs,reader,outputs,inputs,plan,*,already_compiled=(),allow_added_chests=True):
    from .reward_contract import validate_rewards
    from .reward_receipts import add_receipts
    from .collection_effects import validate_effect_fields
    from .chest_marker import patch_sizes
    from bymlw import loads,dumps
    from hashes import murmur3
    validate_rewards(plan);root=Path(romfs);known=bindings();selected=[];pending=[]
    folder=Path(__file__).parent
    held=json.loads((folder/'dungeon_chest_identified_pending.json').read_text())
    unresolved=json.loads((folder/'dungeon_chest_unresolved.json').read_text())
    from .collection_effects import native_reward,reward_amount
    for row in plan['placements']:
        if row['location'] in already_compiled:continue
        if row['location'] not in known:
            if row['location'] in held:
                pending.append(dict(location=row['location'],reason=held[row['location']]['adapter_pending']))
            elif row['location'] in unresolved:
                pending.append(dict(location=row['location'],reason=unresolved[row['location']]['reason']))
            continue
        if 'addition' in known[row['location']]:
            if not allow_added_chests:
                pending.append(dict(location=row['location'],reason='Legacy placement used an inserted chest. Existing remake counterpart unconfirmed.'))
                continue
            from .dungeon_gates import requirement
            try:requirement(row['location'],plan.get('options',{}))
            except ValueError as error:
                pending.append(dict(location=row['location'],reason='native chest gate: '+str(error)));continue
        try:effect=native_reward(row['item'])
        except ValueError as error:
            if row['recipient']==plan['slot']:
                pending.append(dict(location=row['location'],reason=str(error)))
                continue
            # Foreign games can supply arbitrary item names. Reuse the chest's
            # display actor and route its contents to the server receipt only.
            effect=None
        rec=receipt(plan,row);rec['intent']=rec['flag']+'_Intent'
        selected.append((row,known[row['location']],effect,rec))
    if not selected:return dict(compiled=[],pending=pending,runtime_verified=False)
    changes={};hashes={};growth={};added={};compiled=[];events=[];marks=[]
    def read(rel,expected=None):
        original=reader.decompress((root/rel).read_bytes())
        if expected:require(hashlib.sha256(original).hexdigest()==expected,'Dungeon chest source changed: '+rel)
        hashes[rel]=hashlib.sha256(original).hexdigest()
        return reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    def event_path(name):
        paths=[p for p in ('EventFlow/'+name+'.bfevfl.zs','Event/EventFlow/'+name+'.bfevfl.zs') if (root/p).is_file()]
        require(len(paths)==1,'Missing dungeon chest event: '+name);return paths[0]
    from .collectible_sources import SOURCES as COMMON
    pouch=read(event_path('GetPouchContent'),COMMON['EventFlow/GetPouchContent.bfevfl.zs'])
    setter=read(event_path('Defeat_Ganon'),COMMON['EventFlow/Defeat_Ganon.bfevfl.zs'])
    query_data=read(event_path('DisplayShop'),COMMON['EventFlow/DisplayShop.bfevfl.zs'])
    paths=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'));require(len(paths)==1,'Missing dungeon event budgets')
    budget_rel=paths[0].relative_to(root).as_posix();budgets=read(budget_rel)
    sizes=dict(struct.unpack_from('<II',budgets,22+8*i) for i in range(struct.unpack_from('<I',budgets,14)[0]))
    tables={}
    for table in ('EventSetting','GameAnalyzedEventInfo'):
        rel='RSDB/'+table+'.Product.111.rstbl.byml.zs';raw=read(rel,SOURCES[rel]);data,meta=loads(raw)
        tables[table]=(rel,raw,data,meta)
    def register(source,current,blob,template,name,evname):
        newrel=source.replace(template,name)
        require(newrel not in outputs and newrel not in changes and not (root/newrel).exists(),'Private chest event collision')
        changes[newrel]=blob
        native_source=('Event/'+source if source.startswith('EventFlow/') else source).removesuffix('.zs')
        native_new=('Event/'+newrel if newrel.startswith('EventFlow/') else newrel).removesuffix('.zs')
        base=sizes.get(binascii.crc32(native_source.encode()))
        require(base is not None,'Missing original chest event budget')
        added[native_new]=base+max(0,len(blob)-len(current))+65536
        return newrel
    def registry(old_event,new_event,old_flow,new_flow,child=None):
        for table,(_,_,rows,_) in tables.items():
            donors=[x for x in rows if x['__RowId']==old_event]
            require(len(donors)==1 and all(x['__RowId']!=new_event for x in rows),'Chest event registry changed')
            entry=copy.deepcopy(donors[0]);entry['__RowId']=new_event
            if table=='EventSetting':entry['FlowchartFileName']='Work/Event/EventFlow/'+new_flow+'.evfc'
            else:
                entry['SubFlowList']=[new_flow if x==old_flow else x for x in entry.get('SubFlowList',[])]
                if child:
                    old,new=child
                    require(old in entry.get('ChildEventList',[]),'Chest child dependency missing')
                    entry['ChildEventList']=[new if x==old else x for x in entry['ChildEventList']]
            rows.append(entry)
    def story(original_event,identity,chest_event,depth=0):
        require(depth<3,'Unexpected nested chest wrapper')
        rows=tables['EventSetting'][2];match=[r for r in rows if r['__RowId']==original_event]
        require(len(match)==1,'Missing original chest wrapper registration')
        flow=match[0]['FlowchartFileName'].split('/')[-1].removesuffix('.evfc')
        require(flow in STORY_SOURCES,'Unreviewed chest wrapper flow: '+flow)
        expected=STORY_SOURCES[flow][0];_,nested=story_route(flow,original_event)
        target=chest_event if nested=='Dm_SY_Treasurebox' else story(nested,identity,chest_event,depth+1)
        source=event_path(flow);current=read(source,expected)
        token=hashlib.sha256((identity+original_event).encode()).hexdigest()
        # NaviChat has only eight characters. Use 35 bits there rather than a
        # four-character prefix followed by only 16 bits; still reject collisions.
        name=('P'+base64.b32encode(bytes.fromhex(token)).decode())[:len(flow)]
        evname='LongshotAP_Story_'+token[:24]
        blob,route=patch_story(current,name,target,event=original_event)
        register(source,current,blob,flow,name,evname);registry(original_event,evname,flow,name,(nested,target))
        events.append(dict(wrapper=original_event,file=source.replace(flow,name),route=route))
        return evname
    if any(s.get('adapter')=='trap' for _,s,_,_ in selected):
        compile_trap_actor(root,read,changes,growth,added,sizes,outputs)
    maps={}
    # Resolve every new actor against the original composed map before reward
    # adapters can change an anchor's class (notably the private trap chest).
    for _,spec,_,_ in selected:
        rel=spec['map']
        if rel not in maps:
            raw=read(rel,spec['map_sha256']);data,meta=loads(raw);maps[rel]=(raw,data,meta)
        if 'addition' in spec:insert_added_chest(maps[rel][1],spec)
    for row,spec,effect,rec in selected:
        rel=spec['map'];raw,data,meta=maps[rel]
        found=[a for a in data['Actors'] if str(a['Hash'])==spec['actor']]
        require(len(found)==1,'Dungeon chest actor missing or ambiguous');a=found[0]
        if a['Gyaml'] in CHEST_PACK_SOURCES:
            pack='Pack/Actor/'+a['Gyaml']+'.pack.zs'
            current=read(pack,CHEST_PACK_SOURCES[a['Gyaml']])
            require(hashlib.sha256(current).hexdigest()==CHEST_PACK_SOURCES[a['Gyaml']],
                    'Chest actor pack already modified: '+a['Gyaml'])
        model=spec['vanilla'] if effect is None else effect['model'] if isinstance(effect,dict) else effect if isinstance(effect,str) else effect[0][1]
        is_trap=spec.get('adapter')=='trap'
        request=trap_request(data,spec) if is_trap else None
        template='Dm_SY_TreasureboxSmall' if is_trap else chest_shape(a,spec,model,'')[0]
        original_event=a.get('Dynamic',{}).get('GetEventName')
        identity=hashlib.sha256(rec['flag'].encode()).hexdigest()
        name=('APC_'+identity)[:len(template)];evname='LongshotAP_Chest_'+identity[:24]
        source=event_path(template);current=read(source,SOURCES[source.removeprefix('Event/')])
        blob,routes=patch_flow(current,name,effect if row['recipient']==plan['slot'] else None,rec,pouch,setter,query_data=query_data,amount=reward_amount(row['item']),trap=is_trap)
        newrel=register(source,current,blob,template,name,evname)
        if original_event == 'MiniGame_DampeRace_OpenGoalTBox':
            registry(template, evname, template, name)
            flow_path = event_path('MiniGame_DampeRace')
            race = read(flow_path, '5fe48fc252614c7a977b8160f764512972fe32e9f08673161b434143685230dc')
            changes[flow_path] = single_race_prize(race, rec['flag'], evname)
            resource = ('Event/' + flow_path if flow_path.startswith('EventFlow/') else flow_path).removesuffix('.zs')
            growth[resource] = len(changes[flow_path]) - len(race)
            info, = [r for r in tables['GameAnalyzedEventInfo'][2] if r['__RowId'] == original_event]
            require(template in info['ChildEventList'], 'Missing race chest dependency')
            info['ChildEventList'].append(evname)
            outer = original_event
        elif original_event=='KokiriForest_TreasureBox_NaviChatOff':
            donor=next(r for r in tables['EventSetting'][2] if r['__RowId']==original_event)
            require(template=='Dm_SY_TreasureboxSmall' and donor['EntryPointName']=='Success_MidoHouse'
                    and donor['FlowchartFileName'].endswith('/'+template+'.evfc'),'Mido house entry changed')
            registry(original_event,evname,template,name)
            outer=evname
        else:
            registry('TrapTreasureBoxOpen' if is_trap else template,evname,template,name)
            outer=story(original_event,identity,evname) if original_event else evname
        if is_trap:
            from .trap_chests import PRIVATE_ACTOR
            a['Gyaml']=PRIVATE_ACTOR
            request['Dynamic']['RequestEventName']=outer
        else:
            _,overrides=chest_shape(a,spec,model,outer)
            a.setdefault('Dynamic',{}).update(overrides)
        for variant in spec.get('variants',[]):
            vrel=variant['map']
            if vrel not in maps:
                vraw=read(vrel,variant['map_sha256']);vdata,vmeta=loads(vraw);maps[vrel]=(vraw,vdata,vmeta)
            va=[x for x in maps[vrel][1]['Actors'] if str(x['Hash'])==variant.get('actor',spec['actor'])]
            require(len(va)==1 and va[0]['Gyaml']==a['Gyaml'] and
                    va[0].get('Dynamic',{}).get('Drop__DropActor')==spec['vanilla'] and
                    va[0]['Dynamic'].get('GetEventName')==original_event,'Chest age variant changed')
            _,overrides=chest_shape(va[0],spec,model,outer)
            va[0].setdefault('Dynamic',{}).update(overrides)
        compiled.append(dict(**row,category='chest',**rec,hash=murmur3(rec['flag'].encode()),
            delivery='native_local' if row['recipient']==plan['slot'] else 'remote_check_only',runtime_verified=False,reward_effect=effect if row['recipient']==plan['slot'] else None,amount=reward_amount(row['item']),
            added_actor='addition' in spec,access_equivalence_verified=False,
            presentation='native chest model for remote item' if effect is None else 'native trap chest opening; item model presentation pending' if is_trap else 'progressive base model; dynamic tier presentation pending' if isinstance(effect,list) else 'reward actor'))
        marks.extend(dict(flag=n,expression=n+'_Exp',hash=murmur3(n.encode())) for n in (rec['flag'],rec['intent']))
        events.append(dict(location=row['location'],file=newrel,routes=routes))
    for rel,raw,data,meta in tables.values():
        data.sort(key=lambda r:r['__RowId'].encode());changes[rel]=dumps(data,**meta)
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    for rel,(raw,data,meta) in maps.items():
        changes[rel]=dumps(data,**meta);require(loads(changes[rel])[0]==data,'Dungeon chest map roundtrip failed')
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs'));require(len(paths)==1,'Missing saved dungeon inventory')
    rel=paths[0].relative_to(root).as_posix();raw=read(rel)
    validate_effect_fields(raw,[e for _,_,e,_ in selected])
    with_open_states=add_open_states(raw,[s for _,s,_,_ in selected])
    changes[rel]=add_receipts(with_open_states,marks)
    growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    changes[budget_rel]=patch_sizes(budgets,growth,added)
    packed={p:reader.zstd.ZstdCompressor(level=10).compress(b) for p,b in changes.items()}
    require(all(reader.decompress(packed[p])==b for p,b in changes.items()),'Dungeon chest compression failed')
    # Gate compilation sees prepared reward receipts and added actors, but no
    # partial reward/map changes reach the caller if a gate fails validation.
    staged=dict(outputs);staged.update(packed)
    staged_inputs=dict(inputs);staged_inputs.update(hashes)
    from .dungeon_gates import compile_gates
    gates=compile_gates(root,reader,staged,staged_inputs,plan,compiled)
    outputs.update(staged);inputs.update(staged_inputs)
    return dict(compiled=compiled,pending=pending,events=events,gates=gates,runtime_verified=False,native_installable=False)
