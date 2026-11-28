"""Reuse the user-tested Mido chest-open signal as a saved pilot completion marker.
Module wiring adapted from KAMOX06/hookshot-randomized (MIT; support/LICENSE-KAMOX06.txt).
No reward, save file, or native executable is written by this module.
"""
import binascii
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
from .pilot_overlay import SUPPORT, Reader, loads, dumps, sha
from .pilot import BUILD, CHEST_HASH, ITEMS, digest, COMPLETION_MARKER
from ainb import Ainb
from hashes import murmur3
from bymlw import U64
TEMPLATE_NAME = "FireTemple_Level_Room_13_Prefab_a00f"
TEMPLATE = "Logic/" + TEMPLATE_NAME + ".logic.module.ainb"
TEMPLATE_FLAG = "FireTemple_GetHammer"
INSTANCE = "Obj_TBox_A_02_61b5"
NAME = "AP_ChestProbe_" + hashlib.sha256(CHEST_HASH.encode()).hexdigest()[:len(TEMPLATE_NAME)-len("AP_ChestProbe_")]
FLAG = COMPLETION_MARKER['name']
GROUP = int(hashlib.sha256(("ap-chest-group/"+CHEST_HASH).encode()).hexdigest()[:16],16)

def require(ok,message):
    if not ok:raise ValueError(message)

