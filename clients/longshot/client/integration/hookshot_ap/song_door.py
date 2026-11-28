"""Door of Time song-only prerequisite; preserve actual song input and opening.

No stone, song, ocarina or door-open defaults are granted. The native event must
still accept the recommended melody, then sets its own door and quest state.
"""
import hashlib
from pathlib import Path
import struct
from .access_contract import require
from .bridge_conditions import STONES, append_expression, threshold

EXPRESSION = 'LongshotAP_DoorSong_Exp'
CLOSED_EXPRESSION = 'LongshotAP_DoorStones_Exp'
SONG = 'IsGet.Item_Melody_TimeSong'
OCARINAS = ('IsGet.Item_Ocarina_Fairy', 'IsGet.Item_Ocarina_Time')
ORIGINAL_EXPRESSION = 'DoorOfTime_IsAfter_Step04_Exp'
EVENT_SHA = '2956fa7a8065dcfd5ff1f247b0ea39d01669e102a28411e38d95c1d0c31595c3'


def predicate(closed=False):
    from bymlw import U64
    if closed:
        return threshold((SONG, OCARINAS[1], *STONES), 5)
    return threshold((SONG,), 1) + threshold(OCARINAS, 1) + [[U64(3)]]


def expression(data, closed=False):
    name = CLOSED_EXPRESSION if closed else EXPRESSION
    flags = (SONG, OCARINAS[1], *STONES) if closed else (SONG, *OCARINAS)
    return append_expression(data, name, predicate(closed), flags)


def patch_event(data, closed=False):
    """Change one private string in event 18, not other queries of that quest."""
    from evfl import Flow
    f = Flow(data)
    e = f.event(18)
    require(e['type'] == 'switch' and f.actors()[e['actor']]['queries'][e['query']] ==
            'EventQueryIsGameDataBoolExp' and f.params(e['params']) == {'GameDataName': ORIGINAL_EXPRESSION}
            and [(c[0],c[1]) for c in e['cases']] == [(0,21)], 'Door prerequisite query changed')
    require(f.event(9)['flowchart'] == 'Dm_SY_Ocarina' and f.event(9)['entry'] == 'PlayOcarinaSequence'
            and f.params(f.event(9)['params']) == {'MelodyType': {'type_code':2,'raw_u32':4}},
            'Door song sequence changed')
    melody = f.event(10)
    require(f.actors()[melody['actor']]['queries'][melody['query']] == 'EventQueryIsRecommendedMelody'
            and [(c[0],c[1]) for c in melody['cases']] == [(0,197)], 'Played-song guard changed')
    require(struct.unpack_from('<H',data,e['params']+2)[0] == 1, 'Door query parameters changed')
    value = struct.unpack_from('<Q', data, e['params']+16)[0]
    require(data[value] == 5, 'Door query is not a literal string')
    string = struct.unpack_from('<Q', data, value+16)[0]
    require(f.s(string) == ORIGINAL_EXPRESSION and
            sum(struct.unpack_from('<Q',data,i)[0] == string for i in range(0,len(data)-8,8)) == 1,
            'Door query string is shared; cannot overwrite')
    name = CLOSED_EXPRESSION if closed else EXPRESSION
    text = name.encode(); old = ORIGINAL_EXPRESSION.encode()
    require(len(text) <= len(old), 'Door expression name too long')
    out = bytearray(data)
    struct.pack_into('<H',out,string,len(text))
    out[string+2:string+2+len(old)] = text + b'\0'*(len(old)-len(text))
    changed = Flow(bytes(out))
    require(changed.params(changed.event(18)['params']) == {'GameDataName':name}, 'Door query rewrite failed')
    # Other entries include sword draws, age changes, and the Rauru reward.
    require(changed.entry_points() == f.entry_points() and changed.events() == f.events(), 'Door event wiring changed')
    for event in f.events():
        if event['i'] != 18 and 'params' in event:
            require(changed.params(event['params']) == f.params(event['params']), 'Unrelated door action changed')
    return bytes(out)


def compile_song_door(romfs, reader, outputs, inputs, closed=False):
    from .chest_marker import patch_sizes
    root=Path(romfs)
    def single(pattern):
        found=list(root.glob(pattern))
        require(len(found)==1, 'Expected one resource: '+pattern)
        return found[0].relative_to(root).as_posix()
    event = 'Event/EventFlow/DoorOfTime.bfevfl.zs'
    if not (root/event).is_file(): event='EventFlow/DoorOfTime.bfevfl.zs'
    gd=single('GameData/GameDataList.Product.*.byml.zs')
    table=single('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')
    original = reader.decompress((root/event).read_bytes())
    require(hashlib.sha256(original).hexdigest()==EVENT_SHA,'Unsupported original Door of Time event')
    changes={};growth={}
    for rel,fn in ((event,patch_event),(gd,expression)):
        current=reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
        changes[rel]=fn(current, closed)
        if len(changes[rel])!=len(current): growth[rel.removesuffix('.zs')]=len(changes[rel])-len(current)
    changes[table]=patch_sizes(reader.decompress(outputs.get(table,(root/table).read_bytes())),growth,{})
    for rel,raw in changes.items():
        packed=reader.zstd.ZstdCompressor(level=10).compress(raw)
        require(reader.decompress(packed)==raw,'Door compression mismatch')
        outputs[rel]=packed
        inputs[rel]=hashlib.sha256(reader.decompress((root/rel).read_bytes())).hexdigest()
    return dict(expression=CLOSED_EXPRESSION if closed else EXPRESSION,
                reads=[SONG,OCARINAS[1],*STONES] if closed else [SONG,*OCARINAS], actual_song_input_preserved=True,
                resource_growth=growth, runtime_verified=False)
