"""Native bridge predicates; reads acquisition flags, never grants rewards.

The postfix Boolean encoding is taken from the supplied game's BoolExp rows:
0 = saved Bool read, 3 = AND, 4 = OR. Reward thresholds use combinations.
Token thresholds copy an existing native integer comparison expression;
its runtime behavior still needs gameplay validation. Opcode/hash operands use
U64; integer literals must retain the native signed Int type.
"""
from itertools import combinations
import copy
import hashlib
import struct

from .access_contract import require

STONES = tuple('IsGet.Item_Stone_' + n for n in ('Forest', 'Fire', 'Water'))
MEDALLIONS = tuple('IsGet.Item_Medal_' + n for n in ('Light', 'Forest', 'Fire', 'Water', 'Shadow', 'Spirit'))
LIGHT_ARROWS = 'IsGet.Item_Arrow_Light'
BOW = 'IsGet.Weapon_Range_Bow'
MAGIC = ('IsGet.Item_FairyBless_MP', 'IsGet.Item_FairyBless_MPDouble')
TOKENS = 'PouchData.Item_Token_Gold.StockNum'
EXPRESSION = 'LongshotAP_RainbowBridge_Requirement'
GRAPH = 'Logic/GanonCastle_Level_Field_00_Prefab_14ba.logic.module.ainb'
GRAPH_SHA = '664185f723caca93a62fc13004015ed8e9722303a86fbcb6ec861e6fdd6c112f'


def requirement(options):
    mode = options['rainbow_bridge']
    require(type(mode) is int and mode in range(7), 'Unsupported native bridge requirement')
    if mode == 5:
        count=options['rainbow_bridge_dungeons_required']
        require(type(count) is int and 1<=count<=8,'Invalid native dungeon requirement')
        return (),count
    if mode == 6:
        count=options['rainbow_bridge_skull_tokens_required']
        require(type(count) is int and 1 <= count <= 100,'Invalid native token requirement')
        return (),count
    if mode == 0:
        return (MEDALLIONS[4], MEDALLIONS[5], LIGHT_ARROWS, BOW, *MAGIC), 5
    if mode == 1:
        return (), 0
    names, key = {2: (STONES, 'stones'), 3: (MEDALLIONS, 'medallions'),
                  4: (STONES + MEDALLIONS, 'dungeon_rewards')}[mode]
    count = options['rainbow_bridge_' + key + '_required']
    require(type(count) is int and 1 <= count <= len(names), 'Invalid native bridge count')
    return names, count


def threshold(names, count):
    """At least count unique saved flags, expressed as ORs of ANDs."""
    from hashes import murmur3
    from bymlw import U64
    require(type(count) is int and 1 <= count <= len(names) <= 9 and len(set(names)) == len(names),
            'Invalid Boolean threshold')
    hashes = [murmur3(n.encode()) for n in names]
    require(len(set(hashes)) == len(hashes), 'Bridge flag hash collision')
    return threshold_terms([[[U64(0),U64(h)]] for h in hashes],count)


def threshold_terms(terms,count):
    """Compose already-validated native Boolean terms without changing their encoding."""
    from bymlw import U64
    require(type(count) is int and 1<=count<=len(terms)<=9,'Invalid Boolean term threshold')
    tokens = []
    for term_index, subset in enumerate(combinations(terms, count)):
        for i, term in enumerate(subset):
            tokens.extend(copy.deepcopy(term))
            if i: tokens.append([U64(3)])
        if term_index: tokens.append([U64(4)])
    return tokens


def validate_token_counter(data):
    from bymlw import loads
    from hashes import murmur3
    root,_=loads(data)
    template=[r for r in root['Data']['BoolExp'] if r['Hash']==murmur3(b'MiniGame_DampeRace_IsClearLeastOnce')]
    require(len(template)==1 and template[0]['Values']==[[18,2764477070],[16,1],[5]] and type(template[0]['Values'][1][1]) is int,
            'Native at-least integer condition changed')
    counters=[r for r in root['Data']['Int'] if r['Hash']==murmur3(TOKENS.encode())]
    require(len(counters)==1 and counters[0]['SaveFileIndex']==0 and counters[0]['ResetTypeValue']==32,
            'Saved token stock counter changed')


def add_expression(data, options):
    names, count = requirement(options)
    if not count: return data
    if options['rainbow_bridge'] == 5:
        from .dungeon_completion import validate_states
        validate_states(data)
    if options['rainbow_bridge'] == 6:
        validate_token_counter(data)
    return append_expression(data, EXPRESSION, predicate(options), names)


def predicate(options):
    """Vanilla requires all four fixed items AND either magic blessing.

    The graph exists in adult Ganon's Castle. Requiring a magic blessing also
    prevents the remake's automatic magic-on-arrows fallback bypassing AP logic.
    Native magic item adapters must preserve those acquisition flags.
    """
    from bymlw import U64
    names, count = requirement(options)
    if options['rainbow_bridge'] == 5:
        from .dungeon_completion import terms
        return threshold_terms(terms(),count)
    if options['rainbow_bridge'] == 6:
        from hashes import murmur3
        # Copy the game's existing "Dampe race cleared at least once" form:
        # NOT(stock < required), preserving U64 operands and operator ordering.
        return [[U64(18),U64(murmur3(TOKENS.encode()))],[U64(16),count],[U64(5)]]
    if options['rainbow_bridge'] == 0:
        return threshold(names[:4], 4) + threshold(MAGIC, 1) + [[U64(3)]]
    return threshold(names, count) if count else []


