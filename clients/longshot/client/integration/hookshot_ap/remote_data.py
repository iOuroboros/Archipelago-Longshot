"""Strict two-slot remote pilot contract; deliberately not a full randomizer world."""
import hashlib
import json
from .pilot import BUILD, CHEST_ID, CHEST_NAME, CHEST_HASH, COMPLETION_MARKER

GAME = 'Longshot (Remote Pilot)'
RUPEES = 2100000078
SWORD = 2100000027
SEND_RUPEES = 190104070292810
SEND_SWORD = 190104070292811
ITEMS = {RUPEES: ('Rupees (20)', 1), SWORD: ('Kokiri Sword', 2)}
LOCATIONS = {'Sender - Rupees Test': SEND_RUPEES, 'Sender - Sword Test': SEND_SWORD, CHEST_NAME: CHEST_ID}

def contract():
    return {'schema':1, 'build':BUILD, 'scope':'two_slot_remote_pilot', 'receipt_protocol':1,
            'sender':1, 'receiver':2, 'native_local_chest':CHEST_ID, 'death_link':False, 'victory':False}

def plan_for(seed):
    return {'schema':1, 'game':GAME, 'build':BUILD, 'seed':seed, 'slot':2,
            'slot_name':'LinkReceiver', 'sender_name':'TestSender', 'location':CHEST_ID,
            'item':RUPEES, 'recipient':2, 'contract':contract(),
            'remote_items':[{'item':RUPEES,'location':SEND_RUPEES,'player':1,'flags':0},
                            {'item':SWORD,'location':SEND_SWORD,'player':1,'flags':1}]}

def validate_plan(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get('seed'), str) or not 1 <= len(plan['seed']) <= 128:
        raise ValueError('Invalid remote plan')
    expected=plan_for(plan['seed'])
    # JSON equality alone accepts bool identifiers as integers.
    if json.dumps(plan,sort_keys=True) != json.dumps(expected,sort_keys=True) or not plan['seed'].isprintable():
        raise ValueError('Unsupported remote plan; use the supplied two-slot test seed')
    return plan

def fingerprint(plan):
    validate_plan(plan)
    return hashlib.sha256(json.dumps(plan,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def marker_names(plan):
    prefix='LongshotAP_Remote_'+fingerprint(plan)[:32]+'_'
    return [prefix+'Bound']+[prefix+str(i)+'_'+suffix for i in range(2) for suffix in ('Intent','Receipt','Sword')]

def marker_hashes(plan):
    # Same supplied game-data tooling as the working chest marker.
    from .pilot_overlay import SUPPORT
    from hashes import murmur3
    hashes=[murmur3(n.encode()) for n in marker_names(plan)]
    if len(set(hashes))!=7 or 0 in hashes:raise ValueError('Remote marker collision')
    return hashes
