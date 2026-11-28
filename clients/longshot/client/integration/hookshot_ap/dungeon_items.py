"""Address dungeon inventory by named saved structures, never current room.

Defaults initialize a NEW save; typed reward descriptors support local event,
pickup and purchase adapters. Runtime remote delivery still needs a transaction
with its AP receipt. MQ and native door behavior require separate validation.
"""
import copy
from .access_contract import require

DUNGEONS={
    'Great Deku Tree':('InsideTheDekuTree',0), "Dodongo's Cavern":('DodongoCavern',0),
    "Jabu-Jabu's Belly":('InsideJabuJabuBelly',0), 'Forest Temple':('ForestTemple',5),
    'Fire Temple':('FireTemple',8), 'Water Temple':('WaterTemple',6),
    'Spirit Temple':('SpiritTemple',5), 'Shadow Temple':('ShadowTemple',5),
    'Bottom of the Well':('BottomOfTheWell',3), 'Ice Cavern':('IceCavern',0),
    'Training Ground':('GerudoTrainingGround',9), 'Gerudo Fortress':('GerudoFortress',4),
    "Ganon's Castle":('InsideGanonCastle',2),
}
MAPS=tuple(DUNGEONS)[:10]
BOSSES=('Forest Temple','Fire Temple','Water Temple','Spirit Temple','Shadow Temple',"Ganon's Castle")


def reward(name):
    """One AP item, credited by saved field instead of the player's current room.

    Generic Item_Dungeon_* pouch grants credit the current dungeon and MUST NOT
    accompany this effect. Models are presentation donors only. Rings are not
    part of this world's supported reward pool.
    """
    if name.endswith(' Key Ring'):return None
    target=binding(name,1)
    if target is None:return None
    path,value=target
    field=path.rsplit('.',1)[1]
    writes=[dict(field=path,kind='Int' if field=='SmallKeyNum' else 'Bool',value=value)]
    if field=='SmallKeyNum':
        prefix=path.rsplit('.',1)[0]
        # Native acquisition (this build's f_832a3160) sets the first-key flag,
        # increments lifetime acquisitions, then increments spendable keys.
        # The flag is already true when a valid save has nonzero keys. Door
        # spending changes only SmallKeyNum, never the total or first-key flag.
        writes=[dict(field=prefix+'.IsGetSmallKeyOnce',kind='Bool',value=True),
                dict(field=prefix+'.SmallKeyTotalNum',kind='Int',value=1),*writes]
    return dict(dungeon_item=1,item=name,field=path,kind='Int' if field=='SmallKeyNum' else 'Bool',writes=writes,
                value=value,model='Item_Dungeon_'+{'SmallKeyNum':'SmallKey','IsGetBossKey':'BossKey',
                                                 'IsGetMap':'Map','IsGetCompass':'Compass'}[field])


def validate_reward(effect):
    if isinstance(effect, dict) and effect.get('item') == 'Ice Trap':
        from .ice_traps import descriptor
        require(effect == descriptor() and type(effect['writes'][0]['value']) is int,
                'Invalid ice trap reward descriptor')
        return effect
    require(isinstance(effect,dict) and type(effect.get('item')) is str and
            type(effect.get('dungeon_item')) is int and
            type(effect.get('value')) is (int if effect.get('kind')=='Int' else bool) and
            isinstance(effect.get('writes'),list) and all(isinstance(w,dict) and
                type(w.get('value')) is (int if w.get('kind')=='Int' else bool) for w in effect['writes']) and
            effect==reward(effect.get('item','')),
            'Invalid dungeon reward descriptor')
    return effect


def event_grant(ed,effect,setter,next_):
    """Use the native GameData action and typed parameter layout, with no pouch grant."""
    from .reward_events import clone_parameters
    effect=validate_reward(effect)
    template=setter.event(29);actor=setter.actors()[template['actor']]
    require(actor['name']=='GameDataActor' and actor['actions'][template['action']]=='EventTriggerSetGameDataBool',
            'Dungeon effect setter donor changed')
    ai=ed.system_actor(setter,'GameDataActor')
    for write in reversed(effect['writes']):
        action='EventTriggerAddOrSubGameDataInt' if write['kind']=='Int' else 'EventTriggerSetGameDataBool'
        next_=ed.add_action(ai,ed.member(ai,action),clone_parameters(ed,setter,template['params'],
            {'GameDataName':write['field'],'Value':write['value'],'Index':-1}),next_)
    return next_


