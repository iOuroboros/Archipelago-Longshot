"""Read-only native unlock predicates for the 22 additive dungeon chests.

Translate the pinned SoH *location* rules through a restricted AST, never eval.
Region reachability stays in the generator and native layout. This does not
assert that provisional room placements faithfully reproduce those regions.
Live consumable use additionally needs actual stick/bombchu stock; no item or
puzzle-completion flag is ever manufactured by a gate.
"""
import ast,copy,hashlib,struct
from pathlib import Path
from .access_contract import require
from .added_chests import definitions

CHILD='Sequence_IsChildhood'
# Acquisition aliases checked against supplied native GameData by the compiler.
OWN={
 'KOKIRI_SWORD':('Weapon_Sword_Kokiri',), 'MASTER_SWORD':('Weapon_Sword_Master',),
 'BIGGORONS_SWORD':('Weapon_Sword_Biggoron',), 'BOOMERANG':('Item_Boomerang',),
 'LENS_OF_TRUTH':('Armor_GlassTruth',), 'IRON_BOOTS':('Armor_Adult_HeavyBoot',),
 'HOVER_BOOTS':('Armor_Adult_HoverBoot',),
 'HOOKSHOT':('Item_Hookshot','Item_Longshot'), 'LONGSHOT':('Item_Longshot',),
 'FAIRY_BOW':('Weapon_Range_Bow','Item_Quiver_Medium','Item_Quiver_Large'),
 'FAIRY_SLINGSHOT':('Weapon_Range_SlingShot','Item_BulletBag_Medium','Item_BulletBag_Large'),
 'BOMB_BAG':tuple('Item_BombBag_'+s for s in ('Small','Medium','Large')),
 'GORONS_BRACELET':('Armor_Child_Gauntlet_Goron','Armor_Adult_Gauntlet_Silver','Armor_Adult_Gauntlet_Gold'),
 'SILVER_GAUNTLETS':('Armor_Adult_Gauntlet_Silver','Armor_Adult_Gauntlet_Gold'),
 'ZELDAS_LULLABY':('Item_Melody_ZeldaLullaby',),
}
ADULT={'MASTER_SWORD','BIGGORONS_SWORD','FAIRY_BOW','HOOKSHOT','LONGSHOT','SILVER_GAUNTLETS','IRON_BOOTS','HOVER_BOOTS'}
CHILD_ITEMS={'KOKIRI_SWORD','FAIRY_SLINGSHOT','BOOMERANG','STICKS'}
KEYS={'SPIRIT_TEMPLE_SMALL_KEY':'SpiritTemple','SHADOW_TEMPLE_SMALL_KEY':'ShadowTemple','TRAINING_GROUND_SMALL_KEY':'GerudoTrainingGround'}
TRICKS={'OPEN_UNDERWATER_CHEST': 'Open Underwater Chest', 'LENS_BOTW': 'Lens BotW', 'LENS_SHADOW': 'Lens Shadow', 'LENS_SHADOW_PLATFORM': 'Lens Shadow Platform', 'SHADOW_UMBRELLA_HOVER': 'Shadow Umbrella Hover', 'SHADOW_UMBRELLA_CLIP': 'Shadow Umbrella Clip', 'SPIRIT_LOBBY_JUMP': 'Spirit Lobby Jump', 'LENS_GTG': 'Lens GTG', 'LENS_GANON': 'Lens Ganon', 'GANON_SPIRIT_TRIAL_HOOKSHOT': 'Ganon Spirit Trial Hookshot', 'HOOKSHOT_EXTENSION': 'Hookshot Extension'}


def both(*terms):return combine('and',terms)
def either(*terms):return combine('or',terms)
def combine(op,terms):
    terms=list(terms);identity=op=='and';absorbing=not identity
    if any(t is absorbing for t in terms):return absorbing
    terms=[t for t in terms if t is not identity]
    return identity if not terms else terms[0] if len(terms)==1 else (op,*terms)
def flag(name):return ('bool',name)
def negate(term):return not term if type(term) is bool else ('not',term)
def count(name,n):return ('int',name,n)


def item(name,options):
    if name in OWN:return either(*(flag('IsGet.'+s) for s in OWN[name]))
    if name=='LOWERED_WATER_INSIDE_BOTTOM_OF_THE_WELL':return flag('BottomOfTheWell_Room_01_WaterLevel_Down')
    if name=='STICKS':return count('PouchData.Item_DekuStick.StockNum',1)
    if name in ('BOMBCHU_BAG','BOMBCHUS_5'):
        require(options.get('bombchu_bag',0)==0,'Native Bombchu Bag progression is not implemented for chest gates')
        # Vanilla bag mode requires bombs capacity. Native live-use gate also
        # checks actual chus rather than pretending a refill source is present.
        return both(item('BOMB_BAG',options),count('PouchData.Item_Bombchu.StockNum',1))
    raise ValueError('Unimplemented native chest gate item: '+str(name))


