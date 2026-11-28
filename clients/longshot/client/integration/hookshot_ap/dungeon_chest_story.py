"""Private copies of reviewed chest story wrappers; retain their continuations."""
import struct
from .access_contract import require
from .reward_events import editor_class, clone_parameters

SOURCES={
    'Get_StoneOfFire':('b42e4bdc4acc9881848ce0c0eb8fac86c9996c8265379eb99c8dfd3abe1bceb7',61,'Dm_SY_Treasurebox'),
    'SageOfForest':('4037f4608d6492a20ada18e3f0550349c563625eeac4daca8e063f706ab26efe',31,'Dm_SY_Treasurebox'),
    'SageOfWater_FocusGimmick':('fd3d46bfef218bb83b882df936f8e71f00179f890d7ac40b1268eb1fc41d6248',65,'Dm_SY_Treasurebox'),
    'SageOfShadow':('d8321dfc1db1293f55b6f7531615b17af95b1b35c9cf8b2f5db3914f72e12304',25,'Dm_SY_Treasurebox'),
    'BottomOfTheWell':('8d228d6f5d554ce7fd7af91f1d35471b284d8debaadd5aef3c7358514ec4f49c',3,'Dm_SY_Treasurebox'),
    'SageOfWater':('364765e1bfb96e12cfd23988f8e14fb2df0a7b53d0030f7170d3bebeaaa9d124',18,'Dm_SY_Treasurebox'),
    'SubEvent_GetIceArrow':('b94e5f567698ea3e51cb5f34b4d84ede20043059f848a93f89fddbc87414eb12',1,'Dm_SY_Treasurebox'),
    'Defeat_Ganon':('2dd27528d92118fea4e86c77a2cd68e210e4c0d0850ae183407191246a417577',400,'Dm_SY_Treasurebox'),
    'SageOfSpirit':('81e1297bdaa0d1e96e8881f4feaec454ce9e4ad052cfd25e7f9e3f53a09a2645',12,'Dm_SY_Treasurebox'),
    'NaviChat':('43e0cdd195059dbd8d67e47dd0a5c657a6c3ed7d2ad2edb93b0e8daef06d6afd',6,'Dm_SY_Treasurebox'),
    'ForestTemple_Gimmick':('ccf617f5717dddce511a8d23ad59c7d966fcee971d84dfc6fd4fa81ed60600ab',99,'Dm_SY_Treasurebox'),
    'InsideJabuJabuBelly_FocusGimmick':('0cd03975e8485db6ba86b6cb0f8986d4c262a8ff27352246d0e8dc131d229a26',140,'InsideJabuJabuBelly_GetCompass'),
    'Get_StoneOfForest':('3fc61e63acc64aef02d90d3713d2fdc2d1bd2dadd33b1ef4004394b238197c01',47,'Dm_SY_Treasurebox'),
}


# Distinct entry points in one native file need distinct chest transitions.
ENTRY_ROUTES={
    ('InsideJabuJabuBelly_FocusGimmick','InsideJabuJabuBelly_TreasureBoxWithRuto09'):(136,'Dm_SY_Treasurebox'),
    ('SageOfSpirit','SageOfSpirit_GetShield'):(61,'Dm_SY_Treasurebox'),
}


def route(source,event=None):
    return ENTRY_ROUTES.get((source,event),SOURCES[source][1:])


def rename(raw,name):
    from evfl import Flow
    oldname=Flow(raw).name
    require(len(name)==len(oldname),'Private event identity length changed')
    old=struct.pack('<H',len(oldname))+oldname.encode()+b'\0'
    new=struct.pack('<H',len(name))+name.encode()+b'\0'
    require(old in raw,'Missing private event identity')
    result=raw.replace(old,new)
    require(Flow(result).name==name,'Private event rename failed')
    return result


def patch_story(raw,name,target,*,event=None):
    from evfl import Flow
    source=Flow(raw).name
    require(source in SOURCES,'Unreviewed dungeon chest wrapper')
    if source=='Get_StoneOfForest':
        from .pilot_overlay import sword_wrapper
        if Flow(raw).event(47)['next']==88:raw=sword_wrapper(raw)
        else:require(Flow(raw).event(47)['next']==211,'Sword QoL continuation changed')
    ed=editor_class()(raw);f=ed.f;index,expected=route(source,event)
    old=f.event(index)
    require(old['type']=='action' and f.actors()[old['actor']]['name']=='EventSystemActor' and
        f.actors()[old['actor']]['actions'][old['action']]=='EventTransition' and
        f.params(old['params']).get('EventName')==expected,'Chest wrapper transition changed')
    replacement=ed.add_action(old['actor'],old['action'],clone_parameters(ed,f,old['params'],{'EventName':target}),old['next'])
    require(ed.redirect(index,replacement)>0,'Chest wrapper transition unreachable')
    result=rename(ed.build(),name)
    return result,dict(source=source,original=index,replacement=replacement,continuation=old['next'],target=target)
