"""Enable ordinary pots on area initialization using the saved AP receipt."""
import binascii
from collections import defaultdict
import hashlib
from pathlib import Path
import struct

from .access_contract import require
from .ainb_gate import add_input_plugs, append_string, rename_file
from .chest_marker import patch_sizes
from .fountain_ice_ai import _append_node
from .pot_delay import BASE, DELAY, delay_graph, group_for

ON_ENTRY = 'Logic/HyruleField_Child_Prefab_f06d.logic.module.ainb'
SOURCE_HASH = '5fe8eaecad7077dea9b83ae1bcee2c26fb8b19dd02d1198ea1a9157a32703a90'
BASE_HASH = '8eb4a6dc83a6bb450e06e7b291ab71c71514ad99f3d1eaf695b19f42b3aa24df'


def entry_graph(base, donor, name, flag):
    from ainb import Ainb
    from ainbedit import Layout, summary, u32
    # The native Hyrule Field tree chooses its ordinary version from the
    # saved first reward at initialization. Use the same boolean output.
    require(hashlib.sha256(base).hexdigest() == BASE_HASH and
            hashlib.sha256(donor).hexdigest() == SOURCE_HASH, 'Unexpected area logic template')
    data, offset = append_string(base, flag)
    data = bytearray(data)
    param = next(p for p in Ainb(data).node(1)['inputs'] if p['name']=='GameDataNameBool')
    struct.pack_into('<I', data, param['entry']+12, offset)
    data, gate = _append_node(bytes(data), donor, 4, wires={'BoolMulti':(1,0)})
    data = bytearray(add_input_plugs(data, gate, ['BoolMulti'], 1))
    layout = Layout(data)
    create = Ainb(data).node(0)['inputs'][0]
    require(create['name']=='Logic_Create' and create['src']==(1,0), 'Unexpected actor gate')
    struct.pack_into('<hh', data, create['entry']+4, gate, 1)  # OperateAND.True
    struct.pack_into('<I', data, u32(data,layout.body(0)+0xa4), gate)
    start,count = struct.unpack_from('<HH',data,layout.node(0)+0x24)
    at = u32(data,0x4c)+4*start
    require(count==1 and u32(data,at)==1 and gate==2, 'Unexpected query order')
    struct.pack_into('<I', data, at, gate)
    result = rename_file(bytes(data), name+'.logic.module')
    nodes = summary(result)
    require(nodes[0][1][0][2]==(2,1) and nodes[0][4]==[(2,'Logic_Create')] and
            nodes[1][1][1][-1]==flag and nodes[2][0]=='OperateAND' and
            nodes[2][1][1][1:] == ('UpdateOnce',(-1,0),8388608,1) and
            nodes[2][2]['bool']==['False','True'] and nodes[2][4]==[(1,'BoolMulti')],
            'Invalid entry-only refill graph')
    return result


def compile_respawns(romfs, reader, outputs, rows):
    from bymlw import loads, dumps
    by_map = defaultdict(list)
    for row in rows:
        if row.get('category') in ('pot','grass','crate','tree'):
            for instance in row['instances']:
                if instance.get('observed') or instance.get('stock_respawn'):continue
                by_map[instance['map']].append((row,instance['actor_hash']))
    if not by_map:
        return 0
    root = Path(romfs)
    base, donor = [(root/p).read_bytes() for p in (BASE,ON_ENTRY)]
    table, = [k for k in outputs if k.startswith('System/Resource/ResourceSizeTable.')]
    budget = reader.decompress(outputs[table])
    count = struct.unpack_from('<I',budget,14)[0]
    sizes = dict(struct.iter_unpack('<II', budget[22:22+8*count]))
    graph_budget = sizes[binascii.crc32(BASE.encode())]
    growth, added, pending = {}, {}, {}
    total = 0
    for rel, entries in by_map.items():
        raw = reader.decompress(outputs[rel])
        doc, fmt = loads(raw)
        actors = {int(a['Hash']):a for a in doc['Actors']}
        groups = {int(g['Hash']):g for g in doc.get('AiGroups',[])}
        changed = False
        for row,identity in entries:
            key = hashlib.sha256(('LongshotAP/refill/'+row['flag']+'/'+str(identity)).encode()).digest()
            pot = actors[int.from_bytes(key[:8],'little')]
            from .pot_refills import GRASS,TREES
            expected={'grass':GRASS,'crate':{'Obj_BrokenBox_A_01','Obj_BrokenBox_A_01_Dream'},'tree':TREES}
            require(pot['Gyaml'] in expected.get(row['category'],set()) or
                    (row['category']=='pot' and pot['Gyaml'].startswith('Obj_Pot_A_')), 'Unexpected refill actor')
            # Keep the established resource/group identity in installed profiles.
            name = 'AP_PotDelay_'+str(row['id'])
            path = 'Logic/'+name+'.logic.module.ainb'
            group = group_for(pot,name)
            expected = dict(FlagName=row['flag'], IsNegation=False, IsCheckLazy=False)
            if 'Presence' in pot:
                require(pot.pop('Presence') == expected, 'Custom refill presence')
                changed = True
            else:
                require(groups.get(group['Hash']) == group, 'Ungated refill pot')
            if group['Hash'] not in groups:
                doc.setdefault('AiGroups',[]).append(group)
                groups[group['Hash']] = group
                changed = True
            require(groups[group['Hash']]==group, 'Custom refill controller')
            graph = entry_graph(base,donor,name,row['flag'])
            previous = pending.get(path,outputs.get(path))
            if previous is None:
                require(not (root/path).exists(), 'Refill graph name already exists')
                pending[path] = graph
                added[path] = graph_budget+len(graph)+65536
            elif previous != graph:
                require(previous == delay_graph(base,(root/DELAY).read_bytes(),name,row['flag']),
                        'Existing refill graph differs from supported versions')
                pending[path] = graph
                if len(graph)>len(previous):
                    growth[path] = len(graph)-len(previous)
            total += 1
        if changed:
            new = dumps(doc,**fmt)
            pending[rel] = reader.zstd.ZstdCompressor(level=10).compress(new)
            if len(new)>len(raw):
                growth[rel[:-3]] = len(new)-len(raw)
    if growth or added:
        outputs[table] = reader.zstd.ZstdCompressor(level=10).compress(patch_sizes(budget,growth,added))
    outputs.update(pending)
    return total
