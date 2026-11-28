"""Canonical remote-placement identity shared by the SoH generator and runtime."""
from .access_contract import digest,require

def incoming_contract(rows):
    require(isinstance(rows,list),'Incoming placements must be a list')
    seen=set();result=[]
    for r in rows:
        require(isinstance(r,dict) and set(r)=={'item','item_id','location','source','flags'},'Invalid incoming placement fields')
        require(isinstance(r['item'],str) and bool(r['item']) and
                all(type(r[k]) is int for k in ('item_id','location','source','flags')) and
                r['item_id']>0 and r['location']>0 and r['source']>0 and 0<=r['flags']<=7,'Invalid incoming placement identity')
        key=(r['source'],r['location']);require(key not in seen,'Duplicate incoming source check');seen.add(key)
        result.append(dict(r))
    result.sort(key=lambda r:(r['source'],r['location']))
    return dict(schema=1,placements=result,sha256=digest(result))

def validate_incoming(plan):
    value=plan.get('native_incoming')
    require(isinstance(value,dict) and value==incoming_contract(value.get('placements')),'Missing/changed incoming contract; regenerate')
    require(plan['slot_data']['longshot'].get('incoming_sha256')==value['sha256'],'Incoming placements differ from server contract')
    return value
