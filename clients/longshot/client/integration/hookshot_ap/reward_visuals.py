"""Render assigned local rewards without replacing the verified pickup/purchase AI.

Pinned native reward descriptors select their model donors. Models are static representatives:
progressive Bomb Bags display their first tier, not a live inventory-dependent tier.
Paid shelves use the reward's native display-name identity; grant/price components
remain private and unchanged. Native label rendering still requires verification.
"""
import copy
import json
import hashlib
import binascii
import struct
from pathlib import Path
from .remote_visuals import visual_item
from .access_contract import require
from .shop_shelves import component, TABLES, name_for
from .native_resources import replace_pack_members
from .drop_rotation import rotation_edit

DONORS = {
    'Red Rupee': ('Obj_Rupee_Red', '4450438a496fce5a5f21b892357969dcee71c102e0090fa9149f3ef5aaff2a8b'),
    'Progressive Bomb Bag': ('Item_BombBag_Small', 'fa1fa97abfdedcc9b57ce5825f6fa43ad91d3acba312368e03c0cb645138225f'),
    'Bombs (5)': ('Shop_BombBundle_01', 'bed67367b19cd0f6301b8cd383ed011538792f7e043bc7e733e3b464a9604cc5'),
    'Deku Nuts (5)': ('Shop_DekuNutBundle_01', 'dd63bd71de9c03eb70441ce94b1536f582d78546388671204905edc50463c3a7'),
    'Kokiri Sword': ('Item_Sword_Kokiri', '2472150f99db63bf8fd6f13464c05c0f9048ccb18c35661eb9cad55f11cbc9c5'),
}
def model_for(item):
    if item in DONORS:return DONORS[item]
    from .collection_effects import native_reward
    effect=native_reward(item)
    actor=effect['model'] if isinstance(effect,dict) else effect[0][1] if isinstance(effect,list) else effect
    pins=json.loads(Path(__file__).with_name('reward_model_sources.json').read_text())
    require(actor in pins,'Reward model has no reviewed native source: '+item)
    return actor,pins[actor]


VISUAL_KEYS = ('ModelInfoRef', 'AnimationRef', 'ASInfoRef', 'ASRef')
TABLE_KEYS = ('FmdbName', 'ModelProjectName', 'ModelAabbMax', 'ModelAabbMin', 'AnimationResources')


def patch_pack(raw, donor_raw, name, donor, *, shop=False, reserved=None):
    """Return changed pack plus size-budget provenance; preserve all old members."""
    from reader import parse_sarc
    from bymlw import loads, dumps
    files, source = parse_sarc(raw), parse_sarc(donor_raw)
    own = 'Actor/'+name+'.engine__actor__ActorParam.bgyml'
    donor_own = 'Actor/'+donor+'.engine__actor__ActorParam.bgyml'
    actor, meta = loads(files[own]); before = copy.deepcopy(actor)
    additions, allocations = {}, {}
    def include(path):
        if path not in source:return  # Original global resource, unchanged.
        if path in files:
            require(files[path] == source[path], 'Visual shared resource differs: '+path)
            return
        if path in additions:return
        additions[path] = source[path]
        if path.endswith('.bgyml'):
            def refs(v):
                if isinstance(v, dict):
                    for value in v.values():refs(value)
                elif isinstance(v, list):
                    for value in v:refs(value)
                elif isinstance(v, str):
                    if v.startswith('?'):include(v[1:])
                    elif v.startswith('Work/') and v.endswith('.gyml'):
                        include(v[5:-5]+'.bgyml')
            refs(loads(source[path])[0])
    for key in VISUAL_KEYS:
        if shop and key == 'ASInfoRef':continue  # Keep the shelf presentation mode.
        try:old = component(source, donor_own, key)
        except ValueError:
            require(key!='ModelInfoRef','Reward donor has no model')
            # These carrier roots have no animation inherited from their parent.
            # Refuse a different hierarchy rather than keep a mismatched rig.
            parent=actor.get('$parent','').removeprefix('Work/').removesuffix('.gyml')+'.bgyml'
            try:inherited=component(files,parent,key)
            except ValueError:inherited=None
            require(inherited is None,'Cannot remove inherited carrier animation: '+key)
            actor['Components'].pop(key,None)
            continue
        if old=='Component/ASInfo/Default.engine__component__ASInfo.bgyml' and old not in source:
            actor['Components'][key]='?'+old # Native shared default, referenced by the pinned donor.
            continue
        if old.endswith('.bgyml'):
            require(old in source, 'Visual component missing from reviewed donor: '+old)
            # Private names avoid mutating a shared component loaded by another actor.
            parent, filename = old.rsplit('/', 1)
            suffix = filename[filename.index('.'):]
            stem = parent+'/'+name+'_Visual'
            private = stem+suffix
            if reserved is not None:
                i = 0
                while binascii.crc32(private.encode()) in reserved:
                    i += 1
                    private = stem+str(i)+suffix
                reserved.add(binascii.crc32(private.encode()))
            require(private not in files and private not in additions, 'Visual component collision')
            include(old)
            additions[private] = source[old]
            allocations[private] = (old, len(source[old]))
            actor['Components'][key] = '?'+private
        else:
            include(old)
            actor['Components'][key] = '?'+old
    if not shop:
        edit = rotation_edit({**files, **additions, own: dumps(actor, **meta)}, name)
        if edit:
            private, animated = edit
            additions[private] = animated
    if shop:
        label=component(source,donor_own,'ActorNameRef')
        include(label)
        actor['Components']['ActorNameRef']='?'+label
    restored = copy.deepcopy(actor)
    for key in VISUAL_KEYS+(('ActorNameRef',) if shop else ()):
        if key in before['Components']:restored['Components'][key]=before['Components'][key]
        else:restored['Components'].pop(key,None)
    require(restored == before, 'Visual patch changed actor behavior')
    changed = dumps(actor, **meta)
    result = replace_pack_members(raw, {own:changed}, additions)
    decoded = parse_sarc(result)
    require(all(decoded[p] == value for p,value in files.items() if p != own),
            'Visual patch changed original component/AI bytes')
    return result, allocations, {own:len(changed)-len(files[own])}


