"""Exact-build access wiring. No inventory, reward, or Ganon-completion writes."""

TRIAL_COUNT = 'InsideGanonCastle_Dungeon_Barrier_Count'


def trial_counter(data, count):
    """Change one saved Int default in place, without rebuilding GameData."""
    import struct
    from reader import Byml
    from hashes import murmur3
    from access_patches import require
    require(type(count) is int and 0 <= count <= 6, 'Invalid trial count')
    parsed = Byml(data)
    endian = parsed.e
    order = 'little' if endian == '<' else 'big'
    def field(offset, key):
        require(data[offset] == 0xc1, 'Expected dictionary')
        n = int.from_bytes(data[offset+1:offset+4], order)
        found = []
        for i in range(n):
            pos = offset + 4 + i*8
            index = int.from_bytes(data[pos:pos+3], order)
            if parsed.keys[index] == key:
                found.append((data[pos+3], struct.unpack_from(endian+'I', data, pos+4)[0], pos+4))
        require(len(found) == 1, 'Missing/duplicate trial data field: ' + key)
        return found[0]
    _, root, _ = field(struct.unpack_from(endian+'I', data, 12)[0], 'Data')
    kind, array, _ = field(root, 'Int')
    require(kind == 0xc0 and data[array] == 0xc0, 'Expected integer array')
    n = int.from_bytes(data[array+1:array+4], order)
    pointers = array + 4 + ((n+3)&~3)
    hits = []
    for i in range(n):
        require(data[array+4+i] == 0xc1, 'Expected Int record')
        rec = struct.unpack_from(endian+'I', data, pointers+4*i)[0]
        kind, hash_value, _ = field(rec, 'Hash')
        if hash_value != murmur3(TRIAL_COUNT.encode()): continue
        require(kind == 0xd3, 'Expected uint hash')
        kind, old, pos = field(rec, 'DefaultValue')
        require(kind == 0xd1 and old == 6, 'Original trial counter changed')
        require(field(rec, 'SaveFileIndex')[1] == 0 and field(rec, 'ResetTypeValue')[1] == 8,
                'Trial counter is no longer saved with the adventure')
        hits.append(pos)
    require(len(hits) == 1, 'Trial counter missing or duplicated')
    out = bytearray(data)
    struct.pack_into(endian+'i', out, hits[0], count)
    return bytes(out)


def trial_flags(required_trials):
    from .access_contract import TRIALS
    # Complete only the barriers the seed omits. Required barriers retain their
    # native clearing events. These flags never represent Ganon's defeat.
    flags = {'InsideGanonCastle_Dungeon_BarrierRemove_' + name.split()[0]: name not in required_trials
             for name in TRIALS}
    if not required_trials:
        # The main barrier and post-dispel room actors use separate saved flags.
        # Both are needed when no final trial event will run the normal sequence.
        flags['InsideGanonCastle_IsAllBarrierClear'] = True
        flags['HavePlayedEvent.Dm_InsideGanonCastle_0090'] = True
    return flags


def gate(data, opened_variant):
    from ainb import Ainb
    from access_patches import require
    from extra_patches import wire
    a = Ainb(data)
    require(a.n_nodes == 3 and a.node(1)['name'] == 'ActorLogicAttackBootUpActor' and
            a.node(0)['name'] == 'ActorLogicGroundControlResidentMoveTo', 'Gate graph changed')
    require(a.node(2)['inputs'][0]['value'] == 'Work/Challenge/Get_StoneOfFire.game__challenge__Challenge.gyml',
            'Gate quest changed')
    # The two child gate shutters are separate map actors, selected by quest
    # state. Disable both shutters, retaining the guard and all letter/shop logic.
    return wire(data, 1, 'Logic_Create', (2, 1 if opened_variant else 0), (-1, 0), False)


def jabu(data):
    from ainb import Ainb
    from access_patches import require
    from extra_patches import wire
    a = Ainb(data)
    require(a.n_nodes == 23 and a.node(10)['name'] == 'ActorLogicJabuJabu' and
            a.node(0)['name'] == 'Common_FieldDungeonEntranceSet_bad1.logic.module' and
            a.node(2)['inputs'][1]['value'] == 'JabJabOpenedMouth', 'Jabu entrance graph changed')
    # Enable the real dungeon entrance as well as the visible mouth. Merely
    # opening the model would leave the fish-gated entrance absent.
    data = wire(data, 0, 'PrefabAllCreate', (2, 0), (-1, 0), True)
    data = wire(data, 0, 'PrefabAllDelete', (13, 0), (-1, 0), False)
    data = wire(data, 10, 'IsInKeepOpenMouthArea', (20, 1), (-1, 0), True)
    return wire(data, 10, 'IsInOpenMouthArea', (21, 1), (-1, 0), True)


def patches(options):
    if options['kakariko_gate'] == 1:
        yield ('Logic/KakarikoVillage_Child_OpenGate_Prefab_1fcc.logic.module.ainb',
               lambda data: gate(data, True), 'e84765d21bf1682394239d1ddad09d033367a6b5afd026b0f7fa6b839ac171b0')
        yield ('Logic/KakarikoVillage_Child_GateClose_Prefab_6b8b.logic.module.ainb',
               lambda data: gate(data, False), '8ca3b3b12e9496ba4393a219296f48055375e3e1211328e06c7a6588a7f1e3e3')
    if options['jabu_jabu'] == 1:
        yield ('Logic/ZoraFountain_Child_Prefab_41c4.logic.module.ainb', jabu,
               '4d7e5bacaa62436476879993a52e7e9d88ca8291f764a4a9a68ccc526f9dc504')
