"""Opt-in recovery of the two lost first-acquisition nut rewards in linked saves.

This is not an AP location or an incoming item. Original check receipts remain
untouched. Eligibility requires both earned nut checks, the native slot binding,
zero nuts and no acquired nut bag. Interrupted intent is never retried.
"""
import hashlib,json,tempfile
from pathlib import Path
from .access_contract import BUILD,digest,require
from .collection_effects import NUT_BAGS,reward_amount
from .linked_data import native_plan,remote_marker_names
from .reward_compiler import receipt

DIRECTORY='Nut-Recovery-v1'


def verify_recovery(folder,plan,parent):
    from .world_settings import compiler
    target=folder/DIRECTORY
    if not target.exists():return parent
    m=compiler().verify_profile(target/'Profile');pm=compiler().verify_profile(parent)
    report=json.loads((target/'report.json').read_text())
    require(m.get('linked_plan')==digest(plan) and m.get('parent_manifest_sha256')==digest(pm) and
        m.get('report_sha256')==digest(report) and report.get('plan_sha256')==digest(plan) and
        report.get('nut_recovery_revision')==1 and report.get('recovery')==specification(plan),
        'Recovery belongs to another seed/profile')
    return target/'Profile'


def specification(plan):
    native=native_plan(plan)
    rewards=[r for r in native['placements'] if r['recipient']==plan['slot'] and r['item']=='Deku Nuts (5)']
    require(len(rewards)==2,'Recovery is limited to two local five-nut rewards')
    earned=[]
    for row in rewards:
        flag=receipt(native,row)['flag'];earned.extend((flag+'_Intent',flag))
    prefix='LongshotAP_NutRecovery_'+digest(plan)[:32]
    return dict(amount=sum(reward_amount(r['item']) for r in rewards),earned=earned,
        bound=remote_marker_names(plan)[0],intent=prefix+'_Intent',receipt=prefix+'_Receipt',
        locations=[r['location'] for r in rewards])


def graph(spec,finish,mark,push,owned,has,wait):
    """Emit a guarded graph; callbacks target native events or the test model."""
    done=mark(spec['receipt'],finish)
    exact=has(spec['amount']+1,finish,done)
    verified=has(spec['amount'],exact,finish)
    ammo=push('Item_DekuNut',spec['amount'],wait(30,verified))
    bag_ready=owned('IsGet.Item_NutBag_Small',ammo,finish)
    bag=push('Item_NutBag_Small',1,wait(30,bag_ready))
    entry=mark(spec['intent'],wait(1,owned(spec['intent'],bag,finish)))
    entry=has(1,finish,entry)
    for name in NUT_BAGS:entry=owned('IsGet.'+name,finish,entry)
    for flag in spec['earned']+[spec['bound']]:entry=owned(flag,entry,finish)
    entry=owned(spec['intent'],finish,entry)
    return owned(spec['receipt'],finish,entry)


def patch_shop(raw,pouch_raw,setter_raw,spec):
    from evfl import Flow
    from .reward_events import editor_class,clone_parameters
    ed=editor_class()(raw);f=ed.f;pouch=Flow(pouch_raw);setter=Flow(setter_raw)
    def event(src,i,params,next_=None,cases=None):
        e=src.event(i);a=src.actors()[e['actor']];query=cases is not None
        ai=ed.system_actor(src,a['name']);name=a['queries' if query else 'actions'][e['query' if query else 'action']]
        member=ed.member(ai,name,query)
        p=clone_parameters(ed,src,e['params'],params)
        return ed.add_switch(ai,member,p,cases) if query else ed.add_action(ai,member,p,next_)
    def owned(flag,yes,no):return event(f,24,{'GameDataName':flag,'Index':-1},cases=[(0,yes),(1,no)])
    def has(count,yes,no):return event(f,99,{'Actor':'Item_DekuNut','Num':count},cases=[(0,yes),(1,no)])
    def mark(flag,next_):return event(setter,29,{'GameDataName':flag,'Value':True},next_)
    def push(actor,count,next_):return event(pouch,0,{'Actor':actor,'Num':count,'IsGetEvent':False,
        'IsEquipDIrect':False,'IsSetMessageTargetActorName':False},next_)
    def wait(frames,next_):return event(f,68,{'Frames':frames,'IsWaitEnd':True},next_)
    for src,i,name,key in ((f,24,'EventQueryIsGameDataBool','queries'),(f,99,'EventQueryIsExistInPouch','queries'),
        (f,68,'EventWait','actions'),(pouch,0,'EventTriggerAddOrRemovePouchContent','actions'),
        (setter,29,'EventTriggerSetGameDataBool','actions')):
        e=src.event(i);require(src.actors()[e['actor']][key][e['query' if key=='queries' else 'action']]==name,'Recovery donor changed')
    start,pos=f.entry_points()['Root_Buy'];entry=graph(spec,start,mark,push,owned,has,wait)
    ed.patches[pos]=entry  # Only the entry point; existing payment/stock/check paths are untouched.
    out=ed.build();after=Flow(out)
    def semantic(flow,i):
        value={k:v for k,v in flow.event(i).items() if k not in ('off','next_field')}
        if 'params' in value:value['params']=flow.params(value['params'])
        if 'cases' in value:value['cases']=[c[:2] for c in value['cases']]
        if 'forks' in value:value['forks']=[c[0] for c in value['forks']]
        return value
    require(all(semantic(after,i)==semantic(f,i) for i in range(f.n_events)), 'Recovery changed an existing shop event')
    require(all(after.entry_points()[n][0]==v[0] for n,v in f.entry_points().items() if n!='Root_Buy'), 'Recovery changed another shop entry')
    return out,dict(entry=entry,continuation=start,original_events=f.n_events)


