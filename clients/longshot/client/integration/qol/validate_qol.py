"""Validate patches against your local original assets without launching/writing the game.
Usage: python -I validate_qol.py --romfs PATH [--report PATH]
This proves structure and retained calls, NOT game runtime behavior.
"""
import argparse,copy,hashlib,itertools,json,struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import access_test as t
from qol_patches import apply_spec,MIDO
from reader import Reader,Byml
from evfl import Flow
from ainb import Ainb

OFF=dict(forest_exit='vanilla',door_of_time='vanilla',deku_tree='vanilla',mido='off',intro='off',age_travel='off',temple_scenes='off',fairy_ocarina='off',owls='off',shield_tutorial='off',shield_purchase='off',rooftop_fairy='off',castle_reveal='off')
ON=dict(forest_exit='open',door_of_time='open',deku_tree='open_skip_intro',mido='on',intro='on',age_travel='on',temple_scenes='on',fairy_ocarina='on',owls='all',shield_tutorial='on',shield_purchase='on',rooftop_fairy='on',castle_reveal='on')

def paths(f,entry):
    """Reachability inside one flow, including called local entries and fork joins."""
    todo=[f.entry_points()[entry][0]];seen=set()
    while todo:
        i=todo.pop()
        if i==65535 or i in seen:continue
        assert 0<=i<f.n_events, ('bad event reference',entry,i)
        seen.add(i);e=f.event(i)
        assert isinstance(e['type'],str), ('unparsed reachable opcode',entry,i,e['type'])
        if 'next' in e:todo.append(e['next'])
        if e['type']=='switch':todo.extend(n for _,n,_ in e['cases'])
        if e['type']=='fork':todo.extend([e['join']]+[n for n,_ in e['forks']])
        if e['type']=='subflow' and (not e['flowchart'] or e['flowchart']==f.name):
            assert e['entry'] in f.entry_points(), e
            todo.append(f.entry_points()[e['entry']][0])
    return seen

def action_name(f,i):
    e=f.event(i);a=f.actors()[e['actor']]
    return a['name']+'.'+a['actions'][e['action']]

