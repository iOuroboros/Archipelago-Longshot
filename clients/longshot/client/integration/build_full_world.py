"""Build a private full-logic Longshot world from a pinned local SoH source tree.

Reuse SoH's actual option classes, item pools, key fill, regions and age rules.
Generated plans deliberately carry native_installable=False until every selected
check/item/option has a reviewed Longshot binding. No SoH game client is shipped.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import zipfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

GAME='Longshot (Full Logic Development)'
PACKAGE='longshot_full'
ITEM_BASE=2110000000
LOCATION_BASE=2120000000
ROOT=Path(__file__).resolve().parent
EXTRA_COWS = [(100301,'LLR Stable North Cow','Lon_Lon_Ranch','LLR_STABLES'),
              (100302,'LLR Stable South Cow','Lon_Lon_Ranch','LLR_STABLES'),
              (100303,'GF Fortress Cow','Gerudo_Fortress','GF_HBA_RANGE')]


def remake_objects():
    records={}
    for filename in ('field_breakables.json','remake_pot_bindings.json','remake_skull_bindings.json','remake_freestanding_bindings.json'):
        new=json.loads((ROOT/'hookshot_ap'/filename).read_text())
        if records.keys() & new.keys():raise ValueError('Duplicate remake location')
        records.update(new)
    if len({s['reserved_id'] for s in records.values()})!=len(records):raise ValueError('Duplicate remake location ID')
    return records


def transform(text, relative):
    text=text.replace('Ship of Harkinian',GAME)
    # The original SoH world can coexist in the same multiworld: never overwrite
    # its CollectionState mixin fields or methods with Longshot's age state.
    text=re.sub(r'\b(_?)soh_',r'\1longshot_',text)
    if relative == 'location_access/dungeons/ganons_castle.py':
        entrance = '(Regions.GANONS_CASTLE_ESCAPE,\n'
        if text.count(entrance) != 1:
            raise ValueError("Ganondorf's exit rule changed upstream")
        text = text.replace(entrance, '(Regions.GANONS_ARENA if world.options.skip_ganon_castle_descent else Regions.GANONS_CASTLE_ESCAPE,\n')
    if relative=='__init__.py':
        text=text.replace('authors=["aMannus"]', 'authors=["Longshot AP contributors"]')
        tree=ast.parse(text);lines=text.splitlines(keepends=True)
        remove=[]
        for node in tree.body:
            if isinstance(node,ast.Expr) and isinstance(node.value,ast.Call):
                fn=node.value.func
                if isinstance(fn,ast.Attribute) and isinstance(fn.value,ast.Name) and fn.value.id=='components' and fn.attr=='append':
                    remove.append((node.lineno-1,node.end_lineno))
        if len(remove)!=1:raise ValueError('Upstream client registration changed; review port')
        for start,end in reversed(remove):del lines[start:end]
        text=''.join(lines)+'\n'+(ROOT/'full_world/extension.py').read_text()
        anchor='        create_filler_item_pool(self)'
        if text.count(anchor)!=1:raise ValueError('SoH filler boundary changed')
        text=text.replace(anchor,'        from .native_layout import prune_unbound\n        prune_unbound(self)\n'+anchor)
        fallback='            self.item_pool.extend(items)\n            self.multiworld.itempool.extend(items)'
        if text.count(fallback)!=1:raise ValueError('SoH restricted prefill fallback changed')
        text=text.replace(fallback,"            from Fill import FillError\n            raise FillError('Longshot could not place restricted items in their allowed locations: '+', '.join(item.name for item in items))")


    elif relative == 'location_access/root.py':
        anchor = '(Regions.TEMPLE_OF_TIME, lambda bundle: True_())'
        if text.count(anchor) != 1:
            raise ValueError('SoH adult spawn connection changed')
        text = text.replace(anchor, '(Regions.TOT_ENTRANCE if world.options.starting_age == "adult" else Regions.TEMPLE_OF_TIME, lambda bundle: True_())')
    elif relative=='Enums.py':
        anchor='class Locations(StrEnum):'
        if text.count(anchor)!=1:raise ValueError('SoH location enum changed')
        native_chests=json.loads((ROOT/'hookshot_ap/overworld_chest_bindings.json').read_text())
        extension=''.join(f"    LONGSHOT_CHEST_{v['generator']['id']} = {n!r}\n" for n,v in native_chests.items() if 'generator' in v)
        extension+=''.join(f"    LONGSHOT_SOURCE_{s['reserved_id']} = {n!r}\n" for n,s in remake_objects().items() if 'generator' in s)
        vendors=json.loads((ROOT/'hookshot_ap/vendor_sites.json').read_text())
        extension+=''.join(f"    LONGSHOT_VENDOR_{v['generator']['id']} = {n!r}\n" for n,v in vendors.items() if 'generator' in v)
        extension+=''.join(f'    LONGSHOT_COW_{idx} = {name!r}\n' for idx,name,_,_ in EXTRA_COWS)
        extension+=''.join(f'    LONGSHOT_KOKIRI_POT_{letter} = "KF Pot {letter}"\n' for letter in 'ABCD')
        text=text.replace(anchor,anchor+'\n'+extension+''.join(f'    LONGSHOT_KAK_HIVE_{i} = "Longshot Kak Beehive {i}"\n' for i in range(1,8)))
    elif relative=='Regions.py':
        anchor='    for region in all_regions:'
        if text.count(anchor)!=1:raise ValueError('SoH region registration changed')
        text=text.replace(anchor,'    from .native_layout import bind_native_rules\n    bind_native_rules(world)\n'+anchor)
        anchor='def place_locked_items(world: "SohWorld") -> None:\n'
        if text.count(anchor)!=1:raise ValueError('Dungeon key lock boundary changed')
        text=text.replace(anchor,anchor+'''    if world.options.small_key_shuffle == "own_dungeon":
        place_from_pool(Locations.FOREST_TEMPLE_FIRST_ROOM_CHEST, Items.FOREST_TEMPLE_SMALL_KEY, world)
''')
        anchor='            for location in locations:\n                place_from_pool(location, key, world)'
        if text.count(anchor)!=1:raise ValueError('SoH vanilla key mapping changed')
        text=text.replace(anchor,'            from .native_layout import ABSENT_CHESTS\n            for location in locations:\n                if location not in ABSENT_CHESTS:\n                    place_from_pool(location, key, world)')
    elif relative=='KeyShuffle.py':
        anchor='        return key_shuffle_locations'
        if text.count(anchor)!=1:raise ValueError('SoH dungeon prefill changed')
        text=text.replace(anchor,'''        if world.options.small_key_shuffle == "vanilla":
            from .Regions import small_key_vanilla_mapping
            from .native_layout import ABSENT_CHESTS
            for key, locations in small_key_vanilla_mapping.items():
                missing=sum(location in ABSENT_CHESTS for location in locations)
                key_shuffle_locations[small_key_option_mapping[key].Dungeon].extend([key]*missing)
'''+anchor)
    elif relative=='Items.py':
        text+='\n# Removed from this world, without renumbering any remaining item.\n'
        text+='item_data_table.pop(Items.GREG_THE_GREEN_RUPEE, None)\nitem_data_table.pop(Items.TRIFORCE_PIECE, None)\n'
        text+='\n# Private Longshot IDs; preserve upstream names, pool and classification.\n'
        text+=f'item_data_table = {{n: s._replace(item_id={ITEM_BASE}+s.item_id if s.item_id is not None else None) for n,s in item_data_table.items()}}\n'
        text+='item_table = {str(n):s.item_id for n,s in item_data_table.items() if s.item_id is not None}\n'
    elif relative=='ItemPool.py':
        start=text.index('    # if Greg isn\'t necessary to win, make him filler')
        end=text.index('    # Stone of Agony',start)
        text=text[:start]+'    # Removed bonus rupee: ordinary filler fills the remaining location.\n\n'+text[end:]
        old='''        for key_ring in key_to_ring.values():
            world.precollect_from_pool(key_ring)'''
        new='''        for key, info in small_key_option_matching(world).items():
            for _ in range(info.Quantity):
                world.precollect_from_pool(key)'''
        if text.count(old)!=1:raise ValueError('Starting small-key pool changed; review individual-key grant')
        text=text.replace(old,new)
        # SoH applies this setting in its game client, with no AP precollection.
        # Longshot initializes from the canonical precollected-items contract.
        # The pool already excludes these items in start_with mode: create the
        # 20 initial items directly rather than remove nonexistent pool entries.
        old='def give_starting_items(world: "SohWorld") -> None:\n'
        new=old+'''    if world.options.maps_and_compasses == "start_with":
        from .Regions import map_and_compass_vanilla_mapping
        for item in map_and_compass_vanilla_mapping.values():
            world.multiworld.push_precollected(world.create_item(str(item), True))
'''
        if text.count(old)!=1:raise ValueError('Starting map/compass hook changed; review port')
        text=text.replace(old,new)
    elif relative=='Presets.py':
        # Greg is absent in Longshot. Reuse its normal bridge default, and
        # keep Hell Mode's final key gated by every obtainable dungeon reward.
        text=text.replace('RainbowBridge.option_greg,', 'RainbowBridge.default,')
        text=re.sub(r'("ganons_castle_boss_key_dungeon_rewards_required":\s*)10,',
                    r'\g<1>GanonsCastleBossKeyDungeonRewardsRequired.range_end,',text)
    elif relative=='Options.py':
        text+='\n'+(ROOT/'full_world/options_extension.py').read_text()
    elif relative=='LogicHelpers.py':
        branch=' \\\n         | (OptionFilter(RainbowBridge, RainbowBridge.option_greg) & Has(Items.GREG_THE_GREEN_RUPEE))'
        if text.count(branch)!=1:raise ValueError('Bridge requirement source changed; review removed mode')
        text=text.replace(branch,'')
    elif relative=='location_access/overworld/thieves_hideout.py':
        # Fast pre-rescues these three carpenters. Requiring their event items
        # still forced traversal of the omitted cells; retain only the one-torch
        # rescue and existing one-key/key-ring rule. Normal and Free are unchanged.
        old='''                         & has_item(LocalEvents.TH_DOUBLE_CELL_CARPENTER_FREED, bundle)
                         & has_item(LocalEvents.TH_STEEP_SLOPE_CELL_CARPENTER_FREED, bundle)
                         & has_item(LocalEvents.TH_DEAD_END_CELL_CARPENTER_FREED, bundle)'''
        new='''                         & (OptionFilter(FortressCarpenters, FortressCarpenters.option_fast)
                            | (has_item(LocalEvents.TH_DOUBLE_CELL_CARPENTER_FREED, bundle)
                               & has_item(LocalEvents.TH_STEEP_SLOPE_CELL_CARPENTER_FREED, bundle)
                               & has_item(LocalEvents.TH_DEAD_END_CELL_CARPENTER_FREED, bundle)))'''
        if text.count(old)!=1:raise ValueError('Fortress rescue rule changed; review Fast adaptation')
        text=text.replace(old,new)
    elif relative=='ShopItems.py':
        old='affordable_prices: list[int] = [0,1,100,201,501]'
        if text.count(old)!=1:raise ValueError('Upstream affordable prices changed')
        text=text.replace(old,'from .wallet_policy import AFFORDABLE_PRICES\naffordable_prices: list[int] = list(AFFORDABLE_PRICES)')
    elif relative=='UniversalTracker.py':
        # Removed public fields are absent from current slot data. Legacy values
        # are still read so the world can reject attempts to enable removed modes.
        for name, default in {'rainbow_bridge_greg_modifier':0,'ganons_castle_boss_key_greg_modifier':0,
                              'greg_hint':0,'triforce_hunt':0,'triforce_hunt_pieces_total':30}.items():
            text=re.sub(r'world\.passthrough\[\s*"'+name+r'"\]',
                        'world.passthrough.get("'+name+'", '+str(default)+')',text)
    elif relative=='Locations.py':
        anchor='location_data_table: dict[str, SohLocData] = {'
        if text.count(anchor)!=1:raise ValueError('SoH location registry changed')
        text=text.replace(anchor,'from .native_layout import remake_tables\nremake_tables(globals())\n'+anchor)

        text+='\n# Remap every category table, including those imported directly by Regions.\n'
        text+=f'''for _key,_table in list(globals().items()):
    if isinstance(_table,dict) and _table and all(isinstance(v,SohLocData) for v in _table.values()):
        globals()[_key]={{n:s._replace(loc_id={LOCATION_BASE}+s.loc_id if s.loc_id is not None else None) for n,s in _table.items()}}
location_table={{str(n):s.loc_id for n,s in location_data_table.items() if s.loc_id is not None}}
'''
    from full_world.instrument_port import adapt
    text = adapt(text, relative)
    from full_world.temple_port import adapt as adapt_temple
    text = adapt_temple(text, relative)
    compile(text,relative,'exec')
    return text


def build(ap_root,output):
    source=Path(ap_root)/'worlds/oot_soh';output=Path(output)
    if not (source/'__init__.py').is_file():raise ValueError('Choose the Archipelago-SoH source root')
    inputs={};files={}
    for p in sorted(source.rglob('*')):
        rel=p.relative_to(source).as_posix()
        if not p.is_file() or any(s in p.parts for s in ('__pycache__','test')) or rel=='Client.py' or p.suffix not in ('.py','.json','.md'):continue
        raw=p.read_bytes();inputs[rel]=hashlib.sha256(raw).hexdigest()
        files[rel]=transform(raw.decode('utf-8'),rel).encode('utf-8') if p.suffix=='.py' else raw
    fingerprint=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    physical=ROOT/'hookshot_ap'
    def records(name):return json.loads((physical/name).read_text())
    field=records('field_location_bindings.json')
    hives=records('native_beehive_bindings.json')
    expected={f'Longshot Kak Beehive {i}' for i in range(1,8)}
    if set(hives)!=expected:raise ValueError('Review stable Kakariko hive IDs before updating')
    layout=dict(absent_chests=sorted(records('dungeon_chest_additions.json')),
                pots=sorted(n for n,v in field.items() if v['category']=='pot'),
                hives=[dict(name=f'Longshot Kak Beehive {i}',id=100000+i) for i in range(1,8)],
                forest_pots=[dict(name=f'KF Pot {letter}',id=100201+i) for i,letter in enumerate('ABCD')])
    from hookshot_ap.dungeon_chests import bindings as chest_bindings
    from hookshot_ap.collectible_rewards import bindings as collectible_bindings
    from hookshot_ap.reward_bindings import BINDINGS
    from hookshot_ap.cow_rewards import LOCATION as house_cow
    from hookshot_ap.cow_sites import SITES as field_cows
    layout['extra_cows']=[dict(id=i,name=n,tag=t,region=r) for i,n,t,r in EXTRA_COWS]
    from hookshot_ap.shop_stock import REGIONS
    shops={f'{prefix} Item {i}' for prefix,_ in REGIONS.values() for i in range(1,9)}
    vendors=records('vendor_sites.json')
    layout['vendors']={n:{k:v for k,v in spec.items() if k in ('category','generator')} for n,spec in vendors.items()}
    layout['reward_sites']=sorted(set(vendors) | (set(chest_bindings())-set(layout['absent_chests'])) |
                                 set(collectible_bindings()) | set(BINDINGS) | shops | {house_cow} | set(field_cows))
    layout['chests']=[dict(name=n,**v['generator']) for n,v in records('overworld_chest_bindings.json').items() if 'generator' in v]
    pots=remake_objects()
    layout['field_breakables']=[dict(name=n,id=s['reserved_id'],category=s['category'],**s['generator'])
                               for n,s in pots.items() if s['category'] in ('grass','crate','tree')]
    layout['remake_pots']=[dict(name=n,id=s['reserved_id'],**s['generator']) for n,s in pots.items() if 'generator' in s and s['category']=='pot']
    layout['remake_freestanding']=[dict(name=n,id=s['reserved_id'],**s['generator']) for n,s in pots.items() if 'generator' in s and s['category']=='freestanding']
    layout['remake_skulls']=[dict(name=n,id=s['reserved_id'],**s['generator']) for n,s in pots.items() if 'generator' in s and s['category']=='gold_skulltula']
    layout['reward_sites']=[n for n in layout['reward_sites'] if n not in pots or 'generator' in pots[n]]
    files['native_layout.py']=(ROOT/'full_world/native_layout.py').read_bytes()
    files['native_layout.json']=json.dumps(layout,sort_keys=True).encode()
    files['option_status.py']=(ROOT/'full_world/option_status.py').read_bytes()
    files['access_contract.py']=(ROOT/'hookshot_ap/access_contract.py').read_bytes()
    files['starting_contract.py']=(ROOT/'hookshot_ap/starting_contract.py').read_bytes()
    files['incoming_contract.py']=(ROOT/'hookshot_ap/incoming_contract.py').read_bytes()
    files['reward_contract.py']=(ROOT/'hookshot_ap/reward_contract.py').read_bytes()
    files['wallet_policy.py']=(ROOT/'hookshot_ap/wallet_policy.py').read_bytes()
    files['victory_contract.py']=(ROOT/'hookshot_ap/victory_contract.py').read_bytes()
    files['source-manifest.json']=json.dumps(dict(schema=1,source='HarbourMasters/Archipelago-SoH/worlds/oot_soh',sha256=fingerprint,files=inputs),indent=2).encode()
    files['LICENSE-ARCHIPELAGO']= (Path(ap_root)/'LICENSE').read_bytes()
    # Archipelago looks up the English game page by the registered game name.
    docs = ROOT/'public/docs'
    files.pop('docs/en_Ship of Harkinian.md', None)
    files['docs/en_'+GAME+'.md']=(docs/'game.md').read_bytes()
    files['docs/guide_en.md']=(docs/'guide_en.md').read_bytes()
    metadata=json.loads(files['archipelago.json'])
    metadata.update(game=GAME,world_version='0.1.43',minimum_ap_version='0.6.7')
    files['archipelago.json']=json.dumps(metadata,indent=2).encode()
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():z.writestr(PACKAGE+'/'+name,data)
        # Container format is defined by APWorldContainer, not our release
        # number. AP 0.6.7 supports format 7; increment world_version separately.
        z.writestr('archipelago.json',json.dumps(dict(game=GAME,version=7,compatible_version=7,world_version='0.1.43',minimum_ap_version='0.6.7')))
    return dict(path=str(output),source_sha256=fingerprint,file_count=len(files),game=GAME,native_installable=False)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--ap-root',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    args=p.parse_args();print(json.dumps(build(args.ap_root,args.output),indent=2))
