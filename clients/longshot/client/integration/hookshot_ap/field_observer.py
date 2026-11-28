"""Read-only collection observations, NOT AP location checks or durable game receipts."""
from .core import BUILD,stable_id
import time


def select_rows(catalog):
    if not isinstance(catalog,list):raise ValueError('Expected existing Check Finder catalog')
    rows=[r for r in catalog if r.get('category') in ('grass','pot') and 'KokiriForest' in r.get('areas',[])]
    if {r['category'] for r in rows}!={'grass','pot'}:raise ValueError('Kokiri Forest grass/pot candidates are missing')
    keys=[r['candidate_id'] for r in rows]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate candidate IDs')
    return rows


class Observer:
    def __init__(self,identity,rows,saved=None):
        self.rows={r['candidate_id']:r for r in rows}
        self.identity=identity
        if saved is not None:
            if not isinstance(saved,dict) or saved.get('schema')!=1 or saved.get('identity')!=identity or set(saved.get('locations',{}))!=set(self.rows):
                raise ValueError('Existing observation report belongs to a different seed/profile/catalog; keep it for review')
            for key,row in saved['locations'].items():
                expected=self.rows[key]
                if (row.get('category')!=expected['category'] or row.get('actor_hash_u64')!=expected['actor_hash_u64']
                    or row.get('candidate_ap_id')!=stable_id(key) or type(row.get('observed_once')) is not bool
                    or any(type(row.get(k)) is not int or row[k]<0 for k in ('activation_edges','reset_edges'))
                    or row['observed_once']!=(row['activation_edges']>0)):
                    raise ValueError('Invalid saved candidate observations')
            self.data=saved
        else:
            self.data={'schema':1,'identity':identity,'instance':None,'last_values':{},'snapshots':0,
                       'note':'Read-only polling observations; no AP LocationChecks or item grants. First sight and unknown flags are not collection evidence. Fast events may be missed.',
                       'locations':{key:{'category':r['category'],'actor_hash_u64':r['actor_hash_u64'],
                           'candidate_ap_id':stable_id(key),'mapped_flag':r.get('native_bool64') is not None,
                           'observed_once':False,'activation_edges':0,'reset_edges':0} for key,r in self.rows.items()}}
        # A new observer process must establish a fresh baseline even for the same
        # game instance: a gap in polling cannot establish when an item was taken.
        self.ready=False
        self.data.setdefault('timeline',[]);self.data.setdefault('timeline_dropped',0)

    def update(self,snapshot):
        if snapshot.get('build')!=BUILD or not isinstance(snapshot.get('instance'),str) or not snapshot['instance']:
            raise ValueError('Unsupported native snapshot identity')
        values=snapshot.get('values',[])
        if len(values)!=len(self.rows) or {r.get('candidate_id') for r in values}!=set(self.rows):
            raise ValueError('Snapshot candidates differ')
        current={};changes=[]
        for row in values:
            key=row['candidate_id'];expected=self.rows[key];value=row.get('value')
            if (type(value) is not int or value not in (-1,0,1) or row.get('category')!=expected['category']
                or row.get('actor_hash_u64')!=expected['actor_hash_u64']):raise ValueError('Invalid candidate flag response')
            current[key]=value
        same=self.ready and self.data['instance']==snapshot['instance']
        if same:
            for key,value in current.items():
                old=self.data['last_values'].get(key,-1);row=self.data['locations'][key]
                if old==0 and value==1:
                    row['activation_edges']+=1
                    first=not row['observed_once'];row['observed_once']=True
                    changes.append({'candidate_id':key,'event':'first_activation' if first else 'repeat_activation'})
                elif old==1 and value==0:
                    row['reset_edges']+=1;changes.append({'candidate_id':key,'event':'reset'})
        self.data.update(instance=snapshot['instance'],last_values=current,snapshots=self.data['snapshots']+1)
        if not same or changes:
            event={'time':time.time(),'instance':snapshot['instance'],'batch_frames':snapshot.get('batch_frames',[]),
                   'kind':'edges' if same else 'baseline','changes':changes}
            if not same:event['values']=current.copy()
            self.data['timeline'].append(event)
            if len(self.data['timeline'])>200:
                self.data['timeline_dropped']+=len(self.data['timeline'])-200
                self.data['timeline']=self.data['timeline'][-200:]
        self.ready=True
        return changes

    def summary(self):
        return {kind:{'candidates':sum(r['category']==kind for r in self.data['locations'].values()),
                      'observed_once':sum(r['category']==kind and r['observed_once'] for r in self.data['locations'].values()),
                      'repeat_activations':sum(max(0,r['activation_edges']-1) for r in self.data['locations'].values() if r['category']==kind),
                      'resets':sum(r['reset_edges'] for r in self.data['locations'].values() if r['category']==kind),
                      'unknown_now':sum(self.data['last_values'].get(k,-1)==-1 for k,r in self.data['locations'].items() if r['category']==kind)}
                for kind in ('grass','pot')}


class BoundFieldReader:
    """Read flags in the same RPC as the original seed's native binding/receipts."""
    def __init__(self,bridge,hashes):self.bridge=bridge;self.hashes=hashes
    def request(self,cmd,**fields):
        if cmd!='oot_ap_read':raise ValueError('Field watcher accepts read requests only')
        reply=self.bridge.request(cmd,**fields,flags=self.hashes)
        if reply.get('ok'):
            flags=reply.get('flags')
            if (not isinstance(flags,list) or len(flags)!=7 or any(type(v) is not int or v not in (0,1) for v in flags)
                or any(flags[i]!=1 for i in (0,1,2,4,5))):
                raise RuntimeError('Waiting for the bound save with both completed item receipts')
        return reply