def run(root):
    reader=Reader(root); checks=[]
    def check(ok,name):
        assert ok,name
        checks.append(name)
    original={}
    def raw(rel):
        p=root/rel
        if not p.is_file() and rel.startswith('Event/EventFlow/'):
            p=root/'EventFlow'/Path(rel).name
        if str(p) not in original:original[str(p)]=reader.decompress(p.read_bytes())
        return original[str(p)]
    def event(name, outputs):
        key=next(k for k in outputs if Path(k).name==name+'.bfevfl.zs')
        return Flow(reader.decompress(outputs[key]))
    outputs,inputs,flags=t.make_outputs(root,ON)
    for rel,data in outputs.items():
        changed=reader.decompress(data);base=raw(rel)
        check(len(changed)==len(base),'same decompressed size: '+rel)
        if rel.endswith('.ainb'):Ainb(changed)
        if '.byml' in rel:Byml(changed)
    gdrel=next(k for k in outputs if k.startswith('GameData/'))
    expected=copy.deepcopy(Byml(raw(gdrel)).root)
    for rec in expected['Data']['Bool']:
        for name,value in flags.items():
            if rec['Hash']==t.murmur3(name.encode()):rec['DefaultValue']=value
    check(Byml(reader.decompress(outputs[gdrel])).root==expected,'only selected Bool defaults changed; no item/boss flags granted')
    # Preserve known working resources exactly under added options.
    baseline,_,_=t.make_outputs(root,{**OFF,**{k:ON[k] for k in ['forest_exit','door_of_time','deku_tree']}})
    for rel,data in baseline.items():
        if not rel.startswith('GameData/'):
            check(data==outputs[rel],'working access resource unchanged: '+rel)
    # First draw still selects between repeat and original first-time progression.
    door=event('DoorOfTime',outputs)
    check(door.event(8)['cases']==Flow(raw('Event/EventFlow/DoorOfTime.bfevfl.zs')).event(8)['cases'],'first/repeat sword discriminator retained')
    check(door.event(57)['next']==45 and door.event(45)['entry']=='ReplaceEquipmentForEraChange' and door.event(45)['next']==49 and door.event(49)['next']==112,'first draw grants sword then equipment/age/map changes')
    check(door.params(door.event(57)['params'])['Actor']=='Weapon_Sword_Master','actual first sword grant retained')
    check(door.event(150)['next']==57,'skip wait leads to sword grant')
    check(door.event(109)['next']==47 and door.event(47)['next']==44 and door.event(44)['next']==48 and door.event(48)['next']==41,'medallion transition, adult map, recovery and DoorOfTime completion retained')
    medal=event('Dm_SageRoom_0005',outputs); p=paths(medal,'EntryPoint0')
    check(p=={50,182,325},'medallion path contains one reward call and equipment restoration only')
    e=medal.event(182)
    check(e['flowchart']=='GetPouchContent' and e['entry']=='GetPouchContentByActorName' and medal.params(e['params'])=={'ActorName':'Item_Medal_Light'},'medallion uses native inventory-grant subflow')
    ocarina=event('Dm_Kokiri_0155',outputs)
    check(paths(ocarina,'EntryPoint0')=={51},'one Fairy Ocarina grant, no skipped dialogue reachable')
    check(ocarina.params(ocarina.event(51)['params'])==Flow(raw('Event/EventFlow/Dm_Kokiri_0155.bfevfl.zs')).params(Flow(raw('Event/EventFlow/Dm_Kokiri_0155.bfevfl.zs')).event(51)['params']),'Fairy Ocarina item/count/options unchanged')
    allsage=event('AllSage',outputs)
    p=paths(allsage,'Market_Adult_AllSage_Start')
    check({14,16,26,85,15,8,9}==p,'first adult progression retained without Sheik introduction movie')
    check(allsage.params(allsage.event(15)['params'])['ChallengeName']=='SageOfLight','Light Sage completion remains after reward')
    for name,entry in [('Market_Adult_Field_AdultToChild','Market_Adult_Field_AdultToChild'),('Market_Child_Field_ChildToAdult','Market_Child_Field_ChildToAdult')]:
        f=event(name,outputs); p=paths(f,entry)
        check(3 in p and 1 in p and 0 in p and 2 not in p,'repeat age path preserves equipment/age/map, skips film: '+name)
    for name in ['Dm_TimeTemple_0075','Dm_TimeTemple_0085','Dm_TimeTemple_0088','Dm_TimeTemple_0055']:
        f=event(name,outputs);p=paths(f,'EntryPoint0')
        check(not any(f.event(i)['type']=='action' and action_name(f,i).endswith('.EventTalk') for i in p),'no dialogue reachable: '+name)
    adult=Ainb(reader.decompress(outputs['Logic/Market_Adult_Prefab_89da.logic.module.ainb']))
    inp=next(p for p in adult.node(2)['inputs'] if p['name']=='Logic_Delete')
    check(inp['src']==(-1,0) and inp['value']==0,'adult pedestal survives without Forest Temple completion')
    rel='Banc/Market/Market_Adult_Static.bcett.byml.zs'
    expected=copy.deepcopy(Byml(raw(rel)).root)
    ids={2669233513522124871,3082534610608980032,9054844105649494018}
    for a in expected['Actors']:
        if a['Hash'] in ids:a['Translate'][2]=-30.0
    check(Byml(reader.decompress(outputs[rel])).root==expected,'only Temple Sheik and two linked anchors moved; later event actors retained')
    shop=event('Npc_Kokiri_001_Shop_Child',outputs)
    check(shop.event(69)['next']==3 and shop.event(3)['next']==6 and shop.event(6)['next']==7,'shield tutorial bypass retains bought flag and cleanup')
    before=Flow(raw('Event/EventFlow/Npc_Kokiri_001_Shop_Child.bfevfl.zs'))
    check([e for e in before.events() if e['type']=='subflow' and e['flowchart']=='DisplayShop']==[e for e in shop.events() if e['type']=='subflow' and e['flowchart']=='DisplayShop'],'shop purchasing calls untouched')
    check(shop.event(16)['next']==14,'shop setup routes to normal purchase menu instead of story gift branch')
    check(before.event(14)==shop.event(14) and before.event(31)==shop.event(31),'normal shop arrival and native purchase call unchanged')
    check(all(before.event(i)==shop.event(i) for i in range(shop.n_events) if i not in (16,69)), 'only shop gift-entry and lesson-entry links changed; prices/items untouched')
    roof=event('Npc_Kokiri_011_Child',outputs)
    for ep in ['KokiriForest_Kokiri_011_StopInFrontOfShop_00','BefoerStopInFrontOfShop_Talk']:
        check(paths(roof,ep)=={49,50,51,67},'rooftop tutorial ends with persistent completion flags: '+ep)
    check(roof.event(85)['next']==67 and roof.event(111)['next']==67,'optional first fairy introductions bypass their dialogue')
    check(all(flags[k] for k in ['KokiriForest_Kokiri_011_StopInFrontOfShop_00','Area_InterestDisplay_01','HaveTalked_Special.Npc_Kokiri_011_Child_Talk_Event1']), 'fresh saves start with rooftop tutorial complete')
    castle=event('Dm_GanonCastle_0000',outputs)
    check(paths(castle,'EntryPoint0')=={64,43,68,12,42,0},'castle reveal retains only final placement, Navi, banner, fade and camera handoff')
    check(all(castle.event(i)['type']=='action' and not any(w in action_name(castle,i) for w in ['GameData','Pouch','EventTalk','EventWait']) for i in paths(castle,'EntryPoint0')), 'castle reveal grants no progression, items or victory')
    check(castle.params(castle.event(64)['params'])==Flow(raw('Event/EventFlow/Dm_GanonCastle_0000.bfevfl.zs')).params(Flow(raw('Event/EventFlow/Dm_GanonCastle_0000.bfevfl.zs')).event(64)['params']), 'castle final player position preserved exactly')
    opening=event('OpeningEvent',outputs)
    check(opening.params(opening.event(11)['params'])['StepName']=='Step03','Mido open starts at post-equipment-gate step')
    check(0 not in paths(opening,'Opening_Introduction') and 11 in paths(opening,'Opening_Introduction') and 4 in paths(opening,'Opening_Introduction'),'wake scene skipped; quest and autosave retained')
    check(7 not in paths(opening,'Opening_LoadingKokiriForest') and 14 in paths(opening,'Opening_LoadingKokiriForest'),'prologue skipped; map loading wait retained')
    # Every owl flow rewrite keeps only the reviewed short chain; no internal shot calls survive.
    specs=json.loads((t.HERE/'qol-event-patches.json').read_text())
    for group in ['owl_talks','owl_rides']:
        for filename,s in specs[group].items():
            if s.get('timeline'):continue
            f=event(filename.split('.')[0],outputs)
            for ep in s['entries']:
                p=paths(f,ep)
                check(all(f.event(i)['type']=='action' for i in p),'owl short path is a terminating action chain: '+filename+'::'+ep)
                check(not any(action_name(f,i).endswith('.EventTalk') for i in p),'owl lecture removed: '+filename+'::'+ep)
    lake=event('Dm_LakeHrl_0011',outputs);p=paths(lake,'EntryPoint0')
    check({49,35,36,48,37,23}.issubset(p),'Lake ride retains source warp, terrain wait, actor load and landing warp')
    check('Dm_DeathMtTrail_0035'==Flow(raw('Event/EventFlow/Npc_Kaepora_DeathMountainTrail.bfevfl.zs')).params(Flow(raw('Event/EventFlow/Npc_Kaepora_DeathMountainTrail.bfevfl.zs')).event(52)['params'])['BootEventName'],'Mountain ride destination wrapper unchanged')
    # Profiles: vanilla, all, every toggle alone, every toggle disabled, talks-only, mixed.
    matrix=[OFF,ON,{**ON,'owls':'talks'}]
    matrix += [{**OFF,k:v} for k,v in ON.items()]
    matrix += [{**ON,k:v} for k,v in OFF.items()]
    for i,settings in enumerate(matrix):
        files,_,_=t.make_outputs(root,settings)
        check(all(len(reader.decompress(data))==len(raw(rel)) for rel,data in files.items()),f'profile {i}: composes without growth or guard failure')
        if settings==OFF:check(files=={},'vanilla preset produces no modified assets')
    check(len(json.loads((t.HERE/'native-locations.json').read_text())['candidates'])==321,'existing 321-location catalogue retained')
    return {'scope':'Static original-asset validation only; game runtime NOT tested', 'build':t.BUILD,
            'profiles':len(matrix),'all_on_modified_files':len(outputs),'checks_passed':len(checks),'checks':checks,
            'live_tests_required':['fresh save prologue/Saria/Mido without equipment','Fairy Ocarina received once','shop: no shield given on talk, no purchase without rupees, paid purchase deducts price, no shield lesson',
                                   'rooftop fairy tutorial skipped on fresh and existing saves', 'adult castle reveal: immediate return of control, correct fade/camera/position',
                                   'first sword + Light Medallion once','child/adult repeat before Forest Temple','later Prelude event and alternate swords/gauntlets',
                                   'all owl encounters, both rides and arrival/control','save/reload and unchanged existing access checks']}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--romfs',type=Path,required=True);ap.add_argument('--report',type=Path)
    args=ap.parse_args(); result=run(args.romfs)
    if args.report:args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='checks'},indent=2))
