"""Save-bound full-world receipt reporting, without any item-grant operation.

All receipt flags and the save binding are sampled in one bounded game-thread
mailbox call. A legacy bridge without snapshot_protocol=1 is refused.
"""
from .access_contract import require
from .core import BUILD


def validated_rows(rows):
    require(isinstance(rows,list) and rows,'No compiled receipt rows')
    require(all(isinstance(r,dict) and type(r.get('id')) is int and r['id']>0 and
                isinstance(r.get('flag'),str) and r['flag'] and
                (r.get('intent') is None or isinstance(r['intent'],str) and r['intent']) for r in rows),'Invalid receipt row')
    require(len({r['id'] for r in rows})==len(rows),'Duplicate receipt ID')
    names=[n for r in rows for n in (r.get('intent'),r['flag']) if n is not None]
    require(len(names)==len(set(names)),'Duplicate receipt flag')
    return {r['id']:dict(r) for r in rows}


async def read_receipts(game,rows,binding_hash):
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    known=validated_rows(rows);requests=[]
    for key,r in sorted(known.items()):
        if r.get('intent') is not None:requests.append((key,0,murmur3(r['intent'].encode())))
        requests.append((key,1,murmur3(r['flag'].encode())))
    hashes=[binding_hash]+[h for _,_,h in requests]
    require(type(binding_hash) is int and 0<binding_hash<2**32 and len(set(hashes))==len(hashes),'Receipt/binding hash collision')
    require(len(hashes)<=4096,'Full receipt snapshot exceeds the native mailbox capacity')
    r=await game.call('oot_ap_snapshot',flags=hashes)
    flags=r.get('flags')
    require(r.get('ok') is True and r.get('build')==BUILD and r.get('ap_protocol')==1 and
            r.get('snapshot_protocol')==1 and isinstance(r.get('instance'),str) and r['instance'] and
            isinstance(flags,list) and len(flags)==len(hashes) and
            all(type(v) is int and v in (0,1) for v in flags),'Atomic receipt snapshot unavailable; update the native bridge')
    require(flags[0]==1,'Loaded save has no matching AP binding')
    values={key:[None,0] for key in known}
    for (key,kind,_),value in zip(requests,flags[1:]):values[key][kind]=value
    return dict(ok=True,build=BUILD,ap_protocol=1,instance=r['instance'],binding=True,values=values)


class ReceiptReporter:
    def __init__(self,rows,journal):
        from .notifications import Notifications
        self.rows=validated_rows(rows);self.journal=journal;self.server_checked=set();self.notifications=Notifications()

    def reconnect(self,checked):
        require(all(type(i) is int and i in self.rows for i in checked),'Unknown server receipt ID')
        self.server_checked=set(checked)
        with self.journal.db:
            self.journal.db.execute('UPDATE checks SET ack=0')
            self.journal.db.executemany('UPDATE checks SET ack=1 WHERE id=?',[(i,) for i in checked])

    def acknowledge(self,ids):
        require(all(type(i) is int and i in self.rows for i in ids),'Unknown acknowledged receipt')
        self.server_checked.update(ids);self.journal.acknowledge_checks(ids)

    def preflight(self,sample):
        require(sample.get('ok') is True and sample.get('binding') is True and sample.get('build')==BUILD and
                sample.get('ap_protocol')==1 and isinstance(sample.get('instance'),str) and sample['instance'],'Unbound receipt snapshot')
        values=sample.get('values');require(isinstance(values,dict) and set(values)==set(self.rows),'Incomplete receipt snapshot')
        for key,(intent,receipt) in values.items():
            require(type(receipt) is int and receipt in (0,1) and
                    ((self.rows[key].get('intent') is None and intent is None) or
                     (type(intent) is int and intent in (0,1))),'Invalid receipt value')
            require(intent is None or not receipt or intent==1,'Receipt without matching intent')
        known={i for (i,) in self.journal.db.execute('SELECT id FROM checks')}|self.server_checked
        require(known<=set(self.rows) and all(values[i][1]==1 for i in known),'Save is older than recorded AP checks; load the matching saved progress')
    async def observe(self,sample,send,log):
        self.preflight(sample)
        values=sample['values']
        new=[]
        # Commit the entire valid scan before network traffic; failed sends can
        # resend LocationChecks safely without touching inventory or payment.
        with self.journal.db:
            for key,(_,done) in values.items():
                if done:
                    cursor=self.journal.db.execute('INSERT OR IGNORE INTO checks(id,ack) VALUES (?,?)',(key,int(key in self.server_checked)))
                    if cursor.rowcount:new.append(key)
        for key in new:
            row=self.rows[key]
            recipient = row.get('recipient_name') or ('you' if row['delivery'] == 'native_local' else f"Player {row['recipient']}")
            self.notifications.found('check:'+str(key), row['item'], recipient)
            await log(f"Checked: {row['name']}. Found {row['item']} for {recipient}.")
        packet=self.journal.checks_packet()
        if packet:await send(packet)


