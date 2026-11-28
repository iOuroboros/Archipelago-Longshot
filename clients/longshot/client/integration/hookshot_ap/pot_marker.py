"""Adapt the passed two-node marker template to a generic placed-pot death signal.

Borrow the game's ActorLogicSimpleActor type hash from the verified boss module.
The first three generic actor inputs already exist contiguously in the chest
template, as do the Dead/Logic_Alive outputs. Keep all binary offsets stable.
"""
import struct
from .chest_marker import make_module, require
from ainb import Ainb


def make_pot_module(template, simple_template, name, flag):
    raw = make_module(template,name,flag); src = Ainb(simple_template); a = Ainb(raw)
    generic = src.node(0)
    require(generic['name']=='ActorLogicSimpleActor', 'Generic actor template changed')
    node = a.node(0)
    require([i['name'] for i in node['inputs'][2:5]] == ['Logic_Create','Logic_Delete','RespawnTrigger'],
            'Shared generic actor inputs changed')
    out = bytearray(raw)
    struct.pack_into('<I',out,a.node_base+8,len(out)-a.strings)
    out += b'ActorLogicSimpleActor\0'
    out[a.node_base+12:a.node_base+16] = simple_template[src.node_base+12:src.node_base+16]
    body = struct.unpack_from('<I',raw,a.node_base+0x14)[0]
    # Bool input slice: old indices 2,3,4. Bool outputs: Dead, Logic_Alive.
    struct.pack_into('<4I',out,body+0x30+16,2,3,1,2)
    setter = a.node(1)['inputs'][1]
    require(setter['name']=='IsDrive' and setter['src']==(0,3), 'Marker trigger changed')
    struct.pack_into('<hh',out,setter['entry']+4,0,0)
    result=bytes(out); patched=Ainb(result)
    require(patched.node(0)['name']=='ActorLogicSimpleActor' and
            [i['name'] for i in patched.node(0)['inputs']]==['Logic_Create','Logic_Delete','RespawnTrigger'] and
            patched.node(0)['outputs']['bool']==['Dead','Logic_Alive'] and
            patched.node(1)['inputs'][1]['src']==(0,0), 'Pot marker verification failed')
    return result
