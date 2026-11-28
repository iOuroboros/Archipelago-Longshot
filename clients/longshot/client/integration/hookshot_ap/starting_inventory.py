"""Native new-save inventory via the game's own pouch initialization sequence.

This is deliberately not a ReceivedItems handler. It never applies a startup
loadout on reconnect/load, and it does not make the incomplete world installable.
Unimplemented starting items are reported, never dropped or replaced by filler.
"""
import hashlib
from pathlib import Path
import struct
from .access_contract import require
from .starting_contract import validate_starting

SEQUENCE='Sequence/SetPouchAndStatusForGameStart.module.ainb'
DIRECT={
    'Kokiri Sword':'Item_Sword_Kokiri', 'Master Sword':'Weapon_Sword_Master',
    "Giant's Knife":'Item_Sword_Giant', "Biggoron's Sword":'Item_Sword_Biggoron',
    'Deku Shield':'Weapon_Shield_Deku', 'Hylian Shield':'Weapon_Shield_Hylian',
    'Mirror Shield':'Item_Shield_Mirror', 'Goron Tunic':'Obj_Armor_Goron', 'Zora Tunic':'Obj_Armor_Zora',
    'Iron Boots':'Item_HeavyBoot', 'Hover Boots':'Item_HoverBoot', 'Boomerang':'Item_Boomerang',
    'Lens of Truth':'Item_GlassTruth', 'Megaton Hammer':'Item_Hammer', 'Stone of Agony':'Item_AgonyStone',
    "Din's Fire":'Item_DinFire', "Farore's Wind":'Item_FaroreWind', "Nayru's Love":'Item_NayruLove',
    'Fire Arrows':'Item_Arrow_Fire', 'Ice Arrows':'Item_Arrow_Ice', 'Light Arrows':'Item_Arrow_Light',
    'Gerudo Membership Card':'Item_Token_Gerudo', 'Double Defense':'Item_FairyBless_DefenseDouble',
    "Zelda's Lullaby":'Item_Melody_ZeldaLullaby', "Epona's Song":'Item_Melody_EponaSong',
    "Saria's Song":'Item_Melody_SariaSong', "Sun's Song":'Item_Melody_SunSong',
    'Song of Time':'Item_Melody_TimeSong', 'Song of Storms':'Item_Melody_StormSong',
    'Minuet of Forest':'Item_Melody_ForestMinuet', 'Bolero of Fire':'Item_Melody_FireBolero',
    'Serenade of Water':'Item_Melody_WaterSerenade', 'Requiem of Spirit':'Item_Melody_SpiritRequiem',
    'Nocturne of Shadow':'Item_Melody_ShadowNocturne', 'Prelude of Light':'Item_Melody_LightPrelude',
    'Weird Egg':'Item_WeirdEgg', "Zelda's Letter":'Item_ZeldaLetter',
    'Pocket Egg':'Item_PocketEgg', 'Cojiro':'Item_CojiroCucco', 'Odd Mushroom':'Item_OddMushroom',
    'Odd Potion':'Item_OddPowder', "Poacher's Saw":'Item_PoacherSaw',
    "Broken Goron's Sword":'Item_BrokenSword', 'Prescription':'Item_Prescription',
    'Eyeball Frog':'Item_EyeballFrog', "World's Finest Eyedrops":'Item_EyeDrop', 'Claim Check':'Item_ClaimCheck',
}
PROGRESSIVE={
    'Progressive Hookshot':('Item_Hookshot','Item_Longshot'),
    'Strength Upgrade':('Item_Gauntlet_Goron','Item_Gauntlet_Silver','Item_Gauntlet_Gold'),
    'Progressive Bomb Bag':('Item_BombBag_Small','Item_BombBag_Medium','Item_BombBag_Large'),
    'Progressive Bow':('Item_Range_Bow','Item_Quiver_Medium','Item_Quiver_Large'),
    'Progressive Slingshot':('Item_Range_SlingShot','Item_BulletBag_Medium','Item_BulletBag_Large'),
    'Progressive Wallet':(None,'Item_Wallet_Medium','Item_Wallet_Large'),
    'Progressive Scale':(None,'Item_Scale_Silver','Item_Scale_Gold'),
    'Progressive Nut Capacity':('Item_NutBag_Small','Item_NutBag_Medium','Item_NutBag_Large'),
    'Progressive Stick Capacity':('Item_StickBag_Small','Item_StickBag_Medium','Item_StickBag_Large'),
    'Progressive Magic Meter':('Item_FairyBless_MP','Item_FairyBless_MPDouble'),
    'Progressive Ocarina':('Item_Ocarina_Fairy','Item_Ocarina_Time'),
}


