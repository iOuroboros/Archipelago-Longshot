"""Optional native refill behavior; wallet capacities are never changed."""
import copy
import hashlib
from pathlib import Path
from .access_contract import require

TABLE = 'RSDB/PouchActorInfo.Product.111.rstbl.byml.zs'
CAPACITIES = {'Small':200,'Medium':500,'Large':1000}
ROWS = {prefix+'Wallet_'+size:capacity for prefix in ('Item_','Pouch_') for size,capacity in CAPACITIES.items()}


def patch_component(raw, enabled):
    from bymlw import loads,dumps
    value,meta = loads(raw)
    require(type(enabled) is bool and value.get('GameData')=='Rupee' and
            value.get('MaxNum') in CAPACITIES.values() and value.get('IsItemStockMax') is False,
            'Unexpected original wallet refill component')
    require(value['Actor']==['Work/Actor/Obj_Rupee_Green.engine__actor__ActorParam.gyml'],
            'Wallet refill targets changed')
    if not enabled:return raw
    expected=copy.deepcopy(value);expected['IsItemStockMax']=True
    result=dumps(expected,**meta)
    require(loads(result)[0]==expected,'Wallet refill component roundtrip failed')
    return result


def patch_table(raw, enabled):
    from bymlw import loads,dumps
    rows,meta=loads(raw);expected=copy.deepcopy(rows);found=[]
    for row in expected:
        name=row['__RowId']
        if name not in ROWS:continue
        require(row.get('AfterExpansionMaxNum')==ROWS[name] and row.get('MaxNumGameData')=='Rupee' and
                row.get('ExpansionMaxNumActor')=='Work/Actor/Obj_Rupee_Green.engine__actor__ActorParam.gyml' and
                'IsItemStockMaxIfGet' not in row,'Wallet metadata already changed')
        found.append(name)
        if enabled:row['IsItemStockMaxIfGet']=True
    require(type(enabled) is bool and set(found)==set(ROWS) and len(found)==len(ROWS), 'Wallet metadata incomplete')
    if not enabled:return raw
    result=dumps(expected,**meta)
    require(loads(result)[0]==expected,'Wallet refill metadata roundtrip failed')
    return result


def compile_refills(romfs,reader,outputs,inputs,plan):
    from reader import parse_sarc
    from .wallet_refill_sources import SOURCES,MEMBERS
    from .native_resources import replace_pack_members
    from .chest_marker import patch_sizes
    value=plan['options'].get('full_wallets')
    require(type(value) is int and value in (0,1) and type(plan['slot_data'].get('full_wallets')) is int and
            plan['slot_data']['full_wallets']==value,'Full-wallet option/server mismatch')
    enabled=bool(value);root=Path(romfs);changes={};growth={};hashes={}
    # Work on local copies; publish only when all native resources validate.
    for rel,expected in SOURCES.items():
        original=reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(original).hexdigest()==expected,'Unsupported wallet source: '+rel)
        current=reader.decompress(outputs[rel]) if rel in outputs else original
        if rel==TABLE:
            modified=patch_table(current,enabled)
        else:
            require(current==original,'Unrecognized wallet actor overlay: '+rel)
            members=parse_sarc(current);replacements={}
            for name in MEMBERS[rel]:
                replacements[name]=patch_component(members[name],enabled)
                if replacements[name]!=members[name]:growth[name]=len(replacements[name])-len(members[name])
            modified=replace_pack_members(current,replacements) if enabled else current
        hashes[rel]=expected
        if modified!=current:
            changes[rel]=modified;growth[rel.removesuffix('.zs')]=len(modified)-len(current)
    if changes:
        tables=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
        require(len(tables)==1,'Missing wallet resource table')
        rel=tables[0].relative_to(root).as_posix();original=reader.decompress(tables[0].read_bytes())
        current=reader.decompress(outputs[rel]) if rel in outputs else original
        changes[rel]=patch_sizes(current,growth,{});hashes[rel]=hashlib.sha256(original).hexdigest()
    packed={n:reader.zstd.ZstdCompressor(level=10).compress(v) for n,v in changes.items()}
    require(all(reader.decompress(packed[n])==v for n,v in changes.items()),'Wallet compression failed')
    outputs.update(packed);inputs.update(hashes)
    return dict(compiled=True,enabled=enabled,runtime_verified=False,capacities=list(CAPACITIES.values()),
                capacity_changes=False,metadata_rows=len(ROWS),actor_packs=len(MEMBERS),files_changed=sorted(changes),
                startup_refill='new-save sequence only; never replay on load or reconnect')
