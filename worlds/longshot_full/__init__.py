import orjson
import pkgutil

from typing import Any, ClassVar, Callable

from BaseClasses import CollectionState, Item, Tutorial, ItemClassification, Location
from rule_builder.cached_world import CachedRuleBuilderWorld
from rule_builder.rules import Has
from worlds.AutoWorld import WebWorld, World
from Fill import fill_restrictive
from .location_access.overworld.castle_grounds import LocalEvents
from .Items import SohItem, item_data_table, item_table, SohItemData, progressive_items
from .Locations import location_table, token_amounts, SohLocData, location_data_table
from .Options import SohOptions, longshot_option_groups, wallet_capacities
from .Regions import create_regions_and_locations, place_locked_items
from .Enums import *
from .ItemPool import create_item_pool, create_filler_item_pool, create_triforce_pieces, get_filler_item, give_starting_items
from . import RegionAgeAccess
from .DungeonRewardShuffle import pre_fill_dungeon_rewards, get_pre_fill_rewards
from .KeyShuffle import pre_fill_own_dungeon_items, pre_fill_any_dungeon_keys, pre_fill_overworld_items, get_own_dungeon_prefill_items, get_dungeon_item_prefill_items
from .SongShuffle import pre_fill_songs, get_prefill_songs
from .ShopItems import fill_shop_items, generate_prices
from .Presets import oot_soh_options_presets
from .UniversalTracker import setup_options_from_slot_data
from settings import Group, Bool
from Options import OptionError
from rule_builder.rules import Has, CanReachLocation, Rule, True_
from .Hints import CreateNonlocalHints, StaticHint
from worlds.LauncherComponents import Component, components, Type, launch as launch_component

import logging
logger = logging.getLogger("SOH_OOT")


class SohWebWorld(WebWorld):
    theme = "ice"
    options_presets = oot_soh_options_presets

    setup_en = Tutorial(
        tutorial_name="Start Guide",
        description="A guide to playing Longshot (Full Logic Development).",
        language="English",
        file_name="guide_en.md",
        link="guide/en",
        authors=["Longshot AP contributors"]
    )

    tutorials = [setup_en]
    game_info_languages = ["en"]
    option_groups = longshot_option_groups


class SohSettings(Group):
    class AllowTrueNoLogic(Bool):
        """
        Allows SoH players to enable the true_no_logic hidden option, which makes every region and logically accessible.
        Do not enable this if you are not ready to use /send, !getitem, or similar commands.
        Do not enable this if you don't trust the players using it to play responsibly.
        """

    class DisableFillOverflow(Bool):
        """
        A debugging option for disabling our fill overflow for prefills. Typical users likely shouldn't enable this as it allows for generation failures.
        By default when an item can't be placed in prefill it will be added to the item pool as a backup. This disables that behavoir.
        """

    class SOHExecutablePath(str):
        """
        Where the game executable is installed. Used for opening the game through the AP launcher or Webhost
        """

    class SOHSettingsFolder(str):
        """
        Where game files and configuration is contained. Used to change shipofharkinian.json settings
        """

    allow_true_no_logic: AllowTrueNoLogic | bool = False
    disable_fill_overflow: DisableFillOverflow | bool = False
    executable_path: SOHExecutablePath | None = None
    longshot_settings_folder: SOHSettingsFolder | None = None


@staticmethod
def create_groups(obj: dict[Items, SohItemData] | dict[str, SohLocData]) -> dict[str, set[str]]:
    groups: dict[str, set[str]] = dict()
    for key, data in obj.items():
        if data.tags is None:
            continue
        for tag in data.tags:
            tag_name = tag.name.replace('_', ' ')
            if tag_name not in groups:
                groups[tag_name] = set()
            groups[tag_name].add(str(key))
    return groups

