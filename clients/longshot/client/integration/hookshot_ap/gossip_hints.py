"""Read each Gossip Stone's assigned placement through its native Talk event."""
import binascii
import hashlib
import re
import struct
import textwrap
from pathlib import Path

from .access_contract import require
from .chest_marker import patch_sizes
from .native_resources import replace_pack_members
from .presentation import display_text, owner

STOCK = '4099dc5ea7f0ca09013a3487d3e3285c604c9ce6d9708ff1a62eed93cd37579c'
MEMBER = 'EventFlowMsg/GossipStone.msbt'
INSTANCE = re.compile(r'GOSSIP_[A-Z_]+_\d\d')


def assignments(plan, labels):
    """One reproducible placement per rumor. Prefer distinct progression items."""
    eligible = [r for r in plan['placements'] if not r.get('locked') and r['location'] != "Link's Pocket"]
    if not eligible:
        return {}
    seed = f"{plan['seed']}/{plan['slot']}/{plan['native_rewards']['placements_sha256']}"
    def order(row):
        flags = row.get('item_flags') or 0
        priority = 0 if flags & 1 else 1 if flags & 2 else 2
        digest = hashlib.sha256(f"{seed}/{row['id']}".encode()).digest()
        return priority, digest
    ordered = sorted(eligible, key=order)
    used, first, repeats = set(), [], []
    for row in ordered:
        key = row['recipient'], row['item']
        (repeats if key in used else first).append(row)
        used.add(key)
    rows = first + repeats
    return {label:rows[i % len(rows)] for i,label in enumerate(sorted(labels))}


def hint_text(row, plan):
    item = display_text(row['item'])
    recipient = '' if row['recipient'] == plan['slot'] else ' for ' + owner(row, plan)
    return textwrap.fill(f"{item}{recipient} can be found at {display_text(row['location'])}.",
                         width=54, break_on_hyphens=False).encode('utf-8')


def talk_flow(raw, mode):
    from evfledit import FlowEditor
    require(hashlib.sha256(raw).hexdigest() == STOCK, 'Unsupported Gossip Stone dialogue')
    ed = FlowEditor(raw)
    f = ed.f
    # Native Talk initializes the stone camera (3), then looks up the actor's
    # exact instance label (18). Remove the generic rumor after the hint.
    ed.set_next(3, 18)
    ed.set_next(18, 37 if mode == 2 else 65535)
    if mode == 1:
        entry = 3
    elif mode == 2:
        # Keep both stock checks: mask owned (100) and equipped (16).
        return ed.build()
    else:
        require(mode == 3, 'Unknown Gossip Stone mode')
        pouch = f.event(100)
        entry = ed.add_switch(pouch['actor'], pouch['query'],
                              ed.params_like(100, {'Actor':'Item_AgonyStone'}), [(0,3),(1,70)])
    require(ed.redirect(100, entry) == 1, 'Unexpected Gossip Stone Talk entry')
    return ed.build()


def replace_rumors(raw, hints, plan):
    from vendor_msbt import read, write
    labels, messages, buckets, header = read(raw)
    require({k for k in labels if INSTANCE.fullmatch(k)} == set(hints), 'Gossip Stone label set differs by language')
    for label, row in hints.items():
        original = messages[labels[label]]
        # Keep native leading dialogue style / pacing controls. Append a new
        # record to avoid rewriting any unrelated label sharing a text index.
        pos = 0
        while original[pos:pos+1] == b'\x0e':
            pos += 7 + struct.unpack_from('<H',original,pos+5)[0]
            require(pos < len(original), 'Malformed Gossip Stone message controls')
        labels[label] = len(messages)
        messages.append(original[:pos] + hint_text(row, plan) + b'\0')
    return write(labels, messages, buckets, header)


def compile_hints(romfs, reader, outputs, plan):
    from reader import parse_sarc
    from vendor_msbt import read
    mode = plan['options'].get('gossip_stone_hints', 0)
    require(type(mode) is int and mode in range(4), 'Invalid gossip_stone_hints mode')
    report = {'mode':mode, 'stones':0}
    if not mode:
        return report
    root = Path(romfs)
    archives = sorted(root.glob('Mals/*.sarc.zs'))
    require(archives, 'Enabled Gossip Stone hints need the game language archives in Mals')
    flow_file, = root.glob('**/GossipStone.bfevfl.zs')
    budget_file, = root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    def current(path, text=False):
        rel = path.relative_to(root).as_posix()
        source = root.parent/'texts'/path.name.lower() if text else path
        blob = outputs.get(rel)
        if blob is None:
            blob = (source if source.is_file() else path).read_bytes()
        return rel, reader.decompress(blob)
    changes, growth = {}, {}
    budget, table = current(budget_file)
    crcs = {struct.unpack_from('<I',table,22+8*i)[0] for i in range(struct.unpack_from('<I',table,14)[0])}
    hints = None
    for archive in archives:
        rel, raw = current(archive, text=True)
        member = parse_sarc(raw)[MEMBER]
        if hints is None:
            labels = sorted(k for k in read(member)[0] if INSTANCE.fullmatch(k))
            require(len(labels) == 40, 'Unrecognized Gossip Stone message set')
            hints = assignments(plan, labels)
            if not hints:
                return report
        changes[rel] = replace_pack_members(raw, {MEMBER:replace_rumors(member, hints, plan)})
        name = rel.removesuffix('.zs')
        if binascii.crc32(name.encode()) in crcs:
            growth[name] = len(changes[rel])-len(raw)
    rel, raw = current(flow_file)
    changes[rel] = talk_flow(raw, mode)
    growth['Event/EventFlow/GossipStone.bfevfl'] = len(changes[rel])-len(raw)
    changes[budget] = patch_sizes(table, growth, {})
    compressor = reader.zstd.ZstdCompressor(level=8)
    outputs.update({key:compressor.compress(value) for key,value in changes.items()})
    return dict(mode=mode, stones=len(hints), languages=[p.name for p in archives])


def stage_existing(profile, directory, romfs, reader, plan):
    """Compose hints in a private copy of the current mod; keep its user/save path."""
    import shutil
    mods = profile/'mods'
    if not plan['options'].get('gossip_stone_hints'):
        return mods
    subdir = Path('AP Ocarina Test/romfs')
    assets = mods/subdir
    outputs = {}
    for pattern in ('Mals/*.sarc.zs', '**/GossipStone.bfevfl.zs', 'System/Resource/ResourceSizeTable.*.rsizetable.zs'):
        for path in assets.glob(pattern):
            outputs[path.relative_to(assets).as_posix()] = path.read_bytes()
    report = compile_hints(romfs, reader, outputs, plan)
    if not report['stones']:
        return mods
    target = directory/'mods'
    shutil.copytree(mods, target)
    for rel, data in outputs.items():
        path = target/subdir/rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return target
