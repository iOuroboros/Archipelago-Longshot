"""Add isolated chest actors for canonical checks missing from the native layout.

Definitions are explicit design placements, not claimed matches to old actors.
The ordinary private reward flow supplies the saved receipt and intent. Native
collision, floor clearance, access parity and new-actor persistence need playtests.
"""
import copy,json,math,struct,zlib
from pathlib import Path
from .access_contract import require


def definitions():
    return json.loads(Path(__file__).with_name('dungeon_chest_additions.json').read_text())


def insert_added_chest(data,spec):
    from bymlw import U64,U32
    require(spec['native_class'] in ('Obj_TBox_A_01','Obj_TBox_GlassTruth_A_01'),'Unsupported added chest class')
    require(type(spec['room']) is int and 0<=spec['room']<256,'Invalid added chest room')
    identity=int(spec['actor']);require(0<identity<2**64,'Invalid added chest identity')
    require(all(int(a['Hash'])!=identity for a in data['Actors']) and
            all(int(g['Hash'])!=identity for g in data.get('AiGroups',[])),'Added chest identity collision')
    placement=spec['addition'];anchors=[a for a in data['Actors'] if str(a['Hash'])==placement['anchor']]
    require(len(anchors)==1 and anchors[0]['Gyaml']==placement['anchor_class'] and
            anchors[0]['Translate']==placement['anchor_position'],'Added chest anchor changed or missing')
    position=spec['position'];rotation=spec['rotation']
    require(all(isinstance(v,list) and len(v)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in v)
                for v in (position,rotation)),'Invalid added chest transform')
    require(sum((x-y)**2 for x,y in zip(position,anchors[0]['Translate']))>=1.0,
            'Added chest overlaps its anchor')
    require(not any(a.get('Translate')==position for a in data['Actors']),'Added chest overlaps an existing actor origin')
    # Construct only the native instance fields: no copied switches, Links,
    # spawn event, actor-presence predicate or vanilla NPC/story dependency.
    # Deterministic development transform fingerprint. Native export SRTHash
    # semantics (and persistence for newly introduced hashes) remain unverified.
    actor=dict(Hash=U64(identity),Gyaml=spec['native_class'],
               Dynamic={'DefaultDungeonRoomIndex':spec['room'],'Drop__DropActor':spec['vanilla']},
               Phive={'Placement':{'ID':U64(identity)}},Translate=copy.deepcopy(position),Rotate=copy.deepcopy(rotation),
               SRTHash=U32(zlib.crc32(struct.pack('<9f',*rotation,1.,1.,1.,*position))))
    data['Actors'].append(actor)
    return actor


def add_open_states(raw,specs):
    """Register native per-actor open bits separately from AP reward receipts.

    Clone a pinned ordinary chest's save/reset metadata; never copy its value.
    This supplies the native table entries, not proof of runtime serialization.
    """
    specs=[s for s in specs if 'addition' in s]
    if not specs:return raw
    from bymlw import loads,dumps,U64
    data,meta=loads(raw);before=copy.deepcopy(data);rows=data['Data']['Bool64bitKey']
    require([int(r['Hash']) for r in rows]==sorted({int(r['Hash']) for r in rows}),
            'Native chest state table is not strictly sorted')
    donors=[r for r in rows if int(r['Hash'])==631709185320708287]
    require(len(donors)==1 and donors[0]=={'Hash':631709185320708287,'ResetTypeValue':24,'SaveFileIndex':0},
            'Native added-chest open-state save semantics changed')
    hashes={int(r['Hash']) for values in data['Data'].values() if isinstance(values,list)
            for r in values if isinstance(r,dict) and 'Hash' in r}
    added_ids=set()
    for s in specs:
        identity=int(s['actor']);require(0<identity<2**64 and identity not in hashes,'Added chest save identity collision')
        hashes.add(identity);added_ids.add(identity);row=copy.deepcopy(donors[0]);row['Hash']=U64(identity);rows.append(row)
    rows.sort(key=lambda r:int(r['Hash']))
    changed=dumps(data,**meta);decoded,_=loads(changed)
    require(decoded==data,'Added chest saved-open table roundtrip failed')
    decoded['Data']['Bool64bitKey']=[r for r in decoded['Data']['Bool64bitKey'] if int(r['Hash']) not in added_ids]
    require(decoded==before,'Existing save fields changed by added chest registration')
    return changed
