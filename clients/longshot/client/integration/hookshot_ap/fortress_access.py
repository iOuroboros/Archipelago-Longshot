"""New-save Gerudo rescue settings; never edits an existing adventure.

Normal is byte-identical. Free prepares only the completed rescue, not the Spirit
Temple quest's Complete state. Fast retains the native outside-calling carpenter.
Its correspondence to SoH's one-torch route remains a validation dependency, not
a certified full-world location binding. Native gameplay is not verified.
"""
import copy
import hashlib
from pathlib import Path
from .access_contract import require

GAME_DATA = 'GameData/GameDataList.Product.110.byml.zs'
QUEST_HASH = 421043869
NOT_READY, STEP02 = 1471695344, 240843480
COUNTER = 'GerudoFortress_Meet_FourCarpenter_NumOfCarpenter'
CELL_MODULES = ('01_fe0d', '02_a38e', '03_da02', '04_cd7f')
SHUTTER = 'GerudoFortress_SwitchShutterSet_CarpenterSet_03_a01a.logic.module'
CARD = 'Gerudo Membership Card'
FAST_RETAINED_NPC = 16
FAST_RETAINED_MODULE = CELL_MODULES[3]


def rescue_defaults(mode):
    """Initialize only the rescues omitted by a rolled Fast/Free option."""
    require(type(mode) is int and mode in (1, 2), "Expected Fast or Free fortress")
    changes = {}
    omitted = tuple(n for n in range(13, 17) if mode == 2 or n != FAST_RETAINED_NPC)
    for number in omitted:
        npc = f'Npc_Hylia_{number:03}_Adult'
        for name in ('GerudoFortress_Saved_' + npc, 'Found_' + npc,
                     'GerudoFortress_DestroyGerudoThief_' + npc):
            changes['Bool', name] = False, True
        # These mark the removed native key drops, not possessed dungeon keys.
        changes['Bool', f'IsGet_SmallKey_GerudoFortress.SmallKey{number-12:02}'] = False, True
    for suffix, before, after in [('Found', 0, len(omitted)), ('Helped', 0, len(omitted)), ('Helped_02', 4, 4-len(omitted))]:
        changes['Int', COUNTER + suffix] = before, after
    return changes


def free_defaults():
    return rescue_defaults(2)


def patch_defaults(data, mode=2):
    from bymlw import loads, dumps, U32
    from hashes import murmur3
    root, meta = loads(data)
    original = copy.deepcopy(root)
    touched = []
    selected = rescue_defaults(mode)
    for (kind, name), (before, _) in free_defaults().items():
        after = selected.get((kind, name), (before, before))[1]
        hits = [row for row in root['Data'][kind] if row['Hash'] == murmur3(name.encode())]
        require(len(hits) == 1, 'Missing or duplicate fortress field: ' + name)
        row = hits[0]
        require(row['SaveFileIndex'] == 0 and row['ResetTypeValue'] == 8 and
                type(row['DefaultValue']) is type(before) and row['DefaultValue'] == before,
                'Fortress field is modified or not saved: ' + name)
        row['DefaultValue'] = after
        touched.append((kind, row['Hash'], before))
    quests = [row for row in root['Data']['Enum'] if row['Hash'] == QUEST_HASH]
    require(len(quests) == 1, 'Missing Spirit quest state')
    quest = quests[0]
    require(quest['SaveFileIndex'] == 0 and quest['ResetTypeValue'] == 8 and
            quest['DefaultValue'] == NOT_READY and
            quest['RawValues'][:4] == ['NotReady', 'Ready', 'Step01', 'Step02'] and
            quest['Values'][3] == STEP02 and quest['RawValues'][-1] == 'Complete' and
            quest['Values'][-1] != STEP02, 'Spirit quest progression changed')
    if mode == 2:
        quest['DefaultValue'] = U32(STEP02)
    # Fast keeps the original quest start and final-rescue reward sequence.
    out = dumps(root, **meta)
    decoded, _ = loads(out)
    require(decoded == root, 'Fortress defaults roundtrip failed')
    # Existing AP receipts, inventory, keys, other quests, and reward flags stay.
    for kind, h, value in [*touched, ('Enum', QUEST_HASH, U32(NOT_READY))]:
        next(row for row in decoded['Data'][kind] if row['Hash'] == h)['DefaultValue'] = value
    require(decoded == original, 'Unrelated save state changed')
    return out


