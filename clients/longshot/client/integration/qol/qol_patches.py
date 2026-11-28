"""Opt-in, exact-input, same-size event/logic edits for the v2.1.0 AP test.

Opening and Saria-house routes adapted from KAMOX06/hookshot-randomized
(MIT, support/LICENSE-KAMOX06.txt). Every new route needs live validation.
"""
import struct
from evfl import Flow
from ainb import Ainb
from reader import Byml
from access_patches import require

MIDO = 'KokiriForest_Npc_Kokiri_Mido_Child_Blocker'
OPTIONS = ['mido', 'intro', 'age_travel', 'temple_scenes', 'fairy_ocarina', 'owls', 'shield_tutorial', 'shield_purchase', 'rooftop_fairy', 'castle_reveal']

def set_input(data, node, name, old_src, value):
    a = Ainb(data)
    inputs = [p for p in a.node(node)['inputs'] if p['name'] == name]
    require(len(inputs) == 1, 'Logic input missing: '+name)
    p = inputs[0]
    require(p['type'] == 'bool' and tuple(p['src']) == tuple(old_src), 'Logic input changed: '+name)
    out = bytearray(data)
    # The same constant-bool layout used by the adjacent Logic_Create inputs.
    struct.pack_into('<hhII', out, p['entry']+4, -1, 0, 0x1800000, int(value))
    return bytes(out)


def move_sheik(data):
    """Move the Temple NPC and both linked schedule anchors sideways, retaining later song events."""
    by = Byml(data); out = bytearray(data); en=by.e
    order = 'little' if en=='<' else 'big'
    def field(off,key):
        require(data[off] == 0xc1, 'Expected map dictionary')
        n=int.from_bytes(data[off+1:off+4],order)
        for i in range(n):
            p=off+4+i*8
            if by.keys[int.from_bytes(data[p:p+3],order)]==key:
                return data[p+3], struct.unpack_from(en+'I',data,p+4)[0], p+4
        raise ValueError('Map field missing: '+key)
    root=struct.unpack_from(en+'I',data,12)[0]
    _, arr,_=field(root,'Actors')
    n=int.from_bytes(data[arr+1:arr+4],order); base=arr+4+((n+3)&~3)
    wanted={2669233513522124871:'Npc_Hylia_Sheik_Adult',3082534610608980032:'AnchorAction1',9054844105649494018:'AnchorAction2'}
    seen=set()
    for i in range(n):
        rec=struct.unpack_from(en+'I',data,base+4*i)[0]
        typ,val,_=field(rec,'Hash'); require(typ==0xd5,'Unexpected actor hash type')
        actor=struct.unpack_from(en+'Q',data,val)[0]
        if actor not in wanted: continue
        typ,val,_=field(rec,'Gyaml'); require(typ==0xa0 and by.strs[val]==wanted[actor],'Temple actor changed')
        typ,vec,_=field(rec,'Translate'); require(typ==0xc0 and data[vec+4:vec+7]==b'\xd2\xd2\xd2','Position changed')
        pos=vec+8+8
        require(struct.unpack_from(en+'f',data,pos)[0]==-34.0,'Temple position changed')
        struct.pack_into(en+'f',out,pos,-30.0)
        seen.add(actor)
    require(seen==set(wanted),'Temple actors missing')
    return bytes(out)


def apply_spec(data, spec):
    """Only modify links/duration/one equal-length string; no binary reconstruction."""
    out=bytearray(data)
    if 'timeline' in spec:
        require(struct.unpack_from('<HH',data,0x20)==(0,1),'Expected single timeline')
        t=struct.unpack_from('<Q',data,struct.unpack_from('<Q',data,0x38)[0])[0]
        require(data[t:t+4]==b'TLIN','Timeline header changed')
        struct.pack_into('<f',out,t+0x10,1.0)
        return bytes(out)
    f=Flow(data)
    actors=f.actors()
    for key, wanted in spec.get('guards',{}).items():
        e=f.event(int(key)); actual={'type':e['type']}
        if e['type']=='action':
            actual['action']=actors[e['actor']]['name']+'.'+actors[e['actor']]['actions'][e['action']]
        if e['type']=='subflow': actual.update(flowchart=e['flowchart'],entry=e['entry'])
        if 'next' in e: actual['next']=e['next']
        actual['params']=f.params(e.get('params',0))
        require(actual==wanted,'Event semantic guard failed: '+key)
    for ep, old in spec.get('entry_before',{}).items():
        require(f.entry_points()[ep][0]==old,'Entry point changed: '+ep)
    for ep, new in spec.get('entries',{}).items():
        require(new==65535 or 0<=new<f.n_events,'Invalid entry target')
        struct.pack_into('<H',out,f.entry_points()[ep][1],new)
    for key,new in spec.get('next',{}).items():
        e=f.event(int(key)); require('next_field' in e,'Not a next-bearing event')
        require(new==65535 or 0<=new<f.n_events,'Invalid next target')
        struct.pack_into('<H',out,e['next_field'],new)
    if spec.get('mido_start_step'):
        # The one Step01 string is the new-game Meet_DekuTree progression step.
        p=f.params(f.event(11)['params'])
        require(p['ChallengeName']=='Meet_DekuTree' and p['StepName']=='Step01','Opening quest changed')
        old=b'\x06\x00Step01\x00'; new=b'\x06\x00Step03\x00'
        require(data.count(old)==1,'Opening step string is shared/ambiguous')
        at=data.index(old); out[at:at+len(old)]=new
    require(len(out)==len(data),'Resource grew')
    return bytes(out)
