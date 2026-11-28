"""Bypass only the forced Navi explanation on the first Deku Tree arrival.

The dungeon arrival movie, camera reset and MeetBoss quest step still run.
Compose a separate immutable profile; never edit a save or an input profile.
"""
import json
from pathlib import Path
import shutil
import struct
from .pilot_overlay import Reader, Flow, sha

EVENT = 'Dm_SY_BancChangeArrive.bfevfl.zs'
ORIGINAL = 'ee26327d6137b1ca4a1ebb6c0bca4949a8169df10a48e444bd058939cb0c311d'
PROFILE = 'Profile-NaviSkip-v1'
SELECTOR = 'navi-profile.json'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def skip_tutorial(raw, original):
    require(sha(original) == ORIGINAL, 'Unsupported original Deku arrival event')
    require(len(raw) == len(original), 'Custom arrival event layout needs review')
    pristine, flow = Flow(original), Flow(raw)
    require(flow.name == pristine.name and flow.entry_points() == pristine.entry_points(),
            'Custom arrival entry points need review')
    # These exact steps retain participation, the arrival movie, reset and quest.
    for index in (8, 7, 200, 120, 6):
        expected, actual = pristine.event(index), flow.event(index)
        if index == 7:
            require(actual['next'] in (200, 120), 'Deku arrival continuation was customized')
            actual = dict(actual, next=expected['next'])
        require(actual == expected, 'Deku arrival event was customized: ' + str(index))
        require(flow.params(actual.get('params', 0)) == pristine.params(expected.get('params', 0)),
                'Deku arrival parameters were customized: ' + str(index))
        if actual['type'] == 'action':
            require(flow.actors()[actual['actor']] == pristine.actors()[expected['actor']],
                    'Deku arrival actor was customized')
    # 7: arrival movie -> 200: Navi explanation -> 120: camera reset -> 6: quest.
    # Change only the incoming edge, leaving the tutorial available to other code.
    output = bytearray(raw)
    struct.pack_into('<H', output, flow.event(7)['next_field'], 120)
    return bytes(output)


def contained(folder, path):
    require(path.resolve() == path.absolute() and path.resolve().is_relative_to(folder.resolve()),
            'Redirected Navi profile path refused')
    return path


def selected_profile(folder, verify_profile):
    """Validate the original profile plus the optional additive profile selector."""
    folder = Path(folder)
    parent = verify_profile(contained(folder, folder / 'Profile'))
    selector = contained(folder, folder / SELECTOR)
    if not selector.exists():
        return parent
    selection = json.loads(selector.read_text(encoding='utf-8'))
    require(selection.get('schema') == 1 and selection.get('profile') == PROFILE,
            'Unsupported Navi profile selection')
    require(selection.get('parent') == sha((parent / 'manifest.json').read_bytes()),
            'Original forest profile changed; recheck Navi skip before using it')
    candidate = verify_profile(contained(folder, folder / PROFILE))
    require(selection.get('manifest') == sha((candidate / 'manifest.json').read_bytes()),
            'Navi profile manifest changed')
    base = json.loads((parent / 'manifest.json').read_text(encoding='utf-8'))
    upgraded = json.loads((candidate / 'manifest.json').read_text(encoding='utf-8'))
    info = upgraded.pop('navi_skip', {})
    rel = info.get('event', '')
    require(info.get('schema') == 1 and info.get('parent') == selection['parent']
            and rel in ('EventFlow/' + EVENT, 'Event/EventFlow/' + EVENT),
            'Unsupported Navi skip metadata')
    require(rel in upgraded['files'], 'Navi skip event missing')
    if rel in base['files']:
        upgraded['files'][rel] = base['files'][rel]
    else:
        del upgraded['files'][rel]
    require(upgraded == base, 'Navi profile changed unrelated forest data')
    return candidate


def enable(folder, romfs, verify_profile):
    folder, romfs = Path(folder), Path(romfs)
    parent = verify_profile(contained(folder, folder / 'Profile'))
    selected = selected_profile(folder, verify_profile)
    if selected != parent:
        return selected
    found = [p for p in (romfs / 'EventFlow' / EVENT, romfs / 'Event/EventFlow' / EVENT) if p.is_file()]
    require(len(found) == 1, 'Expected one original Deku arrival event')
    reader = Reader(romfs)
    rel = found[0].relative_to(romfs).as_posix()
    original = reader.decompress(found[0].read_bytes())
    base_event = parent / 'Access/romfs' / rel
    raw = reader.decompress(base_event.read_bytes()) if base_event.exists() else original
    changed = skip_tutorial(raw, original)
    packed = reader.zstd.ZstdCompressor(level=10).compress(changed)
    require(reader.decompress(packed) == changed, 'Navi skip compression verification failed')
    # No decompressed growth: the existing resource-size entry remains valid.
    base = json.loads((parent / 'manifest.json').read_text(encoding='utf-8'))
    parent_hash = sha((parent / 'manifest.json').read_bytes())
    base['files'][rel] = sha(packed)
    base['navi_skip'] = {'schema': 1, 'parent': parent_hash, 'event': rel}
    candidate = contained(folder, folder / PROFILE)
    manifest_bytes = (json.dumps(base, indent=2) + '\n').encode('utf-8')
    if candidate.exists():
        verify_profile(candidate)
        require((candidate / 'manifest.json').read_bytes() == manifest_bytes,
                'Existing Navi profile differs; nothing overwritten')
    else:
        staged = contained(folder, folder / (PROFILE + '.preparing'))
        require(not staged.exists(), 'Interrupted Navi preparation exists; preserve it for review')
        shutil.copytree(parent, staged)
        target = staged / 'Access/romfs' / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(packed)
        (staged / 'manifest.json').write_bytes(manifest_bytes)
        verify_profile(staged)
        staged.rename(candidate)
    selection = {'schema': 1, 'profile': PROFILE, 'parent': parent_hash,
                 'manifest': sha(manifest_bytes)}
    temporary = contained(folder, folder / (SELECTOR + '.preparing'))
    require(not temporary.exists(), 'Interrupted Navi selection exists; preserve it for review')
    temporary.write_text(json.dumps(selection, indent=2) + '\n', encoding='utf-8')
    temporary.replace(folder / SELECTOR)
    return selected_profile(folder, verify_profile)


def disable(folder, verify_profile):
    folder = Path(folder)
    # Recovery must work even if the optional profile/selector is damaged.
    verify_profile(contained(folder, folder / 'Profile'))
    selector = contained(folder, folder / SELECTOR)
    if selector.exists():
        selector.unlink()
