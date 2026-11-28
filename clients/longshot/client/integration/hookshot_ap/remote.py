"""Durable remote queue and fail-closed native pilot. No automatic uncertain replay.

The native receipt is saved by the game, not by this module. Explicit enrollment
and a complete game restart prove the binding survived a normal save. Each AP
index has an immutable payload plus a write-ahead intent before the native call.
Save rollback or an interrupted native grant with no receipt pauses delivery.
"""
import asyncio
import json
from pathlib import Path
from .pilot import ChestPilot, BUILD, CHEST_ID, COMPLETION_MARKER
from .remote_data import validate_plan, contract, marker_hashes, ITEMS
from .client import network_item

class RemotePilot(ChestPilot):
    allow_empty_enrollment = False
    items = ITEMS
    validate_plan = staticmethod(validate_plan)
    items_handling = 1 # Remote items only. The prepared local chest already grants its own reward.

    def __init__(self, plan, directory, game):
        super().__init__(plan, directory, game)
        self.directory=Path(directory)
        self.completion_flag=COMPLETION_MARKER['hash']
        self.hashes=marker_hashes(plan)
        self.synced=False
        self.bind_requested=False
        self.remote_message=None
        self.remote_lock=asyncio.Lock()
        self.player_name=lambda slot: plan['sender_name'] if slot==1 else str(slot)
        self.journal.db.execute('CREATE TABLE IF NOT EXISTS inbox (idx INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        self.journal.db.commit()

    def meta(self,key):
        row=self.journal.db.execute('SELECT value FROM meta WHERE key=?',('remote/'+key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put_meta(self,key,value):
        with self.journal.db:
            self.journal.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('remote/'+key,json.dumps(value,sort_keys=True)))

    def authenticate(self,packet,seed):
        self.validated=self.synced=False
        if seed!=self.plan['seed'] or type(packet.get('team')) is not int or packet['team']!=0 or packet.get('slot')!=2:
            raise ValueError('Remote seed/team/slot mismatch')
        if packet.get('slot_data')!=contract():raise ValueError('Remote server settings differ')
        if set(packet.get('checked_locations',[]))|set(packet.get('missing_locations',[]))!={CHEST_ID}:
            raise ValueError('Remote receiver locations differ')
        self.acknowledge(packet.get('checked_locations',[]))
        return {'cmd':'LocationScouts','locations':[CHEST_ID],'create_as_hint':0}

    async def receive(self,packet,send,log):
        start,items=packet.get('index'),packet.get('items')
        if type(start) is not int or start<0 or not isinstance(items,list) or start+len(items)>2:
            raise ValueError('Invalid remote received history')
        parsed=[]
        for item in items:
            # NetUtils encodes NetworkItem as a dict with an additional "class" key.
            item=network_item(item,allowed_ids=self.items)
            if item not in self.plan['remote_items']:
                raise ValueError('Unexpected remote item; no native delivery')
            parsed.append(item)
        rows=self.journal.db.execute('SELECT idx,payload FROM inbox ORDER BY idx').fetchall()
        old=[json.loads(r[1]) for r in rows]
        if [r[0] for r in rows]!=list(range(len(rows))):raise ValueError('Local inbox has a gap')
        if start>len(old) or (start!=0 and not self.synced):
            await send({'cmd':'Sync'});return
        if start==0 and len(parsed)<len(old):raise ValueError('Server history is older than the saved inbox')
        for offset,item in enumerate(parsed):
            index=start+offset
            if index<len(old) and old[index]!=item:raise ValueError('Received index payload changed')
        merged=old[:start]+parsed+old[start+len(parsed):]
        if len({(x['item'],x['location'],x['player']) for x in merged})!=len(merged):
            raise ValueError('Same pilot reward appeared at multiple indices')
        with self.journal.db:
            for offset,item in enumerate(parsed):
                self.journal.db.execute('INSERT OR IGNORE INTO inbox VALUES (?,?)',(start+offset,json.dumps(item,sort_keys=True)))
        if start==0:self.synced=True
        for i in range(len(old),len(merged)):
            item=merged[i]
            await log(f"Queued #{i+1}: {self.items[item['item']][0]} from {self.player_name(item['player'])}.")

    async def command(self,text,log):
        if text.strip()!='/bind':return False
        if self.meta('save') is not None:
            await log('This seed is already enrolled. Save/restart as instructed; binding cannot be reassigned.');return True
        self.bind_requested=True
        await log('Binding requested. Close the menu and stand still in the isolated saved test game. No item is granted by binding.')
        return True

    def save_path(self):
        root=self.directory/'user/save'
        paths=list(root.glob('*/slot_*/progress.sav'))
        # slot_NN are rotating autosave generations, NOT distinct player profiles
        # (host/oot_autoload.c). Bind the profile plus its native marker, not a generation.
        profiles={p.parent.parent for p in paths}
        if len(profiles)!=1:raise ValueError('Pilot requires one saved user profile. Create/save the isolated test game first.')
        for p in paths:
            if not p.is_file() or p.resolve()!=p.absolute():raise ValueError('Save path is missing or redirected')
        return profiles.pop().relative_to(self.directory).as_posix()

    async def message(self,text,log):
        if self.remote_message!=text:
            self.remote_message=text
            await log(text)

    async def call_remote(self,op,index,kind):
        reply=await self.game.call('oot_ap_remote',op=op,index=index,kind=kind,flags=self.hashes)
        if (reply.get('ok') is not True or reply.get('remote_protocol')!=1 or reply.get('build')!=BUILD
            or reply.get('index')!=index or reply.get('kind')!=kind or not isinstance(reply.get('instance'),str)
            or not reply['instance'] or len(reply.get('flags',[]))!=7
            or any(type(v) is not int or v not in (0,1) for v in reply['flags'])):
            raise ValueError('Native remote receipt response is invalid')
        return reply

    def validate_receipts(self,flags,rows):
        delivered={i:(json.loads(payload),state) for i,payload,state in self.journal.db.execute('SELECT idx,payload,state FROM deliveries')}
        for i in range(2):
            at=1+3*i
            if (flags[at] or flags[at+1]) and i not in delivered:
                raise ValueError('Native receipt has no local intent. Preserve the save and journal.')
            if i in delivered:
                payload,state=delivered[i]
                if i>=len(rows) or json.loads(rows[i][1])!=payload:raise ValueError('Delivery payload differs from inbox')
                expected_kind=self.items[payload['item']][1]
                if flags[at] and flags[at+2]!=(expected_kind==2):raise ValueError('Saved receipt item differs')
                if state=='verified' and not(flags[at] and flags[at+1]):
                    raise ValueError('Saved receipt is older than the journal. No item will be re-granted.')
        return delivered

    async def remote_tick(self,log):
        if not self.synced:
            # AP sends no ReceivedItems packet for a genuinely empty history.
            # Enrollment may proceed, but existing inbox/delivery state must wait
            # for authenticated replay. This path never dispatches an item.
            if not self.allow_empty_enrollment or self.journal.db.execute('SELECT COUNT(*) FROM inbox').fetchone()[0] or self.journal.db.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0]:return
        try:path=self.save_path()
        except ValueError as e:
            await self.message(str(e),log);return
        binding=self.meta('save')
        if binding and binding['path']!=path:
            await self.message('Delivery paused: a different save slot is present.',log);return
        if not binding and not self.bind_requested:
            await self.message('Remote queue waiting: save the isolated test slot, then enter /bind in AP command.',log);return
        rows=self.journal.db.execute('SELECT idx,payload FROM inbox ORDER BY idx').fetchall()
        index=next((i for i,_ in rows if not self.journal.db.execute("SELECT 1 FROM deliveries WHERE idx=? AND state='verified'",(i,)).fetchone()),0)
        item=json.loads(rows[index][1]) if rows else self.plan['remote_items'][0]
        kind=self.items[item['item']][1]
        try:r=await self.call_remote('status',index,kind)
        except Exception as e:
            await self.message('Remote queue waiting for gameplay. AP stays connected. '+str(e)[:160],log);return
        flags=r['flags']
        if not binding:
            if any(flags):
                await self.message('Delivery paused: save markers exist without their local journal. Preserve both for recovery.',log);return
            binding={'path':path,'instance':r['instance'],'state':'enrolling'}
            self.put_meta('save',binding) # Durable before writing the native binding.
            self.bind_requested=False
            try:r=await self.call_remote('bind',0,1)
            except Exception:
                await self.message('Binding outcome uncertain. Save and restart; do not bind another save.',log);return
            await self.message('Binding queued. Wait for Test save enrolled before saving and restarting. Items remain queued.',log)
            return
        if not flags[0]:
            if binding['state']=='enrolling' and binding['instance']==r['instance']:
                await self.message('Waiting for the game to apply its saved binding. No items dispatched.',log);return
            if binding['state']=='enrolling':
                await self.message('Delivery paused: Enrollment was not verified after restart. The binding marker is missing. Keep this save and journal for diagnosis; items remain queued.',log);return
            await self.message('Delivery paused: this save has no matching binding. Load the enrolled save; do not create another.',log);return
        if binding['state']=='enrolling':
            if binding['instance']==r['instance']:
                await self.message('Test save enrolled. SAVE in-game, quit Longshot completely, then launch again to verify the saved binding. Items remain queued.',log);return
            binding['state']='confirmed';self.put_meta('save',binding)
            await log('Saved binding verified. Remote delivery enabled for this test save.')
        # Every native receipt must have a local intent. Every verified local item
        # must still have a matching native receipt: never silently replay a rollback.
        try:delivered=self.validate_receipts(flags,rows)
        except ValueError as e:
            await self.message('Delivery paused: '+str(e),log);return
        if not rows:return
        for index,payload in rows:
            item=json.loads(payload);kind=self.items[item['item']][1];at=1+3*index
            previous=delivered.get(index)
            if previous and previous[1]=='verified':continue
            if previous:
                r=await self.call_remote('status',index,kind)
                if r['delivery']=='applied' and r['flags'][at] and r['flags'][at+1]:
                    self.journal.confirm_delivery(index)
                    self.notifications.add('delivery:' + str(index), self.items[item['item']][0], self.player_name(item['player']))
                    await log(f"Delivered #{index+1}: {self.items[item['item']][0]} from {self.player_name(item['player'])}. Save before quitting.")
                elif r['delivery']=='pending':
                    await self.message('Remote grant pending. Stay still; do not collect/use these items until confirmed.',log)
                else:
                    await self.message('Delivery paused: interrupted or uncertain grant. It will NOT be retried automatically; preserve the save and checks.sqlite3.',log)
                return
            r=await self.call_remote('status',index,kind)
            if r['delivery']!='ready':
                await self.message('Remote delivery waiting: '+r['delivery'],log);return
            counts=r.get('counts')
            if not isinstance(counts,list) or len(counts)!=2 or any(type(v) is not int for v in counts):raise ValueError('Invalid inventory precheck')
            if (kind==1 and not 0<=counts[0]<=79) or (kind==2 and counts[1]!=0):
                await self.message('Remote precheck: keep 0-79 rupees and do not already own the Kokiri Sword for its test.',log);return
            self.journal.begin_delivery(index,item)
            try:
                response=await self.call_remote('deliver',index,kind)
                # These native outcomes explicitly precede intent/dispatch. Unlike
                # a timeout, they prove this attempt did not call the grant helper.
                if response['delivery'] in ('precondition','not_ready','unbound') and response['flags'][at:at+2]==[0,0]:
                    with self.journal.db:
                        self.journal.db.execute("DELETE FROM deliveries WHERE idx=? AND state='pending'",(index,))
                    await self.message('Remote reward remains queued: native precheck changed before dispatch.',log)
            except Exception:
                await self.message('Delivery response lost. Checking native receipt only; never resending the grant.',log)
            return

    async def tick(self,send,log):
        await super().tick(send,log)
        if not self.validated:return
        async with self.remote_lock:
            try:await self.remote_tick(log)
            except Exception as e:
                # Delivery failure must not kill AP chat or the independent menu heartbeat.
                await self.message('Remote delivery paused: '+str(e)[:220],log)
