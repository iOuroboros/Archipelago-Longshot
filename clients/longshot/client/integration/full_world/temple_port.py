"""Keep the Light Medallion at the first awakening regardless of sword placement."""
def adapt(text, relative):
    if relative == 'Regions.py':
        # Only the eight boss rewards participate in dungeon reward prefill.
        original='    Locations.LINKS_POCKET: Items.LIGHT_MEDALLION\n'
        if text.count(original)!=1:raise ValueError('Review dungeon reward mapping')
        text=text.replace(original,'')
        anchor='    # If skip_child_zelda,'
        text=text.replace(anchor,'''    place_from_pool(Locations.GIFT_FROM_RAURU, Items.LIGHT_MEDALLION, world)
    if world.options.starting_age == "adult":
        connect_to_root(Locations.GIFT_FROM_RAURU, world)
        world.get_location(Locations.GIFT_FROM_RAURU).access_rule = lambda state: True
    if world.options.start_with_links_pocket != "nothing":
        from worlds.generic.Rules import forbid_item
        forbid_item(world.get_location(Locations.LINKS_POCKET), Items.MASTER_SWORD, world.player)
    if world.options.shuffle_master_sword:
        from worlds.generic.Rules import forbid_item
        forbid_item(world.get_location(Locations.MARKET_TOT_MASTER_SWORD), Items.MASTER_SWORD, world.player)

'''+anchor)
        # Only choose a pocket dungeon reward when it is compatible with the
        # selected restrictions. All eight are reserved in these two modes.
        text=text.replace('if world.options.start_with_links_pocket == StartWithLinksPocket.option_dungeon_reward:',
                          'if world.options.start_with_links_pocket == StartWithLinksPocket.option_dungeon_reward and world.options.shuffle_dungeon_rewards not in ("off","end_of_dungeons","any_dungeon"):')
    elif relative == 'Options.py':
        text=text.replace('self.start_with_links_pocket.value = StartWithLinksPocket.option_dungeon_reward',
                          'if self.start_with_links_pocket == StartWithLinksPocket.option_dungeon_reward:\n                self.start_with_links_pocket.value = StartWithLinksPocket.option_anything')
        text=text.replace('CAUTION: When "Shuffle Dungeon Rewards" is set to "Off" or "End of Dungeons," this option will be forced to "Dungeon Reward."',
                          'The Light Medallion belongs to Rauru. When all boss rewards are reserved, a dungeon-reward pocket uses ordinary fill.')
        text=text.replace('Link will always start with one stone or medallion.', 'The Light Medallion stays with Rauru.')
        # Any-dungeon also reserves all eight rewards for dungeon locations.
        text=text.replace('self.shuffle_dungeon_rewards == ShuffleDungeonRewards.option_end_of_dungeons]):\n            if self.start_with_links_pocket',
                          'self.shuffle_dungeon_rewards in ("end_of_dungeons","any_dungeon")]):\n            if self.start_with_links_pocket')
    elif relative == 'ItemPool.py':
        text=text.replace('            if world.options.shuffle_master_sword and not world.options.start_with_master_sword:\n                items_to_create[Items.MASTER_SWORD] += 1\n','')
    return text
