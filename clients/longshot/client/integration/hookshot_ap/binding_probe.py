"""One enrollment attempt on a disposable COPY, with no AP client or item grants.

This is evidence collection, not a save repair. Never return the probe save to
the delivery profile: it deliberately has no delivery journal. All writes to
game state use the existing bind RPC, once, including when its reply is lost.
"""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import time
from .remote_data import BUILD, validate_plan, marker_hashes
from .remote_diagnostics import journal_snapshot, save_markers, persistence_snapshot


def user_files(folder):
    root=Path(folder)/'user'
    if not root.is_dir() or root.resolve()!=root.absolute():raise ValueError('Missing or redirected user folder')
    result={};total=0
    for p in sorted(root.rglob('*')):
        info=p.lstat()
        if p.resolve()!=p.absolute() or stat.S_ISLNK(info.st_mode):raise ValueError('Redirected user file refused')
        if stat.S_ISDIR(info.st_mode):continue
        if not stat.S_ISREG(info.st_mode):raise ValueError('Non-regular user file refused')
        total+=info.st_size
        if total>256*1024*1024 or len(result)>=4096:raise ValueError('User copy exceeds probe limits')
        result[p.relative_to(folder).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def disk_snapshot(folder,hashes):
    result=[]
    for p in sorted((Path(folder)/'user/save').glob('*/slot_*/progress.sav')):
        entry={'file':p.relative_to(folder).as_posix()}
        try:
            before=p.stat()
            if p.resolve()!=p.absolute() or before.st_size>4*1024*1024:raise ValueError('Unsafe save path/size')
            data=p.read_bytes();after=p.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Save is changing')
            entry.update(save_markers(data,hashes))
            entry['modified_ns']=after.st_mtime_ns
        except OSError as e:entry['error']=str(e)
        except ValueError as e:entry['error']=str(e)
        result.append(entry)
    return result


def prepare_copy(source,target,plan):
    """Game must be closed. Refuse ambiguous, confirmed, or attempted deliveries."""
    source,target=Path(source).absolute(),Path(target).absolute()
    validate_plan(plan)
    if source.resolve()!=source or target.resolve()!=target or target.is_relative_to(source):
        raise ValueError('Probe must be a separate non-redirected folder')
    if target.exists():raise ValueError('Probe destination exists; never overwrite a previous run')
    journal=source/'checks.sqlite3'
    if journal.resolve()!=journal:raise ValueError('Redirected journal refused')
    state=journal_snapshot(journal)
    binding=state.get('binding')
    if not binding or binding.get('state')!='enrolling' or state.get('deliveries')!=[]:
        raise ValueError('Probe requires unconfirmed enrollment with NO delivery attempts')
    hashes=marker_hashes(plan);saves=disk_snapshot(source,hashes)
    if not saves or {str(Path(s['file']).parent.parent).replace('\\','/') for s in saves}!={binding.get('path')}:
        raise ValueError('Saved profile does not match the unconfirmed enrollment')
    for s in saves:
        if 'error' in s or len(s.get('candidates',[]))!=7 or any(len(c)!=1 or c[0]['value']!=0 for c in s['candidates']):
            raise ValueError('Probe requires seven uniquely located zero markers in every saved generation')
    original=user_files(source)
    target.mkdir(parents=True)
    # Real copies, never hard links. Do not copy or create checks.sqlite3.
    for name,expected in original.items():
        dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source/name,dest)
        if hashlib.sha256(dest.read_bytes()).hexdigest()!=expected:raise ValueError('User file changed during copy')
    if user_files(source)!=original or journal_snapshot(journal)!=state:
        raise ValueError('Original profile changed during copy; do not launch the probe')
    manifest={'schema':1,'purpose':'binding-probe-copy-only','source':str(source),
              'user_sha256':original,'journal':state}
    (target/'probe.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    return manifest


def resume_copy(source,probe_root,plan,report):
    """Resolve the exact successful probe from its report, never select a new copy."""
    source,probe_root,report=Path(source).absolute(),Path(probe_root).absolute(),Path(report)
    validate_plan(plan)
    if report.stat().st_size>2*1024*1024:raise ValueError('Probe report is oversized')
    events=[json.loads(line) for line in report.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if any(not isinstance(e,dict) for e in events):raise ValueError('Malformed probe report')
    starts=[e for e in events if e.get('event')=='start' and e.get('diagnostic')=='binding-copy-trace-v1']
    replies=[e for e in events if e.get('event')=='bind_reply' and e.get('ok') is True and e.get('build')==BUILD]
    finals=[e for e in events if e.get('event')=='final_saves' and e.get('game_closed') is True]
    if len(starts)!=1 or len(replies)!=1 or not finals:raise ValueError('Need the completed write-probe report before restart verification')
    identifier=starts[0].get('probe');instance=replies[0].get('instance')
    if (not isinstance(identifier,str) or len(identifier)!=32 or any(c not in '0123456789abcdef' for c in identifier)
        or not isinstance(instance,str) or not instance):raise ValueError('Invalid probe identity')
    folder=probe_root/identifier
    if folder.resolve()!=folder or folder.is_relative_to(source):raise ValueError('Redirected or overlapping probe folder')
    manifest=json.loads((folder/'probe.json').read_text(encoding='utf-8'))
    if manifest.get('schema')!=1 or manifest.get('purpose')!='binding-probe-copy-only' or manifest.get('source')!=str(source):
        raise ValueError('The recorded probe belongs to another source')
    if user_files(source)!=manifest.get('user_sha256') or journal_snapshot(source/'checks.sqlite3')!=manifest.get('journal'):
        raise ValueError('Original profile changed since the copy test; preserve both profiles for review')
    # Validate every user path before the game can open this folder. Read only.
    user_files(folder)
    saves=disk_snapshot(folder,marker_hashes(plan));bound=[]
    expected=manifest['journal']['binding']['path']
    if not saves or {str(Path(s['file']).parent.parent).replace('\\','/') for s in saves}!={expected}:
        raise ValueError('Copied save profile differs')
    for s in saves:
        candidates=s.get('candidates',[])
        if 'error' in s or len(candidates)!=7 or any(len(c)!=1 for c in candidates):
            raise ValueError('Copied save markers are ambiguous')
        values=[c[0]['value'] for c in candidates]
        if values[0] not in (0,1) or any(values[1:]):raise ValueError('Unexpected item markers in the diagnostic copy')
        if values[0]==1:bound.append(s['file'])
    if not bound:raise ValueError('No copied saved generation contains the binding; do not repeat the write probe')
    return folder,manifest,instance,bound


class Trace:
    """Read before/after one bind; no remote status or deliver operations exist here."""
    def __init__(self,folder,plan,emit,snapshot=None):
        self.folder=Path(folder);self.hashes=marker_hashes(plan);self.emit=emit
        self.plan=plan;self.current_flags=None;self.before_bind=None
        self.label='COPY TEST';self.save_label='copied game'
        self.snapshot=snapshot or (lambda b,h,v:persistence_snapshot(b,h,v,include_queue=True))
        self.attempted=False;self.stable=0;self.instance=None;self.last=None;self.stopped=False
        self.cancelled=lambda:False
        self.report_name='binding-probe-report.txt'
        self.message='COPY TEST: load the copied save and stay unpaused. No AP connection needed.'

    def step(self,bridge):
        if self.stopped:return
        # The native AP mailbox has its own five-second deadline. A shorter
        # transport deadline would falsely stop at the title screen.
        r=bridge.request('oot_ap_read',flags=self.hashes,timeout=8,reply_timeout=12)
        if not r.get('ok'):
            self.stable=0
            return
        if r.get('build')!=BUILD or not isinstance(r.get('instance'),str) or not r['instance']:
            raise ValueError('Probe game identity differs')
        flags=r.get('flags')
        if not isinstance(flags,list) or len(flags)!=7 or any(type(v) is not int or v not in (0,1) for v in flags):
            raise ValueError('Invalid probe flag response')
        self.current_flags=flags
        if self.instance is None:self.instance=r['instance']
        if self.instance!=r['instance']:raise ValueError('Game instance changed; no further writes')
        p=self.snapshot(bridge,self.hashes,BUILD)
        saves=disk_snapshot(self.folder,self.hashes)
        evidence={'flags':flags,'persistence':p,'saves':saves}
        key=json.dumps(evidence,sort_keys=True)
        if key!=self.last:
            self.emit('sample',dict(evidence,frame=r.get('frame'),instance=self.instance))
            self.last=key
        if not self.attempted:
            if any(flags):raise ValueError('Copy already has live markers; no bind attempted')
            records=p.get('records',[])
            if len(records)!=7 or any(x.get('save_file_index')!=0 for x in records):
                raise ValueError('Unexpected saved Boolean layout')
            if (any(x.get('live') or x.get('save_copy') or x.get('dirty') for x in records)
                or any(p.get(k) for k in ('nesting','nesting_after','commit_pending','commit_pending_after'))):
                self.stable=0;return
            self.stable+=1
            if self.stable<3:return
            if self.cancelled():return
            # Durable log first. No retry even if the native call throws or times out.
            self.attempted=True
            self.emit('bind_attempt',{'index':0,'kind':1,'item_delivery':False})
            if self.cancelled():
                self.emit('bind_cancelled',{'dispatched':False});return
            if self.before_bind:self.before_bind(self.instance)
            if self.cancelled():
                self.emit('bind_cancelled',{'dispatched':False});return
            try:
                reply=bridge.request('oot_ap_remote',op='bind',index=0,kind=1,flags=self.hashes,timeout=8,reply_timeout=12)
                self.emit('bind_reply',{k:reply[k] for k in ('ok','delivery','flags','frame','build','instance','error','message') if k in reply})
            except Exception as e:
                self.emit('bind_reply_lost',{'error':str(e),'retry':False})
            if not self.cancelled():
                try:self.emit('after_bind',{'persistence':self.snapshot(bridge,self.hashes,BUILD)})
                except Exception as e:self.emit('after_bind_unavailable',{'error':str(e)})
            self.message=self.label+': one binding attempted. Stay unpaused while it is observed; no item was sent.'
            return
        # Disk matches are evidence only; they never enroll the actual AP profile.
        if flags[0]:
            self.message=self.label+': binding is live. SAVE this '+self.save_label+', wait 5 seconds, then quit Longshot completely.'
        else:
            self.message=self.label+': binding still reads 0. Wait 15 seconds, SAVE the '+self.save_label+', then quit Longshot completely.'


class ReloadTrace(Trace):
    """Observe a fresh process loading the saved marker; never invoke a remote RPC."""
    def __init__(self,folder,plan,emit,previous_instance,snapshot=None):
        super().__init__(folder,plan,emit,snapshot)
        self.previous_instance=previous_instance;self.last_flags=None;self.last_frame=None
        self.report_name='binding-restart-report.txt'
        self.message='RESTART TEST: load the most recent copied save and stay unpaused. Do not bind or connect.'

    def step(self,bridge):
        if self.stopped:return
        r=bridge.request('oot_ap_read',flags=self.hashes,timeout=8,reply_timeout=12)
        if not r.get('ok'):self.stable=0;return
        flags=r.get('flags');instance=r.get('instance');frame=r.get('frame')
        if (r.get('build')!=BUILD or not isinstance(instance,str) or not instance or instance==self.previous_instance
            or type(frame) is not int):raise ValueError('Restart probe requires a fresh supported game process')
        if not isinstance(flags,list) or len(flags)!=7 or any(type(v) is not int or v not in (0,1) for v in flags):
            raise ValueError('Invalid restart flags')
        if any(flags[1:]):raise ValueError('Unexpected delivery marker in diagnostic copy')
        if self.instance is None:self.instance=instance
        if self.instance!=instance:raise ValueError('Restart process changed during verification')
        if flags==self.last_flags and frame!=self.last_frame:self.stable+=1
        else:self.stable=1
        self.last_flags=flags;self.last_frame=frame
        if self.stable<3:return
        p=self.snapshot(bridge,self.hashes,BUILD);records=p.get('records',[])
        if len(records)!=7:raise ValueError('Incomplete restart persistence snapshot')
        binding=records[0]
        if binding.get('live')!=flags[0]:self.stable=0;return
        passed=flags[0]==1 and binding.get('save_copy')==1 and binding.get('save_file_index')==0
        self.emit('reload_result',{'verified':passed,'instance':instance,'previous_instance':self.previous_instance,
                  'frame':frame,'flags':flags,'persistence':p,'saves':disk_snapshot(self.folder,self.hashes)})
        self.stopped=True
        self.message=('RESTART TEST PASSED: saved binding loaded. Quit Longshot and send binding-restart-report.txt.' if passed else
                      'RESTART TEST: loaded save has no verified binding; it may be an older save. Quit and send binding-restart-report.txt.')


def probe_environment(base,pipe,folder,profile,read_only=False):
    env=dict(base)
    env.update(HOS_CONTROL=pipe,HOS_CONTROL_AP='ro' if read_only else 'rw',HOS_CONTROL_MEM='ro',HOS_AP_REMOTE_PILOT='1',
               HOS_OPTIONS_FILE=str(Path(folder)/'user/longshot_options.ini'),HOS_MODS=str(profile))
    env.pop('HOS_FS_OVERLAY',None)
    return env


def sample_loop(bridge,trace,stop,emit,time_limit=600):
    """Own this connection in one worker; the menu connection never waits for Link."""
    deadline=time.monotonic()+time_limit;waiting=False;trace.cancelled=stop.is_set
    try:
        while not stop.is_set() and time.monotonic()<deadline and not trace.stopped:
            try:
                trace.step(bridge);waiting=False
            except Exception as error:
                # Only read-side timeouts get retried here. The bind call handles
                # its own uncertain outcome and sets attempted BEFORE dispatch.
                if getattr(error,'code',None)==3 or isinstance(error,TimeoutError):
                    trace.stable=0
                    if not waiting:emit('read_waiting',{'error':str(error),'bind_attempted':trace.attempted})
                    waiting=True
                else:
                    trace.stopped=True
                    trace.message='Diagnostic stopped. Quit Longshot and send '+trace.report_name+'.'
                    emit('trace_error',{'error':str(error),'bind_attempted':trace.attempted,'retry':False})
            stop.wait(1)
        if not stop.is_set() and not trace.stopped:
            trace.stopped=True
            trace.message='Diagnostic finished. Quit Longshot and send '+trace.report_name+'.'
            emit('time_limit',{'bind_attempted':trace.attempted})
    finally:bridge.close()
