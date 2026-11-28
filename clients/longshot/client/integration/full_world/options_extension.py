# Appended only to Longshot's copy of Options.py; original SoH is untouched.
from .option_status import REMOVED_OPTIONS as _removed_options, comments as _status_comments
from .option_status import FIXED_OPTIONS as _fixed_options, KEY_RING_OPTIONS as _key_ring_options
from .wallet_policy import WALLETS as _native_wallets


class VictoryGoal(Choice):
    """Ganon: defeat the real final Ganon.

    Ganon and medals: also complete all three Hall of Fallen Foes trials.
    Castle entry, Ganondorf and dream rematches alone never complete the world.
    The extra medals are local completion events, never shuffled rewards.
    """
    display_name = 'Victory Goal'
    option_ganon = 0
    option_ganon_and_medals = 1
    default = 0


class SkipGanonCastleDescent(Toggle):
    """After defeating Ganondorf, go directly to the final arena and skip the timed escape with Zelda.
    Off keeps the normal descent. Both settings require defeating Ganon.
    """
    display_name = "Skip Ganon's Castle Descent"
    default = 0


@dataclass
class SohOptions(SohOptions):
    goal: VictoryGoal
    skip_ganon_castle_descent: SkipGanonCastleDescent


longshot_option_groups.insert(0, OptionGroup('Victory', [VictoryGoal, SkipGanonCastleDescent]))

# Preserve the remake's capacities, as requested. The original SoH world and
# native wallet assets remain unchanged; only Longshot's affordability rules differ.
wallet_capacities = {Items(name):capacity for name,capacity in _native_wallets.items()}
# Keep the original option types for existing YAML and tracker data. The six
# shuffles are no longer published in player templates or preset YAMLs.
for _option in (ShuffleFishingPole, ShuffleOcarinaButtons, ShuffleDekuNutBag,
                ShuffleChildsWallet, ShuffleSwim, ShuffleTycoonWallet):
    _option.visibility = Visibility.none

ShuffleWeirdEgg.visibility = Visibility.none
ShuffleWeirdEgg.default = 0
SkipChildZelda.__doc__ = """Finish Malon's egg, Talon's wake-up, Zelda's audience and Impa's escort on a new save.
Start with the Weird Egg and Zelda's Letter. Impa's check pays its generated reward.
Off keeps the egg with Malon and the letter with Zelda."""

StartingAge.__doc__ = StartingAge.__doc__.replace('in the Temple of Time', 'in the courtyard outside the Temple of Time')

ShuffleScrubs.__doc__ = """Shuffle the remake's Business Scrub purchases.
Off - Keep each scrub's normal appearance, dialogue, stock, price and repeat-purchase behavior. Scrubs give no Archipelago checks.
One-Time Only - Shuffle the three one-time scrub offers.
All - Shuffle all 15 main-world scrub seller positions."""

# Compatibility fields remain private for inherited code paths, but cannot enable
# removed mechanics. Public templates expose neither these fields nor the bridge choice.
for _name in _removed_options:
    _cls = SohOptions.type_hints[_name]
    _cls.visibility = Visibility.none
    if _name in _fixed_options:
        _cls.default = _fixed_options[_name]
    elif issubclass(_cls, (Toggle, Choice)):
        _cls.default = 0


# Keep the legacy options readable for existing player files. Remove their
# group as well, since Archipelago emits a heading even for an empty group.
_starting_items_group, = [group for group in longshot_option_groups if group.name == 'Starting Items']
for _option in _starting_items_group.options:
    _option.visibility = Visibility.none
longshot_option_groups.remove(_starting_items_group)


def _longshot_individual_keys(self):
    # Upstream converts start-with small keys to rings. Longshot precollects the
    # individual keys instead, keeping ordinary door/key-count logic intact.
    for name in _key_ring_options:
        getattr(self, name).value = 0


SohOptions.adjust_key_rings = _longshot_individual_keys
SmallKeyShuffle.__doc__ = ('Start With - Start with the individual small keys for each dungeon.\n\n'
                          + (SmallKeyShuffle.__doc__ or ''))

RainbowBridge.options = {k: v for k, v in RainbowBridge.options.items() if v != RainbowBridge.option_greg}
RainbowBridge.name_lookup = {k: v for k, v in RainbowBridge.name_lookup.items() if k != RainbowBridge.option_greg}
RainbowBridge.default = RainbowBridge.option_vanilla

# Longshot's existing persistent waterfall patch. The inherited entrance rule
# treats only option_open as free access; song_once retains the Lullaby rule.
SleepingWaterfall.option_song_once = 2
SleepingWaterfall.options = {**SleepingWaterfall.options, 'song_once': 2}
SleepingWaterfall.name_lookup = {**SleepingWaterfall.name_lookup, 2: 'song_once'}
SleepingWaterfall.__doc__ += '\nSong once - Play Zelda\'s Lullaby once; the native waterfall then stays open for both ages.\n'

for _prefix in ('RainbowBridge', 'GanonsCastleBossKey'):
    for _suffix, _maximum in (('StonesRequired', 3), ('MedallionsRequired', 6),
                              ('DungeonRewardsRequired', 9), ('DungeonsRequired', 8)):
        globals()[_prefix + _suffix].range_end = _maximum

GossipStoneHints.__doc__ = """Choose how Link reads randomized item hints from Gossip Stones.
    None - Keep the original stone dialogue.
    Need Nothing - Talk to a stone with either age and no item requirement.
    Need Truth - Wear the Mask of Truth.
    Need Stone - Carry the Stone of Agony."""
for _name, _cls in SohOptions.type_hints.items():
    if _name in _removed_options or _cls.__module__ != __name__:
        continue
    _description = '\n'.join(line for line in (_cls.__doc__ or '').splitlines()
                             if not any(term in line.lower() for term in ('greg', 'triforce', 'key ring', 'keyring')))
    if _name == 'skip_scarecrows_song':
        _description = '\n'.join(line for line in _description.splitlines() if 'Shuffle Ocarina Buttons' not in line)
    if _name in ('shop_affordable_prices', 'scrub_affordable_prices', 'merchant_affordable_prices'):
        _description = '\n'.join('    Affordable prices per native tier: starter=1, adult=201, giant=501'
                                 if 'Affordable prices per tier:' in line else line for line in _description.splitlines())
    _cls.__doc__ = '\n'.join(_status_comments(_name)) + '\n\n' + _description.strip()
