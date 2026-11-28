"""Bounded child Forest/Deku equipment shuffle; native local rewards only.

Keep the passed eight-chest contract immutable. This separately named world adds
the Slingshot, map, compass and Gohma heart pickup, with explicit placement rules.
"""
import copy
import json
from collections import Counter
from . import forest_data as old
from .core import BUILD, stable_id
from .registry import digest

GAME = 'Longshot (Deku Equipment)'
ITEMS = copy.deepcopy(old.ITEMS)
ITEMS.update({
    'Slingshot': {'id': 2100000201, 'actor': 'Item_Range_SlingShot', 'progression': True},
    'Map (Deku Tree)': {'id': 2100000202, 'actor': 'Item_Dungeon_Map', 'progression': False},
    'Compass (Deku Tree)': {'id': 2100000203, 'actor': 'Item_Dungeon_Compass', 'progression': False},
    'Heart Container': {'id': 2100000204, 'actor': 'Obj_Heart_Container', 'progression': False},
    'Gold Skulltula Token': {'id': 2100000205, 'actor': 'Obj_Token_Gold', 'progression': False},
})
POOL = old.POOL + ['Slingshot', 'Map (Deku Tree)', 'Compass (Deku Tree)', 'Heart Container'] + ['Rupees (5)']*2 + ['Rupees (20)']*2
LOCATIONS = copy.deepcopy(old.LOCATIONS)
for row in LOCATIONS.values(): row['category'] = 'chest'
for name, actor, vanilla, event in (
    ('Deku Tree Slingshot Chest', '821372075822700622', 'Item_Range_SlingShot', 'InsideTheDekuTree_GetSlingShot'),
    ('Deku Tree Map Chest', '8579518566955184384', 'Item_Dungeon_Map', 'InsideTheDekuTree_GetMap'),
    ('Deku Tree Compass Chest', '9284193025315608699', 'Item_Dungeon_Compass', 'InsideTheDekuTree_GetCompass'),
):
    LOCATIONS[name] = dict(id=stable_id('chest:' + actor), actor=actor, group='deku_static',
                           vanilla=vanilla, category='chest', event=event)
HEART = 'Deku Tree Queen Gohma Heart'
HEART_FLAG = 'InsideTheDekuTree_Heart_Container_Obtained'
LOCATIONS[HEART] = dict(id=stable_id('boss_heart:17948245526767051747'), actor='17948245526767051747',
                       group='deku_static', vanilla='Obj_Heart_Container', category='boss_heart')
for name,actor,vanilla in (
    ('KF Pot A','2108281022000564101','Obj_Rupee_Green'),
    ('KF Pot B','14828228683041039284','Obj_Rupee_Green'),
    ('KF Pot C','15406610986108637956','Obj_Rupee_Green'),
    ('KF Pot D','5133775918408786238','Obj_Rupee_Blue'),
):
    LOCATIONS[name]=dict(id=stable_id('pot:'+actor),actor=actor,group='forest_child',vanilla=vanilla,category='pot')
for name,actor in (
    ('Deku Tree GS Compass Room','13609975487234437568'),
    ('Deku Tree GS Basement Gate','18075358844331090388'),
    ('Deku Tree GS Basement Vines','16101480770659370603'),
):
    LOCATIONS[name]=dict(id=stable_id('gold_skulltula:'+actor),actor=actor,group='deku_static',vanilla='Obj_Token_Gold',category='gold_skulltula')
BY_ID = {s['id']: dict(s, name=n) for n, s in LOCATIONS.items()}


def contract():
    return dict(schema=1, build=BUILD, scope='deku_equipment_19', starting_age='child',
                vanilla_shield_shop=True, dungeon_items='own_dungeon',
                native_local_rewards=True, remote_placements=False, victory_reporting=False,
                vanilla_boss_stones=True, navi_entry_skip=True, pot_rewards='rupees_once',
                gold_skulltulas='three_checks_vanilla_tokens')


