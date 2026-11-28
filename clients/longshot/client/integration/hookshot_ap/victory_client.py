"""Native victory observer for an isolated goal-only validation profile.

No LocationChecks, item grants or DeathLink. The full-world reward capability
gate remains closed; this observer tests the selected victory contract only.
"""
import json
from pathlib import Path
from .access_contract import BUILD, digest, require
from .core import Journal
from .remote import RemotePilot
from .victory_contract import validate, observed
from .victory_reporter import VictoryReporter


def marker_names(plan):
    validate(plan)
    prefix = 'LongshotAP_Victory_' + digest(plan)[:32] + '_'
    return [prefix+'Bound'] + [prefix+str(i)+'_'+s for i in range(2) for s in ('Intent','Receipt','Sword')]


def hashes(names):
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    result = [murmur3(n.encode()) for n in names]
    require(all(result) and len(result)==len(set(result)), 'Victory marker hash collision')
    return result


class VictoryClient:
    items_handling = 0
    ready_message = 'Victory-only profile verified. Vanilla rewards; no AP item delivery or location checks. Connection stays active in menus.'
    # Reuse the tested profile discovery, durable binding state and explicit
    # /bind command. No receiving/delivery queue is created in this client.
    meta = RemotePilot.meta
    put_meta = RemotePilot.put_meta
    save_path = RemotePilot.save_path
    message = RemotePilot.message
    _call_remote = RemotePilot.call_remote

    def __init__(self, plan, directory, game):
        require(plan.get('game')=='Longshot (Full Logic Development)' and plan.get('schema')==1 and
                plan.get('native_installable') is False,'Choose a generated full-world development plan')
        self.spec=validate(plan); self.plan=plan; self.directory=Path(directory); self.game=game
        self.hashes=hashes(marker_names(plan))
        self.read_hashes=hashes(marker_names(plan)+[self.spec['ganon_flag'],*self.spec['medal_flags'].values()])
        self.save_id='victory-'+digest(plan)
        self.journal=Journal(self.directory/'victory.sqlite3',seed=plan['seed'],team=0,slot=plan['slot'],save_id=self.save_id)
        self.reporter=VictoryReporter(self.journal,plan['goal'])
        self.validated=False; self.bind_requested=False; self.remote_message=None
        self.scout=min(r['id'] for r in plan['placements'])

    def close(self):self.journal.close()

    def authenticate(self,packet,seed):
        self.validated=False;self.reporter.reconnect()
        require(seed==self.plan['seed'] and type(packet.get('team')) is int and packet['team']==0 and
                type(packet.get('slot')) is int and packet['slot']==self.plan['slot'], 'Victory seed/team/slot differs')
        require(digest(packet.get('slot_data'))==digest(self.plan['slot_data']), 'Victory server settings differ')
        known=packet.get('checked_locations',[])+packet.get('missing_locations',[])
        require(all(type(x) is int for x in known) and set(known)=={r['id'] for r in self.plan['placements']},
                'Victory server location registry differs')
        return dict(cmd='LocationScouts',locations=[self.scout],create_as_hint=0)

    def placement(self,packet):
        rows=packet.get('locations',[])
        expected=next(r for r in self.plan['placements'] if r['id']==self.scout)
        require(len(rows)==1 and isinstance(rows[0],dict) and
                all(type(rows[0].get(k)) is int for k in ('location','item','player')) and
                (rows[0]['location'],rows[0]['item'],rows[0]['player'])==
                (self.scout,expected['item_id'],expected['recipient']), 'Victory scout differs from prepared seed')
        self.validated=True

    def acknowledge(self,ids):pass
    def acknowledgement_text(self,ids):return 'Server check update received; this profile observes victory only.'

    async def command(self,text,log):
        if text.strip()!='/bind':return False
        if self.meta('save') is not None:
            await log('Victory save already enrolled or awaiting save/restart verification; binding cannot be reassigned.')
        else:
            self.bind_requested=True
            await log('Victory enrollment requested. Return to normal gameplay; no item is granted.')
        return True

    async def call_remote(self,op,index=0,kind=1):
        require(op in ('status','bind') and index==0 and kind==1, 'Victory observer cannot grant items')
        return await self._call_remote(op,index,kind)

    async def enroll(self,path,log):
        binding=self.meta('save')
        if binding:
            require(binding.get('state') in ('enrolling','confirmed'), 'Invalid victory enrollment state')
            require(binding['path']==path, 'Load the enrolled victory save')
            if binding['state']=='confirmed':return True
        elif not self.bind_requested:
            await self.message('Victory waits for enrollment: save this isolated game, then enter /bind.',log)
            return False
        reply=await self.call_remote('status')
        require(not any(reply['flags'][1:]), 'Unexpected item markers in victory-only profile')
        if binding is None:
            require(not reply['flags'][0], 'Saved binding exists without its journal; preserve both')
            self.put_meta('save',dict(path=path,instance=reply['instance'],state='enrolling'))
            self.bind_requested=False
            await self.call_remote('bind')
            await self.message('Victory binding requested. Wait for enrollment confirmation before saving.',log)
            return False
        if not reply['flags'][0]:
            await self.message('Victory binding not saved yet. Keep the original save and journal; do not rebind.',log)
            return False
        if binding['instance']==reply['instance']:
            await self.message('Victory save enrolled. SAVE, quit Longshot fully, and restart to verify persistence.',log)
            return False
        binding['state']='confirmed';self.put_meta('save',binding)
        await log('Saved victory binding verified. Goal: '+self.spec['goal']+'.')
        return True

    async def tick(self,send,log):
        if not self.validated:return
        try:
            path=self.save_path()
            if not await self.enroll(path,log):return
            # One game-thread request samples binding and goals together, even
            # during ending events. Loading/title states never produce evidence.
            reply=await self.game.call('oot_ap_victory',flags=self.read_hashes)
            require(reply.get('ok') is True and reply.get('build')==BUILD and reply.get('ap_protocol')==1 and
                    isinstance(reply.get('instance'),str) and reply['instance'], 'Invalid native victory identity')
            values=reply.get('flags')
            require(isinstance(values,list) and len(values)==len(self.read_hashes) and
                    all(type(v) is int and v in (0,1) for v in values), 'Native victory flags unavailable')
            require(values[:7]==[1,0,0,0,0,0,0] and self.save_path()==path,
                    'Current save has no matching victory binding')
            sample=dict(save_id=self.save_id,**observed(self.spec,values[7:]))
            if await self.reporter.report(sample,send):
                await log('Victory complete: Ganon'+(' and all three Master Medals' if self.spec['medal_flags'] else '')+'. Sent completion to Archipelago.')
            self.remote_message=None
        except (ValueError,RuntimeError,OSError) as error:
            await self.message('Victory observation paused; AP stays connected. '+str(error)[:180],log)
