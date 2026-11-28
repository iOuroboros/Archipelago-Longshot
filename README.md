# Archipelago-Longshot

Play Ocarina of Time on Longshot in an Archipelago multiworld. Hosts generate a room from the participating players’ YAML files. A Longshot chest can send an item to another game, and another game can send a progression item back to Link.

**Public test 0.1.43** targets Archipelago 0.6.7 and Windows x64. Open **Releases** on this repository for the downloads.

| For | Download | First step |
| --- | --- | --- |
| Multiworld host | `longshot_full.apworld` | Install it in Archipelago, restart the Launcher, and generate with everyone’s YAML files. |
| Longshot player | `Longshot.yaml` | Choose a unique slot name and send the YAML to the host. All 88 visible options use the APWorld defaults. |
| Windows player | `Longshot-AP-Public-Test-0.1.43.zip` | Extract the kit, run `Setup.cmd`, then open your generated slot plan with `Open-Slot.cmd`. |

Read the [setup and multiplayer guide](worlds/longshot_full/docs/guide_en.md), [game overview](worlds/longshot_full/docs/en_Longshot%20%28Full%20Logic%20Development%29.md), or [public test coverage](clients/longshot/docs/testing.md). The Windows kit uses your own game extraction. The host sends each Longshot player the corresponding `.aplongshotplan` from the generated ZIP.

The 0.1.44 Windows client adds opt-in DeathLink and a native patch for Longshot nightly 895. It uses the 0.1.43 APWorld and existing generated plans. The launcher prints the upstream commit it actually starts.

## Source

This branch builds on Archipelago 0.6.7. The framework’s generator, launcher, and server are at the repository root. The Longshot APWorld lives in [worlds/longshot_full](worlds/longshot_full), including region logic, items, locations, options, and the [default YAML](worlds/longshot_full/docs/Longshot.yaml). The native AP patch, profile compiler, game launcher, and update code live in [clients/longshot](clients/longshot).

To run the Windows setup from a source checkout, first run `py -3.12 clients/longshot/prepare_source.py` in the repository root. This obtains the pinned Longshot build source. Then run `clients\longshot\Setup.cmd`. The published tester kit already includes that source.

## Testing status

Mixed-game generation and bidirectional exchange passed on a real Archipelago server with a simulated game bridge. Fresh Windows installation, native cross-game delivery, and a full Ganon playthrough remain public testing targets. The updater keeps the compatible runtime when an upstream change fails the AP patch or build.

## Credits

Built on [Archipelago](https://github.com/ArchipelagoMW/Archipelago), [Archipelago-SoH](https://github.com/HarbourMasters/Archipelago-SoH) and [Longshot](https://git.magicbean.dev/MagicBeanDev/Longshot). See the framework [license](LICENSE) and the [client notices](clients/longshot/licenses).
