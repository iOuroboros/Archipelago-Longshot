"""Generate remote receipts from local assets while retaining the tested chest/QoL overlay."""
import copy
import json
from pathlib import Path
import shutil
from .pilot_overlay import Reader, loads, dumps, sha, prepare_overlay
from .chest_marker import upgrade_profile, patch_sizes
from .pilot import contract as local_contract, GAME as LOCAL_GAME, digest
from .remote_data import BUILD, CHEST_ID, RUPEES, validate_plan, marker_hashes, fingerprint

def add_receipts(raw, plan):
    root,meta=loads(raw); before=copy.deepcopy(root)
    from hashes import murmur3
    rows=root['Data']['Bool']
    hashes=marker_hashes(plan)
    if any(int(e['Hash']) in hashes for e in rows):raise ValueError('Remote flag collision')
    templates=[e for e in rows if int(e['Hash'])==murmur3(b'IsGet.Item_Boomerang')]
    if len(templates)!=1:raise ValueError('Saved Boolean template missing')
    template=templates[0]
    if template.get('SaveFileIndex')!=0 or template.get('ResetTypeValue')!=8:raise ValueError('Saved Boolean semantics changed')
    for h in hashes:
        e=copy.deepcopy(template);e['Hash']=type(e['Hash'])(h);e['DefaultValue']=False;rows.append(e)
    output=dumps(root,**meta);decoded,_=loads(output)
    if decoded!=root:raise ValueError('Receipt GameData roundtrip failed')
    del decoded['Data']['Bool'][-7:]
    if decoded!=before:raise ValueError('Receipt transform changed existing data')
    return output

def prepare_remote(romfs,folder,plan,qol=None):
    validate_plan(plan);romfs,folder=Path(romfs),Path(folder)
    if folder.exists():raise ValueError('Remote folder exists; verify it instead of overwriting')
    # Existing overlay builder is intentionally unchanged and still validates its
    # original local-only contract. Its intermediate plan is never sent to a server.
    local={'schema':1,'game':LOCAL_GAME,'build':BUILD,'seed':plan['seed'],'slot':1,
           'slot_name':plan['slot_name'],'location':CHEST_ID,'item':RUPEES,'recipient':1,'contract':local_contract()}
    staged=folder.with_name(folder.name+'.preparing')
    if staged.exists():raise ValueError('Interrupted preparation exists; preserve it for diagnosis')
    prepare_overlay(romfs,staged,local,qol)
    upgrade_profile(romfs,staged/'Profile',staged/'Profile-Checks',local)
    output=staged/'Profile-Remote';shutil.copytree(staged/'Profile-Checks',output)
    base=output/'Access/romfs';reader=Reader(romfs)
    gdl=list(base.glob('GameData/GameDataList.Product.*.byml.zs'))
    rst=list(base.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    if len(gdl)!=1 or len(rst)!=1:raise ValueError('Prepared receipt resources missing')
    old=reader.decompress(gdl[0].read_bytes());changed=add_receipts(old,plan)
    from .save_layout import recalculate
    stock = reader.decompress((romfs / gdl[0].relative_to(base)).read_bytes())
    changed = recalculate(stock, changed)
    table=patch_sizes(reader.decompress(rst[0].read_bytes()),{gdl[0].relative_to(base).as_posix()[:-3]:len(changed)-len(old)},{})
    for path,raw in ((gdl[0],changed),(rst[0],table)):
        packed=reader.zstd.ZstdCompressor(level=10).compress(raw)
        if reader.decompress(packed)!=raw:raise ValueError('Receipt compression failed')
        path.write_bytes(packed)
    manifest=json.loads((output/'manifest.json').read_text())
    manifest.update(pilot_plan=digest(plan),remote_plan=fingerprint(plan),remote_hashes=marker_hashes(plan))
    manifest['files']={p.relative_to(base).as_posix():sha(p.read_bytes()) for p in base.rglob('*') if p.is_file()}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (staged/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    staged.rename(folder)
    return folder
