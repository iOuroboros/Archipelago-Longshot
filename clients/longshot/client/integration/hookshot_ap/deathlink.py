"""Ephemeral AP DeathLink events. Only the game thread can accept a death."""
import math
import time
from collections import deque

from .core import BUILD


class DeathLink:
    def __init__(self, pilot, slot):
        self.pilot = pilot
        self.slot = slot
        self.seen = deque(maxlen=256)
        self.reset()

    def reset(self):
        self.baseline = None
        self.ready_until = 0
        self.pending = None

    def receive(self, packet):
        data = packet.get('data')
        tags = packet.get('tags')
        if not isinstance(tags, list) or 'DeathLink' not in tags or not isinstance(data, dict):
            return
        source, timestamp = data.get('source'), data.get('time')
        if (not isinstance(source, str) or not source or source == self.slot
                or type(timestamp) not in (int, float) or not 0 < timestamp < 1e15 or not math.isfinite(timestamp)):
            return
        key = (source, timestamp)
        if key in self.seen:
            return
        self.seen.append(key)
        if time.monotonic() < self.ready_until and self.pending is None:
            self.pending = (source[:100], self.ready_until)

    async def tick(self, send, log):
        pilot = self.pilot
        pending, self.pending = self.pending, None
        try:
            binding = pilot.base.meta('save')
            if (not pilot.validated or not binding or binding.get('state') != 'confirmed'
                    or binding.get('path') != pilot.base.save_path()):
                self.reset()
                return
            kill = pending is not None and time.monotonic() < pending[1]
            result = await pilot.game.call('oot_ap_death', flags=[pilot.base.hashes[0]],
                                           op='kill' if kill else 'status')
        except (OSError, ValueError, RuntimeError, TimeoutError):
            self.ready_until = 0
            return
        if (result.get('ok') is not True or result.get('build') != BUILD
                or result.get('death_protocol') != 1 or not result.get('instance')
                or type(result.get('deaths')) is not int):
            self.reset()
            return
        current = (result['instance'], result['deaths'])
        old, self.baseline = self.baseline, current
        self.ready_until = time.monotonic() + 1.5 if result['state'] == 'ready' else 0
        if result['state'] == 'inactive':
            self.baseline = None
            return
        if kill and result['state'] == 'requested':
            await log(f'DeathLink from {pending[0]}.')
        if old and old[0] == current[0] and current[1] > old[1]:
            await send({'cmd': 'Bounce', 'tags': ['DeathLink'],
                        'data': {'time': time.time(), 'source': self.slot,
                                 'cause': f'{self.slot} fell in Hyrule.'}})
            await log('Shared your death with DeathLink.')
