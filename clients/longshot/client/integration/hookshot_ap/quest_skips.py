"""Optional interactions with the mask salesman and native Pierre summon spots."""
import re

from .access_contract import require

MASK_SHOP = 'Npc_Hylia_023_Shop_Child'


def selected(plan, key):
    options, slot = plan['options'], plan['slot_data']
    if key not in options and key not in slot:
        return False
    v = options.get(key)
    require(type(v) is int and v in (0, 1) and type(slot.get(key)) is int and slot[key] == v,
            'Quest option disagrees with the server: ' + key)
    return bool(v)


def complete_masks(editor):
    f = editor.f
    complete, first, test = (f.event(i) for i in (25, 48, 39))
    require(f.entry_points()['Talk'][0] == 0 and f.event(0)['next'] == 69 and
            f.params(complete['params'])['StepName'] == 'Complete' and
            f.params(complete['params'])['ChallengeName'] == 'SubEvent_MaskSalesman' and
            f.params(first['params'])['GameDataName'] == 'HappyMaskShop_FirstTimeTalk' and
            f.params(test['params'])['GameDataName'] == 'SubEvent_MaskSalesman_IsCompleted_Exp',
            'Unexpected mask salesman flow')
    # Only customers who actually reach the shop and speak to its owner advance
    # the quest. Use the native completed-shop dialogue and rental inventory.
    mark = editor.add_action(first['actor'], first['action'], first['params'], 69)
    finish = editor.add_action(complete['actor'], complete['action'], complete['params'], mark)
    guard = editor.add_switch(test['actor'], test['query'], test['params'], [(0,69),(1,finish)])
    editor.set_next(0, guard)


def pierre_free_play(editor, original, query_donor):
    from .reward_events import clone_parameters
    f = editor.f
    contact = f.event(134)
    require(f.actors()[contact['actor']]['queries'][contact['query']] == 'EventQueryCheckContactAreaCanCallPierre'
            and [v for v,_,_ in contact['cases']] == list(range(1,17)), 'Pierre summon zones changed')
    donor = query_donor.event(24)
    actor = editor.system_actor(query_donor,'GameDataActor')
    query = editor.member(actor,'EventQueryIsGameDataBool',True)
    cases = [(0,original)]
    for zone, target, _ in contact['cases']:
        name = f.params(f.event(target)['params'])['EventName']
        # The first lake zone uses the unnumbered transition alias.
        area = 'LakeHylia_01' if name == 'AppearPierre_ByScarecrowSong' else name.removeprefix('AppearPierre_')
        flag = 'Appear_SCARECROW_' + re.sub(r'(?<=[a-z])(?=[A-Z])','_',area).upper()
        require(name.startswith('AppearPierre_'), 'Unexpected summon transition')
        present = editor.add_switch(actor,query,clone_parameters(editor,query_donor,donor['params'],
                                    {'GameDataName':flag,'Index':-1}),[(0,original),(1,target)])
        cases.append((zone,present))
    return editor.add_switch(contact['actor'],contact['query'],contact['params'],cases)
