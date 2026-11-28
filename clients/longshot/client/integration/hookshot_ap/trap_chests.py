"""Private randomized trap chests retain the native ActorLogicTrapTreasureBox.

The original pack is untouched. Only two execution links (freeze effect and
attack) are redirected to an existing inert action in the private AI. Native
opening, spawn/appearance gates, attention and saved-open controllers remain.
These are offline-validated adapters; native gameplay still requires testing.
"""
import copy,hashlib,struct,binascii
from .access_contract import require

ORIGINAL='Obj_TBox_A_04'
PRIVATE_ACTOR='Obj_TBox_AP_Trap'
PACK='Pack/Actor/'+ORIGINAL+'.pack.zs'
PACK_SHA='178e9c3f7fba61333015b1b9d528a74962471cbc864f3ec2f07ca44281f76148'
LOGIC_SOURCES={
    'Logic/SpiritTemple_Level_Room_19_Prefab_c32c.logic.module.ainb':
        '1003ef1bf7e181f311cc4d35cae53911825239ca60161dda847c2499dd5ddc79',
    'Logic/GerudoTrainingGround_Level_Room_10_Prefab_8aa0.logic.module.ainb':
        '93b6ae739a9693a62a4884b472f80bb12183171a1cac5a48e10af2494c380c99',
    'Logic/Gimmick_TrapTreasureBox_Set_cbc2.logic.module.ainb':
        '770bb7a023821a6bfbfdab8fd4a64b5c41db282a79ee139a82fc2a7631561ab2',
}
TABLES={
 'RSDB/ActorInfo.Product.111.rstbl.byml.zs':'bb21c5dbc96aede9706d91d3cd181796058670afe3a0be4e18eaf1d6effa8c9a',
 'RSDB/GameActorInfo.Product.111.rstbl.byml.zs':'7bcfe97a92c4c6aa21d5d2810c41afa4fbe1625bf891a4602e170806a5c94397',
}


def trap_request(data,spec):
    actors=data['Actors']
    def one(identity):
        found=[a for a in actors if str(a['Hash'])==identity]
        require(len(found)==1,'Trap chest/controller missing or ambiguous')
        return found[0]
    a=one(spec['actor']);request=one(spec['request_actor'])
    require(a['Gyaml']==ORIGINAL and a.get('Dynamic',{}).get('DefaultDungeonRoomIndex')==spec['room'],
            'Trap chest class or room changed')
    require(request['Gyaml']=='EventRequestActor' and request.get('Dynamic',{}).get('RequestEventName')=='TrapTreasureBoxOpen',
            'Trap request event changed')
    pairs=[]
    for group in data.get('AiGroups',[]):
        if str(group.get('Hash'))!=spec['controller_group'] or group.get('Logic')!=spec['controller_logic']:continue
        refs=group.get('References',[])
        ch=[r for r in refs if str(r.get('Reference'))==spec['actor']]
        ev=[r for r in refs if str(r.get('Reference'))==spec['request_actor']]
        for c in ch:
            for e in ev:
                # Nested prefab paths distinguish several traps in one room.
                cp=c.get('Path',c.get('Id',''));ep=e.get('Path',e.get('Id',''))
                if cp.rpartition('/')[0]==ep.rpartition('/')[0]:pairs.append((c,e))
    require(len(pairs)==1,'Trap chest is not paired with this event controller')
    return request


def neutralize_ai(raw):
    """Suppress freeze breath and attack without touching any query wiring."""
    from ainb import Ainb
    from ainbedit import Layout,u32
    a=Ainb(raw);lay=Layout(raw)
    require(a.node(1)['name']=='OneShotXLinkSearchAndEmit' and
            a.node(5)['name']=='ExecuteSensorHitSetupAttack' and
            a.node(6)['name']=='ExecuteGenericDummyAction' and lay.links(6)[1]==0,
            'Trap attack graph changed')
    out=bytearray(raw);found=[]
    for i in range(lay.n_node):
        pairs,_=lay.links(i)
        for kind,(count,base) in enumerate(pairs):
            for j in range(base,base+count):
                off=u32(raw,lay.body(i)+0xa4+4*j);target=u32(raw,off)
                if target in (1,5):
                    require(kind==2 and (i,target) in ((3,5),(26,1)),'Unexpected trap attack dependency')
                    struct.pack_into('<I',out,off,6);found.append((i,target))
    require(sorted(found)==[(3,5),(26,1)],'Missing trap attack execution edges')
    return bytes(out)


def clone_actor(raw):
    from reader import parse_sarc
    from bymlw import loads,dumps
    from .native_resources import replace_pack_members
    from .ainb_gate import rename_file
    files=parse_sarc(raw)
    old_ai='AI/'+ORIGINAL+'.root.ainb';new_ai='AI/'+PRIVATE_ACTOR+'.root.ainb'
    old_info='AI/AIInfo/'+ORIGINAL+'.engine__actor__AIInfo.bgyml'
    new_info=old_info.replace(ORIGINAL,PRIVATE_ACTOR)
    old_actor='Actor/'+ORIGINAL+'.engine__actor__ActorParam.bgyml'
    new_actor=old_actor.replace(ORIGINAL,PRIVATE_ACTOR)
    info,im=loads(files[old_info]);actor,am=loads(files[old_actor])
    require(info['RootAIRef']=='Work/AI/Root/'+ORIGINAL+'.root.ain','Trap AI reference changed')
    require(actor['Components']['ActorLogicNodeRef'].endswith('/ActorLogicTrapTreasureBox.aidefn'),
            'Trap controller interface changed')
    info=copy.deepcopy(info);actor=copy.deepcopy(actor)
    info['RootAIRef']='Work/AI/Root/'+PRIVATE_ACTOR+'.root.ain'
    actor['Components']['AIInfoRef']='?'+new_info
    additions={new_ai:rename_file(neutralize_ai(files[old_ai]),PRIVATE_ACTOR+'.root'),
               new_info:dumps(info,**im),new_actor:dumps(actor,**am)}
    return replace_pack_members(raw,{},additions),{new_ai:old_ai,new_info:old_info,new_actor:old_actor}


def compile_actor(root,read,changes,growth,added,sizes,existing=()):
    from reader import parse_sarc
    from .shop_shelves import table_rows
    private_pack='Pack/Actor/'+PRIVATE_ACTOR+'.pack.zs'
    require(not (root/private_pack).exists() and private_pack not in changes and private_pack not in existing,
            'Private trap pack collision')
    for rel,sha in LOGIC_SOURCES.items():
        require(hashlib.sha256(read(rel,sha)).hexdigest()==sha,'Trap controller module already modified: '+rel)
    raw=read(PACK,PACK_SHA)
    require(hashlib.sha256(raw).hexdigest()==PACK_SHA,'Trap actor pack already modified')
    result,members=clone_actor(raw);rel=private_pack
    changes[rel]=result;files=parse_sarc(result)
    def budget(new,old,new_size,old_size):
        base=sizes.get(binascii.crc32(old.encode()))
        require(base is not None,'Missing original trap resource budget: '+old)
        added[new]=base+max(0,new_size-old_size)+65536
    budget(rel.removesuffix('.zs'),PACK.removesuffix('.zs'),len(result),len(raw))
    for new,old in members.items():budget(new,old,len(files[new]),len(files[old]))
    for rel,sha in TABLES.items():
        raw=read(rel,sha);changes[rel]=table_rows(raw,rel,[(PRIVATE_ACTOR,ORIGINAL,0)])
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
