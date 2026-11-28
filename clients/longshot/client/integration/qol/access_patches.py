"""Length-preserving access patches; no game assets are included.

Door and first-sword-draw wiring adapted from KAMOX06/hookshot-randomized
(MIT; see support/LICENSE-KAMOX06.txt). Other edits are narrowly validated here.
"""
import struct
from reader import Byml
from ainb import Ainb
from evfl import Flow
from hashes import murmur3

FOREST = 'KokiriForest_Npc_Kokiri_007_Child_Blocker_00'
DOOR = 'Market_Child_TimeTempleDoor_Opened'
MOUTH = 'KokiriForest_Meet_DekuTree_OpenDekuTreeMouth'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def flag_defaults(data, changes):
    """Change only existing Bool default value words, preserving every offset."""
    parsed = Byml(data)
    endian = parsed.e
    byteorder = 'little' if endian == '<' else 'big'
    out = bytearray(data)
    def field(offset, key):
        require(data[offset] == 0xc1, 'Expected BYML dictionary')
        count = int.from_bytes(data[offset+1:offset+4], byteorder)
        hits = []
        for i in range(count):
            entry = offset + 4 + i*8
            index = int.from_bytes(data[entry:entry+3], byteorder)
            if parsed.keys[index] == key:
                hits.append((data[entry+3], struct.unpack_from(endian+'I', data, entry+4)[0], entry+4))
        require(len(hits) == 1, 'Missing/duplicate BYML field: '+key)
        return hits[0]
    _, root, _ = field(struct.unpack_from(endian+'I', data, 12)[0], 'Data')
    kind, array, _ = field(root, 'Bool')
    require(kind == 0xc0 and data[array] == 0xc0, 'Expected Bool array')
    count = int.from_bytes(data[array+1:array+4], byteorder)
    pointers = array + 4 + ((count+3)&~3)
    wanted = {murmur3(name.encode()): (name, value) for name, value in changes.items()}
    require(len(wanted) == len(changes), 'Flag hash collision')
    found = set()
    for i in range(count):
        require(data[array+4+i] == 0xc1, 'Expected Bool record')
        rec = struct.unpack_from(endian+'I', data, pointers+4*i)[0]
        kind, key, _ = field(rec, 'Hash')
        require(kind == 0xd3, 'Expected uint32 flag hash')
        if key not in wanted:
            continue
        require(key not in found, 'Duplicate flag hash')
        name, value = wanted[key]
        require(type(value) is bool, 'Flag value must be bool')
        kind, old, pos = field(rec, 'DefaultValue')
        require(kind == 0xd0 and old in (0, 1), 'Invalid Bool default')
        struct.pack_into(endian+'I', out, pos, int(value))
        found.add(key)
    require(found == set(wanted), 'Requested flag is missing')
    verify = Byml(bytes(out)).root['Data']['Bool']
    for rec in verify:
        if rec['Hash'] in wanted:
            require(rec['DefaultValue'] is wanted[rec['Hash']][1], 'Default verification failed')
    require(len(out) == len(data), 'GameData length changed')
    return bytes(out)


def wire_door(data):
    a = Ainb(data); out = bytearray(data)
    multi = struct.unpack_from('<I', data, 0x38)[0]
    require(a.node(6)['name'] == 'HoldGameDataGetBoolSimple' and
            a.node(6)['inputs'][1]['value'] == DOOR, 'Door flag node changed')
    require(a.node(8)['name'] == 'HoldChallengeCurrentStepCheckOrder' and
            a.node(8)['outputs']['bool'] == ['IsAfter', 'IsBefore', 'IsEqual'], 'Door step node changed')
    require(a.node(5)['name'] == 'OperateORFixInputTrue' and
            a.node(5)['inputs'][0]['src'] == (-100, 3), 'Door OR changed')
    require(a.node(3)['name'] == 'ActorLogicGateDoor', 'Door actor node changed')
    require(struct.unpack_from('<hh', data, multi+8) == (8, 0), 'Door OR source changed')
    struct.pack_into('<hh', out, multi+8, 6, 0)
    return bytes(out)


def wire_first_draw(data):
    a = Ainb(data); out = bytearray(data)
    multi = struct.unpack_from('<I', data, 0x38)[0]
    step, sage = a.node(2), a.node(5)
    require(step['name'] == 'HoldChallengeCurrentStepCheckOrder' and
            step['inputs'][1]['value'] == 'Step06' and 'DoorOfTime' in step['inputs'][0]['value'], 'Sword step changed')
    require(sage['inputs'][1]['value'] == 'Ready' and 'AllSage' in sage['inputs'][0]['value'], 'Sword sage node changed')
    require(step['outputs']['bool'] == ['IsAfter', 'IsBefore', 'IsEqual'], 'Sword step outputs changed')
    require(a.node(1)['name'] == 'OperateAND' and a.node(1)['inputs'][0]['src'] == (-100, 2), 'Sword AND changed')
    require(struct.unpack_from('<hh', data, multi) == (2, 2), 'Sword source changed')
    struct.pack_into('<hh', out, multi, 2, 1)
    return bytes(out)


def action(flow, index):
    e = flow.event(index)
    require(e['type'] == 'action', 'Expected event action')
    a = flow.actors()[e['actor']]
    return a['name']+'.'+a['actions'][e['action']]


def skip_deku_wrapper(data):
    f = Flow(data); out = bytearray(data)
    require(f.entry_points()['KokiriForest_Meet_DekuTree_MeetDekuTree_01'][0] == 5, 'Deku entry changed')
    require(action(f, 5) == 'Player_Event.EventTriggerPlayerEventStartWithDrawn' and f.event(5)['next'] == 3, 'Deku start changed')
    require(action(f, 3) == 'Player_Event.EventTriggerParticipateEvent' and f.event(3)['next'] == 12, 'Deku participant changed')
    require(action(f, 1) == 'EventSystemActor.EventTransition' and
            f.params(f.event(1)['params'])['EventName'] == 'Dm_Kokiri_0075', 'Deku transition changed')
    # Keep player participation, bypass the camera/fade/0070 movie, enter the state-only 0075.
    struct.pack_into('<H', out, f.event(3)['next_field'], 1)
    return bytes(out)


def skip_deku_scene(data):
    f = Flow(data); out = bytearray(data)
    entry, pos = f.entry_points()['EntryPoint0']
    require(entry == 94, 'Deku scene entry changed')
    require(action(f, 58) == 'GameDataActor.EventTriggerSetGameDataBool' and f.event(58)['next'] == 56, 'Deku mouth setter changed')
    params = f.params(f.event(58)['params'])
    require(params['GameDataName'] == MOUTH and params['Value'] == {'type_code':3, 'raw_u32':2147483649}, 'Deku mouth flag changed')
    for index, quest, step, nxt in [(56, 'Meet_DekuTree', 'Complete', 57), (57, 'Get_StoneOfForest', 'GoInside', 65535)]:
        require(action(f, index) == 'ChallengeSystemActor.EventExecuteProgressChallengeStep', 'Deku quest action changed')
        params = f.params(f.event(index)['params'])
        require(params['ChallengeName'] == quest and params['StepName'] == step and f.event(index)['next'] == nxt, 'Deku quest path changed')
    struct.pack_into('<H', out, pos, 58)
    return bytes(out)
