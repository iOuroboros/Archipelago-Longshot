"""Private AP drop carriers and Skulltula drop chains; originals stay untouched.

The carrier retains native collision/hookshot behavior but has zero recovery and
no inventory stock. Its collection AI handles the reward, then the saved receipt.
Neutral-carrier pickup at full health and canonical actor resolution require an
in-game test before these development assets can be enabled.
"""
import copy
from .access_contract import require
from .native_resources import replace_pack_members
from .shop_shelves import component,TABLES
from .collectible_ai import patch_collection


def clone_pickup(raw,heart_raw,token_raw,donor,query_donor,source,name,row,dungeon_donor=None):
    from reader import parse_sarc
    from bymlw import loads,dumps
    files=parse_sarc(raw);heart=parse_sarc(heart_raw);token=parse_sarc(token_raw)
    additions={};allocations={}
    def clone(old,new,from_files,change):
        data,meta=loads(from_files[old]);change(data)
        additions[new]=dumps(data,**meta);allocations[new]=(old,len(from_files[old]))
    own='Actor/'+source+'.engine__actor__ActorParam.bgyml'
    hp='Actor/Obj_Heart.engine__actor__ActorParam.bgyml'
    pouch=component(heart,hp,'PouchContentRef');gpt=component(heart,hp,'GameParameterTableRef')
    cure=component(heart,gpt,'CureParam')
    pp='Component/PouchContentParam/'+name+'.game__component__PouchContentParam.bgyml'
    gp='GameParameter/GameParameterTable/'+name+'.engine__actor__GameParameterTable.bgyml'
    cp='GameParameter/CureParam/'+name+'.game__pouchcontent__CureParam.bgyml'
    ai='AI/'+name+'.root.ainb';info='AI/AIInfo/'+name+'.engine__actor__AIInfo.bgyml'
    def neutral(d):
        d.update(PouchActor='Work/Actor/'+name+'.engine__actor__ActorParam.gyml',
                 IsAutoSaveAfterPlayGet=False,PlayGetEventManyTimes=False,
                 IsNeedThirdGetCaption=False,EnableStock=False,IsPlayGetEventPouchMax=True)
    clone(pouch,pp,heart,neutral)
    clone(cure,cp,heart,lambda d:d.update(HitPointRecover=0))
    # Preserve the source's gameplay parameters, adding only the neutral cure.
    source_gpt=component(files,own,'GameParameterTableRef')
    clone(source_gpt,gp,files,lambda d:d.setdefault('Components',{}).update(CureParam='?'+cp))
    ai_original=token['AI/Item_Token_Gold.root.ainb']
    changed,route=patch_collection(ai_original,donor,query_donor,row['flag'],row['intent'],
                                  row['actor'],name+'.root',skulltula=row['category']=='gold_skulltula',
                                  amount=row.get('amount',1),dungeon_donor=dungeon_donor,source_completion=row.get('source_completion'))
    additions[ai]=changed;allocations[ai]=('AI/Item_Token_Gold.root.ainb',len(ai_original))
    oldinfo='AI/AIInfo/Item_Token_Gold.engine__actor__AIInfo.bgyml'
    clone(oldinfo,info,token,lambda d:d.update(RootAIRef='Work/AI/Root/'+name+'.root.ain'))
    def actor(d):d.setdefault('Components',{}).update(PouchContentRef='?'+pp,GameParameterTableRef='?'+gp,AIInfoRef='?'+info)
    clone(own,'Actor/'+name+'.engine__actor__ActorParam.bgyml',files,actor)
    # Copy donor support members only where identical shared files do not exist.
    # The private roots above refer to existing global/default parents, never to
    # new files under another archive's original member name.
    out=replace_pack_members(raw,{},additions)
    return out,allocations,route


def clone_skulltula(raw,name,pickup):
    from reader import parse_sarc
    from bymlw import loads,dumps
    files=parse_sarc(raw);additions={};allocations={}
    old='Enemy_Skulltula_Gold';own='Actor/'+old+'.engine__actor__ActorParam.bgyml'
    drop=component(files,own,'DropRef')
    paths=[(drop,'Component/DropParam/'+name+'.game__component__DropParam.bgyml'),
           ('Drop/DropTable/DropTable_Token_Gold.game__drop__DropTable.bgyml','Drop/DropTable/'+name+'.game__drop__DropTable.bgyml'),
           ('Drop/DropSubTable/DropTable_Token_Gold.game__drop__DropSubTable.bgyml','Drop/DropSubTable/'+name+'.game__drop__DropSubTable.bgyml'),
           (own,'Actor/'+name+'.engine__actor__ActorParam.bgyml')]
    for i,(old,new) in enumerate(paths):
        d,m=loads(files[old])
        if i==0:
            require(len(d['DropTableResourceList'])==1,'Skulltula drop table changed')
            d['DropTableResourceList']=['Work/'+paths[1][1].removesuffix('.bgyml')+'.gyml']
        elif i==1:
            require(len(d['SubTableList'])==1,'Skulltula drop subtable changed')
            d['SubTableList']=['Work/'+paths[2][1].removesuffix('.bgyml')+'.gyml']
        elif i==2:
            require(len(d['Items'])==1 and d['Items'][0]['DropActorName']=='Work/Actor/Obj_Token_Gold.engine__actor__ActorParam.gyml' and
                    d['Items'][0]['DropCreateCount']==1 and d['Items'][0]['DropProbability']==100,'Skulltula token drop changed')
            d['Items'][0]['DropActorName']='Work/Actor/'+pickup+'.engine__actor__ActorParam.gyml'
        else:d.setdefault('Components',{})['DropRef']='?'+paths[0][1]
        additions[new]=dumps(d,**m);allocations[new]=(old,len(files[old]))
    return replace_pack_members(raw,{},additions),allocations


def clone_table(raw,table,actors):
    from bymlw import loads,dumps
    rows,meta=loads(raw);before=copy.deepcopy(rows);lookup={r['__RowId']:r for r in rows}
    for name,source,carrier in actors:
        if table==TABLES[2] and not carrier:continue
        require(name not in lookup and source in lookup,'Collection actor table collision/missing source: '+table+' '+source)
        row=copy.deepcopy(lookup['Obj_Heart' if carrier and table==TABLES[2] else source]);row['__RowId']=name
        if table==TABLES[0]:
            row['InstanceHeapSize']=type(row['InstanceHeapSize'])(int(row['InstanceHeapSize'])+131072)
            if carrier:row['ActorName']=name
        if table==TABLES[2]:row.update(HitPointRecover=0,IsAutoSaveAfterGet=False,PouchSpecialDeal='NotPushToPouch',PouchStockable=False)
        rows.append(row);lookup[name]=row
    rows.sort(key=lambda r:r['__RowId'].encode());out=dumps(rows,**meta)
    require(loads(out)[0]==rows,'Collection actor table roundtrip failed')
    names={n for n,_,_ in actors}
    require([r for r in rows if r['__RowId'] not in names]==before,'Existing actor effects changed')
    return out
