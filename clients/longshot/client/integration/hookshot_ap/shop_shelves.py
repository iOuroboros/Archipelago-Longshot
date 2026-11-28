"""Bind generated stock to the actual shelf actors, retaining native item effects.

Each AP slot gets a private shelf actor/price. Native item identity is retained for
bottle/bag/equipment purchase checks and messages. Private resource paths prevent
same-item/different-price slots from overwriting each other's price definitions.
"""
import copy
from .access_contract import require
from .native_resources import replace_pack_members

TABLES=('RSDB/ActorInfo.Product.111.rstbl.byml.zs',
        'RSDB/GameActorInfo.Product.111.rstbl.byml.zs',
        'RSDB/PouchActorInfo.Product.111.rstbl.byml.zs')


def name_for(region,index):
    from .shop_stock import REGIONS
    require(region in REGIONS and type(index) is int and 0<=index<8,'Invalid shelf slot')
    return 'Shop_LongshotAP_%02d_%d'%(list(REGIONS).index(region),index+1)


def component(files,actor_path,key):
    from bymlw import loads
    seen=set()
    while actor_path in files and actor_path not in seen:
        seen.add(actor_path);root=loads(files[actor_path])[0]
        if key in root.get('Components',{}):return root['Components'][key].removeprefix('?')
        actor_path=root.get('$parent','').removeprefix('Work/').removesuffix('.gyml')+'.bgyml'
    raise ValueError('Missing inherited shop component: '+key)


def clone_shelf(raw,original,name,price):
    from reader import parse_sarc
    from bymlw import loads,dumps
    files=parse_sarc(raw);own='Actor/'+original+'.engine__actor__ActorParam.bgyml'
    require(own in files,'Missing original shelf actor')
    gpt=component(files,own,'GameParameterTableRef')
    old_price=component(files,gpt,'PriceParam')
    values,meta=loads(files[old_price]);values=copy.deepcopy(values);values['BuyingPrice']=price
    p='GameParameter/PriceParam/'+name+'.game__pouchcontent__PriceParam.bgyml'
    g='GameParameter/GameParameterTable/'+name+'.engine__actor__GameParameterTable.bgyml'
    a='Actor/'+name+'.engine__actor__ActorParam.bgyml'
    gp,gm=loads(files[gpt]);gp=copy.deepcopy(gp);gp.setdefault('Components',{})['PriceParam']='?'+p
    ar,am=loads(files[own]);ar=copy.deepcopy(ar);ar.setdefault('Components',{})['GameParameterTableRef']='?'+g
    additions={p:dumps(values,**meta),g:dumps(gp,**gm),a:dumps(ar,**am)}
    out=replace_pack_members(raw,{},additions)
    return out,{p:old_price,g:gpt,a:own}


def table_rows(raw,table,slots):
    from bymlw import loads,dumps
    root,meta=loads(raw);original=copy.deepcopy(root);index={r['__RowId']:r for r in root}
    require(len(index)==len(root),'Duplicate original shop table rows')
    for name,source,price in slots:
        require(source in index and name not in index,'Unknown/colliding private shelf row')
        row=copy.deepcopy(index[source]);row['__RowId']=name
        if table==TABLES[0]:
            # New actor inherits the same native identity, model and behavior.
            row['InstanceHeapSize']=type(row['InstanceHeapSize'])(int(row['InstanceHeapSize'])+65536)
        elif table==TABLES[2]:row['BuyingPrice']=price
        root.append(row);index[name]=row
    root.sort(key=lambda r:r['__RowId'].encode())
    result=dumps(root,**meta)
    decoded,_=loads(result)
    require(decoded==root,'Shelf table roundtrip failed')
    require([r for r in decoded if r['__RowId'] not in {s[0] for s in slots}]==original,
            'Shelf table changed existing effects or item names')
    return result


def patch_map(raw,groups):
    from bymlw import loads,dumps
    from .shop_stock import REGIONS
    d,meta=loads(raw);before=copy.deepcopy(d)
    lookup={actor:region for region,(_,actors) in REGIONS.items() for actor in actors}
    actors={a['Hash']:a for a in d['Actors']};changed={};vendors=[]
    for vendor in d['Actors']:
        if vendor['Gyaml'] not in lookup:continue
        region=lookup[vendor['Gyaml']]
        links=[link for link in vendor.get('Links',[]) if link['Name']=='ForSale']
        require(len(links)==8,'Expected eight native shelf links')
        slots=set()
        for link in links:
            a=actors.get(link['Dst']);require(a is not None and a['Gyaml'].startswith('Shop_'),'Missing shelf actor')
            i=a.get('Dynamic',{}).get('ShopItemIndex',0)
            require(type(i) is int and i in range(8) and i not in slots,'Invalid native shelf index')
            slots.add(i);name=name_for(region,i)
            require(a['Hash'] not in changed or changed[a['Hash']]==name,'Shelf shared between incompatible vendors')
            changed[a['Hash']]=name;a['Gyaml']=name
            presence=a.get('Presence')
            if presence and presence['FlagName']=='Market_Item_Bottle_TutorialEvent_Shop_Bottle_Insect_Appeared':
                # This one shelf otherwise remains absent until the vanilla bug tutorial.
                del a['Presence']
            elif presence:
                # Keep complementary early/late vendor copies mutually exclusive.
                require(presence['FlagName']=='Meet_DekuTree_IsAfter_Step02_Exp',
                        'Unresolved native shelf presence: '+presence['FlagName'])
        vendors.append(dict(actor=vendor['Gyaml'],hash=int(vendor['Hash']),region=region))
    out=dumps(d,**meta);require(loads(out)[0]==d,'Shelf map roundtrip failed')
    restored=copy.deepcopy(d);old={a['Hash']:a for a in before['Actors']}
    for a in restored['Actors']:
        if a['Hash'] in changed:
            a['Gyaml']=old[a['Hash']]['Gyaml']
            if 'Presence' in old[a['Hash']]:a['Presence']=old[a['Hash']]['Presence']
    require(restored==before,'Shelf patch changed unrelated actors, locations or logic')
    return out,vendors
