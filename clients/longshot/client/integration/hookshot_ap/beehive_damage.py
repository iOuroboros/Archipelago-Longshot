"""Bind slingbow hive damage to a rolled option without changing rewards.

Only active when beehives are shuffled. Vanilla arrows already have damage rate
one; seeds have zero. Off blocks both kinds to match SoH's conservative access
rule. On admits both. Native collision/destruction and AP checks need gameplay.
"""
import copy
import hashlib
from pathlib import Path
from .access_contract import require

PACK = 'Pack/Actor/Obj_Kokiri_Beehive_A_01.pack.zs'
DAMAGE = 'Life/DamageParameters/Obj_Beehive.game__life__DamageParameters.bgyml'
LIFE = 'Life/LifeParameters/Obj_Beehive.game__life__LifeParameters.bgyml'
SEED, ARROW = 2054188199, 1499870550
PROJECTILES = {'Shootable_DekuSeed': SEED, 'NormalArrow': ARROW}


def patch_damage(raw, enabled):
    from bymlw import loads, dumps
    require(type(enabled) is bool, 'Expected rolled hive boolean')
    original, meta = loads(raw)
    result = copy.deepcopy(original)
    rates = result['ExternalDamageParameters']['DamageRates']
    require(type(rates.get(SEED)) is float and rates[SEED] == 0.0 and
            type(rates.get(ARROW)) is float and rates[ARROW] == 1.0,
            'Hive projectile damage rules already modified')
    for attack in (SEED, ARROW): rates[attack] = float(enabled)
    out = dumps(result, **meta)
    decoded = loads(out)[0]
    require(decoded == result, 'Hive damage roundtrip failed')
    decoded['ExternalDamageParameters']['DamageRates'][SEED] = 0.0
    decoded['ExternalDamageParameters']['DamageRates'][ARROW] = 1.0
    require(decoded == original, 'Unrelated hive damage behavior changed')
    return out


def compile_beehives(romfs, reader, outputs, inputs, plan):
    from reader import parse_sarc
    from bymlw import loads
    from .beehive_sources import SOURCES
    from .native_resources import replace_pack_members
    from .chest_marker import patch_sizes
    for name in ('shuffle_beehives', 'slingbow_break_beehives'):
        value = plan['options'].get(name)
        require(type(value) is int and value in (0,1) and
                type(plan['slot_data'].get(name)) is int and plan['slot_data'][name] == value,
                'Beehive option/server mismatch: ' + name)
    meta = dict(compiled=True, runtime_verified=False, rewards_changed=False,
                check_tracking_implemented=False, files_changed=[], pending=[])
    if not plan['options']['shuffle_beehives']:
        meta.update(active=False, native_unshuffled_behavior_preserved=True)
        return meta
    root = Path(romfs); original = {}; packs = {}
    for rel, digest in SOURCES.items():
        data = reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(data).hexdigest() == digest, 'Unsupported hive source: ' + rel)
        require(rel not in outputs or reader.decompress(outputs[rel]) == data,
                'Unrecognized hive/projectile overlay: ' + rel)
        original[rel] = data; packs[rel] = parse_sarc(data)
    for actor, attack in PROJECTILES.items():
        data = packs['Pack/Actor/'+actor+'.pack.zs']['GameBalance/AttackParam/'+actor+'.game__gamebalance__AttackParam.bgyml']
        rows = loads(data)[0]['AttackParams']
        require(rows and {r['DamageType'] for r in rows} == {attack}, 'Projectile damage identity changed')
    require(loads(packs[PACK][LIFE])[0]['MaxLife'] == 1, 'Native hive life changed')
    enabled = bool(plan['options']['slingbow_break_beehives'])
    patched = patch_damage(packs[PACK][DAMAGE], enabled)
    packed_raw = replace_pack_members(original[PACK], {DAMAGE:patched})
    growth = {DAMAGE:len(patched)-len(packs[PACK][DAMAGE]), PACK.removesuffix('.zs'):len(packed_raw)-len(original[PACK])}
    tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables) == 1, 'Missing hive resource budget table')
    table = tables[0]; rel = table.relative_to(root).as_posix()
    table_original = reader.decompress(table.read_bytes())
    budget = patch_sizes(reader.decompress(outputs.get(rel, table.read_bytes())), growth, {})
    changes = {PACK:packed_raw,rel:budget}
    encoded = {n:reader.zstd.ZstdCompressor(level=10).compress(d) for n,d in changes.items()}
    require(all(reader.decompress(encoded[n]) == d for n,d in changes.items()), 'Hive compression failed')
    outputs.update(encoded); inputs.update(SOURCES)
    inputs[rel] = hashlib.sha256(table_original).hexdigest()
    meta.update(active=True, enabled=enabled, files_changed=sorted(changes), resource_growth=growth,
                pending=['Verify projectile hits and the seven compiled hive receipts in a running game'])
    return meta
