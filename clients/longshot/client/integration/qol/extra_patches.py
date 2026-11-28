"""Exact-build QoL edits; no game assets bundled. Runtime validation pending."""
import struct
from ainb import Ainb
from evfl import Flow
from access_patches import require


def skip_get_messages(data):
    """Bypass only item-description text; retain flags, grants and other effects.

    GetPouchContent is shared by chests, pickups and NPC/shop rewards. This
    deliberately suppresses their item-description pages, not NPC conversations.
    """
    from evfl import links
    f=Flow(data); actors=f.actors(); skipped={}
    for e in f.events():
        if e['type']=='action':
            a=actors[e['actor']]
            if a['name']=='SystemTextNPC' and a['actions'][e['action']]=='EventTalk':
                skipped[e['i']]=e['next']
    require(len(skipped)==38, 'Unexpected item-description event count')
    def target(i):
        seen=set()
        while i in skipped:
            require(i not in seen,'Item-description cycle')
            seen.add(i); i=skipped[i]
        return i
    out=bytearray(data)
    for _,nxt,field in links(f):
        struct.pack_into('<H',out,field,target(nxt))
    for first,field in f.entry_points().values():
        struct.pack_into('<H',out,field,target(first))
    return bytes(out)


def chest_animation_async(data):
    """Start the native big-chest lid animation without its cinematic wait."""
    f=Flow(data); out=bytearray(data)
    for i,animation in [(2,'FrontOpen'),(39,'FrontOpen_Adult')]:
        e=f.event(i);a=f.actors()[e['actor']]
        require(a['name']=='TreasureBox_EventStarter' and a['actions'][e['action']]=='EventPlayAS','Chest action changed')
        require(f.params(e['params'])['ASName']==animation,'Chest animation changed')
        ptr=e['params'];n=struct.unpack_from('<H',data,ptr+2)[0];dic=struct.unpack_from('<Q',data,ptr+8)[0]
        found=0
        for k in range(n):
            key=f.s(struct.unpack_from('<Q',data,dic+8+16*(k+1)+8)[0])
            if key=='IsWaitEnd':
                require(f.params(ptr)[key]=={'type_code':3,'raw_u32':0x80000001},'Chest wait changed')
                value=struct.unpack_from('<Q',data,ptr+16+8*k)[0]
                struct.pack_into('<I',out,value+16,0); found+=1
        require(found==1,'Chest wait parameter missing')
    # Preserve missing-event-starter fallback; only bypass the success fanfare.
    cases=f.event(0)['cases']
    require([(v,n) for v,n,_ in cases]==[(0,37),(1,1)],'Chest starter guard changed')
    struct.pack_into('<H',out,cases[0][2],11)
    cases=f.event(44)['cases']
    require([(v,n) for v,n,_ in cases]==[(0,45),(1,46),(2,81),(3,81),(4,81)],'Chest tutorial branch changed')
    struct.pack_into('<H',out,cases[0][2],46)
    return bytes(out)


def wire(data, node, name, old_source, new_source, value=None):
    p=next(x for x in Ainb(data).node(node)['inputs'] if x['name']==name)
    require(p['type']=='bool' and tuple(p['src'])==old_source, 'Unexpected bool input: '+name)
    out=bytearray(data)
    struct.pack_into('<hhI',out,p['entry']+4,*new_source,0x1800000 if new_source==(-1,0) else 0)
    if value is not None:struct.pack_into('<I',out,p['entry']+12,int(value))
    return bytes(out)


def waterfall(data, mode):
    require(mode in ('always_open','song_once'),'Unknown waterfall mode')
    # The child opening Bool has save index 0, reset type 8, and is written by
    # Dm_ZoraRiver_0010. Read it directly for both ages in song-once mode.
    source=(-1,0) if mode=='always_open' else (0,0)
    data=wire(data,7,'isOpen',(4,1),source,True if mode=='always_open' else None)
    data=wire(data,9,'CreateOpenedWaterFall',(4,1),source,True if mode=='always_open' else None)
    data=wire(data,9,'DeleteClosedWaterFall',(4,1),source,True if mode=='always_open' else None)
    if mode=='always_open':
        data=wire(data,7,'isClose',(-1,0),(-1,0),False)
        data=wire(data,7,'IsSkipAnim',(-1,0),(-1,0),True)
    return data


def bottle_recovery(data):
    """Use the native immediate shield redraw, preserving all release/spawn actions."""
    f=Flow(data);out=bytearray(data);changed=0
    for e in f.events():
        if e['type']!='action':continue
        actor=f.actors()[e['actor']]
        if actor['actions'][e['action']]!='EventPlayerDrawnShieldAfterUseBottle':continue
        params=f.params(e['params'])
        require(params['IsImmediateDrawn']=={'type_code':3,'raw_u32':0},'Bottle redraw parameter changed')
        ptr=e['params'];n=struct.unpack_from('<H',data,ptr+2)[0];dic=struct.unpack_from('<Q',data,ptr+8)[0]
        for k in range(n):
            key=f.s(struct.unpack_from('<Q',data,dic+8+16*(k+1)+8)[0])
            if key=='IsImmediateDrawn':
                val=struct.unpack_from('<Q',data,ptr+16+8*k)[0]
                struct.pack_into('<I',out,val+16,0x80000001);changed+=1
    require(changed in (1,2),'Expected bottle recovery actions')
    return bytes(out)
