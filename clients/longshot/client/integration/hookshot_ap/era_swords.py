"""Check ownership before the courtyard-start pedestal changes age or restores a sword."""
from .access_contract import require
from .reward_events import editor_class, clone_parameters

SWAPS = ('Market_Adult_Field_AdultToChild', 'Market_Child_Field_ChildToAdult')
EQUIPMENT = 'ReplaceEquipmentForEraChange'


def patch(data):
    ed = editor_class()(data)
    f = ed.f
    if f.name in SWAPS:
        start, ptr = f.entry_points()[f.name]
        donor = f.event(5 if f.name == SWAPS[0] else 6)
        require(f.actors()[donor['actor']]['queries'][donor['query']] == 'EventQueryIsGameDataBool',
                'Pedestal ownership query donor changed')
        params = clone_parameters(ed,f,donor['params'],{'GameDataName':'IsGet.Weapon_Sword_Master'})
        ed.patches[ptr] = ed.add_switch(donor['actor'], donor['query'], params, [(0,start),(1,65535)])
    else:
        require(f.name == EQUIPMENT and f.event(6)['next'] == 0, 'Era weapon copy path changed')
        field = 'PlayerStatus.AnotherEraEquipWeapon'
        require(f.params(f.event(0)['params'])['SrcGameDataName'] == field, 'Incoming weapon field changed')
        actor = f.event(0)['actor']
        def query(index, overrides, yes, no):
            donor = f.event(index)
            return ed.add_switch(actor, donor['query'], clone_parameters(ed,f,donor['params'],overrides),
                                 [(0,yes),(1,no)])
        clear = f.event(18)
        require(f.params(clear['params'])['Value'] == '', 'Empty equipment donor changed')
        empty = ed.add_action(actor,clear['action'],clone_parameters(ed,f,clear['params'],{'GameDataName':field}),0)
        check = 0
        for sword in ('Weapon_Sword_Master','Weapon_Sword_Kokiri'):
            owned = query(13,{'GameDataName':'IsGet.'+sword},0,empty)
            check = query(11,{'GameDataName':field,'Value':sword},owned,check)
        ed.set_next(6,check)
    return ed.build()
