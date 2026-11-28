"""Give every paid AP shelf private localized messages before confirmation."""
from pathlib import Path
from .presentation import shelf_messages
from .shop_shelves import name_for, TABLES
from .access_contract import require
from .native_resources import replace_pack_members


def compile_text(romfs, reader, outputs, rows, plan):
    from bymlw import loads, dumps
    from reader import parse_sarc
    from vendor_msbt import add_messages
    from .chest_marker import patch_sizes
    root = Path(romfs)
    if not rows:
        return dict(shelves=0, languages=[])
    langs = sorted((root/'Mals').glob('*.sarc.zs'))
    if not langs:
        return dict(shelves=0, languages=[], pending='Mals language archives required for player labels')
    placements = {r['id']:r for r in plan['placements']}
    labels, keys = {}, set()
    for row in rows:
        name = name_for(row['region'], row['index'])
        require(name not in keys, 'Duplicate shelf in presentation data')
        keys.add(name)
        offer = {**placements[row['id']], 'price':row['price']}
        texts = shelf_messages(offer, plan, name)
        texts[name+'_ShopCaption'] = texts[name+'_GetCaption']
        labels.update(texts)
    changes, growth = {}, {}
    tbl = TABLES[0]
    original = reader.decompress(outputs[tbl])
    table, fmt = loads(original)
    indexed = {r['__RowId']:r for r in table}
    for name in keys:
        indexed[name]['ActorName'] = name
    changes[tbl] = dumps(table, **fmt)
    growth[tbl.removesuffix('.zs')] = len(changes[tbl])-len(original)
    member = 'ActorMsg/PouchContent.msbt'
    for path in langs:
        rel = path.relative_to(root).as_posix()
        prior = outputs.get(rel)
        if prior is None:
            text_mod = root.parent/'texts'/path.name.lower()
            prior = (text_mod if text_mod.is_file() else path).read_bytes()
        raw = reader.decompress(prior)
        source = parse_sarc(raw)[member]
        new = add_messages(source, labels)
        changes[rel] = replace_pack_members(raw, {member:new})
        growth[rel.removesuffix('.zs')] = len(changes[rel])-len(raw)
    budget, = [rel for rel in outputs if rel.startswith('System/Resource/ResourceSizeTable.')]
    # Message archives on some builds have no CRC allocation. The existing
    # language mod loader budgets the archive on load; grow explicit entries.
    import binascii, struct
    raw = reader.decompress(outputs[budget])
    crcs = {struct.unpack_from('<I',raw,22+i*8)[0] for i in range(struct.unpack_from('<I',raw,14)[0])}
    changes[budget] = patch_sizes(raw,{k:v for k,v in growth.items() if binascii.crc32(k.encode()) in crcs},{})
    compressor = reader.zstd.ZstdCompressor(level=10)
    outputs.update({k:compressor.compress(v) for k,v in changes.items()})
    return dict(shelves=len(keys), languages=[p.name for p in langs])
