# MO2 AI Left Panel Sorter

An intelligent Mod Organizer 2 Python plugin that automatically categorizes and sorts the **Left Panel (resource overwrite order)** and generates logical separators using LLM APIs.

While tools like LOOT manage `.esp`/`.esm` plugins on the right panel, this plugin handles loose files, textures, meshes, animations, scripts, and separators on the left panel.

---

## Key Features

- **Semantic Understanding:** Respects complex Skyrim modding dependencies (engine frameworks, meshes/textures, animations, body meshes, and generator outputs).
- **Dynamic Separator Generation:** Generates logical categories (e.g. `[01] Core & Frameworks_separator`, `[07] Animations & Combat_separator`) and creates the actual folder markers on disk.
- **Provider Presets:** Built-in support for:
  - Google Gemini (Free tier)
  - OpenRouter
  - DeepSeek
  - OpenAI
  - Ollama (Local / Offline)
- **Settings Persistence:** Saves your selected provider, model, and API key via `QSettings`.
- **Safe & Reversible:** Automatically creates timestamped backups of `modlist.txt` before applying changes, with a built-in rollback button.
- **Zero Dependencies:** Pure Python (`urllib`, `json`) using MO2's built-in Qt bindings.

---

## Installation

1. Download `AILeftPanelSorter.py`.
2. Place the file inside your `Mod Organizer 2/plugins/` directory.
3. Restart Mod Organizer 2.
4. Launch the tool from **Tools -> AI Left Panel Sorter** (or from the puzzle icon on the top toolbar).

---

## Getting an API Key (Free)

### Google Gemini (Recommended - Free & Fast)
1. Go to [Google AI Studio](https://aistudio.google.com/).
2. Create an API key.
3. In the plugin, select **Google Gemini (Free tier)** and paste your key.

### Ollama (Local & Offline)
1. Install [Ollama](https://ollama.com/).
2. Run a model (e.g. `ollama run llama3.1:8b`).
3. Select **Ollama (Local / Offline)** in the plugin. Leave the key blank.

---

## License

Distributed under the MIT License. See `LICENSE` for details.
