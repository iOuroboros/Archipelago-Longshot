"""Shorten the presentation of the reviewed first-visit area events in place."""
import hashlib
import json
from pathlib import Path
import struct

from .access_contract import require

ROUTES = json.loads(Path(__file__).with_name('area_intro_routes.json').read_bytes())
END = 0xffff


def patch(raw, spec):
    from evfl import Flow
    flow = Flow(raw)
    fields = {}

    def set_edge(offset, target):
        require(target == END or 0 <= target < flow.n_events, 'Invalid area intro target')
        require(fields.setdefault(offset, target) == target, 'Conflicting area intro paths')

    for name, target in spec['entries'].items():
        set_edge(flow.entry_points()[name][1], target)
    for chain in spec['chains']:
        for index, target in zip(chain, chain[1:] + [END]):
            event = flow.event(index)
            if event['type'] == 'switch':
                branches = spec['cases'][str(index)]
                require(target == END and {str(k) for k,_,_ in event['cases']} == set(branches),
                        'Area intro branch changed')
                for case, _, field in event['cases']:
                    set_edge(field, branches[str(case)])
            else:
                require(event['type'] == 'action', 'Unexpected area intro node')
                set_edge(event['next_field'], target)
    out = bytearray(raw)
    for field, target in fields.items():
        struct.pack_into('<H',out,field,target)
    return bytes(out)


def compile_intros(romfs, reader, outputs, inputs):
    root = Path(romfs)
    pending = {}
    sources = {}
    for name, spec in ROUTES.items():
        filename = name+'.bfevfl.zs'
        matches = [str(d/filename) for d in (Path('Event/EventFlow'),Path('EventFlow'))
                   if (root/d/filename).is_file()]
        require(len(matches)==1,'Expected one original event for '+name)
        rel = Path(matches[0]).as_posix()
        stock = reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(stock).hexdigest()==spec['sha256'], 'Unsupported area intro build: '+name)
        desired = patch(stock,spec)
        if rel in outputs:
            current = reader.decompress(outputs[rel])
            if current == desired:
                sources[rel] = spec['sha256']
                continue
            current_hash = hashlib.sha256(current).hexdigest()
            # Previously shortened QoL flows may carry other intentional edits.
            # Apply only the selected entry and links over those exact versions.
            if current != stock:
                allowed = spec.get('prior_qol',[])
                if current_hash not in allowed:
                    require(current_hash in spec.get('composed_sha256',[]),
                            'Unrecognized modified intro: '+name)
                    sources[rel]=spec['sha256']
                    continue
                desired = patch(current,spec)
        packed=reader.zstd.ZstdCompressor(level=10).compress(desired)
        require(len(desired)==len(stock) and reader.decompress(packed)==desired, 'Invalid intro output: '+name)
        pending[rel]=packed
        sources[rel]=spec['sha256']
    outputs.update(pending)
    inputs.update(sources)
    return len(sources)

