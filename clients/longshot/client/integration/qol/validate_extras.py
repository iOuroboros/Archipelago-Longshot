"""Validate new QoL patches against exact original assets; no game execution."""
import sys,json,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import access_test as t
from reader import Reader
from ainb import Ainb
from evfl import Flow
from validate_qol import ON,paths

def run(root):
 r=Reader(root);passed=[]
 def ck(ok,label):
  assert ok,label
  passed.append(label)
 base,_,_=t.make_outputs(root,ON)
 settings={**ON,'dampe_hut':'open','waterfall':'always_open','bottle_recovery':'fast','quick_pickup':'on'}
 out,_,_=t.make_outputs(root,settings)
 ck(all(out[k]==v for k,v in base.items()),'all 41 previously working resources unchanged')
 for key,data in out.items():
  old=root/key
  if not old.is_file():old=root/'EventFlow'/Path(key).name
  ck(len(r.decompress(data))==len(r.decompress(old.read_bytes())),'size retained: '+key)
 def logic(outputs,name):return Ainb(r.decompress(outputs['Logic/'+name+'.logic.module.ainb']))
 def inp(a,node,name):return next(v for v in a.node(node)['inputs'] if v['name']==name)
 hut=logic(out,'Graveyard_Child_Prefab_789e');ck(inp(hut,4,'EnableOpen')['src']==(-1,0) and inp(hut,4,'EnableOpen')['value']==1,'hut door enabled')
 for mode in ['always_open','song_once']:
  result,_,_=t.make_outputs(root,{**settings,'waterfall':mode})
  water=logic(result,'ZoraRiver_Common_39bb')
  for node,key in [(7,'isOpen'),(9,'CreateOpenedWaterFall'),(9,'DeleteClosedWaterFall')]:
   v=inp(water,node,key)
   ck(v['src']==((-1,0) if mode=='always_open' else (0,0)),mode+': gate and visuals share opening condition '+key)
  ck(inp(water,0,'GameDataNameBool')['value']=='Zorariver_TheWaterfallsplits','song-once uses existing saved opening flag')
 def flow(name):return Flow(r.decompress(out[next(k for k in out if Path(k).name==name+'.bfevfl.zs')]))
 f=flow('Dm_SY_Get');reachable=paths(f,'Default_Get')
 ck(7 in reachable and 10 in reachable and 183 in reachable,'quick pickup retains grant, capacity expansion and magic branch')
 ck(not {136,156,93}&reachable,'loose pickup pose/camera skipped')
 ck(11 in reachable,'item-description bookkeeping call retained')
 message=flow('GetPouchContent')
 mp=paths(message,'OpenGetWindow')
 ck(80 in mp and 99 in mp,'first-acquisition marker and autosave caption retained')
 ck(not any(message.event(i)['type']=='action' and message.actors()[message.event(i)['actor']]['name']=='SystemTextNPC' for i in mp),'item-description text skipped')
 for name in ['Dm_SY_OutBottle','Dm_SY_OutBottleFairy']:
  f=flow(name);rawpath=root/'EventFlow'/f'{name}.bfevfl.zs'
  if not rawpath.exists():rawpath=root/'Event/EventFlow'/f'{name}.bfevfl.zs'
  old=Flow(r.decompress(rawpath.read_bytes()))
  ck(f.events()==old.events() and f.entry_points()==old.entry_points(),'all bottle links/actions retained: '+name)
  for e in f.events():
   if e['type']=='action':
    a=f.actors()[e['actor']]
    if a['actions'][e['action']]=='EventPlayerDrawnShieldAfterUseBottle':
     ck(f.params(e['params'])['IsImmediateDrawn']['raw_u32']==0x80000001,'immediate bottle recovery: '+name)
    else:ck(f.params(e['params'])==old.params(old.event(e['i'])['params']),'bottle effect parameters preserved: '+name+':'+str(e['i']))
 return {'scope':'static only, runtime pending','checks_passed':len(passed),'modified_files':len(out),'checks':passed}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--romfs',type=Path,required=True);p.add_argument('--report',type=Path)
 a=p.parse_args();report=run(a.romfs)
 if a.report:a.report.write_text(json.dumps(report,indent=2)+'\n')
 print({k:v for k,v in report.items() if k!='checks'})