def allowed(location, item):
    spec = LOCATIONS[location]
    if spec['category'] == 'gold_skulltula': return item == 'Gold Skulltula Token'
    if item == 'Gold Skulltula Token': return False
    if spec['category'] in ('boss_heart','pot'):
        # First free-pickup replacement uses known simple rupees. Equipment and
        # the relocated container go through the native chest item-grant path.
        return item in ('Rupees (5)', 'Rupees (20)')
    if item == 'Kokiri Sword': return spec['group'] == 'forest'
    if item in ('Map (Deku Tree)', 'Compass (Deku Tree)'): return spec['group'] != 'forest'
    return item in ITEMS


def requirements(location):
    spec = LOCATIONS[location]
    if spec['category'] == 'boss_heart' or location == 'Deku Tree GS Basement Vines': return {'Kokiri Sword', 'Slingshot'}
    if not spec['group'].startswith('forest'): return {'Kokiri Sword'}
    return set()


def spheres(plan):
    pending = {BY_ID[r['location']]['name']: next(n for n, s in ITEMS.items() if s['id'] == r['item'])
               for r in plan['placements']}
    obtained, result = set(), []
    while pending:
        reachable = sorted(n for n in pending if requirements(n) <= obtained)
        if not reachable: raise ValueError('Unreachable progression cycle in Deku plan')
        obtained.update(pending.pop(n) for n in reachable)
        result.append(reachable)
    return result


def validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) != {'schema','game','build','seed','slot','slot_name','contract','placements'}:
        raise ValueError('Invalid Deku equipment plan fields')
    if type(plan['schema']) is not int or plan['schema'] != 1 or type(plan['slot']) is not int or plan['slot'] != 1:
        raise ValueError('Deku equipment currently supports one local slot')
    if plan['game'] != GAME or plan['build'] != BUILD or json.dumps(plan['contract'], sort_keys=True) != json.dumps(contract(), sort_keys=True):
        raise ValueError('Unsupported Deku equipment contract')
    for key in ('seed','slot_name'):
        if not isinstance(plan[key],str) or not 1 <= len(plan[key]) <= 128 or not plan[key].isprintable():
            raise ValueError('Invalid ' + key)
    if not isinstance(plan['placements'],list) or len(plan['placements']) != len(LOCATIONS):
        raise ValueError('Expected nineteen placements')
    seen, pool = set(), []
    for row in plan['placements']:
        if not isinstance(row,dict) or set(row) != {'location','item','player'} or any(type(v) is not int for v in row.values()):
            raise ValueError('Invalid placement fields')
        if row['location'] not in BY_ID or row['location'] in seen or row['player'] != 1:
            raise ValueError('Unknown/duplicate location or unsupported remote placement')
        item = next((n for n,s in ITEMS.items() if s['id'] == row['item']), None)
        if item is None or not allowed(BY_ID[row['location']]['name'], item):
            raise ValueError('Item violates dungeon/access/native reward restrictions')
        seen.add(row['location']); pool.append(item)
    if Counter(pool) != Counter(POOL + ['Gold Skulltula Token']*3): raise ValueError('Deku item pool differs')
    if plan['placements'] != sorted(plan['placements'], key=lambda r:r['location']):
        raise ValueError('Placements must be canonical')
    spheres(plan)
    return plan


def markers(plan):
    validate_plan(plan)
    from .pilot_overlay import SUPPORT
    from hashes import murmur3
    prefix = 'LongshotAP_Deku_' + digest(plan)[:24] + '_'
    result = {}
    for spec in LOCATIONS.values():
        if spec['category'] == 'gold_skulltula':
            result[spec['id']] = {'name':'native_gold:'+spec['actor'],'hash':int(spec['actor']),'native64':True}
            continue
        name = HEART_FLAG if spec['category'] == 'boss_heart' else prefix + spec['actor']
        result[spec['id']] = {'name': name, 'hash': murmur3(name.encode())}
    if len({m['hash'] for m in result.values()}) != len(LOCATIONS) or any(m['hash'] == 0 for m in result.values()):
        raise ValueError('Deku marker collision')
    return result