class SohWorld(CachedRuleBuilderWorld):
    """A PC Port of Ocarina of Time"""

    game = "Longshot (Full Logic Development)"
    web = SohWebWorld()
    options: SohOptions
    options_dataclass = SohOptions
    settings: ClassVar[SohSettings]
    location_name_to_id = location_table
    item_name_to_id = item_table
    item_name_groups = create_groups(item_data_table)
    location_name_groups = create_groups(location_data_table)

    # Universal Tracker stuff, does not do anything in normal gen
    glitches_item_name = Items.GLITCHED
    using_ut: bool  # so we can check if we're using UT only once
    passthrough: dict[str, Any]  # slot data that got passed through
    ut_can_gen_without_yaml = True  # class var that tells it to ignore the player yaml

    def __init__(self, multiworld, player):
        super().__init__(multiworld, player)
        self.item_pool = list[SohItem]()
        self.preplaced_items = list[SohItem]()
        self.included_locations = dict[str, SohLocData]()
        self.shop_prices = dict[Locations, int]()
        self.shop_vanilla_items = dict[str, str]()
        self.triforce_pieces_required: int = 0
        self.randomized_progressive_skulltula_count: int = 0
        self.ganons_trials = list[GanonsTrials]()
        self.pre_fill_pool = list[SohItem]()
        self.reserved_pre_fill_locations = list[Locations]()

        apworld_manifest = orjson.loads(pkgutil.get_data(
            __name__, "archipelago.json").decode("utf-8"))
        self.apworld_version: str = apworld_manifest["world_version"]
        # The version is stored on Worlds, so when we're ready to bump our min AP version to 0.6.4, we can use this directly in our slot data:
        # slot_data["apworld_version"] = self.world_version

    def generate_early(self) -> None:
        # for use with Universal Tracker, doesn't do anything otherwise
        setup_options_from_slot_data(self)

        if self.options.true_no_logic and not self.settings.allow_true_no_logic:
            raise OptionError(f"Player {self.player_name} enabled True No Logic, but the corresponding host.yaml "
                              "setting has not been enabled. Either have them disable that option, or enable it in "
                              "your host.yaml settings.")

        self.options.apply_any_required_option_adjustments()
     
        self.randomized_progressive_skulltula_count = self.options.calculate_progression_skulltula_count(token_reward_counts=token_amounts)

        # Figure out Keyring Situation
        key_ring_options: list = [self.options.gerudo_fortress_key_ring, self.options.forest_temple_key_ring, self.options.fire_temple_key_ring, self.options.water_temple_key_ring,
                                  self.options.spirit_temple_key_ring, self.options.shadow_temple_key_ring, self.options.bottom_of_the_well_key_ring, self.options.gerudo_training_ground_key_ring, self.options.ganons_castle_key_ring]

        if self.options.key_rings != "selection":
            for option in key_ring_options:
                option.value = False

        if self.options.key_rings == "count":
            # Fix count if Gerudo Fortress Keys aren't allowed
            if self.options.fortress_carpenters == "normal" and self.options.gerudo_fortress_key_shuffle == "vanilla":
                if self.options.key_rings_count.value > 8:
                    self.options.key_rings_count.value = 8
                key_ring_options.remove(self.options.gerudo_fortress_key_ring)

            self.random.shuffle(key_ring_options)

            # Set only the chosen
            for index in range(self.options.key_rings_count.value):
                key_ring_options[index].value = True
        elif self.options.key_rings == "selection" and self.options.fortress_carpenters == "normal" and self.options.gerudo_fortress_key_shuffle == "vanilla":
            self.options.gerudo_fortress_key_ring.value = False

        if self.options.ganons_trials == "set_number" and self.options.ganons_trials_count.value > 0:
            self.ganons_trials = [str(trial) for trial in GanonsTrials]
            if self.options.ganons_trials_count.value < 6:
                self.random.shuffle(self.ganons_trials)
                self.ganons_trials = self.ganons_trials[:self.options.ganons_trials_count.value]

        # These things get modified after we call setup_options_from_slot_data, so we need to set them here.
        if self.using_ut:
            self.ganons_trials = self.passthrough.get("required_trials", 6)
            self.options.gerudo_fortress_key_ring.value = self.passthrough.get("gerudo_fortress_key_ring", False)
            self.options.forest_temple_key_ring.value = self.passthrough.get("forest_temple_key_ring", False)
            self.options.fire_temple_key_ring.value = self.passthrough.get("fire_temple_key_ring", False)
            self.options.water_temple_key_ring.value = self.passthrough.get("water_temple_key_ring", False)
            self.options.spirit_temple_key_ring.value = self.passthrough.get("spirit_temple_key_ring", False)
            self.options.shadow_temple_key_ring.value = self.passthrough.get("shadow_temple_key_ring", False)
            self.options.bottom_of_the_well_key_ring.value = self.passthrough.get("bottom_of_the_well_key_ring", False)
            self.options.gerudo_training_ground_key_ring.value = self.passthrough.get("gerudo_training_ground_key_ring", False)
            self.options.ganons_castle_key_ring.value = self.passthrough.get("ganons_castle_key_ring", False)

    def get_item_from_pool(self, item: Items, item_pool: list[SohItem]) -> SohItem|None:
        item_id = item_data_table[item].item_id
        found_item = None
        for longshot_item in item_pool:
            if longshot_item.code == item_id:
                found_item = longshot_item
                break
        if found_item:
            item_pool.remove(found_item)
        return found_item
    
    def precollect_from_pool(self, item: Items):
        world_item = self.get_item_from_pool(item, self.item_pool)
        if not world_item:
            return

        world_item.code = None
        self.push_precollected(world_item)

    def create_regions(self) -> None:
        create_regions_and_locations(self)
        self.reserve_prefill_locations()
        for location in self.get_locations():
            location.name = str(location.name)
        for region in self.get_regions():
            region.name = str(region.name)

        if self.using_ut:
            # Put vanilla items in shop
            fill_shop_items(self)

    def reserve_prefill_locations(self) -> None:
        # songs and medalion locations get a soft reservation, by adding them to the reserved location list
        # pre-fill is not allowed to place items there, but plando is allowed
        DungeonRewardShuffle.reserve_dungeon_reward_locations(self)
        SongShuffle.reserve_song_locations(self)

        # vanilla shop locations get a hard reservation, by placing a RESERVATION item there
        # pre-fill and plando are not allowed to place items there
        ShopItems.reserve_vanilla_shop_locations(self)

    def create_item(self, name: str, create_as_event: bool = False, classification: ItemClassification = None) -> SohItem:
        item_entry = Items(name)
        return SohItem(str(name), item_data_table[item_entry].classification if classification == None else classification,
                       None if create_as_event else item_data_table[item_entry].item_id, self.player)

    def get_pre_fill_items(self) -> list[Item]:
        return self.pre_fill_pool

    def get_filler_item_name(self) -> str:
        return get_filler_item(self)

    def set_completion_rule(self, goal: Rule = None) -> None:
        if not self.options.true_no_logic:
            # Actual completion condition.
            if goal == None:
                super().set_completion_rule(Has(str(Events.GAME_COMPLETED)))
            else:
                super().set_completion_rule(goal)

    def get_empty_locations_from_list_shuffled(self, location_list: list[Locations]) -> list[Location]:
        locations = []
        for location in location_list:
            loc = self.get_location(str(location))
            if loc.item != None or loc.locked or location in self.reserved_pre_fill_locations:
                continue
            locations.append(loc)
        self.random.shuffle(locations)

        return locations

    def get_pre_fill_state(self) -> CollectionState:
        my_locations = list(self.multiworld.get_locations(self.player))
        prefill_state = CollectionState(self.multiworld)
        for item in self.item_pool:
            prefill_state.collect(item, True)
        for item in self.pre_fill_pool:
            prefill_state.collect(item, True)
        prefill_state.sweep_for_advancements(my_locations)
        return prefill_state
    
    def set_rules(self) -> None:
        # Set price rules in advance
        generate_prices(self)


    def create_items(self) -> None:
        # generate the prefill pool
        pre_fill_items = list()
        pre_fill_items += get_pre_fill_rewards(self)
        pre_fill_items += get_prefill_songs(self)
        for key_shuffle in get_own_dungeon_prefill_items(self).values():
            pre_fill_items += key_shuffle
        pre_fill_items += get_dungeon_item_prefill_items(self, False)
        pre_fill_items += get_dungeon_item_prefill_items(self, True)

        vanilla_shop_pool = ShopItems.get_vanilla_shop_pool(self)
        pre_fill_items += vanilla_shop_pool
        self.item_pool += [self.create_item(item) for item in vanilla_shop_pool]

        # Generate the item pool
        create_item_pool(self)

        # Pre-place items from the pool
        give_starting_items(self)
        place_locked_items(self)

        if self.options.triforce_hunt:
            create_triforce_pieces(self)

        from .native_layout import prune_unbound
        prune_unbound(self)
        create_filler_item_pool(self)

        # Extract pre fill items from the pool
        for item in pre_fill_items:
            if (pre_fill_item := self.get_item_from_pool(item, self.item_pool)):
                self.pre_fill_pool.append(pre_fill_item)

        # Send items to the multiworld
        self.multiworld.itempool.extend(self.item_pool)

        self.set_completion_rule()

    def pre_fill(self) -> None:
        pre_fill_own_dungeon_items(self)
        pre_fill_dungeon_rewards(self)
        pre_fill_songs(self)
        pre_fill_any_dungeon_keys(self)
        pre_fill_overworld_items(self)
        fill_shop_items(self)

        self.set_completion_rule()

    def run_prefill(self, item_pool: list[Items], locations: list[Locations], original_goal: Callable[[CollectionState], bool] | None = None):
        def create_new_goal(empty_locations: list[Location]):
            goal = True_()
            # set region accessability of locations as the goal
            for reg in empty_locations:
                goal &= CanReachLocation(str(reg.name))
            return goal

        # Get the items from the prefill pool
        items = list()
        for item in item_pool:
            if (pre_fill_item := self.get_item_from_pool(item, self.pre_fill_pool)):
                items.append(pre_fill_item)

        prefill_state = self.get_pre_fill_state()

        # get empty, non reserved locations
        empty_locations_all = self.get_empty_locations_from_list_shuffled(locations)
        count_empty_locations_all = len(empty_locations_all)
        chunk = min(len(item_pool) + 100, count_empty_locations_all)

        # If fill overflow is disabled or the chunk is as large as the original list, use all locations
        if self.settings.disable_fill_overflow or chunk == count_empty_locations_all:
            empty_locations = empty_locations_all
        else:
            empty_locations = empty_locations_all[:chunk]

        self.preplaced_items.extend(items)
        
        if original_goal is None:
            self.set_completion_rule(create_new_goal(empty_locations))
        else:
            self.set_completion_rule(original_goal)

        # Determines if a partial or full fill is occuring
        fill_restrictive(self.multiworld, prefill_state, empty_locations, items, single_player_placement=True, lock=True, allow_partial=(not self.settings.disable_fill_overflow), name="SOH_Prefill_Initial")

        # Check if any items and locations are left. If so try again once more with the rest of the locations
        if len(items) > 0 and chunk != count_empty_locations_all:
            empty_locations = empty_locations_all[chunk:]

            if original_goal is None:
                self.set_completion_rule(create_new_goal(empty_locations))

            fill_restrictive(self.multiworld, prefill_state, empty_locations, items, single_player_placement=True, lock=True, allow_partial=True, name="SOH_Prefill_Secondary")
        
        # Add any unplaced items to the item pool
        if len(items) > 0:
            from Fill import FillError
            raise FillError('Longshot could not place restricted items in their allowed locations: '+', '.join(item.name for item in items))

        for item in items:
            self.preplaced_items.remove(item)


    def collect(self, state: CollectionState, item: Item) -> bool:
        changed = super().collect(state, item)
        state._longshot_stale[self.player] = True  # type: ignore

        if item.name == Items.HEART_CONTAINER:
            state.longshot_heart_count[self.player] += 1  # type: ignore

        if item.name in (Items.PIECE_OF_HEART, Items.PIECE_OF_HEART_WINNER):
            state.longshot_piece_of_heart_count[self.player] += 1  # type: ignore
            # type: ignore
            if state.longshot_piece_of_heart_count[self.player] == 4:
                state.longshot_piece_of_heart_count[self.player] = 0  # type: ignore
                state.longshot_heart_count[self.player] += 1  # type: ignore

        return changed
    
    def add_items_to_item_pool_list(self, items: list[SohItem]) -> None:
        if len(items) > 0:
            self.item_pool.extend(items)

    def remove(self, state: CollectionState, item: Item) -> bool:
        changed = super().remove(state, item)
        if changed:
            state._longshot_invalidate(self.player)  # type: ignore

        if item.name == Items.HEART_CONTAINER:
            state.longshot_heart_count[self.player] -= 1  # type: ignore

        if item.name in (Items.PIECE_OF_HEART, Items.PIECE_OF_HEART_WINNER):
            state.longshot_piece_of_heart_count[self.player] -= 1  # type: ignore
            # type: ignore
            if state.longshot_piece_of_heart_count[self.player] == -1:
                state.longshot_piece_of_heart_count[self.player] = 3  # type: ignore
                state.longshot_heart_count[self.player] -= 1  # type: ignore

        return changed

    # For debugging purposes
    # def generate_output(self, output_directory: str):
    #    from Utils import visualize_regions
    #    visualize_regions(self.get_region(self.origin_region_name), f"SOH-Player{self.player}.puml",
    #                      show_entrance_names=True,
    #                      regions_to_highlight=self.multiworld.get_all_state().reachable_regions[self.player])

    def fill_slot_data(self) -> dict[str, Any]:
        # Create the relevant foreign hints
        hints = CreateNonlocalHints(self)
        static_hints = dict[str, list[list[int, int]]]()
        for hint in hints:
            static_hints.update(hint.serialize())

        return {
            "closed_forest": self.options.closed_forest.value,
            "kakariko_gate": self.options.kakariko_gate.value,
            "door_of_time": self.options.door_of_time.value,
            "zoras_fountain": self.options.zoras_fountain.value,
            "sleeping_waterfall": self.options.sleeping_waterfall.value,
            "jabu_jabu": self.options.jabu_jabu.value,
            "lock_overworld_doors": self.options.lock_overworld_doors.value,
            "fortress_carpenters": self.options.fortress_carpenters.value,
            "rainbow_bridge": self.options.rainbow_bridge.value,
            "rainbow_bridge_greg_modifier": self.options.rainbow_bridge_greg_modifier.value,
            "rainbow_bridge_stones_required": self.options.rainbow_bridge_stones_required.value,
            "rainbow_bridge_medallions_required": self.options.rainbow_bridge_medallions_required.value,
            "rainbow_bridge_dungeon_rewards_required": self.options.rainbow_bridge_dungeon_rewards_required.value,
            "rainbow_bridge_dungeons_required": self.options.rainbow_bridge_dungeons_required.value,
            "rainbow_bridge_skull_tokens_required": self.options.rainbow_bridge_skull_tokens_required.value,
            "ganons_trials": self.options.ganons_trials.value,
            "ganons_trials_count": self.options.ganons_trials_count.value,
            "required_trials": self.ganons_trials,
            "triforce_hunt": self.options.triforce_hunt.value,
            "triforce_hunt_pieces_total": self.options.triforce_hunt_pieces_total.value,
            "triforce_hunt_pieces_required": self.triforce_pieces_required,
            "shuffle_songs": self.options.shuffle_songs.value,
            "shuffle_skull_tokens": self.options.shuffle_skull_tokens.value,
            "skulls_sun_song": self.options.skulls_sun_song.value,
            "shuffle_kokiri_sword": self.options.shuffle_kokiri_sword.value,
            "shuffle_master_sword": self.options.shuffle_master_sword.value,
            "shuffle_childs_wallet": self.options.shuffle_childs_wallet.value,
            "shuffle_tycoon_wallet": self.options.shuffle_tycoon_wallet.value,
            "shuffle_fairy_ocarina": self.options.shuffle_fairy_ocarina.value,
            "shuffle_ocarina_of_time": self.options.shuffle_ocarina_of_time.value,
            "shuffle_ocarina_buttons": self.options.shuffle_ocarina_buttons.value,
            "shuffle_swim": self.options.shuffle_swim.value,
            "shuffle_gerudo_membership_card": self.options.shuffle_gerudo_membership_card.value,
            "shuffle_weird_egg": self.options.shuffle_weird_egg.value,
            "shuffle_fishing_pole": self.options.shuffle_fishing_pole.value,
            "shuffle_deku_stick_bag": self.options.shuffle_deku_stick_bag.value,
            "shuffle_deku_nut_bag": self.options.shuffle_deku_nut_bag.value,
            "shuffle_freestanding_items": self.options.shuffle_freestanding_items.value,
            "shuffle_shops": self.options.shuffle_shops.value,
            "shuffle_shops_item_amount": self.options.shuffle_shops_item_amount.value,
            "shop_prices": self.shop_prices,
            "shop_vanilla_items": self.shop_vanilla_items,
            "shuffle_fish": self.options.shuffle_fish.value,
            "shuffle_scrubs": self.options.shuffle_scrubs.value,
            "shuffle_beehives": self.options.shuffle_beehives.value,
            "shuffle_cows": self.options.shuffle_cows.value,
            "shuffle_pots": self.options.shuffle_pots.value,
            "shuffle_crates": self.options.shuffle_crates.value,
            "shuffle_trees": self.options.shuffle_trees.value,
            "shuffle_merchants": self.options.shuffle_merchants.value,
            "shuffle_frog_song_rupees": self.options.shuffle_frog_song_rupees.value,
            "shuffle_adult_trade_items": self.options.shuffle_adult_trade_items.value,
            "shuffle_boss_souls": self.options.shuffle_boss_souls.value,
            "shuffle_fountain_fairies": self.options.shuffle_fountain_fairies.value,
            "shuffle_stone_fairies": self.options.shuffle_stone_fairies.value,
            "shuffle_bean_fairies": self.options.shuffle_bean_fairies.value,
            "shuffle_song_fairies": self.options.shuffle_song_fairies.value,
            "shuffle_grass": self.options.shuffle_grass.value,
            "shuffle_dungeon_rewards": self.options.shuffle_dungeon_rewards.value,
            "maps_and_compasses": self.options.maps_and_compasses.value,
            "ganons_castle_boss_key": self.options.ganons_castle_boss_key.value,
            "ganons_castle_boss_key_greg_modifier": self.options.ganons_castle_boss_key_greg_modifier.value,
            "ganons_castle_boss_key_stones_required": self.options.ganons_castle_boss_key_stones_required.value,
            "ganons_castle_boss_key_medallions_required": self.options.ganons_castle_boss_key_medallions_required.value,
            "ganons_castle_boss_key_dungeon_rewards_required": self.options.ganons_castle_boss_key_dungeon_rewards_required.value,
            "ganons_castle_boss_key_dungeons_required": self.options.ganons_castle_boss_key_dungeons_required.value,
            "ganons_castle_boss_key_skull_tokens_required": self.options.ganons_castle_boss_key_skull_tokens_required.value,
            "small_key_shuffle": self.options.small_key_shuffle.value,
            "gerudo_fortress_key_shuffle": self.options.gerudo_fortress_key_shuffle.value,
            "boss_key_shuffle": self.options.boss_key_shuffle.value,
            "key_rings": self.options.key_rings.value,
            "key_rings_count": self.options.key_rings_count.value,
            "gerudo_fortress_key_ring": self.options.gerudo_fortress_key_ring.value,
            "forest_temple_key_ring": self.options.forest_temple_key_ring.value,
            "fire_temple_key_ring": self.options.fire_temple_key_ring.value,
            "water_temple_key_ring": self.options.water_temple_key_ring.value,
            "spirit_temple_key_ring": self.options.spirit_temple_key_ring.value,
            "shadow_temple_key_ring": self.options.shadow_temple_key_ring.value,
            "bottom_of_the_well_key_ring": self.options.bottom_of_the_well_key_ring.value,
            "gerudo_training_ground_key_ring": self.options.gerudo_training_ground_key_ring.value,
            "ganons_castle_key_ring": self.options.ganons_castle_key_ring.value,
            "big_poe_target_count": self.options.big_poe_target_count.value,
            "skip_child_zelda": self.options.skip_child_zelda.value,
            "skip_epona_race": self.options.skip_epona_race.value,
            "complete_mask_quest": self.options.complete_mask_quest.value,
            "skip_scarecrows_song": self.options.skip_scarecrows_song.value,
            "start_with_links_pocket": self.options.start_with_links_pocket.value,
            "start_with_kokiri_sword": self.options.start_with_kokiri_sword.value,
            "start_with_deku_shield": self.options.start_with_deku_shield.value,
            "start_with_master_sword": self.options.start_with_master_sword.value,
            "start_with_stick_ammo": self.options.start_with_stick_ammo.value,
            "start_with_nut_ammo": self.options.start_with_nut_ammo.value,
            "start_with_magic_beans": self.options.start_with_magic_beans.value,
            "start_with_zeldas_lullaby": self.options.start_with_zeldas_lullaby.value,
            "start_with_eponas_song": self.options.start_with_eponas_song.value,
            "start_with_sarias_song": self.options.start_with_sarias_song.value,
            "start_with_suns_song": self.options.start_with_suns_song.value,
            "start_with_song_of_time": self.options.start_with_song_of_time.value,
            "start_with_song_of_storms": self.options.start_with_song_of_storms.value,
            "start_with_minuet": self.options.start_with_minuet.value,
            "start_with_bolero": self.options.start_with_bolero.value,
            "start_with_serenade": self.options.start_with_serenade.value,
            "start_with_requiem": self.options.start_with_requiem.value,
            "start_with_nocturne": self.options.start_with_nocturne.value,
            "start_with_prelude": self.options.start_with_prelude.value,
            "full_wallets": self.options.full_wallets.value,
            "bombchu_bag": self.options.bombchu_bag.value,
            "bombchu_drops": self.options.bombchu_drops.value,
            "blue_fire_arrows": self.options.blue_fire_arrows.value,
            "sunlight_arrows": self.options.sunlight_arrows.value,
            "rocs_feather": self.options.rocs_feather.value,
            "infinite_upgrades": self.options.infinite_upgrades.value,
            "skeleton_key": self.options.skeleton_key.value,
            "slingbow_break_beehives": self.options.slingbow_break_beehives.value,
            "starting_age": self.options.starting_age.value,
            "shuffle_100_gs_reward": self.options.shuffle_100_gs_reward.value,
            "ice_trap_count": self.options.ice_trap_count.value,
            "ice_trap_filler_replacement": self.options.ice_trap_filler_replacement.value,
            "no_logic": self.options.true_no_logic.value,
            "apworld_version": self.apworld_version,
            "enable_all_tricks": self.options.enable_all_tricks.value,
            "tricks_in_logic": self.options.tricks_in_logic.value,
            "medallion_locked_trials": self.options.medallion_locked_trials.value,
            "starting_hearts": self.options.starting_hearts.value,
            "hint_clarity": self.options.hint_clarity.value,
            "gossip_stone_hints": self.options.gossip_stone_hints.value,
            "tot_altar_hint": self.options.tot_altar_hint.value,
            "ganondorf_hint": self.options.ganondorf_hint.value,
            "sheik_la_hint": self.options.sheik_la_hint.value,
            "boss_key_hint": self.options.boss_key_hint.value,
            "dampe_diary_hint": self.options.dampe_diary_hint.value,
            "greg_hint": self.options.greg_hint.value,
            #"hyrule_loach_hint": self.options.hyrule_loach_hint.value,
            "saria_hint": self.options.saria_hint.value,
            "mido_hint": self.options.mido_hint.value,
            "frog_game_hint": self.options.frog_game_hint.value,
            "ocarina_of_time_hint": self.options.ocarina_of_time_hint.value,
            "big_goron_hint": self.options.big_goron_hint.value,
            "big_poe_hint": self.options.big_poe_hint.value,
            "chicken_hint": self.options.chicken_hint.value,
            "malon_hint": self.options.malon_hint.value,
            "horseback_archery_hint": self.options.horseback_archery_hint.value,
            "fishing_pole_hint": self.options.fishing_pole_hint.value,
            #"warp_song_hint": self.options.warp_song_hint.value,
            "scrub_hints": self.options.scrub_hints.value,
            "merchant_hints": self.options.merchant_hints.value,
            "gs_10_hint": self.options.gs_10_hint.value,
            "gs_20_hint": self.options.gs_20_hint.value,
            "gs_30_hint": self.options.gs_30_hint.value,
            "gs_40_hint": self.options.gs_40_hint.value,
            "gs_50_hint": self.options.gs_50_hint.value,
            "gs_100_hint": self.options.gs_100_hint.value,
            "mask_shop_hint": self.options.mask_shop_hint.value,
            "static_hints": static_hints,
            "hintable_items": {item.code for item in self.item_pool + self.preplaced_items if item.code is not None},
            "starting_hearts": self.options.starting_hearts.value,
            "archipelago_seed": self.random.randint(0, 4294967295) #This is a uint32_t in ship
        }

