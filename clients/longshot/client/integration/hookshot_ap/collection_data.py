"""Generated local collection milestone; exact supported native registry, no Ganon claim."""
from collections import Counter
from .core import BUILD,stable_id
from .registry import digest
from .access_contract import require
from .deku_data import LOCATIONS as NATIVE
from .reward_contract import reward_contract,validate_rewards

GAME='Longshot (Collection Rewards)'
ITEMS={
 'Kokiri Sword':dict(id=2100000027,progression=True),
 'Red Rupee':dict(id=2100000078,progression=False),
 'Progressive Bomb Bag':dict(id=2100000401,progression=True),
 'Deku Nuts (5)':dict(id=2100000402,progression=False),
}
LOCATIONS={n:dict(s) for n,s in NATIVE.items() if s['category'] in ('pot','gold_skulltula') or n=='KF Kokiri Sword Chest'}
for i in (1,2):LOCATIONS['KF Shop Item '+str(i)]=dict(id=stable_id('shop:KF Shop Item '+str(i)),category='shop',group='forest_child')
BY_ID={s['id']:dict(s,name=n) for n,s in LOCATIONS.items()}
POOL=['Kokiri Sword','Progressive Bomb Bag']+['Deku Nuts (5)']*2+['Red Rupee']*6
BASE_CONTRACT=dict(schema=1,build=BUILD,scope='collection_rewards_10',native_local_rewards=True,
 remote_placements=False,victory_reporting=False,starting_age='child',pot_refills=True,
 vanilla_dungeon_equipment=True,vanilla_shield_shop=True)


def contract(prices):return dict(BASE_CONTRACT,prices=prices)


def requirements(name):
    return {'Kokiri Sword'} if LOCATIONS[name]['category']=='gold_skulltula' else set()


def allowed(name,item):
    return item in ITEMS and (LOCATIONS[name]['category']!='chest' or item in ('Kokiri Sword','Red Rupee'))


def validate_plan(plan):
    require(isinstance(plan,dict) and set(plan)=={'schema','game','build','seed','slot','slot_name','contract','placements'},'Invalid collection seed fields')
    require(type(plan['schema']) is int and plan['schema']==1 and type(plan['slot']) is int and plan['slot']==1,'Collection milestone uses one local slot')
    for key in ('seed','slot_name'):
        require(isinstance(plan[key],str) and 0<len(plan[key])<=128 and plan[key].isprintable(),'Invalid collection '+key)
    prices=plan.get('contract',{}).get('prices')
    require(isinstance(prices,dict) and set(prices)=={'KF Shop Item 1','KF Shop Item 2'} and
            all(type(v) is int and 5<=v<=30 for v in prices.values()),'Collection shop prices differ')
    require(plan['game']==GAME and plan['build']==BUILD and plan['contract']==contract(prices),'Collection contract differs')
    require(isinstance(plan['placements'],list) and len(plan['placements'])==10,'Expected ten collection placements')
    seen=set();pool=[];pending={};names={s['id']:n for n,s in ITEMS.items()}
    for row in plan['placements']:
        require(isinstance(row,dict) and set(row)=={'location','item','player'} and all(type(v) is int for v in row.values()),'Invalid placement')
        require(row['location'] in BY_ID and row['location'] not in seen and row['player']==1,'Unknown, duplicate or remote placement')
        name=BY_ID[row['location']]['name'];item=names.get(row['item'])
        require(allowed(name,item),'Unsupported collection item placement')
        seen.add(row['location']);pool.append(item);pending[name]=item
    require(Counter(pool)==Counter(POOL),'Collection pool differs')
    require(plan['placements']==sorted(plan['placements'],key=lambda r:r['location']),'Placements are not canonical')
    owned=set()
    while pending:
        accessible=[n for n in pending if requirements(n)<=owned]
        require(accessible,'Unreachable collection progression cycle')
        owned.update(pending.pop(n) for n in accessible)
    return plan


def native_plan(plan):
    validate_plan(plan)
    from .collection_trial import fixture
    shops=fixture()['shops'];names={s['id']:n for n,s in ITEMS.items()}
    rows=[dict(location=BY_ID[r['location']]['name'],id=r['location'],item=names[r['item']],
               item_id=r['item'],recipient=r['player']) for r in plan['placements']]
    lookup={r['location']:r for r in rows}
    for shop in shops:
        if shop['ap_check']:shop.update(lookup[shop['location']],price=plan['contract']['prices'][shop['location']])
    result=dict(seed=plan['seed'],slot=1,placements=rows,shops=shops,options={'shuffle_dungeon_rewards':0})
    result['native_rewards']=reward_contract(rows,shops,plan['seed'],1)
    result['slot_data']=dict(shuffle_dungeon_rewards=0,longshot={'placements_sha256':result['native_rewards']['placements_sha256']})
    validate_rewards(result)
    return result


def markers(plan):
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    from .reward_compiler import receipt
    native=native_plan(plan);result={}
    for row in native['placements']:
        rec=receipt(native,row);category=LOCATIONS[row['location']]['category']
        result[row['id']]=dict(hash=murmur3(rec['flag'].encode()),
            intent=None if category=='chest' else murmur3((rec['flag']+'_Intent').encode()))
    hashes=[v for r in result.values() for v in r.values() if v is not None]
    require(len(set(hashes))==len(hashes) and all(hashes),'Collection marker collision')
    return result
