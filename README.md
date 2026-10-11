# MO2 AI Left Panel Sorter

An intelligent Mod Organizer 2 Python plugin that automatically categorizes and sorts the **Left Panel (resource overwrite order)** and generates logical separators using LLM APIs.

While tools like LOOT manage `.esp` / `.esm` plugins on the right panel, this plugin handles loose files, textures, meshes, animations, scripts, and separators on the left panel.

> ⚠️ **Note on Pre-Built Modlists (Nolvus / LoreRim / Wabbajack):**  
> This tool is designed for building and cleaning up your own custom mod setups. Do **not** use it on massive pre-built lists, as they rely on hand-tuned overwrites that should not be automatically reorganized.

---

## Key Features

* **Mod Lock & Pinning System (🔒):** Pin sensitive mods (e.g. `XP32 Maximum Skeleton`, `Nemesis Output`, custom conflict patches) directly in the table. The plugin enforces their relative positions deterministically — the AI cannot move locked mods.
* **Selection Controls:** Quick buttons to *Lock Selected*, *Unlock Selected*, and *Clear All Locks* across your modlist.
* **Custom Rules & Invariants Engine:** A dedicated text field to enforce strict order constraints in natural language (e.g., *"Load Lux strictly after Lux - Resource Pack"* or *"Keep Nemesis Output at the absolute bottom"*).
* **Semantic Understanding:** Respects Skyrim/Bethesda overwrite logic (engine frameworks -> UI -> base textures -> body/skeletons -> animations -> dynamic patcher outputs).
* **Dynamic Separator Generation:** Generates logical categories (e.g. `[01] Core & Frameworks_separator`, `[07] Animations & Combat_separator`) and creates the actual folder markers on disk with valid `meta.ini` files.
* **Smart Diff Highlighting (LIS Algorithm):** Accurately highlights only mods that actually changed priority, rather than shifting and coloring every row when separators are introduced.
* **Base Game & DLC Protection:** Shields unmanaged engine and Creation Club files (`*` entries) so they are never shuffled.
* **Safe & Reversible:** Automatically creates timestamped backups of `modlist.txt` before applying changes. Restoring a backup cleans up any empty separator folders created during the run.
* **Advanced Settings & Timeout:** Configurable request timeout (10s – 3600s) for large lists and local offline LLMs (Ollama).
* **Provider Presets:** Built-in support for:
  * Google Gemini (Free tier)
  * OpenRouter (Free & Paid)
  * DeepSeek
  * OpenAI
  * Ollama (Local / Offline)
  * Custom Endpoints (Any OpenAI-compatible API)
* **Settings Persistence:** Saves your selected provider, model, API keys, custom rules, and mod locks per profile via `QSettings`.
* **Zero Dependencies:** Pure Python (`urllib`, `json`) using MO2's built-in Qt bindings (PyQt5 & PyQt6 compatible).

---

## Installation

1. Download `AILeftPanelSorter.py` (and optionally `ai_sorter_icon.png`).
2. Place the file inside your `Mod Organizer 2/plugins/` directory.
3. Restart Mod Organizer 2.
4. Launch the tool from **Tools -> AI Left Panel Sorter** (or from the puzzle icon on the top toolbar).

---

## Getting an API Key (Free)

### Option 1: Google Gemini (Recommended — Free & Fast)
1. Go to [Google AI Studio](https://aistudio.google.com/).
2. Sign in with your Google account and click **Get API key**.
3. Create a key and copy it into the plugin's **API Key** field.
4. Select the preset **Google Gemini (Free tier)**.

### Option 2: OpenRouter (Free Llama 3.3)
1. Go to [OpenRouter](https://openrouter.ai/).
2. Create an account and generate a key in **Keys**.
3. Select the preset **OpenRouter (Free & Paid)**.

### Option 3: Ollama (100% Local & Offline)
1. Install [Ollama](https://ollama.com/) on your PC.
2. Run `ollama run llama3.1:8b` in your terminal.
3. Select the **Ollama (Local / Offline)** preset in the plugin. No API key needed!

---

## Usage

1. Open **AI Left Panel Sorter** from the MO2 Tools menu.
2. Select your provider and enter your API key.
3. *(Optional)* Select mods to lock and click **Lock Selected**, or write specific constraints in **Custom Rules**.
4. Click **1. Analyze via AI** and wait for the model to organize the order.
5. Review the side-by-side preview table.
6. Click **2. Apply to MO2** to generate separators and update your mod order.
7. Click **Restore Backup** at any time if you wish to roll back the changes.

---

## License

Distributed under the **MIT License**.