def launch_client(*args: str):
    from .Client import launch
    launch_component(launch, name="Longshot (Full Logic Development) Client", args=args)


# Longshot adapter appended to the preserved SoH logic implementation by builder.
# All upstream regions, rules, option schemas, classifications and fill remain.
import json as _json
import copy as _copy
import threading as _threading
from pathlib import Path as _Path

# Launcher generates templates with generate_hidden=False. Keep this explicitly
# named development world visible so its installed options can be exported.
SohWorld.hidden = False
_soh_generate_early = SohWorld.generate_early
_soh_fill_slot_data = SohWorld.fill_slot_data
_soh_create_item = SohWorld.create_item
_soh_create_regions = SohWorld.create_regions
_soh_set_completion_rule = SohWorld.set_completion_rule
from .option_status import REMOVED_OPTIONS as _removed_options
from .option_status import FIXED_OPTIONS as _fixed_options
from .victory_contract import GOALS as _victory_goals, MEDAL_EVENTS as _medal_events


def _longshot_create_regions(self):
    _soh_create_regions(self)
    if self.options.goal.value != 1:
        return
    # Conservative rematch access: return home after unlocking both ages and
    # defeating the corresponding original bosses. Rematches supply their own
    # temporary equipment; shuffled stones/medallions are not boss-clear proof.
    child = (Events.DEKU_TREE_COMPLETED, Events.DODONGOS_CAVERN_COMPLETED, Events.JABU_JABUS_BELLY_COMPLETED)
    adult = (Events.FOREST_TEMPLE_COMPLETED, Events.FIRE_TEMPLE_COMPLETED, Events.WATER_TEMPLE_COMPLETED,
             Events.SHADOW_TEMPLE_COMPLETED, Events.SPIRIT_TEMPLE_COMPLETED)
    requirements = {'spiritual_stone': child, 'five_sages': adult,
                    'hero_of_time': (*child, *adult, Events.GAME_COMPLETED)}
    home = self.get_region(str(Regions.KF_LINKS_HOUSE))
    for key, name in _medal_events.items():
        location = Location(self.player, name, None, home)
        required = tuple(map(str, (*requirements[key], Events.TIME_TRAVEL)))
        location.access_rule = lambda state, required=required: state.has_all(required, self.player)
        location.place_locked_item(Item(name, ItemClassification.progression, None, self.player))
        home.locations.append(location)