def compile_outputs(romfs,reader,outputs,plan):
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    from .collectible_sources import SOURCES
    from hashes import murmur3
    root=Path(romfs);work=dict(outputs);spec=specification(plan);growth={}
    def event(name):
        paths=[r for r in ('EventFlow/'+name+'.bfevfl.zs','Event/EventFlow/'+name+'.bfevfl.zs') if (root/r).is_file()]
        require(len(paths)==1,'Missing recovery event: '+name)
        rel=paths[0];raw=reader.decompress((root/rel).read_bytes())
        require(hashlib.sha256(raw).hexdigest()==SOURCES[rel.removeprefix('Event/')],'Recovery event source changed')
        return rel,reader.decompress(work.get(rel,(root/rel).read_bytes()))
    rel,raw=event('DisplayShop');changed,route=patch_shop(raw,event('GetPouchContent')[1],event('Defeat_Ganon')[1],spec)
    changes={rel:changed};growth['Event/EventFlow/DisplayShop.bfevfl']=len(changed)-len(raw)
    gd=next(r for r in work if r.startswith('GameData/'))
    original=reader.decompress(work[gd]);names=[spec['intent'],spec['receipt']]
    changes[gd]=add_receipts(original,[dict(flag=n,expression=n+'_Exp',hash=murmur3(n.encode())) for n in names])
    growth[gd.removesuffix('.zs')]=len(changes[gd])-len(original)
    table=next(r for r in work if r.startswith('System/Resource/ResourceSizeTable.'))
    changes[table]=patch_sizes(reader.decompress(work[table]),growth,{})
    for rel,raw in changes.items():
        work[rel]=reader.zstd.ZstdCompressor(level=10).compress(raw)
        require(reader.decompress(work[rel])==raw,'Recovery compression failed')
    return work,dict(plan_sha256=digest(plan),nut_recovery_revision=1,recovery=spec,route=route,
        changed_files=sorted(changes),native_gameplay_tested=False)


def install(romfs,folder,plan):
    from .linked_overlay import verify,NUT_UPGRADE
    from .world_settings import compiler
    from .collection_trial import write_json
    folder=Path(folder);active=verify(folder,plan)
    if active==folder/DIRECTORY/'Profile':return False
    parent=active.parent
    old=json.loads((parent/'report.json').read_text())
    require(old.get('nut_capacity_revision')==1,'Install the nut capacity fix first')
    # Fresh fixed seeds have no documented missing rewards. Restrict recovery to
    # profiles created before the capacity correction.
    original=json.loads((folder/'report.json').read_text())
    require(not original.get('nut_capacity_revision'),'This profile was created with the nut fix; recovery is not applicable')
    require(parent==folder/NUT_UPGRADE,'Unrecognized recovery parent')
    m=compiler().verify_profile(active)
    outputs={rel:(active/'Access/romfs'/rel).read_bytes() for rel in m['files']}
    work,report=compile_outputs(romfs,compiler().Reader(romfs),outputs,plan)
    with tempfile.TemporaryDirectory(prefix='nut-recovery-',dir=folder) as tmp:
        stage=Path(tmp)/'prepared'
        for rel,raw in work.items():
            path=stage/'Profile/Access/romfs'/rel
            require(path.resolve().is_relative_to((stage/'Profile/Access/romfs').resolve()),'Unsafe recovery resource path')
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        manifest=dict(schema=1,build=BUILD,linked_plan=digest(plan),parent_manifest_sha256=digest(m),
            report_sha256=digest(report),files={r:hashlib.sha256(b).hexdigest() for r,b in work.items()})
        write_json(stage/'Profile/manifest.json',manifest);write_json(stage/'report.json',report)
        compiler().verify_profile(stage/'Profile');stage.rename(folder/DIRECTORY)
    verify(folder,plan);return True
