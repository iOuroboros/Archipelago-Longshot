"""Read-only generated collection check reporter; native pickups grant local items.

No ReceivedItems grants. Save rollback pauses reporting rather than replaying it.
A seed-specific profile/receipt namespace and single saved profile guard this pilot.
"""
import json,time
from pathlib import Path
from types import SimpleNamespace
from .forest import ForestSlice
from . import collection_data as d
from .core import BUILD

class CollectionClient(ForestSlice):
    registry = d

    def __init__(self,plan,directory,game):
        d.validate_plan(plan)
        self.data=SimpleNamespace(validate_plan=d.validate_plan,BY_ID=d.BY_ID,ITEMS=d.ITEMS,
                                  markers=d.markers,contract=lambda:plan['contract'])
        super().__init__(plan,directory,game)
        self.directory=Path(directory);self.status=self.directory/'collection-status.json'

    def acknowledge(self,ids):
        super().acknowledge(ids)
        if self.server_checked is not None:
            self.server_checked=sorted(set(self.server_checked)|set(ids))

    def saved_profile(self):
        paths=list((self.directory/'user/save').glob('*/slot_*/progress.sav'))
        profiles={p.parent.parent for p in paths}
        if len(profiles)!=1 or any(p.resolve()!=p.absolute() or not p.is_file() for p in paths):
            raise ValueError('Create/save one child game in this seed profile first. Do not import another save.')
        path=profiles.pop().relative_to(self.directory).as_posix()
        previous=self.journal.db.execute("SELECT value FROM meta WHERE key='collection/save-profile'").fetchone()
        if previous and previous[0]!=path:raise ValueError('Saved profile changed; reporting paused. Load the original seed save.')
        return path

    async def message(self,state,text,log):
        if self.last_state!=state:
            self.last_state=state;await log(text)

    async def before_checks(self,reply,log):
        return True

    async def collected(self,key,placement,item,log):
        self.notifications.add('check:'+str(key),item)
        await log('Checked: '+self.registry.BY_ID[key]['name']+'. Received '+item+' through the native reward.')

    async def tick(self,send,log):
        if not self.validated:return
        try:profile=self.saved_profile()
        except ValueError as e:
            await self.message('save',str(e),log);return
        requested=[]
        for key in self.ids:
            marker=self.markers[key]
            if marker['intent'] is not None:requested.append(marker['intent'])
            requested.append(marker['hash'])
        try:reply=await self.game.call('oot_ap_read',flags=requested,flags64=[])
        except Exception:
            await self.message('waiting','Collection checks wait for gameplay. AP stays connected.',log);return
        values=reply.get('flags')
        if (reply.get('ok') is not True or reply.get('build')!=BUILD or reply.get('ap_protocol')!=1 or
            not isinstance(reply.get('instance'),str) or not reply['instance'] or
            not isinstance(values,list) or len(values)!=len(requested) or
            any(type(x) is not int or x not in (0,1) for x in values)):
            await self.message('invalid','Collection fields unavailable; no checks sent.',log);return
        completed={};states={};pos=0
        for key in self.ids:
            has_intent=self.markers[key]['intent'] is not None
            intent=values[pos] if has_intent else None;pos+=int(has_intent)
            receipt=values[pos];pos+=1
            if has_intent and receipt and not intent:
                await self.message('inconsistent','Inconsistent collection receipt. Keep the save and report status; no checks sent.',log);return
            completed[key]=bool(receipt)
            states[self.registry.BY_ID[key]['name']]=dict(intent=intent,receipt=receipt)
        known={i for (i,) in self.journal.db.execute('SELECT id FROM checks')}|set(self.server_checked or [])
        if any(not completed[i] for i in known):
            await self.message('rollback','Save is older than recorded AP checks. Reporting paused; load the latest saved progress.',log);return
        if not await self.before_checks(reply,log):return
        with self.journal.db:
            self.journal.db.execute("INSERT OR IGNORE INTO meta VALUES ('collection/save-profile',?)",(profile,))
        self.last_state='ready'
        for key,done in completed.items():
            if not done or not self.journal.check(key):continue
            if key in (self.server_checked or []):
                self.journal.acknowledge_checks([key]);continue
            placement=next(r for r in self.plan['placements'] if r['location']==key)
            item=next(n for n,s in self.registry.ITEMS.items() if s['id']==placement['item'])
            await self.collected(key,placement,item,log)
        sample=dict(seed=self.plan['seed'],profile=profile,instance=reply['instance'],frame=reply.get('frame'),
                    checks=states,observed_at=time.time())
        tmp=self.status.with_suffix('.json.tmp');tmp.write_text(json.dumps(sample,indent=2)+'\n');tmp.replace(self.status)
        packet=self.journal.checks_packet()
        if packet and time.monotonic()-self.last_sent>=2:
            await send(packet);self.last_sent=time.monotonic()
