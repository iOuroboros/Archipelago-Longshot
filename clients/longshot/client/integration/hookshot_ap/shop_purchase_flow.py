"""One-time AP purchases inside DisplayShop; ordinary stock follows native paths.

Capture the vendor's GameDataName argument at Root_Buy, then dispatch by that
identity AND Shop_SelectItemIndex. Canonical item names are not unique shop IDs.
An intent blocks uncertain interrupted purchases; it is never treated as a check.
These native graphs still require gameplay/serialization validation.
"""
from .access_contract import require
from .reward_events import editor_class,clone_parameters,EventArgument
from .collection_effects import with_initial_capacity

VENDORS={
 'KF Kokiri Shop':'KokiriForest_Shop_Talking',
 'Market Bazaar':'Market_Hylia_018_Shop_Talking',
 'Market Potion Shop':'Market_Hylia_020_Shop_Talking',
 'Market Bombchu Shop':'Market_Hylia_021_Shop_Talking',
 'Kak Bazaar':'KakarikoVillage_Hylia_018_Shop_Talking',
 'Kak Potion Shop Front':'KakarikoVillage_Hylia_020_Shop_Talking',
 'GC Shop':'GoronCity_Shop_Talking','ZD Shop':'ZoraDomain_Shop_Talking',
}


def patch_purchases(data, rows, context, pouch_data, setter_data, string_data, index_data, compare_data):
    from evfl import Flow
    ed=editor_class()(data);f=ed.f;pouch=Flow(pouch_data);setter=Flow(setter_data)
    strings=Flow(string_data);indices=Flow(index_data);compare=Flow(compare_data)
    def action(src,index,overrides,next_):
        e=src.event(index);a=src.actors()[e['actor']];require(e['type']=='action','Shop donor is not an action')
        ai=ed.system_actor(src,a['name']) if a['name']!='Npc_EventStarter' else e['actor']
        return ed.add_action(ai,ed.member(ai,a['actions'][e['action']]),
                             clone_parameters(ed,src,e['params'],overrides) if e['params'] else 0,next_)
    def query(src,index,overrides,cases):
        e=src.event(index);a=src.actors()[e['actor']];require(e['type']=='switch','Shop donor is not a query')
        ai=ed.system_actor(src,a['name']) if a['name']!='Npc_EventStarter' else e['actor']
        return ed.add_switch(ai,ed.member(ai,a['queries'][e['query']],True),
                             clone_parameters(ed,src,e['params'],overrides) if e['params'] else 0,cases)
    def flag(name,yes,no):return query(pouch,16,{'GameDataName':name+'_Exp'},[(0,yes),(1,no)])
    def mark(name,next_):return action(setter,29,{'GameDataName':name,'Value':True},next_)
    require(f.actors()[f.event(138)['actor']]['actions'][f.event(138)['action']]=='EventTriggerPayItemPriceAtShop', 'Shop payment donor changed')
    require(f.actors()[f.event(300)['actor']]['actions'][f.event(300)['action']]=='EventTriggerAddShopItemSoldNum','Shop stock donor changed')
    require(f.event(1)['cases'][0][:2]==(0,280) and f.event(8)['cases'][0][:2]==(0,362),'Shop confirmation routing changed')
    require(indices.actors()[indices.event(21)['actor']]['queries'][indices.event(21)['query']]=='EventQueryGameDataIntBranch','Shop index donor changed')
    require(compare.actors()[compare.event(3)['actor']]['queries'][compare.event(3)['query']]=='EventQueryIsGameDataInt','Price comparison donor changed')
    require(strings.actors()[strings.event(5)['actor']]['actions'][strings.event(5)['action']]=='EventTriggerSetGameDataString64','Shop context donor changed')
    routes=[]
    for row in rows:
        # Native return subflow retains the shop owner/camera arguments. Nothing
        # enters the vanilla grant or stock/payment branches for an AP purchase.
        done=mark(row['flag'],13)
        stock=action(f,300,{},done)
        def push(actor,count,next_):
            return action(pouch,0,{'Actor':actor,'Num':count,
                 'IsGetEvent':False,'IsEquipDIrect':False,'IsSetMessageTargetActorName':False},next_)
        def owned(name,yes,no):
            return query(f,24,{'GameDataName':name,'Index':-1},[(0,yes),(1,no)])
        def give(actor):
            return with_initial_capacity(actor,push(actor,row.get('amount',1),stock),push,owned)
        effect=row['actor'];grant=stock
        if isinstance(effect,dict):
            from .dungeon_items import event_grant
            grant=event_grant(ed,effect,setter,stock)
        elif isinstance(effect,str):grant=give(effect)
        elif isinstance(effect,list):
            require(effect,'Empty shop progressive reward')
            grant=give(effect[0][1])
            for i,(owned,actor) in enumerate(effect):
                yes=give(effect[i+1][1]) if i+1<len(effect) else stock
                grant=query(f,24,{'GameDataName':owned,'Index':-1},[(0,yes),(1,grant)])
        else:require(effect is None,'Unknown shop reward effect')
        pay=action(f,138,{},grant)
        intent=mark(row['intent'],pay)
        afford=query(f,516,{'Value':row['price']},[(0,intent),(1,13)])
        # The native menu's effective price must equal the generated AP price.
        # Int comparison: 0 less, 1 equal, 2 greater. Both mismatches fail closed.
        price=query(compare,3,{'GameDataName':'Shop_SelectItemPrice','Index':-1,'Value':row['price']},[(0,13),(1,afford),(2,13)])
        blocked=flag(row['intent'],160,price)
        guard=flag(row['flag'],160,blocked)
        available=flag(row['flag'],195,flag(row['intent'],195,197))
        routes.append(dict(**row,guard=guard,available=available,payment=pay,grant=grant,
                           mark_intent=intent,mark_receipt=done,stock=stock))
    def dispatch(fallback,field):
        entry=fallback
        for vendor in reversed(tuple(VENDORS)):
            selected=[r for r in routes if r['region']==vendor]
            if not selected:continue
            cases={i:fallback for i in range(8)}
            for r in selected:cases[r['index']]=r[field]
            by_index=query(indices,21,{'GameDataName':'Shop_SelectItemIndex'},list(cases.items()))
            entry=query(f,82,{'GameDataName':context,'Index':-1,'Value':VENDORS[vendor]},[(0,by_index),(1,entry)])
        return entry
    # Both native confirmation routes plus the buyability predicate. The root
    # context is captured once, and does not reconnect or change the AP client.
    entries={index:dispatch(index,field) for index,field in ((280,'guard'),(362,'guard'),(284,'available'))}
    for old,new in entries.items():require(ed.redirect(old,new)>0,'Shop dispatch site is unreachable')
    capture=action(strings,5,{'GameDataName':context,'Index':-1,'Value':EventArgument('GameDataName')},338)
    require(ed.redirect(338,capture)>0,'Missing shop root')
    return ed.build(),dict(rows=routes,dispatch=entries,context=capture)
