# Public test coverage for 0.1.43

| Check | Result |
| --- | --- |
| Installable APWorld | Loaded the packaged world on stock Archipelago 0.6.7. Generated a multiworld from two independent player YAMLs, one Longshot and one APQuest. |
| Default options | All 88 public settings were present. Archipelago’s parsed option values matched an empty Longshot options block, including the hidden fixed options. |
| Local compilation | Prepared new solo, two-Longshot, and Longshot/APQuest profiles from the players’ generated plans. Each Longshot slot had 247 default placements. The compiler resolved all placements for those profiles. |
| Cross-game protocol | An APQuest slot sent a Boomerang to Longshot. Longshot queued it before gameplay and dispatched it once after save enrollment. The server acknowledged Longshot’s outgoing Shield check and delivered it to APQuest. A fresh client using the same journal reconnected without repeating the Boomerang. This test used a real AP server and a simulated game bridge. |
| Native components | Compiled and ran the event dispatch, 4,096-flag snapshot and connection-preference tests against the exact bundled source and patch on Linux. The three remote emblem meshes regenerated with their expected hashes from local inputs. |
| Updater | Tested unchanged upstream, a compatible update, fetch failure, build failure, patch conflict, rollback, profile preservation and concurrent launch protection against a local Git remote with a simulated game build. Checked the AP patch against the live upstream revision noted in the guide. |

## First Windows playthrough

Generate a room using the default YAML plus one player from another game. Install from the extracted kit on a clean Windows machine, connect, enroll the save and exchange an item in each direction. Confirm the displayed recipient, its inventory effect, server acknowledgement and persistence after a full restart. Play through Ganon to test victory reporting. If the first build fails, include the first error in last-build.log. These complete Windows runs are pending.
