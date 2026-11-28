"""Inline AP reward routing in native event flows, preserving story continuation.

The original event table and subflow dependency lists remain intact. New actions
use the game's system actors and parameter layouts; no acquisition movie runs.
Gameplay validation is still required. These assets are development output only.
"""
import copy
import struct
from .access_contract import require


class EventArgument(str):
    """Explicit native event argument; ordinary strings remain constants."""


def clone_parameters(ed, flow, pointer, overrides):
    """Clone typed parameters and their dictionary; override arguments explicitly."""
    d=flow.d
    require(pointer and d[pointer]==1, 'Expected native reward parameter container')
    count=struct.unpack_from('<H',d,pointer+2)[0]
    dic=struct.unpack_from('<Q',d,pointer+8)[0]
    require(d[dic:dic+4]==b'DIC ', 'Reward parameter dictionary missing')
    dictionary=bytearray(d[dic:dic+8+16*(count+1)])
    keys=[];ptrs=[]
    for i in range(count+1):
        pos=16+16*i;p=struct.unpack_from('<Q',dictionary,pos)[0]
        key=flow.s(p)
        if i:keys.append(key)
        if p:struct.pack_into('<Q',dictionary,pos,ed.string(key));ptrs.append(pos)
    require(set(overrides)<=set(keys),'Unknown reward parameter override')
    dictionary=ed._put(dictionary,ptrs);values=[]
    for i,key in enumerate(keys):
        p=struct.unpack_from('<Q',d,pointer+16+8*i)[0]
        kind=d[p];n=struct.unpack_from('<H',d,p+2)[0]
        require(n==1 and kind in (0,2,3,4,5), 'Unsupported reward parameter type')
        raw=bytearray(d[p:p+24])
        if key in overrides:
            v=overrides[key]
            kind=0 if isinstance(v,EventArgument) else 5 if isinstance(v,str) else 3 if type(v) is bool else 2 if type(v) is int else -1
            require(kind!=-1,'Invalid reward parameter value')
            raw[0]=kind
            if kind in (0,5):struct.pack_into('<Q',raw,16,ed.string(v))
            else:struct.pack_into('<I',raw,16,(0x80000001 if v else 0) if kind==3 else v & 0xffffffff)
        elif kind in (0,5):
            struct.pack_into('<Q',raw,16,ed.string(flow.s(struct.unpack_from('<Q',raw,16)[0])))
        values.append(ed._put(raw,[16] if kind in (0,5) else []))
    head=bytearray(d[pointer:pointer+16]);struct.pack_into('<Q',head,8,dictionary)
    return ed._put(head+b''.join(struct.pack('<Q',v) for v in values),[8]+[16+8*i for i in range(count)])


def editor_class():
    from evfledit import FlowEditor
    class RewardEditor(FlowEditor):
        def __init__(self,data):
            super().__init__(data)
            self.reward_actors=[]
            for i,a in enumerate(self.f.actors()):
                raw=bytearray(self.d[self.f.actors_ptr+56*i:self.f.actors_ptr+56*(i+1)])
                self.reward_actors.append((raw,copy.deepcopy(a)))

        def system_actor(self,donor,name):
            matches=[(i,a) for i,(_,a) in enumerate(self.reward_actors) if a['name']==name and not a['sub']]
            require(len(matches)<=1,'Ambiguous native system actor: '+name)
            if matches:return matches[0][0]
            candidates=[i for i,a in enumerate(donor.actors()) if a['name']==name and not a['sub']]
            require(len(candidates)==1,'Missing native system actor: '+name)
            i=candidates[0];a=copy.deepcopy(donor.actors()[i]);o=donor.actors_ptr+56*i
            raw=bytearray(donor.d[o:o+56])
            params=struct.unpack_from('<Q',raw,40)[0]
            if params:struct.pack_into('<Q',raw,40,clone_parameters(self,donor,params,{}))
            require(not donor.s(struct.unpack_from('<Q',raw,16)[0]),'System actor is an argument')
            for pos in (0,8,16):
                p=struct.unpack_from('<Q',raw,pos)[0]
                if p:struct.pack_into('<Q',raw,pos,self.string(donor.s(p)))
            self.reward_actors.append((raw,a));return len(self.reward_actors)-1

        def member(self,actor,name,query=False):
            arr=self.reward_actors[actor][1]['queries' if query else 'actions']
            if name not in arr:arr.append(name)
            return arr.index(name)

        def build(self):
            records=[]
            for raw,a in self.reward_actors:
                raw=bytearray(raw)
                for field,pos,countpos in (('actions',24,48),('queries',32,50)):
                    names=a[field]
                    arr=self._put(b''.join(struct.pack('<Q',self.string(n)) for n in names),
                                  [8*i for i in range(len(names))]) if names else 0
                    struct.pack_into('<Q',raw,pos,arr);struct.pack_into('<H',raw,countpos,len(names))
                records.append(raw)
            ptrs=[56*i+p for i,r in enumerate(records) for p in (0,8,16,24,32,40)
                  if struct.unpack_from('<Q',r,p)[0]]
            table=self._put(b''.join(records),ptrs)
            require(not self.actor_actions,'Use reward system actor member registration')
            out=bytearray(super().build())
            struct.pack_into('<Q',out,self.fc+40,table)
            struct.pack_into('<3H',out,self.fc+16,len(records),
                             sum(len(a['actions']) for _,a in self.reward_actors),
                             sum(len(a['queries']) for _,a in self.reward_actors))
            return bytes(out)
    return RewardEditor


