"""Bind rolled AP access options to isolated native profiles, never to live saves.

This is an access-settings compiler, not the full-world reward installer. An
unhandled access value is an error; other full-world settings are listed as
outside this test's scope. Original QoL profiles and pilot profiles are read-only.
"""
import json
from pathlib import Path
import sys
import tempfile

from .access_contract import BUILD, GAME, REVISION, CHOICES, digest, require, access_contract, validate_plan

QOL_CHOICES = {
    'forest_exit': ('vanilla', 'open'), 'door_of_time': ('vanilla', 'open'),
    'deku_tree': ('vanilla', 'open_skip_intro'),
    **{name: ('off', 'on') for name in ('mido', 'intro', 'age_travel', 'temple_scenes',
       'fairy_ocarina', 'shield_tutorial', 'shield_purchase', 'rooftop_fairy', 'castle_reveal',
       'quick_pickup', 'quick_chests')},
    'owls': ('off', 'talks', 'all'), 'dampe_hut': ('vanilla', 'open'),
    'waterfall': ('vanilla', 'always_open', 'song_once'), 'bottle_recovery': ('vanilla', 'fast'),
}


def plain_tree(root):
    root = Path(root)
    for path in [root, *root.rglob('*')]:
        require(not path.is_symlink() and not getattr(path, 'is_junction', lambda: False)() and
                path.absolute() == path.resolve(), 'Linked or redirected test path refused: ' + str(path))


def merged_qol(options, original):
    require(isinstance(original, dict), 'QoL settings missing from the original profile')
    for name, value in original.items():
        require(name in QOL_CHOICES and value in QOL_CHOICES[name], 'Unrecognized QoL setting: ' + name)
    result = {name: values[0] for name, values in QOL_CHOICES.items()}
    result.update(original)
    # Recompile from original resources: a restrictive seed must not inherit
    # open-area defaults from the user's existing QoL profile.
    result['forest_exit'] = 'vanilla' if options['closed_forest'] == 0 else 'open'
    result['mido'] = 'on' if options['closed_forest'] == 2 else 'off'
    result['door_of_time'] = 'open' if options['door_of_time'] == 2 else 'vanilla'
    result['waterfall'] = {0: 'vanilla', 1: 'always_open', 2: 'song_once'}[options['sleeping_waterfall']]
    if options.get('starting_age') == 1:
        # Adult seeds must retain the pedestal and access past Sheik before the
        # Forest Temple is complete. This does not open the child-side door.
        result['age_travel'] = 'on'
    if options['closed_forest'] != 2:
        # Preserve the shortened conversation separately, but not its open-mouth default.
        result['deku_tree'] = 'vanilla'
    return result


def compiler():
    root = Path(__file__).resolve().parents[1] / 'qol'
    sys.path.insert(0, str(root))
    import access_test
    return access_test


def verified_qol(profile):
    if profile is None:
        return {}, {}, {}
    profile = Path(profile)
    plain_tree(profile)
    manifest = compiler().verify_profile(profile)
    require('settings' in manifest, 'Choose the original QoL profile, not a reward/pilot overlay')
    require(not any(key.endswith('_plan') or key == 'completion_marker' for key in manifest),
            'Reward overlays must not be used as a base access profile')
    data = {rel: (profile / 'Access/romfs' / rel).read_bytes() for rel in manifest['files']}
    return manifest['settings'], data, manifest


