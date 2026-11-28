"""Append a letter-gated spawn warp to King Zora's private red-ice AI.

Donor nodes come from the player's resources. Original nodes, blackboard, EXB,
module table and update/leave paths are retained; only Root.Enter is redirected.
No save writes or reward operations are added. Native gameplay is unverified.
"""
import hashlib
import struct
from .access_contract import require
from .ainb_gate import append_string


def _append_table(data, kind, table, width, blob):
    from ainbedit import Layout, insert, u32
    lay = Layout(data)
    tables = lay.io_tables if kind == 'io' else lay.imm_tables
    end = tables[table+1] if table+1 < len(tables) else (u32(data,0x38) if kind=='io' else lay.io)
    require((end-tables[table]) % width == 0, 'Unexpected fountain AI table width')
    index = (end-tables[table])//width
    out = bytearray(insert(data,end,blob)); new = Layout(out)
    # Empty tables can share an address; they must keep pointing before insertion.
    for i in range(table+1):
        if tables[i] == end:struct.pack_into('<I',out,(new.io if kind=='io' else new.imm)+4*i,end)
    return bytes(out),index


def _append_node(data, donor, index, *, constants=None, wires=None, children=(), selector=False):
    """Copy one simple donor, explicitly rebuilding all parameters and dependencies."""
    from ainbedit import Layout, insert, u32, NODE
    from ainb import Ainb
    constants, wires = constants or {}, wires or {}
    src = Layout(donor); old = Ainb(donor).node(index)
    entry = bytearray(donor[src.node(index):src.node(index)+NODE])
    require(not entry[4:6].strip(b'\0') and not (entry[6]&2) and
            not any(entry[0x18:0x20]) and not u32(entry,0x28), 'Unsupported fountain donor dependencies')
    new_index = Layout(data).n_node
    data, name_off = append_string(data,old['name']);struct.pack_into('<I',entry,8,name_off)
    body = bytearray(0xa4)
    def string(value):
        nonlocal data
        data,offset=append_string(data,value)
        return offset
    consumed=set()
    for t,width in enumerate((12,12,12,12,20,12)):
        base,count=struct.unpack_from('<II',donor,src.body(index)+8*t)
        require(t!=5 or count==0,'Pointer property donor not supported')
        blobs=[]
        for j in range(base,base+count):
            raw=bytearray(donor[src.imm_tables[t]+width*j:src.imm_tables[t]+width*(j+1)])
            require(not (u32(raw,4)&0xc2000000),'Donor property depends on blackboard or EXB')
            struct.pack_into('<I',raw,0,string(src.string(u32(raw,0))))
            if t==3:struct.pack_into('<I',raw,8,string(src.string(u32(raw,8))))
            blobs.append(bytes(raw))
        if blobs:
            data,base_out=_append_table(data,'imm',t,width,b''.join(blobs))
            struct.pack_into('<II',body,8*t,base_out,count)
    for table in range(12):
        t=table//2; output=table%2
        width=(8 if t==5 else 4) if output else (20 if t==5 else 24 if t==4 else 16)
        base,count=struct.unpack_from('<II',donor,src.body(index)+0x30+8*table)
        blobs=[]
        for j in range(base,base+count):
            raw=bytearray(donor[src.io_tables[table]+width*j:src.io_tables[table]+width*(j+1)])
            off=u32(raw,0);name=src.string(off&0x7fffffff)
            struct.pack_into('<I',raw,0,string(name)|(off&0x80000000))
            if t==5:struct.pack_into('<I',raw,4,string(src.string(u32(raw,4))))
            if not output:
                at=8 if t==5 else 4
                sn,sp,flags=struct.unpack_from('<hhI',raw,at)
                if name in constants:
                    consumed.add(name);sn,sp,flags=-1,0,0x800000
                    value=constants[name]
                    if t==3:struct.pack_into('<I',raw,at+8,string(value))
                    elif t==4:struct.pack_into('<3f',raw,at+8,*value)
                    elif t==2:struct.pack_into('<f',raw,at+8,value)
                    else:struct.pack_into('<i',raw,at+8,value)
                elif name in wires:
                    consumed.add(name);sn,sp=wires[name];flags=0
                else:
                    require(sn==-1 and not (flags&0xc2000000), 'Unbound donor input: '+name)
                    if t==3:struct.pack_into('<I',raw,at+8,string(src.string(u32(raw,at+8))))
                struct.pack_into('<hhI',raw,at,sn,sp,flags)
            blobs.append(bytes(raw))
        if blobs:
            data,base_out=_append_table(data,'io',table,width,b''.join(blobs))
            struct.pack_into('<II',body,0x30+8*table,base_out,count)
    require(consumed==set(constants)|set(wires),'Unused fountain AI input override')
    # Generic BoolSelector input plug has two additional zero fields.
    links=[]; counts=[0]*10
    if selector:
        require(set(wires)=={'Input'} and not constants,'Invalid fountain selector')
        links.append(struct.pack('<iIII',wires['Input'][0],string('Input'),0,0));counts[0]=1
    for child,label in children:links.append(struct.pack('<iI',child,string(label)));counts[2]+=1
    base=0
    for t,count in enumerate(counts):body[0x90+2*t:0x92+2*t]=bytes((count,base));base+=count
    queries=[w[0] for w in wires.values()]
    entry[0x20:0x2c]=bytes(12)
    if queries:
        lay=Layout(data); qstart=u32(data,0x4c);qend=u32(data,0x44) or u32(data,0x5c)
        require((qend-qstart)%4==0,'Unexpected fountain AI query table')
        base=(qend-qstart)//4
        query_nodes=[i for i in range(lay.n_node) if data[lay.node(i)+6]&1]
        require(all(q in query_nodes for q in queries),'Fountain wire source is not a query')
        out=bytearray(insert(data,qend,b''.join(struct.pack('<I',query_nodes.index(q)) for q in queries)))
        if qstart==qend:struct.pack_into('<I',out,0x4c,qstart)
        data=bytes(out);struct.pack_into('<HH',entry,0x24,base,len(queries))
    lay=Layout(data);body_at=lay.imm
    offset=body_at+len(body)+4*len(links)
    for link in links:body+=struct.pack('<I',offset);offset+=len(link)
    body+=b''.join(links)
    data=insert(data,body_at,bytes(body))
    lay=Layout(data);entry_at=lay.node(new_index)
    struct.pack_into('<H',entry,2,new_index)
    entry[6]&=1 # retain IsQuery, not donor root/module flags
    entry[0x2c:]=hashlib.sha256(data+str(new_index).encode()).digest()[:16]
    data=bytearray(insert(data,entry_at,bytes(entry)))
    struct.pack_into('<I',data,0x10,new_index+1)
    struct.pack_into('<I',data,entry_at+0x14,body_at+NODE)
    if entry[6]&1:struct.pack_into('<I',data,0x14,u32(data,0x14)+1)
    # Newly appended body links were not yet visible to Layout.insert().
    for k in range(len(links)):
        at=body_at+NODE+0xa4+4*k
        struct.pack_into('<I',data,at,u32(data,at)+NODE)
    return bytes(data),new_index


