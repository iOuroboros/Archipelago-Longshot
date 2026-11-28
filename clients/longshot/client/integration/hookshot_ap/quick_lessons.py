"""Short native routes through generated lessons, the Emerald award and the Market gate."""
import hashlib
from pathlib import Path
import struct

from .access_contract import require
from .reward_bindings import SONGS
from .reward_events import clone_parameters, editor_class
from .reward_sources import SOURCES

END = 65535
# Stateful native actions and quest subflows to resume after the first reward.
AFTER = {
    'Epona': (47, 48), 'Time': (188, 270), 'Storm': (1, 89),
    'Forest': (92, 333), 'Fire': (75, 300), 'Water': (172, 324, 334),
    'Spilit': (224, 225, 29, 277), 'Shine': (14, 77, 286),
}
EXTRA = {
    'Npc_Hylia_009_Adult': '2d2b53bcbfaec29e9cde1c693ec9af9bd9fc3b8a9a22feae7ff0b24f2457b592',
    'SageOfWater': '364765e1bfb96e12cfd23988f8e14fb2df0a7b53d0030f7170d3bebeaaa9d124',
    'SacredForestMeadow': '6cd818d389edfd5e38f8118fe8ca6c4763ac2721efc6aa4b219e5aadbab9d902',
    'Dm_SY_BancChange_EscapeDungeon': 'b8ad4900dce184c6face3fd3c7392f0e6be487290fd48139067e1822f74cac01',
    'GimmickFlow_RoyalFamilyTomb': 'ed812bbfef34430442bf1af1386e6d320a7c96cc8fc05a6f2d5f0ab1926ed3ff',
    'Dm_SY_BancChangeGo_RunningRace': '171741ffafff2cfc5673a00e6f841ff92df34153d5108468f444693395855703',
    'Dm_SY_BancChangeArrive': 'ee26327d6137b1ca4a1ebb6c0bca4949a8169df10a48e444bd058939cb0c311d',
}


def quick_reward(raw, routes, award, tail, *, instrument=False):
    from evfl import Flow
    flow = Flow(raw)
    out = bytearray(raw)
    routes = {row['event']: row for row in routes}

    def write(offset, value):
        struct.pack_into('<H', out, offset, value)

    def chain(indices):
        for here, following in zip(indices, (*indices[1:], END)):
            write(flow.event(here)['next_field'], following)

    def reward(index, first_done, already_done):
        row = routes[index]
        for key, end in [('guard', already_done), ('first', END)]:
            event = flow.event(row[key])
            require(event['type']=='switch' and event['cases'][0][:2]==(0,row['continuation']),
                    'Unrecognized receipt or intent guard')
            write(event['cases'][0][2], end)
        receipt = flow.event(row['receipt'])
        require(receipt['next']==row['continuation'] and
                flow.actors()[receipt['actor']]['actions'][receipt['action']]=='EventTriggerSetGameDataBool',
                'Unrecognized saved receipt')
        write(receipt['next_field'], first_done)
        return row['guard']

    chain(tail)
    entry = reward(award, tail[0] if tail else END, END)
    if instrument:
        # Acquisition of the instrument and learning the melody are separate checks.
        if 106 in routes:
            entry = reward(106, entry, entry)
        else:
            source=flow.event(106)
            require(flow.params(source['params'])['Actor']=='Item_Ocarina_Time','Original ocarina gift changed')
            # The vanilla instrument shares the lesson's once-only transaction.
            # Deliver it only on the branch that has just recorded a new intent.
            first = flow.event(routes[award]['first'])
            intent = flow.event(dict((value, target) for value, target, _ in first['cases'])[1])
            require(intent['type']=='action' and
                    flow.actors()[intent['actor']]['actions'][intent['action']]=='EventTriggerSetGameDataBool',
                    'Unexpected song intent action')
            write(source['next_field'], intent['next'])
            write(intent['next_field'], 106)
    write(flow.entry_points()['EntryPoint0'][1],entry)
    return bytes(out)