def make_module(data, name, flag):
    # Adapted from dungeoncredit.make_module: only name and final flag string change.
    a = Ainb(data)
    first = (TEMPLATE_NAME + ".logic.module").encode()
    last = TEMPLATE_FLAG.encode() + b"\0"
    require(len(name) == len(TEMPLATE_NAME), "Module name length changed")
    require(data[a.strings:a.strings + len(first) + 1] == first + b"\0", "Template name changed")
    require(data.endswith(last) and data.count(last) == 1, "Template flag layout changed")
    require(a.n_nodes == 2 and [a.node(i)["name"] for i in range(2)] ==
            ["ActorLogicTreasureBox", "TriggerGameDataSetBoolTrue"], "Template nodes changed")
    inputs = a.node(1)["inputs"]
    require(inputs[1]["src"] == (0, 3) and inputs[2]["value"] == TEMPLATE_FLAG, "Template wiring changed")
    require(len(data) not in struct.unpack_from("<%dI" % (a.strings // 4), data), "Template contains file-size reference")
    out = bytearray(data[:-len(last)])
    out[a.strings:a.strings + len(first)] = (name + ".logic.module").encode()
    out += flag.encode() + b"\0"
    require(Ainb(bytes(out)).node(1)["inputs"][2]["value"] == flag, "Module verification failed")
    return bytes(out)


def patch_sizes(table, growth, added):
    require(table[:6] == b"RESTBL" and len(table) >= 22, "Unsupported resource size table")
    width, count, names = struct.unpack_from("<III", table, 10)
    end = 22 + 8 * count
    require(len(table) == end + names * (width + 4), "Unexpected resource size table length")
    pairs = dict(struct.unpack_from("<II", table, 22 + 8*i) for i in range(count))
    require(len(pairs) == count, "Duplicate resource CRCs")
    for path, delta in growth.items():
        crc = binascii.crc32(path.encode())
        require(crc in pairs, "Resource not in CRC table: " + path)
        pairs[crc] += max(delta, 0) + 65536
    named_crcs = set()
    for i in range(names):
        raw = table[end+i*(width+4):end+i*(width+4)+width]
        named_crcs.add(binascii.crc32(raw.split(b"\0", 1)[0]))
    for path, size in added.items():
        crc = binascii.crc32(path.encode())
        require(crc not in pairs and crc not in named_crcs, "New resource CRC collision: " + path)
        pairs[crc] = size + 4096
    header = bytearray(table[:22])
    struct.pack_into("<I", header, 14, len(pairs))
    return bytes(header) + b"".join(struct.pack("<II", *p) for p in sorted(pairs.items())) + table[end:]



def map_marker(raw, reward):
    root,meta=loads(raw);before=copy.deepcopy(root)
    found=[a for a in root['Actors'] if str(a.get('Hash'))==CHEST_HASH]
    require(len(found)==1 and found[0]['Gyaml']=='Obj_TBox_A_02', 'Expected Kokiri Sword Chest missing')
    require(found[0]['Dynamic']=={'Drop__DropActor':reward,'GetEventName':'Get_StoneOfForest_GetSword'}, 'Prepared chest reward or event changed')
    groups=root.setdefault('AiGroups',[])
    require(all(int(g['Hash'])!=GROUP for g in groups), 'Chest marker group already exists or collides')
    groups.append({'Hash':U64(GROUP), 'Logic':'Logic/Module/AP_ChestProbe/'+NAME+'.logic.module.ain',
                   'References':[{'Id':INSTANCE,'Path':INSTANCE,'Reference':U64(int(CHEST_HASH))}]})
    output=dumps(root,**meta);decoded,_=loads(output)
    require(decoded==root,'Marker map roundtrip failed')
    decoded['AiGroups'].pop()
    if 'AiGroups' not in before:del decoded['AiGroups']
    require(decoded==before,'Marker changed existing map data')
    return output

def add_flag(raw):
    root,meta=loads(raw);before=copy.deepcopy(root)
    rows=root['Data']['Bool'];h=COMPLETION_MARKER['hash']
    require(murmur3(FLAG.encode())==h,'Completion flag hash changed')
    require(not any(int(e['Hash'])==h for e in rows),'Completion flag collides with an existing flag')
    candidates=[e for e in rows if int(e['Hash'])==murmur3(b'IsGet.Item_Boomerang')]
    require(len(candidates)==1,'Saved Bool template missing')
    entry=copy.deepcopy(candidates[0])
    require(entry.get('SaveFileIndex')==0 and entry.get('ResetTypeValue')==8,'Saved Bool template semantics changed')
    entry['Hash']=type(entry['Hash'])(h);entry['DefaultValue']=False;rows.append(entry)
    output=dumps(root,**meta);decoded,_=loads(output)
    require(decoded==root,'Marker GameData roundtrip failed')
    decoded['Data']['Bool'].pop()
    require(decoded==before,'Marker changed existing GameData values')
    return output

def upgrade_profile(romfs, profile, output, plan):
    from .pilot import validate_plan
    validate_plan(plan)
    romfs,profile,output=map(Path,(romfs,profile,output))
    require(not output.exists(),'Marker profile already exists')
    old=json.loads((profile/'manifest.json').read_text())
    require(old.get('build')==BUILD and old.get('pilot_plan')==digest(plan),'Pilot profile identity mismatch')
    require('completion_marker' not in old,'Pilot profile already has a completion marker')
    base=profile/'Access/romfs'
    actual={p.relative_to(base).as_posix():sha(p.read_bytes()) for p in base.rglob('*') if p.is_file()}
    require(actual==old['files'],'Pilot profile changed; refusing to merge unverified files')
    reader=Reader(romfs);outputs={};growth={};added={}
    def read(rel):
        p=base/rel
        if not p.is_file():p=romfs/rel
        return reader.decompress(p.read_bytes())
    def packed(rel,data):
        result=reader.zstd.ZstdCompressor(level=10).compress(data)
        require(reader.decompress(result)==data,'Compression roundtrip failed')
        outputs[rel]=result
    template=(romfs/TEMPLATE).read_bytes()
    logic='Logic/'+NAME+'.logic.module.ainb'
    require(not (base/logic).exists() and not (romfs/logic).exists(),'Marker module filename collision')
    outputs[logic]=make_module(template,NAME,FLAG);added[logic]=len(outputs[logic])
    reward=next(x['actor'] for x in ITEMS.values() if x['id']==plan['item'])
    for age in ('Child','Adult'):
        rel='Banc/KokiriForest/KokiriForest_'+age+'_Dynamic.bcett.byml.zs'
        raw=read(rel);changed=map_marker(raw,reward);packed(rel,changed);growth[rel[:-3]]=len(changed)-len(raw)
    def single(pattern):
        names={p.relative_to(romfs).as_posix() for p in romfs.glob(pattern)}|{p.relative_to(base).as_posix() for p in base.glob(pattern)}
        require(len(names)==1,'Expected one resource matching '+pattern)
        return names.pop()
    rel=single('GameData/GameDataList.Product.*.byml.zs');raw=read(rel);changed=add_flag(raw)
    packed(rel,changed);growth[rel[:-3]]=len(changed)-len(raw)
    rel=single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    packed(rel,patch_sizes(read(rel),growth,added))
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    staged=output.with_name(output.name+'.preparing')
    require(not staged.exists(),'Interrupted marker preparation exists; preserve it for review')
    shutil.copytree(profile,staged)
    for rel,data in outputs.items():
        path=staged/'Access/romfs'/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    manifest=dict(old,completion_marker=COMPLETION_MARKER,parent_profile_sha256=sha((profile/'manifest.json').read_bytes()))
    target=staged/'Access/romfs'
    manifest['files']={p.relative_to(target).as_posix():sha(p.read_bytes()) for p in target.rglob('*') if p.is_file()}
    (staged/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    staged.rename(output)
    return output