def compile_outputs(romfs, plan, profile=None):
    contract = validate_plan(plan)
    original_settings, inherited, manifest = verified_qol(profile)
    api = compiler()
    romfs = Path(romfs)
    # Refuse unknown edits rather than silently replacing custom QoL changes.
    if profile is not None:
        baseline, _, _ = api.make_outputs(romfs, original_settings)
        require(baseline == inherited, 'Original QoL contains additional edits; keep it and adapt those edits before preparing')
    settings = merged_qol(plan['options'], original_settings)
    outputs, inputs, flags = api.make_outputs(romfs, settings)
    reader = api.Reader(romfs)
    from .world_settings_patches import patches, trial_flags, trial_counter, TRIAL_COUNT
    expected = json.loads((Path(__file__).resolve().parents[1] / 'qol/input-sha256.json').read_text())
    def patch(rel, fn, expected_sha=None):
        path = romfs / rel
        if not path.is_file() and rel.startswith('Event/EventFlow/'):
            rel = 'EventFlow/' + Path(rel).name
            path = romfs / rel
        raw = reader.decompress(path.read_bytes())
        require(api.sha(raw) == (expected_sha or expected[path.name]), 'Unsupported original resource: ' + rel)
        current = reader.decompress(outputs[rel]) if rel in outputs else raw
        modified = fn(current)
        require(len(modified) == len(raw), 'Access resource size changed: ' + rel)
        packed = reader.zstd.ZstdCompressor(level=10).compress(modified) if path.suffix == '.zs' else modified
        require(reader.decompress(packed) == modified, 'Access compression mismatch')
        outputs[rel] = packed
        inputs[rel] = api.sha(raw)
    if original_settings.get('deku_tree') == 'open_skip_intro' and plan['options']['closed_forest'] != 2:
        patch('Event/EventFlow/Meet_DekuTree.bfevfl.zs', api.skip_deku_wrapper)
        patch('Event/EventFlow/Dm_Kokiri_0075.bfevfl.zs', api.skip_deku_scene)
    for rel, fn, expected_sha in patches(plan['options']):
        patch(rel, fn, expected_sha)
    trials = trial_flags(contract['required_trials'])
    gd = api.single((romfs / 'GameData').glob('GameDataList.Product.*.byml.zs'), 'GameData list')
    patch(gd.relative_to(romfs).as_posix(),
          lambda raw: trial_counter(api.flag_defaults(raw, trials), len(contract['required_trials'])))
    flags.update(trials)
    song_door = None
    from .ocarina_shuffle import enabled as ocarina_shuffle_enabled
    closed_shuffle = plan['options']['door_of_time'] == 0 and ocarina_shuffle_enabled(plan)
    if plan['options']['door_of_time'] == 1 or closed_shuffle:
        from .song_door import compile_song_door
        song_door = compile_song_door(romfs, reader, outputs, inputs, closed=closed_shuffle)
    bridge = None
    if 'rainbow_bridge' in contract['options']:
        from .bridge_conditions import compile_bridge
        bridge = compile_bridge(romfs, reader, outputs, inputs, plan['options'])
    from .save_layout import finalize
    finalize(romfs, reader, outputs)
    return outputs, dict(schema=1, build=BUILD, revision=REVISION, settings=settings,
        access_contract=contract, plan_sha256=digest(plan), source_profile_sha256=digest(manifest),
        seed=plan['seed'], slot=plan['slot'], slot_name=plan['slot_name'],
        inputs=inputs, flags=flags, integers={TRIAL_COUNT:len(contract['required_trials'])}, bridge=bridge, song_door=song_door,
        files={rel:api.sha(data) for rel,data in outputs.items()},
        note='Access settings test only. New isolated save required. No randomized rewards or victory reporting.')


def prepare(romfs, output, plan, profile=None):
    """Stage a complete profile atomically; never overwrite an earlier test/save."""
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), 'Choose a new output folder; existing tests are retained')
    require(output.absolute() == output.resolve(), 'Redirected output path refused')
    outputs, manifest = compile_outputs(romfs, plan, profile)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='access-settings-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'prepared'
        for rel, data in outputs.items():
            target = staged / 'Profile/Access/romfs' / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (staged / 'Profile').mkdir(parents=True, exist_ok=True)
        (staged / 'Profile/manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
        (staged / 'plan.json').write_text(json.dumps(plan, indent=2)+'\n', encoding='utf-8')
        (staged / 'user').mkdir()
        (staged / 'user/mods.json').write_text(json.dumps({'mods':[{'id':'local/Access','enabled':True}]}), encoding='utf-8')
        staged.rename(output)
    return manifest


def verify(output):
    output = Path(output)
    plain_tree(output)
    plan = json.loads((output / 'plan.json').read_text(encoding='utf-8'))
    contract = validate_plan(plan)
    manifest = compiler().verify_profile(output / 'Profile')
    require(manifest.get('revision') == REVISION and manifest.get('access_contract') == contract and
            manifest.get('plan_sha256') == digest(plan), 'Access test identity changed')
    mods = json.loads((output / 'user/mods.json').read_text(encoding='utf-8-sig'))
    require(mods == {'mods':[{'id':'local/Access','enabled':True}]}, 'Access mod disabled or extra mods enabled')
    return manifest
