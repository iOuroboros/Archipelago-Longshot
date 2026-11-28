"""Read native location flags, without sending AP checks or changing the game."""
import argparse
import importlib.util
import json
from pathlib import Path

BUILD='e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348'
MIDO={'10831981390482426294':'A','4555665598794293658':'B','9725242744547055868':'C','12786193094758345086':'D'}

def snapshot(game, records):
    targets=[];seen=set()
    for row in records:
        key=row['actor_hash_u64']
        if not isinstance(key,str) or not key.isascii() or not key.isdecimal() or str(int(key))!=key or not 0<int(key)<2**64:
            raise ValueError('Invalid canonical actor key')
        if key in seen: raise ValueError('Duplicate actor key in selected catalogue')
        seen.add(key);targets.append(row)
    if not targets:raise ValueError('No location candidates selected')
    identity=None;frames=[];values=[]
    for start in range(0,len(targets),64):
        batch=targets[start:start+64]
        reply=game.request('oot_ap_read',flags64=[r['actor_hash_u64'] for r in batch])
        if not reply.get('ok'):raise RuntimeError(str(reply))
        if reply.get('build')!=BUILD or reply.get('ap_protocol')!=1 or 'flags64' not in reply.get('capabilities',[]):
            raise RuntimeError('The native64 bridge update is required for this exact build')
        current=reply.get('instance')
        if not isinstance(current,str) or not current:raise RuntimeError('Missing process identity')
        if identity is not None and identity!=current:raise RuntimeError('Game process changed during snapshot; discard mixed readings')
        identity=current
        flags=reply.get('flags64')
        if not isinstance(flags,list) or len(flags)!=len(batch) or any(type(v) is not int or v not in (-1,0,1) for v in flags):
            raise RuntimeError('Invalid native flag response')
        frames.append(reply.get('frame'))
        for r,v in zip(batch,flags):
            values.append({'candidate_id':r['candidate_id'],'actor_hash_u64':r['actor_hash_u64'],'category':r['category'],'areas':r['areas'],'value':v})
    return {'schema':1,'build':BUILD,'instance':identity,'batch_frames':frames,
            'note':'Read-only, non-atomic multi-batch snapshot. Do not load another save while sampling. Values are native flag bits, not validated AP completion events.',
            'values':values,'mido':{MIDO[v['actor_hash_u64']]:v['value'] for v in values if v['actor_hash_u64'] in MIDO},
            'summary':{kind:{'set':sum(v['category']==kind and v['value']==1 for v in values),'unset':sum(v['category']==kind and v['value']==0 for v in values),'unknown':sum(v['category']==kind and v['value']==-1 for v in values)} for kind in sorted({v['category'] for v in values})}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--catalogue',type=Path,required=True)
    p.add_argument('--pipe',default='hookshot-ap-test')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--category',action='append',choices=['chest','gold_skulltula','pot','grass','crate','loose_pickup_candidate','beehive'])
    a=p.parse_args();categories=set(a.category or ['chest','gold_skulltula'])
    data=json.loads(a.catalogue.read_text(encoding='utf-8'));rows=[r for r in data['candidates'] if r['category'] in categories]
    spec=importlib.util.spec_from_file_location('hookshot_ctl',Path(__file__).with_name('longshot_bridge.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    game=module.Bridge(a.pipe)
    try:result=snapshot(game,rows)
    finally:game.close()
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['instance','mido','summary','note']},indent=2))
if __name__=='__main__':main()
