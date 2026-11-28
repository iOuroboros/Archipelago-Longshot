"""Static validation of first-item and chest presentation edits. No game execution."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import access_test as t
from reader import Reader
from evfl import Flow
from validate_qol import OFF,ON,paths,action_name

def run(root):
 r=Reader(root);checks=[]
 def ck(value,label):
  assert value,label
  checks.append(label)
 def raw(name):
  p=root/'EventFlow'/f'{name}.bfevfl.zs'
  if not p.exists():p=root/'Event/EventFlow'/p.name
  return r.decompress(p.read_bytes())
 def flow(outputs,name):
  return Flow(r.decompress(outputs[next(k for k in outputs if Path(k).name==name+'.bfevfl.zs')]))
 base,_,_=t.make_outputs(root,ON)
 for pickup,chest in [('on','off'),('off','on'),('on','on')]:
  out,_,_=t.make_outputs(root,{**ON,'quick_pickup':pickup,'quick_chests':chest})
  ck(all(out[k]==v for k,v in base.items()),f'{pickup}/{chest}: previous QoL resources unchanged')
  for key,data in out.items():
   if not key.endswith('.bfevfl.zs'):continue
   name=Path(key).name.removesuffix('.bfevfl.zs')
   ck(len(r.decompress(data))==len(raw(name)),f'{pickup}/{chest}: size retained {name}')
  f=flow(out,'GetPouchContent');old=Flow(raw('GetPouchContent'))
  for entry in f.entry_points():
   reachable=paths(f,entry)
   ck(not any(f.event(i)['type']=='action' and action_name(f,i)=='SystemTextNPC.EventTalk' for i in reachable),'no item text: '+entry)
   original=paths(old,entry)
   required={i for i in original if old.event(i)['type']=='action' and action_name(old,i)!='SystemTextNPC.EventTalk'}
   ck(required<=reachable,'non-text effects retained: '+entry)
  for e in old.events():
   ck(f.params(e.get('params',0))==old.params(e.get('params',0)),'message flow parameters retained: '+str(e['i']))
  ck(0 in paths(f,'GetPouchContentByActorNameForTreasureBox'),'native chest item grant reachable')
  if pickup=='on':
   f=flow(out,'Dm_SY_Get');reach=paths(f,'Default_Get')
   ck({7,9,10,11,14,16,183}<=reach,'pickup grant, capacity, bookkeeping, notification and tag handling retained')
   ck(not {136,156,93}&reach,'pickup pose and camera removed')
  if chest=='on':
   f=flow(out,'Dm_SY_Treasurebox');old=Flow(raw('Dm_SY_Treasurebox'))
   for entry in ['Success','SuccessForMiniGame']:
    p=paths(f,entry)
    ck({12,13,14,18,19,21,22,23,24,25,26,75,84,103}<=p,'big chest native rewards/open/cleanup: '+entry)
    ck(not {5,6,29,30,37,43,45,48,64}&p,'big chest cinematic and tutorials bypassed: '+entry)
   for i in [18,21,22,23,24,75,84,103,12,13,14]:
    ck(f.params(f.event(i).get('params',0))==old.params(old.event(i).get('params',0)),'big chest effect arguments unchanged: '+str(i))
   ck(f.event(18)['cases']==old.event(18)['cases'],'big chest capacity guard retained')
   ck(f.event(0)['cases'][1]==old.event(0)['cases'][1],'missing-starter fallback retained')
   for i in [2,39]:ck(f.params(f.event(i)['params'])['IsWaitEnd']['raw_u32']==0,'big chest animation nonblocking '+str(i))
   f=flow(out,'Dm_SY_TreasureboxSmall');old=Flow(raw('Dm_SY_TreasureboxSmall'))
   for entry in ['Success','Success_MidoHouse','SuccessForMiniGame']:
    p=paths(f,entry)
    ck({1,2,3,5,27,45,63,71,72,83,86,156}<=p,'small chest reward/open/cleanup: '+entry)
    ck(not {4,6,10,11,18,21,39,46,49,87,100,125,126}&p,'small chest pose/camera/tutorial bypassed: '+entry)
   ck(paths(f,'TrapOpen')==paths(old,'TrapOpen'),'trap event route unchanged')
   ck(f.event(5)['cases']==old.event(5)['cases'],'small chest capacity guard retained')
   for i in [31,32,43,1,2,3,45,86,63]:
    ck(f.params(f.event(i).get('params',0))==old.params(old.event(i).get('params',0)),'small chest arguments unchanged: '+str(i))
 # Off means no shared-item or chest overlay at all.
 out,_,_=t.make_outputs(root,{**OFF,'quick_pickup':'off','quick_chests':'off'})
 ck(not out,'all off emits no resources')
 return {'scope':'static only; runtime pending','checks_passed':len(checks),'checks':checks}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--romfs',type=Path,required=True);p.add_argument('--report',type=Path)
 a=p.parse_args();result=run(a.romfs)
 if a.report:a.report.write_text(json.dumps(result,indent=2)+'\n')
 print({k:v for k,v in result.items() if k!='checks'})
