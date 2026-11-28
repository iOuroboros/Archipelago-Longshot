"""Shared rolled-option contract for the AP generator and native profile compiler."""
import hashlib
import json

BUILD = 'e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348'
GAME = 'Longshot (Full Logic Development)'
REVISION = 'native-access-5'
CHOICES = {
    'closed_forest': {0: 'on', 1: 'deku_only', 2: 'off'},
    'door_of_time': {0: 'closed', 1: 'song_only', 2: 'open'},
    'sleeping_waterfall': {0: 'closed', 1: 'open', 2: 'song_once'},
    'kakariko_gate': {0: 'closed', 1: 'open'},
    'jabu_jabu': {0: 'closed', 1: 'open'},
    'ganons_trials': {0: 'skip', 1: 'set_number'},
    'ganons_trials_count': {i: str(i) for i in range(7)},
}
TRIALS = ('Forest Trial', 'Fire Trial', 'Water Trial', 'Shadow Trial', 'Spirit Trial', 'Light Trial')
BRIDGE_CHOICES = {
    'rainbow_bridge': dict(enumerate(('vanilla', 'always_open', 'stones', 'medallions',
                                    'dungeon_rewards', 'dungeons', 'tokens'))),
    **{'rainbow_bridge_' + name + '_required': {i: str(i) for i in range(1, maximum + 1)}
       for name, maximum in (('stones', 3), ('medallions', 6), ('dungeon_rewards', 9),
                             ('dungeons', 8), ('skull_tokens', 100))},
}

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def access_contract(options, required_trials):
    """Consume AP's rolled integer choices, never YAML weight dictionaries."""
    require(isinstance(options, dict), 'Expected generated option values')
    selected = {}
    choices = dict(CHOICES)
    # Older access-only fixtures contain no bridge settings. Never invent rolled
    # values for them. New full-world plans contain the complete group.
    if set(options) & set(BRIDGE_CHOICES):
        choices.update(BRIDGE_CHOICES)
    for name, values in choices.items():
        value = options.get(name)
        require(type(value) is int and value in values, 'Missing or unrolled/invalid option: ' + name)
        selected[name] = dict(value=value, choice=values[value])
    count = options['ganons_trials_count'] if options['ganons_trials'] else 0
    require(isinstance(required_trials, list) and all(isinstance(t, str) and t in TRIALS for t in required_trials)
            and len(set(required_trials)) == len(required_trials) == count,
            'Required trials must match the server-selected count; never reroll trials locally')
    unsupported = []
    return dict(schema=1, build=BUILD, revision=REVISION, scope='access_settings_only',
                native_installable=False, options=selected, required_trials=sorted(required_trials), unsupported=unsupported,
                outside_scope=sorted(set(options) - set(choices)),
                runtime_verified=False)


def validate_plan(plan):
    require(isinstance(plan, dict) and plan.get('schema') == 1 and plan.get('game') == GAME,
            'Choose a generated Longshot full-logic .aplongshotplan')
    require(plan.get('goal') in ('ganon', 'ganon_and_medals') and plan.get('native_installable') is False,
            'Unexpected full-world contract')
    if 'native_victory' in plan or plan.get('goal') == 'ganon_and_medals':
        from .victory_contract import validate as validate_victory
        validate_victory(plan)
    require(isinstance(plan.get('seed'), str) and bool(plan['seed']) and
            type(plan.get('slot')) is int and plan['slot'] > 0 and
            isinstance(plan.get('slot_name'), str) and bool(plan['slot_name']), 'Missing seed/slot identity')
    options = plan.get('options')
    slot = plan.get('slot_data')
    require(isinstance(slot, dict), 'Missing server slot data')
    contract = access_contract(options, slot.get('required_trials'))
    require(slot.get('longshot', {}).get('native_installable') is False, 'Unexpected server contract')
    for name in contract['options']:
        require(type(slot.get(name)) is int and slot[name] == options[name], 'Plan/server setting mismatch: ' + name)
    if 'native_access' in plan:
        require(plan['native_access'] == contract, 'Native access contract changed; regenerate the plan')
    require(not contract['unsupported'], '; '.join(contract['unsupported']))
    return contract


