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
