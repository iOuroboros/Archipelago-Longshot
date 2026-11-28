"""Drive only the ordinary fallback pot from a delayed read of its saved AP receipt."""
import hashlib
import struct
from .access_contract import require
from .ainb_gate import add_input_plugs, append_string, rename_file
from .fountain_ice_ai import _append_node

BASE = 'Logic/KokiriForest_Child_Level_Npc_Kokiri_011_Child_c42e.logic.module.ainb'
DELAY = 'Logic/SpiritTemple_Level_Room_32_Prefab_0423.logic.module.ainb'
INSTANCE = 'InterestSpotActor_3ade'
FRAMES = 150.0


def delay_graph(base, timer, name, flag):
    from ainb import Ainb
    from ainbedit import Layout, summary, u32
    original = summary(base)
    require([n[0] for n in original] == ['ActorLogicSimpleActor', 'HoldGameDataGetBoolSimple']
            and original[0][4] == [(1, 'Logic_Create')], 'Unexpected fallback actor template')
    spec = summary(timer)[2]
    require(spec[0] == 'HoldGeneralDelayBool' and spec[4] == [(0, 'Bool')]
            and spec[1][0][-1] == 1, 'Unexpected native delay template')
    data, offset = append_string(base, flag)
    data = bytearray(data)
    inp = next(v for v in Ainb(data).node(1)['inputs'] if v['name'] == 'GameDataNameBool')
    struct.pack_into('<I', data, inp['entry'] + 12, offset)
    data, delay = _append_node(bytes(data), timer, 2, constants={'Frame': FRAMES}, wires={'Bool': (1, 0)})
    data = add_input_plugs(data, delay, ['Bool'], 1)
    data = bytearray(data)
    lay = Layout(data)
    field = Ainb(data).node(0)['inputs'][0]
    require(field['src'] == (1, 0) and field['name'] == 'Logic_Create', 'Wrong refill spawn gate')
    struct.pack_into('<h', data, field['entry'] + 4, delay)
    struct.pack_into('<I', data, u32(data, lay.body(0) + 0xa4), delay)
    qbase, count = struct.unpack_from('<HH', data, lay.node(0) + 0x24)
    ordinal = u32(data, 0x4c) + 4*qbase
    require(count == 1 and u32(data, ordinal) == 1 and delay == 2, 'Unexpected actor dependency order')
    struct.pack_into('<I', data, ordinal, delay)
    result = rename_file(bytes(data), name + '.logic.module')
    nodes = summary(result)
    require(nodes[0][4] == [(2, 'Logic_Create')] and nodes[1][1][1][-1] == flag
            and nodes[2][4] == [(1, 'Bool')] and nodes[2][1][2][-1] == FRAMES,
            'Refill delay graph verification failed')
    return result


def group_for(pot, name):
    from bymlw import U64
    value = int.from_bytes(hashlib.sha256(('refill-timer/' + str(pot['Hash'])).encode()).digest()[:8], 'little')
    return {'Hash': U64(value), 'Logic': 'Logic/Module/AP_PotRefill/'+name+'.logic.module.ain',
            'References': [{'Id': INSTANCE,'Path': INSTANCE,'Reference': pot['Hash']}]}
