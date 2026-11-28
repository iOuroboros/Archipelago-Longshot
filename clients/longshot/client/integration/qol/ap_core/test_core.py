import tempfile,unittest,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import *

class CoreTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'state.db'
  self.binding=dict(seed='test',team=0,slot=1,save_id='test-save')
  self.j=Journal(self.path,**self.binding)
 def tearDown(self):self.j.close();self.temp.cleanup()
 def test_respawns_restart_and_reconnect(self):
  self.assertTrue(self.j.check(123));self.assertFalse(self.j.check(123))
  self.j.close();self.j=Journal(self.path,**self.binding)
  self.assertFalse(self.j.check(123));self.assertEqual(self.j.checks_packet()['locations'],[123])
  self.j.acknowledge_checks([123]);self.assertIsNone(self.j.checks_packet())
  self.assertFalse(self.j.check(123));self.assertIsNone(self.j.checks_packet())
 def test_binding(self):
  for key,value in [('seed','another'),('team',1),('slot',2),('save_id','another')]:
   with self.assertRaises(IntegrationError):Journal(self.path,**{**self.binding,key:value})
 def test_uncertain_delivery_never_retried(self):
  item=dict(item=4,location=5,player=2,flags=1)
  self.assertTrue(self.j.begin_delivery(0,item));self.j.close();self.j=Journal(self.path,**self.binding)
  with self.assertRaisesRegex(IntegrationError,'Uncertain'):self.j.begin_delivery(0,item)
  with self.assertRaises(IntegrationError):self.j.begin_delivery(1,item)
  self.j.confirm_delivery(0);self.assertFalse(self.j.begin_delivery(0,item))
  self.assertTrue(self.j.begin_delivery(1,item))
 def test_changed_history_and_gap(self):
  item=dict(item=4,location=5,player=2,flags=1)
  with self.assertRaises(IntegrationError):self.j.begin_delivery(1,item)
  self.j.begin_delivery(0,item);self.j.confirm_delivery(0)
  with self.assertRaises(IntegrationError):self.j.begin_delivery(0,{**item,'item':6})
 def test_only_ganon_complete(self):
  for quest,step,verified in [('GanonCastle','Enter',True),('Defeat_Ganon','Start',True),('Defeat_Ganon','Complete',False)]:
   self.assertFalse(self.j.observe_goal(quest=quest,step=step,authoritative=verified));self.assertIsNone(self.j.goal_packet())
  self.assertTrue(self.j.observe_goal(quest='Defeat_Ganon',step='Complete',authoritative=True))
  self.j.close();self.j=Journal(self.path,**self.binding)
  self.assertEqual(self.j.goal_packet(),{'cmd':'StatusUpdate','status':30})
 def test_settings_and_id_stability(self):
  catalog=json.loads(Path(__file__).with_name('catalog.json').read_text())
  settings=Settings(shuffle_chests=False,shuffle_kokiri_sword=True)
  a=plan(catalog,settings);b=plan(list(reversed(catalog)),settings)
  self.assertEqual(a,b);self.assertEqual(len(a['locations']),1)
  self.assertEqual(a['locations'][0]['candidate_id'],SWORD)
  self.assertFalse(a['live_ready'])
  with self.assertRaises(IntegrationError):require_live(a)
  with self.assertRaises(IntegrationError):Settings(dungeon_rewards='shuffle')
  with self.assertRaises(IntegrationError):Settings(goal='castle')
 def test_all_selected_missing_trees(self):
  catalog=json.loads(Path(__file__).with_name('catalog.json').read_text())
  s=Settings(shuffle_pots=True,shuffle_crates=True,shuffle_grass=True,shuffle_trees=True)
  p=plan(catalog,s);self.assertIn('tree',p['missing_categories'])
  self.assertEqual(len({x['ap_location_id'] for x in p['locations']}),len(p['locations']))
  self.assertTrue(all(0<x['ap_location_id']<2**53 for x in p['locations']))
  self.assertTrue(all(x['category']!='boss' for x in p['locations']))

 def test_medals_deduplicate_and_persist(self):
  settings=Settings(trial_master_medals='all_three')
  def record(trial):
   return self.j.observe_trial_medal(trial,evidence_kind='trial_master_medal_awarded',authoritative=True)
  self.assertTrue(record('spiritual_stone'))
  for _ in range(3):self.assertFalse(record('spiritual_stone'))
  self.assertEqual(self.j.trial_progress(settings)['count'],1)
  self.assertFalse(self.j.trial_progress(settings)['complete'])
  self.j.close();self.j=Journal(self.path,**self.binding)
  self.assertFalse(record('spiritual_stone'))
  self.assertTrue(record('five_sages'));self.assertTrue(record('hero_of_time'))
  self.assertTrue(self.j.trial_progress(settings)['complete'])
  self.assertEqual(self.j.trial_progress(settings)['count'],3)
  self.assertIsNone(self.j.goal_packet())
  self.assertIsNone(self.j.checks_packet())
  self.assertFalse(self.j.trial_progress(Settings())['complete'])

 def test_clear_and_unverified_evidence_are_not_medals(self):
  for trial in TRIAL_MEDALS:
   for kind in ('rematch_clear','best_time','trial_entered','item_received'):
    self.assertFalse(self.j.observe_trial_medal(trial,evidence_kind=kind,authoritative=True))
   for authoritative in (False,None,1,'true'):
    self.assertFalse(self.j.observe_trial_medal(trial,evidence_kind='trial_master_medal_awarded',authoritative=authoritative))
  self.assertEqual(self.j.trial_progress(Settings(trial_master_medals='all_three'))['count'],0)
  with self.assertRaises(IntegrationError):
   self.j.observe_trial_medal('unknown',evidence_kind='trial_master_medal_awarded',authoritative=True)

 def test_side_objective_never_blocks_ganon(self):
  settings=Settings(trial_master_medals='all_three')
  self.assertFalse(self.j.trial_progress(settings)['complete'])
  self.j.observe_goal(quest='Defeat_Ganon',step='Complete',authoritative=True)
  self.assertEqual(self.j.goal_packet(),{'cmd':'StatusUpdate','status':30})

 def test_side_option_is_validated_and_marked_unverified(self):
  self.assertEqual(Settings().trial_master_medals,'off')
  for invalid in ('required','one',True,3):
   with self.assertRaises(IntegrationError):Settings(trial_master_medals=invalid)
  result=plan([],Settings(trial_master_medals='all_three'))
  self.assertTrue(result['trial_master_medals']['enabled'])
  self.assertFalse(result['trial_master_medals']['runtime_verified'])
  self.assertFalse(result['trial_master_medals']['required_for_victory'])
  self.assertEqual(result['goal'],'Defeat_Ganon:Complete')
  self.assertFalse(result['live_ready'])

if __name__=='__main__':unittest.main()
