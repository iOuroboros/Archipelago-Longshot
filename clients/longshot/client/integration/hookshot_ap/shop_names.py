"""Reward-derived names for compiled paid shop shelves.

Native display identity changes, but price/pouch/grant/receipt components do not.
This does not reset sold-out checks or promise native label rendering is verified.
"""
import copy
import hashlib
from pathlib import Path
from .remote_visuals import visual_item
from .access_contract import require
from .shop_shelves import component, name_for, TABLES
from .reward_visuals import model_for
from .native_resources import replace_pack_members


def rename_pack(raw, donor_raw, name, donor):
    from reader import parse_sarc
    from bymlw import loads,dumps
    files,source=parse_sarc(raw),parse_sarc(donor_raw)
    own='Actor/'+name+'.engine__actor__ActorParam.bgyml'
    ref=component(source,'Actor/'+donor+'.engine__actor__ActorParam.bgyml','ActorNameRef')
    actor,meta=loads(files[own]);before=copy.deepcopy(actor)
    actor.setdefault('Components',{})['ActorNameRef']='?'+ref
    additions={}
    if ref in source:
        require(ref not in files or files[ref]==source[ref], 'Shared shop name resource differs')
        if ref not in files:additions[ref]=source[ref]
    raw_actor=dumps(actor,**meta)
    out=replace_pack_members(raw,{own:raw_actor},additions)
    actor['Components']['ActorNameRef']=before['Components']['ActorNameRef']
    require(actor==before,'Shop name changed other actor fields')
    after=parse_sarc(out)
    require(all(after[p]==v for p,v in files.items() if p!=own),'Shop name changed price/grant resources')
    return out,{own:len(raw_actor)-len(files[own])}


def rename_table(raw,mappings):
    from bymlw import loads,dumps
    rows,meta=loads(raw);before=copy.deepcopy(rows);index={r['__RowId']:r for r in rows}
    require(len(index)==len(rows) and len({n for n,_ in mappings})==len(mappings),'Duplicate shop names')
    for name,donor in mappings:
        require(name in index and donor in index,'Shop display identity missing')
        index[name]['ActorName']=index[donor]['ActorName']
    restored=copy.deepcopy(rows);old={r['__RowId']:r for r in before}
    for row in restored:
        if row['__RowId'] in {n for n,_ in mappings}:row['ActorName']=old[row['__RowId']]['ActorName']
    require(restored==before,'Shop name changed model/price/other metadata')
    out=dumps(rows,**meta);require(loads(out)[0]==rows,'Shop names roundtrip failed')
    return out


def compile_names(romfs,reader,outputs,rows):
    from .chest_marker import patch_sizes
    root=Path(romfs);changes={};growth={};mappings=[];names=[]
    for row in rows:
        if row['category']!='shop':continue
        require(row['delivery'] in ('native_local','remote_check_only'),'Unknown shop display reward')
        donor,expected=model_for(visual_item(row))
        source=reader.decompress((root/'Pack/Actor'/(donor+'.pack.zs')).read_bytes())
        require(hashlib.sha256(source).hexdigest()==expected,'Shop name donor changed')
        name=name_for(row['region'],row['index']);rel='Pack/Actor/'+name+'.pack.zs'
        raw=reader.decompress(outputs[rel]);changes[rel],cg=rename_pack(raw,source,name,donor)
        growth.update(cg);growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
        mappings.append((name,donor));names.append(dict(location=row['location'],item=row['item'],price=row['price']))
    require(mappings,'No paid shop rewards to rename')
    raw=reader.decompress(outputs[TABLES[0]]);changes[TABLES[0]]=rename_table(raw,mappings)
    growth[TABLES[0].removesuffix('.zs')]=len(changes[TABLES[0]])-len(raw)
    tables=[p for p in outputs if p.startswith('System/Resource/ResourceSizeTable.')]
    require(len(tables)==1,'Missing shop name budgets')
    changes[tables[0]]=patch_sizes(reader.decompress(outputs[tables[0]]),growth,{})
    packed={p:reader.zstd.ZstdCompressor(level=10).compress(raw) for p,raw in changes.items()}
    require(all(reader.decompress(packed[p])==raw for p,raw in changes.items()),'Shop name compression failed')
    outputs.update(packed)
    return dict(shelves=names,runtime_verified=False,purchases_reset=False)


def purchase_status(sample):
    """Explain last observed flags without treating an old sample as live state."""
    result=[]
    for name,row in sample.get('checks',{}).items():
        if not name.startswith('KF Shop Item '):continue
        if row.get('receipt')==1 and row.get('intent')==1:state='already purchased; one-time AP shelf stays sold out'
        elif row.get('receipt')==1 and row.get('intent')==0:state='inconsistent flags; keep the save and report this output'
        elif row.get('intent')==1 and row.get('receipt')==0:state='purchase started, not confirmed; do not force a repeat'
        elif row.get('intent')==0 and row.get('receipt')==0:state='not purchased; refusal needs investigation'
        else:state='unknown receipt state'
        result.append(name+': '+state)
    return result
