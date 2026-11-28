"""Compose implemented full-world asset stages without enabling an incomplete world.

This is a build-time entry point, not a game launcher. Full-world reward adapters,
save binding and victory reporting must pass their capability gate before any
result can be installed. Existing pilot/profile directories are never mutated.
"""
from .world_settings import compile_outputs as compile_access, compiler
from .item_rules import compile_item_rules
from .shop_purchases import compile_shops


def validate_plan_policy(plan):
    from full_world.option_status import FIXED_OPTIONS
    from .access_contract import require
    for section in ('options', 'slot_data'):
        for name, expected in FIXED_OPTIONS.items():
            value = plan.get(section, {}).get(name)
            require(type(value) in (int, bool) and value == expected,
                    'Removed option or outdated full-world plan; regenerate: ' + name)


def compile_outputs(romfs,plan,profile=None):
    validate_plan_policy(plan)
    outputs,metadata=compile_access(romfs,plan,profile)
    reader=compiler().Reader(romfs)
    from .bomb_use import compile_bomb_use
    metadata['bomb_use'] = compile_bomb_use(romfs, reader, outputs, metadata['inputs'])
    metadata['item_rules']=compile_item_rules(romfs,reader,outputs,metadata['inputs'])
    from .wallet_refills import compile_refills
    metadata['wallet_refills']=(compile_refills(romfs,reader,outputs,metadata['inputs'],plan)
        if 'full_wallets' in plan['options'] else dict(compiled=False,pending=['Missing full-wallet option'],runtime_verified=False))
    from .starting_inventory import compile_starting
    metadata['starting']=(compile_starting(romfs,reader,outputs,metadata['inputs'],plan)
        if 'native_starting' in plan else dict(compiled=False,pending=['Regenerate plan for final starting inventory'],runtime_verified=False))
    from .fountain_access import compile_fountain
    metadata['fountain']=(compile_fountain(romfs,reader,outputs,metadata['inputs'],plan)
        if 'zoras_fountain' in plan['options'] else dict(compiled=False,pending=['Missing fountain option'],runtime_verified=False))
    from .fortress_access import compile_fortress
    metadata['fortress']=(compile_fortress(romfs,reader,outputs,metadata['inputs'],plan)
        if 'fortress_carpenters' in plan['options'] else dict(compiled=False,pending=['Missing fortress option'],runtime_verified=False))
    from .additional_features import compile_features
    metadata.update(compile_features(romfs,reader,outputs,metadata['inputs'],plan))
    from .trial_doors import compile_trial_doors
    metadata['trial_doors']=(compile_trial_doors(romfs,reader,outputs,metadata['inputs'],plan)
        if 'medallion_locked_trials' in plan['options'] else dict(compiled=False,pending=['Missing medallion trial option'],runtime_verified=False))
    # Paid stock can reference the saved ice-trap counter during shop validation.
    if any(row['ap_check'] and row['item'] == 'Ice Trap' and row['recipient'] == plan['slot']
           for row in plan.get('shops', [])):
        from .ice_traps import compile_traps
        metadata['ice_traps'] = compile_traps(romfs, reader, outputs, metadata['inputs'], plan)
    metadata['shops']=compile_shops(romfs,reader,outputs,metadata['inputs'],plan)
    from .victory_marker import compile_victory
    metadata['victory']=compile_victory(romfs,reader,outputs,metadata['inputs'],plan['goal'])
    from .castle_descent import compile_descent
    metadata["castle_descent"] = compile_descent(romfs, reader, outputs, metadata["inputs"], plan)
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    from .area_intros import compile_intros
    metadata['area_intros'] = compile_intros(romfs,reader,outputs,metadata['inputs'])
    metadata.update(scope='full_world_asset_stages',native_installable=False,runtime_verified=False,
        files={k:compiler().sha(v) for k,v in outputs.items()},
        note='Asset stages include access, independent magic, wallet refill policy, supported startup inventory, fountain access (fully closed experimental), fortress rescue modes, Light Arrow sun switches, beehive projectile rules, medallion trial doors, ordinary stock, guarded paid AP shop graphs and final-boss receipt. Check each stage for pending capabilities. Full-world runtime delivery, native purchase verification and victory reporting remain incomplete.')
    return outputs,metadata
