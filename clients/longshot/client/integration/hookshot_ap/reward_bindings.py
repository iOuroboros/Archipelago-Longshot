"""Reviewed event reward sites, keyed by preserved SoH location names.

Several physical grant paths can represent ONE location. They must share one
receipt. Generic/rematch/negative grants are deliberately not matched by item.
"""
SONGS=(
 ('Song from Impa','Zelda',66,26,'ZeldaLullaby'),
 ('Song from Malon','Epona',50,27,'EponaSong'),
 ('Song from Saria','Saria',20,28,'SariaSong'),
 ("Song from Royal Family's Tomb",'Sun_03',30,29,'SunSong'),
 ('Song from Ocarina of Time','Time',93,30,'TimeSong'),
 ('Song from Windmill','Storm',21,31,'StormSong'),
 ('Sheik in Forest','Forest',11,32,'ForestMinuet'),
 ('Sheik in Crater','Fire',208,34,'FireBolero'),
 ('Sheik in Ice Cavern','Water',120,35,'WaterSerenade'),
 ('Sheik at Colossus','Spilit',11,36,'SpiritRequiem'),
 ('Sheik in Kakariko','Shadow',15,37,'ShadowNocturne'),
 ('Sheik at Temple','Shine',249,38,'LightPrelude'),
)
BINDINGS={n:dict(category='song',sites=[
    (f'Dm_MelodyGet_{flow}',event,'Item_Melody_'+item),
    ('Dm_SY_Ocarina',learning,'Item_Melody_'+item)]) for n,flow,event,learning,item in SONGS}
for name,flow,item in (
 ('Phantom Ganon','Forest','Forest'),('Volvagia','Fire','Fire'),('Morpha','Water','Water'),
 ('Bongo Bongo','Shadow','Shadow'),('Twinrova','Spirit','Spirit'),
):
    BINDINGS[name]=dict(category='boss_reward',sites=[
        (f'Dm_Awake_{flow}_Get'+suffix,22,'Item_Medal_'+item) for suffix in ('','.110')])
for name,flow,index,item,category in (
 ('Queen Gohma','Dm_Kokiri_0130',0,'Item_Stone_Forest','boss_reward'),
 ('King Dodongo','Dm_DeathMtTrail_0025',9,'Item_Stone_Fire','boss_reward'),
 ('Barinade','Dm_ZoraFountain_0030',0,'Item_Stone_Water','boss_reward'),
 ('LW Gift From Saria','Dm_Kokiri_0155',51,'Item_Ocarina_Fairy','npc'),
 ('HF Ocarina of Time Item','Dm_MelodyGet_Time',106,'Item_Ocarina_Time','npc'),
 ('Market ToT Light Arrow Cutscene','Dm_TimeTemple_0130',8,'Item_Arrow_Light','npc'),
 ('LW Skull Kid','Npc_SkullKid_Child',62,'Obj_Heart_Piece','npc'),
 ('Market Lost Dog','SubEvent_FindRichard',35,'Obj_Heart_Piece','npc'),
):BINDINGS[name]=dict(category=category,sites=[(flow,index,item)])

import json
from pathlib import Path
_EXTRA=json.loads(Path(__file__).with_name("overworld_event_bindings.json").read_text())
assert not set(_EXTRA)&set(BINDINGS)
BINDINGS.update(_EXTRA)

# Native reward amounts depend on the order in which songs are first played.
# The AP receipt instead identifies the melody; the compiler dispatches by song.
FROG_MELODIES = ("Zelda's Lullaby", "Epona's Song", "Saria's Song", "Sun's Song", "Song of Time")
for melody, song in enumerate(FROG_MELODIES):
    BINDINGS['ZR Frogs ' + song] = dict(category='npc', sites=[dict(
        flow='MiniGame_FrogTenors', event=(236,239,240,241,242)[melody],
        vanilla=(5,10,15,20,30)[melody], frog_melody=melody)])

BINDINGS['Kak 100 Gold Skulltula Reward'] = dict(category='npc', sites=[
    ('GatheringTokenGold', 250, 'Obj_Rupee_Gold'),
    dict(flow='GatheringTokenGold', event=573, vanilla='Obj_Rupee_Gold',
         subflow=['Dm_SY_GetInEvent','GetInEvent_NotTurn'])])
