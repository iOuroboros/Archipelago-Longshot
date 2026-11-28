"""Experimental Temple of Time adult start, limited to new-game resources.

The startup pouch compiler owns inventory. This stage only changes new-game
loading, native arrival actions and saved story defaults. It never replays AP
items, grants a medallion, edits save files or enables full-world installation.
"""
import copy
import hashlib
import json
import math
from pathlib import Path
import struct
from .access_contract import require

FORMAL = 'Sequence/FormalSequence.root.ainb'
OPENING = 'Sequence/Opening.module.ainb'
FLOW = 'EventFlow/OpeningEvent.bfevfl.zs'
BASE = 'RSDB/GameEventBaseSetting.Product.111.rstbl.byml.zs'
GD = 'GameData/GameDataList.Product.110.byml.zs'
CHILD_MAP = 'Work/Banc/GameBancParam/KokiriForest_Child.game__banc__GameBancParam.gyml'
ADULT_MAP = 'Work/Banc/GameBancParam/Market_Adult.game__banc__GameBancParam.gyml'
FLAGS = {
    'Sequence_IsChildhood': (True, False),
    'Market_Child_Firsttime_GotoAdult': (False, True),
    'HavePlayedEvent.Dm_TimeTemple_0040': (False, True),
    'HavePlayedEvent.NaviHint_Shield_Hylian': (False, True),
    'HavePlayedEvent.Dm_TimeTemple_0065': (False, True),
    'HavePlayedEvent.Dm_TimeTemple_0000': (False, True),
    'HavePlayedEvent.Dm_TimeTemple_0020': (False, True),
    'HrlField_HasEnteredFirstTime_Adult': (False, True),
    'HavePlayedEvent.Dm_Kokiri_0050': (False, True),
}


def patch_defaults(data):
    from bymlw import loads, dumps
    from hashes import murmur3
    root, meta = loads(data)
    before = copy.deepcopy(root)
    touched = []
    for name, (expected, value) in FLAGS.items():
        rows = [r for r in root['Data']['Bool'] if r['Hash'] == murmur3(name.encode())]
        require(len(rows) == 1, 'Missing adult-start field: '+name)
        row = rows[0]
        require(row['ResetTypeValue'] == 8 and row['SaveFileIndex'] == 0 and
                type(row['DefaultValue']) is bool and row['DefaultValue'] in (expected, value),
                'Adult-start field is not a compatible saved boolean: '+name)
        touched.append((row['Hash'], row['DefaultValue']))
        row['DefaultValue'] = value
    result = dumps(root, **meta)
    restored = loads(result)[0]
    require(restored == root, 'Adult-start defaults roundtrip failed')
    for h, value in touched:
        next(r for r in restored['Data']['Bool'] if r['Hash'] == h)['DefaultValue'] = value
    require(restored == before, 'Adult start changed unrelated save state')
    return result


def constant(data, index, node, field, expected, value):
    from ainb import Ainb
    from .ainb_gate import append_string
    n = Ainb(data).node(index)
    matches = [x for x in n['inputs'] if x['name'] == field]
    require(n['name'] == node and len(matches) == 1, 'Adult-start sequence node changed')
    x = matches[0]
    require(x['src'] == (-1, 0) and x['value'] == expected, 'Adult-start constant changed: '+field)
    if x['type'] == 'string':
        data, value = append_string(data, value)
        fmt, values = '<I', (value,)
    elif x['type'] == 'vec3f':
        fmt, values = '<3f', value
    elif x['type'] == 'bool':
        fmt, values = '<I', (int(value),)
    else:
        raise ValueError('Unsupported adult-start constant type')
    out = bytearray(data)
    struct.pack_into(fmt, out, x['entry']+12, *values)
    return bytes(out)


def patch_loading(data):
    from bymlw import loads, dumps
    root, meta = loads(data)
    original = copy.deepcopy(root)
    key = ('Work/Event/EventSetting/EventSettingComponent/GameEventBaseSetting/'
           'Opening_LoadingKokiriForest.game__event__GameEventBaseSetting.gyml')
    rows = [r for r in root if r['__RowId'] == key]
    require(len(rows) == 1 and rows[0].get('MayaLocationParam') == {'BancParamName': CHILD_MAP},
            'Opening loading-map setting changed')
    rows[0]['MayaLocationParam']['BancParamName'] = ADULT_MAP
    result = dumps(root, **meta)
    restored = loads(result)[0]
    require(restored == root, 'Opening loading-map roundtrip failed')
    next(r for r in restored if r['__RowId'] == key)['MayaLocationParam']['BancParamName'] = CHILD_MAP
    require(restored == original, 'Unrelated loading event changed')
    return result


def opening_variant(original, current):
    """Accept only original or the four existing Mido/intro QoL combinations."""
    from qol_patches import apply_spec
    specs = json.loads((Path(__file__).resolve().parents[1]/'qol/qol-event-patches.json').read_text())
    for mido in (False, True):
        for intro in (False, True):
            candidate = original
            for enabled, group in ((mido, 'mido'), (intro, 'intro')):
                if enabled:
                    candidate = apply_spec(candidate, specs[group]['OpeningEvent.bfevfl.zs'])
            if current == candidate:
                return
    raise ValueError('Unrecognized existing opening overlay; preserve and adapt it first')


