"""Compile exact scripted AP placements into isolated native asset output.

Not an installer: full-world receipt reporting, save enrollment, shops and
physical pickups still need their own adapters. Missing coverage is explicit.
"""
import hashlib
from collections import defaultdict
from pathlib import Path
from .access_contract import require
from .reward_contract import validate_rewards
from .reward_bindings import BINDINGS
from .reward_events import patch_event_rewards
from .starting_inventory import DIRECT

BOTTLES = {
    'Empty Bottle': 'Item_Bottle',
    'Bottle with Milk': 'Item_Bottle_Milk',
    'Bottle with Red Potion': 'Item_Bottle_RedPotion',
    'Bottle with Green Potion': 'Item_Bottle_GreenPotion',
    'Bottle with Blue Potion': 'Item_Bottle_BluePotion',
    'Bottle with Fairy': 'Item_Bottle_Fairy',
    'Bottle with Fish': 'Item_Bottle_Fish',
    'Bottle with Blue Fire': 'Item_Bottle_BlueFire',
    'Bottle with Bugs': 'Item_Bottle_Bug',
    'Bottle with Poe': 'Item_Bottle_Poe',
    "Bottle with Ruto's Letter": 'Item_Bottle_Letter',
    'Bottle with Big Poe': 'Item_Bottle_BigPoe',
}

ACTORS={**DIRECT, **BOTTLES,
 'Green Rupee':'Obj_Rupee_Green','Blue Rupee':'Obj_Rupee_Blue','Red Rupee':'Obj_Rupee_Red',
 'Purple Rupee':'Obj_Rupee_Purple','Huge Rupee':'Obj_Rupee_Gold',
 'Recovery Heart':'Obj_Heart','Piece of Heart':'Obj_Heart_Piece','Piece of Heart (WINNER)':'Obj_Heart_Piece','Heart Container':'Obj_Heart_Container',
 'Gold Skulltula Token':'Obj_Token_Gold',
 "Kokiri's Emerald":'Item_Stone_Forest',"Goron's Ruby":'Item_Stone_Fire',"Zora's Sapphire":'Item_Stone_Water',
 **{n+' Medallion':'Item_Medal_'+n for n in ('Light','Forest','Fire','Water','Shadow','Spirit')},
}


def resolve_reward(item,local):
    from .collection_effects import native_reward,reward_amount
    return (native_reward(item),reward_amount(item)) if local else (None,1)


def receipt(plan,row):
    # Different seed, recipient or price produces different save fields. This is
    # not sufficient save enrollment by itself; the runtime still needs a binding.
    name='LongshotAP_Reward_'+plan['native_rewards']['placements_sha256'][:24]+'_'+str(row['id'])
    return dict(flag=name,expression=name+'_Exp')


def compile_events(romfs,reader,outputs,inputs,plan):
    from .reward_sources import SOURCES
    from .chest_marker import patch_sizes
    from hashes import murmur3
    from .dungeon_items import reward as dungeon_reward
    from .collection_effects import validate_effect_fields
    validate_rewards(plan)
    from .ocarina_shuffle import PLAY, enabled
    shuffle_ocarinas = enabled(plan)
    root=Path(romfs);grouped=defaultdict(list);compiled=[];pending=[];changes={};growth={};source_hashes={}
    def source(name):
        rel='EventFlow/'+name+'.bfevfl.zs'
        path=root/rel
        if not path.exists():rel='Event/'+rel;path=root/rel
        raw=reader.decompress(path.read_bytes())
        require(hashlib.sha256(raw).hexdigest()==SOURCES[rel.removeprefix('Event/')], 'Unsupported reward event: '+name)
        source_hashes[rel]=hashlib.sha256(raw).hexdigest()
        return rel,reader.decompress(outputs.get(rel,path.read_bytes()))
    for row in plan['placements']:
        binding=BINDINGS.get(row['location'])
        if not binding:
            pending.append(dict(location=row['location'],reason='native collection binding pending'));continue
        local=row['recipient']==plan['slot']
        try:effect,amount=resolve_reward(row['item'],local)
        except ValueError as error:
            pending.append(dict(location=row['location'],item=row['item'],reason=str(error)));continue
        rec=receipt(plan,row)
        rec['intent']=rec['flag']+'_Intent'
        for site in binding['sites']:
            site=dict(site) if isinstance(site,dict) else dict(zip(('flow','event','vanilla'),site))
            flow=site.pop('flow')
            grouped[flow].append(dict(**site,actor=effect,amount=amount,**rec))
        compiled.append(dict(**row,category=binding['category'],**rec,hash=murmur3(rec['flag'].encode()),
                             delivery='native_local' if local else 'remote_check_only',runtime_verified=False))
    from .quest_skips import selected, MASK_SHOP
    masks = selected(plan, 'complete_mask_quest')
    scarecrow = selected(plan, 'skip_scarecrows_song')
    if masks:
        grouped.setdefault(MASK_SHOP, [])
    if shuffle_ocarinas or scarecrow:
        grouped.setdefault(PLAY, [])
    if not grouped:return dict(compiled=[],pending=pending,runtime_verified=False,native_installable=False)
    _,pouch=source('GetPouchContent');_,setter=source('Defeat_Ganon')
    _,query_data=source('DisplayShop')
    routes={}
    for flow,bindings in grouped.items():
        rel,raw=source(flow);changed,route=patch_event_rewards(raw,bindings,pouch,setter,query_data=query_data,shuffle_ocarinas=shuffle_ocarinas,auto_summon=scarecrow and flow==PLAY,complete_masks=masks and flow==MASK_SHOP)
        changes[rel]=changed;routes[rel]=route
        growth[('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')]=len(changed)-len(raw)
    from .temple_rewards import compile_temple
    temple = compile_temple(root,reader,outputs,changes,growth,source_hashes,plan,compiled,pouch,setter,query_data)
    paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs'))
    require(len(paths)==1,'Missing GameData for reward receipts')
    rel=paths[0].relative_to(root).as_posix();raw=reader.decompress(outputs.get(rel,paths[0].read_bytes()))
    from .reward_receipts import add_receipts
    validate_effect_fields(raw,[b['actor'] for bindings in grouped.values() for b in bindings])
    marks=compiled+[dict(flag=r['intent'],expression=r['intent']+'_Exp',hash=murmur3(r['intent'].encode()))
                    for r in compiled if 'intent' in r]
    changed=add_receipts(raw,marks)
    changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
    source_hashes[rel]=hashlib.sha256(reader.decompress(paths[0].read_bytes())).hexdigest()
    tables=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'));require(len(tables)==1,'Missing resource budget')
    rel=tables[0].relative_to(root).as_posix();raw=reader.decompress(outputs.get(rel,tables[0].read_bytes()))
    changes[rel]=patch_sizes(raw,growth,{})
    source_hashes[rel]=hashlib.sha256(reader.decompress(tables[0].read_bytes())).hexdigest()
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Reward compression mismatch')
    outputs.update(packed);inputs.update(source_hashes)
    return dict(compiled=compiled,pending=pending,routes=routes,temple=temple,resource_growth=growth,
                runtime_verified=False,native_installable=False,
                requires=['full-world save binding','saved check reporting','native item-effect verification',
                          'general remote delivery receipts','presentation and story-state validation'])
