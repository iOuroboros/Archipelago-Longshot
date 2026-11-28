"""Compose eight prepared native rewards and saved chest-open markers with QoL.
No input profile, executable, original asset or existing save is modified.
"""
import copy
import hashlib
import json
from pathlib import Path
import shutil
from .forest_data import BUILD, ITEMS, LOCATIONS, BY_ID, validate_plan, markers, digest
from .pilot_overlay import Reader, loads, dumps, sha, sword_wrapper, EXPECTED
from .chest_marker import TEMPLATE, TEMPLATE_NAME, INSTANCE, make_module, patch_sizes, require
from bymlw import U64
from hashes import murmur3

MAPS = {
    'Banc/KokiriForest/KokiriForest_Child_Dynamic.bcett.byml.zs': ('forest', 'acdfcab984476eed1b6151d345a5af95a0e9883760cd470d06be4954db75c007'),
    'Banc/KokiriForest/KokiriForest_Adult_Dynamic.bcett.byml.zs': ('forest', '3f102692332f9596b9d52d2444a1432f94e542e1ebd00fbdad3271dcb40caf42'),
    'Banc/InsideTheDekuTree/InsideTheDekuTree_Dynamic.bcett.byml.zs': ('deku_dynamic', '237c55c8499fdb695810a8b68b55ae2cdf341c05361bf8f93d76aa770805429b'),
    'Banc/InsideTheDekuTree/InsideTheDekuTree_Static.bcett.byml.zs': ('deku_static', '6f312c0424dfbafb9d072662fe329c9eec0892580a2905b1730f907adc48e809'),
}

def module_name(actor):
    return 'AP_Forest_' + hashlib.sha256(actor.encode()).hexdigest()[:len(TEMPLATE_NAME)-10]

def group_id(actor):
    return int(hashlib.sha256(('ap-forest-group/' + actor).encode()).hexdigest()[:16], 16)

def patch_map(raw, original, group, plan):
    root, meta = loads(raw); pristine, _ = loads(original); before = copy.deepcopy(root)
    placements = {p['location']: p for p in plan['placements']}
    selected = [s for s in LOCATIONS.values() if s['group'] == group]
    groups = root.setdefault('AiGroups', [])
    for spec in selected:
        matching = [a for a in root['Actors'] if str(a.get('Hash')) == spec['actor']]
        originals = [a for a in pristine['Actors'] if str(a.get('Hash')) == spec['actor']]
        require(len(matching) == len(originals) == 1, 'Expected one target chest: ' + spec['actor'])
        target = matching[0]
        require(target == originals[0], 'A custom profile already edits a target chest; reviewed merge required')
        require(target['Gyaml'] in ('Obj_TBox_A_01', 'Obj_TBox_A_02') and
                target['Dynamic'].get('Drop__DropActor') == spec['vanilla'], 'Chest actor/reward differs')
        item = next(s for s in ITEMS.values() if s['id'] == placements[spec['id']]['item'])
        target['Dynamic']['Drop__DropActor'] = item['actor']
        group_hash = group_id(spec['actor'])
        require(all(int(g['Hash']) != group_hash for g in groups), 'Marker group collision')
        groups.append({'Hash': U64(group_hash),
                       'Logic': 'Logic/Module/AP_Forest/' + module_name(spec['actor']) + '.logic.module.ain',
                       'References': [{'Id': INSTANCE, 'Path': INSTANCE, 'Reference': U64(int(spec['actor']))}]})
    output = dumps(root, **meta); decoded, _ = loads(output)
    require(decoded == root, 'Chest map roundtrip failed')
    del decoded['AiGroups'][-len(selected):]
    if 'AiGroups' not in before: del decoded['AiGroups']
    for spec in selected:
        next(a for a in decoded['Actors'] if str(a.get('Hash')) == spec['actor'])['Dynamic']['Drop__DropActor'] = spec['vanilla']
    require(decoded == before, 'Unrelated map values changed')
    return output