def append_expression(data, expression_name, tokens, names):
    """Add a read-only predicate, preserving every existing saved value/type."""
    from hashes import murmur3
    from bymlw import loads, dumps
    root, meta = loads(data)
    before = copy.deepcopy(root)
    rows = root['Data']['BoolExp']
    target = murmur3(expression_name.encode())
    # A duplicate hash in ANY GameData type is refused.
    require(not any(row.get('Hash') == target for records in root['Data'].values()
                    if isinstance(records, list) for row in records if isinstance(row, dict)),
            'Bridge expression hash already exists')
    flags = root['Data']['Bool']
    for name in names:
        matches = [r for r in flags if r['Hash'] == murmur3(name.encode())]
        require(len(matches) == 1 and matches[0]['SaveFileIndex'] == 0 and
                matches[0]['ResetTypeValue'] == 8, 'Expected saved acquisition flag: ' + name)
    # Exact known expression provides record and operand types, not inventory.
    templates = [r for r in rows if r['Hash'] == murmur3(b'DodongoCavern_OpenedDodongoMouth')]
    require(len(templates) == 1 and templates[0]['Values'] == [[0,1082656410],[0,2461077734],[3]] and
            templates[0]['SaveFileIndex'] == -1 and templates[0]['ResetTypeValue'] == 0,
            'Native Boolean expression encoding changed')
    template = copy.deepcopy(templates[0])
    template['Hash'] = type(template['Hash'])(target)
    template['Values'] = tokens
    rows.append(template)
    result = dumps(root, **meta)
    decoded, _ = loads(result)
    require(decoded == root, 'Bridge expression roundtrip failed')
    decoded['Data']['BoolExp'].pop()
    require(decoded == before, 'Existing GameData changed while adding bridge condition')
    return result


def patch_graph(data, options):
    from ainb import Ainb
    from extra_patches import wire
    require(hashlib.sha256(data).hexdigest() == GRAPH_SHA, 'Unsupported original bridge graph')
    a = Ainb(data)
    require(a.n_nodes == 15 and a.node(4)['name'] == 'HoldGameDataGetBoolExpSimple' and
            a.node(8)['outputs']['bool'] == ['HavePlayed', 'NoPlay'], 'Bridge graph layout changed')
    # Node 5 = requirement AND NOT already-open. Node 6's False output
    # supplies NOT. Use the native bridge event receipt, not story quest steps.
    out = wire(data, 6, 'BoolMulti', (3, 0), (8, 0), False)
    names, count = requirement(options)
    if not count:
        # Always open: the same native event still runs on approach, preserving
        # bridge creation, quest advancement, entrance setup and player control.
        return wire(out, 5, 'BoolMulti', (-100, 2), (6, 0), False)
    entry = a.node(4)['inputs'][0]
    require(entry['value'] == 'Defeat_Ganon_IsAfter_Ready_Exp' and entry['src'] == (-1, 0),
            'Bridge requirement input changed')
    require(len(data) not in struct.unpack_from('<%dI' % (a.strings // 4), data),
            'Bridge graph has a file-size reference')
    out = bytearray(out)
    struct.pack_into('<I', out, entry['entry'] + 12, len(out) - a.strings)
    out += EXPRESSION.encode() + b'\0'
    require(Ainb(bytes(out)).node(4)['inputs'][0]['value'] == EXPRESSION, 'Bridge input verification failed')
    return bytes(out)


def compile_bridge(romfs, reader, outputs, inputs, options):
    """Compose after access/trial edits, before saved reward/check markers."""
    from pathlib import Path
    from .chest_marker import patch_sizes
    root = Path(romfs)
    if options['rainbow_bridge']==5:
        from .dungeon_completion import validate_exit_flow
        flow='EventFlow/Dm_SY_BancChange_EscapeDungeon.bfevfl.zs'
        if not (root/flow).is_file():flow='Event/'+flow
        original_flow=reader.decompress((root/flow).read_bytes())
        validate_exit_flow(original_flow)
        validate_exit_flow(reader.decompress(outputs.get(flow,(root/flow).read_bytes())))
        inputs[flow]=hashlib.sha256(original_flow).hexdigest()
    def single(pattern):
        paths = list(root.glob(pattern))
        require(len(paths) == 1, 'Expected one resource: ' + pattern)
        return paths[0].relative_to(root).as_posix()
    gd = single('GameData/GameDataList.Product.*.byml.zs')
    table = single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    changes, growth = {}, {}
    for rel, patch in ((GRAPH, patch_graph), (gd, add_expression)):
        original = reader.decompress((root / rel).read_bytes())
        current = reader.decompress(outputs[rel]) if rel in outputs else original
        changed = patch(current, options)
        if changed == current: continue
        changes[rel] = changed
        growth[rel.removesuffix('.zs')] = len(changed) - len(current)
    current_table = reader.decompress(outputs[table] if table in outputs else (root / table).read_bytes())
    changes[table] = patch_sizes(current_table, growth, {})
    for rel, raw in changes.items():
        packed = reader.zstd.ZstdCompressor(level=10).compress(raw) if rel.endswith('.zs') else raw
        require(reader.decompress(packed) == raw, 'Bridge compression mismatch')
        outputs[rel] = packed
        inputs[rel] = hashlib.sha256(reader.decompress((root / rel).read_bytes())).hexdigest()
    from .dungeon_completion import DUNGEONS
    return dict(mode=options['rainbow_bridge'], expression=EXPRESSION if requirement(options)[1] else None,
                enum_reads=[h for _,h,_ in DUNGEONS] if options['rainbow_bridge']==5 else [],
                reads=list(requirement(options)[0]), integer_reads=[TOKENS] if options['rainbow_bridge']==6 else [], required=requirement(options)[1],
                resource_growth=growth, preserves_native_opening_event=True, runtime_verified=False)
