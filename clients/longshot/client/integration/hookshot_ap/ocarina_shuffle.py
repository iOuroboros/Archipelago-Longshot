"""Native free-play ownership and presentation for the two shuffled instrument gifts."""
from .access_contract import require
from .reward_events import clone_parameters

PLAY = 'Dm_SY_Ocarina'
GIFTS = {
    # flow: (vanilla actor, AP reward event, vanilla popup, Zelda Notes screenshot)
    'Dm_Kokiri_0155': ('Item_Ocarina_Fairy', 51, 52, 90),
    'Dm_MelodyGet_Time': ('Item_Ocarina_Time', 106, 255, 279),
}


def enabled(plan):
    keys = ('shuffle_fairy_ocarina', 'shuffle_ocarina_of_time')
    if not any(k in side for k in keys for side in (plan['options'], plan['slot_data'])):
        keys = ('shuffle_ocarinas',)  # Read previously generated profiles.
    values = []
    for key in keys:
        default = 0 if key == 'shuffle_ocarinas' else None
        value = plan['options'].get(key, default)
        server = plan['slot_data'].get(key, default)
        require(type(value) in (bool,int) and type(server) in (bool,int) and
                value in (0,1) and value == server, 'Instrument option mismatch: ' + key)
        values.append(value)
    return any(values)


def patch_instrument_events(editor, bindings, shuffle, auto_summon=False, query_donor=None):
    flow = editor.f
    if flow.name == PLAY and (shuffle or auto_summon):
        # EntryPoint0 calls the named free-play entry. Gate just that entry:
        # scripted demonstrations and the Song of Time lesson can run independently.
        entry, pointer = flow.entry_points()['PlayOcarinaFree']
        donor = flow.event(entry)
        require(donor['type'] == 'switch' and flow.actors()[donor['actor']]['queries'][donor['query']] ==
                'EventQueryCheckIsGet' and flow.params(donor['params']) == {'ActorName':'Item_Melody_ZeldaLullaby'},
                'Free-play entry changed')
        available = entry
        if auto_summon:
            from .quest_skips import pierre_free_play
            available = pierre_free_play(editor, entry, query_donor)
        first = 65535
        for name in ('Item_Ocarina_Time', 'Item_Ocarina_Fairy'):
            params = clone_parameters(editor, flow, donor['params'], {'ActorName': name})
            first = editor.add_switch(donor['actor'], donor['query'], params, [(0,available), (1,first)])
        editor.patches[pointer] = first
    elif flow.name in GIFTS:
        actor, grant, popup, screenshot = GIFTS[flow.name]
        row = next((row for row in bindings if row['event'] == grant), None)
        if row is None:
            return
        # Starting with an instrument displaces the original gift even with shuffle off.
        from .collection_effects import native_reward
        tiers = native_reward('Progressive Ocarina')
        canonical = native_reward('Fairy Ocarina' if actor == 'Item_Ocarina_Fairy' else 'Ocarina of Time')
        if row['actor'] == canonical or (not shuffle and row['actor'] in (actor, tiers)):
            return
        display = flow.event(popup)
        note = flow.event(screenshot)
        require((display['type'], display['flowchart'], display['entry']) ==
                ('subflow','GetPouchContent','DisplayGetByActorName') and
                flow.params(display['params']) == {'ActorName':actor}, 'Ocarina popup changed')
        require(note['type'] == 'action' and flow.actors()[note['actor']]['actions'][note['action']] ==
                'EventTriggerZeldaNotesRequestSendDailyScreenShot' and
                flow.params(note['params'])['TargetID'] == actor, 'Ocarina presentation changed')
        tail = display['next'] if note['next'] == popup else note['next']
        editor.redirect(screenshot, tail)
        editor.redirect(popup, display['next'])
