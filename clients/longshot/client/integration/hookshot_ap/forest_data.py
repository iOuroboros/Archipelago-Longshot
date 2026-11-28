"""Eight-chest local slice. Actor IDs come from the existing Check Finder.

Vanilla shield purchase and dungeon equipment remain available. No grass, pots,
remote placements, or Ganon completion are implied by this contract.
"""
import json
from collections import Counter
from .core import BUILD, stable_id
from .registry import digest

GAME = 'Longshot (Forest and Deku Slice)'
ITEMS = {
    'Kokiri Sword': {'id': 2100000027, 'actor': 'Item_Sword_Kokiri', 'progression': True},
    'Rupees (5)': {'id': 2100000077, 'actor': 'Obj_Rupee_Blue', 'progression': False},
    'Rupees (20)': {'id': 2100000078, 'actor': 'Obj_Rupee_Red', 'progression': False},
}
POOL = ['Kokiri Sword'] + ['Rupees (5)'] * 3 + ['Rupees (20)'] * 4
# Mido letter labels deliberately avoid inventing a SoH orientation mapping.
ROWS = [
    ('KF Kokiri Sword Chest', '16757992849254467386', 'forest', 'Item_Sword_Kokiri'),
    ('KF Mido Chest A', '10831981390482426294', 'forest', 'TBox_Rupee_Green'),
    ('KF Mido Chest B', '4555665598794293658', 'forest', 'TBox_Rupee_Blue'),
    ('KF Mido Chest C', '9725242744547055868', 'forest', 'TBox_Rupee_Blue'),
    ('KF Mido Chest D', '12786193094758345086', 'forest', 'TBox_Rupee_Blue'),
    ('Deku Tree Slingshot Room Side Chest', '13027331340815880287', 'deku_static', 'TBox_DekuNutBundle'),
    ('Deku Tree Compass Room Side Chest', '11368028582977069031', 'deku_dynamic', 'TBox_DekuNutBundle'),
    ('Deku Tree Basement Chest', '12889104996486369065', 'deku_dynamic', 'Item_DekuStickBundle_Small'),
]
LOCATIONS = {name: {'id': stable_id('chest:' + actor), 'actor': actor, 'group': group, 'vanilla': vanilla}
             for name, actor, group, vanilla in ROWS}
BY_ID = {s['id']: dict(s, name=n) for n, s in LOCATIONS.items()}


def contract():
    return {'schema': 1, 'build': BUILD, 'scope': 'eight_local_chests', 'starting_age': 'child',
            'vanilla_shield_shop': True, 'vanilla_dungeon_equipment': True,
            'remote_placements': False, 'victory_reporting': False}


def validate_plan(plan):
    fields = {'schema', 'game', 'build', 'seed', 'slot', 'slot_name', 'contract', 'placements'}
    if not isinstance(plan, dict) or set(plan) != fields:
        raise ValueError('Invalid forest slice plan fields')
    if type(plan['schema']) is not int or plan['schema'] != 1 or type(plan['slot']) is not int or plan['slot'] != 1:
        raise ValueError('This slice supports a single local slot')
    if plan['game'] != GAME or plan['build'] != BUILD or json.dumps(plan['contract'], sort_keys=True) != json.dumps(contract(), sort_keys=True):
        raise ValueError('Unsupported forest slice contract')
    for key in ('seed', 'slot_name'):
        if not isinstance(plan[key], str) or not 1 <= len(plan[key]) <= 128 or not plan[key].isprintable():
            raise ValueError('Invalid ' + key)
    placements = plan['placements']
    if not isinstance(placements, list) or len(placements) != len(LOCATIONS):
        raise ValueError('Expected eight placements')
    seen, names = set(), []
    for row in placements:
        if not isinstance(row, dict) or set(row) != {'location', 'item', 'player'} or any(type(v) is not int for v in row.values()):
            raise ValueError('Invalid placement')
        if row['location'] not in BY_ID or row['location'] in seen or row['player'] != 1:
            raise ValueError('Duplicate/unknown location or remote placement')
        name = next((n for n, s in ITEMS.items() if s['id'] == row['item']), None)
        if name is None: raise ValueError('Unsupported item')
        if name == 'Kokiri Sword' and BY_ID[row['location']]['group'] != 'forest':
            raise ValueError('Sword cannot be placed behind dungeon access')
        seen.add(row['location']); names.append(name)
    if Counter(names) != Counter(POOL): raise ValueError('Item pool differs from the supported slice')
    if placements != sorted(placements, key=lambda r: r['location']): raise ValueError('Placements must be canonical')
    return plan


def markers(plan):
    validate_plan(plan)
    from .pilot_overlay import SUPPORT  # installs the existing support import path
    from hashes import murmur3
    prefix = 'LongshotAP_Forest_' + digest(plan)[:24] + '_'
    result = {s['id']: {'name': prefix + s['actor'], 'hash': murmur3((prefix + s['actor']).encode())}
              for s in LOCATIONS.values()}
    if len({s['hash'] for s in result.values()}) != 8 or any(s['hash'] == 0 for s in result.values()):
        raise ValueError('Marker collision')
    return result