def _longshot_set_completion_rule(self, goal=None):
    # Preserve temporary goals used by upstream restrictive pre-fill.
    if goal is None and self.options.goal.value == 1:
        goal = Has(str(Events.GAME_COMPLETED))
        for name in _medal_events.values():
            goal = goal & Has(name)
    return _soh_set_completion_rule(self, goal)


def _longshot_validate_removed(self):
    for name, expected in _fixed_options.items():
        if getattr(self.options, name).value != expected:
            raise OptionError('Removed Longshot option cannot be changed: ' + name)
    if (self.options.rainbow_bridge.value == 7 or self.options.rainbow_bridge_greg_modifier
            or self.options.ganons_castle_boss_key_greg_modifier or self.options.greg_hint):
        raise OptionError('Removed reward and bridge modes cannot be enabled in this Longshot world')


def _longshot_create_item(self, name, *args, **kwargs):
    if str(name) in (str(Items.GREG_THE_GREEN_RUPEE), str(Items.TRIFORCE_PIECE)):
        raise OptionError('This item was removed from the Longshot world: ' + str(name))
    return _soh_create_item(self, name, *args, **kwargs)


def _longshot_generate_early(self):
    passthrough=getattr(self.multiworld,'re_gen_passthrough',{}).get(self.game,{})
    for name, expected in _fixed_options.items():
        if name in passthrough and passthrough[name] != expected:
            raise OptionError('Removed Longshot option cannot be enabled through tracker data: ' + name)
    if passthrough.get('triforce_hunt') or passthrough.get('true_no_logic'):
        raise OptionError('Longshot passthrough cannot enable no-logic or an alternate victory goal')
    if (passthrough.get('rainbow_bridge')==7 or passthrough.get('greg_hint')
            or passthrough.get('rainbow_bridge_greg_modifier') or passthrough.get('ganons_castle_boss_key_greg_modifier')):
        raise OptionError('Removed reward and bridge modes cannot be enabled through tracker data')
    _longshot_validate_removed(self)
    if self.options.true_no_logic or self.options.triforce_hunt:
        raise OptionError('Longshot development requires normal logic and defeating Ganon; alternate goals are not implemented')
    # Legacy YAML could request an egg shuffle. The castle NPC gifts are fixed.
    self.options.shuffle_weird_egg.value = 0
    _soh_generate_early(self)
    self.options.shuffle_weird_egg.value = 0
    if any(getattr(self.options,key).value.get('Master Sword',0) for key in ('start_inventory','start_inventory_from_pool')):
        raise OptionError('Use shuffle_master_sword to select the temple reward or a randomized Master Sword. Remove the starting Master Sword.')
    if any(getattr(self.options,key).value.get('Light Medallion',0) for key in ('start_inventory','start_inventory_from_pool')):
        raise OptionError('Rauru awards the Light Medallion. Remove it from starting inventory.')
    if passthrough:
        skip = passthrough.get('skip_ganon_castle_descent', 0)
        if type(skip) not in (bool, int) or skip not in (0, 1):
            raise OptionError('Invalid castle descent option in tracker slot data')
        self.options.skip_ganon_castle_descent.value = int(skip)
    if 'goal' in passthrough:
        value = passthrough['goal']
        if type(value) is not int or value not in _victory_goals:
            raise OptionError('Unsupported Longshot tracker victory goal')
        self.options.goal.value = value
    _longshot_validate_removed(self)
    if self.options.true_no_logic or self.options.triforce_hunt:
        raise OptionError('Longshot passthrough cannot enable no-logic or an alternate victory goal')
    self._longshot_slot_cache=None
    self._longshot_slot_lock=_threading.Lock()


