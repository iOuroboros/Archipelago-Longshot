"""New-save child castle story and short forest/moat acquisition routes."""
import hashlib
import json
from pathlib import Path
import struct

from .access_contract import require
from .quick_lessons import EXTRA, quick_reward
from .reward_events import editor_class, clone_parameters
from .starting_contract import validate_starting

END = 65535


def copy_award(editor, donor, index, continuation):
    """Inline the compiled Impa reward without loading Impa's cinematic scene."""
    translated = {END: continuation}
    def visit(i):
        if i in translated:
            return translated[i]
        event = donor.event(i)
        require(event['type'] in ('action','switch'), 'Unexpected action in shortened Impa reward')
        actor = donor.actors()[event['actor']]
        member = editor.system_actor(donor, actor['name'])
        params = clone_parameters(editor, donor, event['params'], {})
        if event['type']=='action':
            name = actor['actions'][event['action']]
            result = editor.add_action(member,editor.member(member,name),params,visit(event['next']))
        else:
            name = actor['queries'][event['query']]
            result = editor.add_switch(member,editor.member(member,name,True),params,
                                       [(value,visit(target)) for value,target,_ in event['cases']])
        translated[i] = result
        return result
    return visit(index)


def compile_castle(root, reader, outputs, inputs, plan, report):
    from evfl import Flow
    from .adult_start_sources import SOURCES as START
    from .reward_sources import SOURCES
    from .chest_marker import patch_sizes
    root=Path(root)
    qol=Path(__file__).resolve().parents[1]/'qol'
    hashes=json.loads((qol/'input-sha256.json').read_text())
    specs=json.loads((qol/'qol-event-patches.json').read_text())
    from qol_patches import apply_spec
    skip=plan['options'].get('skip_child_zelda',0)
    require(skip in (0,1) and skip==plan['slot_data'].get('skip_child_zelda',0),'Castle setting differs from slot data')
    changed={};growth={}
    def read(name):
        file=name+'.bfevfl.zs'
        path,=[p for d in ('Event/EventFlow','EventFlow') if (p:=root/d/file).is_file()]
        rel=path.relative_to(root).as_posix()
        stock=reader.decompress(path.read_bytes())
        sha=hashlib.sha256(stock).hexdigest()
        require(sha==(hashes.get(file) or SOURCES.get('EventFlow/'+file) or START.get('EventFlow/'+file) or EXTRA.get(name) or {'LinkSleepInBed':'bc6dcb21edbb48ca39c4433ba4e85e8451bc6ffca920b4e2eb80f910a6bbd420','Npc_Hylia_Impa_Child':'463ebe1712eecc26d34eae0a5a77342a6a44aaaf2515f2df8a9acacc42f73ad8'}.get(name)),
                'Castle source differs: '+name)
        inputs[rel]=sha
        return rel,stock,changed.get(rel) or (reader.decompress(outputs[rel]) if rel in outputs else stock)
    def put(rel,old,new):
        if new!=old:
            changed[rel]=new
            if len(new)>len(old):
                key=('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')
                growth[key]=growth.get(key,0)+len(new)-len(old)
    def set_entry(ed,label,index):
        ed.patches[ed.f.entry_points()[label][1]]=index
    def flag_action(ed, setter, flag, value, tail):
        actor=ed.system_actor(setter,'GameDataActor')
        return ed.add_action(actor,ed.member(actor,'EventTriggerSetGameDataBool'),
               clone_parameters(ed,setter,setter.event(29)['params'],{'GameDataName':flag,'Value':value}),tail)
    # Reuse the reviewed owl routes, including their native transport/arrival state.
    forest_owls=('Dm_HrlField_0005','Dm_HrlField_0010','Dm_LostWood_0000','Dm_LostWood_0010')
    for name in forest_owls:
        file=name+'.bfevfl.zs'
        spec=specs['owl_talks'][file]
        rel,stock,raw=read(file.split('.')[0])
        desired=apply_spec(stock,spec)
        if raw!=desired:
            require(raw==stock,'Unrecognized owl overlay: '+file)
            put(rel,raw,desired)

    rel,stock,raw=read('Dm_Kokiri_0155')
    routes=report.get('routes',{}).get(rel,[])
    if any(row['event']==51 for row in routes):
        put(rel,raw,quick_reward(raw,routes,51,()))
        rel,_,raw=read('Goto_HyruleCastle')
        ed=editor_class()(raw)
        # The bridge's trigger checks the played flag for the lead-in timeline.
        # Preserve it explicitly and use the real gift transition and field warp.
        _,_,setter=read('Defeat_Ganon');setter=Flow(setter)
        first=flag_action(ed,setter,'HavePlayedEvent.Dm_Kokiri_0150',True,7)
        set_entry(ed,'KokiriForest_ArriveLostWood',first)
        put(rel,raw,ed.build())
    rel,_,raw=read('DoorOfTime')
    ed=editor_class()(raw)
    # The dive interaction is the check. The post-event warp returns Link to shore.
    set_entry(ed,'DoorOfTime_GetOcarinaOfTime',5)
    require(ed.f.params(ed.f.event(5)['params'])['EventName']=='Dm_MelodyGet_Time','Moat gift changed')
    ed.set_next(32,184)
    put(rel,raw,ed.build())
    if skip:
        start=validate_starting(plan)
        counts={row['item']:row['count'] for row in start['items']}
        require(all(counts.get(name)==1 for name in ('Weird Egg',"Zelda's Letter")),
                'Castle skip requires the original egg and letter in starting inventory')
        rel,_,raw=read('OpeningEvent');ed=editor_class()(raw)
        _,_,setter=read('Defeat_Ganon');setter=Flow(setter)
        _,_,impa=read('Dm_MelodyGet_Zelda');impa=Flow(impa)
        require(any(row['location']=='Song from Impa' for row in report['compiled']),
                'No Impa placement for the castle skip')
        tail=copy_award(ed,impa,impa.entry_points()['EntryPoint0'][0],4)
        for name,value in [
                ('Talon_AfterWakeUp',True),('HyruleCastle_IsMalonAppear',False),
                ('IsMalonAppear_Market',False),('Npc_Hylia_Malon_Child_SeeTheCucco',True),
                ('HavePlayedEvent.Dm_MelodyGet_Zelda',True),('HavePlayedEvent.Dm_HrlField_0020',True),
                ('HavePlayedEvent.Dm_HrlCastle_0020',True),('HavePlayedEvent.Dm_HrlCastle_0050',True),
                ('HavePlayedEvent.Dm_HrlCastle_0060',True)]:
            tail=flag_action(ed,setter,name,value,tail)
        _,_,castle=read('Goto_HyruleCastle');castle=Flow(castle)
        _,_,door=read('DoorOfTime');door=Flow(door)
        steps=[(castle,3),(door,19)]
        # Adult starts can already have completed the Door of Time quest.
        progress=ed.system_actor(door,'ChallengeSystemActor')
        after=ed.add_action(progress,ed.member(progress,'EventExecuteProgressChallengeStep'),
                            clone_parameters(ed,door,door.event(0)['params'],{}),tail)
        guard=ed.system_actor(door,'GameDataActor')
        tail=ed.add_switch(guard,ed.member(guard,'EventQueryIsGameDataBoolExp',True),
                           clone_parameters(ed,door,door.event(18)['params'],
                                            {'GameDataName':'DoorOfTime_IsAfter_Step02_Exp'}),
                           [(0,tail),(1,after)])
        for source,i in reversed(steps):
            actor=ed.system_actor(source,'ChallengeSystemActor')
            tail=ed.add_action(actor,ed.member(actor,'EventExecuteProgressChallengeStep'),
                               clone_parameters(ed,source,source.event(i)['params'],{}),tail)
        require(ed.redirect(4,tail)>0,'Opening autosave not reachable')
        put(rel,raw,ed.build())
        # An existing skip-on save can settle a missed Impa check in ordinary
        # gameplay. The original lesson's intent/receipt gates also guard these
        # routes and leave the rest of each interaction intact.
        for name,label in [('LinkSleepInBed','EntryPoint0'),('Npc_Hylia_Impa_Child','Talk')]:
            rel,_,raw=read(name);ed=editor_class()(raw)
            old=ed.f.entry_points()[label][0]
            first=copy_award(ed,impa,impa.entry_points()['EntryPoint0'][0],old)
            set_entry(ed,label,first)
            put(rel,raw,ed.build())
        rel,_,raw=read('Goto_HyruleCastle');ed=editor_class()(raw)
        for label in ('Goto_HyruleCastle_AfterMalonAppear','Goto_HyruleCastle_AfterWakeUpTalon',
                      'Goto_HyruleCastle_MeetZelda','EggHatch','Goto_HyruleCastle_EntryMarket'):
            set_entry(ed,label,END)
        ed.set_next(169,87)  # Keep the field transition without restarting the castle quest.
        put(rel,raw,ed.build())
        rel,_,raw=read('Dm_SY_BancChange_EscapeDungeon');ed=editor_class()(raw)
        require(ed.f.params(ed.f.event(21)['params'])['ChallengeName']=='Goto_HyruleCastle','Forest quest handoff changed')
        ed.set_next(18,240)
        put(rel,raw,ed.build())
    dream=[row for row in report['compiled'] if row.get('deferred_until_waking')]
    if dream:
        # Never apply a permanent reward to the temporary rematch loadout.
        from .incoming_events import patch_program
        _,_,pouch=read('GetPouchContent');_,_,setter=read('Defeat_Ganon');_,_,query=read('DisplayShop')
        rel,_,raw=read('LinkSleepInBed');ed=editor_class()(raw)
        core=Flow(pouch)
        actor=ed.system_actor(core,'GameDataActor')
        def saved(flag,yes,no):
            return ed.add_switch(actor,ed.member(actor,'EventQueryIsGameDataBoolExp',True),
                clone_parameters(ed,core,core.event(16)['params'],{'GameDataName':flag+'_Exp'}),[(0,yes),(1,no)])
        programs=[]
        for row in dream:
            queued=row['flag']+'_Queued'
            reward=dict(row,effect=row['actor'],permit=queued,event='APD'+format(row['id'],'012x'))
            donor,route=patch_program(pouch,setter,query,reward,queued)
            programs.append((row,Flow(donor),route['intent']))
        def settle(tail):
            for row,program,intent in reversed(programs):
                grant=copy_award(ed,program,intent,tail)
                grant=saved(row['flag'],tail,saved(row['intent'],tail,grant))
                tail=saved(row['flag']+'_Queued',grant,tail)
            return tail
        # The regular world's wake-up and bed interaction also recover a
        # pickup queued on a previous session. Keep the original destination.
        for entry in ('BedBootEvent','EntryPoint0'):
            old=ed.f.entry_points()[entry][0]
            set_entry(ed,entry,settle(old))
        require(ed.f.params(ed.f.event(185)['params'])['InstanceName']=='ReturnFromDreamWorld',
                'Normal-world wake-up anchor changed')
        ed.set_next(185,settle(ed.f.event(185)['next']))
        put(rel,raw,ed.build())
    if growth:
        resource,=(root/'System/Resource').glob('ResourceSizeTable.*.zs')
        rel=resource.relative_to(root).as_posix()
        raw=reader.decompress(outputs[rel] if rel in outputs else resource.read_bytes())
        changed[rel]=patch_sizes(raw,growth,{})
    outputs.update({k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changed.items()})
    return dict(skip_child_zelda=bool(skip),owl_routes=len(forest_owls),events=sorted(changed))