def patch_ice_ai(original, query_donor, warp_donor, position, expression, filename):
    from ainb import Ainb
    from ainbedit import Layout,u32
    lay=Layout(original)
    require(lay.n_node==62 and lay.n_cmd==1 and not u32(original,0x18) and
            all(not u32(original,lay.node(i)+0x28) for i in range(lay.n_node)), 'Unsupported red-ice AI layout')
    require(u32(original,u32(original,0x28))==0,'Red-ice AI has enum relocation patches')
    require(Ainb(query_donor).node(1)['name']=='QueryGetNonStructGameDataBoolExp' and
            Ainb(warp_donor).node(77)['name']=='OneshotWarpToTargetPosAndRot','Fountain AI donor changed')
    data,q=_append_node(original,query_donor,1,constants={'GameDataFullName':expression})
    data,w=_append_node(data,warp_donor,77,constants={'Position':position})
    data,seq=_append_node(data,original,26,children=((w,''),(60,'')))
    data,gate=_append_node(data,original,4,wires={'Input':(q,0)},children=((60,'True'),(seq,'False')),selector=True)
    lay=Layout(data);pairs,total=lay.links(59)
    require(total==3 and pairs[2][0]==3,'Red-ice entry timing changed')
    at=u32(data,lay.body(59)+0xa4)
    require(u32(data,at)==60 and lay.string(u32(data,at+4))=='Enter','Red-ice initializer changed')
    data=bytearray(data);struct.pack_into('<I',data,at,gate)
    data,offset=append_string(bytes(data),filename)
    data=bytearray(data);struct.pack_into('<I',data,8,offset)
    require(Ainb(data).n_nodes==66,'Fountain AI append failed')
    return bytes(data)
