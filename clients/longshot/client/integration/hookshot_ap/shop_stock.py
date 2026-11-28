"""Compile AP's ordinary repeatable shop stock and exact generated prices.

The eight AP regions map to native vendors, with a private ShopParam per vendor variant
so differently priced shops cannot overwrite a shared cached component. Slot
numbers map to GoodsList order, 1..8. Paid AP checks require purchase interception
and are deliberately rejected here, never silently converted to local purchases.
"""
import binascii
import copy
import hashlib
from pathlib import Path
import struct
from .access_contract import require
from .native_resources import replace_pack_members

REGIONS={
    'KF Kokiri Shop': ('KF Shop',('Npc_Kokiri_001_Shop_Child','Npc_Kokiri_001_Shop_Adult','Npc_Kokiri_001_Shop_Child_ShortStock')),
    'Market Bazaar': ('Market Bazaar',('Npc_Hylia_018_Shop_Child',)),
    'Market Potion Shop': ('Market Potion Shop',('Npc_Hylia_020_Shop_Child',)),
    'Market Bombchu Shop': ('Market Bombchu Shop',('Npc_Hylia_021_Shop_Child',)),
    'Kak Bazaar': ('Kak Bazaar',('Npc_Hylia_018_Shop_Adult',)),
    'Kak Potion Shop Front': ('Kak Potion Shop',('Npc_Hylia_020_Shop_Adult',)),
    'GC Shop': ('GC Shop',('Npc_Goron_011_Shop_Child','Npc_Goron_011_Shop_Adult')),
    'ZD Shop': ('ZD Shop',('Npc_Zora_011_Shop_Child','Npc_Zora_011_Shop_Adult')),
}
BUY_ACTORS={
    'Buy Arrows (10)':'Shop_ArrowBundle_01','Buy Arrows (30)':'Shop_ArrowBundle_02','Buy Arrows (50)':'Shop_ArrowBundle_03',
    'Buy Bombs (5) [25]':'Shop_BombBundle_01','Buy Bombs (5) [35]':'Shop_BombBundle_01',
    'Buy Bombs (10)':'Shop_BombBundle_02','Buy Bombs (20)':'Shop_BombBundle_03','Buy Bombs (30)':'Shop_BombBundle_04',
    'Buy Bombchu (10)':'Shop_BombchuBundle_01','Buy Bombchu (20)':'Shop_BombchuBundle_02',
    'Buy Deku Nut (5)':'Shop_DekuNutBundle_01','Buy Deku Nut (10)':'Shop_DekuNutBundle_02',
    'Buy Deku Seeds (30)':'Shop_DekuSeedBundle_01','Buy Deku Stick (1)':'Shop_DekuStick',
    'Buy Deku Shield':'Shop_Weapon_Shield_Deku','Buy Hylian Shield':'Shop_Weapon_Shield_Hylian',
    'Buy Goron Tunic':'Shop_Armor_Goron','Buy Zora Tunic':'Shop_Armor_Zora',
    'Buy Red Potion [30]':'Shop_Bottle_RedPotion','Buy Red Potion [40]':'Shop_Bottle_RedPotion',
    'Buy Red Potion [50]':'Shop_Bottle_RedPotion','Buy Green Potion':'Shop_Bottle_GreenPotion',
    'Buy Blue Fire':'Shop_Bottle_BlueFire','Buy Bottle Bug':'Shop_Bottle_Bug',
    "Buy Fairy's Spirit":'Shop_Bottle_Fairy','Buy Poe':'Shop_Bottle_Poe',
    'Buy Fish':'Shop_Bottle_Fish','Buy Heart':'Shop_Heart',
}
from .wallet_policy import WALLETS


