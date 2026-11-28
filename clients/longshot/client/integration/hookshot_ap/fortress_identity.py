"""Validate the native first-encounter rescue chain selected for Fast mode.

This proves native actor/door/key identity, not equivalence to every SoH route.
That separate limitation remains explicit in the compiled stage's metadata.
"""
from .access_contract import require

MAP = 'Banc/GerudoFortress/GerudoFortress_Adult_Static.bcett.byml.zs'
RESCUE = 'EventFlow/SageOfSpirit_RescueCarpenter.bfevfl.zs'
DOOR = 'EventFlow/Common_Dungeon_OpenDoorChainLockMove.bfevfl.zs'


def validate_fast_cell(originals):
    from bymlw import loads
    from evfl import Flow
    actors = loads(originals[MAP])[0]['Actors']
    npc = [a for a in actors if a['Gyaml'] == 'Npc_Hylia_016_Adult']
    require(len(npc) == 1 and npc[0]['Hash'] == 5615021988618946450 and
            npc[0].get('Name') == 'GerudoFortress', 'Fast native carpenter placement changed')
    shutters = [a for a in actors if a.get('Dynamic', {}).get('OpenChainEvent') ==
                'GerudoFortress_OpenDoorChainLock_Npc_Hylia_016']
    require(len(shutters) == 1 and shutters[0]['Hash'] == 13796324535605592497,
            'Fast retained rescue door changed')
    rescue = Flow(originals[RESCUE]);door = Flow(originals[DOOR])
    require(rescue.entry_points()['GerudoFortress_Npc_Hylia_016_Adult_IsCallingHelp_Talk_OnOutdoor'][0] == 424,
            'Native outside-calling carpenter entry changed')
    require(door.entry_points()['Shiro_OpenDoor_Next'][0] == 53, 'Native Shiro rescue entry changed')
    e = door.event(53)
    require(e['type'] == 'subflow' and e['next'] == 9, 'Native final rescue chain changed')
    e = door.event(9)
    require(e['type'] == 'subflow' and e['flowchart'] == 'SageOfSpirit_RescueCarpenter' and
            e['entry'] == 'StepCheck_Clear' and door.params(e['params']) ==
            {'GameDataName01': 'GerudoFortress_Saved_Npc_Hylia_016_Adult'},
            'Native retained rescue receipt changed')
    for index, name, raw in [(335, 'GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped', 1),
                             (337, 'GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped_02', 0xffffffff)]:
        e = rescue.event(index)
        require(e['type'] == 'action' and
                rescue.actors()[e['actor']]['actions'][e['action']] == 'EventTriggerAddOrSubGameDataInt' and
                rescue.params(e['params']) == {'GameDataName': name, 'Value': {'type_code': 2, 'raw_u32': raw},
                                              'Index': {'type_code': 2, 'raw_u32': 0xffffffff}},
                'Native final rescue counter behavior changed')
