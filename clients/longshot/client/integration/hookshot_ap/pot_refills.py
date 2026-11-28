"""After an AP receipt, make a separate vanilla pot eligible for native spawning."""
import copy
import hashlib
from .access_contract import require


GRASS={'Obj_Plant_Grass_A_01','Obj_Plant_Grass_A_03','Obj_Plant_Grass_A_01_Respawn'}
TREES={'Obj_Tree_A_01','Obj_Gerudo_PalmTree_A_01'}
SOURCES=GRASS|TREES|{f'Obj_Pot_A_{i:02}' for i in range(1,9)}|{'Obj_Kokiri_Beehive_A_01','Obj_Plant_Grass_A_01','Obj_BrokenBox_A_01','Obj_BrokenBox_A_01_Dream','Obj_Tree_A_01'}

def validate_source(original):
    require(original.get('Gyaml') in SOURCES and 'Presence' not in original,
            'Unreviewed refill pot')
    allowed_links=set()
    if original['Gyaml'] in GRASS:
        links=original.get('Links',[])
        require(len(links)==1 and links[0]==dict(Src=original['Hash'],Dst=links[0]['Dst'],Gyaml='Reference',Name='Reference'),
                'Unsupported grass regrowth linkage')
        allowed_links={'Links'}
    if original['Gyaml']=='Obj_Gerudo_PalmTree_A_01':
        links=original.get('Links',[])
        require(len(links) in (1,2) and all(link==dict(Src=original['Hash'],Dst=link.get('Dst'),Gyaml='Reference',Name='Reference') for link in links),'Unexpected palm fruit links')
        allowed_links={'Links'}
    if original.get('Hash')==7569958918344529585:
        expected=dict(Src=original['Hash'],Dst=11741935678639653889,Gyaml='Reference',Name='Reference')
        require(original.get('Links')==[expected],'Fire Keese pot supply-reset link changed')
        allowed_links={'Links'}
    require(set(original)-allowed_links<= {'Dynamic','Gyaml','Hash','Phive','Rotate','SRTHash','Translate','Scale','IsPhysicsStable'},
            'Linked/extended pot requires a reviewed refill mapping')
    require(original.get('Phive')=={'Placement':{'ID':original['Hash']}},'Pot physics identity differs')


def reward_source(original,pickup):
    validate_source(original)
    require(isinstance(pickup,str) and pickup.startswith(('AP_','Obj_LongshotAP_')),'Invalid private pickup')
    result=copy.deepcopy(original);dynamic=result.setdefault('Dynamic',{})
    require('Drop__DropTableOverWrite' not in dynamic,'Unreviewed live drop override')
    if 'Drop__DropTable' in dynamic:dynamic['Drop__DropTable']='None'
    dynamic['Drop__DropActor']=pickup
    return result


def fallback_pot(original,flag,used):
    validate_source(original)
    value=int.from_bytes(hashlib.sha256(('LongshotAP/refill/'+flag+'/'+str(original['Hash'])).encode()).digest()[:8],'little')
    require(value and value not in used,'Refill actor hash collision')
    result=copy.deepcopy(original)
    result['Hash']=type(original['Hash'])(value)
    result['Phive']['Placement']['ID']=type(original['Phive']['Placement']['ID'])(value)
    for link in result.get('Links',[]):link['Src']=result['Hash']
    result['Presence']=dict(FlagName=flag,IsCheckLazy=False,IsNegation=False)
    used.add(value)
    return result
