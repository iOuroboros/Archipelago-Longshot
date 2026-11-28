"""Independent read-only connection; cancellation never closes a pipe under an active worker."""
import asyncio

class PilotReader:
    def __init__(self, game):
        self.game = game
        self.pending = None
        self.closed = False

    async def call(self, cmd, **fields):
        if self.closed:
            raise RuntimeError('Chest scanner is closed')
        if cmd != 'oot_ap_read' or set(fields) not in ({'flags64'}, {'flags64','flags'}):
            raise ValueError('Chest scanner accepts read-only flag requests')
        return await self._call(cmd, **fields)

    async def _call(self, cmd, **fields):
        if self.closed:raise RuntimeError('Game connection is closed')
        # A canceled monitor may leave a read running. Drain it before another read;
        # a read has no inventory/save side effects and must not monopolize the menu pipe.
        if self.pending is not None:
            try:
                await asyncio.shield(self.pending)
            except Exception:
                pass
            self.pending = None
        self.pending = asyncio.create_task(self.game.call(cmd, **fields))
        try:
            return await asyncio.shield(self.pending)
        finally:
            if self.pending.done():
                self.pending = None

    async def close(self):
        self.closed = True
        cancelled = False
        try:
            if self.pending is not None:
                while not self.pending.done():
                    try:
                        await asyncio.shield(self.pending)
                    except asyncio.CancelledError:
                        # Canceling to_thread's await does not stop its OS worker.
                        # Drain the shielded read before releasing its handle.
                        cancelled = True
                    except Exception:
                        break
                if not self.pending.cancelled():
                    self.pending.exception()  # retrieve a failed read without masking shutdown
        finally:
            self.pending = None
            self.game.close()
        if cancelled:
            raise asyncio.CancelledError


class RemoteReader(PilotReader):
    """Same cancellation/drain discipline for the explicit remote pilot mailbox."""
    async def call(self,cmd,**fields):
        if cmd=='oot_ap_read':return await super().call(cmd,**fields)
        if cmd!='oot_ap_remote' or set(fields)!={'op','index','kind','flags'}:
            raise ValueError('Remote pilot accepts only its bounded receipt protocol')
        return await self._call(cmd,**fields)


class VictoryReader(RemoteReader):
    """Victory observer may enroll, but can never dispatch an item grant."""
    async def call(self,cmd,**fields):
        if cmd=='oot_ap_victory' and set(fields)=={'flags'}:
            return await self._call(cmd,**fields)
        if cmd=='oot_ap_remote' and fields.get('op') in ('status','bind'):
            return await super().call(cmd,**fields)
        raise ValueError('Victory observer accepts Boolean reads and save enrollment only')


class FullCollectionReader(VictoryReader):
    """Atomic receipt snapshots plus restricted save enrollment/goal reads."""
    async def call(self,cmd,**fields):
        if cmd=='oot_ap_snapshot' and set(fields)=={'flags'}:
            return await self._call(cmd,**fields)
        return await super().call(cmd,**fields)


class FullWorldReader(FullCollectionReader):
    """Prepared incoming event request; no arbitrary actor or raw save write."""
    async def call(self,cmd,**fields):
        if cmd == 'oot_ap_death' and set(fields) == {'flags', 'op'}:
            flags = fields['flags']
            if (fields['op'] in ('status', 'kill') and isinstance(flags, list) and len(flags) == 1
                    and type(flags[0]) is int and 0 < flags[0] < 2**32):
                return await self._call(cmd, **fields)
            raise ValueError('Invalid DeathLink save binding or operation')
        if cmd=='oot_ap_event' and set(fields)=={'event','flags','expected'}:
            return await self._call(cmd,**fields)
        return await super().call(cmd,**fields)
