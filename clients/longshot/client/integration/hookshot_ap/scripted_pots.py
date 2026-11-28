"""Keep a controlled pot's original map identity, controller and refill behavior."""
import struct
from .access_contract import require
from .ainb_gate import append_string, rename_file
from .fountain_ice_ai import _append_node
from .native_resources import replace_pack_members
from .shop_shelves import component

COW = 'Pack/Actor/Animal_Cow.pack.zs'
COW_SHA = 'db848ba708f15b2b947b65d61bfbba339466f5a84715f1ad329bc77b76df452c'


def stock_drop_ai(original, cow, query, flag, dynamic, name):
    from ainbedit import Layout, u32, summary
    lay = Layout(original)
    root = 0x74 + 20
    require(lay.n_cmd == 1 and lay.string(u32(original,0x74)) == 'Root'
            and struct.unpack_from('<H',original,root)[0] == 10, 'Unrecognized pot AI entry')
    before = summary(original)
    require(before[10][4] == [(14,''),(3,''),(15,''),(33,'')] and before[14][0]=='ExecutePot',
            'Unrecognized native pot behavior')
    data = original
    writers = []
    for key in ('Drop__DropActor','Drop__DropTable'):
        data, node = _append_node(data,cow,369,constants={'String':dynamic.get(key,'')})
        data, offset = append_string(data,key)
        lay = Layout(data)
        base,count = struct.unpack_from('<II',data,lay.body(node)+24)
        target = lay.imm_tables[3]+12*base
        require(count==1 and lay.string(u32(data,target))=='BlackboardKey' and
                lay.string(u32(data,target+8))=='LastASCommand','Native blackboard setter changed')
        data = bytearray(data)
        struct.pack_into('<I',data,target+8,offset)
        data = bytes(data)
        writers.append((node,''))
    data, restore = _append_node(data,original,10,children=writers)
    data, saved = _append_node(data,query,24,constants={'GameDataFullName':flag,'GameDataIndex':-1,'IsDirect':0})
    data, select = _append_node(data,original,4,wires={'Input':(saved,0)},
                                children=((restore,'True'),(2,'False')),selector=True)
    data, newroot = _append_node(data,original,10,children=((select,''),(10,'')))
    data = bytearray(data)
    lay = Layout(data)
    data[lay.node(10)+6] &= ~4
    data[lay.node(newroot)+6] |= 4
    struct.pack_into('<H',data,root,newroot)
    out = rename_file(bytes(data),name+'.root')
    require(summary(out)[:len(before)]==before,'Existing pot logic changed')
    return out


def clone_pot(raw, source, name, cow, query, flag, dynamic):
    from reader import parse_sarc
    from bymlw import loads,dumps
    files=parse_sarc(raw)
    own='Actor/'+source+'.engine__actor__ActorParam.bgyml'
    info=component(files,own,'AIInfoRef')
    require(info=='AI/AIInfo/Obj_Pot.engine__actor__AIInfo.bgyml','Unexpected pot AI descriptor')
    ai='AI/Obj_Pot.root.ainb'
    new_ai='AI/'+name+'.root.ainb'
    new_info='AI/AIInfo/'+name+'.engine__actor__AIInfo.bgyml'
    new_actor='Actor/'+name+'.engine__actor__ActorParam.bgyml'
    definition,fmt=loads(files[own])
    definition.setdefault('Components',{})['AIInfoRef']='?'+new_info
    descriptor,dfmt=loads(files[info])
    descriptor['RootAIRef']='Work/AI/Root/'+name+'.root.ain'
    changes={new_ai:stock_drop_ai(files[ai],cow,query,flag,dynamic,name),
             new_info:dumps(descriptor,**dfmt),new_actor:dumps(definition,**fmt)}
    allocations={new:(old,len(files[old])) for new,old in ((new_ai,ai),(new_info,info),(new_actor,own))}
    return replace_pack_members(raw,{},changes),allocations,{}
