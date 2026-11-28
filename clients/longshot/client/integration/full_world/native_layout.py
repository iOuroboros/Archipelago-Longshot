"""Build the remake's location tables before SoH creates regions or fills items."""
import json
from pkgutil import get_data

_LAYOUT=json.loads(get_data(__package__, 'native_layout.json'))
ABSENT_CHESTS=frozenset(_LAYOUT['absent_chests'])
BOUND_POTS=frozenset(_LAYOUT['pots'])
HIVES=tuple(_LAYOUT['hives'])


def remake_tables(namespace):
    names=namespace['Locations']
    tables=('base_location_table','pots_overworld_location_table','pots_dungeon_location_table')
    for key in tables:
        source=namespace[key]
        if key=='base_location_table':
            namespace[key]={n:v for n,v in source.items() if n not in ABSENT_CHESTS}
        else:
            namespace[key]={n:v for n,v in source.items() if n in BOUND_POTS}
    tag=namespace['LocTag']
    data=namespace['SohLocData']
    field_tables={'grass':('grass_overworld_location_table',tag.Overworld_Grass),
                  'crate':('crates_overworld_location_table',tag.Crate),
                  'tree':('tree_location_table',tag.Tree)}
    for row in _LAYOUT['field_breakables']:
        table,kind=field_tables[row['category']]
        dungeon=namespace['DungeonLocations'][row['dungeon']] if 'dungeon' in row else None
        if dungeon:
            table=table.replace('_overworld_', '_dungeon_')
            if row['category']=='grass':
                kind=tag.Dungeon_Grass
        namespace[table][names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|kind,dungeon)
    scrub_table=namespace['scrubs_location_table']
    scrub_table={n:v for n,v in scrub_table.items() if n in _LAYOUT['vendors']}
    for name,site in _LAYOUT['vendors'].items():
        if 'generator' in site:
            spec=site['generator']
            dungeon=namespace['DungeonLocations'][spec['dungeon']] if 'dungeon' in spec else None
            scrub_table[names(name)]=data(spec['id'],getattr(tag,spec['tag'])|tag.Scrub,dungeon)
    namespace['scrubs_location_table']=scrub_table
    for row in _LAYOUT.get('extra_cows',[]):
        namespace['cows_location_table'][names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|tag.Cow)
    for row in _LAYOUT['remake_freestanding']:
        dungeon=namespace['DungeonLocations'][row['dungeon']] if 'dungeon' in row else None
        key='freestanding_dungeon_location_table' if dungeon else 'freestanding_overworld_location_table'
        namespace[key][names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|tag.Freestanding_Item,dungeon)
    for row in _LAYOUT['remake_skulls']:
        old=names(row['replaces'])
        overworld=namespace['gold_skulltula_overworld_location_table']
        table=overworld if old in overworld else namespace['gold_skulltula_dungeon_location_table']
        replaced=table.pop(old)
        table[names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|tag.Gold_Skulltula,replaced.dungeon_tag)
    for row in _LAYOUT['remake_pots']:
        dungeon=namespace['DungeonLocations'][row['dungeon']] if 'dungeon' in row else None
        key='pots_dungeon_location_table' if dungeon else 'pots_overworld_location_table'
        namespace[key][names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|tag.Pot,dungeon)
    for row in _LAYOUT['forest_pots']:
        namespace['pots_overworld_location_table'][names(row['name'])]=data(row['id'],tag.Kokiri_Forest|tag.Pot)
    for row in _LAYOUT['chests']:
        dungeon=namespace['DungeonLocations'][row['dungeon']] if 'dungeon' in row else None
        namespace['base_location_table'][names(row['name'])]=data(row['id'],getattr(tag,row['tag'])|tag.Chest,dungeon)
    namespace['beehives_location_table']={names(row['name']):data(row['id'],tag.Kakariko_Village|tag.Grotto|tag.Bee_Hive) for row in HIVES}


