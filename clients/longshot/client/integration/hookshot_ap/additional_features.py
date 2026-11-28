"""Compose the two public Additional Features into settings and reward profiles."""
import binascii
import struct
from pathlib import Path

from .access_contract import require
from .beehive_damage import compile_beehives, PACK as HIVE_PACK
from .sunlight_arrows import compile_sunlight, SWITCHES


def budget_entries(raw):
    require(raw.startswith(b'RESTBL'), 'Invalid resource size table')
    width, count, names = struct.unpack_from('<III', raw, 10)
    end = 22 + 8*count
    require(len(raw) == end + names*(width+4), 'Truncated resource size table')
    pairs = dict(struct.iter_unpack('<II', raw[22:end]))
    require(len(pairs) == count, 'Duplicate resource budget entry')
    reserved = {binascii.crc32(raw[i:i+width].split(b'\0',1)[0]) for i in range(end,len(raw),width+4)}
    return pairs, raw[end:], reserved


def compile_features(root, reader, outputs, inputs, plan):
    # Compute this seed's feature delta on pristine packs. This makes a second
    # pass over a settings profile idempotent, even after unrelated table edits.
    desired, provenance, report = {}, {}, {}
    opts = plan.get('options', {})
    root = Path(root)
    solar = {'Pack/Actor/'+name+'.pack.zs' for name in SWITCHES}
    managed = set()
    if 'sunlight_arrows' in opts:
        report['sunlight_arrows'] = compile_sunlight(root, reader, desired, provenance, plan)
        managed.update(solar)
    if 'slingbow_break_beehives' in opts or 'shuffle_beehives' in opts:
        report['beehives'] = compile_beehives(root, reader, desired, provenance, plan)
        managed.add(HIVE_PACK)
    if not report:
        return report
    present = set()
    for rel in managed & outputs.keys():
        actual = reader.decompress(outputs[rel])
        if rel in desired and actual == reader.decompress(desired[rel]):
            present.add(rel)
        else:
            require(actual == reader.decompress((root/rel).read_bytes()),
                    'Additional Features conflict with existing profile: '+rel)
    # Both features depend on the unchanged projectile identities. Reject an
    # unrelated override of a donor instead of validating only base-game bytes.
    for rel in (provenance.keys() & outputs.keys()) - managed:
        if not rel.endswith('.rsizetable.zs'):
            require(reader.decompress(outputs[rel]) == reader.decompress((root/rel).read_bytes()),
                    'Additional Features donor conflict: '+rel)
    changes = {k:v for k,v in desired.items() if k in managed and k not in present}
    for rel in desired.keys() - managed:
        require(rel.endswith('.rsizetable.zs'), 'Unexpected feature resource '+rel)
        vanilla = reader.decompress((root/rel).read_bytes())
        old, _, _ = budget_entries(vanilla)
        raw = reader.decompress(outputs[rel]) if rel in outputs else vanilla
        current, tail, reserved = budget_entries(raw)
        target, _, _ = budget_entries(reader.decompress(desired[rel]))
        for key, size in target.items():
            if old.get(key) == size:
                continue
            if key not in old:
                require(key not in reserved and (key not in current or (solar <= present and current[key] >= size)),
                        'Private solar resource budget collision')
            else:
                require(key in current, 'Existing feature resource budget missing')
            current[key] = max(current.get(key,0), size)
        header = bytearray(raw[:22])
        struct.pack_into('<I', header, 14, len(current))
        merged = bytes(header) + b''.join(struct.pack('<II',*pair) for pair in sorted(current.items())) + tail
        if merged != raw:
            changes[rel] = reader.zstd.ZstdCompressor(level=10).compress(merged)
    outputs.update(changes)
    inputs.update(provenance)
    return report
