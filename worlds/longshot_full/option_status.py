"""Public option policy and generator/native implementation status."""
KEY_RING_OPTIONS = frozenset({
    'key_rings', 'key_rings_count', 'gerudo_fortress_key_ring', 'forest_temple_key_ring',
    'fire_temple_key_ring', 'water_temple_key_ring', 'spirit_temple_key_ring', 'shadow_temple_key_ring',
    'bottom_of_the_well_key_ring', 'gerudo_training_ground_key_ring', 'ganons_castle_key_ring',
})
STARTING_SONG_OPTIONS = frozenset('start_with_' + name for name in (
    'zeldas_lullaby', 'eponas_song', 'sarias_song', 'suns_song', 'song_of_time', 'song_of_storms',
    'minuet', 'bolero', 'serenade', 'requiem', 'nocturne', 'prelude'))
OTHER_HINT_OPTIONS = frozenset({
    'tot_altar_hint', 'ganondorf_hint', 'sheik_la_hint', 'boss_key_hint', 'dampe_diary_hint',
    'saria_hint', 'mido_hint', 'frog_game_hint', 'ocarina_of_time_hint', 'big_goron_hint', 'big_poe_hint',
    'chicken_hint', 'malon_hint', 'horseback_archery_hint', 'fishing_pole_hint', 'scrub_hints',
    'merchant_hints', 'gs_10_hint', 'gs_20_hint', 'gs_30_hint', 'gs_40_hint', 'gs_50_hint',
    'gs_100_hint', 'mask_shop_hint',
})
# Retained privately for inherited logic and server/native contracts. Never roll
# these from hidden defaults: old YAML/tracker attempts to enable them are errors.
FIXED_OPTIONS = {name: 0 for name in KEY_RING_OPTIONS | STARTING_SONG_OPTIONS | OTHER_HINT_OPTIONS | {
    'start_with_master_sword', 'skeleton_key', 'infinite_upgrades', 'shuffle_boss_souls', 'rocs_feather',
    'full_wallets', 'bombchu_bag', 'bombchu_drops', 'blue_fire_arrows',
    'lock_overworld_doors', 'shuffle_fish', 'shuffle_song_fairies', 'shuffle_bean_fairies',
    'shuffle_stone_fairies', 'shuffle_fountain_fairies',
}}
FIXED_OPTIONS['hint_clarity'] = 2  # Clear gossip text; no separate public hint feature.
REMOVED_OPTIONS = frozenset({
    'rainbow_bridge_greg_modifier', 'ganons_castle_boss_key_greg_modifier', 'greg_hint',
    'triforce_hunt', 'triforce_hunt_pieces_total', 'triforce_hunt_pieces_required_percentage',
}) | frozenset(FIXED_OPTIONS)


