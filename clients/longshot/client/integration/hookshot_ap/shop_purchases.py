"""Compile paid AP shop checks alongside ordinary repeatable stock.

Development staging only. Native purchase execution, save serialization and the
full-world receipt reporter have not been gameplay-verified.
"""
import copy
import hashlib
from pathlib import Path
from .access_contract import require
from .reward_contract import validate_rewards
from .reward_compiler import receipt
from .collection_effects import native_reward,reward_amount,validate_effect_fields
from .shop_stock import planned_stock,compile_regular_shops,REGIONS
from .shop_purchase_flow import patch_purchases


def add_context(raw,name):
    from bymlw import loads,dumps
    from hashes import murmur3
    root,meta=loads(raw);before=copy.deepcopy(root);h=murmur3(name.encode())
    hashes={int(r['Hash']) for rows in root['Data'].values() if isinstance(rows,list) for r in rows if isinstance(r,dict) and 'Hash' in r}
    require(h not in hashes and h,'Shop context hash collision')
    template=next(r for r in root['Data']['String64'] if r['Hash']==murmur3(b'Shop_SelectItemName'))
    require(template['SaveFileIndex']==-1 and template['DefaultValue']=='','Shop context template changed')
    row=copy.deepcopy(template);row['Hash']=type(row['Hash'])(h)
    root['Data']['String64'].append(row)
    out=dumps(root,**meta);require(loads(out)[0]==root,'Shop context roundtrip failed')
    del root['Data']['String64'][-1];require(root==before,'Shop context changed existing fields')
    return out


def compile_shops(romfs,reader,outputs,inputs,plan):
    groups=planned_stock(plan,allow_ap=True)
    if not any(r['ap_check'] for r in plan['shops']):return compile_regular_shops(romfs,reader,outputs,inputs,plan)
    validate_rewards(plan)
    from hashes import murmur3
    from bymlw import loads,dumps
    from reader import parse_sarc
    from .native_resources import replace_pack_members
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    from .collectible_sources import SOURCES
    compiled=[];markers=[]
    for region,rows in groups.items():
        for index,row in rows.items():
            if not row['ap_check']:continue
            local=row['recipient']==plan['slot']
            rec=receipt(plan,row);intent=rec['flag']+'_Intent'
            compiled.append(dict(**row,**rec,index=index,intent=intent,
                actor=native_reward(row['item']) if local else None,amount=reward_amount(row['item']),category='shop',
                delivery='native_local' if local else 'remote_check_only',runtime_verified=False))
            markers.extend([dict(**rec,hash=murmur3(rec['flag'].encode())),
                            dict(flag=intent,expression=intent+'_Exp',hash=murmur3(intent.encode()))])
    # Build into private dictionaries. Any unsupported donor or partial stage
    # failure must leave the caller's working outputs and input manifest intact.
    work=dict(outputs);hashes=dict(inputs);shadow=copy.deepcopy(plan)
    for row in shadow['shops']:
        if row['ap_check']:row.update(ap_check=False,id=None,item_id=None,item='Buy Heart',recipient=plan['slot'])
    stock=compile_regular_shops(romfs,reader,work,hashes,shadow)
    root=Path(romfs);changes={};growth={}
    def read(rel):
        original=reader.decompress((root/rel).read_bytes())
        expected=SOURCES[rel.removeprefix('Event/')]
        require(hashlib.sha256(original).hexdigest()==expected,'Paid shop source changed: '+rel)
        hashes[rel]=expected
        return reader.decompress(work.get(rel,(root/rel).read_bytes()))
    def event_path(name):
        canonical='EventFlow/'+name+'.bfevfl.zs'
        candidates=[p for p in (canonical,'Event/'+canonical) if (root/p).is_file()]
        require(len(candidates)==1,'Expected one original event in EventFlow or Event/EventFlow: '+name)
        return candidates[0]
    def event(name):return read(event_path(name))
    context='LongshotAP_Shop_'+plan['native_rewards']['placements_sha256'][:24]
    rel=event_path('DisplayShop');raw=read(rel)
    changes[rel],routes=patch_purchases(raw,compiled,context,event('GetPouchContent'),event('Defeat_Ganon'),
        event('ReplaceEquipmentForEraChange'),event('Npc_Kokiri_001_Shop_Child'),event('Npc_Hylia_028'))
    growth['Event/EventFlow/DisplayShop.bfevfl']=len(changes[rel])-len(raw)
    for region,(_,actors) in REGIONS.items():
        paid={r['index'] for r in compiled if r['region']==region}
        if not paid:continue
        for actor in actors:
            rel='Pack/Actor/'+actor+'.pack.zs';raw=reader.decompress(work[rel]);files=parse_sarc(raw)
            path='Component/ShopParam/LongshotAP_'+actor+'.game__component__ShopParam.bgyml'
            data,meta=loads(files[path])
            for index in paid:data['GoodsList'][index]['StockNum']=1
            changed=dumps(data,**meta)
            changes[rel]=replace_pack_members(raw,{path:changed},{})
            growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw);growth[path]=len(changed)-len(files[path])
    paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs'));require(len(paths)==1,'Missing shop GameData')
    rel=paths[0].relative_to(root).as_posix();raw=reader.decompress(work.get(rel,paths[0].read_bytes()))
    validate_effect_fields(raw,[r['actor'] for r in compiled])
    changes[rel]=add_context(add_receipts(raw,markers),context);growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    hashes[rel]=hashlib.sha256(reader.decompress(paths[0].read_bytes())).hexdigest()
    paths=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'));require(len(paths)==1,'Missing shop budgets')
    rel=paths[0].relative_to(root).as_posix();changes[rel]=patch_sizes(reader.decompress(work[rel]),growth,{})
    for rel,raw in changes.items():
        packed=reader.zstd.ZstdCompressor(level=10).compress(raw)
        require(reader.decompress(packed)==raw,'Paid shop compression failed');work[rel]=packed
    outputs.update(work);inputs.update(hashes)
    return dict(compiled=compiled,routes=routes,ordinary_slots=64-len(compiled),paid_slots=len(compiled),
        stock=stock,context=context,runtime_verified=False,native_installable=False,
        requires=['native payment/receipt save test','full-world save-bound receipt reporting',
                  'AP item names/models on the shelf (currently heart placeholders)',
                  'intent reconciliation after interrupted purchase','general remote delivery'])

