"""Eight saved chest markers; native chests grant local rewards, never AP replay."""
import json
from pathlib import Path
import time
from .core import Journal
from . import forest_data
from .core import BUILD
from .registry import digest
from .notifications import Notifications

class ForestSlice:
    items_handling = 0
    data = forest_data

    def __init__(self, plan, directory, game):
        self.plan = self.data.validate_plan(plan); self.game = game
        self.notifications = Notifications()
        self.journal = Journal(Path(directory) / 'checks.sqlite3', seed=plan['seed'], team=0, slot=1,
                               save_id='forest-' + digest(plan))
        self.ids = sorted(self.data.BY_ID); self.markers = self.data.markers(plan)
        self.validated = False; self.last_sent = 0; self.last_state = None
        self.status = Path(directory) / 'forest-status.json'
        self.server_checked = None

    def close(self): self.journal.close()

    def authenticate(self, packet, seed):
        self.validated = False
        self.server_checked = None
        if seed != self.plan['seed'] or type(packet.get('team')) is not int or packet['team'] != 0 or type(packet.get('slot')) is not int or packet['slot'] != 1:
            raise ValueError('Server seed/team/slot differs from this slice')
        if json.dumps(packet.get('slot_data'), sort_keys=True) != json.dumps(self.data.contract(), sort_keys=True):
            raise ValueError('Server contract differs')
        checked, missing = packet.get('checked_locations', []), packet.get('missing_locations', [])
        if any(type(i) is not int for i in checked + missing) or set(checked) | set(missing) != set(self.ids):
            raise ValueError('Server location registry differs')
        self.server_checked = list(checked)
        return {'cmd': 'LocationScouts', 'locations': self.ids, 'create_as_hint': 0}

    def placement(self, packet):
        if self.server_checked is None: raise ValueError('Authenticate before validating placements')
        rows = packet.get('locations', [])
        expected = {r['location']: r for r in self.plan['placements']}; seen = set()
        if len(rows) != len(expected): raise ValueError('Expected all scouted placements')
        for row in rows:
            if not isinstance(row, dict): row = dict(zip(('item', 'location', 'player', 'flags'), row))
            if any(type(row.get(k)) is not int for k in ('item', 'location', 'player')):
                raise ValueError('Invalid placement identifiers')
            key = row['location']
            if key in seen or key not in expected or any(row[k] != expected[key][k] for k in ('item', 'location', 'player')):
                raise ValueError('Server placement differs from installed native rewards')
            seen.add(key)
        # A server may restore an older AP save. Requeue our durable checks that
        # it now considers missing, but only after verifying the entire placement.
        with self.journal.db:
            self.journal.db.execute('UPDATE checks SET ack=0')
            self.journal.db.executemany('UPDATE checks SET ack=1 WHERE id=?', [(i,) for i in self.server_checked])
        self.validated = True; self.last_sent = 0

    def acknowledge(self, ids):
        if any(type(i) is not int or i not in self.data.BY_ID for i in ids): raise ValueError('Unknown acknowledged check')
        if self.validated:
            self.journal.acknowledge_checks(ids)
        elif self.server_checked is not None:
            self.server_checked = sorted(set(self.server_checked) | set(ids))

    def acknowledgement_text(self, ids):
        return 'Server acknowledged: ' + ', '.join(self.data.BY_ID[i]['name'] for i in ids)

    async def read_flags(self):
        return await self.game.call('oot_ap_read', flags64=[], flags=[self.markers[i]['hash'] for i in self.ids])

    async def tick(self, send, log):
        if not self.validated: return
        async def flush():
            pending = self.journal.checks_packet()
            if pending and time.monotonic() - self.last_sent >= 2:
                await send(pending); self.last_sent = time.monotonic()
        await flush()
        try:
            reply = await self.read_flags()
        except Exception:
            if self.last_state != 'waiting':
                await log('Chest checks waiting for gameplay. AP stays connected.'); self.last_state = 'waiting'
            return
        flags = reply.get('flags')
        if reply.get('ok') is not True or reply.get('build') != BUILD or reply.get('ap_protocol') != 1 or not isinstance(flags, list) or len(flags) != len(self.ids) or any(type(v) is not int or v not in (0, 1) for v in flags):
            if self.last_state != 'invalid':
                await log('Chest marker data unavailable for this build/profile; no checks sent.'); self.last_state = 'invalid'
            return
        self.last_state = 'ready'
        for key, opened in zip(self.ids, flags):
            if opened and self.journal.check(key):
                placement = next(row for row in self.plan['placements'] if row['location'] == key)
                name = next(name for name, item in self.data.ITEMS.items() if item['id'] == placement['item'])
                self.notifications.add('check:' + str(key), name)
                await log('Checked: ' + self.data.BY_ID[key]['name'] + '. Reward handled by the native pickup.')
        data = {'seed': self.plan['seed'], 'instance': reply.get('instance'), 'frame': reply.get('frame'),
                'chests': {self.data.BY_ID[i]['name']: v for i, v in zip(self.ids, flags)}}
        temp = self.status.with_suffix('.json.tmp'); temp.write_text(json.dumps(data, indent=2) + '\n'); temp.replace(self.status)
        await flush()
