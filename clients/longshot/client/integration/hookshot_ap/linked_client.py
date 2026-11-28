"""One AP connection for collection reporting and the tested bounded remote queue."""
import asyncio,json,time
from pathlib import Path
from types import SimpleNamespace
from .collection_client import CollectionClient
from .remote import RemotePilot
from .core import Journal
from .notifications import Notifications
from . import linked_data as d

class DeliveryQueue(RemotePilot):
    allow_empty_enrollment=True
    items=d.REMOTE_CATALOG
    def __init__(self,parent):
        self.plan=parent.plan;self.directory=parent.directory;self.game=parent.game
        self.journal=parent.journal;self.notifications=parent.notifications
        self.hashes=d.remote_hashes(self.plan);self.synced=False;self.bind_requested=False
        self.remote_message=None;self.remote_lock=asyncio.Lock();self.player_name=lambda i:parent.player_name(i)
        self.journal.db.execute('CREATE TABLE IF NOT EXISTS inbox (idx INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
        self.journal.db.commit()

class LinkedClient(CollectionClient):
    registry=d
    items_handling=1  # local native rewards must never be replayed by AP
    def __init__(self,plan,directory,game):
        self.plan=d.validate_plan(plan);self.directory=Path(directory);self.game=game
        self.notifications=Notifications()
        self.journal=Journal(self.directory/'checks.sqlite3',seed=plan['seed'],team=0,slot=plan['slot'],save_id='linked-'+d.digest(plan))
        self.ids=sorted(d.BY_ID);self.markers=d.markers(plan);self.validated=False
        self.last_sent=0;self.last_state=None;self.server_checked=None
        self.data=SimpleNamespace(BY_ID=d.BY_ID)
        self.status=self.directory/'collection-status.json';self.scan_safe=False
        self.player_name=lambda i:plan['players'].get(str(i),'Player '+str(i))
        self.queue=DeliveryQueue(self)

    def authenticate(self,packet,seed):
        self.validated=False;self.queue.synced=False;self.scan_safe=False;self.server_checked=None
        if seed!=self.plan['seed'] or type(packet.get('team')) is not int or packet['team']!=0 or type(packet.get('slot')) is not int or packet['slot']!=self.plan['slot']:
            raise ValueError('Linked seed/team/slot differs')
        if json.dumps(packet.get('slot_data'),sort_keys=True)!=json.dumps(self.plan['contract'],sort_keys=True):raise ValueError('Linked server contract differs')
        checked=packet.get('checked_locations',[]);missing=packet.get('missing_locations',[])
        if any(type(i) is not int for i in checked+missing) or set(checked)|set(missing)!=set(self.ids):raise ValueError('Linked server registry differs')
        self.server_checked=list(checked)
        return dict(cmd='LocationScouts',locations=self.ids,create_as_hint=0)

    async def receive(self,packet,send,log):await self.queue.receive(packet,send,log)
    async def command(self,text,log):return await self.queue.command(text,log)

    async def before_checks(self,reply,log):
        self.scan_safe=True
        binding=self.queue.meta('save')
        if not binding or binding['state']!='confirmed':return False
        if binding['path']!=self.queue.save_path():return False
        row=self.journal.db.execute('SELECT payload FROM inbox WHERE idx=0').fetchone()
        item=json.loads(row[0]) if row else self.plan['remote_items'][0]
        try:r=await self.queue.call_remote('status',0,self.queue.items[item['item']][1])
        except Exception:return False
        if not r['flags'][0] or r['instance']!=reply['instance']:return False
        rows=self.journal.db.execute('SELECT idx,payload FROM inbox ORDER BY idx').fetchall()
        try:self.queue.validate_receipts(r['flags'],rows)
        except ValueError as e:
            self.scan_safe=False
            await self.queue.message('Checks and delivery paused: '+str(e),log)
            return False
        return True

    async def collected(self,key,placement,item,log):
        name=d.BY_ID[key]['name']
        if placement['player']==self.plan['slot']:
            await super().collected(key,placement,item,log)
        else:
            recipient=self.player_name(placement['player'])
            self.notifications.add('check:'+str(key),item+' -> '+recipient)
            await log('Checked: '+name+'. Sent '+item+' to '+recipient+'; no local reward.')

    async def tick(self,send,log):
        self.scan_safe=False
        await super().tick(send,log)
        if not self.validated or not self.scan_safe:return
        async with self.queue.remote_lock:
            try:await self.queue.remote_tick(log)
            except Exception as e:await self.queue.message('Remote delivery paused: '+str(e)[:220],log)
