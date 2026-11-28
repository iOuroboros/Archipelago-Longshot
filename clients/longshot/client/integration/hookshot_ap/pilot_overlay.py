"""Build an isolated native chest overlay from local, exact-build assets."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
from .pilot import BUILD, ITEMS, CHEST_HASH, validate_plan, digest
SUPPORT = Path(__file__).resolve().parents[1] / 'qol/support'
sys.path.insert(0,str(SUPPORT))
from reader import Reader
from bymlw import loads,dumps
from evfl import Flow

EXPECTED = {
 'KokiriForest_Child_Dynamic.bcett.byml.zs':'acdfcab984476eed1b6151d345a5af95a0e9883760cd470d06be4954db75c007',
 'KokiriForest_Adult_Dynamic.bcett.byml.zs':'3f102692332f9596b9d52d2444a1432f94e542e1ebd00fbdad3271dcb40caf42',
 'Get_StoneOfForest.bfevfl.zs':'3fc61e63acc64aef02d90d3713d2fdc2d1bd2dadd33b1ef4004394b238197c01',
}

def sha(data): return hashlib.sha256(data).hexdigest()

def chest_map(raw, actor):
    if actor not in {s['actor'] for s in ITEMS.values()}:raise ValueError('Unsupported reward actor')
    root,meta=loads(raw)
    changed=copy.deepcopy(root)
    matches=[a for a in changed['Actors'] if str(a.get('Hash'))==CHEST_HASH]
    if len(matches)!=1:raise ValueError('Expected exactly one Kokiri Sword Chest actor')
    target=matches[0]
    if target['Gyaml']!='Obj_TBox_A_02' or target['Dynamic']!={'Drop__DropActor':'Item_Sword_Kokiri','GetEventName':'Get_StoneOfForest_GetSword'}:
        raise ValueError('Sword chest reward/script differs from the supported build')
    target['Dynamic']['Drop__DropActor']=actor
    output=dumps(changed,**meta)
    decoded,_=loads(output)
    if decoded!=changed:raise ValueError('BYML roundtrip changed map values')
    # Exactly the identified actor's drop changes; every other field/actor is retained.
    restored=copy.deepcopy(decoded)
    next(a for a in restored['Actors'] if str(a.get('Hash'))==CHEST_HASH)['Dynamic']['Drop__DropActor']='Item_Sword_Kokiri'
    if restored!=root:raise ValueError('Unrelated map data changed')
    return output

def sword_wrapper(raw):
    f=Flow(raw)
    if f.name!='Get_StoneOfForest' or f.entry_points()['GetSword'][0]!=48:
        raise ValueError('Unsupported sword wrapper')
    event=f.event(47);scene=f.event(88)
    if event['next']!=88 or f.params(event['params']).get('EventName')!='Dm_SY_Treasurebox' or scene['next']!=211 or f.params(scene['params']).get('EventName')!='Dm_Kokiri_0063':
        raise ValueError('Sword event chain changed')
    out=bytearray(raw)
    struct.pack_into('<H',out,event['next_field'],211)
    # Preserve the generic chest grant and story/Navi branch. Skip only the movie
    # that creates/equips a Kokiri Sword independently of the chest's actual drop.
    return bytes(out)

def prepare_overlay(romfs, output, plan, profile=None):
    plan=validate_plan(plan);romfs=Path(romfs);output=Path(output)
    if output.exists():raise ValueError('Pilot folder already exists; refusing to replace it')
    actor=next(v['actor'] for v in ITEMS.values() if v['id']==plan['item'])
    reader=Reader(romfs);outputs={};inputs={}
    for name in EXPECTED:
        choices=[romfs/'Banc/KokiriForest'/name] if name.startswith('KokiriForest_') else [romfs/'Event/EventFlow'/name,romfs/'EventFlow'/name]
        found=[p for p in choices if p.is_file()]
        if len(found)!=1:raise ValueError('Expected one original asset: '+name)
        path=found[0];raw=reader.decompress(path.read_bytes())
        if sha(raw)!=EXPECTED[name]:raise ValueError('Unsupported original asset: '+name)
        rel=path.relative_to(romfs).as_posix();inputs[rel]=sha(raw)
        # Composition can keep unrelated overlay files, but a second modification
        # of these precise inputs needs a reviewed merge, never silent overwrite.
        if profile:
            existing=Path(profile)/'Access/romfs'/rel
            if existing.exists() and reader.decompress(existing.read_bytes())!=raw:
                raise ValueError('QoL/custom profile also edits '+rel+'; merge required')
        patched=chest_map(raw,actor) if name.startswith('KokiriForest_') else sword_wrapper(raw)
        packed=reader.zstd.ZstdCompressor(level=10).compress(patched)
        if reader.decompress(packed)!=patched:raise ValueError('Compression verification failed')
        outputs[rel]=packed
    # All validation precedes writes. Publish a new isolated profile and user root.
    staged=output.with_name(output.name+'.preparing')
    if staged.exists():raise ValueError('Interrupted preparation exists; preserve it for inspection')
    staged.mkdir(parents=True)
    try:
        target=staged/'Profile/Access/romfs'
        if profile:shutil.copytree(Path(profile)/'Access/romfs',target)
        else:target.mkdir(parents=True)
        for rel,data in outputs.items():
            p=target/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        files={p.relative_to(target).as_posix():sha(p.read_bytes()) for p in target.rglob('*') if p.is_file()}
        manifest={'schema':1,'build':BUILD,'files':files,'pilot_plan':digest(plan),'inputs':inputs}
        (staged/'Profile/manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        (staged/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
        (staged/'user').mkdir()
        (staged/'user/mods.json').write_text(json.dumps({'mods':[{'id':'local/Access','enabled':True}],'cheats':{}})+'\n')
        staged.rename(output)
    except Exception:
        # Leave diagnostic staging intact; never remove user data on a retry.
        raise
    return output
