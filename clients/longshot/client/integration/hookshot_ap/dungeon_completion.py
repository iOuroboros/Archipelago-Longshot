"""Read saved completion states written by the eight original dungeon exits.

Boss deaths, heart containers and shuffled stones/medallions are not completion
receipts. These enums reach Complete in the native post-warp event chain.
"""
from .access_contract import require

# Native saved quest enum hashes, in the same order as SoH's dungeon_events.
DUNGEONS=(
    ('Get_StoneOfForest',2104978273,18),
    ('Get_StoneOfFire',268612710,31),
    ('Get_StoneOfWater',1539965606,53),
    ('SageOfForest',2841849034,4),
    ('SageOfFire',4004018924,75),
    ('SageOfWater',1443521711,78),
    ('SageOfSpirit',421043869,117),
    ('SageOfShadow',2056379349,235),
)
COMPLETE=1275749364


def terms():
    from bymlw import U64
    return [[[U64(1),U64(h)],[U64(2),U64(COMPLETE)]] for _,h,_ in DUNGEONS]


def validate_states(data):
    from bymlw import loads
    from hashes import murmur3
    root,_=loads(data);rows=root['Data']
    for (quest,h,_),expected in zip(DUNGEONS,terms()):
        expr=[r for r in rows['BoolExp'] if r['Hash']==murmur3((quest+'_IsCompleted_Exp').encode())]
        enums=[r for r in rows['Enum'] if r['Hash']==h]
        require(len(expr)==len(enums)==1,'Missing native dungeon completion state: '+quest)
        e=enums[0]
        require(expr[0]['Values']==expected and e['SaveFileIndex']==0 and e['ResetTypeValue']==8,
                'Dungeon completion semantics changed: '+quest)
        require(e['RawValues'][-1]=='Complete' and e['Values'][-1]==COMPLETE and
                e['DefaultValue']!=COMPLETE,'Dungeon completion default changed: '+quest)


def validate_exit_flow(data):
    from evfl import Flow
    f=Flow(data)
    require(f.name=='Dm_SY_BancChange_EscapeDungeon','Unexpected dungeon exit flow')
    for quest,_,index in DUNGEONS:
        event=f.event(index)
        require(event['type']=='action' and
                f.actors()[event['actor']]['actions'][event['action']]=='EventExecuteProgressChallengeStep',
                'Dungeon completion action changed')
        p=f.params(event['params'])
        require(p.get('ChallengeName')==quest and p.get('StepName')=='Complete',
                'Dungeon completion event changed: '+quest)
