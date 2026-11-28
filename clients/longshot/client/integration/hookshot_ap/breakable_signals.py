"""Add a saved observer to a breakable's existing puzzle controller."""
import hashlib
import struct
from pathlib import Path
from .access_contract import require
from .ainb_gate import add_input_plugs, rename_file, rename_module
from .fountain_ice_ai import _append_node

DONOR='Logic/KokiriForest_Common_Level_All_01_b11a.logic.module.ainb'


DONOR_SHA='a93c6262b7c99f3efec91025138aa8846175c2b36ad8a0eed94391a82d00f43e'


def instance_node(data, instance):
    from ainbedit import Layout,u32
    lay=Layout(data);matches=[]
    for i in range(lay.n_node):
        base,count=struct.unpack_from('<II',data,lay.body(i)+24)
        for j in range(base,base+count):
            off=lay.imm_tables[3]+12*j
            if lay.string(u32(data,off))=='InstanceName' and lay.string(u32(data,off+8))==instance:
                matches.append(i)
    return matches


def watch(data,donor,instance,signal,flag):
    from ainbedit import Layout,summary,u32,insert
    before=summary(data)
    indices=instance_node(data,instance)
    require(len(indices)==1,'Ambiguous actor observer '+instance)
    source=indices[0];outputs=before[source][2]['bool']
    require(signal in outputs and before[source][0] in ('ActorLogicSimpleActor','ActorLogicTree'),
            'Unknown breakable output '+instance)
    data,new=_append_node(data,donor,1,constants={'GameDataNameBool':flag},wires={'IsDrive':(source,outputs.index(signal))})
    data=add_input_plugs(data,new,['IsDrive'],source)
    lay=Layout(data)
    start=u32(data,0x4c);end=u32(data,0x5c)
    require(not u32(data,0x44) and start and end>=start and (end-start)%4==0,'Invalid query dependency table')
    ordinal=sum(bool(data[lay.node(i)+6]&1) for i in range(source))
    require(data[lay.node(source)+6]&1,'Breakable source is not a native query')
    data=bytearray(insert(data,end,struct.pack('<I',ordinal)))
    if start==end:struct.pack_into('<I',data,0x4c,start)
    lay=Layout(data)
    struct.pack_into('<HH',data,lay.node(new)+0x24,(end-start)//4,1)
    data=bytes(data);after=summary(data)
    require(after[:-1]==before and after[-1][0]=='TriggerGameDataSetBoolTrue' and
            after[-1][4]==[(source,'IsDrive')],'Original puzzle controller changed')
    return data


def patch_group(root,group,sensors,name,output,sizes,hashes):
    from ainbedit import Layout,summary
    from binascii import crc32
    donor=(root/DONOR).read_bytes()
    require(hashlib.sha256(donor).hexdigest()==DONOR_SHA,'Breakable observer donor changed')
    memo={}
    def source(base):
        path='Logic/'+base+'.ainb'
        raw=(root/path).read_bytes()
        hashes[path]=hashlib.sha256(raw).hexdigest()
        return path,raw
    original=Path(group['Logic']).name.removesuffix('.ain')
    def emit(label,original,raw,changed):
        private=label+('.logic.root' if original.endswith('.root') else '.logic.module')
        rel='Logic/'+private+'.ainb'
        budget=sizes[crc32(('Logic/'+original+'.ainb').encode())]
        require(rel not in output and not (root/rel).exists(),'Breakable controller filename collision')
        data=rename_file(changed,private)
        output[rel]=(data,budget+max(0,len(data)-len(raw))+65536)
        return private
    def compile_branch(base,sensors,label):
        _,raw=source(base);data=raw;nested={}
        for sensor,signal,flag in sensors:
            if '/' not in sensor:
                data=watch(data,donor,sensor,signal,flag)
                continue
            head,remaining=sensor.split('/',1)
            candidates=[]
            layout=Layout(raw)
            for index,node in enumerate(summary(raw)):
                if not raw[layout.node(index)+6]&2:continue
                module=node[0]
                if module not in memo:
                    child=root/('Logic/'+module+'.ainb')
                    memo[module]=child.read_bytes() if child.is_file() else b''
                if memo[module] and instance_node(memo[module],remaining):candidates.append((index,module))
            require(len(candidates)==1,'Ambiguous nested breakable '+sensor)
            nested.setdefault(candidates[0],[]).append((remaining,signal,flag))
        for (idx,module),entries in nested.items():
            sub=compile_branch(module,entries,label+'_'+str(idx))
            data=rename_module(data,idx,sub)
        return emit(label,base,raw,data)
    private=compile_branch(original,sensors,name)
    group['Logic']='Logic/Module/AP_Breakables/'+private+'.ain'


def place_pickup(data,source,row,name):
    """The original crate/tree remains addressable by every native puzzle reference."""
    from bymlw import U64
    number=int.from_bytes(hashlib.sha256((row['flag']+str(source['Hash'])).encode()).digest()[:8],'little')
    require(number and all(a['Hash']!=number for a in data['Actors']),'Signal pickup identity collision')
    pos=list(source['Translate'])
    pos[1]+=.4
    if row['category']=='tree':pos[0]+=1.8
    pos=list(struct.unpack('<3f',struct.pack('<3f',*pos)))
    which=source.get('Dynamic',{}).get('DefaultDungeonRoomIndex')
    actor=dict(Gyaml=name,Hash=U64(number),Phive={'Placement':{'ID':U64(number)}},
               Translate=pos,SRTHash=source['SRTHash'],
               Presence={'FlagName':row['flag']+'_Spawn','IsCheckLazy':False,'IsNegation':False})
    if which is not None:actor['Dynamic']={'DefaultDungeonRoomIndex':which}
    data['Actors'].append(actor)
    return number
