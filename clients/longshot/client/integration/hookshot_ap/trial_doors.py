"""Medallion-locked trial entrances, independent of the selected barrier trials.

Five lobby doors receive private reader-only modules. The Light entrance keeps
its native enemy-lock graph and strength rock, with only its unlocked entrance
side gated. No acquisition flag, key, reward or trial-clear state is written.
These are statically validated asset bindings, not gameplay-verified releases.
"""
import copy
import hashlib
import math
from pathlib import Path
from .access_contract import require

MAP = 'Banc/InsideGanonCastle/InsideGanonCastle_Static.bcett.byml.zs'
LOBBY = 'Logic/InsideGanonCastle_Level_Room_01_Prefab_60fe.logic.module.ainb'
LIGHT = 'Logic/InsideGanonCastle_Level_Room_12_Prefab_6f15.logic.module.ainb'
TEMPLATE = 'Logic/DungeonSwitchShutterSet_3e0e.logic.module.ainb'
DONOR = 'Logic/GanonCastle_Level_Field_00_Prefab_14ba.logic.module.ainb'
GROUP = 12867167176094555620
# color, parent node, nested instance, door hash, native barrier-event door hash
DOORS = (
    ('Spirit', 12, '33ce', 609021425778003787, 9280501248130802789),
    ('Water', 13, 'a3c2', 7124800717538768497, 9454360734666596216),
    ('Forest', 15, 'dcaf', 2419854912261814384, 16547757579712762477),
    ('Fire', 16, '00d6', 399054663657392680, 8540530808124215779),
    ('Shadow', 17, '6f86', 8495610940054253979, 15970872372384393881),
)
COLORS = tuple(d[0] for d in DOORS) + ('Light',)
LIGHT_DOOR = 936558425084482814


def module_name(color):
    require(color in COLORS, 'Unknown trial color')
    return 'LongshotAP_TrialDoor_' + color + '.logic.module'


def expression_name(color):
    require(color in COLORS, 'Unknown trial color')
    return 'LongshotAP_NoMedal_' + color


def add_predicates(data):
    from bymlw import loads, U64
    from hashes import murmur3
    from .bridge_conditions import append_expression
    rows = loads(data)[0]['Data']['BoolExp']
    require(any(len(r['Values']) == 2 and r['Values'][0][0] == 0 and r['Values'][1] == [5] for r in rows),
            'Native Boolean negation encoding missing')
    for color in COLORS:
        flag = 'IsGet.Item_Medal_' + color
        data = append_expression(data, expression_name(color), [[U64(0), U64(murmur3(flag.encode()))], [U64(5)]], (flag,))
    return data


def map_modules(data):
    from bymlw import loads, dumps
    root, meta = loads(data); before = copy.deepcopy(root)
    groups = [g for g in root['AiGroups'] if g['Hash'] == GROUP]
    require(len(groups) == 1 and groups[0]['Logic'].endswith(Path(LOBBY).name[:-1]), 'Trial lobby group changed')
    group = groups[0]; actors = {a['Hash']: a for a in root['Actors']}
    for color, _, suffix, door_hash, barrier_hash in DOORS:
        instance = 'DungeonSwitchShutterSet_3e0e_' + suffix
        refs = [r for r in group['References'] if r.get('InstanceName') == instance]
        require(len(refs) == 1 and refs[0]['Logic'] ==
                'Logic/Module/DungeonSwitchShutterSet/DungeonSwitchShutterSet_3e0e.logic.module.ain',
                'Trial door module reference changed')
        ref = refs[0]; path = ref['Path'].rsplit('/', 1)[0]
        require(any(r.get('Reference') == door_hash and r['Path'] == path+'/ShutterLocator_Door_d34c'
                    for r in group['References']), 'Trial door instance binding changed')
        door = actors[door_hash]; barrier = actors[barrier_hash]
        require(door['Gyaml'] == 'Obj_InsideGanonCastle_SwitchShutter_A_01' and
                barrier['Dynamic']['NomralEvent'] == 'InsideGanonCastle_LookBarrierFromDoor_' + color,
                'Trial color/event mapping changed')
        # Native barrier door and lobby entrance are on the same radial branch.
        a = (door['Translate'][0], door['Translate'][2]+21)
        b = (barrier['Translate'][0], barrier['Translate'][2]+21)
        cosine = sum(x*y for x, y in zip(a,b))/(sum(x*x for x in a)*sum(y*y for y in b))**0.5
        require(cosine > .97, 'Trial entrance no longer aligns with its color branch')
        ref['Logic'] = 'Logic/Module/LongshotAP_TrialDoor/' + module_name(color) + '.ain'
    require(actors[LIGHT_DOOR]['Dynamic']['DefaultDungeonRoomIndex'] == 12, 'Light entrance changed')
    light_groups = [g for g in root['AiGroups'] if g['Logic'].endswith(Path(LIGHT).name[:-1])]
    require(len(light_groups) == 1 and any(r.get('Reference') == LIGHT_DOOR and
            r['Path'] == '_9b8e/ShutterLocator_Door_fb86' for r in light_groups[0]['References']) and
            any(r.get('InstanceName') == 'DungeonSwitchShutterWithLockSet_3b94_51d5' and
                r['Path'] == '_9b8e/AiGroup' for r in light_groups[0]['References']), 'Light entrance binding changed')
    # Local +Z points away from the lobby into the trial; MinusZ is the
    # entrance side. Do not accidentally replace the opposite enemy lock.
    light = actors[LIGHT_DOOR]; rotation = light['Rotate']
    require(abs(rotation[0]) < .001 and abs(rotation[2]) < .001 and
            -light['Translate'][0]*math.sin(rotation[1]) + (-21-light['Translate'][2])*math.cos(rotation[1]) < -30,
            'Light door orientation changed')
    result = dumps(root, **meta); restored = loads(result)[0]
    require(restored == root, 'Trial map roundtrip failed')
    changed_group = next(g for g in restored['AiGroups'] if g['Hash'] == GROUP)
    for ref, old in zip(changed_group['References'], next(g for g in before['AiGroups'] if g['Hash'] == GROUP)['References']):
        if ref.get('InstanceName') in {'DungeonSwitchShutterSet_3e0e_'+d[2] for d in DOORS}:ref['Logic'] = old['Logic']
    require(restored == before, 'Trial map changed unrelated actors or logic')
    return result