def patch_event_rewards(data, bindings, pouch_template, setter_template, *, query_data=None, shuffle_ocarinas=False, auto_summon=False, complete_masks=False):
    """bindings: original event, expected actor, replacement actor/None, receipt.

    None is a remote placement: record its check without granting local filler.
    The AP server's ReceivedItems stream delivers the actual remote reward.
    """
    from evfl import Flow
    ed=editor_class()(data);f=ed.f;pouch=Flow(pouch_template);setter=Flow(setter_template)
    ga=ed.system_actor(pouch,'GameDataActor');pa=ed.system_actor(pouch,'PouchSystemActor')
    query=ed.member(ga,'EventQueryIsGameDataBoolExp',True)
    mark=ed.member(ga,'EventTriggerSetGameDataBool')
    grant=ed.member(pa,'EventTriggerAddOrRemovePouchContent')
    template=pouch.event(0);q=pouch.event(16);s=setter.event(29)
    require(pouch.actors()[template['actor']]['actions'][template['action']]=='EventTriggerAddOrRemovePouchContent', 'Grant template changed')
    require(pouch.actors()[q['actor']]['queries'][q['query']]=='EventQueryIsGameDataBoolExp', 'Query template changed')
    require(setter.actors()[s['actor']]['actions'][s['action']]=='EventTriggerSetGameDataBool','Receipt template changed')
    seen=set();routes=[]
    repeat_cases=[]
    frog_guards={}
    for b in bindings:
        index=b['event'];require(index not in seen,'Duplicate reward event binding');seen.add(index)
        old=f.event(index);params=f.params(old.get('params',0))
        token_milestone=(f.name=='GatheringTokenGold' and index in range(245,250)
                         and (old.get('flowchart'),old.get('entry'))==('','TakenReward_Common_Event'))
        hundred_tokens = (f.name == 'GatheringTokenGold' and index == 250 and
                          (old.get('flowchart'),old.get('entry')) == ('','TakenReward_Common_Event_200Rupee'))
        melody = b.get('frog_melody')
        if melody is not None:
            require(f.name == 'MiniGame_FrogTenors' and 0 <= melody < 5 and
                    index == (236,239,240,241,242)[melody] and
                    (old['flowchart'],old['entry'],old['next']) == ('','GetRupy_FrogsTenors',234) and
                    params['GetRupee'] == {'type_code':2, 'raw_u32':b['vanilla']}, 'Unrecognized first-song rupee payout')
        else:
            original=params.get('TakenRewardActor') if token_milestone or hundred_tokens else params.get('ActorName',params.get('Actor',params.get('ReveiveItem')))
            require(old['type'] in ('action','subflow') and original==b['vanilla'],'Original scripted reward changed')
        if old['type']=='action':
            require(f.actors()[old['actor']]['name']=='PouchSystemActor' and
                    f.actors()[old['actor']]['actions'][old['action']]=='EventTriggerAddOrRemovePouchContent' and
                    params['Num']=={'type_code':2,'raw_u32':1},'Not a positive single-item grant')
        else:
            goron_bag=(f.name=='Npc_Goron_006_Child' and index in (72,73) and old['next']==8 and
                       (old['flowchart'],old['entry'])==('','NpcCommon_HandOver_NpcToPlayer_NoDisplay_BombBag'))
            require(melody is not None or hundred_tokens or goron_bag or token_milestone or (b.get('subflow')==[old['flowchart'],old['entry']] and old['flowchart'] in ('Dm_SY_GetInEvent','NpcCommon','GetPouchContent')) or (old['flowchart'],old['entry']) in (
                    ('GetPouchContent','GetPouchContentByActorName'),
                    ('Dm_SY_GetInEvent','GetInEvent_NotTurn_NotNpc'),
                    ('NpcCommon','NpcCommon_HandOver_NpcToPlayer_NoDisplay')), 'Unreviewed reward subflow')
        next_=243 if melody is not None else ed.next_of(index)
        consumption=None
        inventory_gate=None
        if b.get('consume'):
            spec=b['consume']
            consumption=f.event(spec['event'])
            if 'inventory_query' in spec:
                inventory_gate=f.event(spec['inventory_query'])
                require(inventory_gate['type']=='switch' and
                        f.actors()[inventory_gate['actor']]['queries'][inventory_gate['query']]=='EventQueryIsExistInPouch',
                        'Missing trade inventory query')
            if 'conditional' in spec:
                require(next_==spec['conditional']==spec['inventory_query'] and
                        f.params(inventory_gate['params'])['Actor']==spec['actor'] and
                        [(v,n) for v,n,_ in inventory_gate['cases']]==
                        ([(0,spec['event'])] if consumption['next']==0xffff else
                         [(0,spec['event']),(1,consumption['next'])]), 'Trade possession branch changed')
            else:
                require(next_==spec['event'],'Trade consumption is not adjacent')
            cp=f.params(consumption['params'])
            require(consumption['type']=='action' and f.actors()[consumption['actor']]['name']=='PouchSystemActor' and
                    f.actors()[consumption['actor']]['actions'][consumption['action']]=='EventTriggerAddOrRemovePouchContent' and
                    cp['Actor']==spec['actor'] and cp['Num']=={'type_code':2,'raw_u32':0xffffffff},'Trade removal changed')
            next_=consumption['next']
        receipt=ed.add_action(ga,mark,clone_parameters(ed,setter,s['params'],
                              {'GameDataName':b['flag'],'Value':True}),next_)
        from .event_effects import emit_effect
        def give(actor,count,next_):
            return ed.add_action(pa,grant,clone_parameters(ed,pouch,template['params'],
                {'Actor':actor,'Num':count,'IsEquipDIrect':False,
                 'IsSetMessageTargetActorName':False,'IsGetEvent':False}),next_)
        def owned(name,yes,no):
            require(query_data is not None,'Scripted acquisition query donor missing')
            src=Flow(query_data);e=src.event(24)
            require(src.actors()[e['actor']]['queries'][e['query']]=='EventQueryIsGameDataBool','Acquisition donor changed')
            return ed.add_switch(ga,ed.member(ga,'EventQueryIsGameDataBool',True),
                clone_parameters(ed,src,e['params'],{'GameDataName':name,'Index':-1}),[(0,yes),(1,no)])
        def dungeon(effect,next_):
            from .dungeon_items import event_grant
            require(b.get('intent')==b['flag']+'_Intent','Dungeon reward requires its persistent intent guard')
            return event_grant(ed,effect,setter,next_)
        first=emit_effect(b['actor'],b.get('amount',1),receipt,give,owned,dungeon)
        if consumption is not None:
            first=ed.add_action(consumption['actor'],consumption['action'],consumption['params'],first)
        if b.get('intent'):
            require(b['intent']==b['flag']+'_Intent','Scripted intent identity changed')
            first=ed.add_action(ga,mark,clone_parameters(ed,setter,s['params'],
                               {'GameDataName':b['intent'],'Value':True}),first)
            first=ed.add_switch(ga,query,clone_parameters(ed,pouch,q['params'],
                               {'GameDataName':b['intent']+'_Exp'}),[(0,next_),(1,first)])
        if inventory_gate is not None:
            # The quest may revisit an accepted cutscene. A check requires
            # actual possession even when the vanilla handoff assumed it.
            first=ed.add_switch(inventory_gate['actor'],inventory_gate['query'],
                clone_parameters(ed,f,inventory_gate['params'],{'Actor':spec['actor'],'Num':1}),
                [(0,first),(1,next_)])
        if b.get('timed_trade'):
            from .trade_retries import suppress_vanilla_reissues
            suppress_vanilla_reissues(ed, b, pouch)
        # Native event Boolean queries use result 0 for true (see DoorOfTime
        # song prerequisite, whose sole success case is 0), and 1 for false.
        guard=ed.add_switch(ga,query,clone_parameters(ed,pouch,q['params'],
                            {'GameDataName':b['expression']}),[(0,next_),(1,first)])
        if f.name=='MiniGame_FrogTenors' and index==246:
            repeat=f.event(93)
            flag='MiniGame_FrogTenors_InsectRepellent'
            require(f.params(repeat['params'])['GameDataName']==flag and
                    f.event(232)['next']==113 and f.event(113)['next']==63 and
                    f.params(f.event(63)['params'])['GameDataName']==flag and
                    f.event(index)['next']==232 and
                    all(f.params(f.event(i)['params'])['ActorName']==actor for i,actor in
                        [(71,'Obj_Heart_Piece'),(91,'Obj_Heart_Piece'),(72,'Obj_Rupee_Blue'),(92,'Obj_Rupee_Blue')]),
                    'Frog first-win and replay routes changed')
            guard=ed.add_switch(repeat['actor'],repeat['query'],repeat['params'],[(0,index),(1,guard)])
            repeat_cases.append((guard,index))
        if melody is not None:
            frog_guards[melody] = guard
        else:
            require(ed.redirect(index,guard)>0,'Reward event is unreachable by native links')
        routes.append(dict(event=index,guard=guard,first=first,receipt=receipt,continuation=next_))
    if frog_guards:
        # TeachNewMusic reaches the rupee UI only for a first performance.
        # Keep its growth/count/learned-flag continuation and all replay branches.
        melody_query = f.event(202)
        require(f.actors()[melody_query['actor']]['queries'][melody_query['query']] == 'EventQueryMelodyTypeForNormal'
                and all(f.event(i)['next'] == 235 for i in (79,203))
                and f.event(234)['next'] == 243 and f.event(243)['next'] == 231,
                'Frog first-performance path changed')
        dispatch = ed.add_switch(melody_query['actor'], melody_query['query'], melody_query['params'],
                                 [(v, frog_guards.get(v,235)) for v,_,_ in melody_query['cases']])
        for talk in (79,203):
            ed.set_next(talk, dispatch)
    # Newly added continuations may point at another replaced reward (for
    # example ocarina then song). FlowEditor.redirect only visits original
    # events, so retarget the appended table too after every route is known.
    replaced={r['event']:r['guard'] for r in routes if r['guard'] not in frog_guards.values()}
    for i in range(f.n_events,len(ed.events)):
        raw=ed.events[i]
        if raw[8]==0:
            nxt=ed.next_of(i)
            if nxt in replaced:ed.set_next(i,replaced[nxt])
        elif raw[8]==1:
            ptr=struct.unpack_from('<Q',raw,24)[0]-ed.base
            for k in range(struct.unpack_from('<H',raw,10)[0]):
                nxt=struct.unpack_from('<H',ed.block,ptr+8*k+4)[0]
                if nxt in replaced:ed.set_case(i,k,replaced[nxt])
    # A replay after a recorded frog win follows the original argument-based
    # grant. Restore that exact edge after retargeting first-time rewards.
    for guard,index in repeat_cases:
        ed.set_case(guard,0,index)
    for route in routes:route['continuation']=replaced.get(route['continuation'],route['continuation'])
    from .ocarina_shuffle import patch_instrument_events
    if complete_masks:
        from .quest_skips import complete_masks as patch_mask_shop
        patch_mask_shop(ed)
    patch_instrument_events(ed, bindings, shuffle_ocarinas, auto_summon, Flow(query_data) if auto_summon else None)
    return ed.build(),routes
