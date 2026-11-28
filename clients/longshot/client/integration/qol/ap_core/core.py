"""Hookshot AP integration core. No live game adapter or playable world ships yet."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3

BUILD='e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348'
CATEGORIES=('chest','pot','crate','grass','tree','beehive','gold_skulltula')
SWORD='chest:16757992849254467386'
TRIAL_MEDALS = {
    'spiritual_stone': 'Trial of the Spiritual Stone',
    'five_sages': 'Trial of the Five Sages',
    'hero_of_time': 'Trial of the Hero of Time',
}

class IntegrationError(ValueError): pass

def stable_id(candidate):
    # Private namespace: stable across catalog order, unlike positional IDs.
    return 2_000_000_000+int.from_bytes(hashlib.blake2b(('Hookshot/AP/v1/'+candidate).encode(),digest_size=6).digest(),'big')

@dataclass(frozen=True)
class Settings:
    shuffle_chests: bool = True
    shuffle_pots: bool = False
    shuffle_crates: bool = False
    shuffle_grass: bool = False
    shuffle_trees: bool = False
    shuffle_beehives: bool = False
    shuffle_skulltulas: bool = False
    shuffle_kokiri_sword: bool = True
    dungeon_rewards: str = 'vanilla'
    waterfall: str = 'song_once'
    goal: str = 'ganon'
    trial_master_medals: str = 'off'

    def __post_init__(self):
        for k,v in vars(self).items():
            if k.startswith('shuffle_') and type(v) is not bool:raise IntegrationError(k+' must be bool')
        if self.goal!='ganon':raise IntegrationError('Defeating Ganon is the only goal')
        if self.dungeon_rewards!='vanilla':raise IntegrationError('Boss reward shuffle is not implemented; rewards remain vanilla')
        if self.waterfall not in ('vanilla','always_open','song_once'):raise IntegrationError('Unknown waterfall option')
        if self.trial_master_medals not in ('off','all_three'):raise IntegrationError('Unknown Trial Master medal option')

    def selected(self, row):
        if row['candidate_id']==SWORD:return self.shuffle_kokiri_sword
        option={'chest':'chests','pot':'pots','crate':'crates','grass':'grass','tree':'trees','beehive':'beehives','gold_skulltula':'skulltulas'}.get(row['category'])
        return bool(option and getattr(self,'shuffle_'+option))


def plan(catalog, settings):
    chosen=[{**c,'ap_location_id':stable_id(c['candidate_id'])} for c in catalog if settings.selected(c)]
    if len({c['candidate_id'] for c in chosen})!=len(chosen):raise IntegrationError('Duplicate candidate')
    if len({c['ap_location_id'] for c in chosen})!=len(chosen):raise IntegrationError('Location ID collision')
    blocked={}
    for c in chosen:
        reasons=[]
        for key,label in [('runtime_verified','collection signal unverified'),('vanilla_reward_suppressed','vanilla reward interception missing'),('logic_verified','region/item/age rule unverified')]:
            if c.get(key) is not True:reasons.append(label)
        if not c.get('native_bool64'):reasons.append('needs collection callback; no native flag')
        if reasons:blocked[c['candidate_id']]=reasons
    missing=[category for category in CATEGORIES if settings.selected({'candidate_id':'x','category':category}) and not any(c['category']==category for c in chosen)]
    side_objective = {
        'enabled': settings.trial_master_medals == 'all_three',
        'required_for_victory': False,
        'trials': dict(TRIAL_MEDALS),
        'runtime_verified': False,
        'blockers': ['Medal award signals and trial identities require game-side verification'],
    }
    return {'schema':1,'build':BUILD,'settings':vars(settings),'goal':'Defeat_Ganon:Complete',
            'trial_master_medals': side_objective,
            'locations':chosen,'blocked':blocked,'missing_categories':missing,'live_ready':bool(chosen) and not blocked and not missing}


def require_live(plan_data):
    # Deliberately gate the prototype: never turn a map census into playable checks.
    if not plan_data.get('live_ready') or plan_data.get('blocked') or plan_data.get('missing_categories'):
        raise IntegrationError('Live randomization unavailable: collection hooks and logic still need validation')
    raise IntegrationError('Game item adapter and full Ganon beatability validation are not implemented')


class Journal:
    """Seed/slot/save-bound, durable checks and delivery intents.

    A pending delivery after interruption is ambiguous. It is NEVER automatically
    resent: a future game-side transactional receipt is required for reconciliation.
    AP LocationChecks may be resent until acknowledged; the server deduplicates IDs.
    """
    def __init__(self,path,*,seed,team,slot,save_id,build=BUILD):
        if not all(isinstance(v,str) and v for v in (seed,save_id,build)):raise IntegrationError('Seed, save identity and build required')
        if build!=BUILD:raise IntegrationError('Unsupported build')
        if any(type(v) is not int or v<0 for v in (team,slot)):raise IntegrationError('Invalid AP slot identity')
        self.db=sqlite3.connect(Path(path),timeout=10)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY,ack INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS deliveries (idx INTEGER PRIMARY KEY,payload TEXT NOT NULL,state TEXT NOT NULL);
        ''')
        binding=json.dumps([seed,team,slot,save_id,build])
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('binding',binding))
        if self.db.execute('SELECT value FROM meta WHERE key=?',('binding',)).fetchone()[0]!=binding:
            self.db.close();raise IntegrationError('Journal belongs to another seed, slot, save or build')

    def close(self):self.db.close()

    @staticmethod
    def location_id(value):
        if type(value) is not int or not 0<value<2**53:raise IntegrationError('Invalid AP location ID')
        return value

    def check(self,location):
        with self.db:
            cur=self.db.execute('INSERT OR IGNORE INTO checks(id) VALUES (?)',(self.location_id(location),))
        return cur.rowcount==1

    def checks_packet(self):
        ids=[r[0] for r in self.db.execute('SELECT id FROM checks WHERE ack=0 ORDER BY id')]
        return {'cmd':'LocationChecks','locations':ids} if ids else None

    def acknowledge_checks(self,ids):
        ids=[self.location_id(i) for i in ids]
        with self.db:self.db.executemany('UPDATE checks SET ack=1 WHERE id=?',[(i,) for i in ids])

    def begin_delivery(self,index,item):
        if type(index) is not int or index<0:raise IntegrationError('Invalid received-item index')
        # Store the complete AP item identity; overlapping ReceivedItems must agree.
        if not isinstance(item,dict) or set(item)!={'item','location','player','flags'} or any(type(v) is not int for v in item.values()):raise IntegrationError('Invalid NetworkItem')
        payload=json.dumps(item,sort_keys=True)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row=self.db.execute('SELECT payload,state FROM deliveries WHERE idx=?',(index,)).fetchone()
            if row:
                if row[0]!=payload:raise IntegrationError('Received item history changed')
                if row[1]=='pending':raise IntegrationError('Uncertain delivery; reconcile game receipt, do not retry')
                self.db.commit();return False
            if index!=self.db.execute('SELECT COUNT(*) FROM deliveries WHERE state=?',('verified',)).fetchone()[0]:raise IntegrationError('Received item gap or pending delivery; request full Sync')
            self.db.execute('INSERT INTO deliveries VALUES (?,?,?)',(index,payload,'pending'))
            self.db.commit();return True
        except Exception:
            self.db.rollback();raise

    def confirm_delivery(self,index):
        with self.db:
            cur=self.db.execute("UPDATE deliveries SET state='verified' WHERE idx=? AND state='pending'",(index,))
            if cur.rowcount!=1:raise IntegrationError('No pending delivery at this index')

    def observe_trial_medal(self, trial, *, evidence_kind, authoritative=False):
        """Adapter contract only; no native medal signal has been mapped yet.

        A future adapter must establish a medal award for this exact bound save.
        A rematch clear, entry, best time or inventory grant is insufficient.
        Returns True only for the first verified observation of this medal.
        """
        if trial not in TRIAL_MEDALS:
            raise IntegrationError('Unknown trial identity')
        if authoritative is not True or evidence_kind != 'trial_master_medal_awarded':
            return False
        with self.db:
            cur = self.db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',
                                  ('trial_medal:' + trial, '1'))
        return cur.rowcount == 1

    def trial_progress(self, settings):
        """Verified journal observations, not a live inventory scan."""
        earned = [trial for trial in TRIAL_MEDALS if self.db.execute(
            'SELECT 1 FROM meta WHERE key=? AND value=?',
            ('trial_medal:' + trial, '1')).fetchone()]
        enabled = settings.trial_master_medals == 'all_three'
        return {'enabled': enabled, 'earned': earned, 'count': len(earned),
                'target': len(TRIAL_MEDALS),
                'complete': enabled and len(earned) == len(TRIAL_MEDALS),
                'required_for_victory': False}

    def observe_goal(self,*,quest,step,authoritative):
        if authoritative is not True or quest!='Defeat_Ganon' or step!='Complete':return False
        with self.db:self.db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('ganon_complete','1'))
        return True

    def goal_packet(self):
        if self.db.execute("SELECT 1 FROM meta WHERE key='ganon_complete'").fetchone():
            return {'cmd':'StatusUpdate','status':30}
        return None
