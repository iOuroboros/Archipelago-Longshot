"""Prepare nineteen native local checks in a separate, seed-specific profile."""
import copy
import json
from pathlib import Path
import shutil
from . import deku_data as d
from .forest_overlay import MAPS, module_name, group_id
from .pilot_overlay import Reader, loads, dumps, sha, sword_wrapper, EXPECTED
from .chest_marker import TEMPLATE, INSTANCE, make_module, patch_sizes, require
from .deku_tutorial import skip_tutorial, EVENT as NAVI_EVENT
from .pot_marker import make_pot_module
from bymlw import U64
from ainb import Ainb
from hashes import murmur3

HEART_LOGIC = 'Logic/InsideTheDekuTree_Level_Room_L_Common_865f.logic.module.ainb'
HEART_LOGIC_SHA = 'fd12b1da2689f12fe285cd78b5c2850ffb7ed7a1b8704addefd28eae95800db0'


def patch_map(raw, original, group, plan, child=False):
    root, meta = loads(raw); pristine, _ = loads(original); before = copy.deepcopy(root)
    by_location = {row['location']: row for row in plan['placements']}
    selected = [s for s in d.LOCATIONS.values() if s['group'] == group or child and s['group']=='forest_child']
    groups = root.setdefault('AiGroups', []); appended = 0
    for spec in selected:
        targets = [a for a in root['Actors'] if str(a.get('Hash')) == spec['actor']]
        originals = [a for a in pristine['Actors'] if str(a.get('Hash')) == spec['actor']]
        require(len(targets) == len(originals) == 1, 'Expected one target: ' + spec['actor'])
        target = targets[0]
        require(target == originals[0], 'Custom target actor needs reviewed merge: ' + spec['actor'])
        if spec['category'] == 'gold_skulltula':
            require(target['Gyaml']=='Enemy_Skulltula_Gold', 'Golden Skulltula actor changed')
            continue  # Native token reward and collection flag are retained.
        item = next(s for s in d.ITEMS.values() if s['id'] == by_location[spec['id']]['item'])
        if spec['category'] == 'boss_heart':
            require(target['Gyaml'] == 'Obj_Heart_Container' and target['Dynamic'] == {'DefaultDungeonRoomIndex':10},
                    'Gohma heart actor changed')
            # Its existing generic actor controller creates it only after Gohma
            # dies and records collection using the same persistent named Bool.
            target['Gyaml'] = item['actor']
            continue
        allowed_actor = ('Obj_Pot_A_01',) if spec['category']=='pot' else ('Obj_TBox_A_01','Obj_TBox_A_02')
        require(target['Gyaml'] in allowed_actor and
                target['Dynamic'].get('Drop__DropActor') == spec['vanilla'], 'Chest type/drop changed')
        target['Dynamic']['Drop__DropActor'] = item['actor']
        if spec['category']=='pot':
            require('Presence' not in target, 'Pot already has a presence condition')
            target['Presence']={'FlagName':d.markers(plan)[spec['id']]['name'],'IsCheckLazy':False,'IsNegation':True}
        if 'event' in spec:
            require(target['Dynamic'].get('GetEventName') == spec['event'], 'Equipment chest event changed')
            # Use the standard chest path (as the side chests do), with the actual
            # generated content. Do not invoke a named vanilla-equipment wrapper.
            del target['Dynamic']['GetEventName']
        group_hash = group_id(spec['actor'])
        require(all(int(g['Hash']) != group_hash for g in groups), 'Marker group collision')
        groups.append({'Hash': U64(group_hash),
                       'Logic':'Logic/Module/AP_Forest/' + module_name(spec['actor']) + '.logic.module.ain',
                       'References':[{'Id':INSTANCE,'Path':INSTANCE,'Reference':U64(int(spec['actor']))}]})
        appended += 1
    output = dumps(root, **meta); decoded, _ = loads(output)
    require(decoded == root, 'Deku map roundtrip failed')
    if appended: del decoded['AiGroups'][-appended:]
    if 'AiGroups' not in before: del decoded['AiGroups']
    for spec in selected:
        index = next(i for i,a in enumerate(decoded['Actors']) if str(a.get('Hash')) == spec['actor'])
        decoded['Actors'][index] = next(a for a in before['Actors'] if str(a.get('Hash')) == spec['actor'])
    require(decoded == before, 'Unrelated dungeon map data changed')
    return output


def add_markers(raw, plan):
    root, meta = loads(raw); before = copy.deepcopy(root); rows = root['Data']['Bool']
    marks = d.markers(plan); heart = marks[d.LOCATIONS[d.HEART]['id']]['hash']
    heart_rows = [r for r in rows if int(r['Hash']) == heart]
    require(len(heart_rows) == 1 and heart_rows[0].get('SaveFileIndex') == 0 and
            heart_rows[0].get('ResetTypeValue') == 8 and heart_rows[0].get('DefaultValue') is False,
            'Boss heart collection flag is not a persistent initially-false Bool')
    for mark in marks.values():
        if mark.get('native64'):
            entries=[r for r in root['Data']['Bool64bitKey'] if int(r['Hash'])==mark['hash']]
            require(len(entries)==1 and entries[0].get('SaveFileIndex')==0 and entries[0].get('ResetTypeValue')==24,
                    'Golden Skulltula collection flag changed')
    hashes = {m['hash'] for m in marks.values() if not m.get('native64')} - {heart}
    require(not any(int(r['Hash']) in hashes for r in rows), 'Saved chest marker collision')
    templates = [r for r in rows if int(r['Hash']) == murmur3(b'IsGet.Item_Boomerang')]
    require(len(templates) == 1 and templates[0]['SaveFileIndex'] == 0 and templates[0]['ResetTypeValue'] == 8,
            'Saved marker template changed')
    for h in sorted(hashes):
        entry = copy.deepcopy(templates[0]); entry['Hash'] = type(entry['Hash'])(h); entry['DefaultValue'] = False
        rows.append(entry)
    result = dumps(root, **meta); decoded, _ = loads(result)
    require(decoded == root, 'Marker GameData roundtrip failed')
    del decoded['Data']['Bool'][-len(hashes):]
    require(decoded == before, 'Existing saved data changed')
    return result