class FullCollectionClient:
    """Panel-compatible composition with the existing save enrollment/goal observer.

    Development component only. Does not lift require_complete or claim general
    remote delivery. The composed profile must include the victory binding rows.
    """
    items_handling=0
    ready_message='Full-world receipt observer connected. Compiled checks only; general item delivery remains disabled.'
    def __init__(self,plan,compiled,directory,game):
        from .victory_client import VictoryClient
        from .full_plan_bridge import runtime_manifest
        self.manifest=runtime_manifest(plan,compiled)
        self.base=VictoryClient(plan,directory,game)
        self.plan=plan;self.game=game;self.validated=False
        self.receipts=ReceiptReporter(self.manifest['receipts'],self.base.journal)
        self.notifications=self.receipts.notifications
        self.ids=set(self.receipts.rows);self.checked=[]
    def close(self):self.base.close()
    def authenticate(self,packet,seed):
        self.validated=False;self.base.authenticate(packet,seed)
        self.checked=[i for i in packet.get('checked_locations',[]) if i in self.ids]
        return dict(cmd='LocationScouts',locations=sorted(self.ids),create_as_hint=0)
    def placement(self,packet):
        rows=packet.get('locations',[]);expected=self.receipts.rows;seen=set()
        require(isinstance(rows,list) and len(rows)==len(expected),'Incomplete full-world placement scout')
        for r in rows:
            if not isinstance(r,dict):r=dict(zip(('item','location','player','flags'),r))
            require(all(type(r.get(k)) is int for k in ('location','item','player')),'Invalid scouted placement')
            key=r['location'];require(key in expected and key not in seen,'Unknown/duplicate scouted placement')
            require((r['item'],r['player'])==(expected[key]['item_id'],expected[key]['recipient']),'Server placement differs from compiled reward')
            seen.add(key)
        self.receipts.reconnect(self.checked);self.validated=True;self.base.validated=True
    def acknowledge(self,ids):
        require(all(type(i) is int and i in {r['id'] for r in self.plan['placements']} for i in ids),'Unknown full-world server check')
        subset=[i for i in ids if i in self.ids]
        if self.validated:self.receipts.acknowledge(subset)
        else:self.checked=list(set(self.checked)|set(subset))
    def acknowledgement_text(self,ids):
        return 'Server acknowledged: '+', '.join(self.receipts.rows[i]['name'] for i in ids if i in self.ids)
    async def command(self,text,log):return await self.base.command(text,log)
    async def tick(self,send,log):
        if not self.validated:return
        try:
            path=self.base.save_path()
            if not await self.base.enroll(path,log):return
            sample=await read_receipts(self.game,list(self.receipts.rows.values()),self.base.hashes[0])
            require(self.base.save_path()==path,'Save profile changed during receipt scan')
            await self.receipts.observe(sample,send,log)
        except (ValueError,RuntimeError,OSError) as error:
            await self.base.message('Check reporting paused; AP stays connected. '+str(error)[:200],log)
        await self.base.tick(send,log)


