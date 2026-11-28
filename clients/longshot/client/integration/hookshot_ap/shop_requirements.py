"""Use bag ownership, rather than a vanilla quest clear, for buying bombs.

The native bottle, seed, arrow, wallet, capacity and actual payment checks stay.
No sale can set an AP location receipt through this module.
"""
import struct
from .access_contract import require
from .bridge_conditions import threshold,append_expression

EXPRESSION='LongshotAP_ShopBombBag'
BAGS=tuple('IsGet.Item_BombBag_'+n for n in ('Small','Medium','Large'))
OLD='Get_StoneOfFire_IsCompleted_Exp'
CHECKS={187:[(0,172),(1,188)],327:[(0,71),(1,24)]}


def expression(data):return append_expression(data,EXPRESSION,threshold(BAGS,1),BAGS)


def patch_flow(data):
    from evfl import Flow
    f=Flow(data);strings=set()
    require(f.name=='DisplayShop','Wrong shop purchase flow')
    for index,cases in CHECKS.items():
        e=f.event(index)
        require(e['type']=='switch' and f.actors()[e['actor']]['queries'][e['query']]=='EventQueryIsGameDataBoolExp'
                and f.params(e['params'])=={'GameDataName':OLD} and
                [(v,n) for v,n,_ in e['cases']]==cases,'Native bomb purchase check changed')
        p=e['params'];require(struct.unpack_from('<H',data,p+2)[0]==1,'Unexpected shop query parameters')
        v=struct.unpack_from('<Q',data,p+16)[0];require(data[v]==5,'Expected literal shop requirement')
        strings.add(struct.unpack_from('<Q',data,v+16)[0])
    out=bytearray(data)
    for ptr in strings:
        require(f.s(ptr)==OLD and len(EXPRESSION)<=len(OLD),'Shop condition string changed')
        struct.pack_into('<H',out,ptr,len(EXPRESSION))
        out[ptr+2:ptr+2+len(OLD)]=EXPRESSION.encode()+bytes(len(OLD)-len(EXPRESSION))
    changed=Flow(bytes(out))
    require(changed.events()==f.events() and changed.entry_points()==f.entry_points(),
            'Shop payment/event wiring changed')
    for e in f.events():
        if 'params' not in e:continue
        expected={'GameDataName':EXPRESSION} if e['i'] in CHECKS else f.params(e['params'])
        require(changed.params(e['params'])==expected,'Unrelated shop purchase guard changed')
    return bytes(out)
