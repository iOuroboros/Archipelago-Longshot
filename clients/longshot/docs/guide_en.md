# Generate and play a Longshot multiworld

## If you host the room

1. Install Archipelago 0.6.7. Open the Launcher and use **Install APWorld** to select **worlds/longshot_full.apworld**. Restart the Launcher. Install each other custom game in your room as usual.
2. Give each Longshot player **Players/Longshot.yaml**. Each player changes the top-level **name** to a unique slot name of up to 16 characters. Leave the **game** line exactly as supplied. All visible options already use their defaults. To customize one, give the desired choice a positive weight and its alternatives zero. You can also use Archipelago’s Generate Template Options to export a fresh template after installation.
3. Put one YAML per participating slot in Archipelago’s **Players** folder, including the YAMLs for other games. Open **Generate** in the Launcher. The generator creates a new **AP_…zip** in its output directory. Each Longshot slot has its own **.aplongshotplan** inside that ZIP.
4. Open **Host** in the Launcher and select the complete generated ZIP. Keep the server running and retain its multisave when resuming. Send each Longshot player only their extracted slot plan, plus the server address, port, exact slot name and room password if set. The slot plan contains placement information. Other games use their own normal clients and player files.
5. On the host computer use the address and port printed by the server, for example **localhost:38281**. Remote players need the host’s reachable address and port. For a group using a hosted room, use its assigned address and port. Use local generation with the custom APWorld.

## If you play Longshot on Windows

You need 64-bit Windows, Git for Windows, desktop Python 3.12 x64 with the Python launcher and Tcl/Tk, and your own supported Longshot game extraction. The installer expects **romfs** containing **ZsDic.pack.zs** and an ExeFS folder containing **main** (often **.longshot_exefs** or **.hookshot_exefs**). The supported executable build ID begins with **e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348**. Allow space for a full native build. Internet access is needed to provision the Windows tools and Python dependencies.

1. Extract the whole public testing kit into a short writable folder, such as **C:\LongshotAP**. Close Longshot. If you already play an earlier AP kit, select the same original game extraction during Setup. The public launcher keeps a separate set of profiles.
2. For multiworld emblems, obtain **soh.o2r** from the Archipelago-SoH 1.4.2 release package. Setup uses its AP display lists and your own native resources to create the emblems locally. The solo workflow can skip that picker. [Archipelago-SoH releases](https://github.com/HarbourMasters/Archipelago-SoH/releases)
3. Run **Setup.cmd**. Select the original **romfs**, the **ExeFS** folder, and **soh.o2r** when prompted. Wait for the initial build. Build output goes to **%LOCALAPPDATA%\LongshotAP-Public\last-build.log**.
4. Run **Open-Slot.cmd**. Select **your .aplongshotplan** extracted from the host’s output. This compiles the randomized rewards from your game files and opens Longshot. Future launches for this slot use **Play.cmd**. Use **Open-Slot.cmd** again to switch rooms or slots.
5. Open **Settings → Archipelago**. Enter the server address including port, slot name and optional password. Click **Connect**. You can connect at the title screen. Wait for placement verification in the AP log.
6. Create one new save in this profile. Save during normal gameplay, enter **/bind** in the AP command box, return to gameplay, and wait for the enrollment message asking you to save. Save again, fully quit, and use **Play.cmd**. Reconnect and load the same save. Wait for the binding verification before collecting checks. This enrollment is once per profile.
7. Collect a check, look for the item and recipient in the AP log, and confirm the server acknowledgement. Use **!missing** in the AP command box to see remaining locations. Incoming items wait at the title screen. Save after receiving items and before quitting.

## DeathLink

In the Archipelago tab, choose **DeathLink → On**, then press **Connect**. Other participating players must enable DeathLink in their own clients. This works with an existing generated slot. Load its enrolled save and wait for the binding verification. DeathLink is opt-in per connection. To turn it off, select **Off** and press **Connect** again.

For a two-player test, play without a bottled fairy. Have the other player die while Link is in normal gameplay. Check for one Game Over and one DeathLink message naming that player. Continue, then let an enemy defeat Link. The other player should receive one death. Reconnect at the title screen and load the bound save again. A death during title or loading should expire. The native Game Over event includes the game's fairy recovery branch.

## Updates and saves

**Play.cmd** checks the official MagicBeanDev Longshot main branch at launch. When the revision changes, the launcher applies the bundled AP patch to a separate candidate, runs native compatibility tests and builds it. Successful candidates become the selected runtime. If fetching, patching, testing or compiling fails, the launcher uses the installed build. The bundled offline fallback is **1dbf915**. The client includes a second native patch for the Rust builder introduced by upstream. The port was checked against **22d0d20**. Install Rust and Cargo for Windows before building the newer revisions. For that revision, upstream pins Rust 1.99.1 and the x86_64-pc-windows-gnullvm target in mise.toml. The launcher's last-build.log records build errors. An updated AP patch triggers a rebuild even when the upstream revision stays the same.

If an update passes compilation but misbehaves in game, close it and run **Rollback.cmd**, then **Play.cmd**. Rollback pauses automatic updates. **Resume-Updates.cmd** checks again and re-enables them. APWorld or AP client feature releases are installed as new kit versions. Everyone in a test room should use the same AP release.

The state folder is **%LOCALAPPDATA%\LongshotAP-Public**. Each **profiles** subfolder contains the generated mod, the slot plan, the user save and the AP receipt journal. Keep the entire profile together when backing it up. Server, slot and password fields use Windows Credential Manager on this PC. Connection still begins when you press **Connect**.

## Troubleshooting and feedback

| Symptom | What to check |
| --- | --- |
| Generate lists an unknown game | Install the APWorld on the generating computer, restart the Launcher and check the YAML game name. |
| Wrong room, slot or placements | Select the plan from this exact generation and enter its matching slot name. |
| Setup or compilation stops | Check the first error and last-build.log. Use the complete original extraction and the supported version. A missing native adapter or a flag collision stops preparation before a profile is installed. |
| The AP log says the save is older than its receipts | Load the enrolled save with its matching journal. Preserve both if the warning persists. |
| Connection succeeds but items wait | Load the enrolled save, close the menu and wait for normal gameplay. Check the AP log for a paused delivery or binding message. |

This Windows public-test build still needs fresh-install, cross-game native delivery and end-of-game playthroughs. DeathLink still needs two-player gameplay verification on Windows. To report a problem, include kit version, upstream revision from the local settings file, room game names, YAML option involved, location and the relevant AP log lines. Omit passwords, personal file paths, licensed game files and private saves.
