"""Canonical precollected inventory, shared by generation and native compilation.

Read the final AP precollected list, not YAML weights or start_with switches.
Some SoH precollected items deliberately have code=None; recover their canonical
registry ID instead of dropping them. These rows are not ReceivedItems indices.
"""
from collections import Counter
from .access_contract import digest, require


def starting_contract(items, registry, options):
    counts = Counter(str(item.name) for item in items)
    rows = []
    for name, count in sorted(counts.items()):
        require(name in registry, 'Unknown precollected item: ' + name)
        code = registry[name].item_id
        require(code is None or type(code) is int, 'Invalid starting item ID')
        rows.append(dict(item=name, item_id=code, count=count))
    age, hearts = options['starting_age'], options['starting_hearts']
    require(type(age) is int and age in (0, 1), 'Invalid starting age')
    require(type(hearts) is int and 1 <= hearts <= 20, 'Invalid starting hearts')
    return dict(schema=1, age=age, hearts=hearts, items=rows,
                application='new_save_initialization', received_indices=False)


def validate_starting(plan):
    start = plan.get('native_starting')
    require(isinstance(start, dict) and start.get('schema') == 1,
            'Regenerate the plan: final precollected inventory is missing')
    require(start.get('application') == 'new_save_initialization' and start.get('received_indices') is False,
            'Starting inventory must not be replayed as received items')
    for field, option, values in [('age', 'starting_age', range(2)), ('hearts', 'starting_hearts', range(1, 21))]:
        value = start.get(field)
        require(type(value) is int and value in values and
                plan['options'].get(option) == value and plan['slot_data'].get(option) == value,
                'Starting option/server mismatch: ' + option)
    rows = start.get('items')
    require(isinstance(rows, list), 'Starting inventory is not a list')
    names = []
    for row in rows:
        require(isinstance(row, dict) and set(row) == {'item', 'item_id', 'count'}, 'Invalid starting row')
        require(isinstance(row['item'], str) and row['item'] and type(row['count']) is int and
                1 <= row['count'] <= 999 and (row['item_id'] is None or type(row['item_id']) is int),
                'Invalid starting item/count')
        names.append(row['item'])
    require(names == sorted(set(names)), 'Duplicate or unsorted starting inventory')
    require(plan['slot_data']['longshot'].get('starting_sha256') == digest(start),
            'Starting inventory/server digest mismatch')
    return start
