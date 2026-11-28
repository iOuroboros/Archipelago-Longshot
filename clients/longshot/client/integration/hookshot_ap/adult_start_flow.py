"""Build a new-game Temple arrival from the player's native event actions.

No movie, equipment grant, reward, or existing-save entry is used. Constant
parameter cloning retains all three vector components and relocates strings.
"""
import struct
from .access_contract import require


def clone_params(editor, source, pointer, warp=None):
    """Copy a constant parameter container across flows, including its DIC."""
    d = source.d
    require(pointer and d[pointer] == 1, 'Expected event parameter container')
    count = struct.unpack_from('<H', d, pointer+2)[0]
    dic = struct.unpack_from('<Q', d, pointer+8)[0]
    require(d[dic:dic+4] == b'DIC ', 'Missing event parameter dictionary')
    dictionary = bytearray(d[dic:dic+8+16*(count+1)])
    keys = []
    for i in range(count+1):
        offset = 8+16*i+8
        p = struct.unpack_from('<Q', dictionary, offset)[0]
        if p:
            struct.pack_into('<Q', dictionary, offset, editor.string(source.s(p)))
            keys.append(offset)
    dic_out = editor._put(dictionary, keys)
    values = []
    for i in range(count):
        p = struct.unpack_from('<Q', d, pointer+16+8*i)[0]
        kind, n = d[p], struct.unpack_from('<H', d, p+2)[0]
        require(kind in (2, 3, 4, 5, 9) and n == (3 if kind == 9 else 1),
                'Adult arrival parameters must be scalar constants or one vector')
        raw = bytearray(d[p:p+(28 if kind == 9 else 24)])
        if warp is not None:
            key = source.s(struct.unpack_from('<Q', d, dic+8+16*(i+1)+8)[0])
            if key == 'Position':
                require(kind == 9, 'Player warp position type changed')
                struct.pack_into('<3f', raw, 16, *warp[0])
            elif key == 'YAngle':
                require(kind == 4, 'Player warp angle type changed')
                struct.pack_into('<f', raw, 16, warp[1])
        if kind == 5:
            s = source.s(struct.unpack_from('<Q', raw, 16)[0])
            struct.pack_into('<Q', raw, 16, editor.string(s))
        values.append(editor._put(raw, [16] if kind == 5 else []))
    head = bytearray(d[pointer:pointer+16])
    struct.pack_into('<Q', head, 8, dic_out)
    return editor._put(head+b''.join(struct.pack('<Q', v) for v in values),
                       [8]+[16+8*i for i in range(count)])


def append_action(editor, source, index, actor, action, warp=None):
    event = source.event(index)
    require(event['type'] == 'action', 'Adult arrival donor is not an action')
    native = source.actors()[event['actor']]
    require(native['name'] == actor and native['actions'][event['action']] == action,
            'Adult arrival action changed')
    target = editor.actor_index(actor)
    require(editor.f.actors()[target]['sub'] == native['sub'], 'Arrival actor instance changed')
    return editor.add_action(target, editor.action_index(target, action, add=True),
                             clone_params(editor, source, event['params'], warp))


def patch_opening(data, temple, exterior, coords, yaw, open_door, all_sage, door):
    from evfl import Flow
    from evfledit import FlowEditor
    f = Flow(data)
    require(f.name == 'OpeningEvent' and f.n_events == 29, 'Opening flow changed')
    ed = FlowEditor(data)
    # The original new-game participation, time, fade-out and initial child
    # quest setup remain useful. Forest-specific warps/cameras are bypassed.
    require(f.event(11)['next'] == 27 and f.event(2)['next'] == 3 and
            f.event(4)['next'] == 65535, 'Opening initialization changed')
    chain = []
    for src, index, actor, action in (
        (temple, 175, 'Player_Event', 'EventPlayerWarpToTargetPosAndRot'),
        (exterior, 12, 'Npc_Navi', 'EventWarpToTargetPosAndRot'),
        (door, 41, 'ChallengeSystemActor', 'EventExecuteProgressChallengeStep'),
        (all_sage, 15, 'ChallengeSystemActor', 'EventExecuteProgressChallengeStep'),
        (all_sage, 8, 'ChallengeSystemActor', 'EventExecuteProgressChallengeStep'),
        (all_sage, 9, 'ChallengeSystemActor', 'EventExecuteProgressChallengeStep'),
        (temple, 116, 'UISystemActor', 'EventEventFadeIn'),
        (temple, 154, 'EventCamera', 'EventTriggerSendReserveCameraResetMessageToPlayerCamera'),
        (temple, 170, 'SoundSystemActor', 'EventTriggerStartInGameBgm'),
    ):
        if src is door and not open_door:
            continue  # Advancing DoorOfTime to Complete would unlock a restricted door.
        warp = (coords, yaw) if actor == 'Player_Event' else None
        chain.append(append_action(ed, Flow(src), index, actor, action, warp))
    for before, after in zip(chain, chain[1:]+[2]):
        ed.set_next(before, after)
    ed.set_next(11, chain[0])
    ed.set_next(2, 4)  # Native Navi greeting state, then native autosave.
    ed.patches[f.entry_points()['Opening_LoadingKokiriForest'][1]] = 14
    result = bytearray(ed.build())
    # FlowEditor appends per-actor action tables. The flowchart also stores the
    # total number of actions, which must include our new player/camera actions.
    struct.pack_into('<H', result, f.fc+0x12,
                     sum(len(a['actions']) for a in Flow(result).actors()))
    result = bytes(result)
    changed = Flow(result)
    require(changed.n_events == f.n_events+len(chain) and
            changed.entry_points()['Opening_Introduction'][0] == 5,
            'Adult arrival entry verification failed')
    return result