def usable(name,options):
    result=item(name,options)
    if name in ADULT:result=both(result,negate(flag(CHILD)))
    if name in CHILD_ITEMS:result=both(result,flag(CHILD))
    if name=='LENS_OF_TRUTH':result=both(result,either(flag('IsGet.Item_FairyBless_MP'),flag('IsGet.Item_FairyBless_MPDouble')))
    if name=='ZELDAS_LULLABY':
        require(options.get('shuffle_ocarina_buttons',0)==0,'Native shuffled ocarina button gate is not implemented')
        result=both(result,either(flag('IsGet.Item_Ocarina_Fairy'),flag('IsGet.Item_Ocarina_Time')))
    return result


def translate(rule,options):
    tree=ast.parse('('+rule+')',mode='eval').body
    require(isinstance(tree,ast.Lambda) and len(tree.args.args)==1,'Invalid chest rule')
    def visit(n):
        if isinstance(n,ast.Name) and n.id=='bundle':return None
        if isinstance(n,ast.Constant) and type(n.value) is int:return n.value
        if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name) and n.value.id in ('Items','Tricks','Ages','LocalEvents'):return n.attr
        if isinstance(n,ast.List):return [visit(x) for x in n.elts]
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.BitAnd,ast.BitOr)):
            return (both if isinstance(n.op,ast.BitAnd) else either)(visit(n.left),visit(n.right))
        require(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and not n.keywords,'Unsupported chest gate expression')
        fn=n.func.id;args=[visit(x) for x in n.args]
        if fn=='True_' and not args:return True
        if fn=='is_child' and args==[None]:return flag(CHILD)
        if fn=='is_adult' and args==[None]:return negate(flag(CHILD))
        if fn=='has_item' and len(args)==2 and args[1] is None:return item(args[0],options)
        if fn=='can_use' and len(args)==2 and args[1] is None:return usable(args[0],options)
        if fn=='can_use_any' and len(args)==2 and args[1] is None:return either(*(usable(i,options) for i in args[0]))
        if fn=='small_keys' and len(args)==3 and args[2] is None:
            require(args[0] in KEYS and type(args[1]) is int and 1<=args[1]<=9,'Unreviewed key requirement')
            return count('DungeonInfo.'+KEYS[args[0]]+'.SmallKeyTotalNum',args[1])
        if fn=='can_do_trick' and len(args)==2 and args[1] is None:
            require(args[0] in TRICKS,'Unreviewed chest trick')
            return bool(options.get('enable_all_tricks',0) or TRICKS[args[0]] in options.get('tricks_in_logic',[]))
        if fn=='has_explosives' and args==[None]:return either(usable('BOMB_BAG',options),usable('BOMBCHU_BAG',options))
        if fn=='has_projectile' and len(args) in (1,2) and args[0] is None:
            age=args[1] if len(args)==2 else None
            require(age in (None,'CHILD','ADULT'),'Unknown projectile age')
            choices={'CHILD':('FAIRY_SLINGSHOT','BOOMERANG'),'ADULT':('HOOKSHOT','FAIRY_BOW'),None:('FAIRY_SLINGSHOT','BOOMERANG','HOOKSHOT','FAIRY_BOW')}[age]
            return either(usable('BOMB_BAG',options),usable('BOMBCHU_BAG',options),*(usable(i,options) for i in choices))
        if fn=='can_jump_slash_except_hammer' and args==[None]:
            return either(*(usable(i,options) for i in ('STICKS','KOKIRI_SWORD','MASTER_SWORD','BIGGORONS_SWORD')))
        if fn=='can_open_underwater_chest' and args==[None]:
            enabled=bool(options.get('enable_all_tricks',0) or TRICKS['OPEN_UNDERWATER_CHEST'] in options.get('tricks_in_logic',[]))
            return both(enabled,usable('IRON_BOOTS',options),usable('HOOKSHOT',options))
        raise ValueError('Unimplemented native chest gate helper: '+fn)
    return visit(tree.body)


def requirement(name,options):
    specs=definitions();require(name in specs,'Unknown added chest gate: '+name)
    for option in ('true_no_logic','enable_all_tricks','shuffle_ocarina_buttons'):
        value=options.get(option,0);require(type(value) is int and value in (0,1),'Chest gate option is not rolled: '+option)
    require(type(options.get('bombchu_bag',0)) is int and options.get('bombchu_bag',0) in (0,1,2),'Invalid Bombchu Bag option')
    require(isinstance(options.get('tricks_in_logic',[]),list) and all(type(t) is str for t in options.get('tricks_in_logic',[])),'Invalid chest trick selection')
    require(options.get('true_no_logic',0)==0,'No-logic mode is not supported by the full-world native compiler')
    return translate(specs[name]['addition']['canonical_logic']['rule'],options)


