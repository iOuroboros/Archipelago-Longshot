"""Guarded one-time recovery of UNCONFIRMED enrollment, never item delivery.

Requires the successful copied-save restart evidence and unchanged original
profile. Backs up user files and SQLite, then journals the new process identity
before the native bind. It cannot clear a queue, reassign confirmed enrollment,
retry an item, or retry an uncertain recovery. Save files are never edited here.
"""
import json
from pathlib import Path
import sqlite3
from .binding_probe import prepare_copy,resume_copy,Trace,disk_snapshot
from .remote_data import BUILD,validate_plan,marker_hashes
from .registry import digest


def database_state(db):
    return {name:db.execute('SELECT '+columns+' FROM '+name+' ORDER BY '+order).fetchall()
            for name,columns,order in (('meta','key,value','key'),('checks','id,ack','id'),
                ('inbox','idx,payload','idx'),('deliveries','idx,payload,state','idx'))}


def read_database(path):
    path=Path(path).absolute()
    if not path.is_file() or path.resolve()!=path:raise ValueError('Original journal is missing or redirected')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        return database_state(db)


def check_unconfirmed(state,plan,expected_binding):
    validate_plan(plan);meta=dict(state['meta'])
    identity=[plan['seed'],0,2,'pilot-'+digest(plan),BUILD]
    if json.loads(meta.get('binding','null'))!=identity:raise ValueError('Journal seed/slot identity differs')
    binding=json.loads(meta.get('remote/save','null'))
    if binding!=expected_binding or not binding or binding.get('state')!='enrolling':
        raise ValueError('Only the original unconfirmed enrollment can be recovered')
    if state['deliveries']:raise ValueError('Recovery refused: an item delivery was already attempted')
    if 'remote/recovery' in meta or 'recovery_attempt' in binding:
        raise ValueError('Recovery already attempted; preserve the report, do not retry')


def prepare_recovery(source,probe_root,plan,write_report,restart_report,backup):
    """Called only with the game closed, before launching the original profile."""
    _,original,previous,_=resume_copy(source,probe_root,plan,write_report)
    restart_report=Path(restart_report)
    if restart_report.stat().st_size>2*1024*1024:raise ValueError('Restart report oversized')
    events=[json.loads(line) for line in restart_report.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if any(not isinstance(e,dict) for e in events):raise ValueError('Malformed restart report')
    starts=[e for e in events if e.get('event')=='start' and e.get('diagnostic')=='binding-copy-reload-v1']
    passed=[e for e in events if e.get('event')=='reload_result' and e.get('verified') is True]
    write_start=next(json.loads(line) for line in Path(write_report).read_text(encoding='utf-8-sig').splitlines() if line.strip())
    if (len(starts)!=1 or starts[0].get('probe')!=write_start.get('probe') or len(passed)!=1
        or passed[0].get('flags')!=[1,0,0,0,0,0,0] or passed[0].get('previous_instance')!=previous
        or not passed[0].get('instance') or passed[0]['instance']==previous
        or not any(e.get('event')=='final_saves' and e.get('game_closed') is True for e in events)
        or not any(e.get('event')=='original_verification' and e.get('user_files_unchanged') is True
                   and e.get('journal_state_unchanged') is True for e in events)):
        raise ValueError('A successful copied-save restart with unchanged original state is required')
    source,backup=Path(source),Path(backup)
    expected=read_database(source/'checks.sqlite3')
    check_unconfirmed(expected,plan,original['journal']['binding'])
    # Reuse the checked, bounded real-copy path; no hard links and no save edits.
    manifest=prepare_copy(source,backup,plan)
    with sqlite3.connect((source/'checks.sqlite3').absolute().as_uri()+'?mode=ro',uri=True) as src:
        with sqlite3.connect(backup/'checks.sqlite3') as dst:
            dst.execute('PRAGMA synchronous=FULL');src.backup(dst)
    if read_database(backup/'checks.sqlite3')!=expected or read_database(source/'checks.sqlite3')!=expected:
        raise ValueError('Journal changed while backing up; no recovery launched')
    manifest.update(purpose='unconfirmed-enrollment-recovery-backup',recovery_id=backup.name)
    (backup/'recovery.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    return manifest,expected


def record_attempt(source,plan,expected,backup_id,instance):
    """Commit the process identity BEFORE any native bind; never reset history."""
    if not isinstance(instance,str) or not instance:raise ValueError('Game instance is required')
    path=(Path(source)/'checks.sqlite3').absolute()
    if path.resolve()!=path:raise ValueError('Redirected recovery journal')
    with sqlite3.connect(path.as_uri()+'?mode=rw',uri=True) as db:
        db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
        current=database_state(db)
        if current!=expected:raise ValueError('Journal changed or recovery was already attempted; no bind sent')
        binding=json.loads(dict(expected['meta'])['remote/save'])
        check_unconfirmed(current,plan,binding)
        updated=dict(binding,instance=instance,recovery_attempt=backup_id)
        db.execute("UPDATE meta SET value=? WHERE key='remote/save'",(json.dumps(updated,sort_keys=True),))
        db.execute('INSERT INTO meta VALUES (?,?)',('remote/recovery',json.dumps({'state':'attempted','backup':backup_id,'instance':instance},sort_keys=True)))
    return updated


def preserved_history(source,expected):
    actual=read_database(Path(source)/'checks.sqlite3')
    without_binding=lambda rows:[r for r in rows if r[0] not in ('remote/save','remote/recovery')]
    return (all(actual[k]==expected[k] for k in ('checks','inbox','deliveries'))
            and without_binding(actual['meta'])==without_binding(expected['meta']))


class RecoveryTrace(Trace):
    def __init__(self,source,plan,emit,expected,backup_id,snapshot=None):
        super().__init__(source,plan,emit,snapshot)
        self.label='ENROLLMENT RECOVERY';self.save_label='original test game';self.report_name='binding-recovery-report.txt'
        self.message='ENROLLMENT RECOVERY: load your existing original test save. Do not start a New Game or connect to AP.'
        self.before_bind=lambda instance:record_attempt(source,plan,expected,backup_id,instance)
        self.saved=False

    def step(self,bridge):
        super().step(bridge)
        if self.attempted and self.current_flags and self.current_flags[0]:
            self.message='ENROLLMENT RECOVERY: SAVE the original test game, close the pause menu, and wait for RECOVERY SAVED.'
            saves=disk_snapshot(self.folder,marker_hashes(self.plan))
            if any('error' not in s and len(s.get('candidates',[]))==7
                   and len(s['candidates'][0])==1 and s['candidates'][0][0]['value']==1 for s in saves):
                self.saved=True
                self.message='RECOVERY SAVED: quit Longshot completely, then use 6-Play-Remote.cmd. No item has been delivered yet.'
