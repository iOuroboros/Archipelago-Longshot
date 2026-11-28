"""Connect full SoH placement contracts to compiled native receipt coverage.

This gate never substitutes a new pool or guesses indoor/outdoor pot mappings.
Native runtime support is separate from successful AP logic generation.
"""
from .access_contract import require
from .reward_contract import validate_rewards
from .incoming_contract import validate_incoming

REMOTE_KINDS={'Red Rupee':1,'Kokiri Sword':2}

def runtime_manifest(plan,compiled):
    validate_rewards(plan);incoming=validate_incoming(plan)
    require(plan.get('game')=='Longshot (Full Logic Development)' and plan.get('goal') in ('ganon','ganon_and_medals'),'Expected full SoH-derived Ganon plan')
    if 'native_victory' in plan or plan.get('goal')=='ganon_and_medals':
        from .victory_contract import validate as validate_victory
        validate_victory(plan)
    expected={r['id']:r for r in plan['placements']};require(len(expected)==len(plan['placements']),'Duplicate full placement')
    names={r['location'] for r in expected.values()};require(len(names)==len(expected),'Duplicate full location name')
    records={}
    for row in compiled:
        key=row.get('id');source=expected.get(key)
        require(source is not None and all(row.get(k)==source[k] for k in ('location','item','item_id','recipient')),'Compiled reward differs from generated placement')
        require(key not in records,'Duplicate compiled receipt')
        from .reward_compiler import receipt
        rec=receipt(plan,source)
        require(row.get('flag')==rec['flag'],'Compiled receipt belongs to another placement contract')
        require(row.get('delivery')==('native_local' if source['recipient']==plan['slot'] else 'remote_check_only'),'Compiled delivery mode differs')
        if row.get('intent') is not None:require(row['intent']==rec['flag']+'_Intent','Intent belongs to another receipt')
        from .presentation import owner
        records[key]=dict(recipient_name=owner(source,plan),id=key,name=source['location'],item=source['item'],item_id=source['item_id'],recipient=source['recipient'],
                         flag=rec['flag'],intent=row.get('intent'),delivery=row['delivery'])
    pending=[dict(id=k,name=r['location'],reason='No complete native reward/receipt adapter') for k,r in expected.items() if k not in records]
    from .incoming_events import programs
    supported,unknown=programs(plan)
    event_by_source={(r['source'],r['location']):r['event'] for r in supported}
    remote=[dict(r,native_kind=REMOTE_KINDS.get(r['item']),event=event_by_source.get((r['source'],r['location'])))
            for r in incoming['placements']]
    blockers=[]
    if pending:blockers.append('Uncompiled locations: '+str(len(pending)))
    if unknown:blockers.append('Remote item effect adapters missing: '+', '.join(unknown))
    # Still explicit even if every selected reward has an asset compiler.
    blockers.extend(['Full-world save enrollment and queued delivery not yet gameplay verified',
                     'Native world/settings/key-door coverage still requires final capability audit',
                     'Victory observer still requires native gameplay verification and full-world reward-runtime integration'])
    return dict(schema=1,seed=plan['seed'],slot=plan['slot'],slot_name=plan['slot_name'],game=plan['game'],
                victory=plan.get('native_victory'),
                placements_sha256=plan['native_rewards']['placements_sha256'],incoming_sha256=incoming['sha256'],
                receipts=sorted(records.values(),key=lambda r:r['id']),pending=pending,incoming=remote,
                blockers=blockers,native_installable=False,runtime_verified=False)

def require_complete(manifest):
    require(manifest.get('native_installable') is True and not manifest.get('blockers') and not manifest.get('pending'),
            'Full-world native launch blocked: '+'; '.join(manifest.get('blockers',[])))
