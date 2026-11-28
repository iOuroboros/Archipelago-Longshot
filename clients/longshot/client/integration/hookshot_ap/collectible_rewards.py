"""Placement-driven pot, Golden Skulltula and boss-heart pickup compiler.

Reviewed physical bindings are separate from reward types. The four legacy pot
names are NOT aliases for SoH's indoor pots; unmatched SoH names stay pending.
Does not modify the passed nineteen-check pilot or install development assets.
"""
import binascii
import copy
import hashlib
import json
import struct
from pathlib import Path
from .access_contract import require
from .reward_contract import validate_rewards
from .reward_compiler import receipt
from .collection_effects import native_reward,reward_amount,validate_effect_fields
from .collectible_packs import clone_pickup,clone_skulltula,clone_table


def bindings():
    from .deku_data import LOCATIONS
    from .forest_overlay import MAPS
    result=json.loads(Path(__file__).with_name('boss_heart_bindings.json').read_text())
    for name,s in LOCATIONS.items():
        if s['category'] not in ('pot','gold_skulltula'):continue
        rel=('Banc/KokiriForest/KokiriForest_Child_Dynamic.bcett.byml.zs' if s['category']=='pot'
             else 'Banc/InsideTheDekuTree/InsideTheDekuTree_Static.bcett.byml.zs')
        result[name]=dict(category=s['category'],map=rel,map_sha256=MAPS[rel][1],actor_hash=s['actor'],vanilla=s['vanilla'])
    variants=json.loads(Path(__file__).with_name('pot_age_bindings.json').read_text())
    for name,instances in variants.items():
        require(name in result and result[name]['category']=='pot','Unknown pot age binding')
        result[name]['variants']=instances
    extra=json.loads(Path(__file__).with_name('collection_bindings.json').read_text())
    require(not set(extra)&set(result),'Duplicate collection binding')
    result.update(extra)
    native=json.loads(Path(__file__).with_name('native_beehive_bindings.json').read_text())
    require(not set(native)&set(result),'Duplicate native hive binding')
    result.update(native)
    field=json.loads(Path(__file__).with_name('field_location_bindings.json').read_text())
    require(not set(field)&set(result),'Duplicate field location binding')
    result.update(field)
    loose=json.loads(Path(__file__).with_name('remake_freestanding_bindings.json').read_text())
    require(not set(loose)&set(result),'Duplicate freestanding pickup')
    result.update(loose)
    skulls=json.loads(Path(__file__).with_name('remake_skull_bindings.json').read_text())
    require(not set(skulls)&set(result),'Duplicate remake Skulltula name')
    result.update(skulls)
    remake=json.loads(Path(__file__).with_name('remake_pot_bindings.json').read_text())
    require(not set(remake)&set(result),'Duplicate remake pot name')
    result.update(remake)
    breaks=json.loads(Path(__file__).with_name('field_breakables.json').read_text())
    require(not breaks.keys() & result.keys(),'Duplicate adult breakable')
    result.update(breaks)
    occupied={}
    for name,source in result.items():
        for variant in [source,*source.get('variants',[])]:
            key=(variant['map'],variant.get('actor_hash',source['actor_hash']))
            require(key not in occupied,'Two AP locations share a physical actor: '+str(key))
            occupied[key]=name
    return result


def source_predicate(raw,original,expression,term):
    """Compose native spawn state without changing its reset/persistence policy."""
    from bymlw import loads
    from hashes import murmur3
    from .dungeon_gates import reads,tokens
    from .bridge_conditions import append_expression
    old=loads(original)[0]['Data'];new=loads(raw)[0]['Data'];added=[]
    for kind,name in reads(term):
        require(kind=='Bool','Only Boolean source gates are supported')
        h=murmur3(name.encode());before=[r for r in old['Bool'] if r['Hash']==h]
        after=[r for r in new['Bool'] if r['Hash']==h]
        require(len(after)==1,'Missing collection source predicate field: '+name)
        if before:require(len(before)==1 and before==after,'Native source predicate field changed: '+name)
        else:added.append(name) # append_expression strictly validates AP saved flags.
    return append_expression(raw,expression,tokens(term),added)


