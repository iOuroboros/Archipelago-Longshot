"""Conservative native associations for unique dungeon rewards, never auto-enabled.

Area plus vanilla reward must match exactly one actor. Similar-looking names and
multiple small-key chests are deliberately not assigned arbitrary AP locations.
"""
DUNGEON_AREAS = {
    'DEKU_TREE': 'InsideTheDekuTree', 'DODONGOS_CAVERN': 'DodongoCavern',
    'JABU_JABUS_BELLY': 'InsideJabuJabuBelly', 'FOREST_TEMPLE': 'ForestTemple',
    'FIRE_TEMPLE': 'FireTemple', 'WATER_TEMPLE': 'WaterTemple',
    'SPIRIT_TEMPLE': 'SpiritTemple', 'SHADOW_TEMPLE': 'ShadowTemple',
    'BOTTOM_OF_THE_WELL': 'BottomOfTheWell', 'ICE_CAVERN': 'IceCavern',
    'GANONS_CASTLE': 'InsideGanonCastle',
}


def associate(native, location_data, maps, boss_keys):
    associations = []
    for table, kind in ((maps, None), (boss_keys, 'Item_Dungeon_BossKey')):
        for name, item in table.items():
            area = DUNGEON_AREAS[location_data[name].dungeon_tag.name]
            drop = kind or ('Item_Dungeon_Compass' if 'Compass' in str(item) else 'Item_Dungeon_Map')
            candidates = [row for row in native['locations'] if row['category'] == 'chest'
                          and any(p['map'].split('/')[1] == area and p['dynamic'].get('Drop__DropActor') == drop
                                  for p in row['placements'])]
            associations.append(dict(location=str(name), native_candidates=[r['actor_hash'] for r in candidates],
                                     evidence=dict(area=area, vanilla_reward=drop),
                                     status='unique_static_candidate' if len(candidates) == 1 else 'ambiguous_or_missing',
                                     runtime_verified=False))
    for name, data in location_data.items():
        if not str(name).endswith('Heart Container') or data.dungeon_tag is None:
            continue
        area = DUNGEON_AREAS.get(data.dungeon_tag.name)
        candidates = [row for row in native['locations'] if row['category'] == 'boss_heart_container'
                      and any(p['map'].split('/')[1] == area for p in row['placements'])]
        associations.append(dict(location=str(name), native_candidates=[r['actor_hash'] for r in candidates],
                                 evidence=dict(area=area, actor='Obj_Heart_Container'),
                                 status='unique_static_candidate' if len(candidates) == 1 else 'ambiguous_or_missing',
                                 runtime_verified=False))
    return associations
