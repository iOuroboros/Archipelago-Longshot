"""Narrow, relocating AINB edits for read-only native door predicates.

Uses the existing MIT Layout editor. Format cross-check: dt-12345/AINB's
header/query/module definitions (development reference, not bundled code).
Only accepts 0x408 logic graphs with an empty blackboard and no EXB/state data.
"""
import hashlib
import struct
from .access_contract import require


def append_string(data, text):
    from ainbedit import Layout
    lay = Layout(data)
    require('\0' not in text and lay.pool > max(lay.io_tables), 'Unsupported AINB string pool')
    return data + text.encode() + b'\0', len(data) - lay.pool


def supported(data):
    from ainbedit import Layout, u32
    lay = Layout(data)
    require(lay.n_cmd == 0 and not any(data[u32(data, 0x20):u32(data, 0x20)+56]),
            'Door graph has commands or blackboard fields')
    require(u32(data, 0x18) == 0 and u32(data, 0x44) == 0, 'Door graph has attachments or EXB')
    require(all(u32(data, lay.node(i)+0x28) == 0 for i in range(lay.n_node)), 'Door graph has node state offsets')
    require(u32(data, 0x14) == sum(bool(data[lay.node(i)+6] & 1) for i in range(lay.n_node)),
            'Door graph query count mismatch')
    return lay


def append_bool_expression(data, donor, template, expression):
    """Append one native BoolExp reader, returning its node index.

    Existing nodes, links, query ordinals and strings remain in place logically.
    No inventory, quest or save-write nodes are added.
    """
    from ainb import Ainb
    from ainbedit import Layout, insert, u32, NODE
    lay = supported(data); src = supported(donor); node = Ainb(donor).node(template)
    require(node['name'] == 'HoldGameDataGetBoolExpSimple' and len(node['inputs']) == 1 and
            node['inputs'][0]['name'] == 'GameDataNameBoolExp' and node['inputs'][0]['src'] == (-1, 0) and
            node['outputs'] == dict(int=[], bool=['Bool'], float=[], string=[], vec3f=[]),
            'BoolExp reader template changed')
    body = bytearray(donor[src.body(template):src.body(template)+0xa4])
    entry = bytearray(donor[src.node(template):src.node(template)+NODE])
    require(all(u32(body, 8*k+4) == 0 for k in range(6)) and src.links(template)[1] == 0 and
            not any(entry[0x18:0x24]) and not any(entry[0x26:0x2c]), 'BoolExp reader has hidden dependencies')
    entry[0x24:0x26] = bytes(2)
    new = lay.n_node
    values = []
    for text in (node['name'], 'GameDataNameBoolExp', expression, 'Bool'):
        data, off = append_string(data, text); values.append(off)
    name, key, value, result = values
    # Append to IO tables, restoring all earlier empty-table aliases at this
    # boundary. insert() normally relocates every pointer >= the insertion.
    def table_append(raw, table, size, blob):
        layout = Layout(raw); start = layout.io_tables[table]; end = layout.io_tables[table+1]
        require((end-start) % size == 0, 'Unexpected IO table width')
        index = (end-start)//size
        patched = bytearray(insert(raw, end, blob)); updated = Layout(patched)
        for k in range(table+1):
            if layout.io_tables[k] == end:
                struct.pack_into('<I', patched, updated.io+4*k, end)
        return bytes(patched), index
    data, str_index = table_append(data, 6, 16, struct.pack('<IhhII', key, -1, 0, node['inputs'][0]['flags'], value))
    donor_bool_base = u32(body, 0x48)
    output_flag = u32(donor, src.io_tables[3]+4*donor_bool_base) & 0x80000000
    data, bool_index = table_append(data, 3, 4, struct.pack('<I', result | output_flag))
    body[:0x90] = bytes(0x90)
    struct.pack_into('<IIII', body, 0x40, 0, 0, bool_index, 1)
    struct.pack_into('<IIII', body, 0x60, str_index, 1, 0, 0)
    lay = Layout(data); body_at = lay.imm
    data = insert(data, body_at, bytes(body))
    lay = Layout(data); entry_at = lay.node(new)
    struct.pack_into('<H', entry, 2, new)
    struct.pack_into('<I', entry, 8, name)
    entry[0x2c:] = hashlib.sha256(data + expression.encode()).digest()[:16]
    data = bytearray(insert(data, entry_at, bytes(entry)))
    struct.pack_into('<I', data, 0x10, new+1)
    struct.pack_into('<I', data, 0x14, u32(data, 0x14)+1)
    struct.pack_into('<I', data, entry_at+0x14, body_at+NODE)
    require(Ainb(data).node(new)['inputs'][0]['value'] == expression, 'BoolExp append verification failed')
    return bytes(data), new