def patch_cell(data, module):
    """Remove only an already-rescued cell barrier and its rescue-event trigger.

Disabling the complete shutter module also removes its chain and navmesh cutter.
Do not change the shared door template or any key-bearing dungeon door.
"""
    from ainb import Ainb
    from extra_patches import wire
    a = Ainb(data)
    door, event = (1, 0) if module == '02_a38e' else (0, 1)
    require(module in CELL_MODULES and a.n_nodes == 7 and a.node(door)['name'] == SHUTTER
            and a.node(event)['name'] == 'ActorLogicEventRequestActor', 'Fortress cell graph changed')
    out = wire(data, door, 'PrefabAllCreate', (-1, 0), (-1, 0), False)
    out = wire(out, door, 'PrefabAllDelete', (-1, 0), (-1, 0), True)
    return wire(out, event, 'EventRequestTrigger', (3, 1), (-1, 0), False)


def compile_fortress(romfs, reader, outputs, inputs, plan):
    mode = plan['options'].get('fortress_carpenters')
    require(type(mode) is int and mode in range(3) and
            type(plan['slot_data'].get('fortress_carpenters')) is int and
            plan['slot_data']['fortress_carpenters'] == mode, 'Fortress option/server mismatch')
    meta = dict(mode=mode, compiled=False, runtime_verified=False, new_save_only=True,
                files_changed=[], rewards_granted=[], pending=[], save_binding_required=True)
    if mode == 0:
        meta.update(compiled=True, native_rescue_preserved=True)
        return meta
    from .starting_contract import validate_starting
    start = validate_starting(plan)
    if mode == 2:
        require([r['count'] for r in start['items'] if r['item'] == CARD] == [1],
                'Free fortress requires the server-authoritative precollected membership card')
    from .fortress_sources import SOURCES
    from .chest_marker import patch_sizes
    root = Path(romfs)
    originals = {}
    for rel, expected in SOURCES.items():
        source = root / rel
        if rel.startswith('EventFlow/') and (root / 'Event' / rel).is_file():
            source = root / 'Event' / rel
        data = reader.decompress(source.read_bytes())
        require(hashlib.sha256(data).hexdigest() == expected, 'Unsupported fortress resource: ' + rel)
        if rel != GAME_DATA:
            require(rel not in outputs or reader.decompress(outputs[rel]) == data,
                    'Unrecognized fortress overlay: ' + rel)
        originals[rel] = data
    if mode == 1:
        from .fortress_identity import validate_fast_cell
        validate_fast_cell(originals)
    current = reader.decompress(outputs.get(GAME_DATA, (root / GAME_DATA).read_bytes()))
    changes = {GAME_DATA: patch_defaults(current, mode)}
    growth = {GAME_DATA.removesuffix('.zs'): len(changes[GAME_DATA]) - len(current)}
    for module in CELL_MODULES:
        if mode == 1 and module == FAST_RETAINED_MODULE:
            continue
        rel = 'Logic/GerudoFortress_Common_Level_CarpenterSet_' + module + '.logic.module.ainb'
        changes[rel] = patch_cell(originals[rel], module)
        growth[rel] = len(changes[rel]) - len(originals[rel])
    tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables) == 1, 'Missing fortress resource table')
    rel = tables[0].relative_to(root).as_posix()
    original_table = reader.decompress(tables[0].read_bytes())
    table = reader.decompress(outputs[rel]) if rel in outputs else original_table
    changes[rel] = patch_sizes(table, growth, {})
    packed = {n: reader.zstd.ZstdCompressor(level=10).compress(d) if n.endswith('.zs') else d
              for n, d in changes.items()}
    require(all(reader.decompress(packed[n]) == d for n, d in changes.items()), 'Fortress compression failed')
    # Publish only after every source, saved field, graph and resource check.
    outputs.update(packed)
    inputs.update({n: hashlib.sha256(d).hexdigest() for n, d in originals.items()})
    inputs[rel] = hashlib.sha256(original_table).hexdigest()
    meta.update(compiled=True, files_changed=sorted(changes), resource_growth=growth,
                rescued_carpenters=4 if mode == 2 else 3, remaining_carpenters=0 if mode == 2 else 1,
                native_key_drops_removed=4 if mode == 2 else 3,
                membership_card_source='native_starting: Gerudo Membership Card' if mode == 2 else 'unchanged final-rescue reward flow; AP interception pending',
                spirit_quest_start='Step02' if mode == 2 else 'unchanged', spirit_quest_complete=False,
                dependencies_pending=['Apply validated startup inventory; full-world save binding; native gameplay'])
    if mode == 1:
        meta.update(retained_native_carpenter='Npc_Hylia_016_Adult',
                    retained_native_key='IsGet_SmallKey_GerudoFortress.SmallKey04',
                    retained_native_rescue='GerudoFortress_Saved_Npc_Hylia_016_Adult',
                    intended_soh_location='GF 1 Torch Carpenter', native_route_verified=False)
        meta['pending'] = ['Native retained-cell route equivalence and full-world AP key/reward interception require validation']
    return meta
