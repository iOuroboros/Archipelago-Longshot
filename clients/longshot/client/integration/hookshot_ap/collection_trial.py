"""Bounded offline native acceptance fixture; never a full-world AP installer.

The fixture owns a new user directory. The observer only reads flags/inventory;
it never sends grants, recovers interrupted transactions or contacts an AP server.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .access_contract import BUILD, digest, require
from .reward_contract import reward_contract, validate_rewards
from .reward_compiler import receipt
from .shop_stock import REGIONS

REVISION = 'collections-native-1a'
ASSET_REVISION = 2
POT_UPGRADE = 'Pot-Upgrade-v2'
VISUAL_UPGRADE = 'Reward-Visuals-v1'
SHOP_NAMES_UPGRADE = 'Shop-Names-v1'
ENV_FILE = '# Isolated collection test: no additional environment overrides.\n'
PROBES = ['Weapon_Sword_Kokiri', 'Item_DekuNut', 'Item_DekuStick',
          'Item_BombBag_Small', 'Item_Bomb', 'Item_Token_Gold']
EXPECTED = [
    ('KF Pot A', 'Red Rupee'), ('KF Pot B', 'Red Rupee'),
    ('KF Pot C', 'Red Rupee'), ('KF Pot D', 'Red Rupee'),
    ('Deku Tree GS Compass Room', 'Progressive Bomb Bag'),
    ('Deku Tree GS Basement Gate', 'Bombs (5)'),
    ('Deku Tree GS Basement Vines', 'Deku Nuts (5)'),
    ('KF Shop Item 1', 'Kokiri Sword'), ('KF Shop Item 2', 'Deku Nuts (5)'),
]


def fixture():
    # Private test IDs, deliberately not a generated/beatability-validated seed.
    names = sorted({item for _, item in EXPECTED})
    rows = [dict(location=name, item=item, id=2199000000+i,
                 item_id=2199100000+names.index(item), recipient=1)
            for i, (name, item) in enumerate(EXPECTED)]
    shops = []
    for region, (prefix, _) in REGIONS.items():
        for index in range(1, 9):
            shops.append(dict(region=region, location=f'{prefix} Item {index}',
                              id=None, item_id=None, item='Buy Heart', recipient=1,
                              price=5, wallet='Child Wallet', ap_check=False))
    for index, price in ((0, 10), (1, 7)):
        shops[index].update(rows[7+index], price=price, ap_check=True)
    shops[2].update(item='Buy Deku Stick (1)', price=5)
    shops[3].update(item='Buy Deku Shield', price=40)
    plan = dict(seed=REVISION, slot=1, placements=rows, shops=shops,
                options={'shuffle_dungeon_rewards': 0})
    contract = reward_contract(rows, shops, plan['seed'], 1)
    plan.update(native_rewards=contract, slot_data=dict(shuffle_dungeon_rewards=0,
                longshot={'placements_sha256': contract['placements_sha256']}))
    validate_rewards(plan)
    return plan


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')


def compile_fixture(romfs, profile=None):
    from .world_settings import compiler, verified_qol
    from .shop_purchases import compile_shops
    from .collectible_rewards import compile_collectibles
    _, outputs, source_manifest = verified_qol(profile)
    plan = fixture()
    reader = compiler().Reader(romfs)
    inputs = {}
    shops = compile_shops(romfs, reader, outputs, inputs, plan)
    pickups = compile_collectibles(romfs, reader, outputs, inputs, plan)
    rows = shops['compiled'] + pickups['compiled']
    require(not pickups['pending'] and {r['location'] for r in rows} == {n for n, _ in EXPECTED},
            'Incomplete native test fixture; no profile published')
    report = dict(schema=1, revision=REVISION, plan_sha256=digest(plan),
                  compiled=rows, shops=shops, collectibles=pickups, inputs=inputs,
                  source_profile_sha256=digest(source_manifest),
                  native_installable=False, runtime_verified=False,
                  scope='isolated offline native acceptance test only')
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    return outputs, report


def prepare(romfs, output, profile=None, settings=None, preserve_profile=None):
    from .world_settings import plain_tree
    output = Path(output)
    plain_tree(output)
    if output.exists():
        verify(output)
        return False  # Never reset a previous test's saves or receipts.
    outputs, report = compile_fixture(Path(romfs), profile)
    if preserve_profile is not None:
        # Only pot carrier resources/budgets may change. In particular, preserve
        # the entire GameData schema, shop scripts and Skulltula packs byte-for-byte.
        from .shop_shelves import TABLES
        before = json.loads((preserve_profile/'manifest.json').read_text(encoding='utf-8'))['files']
        allowed = set(TABLES)
        allowed.update('Pack/Actor/'+row['pickup']+'.pack.zs' for row in report['compiled']
                       if row['category']=='pot')
        allowed.update(rel for rel in outputs if rel.startswith('System/Resource/ResourceSizeTable.'))
        require(set(outputs)==set(before), 'Pot upgrade changed the resource set; keep the existing profile')
        require(all(hashlib.sha256(raw).hexdigest()==before[rel]
                    for rel,raw in outputs.items() if rel not in allowed),
                'Pot upgrade would change other rewards, QoL or save fields; nothing installed')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='collections-preparing-', dir=output.parent) as tmp:
        staged = Path(tmp)/'prepared'
        for rel, raw in outputs.items():
            path = staged/'Profile/Access/romfs'/rel
            require(path.resolve().is_relative_to((staged/'Profile/Access/romfs').resolve()),
                    'Unsafe overlay resource path')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        manifest = dict(schema=1, build=BUILD, collection_trial=REVISION,
                        asset_revision=ASSET_REVISION,
                        plan_sha256=digest(fixture()),
                        report_sha256=digest(report),
                        files={rel:hashlib.sha256(raw).hexdigest() for rel, raw in outputs.items()})
        write_json(staged/'Profile/manifest.json', manifest)
        write_json(staged/'plan.json', fixture())
        write_json(staged/'report.json', report)
        (staged/'native.env').write_text(ENV_FILE, encoding='utf-8')
        (staged/'user').mkdir()
        write_json(staged/'user/mods.json', {'mods':[{'id':'local/Access', 'enabled':True}], 'cheats':{}})
        if settings is not None:
            (staged/'user/longshot_options.ini').write_bytes(settings)
        staged.rename(output)
    verify(output)
    return True


def active_root(output):
    output=Path(output)
    if (output/SHOP_NAMES_UPGRADE).exists():return output/SHOP_NAMES_UPGRADE
    if (output/VISUAL_UPGRADE).exists():return output/VISUAL_UPGRADE
    return output/POT_UPGRADE if (output/POT_UPGRADE).exists() else output


def upgrade_visuals(romfs, output):
    return _upgrade_appearance(romfs, output, names=False)


def upgrade_shop_names(romfs, output):
    return _upgrade_appearance(romfs, output, names=True)


def _upgrade_appearance(romfs, output, *, names):
    from .world_settings import compiler
    from .reward_visuals import compile_visuals
    from .shop_names import compile_names
    output=Path(output)
    report=verify(output);active=active_root(output)
    manifest=json.loads((active/'Profile/manifest.json').read_text(encoding='utf-8'))
    target=SHOP_NAMES_UPGRADE if names else VISUAL_UPGRADE
    if active==output/SHOP_NAMES_UPGRADE:return False
    if not names and active==output/VISUAL_UPGRADE:
        require(manifest.get('visual_revision')==1, 'Unrecognized visual upgrade')
        return False
    require(manifest.get('asset_revision')==ASSET_REVISION, 'Run 4-Upgrade-Pots.cmd before the visual upgrade')
    if names:require(manifest.get('visual_revision')==1, 'Run 5-Upgrade-Visuals.cmd before the shop name upgrade')
    files={rel:(active/'Profile/Access/romfs'/rel).read_bytes() for rel in manifest['files']}
    before=dict(files)
    report['shop_names' if names else 'visuals']=(compile_names if names else compile_visuals)(
        Path(romfs),compiler().Reader(romfs),files,report['compiled'])
    require(set(files)==set(before), 'Visual upgrade changed profile resources')
    # The visual compiler independently checks pack members and actor metadata.
    # This outer guard forbids any save schema, map, event, vendor or other change.
    from .shop_shelves import name_for, TABLES
    allowed={TABLES[0]}
    allowed.update(p for p in files if p.startswith('System/Resource/ResourceSizeTable.'))
    for row in report['compiled']:
        if names and row['category']!='shop':continue
        name=name_for(row['region'],row['index']) if row['category']=='shop' else row['pickup']
        allowed.add('Pack/Actor/'+name+'.pack.zs')
    require(all(files[p]==before[p] for p in files if p not in allowed), 'Visual upgrade changed gameplay or saves')
    manifest.update(visual_revision=1,report_sha256=digest(report),
                    files={p:hashlib.sha256(raw).hexdigest() for p,raw in files.items()})
    if names:manifest['shop_names_revision']=1
    with tempfile.TemporaryDirectory(prefix='visuals-preparing-',dir=output) as tmp:
        staged=Path(tmp)/'prepared';(staged/'Profile/Access/romfs').mkdir(parents=True)
        for rel,raw in files.items():
            path=staged/'Profile/Access/romfs'/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        write_json(staged/'Profile/manifest.json',manifest)
        write_json(staged/'plan.json',fixture());write_json(staged/'report.json',report)
        compiler().verify_profile(staged/'Profile')
        staged.rename(output/target)
    verify(output)
    return True


def upgrade_pots(romfs, output, profile=None):
    output=Path(output)
    verify(output)
    manifest=json.loads((active_root(output)/'Profile/manifest.json').read_text(encoding='utf-8'))
    if manifest.get('asset_revision',1)==ASSET_REVISION:return False
    require(active_root(output)==output, 'Unrecognized pot upgrade state')
    # A new child profile is published atomically. The active user directory and
    # original profile are retained; no save is copied, rewritten or rebound.
    return prepare(romfs, output/POT_UPGRADE, profile, preserve_profile=output/'Profile')


def verify(output):
    from .world_settings import plain_tree
    from . import world_settings
    output = Path(output)
    plain_tree(output)
    plan = json.loads((output/'plan.json').read_text(encoding='utf-8'))
    require(plan == fixture(), 'This is not the fixed collection test plan')
    active=active_root(output)
    if active!=output:
        require(json.loads((active/'plan.json').read_text(encoding='utf-8'))==plan, 'Pot upgrade plan differs')
    manifest = world_settings.compiler().verify_profile(active/'Profile')
    require(active==output or manifest.get('asset_revision')==ASSET_REVISION, 'Invalid pot upgrade version')
    require(active!=output/VISUAL_UPGRADE or manifest.get('visual_revision')==1, 'Invalid visual upgrade version')
    require(active!=output/SHOP_NAMES_UPGRADE or (manifest.get('visual_revision')==1 and
            manifest.get('shop_names_revision')==1), 'Invalid shop names upgrade version')
    require(manifest.get('collection_trial') == REVISION and manifest.get('plan_sha256') == digest(plan),
            'Collection profile identity changed')
    report = json.loads((active/'report.json').read_text(encoding='utf-8'))
    require(digest(report) == manifest.get('report_sha256') and report['plan_sha256'] == digest(plan),
            'Collection report changed')
    require((output/'native.env').read_text(encoding='utf-8') == ENV_FILE,
            'Collection launch environment file changed')
    mods = json.loads((output/'user/mods.json').read_text(encoding='utf-8-sig'))
    enabled = [m.get('id') for m in mods.get('mods', []) if m.get('enabled', True)]
    require(enabled == ['local/Access'] and not mods.get('cheats'),
            'Use only the prepared Access mod with no cheats for this test')
    return report


def launch_config(game, folder, romfs, environment):
    """No inherited write bridge, old overlay, options path or save directory."""
    from .world_settings import plain_tree
    game, folder, romfs = map(Path, (game, folder, romfs))
    plain_tree(folder)
    verify(folder)
    exe = game/('longshot.exe' if os.name == 'nt' else 'longshot')
    require(exe.is_file() and romfs.is_dir(), 'Game executable or original romfs is missing')
    env = {k:v for k,v in environment.items()
           if not k.upper().startswith(('HOS_', 'OOT_', 'RX_', 'HOOKSHOT_', 'LONGSHOT_', 'A64_'))}
    pipe = 'longshot-collection-'+digest(str(folder.resolve()))[:20]
    if os.name != 'nt': pipe = str(folder/(pipe+'.sock'))
    env.update(HOS_CONTROL=pipe, HOS_CONTROL_AP='ro',
               HOS_ENV_FILE=str(folder/'native.env'),
               HOS_OPTIONS_FILE=str(folder/'user/longshot_options.ini'),
               HOS_MODS=str(active_root(folder)/'Profile'))
    return [str(exe), '--user', str(folder/'user'), '--romfs', str(romfs)], env, pipe


def read_request():
    from .world_settings import compiler
    compiler()
    from hashes import murmur3
    plan = fixture()
    names = []
    for row in plan['placements']:
        name = receipt(plan, row)['flag']
        names.extend((name+'_Intent', name))
    return dict(flags=[murmur3(n.encode()) for n in names], items=PROBES)


def decode(reply):
    require(reply.get('ok') is True and reply.get('build') == BUILD, 'Unexpected bridge reply/build')
    values = reply.get('flags')
    require(isinstance(values, list) and len(values) == 2*len(EXPECTED)
            and all(type(v) is int and v in (0, 1) for v in values),
            'Test receipt fields unavailable; verify the prepared mod and test save')
    counts = reply.get('counts')
    require(isinstance(counts, list) and len(counts) == len(PROBES)
            and all(type(v) is int and v >= -1 for v in counts), 'Incomplete inventory sample')
    checks = {}
    for index, (name, item) in enumerate(EXPECTED):
        intent, done = values[2*index:2*index+2]
        checks[name] = dict(expected=item, intent=intent, receipt=done,
                           state=('inconsistent' if done and not intent else
                                  'receipt recorded' if done else
                                  'started, not confirmed' if intent else 'uncollected'))
    return dict(instance=reply.get('instance'), frame=reply.get('frame'), checks=checks,
                inventory=dict(zip(PROBES, counts)),
                note='Read-only sample. A receipt alone does not prove the reward or correct charge. Check the HUD/inventory.')