def resolve(start, options):
    from .dungeon_items import starting_values
    pushes=[];pending=[]
    _,dungeon_items=starting_values(start['items'])
    # Child wallet/swimming are native defaults. Removing those abilities needs
    # gameplay hooks; do not pretend a missing IsGet flag removes them.
    for option in ('shuffle_childs_wallet','shuffle_swim'):
        if options.get(option):pending.append(option+': native default ability removal is not implemented')
    for row in start['items']:
        name,count=row['item'],row['count']
        if name in dungeon_items:continue
        if name in PROGRESSIVE:
            levels=PROGRESSIVE[name]
            if count>len(levels):pending.append(name+': unsupported progressive level '+str(count));continue
            pushes.extend((actor,1) for actor in levels[:count] if actor)
        elif name in DIRECT and count==1:
            pushes.append((DIRECT[name],1))
        else:pending.append(name+': native starting-item adapter pending')
    if options.get('full_wallets'):
        from .wallet_refills import CAPACITIES
        level=next((r['count'] for r in start['items'] if r['item']=='Progressive Wallet'),1)
        if level<=3:
            # Native quantity grant clamps to the active wallet. Run after world
            # initialization and all starting upgrades, not on save load.
            pushes.append(('Obj_Rupee_Green',tuple(CAPACITIES.values())[max(level,1)-1]))
    # Capacities precede usable items; magic is separate from spells/arrows.
    def priority(push):
        actor=push[0]
        return 0 if any(s in actor for s in ('Bag_','Wallet_','FairyBless_MP')) else 1
    pushes.sort(key=priority)
    return pushes,pending


def patch_sequence(original, pushes, hearts):
    from ainb import Ainb
    from ainbedit import add_push_to_pouch, summary, Layout, u32
    require(type(hearts) is int and 1<=hearts<=20,'Invalid startup health')
    a=Ainb(original)
    require(a.n_nodes==17 and a.n_commands==1,'Startup sequence layout changed')
    out=bytearray(original)
    for index,field in ((4,'Life'),(5,'MaxLife')):
        n=a.node(index);ins={x['name']:x for x in n['inputs']}
        require(n['name']=='SeqOneShotSetGameDataInt' and ins['GameDataName']['value']==field
                and ins['Value']['src']==(-1,0) and ins['Value']['value']==12,'Startup health initializer changed')
        struct.pack_into('<i',out,ins['Value']['entry']+12,hearts*4)
    health=bytes(out)
    paths=[('Work/Actor/'+actor+'.engine__actor__ActorParam.gyml',count) for actor,count in pushes]
    # Root order is defaults, menu, health/magic reset, world initialization,
    # equipment sync, tutorial timing. New pushes must follow the reset rather
    # than the default wallet's nested sequence, or starting magic is lost.
    before=summary(health)
    require(before[0][4]==[(i,'') for i in (1,15,2,6,14,16)],'Startup execution order changed')
    require(before[1][4]==[(i,'') for i in (7,8,12,13)],'Native starter inventory changed')
    out=health
    for actor,count in paths:out,_=add_push_to_pouch(out,actor,count,parent=0)
    if paths:
        layout=Layout(out);body=layout.body(0);pairs,total=layout.links(0)
        require(pairs[2][0]==total==6+len(paths),'Startup root link type changed')
        positions=[u32(out,body+0xa4+4*i) for i in range(total)]
        order=[1,15,2,6,*range(17,17+len(paths)),14,16]
        changed=bytearray(out)
        for pos,index in zip(positions,order):struct.pack_into('<I',changed,pos,index)
        out=bytes(changed)
    after=summary(out)
    require(len(after)==17+len(paths),'Incorrect startup grant count')
    for i in range(17):
        if i==0:
            require(after[i][:4]==before[i][:4] and after[i][4]==[(n,'') for n in
                    [1,15,2,6,*range(17,17+len(paths)),14,16]],'Startup root ordering changed')
        else:require(after[i]==before[i],'Unrelated startup node changed: '+str(i))
    for (actor,count),node in zip(paths,after[17:]):
        require(node[0]=='SeqOneShotPushToPouch' and not node[4] and
                {(x[0],x[1]):x[4] for x in node[1] if x[2][0]<0}==
                {('int','Num'):count,('string','ActorName'):actor},'Incorrect startup native grant')
    return out