def bind_native_rules(world):
    from .Enums import Regions, Locations
    from .LogicHelpers import add_locations, can_open_bomb_grotto, has_explosives, can_break_upper_beehives
    # The cover inherits BrokenBomb_Base. Requiring explosives prevents a
    # hammer-only route where the remake specifically expects bomb damage.
    def exposed(bundle):
        return can_open_bomb_grotto(bundle) & has_explosives(bundle) & can_break_upper_beehives(bundle)
    add_locations(Regions.KAKARIKO_VILLAGE,world,[(Locations(row['name']),exposed) for row in HIVES])
    from .LogicHelpers import is_adult, can_use, can_break_pots
    add_locations(Regions.KOKIRI_FOREST,world,[(Locations(row["name"]),can_break_pots) for row in _LAYOUT["forest_pots"]])
    from .Enums import Items
    from .LogicHelpers import can_play_song, is_child, at_night, blue_fire, small_keys
    from .LogicHelpers import can_use_sword, can_break_crates, can_bonk_trees
    field_rules={'grass':can_use_sword,'crate':can_break_crates,'tree':can_bonk_trees}
    from .Enums import Events
    from .LogicHelpers import has_item
    cleared=(Events.DEKU_TREE_COMPLETED,Events.DODONGOS_CAVERN_COMPLETED,Events.JABU_JABUS_BELLY_COMPLETED,
             Events.FOREST_TEMPLE_COMPLETED,Events.FIRE_TEMPLE_COMPLETED,Events.WATER_TEMPLE_COMPLETED,
             Events.SHADOW_TEMPLE_COMPLETED,Events.SPIRIT_TEMPLE_COMPLETED)
    def after_rematches(bundle):
        rule=has_item(cleared[0],bundle)
        for event in cleared[1:]:
            rule=rule&has_item(event,bundle)
        return rule
    for row in _LAYOUT['field_breakables']:
        action=field_rules[row['category']]
        if row.get('rematch'):
            action=after_rematches
        age=row.get('age','adult')
        if age!='both':
            age_rule=is_child if age=='child' else is_adult
            action=lambda b,rule=action,when=age_rule:when(b)&rule(b)
        add_locations(Regions[row['region']],world,[(Locations(row['name']),action)])
        if row.get('filler_only') and row['name'] in world.multiworld.regions.location_cache[world.player]:
            location=world.get_location(row['name'])
            previous=location.item_rule
            location.item_rule=lambda item,test=previous:test(item) and not item.advancement

    pot_access={
        'pot':can_break_pots, 'child':is_child, 'adult':is_adult, 'blast':has_explosives,
        'hammer':lambda b:can_use(Items.MEGATON_HAMMER,b), 'blue_fire':blue_fire,
        'boomerang':lambda b:can_use(Items.BOOMERANG,b),
        'well':lambda b:has_explosives(b)&can_use(Items.LENS_OF_TRUTH,b)&can_play_song(Items.ZELDAS_LULLABY,b)&small_keys(Items.BOTTOM_OF_THE_WELL_SMALL_KEY,3,b),
        'lens_hook':lambda b:can_use(Items.LENS_OF_TRUTH,b)&can_use(Items.HOOKSHOT,b),
        'pit':lambda b:can_use(Items.LENS_OF_TRUTH,b)&can_use(Items.LONGSHOT,b)&can_use(Items.HOVER_BOOTS,b)&small_keys(Items.SHADOW_TEMPLE_SMALL_KEY,3,b),
        'wind':lambda b:can_use(Items.IRON_BOOTS,b)&can_use(Items.LONGSHOT,b)&can_use(Items.LENS_OF_TRUTH,b),
        'statue':lambda b:can_use(Items.SILVER_GAUNTLETS,b)&can_use(Items.LONGSHOT,b)&can_play_song(Items.ZELDAS_LULLABY,b)&small_keys(Items.SPIRIT_TEMPLE_SMALL_KEY,5,b),
        'mirror':lambda b:can_use(Items.MIRROR_SHIELD,b)&can_use(Items.LONGSHOT,b)&has_explosives(b)&small_keys(Items.SPIRIT_TEMPLE_SMALL_KEY,5,b),
        'water':lambda b:can_use(Items.IRON_BOOTS,b)&can_use(Items.LONGSHOT,b)&can_use(Items.ZORA_TUNIC,b)&can_play_song(Items.ZELDAS_LULLABY,b)&can_use(Items.FAIRY_BOW,b),
        'shadow_trial':lambda b:can_use(Items.FIRE_ARROW,b)&can_use(Items.LONGSHOT,b)&can_use(Items.LENS_OF_TRUTH,b)&can_use(Items.MEGATON_HAMMER,b),
        'light_trial':lambda b:can_play_song(Items.ZELDAS_LULLABY,b)&can_use(Items.LENS_OF_TRUTH,b)&can_use(Items.LONGSHOT,b)&small_keys(Items.GANONS_CASTLE_SMALL_KEY,2,b),
    }
    from .LogicHelpers import can_stun_deku, can_afford_slot, True_
    vendor_rules={'any':lambda b:True_(), 'child':is_child, 'blast':has_explosives,
                  'child_blast':lambda b:is_child(b)&can_open_bomb_grotto(b),
                  'well':pot_access['well'], 'pit':pot_access['pit']}
    for name,site in _LAYOUT['vendors'].items():
        if 'generator' in site:
            spec=site['generator']
            loc=Locations(name)
            rule=vendor_rules[spec['access']]
            add_locations(Regions[spec['region']],world,[(loc,lambda b,loc=loc,rule=rule:can_stun_deku(b)&can_afford_slot(loc,b)&rule(b))])
    for row in _LAYOUT['remake_pots']:
        if row.get('escape_only') and world.options.skip_ganon_castle_descent:
            world.included_locations.pop(Locations(row['name']),None)
            continue
        rule=after_rematches if row.get('rematch') else pot_access[row.get('access','pot')]
        add_locations(Regions[row['region']],world,[(Locations(row['name']),lambda b,rule=rule:can_break_pots(b)&rule(b))])
        if row.get('filler_only') and row['name'] in world.multiworld.regions.location_cache[world.player]:
            location=world.get_location(row['name'])
            previous=location.item_rule
            location.item_rule=lambda item,test=previous:test(item) and not item.advancement
    from .LogicHelpers import True_
    loose_access={
        'any':lambda b:True_(), 'child':is_child, 'adult':is_adult,
        'child_projectile':lambda b:is_child(b)&can_use(Items.FAIRY_SLINGSHOT,b),
        'adult_hook':lambda b:is_adult(b)&can_use(Items.LONGSHOT,b),
        'dive':lambda b:is_adult(b)&can_use(Items.IRON_BOOTS,b)&can_use(Items.ZORA_TUNIC,b),
        'roof':lambda b:can_use(Items.BOOMERANG,b)|can_use(Items.LONGSHOT,b),
        'scarecrow':lambda b:can_use(Items.SCARECROW,b)&can_use(Items.LONGSHOT,b),
        'crater':lambda b:can_use(Items.SCARECROW,b)&can_use(Items.GORON_TUNIC,b)&can_use(Items.LONGSHOT,b)&can_use(Items.HOVER_BOOTS,b),
        'heat':lambda b:is_adult(b)&can_use(Items.GORON_TUNIC,b)&can_use(Items.LONGSHOT,b)&can_use(Items.HOVER_BOOTS,b),
    }
    for row in _LAYOUT['remake_freestanding']:
        add_locations(Regions[row['region']],world,[(Locations(row['name']),loose_access[row['access']])])
    from .Enums import Enemies, EnemyDistance
    from .LogicHelpers import (add_events, can_break_crates, can_get_enemy_drop,
                               can_get_nighttime_gs, has_item)
    from .location_access.dungeons.water_temple import LocalEvents as WaterEvents
    marsh_cleared='Longshot Marsh Grotto Cleared as Child'
    def bomb_grotto(b):
        return can_open_bomb_grotto(b)&has_explosives(b)
    def wall_token(b):
        return can_get_enemy_drop(b,Enemies.GOLD_SKULLTULA,EnemyDistance.BOOMERANG)
    def close_token(b):
        return can_get_enemy_drop(b,Enemies.GOLD_SKULLTULA)
    # Clear the child's wall spider before the adult crate can yield its token.
    # A local logical event lets the two age passes happen on different visits.
    add_events(Regions.HYRULE_FIELD,world,[
        ('HF Marsh Grotto Child Wall Spider',marsh_cleared,
         lambda b:is_child(b)&bomb_grotto(b)&(can_use(Items.FAIRY_SLINGSHOT,b)|can_use(Items.BOOMERANG,b)))])
    spider_access={
        'blast_wall_token':lambda b:has_explosives(b)&wall_token(b),
        'bomb_grotto_token':lambda b:bomb_grotto(b)&wall_token(b),
        'lake_crawl':lambda b:is_child(b)&has_item(Items.BRONZE_SCALE,b)&close_token(b),
        'night_tree':lambda b:can_get_nighttime_gs(b)&close_token(b),
        'marsh_crate':lambda b:is_adult(b)&has_item(marsh_cleared,b)&can_break_crates(b)&close_token(b),
        'fan_token':lambda b:is_adult(b)&can_use(Items.HOOKSHOT,b),
        'statue_token':lambda b:is_child(b)&can_use(Items.BOOMERANG,b),
        'middle_water_wall':lambda b:has_item(WaterEvents.WATER_LEVEL_MIDDLE,b)&has_explosives(b)&wall_token(b),
        'adult_longshot':lambda b:is_adult(b)&can_use(Items.LONGSHOT,b),
        'adult_night_longshot':lambda b:is_adult(b)&at_night(b)&can_use(Items.LONGSHOT,b),
        'child_night_boomerang':lambda b:is_child(b)&at_night(b)&can_use(Items.BOOMERANG,b),
    }
    for row in _LAYOUT['remake_skulls']:
        add_locations(Regions[row['region']],world,[(Locations(row['name']),spider_access[row['access']])])
    for row in _LAYOUT.get('extra_cows',[]):
        adult_only=row['region']=='GF_HBA_RANGE'
        def cow_access(bundle,adult_only=adult_only):
            song=can_play_song(Items.EPONAS_SONG,bundle)
            return is_adult(bundle)&song if adult_only else song
        add_locations(Regions[row['region']],world,[(Locations(row['name']),cow_access)])
    requirements={
        'well':pot_access['well'],'blue_fire':blue_fire,
        'adult':is_adult,
        'scarecrow':lambda b:can_use(Items.LONGSHOT,b)&can_use(Items.SCARECROW,b),
        'water_switch':lambda b:can_use(Items.HOOKSHOT,b)&can_use(Items.IRON_BOOTS,b),
        'explosives':has_explosives,
        'longshot':lambda b:can_use(Items.LONGSHOT,b),
        'adult_lake':lambda b:can_use(Items.IRON_BOOTS,b)&can_use(Items.LONGSHOT,b)&can_use(Items.ZORA_TUNIC,b),
        'boulder_maze':lambda b:can_use(Items.MEGATON_HAMMER,b)&has_explosives(b),
    }
    for row in _LAYOUT['chests']:
        add_locations(Regions[row['region']],world,[(Locations(row['name']),requirements[row['access']])])

def prune_unbound(world):
    """Remove open, unbound reward slots before SoH sizes its filler pool.

    Upstream also represents vanilla progression as locked local events. Those
    must survive along with shop reservations, dungeon rewards and Link's Pocket.
    """
    retained=set(_LAYOUT['reward_sites'])
    retained.update(str(n) for n in world.reserved_pre_fill_locations)
    retained.add("Link's Pocket")
    for location in tuple(world.get_locations()):
        if location.address is not None and location.item is None and location.name not in retained:
            location.parent_region.locations.remove(location)
