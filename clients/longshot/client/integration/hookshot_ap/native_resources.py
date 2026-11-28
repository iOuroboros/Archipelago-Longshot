"""Typed native edits with explicit preservation checks; no generated assets shipped."""
import struct
from .access_contract import require


def replace_pack_members(data, replacements, additions=None):
    """Retain every unedited member and its original alignment.

    Same-size edits retain the entire original archive layout. Growing members
    rebuild the SARC, preserving each original member's alignment (up to 4096).
    The caller must update the resource budget for a growing archive.
    """
    from reader import parse_sarc
    from bymlw import build_sarc
    original = parse_sarc(data)
    additions = additions or {}
    require(set(replacements) <= set(original), 'Unknown pack member')
    require(not set(additions)&set(original), 'Added pack member already exists')
    count=struct.unpack_from('<H',data,0x1a)[0]
    data_off=struct.unpack_from('<I',data,0x0c)[0]
    names_base=0x20+16*count+8
    spans={};alignment={}
    for i in range(count):
        _,attr,start,end=struct.unpack_from('<IIII',data,0x20+16*i)
        at=names_base+(attr&0xffffff)*4
        name=data[at:data.index(b'\0',at)].decode()
        spans[name]=(data_off+start,data_off+end)
        a=1
        while a<4096 and (data_off+start)%(a*2)==0:a*=2
        alignment[name]=a
    require(len(spans)==len(original),'Duplicate pack member')
    expected={**original,**replacements,**additions}
    if not additions and all(len(v)==len(original[n]) for n,v in replacements.items()):
        out=bytearray(data)
        for n,v in replacements.items():
            start,end=spans[n];out[start:end]=v
        result=bytes(out)
    else:
        result=build_sarc(expected,data_align=alignment)
    require(parse_sarc(result)==expected,'Pack replacement changed unrelated files')
    return result


def dictionary_entries(data, offset):
    """Return BYML dictionary keys and value fields, without rewriting offsets."""
    from reader import Byml
    b=Byml(data)
    require(data[offset]==0xc1,'Expected BYML dictionary')
    return [(b.keys[b.u24(offset+4+8*i)], data[offset+7+8*i], offset+8+8*i)
            for i in range(b.u24(offset+1))]


def remove_dictionary_keys(data, offset, keys):
    """Remove complete dictionary entries in place, retaining all value types.

    Same-size node compaction follows KAMOX06's MIT-licensed itempatches.py;
    see integration/qol/support/LICENSE-KAMOX06.txt.
    """
    from reader import Byml
    b=Byml(data);before=b._node(0xc1,offset)
    require(set(keys)<=set(before),'Missing dictionary field to remove')
    entries=dictionary_entries(data,offset)
    kept=[data[pos-4:pos+4] for key,_,pos in entries if key not in keys]
    out=bytearray(data);start=offset+4
    out[start:start+8*len(entries)]=b''.join(kept)+bytes(8*(len(entries)-len(kept)))
    out[offset+1:offset+4]=len(kept).to_bytes(3,'little' if b.e=='<' else 'big')
    require(Byml(out)._node(0xc1,offset)=={k:v for k,v in before.items() if k not in keys},
            'Dictionary removal changed other values')
    return bytes(out)


def array_record_offsets(data):
    from reader import Byml
    b=Byml(data);root=b.u32(12)
    require(data[root]==0xc0,'Expected BYML root array')
    n=b.u24(root+1);base=root+4+((n+3)&~3)
    require(all(t==0xc1 for t in data[root+4:root+4+n]),'Expected record array')
    return [b.u32(base+4*i) for i in range(n)]