class FullWorldClient(FullCollectionClient):
    """Development composition: full check reporting plus compiled incoming events."""
    supports_deathlink = True
    items_handling=1 # Local rewards are already granted by their native check.
    ready_message='Connected. Compiled full-world checks and incoming reward events; native verification pending.'
    def __init__(self,plan,compiled,directory,game):
        from .incoming_events import programs
        from .full_incoming import IncomingQueue
        rows,pending=programs(plan)
        require(not pending,'Incoming native adapters missing: '+', '.join(pending))
        super().__init__(plan,compiled,directory,game)
        from .incoming_events import pocket_program
        self.pocket = (pocket_program(plan) if any(row['name'] == "Link's Pocket"
                       for row in self.receipts.rows.values()) else None)
        self.authenticated=False
        self.player_name=lambda n:'Player '+str(n)
        self.incoming=IncomingQueue(rows,self.base.journal)
        # Share the existing panel's notification queue.
        self.incoming.recipient_name=plan['slot_name']
        self.incoming.notifications=self.notifications
        self.incoming.player_name=lambda n:self.player_name(n)
    def authenticate(self,packet,seed):
        self.incoming.synced=False
        self.authenticated=False
        result=super().authenticate(packet,seed)
        self.authenticated=True
        return result
    async def receive(self,packet,send,log):
        require(self.authenticated,'Authentication must precede item receiving')
        await self.incoming.receive(packet,send,log)
    async def tick(self,send,log):
        if not self.validated:return
        # AP omits empty ReceivedItems on connect. Existing local history,
        # however, must be authenticated by index-zero replay before either side.
        if not self.incoming.synced and (self.incoming.history() or self.incoming.journal.db.execute('SELECT 1 FROM deliveries LIMIT 1').fetchone()):return
        from .victory_client import hashes
        sampled=False
        try:
            path=self.base.save_path()
            if not await self.base.enroll(path,log):return
            outgoing=list(self.receipts.rows.values());rows=self.incoming.rows
            names=[n for r in outgoing for n in (r.get('intent'),r['flag']) if n is not None]
            names += [n for r in rows for n in (r['intent'],r['flag'],r['permit'])]
            if self.pocket:
                names.append(self.pocket['permit'])
            hs=[self.base.hashes[0]]+hashes(names)
            require(len(hs)<=4096 and len(hs)==len(set(hs)),'Full-world snapshot capacity or hash collision')
            reply=await self.game.call('oot_ap_snapshot',flags=hs)
            values=reply.get('flags')
            require(reply.get('ok') is True and reply.get('build')==BUILD and reply.get('ap_protocol')==1 and
                    reply.get('snapshot_protocol')==1 and isinstance(reply.get('instance'),str) and reply['instance'] and
                    isinstance(values,list) and len(values)==len(hs) and all(type(v) is int and v in (0,1) for v in values),
                    'Full-world delivery waits for an atomic save snapshot')
            sampled=True
            require(values[0]==1,'Loaded save has no matching AP binding')
            require(self.base.save_path()==path,'Save profile changed during full-world snapshot')
            flags=dict(zip(hs,values))
            def value(name):return flags[hashes([name])[0]]
            sample=dict(ok=True,build=BUILD,ap_protocol=1,instance=reply['instance'],binding=True,
                        values={r['id']:(value(r['intent']) if r.get('intent') else None,value(r['flag'])) for r in outgoing})
            state={r['event']:(value(r['intent']),value(r['flag'])) for r in rows}
            # Neither direction may mutate its journal or send traffic until both
            # histories have passed the same atomic save sample.
            self.receipts.preflight(sample)
            history,intents=self.incoming.preflight(state)
            active={self.incoming.row(payload)['event'] for payload,_ in intents.values()}
            for row in rows:
                permit=value(row['permit']);intent,done=state[row['event']]
                require(not permit or row['event'] in active,'Native permit has no local delivery intent')
                require(not (intent or done) or permit,'Native event receipt lacks its permit')
            if self.pocket:
                pocket = self.pocket
                db = self.base.journal.db
                key = 'dispatch:' + pocket['event']
                recorded = db.execute('SELECT 1 FROM meta WHERE key=?', (key,)).fetchone()
                require(not value(pocket['permit']) or recorded, 'Starting reward permit has no recorded request')
                require(not value(pocket['intent']) or value(pocket['permit']), 'Starting reward lacks its permit')
            await self.receipts.observe(sample,send,log)
            async def dispatch(row):
                head=[self.base.hashes[0],*hashes([row['intent'],row['flag'],row['permit']])]
                ordered=head+[h for h in hs if h not in head]
                response=await self.game.call('oot_ap_event',event=row['event'],flags=ordered,
                                              expected=[flags[h] for h in ordered])
                require(response.get('ok') is True and response.get('event_protocol')==2 and response.get('build')==BUILD and
                        response.get('instance')==reply['instance'],'Native event dispatch outcome uncertain')
                status=response.get('delivery')
                require(status in ('not_dispatched','requested','applied','uncertain'),'Unknown event dispatch outcome')
                return status
            if self.pocket and not value(pocket['flag']) and not recorded:
                with db:
                    db.execute('INSERT INTO meta VALUES (?,?)', (key, 'requested'))
                status = await dispatch(pocket)
                if status == 'not_dispatched':
                    with db:
                        db.execute('DELETE FROM meta WHERE key=?', (key,))
                return
            if self.pocket and recorded and not value(pocket['flag']):
                await self.base.message("Waiting for Link's Pocket receipt. The request will not be repeated.", log)
            await self.incoming.deliver(state,dispatch,log)
        except (ValueError,RuntimeError,OSError) as error:
            await self.base.message('Full-world reporting/delivery paused; AP stays connected. '+str(error)[:200],log)
            # A rejected save history also blocks goal reporting. A gameplay-only
            # snapshot refusal during the ending must still let victory observe it.
            if sampled:return
        await self.base.tick(send,log)