def compile_trial_doors(romfs, reader, outputs, inputs, plan):
    mode = plan['options'].get('medallion_locked_trials')
    require(type(mode) is int and mode in (0,1) and type(plan['slot_data'].get('medallion_locked_trials')) is int and
            plan['slot_data']['medallion_locked_trials'] == mode, 'Medallion trial option/server mismatch')
    meta = dict(compiled=True, enabled=bool(mode), runtime_verified=False, saved_flags_written=[],
                rewards_granted=[], pending=[], files_changed=[])
    if not mode:return meta
    from .trial_door_sources import SOURCES
    from .ainb_gate import append_bool_expression, wire_constant_bool, rename_module, rename_file
    from .chest_marker import patch_sizes
    from ainbedit import Layout, u32
    root = Path(romfs); originals = {}
    for rel, expected in SOURCES.items():
        raw = reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == expected, 'Unsupported trial-door source: '+rel)
        originals[rel] = raw
    def current(rel):return reader.decompress(outputs[rel]) if rel in outputs else originals[rel]
    # Existing bridge compiler changes this donor in outputs; copy the original
    # reader template instead, and leave the bridge overlay intact.
    donor = originals[DONOR]; changes = {}; added = {}; growth = {}
    require(current(LOBBY) == originals[LOBBY] and current(LIGHT) == originals[LIGHT], 'Trial controller already modified')
    lobby = originals[LOBBY]
    for color, node, _, _, _ in DOORS:
        name = module_name(color); rel = 'Logic/'+name+'.ainb'
        require(rel not in outputs and not (root/rel).exists(), 'Trial module already exists')
        graph, query = append_bool_expression(originals[TEMPLATE], donor, 4, expression_name(color))
        graph = wire_constant_bool(graph, 0, ['LockMinusZ','LockPlusZ'], query)
        graph = rename_file(graph, name)
        require(Layout(graph).string(u32(graph,8)) == name, 'Private trial module name mismatch')
        changes[rel] = graph; added[rel] = len(graph)
        lobby = rename_module(lobby, node, name)
    changes[LOBBY] = lobby
    light, query = append_bool_expression(originals[LIGHT], donor, 4, expression_name('Light'))
    # The exterior is MinusZ; PlusZ remains connected to the native enemy-lock
    # expression. The second room door (node 13), lattice and rock are untouched.
    changes[LIGHT] = wire_constant_bool(light, 12, ['LockMinusZ'], query)
    changes[MAP] = map_modules(current(MAP))
    gd = next(k for k in originals if k.startswith('GameData/'))
    changes[gd] = add_predicates(current(gd))
    table = next(k for k in originals if '.rsizetable' in k)
    for rel, raw in changes.items():
        if rel not in added:growth[rel.removesuffix('.zs')] = len(raw)-len(current(rel))
    changes[table] = patch_sizes(current(table), growth, added)
    packed = {}
    for rel, raw in changes.items():
        data = reader.zstd.ZstdCompressor(level=10).compress(raw) if rel.endswith('.zs') else raw
        require(reader.decompress(data) == raw, 'Trial resource compression failed')
        packed[rel] = data
    # Atomic publish: a source mismatch or later validation cannot leak a partial overlay.
    outputs.update(packed)
    inputs.update({k: hashlib.sha256(v).hexdigest() for k,v in originals.items()})
    meta.update(files_changed=sorted(packed), private_door_modules=5, trial_entrances=6,
                light_strength_and_enemy_locks_preserved=True, selected_barriers_unchanged=True,
                reads=['IsGet.Item_Medal_'+c for c in COLORS], resource_growth=growth)
    return meta
