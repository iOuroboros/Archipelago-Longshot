"""Use the native Deku Nut's opaque material program on remote emblem geometry."""
import hashlib
import struct
from .access_contract import require
from . import emblem_textures as palette

DONOR='Model/Obj_DekuNut.Obj_DekuNut.bfres'
NUT_SHA='f67baf7f0d2213d5e30db6ab5c348b4f1e2a404696a63172638c7c03f5e0bcc1'
NORMAL='AP_Emblem_Norm_Alb'
MATTE='AP_Emblem_Matt_Emm'


def private_assets(root,reader,kinds):
    kinds=set(kinds)
    colors=palette.private_assets(root,reader,kinds | ({'standard'} if 'junk' in kinds else set()))
    for name,value in [(NORMAL,(188,188,255)),(MATTE,(255,255,255))]:
        source='Tex/Obj_Rupee_Body_'+name[-3:]+'.bntx'
        template=reader.decompress((root/(source+'.zs')).read_bytes())
        colors['Tex/'+name+'.bntx']=(source,palette.paint_texture(template,name,(value,)))
    return colors


def model(base,kind,nut):
    require(hashlib.sha256(nut).hexdigest()==NUT_SHA,'Unrecognized native Deku Nut model')
    require(hashlib.sha256(base).hexdigest()==palette.MESHES[kind],'Expected the working AP geometry')
    out=bytearray(nut)
    def read(data,pos,fmt):
        return struct.unpack_from('<'+fmt,data,pos)[0]
    def put(pos,fmt,*values):
        struct.pack_into('<'+fmt,out,pos,*values)
    # The native model has enough space in its existing GPU sections for all draws.
    # Every distance level gets the same AP triangles; native mesh descriptors
    # and shader allocation counts stay intact.
    count=read(base,0x238,'I')
    nindex=read(base,0x554,'I')
    index_start=read(base,0x170,'Q')
    vertex_start=index_start+read(base,0x230,'I')
    vertices=bytearray(base[vertex_start:vertex_start+count*24])
    indices=base[index_start:index_start+2*nindex]
    i=0
    for cell,run in enumerate(palette.COUNTS[:7 if kind=='progression' else 6]):
        for _ in range(run):
            # This material's native UV format is UNORM16. The rupee used FP16.
            struct.pack_into('<2H',vertices,i*24+16,round((cell+.5)*65535/8),32768)
            i+=1
    require(i==count and len(vertices)<=0x7c00,'Unexpected native vertex layout')
    out[0x7400:0x7400+len(vertices)]=vertices
    put(0x1b0+80,'I',count)
    put(0x838,'I',len(vertices))
    for level,capacity in enumerate((0x1d00,0xf00,0x800)):
        mesh=0x530+56*level
        start=0x4000+read(nut,mesh+32,'I')
        require(len(indices)<=capacity,'AP draw exceeds native LOD allocation')
        out[start:start+len(indices)]=indices
        put(mesh+44,'II',nindex,0)
        put(read(nut,mesh,'Q'),'II',0,nindex)
        put(read(nut,mesh+24,'Q'),'I',len(indices))
        for box in (2*level,2*level+1):
            put(0x5e0+24*box,'6f',0,0,0,.19,.19,.19)
    put(0x670,'4f',0,0,0,.33)
    # Copy the already-working two bones' transforms, retaining all nut pointers.
    for i in range(2):
        out[0x3f0+88*i+44:0x3f0+88*(i+1)]=base[0x3e8+88*i+44:0x3e8+88*(i+1)]
    # Append the public model key to the stock string pool in its alignment slack.
    # Both the FMDL name and its dictionary must find Obj_Rupee for existing actors.
    label=b'Obj_Rupee'
    pos=0x32fc
    entry=struct.pack('<H',len(label))+label+b'\0'
    filename=('LongshotAP_'+kind+'.Obj_Rupee').encode('ascii')
    filename_pos=pos+len(entry)
    entry+=struct.pack('<H',len(filename))+filename+b'\0'
    if len(entry)%2:entry+=b'\0'
    require(out[pos:pos+len(entry)]==bytes(len(entry)),'Native string pool has no room')
    out[pos:pos+len(entry)]=entry
    put(0x30d8+16,'I',50)
    put(16,'I',filename_pos+2)
    put(32,'Q',filename_pos)
    put(0xd8,'I',0x224+len(entry))
    rlt=read(nut,24,'I')
    put(rlt+16+12,'I',pos+len(entry))
    put(0xf8,'Q',pos)
    put(0x188+24,'I',0)  # least significant differing key bit from the empty root
    put(0x188+32,'Q',pos)
    # Tint is ns_param_color0 in the release shader dictionary.
    put(0xdb0+432,'4f',1,1,1,1)
    for original,new in [('Alb',palette.NAMES['standard' if kind=='junk' else kind]),
                         ('Emm',palette.MASK),('Nrm',NORMAL),('Rgh',MATTE)]:
        out=bytearray(palette.rebind(bytes(out),'Mt_Obj_DekuNut_'+original,new))
    # The sampler for ambient occlusion can share the fully white roughness map.
    put(0x13b0+4*8,'Q',read(out,0x13b0+2*8,'Q'))
    return bytes(out)
