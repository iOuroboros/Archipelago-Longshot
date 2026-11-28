"""Teach the three solar-switch actors to accept a player Light Arrow hit."""
import hashlib
import struct
from pathlib import Path

from .access_contract import require
from .ainb_gate import append_string
from .chest_marker import patch_sizes
from .fountain_ice_ai import _append_node
from .native_resources import replace_pack_members

SWITCHES = {
    'Obj_SolarSwitch_A_01': 'c5886d4b546b9845404b12659389a431d893004cce569195d536683cbfa1cf3e',
    'Obj_SolarSwitch_A_02': '52ca39603aa7f152350f30857fb7cc7eb76f5beb4b0232282de52227a7d3bce9',
    'Obj_SolarSwitch_A_03': '1b0beb3337836b7b351647a94964a82f827767fe12cb3c370e8350b592f6e420',
}
DEFAULT_SENSOR = 'Component/SensorHitParam/Default.game__component__SensorHitParam.bgyml'
SENSOR = DEFAULT_SENSOR.replace('/Default.', '/LongshotAPSolarArrow.')
EYE_GRAPH = 'AI/Obj_EyeSwitch_A_02.root.ainb'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def switch_graph(original, eye, wall, filename):
    """Run the usual illumination sampler on misses and skipped switches.

    On a filtered hit set the actor's own IsHit and IsMaxHit. Its existing Update
    then publishes its outputs to the room, including Wallmaster decoy behavior.
    """
    from ainb import Ainb
    from ainbedit import Layout, u32
    sample, illumination, maximum, skip, branch = (
        (35, 34, 4, 26, 32) if wall else (45, 44, 2, 37, 42))
    require(Ainb(eye).node(54)['name'] == 'QuerySensorHitIsHitTgExtention', 'Eye switch hit query changed')
    data, hit = _append_node(original, eye, 54)
    layout = Layout(data)
    base, count = struct.unpack_from('<II', data, layout.body(hit) + 8)
    fields = {layout.string(u32(data, layout.imm_tables[1] + j*12)):layout.imm_tables[1] + j*12
              for j in range(base, base+count)}
    data = bytearray(data)
    struct.pack_into('<I', data, fields['IsCheckPlayerAttackOnly'] + 8, 1)
    data, light = _append_node(bytes(data), original, illumination, constants={'Bool':True})
    # Use the native fully charged setter before the room reads the result. This latch exists on the individual switch, not in the save.
    data, complete = _append_node(data, original, maximum, constants={'Bool':True})
    # These native parallel nodes run both independent setters in one update.
    data, both = _append_node(data, original, branch, children=((light,''),(complete,'')))
    selector = 35 if wall else 45
    data, allowed = _append_node(data, original, selector, wires={'Input':(skip,0)},
                                 children=((sample,'True'),(both,'False')), selector=True)
    data, choose = _append_node(data, original, selector, wires={'Input':(hit,0)},
                                children=((allowed,'True'),(sample,'False')), selector=True)
    layout = Layout(data)
    at = u32(data, layout.body(branch) + 0xa4)
    require(u32(data, at) == sample, 'Solar switch illumination sampler changed')
    data, name = append_string(data, filename + ".root")
    result = bytearray(data)
    struct.pack_into('<I', result, at, choose)
    struct.pack_into('<I', result, 8, name)
    return bytes(result)


