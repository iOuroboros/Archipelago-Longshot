"""Access, scene skips and age-travel test overlays for the separate Hookshot AP kit."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/'support'))
sys.path.insert(0, str(HERE))
from reader import Reader
from hashes import murmur3
from ap_location_snapshot import snapshot
from access_patches import (require, flag_defaults, wire_door, wire_first_draw,
                            skip_deku_wrapper, skip_deku_scene, FOREST, DOOR, MOUTH)

BUILD = 'e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348'
SELECTION = HERE/'selected-profile.json'
PATCH_REVISION = 'qol-test-4'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def single(paths, label):
    paths = list(paths)
    require(len(paths) == 1, 'Expected one '+label)
    return paths[0]


def make_outputs(romfs, settings):
    reader = Reader(romfs)
    expected = json.loads((HERE/'input-sha256.json').read_text())
    outputs, inputs = {}, {}
    def load(path):
        raw = reader.decompress(path.read_bytes())
        require(sha(raw) == expected[path.name], 'Unsupported or modified input: '+path.name)
        inputs[path.relative_to(romfs).as_posix()] = sha(raw)
        return raw
    def patch(path, fn):
        raw = load(path); modified = fn(raw)
        require(len(raw) == len(modified), 'Patch unexpectedly changes resource size')
        if path.suffix == '.zs':
            packed = reader.zstd.ZstdCompressor(level=10).compress(modified)
            require(reader.decompress(packed) == modified, 'Compression verification failed')
        else:
            packed = modified
        outputs[path.relative_to(romfs).as_posix()] = packed
    flags = {}
    if settings['forest_exit'] == 'open':
        flags[FOREST] = False
    if settings['door_of_time'] == 'open':
        flags[DOOR] = True
        patch(romfs/'Logic/Market_Common_f252.logic.module.ainb', wire_door)
        patch(romfs/'Logic/Market_Child_Prefab_e700.logic.module.ainb', wire_first_draw)
    if settings['deku_tree'] == 'open_skip_intro':
        flags[MOUTH] = True
        for name, fn in [('Meet_DekuTree', skip_deku_wrapper), ('Dm_Kokiri_0075', skip_deku_scene)]:
            path = single([p for p in [romfs/'Event/EventFlow'/f'{name}.bfevfl.zs', romfs/'EventFlow'/f'{name}.bfevfl.zs'] if p.is_file()], name)
            patch(path, fn)
    if flags:
        path = single((romfs/'GameData').glob('GameDataList.Product.*.byml.zs'), 'GameData list')
        patch(path, lambda raw: flag_defaults(raw, flags))
    from qol_patches import MIDO, apply_spec, set_input, move_sheik
    def patch_more(path, fn):
        # Validate original input, then compose with any selected access patch.
        original = load(path)
        relative = path.relative_to(romfs).as_posix()
        current = reader.decompress(outputs[relative]) if relative in outputs else original
        modified = fn(current)
        require(len(modified)==len(original), 'QoL patch changed resource size')
        packed = reader.zstd.ZstdCompressor(level=10).compress(modified) if path.suffix=='.zs' else modified
        require(reader.decompress(packed)==modified,'QoL compression verification failed')
        outputs[relative]=packed
    specs=json.loads((HERE/'qol-event-patches.json').read_text())
    groups=[k for k in ['mido','intro','temple_scenes','fairy_ocarina','shield_tutorial','shield_purchase','rooftop_fairy','castle_reveal','quick_pickup','quick_chests'] if settings.get(k)=='on']
    # Opening Mido's gate must not indirectly enable a free shop shield.
    if settings.get('mido')=='on' and 'shield_purchase' not in groups:
        groups.append('shield_purchase')
    if settings.get('owls') in ('talks','all'): groups.append('owl_talks')
    if settings.get('owls')=='all': groups.append('owl_rides')
    for group in groups:
        for filename,spec in specs[group].items():
            path=single([p for p in [romfs/'Event/EventFlow'/filename,romfs/'EventFlow'/filename] if p.is_file()],filename)
            patch_more(path,lambda raw,spec=spec:apply_spec(raw,spec))
    from extra_patches import wire, waterfall, bottle_recovery
    if settings.get('quick_pickup')=='on' or settings.get('quick_chests')=='on':
        from extra_patches import skip_get_messages
        filename='GetPouchContent.bfevfl.zs'
        path=single([p for p in [romfs/'Event/EventFlow'/filename,romfs/'EventFlow'/filename] if p.is_file()],filename)
        patch_more(path,skip_get_messages)
    if settings.get('quick_chests')=='on':
        from extra_patches import chest_animation_async
        filename='Dm_SY_Treasurebox.bfevfl.zs'
        path=single([p for p in [romfs/'Event/EventFlow'/filename,romfs/'EventFlow'/filename] if p.is_file()],filename)
        patch_more(path,chest_animation_async)
    if settings.get('dampe_hut')=='open':
        patch_more(romfs/'Logic/Graveyard_Child_Prefab_789e.logic.module.ainb',
                   lambda raw:wire(raw,4,'EnableOpen',(3,1),(-1,0),True))
    if settings.get('waterfall') in ('always_open','song_once'):
        patch_more(romfs/'Logic/ZoraRiver_Common_39bb.logic.module.ainb',lambda raw:waterfall(raw,settings['waterfall']))
    if settings.get('bottle_recovery')=='fast':
        for name in ['Dm_SY_OutBottle','Dm_SY_OutBottleFairy']:
            path=single([p for p in [romfs/'Event/EventFlow'/f'{name}.bfevfl.zs',romfs/'EventFlow'/f'{name}.bfevfl.zs'] if p.is_file()],name)
            patch_more(path,bottle_recovery)
    more_flags={}
    if settings.get('mido')=='on':
        more_flags.update({MIDO:False,'KokiriForest_Npc_Kokiri_Mido_Child_Talk_01':True,
                          'KokiriForest_Npc_Kokiri_Mido_Child_Talk_02':True})
    if settings.get('intro')=='on':
        more_flags.update({'HavePlayedEvent.Dm_Kokiri_0050':True,'IsVisitLocation.KokiriForest':True})
    if settings.get('rooftop_fairy')=='on':
        more_flags.update({'KokiriForest_Kokiri_011_StopInFrontOfShop_00':True,
                          'Area_InterestDisplay_01':True,
                          'HaveTalked_Special.Npc_Kokiri_011_Child_Talk_Event1':True})
    if settings.get('age_travel')=='on':
        patch_more(romfs/'Logic/Market_Adult_Prefab_89da.logic.module.ainb',
                   lambda raw:set_input(raw,2,'Logic_Delete',(1,0),False))
        patch_more(romfs/'Banc/Market/Market_Adult_Static.bcett.byml.zs',move_sheik)
    if more_flags:
        path=single((romfs/'GameData').glob('GameDataList.Product.*.byml.zs'),'GameData list')
        patch_more(path,lambda raw:flag_defaults(raw,more_flags))
        flags.update(more_flags)
    return outputs, inputs, flags


def prepare(kit, helper, settings):
    game, _ = helper['configuration']()
    outputs, inputs, flags = make_outputs(game/'romfs', settings)
    profile = sha(json.dumps({'revision':PATCH_REVISION,'settings':settings}, sort_keys=True).encode())[:16]
    base = kit/'AP-QoL-Profiles'
    require(not base.is_symlink(), 'Profile directory must not be a link')
    base.mkdir(exist_ok=True)
    target = base/profile
    manifest = {'schema':1, 'build':BUILD, 'settings':settings, 'revision':PATCH_REVISION, 'flags':flags,
                'inputs':inputs, 'files':{name:sha(data) for name,data in outputs.items()},
                'note':'Prior access options user-tested; QoL edits statically tested only. Fresh save for defaults. No AP item randomization.'}
    if target.exists():
        verify_profile(target)
        require(json.loads((target/'manifest.json').read_text()) == manifest, 'Existing profile differs')
    else:
        with tempfile.TemporaryDirectory(prefix='access-staging-', dir=base) as tmp:
            staged = Path(tmp)/profile
            (staged/'Access/romfs').mkdir(parents=True)
            for rel, data in outputs.items():
                dest = staged/'Access/romfs'/rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            (staged/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
            staged.rename(target)
    SELECTION.write_text(json.dumps({'kit':str(kit), 'profile':profile}, indent=2)+'\n', encoding='utf-8')
    print('PREPARED: '+str(target))
    print(json.dumps(settings, indent=2))
    print('No executable rebuild. Launch with this helper and create a NEW test save in an unused slot.')
    print('New Mido/intro defaults need a fresh test save. Existing saves retain stored flags. QoL behavior awaits in-game testing.')


def verify_profile(root):
    require(not root.is_symlink(), 'Profile must not be a link')
    manifest = json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    require(manifest.get('schema') == 1 and manifest.get('build') == BUILD, 'Unexpected profile version')
    romfs = root/'Access/romfs'
    actual = {p.relative_to(romfs).as_posix() for p in romfs.rglob('*') if p.is_file()}
    require(actual == set(manifest['files']), 'Unexpected/missing overlay files')
    for rel, digest in manifest['files'].items():
        path = romfs/rel
        require(path.resolve().is_relative_to(romfs.resolve()) and sha(path.read_bytes()) == digest, 'Overlay changed: '+rel)
    return manifest


def play(kit, helper):
    selected = json.loads(SELECTION.read_text(encoding='utf-8'))
    require(Path(selected['kit']).resolve() == kit, 'Selected profile belongs to another kit')
    profile = selected['profile']
    require(len(profile) == 16 and all(c in '0123456789abcdef' for c in profile), 'Invalid profile ID')
    root = kit/'AP-QoL-Profiles'/profile
    verify_profile(root)
    _, tools = helper['configuration']()
    exe = helper['OUTPUT']/'hookshot.exe'
    built = json.loads(helper['BUILT'].read_text(encoding='utf-8'))
    require(helper['sha'](exe) == built['exe_sha256'], 'Test executable changed')
    # Backup only the separate test game's saves; never the large game/ROM/cache folders.
    saves = helper['OUTPUT']/'user'
    if saves.exists():
        require(not saves.is_symlink() and not any(p.is_symlink() for p in saves.rglob('*')), 'Save backup cannot follow links')
        backup = kit/'AP-QoL-Save-Backups'/str(time.time_ns())
        shutil.copytree(saves, backup)
        print('Test save backup: '+str(backup))
    env = helper['child_environment'](tools)
    env.pop('HOS_FS_OVERLAY', None)
    env.update(HOS_CONTROL=helper['PIPE'], HOS_CONTROL_AP='ro', HOS_MODS=str(root))
    subprocess.Popen([str(exe)], cwd=helper['OUTPUT'], env=env)
    print('Launched Game-AP with the selected access overlay. Use a NEW unused test slot for defaults.')


def inspect(kit, helper, beehives_only=False):
    path = kit/'source/scripts/hookshot_ctl.py'
    spec = importlib.util.spec_from_file_location('hookshot_ctl', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    game = module.Bridge(helper['PIPE'])
    try:
        from qol_patches import MIDO
        names = [FOREST, DOOR, MOUTH, MIDO, 'Sequence_IsChildhood', 'IsGet.Item_Ocarina_Fairy', 'IsGet.Item_Medal_Light', 'IsGet.Weapon_Sword_Master']
        reply = game.request('oot_ap_read', flags=[murmur3(n.encode()) for n in names])
        require(reply.get('ok') and reply.get('build') == BUILD, 'Access flag read failed: '+str(reply))
        flags = reply.get('flags')
        require(isinstance(flags, list) and len(flags)==len(names) and all(type(v) is int and v in (-1,0,1) for v in flags), 'Invalid access flag response')
        rows = json.loads((HERE/'native-locations.json').read_text())['candidates']
        if beehives_only:
            rows = [r for r in rows if r['category']=='beehive']
        result = snapshot(game, rows)
        require(result['instance'] == reply.get('instance'), 'Game changed during inspection')
        result['access_flags'] = dict(zip(names, flags))
    finally:
        game.close()
    destination = kit/('qol-snapshot-'+str(time.time_ns())+'.json')
    destination.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['instance','access_flags','mido','summary']}, indent=2))
    print('Snapshot: '+str(destination))
    print('Beehive bits may reset or differ across age variants; these are not permanent AP checks yet.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare','play','inspect'])
    parser.add_argument('--kit', type=Path, default=HERE.parent)
    parser.add_argument('--forest-exit', choices=['vanilla','open'], default='vanilla')
    parser.add_argument('--door-of-time', choices=['vanilla','open'], default='vanilla')
    parser.add_argument('--deku-tree', choices=['vanilla','open_skip_intro'], default='vanilla')
    parser.add_argument('--preset', choices=['vanilla','open-quick'], default='vanilla')
    for option in ['mido','intro','age-travel','temple-scenes','fairy-ocarina','shield-tutorial','shield-purchase','rooftop-fairy','castle-reveal']:
        parser.add_argument('--'+option, choices=['off','on'], default=None)
    parser.add_argument('--owls', choices=['off','talks','all'], default=None)
    parser.add_argument('--dampe-hut', choices=['vanilla','open'], default='vanilla')
    parser.add_argument('--waterfall', choices=['vanilla','always_open','song_once'], default='vanilla')
    parser.add_argument('--bottle-recovery', choices=['vanilla','fast'], default='vanilla')
    parser.add_argument('--quick-pickup', choices=['off','on'], default='off')
    parser.add_argument('--quick-chests', choices=['off','on'], default='off')
    parser.add_argument('--beehives-only', action='store_true')
    args = parser.parse_args(); kit = args.kit.resolve()
    helper = runpy.run_path(str(kit/'setup_ap.py'))
    if args.action == 'prepare':
        settings={key:getattr(args,key) for key in ['forest_exit','door_of_time','deku_tree']}
        if args.preset=='open-quick':
            settings.update(forest_exit='open',door_of_time='open',deku_tree='open_skip_intro')
        for key in ['mido','intro','age_travel','temple_scenes','fairy_ocarina','shield_tutorial','shield_purchase','rooftop_fairy','castle_reveal','owls']:
            default=('all' if key=='owls' else 'on') if args.preset=='open-quick' else 'off'
            settings[key]=getattr(args,key) or default
        settings.update({key:getattr(args,key) for key in ['dampe_hut','waterfall','bottle_recovery','quick_pickup','quick_chests']})
        prepare(kit, helper, settings)
    elif args.action == 'play':
        play(kit, helper)
    else:
        inspect(kit, helper, args.beehives_only)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print('STOPPED: '+str(e), file=sys.stderr)
        sys.exit(1)