def evaluate(term,state):
    if type(term) is bool:return term
    op,*args=term
    if op=='bool':return bool(state.get(args[0],False))
    if op=='int':return state.get(args[0],0)>=args[1]
    if op=='not':return not evaluate(args[0],state)
    return (all if op=='and' else any)(evaluate(t,state) for t in args)


def tokens(term):
    from bymlw import U64
    from hashes import murmur3
    if type(term) is bool:
        # Native truth constants are expressed using a known flag, avoiding
        # undocumented numeric truth tokens. Age OR NOT(age) is always true.
        return tokens(either(flag(CHILD),negate(flag(CHILD))))+([] if term else [[U64(5)]])
    op,*args=term
    if op=='bool':return [[U64(0),U64(murmur3(args[0].encode()))]]
    if op=='int':return [[U64(18),U64(murmur3(args[0].encode()))],[U64(16),args[1]],[U64(5)]]
    if op=='not':return tokens(args[0])+[[U64(5)]]
    result=[]
    for i,t in enumerate(args):
        result+=tokens(t)
        if i:result.append([U64(3 if op=='and' else 4)])
    return result


def reads(term):
    if type(term) is bool:return {('Bool',CHILD)}
    if term[0] in ('bool','int'):return {('Bool' if term[0]=='bool' else 'Int',term[1])}
    return set().union(*(reads(t) for t in term[1:]))

TEMPLATE='Logic/FireTemple_Level_Room_13_Prefab_a00f.logic.module.ainb'
TEMPLATE_SHA='fd5ac67e96be6a3e53f40804d844dd539c9d6865f78afc6360b79b2fb67dafbc'
INSTANCE='Obj_TBox_A_02_61b5'


def gate_module(template,donor,name,expression):
    """Retain the native chest node and add a reader; drop the reward-flag writer.

    AINB sections use explicit offsets. The discarded last node's storage stays
    unreachable padding; the declared node table contains no save-write node.
    """
    from ainb import Ainb
    from ainbedit import Layout,u32
    from .ainb_gate import supported,append_bool_expression,wire_constant_bool,rename_file
    require(hashlib.sha256(template).hexdigest()==TEMPLATE_SHA,'Chest gate template changed')
    a=Ainb(template);layout=supported(template)
    require(a.n_nodes==2 and u32(template,0x14)==2 and a.node(0)['name']=='ActorLogicTreasureBox' and
            a.node(1)['name']=='TriggerGameDataSetBoolTrue' and layout.links(0)[1]==0 and
            all(x['src']==(-1,0) for x in a.node(0)['inputs']),'Chest gate template has unexpected dependencies')
    out=bytearray(template);struct.pack_into('<II',out,0x10,1,1)
    unlock=next(x for x in a.node(0)['inputs'] if x['name']=='Unlock')
    require(unlock['value']==1,'Chest gate template is not unlocked')
    struct.pack_into('<I',out,unlock['entry']+12,0)
    out,index=append_bool_expression(bytes(out),donor,4,expression)
    require(index==1,'Unexpected chest gate query index')
    out=wire_constant_bool(out,0,['Unlock'],index);out=rename_file(out,name)
    nodes=Ainb(out)
    require(nodes.n_nodes==2 and [nodes.node(i)['name'] for i in range(2)]==
            ['ActorLogicTreasureBox','HoldGameDataGetBoolExpSimple'],'Chest gate contains unexpected nodes')
    return out


def add_predicate(raw,expression,term):
    from bymlw import loads
    from hashes import murmur3
    from .bridge_conditions import append_expression
    data=loads(raw)[0]['Data']
    for kind,name in reads(term):
        matches=[r for r in data[kind] if r['Hash']==murmur3(name.encode())]
        require(len(matches)==1 and matches[0].get('SaveFileIndex')==0 and
                matches[0].get('ResetTypeValue')==(32 if name.startswith('PouchData.') else 8),
                'Missing or changed native chest gate field: '+name)
    if any(kind=='Int' for kind,_ in reads(term)):
        donor=[r for r in data['BoolExp'] if r['Hash']==murmur3(b'MiniGame_DampeRace_IsClearLeastOnce')]
        require(len(donor)==1 and donor[0]['Values']==[[18,2764477070],[16,1],[5]] and type(donor[0]['Values'][1][1]) is int,'Native integer threshold encoding changed')
    return append_expression(raw,expression,tokens(term),[name for kind,name in reads(term) if kind=='Bool'])