def planned_stock(plan, *, allow_ap=False):
    rows=plan.get('shops')
    require(isinstance(rows,list) and len(rows)==64,'Expected all 64 generated shop slots')
    require(type(plan.get('slot')) is int and plan['slot']>0,'Missing shop slot identity')
    grouped={};names=set()
    for row in rows:
        require(isinstance(row,dict) and row.get('region') in REGIONS,'Unknown shop region')
        prefix,_=REGIONS[row['region']]
        allowed=[prefix+' Item '+str(i) for i in range(1,9)]
        name=row.get('location')
        require(name in allowed and name not in names,'Unknown or duplicate shop location')
        names.add(name)
        if row.get('ap_check') is True and allow_ap:
            require(type(row.get('id')) is int and row['id']>0 and
                    type(row.get('item_id')) is int and row['item_id']>0 and
                    type(row.get('recipient')) is int and row['recipient']>0 and
                    isinstance(row.get('item'),str) and row['item'], 'Invalid paid AP shop identity')
        else:
            require(row.get('ap_check') is False and row.get('id') is None and row.get('item_id') is None,
                    'Paid AP checks need native purchase receipts; ordinary stock compiler refuses: '+name)
            require(row.get('recipient')==plan['slot'],'Ordinary shop stock must belong to this slot')
            require(row.get('item') in BUY_ACTORS,'Unsupported ordinary shop item: '+str(row.get('item')))
        price=row.get('price');wallet=row.get('wallet')
        require(type(price) is int and isinstance(wallet,str) and wallet in WALLETS and 0<=price<=WALLETS[wallet],
                'Invalid shop price or wallet requirement')
        grouped.setdefault(row['region'],{})[allowed.index(name)]=copy.deepcopy(row)
    require(set(grouped)==set(REGIONS) and all(len(v)==8 for v in grouped.values()),'Missing shop slots')
    return grouped


def stock_table(data, rows, pouch, targets=None):
    from bymlw import loads,dumps
    original,meta=loads(data);changed=copy.deepcopy(original)
    goods=changed.get('GoodsList')
    require(isinstance(goods,list) and len(goods)==8,'Unexpected native vendor stock')
    require(set(rows)==set(range(8)),'Incomplete native shop assignment')
    for index,row in rows.items():
        actor=targets[index] if targets else BUY_ACTORS[row['item']];base=pouch.get(actor,{}).get('BuyingPrice')
        require(type(base) is int and base>=0,'Missing native buy price: '+actor)
        g=goods[index]
        g['Actor']='Work/Actor/'+actor+'.engine__actor__ActorParam.gyml'
        # The native menu and payment action read the same price formula.
        # Remove quest discounts, which otherwise disagree with AP's wallet rule.
        g['PriceOffset']=row['price']-base
        g['ConditionalPriceOffsetList']=[]
        g['StockNum']=-1
        # These are repeatable Buy events, not one-time AP checks. Seed logic
        # controls region/item prerequisites; native story stock gates do not.
        g['Release']={'IsCheckReleaseGameData':False,'IsCheckSoldOutGameData':False}
    raw=dumps(changed,**meta)
    require(loads(raw)[0]==changed,'Shop table roundtrip failed')
    require({k:v for k,v in changed.items() if k!='GoodsList'}==
            {k:v for k,v in original.items() if k!='GoodsList'},'Shop camera/settings changed')
    return raw


