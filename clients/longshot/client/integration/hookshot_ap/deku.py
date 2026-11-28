"""Use the passed durable native-check client for eleven chests, one boss pickup, four pots and three native tokens."""
from .forest import ForestSlice
from . import deku_data


class DekuEquipment(ForestSlice):
    data = deku_data

    async def read_flags(self):
        short=[i for i in self.ids if not self.markers[i].get('native64')]
        wide=[i for i in self.ids if self.markers[i].get('native64')]
        result=await self.game.call('oot_ap_read',flags=[self.markers[i]['hash'] for i in short],
                                    flags64=[str(self.markers[i]['hash']) for i in wide])
        flags,flags64=result.get('flags'),result.get('flags64')
        if not isinstance(flags,list) or len(flags)!=len(short) or not isinstance(flags64,list) or len(flags64)!=len(wide):
            return dict(result,flags=None)
        values=dict(zip(short,flags));values.update(zip(wide,flags64))
        return dict(result,flags=[values[i] for i in self.ids])
