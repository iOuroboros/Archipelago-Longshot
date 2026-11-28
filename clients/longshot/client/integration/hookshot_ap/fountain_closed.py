"""Development-only closed fountain assets; native gameplay remains unverified."""
from .access_contract import require
from .fountain_access import patch_adult_anchors, LETTER_DELIVERED

ICE_PACK = 'Pack/Actor/Obj_RedIce_A_02.pack.zs'
GLOBAL_AI = 'Pack/AI.Global.Product.111.pack.zs'
ICE_ROOT = 'AI/Obj_RedIce_A_01.root.ainb'
ICE_ACTOR = 'Actor/Obj_RedIce_A_02.engine__actor__ActorParam.bgyml'
PRIVATE_AI = 'AI/AP_FountainIce.root.ainb'
PRIVATE_INFO = 'AI/AIInfo/AP_FountainIce.engine__actor__AIInfo.bgyml'
QUERY_DONOR = 'AI/BeforehandLoadEventForEscapeFromRanch.module.ainb'
WARP_DONOR = 'AI/ElevatorLiftMove.module.ainb'


def compile_closed(originals):
    """Build isolated changes without writing the originals or advancing quests."""
    from bymlw import loads,dumps
    from reader import parse_sarc
    from .native_resources import replace_pack_members
    from .fountain_ice_ai import patch_ice_ai
    child = loads(originals['Banc/ZoraDomain/ZoraDomain_Child_Static.bcett.byml.zs'])[0]
    king = next(a for a in child['Actors'] if a['Gyaml']=='Npc_Zora_KingZora_child')
    linked = {x['Dst'] for x in king['Links'] if x['Gyaml']=='Reference'}
    anchors = {a['Gyaml']:a for a in child['Actors'] if a['Hash'] in linked and a['Gyaml'] in ('AnchorAction1','AnchorAction2')}
    require(len(anchors)==2,'Missing child fountain anchor pair')
    require(anchors['AnchorAction1']['Rotate']==anchors['AnchorAction2']['Rotate'],
            'Child blocking anchor rotation differs')
    blocking=anchors['AnchorAction1']['Translate'];open_pos=anchors['AnchorAction2']['Translate']
    delta=[b-o for b,o in zip(blocking,open_pos)]
    changes={};growth={};added={};ice_positions=[]
    for age in ('Adult','Adult_Alternative'):
        rel='Banc/ZoraDomain/ZoraDomain_'+age+'_Static.bcett.byml.zs'
        actors=loads(originals[rel])[0]['Actors']
        ice=[a for a in actors if a['Gyaml']=='Obj_RedIce_A_02']
        require(len(ice)==1 and ice[0]['Phive']['Placement']['ID']==ice[0]['Hash'], 'King Zora ice identity changed')
        require(ice[0]['Presence']==dict(IsCheckLazy=False,IsNegation=True,FlagName='SageOfWater_IsCompleted_Exp'),
                'King Zora ice lifetime changed')
        ice_positions.append(ice[0]['Translate'])
        changes[rel]=patch_adult_anchors(originals[rel],blocking,anchors['AnchorAction1']['SRTHash'])
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(originals[rel])
    require(ice_positions[0]==ice_positions[1],'Adult map variants use different ice geometry')
    position=[x+d for x,d in zip(ice_positions[0],delta)]
    packed=parse_sarc(originals[ICE_PACK]);global_ai=parse_sarc(originals[GLOBAL_AI])
    actor,meta=loads(packed[ICE_ACTOR])
    require('AIInfoRef' not in actor['Components'],'Ice already has a private AI override')
    actor['Components']['AIInfoRef']='?'+PRIVATE_INFO
    actor_bytes=dumps(actor,**meta)
    additions={PRIVATE_INFO:dumps({'RootAIRef':'Work/AI/Root/AP_FountainIce.root.ain'}),
               PRIVATE_AI:patch_ice_ai(packed[ICE_ROOT],global_ai[QUERY_DONOR],global_ai[WARP_DONOR],
                                      position,LETTER_DELIVERED,'AP_FountainIce.root')}
    changes[ICE_PACK]=replace_pack_members(originals[ICE_PACK],{ICE_ACTOR:actor_bytes},additions)
    growth[ICE_PACK.removesuffix('.zs')]=len(changes[ICE_PACK])-len(originals[ICE_PACK])
    growth[ICE_ACTOR]=len(actor_bytes)-len(packed[ICE_ACTOR])
    added.update({n:len(d) for n,d in additions.items()})
    return changes,growth,added