def verify_heart_logic(raw):
    require(sha(raw) == HEART_LOGIC_SHA, 'Boss heart controller differs; review required')
    logic = Ainb(raw)
    require(logic.node(0)['name'] == 'ActorLogicSimpleActor' and
            logic.node(0)['inputs'][0]['src'] == (14,0) and
            logic.node(0)['inputs'][1]['src'] == (1,0), 'Boss pickup creation/deletion wiring differs')
    require(logic.node(1)['inputs'][1]['value'] == d.HEART_FLAG and
            logic.node(4)['inputs'][2]['value'] == d.HEART_FLAG and
            logic.node(14)['inputs'][1]['value'] == 'Gohma_DefeatBoss', 'Boss pickup flag wiring differs')


def prepare_overlay(romfs, output, plan, profile=None):
    d.validate_plan(plan); romfs, output = Path(romfs), Path(output)
    require(not output.exists(), 'Deku seed folder exists; verify/reuse it')
    base = Path(profile) / 'Access/romfs' if profile else None
    reader = Reader(romfs); outputs, growth, added = {}, {}, {}
    def read(rel):
        path = base / rel if base and (base / rel).is_file() else romfs / rel
        return reader.decompress(path.read_bytes())
    def pack(rel, raw):
        result = reader.zstd.ZstdCompressor(level=10).compress(raw)
        require(reader.decompress(result) == raw, 'Compression roundtrip failed')
        outputs[rel] = result
    def single(pattern):
        names = {p.relative_to(romfs).as_posix() for p in romfs.glob(pattern)}
        if base: names |= {p.relative_to(base).as_posix() for p in base.glob(pattern)}
        require(len(names) == 1, 'Expected exactly one ' + pattern)
        return names.pop()
    simple_template=read(HEART_LOGIC); verify_heart_logic(simple_template)
    marks = d.markers(plan); template = (romfs / TEMPLATE).read_bytes()
    for spec in d.LOCATIONS.values():
        if spec['category'] not in ('chest','pot'): continue
        rel = 'Logic/' + module_name(spec['actor']) + '.logic.module.ainb'
        require(not (romfs / rel).exists() and not (base and (base / rel).exists()), 'Marker module collision')
        outputs[rel] = (make_pot_module(template,simple_template,module_name(spec['actor']),marks[spec['id']]['name'])
                        if spec['category']=='pot' else make_module(template,module_name(spec['actor']),marks[spec['id']]['name']))
        added[rel] = len(outputs[rel])
    for rel, (group, expected) in MAPS.items():
        original = reader.decompress((romfs / rel).read_bytes())
        require(sha(original) == expected, 'Unsupported original map: ' + rel)
        raw = read(rel); changed = patch_map(raw, original, group, plan, child='KokiriForest_Child_' in rel)
        pack(rel, changed); growth[rel[:-3]] = len(changed) - len(raw)
    rel = single('**/Get_StoneOfForest.bfevfl.zs')
    original = reader.decompress((romfs / rel).read_bytes())
    require(sha(original) == EXPECTED['Get_StoneOfForest.bfevfl.zs'] and read(rel) == original,
            'Sword wrapper changed; reviewed merge required')
    pack(rel, sword_wrapper(original))
    rel = single('**/' + NAVI_EVENT)
    pack(rel, skip_tutorial(read(rel), reader.decompress((romfs / rel).read_bytes())))
    rel = single('GameData/GameDataList.Product.*.byml.zs')
    raw = read(rel); changed = add_markers(raw, plan); pack(rel, changed); growth[rel[:-3]] = len(changed)-len(raw)
    rel = single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    pack(rel, patch_sizes(read(rel), growth, added))
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    staged = output.with_name(output.name + '.preparing')
    require(not staged.exists(), 'Interrupted Deku preparation exists; preserve it for review')
    target = staged / 'Profile/Access/romfs'
    if base: shutil.copytree(base, target)
    else: target.mkdir(parents=True)
    for rel, data in outputs.items():
        path = target / rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
    manifest = dict(schema=1, build=d.BUILD, deku_plan=d.digest(plan),
                    markers={str(k):v for k,v in marks.items()},
                    files={p.relative_to(target).as_posix():sha(p.read_bytes()) for p in target.rglob('*') if p.is_file()})
    (staged / 'Profile/manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    (staged / 'plan.json').write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    (staged / 'user').mkdir()
    (staged / 'user/mods.json').write_text(json.dumps({'mods':[{'id':'local/Access','enabled':True}],'cheats':{}})+'\n')
    staged.rename(output)
    return output
