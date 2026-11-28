"""One reward descriptor, shared event semantics; no network or save writes here."""
from .access_contract import require
from .collection_effects import with_initial_capacity

def emit_effect(effect,amount,tail,give,owned,dungeon):
    require(type(amount) is int and 1<=amount<=999,'Invalid scripted reward quantity')
    if effect is None:return tail
    if isinstance(effect,dict):return dungeon(effect,tail)
    if isinstance(effect,str):return with_initial_capacity(effect,give(effect,amount,tail),give,owned)
    require(isinstance(effect,list) and effect and amount==1,'Invalid progressive effect')
    entry=give(effect[0][1],1,tail)
    for i,(flag,actor) in enumerate(effect):
        yes=give(effect[i+1][1],1,tail) if i+1<len(effect) else tail
        entry=owned(flag,yes,entry)
    return entry
