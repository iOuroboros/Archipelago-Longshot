"""Keep magic progression independent from Lens, spell, and arrow ownership.

Native packs and the compiled PouchActorInfo table BOTH carry automatic MPMaxUP
fallbacks. Removing just a component is insufficient. Great Fairy magic grants,
strength/diving effects, bag capacities, equipment links and QoL are preserved.
This is a full-world overlay stage, not a change to the passed pilot profiles.
"""
import hashlib
from pathlib import Path
from .access_contract import require
from .native_resources import dictionary_entries, remove_dictionary_keys, array_record_offsets, replace_pack_members

POUCH_INFO='RSDB/PouchActorInfo.Product.111.rstbl.byml.zs'
POUCH_SHA='ff56b92eeb7162b04a6137b8c78ecbf8b94a4eac0b6ae64f4e23cb1edf8d6a96'
MAGIC_COMPONENT='ExpansionAbilityActor'
MAGIC_FILE='GameParameter/ExpansionAbilityActor/Item_FairyBless_MP'
MAGIC_KEYS=('ExpansionAvility','MPMax')


def patch_pouch(data):
    from reader import Byml
    before=Byml(data).root;out=data;changed=[]
    for offset,row in zip(array_record_offsets(data),before):
        name=row.get('__RowId','')
        if row.get('ExpansionAvility')!='MPMaxUP' or 'FairyBless' in name:continue
        require(row.get('MPMax')==24,'Unexpected automatic magic capacity: '+name)
        out=remove_dictionary_keys(out,offset,MAGIC_KEYS);changed.append(name)
    expected=[{k:v for k,v in r.items() if k not in MAGIC_KEYS} if r['__RowId'] in changed else r for r in before]
    require(Byml(out).root==expected and len(data)==len(out),'Unrelated item effect changed')
    return out,changed


def patch_pack(data):
    from reader import Byml,parse_sarc
    replacements={}
    for name,member in parse_sarc(data).items():
        if 'GameParameterTable/' not in name:continue
        b=Byml(member);components=b.root.get('Components',{})
        if MAGIC_FILE not in components.get(MAGIC_COMPONENT,''):continue
        root=b.u32(12)
        entries=[(kind,pos) for key,kind,pos in dictionary_entries(member,root) if key=='Components']
        require(len(entries)==1 and entries[0][0]==0xc1,'Unexpected component table')
        replacements[name]=remove_dictionary_keys(member,b.u32(entries[0][1]),(MAGIC_COMPONENT,))
        after=Byml(replacements[name]).root
        expected={**b.root,'Components':{k:v for k,v in components.items() if k!=MAGIC_COMPONENT}}
        require(after==expected,'Unrelated item component changed')
    return replace_pack_members(data,replacements),sorted(replacements)


def compile_item_rules(romfs,reader,outputs,inputs):
    from .item_rules_sources import PACKS
    root=Path(romfs);changes={};report={}
    for rel,expected in [(POUCH_INFO,POUCH_SHA),*PACKS.items()]:
        original=reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(original).hexdigest()==expected,'Unsupported original item resource: '+rel)
        current=reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
        patched,names=(patch_pouch if rel==POUCH_INFO else patch_pack)(current)
        require(names and len(patched)==len(current),'Magic rule already applied or resource layout changed: '+rel)
        packed=reader.zstd.ZstdCompressor(level=10).compress(patched)
        require(reader.decompress(packed)==patched,'Item resource compression mismatch')
        changes[rel]=packed;report[rel]=names
    # Publish only after every input and output passes; no partial overlay.
    outputs.update(changes)
    inputs.update({POUCH_INFO:POUCH_SHA,**PACKS})
    return dict(no_free_magic=True,resources=report,resource_growth=0,runtime_verified=False)
