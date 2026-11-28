"""Account for AP additions to the native GameData save layout after composing the profile."""
from copy import deepcopy
from pathlib import Path

RESOURCE = 'GameData/GameDataList.Product.110.byml.zs'


def recalculate(original, compiled):
    from bymlw import loads, dumps

    stock = loads(original)[0]
    current, fmt = loads(compiled)
    initial = stock['MetaData']
    target = deepcopy(initial)
    header = [0] * len(initial['SaveDirectory'])
    total_header = total_payload = 0
    for kind, rows in current['Data'].items():
        if kind not in stock['Data']:
            raise ValueError(f'Unknown GameData class {kind}')
        original_rows = {row['Hash']: row['SaveFileIndex'] for row in stock['Data'][kind]}
        seen = set()
        for row in rows:
            key, index = row['Hash'], row['SaveFileIndex']
            if key in seen:
                raise ValueError(f'Duplicate {kind} record {key}')
            seen.add(key)
            if key in original_rows:
                if index != original_rows.pop(key):
                    raise ValueError(f'Existing {kind} save partition changed')
                continue
            if kind == 'BoolExp' and index == -1:
                continue
            if kind not in ('Bool', 'Int', 'String64') or (kind == 'String64' and index != -1):
                raise ValueError(f'Unknown save layout for new {kind} in partition {index}')
            if not -1 <= index < len(header):
                raise ValueError('Invalid GameData save partition')
            total_header += 8
            if index >= 0:
                header[index] += 8
            if kind == 'String64':
                total_payload += 64
        if original_rows:
            raise ValueError(f'Missing existing {kind} entries')
    if set(current['Data']) != set(stock['Data']):
        raise ValueError('Missing GameData classes')
    def increased(value, delta):
        return type(value)(value + delta)
    for key in ('SaveDataOffsetPos', 'SaveDataSize'):
        target[key] = [increased(value, extra) for value, extra in zip(initial[key], header, strict=True)]
    target['AllDataSaveOffset'] = increased(initial['AllDataSaveOffset'], total_header)
    target['AllDataSaveSize'] = increased(initial['AllDataSaveSize'], total_header + total_payload)
    if current['MetaData'] == target:
        return compiled
    # A profile may already include a correctly sized earlier AP stage.
    # Recompute from stock every time, preserving only recognized prior growth.
    prior = current['MetaData']
    sizes = {'SaveDataOffsetPos', 'SaveDataSize', 'AllDataSaveOffset', 'AllDataSaveSize'}
    if prior.keys() != initial.keys() or any(prior[k] != initial[k] for k in prior if k not in sizes):
        raise ValueError('Unrecognized save metadata')
    def deltas(key):
        return [v - b for v, b in zip(prior[key], initial[key], strict=True)]
    previous = deltas('SaveDataOffsetPos')
    all_header = prior['AllDataSaveOffset'] - initial['AllDataSaveOffset']
    payload = prior['AllDataSaveSize'] - initial['AllDataSaveSize'] - all_header
    if (previous != deltas('SaveDataSize') or
            any(v % 8 or not 0 <= v <= limit for v, limit in zip(previous, header, strict=True)) or
            all_header % 8 or not sum(previous) <= all_header <= total_header or
            payload % 64 or not 0 <= payload <= total_payload):
        raise ValueError('Unrecognized previous save layout sizes')
    current['MetaData'] = target
    return dumps(current, **fmt)


def finalize(romfs, reader, outputs):
    schemas = [name for name in outputs if name.startswith('GameData/GameDataList.Product.')
               and name.endswith('.byml.zs')]
    if not schemas:
        return
    if schemas != [RESOURCE]:
        raise ValueError('Unsupported GameData schema version: ' + ', '.join(schemas))
    raw = reader.decompress(outputs[RESOURCE])
    original = reader.decompress((Path(romfs) / RESOURCE).read_bytes())
    fixed = recalculate(original, raw)
    if fixed != raw:
        outputs[RESOURCE] = reader.zstd.ZstdCompressor(level=10).compress(fixed)