def wire_constant_bool(data, consumer, names, source):
    """Wire previously-false inputs and extend the native query evaluation list."""
    from ainb import Ainb
    from ainbedit import Layout, insert, u32
    lay = supported(data); node = Ainb(data).node(consumer)
    require(len(set(names)) == len(names), 'Repeated door input')
    fields = [x for x in node['inputs'] if x['name'] in names]
    require(len(fields) == len(names) and all(x['type'] == 'bool' and x['src'] == (-1, 0) and x['value'] == 0 for x in fields),
            'Expected unlocked door input changed')
    require(Ainb(data).node(source)['outputs']['bool'] == ['Bool'], 'Invalid door predicate output')
    queries = [i for i in range(lay.n_node) if data[lay.node(i)+6] & 1]
    require(source in queries, 'Door predicate is not a query')
    base, count = struct.unpack_from('<HH', data, lay.node(consumer)+0x24)
    query_start = u32(data, 0x4c); query_end = u32(data, 0x5c)
    require(not u32(data, 0x44) and query_end >= query_start and (query_end-query_start)%4 == 0,
            'Unexpected query table layout')
    old = data[query_start+4*base:query_start+4*(base+count)]
    require(len(old) == 4*count, 'Truncated query dependencies')
    new_base = (query_end-query_start)//4
    require(new_base <= 65535 and count+len(fields) <= 65535, 'Query table too large')
    out = bytearray(data)
    for field in fields:
        struct.pack_into('<hhI', out, field['entry']+4, source, 0, 0)
    out = bytearray(insert(bytes(out), query_end, old + struct.pack('<I', queries.index(source))*len(fields)))
    updated = Layout(out)
    if query_start == query_end: struct.pack_into('<I', out, 0x4c, query_start)
    struct.pack_into('<HH', out, updated.node(consumer)+0x24, new_base, count+len(fields))
    return add_input_plugs(bytes(out), consumer, names, source)


def add_input_plugs(data, consumer, names, source):
    """Keep the Generic plug list consistent with the new parameter references."""
    from ainb import Ainb
    from ainbedit import Layout, insert, u32
    lay = Layout(data); pairs, total = lay.links(consumer)
    require(all(count == 0 for count, _ in pairs[1:]), 'Mixed door plug types unsupported')
    require(total+len(names) <= 255, 'Too many door input plugs')
    params = {x['name']: x for x in Ainb(data).node(consumer)['inputs']}
    string_offsets = [u32(data, params[name]['entry']) for name in names]
    body = lay.body(consumer)
    out = insert(data, body+0xa4+4*total, bytes(4*len(names)))
    lay = Layout(out)
    end = lay.body(consumer+1) if consumer+1 < lay.n_node else lay.imm
    out = bytearray(insert(out, end, b''.join(struct.pack('<II', source, off) for off in string_offsets)))
    lay = Layout(out); body = lay.body(consumer)
    for i in range(len(names)):struct.pack_into('<I', out, body+0xa4+4*(total+i), end+8*i)
    out[body+0x90] = total+len(names)
    for k in range(1,10):out[body+0x91+2*k] += len(names)
    return bytes(out)


def rename_module(data, node_index, name):
    """Give one nested instance a private module; preserve its instance identity."""
    from ainbedit import Layout, insert, u32
    from hashes import murmur3
    lay = supported(data)
    require(data[lay.node(node_index)+6] & 2, 'Expected a nested module node')
    old = lay.string(u32(data, lay.node(node_index)+8)) + '.ainb'
    table = u32(data, 0x5c); count = u32(data, table)
    records = [struct.unpack_from('<III', data, table+4+12*i) for i in range(count)]
    templates = [r for r in records if lay.string(r[0]) == old]
    require(len(templates) == 1 and templates[0][2] == 1, 'Nested module table changed')
    require(all(lay.string(r[0]) != name+'.ainb' for r in records), 'Private module already registered')
    data, node_name = append_string(data, name)
    data, file_name = append_string(data, name+'.ainb')
    out = bytearray(data)
    struct.pack_into('<II', out, lay.node(node_index)+8, node_name, murmur3(name.encode()))
    out = bytearray(insert(bytes(out), table+4+12*count, struct.pack('<III', file_name, *templates[0][1:])))
    struct.pack_into('<I', out, table, count+1)
    return bytes(out)


def rename_file(data, name):
    data, off = append_string(data, name)
    out = bytearray(data); struct.pack_into('<I', out, 8, off)
    return bytes(out)
