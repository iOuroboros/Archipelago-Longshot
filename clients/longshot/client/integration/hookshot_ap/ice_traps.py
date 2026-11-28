"""Queue a trap at acquisition and consume one per native idle action."""
import hashlib
import struct
from pathlib import Path
from .access_contract import require
from .bridge_conditions import append_expression
from .fountain_closed import GLOBAL_AI, QUERY_DONOR
from .fountain_ice_ai import _append_node

FIELD = 'LongshotAP_PendingIceTraps'
EXPRESSION = FIELD + '_Exp'
WAIT = 'AI/Player.scheduler.wait.module.ainb'
FROZEN = 'AI/Player.scheduler.reactionfrozen.module.ainb'


def descriptor():
    return dict(item='Ice Trap', model='Obj_Rupee_Blue',
                writes=[dict(field=FIELD, kind='Int', value=1)])


def pinned(raw, digest):
    require(hashlib.sha256(raw).hexdigest() == digest, 'Ice trap donor differs from reviewed build')
    return raw


def idle_graph(wait, frozen, query, token, setter):
    from ainb import Ainb
    from ainbedit import Layout, u32
    pinned(wait,'31f6e2444cf8c1bde6cd2507b6f92e4e6e2c7ef9db2a5ce616998260d67ea3ad')
    pinned(frozen,'adbd2591aca8ff0106f7b5a43457400ec898874e5ea3f4a0d365e777b7c27493')
    pinned(query, '208c6e4c69a416b2b863a65a094c5bb0b20bc3fdec3f7ce61884556bf01f5e4c')
    pinned(token,'772aef26355f2998b0ba8afac3e6da43bccbb13303acd0e12d3eb365911c3fb7')
    pinned(setter,'805a1e1125405d827bbe7c3ebe9c17b3ebd1829e8948d1be20859310c6f8c3a8')
    data, pending = _append_node(wait, query, 1, constants={'GameDataFullName': EXPRESSION})
    data, consume = _append_node(data, setter, 11, constants={
        'GameDataFullName':FIELD, 'GameDataIndex':-1, 'Value':-1})
    data, freeze = _append_node(data, frozen, 0, constants={'ActionVerb':148, 'ActionVerbVariation':''})
    data, sequence = _append_node(data, token, 8, children=((consume,''),(freeze,'')))
    data, gate = _append_node(data, token, 2, wires={'Input':(pending,0)},
                              children=((sequence,'True'),(1,'False')),selector=True)
    lay = Layout(data)
    count, base = lay.links(0)[0][2]
    idle = [u32(data, lay.body(0)+0xa4+4*j) for j in range(base,base+count)]
    idle = [at for at in idle if lay.string(u32(data,at+4))=='Wait']
    require(len(idle)==1 and u32(data,idle[0])==1, 'Player idle destination changed')
    out = bytearray(data)
    struct.pack_into('<I',out,idle[0],gate)
    require(Ainb(out).n_nodes == Ainb(wait).n_nodes + 5, 'Ice trap graph was truncated')
    return bytes(out)


def add_counter(raw):
    from bymlw import loads,dumps,U64
    from hashes import murmur3
    root, fmt = loads(raw)
    key = murmur3(FIELD.encode())
    require(not any(row.get('Hash') == key for group in root['Data'].values() if isinstance(group,list)
                    for row in group if isinstance(row,dict)), 'Ice trap counter collision')
    original = next(row for row in root['Data']['Int'] if row['Hash']==murmur3(b'DungeonInfo.ForestTemple.SmallKeyNum'))
    require(original['DefaultValue']==0 and original['SaveFileIndex']==0 and original['ResetTypeValue']==8,
            'Ice trap counter donor changed')
    root['Data']['Int'].append(dict(original,Hash=type(original['Hash'])(key)))
    return append_expression(dumps(root,**fmt),EXPRESSION,[[U64(18),U64(key)],[U64(16),1],[U64(5)]],())


def compile_traps(root, reader, outputs, inputs, plan):
    local = [r for r in plan['placements'] if r['recipient']==plan['slot']]
    if not any(r['item']=='Ice Trap' for r in local+plan.get('native_incoming',{}).get('placements',[])):
        return None
    from reader import parse_sarc
    from .native_resources import replace_pack_members
    from .chest_marker import patch_sizes
    root = Path(root)
    changes, growth, sources = {}, {}, {}
    def read(rel):
        original = (root/rel).read_bytes()
        sources[rel] = hashlib.sha256(reader.decompress(original)).hexdigest()
        return reader.decompress(outputs.get(rel,original))
    def change(rel,old,new):
        growth[rel.removesuffix('.zs')] = len(new)-len(old)
        changes[rel] = new
    token = parse_sarc(read('Pack/Actor/Obj_Token_Gold.pack.zs'))['AI/Item_Token_Gold.root.ainb']
    setter = parse_sarc(read('Pack/Actor/GameDataActor.pack.zs'))['AI/GameDataActor.event.root.ainb']
    query = parse_sarc(read(GLOBAL_AI))[QUERY_DONOR]
    for actor in ('Player_Child','Player_Adult'):
        rel = 'Pack/Actor/'+actor+'.pack.zs'
        raw = read(rel)
        files = parse_sarc(raw)
        graph = idle_graph(files[WAIT], files[FROZEN], query, token, setter)
        change(rel,raw,replace_pack_members(raw,{WAIT:graph},{}))
        growth[WAIT] = len(graph)-len(files[WAIT])
    gd = next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix()
    raw = read(gd)
    change(gd,raw,add_counter(raw))
    table = next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    changes[table] = patch_sizes(read(table),growth,{})
    packed = {rel:reader.zstd.ZstdCompressor(level=10).compress(raw) for rel,raw in changes.items()}
    require(all(reader.decompress(val)==changes[rel] for rel,val in packed.items()),'Ice trap compression failed')
    inputs.update(sources)
    outputs.update(packed)
    return dict(counter=FIELD,expression=EXPRESSION,ages=['child','adult'],runtime_verified=False)
