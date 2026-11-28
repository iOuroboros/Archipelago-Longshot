"""Finite seed-bound AP history, durable intents, native event completion receipts.

No count-delta inference or automatic retry of a possibly dispatched event.
"""
import json
from .access_contract import require,digest
from .client import network_item
from .notifications import Notifications

class IncomingQueue:
    def __init__(self,rows,journal):
        self.rows=rows;self.journal=journal;self.synced=False;self.notice=None;self.notifications=Notifications()
        self.by_source={(r['source'],r['location']):r for r in rows}
        require(len(self.by_source)==len(rows) and len({r['event'] for r in rows})==len(rows),'Duplicate incoming identity')
        self.recipient_name=None
        self.ids={r['item_id'] for r in rows};self.player_name=lambda n:'Player '+str(n)
        db=journal.db;db.execute('CREATE TABLE IF NOT EXISTS full_inbox (idx INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
        with db:db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('full-incoming',digest(rows)))
        require(db.execute('SELECT value FROM meta WHERE key=?',('full-incoming',)).fetchone()[0]==digest(rows),'Incoming programs changed')
    def history(self):
        rows=self.journal.db.execute('SELECT idx,payload FROM full_inbox ORDER BY idx').fetchall()
        require([r[0] for r in rows]==list(range(len(rows))),'Inbox index gap')
        return [json.loads(r[1]) for r in rows]
    def row(self,item):
        r=self.by_source.get((item['player'],item['location']))
        require(r is not None and item==dict(item=r['item_id'],location=r['location'],player=r['source'],flags=r['flags']),'Incoming item differs from compiled seed')
        return r
    async def receive(self,packet,send,log):
        start=packet.get('index');items=packet.get('items')
        require(type(start) is int and start>=0 and isinstance(items,list) and start+len(items)<=len(self.rows),'Incoming history exceeds generated seed')
        parsed=[network_item(x,allowed_ids=self.ids) for x in items]
        for x in parsed:self.row(x)
        old=self.history()
        if start>len(old) or (start and not self.synced):
            self.synced=False;await send(dict(cmd='Sync'));return
        require(start!=0 or len(parsed)>=len(old),'Server history is older than inbox')
        for i,x in enumerate(parsed,start):require(i>=len(old) or old[i]==x,'Received index payload changed')
        merged=old[:start]+parsed+old[start+len(parsed):]
        require(len({(x['player'],x['location']) for x in merged})==len(merged),'Duplicate source check in incoming history')
        with self.journal.db:
            self.journal.db.executemany('INSERT OR IGNORE INTO full_inbox VALUES (?,?)',[(i,json.dumps(x,sort_keys=True)) for i,x in enumerate(parsed,start)])
        if start==0:self.synced=True
        for i in range(len(old),len(merged)):
            r=self.row(merged[i]);await log('Queued #'+str(i+1)+': '+r['item']+' from '+self.player_name(r['source'])+'.')
    def preflight(self,state):
        require(set(state)=={r['event'] for r in self.rows} and all(isinstance(v,(list,tuple)) and len(v)==2 and all(type(n) is int and n in (0,1) for n in v) for v in state.values()),'Incomplete incoming receipt snapshot')
        history=self.history();intents={i:(json.loads(p),s) for i,p,s in self.journal.db.execute('SELECT idx,payload,state FROM deliveries')}
        active={self.row(history[i])['event']:i for i in intents if i<len(history)}
        for i,(payload,status) in intents.items():
            require(0<=i<len(history) and payload==history[i] and status in ('pending','verified'),'Delivery index differs from inbox')
            intent,done=state[self.row(payload)['event']]
            require(not done or intent,'Receipt without native intent')
            require(status!='verified' or (intent and done),'Save older than delivered AP history')
        for event,(intent,done) in state.items():require(not(intent or done) or event in active,'Native receipt has no matching local delivery intent')
        return history,intents
    async def deliver(self,state,dispatch,log):
        history,intents=self.preflight(state)
        if not self.synced:return
        for i,payload in enumerate(history):
            r=self.row(payload);old=intents.get(i)
            if old and old[1]=='verified':continue
            intent,done=state[r['event']]
            if old:
                if done:
                    self.journal.confirm_delivery(i)
                    sender=self.player_name(r['source'])
                    if self.recipient_name:
                        self.notifications.found('delivery:'+str(i),r['item'],self.recipient_name,sender)
                    else:
                        self.notifications.add('delivery:'+str(i),r['item'],sender)
                    await log('Delivered #'+str(i+1)+': '+r['item']+' from '+sender+'. Save before quitting.')
                elif self.notice!=i:
                    self.notice=i
                    await log('Delivery #'+str(i+1)+' is pending or uncertain; checking its native receipt only, never re-sending.')
                return
            self.journal.begin_delivery(i,payload) # durable before the event request
            try:
                status=await dispatch(r)
                if status=='not_dispatched':
                    # Only the explicit native no-dispatch response permits retry.
                    # Lost replies/exceptions retain the durable intent.
                    with self.journal.db:self.journal.db.execute("DELETE FROM deliveries WHERE idx=? AND state='pending'",(i,))
                    await log('Native event deferred before dispatch; it will be retried in normal gameplay.')
            except Exception:await log('Delivery response unavailable; preserve the save and journal. Waiting for its receipt, without retry.')
            return