def add_markers(raw, plan):
    root, meta = loads(raw); before = copy.deepcopy(root)
    rows = root['Data']['Bool']; hashes = {m['hash'] for m in markers(plan).values()}
    require(not any(int(r['Hash']) in hashes for r in rows), 'Saved marker collision')
    templates = [r for r in rows if int(r['Hash']) == murmur3(b'IsGet.Item_Boomerang')]
    require(len(templates) == 1, 'Saved Boolean template missing')
    template = templates[0]
    require(template.get('SaveFileIndex') == 0 and template.get('ResetTypeValue') == 8, 'Saved Boolean semantics differ')
    for h in sorted(hashes):
        entry = copy.deepcopy(template); entry['Hash'] = type(entry['Hash'])(h); entry['DefaultValue'] = False
        rows.append(entry)
    out = dumps(root, **meta); decoded, _ = loads(out)
    require(decoded == root, 'Saved marker roundtrip failed')
    del decoded['Data']['Bool'][-8:]
    require(decoded == before, 'Existing GameData changed')
    return out

def prepare_overlay(romfs, output, plan, profile=None):
    validate_plan(plan); romfs, output = Path(romfs), Path(output)
    require(not output.exists(), 'Slice folder already exists; verify/reuse it instead')
    base = Path(profile) / 'Access/romfs' if profile else None
    reader = Reader(romfs); outputs, growth, added = {}, {}, {}
    def read(rel):
        path = base / rel if base and (base / rel).is_file() else romfs / rel
        return reader.decompress(path.read_bytes())
    def pack(rel, data):
        result = reader.zstd.ZstdCompressor(level=10).compress(data)
        require(reader.decompress(result) == data, 'Compression verification failed')
        outputs[rel] = result
    marks = markers(plan); template = (romfs / TEMPLATE).read_bytes()
    for spec in LOCATIONS.values():
        rel = 'Logic/' + module_name(spec['actor']) + '.logic.module.ainb'
        require(not (romfs / rel).exists() and not (base and (base / rel).exists()), 'Module filename collision')
        outputs[rel] = make_module(template, module_name(spec['actor']), marks[spec['id']]['name'])
        added[rel] = len(outputs[rel])
    for rel, (group, expected) in MAPS.items():
        original = reader.decompress((romfs / rel).read_bytes())
        require(sha(original) == expected, 'Unsupported original map: ' + rel)
        raw = read(rel); changed = patch_map(raw, original, group, plan)
        pack(rel, changed); growth[rel[:-3]] = len(changed) - len(raw)
    def single(pattern):
        names = {p.relative_to(romfs).as_posix() for p in romfs.glob(pattern)}
        if base: names |= {p.relative_to(base).as_posix() for p in base.glob(pattern)}
        require(len(names) == 1, 'Expected exactly one ' + pattern)
        return names.pop()
    event = single('**/Get_StoneOfForest.bfevfl.zs')
    original = reader.decompress((romfs / event).read_bytes()); raw = read(event)
    require(sha(original) == EXPECTED['Get_StoneOfForest.bfevfl.zs'], 'Sword wrapper build differs')
    require(raw == original, 'Custom sword wrapper edits need reviewed composition')
    pack(event, sword_wrapper(raw))
    rel = single('GameData/GameDataList.Product.*.byml.zs'); raw = read(rel); changed = add_markers(raw, plan)
    pack(rel, changed); growth[rel[:-3]] = len(changed) - len(raw)
    rel = single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    pack(rel, patch_sizes(read(rel), growth, added))
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    staged = output.with_name(output.name + '.preparing')
    require(not staged.exists(), 'Interrupted preparation exists; preserve it for review')
    target = staged / 'Profile/Access/romfs'
    if base: shutil.copytree(base, target)
    else: target.mkdir(parents=True)
    for rel, data in outputs.items():
        path = target / rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
    manifest = {'schema': 1, 'build': BUILD, 'forest_plan': digest(plan),
                'markers': {str(k): v for k, v in marks.items()},
                'files': {p.relative_to(target).as_posix(): sha(p.read_bytes()) for p in target.rglob('*') if p.is_file()}}
    (staged / 'Profile/manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    (staged / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    (staged / 'user').mkdir()
    (staged / 'user/mods.json').write_text(json.dumps({'mods': [{'id': 'local/Access', 'enabled': True}], 'cheats': {}}) + '\n')
    staged.rename(output)
    return output
