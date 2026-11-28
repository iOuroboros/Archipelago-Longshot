"""Compose the first sword draw and Rauru reward with the generated slot."""
import hashlib
from .access_contract import require
from .adult_start_sources import SOURCES
from .era_swords import EQUIPMENT, patch as patch_equipment
from .reward_events import clone_parameters, editor_class, patch_event_rewards

DRAW = 'DoorOfTime'
MOVIE = 'Dm_TimeTemple_0030'
OPENING = 'OpeningEvent'
MODEL_HASH = '776da741b96851757848068c8fdf7923bfc7c78aa281770b5bcd7fb666bcebc7'


def first_draw(data, name):
    from evfl import Flow, links
    ed = editor_class()(data)
    flow = ed.f
    indexes = (57,) if name == DRAW else (60,209)
    for index in indexes:
        event = flow.event(index)
        params = flow.params(event['params'])
        if index == 57:
            require(flow.actors()[event['actor']]['actions'][event['action']] ==
                    'EventTriggerAddOrRemovePouchContent' and params['Actor']=='Weapon_Sword_Master' and
                    params['Num']['raw_u32']==1 and event['next']==45,'First sword grant changed')
        elif index == 60:
            require((event['flowchart'],event['entry'],params['ActorName'])==
                    ('GetPouchContent','DisplayGetByActorName','Weapon_Sword_Master'),'Sword popup changed')
        else:
            require(flow.actors()[event['actor']]['actions'][event['action']]=='EventTriggerZeldaNotesRequestSendDailyScreenShot'
                    and params['TargetID']=='Weapon_Sword_Master','Sword capture changed')
        ed.redirect(index,event['next'])
    changed = ed.build()
    require(not set(indexes).intersection(t for _,t,_ in links(Flow(changed))),'Unremoved vanilla sword grant or popup')
    return changed


def adult_gift(data, row, pouch, setter, query):
    from evfl import Flow
    ed = editor_class()(data)
    flow, donor = ed.f, Flow(pouch)
    require(flow.n_events>29 and flow.event(2)['next']==4,'Prepare the adult courtyard settings before compiling its reward')
    actor = ed.system_actor(donor,'PouchSystemActor')
    action = ed.member(actor,'EventTriggerAddOrRemovePouchContent')
    params = clone_parameters(ed,donor,donor.event(0)['params'],{'Actor':'Item_Medal_Light','Num':1,
        'IsGetEvent':False,'IsEquipDIrect':False,'IsSetMessageTargetActorName':False})
    gift = ed.add_action(actor,action,params,2)
    # Only the final courtyard arrival action precedes the saved opening marker.
    callers = [e for e in flow.events() if e.get('next')==2 and e['i']>=29]
    require(len(callers)==1,'Adult opening reward attachment changed')
    ed.set_next(callers[0]['i'],gift)
    binding = dict(event=gift,vanilla='Item_Medal_Light',actor='Item_Medal_Light',amount=1,
                   **{k:row[k] for k in ('flag','intent','expression')})
    changed,routes = patch_event_rewards(ed.build(),[binding],pouch,setter,query_data=query)
    return changed,routes


def compile_temple(root, reader, outputs, changes, growth, hashes, plan, compiled, pouch, setter, query):
    if plan['slot_data'].get('longshot',{}).get('temple_rewards') != 1:
        return {}
    shuffle = plan['options']['shuffle_master_sword']
    require(shuffle in (0,1) and shuffle == plan['slot_data']['shuffle_master_sword'],'Master Sword slot option mismatch')
    gifts = [r for r in compiled if r['location']=='Gift from Rauru']
    require(len(gifts)==1 and gifts[0]['item']=='Light Medallion' and gifts[0]['recipient']==plan['slot']
            and gifts[0]['locked'],'Rauru requires the local Light Medallion')
    routes={}
    def edit(name, transform):
        paths=[p for prefix in ('EventFlow','Event/EventFlow') if (p:=root/prefix/(name+'.bfevfl.zs')).is_file()]
        require(len(paths)==1,'Missing native temple chart '+name)
        p=paths[0]; rel=p.relative_to(root).as_posix()
        original=reader.decompress(p.read_bytes())
        expected = MODEL_HASH if name==MOVIE else SOURCES['EventFlow/'+name+'.bfevfl.zs']
        require(hashlib.sha256(original).hexdigest()==expected,'Temple chart revision changed: '+name)
        old=changes.get(rel,reader.decompress(outputs.get(rel,p.read_bytes())))
        new=transform(old);changes[rel]=new;hashes[rel]=expected
        key=('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')
        growth[key]=growth.get(key,0)+len(new)-len(old)
    adult = plan['native_starting']['age']==1
    if shuffle:
        for name in (DRAW,MOVIE):edit(name,lambda raw:first_draw(raw,name))
        if not adult:edit(EQUIPMENT,patch_equipment)
    if adult:
        def append(raw):
            changed,routes[OPENING] = adult_gift(raw,gifts[0],pouch,setter,query)
            return changed
        edit(OPENING,append)
    return routes
