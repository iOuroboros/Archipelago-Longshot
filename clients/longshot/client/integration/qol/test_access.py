"""Game-free tests. Run: python -I test_access.py"""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import access_test as tool
import access_patches as edits
from reader import Byml
import bymlw


class Tests(unittest.TestCase):
    def test_game_data_both_endians_and_unrelated_state(self):
        for endian in ('<', '>'):
            initial = {'Data': {'Bool': [
                {'Hash': bymlw.U32(tool.murmur3(name.encode())), 'DefaultValue': value,
                 'ResetTypeValue': 8, 'SaveFileIndex': 0}
                for name, value in [(edits.FOREST, True), (edits.DOOR, False), (edits.MOUTH, False), ('Unrelated', True)]],
                'Int': [{'Hash': bymlw.U32(123), 'DefaultValue': 42}]}}
            raw = bymlw.dumps(initial, endian=endian)
            changed = edits.flag_defaults(raw, {edits.FOREST: False, edits.DOOR: True, edits.MOUTH: True})
            expected = copy.deepcopy(initial)
            for rec, value in zip(expected['Data']['Bool'], [False, True, True, True]):
                rec['DefaultValue'] = value
            self.assertEqual(Byml(changed).root, expected)
            self.assertEqual(len(changed), len(raw))
            self.assertEqual(sum(a != b for a, b in zip(raw, changed)), 3)
            with self.assertRaisesRegex(ValueError, 'missing'):
                edits.flag_defaults(raw, {'NotPresent': True})

    def test_catalogue_and_full_width_beehive_reads(self):
        rows = json.loads((HERE/'native-locations.json').read_text())['candidates']
        self.assertEqual(len(rows), 321)
        self.assertEqual(len({r['actor_hash_u64'] for r in rows}), 321)
        bees = [r for r in rows if r['category'] == 'beehive']
        self.assertEqual(len(bees), 21)
        class Game:
            def request(self, cmd, **params):
                keys = params['flags64']
                assert all(type(key) is str for key in keys)
                return {'ok':True, 'build':tool.BUILD, 'ap_protocol':1, 'capabilities':['flags64'],
                        'instance':'test', 'frame':1, 'flags64':[1]+[0]*(len(keys)-1)}
        result = tool.snapshot(Game(), bees)
        self.assertEqual(result['summary']['beehive'], {'set':1, 'unset':20, 'unknown':0})

    def test_prepare_repeat_launch_and_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            kit = Path(temp); output = kit/'Game-AP'; output.mkdir()
            exe = output/'hookshot.exe'; exe.write_bytes(b'fake executable, never run')
            (output/'user').mkdir(); (output/'user/save').write_bytes(b'keep me')
            built = kit/'built.json'; built.write_text(json.dumps({'exe_sha256':tool.sha(exe.read_bytes())}))
            helper = {'configuration':lambda:(kit/'original', kit/'tools'), 'OUTPUT':output, 'BUILT':built,
                      'sha':lambda p:tool.sha(p.read_bytes()), 'PIPE':'hookshot-ap-test',
                      'child_environment':lambda _: {'HOS_FS_OVERLAY':'old overlay', 'HOS_MODS':'old mods'}}
            settings = {'forest_exit':'open', 'door_of_time':'open', 'deku_tree':'open_skip_intro'}
            with patch.object(tool, 'SELECTION', kit/'selected.json'), patch.object(tool, 'make_outputs', return_value=({'Logic/test.ainb':b'fixture'}, {}, {})):
                tool.prepare(kit, helper, settings)
                tool.prepare(kit, helper, settings)
                with patch.object(tool.subprocess, 'Popen') as launch:
                    tool.play(kit, helper)
                args, kwargs = launch.call_args
                self.assertEqual(args[0], [str(exe)])
                self.assertEqual(kwargs['cwd'], output)
                self.assertEqual(kwargs['env']['HOS_CONTROL_AP'], 'ro')
                self.assertNotIn('HOS_FS_OVERLAY', kwargs['env'])
                backups = list((kit/'AP-QoL-Save-Backups').glob('*/save'))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), b'keep me')
                root = Path(kwargs['env']['HOS_MODS'])
                (root/'Access/romfs/Logic/extra.ainb').write_bytes(b'unexpected')
                with self.assertRaisesRegex(ValueError, 'Unexpected/missing'):
                    tool.play(kit, helper)

    def test_isolated_python_cli(self):
        result = subprocess.run([sys.executable, '-I', str(HERE/'access_test.py'), '--help'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--beehives-only', result.stdout)


if __name__ == '__main__':
    unittest.main()
