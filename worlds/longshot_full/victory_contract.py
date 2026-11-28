"""Versioned victory requirements shared by generation and native monitoring.

These are completion events, not shuffled items or sendable AP locations.
Bridge settings and castle trials do not change the final victory requirement.
"""
from .access_contract import BUILD, digest, require

GOALS = {0: 'ganon', 1: 'ganon_and_medals'}
GANON_FLAG = 'LongshotAP_GanonDefeated_v1'
# Native result flow: mode 1 ends after three bosses; mode 2 after five;
# mode 0 after ten (including Ganondorf and Ganon). All three are required.
MEDAL_FLAGS = {
    'spiritual_stone': 'Npc_Dream_BossRush_Cleared_01',
    'five_sages': 'Npc_Dream_BossRush_Cleared_02',
    'hero_of_time': 'Npc_Dream_BossRush_Cleared',
}
MEDAL_EVENTS = {
    'spiritual_stone': 'Trial of the Spiritual Stone Master Medal',
    'five_sages': 'Trial of the Five Sages Master Medal',
    'hero_of_time': 'Trial of the Hero of Time Master Medal',
}


def contract(goal):
    require(type(goal) is str and goal in GOALS.values(), 'Unknown victory goal')
    return dict(schema=1, build=BUILD, goal=goal, ganon_required=True,
                ganon_flag=GANON_FLAG,
                medal_flags=dict(MEDAL_FLAGS) if goal == 'ganon_and_medals' else {},
                status=30)


def validate(plan):
    expected = contract(plan.get('goal'))
    require(plan.get('native_victory') == expected, 'Victory contract changed; regenerate the seed')
    value = plan.get('options', {}).get('goal')
    require(type(value) is int and GOALS.get(value) == expected['goal'], 'Rolled victory option differs')
    slot = plan.get('slot_data', {})
    require(type(slot.get('goal')) is int and slot['goal'] == value, 'Server victory option differs')
    info = slot.get('longshot', {})
    require(info.get('goal') == expected['goal'] and info.get('victory_sha256') == digest(expected),
            'Server victory contract differs')
    return expected


def observed(spec, values):
    """Strict native bool decode: unknown/missing/error fields never mean victory."""
    require(spec == contract(spec.get('goal')), 'Unsupported victory monitor contract')
    names = [spec['ganon_flag'], *spec['medal_flags'].values()]
    require(isinstance(values, list) and len(values) == len(names) and
            all(type(v) is int and v in (0, 1) for v in values), 'Victory flags unavailable')
    return dict(ganon=values[0] == 1,
                medals={name: value == 1 for name, value in zip(spec['medal_flags'], values[1:])})