def patch_table(raw, mappings, shop_names=()):
    from bymlw import loads, dumps
    rows, meta = loads(raw); before=copy.deepcopy(rows); index={r['__RowId']:r for r in rows}
    require(len(index)==len(rows), 'Duplicate actor metadata')
    for name,donor in mappings:
        require(name in index and donor in index, 'Missing visual actor metadata')
        target,source=index[name],index[donor]
        if name in shop_names:target['ActorName']=source['ActorName']
        for key in TABLE_KEYS:
            if key in source:target[key]=copy.deepcopy(source[key])
            else:target.pop(key,None)
        # Retain carrier allocation and add headroom for the donor render data.
        for key in ('InstanceHeapSize','PreActorRenderInfoHeapSize'):
            require(key in target and key in source, 'Missing visual heap metadata')
            target[key]=type(target[key])(max(int(target[key]),int(source[key]))+65536)
    restored=copy.deepcopy(rows);old={r['__RowId']:r for r in before}
    for row in restored:
        if row['__RowId'] in {n for n,_ in mappings}:
            for key in TABLE_KEYS+('InstanceHeapSize','PreActorRenderInfoHeapSize'):
                if key in old[row['__RowId']]:row[key]=old[row['__RowId']][key]
                else:row.pop(key,None)
            if row['__RowId'] in shop_names:row['ActorName']=old[row['__RowId']]['ActorName']
    require(restored==before, 'Visual metadata changed identity, effects or unrelated rows')
    out=dumps(rows,**meta);require(loads(out)[0]==rows,'Visual metadata roundtrip failed')
    return out


def compile_visuals(romfs, reader, outputs, rows, *, allow_remote=False):
    """Stage only appearance packs and budgets; caller publishes atomically."""
    from reader import parse_sarc
    from .chest_marker import patch_sizes
    from .collectible_sources import SOURCES
    root=Path(romfs); changes={}; growth={}; added={}; mappings=[]; report=[];shop_names=[]
    tables=[p for p in outputs if p.startswith('System/Resource/ResourceSizeTable.')]
    require(len(tables)==1, 'Missing visual resource budgets')
    table=reader.decompress(outputs[tables[0]])
    count=struct.unpack_from('<I',table,14)[0]
    sizes=dict(struct.unpack_from('<II',table,22+8*i) for i in range(count))
    width, _, named = struct.unpack_from('<III',table,10)
    end=22+count*8
    reserved=set(sizes)
    for i in range(named):
        at=end+i*(width+4)
        reserved.add(binascii.crc32(table[at:at+width].split(b'\0',1)[0]))
    for row in rows:
        require((row['delivery']=='native_local' or (allow_remote and row['delivery']=='remote_check_only')),
                'Reward visual mapping not implemented: '+row['item'])
        donor,expected=model_for(visual_item(row))
        raw_donor=reader.decompress((root/'Pack/Actor'/(donor+'.pack.zs')).read_bytes())
        require(hashlib.sha256(raw_donor).hexdigest()==expected,'Visual donor changed: '+donor)
        shop=row['category']=='shop'
        name=name_for(row['region'],row['index']) if shop else row['pickup']
        if shop:shop_names.append(name)
        rel='Pack/Actor/'+name+'.pack.zs'
        require(rel in outputs, 'Prepared pickup/shelf missing')
        raw=reader.decompress(outputs[rel])
        changed,allocs,component_growth=patch_pack(raw,raw_donor,name,donor,shop=shop,reserved=reserved)
        changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
        growth.update(component_growth);members=parse_sarc(changed)
        for private,(old,old_size) in allocs.items():
            budget=sizes.get(binascii.crc32(old.encode()))
            require(budget is not None,'Missing donor visual budget: '+old)
            added[private]=budget+max(len(members[private])-old_size,0)+65536
        mappings.append((name,donor));report.append(dict(location=row['location'],item=row['item'],model_actor=donor))
    require(len({n for n,_ in mappings})==len(mappings),'Duplicate visual actor')
    original=reader.decompress((root/TABLES[0]).read_bytes())
    require(hashlib.sha256(original).hexdigest()==SOURCES[TABLES[0]], 'Visual actor metadata source changed')
    raw=reader.decompress(outputs[TABLES[0]])
    changes[TABLES[0]]=patch_table(raw,mappings,shop_names);growth[TABLES[0].removesuffix('.zs')]=len(changes[TABLES[0]])-len(raw)
    changes[tables[0]]=patch_sizes(table,growth,added)
    packed={p:reader.zstd.ZstdCompressor(level=10).compress(raw) for p,raw in changes.items()}
    require(all(reader.decompress(packed[p])==raw for p,raw in changes.items()),'Visual compression roundtrip failed')
    outputs.update(packed)
    return dict(models=report,runtime_verified=False,shop_text_changed=True,
                progressive_models='first tier; does not change actual progression effects')
