"""Receipt and grant routing on the token AI's actual pickup death reason.

The original token AI selects death reason 10 before updating its source's saved
flags. Breaking a pot or killing a spider never enters this private pickup graph.
Do not interpret graph validation as proof of crash-atomic native serialization.
"""
import struct
from .access_contract import require
from .fountain_ice_ai import _append_node
from .ainb_gate import rename_file
from .collection_effects import with_initial_capacity


def patch_collection(original,donor,query_donor,flag,intent,actor,filename,*,skulltula,amount=1,dungeon_donor=None,source_completion=None):
    from ainb import Ainb
    from ainbedit import Layout,u32,summary
    a=Ainb(original);lay=Layout(original)
    require(a.n_nodes==12 and a.node(9)['name']=='OneShotGoldTokenDeadAfter' and
            a.node(7)['name']=='ExecuteDeathSignalDeathProcedure','Token pickup lifecycle changed')
    p=u32(original,lay.body(5)+0xa4)
    require(u32(original,p)==8 and u32(original,p+12)==10,'Token collection reason changed')
    require(summary(original)[8][4]==[(9,''),(7,'')],'Token collection finalizer changed')
    d=Ainb(donor)
    require(d.node(121)['name']=='OneShotSetNonStructGameDataBool' and
            Ainb(query_donor).node(24)['name']=='QueryGetNonStructGameDataBool' and
            d.node(132)['name']=='OneShotAddOrRemovePouchContent','Pickup donor changed')
    data=original
    def append(index,**kwargs):
        nonlocal data
        data,n=_append_node(data,donor,index,**kwargs);return n
    def mark(name):return append(121,constants={'GameDataFullName':name,'GameDataIndex':-1,'Value':1})
    def seq(children):
        nonlocal data
        data,n=_append_node(data,original,8,children=tuple((i,'') for i in children));return n
    def guard(name,yes,no):
        nonlocal data
        data,q=_append_node(data,query_donor,24,constants={'GameDataFullName':name,'GameDataIndex':-1,'IsDirect':0})
        data,n=_append_node(data,original,2,wires={'Input':(q,0)},children=((yes,'True'),(no,'False')),selector=True)
        return n
    mark_intent=mark(intent);mark_done=mark(flag);grant=None
    finish=[9,7] if skulltula else [7]
    complete=seq(finish)
    native_mark=mark(source_completion) if source_completion else None
    tail=seq(([native_mark] if native_mark is not None else [])+[mark_done]+finish)
    def push(value,count,next_):
        g=append(132,constants={'Actor':'Work/Actor/'+value+'.engine__actor__ActorParam.gyml',
                        'Num':count,'IsEquipDirect':0,'IsGetEvent':0,'Reason':'Put'})
        return seq([g,next_])
    def give(value):
        return with_initial_capacity(value,push(value,amount,tail),push,guard)
    if isinstance(actor,dict):
        from .dungeon_items import ai_grant
        require(dungeon_donor is not None,'Dungeon pickup action donor missing')
        data,nodes=ai_grant(data,dungeon_donor,actor)
        grant=seq([*nodes,tail])
    elif isinstance(actor,str):grant=give(actor)
    elif isinstance(actor,list):
        require(actor,'Empty progressive pickup')
        grant=give(actor[0][1])
        for i,(owned,value) in enumerate(actor):
            yes=give(actor[i+1][1]) if i+1<len(actor) else tail
            grant=guard(owned,yes,grant)
    else:require(actor is None,'Unknown pickup reward effect')
    first=seq([mark_intent,grant if grant is not None else tail])
    # An already-started but incomplete transaction is not retried or reported.
    gate=guard(flag,complete,guard(intent,7,first))
    lay=Layout(data);p=u32(data,lay.body(5)+0xa4)
    out=bytearray(data);struct.pack_into('<I',out,p,gate)
    out=rename_file(bytes(out),filename)
    before,after=summary(original),summary(out)
    for i in range(12):
        if i==5:
            require(after[i][:4]==before[i][:4] and after[i][4][0]==(gate,'') and after[i][4][1:]==before[i][4][1:], 'Pickup death dispatch changed unexpectedly')
        else:require(after[i]==before[i],'Unrelated pickup AI changed')
    return out,dict(gate=gate,grant=grant,intent=mark_intent,receipt=mark_done,finish=finish,
                   collection_reason=10,source_completion=native_mark,original_nodes=12,runtime_verified=False)
