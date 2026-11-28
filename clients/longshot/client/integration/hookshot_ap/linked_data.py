"""Combined native collection/remote contract with SoH-derived registry IDs.

Two remote items per slot use the existing native protocol unchanged. This is
not a full-world installer; full plans use the separate capability report.
"""
import copy,json
from collections import Counter
from . import collection_data as old
from .core import BUILD
from .access_contract import require
from .registry import digest
from .reward_contract import reward_contract,validate_rewards
GAME='Longshot (Linked Collections)'
ITEMS={
 'Kokiri Sword':dict(id=2110000001,progression=True,classification=3),
 'Red Rupee':dict(id=2110000137,progression=False,classification=0),
 'Progressive Bomb Bag':dict(id=2110000041,progression=True,classification=3),
 'Deku Nuts (5)':dict(id=2110000154,progression=False,classification=0),
}
LOCATIONS=copy.deepcopy(old.LOCATIONS)
# Only exact known name associations use the SoH registry. The remake's outdoor
# pots retain their native IDs; they are not aliases for SoH's indoor pot checks.
SOH_LOCATIONS={'KF Kokiri Sword Chest':2120000028,'KF Shop Item 1':2120000624,'KF Shop Item 2':2120000625,
 'Deku Tree GS Compass Room':2120000536,'Deku Tree GS Basement Vines':2120000537,'Deku Tree GS Basement Gate':2120000538}
for n,v in SOH_LOCATIONS.items():LOCATIONS[n]['id']=v
BY_ID={s['id']:dict(s,name=n) for n,s in LOCATIONS.items()}
POOL=old.POOL
REMOTE_LOCATIONS={'KF Pot A':'Kokiri Sword','KF Pot B':'Red Rupee'}
REMOTE_CATALOG={ITEMS['Red Rupee']['id']:('Red Rupee',1),ITEMS['Kokiri Sword']['id']:('Kokiri Sword',2)}
BASE_CONTRACT=dict(old.BASE_CONTRACT,scope='linked_collections_10',remote_placements=True,
                  remote_limit=2,receipt_protocol=1,registry='soh_full_ids_with_native_pots')
def contract(prices):return dict(BASE_CONTRACT,prices=prices)
def allowed(name,item):return old.allowed(name,item)
def requirements(name):return old.requirements(name)
def remote_items(slot):
    return [dict(item=ITEMS[item]['id'],location=LOCATIONS[name]['id'],player=3-slot,flags=ITEMS[item]['classification']) for name,item in REMOTE_LOCATIONS.items()]
def validate_plan(p):
    require(isinstance(p,dict) and set(p)=={'schema','game','build','seed','slot','slot_name','players','contract','placements','remote_items'},'Invalid linked plan fields')
    require(type(p['slot']) is int and p['slot'] in (1,2) and type(p['schema']) is int and p['schema']==1,'Expected two linked slots')
    require(p['game']==GAME and p['build']==BUILD,'Linked game/build differs')
    for k in ('seed','slot_name'):
        require(isinstance(p[k],str) and 0<len(p[k])<=128 and p[k].isprintable(),'Invalid '+k)
    require(isinstance(p['players'],dict) and set(p['players'])=={'1','2'} and all(isinstance(n,str) and 0<len(n)<=128 and n.isprintable() for n in p['players'].values()) and len(set(p['players'].values()))==2,'Invalid linked players')
    require(p['slot_name']==p['players'][str(p['slot'])],'Slot name differs')
    prices=p.get('contract',{}).get('prices')
    require(isinstance(prices,dict) and set(prices)=={'KF Shop Item 1','KF Shop Item 2'} and all(type(v) is int and 5<=v<=30 for v in prices.values()),'Invalid shop prices')
    require(json.dumps(p['contract'],sort_keys=True)==json.dumps(contract(prices),sort_keys=True),'Linked contract differs')
    require(json.dumps(p['remote_items'],sort_keys=True)==json.dumps(remote_items(p['slot']),sort_keys=True),'Incoming contract differs')
    require(isinstance(p['placements'],list) and len(p['placements'])==10,'Expected ten checks per slot')
    names={s['id']:n for n,s in ITEMS.items()};seen=set();pool=[]
    for r in p['placements']:
        require(isinstance(r,dict) and set(r)=={'location','item','player'} and all(type(v) is int for v in r.values()),'Invalid placement fields')
        require(r['location'] in BY_ID and r['location'] not in seen,'Unknown/duplicate location')
        name=BY_ID[r['location']]['name'];item=names.get(r['item']);seen.add(r['location'])
        if name in REMOTE_LOCATIONS:
            require(item==REMOTE_LOCATIONS[name] and r['player']==3-p['slot'],'Remote route differs')
        else:require(r['player']==p['slot'] and allowed(name,item),'Unsupported local placement')
        pool.append(item)
    require(Counter(pool)==Counter(POOL),'Linked pool differs')
    require(p['placements']==sorted(p['placements'],key=lambda r:r['location']),'Noncanonical placements')
    return p

def native_plan(p):
    validate_plan(p)
    from .collection_trial import fixture
    shops=fixture()['shops'];names={s['id']:n for n,s in ITEMS.items()}
    rows=[dict(location=BY_ID[r['location']]['name'],id=r['location'],item=names[r['item']],item_id=r['item'],recipient=r['player']) for r in p['placements']]
    lookup={r['location']:r for r in rows}
    for s in shops:
        s['recipient']=p['slot']
        if s['ap_check']:s.update(lookup[s['location']],price=p['contract']['prices'][s['location']])
    result=dict(seed=p['seed'],slot=p['slot'],placements=rows,shops=shops,options={'shuffle_dungeon_rewards':0})
    result['native_rewards']=reward_contract(rows,shops,p['seed'],p['slot'])
    result['slot_data']=dict(shuffle_dungeon_rewards=0,longshot={'placements_sha256':result['native_rewards']['placements_sha256']})
    validate_rewards(result);return result

def markers(p):
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    from .reward_compiler import receipt
    result={};native=native_plan(p)
    for r in native['placements']:
        rec=receipt(native,r);cat=LOCATIONS[r['location']]['category']
        result[r['id']]=dict(hash=murmur3(rec['flag'].encode()),intent=None if cat=='chest' else murmur3((rec['flag']+'_Intent').encode()))
    return result

def remote_marker_names(p):
    validate_plan(p);prefix='LongshotAP_Linked_'+digest(p)[:32]+'_'
    return [prefix+'Bound']+[prefix+str(i)+'_'+suffix for i in range(2) for suffix in ('Intent','Receipt','Sword')]
def remote_hashes(p):
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    values=[murmur3(n.encode()) for n in remote_marker_names(p)]
    all_hashes=values+[v for m in markers(p).values() for v in m.values() if v is not None]
    require(len(set(all_hashes))==len(all_hashes) and all(all_hashes),'Linked marker collision')
    return values
