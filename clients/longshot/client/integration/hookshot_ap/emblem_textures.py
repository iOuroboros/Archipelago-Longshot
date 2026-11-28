"""Give the three verified single-material meshes private SoH palette textures."""
import hashlib
import struct
from .access_contract import require

# Source matches Archipelago-SoH 1.4.2 primitive colors and vertex group order.
COUNTS = (62, 75, 68, 66, 67, 62, 37)
BASE = ((200,118,129),(237,226,143),(117,125,187),(217,159,125),(201,147,193),(117,192,117))
COLORS = {'standard':BASE,'progression':BASE+((228,191,106),),
          'junk':((145,141,142),(226,226,223),(129,129,132),(175,172,171),(166,164,166),(175,177,175))}
MESHES = {'progression':'b44c6eca97b7f61907f6fe1267a0db21601ca2c36c312858a49ef8c18cc9ca48',
          'standard':'9880eb4874c793f3f3affba66105daa238bf032285ad002a43226fb2d169d5d6',
          'junk':'160c964835d3133f3e23139b919eacc52ed11d1a6f3f00384d0a2e5e435acd56'}
DONORS = {'Alb':'a81da5b9f82fa5415d90e9f8cb24fd6c8dd10b277825ec8982f16119f2d5f9e7',
          'Emm':'b7fc6684129a5064b7b2f22d88181ca4dcdd0ecc31dfcdaf5106ce15e0dff1eb'}
NAMES = {'progression':'AP_Emblem_Prog_Alb','standard':'AP_Emblem_Base_Alb','junk':'AP_Emblem_Junk_Alb'}
MASK = 'AP_Emblem_Mask_Emm'


def rebind(raw, original, private):
    old = original.encode('ascii')
    new = private.encode('ascii')
    require(len(old)==len(new) and raw.count(old)==1,'Unexpected texture string record')
    return raw.replace(old,new)


def paint_mesh(raw, kind):
    require(hashlib.sha256(raw).hexdigest()==MESHES[kind], 'Apply the single-material model fix first')
    data = bytearray(raw)
    first = struct.unpack_from('<Q',data,0x170)[0] + struct.unpack_from('<I',data,0x230)[0]
    vertex = 0
    for cell, count in enumerate(COUNTS[:len(COLORS[kind])]):
        for _ in range(count):
            struct.pack_into('<2e',data,first+24*vertex+16,(cell+.5)/8,.5)
            vertex += 1
    require(vertex==struct.unpack_from('<I',data,0x238)[0], 'Unexpected emblem vertex count')
    param = struct.unpack_from('<Q',data,0x298)[0]
    struct.pack_into('<4f',data,param+432,1,1,1,1)
    data=rebind(bytes(data),'Obj_Rupee_Body_Alb',NAMES[kind])
    return rebind(data,'Obj_Rupee_Body_Emm',MASK)


def offset(x,y,pitch):
    # Switch 2, 16-byte ASTC blocks, one 64 x 8-byte-row GOB per tile.
    x *= 16
    return ((y//8*pitch+x//64)*512 + ((x&32)<<3) + ((y&4)<<5) +
            ((x&16)<<2) + ((y&2)<<4) + ((y&1)<<4))


def const_block(rgb):
    return b'\xfc\xfd\xff\xff\xff\xff\xff\xff'+struct.pack('<4H',*(n*257 for n in rgb),65535)


def paint_texture(raw, private, palette):
    channel=private[-3:]
    require(hashlib.sha256(raw).hexdigest()==DONORS[channel],'Unrecognized rupee '+channel+' texture')
    data=bytearray(rebind(raw,'Obj_Rupee_Body_'+channel,private))
    width,height=(12,12) if channel=='Alb' else (8,6)
    mips=struct.unpack_from('<10Q',data,0x498)
    end=mips[0]+struct.unpack_from('<I',data,0x248)[0]
    for level,(start,limit) in enumerate(zip(mips,mips[1:]+(end,))):
        side=max(1,512>>level)
        across=(side+width-1)//width
        down=(side+height-1)//height
        pitch=(across+3)//4
        for x in range(across):
            # Average the represented texels where an ASTC block crosses color cells.
            cells=[min(px*8//side,len(palette)-1) for px in range(x*width,min((x+1)*width,side))]
            rgb=tuple(round(sum(palette[c][axis] for c in cells)/len(cells)) for axis in range(3))
            block=const_block(rgb)
            for y in range(down):
                addr=start+offset(x,y,pitch)
                require(addr+16<=limit,'Texture mip exceeds native allocation')
                data[addr:addr+16]=block
    return bytes(data)


def private_assets(root, reader, kinds):
    result={}
    for channel in ('Alb','Emm'):
        donor_path='Tex/Obj_Rupee_Body_'+channel+'.bntx'
        src=reader.decompress((root/(donor_path+'.zs')).read_bytes())
        targets=[(MASK,((0,0,0),))] if channel=='Emm' else [(NAMES[k],COLORS[k]) for k in sorted(kinds)]
        for name,palette in targets:
            result['Tex/'+name+'.bntx']=(donor_path,paint_texture(src,name,palette))
    return result
