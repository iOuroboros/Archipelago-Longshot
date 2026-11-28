"""Independent assertions for generated SoH-derived Longshot worlds."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def verify(world):
    from BaseClasses import CollectionState
    from worlds.longshot_full.Enums import Events
    from worlds.longshot_full.KeyShuffle import get_own_dungeon_prefill_items, get_dungeon_item_prefill_items
    from worlds.longshot_full.Locations import location_data_table

    multiworld = world.multiworld
    locations = [loc for loc in multiworld.get_filled_locations() if loc.item.player == world.player]
    inventory = Counter(str(loc.item.name) for loc in locations)
    starting = Counter(str(item.name) for item in multiworld.precollected_items[world.player])
    inventory.update(starting)
    # Fixed vanilla-layout quantities, independent of the generation tables.
    # SoH additionally precollects a Fire key for own-dungeon/vanilla modes.
    quantities = {'Forest Temple': ('forest_temple', 5), 'Fire Temple': ('fire_temple', 8),
                  'Water Temple': ('water_temple', 6), 'Spirit Temple': ('spirit_temple', 5),
                  'Shadow Temple': ('shadow_temple', 5), 'Bottom of the Well': ('bottom_of_the_well', 3),
                  'Training Ground': ('gerudo_training_ground', 9), "Ganon's Castle": ('ganons_castle', 2)}
    for name, (option, quantity) in quantities.items():
        ring = bool(getattr(world.options, option + '_key_ring'))
        assert not ring, 'Removed key rings enabled: ' + name
        fire_bonus = int(name == 'Fire Temple' and world.options.small_key_shuffle in ('vanilla', 'own_dungeon'))
        assert inventory[name + ' Small Key'] == (0 if ring else quantity) + fire_bonus, name
        assert inventory[name + ' Key Ring'] == int(ring), name
        if world.options.small_key_shuffle == 'start_with':
            assert starting[name + ' Small Key'] == quantity, 'Starting individual keys absent: ' + name
            assert starting[name + ' Key Ring'] == 0, 'Starting key ring remains: ' + name
    for name in ('Forest Temple', 'Fire Temple', 'Water Temple', 'Spirit Temple', 'Shadow Temple'):
        assert inventory[name + ' Boss Key'] == 1
        if world.options.boss_key_shuffle == 'start_with':
            assert starting[name + ' Boss Key'] == 1
    assert inventory["Ganon's Castle Boss Key"] == 1
    for name in ('Great Deku Tree',"Dodongo's Cavern","Jabu-Jabu's Belly",'Forest Temple','Fire Temple',
                 'Water Temple','Spirit Temple','Shadow Temple','Bottom of the Well','Ice Cavern'):
        for suffix in (' Map',' Compass'):
            assert inventory[name+suffix]==1, 'Missing or duplicate dungeon item: '+name+suffix
            if world.options.maps_and_compasses=='start_with':
                assert starting[name+suffix]==1, 'Starting dungeon item absent: '+name+suffix
    fortress_count = 0 if world.options.fortress_carpenters == 'free' else 1 if world.options.fortress_carpenters == 'fast' else 4
    fortress_ring = bool(world.options.gerudo_fortress_key_ring) and fortress_count != 0
    assert inventory['Gerudo Fortress Small Key'] == (0 if fortress_ring else fortress_count)
    assert inventory['Gerudo Fortress Key Ring'] == int(fortress_ring)
    for dungeon, items in get_own_dungeon_prefill_items(world).items():
        expected = Counter(items)
        if world.options.small_key_shuffle=='vanilla':
            from worlds.longshot_full.Regions import small_key_vanilla_mapping
            from worlds.longshot_full.native_layout import ABSENT_CHESTS
            for key,vanilla in small_key_vanilla_mapping.items():
                if key in expected:
                    for location in vanilla:
                        if location not in ABSENT_CHESTS:
                            assert world.get_location(location).item.name==key
                    expected[key]+=sum(location not in ABSENT_CHESTS for location in vanilla)
        found = Counter()
        for loc in locations:
            if loc.item.name not in expected:
                continue
            assert loc.player == world.player, 'Own-dungeon item sent outside its world'
            assert location_data_table[loc.name].dungeon_tag == dungeon, 'Wrong dungeon for restricted item'
            found[loc.item.name] += 1
        assert found == expected, 'Own-dungeon key/map/compass count changed'
    for overworld in (False, True):
        expected = Counter(get_dungeon_item_prefill_items(world, overworld))
        found = Counter()
        for loc in locations:
            if loc.item.name not in expected:
                continue
            assert loc.player == world.player, 'Prefilled dungeon item escaped its world'
            assert (location_data_table[loc.name].dungeon_tag is None) == overworld
            found[loc.item.name] += 1
        assert found == expected

    # Reachability of a castle region must never be treated as victory.
    state = CollectionState(multiworld)
    state.reachable_regions[world.player].update(multiworld.get_regions(world.player))
    assert not multiworld.completion_condition[world.player](state)
    victory = [loc for loc in multiworld.get_locations(world.player)
               if loc.item and loc.item.name == Events.GAME_COMPLETED]
    assert len(victory) == 1 and 'Ganon' in str(victory[0].parent_region.name)
    state.collect(victory[0].item, True)
    if world.options.goal.value == 1:
        from worlds.longshot_full.victory_contract import MEDAL_EVENTS
        medals=[multiworld.get_location(name,world.player).item for name in MEDAL_EVENTS.values()]
        assert not multiworld.completion_condition[world.player](state)
        for item in medals[:-1]:state.collect(item,True)
        assert not multiworld.completion_condition[world.player](state)
        state.collect(medals[-1],True)
    assert multiworld.completion_condition[world.player](state)
    state.remove(victory[0].item)
    assert not multiworld.completion_condition[world.player](state)

    # Exercise the first cache access concurrently, as AP output workers do.
    with ThreadPoolExecutor(max_workers=4) as executor:
        data = list(executor.map(lambda _: world.fill_slot_data(), range(8)))
    assert all(value == data[0] for value in data)
    data[0]['longshot']['goal'] = 'changed'
    assert world.fill_slot_data()['longshot']['goal'] == ('ganon_and_medals' if world.options.goal.value else 'ganon')


def verify_mixed_state(multiworld):
    from BaseClasses import CollectionState
    from worlds.longshot_full.Enums import Items
    from worlds.oot_soh.Enums import Items as SohItems
    state = CollectionState(multiworld)
    assert set(state._longshot_age) == {1} and set(state._soh_age) == {2}
    left, right = multiworld.worlds[1], multiworld.worlds[2]
    heart = left.create_item(Items.HEART_CONTAINER)
    piece = right.create_item(SohItems.PIECE_OF_HEART)
    before = (dict(state.longshot_heart_count), dict(state.soh_heart_count))
    state.collect(heart, True)
    for _ in range(4):
        state.collect(piece, True)
    assert state.longshot_heart_count[1] == before[0][1] + 1
    assert state.soh_heart_count[2] == before[1][2] + 1
    cloned = state.copy()
    cloned.remove(heart)
    cloned.remove(piece)
    assert cloned.longshot_heart_count[1] == before[0][1]
    assert cloned.soh_heart_count[2] == before[1][2]
    assert state.longshot_heart_count[1] == before[0][1] + 1
    assert state.soh_heart_count[2] == before[1][2] + 1
