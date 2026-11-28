"""Compose native pickup effects."""
import hashlib
from pathlib import Path
from .remote_visuals import visual_item
from .access_contract import require
from .native_resources import replace_pack_members
from .shop_shelves import TABLES, component
from .reward_visuals import model_for

def compose(romfs, reader, outputs, rows):
    from bymlw import loads, dumps
    from reader import parse_sarc
    from .chest_marker import patch_sizes
    if not any(row.get('pickup') for row in rows):
        return dict(effect_links_updated=0, runtime_verified=False)
    root = Path(romfs)
    table, = [k for k in outputs if k.startswith('System/Resource/ResourceSizeTable.')]
    budgets = reader.decompress(outputs[table])
    pending = {}
    growth = {}
    def replace(rel, original, new):
        if original != new:
            pending[rel] = new
            growth[rel.removesuffix('.zs')] = len(new) - len(original)

    pri = reader.decompress(outputs[TABLES[0]])
    records, types = loads(pri)
    actors = {r['__RowId']: r for r in records}
    donors = {}
    effects = 0
    for row in rows:
        name = row.get('pickup')
        if not name:
            continue
        try:
            donor, expected = model_for(visual_item(row))
        except ValueError:
            continue
        if donor == 'Obj_Token_Gold':
            continue
        if donor not in donors:
            raw = reader.decompress((root/f'Pack/Actor/{donor}.pack.zs').read_bytes())
            require(hashlib.sha256(raw).hexdigest() == expected, 'Unexpected pickup model: '+donor)
            files = parse_sarc(raw)
            try:
                key = component(files, f'Actor/{donor}.engine__actor__ActorParam.bgyml', 'ELinkRef')
            except ValueError:
                key = None
            donors[donor] = (key, files.get(key))
        key, payload = donors[donor]
        rel = f'Pack/Actor/{name}.pack.zs'
        raw = reader.decompress(outputs[rel])
        pack = parse_sarc(raw)
        own = f'Actor/{name}.engine__actor__ActorParam.bgyml'
        actor, meta = loads(pack[own])
        comps = actor['Components']
        wanted = '?'+key if key else None
        expected_user = actors[donor].get('ELinkUserName')
        target = actors[name]
        if comps.get('ELinkRef') == wanted and target.get('ELinkUserName') == expected_user:
            continue
        require(comps.get('ELinkRef') == '?Component/ELink/Obj_Token_Gold.engine__component__ELinkParam.bgyml'
                and target.get('ELinkUserName') == 'Obj_Token_Gold', 'Unknown pickup effect override: '+name)
        extras = {}
        if key:
            comps['ELinkRef'] = wanted
            if payload is not None:
                if key in pack:require(pack[key] == payload, 'Conflicting effect resource')
                else:extras[key] = payload
        else:
            del comps['ELinkRef']
        if expected_user is None:target.pop('ELinkUserName',None)
        else:target['ELinkUserName'] = expected_user
        encoded = dumps(actor,**meta)
        growth[own] = len(encoded)-len(pack[own])
        replace(rel,raw,replace_pack_members(raw,{own:encoded},extras))
        effects += 1
    if effects:
        replace(TABLES[0],pri,dumps(records,**types))

    if pending:
        pending[table] = patch_sizes(budgets,growth,{})
        for rel,data in pending.items():
            outputs[rel] = reader.zstd.ZstdCompressor(level=10).compress(data) if rel.endswith('.zs') else data
    return dict(effect_links_updated=effects,runtime_verified=False)
