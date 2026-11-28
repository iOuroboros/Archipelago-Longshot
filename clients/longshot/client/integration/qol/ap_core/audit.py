"""Plan requested categories; no game mutation, server traffic or seed generation."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import Settings,plan
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--settings',type=Path,default=Path(__file__).with_name('settings.json'))
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();result=plan(json.loads(Path(__file__).with_name('catalog.json').read_text()),Settings(**json.loads(a.settings.read_text())))
a.output.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'planned_locations':len(result['locations']),'blocked_locations':len(result['blocked']),'missing_categories':result['missing_categories'],'trial_master_medals':result['trial_master_medals'],'live_ready':False,'report':str(a.output)},indent=2))
