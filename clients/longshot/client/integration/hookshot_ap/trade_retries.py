"""Keep vanilla timed-item retries from bypassing shuffled trade placements."""
from .access_contract import require
from .reward_events import clone_parameters


def suppress_vanilla_reissues(editor, binding, pouch):
    flow = editor.f
    spec = binding['timed_trade']
    for index in spec['reissues']:
        event = flow.event(index)
        require(event['type'] == 'subflow' and
                [event['flowchart'], event['entry']] == binding['subflow'],
                'Trade retry handoff changed')
        params = flow.params(event['params'])
        require(params.get('ActorName', params.get('ReveiveItem')) == binding['vanilla']
                and event['next'] != 0xffff, 'Unexpected trade retry reward or continuation')
        require(editor.redirect(index, event['next']) > 0, 'Unreachable retry handoff')

    # A timer starts on a fork arm. Keep a real, terminating action in that arm
    # so its sibling can still finish the quest dialogue and reach the join.
    wait = pouch.event(83)
    actor = pouch.actors()[wait['actor']]
    require(actor['actions'][wait['action']] == 'EventWait' and
            pouch.params(wait['params'])['Frames']['raw_u32'] == 1, 'Trade wait donor changed')
    actor_id = editor.system_actor(pouch, actor['name'])
    for index in spec['timers']:
        event = flow.event(index)
        require((event['flowchart'], event['entry'], event['next']) ==
                ('SubEvent_GetSwordBigGoron', spec['timer_entry'], 0xffff), 'Trade timer changed')
        idle = editor.add_action(actor_id, editor.member(actor_id, 'EventWait'),
                                 clone_parameters(editor, pouch, wait['params'], {}), 0xffff)
        require(editor.redirect(index, idle) > 0, 'Unreachable trade timer')