def compile_adult_start(romfs, reader, outputs, inputs, plan):
    from .adult_start_sources import SOURCES
    from .adult_start_flow import patch_opening
    from .chest_marker import patch_sizes
    from bymlw import loads
    from evfl import Flow
    door = plan['options'].get('door_of_time')
    server_door = plan['slot_data'].get('door_of_time')
    require(type(door) is int and door in (0, 1, 2) and type(server_door) is int and door == server_door,
            'Adult-start Door of Time setting differs from the server')
    root = Path(romfs)
    originals = {}
    paths = {}
    for rel, digest in SOURCES.items():
        path = rel
        if rel.startswith('EventFlow/') and not (root/path).is_file():
            path = 'Event/' + rel
        paths[rel] = path
        raw = reader.decompress((root/path).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == digest, 'Unsupported adult-start resource: '+rel)
        originals[rel] = raw
    for rel in (FORMAL, OPENING, BASE):
        require(rel not in outputs or reader.decompress(outputs[rel]) == originals[rel],
                'Unrecognized existing adult-start overlay: '+rel)
    flow_path = paths[FLOW]
    current_flow = reader.decompress(outputs.get(flow_path, (root/flow_path).read_bytes()))
    opening_variant(originals[FLOW], current_flow)
    map_data = loads(originals['Banc/GameBancParam/Market_Adult.game__banc__GameBancParam.bgyml'])[0]
    require(map_data['IsChildWhenChangeBanc'] is False and map_data['IsChildWhenInitializingScene'] is False,
            'Adult map initialization changed')
    temple = originals['EventFlow/Dm_TimeTemple_0055.bfevfl.zs']
    courtyard = loads(originals['Banc/Market/Market_Adult_Static.bcett.byml.zs'])[0]
    anchor_name = 'Dm_TimeTemple_0065Destination'
    anchors = [a for a in courtyard['Actors'] if a.get('Name') == anchor_name]
    require(len(anchors) == 1 and anchors[0]['Gyaml'] == 'DestinationAnchor' and
            anchors[0]['Hash'] == 17258643134046384342, 'Adult Temple courtyard marker changed')
    anchor = anchors[0]
    exterior = originals['EventFlow/Dm_TimeTemple_0065.bfevfl.zs']
    exit_flow = Flow(exterior)
    require(exit_flow.params(exit_flow.event(2)['params'])['AnchorInstanceName'] == anchor_name,
            'Temple exit no longer sends Link to the courtyard marker')
    coords = anchor['Translate']
    yaw = math.degrees(anchor['Rotate'][1])
    changes = {FORMAL: constant(originals[FORMAL], 0, 'Title.module', 'FirstBancParam', CHILD_MAP, ADULT_MAP),
               BASE: patch_loading(originals[BASE]),
               GD: patch_defaults(reader.decompress(outputs.get(GD, (root/GD).read_bytes())))}
    opening = constant(originals[OPENING], 2, 'ChangeBanc.module', 'IsOverrideTraverseBasePos', 0, True)
    changes[OPENING] = constant(opening, 2, 'ChangeBanc.module', 'OverrideTraversePos', [0.0, 0.0, 0.0], coords)
    changes[flow_path] = patch_opening(current_flow, temple, exterior, coords, yaw, door == 2, originals['EventFlow/AllSage.bfevfl.zs'],
        originals['EventFlow/DoorOfTime.bfevfl.zs'])
    if door == 2:
        from qol_patches import set_input
        key = 'Logic/Market_Common_f252.logic.module.ainb'
        current = outputs.get(key, (root/key).read_bytes())
        changes[key] = set_input(current, 3, 'IsSkipAnim', (5, 1), True)
    from .era_swords import EQUIPMENT, SWAPS, patch as patch_era_swords
    charts = [EQUIPMENT]
    if plan['options'].get('shuffle_master_sword'):
        charts.extend(SWAPS)
    for chart in charts:
        key = paths['EventFlow/'+chart+'.bfevfl.zs']
        current = reader.decompress(outputs.get(key, (root/key).read_bytes()))
        changes[key] = patch_era_swords(current)
    growth = {('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs'):
              len(raw)-len(reader.decompress(outputs.get(rel, (root/rel).read_bytes())))
              for rel, raw in changes.items()}
    tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables) == 1, 'Missing adult-start resource budget')
    rel = tables[0].relative_to(root).as_posix()
    changes[rel] = patch_sizes(reader.decompress(outputs.get(rel, tables[0].read_bytes())), growth, {})
    packed = {k: reader.zstd.ZstdCompressor(level=10).compress(v) if k.endswith('.zs') else v
              for k, v in changes.items()}
    require(all(reader.decompress(packed[k]) == v for k, v in changes.items()), 'Adult-start compression failed')
    outputs.update(packed)
    inputs.update({paths[k]: v for k, v in SOURCES.items()})
    inputs[rel] = hashlib.sha256(reader.decompress(tables[0].read_bytes())).hexdigest()
    return dict(compiled=True, experimental=True, runtime_verified=False, new_save_only=True,
                spawn='Temple of Time exterior courtyard', anchor=anchor_name, files_changed=sorted(changes),
                resource_growth=growth, inventory_source='native_starting only', rewards_granted=[],
                links_pocket='Separate AP location; full-world reporting/delivery remains pending',
                pending=['Native spawn, camera, collision, equipment and age-return gameplay validation',
                         'Full-world save binding and Link\'s Pocket reward transaction'])