def _longshot_fill_slot_data(self):
    with self._longshot_slot_lock:
        if self._longshot_slot_cache is None:
            result=_soh_fill_slot_data(self)
            result={k:v for k,v in result.items() if 'greg' not in k and 'triforce' not in k}
            result['goal'] = self.options.goal.value
            result['skip_ganon_castle_descent'] = self.options.skip_ganon_castle_descent.value
            result['longshot']={'schema':1,'temple_rewards':1,'native_installable':False,'goal':_victory_goals[self.options.goal.value],
                                'source_manifest':_json.loads(pkgutil.get_data(__name__,'source-manifest.json'))['sha256']}
            from .starting_contract import starting_contract
            from .access_contract import digest
            from .victory_contract import contract as victory_contract
            result['longshot']['victory_sha256'] = digest(victory_contract(result['longshot']['goal']))
            result['longshot']['starting_sha256']=digest(starting_contract(
                self.multiworld.precollected_items[self.player], item_data_table,
                dict(starting_age=self.options.starting_age.value, starting_hearts=self.options.starting_hearts.value)))
            self._longshot_slot_cache=result
        result=_copy.deepcopy(self._longshot_slot_cache)
        from .reward_contract import reward_contract
        locations,shops=_longshot_reward_rows(self)
        result['longshot']['placements_sha256']=reward_contract(
            locations,shops,self.multiworld.seed_name,self.player)['placements_sha256']
        result['longshot']['incoming_sha256']=_longshot_incoming(self)['sha256']
        return result


