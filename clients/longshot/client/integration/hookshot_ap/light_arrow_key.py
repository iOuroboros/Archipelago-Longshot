"""Let the adult Temple of Time award its AP placement at the rolled LACS threshold."""
import hashlib
import struct
from pathlib import Path

from .access_contract import require
from .bridge_conditions import MEDALLIONS, STONES, TOKENS, append_expression, threshold, threshold_terms
from .dungeon_completion import terms, validate_states
from .reward_events import clone_parameters, editor_class

LOCATION = 'Market ToT Light Arrow Cutscene'
STORY = 'LongshotAP_LACS_StoryReady'
ELIGIBLE = 'LongshotAP_LACS_KeyEligible'
TRIGGER = 'LongshotAP_LACS_Approach'
ENTRY = 'Market_Adult_Field_GetArrowLight'
GRAPH = 'Logic/Market_Adult_Prefab_c668.logic.module.ainb'
GRAPH_SHA = '5bbeca2aeb4fbad09ea5326e34eac533e24686b1443f00102c7422fb95f27251'
END = 65535
MODES = {3: ('stones', 3), 4: ('medallions', 6), 5: ('dungeon_rewards', 9),
         6: ('dungeons', 8), 7: ('skull_tokens', 100)}


def settings(plan):
    options = plan['options']
    slot = plan.get('slot_data', {})
    def rolled(key):
        value = options.get(key)
        require(type(value) is int and type(slot.get(key)) is int and value == slot[key],
                'Unrolled or inconsistent Light Arrow setting: ' + key)
        return value
    if 'ganons_castle_boss_key' not in options and 'ganons_castle_boss_key' not in slot:
        return 0, None
    mode = rolled('ganons_castle_boss_key')
    require(mode in range(8), 'Unknown final Boss Key mode')
    if mode < 3:
        return mode, 2 if mode == 2 else None
    suffix, maximum = MODES[mode]
    count = rolled('ganons_castle_boss_key_' + suffix + '_required')
    require(1 <= count <= maximum, 'Invalid Light Arrow cutscene threshold')
    return mode, count


def conditions(raw, mode, count, row):
    from bymlw import loads, U64
    from hashes import murmur3
    from .dungeon_gates import flag, negate, tokens
    data = loads(raw)[0]['Data']
    story_hash = 3577013
    enum, = [x for x in data['Enum'] if x['Hash'] == story_hash]
    require(enum['SaveFileIndex'] == 0 and enum['Values'][enum['RawValues'].index('Step02')] == murmur3(b'Step02'),
            'AllSage step enumeration changed')
    story = [[U64(1), U64(story_hash)], [U64(2), U64(murmur3(b'Step02'))]]
    reads = ()
    if mode == 6:
        validate_states(raw)
        eligible = threshold_terms(terms(), count)
    elif mode == 7:
        from .bridge_conditions import validate_token_counter
        validate_token_counter(raw)
        from .dungeon_gates import count as stock_at_least
        eligible = tokens(stock_at_least(TOKENS, count))
    else:
        reads = {2: MEDALLIONS[-2:], 3: STONES, 4: MEDALLIONS, 5: STONES + MEDALLIONS}[mode]
        eligible = threshold(reads, count)
    # If normal story progression reaches the scene first, it may still run.
    # Once the AP reward is collected, only the original story can request it.
    approach = (eligible + tokens(negate(flag(row['flag']))) + [[U64(3)]]
                + tokens(negate(flag(row['intent']))) + [[U64(3)]] + story + [[U64(4)]])
    raw = append_expression(raw, STORY, story, ())
    raw = append_expression(raw, ELIGIBLE, eligible, reads)
    return append_expression(raw, TRIGGER, approach, (row['flag'], row['intent']))


def patch_graph(raw, donor):
    """Replace the existing query in its scheduled slot, keeping the native touch sensor."""
    from ainb import Ainb
    from ainbedit import Layout, u32
    from .bridge_conditions import GRAPH_SHA as DONOR_SHA
    require(hashlib.sha256(raw).hexdigest() == GRAPH_SHA and hashlib.sha256(donor).hexdigest() == DONOR_SHA,
            'Unsupported Light Arrow approach graph')
    layout = Layout(raw)
    src = Layout(donor)
    reader = Ainb(donor).node(4)
    require(reader['name'] == 'HoldGameDataGetBoolExpSimple', 'Missing native expression reader')
    out = bytearray(raw)
    def string(text):
        offset = len(out) - layout.pool
        out.extend(text.encode() + b'\0')
        return offset
    node = layout.node(2)
    body = layout.body(2)
    struct.pack_into('<II', out, node+8, string(reader['name']), u32(donor, src.node(4)+12))
    # Keep the original node identity, query dependencies and plug records.
    # Only the first string input and first Boolean output belong to the new query.
    struct.pack_into('<I', out, body+0x64, 1)
    struct.pack_into('<I', out, body+0x4c, 1)
    field = Ainb(raw).node(2)['inputs'][0]['entry']
    struct.pack_into('<I', out, field, string(reader['inputs'][0]['name']))
    struct.pack_into('<I', out, field+12, string(TRIGGER))
    port = layout.io_tables[3]+4*u32(raw, body+0x48)
    donor_port = src.io_tables[3]+4*u32(donor, src.body(4)+0x48)
    struct.pack_into('<I', out, port, string('Bool') | (u32(donor, donor_port) & 0x80000000))
    area = Ainb(raw).node(1)['inputs'][0]
    multi = u32(raw, 0x38)
    require(area['src'] == (2,2) and struct.unpack_from('<hhIhhI',raw,multi) == (3,0,0,2,2,0),
            'Native LACS sensor connections changed')
    struct.pack_into('<h', out, area['entry']+6, 0)
    struct.pack_into('<h', out, multi+10, 0)
    patched = Ainb(bytes(out)).node(2)
    require(patched['name'] == reader['name'] and len(patched['inputs']) == 1 and
            patched['inputs'][0]['value'] == TRIGGER and patched['outputs'] == reader['outputs'],
            'Invalid compiled LACS reader')
    return bytes(out)


