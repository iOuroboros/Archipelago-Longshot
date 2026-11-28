"""Use the native loose rupee's falling body on tree drops."""
import hashlib
import struct
from .access_contract import require
from .native_resources import replace_pack_members

DONOR = 'Pack/Actor/Obj_Rupee_Blue.pack.zs'
DONOR_HASH = '4721405d8374cb40f8dfd5347c97ad0c5dcfbd4be810ecbb0cc20a9c3ead53b8'
PHYSICS = 'Component/Physics/Rupee.engine__component__PhysicsParam.bgyml'
TOKEN = 'Component/Physics/Obj_Token_Gold.engine__component__PhysicsParam.bgyml'
MOTION = 'GameParameter/GamePhysicsControllerParam/Obj_Item_ForceIgnoreEnableMotionBlocker.game__physics__GamePhysicsControllerParam.bgyml'


def falling_pack(raw, donor, name):
    from ainbedit import Layout, summary, u32
    from reader import parse_sarc
    from bymlw import loads, dumps
    require(hashlib.sha256(donor).hexdigest() == DONOR_HASH, 'Unexpected falling rupee donor')
    sources = parse_sarc(donor)
    files = parse_sarc(raw)
    actor_key = f'Actor/{name}.engine__actor__ActorParam.bgyml'
    params_key = f'GameParameter/GameParameterTable/{name}.engine__actor__GameParameterTable.bgyml'
    ai = f'AI/{name}.root.ainb'
    actor, actor_fmt = loads(files[actor_key])
    params, params_fmt = loads(files[params_key])
    components = actor['Components']
    require(components['GameParameterTableRef'] == '?' + params_key, 'Unexpected pickup parameter table')
    require(components['PhysicsRef'] in ('?' + PHYSICS, '?' + TOKEN), 'Unrecognized pickup body')
    # These original donor members already have native resource budget entries.
    members = {key: value for key, value in sources.items()
               if key.startswith('Phive/') or key in (PHYSICS, MOTION)}
    for key in members.keys() & files.keys():
        require(members[key] == files[key], 'Conflicting physics dependency: ' + key)
    additions = {key: value for key, value in members.items() if key not in files}
    graph = files[ai]
    nodes = summary(graph)
    require(nodes[3][0]=='ExecuteKeepStandingPosture' and nodes[10][4]==[(3,''),(11,'')]
            and nodes[11][0]=='ExecuteGenericDummyAction', 'Unknown private token AI')
    if components['PhysicsRef'] == '?' + PHYSICS:
        require(not additions and params['Components'].get('GamePhysicsControllerParam') == '?' + MOTION
                and nodes[0][4]==[(2,''),(11,'')], 'Incomplete falling body')
        return raw
    require(nodes[0][4]==[(2,''),(10,'')], 'Unexpected pickup root')
    # Keep the collection branch alive. Replace the parallel token posture
    # branch with its existing idle action so physics owns the body in flight.
    branch = u32(graph, Layout(graph).body(0) + 0xa8)
    require(u32(graph, branch)==10, 'Token posture branch offset changed')
    changed = bytearray(graph)
    struct.pack_into('<I', changed, branch, 11)
    after = summary(bytes(changed))
    require(after[0][4]==[(2,''),(11,'')] and after[1:]==nodes[1:], 'Collection AI changed')
    components['PhysicsRef'] = '?' + PHYSICS
    params['Components']['GamePhysicsControllerParam'] = '?' + MOTION
    return replace_pack_members(raw, {actor_key: dumps(actor, **actor_fmt),
                                      params_key: dumps(params, **params_fmt), ai: bytes(changed)}, additions)