def _longshot_incoming(self):
    from .incoming_contract import incoming_contract
    rows=[]
    for location in self.multiworld.get_locations():
        item=location.item
        if location.address is not None and item is not None and item.player==self.player and location.player!=self.player:
            rows.append(dict(item=str(item.name),item_id=item.code,location=location.address,source=location.player,flags=int(item.classification)&7))
    return incoming_contract(rows)


def _longshot_reward_rows(self):
    from .native_layout import _LAYOUT
    locations=[]
    for location in self.multiworld.get_locations(self.player):
        if location.address is None:continue
        item=location.item
        locations.append(dict(location=str(location.name),id=location.address,region=str(location.parent_region.name),
                              item=str(item.name),item_id=item.code,recipient=item.player,recipient_name=self.multiworld.get_player_name(item.player),
                              item_flags=int(item.classification) & 7,locked=location.locked))
        if location.name in _LAYOUT['vendors']:
            locations[-1]['vendor_price']=self.shop_prices[location.name]
    from .ShopItems import all_shop_locations
    from .LogicHelpers import get_wallet_for_shop_slot
    shops=[]
    for region, slots in all_shop_locations:
        for name in slots:
            location=self.get_location(name)
            wallet,price=get_wallet_for_shop_slot(name,self)
            shops.append(dict(location=str(name),region=str(region),id=location.address,
                              item=str(location.item.name),item_id=location.item.code,recipient=location.item.player,
                              price=price,wallet=wallet,ap_check=location.address is not None,
                              native_status=('ap_purchase_receipts_not_bound' if location.address is not None else 'ordinary_stock_asset_compiler_gameplay_pending')))
    return locations,shops