def compile_gates(romfs,reader,outputs,inputs,plan,compiled):
    """Publish private read-only modules, map references and predicates atomically."""
    specs=definitions();selected=[r for r in compiled if r.get('added_actor')]
    if not selected:return dict(compiled=[],runtime_verified=False)
    require(type(plan['options'].get('true_no_logic',0)) is int and plan['options'].get('true_no_logic',0)==0 and
            type(plan['slot_data'].get('true_no_logic',0)) is int and plan['slot_data'].get('true_no_logic',0)==0,
            'No-logic mode is not supported by the full-world native compiler')
    for option in ('tricks_in_logic','enable_all_tricks','bombchu_bag','bombchu_drops','shuffle_ocarina_buttons'):
        require(plan['options'].get(option)==plan['slot_data'].get(option),'Chest gate option/server mismatch: '+option)
    from bymlw import loads,dumps,U64
    from .bridge_conditions import GRAPH as DONOR,GRAPH_SHA
    from .chest_marker import patch_sizes
    root=Path(romfs);hashes={};changes={};growth={};added={};maps={};reports=[]
    def read(rel,expected=None,original_only=False):
        original=reader.decompress((root/rel).read_bytes());sha=hashlib.sha256(original).hexdigest()
        require(expected is None or sha==expected,'Dungeon gate source changed: '+rel);hashes[rel]=sha
        return original if original_only else reader.decompress(outputs.get(rel,(root/rel).read_bytes()))
    template=read(TEMPLATE,TEMPLATE_SHA,True);donor=read(DONOR,GRAPH_SHA,True)
    gd=list(root.glob('GameData/GameDataList.Product.*.byml.zs'));budget=list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(gd)==len(budget)==1,'Missing gate GameData or resource sizes')
    gd=gd[0].relative_to(root).as_posix();budget=budget[0].relative_to(root).as_posix()
    before=read(gd);data=before
    for row in selected:
        spec=specs[row['location']];term=requirement(row['location'],plan['options'])
        # A recorded check stays open even if Link changes age or spends ammo.
        term=either(flag(row['flag']),term)
        identity=hashlib.sha256(row['flag'].encode()).hexdigest()
        name='LongshotAP_ChestGate_'+identity[:24]+'.logic.module'
        expression='LongshotAP_ChestGate_'+identity[:24]
        rel='Logic/'+name+'.ainb'
        require(rel not in outputs and rel not in changes and not (root/rel).exists(),'Private dungeon gate module collision')
        blob=gate_module(template,donor,name,expression);changes[rel]=blob;added[rel]=len(blob)
        data=add_predicate(data,expression,term)
        map_rel=spec['map']
        if map_rel not in maps:
            raw=read(map_rel,spec['map_sha256']);scene,meta=loads(raw);maps[map_rel]=(raw,scene,meta)
        scene=maps[map_rel][1]
        matches=[a for a in scene['Actors'] if str(a['Hash'])==spec['actor']]
        require(len(matches)==1 and matches[0]['Gyaml']==spec['native_class'],'Missing added actor for dungeon gate')
        require(not any(str(ref.get('Reference'))==spec['actor'] for g in scene.get('AiGroups',[]) for ref in g['References']),
                'Added chest already has a native controller')
        group=int.from_bytes(hashlib.sha256(('LongshotAP/chest-gate/'+identity).encode()).digest()[:8],'little')
        require(group and group not in {int(a['Hash']) for a in scene['Actors']}|{int(g['Hash']) for g in scene.get('AiGroups',[])},'Chest gate group identity collision')
        scene.setdefault('AiGroups',[]).append(dict(Hash=U64(group),Logic='Logic/Module/LongshotAP_ChestGate/'+name+'.ain',
            References=[dict(Id=INSTANCE,Path=INSTANCE,Reference=U64(int(spec['actor'])))]))
        reports.append(dict(location=row['location'],module=rel,group=str(group),expression=expression,
            reads=[dict(kind=k,name=n) for k,n in sorted(reads(term))],predicate=term,
            native_unlock_wired=True,canonical_location_rule=True,region_access_verified=False,
            physical_puzzle_completion_verified=False,runtime_verified=False))
    changes[gd]=data;growth[gd.removesuffix('.zs')]=len(data)-len(before)
    for rel,(raw,scene,meta) in maps.items():
        changes[rel]=dumps(scene,**meta);require(loads(changes[rel])[0]==scene,'Dungeon gate map roundtrip failed')
        growth[rel.removesuffix('.zs')]=len(changes[rel])-len(raw)
    changes[budget]=patch_sizes(read(budget),growth,added)
    packed={p:reader.zstd.ZstdCompressor(level=10).compress(b) if p.endswith('.zs') else b for p,b in changes.items()}
    require(all(reader.decompress(packed[p])==b for p,b in changes.items()),'Dungeon gate compression failed')
    outputs.update(packed);inputs.update(hashes)
    return dict(compiled=reports,native_installable=False,runtime_verified=False)
