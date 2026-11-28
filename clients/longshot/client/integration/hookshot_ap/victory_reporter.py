"""Durable save-bound victory evidence and idempotent AP completion reporting."""
import json
from .access_contract import digest, require
from .goals import complete
from .victory_contract import contract


class VictoryReporter:
    def __init__(self, journal, goal):
        self.journal = journal
        self.spec = contract(goal)
        self.sent = False
        self.binding = json.loads(self._get('binding'))
        existing = self._get('victory/contract')
        require(existing in (None, digest(self.spec)), 'Victory settings differ from this save journal')
        with journal.db:
            journal.db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',
                               ('victory/contract', digest(self.spec)))

    def _get(self, key):
        row = self.journal.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return row[0] if row else None

    def reconnect(self):
        self.sent = False

    async def report(self, snapshot, send):
        # Authentication and the adapter's binding check precede this call. A
        # current save observation is mandatory even after reconnect/restart.
        require(snapshot.get('save_id') == self.binding[3], 'Victory belongs to a different save')
        require(type(snapshot.get('ganon')) is bool and isinstance(snapshot.get('medals'), dict),
                'Missing authoritative victory observations')
        medals = snapshot['medals']
        require(all(type(v) is bool for v in medals.values()), 'Invalid medal observations')
        row = self._get('victory/evidence')
        evidence = json.loads(row) if row else {'ganon': False, 'medals': {}}
        # Remember real Ganon across the pre-fight checkpoint restored after
        # credits. Require all medals together on the current bound save, not a
        # union of partial medal sets from different save revisions.
        finished = complete(self.spec['goal'], **evidence)
        evidence['ganon'] |= snapshot['ganon']
        if not finished:
            evidence['medals'] = {name: medals.get(name, False) for name in self.spec['medal_flags']}
        with self.journal.db:
            self.journal.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',
                                   ('victory/evidence', json.dumps(evidence, sort_keys=True)))
        if self.sent or not complete(self.spec['goal'], **evidence):
            return False
        await send({'cmd': 'StatusUpdate', 'status': self.spec['status']})
        self.sent = True
        return True