def ai_grant(data,donor,effect):
    """Append a native one-shot action; caller must put it inside its receipt gate."""
    from .fountain_ice_ai import _append_node
    from ainb import Ainb
    effect=validate_reward(effect);nodes=[]
    for write in effect['writes']:
        index=11 if write['kind']=='Int' else 8
        expected='OneShotAddNonStructGameDataInt' if write['kind']=='Int' else 'OneShotSetNonStructGameDataBool'
        require(Ainb(donor).node(index)['name']==expected,'Dungeon effect AI donor changed')
        data,node=_append_node(data,donor,index,constants={'GameDataFullName':write['field'],
                             'GameDataIndex':-1,'Value':write['value']})
        nodes.append(node)
    return data,nodes


def binding(name,count):
    require(type(count) is int and 1<=count<=999,'Invalid dungeon item count')
    for suffix,field in [(' Small Key','SmallKeyNum'),(' Key Ring','SmallKeyNum'),
                          (' Boss Key','IsGetBossKey'),(' Compass','IsGetCompass'),(' Map','IsGetMap')]:
        if not name.endswith(suffix):continue
        dungeon=name[:-len(suffix)]
        if dungeon not in DUNGEONS:return None
        native,keys=DUNGEONS[dungeon]
        if suffix in (' Small Key',' Key Ring') and not keys:return None
        if suffix==' Boss Key' and dungeon not in BOSSES:return None
        if suffix in (' Compass',' Map') and dungeon not in MAPS:return None
        value=keys if suffix==' Key Ring' else count if suffix==' Small Key' else True
        require(suffix==' Small Key' or count==1,'Duplicate non-consumable dungeon starting item')
        return 'DungeonInfo.'+native+'.'+field,value
    return None


def starting_values(rows):
    result={};handled=[]
    for row in rows:
        item=binding(row['item'],row['count'])
        if item is None:continue
        path,value=item;handled.append(row['item'])
        # A ring covers the dungeon, not extra consumable grants on top of it.
        result[path]=max(result.get(path,0),value) if type(value) is int else value
        if path.endswith('.SmallKeyNum'):
            prefix=path.rsplit('.',1)[0]
            result[prefix+'.SmallKeyTotalNum']=result[path]
            result[prefix+'.IsGetSmallKeyOnce']=True
    return result,handled


def patch_defaults(data,values):
    from bymlw import loads,dumps
    from hashes import murmur3
    root,meta=loads(data);before=copy.deepcopy(root)
    def row(kind,name):
        found=[r for r in root['Data'][kind] if r['Hash']==murmur3(name.encode())]
        require(len(found)==1,'Missing or duplicate native dungeon field: '+name)
        return found[0]
    parent=row('Struct','DungeonInfo')
    for path,value in values.items():
        parts=path.split('.')
        require(len(parts)==3 and parts[0]=='DungeonInfo' and parts[1] in {v[0] for v in DUNGEONS.values()} and
                parts[2] in ('SmallKeyNum','SmallKeyTotalNum','IsGetSmallKeyOnce','IsGetMap','IsGetCompass','IsGetBossKey'),'Unknown dungeon field')
        _,dungeon,field=parts;kind='Int' if field in ('SmallKeyNum','SmallKeyTotalNum') else 'Bool'
        require(type(value) is (int if kind=='Int' else bool) and (kind!='Int' or 0<=value<=999),'Invalid dungeon default')
        structure=row('Struct','DungeonInfo.'+dungeon);target=row(kind,path)
        require([r['Value'] for r in parent['DefaultValue'] if r['Hash']==murmur3(dungeon.encode())]==[structure['Hash']],
                'Native dungeon parent reference changed')
        require([r['Value'] for r in structure['DefaultValue'] if r['Hash']==murmur3(field.encode())]==[target['Hash']],
                'Native dungeon inventory reference changed')
        require(target['SaveFileIndex']==0 and target['ResetTypeValue']==8 and
                target['DefaultValue']==(0 if kind=='Int' else False),'Dungeon inventory already modified or not saved')
        target['DefaultValue']=value
    out=dumps(root,**meta);decoded,_=loads(out)
    require(decoded==root,'Dungeon defaults roundtrip failed')
    for path in values:
        kind='Int' if path.endswith(('.SmallKeyNum','.SmallKeyTotalNum')) else 'Bool'
        h=murmur3(path.encode())
        next(r for r in decoded['Data'][kind] if r['Hash']==h)['DefaultValue']=0 if kind=='Int' else False
    require(decoded==before,'Unrelated dungeon or save state changed')
    return out
