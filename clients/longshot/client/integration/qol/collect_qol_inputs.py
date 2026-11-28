"""Collect selected actor/schedule/animation configuration inputs, never the ROM or exe."""
import argparse,json,zipfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--game',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();root=(a.game/'romfs').resolve()
if not root.is_dir():p.error('Game romfs folder missing')
files=[];inventory=[]
for folder in ['Pack/Actor','Actor','AI','AISchedule','AS','ASParam','Component','GameParameter','Player']:
 base=root/folder
 if not base.is_dir():continue
 for path in base.rglob('*'):
  if not path.is_file():continue
  name=path.name.lower();relative=path.relative_to(root).as_posix()
  if any(s in name for s in ['dampe','player','crawl','bottle']):
   row={'path':relative,'bytes':path.stat().st_size};inventory.append(row)
   # Specific actor packs and named schedule/crawl/bottle config, not entire archives.
   exact=name in ('player.pack.zs','player.pack') or name.startswith('npc_hylia_dampe_001.')
   config=any(s in name for s in ['dampe','crawl','bottle']) and path.suffix in ('.zs','.bgyml','.gyml','.ainb','.byml','.json')
   if (exact or config) and path.stat().st_size<=25*1024*1024:files.append(path)
files=sorted(set(files))
if sum(p.stat().st_size for p in files)>100*1024*1024:p.error('Selected files exceed 100 MiB; send the file inventory instead')
a.output.parent.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(a.output,'w',zipfile.ZIP_DEFLATED) as z:
 z.writestr('inventory.json',json.dumps(inventory,indent=2))
 for f in files:z.write(f,'romfs/'+f.relative_to(root).as_posix())
print('Collected',len(files),'selected files into',a.output)
print('No game files were changed. Send this ZIP for Dampé schedule/crawl/bottle analysis.')
