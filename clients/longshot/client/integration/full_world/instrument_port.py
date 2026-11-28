"""Adapt the pinned SoH progressive instrument pool to two independent Longshot items."""


def adapt(text, relative):
    def replace(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('Review upstream instrument rule in ' + relative + ': ' + old)
        text = text.replace(old, new)

    if relative == 'Items.py':
        replace('Items.PROGRESSIVE_OCARINA: SohItemData(52, IC.progression | IC.useful, 2, tags=GroupTag.Ocarina),','')
        for symbol, number in [('FAIRY_OCARINA', 30001), ('OCARINA_OF_TIME', 30002)]:
            replace(f'Items.{symbol}: SohItemData(None)',f'Items.{symbol}: SohItemData({number}, IC.progression | IC.useful, 1, tags=GroupTag.Ocarina)')
        replace('Items.PROGRESSIVE_OCARINA: (Items.FAIRY_OCARINA, Items.OCARINA_OF_TIME),','')
    elif relative == 'Enums.py':
        replace('OCARINA_OF_TIME = "Ocarina Of Time"', 'OCARINA_OF_TIME = "Ocarina of Time"')
    elif relative == 'Options.py':
        replace('class ShuffleOcarinas(Toggle):', '''class ShuffleFairyOcarina(Toggle):
    """On places the Fairy Ocarina in the pool. Off keeps it with Saria on the forest bridge."""
    display_name = "Shuffle Fairy Ocarina"


class ShuffleOcarinaOfTime(Toggle):
    """On places the Ocarina of Time in the pool. Off keeps it at the Hyrule Field moat."""
    display_name = "Shuffle Ocarina of Time"


class ShuffleOcarinas(Toggle):''')
        replace('    shuffle_ocarinas: ShuffleOcarinas','    shuffle_fairy_ocarina: ShuffleFairyOcarina\n    shuffle_ocarina_of_time: ShuffleOcarinaOfTime')
        replace('    start_with_ocarina: StartWithOcarina\n','')
        replace('                    self.shuffle_ocarinas == ShuffleOcarinas.option_false,','                    not self.shuffle_ocarina_of_time,')
        replace('        ShuffleOcarinas,','        ShuffleFairyOcarina,\n        ShuffleOcarinaOfTime,')
        text=text.replace('        StartWithOcarina,\n','')
    elif relative == 'ItemPool.py':
        replace('            if world.options.shuffle_ocarinas and not world.options.start_with_ocarina == "ocarina_of_time":\n                items_to_create[Items.PROGRESSIVE_OCARINA] += 1','')
        replace('''    if world.options.start_with_ocarina == "fairy_ocarina":
        world.precollect_from_pool(Items.PROGRESSIVE_OCARINA)

    if world.options.start_with_ocarina == "ocarina_of_time":
        world.precollect_from_pool(Items.PROGRESSIVE_OCARINA)
        world.precollect_from_pool(Items.PROGRESSIVE_OCARINA)''','')
    elif relative == 'Regions.py':
        start=text.index('    if not world.options.shuffle_ocarinas:')
        end=text.index('\n',text.index('place_from_pool(Locations.HF_OCARINA_OF_TIME_ITEM',start))
        text=text[:start]+'''    if not world.options.shuffle_fairy_ocarina:
        place_from_pool(Locations.LW_GIFT_FROM_SARIA, Items.FAIRY_OCARINA, world)
    if not world.options.shuffle_ocarina_of_time:
        place_from_pool(Locations.HF_OCARINA_OF_TIME_ITEM, Items.OCARINA_OF_TIME, world)'''+text[end:]
    elif relative == 'location_access/overworld/temple_of_time.py':
        replace('Events.TIME_TRAVEL, lambda bundle: True_()', '''Events.TIME_TRAVEL, lambda bundle:
            has_item(Items.MASTER_SWORD, bundle) if world.options.starting_age == "adult"
            and world.options.shuffle_master_sword else True_()''')
    elif relative == 'LogicHelpers.py':
        replace('    if item == Items.STICKS:', '''    if item == Items.FAIRY_OCARINA:
        return HasAny(Items.FAIRY_OCARINA, Items.OCARINA_OF_TIME)

    if item == Items.STICKS:''')
    elif relative == '__init__.py':
        replace('            "shuffle_ocarinas": self.options.shuffle_ocarinas.value,','            "shuffle_fairy_ocarina": self.options.shuffle_fairy_ocarina.value,\n            "shuffle_ocarina_of_time": self.options.shuffle_ocarina_of_time.value,')
        replace('            "start_with_ocarina": self.options.start_with_ocarina.value,\n','')
    elif relative == 'UniversalTracker.py':
        replace('            world.options.shuffle_ocarinas.value = world.passthrough["shuffle_ocarinas"]','            world.options.shuffle_fairy_ocarina.value = world.passthrough["shuffle_fairy_ocarina"]\n            world.options.shuffle_ocarina_of_time.value = world.passthrough["shuffle_ocarina_of_time"]')
        text=''.join(l for l in text.splitlines(keepends=True) if 'world.options.start_with_ocarina.value' not in l)
    elif relative == 'Presets.py':
        text=''.join(l.replace('"shuffle_ocarinas"', '"shuffle_fairy_ocarina"')+l.replace('"shuffle_ocarinas"', '"shuffle_ocarina_of_time"')
                     if '"shuffle_ocarinas"' in l else l for l in text.splitlines(keepends=True) if '"start_with_ocarina"' not in l)
    return text
