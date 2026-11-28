"""King Zora access via native schedules, without completing quests or granting rewards.

Open and closed-as-child have schedule bindings. Fully closed has an experimental
adult anchor/ice placement binding tied to the child letter event. All modes
still require gameplay verification; compilation is not gameplay certification.
"""
import copy
import hashlib
import struct
from pathlib import Path
from .access_contract import require

PACK = 'Pack/AIScheduleParam.pack.zs'
PREFIX = 'Component/AIScheduleParam/'
SUFFIX = '.game__component__AIScheduleParam.bgyml'
CHILD_EARLY = PREFIX + 'Get_StoneOfWater_Step01_Npc_Zora_KingZora_child' + SUFFIX
ACTION1, ACTION2 = 4013411249, 3610578669
LETTER_DELIVERED = 'Get_StoneOfWater_IsAfter_Step06_Exp'


def patch_adult_anchors(data, blocking_position, blocking_srt_hash):
    """Select the adult's existing Action2 anchor by actual child letter delivery.

    Only stateless reference anchors are duplicated. King Zora, his ice and their
    save identities remain unchanged. Presence predicates are complementary.
    This is a development candidate until native anchor resolution is play-tested.
    """
    from bymlw import loads, dumps, U64, U32
    value, meta = loads(data)
    actors = value['Actors']
    kings = [a for a in actors if a['Gyaml'] == 'Npc_Zora_KingZora_adult']
    require(len(kings) == 1, 'Missing or duplicate adult King Zora')
    king = kings[0]
    linked = {x['Dst'] for x in king['Links'] if x['Gyaml'] == 'Reference'}
    anchors = [a for a in actors if a['Hash'] in linked and a['Gyaml'] == 'AnchorAction2']
    require(len(anchors) == 1, 'Adult Action2 anchor is missing or already patched')
    anchor = anchors[0]
    require('Presence' not in anchor and 'Links' not in anchor and
            anchor.get('Phive', {'Placement': {'ID': anchor['Hash']}}) == {'Placement': {'ID': anchor['Hash']}},
            'Adult anchor unexpectedly has presence, physics constraints or linked state')
    require(len(blocking_position) == 3 and all(abs(a-b) < 0.001 for a,b in
            zip(anchor['Translate'], (64.67,119.28,12.96))), 'Adult anchor geometry changed')
    blocked = copy.deepcopy(anchor)
    digest = hashlib.sha256(('longshot-ap/fountain-anchor/' + str(anchor['Hash'])).encode()).digest()
    blocked['Hash'] = U64(int.from_bytes(digest[:8], 'little'))
    if 'Phive' in blocked:blocked['Phive']['Placement']['ID'] = blocked['Hash']
    require(blocked['Hash'] not in {a['Hash'] for a in actors}, 'Fountain anchor identity collision')
    blocked['Translate'] = list(struct.unpack('<3f', struct.pack('<3f', *blocking_position)))
    blocked['SRTHash'] = U32(blocking_srt_hash)
    for a, negation in ((anchor, False), (blocked, True)):
        a['Presence'] = dict(FlagName=LETTER_DELIVERED, IsNegation=negation, IsCheckLazy=False)
    actors.append(blocked)
    king['Links'].append(dict(Dst=blocked['Hash'], Src=king['Hash'], Gyaml='Reference'))
    out = dumps(value, **meta)
    require(loads(out)[0] == value, 'Adult fountain anchor roundtrip failed')
    return out


def schedules(value):
    return [value.get('DefaultSchedule', {}), *value.get('ConditionalSchedule', [])]


def resolve_schedule(name, records, seen=()):
    require(name not in seen, 'Schedule inheritance cycle')
    require(name in records, 'Missing schedule parent: ' + name)
    value = copy.deepcopy(records[name])
    parent = value.pop('$parent', None)
    if parent is None:
        return value
    require(parent.startswith('Work/Component/AIScheduleParam/') and parent.endswith('.gyml'),
            'Unexpected schedule parent')
    parent_name = parent.removeprefix('Work/').removesuffix('.gyml') + '.bgyml'
    base = resolve_schedule(parent_name, records, (*seen, name))
    def merge(left, right):
        result = copy.deepcopy(left)
        for k, v in right.items():
            result[k] = merge(result[k], v) if isinstance(v, dict) and isinstance(result.get(k), dict) else copy.deepcopy(v)
        return result
    return merge(base, value)


def patch_child_schedule(data):
    from bymlw import loads, dumps, U32
    value, meta = loads(data)
    original = copy.deepcopy(value)
    entries = schedules(value)
    require(len(entries) == 2 and all(len(s.get('ActionSchedule', [])) == 1 for s in entries),
            'Early King Zora schedule changed')
    for schedule in entries:
        action = schedule['ActionSchedule'][0]
        require('ActionType' not in action, 'Early King Zora action already modified')
        action['ActionType'] = U32(ACTION2)
    out = dumps(value, **meta)
    restored, _ = loads(out)
    require(restored == value, 'Schedule roundtrip failed')
    for schedule in schedules(restored):
        del schedule['ActionSchedule'][0]['ActionType']
    require(restored == original, 'Schedule changed dialogue, conditions or rewards')
    return out