def compile_regular_shops(romfs,reader,outputs,inputs,plan):
    from reader import parse_sarc
    from bymlw import loads,dumps
    from .shop_stock_sources import PACKS
    from .item_rules import POUCH_INFO,POUCH_SHA
    from .chest_marker import patch_sizes
    groups=planned_stock(plan)  # reject incomplete capability before touching outputs
    root=Path(romfs);changes={};hashes={};growth={};added={};bindings=[]
    def read_original(rel,expected):
        raw=reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(raw).hexdigest()==expected,'Unsupported shop resource: '+rel)
        hashes[rel]=expected
        return reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    pouch_rows=loads(read_original(POUCH_INFO,POUCH_SHA))[0]
    pouch={r['__RowId']:r for r in pouch_rows}
    tables=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables)==1,'Expected original resource size table')
    table_rel=tables[0].relative_to(root).as_posix()
    original_table=reader.decompress(tables[0].read_bytes())
    table=reader.decompress(outputs.get(table_rel,tables[0].read_bytes()))
    count=struct.unpack_from('<I',table,14)[0]
    sizes=dict(struct.unpack_from('<II',table,22+8*i) for i in range(count))
    from .shop_shelves import name_for,clone_shelf,table_rows,patch_map,TABLES
    from .shop_shelf_sources import SOURCES
    slots=[]
    for region,rows in groups.items():
        for index,row in rows.items():
            name=name_for(region,index);source=BUY_ACTORS[row['item']]
            slots.append((name,source,row['price']))
            source_rel='Pack/Actor/'+source+'.pack.zs'
            original=read_original(source_rel,SOURCES[source_rel])
            cloned,allocations=clone_shelf(original,source,name,row['price'])
            rel='Pack/Actor/'+name+'.pack.zs'
            require(not (root/rel).exists() and rel not in outputs,'Private shelf pack collision')
            changes[rel]=cloned
            base_budget=sizes.get(binascii.crc32(source_rel.removesuffix('.zs').encode()))
            require(base_budget is not None,'Missing shelf pack budget')
            added[rel.removesuffix('.zs')]=base_budget+max(len(cloned)-len(original),0)+65536
            members=parse_sarc(cloned)
            for private,old in allocations.items():
                budget=sizes.get(binascii.crc32(old.encode()))
                require(budget is not None,'Missing shelf component budget: '+old)
                added[private]=budget+max(len(members[private])-len(members[old]),0)+65536
    for rel in TABLES:
        raw=read_original(rel,SOURCES[rel]);changes[rel]=table_rows(raw,rel,slots)
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    pouch={r['__RowId']:r for r in loads(changes[POUCH_INFO])[0]}
    map_bindings=[]
    for rel in sorted(p for p in SOURCES if p.startswith('Banc/')):
        raw=read_original(rel,SOURCES[rel]);changed,vendors=patch_map(raw,groups)
        require(vendors,'Expected native vendors missing: '+rel)
        changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
        map_bindings.extend(dict(map=rel,**v) for v in vendors)
    require(len(map_bindings)==15,'Native shop vendor count changed')
    for region,(prefix,actors) in REGIONS.items():
        for actor in actors:
            private='Component/ShopParam/LongshotAP_'+actor+'.game__component__ShopParam.bgyml'
            rel='Pack/Actor/'+actor+'.pack.zs';raw=read_original(rel,PACKS[rel]);files=parse_sarc(raw)
            own='Actor/'+actor+'.engine__actor__ActorParam.bgyml'
            ownroot,meta=loads(files[own]);current=ownroot
            seen=set()
            while 'ShopRef' not in current.get('Components',{}):
                parent=current.get('$parent','').removeprefix('Work/').removesuffix('.gyml')+'.bgyml'
                require(parent in files and parent not in seen,'Cannot resolve vendor ShopRef')
                seen.add(parent);current=loads(files[parent])[0]
            old=current['Components']['ShopRef'].removeprefix('?')
            replacement=stock_table(files[old],groups[region],pouch,{i:name_for(region,i) for i in range(8)})
            # Variants use the same AP slots/prices but retain their own camera
            # and focus fields. Private names avoid cross-shop resource caching.
            changed=copy.deepcopy(ownroot);changed.setdefault('Components',{})['ShopRef']='?'+private
            new_actor=dumps(changed,**meta)
            changes[rel]=replace_pack_members(raw,{own:new_actor},{private:replacement})
            growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
            growth[own]=len(new_actor)-len(files[own])
            old_budget=sizes.get(binascii.crc32(old.encode()))
            require(old_budget is not None,'Missing original shop component budget')
            # patch_sizes adds 4096: reserve at least original native allocation
            # plus growth and headroom, rather than using serialized bytes alone.
            added[private]=max(added.get(private,0),old_budget+max(len(replacement)-len(files[old]),0)+65536)
            bindings.append(dict(region=region,actor=actor,component=private))
    from .shop_requirements import patch_flow,expression
    for pattern,patch in [('EventFlow/DisplayShop.bfevfl.zs',patch_flow),
                          ('GameData/GameDataList.Product.*.byml.zs',expression)]:
        paths=list(root.glob(pattern))
        if not paths and pattern.startswith('EventFlow/'):paths=list(root.glob('Event/'+pattern))
        require(len(paths)==1,'Missing native shop requirement resource: '+pattern)
        rel=paths[0].relative_to(root).as_posix()
        # The fingerprint is stored using the canonical EventFlow path.
        expected=SOURCES[rel.removeprefix('Event/')]
        raw=read_original(rel,expected);changed=patch(raw)
        changes[rel]=changed
        if len(changed)!=len(raw):growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
    changes[table_rel]=patch_sizes(table,growth,added)
    hashes[table_rel]=hashlib.sha256(original_table).hexdigest()
    packed={rel:reader.zstd.ZstdCompressor(level=10).compress(raw) for rel,raw in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Shop compression mismatch')
    outputs.update(packed);inputs.update(hashes)
    return dict(ordinary_slots=64,vendors=bindings,shelf_instances=map_bindings,private_shelves=64,paid_ap_checks_supported=False,
                runtime_verified=False,resource_growth=growth)
