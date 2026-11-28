"""Read-only evidence for missing remote binding; never enroll, grant, or repair a save."""
import json
from pathlib import Path
import sqlite3
import struct


def save_markers(data, hashes):
    if len(data)<40 or data[:4]!=b'\x04\x03\x02\x01':
        return {'error':'Unrecognized/truncated progress save header'}
    end=struct.unpack_from('<I',data,8)[0]
    if not 40<=end<=len(data) or end%8:
        return {'error':'Unrecognized progress save data offset','data_offset':end,'size':len(data)}
    # The native save has hash/value records before its variable data. Report raw
    # candidates only: duplicates or a match in another type are NOT proof of binding.
    candidates=[]
    for h in hashes:
        candidates.append([{'offset':at,'value':struct.unpack_from('<I',data,at+4)[0]}
                           for at in range(32,end-7,8) if struct.unpack_from('<I',data,at)[0]==h])
    return {'size':len(data),'data_offset':end,'candidates':candidates}


def journal_snapshot(path):
    path=Path(path)
    if not path.is_file():return {'error':'No journal; nothing created'}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        binding=db.execute("SELECT value FROM meta WHERE key='remote/save'").fetchone()
        return {'binding':json.loads(binding[0]) if binding else None,
                'inbox_count':db.execute('SELECT COUNT(*) FROM inbox').fetchone()[0],
                'deliveries':[{'index':i,'state':state} for i,state in db.execute('SELECT idx,state FROM deliveries ORDER BY idx')]}


def live_markers(bridge,hashes):
    # oot_ap_remote/status can confirm a receipt as a side effect. Deliberately use
    # only the established flag reader, even when the native session permits writes.
    reply=bridge.request('oot_ap_read',flags=hashes,timeout=8,reply_timeout=12)
    return {k:reply[k] for k in ('ok','flags','instance','frame','build','error','message') if k in reply}


def persistence_snapshot(bridge,hashes,build,include_queue=False):
    from .remote_data import BUILD
    if build!=BUILD:raise ValueError('Persistence layout requires the exact supported game build')
    def read(addr,size):
        if not 0<addr<2**48 or not 0<size<=1024*1024:raise ValueError('Invalid bounded memory read')
        r=bridge.request('mem_read',addr=str(addr),size=size,format='hex',timeout=8,reply_timeout=12)
        if not r.get('ok'):raise ValueError(r.get('message','Read-only memory probe unavailable'))
        b=bytes.fromhex(r['data'])
        if len(b)!=size:raise ValueError('Truncated memory reply')
        return b
    def u64(b,at=0):return struct.unpack_from('<Q',b,at)[0]
    def u32(b,at=0):return struct.unpack_from('<I',b,at)[0]
    holder=u64(read(0x84c9e180,8));mgr=u64(read(holder,8));header=read(mgr,0xd14)
    count,records,table,size=u32(header,16),u64(header,24),u64(header,32),u32(header,44)
    if not records or not table or not 0<count<=50000 or not 0<size<=100000:raise ValueError('Unsupported Boolean table bounds')
    entries=read(table,size*8)
    result={'nesting':u32(header,0xd0c),'commit_pending':header[0xd10],'records':[]}
    if include_queue:
        capacity,queue,counter=u32(header,0x30),u64(header,0x38),u32(header,0x40)
        if capacity>50000 or (capacity and not queue):raise ValueError('Unsupported Boolean queue bounds')
        result.update(queue_capacity=capacity,queue_count=counter&0xfffff,queued_markers=[])
        queued=read(queue,capacity*8) if capacity else b''
        wanted=set(hashes)
        for at in range(0,len(queued),8):
            key=u32(queued,at+4)
            if key in wanted:result['queued_markers'].append({'hash':f'{key:08x}','value':queued[at]})
    for h in hashes:
        idx=None
        for n in range(size):
            at=((h%size+n)%size)*8;key=u32(entries,at)
            if not key:break
            if key==h:idx=u32(entries,at+4);break
        if idx is None or idx>=count:raise ValueError('Remote flag is absent from the bounded Boolean table')
        record=read(records+24*idx,24)
        result['records'].append({'hash':f'{h:08x}','save_file_index':struct.unpack_from('<i',record,16)[0],
                                 'changed':record[12],'dirty':record[20],'default':record[21],
                                 'live':record[22],'save_copy':record[23]})
    end=read(mgr,0xd14)
    if end[16:48]!=header[16:48] or u64(read(holder,8))!=mgr:
        raise ValueError('GameData changed during the snapshot; read again during stable gameplay')
    result['nesting_after']=u32(end,0xd0c);result['commit_pending_after']=end[0xd10]
    result['note']='Read-only samples across frames, not an atomic save transaction.'
    return result