def compile_collectibles(romfs,reader,outputs,inputs,plan,*,refill_pots=False):
    from hashes import murmur3
    from reader import parse_sarc
    from bymlw import loads,dumps
    from .collectible_sources import SOURCES
    from .reward_receipts import add_receipts
    from .shop_shelves import TABLES
    from .chest_marker import patch_sizes
    validate_rewards(plan);root=Path(romfs);known=bindings();selected=[];pending=[];marks=[]
    for row in plan['placements']:
        if row['location'] not in known:continue
        spec=known[row['location']];local=row['recipient']==plan['slot']
        try:effect=native_reward(row['item']) if local else None
        except ValueError as e:
            pending.append(dict(location=row['location'],item=row['item'],reason=str(e)));continue
        rec=receipt(plan,row);intent=rec['flag']+'_Intent'
        compiled=dict(**row,**rec,intent=intent,actor=effect,amount=reward_amount(row['item']),
                      category=spec['category'],delivery='native_local' if local else 'remote_check_only',runtime_verified=False)
        if 'native_completion' in spec:
            require(spec['actor_type']=='Obj_Dungeon_SmallKey_GerudoFortress_04' and
                    spec['native_completion']=='IsGet_SmallKey_GerudoFortress.SmallKey04',
                    'Unknown native collection marker')
            compiled['source_completion']=spec['native_completion']
        selected.append((spec,compiled))
        marks.extend([dict(**rec,hash=murmur3(rec['flag'].encode())),
                      dict(flag=intent,expression=intent+'_Exp',hash=murmur3(intent.encode()))])
    if not selected:return dict(compiled=[],pending=pending,runtime_verified=False,native_installable=False)
    changes={};growth={};added={};hashes={};actors=[];routes={}
    def read(rel,expected=None):
        original=reader.decompress((root/rel).read_bytes());expected=expected or SOURCES[rel]
        require(hashlib.sha256(original).hexdigest()==expected,'Collection resource changed: '+rel)
        hashes[rel]=expected
        return reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    paths=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'));require(len(paths)==1,'Missing collection budgets')
    table_rel=paths[0].relative_to(root).as_posix();table=reader.decompress(outputs.get(table_rel,paths[0].read_bytes()))
    hashes[table_rel]=hashlib.sha256(reader.decompress(paths[0].read_bytes())).hexdigest()
    count=struct.unpack_from('<I',table,14)[0];sizes=dict(struct.unpack_from('<II',table,22+8*i) for i in range(count))
    heart=read('Pack/Actor/Obj_Heart.pack.zs');token=read('Pack/Actor/Obj_Token_Gold.pack.zs')
    enemy=read('Pack/Actor/Enemy_Skulltula_Gold.pack.zs')
    donor=parse_sarc(read('Pack/Actor/Npc_Kokiri_003_Adult.pack.zs'))['AI/NpcKokiri.event.root.ainb']
    query=parse_sarc(read('Pack/Actor/Npc_Navi.pack.zs'))['AI/Navi.utility.root.ainb']
    dungeon_donor=(parse_sarc(read('Pack/Actor/GameDataActor.pack.zs'))['AI/GameDataActor.event.root.ainb']
                   if any(isinstance(row['actor'],dict) for _,row in selected) else None)
    reserved_crcs=set(sizes)
    width,_,named=struct.unpack_from('<III',table,10)
    named_start=22+8*count
    for i in range(named):
        offset=named_start+i*(width+4)
        reserved_crcs.add(binascii.crc32(table[offset:offset+width].split(b'\0',1)[0]))

    def allocate_pack(base_name, source, original, clone):
        # The native resource budget table keys paths by CRC32. Keep all
        # existing paths and deterministically rename only a colliding clone.
        for attempt in range(256):
            name=base_name if not attempt else f'{base_name}_{attempt}'
            changed,allocs,route=clone(name)
            paths=['Pack/Actor/'+name+'.pack',*allocs]
            keys={binascii.crc32(path.encode()) for path in paths}
            if len(keys)!=len(paths) or not keys.isdisjoint(reserved_crcs):
                continue
            new_pack(name,source,original,changed,allocs)
            reserved_crcs.update(keys)
            return name,route
        raise ValueError('Could not allocate distinct native resource paths for '+base_name)

    def new_pack(name,source,original,changed,allocs):
        rel='Pack/Actor/'+name+'.pack.zs';source_rel='Pack/Actor/'+source+'.pack'
        require(rel not in outputs and not (root/rel).exists() and rel not in changes,'Collection pack collision')
        base=sizes.get(binascii.crc32(source_rel.encode()));require(base is not None,'Missing collection pack budget')
        added[rel.removesuffix('.zs')]=base+max(len(changed)-len(original),0)+131072;changes[rel]=changed
        files=parse_sarc(changed)
        for new,(old,old_size) in allocs.items():
            base=sizes.get(binascii.crc32(old.encode()));require(base is not None,'Missing collection component budget: '+old)
            added[new]=base+max(len(files[new])-old_size,0)+65536
    monitored={}; signals={}; private_graphs={}
    pot_writer = None
    if any(spec.get('scripted_pot') for spec,_ in selected):
        from .scripted_pots import COW,COW_SHA,clone_pot
        pot_writer=parse_sarc(read(COW,COW_SHA))['AI/Animal_Cow.event.root.ainb']
    tree_donor = None
    if any(spec['category']=='tree' for spec,_ in selected):
        from .tree_fall import DONOR, DONOR_HASH, falling_pack
        tree_donor=read(DONOR,DONOR_HASH)
    maps={};refills={};presences={};original_actors={}
    for spec,row in selected:
        suffix=plan['native_rewards']['placements_sha256'][:12]+'_'+str(row['id'])
        skull=spec['category']=='gold_skulltula'
        carrier=row
        if spec.get('dream'):
            row['deferred_until_waking']=True
            queued=row['flag']+'_Queued'
            carrier=dict(row,actor=None,amount=1,flag=queued,intent=queued+'_Intent')
            for flagname in (queued,queued+'_Intent'):
                signals[flagname]=dict(flag=flagname,expression=flagname+'_Exp',hash=murmur3(flagname.encode()))
        def build_pickup(name):
            packed,allocations,route=clone_pickup(token,heart,token,donor,query,'Obj_Token_Gold',name,carrier,dungeon_donor=dungeon_donor)
            if spec['category']=='tree':
                packed=falling_pack(packed,tree_donor,name)
            return packed,allocations,route
        pickup,route=allocate_pack('Obj_LongshotAP_'+suffix,'Obj_Token_Gold',token,build_pickup)
        actors.append((pickup,'Obj_Token_Gold',True))
        routes[row['location']]=route
        enemy_name=None
        if skull:
            def build_enemy(name):
                changed,allocs=clone_skulltula(enemy,name,pickup)
                return changed,allocs,None
            enemy_name,_=allocate_pack('Enemy_LongshotAP_'+suffix,'Enemy_Skulltula_Gold',enemy,build_enemy)
            actors.append((enemy_name,'Enemy_Skulltula_Gold',False))
        source_spec=spec
        for instance in [source_spec,*source_spec.get('variants',[])]:
            spec={**source_spec,**instance}
            rel=spec['map']
            if rel not in maps:
                raw=read(rel,spec['map_sha256']);data,meta=loads(raw);maps[rel]=(raw,data,meta,copy.deepcopy(data),[])
            raw,data,meta,before,touched=maps[rel]
            if rel not in original_actors:
                snapshot=loads(reader.decompress((root/rel).read_bytes()))[0]
                original_actors[rel]={str(actor['Hash']):actor for actor in snapshot['Actors']}
            found=[a for a in data['Actors'] if str(a['Hash'])==spec['actor_hash']];require(len(found)==1,'Collection actor missing/ambiguous')
            if spec.get('scripted_pot'):
                a=found[0]
                original=original_actors[rel][spec['actor_hash']]
                require(a==original and a['Gyaml']==spec['actor_type'],'Controlled pot no longer matches its source')
                stock=read('Pack/Actor/'+a['Gyaml']+'.pack.zs',spec['source_pack_sha256'])
                old_type=a['Gyaml']
                old_drop=original.get('Dynamic',{})
                # Preserve every group/ice/reset link to this actor's original Hash.
                source_name, _ = allocate_pack('Obj_AP_Pot_'+suffix+'_'+str(a['Hash']),old_type,stock,
                    lambda n:clone_pot(stock,old_type,n,pot_writer,query,carrier['flag'],old_drop))
                actors.append((source_name,old_type,False))
                a['Gyaml']=source_name
                a.setdefault('Dynamic',{}).update(Drop__DropActor=pickup,Drop__DropTable='None')
                touched.append(a['Hash'])
                row.setdefault('instances',[]).append(dict(map=rel,actor_hash=spec['actor_hash'],stock_respawn=True))
                row.update(pickup=pickup,map=rel,actor_hash=spec['actor_hash'])
                continue
            observe=spec.get('observation')
            if observe:
                from .breakable_signals import place_pickup
                from .dungeon_gates import flag,negate,both
                require(found[0]['Gyaml']==spec['actor_type'],'Observed actor class changed')
                group,=[g for g in data['AiGroups'] if str(g['Hash'])==observe['group']]
                require(group['Logic']==observe['logic'],'Observed controller changed')
                references={ref.get('Path'):ref.get('Reference') for ref in group['References']}
                require(references.get(observe['paths'][0])==found[0]['Hash'],'Observed actor binding changed')
                seen=row['flag']+'_Activated'
                signals[seen]=dict(flag=seen,expression=seen+'_Exp',hash=murmur3(seen.encode()))
                presences[row['flag']+'_Spawn']=both(flag(seen),negate(flag(carrier['flag'])))
                monitors=monitored.setdefault((rel,str(group['Hash'])),[])
                for path in observe['paths']:
                    require(path in references,'Missing observer alias')
                    monitors.append((path,'IsShake' if row['category']=='tree' else 'Dead',seen))
                extra=place_pickup(data,found[0],row,pickup)
                refills.setdefault(rel,set()).add(extra)
                row.setdefault('instances',[]).append(dict(map=rel,actor_hash=spec['actor_hash'],observed=True))
                row.update(pickup=pickup,map=rel,actor_hash=spec['actor_hash'])
                continue
            if 'controller' in spec:
                # Preserve the exact native controller and its actor reference. It
                # owns boss defeat/spawn/warp timing, not AP item effects.
                controller=spec['controller'];raw_controller=(root/controller).read_bytes()
                require(hashlib.sha256(raw_controller).hexdigest()==spec['controller_sha256'] and
                        outputs.get(controller,raw_controller)==raw_controller,'Boss heart controller changed')
                hashes[controller]=spec['controller_sha256']
                owners=[g for g in data.get('AiGroups',[]) if
                        any(str(ref['Reference'])==spec['actor_hash'] for ref in g.get('References',[]))]
                require(len(owners)==1 and 'Logic/'+owners[0]['Logic'].split('/')[-1]+'b'==controller,
                        'Boss heart reference changed')
            a=found[0];pristine=original_actors[rel][spec['actor_hash']]
            require(a==pristine and a.get('Presence')==spec.get('presence'),'Collection target or native presence changed')
            if skull:
                require(a['Gyaml']=='Enemy_Skulltula_Gold','Skulltula mapping changed');a['Gyaml']=enemy_name
            elif spec['category'] in ('boss_heart','freestanding'):
                expected='Obj_Heart_Container' if spec['category']=='boss_heart' else spec['actor_type']
                loose_types={'Obj_Heart','Obj_Rupee_Blue','Obj_Rupee_Green','Obj_Rupee_Red','Obj_Rupee_Purple'}
                if expected in loose_types:
                    require(set(a)<= {'Dynamic','Gyaml','Hash','IsPhysicsStable','Phive','Rotate','Scale','SRTHash','Translate'}
                            and set(a.get('Dynamic',{}))<={'DefaultDungeonRoomIndex'} and
                            a.get('Phive')=={'Placement':{'ID':a['Hash']}} and
                            not any(ref.get('Reference')==a['Hash'] for group in data.get('AiGroups',[]) for ref in group.get('References',[])) and
                            not any(link.get('Dst')==a['Hash'] for other in data['Actors'] for link in other.get('Links',[])),
                            'Freestanding pickup belongs to a special interaction')
                require(expected in loose_types or expected in ('Obj_Heart_Container','Obj_Heart_Piece','Obj_GerudoValley_Heart_Piece','Obj_Bottle_Letter','Obj_Dungeon_SmallKey','Obj_Dungeon_SmallKey_GerudoFortress_04'),'Unsupported direct pickup class')
                require(a['Gyaml']==expected,'Direct pickup class changed')
                if 'native_completion' in spec:
                    read('Pack/Actor/'+expected+'.pack.zs',spec['source_pack_sha256'])
                a['Gyaml']=pickup
            else:
                from .pot_refills import reward_source
                require(a['Gyaml']==spec.get('actor_type','Obj_Pot_A_01'),'Breakable source type changed')
                if 'vanilla' in spec:require(a.get('Dynamic',{}).get('Drop__DropActor')==spec['vanilla'],'Pot mapping changed')
                if spec.get('source_pack_sha256'):read('Pack/Actor/'+a['Gyaml']+'.pack.zs',spec['source_pack_sha256'])
                require(not any(str(ref.get('Reference'))==spec['actor_hash'] for g in data.get('AiGroups',[]) for ref in g.get('References',[])),'Linked source requires a dedicated controller adapter')
                if spec['category'] in ('grass','crate','tree'):
                    resetting=[]
                    for other in data['Actors']:
                        for link in other.get('Links',[]):
                            if link.get('Dst')!=a['Hash']:
                                continue
                            require(other['Gyaml']=='SupplyItemResetSystemActor' and link['Name']=='Reference'
                                    and str(other['Hash']) in spec.get('reset_sources',[]),'Unexpected breakable controller')
                            resetting.append((other,link))
                    require({str(owner['Hash']) for owner,_ in resetting}==set(spec.get('reset_sources',[])),
                            'Missing native supply reset link')
                    if spec['category']=='grass':
                        stump=original_actors[rel][spec['stump_hash']]
                        require(stump['Gyaml']=='Obj_Plant_Grass_A_04' and
                                pristine.get('Links')==[dict(Src=a['Hash'],Dst=stump['Hash'],Name='Reference',Gyaml='Reference')],
                                'Grass stump reference changed')
                if refill_pots:
                    from .pot_refills import fallback_pot
                    used={int(x['Hash']) for x in data['Actors']}
                    fallback=fallback_pot(pristine,row['flag'],used)
                    data['Actors'].append(fallback)
                    if spec['category'] in ('grass','crate','tree'):
                        for owner,link in resetting:
                            owner['Links'].append(dict(link,Dst=fallback['Hash']))
                            touched.append(owner['Hash'])
                    refills.setdefault(rel,set()).add(fallback['Hash'])
                replaced=reward_source(pristine,pickup);a.clear();a.update(replaced)
            # Pot/enemy sources are separate from their pickup, so intent can hide
            # those sources immediately. A boss heart IS the pickup: hiding it at
            # intent could destroy it before its grant completes. Hide that actor
            # only after the receipt; its AI intent guard still rejects replay.
            presence=row['flag'] if spec['category'] in ('boss_heart','freestanding') else carrier['intent']
            if pristine.get('Presence'):
                original_presence=pristine['Presence'];expression=row['flag']+'_SourcePresence'
                require(original_presence.get('IsCheckLazy') is False,'Unreviewed lazy source presence')
                from .dungeon_gates import flag,negate,both
                old=flag(original_presence['FlagName'])
                term=both(negate(old) if original_presence['IsNegation'] else old,negate(flag(presence)))
                require(expression not in presences or presences[expression]==term,'Age variants have different source gates')
                presences[expression]=term
                a['Presence']=dict(FlagName=expression,IsCheckLazy=False,IsNegation=False)
            else:a['Presence']=dict(FlagName=presence,IsCheckLazy=False,IsNegation=True)
            touched.append(a['Hash'])
            row.setdefault('instances',[]).append(dict(map=rel,actor_hash=spec['actor_hash']))
            row.update(pickup=pickup,map=rel,actor_hash=spec['actor_hash'])
    for rel,(raw,data,meta,before,touched) in maps.items():
        original_paths={}
        for group in data.get('AiGroups',[]):
            watches=monitored.get((rel,str(group['Hash'])))
            if watches:
                from .breakable_signals import patch_group
                original_paths[group['Hash']]=group['Logic']
                name='AP_Watch_'+hashlib.sha256((rel+str(group['Hash'])).encode()).hexdigest()[:16]
                patch_group(root,group,watches,name,private_graphs,sizes,hashes)
        changed=dumps(data,**meta);decoded=loads(changed)[0];require(decoded==data,'Collection map roundtrip failed')
        for group in decoded.get('AiGroups',[]):
            if group['Hash'] in original_paths:group['Logic']=original_paths[group['Hash']]
        old={a['Hash']:a for a in before['Actors']}
        decoded['Actors']=[old[a['Hash']] if a['Hash'] in touched else a for a in decoded['Actors']
                           if a['Hash'] not in refills.get(rel,set())]
        require(decoded==before,'Unrelated collection map data changed')
        changes[rel]=changed;growth[rel.removesuffix('.zs')]=len(changed)-len(raw)
    for rel in TABLES:
        raw=read(rel);changes[rel]=clone_table(raw,rel,actors);growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    paths=list(root.glob('GameData/GameDataList.Product.*.byml.zs'));require(len(paths)==1,'Missing collection GameData')
    rel=paths[0].relative_to(root).as_posix();raw=reader.decompress(outputs.get(rel,paths[0].read_bytes()))
    hashes[rel]=hashlib.sha256(reader.decompress(paths[0].read_bytes())).hexdigest()
    validate_effect_fields(raw,[r['actor'] for _,r in selected])
    native_fields={r['source_completion'] for _,r in selected if 'source_completion' in r}
    if native_fields:
        flags={field['Hash']:field for field in loads(raw)[0]['Data']['Bool']}
        for field in native_fields:
            target=flags.get(murmur3(field.encode()),{})
            require(target.get('SaveFileIndex')==0 and target.get('ResetTypeValue')==8,
                    'Missing saved native collection marker: '+field)
    changes[rel]=add_receipts(raw,[*marks,*signals.values()])
    original_gd=reader.decompress(paths[0].read_bytes())
    for expression,term in presences.items():changes[rel]=source_predicate(changes[rel],original_gd,expression,term)
    growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    added.update({k:amount for k,(_,amount) in private_graphs.items()})
    changes[table_rel]=patch_sizes(table,growth,added)
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changes.items()}
    require(all(reader.decompress(packed[k])==v for k,v in changes.items()),'Collection compression failed')
    outputs.update(packed);outputs.update({k:raw for k,(raw,_) in private_graphs.items()});inputs.update(hashes)
    compiled = [row for _,row in selected]
    from .pot_respawn import compile_respawns
    refills_on_entry = compile_respawns(romfs,reader,outputs,compiled) if refill_pots else 0
    return dict(compiled=compiled,pending=pending,routes=routes, refills_on_entry=refills_on_entry,
        runtime_verified=False,native_installable=False,
        requires=['canonical carrier identity resolution','neutral carrier collection at full health','native effect and flag persistence tests',
                  'full-world save-bound check reporting','remaining SoH-to-native pot/Skulltula mappings',
                  'general remote delivery','intent reconciliation'])