def patch_events(story_raw, reward_raw, route, row):
    story = editor_class()(story_raw)
    scene = editor_class()(reward_raw)
    f = scene.f
    guard = route['guard']
    require(f.event(9)['next'] == guard and route['event'] == 8 and route['continuation'] == END and
            story.f.entry_points()[ENTRY][0] == 20 and story.f.event(20)['next'] == 112,
            'Unexpected Light Arrow reward or story route')
    donor = f.event(guard)
    require(f.params(donor['params'])['GameDataName'] == row['expression'], 'Light Arrow receipt mismatch')

    def query(editor, expression, yes, no):
        actor = editor.system_actor(f,'GameDataActor')
        params = clone_parameters(editor,f,donor['params'],{'GameDataName':expression})
        return editor.add_switch(actor,editor.member(actor,'EventQueryIsGameDataBoolExp',True),params,[(0,yes),(1,no)])

    # Run the compiled, save-bound payout on the early path without advancing
    # AllSage or playing scenes that expect Zelda and Sheik to be present.
    # Both callers use the exact same source guard, intent, effect and receipt.
    def copy_reward(index):
        if index == END:
            return END
        event = f.event(index)
        require(index >= route['receipt'] and event['type'] in ('switch','action'), 'Unsupported LACS payout')
        source = f.actors()[event['actor']]
        require(source['name'] == 'GameDataActor', 'Unexpected actor in LACS Boss Key payout')
        actor = story.system_actor(f, source['name'])
        params = clone_parameters(story, f, event['params'], {})
        if event['type'] == 'action':
            action = source['actions'][event['action']]
            require(action == 'EventTriggerSetGameDataBool', 'Unexpected LACS payout action')
            return story.add_action(actor,story.member(actor,action),params,copy_reward(event['next']))
        member = source['queries'][event['query']]
        require(member == 'EventQueryIsGameDataBoolExp', 'Unexpected LACS receipt query')
        return story.add_switch(actor,story.member(actor,member,True),params,
                                [(value,copy_reward(target)) for value,target,_ in event['cases']])

    reward = copy_reward(guard)
    story.set_next(20, query(story, STORY, 112, query(story, ELIGIBLE, reward, END)))
    # The normal story can also enter this scene from the ocarina-return path.
    scene.set_next(9, query(scene, ELIGIBLE, guard, END))
    return story.build(), scene.build()


def compile_light_arrow_key(romfs, reader, outputs, inputs, plan, report):
    from .bridge_conditions import GRAPH as DONOR
    from .chest_marker import patch_sizes
    mode, count = settings(plan)
    if mode < 2:
        return {'mode': mode, 'uses_cutscene': False}
    rows = [r for r in report['compiled'] if r['location'] == LOCATION]
    require(len(rows) == 1 and rows[0]['item'] == "Ganon's Castle Boss Key", 'Missing LACS key placement')
    row = rows[0]
    root = Path(romfs)
    def single(pattern):
        path, = root.glob(pattern)
        return path.relative_to(root).as_posix()
    def flow(name):
        rel = 'EventFlow/'+name+'.bfevfl.zs'
        return rel if (root/rel).exists() else 'Event/'+rel
    def read(rel):
        original = reader.decompress((root/rel).read_bytes())
        inputs[rel] = hashlib.sha256(original).hexdigest()
        return reader.decompress(outputs[rel]) if rel in outputs else original
    story, scene = flow('AllSage'), flow('Dm_TimeTemple_0130')
    game_data = single('GameData/GameDataList.Product.*.byml.zs')
    table = single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    current = {rel:read(rel) for rel in (story, scene, GRAPH, game_data)}
    require(inputs[story] == 'f8d2c58dd2f18e542a020bea73f38d3b5cae918c1baaac9054cdd5590a8bfb12',
            'Unexpected AllSage story flow')
    route, = [x for x in report['routes'][scene] if x['event'] == 8]
    changed = {}
    changed[story], changed[scene] = patch_events(current[story],current[scene],route,row)
    # Read the original donor since the Rainbow Bridge may have its own gate.
    donor = (root/DONOR).read_bytes()
    changed[GRAPH] = patch_graph(current[GRAPH], donor)
    changed[game_data] = conditions(current[game_data], mode, count, row)
    growth = {('Event/'+k if k.startswith('EventFlow/') else k).removesuffix('.zs'):len(v)-len(current[k])
              for k,v in changed.items()}
    changed[table] = patch_sizes(read(table),growth,{})
    pack = reader.zstd.ZstdCompressor(level=10)
    outputs.update({k:pack.compress(v) if k.endswith('.zs') else v for k,v in changed.items()})
    return dict(mode=mode, required=count, uses_cutscene=True, location=LOCATION, runtime_verified=False)
