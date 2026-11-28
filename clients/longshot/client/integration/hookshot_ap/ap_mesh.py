"""Build SoH geometry in a copy of Longshot's single-material rupee resource."""
import hashlib
import math
import struct
from .access_contract import require

DONOR = 'Model/Obj_Rupee.Obj_Rupee.bfres.zs'
SHA = 'c393c6f15bf1e231758054ea6bb210c4596c6b2ea57121a7849f4cb9d3e36d2b'


def align(size, unit):
    return (size + unit - 1) // unit * unit


def relocations(data):
    base = struct.unpack_from('<I', data, 24)[0]
    require(data[base:base+4] == b'_RLT', 'Missing BFRES relocations')
    count = struct.unpack_from('<I', data, base+8)[0]
    sections = []
    for i in range(count):
        _, start, size, first, entries = struct.unpack_from('<QIIII', data, base+16+24*i)
        slots = set()
        for j in range(first, first+entries):
            pos, repeat, n, skip = struct.unpack_from('<IHBB', data, base+16+24*count+8*j)
            for _ in range(repeat):
                slots.update(range(pos,pos+n*8,8))
                pos += 8*(n+skip)
        sections.append((start, size, slots))
    return sections


LEGACY = {
    "progression": "7fb00d385335b974b39c36c14509f40596426a03750a937ecdf6489fac063a11",
    "standard": "bd20fd1003e542136f78c01c4dec31c47581eb6d80f072a4d4184643ca521c5e",
    "junk": "7cac634bcbd2f06c5527dc2eacc927d2eb28d1d2ce29d04cf7ad90c0bc2b5f3b",
}
# One uniform tint per class. No new shader, material records or binding tables.
TINT = {"progression": (228,191,106), "standard": (117,125,187), "junk": (166,164,165)}


def build_draw(donor, indices, vertices, kind):
    require(hashlib.sha256(donor).hexdigest()==SHA, "Unexpected native model version")
    require(len(indices)%6==0 and len(vertices)%24==0 and vertices and indices, "Incomplete geometry")
    count=len(vertices)//24
    require(max(i for i, in struct.iter_unpack('<H',indices))<count,"Vertex index exceeds buffer")
    first=0x4000
    second=align(first+len(indices),256)
    pool=align(second+len(vertices),4096)
    data=bytearray(donor[:first])
    data.extend(bytes(pool-first))
    data[first:first+len(indices)]=indices
    data[second:second+len(vertices)]=vertices
    data.extend(donor[0x5000:])
    rlt=pool+0x120
    def put(offset,fmt,*values):
        struct.pack_into('<'+fmt,data,offset,*values)
    put(24,'II',rlt,len(data))
    put(0x3038,'Q',rlt-0x3030)
    put(0x16c,'I',pool-first)
    put(0x230,'I',second-first)
    put(0x238,'I',count)
    put(0x6a0,'I',len(vertices))
    put(0x528+44,'I',len(indices)//2)
    put(0x5a8+4,'I',len(indices)//2)
    put(0x5f8,'I',len(indices))
    for at in (0x568,0x580):
        put(at,'6f',0,0,0,.19,.19,.19)
    put(0x598,'4f',0,0,0,.33)
    param=struct.unpack_from('<Q',donor,0x298)[0]
    def linear(value):
        value/=255
        return value/12.92 if value<=.04045 else ((value+.055)/1.055)**2.4
    put(param+432,'4f',*(linear(v) for v in TINT[kind]),1)
    # Keep the original relocation entries byte-for-byte. Only the buffer spans
    # and the three pointers into the relocated pool descriptor change.
    for at in (0xa8,0x200,0x530):
        put(at,'Q',pool)
    put(rlt+4,'I',rlt)
    spans=[(first,second-first),(second,pool-second),(pool,0),(pool,0x120),(rlt,0)]
    for index,(start,size) in enumerate(spans,1):
        put(rlt+16+24*index+8,'II',start,size)
    return bytes(data)


def migrate(donor, legacy, kind):
    require(hashlib.sha256(legacy).hexdigest()==LEGACY[kind],"Unsupported earlier AP model")
    sections=relocations(legacy)
    shape=struct.unpack_from('<Q',legacy,0x118)[0]
    count=struct.unpack_from('<H',legacy,0x15a)[0]
    indices=bytearray()
    for i in range(count):
        mesh=struct.unpack_from('<Q',legacy,shape+96*i+24)[0]
        start=sections[1][0]+struct.unpack_from('<I',legacy,mesh+32)[0]
        length=2*struct.unpack_from('<I',legacy,mesh+44)[0]
        indices.extend(legacy[start:start+length])
    start=sections[2][0]
    size=struct.unpack_from('<I',legacy,0x6a0)[0]
    return build_draw(donor,indices,legacy[start:start+size],kind)


def compile_model(raw, lines, colors):
    verts, normals, faces = [], [], []
    for line in lines:
        cmd,*args=line.split()
        if cmd=='v': verts.append(tuple(map(float,args)))
        elif cmd=='vn': normals.append(tuple(map(float,args)))
        elif cmd=='f': faces.extend(int(v.split('//')[0])-1 for v in args)
    require(0<len(verts)==len(normals)<65536 and colors,"Invalid AP mesh")
    kind = next((kind for kind,token in [('progression','ProgressiveDL'),('junk','JunkDL'),('standard','ItemDL')]
                 if all(token in name for name in colors)), None)
    require(kind in TINT,"Unrecognized SoH material group")
    # Store only the attributes the stock model declares. The skin index and UV
    # are neutral; the normalized geometry uses the rupee's rotating root bone.
    mx=max(max(abs(a) for a in v) for v in verts); scale=.184/mx
    def packed(v):
        return sum((max(-511,min(511,round(c*511))) & 1023) << (10*i) for i,c in enumerate(v))
    vertex=bytearray()
    for xyz,n in zip(verts,normals):
        normal=[v/(math.sqrt(sum(c*c for c in n)) or 1) for v in n]
        ref=(0,1,0) if abs(normal[1])<.8 else (1,0,0)
        tangent=[normal[(i+1)%3]*ref[(i+2)%3]-normal[(i+2)%3]*ref[(i+1)%3] for i in range(3)]
        length=math.sqrt(sum(c*c for c in tangent)) or 1
        vertex.extend(struct.pack('<4eII2eI',*(c*scale for c in xyz),1,packed(normal),
                                  packed([c/length for c in tangent]) | (1<<30),.5,.5,0))
    return build_draw(raw,struct.pack('<'+'H'*len(faces),*faces),vertex,kind)