def comments(name):
    if name == 'shuffle_frog_song_rupees':
        return ['Five individual frog-song checks use the melody played on its first performance. Native gameplay verification pending.']
    if name == 'shuffle_100_gs_reward':
        return ['The Skulltula House father has one AP check at 100 tokens, shared by both native reward routes. Native gameplay verification pending.']
    if name == 'complete_mask_quest':
        return ['Generation allows borrowing later masks once the Happy Mask Shop is open.',
                'Speak to the mask salesman in the open shop to complete the sales quest and borrow masks. Native gameplay verification pending.']
    if name == 'skip_scarecrows_song':
        return ['Generation can skip the child and adult song-registration events with an ocarina and the required buttons.',
                'Free play with either ocarina checks the native summon zone and calls Pierre there. Native gameplay verification pending.']
    if name in {'ice_trap_count', 'ice_trap_filler_replacement'}:
        return ['Generation fills the fixed trap count first, then replaces the selected percentage of remaining filler.',
                'The native compiler queues a freeze for the next idle action on either age. In-game freezing awaits verification.']
    if name == 'gossip_stone_hints':
        return ['Native stones describe real items at locations in this slot, including the recipient for outgoing items.',
                'The 40 named rumors are stable for the seed. Need Truth requires the equipped Mask of Truth. Need Stone requires the Stone of Agony. Windows gameplay verification pending.']
    if name.startswith(('shuffle_scrubs','shuffle_merchants','scrub_affordable','merchant_affordable')):
        return ['STATUS: remake vendor placements, prices and one-time purchase receipts compiled.',
                'COVERAGE: up to 15 distinct main-world Business Scrubs and four standalone merchants. Windows gameplay verification pending.']
    if name in ('shuffle_fairy_ocarina', 'shuffle_ocarina_of_time'):
        return ['Separate named items. Either instrument enables free play. A later Fairy Ocarina preserves the Ocarina of Time.']
    if name == 'shuffle_master_sword':
        return ['Off gives the Master Sword and Light Medallion at the first awakening. On keeps the Light Medallion there and places the sword elsewhere. Adult starts receive the post-awakening rewards on arrival.']
    if name == 'skip_child_zelda':
        return ['New-save castle story and Impa placement compiled. Egg and letter stay with their NPCs when off. Windows gameplay validation pending.']
    if name == 'skip_ganon_castle_descent':
        return ['Generator and native event routing implemented. Final arena arrival awaits in-game verification.']
    if name == 'goal':
        return ['STATUS: Ganon / Ganon and all three Master Medals are exported in the seed and server contract.',
                'LOGIC: Ganon is mandatory; medal events additionally require original boss clears, time travel and returning home.',
                'NATIVE: saved Ganon marker and three rematch award flags; isolated save-bound victory observer sends AP completion.',
                'TESTED: real AP server with simulated game mailbox, native asset validation, C event-read guards and restart persistence.',
                'REMAINING: actual native ending/Hall of Fallen Foes tests and integration with the full-world reward runtime.',
                'The full-world package remains development-only; the extended rematch rules are conservative and not gameplay-verified.']
    if name == 'shuffle_adult_trade_items':
        return ['GENERATOR: Adult trade locations use the SoH age, item and region rules.',
                'NATIVE: Ten adult trade handoffs have reward bindings, including all five timed-chain exchanges.',
                'TEST NEXT: Verify quest access, item removal, timed-item behavior and receipt persistence during play.']
    if name == 'slingbow_break_beehives':
        return ['STATUS: SoH progression rule ported; native hive projectile damage option compiled when beehive shuffle is enabled.',
                'NATIVE: on accepts Slingshot seeds and Bow arrows; off blocks both. Unshuffled hives retain native behavior.',
                'TEST NEXT: Verify projectile collisions, the seven hive checks, and one reward per hive after re-entry.']
    if name == 'sunlight_arrows':
        return ['STATUS: SoH generator permits Light Arrows for sun switches when enabled.',
                'NATIVE: Experimental. The settings and reward compilers add a player Light Arrow hit route to the three solar-switch actor variants. Native mirror illumination and room outputs are preserved.',
                'TEST NEXT: Verify Light Arrow contact, mirror light, negative projectile controls and decoy effects in the Spirit Temple and Ganon Castle.']
    if name == 'true_no_logic':
        return ['STATUS: UNSUPPORTED; enabling this is rejected. Leave false.']
    if name in {'progression_balancing', 'accessibility'}:
        return ['STATUS: IMPLEMENTED in Archipelago generation.',
                'TESTED: beatability/accessibility and progression balancing in the 80-scenario logic suite.',
                'GAME: this controls generation; it does not need a separate in-game settings hook.']
    if name in {'local_items', 'non_local_items', 'start_hints', 'start_location_hints',
                'exclude_locations', 'priority_locations', 'item_links', 'plando_items'}:
        return ['STATUS: Uses Archipelago core generation/server behavior.',
                'COVERAGE: inherited option; not every custom combination has a dedicated test.',
                'GAME: resulting placements still depend on the full-world item/location adapters.']
    if name in {'start_inventory', 'start_inventory_from_pool'} or name.startswith('start_with_') or name == 'starting_hearts':
        return ['STATUS: Final AP precollected inventory is exported and checked against server slot data.',
                'NATIVE: partial new-save compiler covers equipment, songs, progressive upgrades, health and dungeon-targeted starting items.',
                'TESTED: 28 generation scenarios; 24 startup plans compile and 4 explicitly remain pending; 75 actor mappings, 20 health configurations and 44 dungeon-item cases validated statically.',
                'REMAINING: unsupported loadouts are refused; ammo/refills, general save binding and gameplay verification remain pending.']
    if name == 'starting_age':
        return ['STATUS: SoH generation age rules implemented, including forced-child-start rules.',
                'NATIVE: child startup supported; experimental adult new-game arrival in the courtyard outside the Temple of Time.',
                'DOOR: The starting route preserves the rolled door mode. Restricted-door adult starts still need gameplay validation.',
                'INVENTORY: final AP starting inventory only; Link\'s Pocket reward remains a separate AP transaction.',
                'REMAINING: native spawn/equipment/age-return tests and full-world save binding; no gameplay verification claimed.']
    if name == 'full_wallets':
        return ['STATUS: Native wallet capacities retained: 200 / 500 / 1000 rupees.',
                'NATIVE: optional refill-on-upgrade metadata and new-save rupee grant compiled; disabled leaves native wallet resources unchanged.',
                'REMAINING: gameplay verification and full-world save-bound item delivery.']
    if name == 'fortress_carpenters':
        return ['STATUS: SoH generator supports Normal / Fast / Free. Longshot Fast requires only the retained rescue and one fortress key.',
                'NATIVE: Normal preserves native rescue; Free new-save fields and cell bypass implemented, with card from AP starting inventory.',
                'EXPERIMENTAL: Fast pre-rescues three native carpenters and retains NPC016, its guard, key and rescue flow. SoH route equivalence is not verified.',
                'TESTED: generated seed and actual rescue-rule tests, static assets and combined asset builds; native gameplay is unverified.',
                'PRESERVED: later Spirit Temple quest, rewards, dungeon keys and existing AP receipt fields.',
                'REMAINING: Fast route verification; full-world AP key/reward interception, save binding and combined native gameplay verification.']
    if name == 'zoras_fountain':
        return ['STATUS: SoH generator rules implemented for all three modes.',
                'NATIVE: open changes the child King Zora schedule; closed_as_child retains native behavior. All 29 base/quest schedules inspected.',
                'EXPERIMENTAL: closed compiles letter-dependent adult anchors and a private red-ice spawn-position hook in both adult maps.',
                'PRESERVED: letter/tunic/trade event code, quest flags, actor save identities and original thaw logic.',
                'REMAINING: native anchor selection while frozen/thawed, collision, thaw-event framing and reward tests; all modes require gameplay verification.']
    if name in {'closed_forest', 'door_of_time'}:
        return ['STATUS: Generator access logic implemented; restrictive/open configurations tested.',
                'GAME TESTS: the existing open-forest/open-Door-of-Time access patches worked.',
                'BINDING: all forest and Door modes compile; song_only checks the learned song plus either ocarina and retains actual song input.',
                'REMAINING: combined in-game validation and full-world integration.']
    if name == 'sleeping_waterfall':
        return ['STATUS: Generator rules and rolled-setting native profile compiler connected.',
                'MODES: closed, open, song_once; song_once retains the Lullaby requirement in logic.',
                'REMAINING: mode-specific in-game validation and full-world integration.']
    if name in {'kakariko_gate', 'jabu_jabu'}:
        return ['STATUS: Generator access rules and native access-test profile binding implemented.',
                'NATIVE: closed preserves original resources; open patches the gate/entrance controls.',
                'REMAINING: new patches require in-game validation; full-world integration remains pending.']
    if name == 'shuffle_kokiri_sword':
        return ['STATUS: Generator shuffle implemented; native chest replacement and remote Sword delivery worked in pilots.',
                'REMAINING: apply this full-world YAML option through the general item/location integration.']
    if name=='small_key_shuffle':
        return ['Own Dungeon reserves a Forest Temple Small Key in the First Room Chest. Vanilla keeps its original keys.',
                'Any Dungeon and Anywhere distribute each multi-key set across destinations when placed in dungeons. Overworld and Start With retain their normal scopes.']
    if name in {'maps_and_compasses', 'small_key_shuffle', 'boss_key_shuffle', 'gerudo_fortress_key_shuffle',
                'key_rings', 'key_rings_count'} or '_key_ring' in name or name.startswith('ganons_castle_boss_key'):
        return ['STATUS: Dungeon-item/key generation and placement restrictions implemented.',
                'TESTED: own-dungeon/any-dungeon/overworld/anywhere/vanilla/start-with individual keys and Ganon key modes.',
                'NATIVE: 35 dungeon-targeted reward descriptors cover maps, compasses, small keys, Fortress keys and boss keys.',
                'KEY STATE: acquisition updates the named dungeon spendable count, lifetime total and first-key flag; starting keys do the same.',
                'ADAPTERS: local chest, scripted, pickup and shop graphs compiled and simulated; generic current-dungeon grants are bypassed.',
                'REMAINING: in-game UI/locked-door/save verification, general remote delivery, remaining exact chest bindings and full-world integration.']
    if name.startswith('shuffle_shops') or name == 'shop_affordable_prices':
        return ['STATUS: Shop stock, generated prices and wallet requirements implemented in the generator.',
                'WALLETS: native capacities retained at 200 / 500 / 1000; affordability logic matches these limits.',
                'TESTED: 24 shop generations with native wallet limits, including prices and beatability.',
                'NATIVE: ordinary stock has private shelf actors, matching prices, vendor tables and Bomb Bag purchase guards; asset validation passed.',
                'AP PURCHASES: experimental vendor/slot routing, confirmation, exact-price/payment checks, saved intent and one-time receipt compiled.',
                'REMAINING: live charging/grant/save tests, shelf names/models, intent reconciliation, age access and full-world remote delivery.']
    if name == 'shuffle_skull_tokens':
        return ['COVERAGE: 100 distinct remake Gold Skulltulas across the overworld and dungeons.',
                'Child and adult records for one spider share a check. The marsh grotto requires a child visit before the adult crate.',
                'The 100-token House of Skulltula reward is configured separately. Full-world gameplay verification is pending.']
    if name in ('shuffle_grass','shuffle_crates','shuffle_trees'):
        sites={'shuffle_grass':'108 cuttable grass locations','shuffle_crates':'43 breakable crate locations','shuffle_trees':'53 tree locations'}
        return ['Remake coverage includes '+sites[name]+'. Physical variants of a shared check have one receipt.',
                'Off uses ordinary drops. Expanded coverage has native asset checks and still needs in-game verification.']
    if name == 'shuffle_pots':
        return ['489 breakable-pot checks across both scopes. Nine escape-route checks require playing the castle descent.',
                'Controller-owned and rematch pots keep their native spawn and refill routes. Expanded coverage awaits Windows gameplay testing.']
    if name == 'shuffle_beehives':
        return ['STATUS: Seven existing Kakariko grotto hives have individual IDs and a bomb-cover access rule.',
                'GAME: Each hive has a native reward and receipt shared across its three map variants.',
                'REMAINING: Verify cover access, native drops and persistence in a full-world gameplay session.']
    if name == 'shuffle_dungeon_rewards':
        return ['STATUS: Optional SoH stones/medallions shuffle is present in the generator.',
                'TEST CONFIGURATION: OFF; boss stones and medallions stay vanilla.',
                'REMAINING: native randomized reward/quest handling and gameplay validation.']
    if name in {'ganons_trials', 'ganons_trials_count'}:
        return ['STATUS: Generator selection and native new-save barrier defaults connected.',
                'BINDING: uses the exact server-selected trials; no local reroll or reward grants.',
                'REMAINING: combined in-game validation and full-world integration; Ganon reporting remains pending.']
    if name.startswith('rainbow_bridge'):
        return ['STATUS: SoH generator requirements ported; rolled native bridge conditions implemented for all seven modes, including completed dungeons and tokens.',
                'NATIVE: reads saved acquisition flags; preserves the native opening event and does not award items or complete Ganon.',
                'VANILLA: requires Shadow/Spirit medallions, Light Arrows, Bow and a magic blessing in adult Ganon Castle.',
                'DUNGEONS: uses eight saved blue-warp quest completions, independently of shuffled rewards.',
                'REMAINING: in-game validation and full-world integration; Ganon reporting remains pending.']
    if name == 'medallion_locked_trials':
        return ['STATUS: SoH entrance logic and six native trial-door asset bindings implemented.',
                'TESTED: 12 generated seeds, 4608 medal/strength entrance assertions, six static asset configurations and an independent AINB parser.',
                'PRESERVED: selected trial barriers, Light Trial strength rock and enemy locks, rewards and saved receipt flags.',
                'REMAINING: native gameplay verification and full-world integration; these tests do not certify a playable full-world seed.']
    if name.endswith('_hint') or name.endswith('_hints') or name == 'hint_clarity':
        return ['STATUS: SoH hint configuration/generation is ported.',
                'REMAINING: native hint-text replacement. Existing AP chat/hints work separately in the pilots.']
    return ['STATUS: SoH option and associated generator code ported.',
            'COVERAGE: broad logic tests passed; this is not an exhaustive test of every value or combination.',
            'REMAINING: full-world YAML-to-game integration and option-specific gameplay verification.']