_soh_set_rules = SohWorld.set_rules


def _longshot_set_rules(self):
    from collections import defaultdict
    from .KeyShuffle import small_key_option_matching
    from .Locations import location_data_table

    _soh_set_rules(self)
    # Count only actual pool copies, after starting inventory and locked gifts.
    # Identify a dungeon by its world and dungeon tag. Foreign games retain
    # their own rules and can receive a Longshot key normally.
    groups = defaultdict(list)
    for owner in self.multiworld.worlds.values():
        if isinstance(owner,SohWorld) and owner.options.small_key_shuffle in ('any_dungeon','anywhere'):
            names = small_key_option_matching(owner)
            for item in owner.item_pool + owner.pre_fill_pool:
                if item.name in names:
                    groups[item.player,item.name].append(item)
    if not groups:
        return
    for location in self.get_locations():
        info = location_data_table.get(location.name)
        if info is None or info.dungeon_tag is None:
            continue
        group = info.dungeon_tag
        previous = location.item_rule
        def allowed(item, test=previous, tag=group, player=self.player):
            if not test(item):
                return False
            copies = groups.get((item.player,item.name),())
            return len(copies)<2 or any(
                copy is not item and (copy.location is None or copy.location.player!=player or
                    location_data_table.get(copy.location.name) is None or
                    location_data_table[copy.location.name].dungeon_tag!=tag)
                for copy in copies)
        location.item_rule = allowed