def inspect_schedules(records):
    """Resolve every child/adult quest stage, retaining its actual dialogue entries."""
    result = {}
    for name in records:
        if 'KingZora_' not in name:
            continue
        value = resolve_schedule(name, records)
        actions = [a.get('ActionType', ACTION1) for s in schedules(value) for a in s.get('ActionSchedule', [])]
        require(actions and all(a in (ACTION1, ACTION2) for a in actions), 'Unknown King Zora action')
        result[name] = actions
    require(len(result) == 29, 'King Zora schedule coverage changed')  # 27 quest stages + 2 loose defaults
    return result


def compile_fountain(romfs, reader, outputs, inputs, plan):
    from bymlw import loads
    from reader import parse_sarc
    from .fountain_sources import SOURCES, CLOSED_SOURCES
    from .native_resources import replace_pack_members
    from .chest_marker import patch_sizes
    mode = plan['options'].get('zoras_fountain')
    require(type(mode) is int and mode in range(3) and
            type(plan['slot_data'].get('zoras_fountain')) is int and
            plan['slot_data']['zoras_fountain'] == mode, 'Fountain option/server mismatch')
    meta = dict(mode=mode, compiled=False, runtime_verified=False, quest_flags_written=[],
                rewards_granted=[], pending=[], files_changed=[])
    root = Path(romfs)
    originals = {}
    for rel, expected in {**SOURCES, **(CLOSED_SOURCES if mode == 0 else {})}.items():
        data = reader.decompress((root / rel).read_bytes())
        require(hashlib.sha256(data).hexdigest() == expected, 'Unsupported fountain resource: ' + rel)
        require(rel not in outputs or reader.decompress(outputs[rel]) == data,
                'Unrecognized fountain overlay: ' + rel)
        originals[rel] = data
    packed_records = parse_sarc(originals[PACK])
    records = {n: loads(d)[0] for n, d in packed_records.items() if 'KingZora_' in n}
    for age in ('child', 'adult'):
        rel = PREFIX + 'Npc_Zora_KingZora_' + age + SUFFIX
        records[rel] = loads(originals[rel])[0]
    challenges = loads(originals['RSDB/Challenge.Product.111.rstbl.byml.zs'])[0]
    quest_schedules = {p['Schedule'].removeprefix('Work/').removesuffix('.gyml') + '.bgyml'
        for quest in challenges for step in quest['Steps'] for p in step['Participants']
        if 'Npc_Zora_KingZora_' in p['ActorName']}
    require(len(quest_schedules) == 27 and quest_schedules <= records.keys(),
            'Uncovered King Zora quest schedule')
    before = inspect_schedules(records)
    require(all(all(a == ACTION2 for a in acts) for n, acts in before.items() if 'KingZora_adult' in n),
            'Native adult King Zora no longer starts offside')
    # Validate the anchors actually linked to each King, including the thawed map.
    for age in ('Child', 'Adult', 'Adult_Alternative'):
        rel = 'Banc/ZoraDomain/ZoraDomain_' + age + '_Static.bcett.byml.zs'
        actors = loads(originals[rel])[0]['Actors']
        kings = [a for a in actors if a['Gyaml'] == 'Npc_Zora_KingZora_' + age.split('_')[0].lower()]
        require(len(kings) == 1, 'Missing or duplicate King Zora')
        linked = {link['Dst'] for link in kings[0]['Links']}
        anchors = [a for a in actors if a['Hash'] in linked and a['Gyaml'] == 'AnchorAction2']
        require(len(anchors) == 1 and all(abs(a-b) < 0.001 for a,b in
                zip(anchors[0]['Translate'], (64.67,119.28,12.96))), 'Offside King Zora anchor changed')
    changes = {}; growth = {}; added = {}
    if mode == 0:
        from .fountain_closed import compile_closed
        changes, growth, added = compile_closed(originals)
        meta.update(experimental=True, letter_predicate=LETTER_DELIVERED,
                    pending=['Native gameplay: adult anchor selection while frozen/thawed, collision, thaw-event framing, tunic and trade rewards'])
    if mode == 2:
        changed = patch_child_schedule(packed_records[CHILD_EARLY])
        records[CHILD_EARLY] = loads(changed)[0]
        after = inspect_schedules(records)
        require(all(all(a == ACTION2 for a in acts) for acts in after.values()), 'A quest stage still blocks open fountain')
        changes[PACK] = replace_pack_members(originals[PACK], {CHILD_EARLY: changed})
        growth[PACK.removesuffix('.zs')] = len(changes[PACK]) - len(originals[PACK])
        growth[CHILD_EARLY] = len(changed) - len(packed_records[CHILD_EARLY])
    if changes:
        tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
        require(len(tables) == 1, 'Missing fountain resource table')
        table = tables[0].relative_to(root).as_posix()
        raw_table = reader.decompress(tables[0].read_bytes())
        current = reader.decompress(outputs[table]) if table in outputs else raw_table
        changes[table] = patch_sizes(current, growth, added)
        originals[table] = raw_table
    compressed = {n: reader.zstd.ZstdCompressor(level=10).compress(d) if n.endswith('.zs') else d for n,d in changes.items()}
    require(all(reader.decompress(compressed[n]) == d for n,d in changes.items()), 'Fountain compression failed')
    outputs.update(compressed)
    inputs.update({n: hashlib.sha256(d).hexdigest() for n,d in originals.items()})
    meta.update(compiled=True, schedule_count=len(before), quest_schedule_count=len(quest_schedules), files_changed=sorted(changes),
                resource_growth=growth, added_resources=sorted(added), letter_trade_and_tunic_events_preserved=True,
                native_red_ice_preserved=(mode != 0), native_red_ice_identity_and_thaw_logic_preserved=True)
    return meta
