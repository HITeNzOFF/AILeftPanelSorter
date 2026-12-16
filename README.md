# <img src="assets/logo.svg" width="36" alt=""> AI Left Panel Sorter

Compare two resource orders before changing your Mod Organizer 2 profile. Pin a patch, move a texture pack or add a separator by hand. You can also ask a model to suggest an order.

[Download 3.0.0](https://github.com/HITeNzOFF/AILeftPanelSorter/releases/tag/v3.0.0) · [Nexus Mods](https://www.nexusmods.com/skyrimspecialedition/mods/194782) · [Report a problem](https://github.com/HITeNzOFF/AILeftPanelSorter/issues)

![Mod order with pinned entries and separators in a sample Skyrim profile](assets/preview.png)

## Windows · Mod Organizer 2

1. Close MO2. Extract **all** files from the Windows ZIP into your MO2 installation's `plugins` folder. Replace the old `AILeftPanelSorter.py` when upgrading. Keep `alps.exe` and `alps.png` next to it.
2. Start MO2 and select **Tools → AI Left Panel Sorter**. The small Python adapter passes the active profile to the Rust app and refreshes MO2 after you close it. Amethyst is never required.
3. Review your pins and provider settings. Version 3 starts with fresh settings per profile. It does not import old Qt settings or saved keys.

## Working with a list

The preview runs from low to high priority. If a texture pack should win over a larger overhaul, put it below the overhaul. The right panel and plugin load order stay untouched. **Vortex is unsupported** because it manages file conflicts through rules.

- Select a row to move it, pin its current position or insert a separator above it. A lock marks a fixed row. A dash marks a disabled mod. Unmanaged entries stay fixed.
- **Sorting rules** adds instructions to the model. Clear **Use existing separators only** to allow new categories. Rules are suggestions. Pins are checked locally.
- **Changes** filters rows where the two columns differ. **Export preview** writes JSON or TSV. **Apply order** preserves enabled states and saves a backup. Close the window to refresh MO2.
- **Restore backup** restores the last pre-apply list, including enabled states. Timestamped copies are also kept beside `modlist.txt`. Removing a separator from the list or restoring a backup leaves folders on disk. Check other profiles before cleaning up folders.

Use this on a copy of a custom profile first. A model sees names and instructions, so it can miss real conflicts and dependencies. Avoid reordering curated lists such as LoreRim or Nolvus.

## Optional analysis

Choose Ollama, OpenAI, Google Gemini, OpenRouter, DeepSeek or a custom OpenAI-compatible chat completions URL in **Settings**. Select a model available to you. Local Ollama can work offline with a model you have already downloaded.

**Analyze** sends names, fixed positions and rules to the selected endpoint. The app does not upload mod files. Keys stay in memory for the session. Model, endpoint, rules and pins are stored in `alps.json` in the profile folder. Keep secrets out of rules and URLs. Cancel discards the result even if the request has already reached the server.

## Linux · Amethyst (experimental)

Undeploy mods and close Amethyst. Extract the Linux x86-64 archive and run `./alps`. Select the profile's `modlist.txt` and its mod staging directory. Reopen Amethyst and deploy after saving. This is a standalone editor for UTF-8 profiles. The Linux build targets glibc 2.31 or newer and requires a graphical desktop with OpenGL and a file chooser portal. It has been cross-compiled but has not been tested inside Amethyst.

## Build from source

Use stable Rust with Cargo. Run `cargo test --release --locked` and `cargo build --release --locked`. On Windows use the MSVC toolchain and Windows SDK. Copy the executable and `assets/logo.png` (as `alps.png`) beside the Python adapter. The Rust executable can also run independently.

[MIT license](LICENSE). Onest and JetBrains Mono are distributed under their respective SIL Open Font Licenses in [assets](assets).