def compile_starting(romfs,reader,outputs,inputs,plan):
    from .chest_marker import patch_sizes
    from .starting_sources import SOURCES
    from bymlw import loads
    start=validate_starting(plan);pushes,pending=resolve(start,plan['options'])
    if 'full_wallets' in plan['options']:
        v=plan['options']['full_wallets']
        require(type(v) is int and v in (0,1) and type(plan['slot_data'].get('full_wallets')) is int and
                plan['slot_data']['full_wallets']==v,'Starting full-wallet option/server mismatch')
    meta=dict(starting=start,pending=pending,compiled=False,runtime_verified=False,
              new_save_only=True,save_binding_required=True,received_item_replay=False,
              dependencies_pending=['Full-world save identity and gameplay validation'])
    for option in ('start_with_stick_ammo','start_with_nut_ammo'):
        if plan['options'].get(option):pending.append(option+': native starting-ammo quantity adapter pending')
    # No partial starting inventory: a missing key or ability must block the
    # whole loadout, even though supported mappings can be tested separately.
    if pending:return meta
    root=Path(romfs)
    raw=(root/SEQUENCE).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SOURCES[SEQUENCE],'Unsupported startup sequence')
    require(SEQUENCE not in outputs or outputs[SEQUENCE]==raw,'Unrecognized existing startup overlay')
    table='RSDB/PouchActorInfo.Product.111.rstbl.byml.zs'
    original=reader.decompress((root/table).read_bytes())
    require(hashlib.sha256(original).hexdigest()==SOURCES[table],'Unsupported pouch metadata')
    rows={r['__RowId']:r for r in loads(reader.decompress(outputs.get(table,(root/table).read_bytes())))[0]}
    for actor,_ in pushes:
        require(actor in rows and (root/('Pack/Actor/'+actor+'.pack.zs')).is_file(),'Missing native starting actor: '+actor)
        require(not (rows[actor].get('ExpansionAvility')=='MPMaxUP' and 'FairyBless' not in actor),
                'Apply independent magic rules before starting inventory')
    modified=patch_sequence(raw,pushes,start['hearts'])
    from .dungeon_items import starting_values,patch_defaults
    dungeon_values,_=starting_values(start['items'])
    changes={SEQUENCE:modified};growth={SEQUENCE:len(modified)-len(raw)}
    hashes={SEQUENCE:SOURCES[SEQUENCE],table:SOURCES[table]}
    if dungeon_values:
        paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs'))
        require(len(paths)==1,'Missing starting dungeon state')
        gd=paths[0].relative_to(root).as_posix();original_gd=reader.decompress(paths[0].read_bytes())
        require(hashlib.sha256(original_gd).hexdigest()==SOURCES['GameData'],'Unsupported starting dungeon state')
        current=reader.decompress(outputs.get(gd,paths[0].read_bytes()))
        changes[gd]=patch_defaults(current,dungeon_values)
        growth[gd.removesuffix('.zs')]=len(changes[gd])-len(current)
        hashes[gd]=SOURCES['GameData']
    tables=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables)==1,'Missing startup resource table')
    rel=tables[0].relative_to(root).as_posix();budget=reader.decompress(outputs.get(rel,tables[0].read_bytes()))
    changes[rel]=patch_sizes(budget,growth,{})
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) if k.endswith('.zs') else v for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Startup compression failed')
    staged_outputs={**outputs,**packed};staged_inputs={**inputs,**hashes}
    staged_inputs[rel]=hashlib.sha256(reader.decompress(tables[0].read_bytes())).hexdigest()
    if start['age']==1:
        from .adult_start import compile_adult_start
        meta['adult_start']=compile_adult_start(romfs,reader,staged_outputs,staged_inputs,plan)
    # The adult map, arrival, saved defaults and inventory publish together.
    outputs.update(staged_outputs);inputs.update(staged_inputs)
    meta.update(compiled=True,pushes=[dict(actor=a,count=n) for a,n in pushes],
                dungeon_defaults=dungeon_values,health_units=start['hearts']*4)
    return meta
