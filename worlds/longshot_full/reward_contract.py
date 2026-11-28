"""Canonical placements shared by AP generation and native reward compilation.

This binds locations, recipient slots, item IDs AND shop prices to server slot
 data. It does not authorize runtime writes or claim a native adapter exists.
"""
from .access_contract import digest, require


def reward_contract(placements, shops, seed, slot):
    require(isinstance(seed, str) and seed, 'Missing reward seed identity')
    require(type(slot) is int and slot > 0, 'Invalid reward slot')
    rows = []
    names, ids = set(), set()
    for row in placements:
        name, code = row['location'], row['id']
        require(isinstance(name, str) and name and name not in names, 'Duplicate/invalid reward location')
        require(type(code) is int and code > 0 and code not in ids, 'Duplicate/invalid AP location ID')
        require(isinstance(row['item'], str) and row['item'], 'Missing reward item name')
        require(row['item_id'] is None or type(row['item_id']) is int, 'Invalid AP item ID')
        require(type(row['recipient']) is int and row['recipient'] > 0, 'Invalid reward recipient')
        names.add(name); ids.add(code)
        rows.append({k: row[k] for k in ('location', 'id', 'item', 'item_id', 'recipient')})
        if 'recipient_name' in row or 'item_flags' in row:
            require(isinstance(row.get('recipient_name'), str) and row['recipient_name'] and
                    type(row.get('item_flags')) is int and 0 <= row['item_flags'] <= 7, 'Invalid reward presentation')
            rows[-1].update(recipient_name=row['recipient_name'], item_flags=row['item_flags'])
        if 'vendor_price' in row:
            price = row['vendor_price']
            require(type(price) is int and 0 <= price <= 999, 'Invalid vendor price')
            rows[-1]['vendor_price'] = price
    prices, seen = [], set()
    by_name = {r['location']: r for r in rows}
    for shop in shops:
        name = shop['location']
        require(isinstance(name, str) and name and name not in seen, 'Duplicate/invalid shop slot')
        seen.add(name)
        require(type(shop['price']) is int and 0 <= shop['price'] <= 999, 'Invalid shop price')
        require(type(shop['ap_check']) is bool, 'Invalid shop check mode')
        if shop['ap_check']:
            require(name in by_name and all(shop[k] == by_name[name][k] for k in
                    ('id', 'item', 'item_id', 'recipient')), 'Shop placement differs from AP location')
        else:
            require(shop['id'] is None and name not in by_name, 'Ordinary shop cannot report an AP check')
        prices.append({k: shop[k] for k in
                       ('location', 'id', 'item', 'item_id', 'recipient', 'price', 'wallet', 'ap_check')})
    payload = dict(schema=1, seed=seed, slot=slot, placements=sorted(rows, key=lambda r:r['id']),
                   shops=sorted(prices, key=lambda r:r['location']))
    return dict(schema=1, placements_sha256=digest(payload), locations=len(rows),
                ap_shops=sum(s['ap_check'] for s in prices), delivery='native_local_server_remote',
                runtime_verified=False)


def validate_rewards(plan, server_slot_data=None):
    expected = reward_contract(plan['placements'], plan['shops'], plan['seed'], plan['slot'])
    require(plan.get('native_rewards') == expected, 'Reward contract changed; regenerate the plan')
    mode=plan.get('options',{}).get('shuffle_dungeon_rewards')
    require(type(mode) is int and mode in range(5),'Invalid boss reward shuffle mode')
    for data in (plan['slot_data'], server_slot_data if server_slot_data is not None else plan['slot_data']):
        for row in plan['placements']:
            if 'vendor_price' in row:
                require(data.get('shop_prices', {}).get(row['location']) == row['vendor_price'],
                        'AP vendor price mismatch at '+row['location'])
        require(type(data.get('shuffle_dungeon_rewards')) is int and data['shuffle_dungeon_rewards']==mode,
                'Boss reward shuffle/server mismatch')
        require(data.get('longshot', {}).get('placements_sha256') == expected['placements_sha256'],
                'AP server/placement digest mismatch')
    return expected