def compile_skips(romfs, reader, outputs, inputs, report):
    from evfl import Flow
    from bymlw import loads
    from hashes import murmur3
    from .chest_marker import patch_sizes
    root=Path(romfs)
    staged={}
    growth={}
    def read(name):
        file=name+'.bfevfl.zs'
        matches=[p for d in ('Event/EventFlow','EventFlow') if (p:=root/d/file).is_file()]
        require(len(matches)==1,'Missing or ambiguous event '+name)
        path=matches[0]; rel=path.relative_to(root).as_posix()
        stock=reader.decompress(path.read_bytes())
        digest=hashlib.sha256(stock).hexdigest()
        require(digest==EXTRA.get(name,SOURCES.get('EventFlow/'+file)),'Unsupported event '+name)
        inputs[rel]=digest
        return rel,reader.decompress(outputs[rel]) if rel in outputs else stock
    def put(rel,raw,new):
        if len(new)>len(raw):
            key=('Event/'+rel if rel.startswith('EventFlow/') else rel).removesuffix('.zs')
            growth[key]=len(new)-len(raw)
        staged[rel]=reader.zstd.ZstdCompressor(level=10).compress(new)

    targeted = {n.split('/')[-1].split('.')[0] for n in report.get('routes', {})}
    lessons_done = 0
    for _,suffix,index,_,_ in (*SONGS,('Queen Gohma',None,0,None,None)):
        name='Dm_MelodyGet_'+suffix if suffix else 'Dm_Kokiri_0130'
        if name not in targeted:
            continue
        rel,raw=read(name)
        if index not in {row['event'] for row in report['routes'][rel]}:
            targeted.discard(name)
            continue
        lessons_done += suffix is not None
        put(rel,raw,quick_reward(raw,report['routes'][rel],index,AFTER.get(suffix,()),instrument=suffix=='Time'))

    _,template=read('Defeat_Ganon')
    setter=Flow(template)
    datafile,=(root/'GameData').glob('GameDataList.Product.*.byml.zs')
    flags={int(x['Hash']) for x in loads(reader.decompress(datafile.read_bytes()))[0]['Data']['Bool']}
    dependencies={'SacredForestMeadow':'Dm_MelodyGet_Saria','Npc_Hylia_009_Adult':'Dm_MelodyGet_Storm',
                  'SageOfWater':'Dm_MelodyGet_Water','GimmickFlow_RoyalFamilyTomb':'Dm_MelodyGet_Sun_03',
                  'Dm_SY_BancChange_EscapeDungeon':'Dm_Kokiri_0130'}
    for name in EXTRA:
        if name in dependencies and dependencies[name] not in targeted:
            continue
        rel,raw=read(name); ed=editor_class()(raw); f=ed.f
        def entry(label,index):
            ed.patches[f.entry_points()[label][1]]=index
        def played(movie,then):
            flag='HavePlayedEvent.'+movie
            require(murmur3(flag.encode()) in flags,'Missing movie completion bit '+flag)
            actor=ed.system_actor(setter,'GameDataActor')
            return ed.add_action(actor,ed.member(actor,'EventTriggerSetGameDataBool'),
                clone_parameters(ed,setter,setter.event(29)['params'],{'GameDataName':flag,'Value':True}),then)
        if name=='SacredForestMeadow':
            # The outer scene used to fade out before the lesson faded in.
            entry('SacredForestMeadow_Field_MelodyGet_Saria',0)
        elif name=='Npc_Hylia_009_Adult':
            require(f.entry_points()['After_GetStormSong'][0]==79 and f.event(79)['next']==58,
                    'Windmill follow-up changed')
            # Both talk branches converge on the same slowdown and quest completion.
            ed.set_next(79,64)
        elif name=='SageOfWater':
            entry('Dm_MelodyGet_WaterAfter',103)
        elif name=='Dm_SY_BancChange_EscapeDungeon':
            # Keep the actual award event, quest steps, hint flag and camera reset.
            after=played('Dm_Kokiri_0140',18);ed.set_next(19,after)
            before=19
            for movie in ('Dm_Kokiri_0090','Dm_Kokiri_0095','Dm_Kokiri_0080'):
                before=played(movie,before)
            entry('Warp_Kokiri',before)
        elif name=='GimmickFlow_RoyalFamilyTomb':
            # Preserve the native age, story and time branches. Each skipped
            # montage still records its own played flag and sets the original time.
            for i in (3,29,36,38,39,41,42,44,45):
                e=f.event(i); movie=f.params(e['params'])['EventName']
                require(movie.startswith('Dm_MelodyGet_Sun') and movie!='Dm_MelodyGet_Sun_03','Unexpected tomb movie')
                require(ed.redirect(i,played(movie,e['next']))>0,'Disconnected tomb scene')
        else:
            # Use the same age flag the game sets on the pedestal transition.
            _,shop=read('DisplayShop'); source=Flow(shop); q=source.event(24)
            actor=ed.system_actor(source,'GameDataActor')
            if name.endswith('RunningRace'):
                require(f.event(46)['entry']=='HyruleFieldtoMarket_WarpNPC' and f.event(46)['next']==14,
                        'Unexpected Market guard')
                child,adult=46,14
            else:
                child=f.entry_points()['Dm_SY_BancChangeArrive_Market'][0]
                adult=f.entry_points()['Dm_SY_BancChangeArrive_Market_02'][0]
            gate=ed.add_switch(actor,ed.member(actor,'EventQueryIsGameDataBool',True),
                 clone_parameters(ed,source,q['params'],{'GameDataName':'Sequence_IsChildhood','Index':-1}),
                 [(0,child),(1,adult)])
            if name.endswith('RunningRace'):ed.set_next(15,gate)
            else:entry('Dm_SY_BancChangeArrive_Market',gate)
        put(rel,raw,ed.build())
    if growth:
        resource, = (root/'System/Resource').glob('ResourceSizeTable.*.zs')
        table = resource.relative_to(root).as_posix()
        packed = outputs[table] if table in outputs else resource.read_bytes()
        budget=patch_sizes(reader.decompress(packed),growth,{})
        staged[table]=reader.zstd.ZstdCompressor(level=10).compress(budget)
    outputs.update(staged)
    return dict(events=sorted(k for k in staged if k.endswith('.bfevfl.zs')),songs=lessons_done)
