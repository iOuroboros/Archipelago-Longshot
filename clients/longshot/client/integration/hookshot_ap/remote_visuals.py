"""Apply private SoH meshes to outgoing loose rewards and paid shop shelves."""
from pathlib import Path
from .access_contract import require
from .ap_mesh import DONOR
from .presentation import model_kind
from .shop_shelves import TABLES, component, name_for
from .native_resources import replace_pack_members

PROJECTS = {k:'LongshotAP_'+k for k in ('progression','standard','junk')}


def visual_item(row):
    return 'Blue Rupee' if row['delivery']=='remote_check_only' else row['item']


def apply_models(root, reader, outputs, rows, plan):
    from bymlw import loads,dumps
    from reader import parse_sarc
    from .chest_marker import patch_sizes
    import binascii, hashlib, json, struct
    remote=[r for r in rows if r['delivery']=='remote_check_only']
    if not remote:
        return []
    source=Path(__file__).parent/'ap_models'
    from .emblem_textures import MESHES as manifest
    expected={r['id']:r for r in plan['placements']}
    changes={}; growth={}; added={}; report=[]
    original=reader.decompress(outputs[TABLES[0]])
    table,fmt=loads(original);actors={r['__RowId']:r for r in table}
    path,=[p for p in outputs if p.startswith('System/Resource/ResourceSizeTable.')]
    budget=reader.decompress(outputs[path]);sizes=dict(struct.iter_unpack('<II',budget[22:22+8*struct.unpack_from('<I',budget,14)[0]]))
    base=sizes[binascii.crc32(DONOR.removesuffix('.zs').encode())]
    from . import matte_emblems
    native=reader.decompress((root/(matte_emblems.DONOR+'.zs')).read_bytes())
    native_budget=sizes[binascii.crc32(matte_emblems.DONOR.encode())]
    kinds={model_kind(expected[r['id']],plan['slot']) for r in remote}
    for texture,(donor_texture,raw_texture) in matte_emblems.private_assets(root,reader,kinds).items():
        changes[texture+'.zs']=raw_texture
        added[texture]=sizes[binascii.crc32(donor_texture.encode())]
    for r in remote:
        placement=expected[r['id']];kind=model_kind(placement,plan['slot'])
        require(kind in PROJECTS,'Unexpected local reward in remote model pass')
        project=PROJECTS[kind]
        model='Model/'+project+'.Obj_Rupee.bfres'
        if model+'.zs' not in changes:
            cached = source / (kind + '.bfres')
            if cached.is_file():
                raw = cached.read_bytes()
            else:
                import os
                from zipfile import ZipFile
                from export_soh_models import MODELS, mesh
                from .ap_mesh import compile_model
                archive = Path(os.environ.get('LONGSHOT_AP_SOH_O2R', ''))
                require(archive.is_file(), 'Remote emblems require soh.o2r from Archipelago-SoH 1.4.2. Select it during Setup.')
                with ZipFile(archive) as resources:
                    lines, colors, _ = mesh(resources, MODELS[kind])
                donor = reader.decompress((root / DONOR).read_bytes())
                raw = compile_model(donor, lines, colors)
            require(hashlib.sha256(raw).hexdigest()==manifest[kind] and raw[:4]==b'FRES','Invalid private AP model')
            changes[model+'.zs']=matte_emblems.model(raw,kind,native)
            added[model]=max(base+len(raw),native_budget)
        name=name_for(r['region'],r['index']) if r['category']=='shop' else r['pickup']
        rel='Pack/Actor/'+name+'.pack.zs';before=reader.decompress(outputs[rel])
        files=parse_sarc(before)
        ref=component(files,'Actor/'+name+'.engine__actor__ActorParam.bgyml','ModelInfoRef')
        require(name+'_Visual' in ref,'Expected a private reward model component')
        info,meta=loads(files[ref])
        require(info['ModelProjectName']=='Obj_Rupee' and info['FmdbName']=='Obj_Rupee','Remote model carrier changed')
        info['ModelProjectName']=project
        info.pop('ModelVariationAnims',None)
        changed=dumps(info,**meta)
        changes[rel]=replace_pack_members(before,{ref:changed})
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(before)
        growth[ref]=len(changed)-len(files[ref])
        actors[name]['ModelProjectName']=project
        # The rupee's skeleton offsets the model upwards by about .195 m.
        actors[name].update(ModelAabbMin=dict(X=-.2,Y=-.2,Z=-.2), ModelAabbMax=dict(X=.2,Y=.4,Z=.2))
        report.append(dict(location=r['location'],item=r['item'],kind=kind,model=project))
    changes[TABLES[0]]=dumps(table,**fmt)
    growth[TABLES[0].removesuffix('.zs')]=len(changes[TABLES[0]])-len(original)
    changes[path]=patch_sizes(budget,growth,added)
    compressor=reader.zstd.ZstdCompressor(level=9)
    outputs.update({k:compressor.compress(v) for k,v in changes.items()})
    return report