def compile_sunlight(romfs, reader, outputs, inputs, plan):
    from reader import parse_sarc
    from bymlw import loads, dumps, U32

    value = plan['options'].get('sunlight_arrows')
    server = plan['slot_data'].get('sunlight_arrows')
    require(type(value) is int and value in (0,1) and type(server) is int and server == value,
            'Sunlight Arrows option/server mismatch')
    if not value:
        return dict(enabled=False, compiled=True, runtime_verified=False, files_changed=[])
    root = Path(romfs)
    sources = {}
    def read(rel):
        raw = reader.decompress((root/rel).read_bytes())
        sources[rel] = sha(raw)
        return raw

    def member(pack, path, digest):
        raw = parse_sarc(read(pack))[path]
        require(sha(raw) == digest, 'Sunlight Arrows donor changed: '+path)
        return raw

    eye = member('Pack/Actor/Obj_EyeSwitch_A_02.pack.zs', EYE_GRAPH,
                 '828aa92ba43ca9d108918e13e599e68aee8b806986317470f5e2378d631c31b7')
    sensor_raw = member('Pack/ResidentCommon.pack.zs', DEFAULT_SENSOR,
                        'f460a10bd5b619859a82e858f4d9d82f6dc37bc2636573bf37e6c83b7ffee07a')
    arrow = member('Pack/Actor/NormalArrow.pack.zs', 'GameBalance/AttackParam/NormalArrow.game__gamebalance__AttackParam.bgyml',
                   'ff95273e7baf837ee5009e277c725b547ad97020560c8b8c30c2d7b0888e5e75')
    attacks = loads(arrow)[0]['AttackParams']
    only_light = [a for a in attacks if 3346875365 in a['DamageElements']]
    require(len(only_light)==1 and only_light[0]['AttackType']==2253000957, 'Light Arrow identity changed')
    sensor, fmt = loads(sensor_raw)
    require(sensor['DamageWhiteList']==[] and sensor['DamageBlackList']==[], 'Default projectile filter changed')
    sensor['DamageWhiteList'] = [dict(AttackIdentifier=[], AttackIdentifierHash=[], ExternalDamageAttributes=[],
                                      ExternalDamageElements=[U32(3346875365)], ExternalDamageTypes=[])]
    filtered = dumps(sensor, **fmt)
    changed, growth, added = {}, {}, {}
    ancestors = {}
    for actor, digest in SWITCHES.items():
        rel = 'Pack/Actor/'+actor+'.pack.zs'
        raw = read(rel)
        require(sha(raw)==digest, 'Solar switch actor changed: '+actor)
        files = parse_sarc(raw)
        wall = not actor.endswith('_01')
        base = 'Obj_SolarSwitch_A_02' if wall else 'Obj_SolarSwitch_A_01'
        name = 'LongshotAPSolarWall' if wall else 'LongshotAPSolarFloor'
        info = 'AI/AIInfo/'+name+'.engine__actor__AIInfo.bgyml'
        graph = 'AI/'+name+'.root.ainb'
        model = 'Actor/'+actor+'.engine__actor__ActorParam.bgyml'
        desc, meta = loads(files[model])
        desc['Components'].update(AIInfoRef='?'+info, SensorHitRef='?'+SENSOR)
        ai, ai_fmt = loads(files['AI/AIInfo/'+base+'.engine__actor__AIInfo.bgyml'])
        require(ai['RootAIRef']=='Work/AI/Root/'+base+'.root.ain','Unexpected switch root')
        ai['RootAIRef'] = 'Work/AI/Root/'+name+'.root.ain'
        extras = {SENSOR:filtered, info:dumps(ai, **ai_fmt),
                  graph:switch_graph(files['AI/'+base+'.root.ainb'], eye, wall, name)}
        # A02/A03 may load their embedded A01/A02 actor descriptions first.
        # Every copy of a public actor description must resolve identically.
        replacements = {model:dumps(desc, **meta)}
        for path, (body, deps) in ancestors.items():
            require(path in files,'Solar switch ancestor missing')
            replacements[path] = body
            extras.update(deps)
        ancestors[model] = (replacements[model], dict(extras))
        result = replace_pack_members(raw, replacements, extras)
        for path, body in replacements.items():
            growth[path] = len(body)-len(files[path])
        for path, body in extras.items():
            added[path] = len(body)
        growth[rel.removesuffix('.zs')] = len(result)-len(raw)
        changed[rel] = result
    tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables)==1, 'Missing resource size table')
    table = tables[0].relative_to(root).as_posix()
    base_table = read(table)
    current = reader.decompress(outputs[table]) if table in outputs else base_table
    changed[table] = patch_sizes(current, growth, added)
    encoded = {k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in changed.items()}
    outputs.update(encoded)
    inputs.update(sources)
    return dict(compiled=True, enabled=True, runtime_verified=False, files_changed=sorted(encoded))