def _validate_small_keys(self):
    from collections import defaultdict
    from .Locations import location_data_table
    from .KeyShuffle import small_key_option_matching
    from Fill import FillError
    if self.options.small_key_shuffle not in ('any_dungeon','anywhere'):
        return
    areas=defaultdict(list)
    keys=small_key_option_matching(self)
    for location in self.multiworld.get_filled_locations():
        item=location.item
        if item is None or item.player!=self.player or item.name not in keys:
            continue
        spec=location_data_table.get(location.name) if isinstance(self.multiworld.worlds[location.player],SohWorld) else None
        areas[item.name].append((location.player,spec.dungeon_tag) if spec and spec.dungeon_tag else None)
    for name,physical in areas.items():
        if len(physical)>1 and None not in physical and len(set(physical))==1:
            raise FillError(f"All copies of {name} were placed in one dungeon. Check plando and placement restrictions.")


def _longshot_generate_output(self,output_directory):
    _validate_small_keys(self)
    # Preserve source-native IDs and explicit remote recipients. This is a logical
    # plan, never an instruction to apply unverified native inventory writes.
    locations,shops=_longshot_reward_rows(self)
    plan=dict(schema=1,game=self.game,goal=_victory_goals[self.options.goal.value],seed=self.multiworld.seed_name,slot=self.player,slot_name=self.player_name,
              native_installable=False,options={name:getattr(self.options,name).value for name in self.options_dataclass.type_hints if name not in _removed_options or name in _fixed_options},
              slot_data=self.fill_slot_data(),placements=sorted(locations,key=lambda x:x['id']),shops=shops)
    from .victory_contract import contract as victory_contract, validate as validate_victory
    plan['native_victory'] = victory_contract(plan['goal'])
    validate_victory(plan)
    from .reward_contract import reward_contract, validate_rewards
    plan['native_incoming']=_longshot_incoming(self)
    plan['native_rewards']=reward_contract(locations,shops,plan['seed'],plan['slot'])
    validate_rewards(plan)
    from .access_contract import access_contract
    plan['native_access']=access_contract(plan['options'],plan['slot_data']['required_trials'])
    from .starting_contract import starting_contract, validate_starting
    plan['native_starting']=starting_contract(self.multiworld.precollected_items[self.player], item_data_table, plan['options'])
    validate_starting(plan)
    # AP keeps resolved plando entries as dataclasses. Preserve their fields in the exported JSON.
    from dataclasses import asdict
    plan['options']['plando_items'] = [asdict(entry) for entry in self.options.plando_items.value]
    path=_Path(output_directory)/(self.multiworld.get_out_file_name_base(self.player)+'.aplongshotplan')
    path.write_text(_json.dumps(plan,indent=2,default=list)+'\n',encoding='utf-8')


SohWorld.generate_early=_longshot_generate_early
SohWorld.fill_slot_data=_longshot_fill_slot_data
SohWorld.generate_output=_longshot_generate_output
SohWorld.create_item=_longshot_create_item
SohWorld.create_regions=_longshot_create_regions
SohWorld.set_completion_rule=_longshot_set_completion_rule

SohWorld.set_rules=_longshot_set_rules
