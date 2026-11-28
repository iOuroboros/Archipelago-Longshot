"""Native reward descriptors shared by paid shops and collectible pickups.

Unsupported names raise; a local progression item is never replaced by filler.
Progressives inspect the canonical saved acquisition flags at collection time.
This is NOT the general AP ReceivedItems transaction adapter.
"""
from .access_contract import require
from .reward_compiler import ACTORS
from .starting_inventory import PROGRESSIVE

ALIASES={'Item_Range_Bow':'Weapon_Range_Bow','Item_Range_SlingShot':'Weapon_Range_SlingShot',
         'Item_Gauntlet_Goron':'Armor_Child_Gauntlet_Goron','Item_Gauntlet_Silver':'Armor_Adult_Gauntlet_Silver',
         'Item_Gauntlet_Gold':'Armor_Adult_Gauntlet_Gold'}


CONSUMABLES={
    **{'Arrows (%d)'%n:('Item_Arrow_Normal',n) for n in (5,10,30)},
    **{'Bombs (%d)'%n:('Item_Bomb',n) for n in (5,10,20)},
    **{'Bombchus (%d)'%n:('Item_Bombchu',n) for n in (5,10,20)},
    **{'Deku Nuts (%d)'%n:('Item_DekuNut',n) for n in (5,10)},
    'Magic Bean Pack':('Item_MagicBean',10),
    'Deku Stick (1)':('Item_DekuStick',1),'Deku Seeds (30)':('Item_DekuSeed',30),
}


def reward_amount(item):
    return CONSUMABLES.get(item,('',1))[1]


NUT_BAGS=tuple('Item_NutBag_'+tier for tier in ('Small','Medium','Large'))


def with_initial_capacity(actor, grant, give, guard):
    """Direct pouch actions bypass the physical pickup's first-bag setup.

    give(actor, count, continuation) and guard(flag, yes, no) build either AI
    or event nodes. An existing tier always bypasses the small bag; the base bag
    has no stock-max refill. Never run this outside the reward's receipt gate.
    """
    if actor!='Item_DekuNut':return grant
    entry=give(NUT_BAGS[0],1,grant)
    for bag in NUT_BAGS:entry=guard('IsGet.'+bag,grant,entry)
    return entry


def native_reward(item):
    from .dungeon_items import reward
    if item in ('Fairy Ocarina','Ocarina of Time'):
        # The remake has one equipped instrument. A later Fairy must never downgrade Time.
        actor = 'Item_Ocarina_Fairy' if item == 'Fairy Ocarina' else 'Item_Ocarina_Time'
        return [('IsGet.Item_Ocarina_Time', actor)]
    if item == 'Ice Trap':
        from .ice_traps import descriptor
        return descriptor()
    dungeon=reward(item)
    if dungeon is not None:return dungeon
    if item in CONSUMABLES:return CONSUMABLES[item][0]
    if item in ACTORS:return ACTORS[item]
    require(item in PROGRESSIVE,'Native reward effect adapter pending: '+item)
    return [('IsGet.'+ALIASES.get(actor,actor),actor) for actor in PROGRESSIVE[item] if actor]


def validate_effect_fields(raw,effects):
    from bymlw import loads
    from hashes import murmur3
    data=loads(raw)[0];rows={int(r['Hash']):r for r in data['Data']['Bool']}
    for effect in effects:
        if isinstance(effect,dict):
            from .dungeon_items import validate_reward
            validate_reward(effect)
            for write in effect['writes']:
                matches=[r for r in data['Data'].get(write['kind'],[]) if r['Hash']==murmur3(write['field'].encode())]
                require(len(matches)==1 and matches[0]['SaveFileIndex']==0 and matches[0]['ResetTypeValue']==8,
                        'Dungeon reward target is missing or not saved: '+write['field'])
            continue
        if effect=='Item_DekuNut':effect=[('IsGet.'+bag,bag) for bag in NUT_BAGS]
        if not isinstance(effect,list):continue
        for name,_ in effect:
            r=rows.get(murmur3(name.encode()))
            require(r is not None and r['SaveFileIndex']==0 and r['ResetTypeValue']==8,
                    'Progressive native acquisition field changed: '+name)
