"""Give player bombs their own carry requirement, independent of strength progression."""
import binascii
import hashlib
from pathlib import Path
import struct

from .access_contract import require
from .chest_marker import patch_sizes
from .native_resources import replace_pack_members

PACK = 'Pack/Actor/Item_Bomb.pack.zs'
SHA = 'e2f14e2ec1be69ec7584f8edb97f7c8ebd4e6ee849d04602d77d7621af791dd1'
ACTOR = 'Actor/Item_Bomb.engine__actor__ActorParam.bgyml'
SHARED = 'Component/LiftableParam/Item_Bomb.game__component__LiftableParam.bgyml'
PRIVATE = SHARED.replace('/Item_Bomb.', '/LongshotAP_PlayerBomb.')
TABLE = 'System/Resource/ResourceSizeTable.Product.111.Nin_Ounce_NVN2.rsizetable.zs'


def bomb_pack(stock):
    from bymlw import loads, dumps
    from hashes import murmur3
    from reader import parse_sarc
    require(hashlib.sha256(stock).hexdigest() == SHA, 'Unsupported player bomb pack')
    files = parse_sarc(stock)
    actor, fmt = loads(files[ACTOR])
    param, param_fmt = loads(files[SHARED])
    require(actor['Components']['LiftableRef'] == '?' + SHARED and
            param['LiftGrade'] == murmur3(b'Low'), 'Unexpected player bomb carry configuration')
    actor['Components']['LiftableRef'] = '?' + PRIVATE
    param['LiftGrade'] = type(param['LiftGrade'])(murmur3(b'None'))
    actor_bytes = dumps(actor, **fmt)
    result = replace_pack_members(stock, {ACTOR:actor_bytes}, {PRIVATE:dumps(param, **param_fmt)})
    return result, len(actor_bytes) - len(files[ACTOR])


def sizes(raw):
    require(raw[:6] == b'RESTBL', 'Unsupported resource size table')
    count = struct.unpack_from('<I', raw, 14)[0]
    return dict(struct.iter_unpack('<II', raw[22:22+8*count]))


def compile_bomb_use(romfs, reader, outputs, inputs):
    root = Path(romfs)
    stock = reader.decompress((root/PACK).read_bytes())
    fixed, actor_growth = bomb_pack(stock)
    current = reader.decompress(outputs[PACK]) if PACK in outputs else stock
    require(current in (stock, fixed), 'Conflicting custom player bomb pack')
    base_table = reader.decompress((root/TABLE).read_bytes())
    table = reader.decompress(outputs[TABLE]) if TABLE in outputs else base_table
    base, active = sizes(base_table), sizes(table)
    crc = lambda name: binascii.crc32(name.encode())
    growth = {PACK[:-3]:len(fixed)-len(stock), ACTOR:actor_growth}
    require(crc(PRIVATE) not in base, 'Private player bomb resource name already used')
    allocation = active[crc(SHARED)]
    if crc(PRIVATE) in active:
        require(active[crc(PRIVATE)] == allocation+4096 and
                all(active[crc(k)] >= base[crc(k)]+max(0,v) for k,v in growth.items()),
                'Conflicting player bomb resource budget')
    else:
        table = patch_sizes(table, growth, {PRIVATE:allocation})
        outputs[TABLE] = reader.zstd.ZstdCompressor(level=10).compress(table)
    if current != fixed:
        outputs[PACK] = reader.zstd.ZstdCompressor(level=10).compress(fixed)
    inputs[PACK] = SHA
    return {'player_bomb_lift_grade':'None','native_gameplay_verified':False}
