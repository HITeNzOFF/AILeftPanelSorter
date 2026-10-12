# -*- coding: utf-8 -*-
"""
AI Left Panel Sorter for Mod Organizer 2 - v1.3.1
Features: Lock/Pinning System, Custom Invariants & Rules Engine, Dynamic Separators,
          Live Search/Filter, Mod & Token Counter

v1.3.1:
  * Search box above the table ("Search mods..."): live, case-insensitive filtering of the rows by the
    'Current Order' / 'Proposed Order' text. Rows are only hidden (setRowHidden), never removed or
    reordered; clearing the box shows every row again. The filter is re-applied after every table rebuild.
  * Lock Selected / Unlock Selected act only on rows that are visible under the current filter
    (hidden rows can stay in Qt's selection model, e.g. after Ctrl+A or when the filter changes)
  * Info badge next to the status line: mods to sort | locked mods | estimated prompt tokens
    (~4 characters per token), refreshed on load, on every lock change and on every edit of the rules
  * The user prompt is now built by build_user_prompt() - shared by the worker and the estimate,
    so the number can't drift away from what is really sent

v1.3.0 (reviewed build):
  * refresh(False) instead of refresh() - the default refresh first SAVES MO2's in-memory
    profile and would overwrite the modlist.txt written by the plugin
  * robust JSON/response parsing, retries on 429/5xx, parameter fallback (reasoning_effort/temperature)
  * mods dropped by the AI are restored next to their old neighbours; dropped separators stay dropped
  * lock order is enforced + locks stored per profile (QSettings list bug fixed)
  * table shows the Left Panel order (lowest priority on top) and highlights really moved mods
  * Restore Backup also removes empty separators created by the last Apply
"""

import os
import re
import json
import time
import bisect
import shutil
import datetime
import urllib.request
import urllib.error
from typing import List, Dict, Set

import mobase

try:
    from PyQt6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox, QPlainTextEdit, QGroupBox,
        QAbstractItemView, QSpinBox
    )
    from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSettings
    from PyQt6.QtGui import QIcon, QColor
    IS_QT6 = True
    CHECKED = Qt.CheckState.Checked
    UNCHECKED = Qt.CheckState.Unchecked
    FLAG_USER_CHECKABLE = Qt.ItemFlag.ItemIsUserCheckable
    FLAG_ENABLED = Qt.ItemFlag.ItemIsEnabled
    FLAG_SELECTABLE = Qt.ItemFlag.ItemIsSelectable
    ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
    SELECT_ROWS = QAbstractItemView.SelectionBehavior.SelectRows
except ImportError:
    from PyQt5.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox, QPlainTextEdit, QGroupBox,
        QAbstractItemView, QSpinBox
    )
    from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSettings
    from PyQt5.QtGui import QIcon, QColor
    IS_QT6 = False
    CHECKED = Qt.Checked
    UNCHECKED = Qt.Unchecked
    FLAG_USER_CHECKABLE = Qt.ItemIsUserCheckable
    FLAG_ENABLED = Qt.ItemIsEnabled
    FLAG_SELECTABLE = Qt.ItemIsSelectable
    ALIGN_CENTER = Qt.AlignCenter
    SELECT_ROWS = QAbstractItemView.SelectRows

# Read-only cells (no ItemIsEditable): names in the table must not be edited by accident.
FLAG_PLAIN = FLAG_ENABLED | FLAG_SELECTABLE

SEPARATOR_SUFFIX = "_separator"


PRESETS = {
    "Google Gemini (Free tier)": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "model": "gemini-2.5-flash",
        "key_hint": "Enter AIzaSy... API key from Google AI Studio"
    },
    "OpenRouter (Free & Paid)": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "key_hint": "Enter sk-or-... API key from OpenRouter"
    },
    "DeepSeek": {
        "url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
        "key_hint": "Enter sk-... API key from DeepSeek"
    },
    "OpenAI": {
        "url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini",
        "key_hint": "Enter sk-... API key from OpenAI"
    },
    "Ollama (Local / Offline)": {
        "url": "http://localhost:11434/v1/chat/completions",
        "model": "llama3.1:8b",
        "key_hint": "Leave blank for local Ollama"
    },
    "Custom / Other": {
        "url": "",
        "model": "",
        "key_hint": "Enter your custom API key"
    }
}

SYSTEM_PROMPT = """You are an expert game modding assistant for Bethesda games (Skyrim, Fallout, Starfield).
Your task is to organize and sort the provided list of mods for the Mod Organizer 2 Left Panel (resource overwrite order).

CRITICAL OVERRIDE RULES:
- User Custom Rules and Locked Mods have ABSOLUTE PRIORITY over the general overwrite hierarchy. If the user specifies that a mod must stay in a certain position or follow another mod, you MUST obey that rule regardless of category.

REQUIREMENTS FOR SEPARATORS:
- Group mods into clear logical sections using separators.
- A separator MUST strictly end with the suffix "_separator" (e.g., "[01] Core & Frameworks_separator", "[02] User Interface_separator", "[03] Audio & Sounds_separator", "[04] Environment & Textures_separator", "[05] Body & Skeletons_separator", "[06] Weapons & Armor_separator", "[07] Animations & Combat_separator", "[08] NPC & Overhauls_separator", "[09] Weather & Lighting_separator", "[10] Patches & Output_separator").
- Existing separators in the input may be kept, renamed or replaced. Never leave a separator empty: every separator must be followed by at least one mod.
- Do not use the characters < > : " / \\ | ? * in separator names.
- In ascending priority order, place the separator DIRECTLY BEFORE the group of mods it categorizes.

GENERAL OVERWRITE ORDER RULES (from LOWEST priority to HIGHEST priority):
1. Engine fixes, SKSE plugins, Base Frameworks (e.g. Address Library, PapyrusTweaks)
2. UI, HUD, Menus, Fonts
3. Audio, Music, Voice lines
4. Base landscape, Architecture, Core Meshes/Textures (e.g. SMIM, Noble Skyrim)
5. Body meshes, Skeletons (XP32), Physics bodies
6. Specific retextures, Armor, Weapons, Clothing
7. Animations & Combat frameworks (Nemesis, Pandora, MCO, Vanargand, OAR)
8. NPC Overhauls, Skin textures, Facegens
9. World edits, City expansions, Weather, Lighting (Lux, ELFX)
10. Dynamic patcher outputs (Synthesis, TexGen, DynDOLOD, Nemesis Output), Late Overwrites, Compatibility Patches

OUTPUT FORMAT:
Return ONLY a valid JSON array of strings containing the exact sorted order (including all mods and newly created/retained separators) from LOWEST to HIGHEST priority.
Copy every existing mod name EXACTLY as given (same spelling, case and spaces). Never rename mods.
Do not omit any existing mods. Do not output markdown commentary or explanations outside the JSON array.
"""

# Section headers of the user prompt (shared by the worker and the token estimate).
LOCKED_HEADER = "CRITICAL LOCKED MODS (DO NOT CHANGE THEIR RELATIVE POSITIONS OR DEMOTE THEM):\n"
RULES_HEADER = "USER CUSTOM RULES & INVARIANTS (STRICT PRIORITY OVER STANDARD HIERARCHY):\n"
SORT_HEADER = "Sort and categorize the following mods from lowest overwrite priority to highest overwrite priority:\n"

# Rough rule of thumb for English text / mod names / JSON structure. Real tokenizers differ
# (non-Latin names cost noticeably more), so the number in the UI is only an estimate.
CHARS_PER_TOKEN = 4

# Parameters some providers/models reject: reasoning models reject "temperature",
# classic models reject "reasoning_effort". On 400/422 they are dropped one by one.
OPTIONAL_PAYLOAD_PARAMS = ("reasoning_effort", "temperature")
RETRYABLE_HTTP_CODES = (429, 500, 502, 503, 504)
MAX_RETRIES = 2

# How long (seconds) the plugin waits for the AI's answer; editable in 'Advanced Settings'.
DEFAULT_REQUEST_TIMEOUT = 300
MIN_REQUEST_TIMEOUT = 10
MAX_REQUEST_TIMEOUT = 3600

_INVALID_FS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Workers are kept alive here until they finish, so closing the dialog while a request is
# running can't destroy a running QThread ("QThread: Destroyed while thread is still running").
_ACTIVE_WORKERS: List["AISortWorker"] = []


def sanitize_separator(name: str) -> str:
    """Makes an AI-invented separator name safe to use as a Windows folder name."""
    base = name[:-len(SEPARATOR_SUFFIX)] if name.endswith(SEPARATOR_SUFFIX) else name
    base = _INVALID_FS_CHARS.sub("-", base).strip().rstrip(". ")
    base = base[:100].strip()
    if not base:
        base = "Section"
    return base + SEPARATOR_SUFFIX


def build_user_prompt(mod_names: List[str], locked_mods: List[str], custom_rules: str,
                      mods_json: str = None) -> str:
    """The user message sent to the AI. Used by the worker (real request) and by the dialog
    (token estimate). mods_json lets the dialog pass a pre-serialised list so that the estimate
    can be refreshed on every click/keystroke without dumping the whole modlist again."""
    parts = []
    if locked_mods:
        parts.append(LOCKED_HEADER + "\n".join(f"- {m}" for m in locked_mods))

    custom_rules = (custom_rules or "").strip()
    if custom_rules:
        parts.append(RULES_HEADER + custom_rules)

    if mods_json is None:
        mods_json = json.dumps(mod_names, ensure_ascii=False)
    parts.append(SORT_HEADER + mods_json)
    return "\n\n".join(parts)


def compute_moved(current: List[str], proposed: List[str]) -> Set[str]:
    """Mods that really changed their relative position.
    Uses the longest increasing subsequence: everything inside it kept its relative order,
    everything outside it was moved. (Row-by-row comparison would flag nearly every row
    as soon as a single new separator shifts the list.)"""
    cur_idx = {}
    for n in current:
        if not n.endswith(SEPARATOR_SUFFIX):
            cur_idx[n] = len(cur_idx)

    names = [n for n in proposed if n in cur_idx]
    seq = [cur_idx[n] for n in names]

    tails: List[int] = []
    tails_pos: List[int] = []
    prev = [-1] * len(seq)
    for pos, val in enumerate(seq):
        k = bisect.bisect_left(tails, val)
        if k == len(tails):
            tails.append(val)
            tails_pos.append(pos)
        else:
            tails[k] = val
            tails_pos[k] = pos
        prev[pos] = tails_pos[k - 1] if k > 0 else -1

    keep: Set[int] = set()
    p = tails_pos[-1] if tails_pos else -1
    while p != -1:
        keep.add(p)
        p = prev[p]

    return {names[i] for i in range(len(names)) if i not in keep}


class ApiHttpError(Exception):
    """HTTP error with the body already read (an HTTPError body can only be read once)."""

    def __init__(self, code: int, body: str, retry_after=None):
        super().__init__(f"HTTP {code}: {body[:1500]}")
        self.code = code
        self.body = body
        self.retry_after = retry_after


class AISortWorker(QThread):
    # NOTE: renamed from finished/error. A signal called "finished" shadowed QThread.finished.
    sorted_ready = pyqtSignal(list)
    failed = pyqtSignal(str)
    progress_update = pyqtSignal(str)

    def __init__(
        self,
        api_url: str,
        api_key: str,
        model: str,
        mod_names: List[str],
        locked_mods: List[str] = None,
        custom_rules: str = "",
        timeout: int = DEFAULT_REQUEST_TIMEOUT
    ):
        super().__init__()
        self.api_url = api_url.strip()
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.mod_names = mod_names              # ascending order: lowest priority -> highest
        self.locked_mods = locked_mods or []    # same order as mod_names
        self.custom_rules = custom_rules.strip()
        self.timeout = int(timeout)

    # ------------------------------------------------------------------ HTTP
    def _send_request(self, payload: dict) -> str:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "MO2-AI-Sorter/1.3.1"
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.api_url, data=data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = str(e.reason)
            retry_after = None
            try:
                ra = e.headers.get("Retry-After") if e.headers else None
                retry_after = float(ra) if ra is not None else None
            except ValueError:
                retry_after = None
            raise ApiHttpError(e.code, body, retry_after) from None

    def _request_with_fallbacks(self, payload: dict) -> str:
        """Drops params the provider rejects (400/422) and retries on 429/5xx."""
        payload = dict(payload)
        retries = 0
        while True:
            try:
                return self._send_request(payload)
            except ApiHttpError as err:
                if err.code in (400, 422):
                    body = err.body.lower()
                    present = [p for p in OPTIONAL_PAYLOAD_PARAMS if p in payload]
                    mentioned = [p for p in present if p in body]
                    candidates = mentioned or present
                    if not candidates:
                        raise
                    dropped = candidates[0]
                    payload.pop(dropped)
                    self.progress_update.emit(f"Provider rejected '{dropped}', retrying without it...")
                    continue
                if err.code in RETRYABLE_HTTP_CODES and retries < MAX_RETRIES:
                    retries += 1
                    delay = err.retry_after if err.retry_after is not None else 5 * retries
                    delay = min(max(delay, 1), 30)
                    self.progress_update.emit(
                        f"HTTP {err.code}, retry {retries}/{MAX_RETRIES} in {int(delay)}s..."
                    )
                    time.sleep(delay)
                    continue
                raise

    # --------------------------------------------------------------- parsing
    @staticmethod
    def _extract_json_array(text: str) -> list:
        text = text.strip()
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()

        parsed = None
        try:
            parsed = json.loads(text)
        except ValueError:
            # Commentary around the array: try decoding from every "[" and take the first
            # non-empty array of strings.
            decoder = json.JSONDecoder()
            for match in re.finditer(r"\[", text):
                try:
                    obj, _ = decoder.raw_decode(text[match.start():])
                except ValueError:
                    continue
                if isinstance(obj, list) and obj and all(isinstance(x, str) for x in obj):
                    parsed = obj
                    break

        if isinstance(parsed, dict):  # {"order": [...]}
            for value in parsed.values():
                if isinstance(value, list):
                    parsed = value
                    break

        if not isinstance(parsed, list):
            raise ValueError("API response does not contain a valid JSON array (it may have been truncated).")
        return parsed

    def _parse_response(self, raw_response: str) -> list:
        res_json = json.loads(raw_response)

        if isinstance(res_json, dict) and res_json.get("error") and not res_json.get("choices"):
            raise ValueError(f"API error: {res_json['error']}")

        try:
            ai_text = (res_json["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ValueError("Unexpected API response: " + raw_response[:500])

        if not ai_text:
            raise ValueError("The model returned an empty response (blocked, truncated or out of tokens).")

        for think_tag in ("</think>", "</thought>"):
            if think_tag in ai_text:
                ai_text = ai_text.split(think_tag)[-1].strip()

        return self._extract_json_array(ai_text)

    # ----------------------------------------------------------- validation
    def _normalize_result(self, sorted_list: list) -> List[str]:
        original_set = set(self.mod_names)
        result: List[str] = []
        seen: Set[str] = set()

        for item in sorted_list:
            if not isinstance(item, str):
                continue
            clean_item = item.strip()
            if not clean_item:
                continue
            if clean_item in original_set:
                pass
            elif clean_item.endswith(SEPARATOR_SUFFIX):
                clean_item = sanitize_separator(clean_item)
            else:
                continue  # hallucinated mod name
            if clean_item in seen:
                continue
            result.append(clean_item)
            seen.add(clean_item)

        # Mods the AI forgot go back next to their original neighbour (not to the very end,
        # which would be the HIGHEST overwrite priority). Separators the AI dropped on purpose
        # are NOT restored.
        restored = 0
        for i, name in enumerate(self.mod_names):
            if name in seen or name.endswith(SEPARATOR_SUFFIX):
                continue
            insert_at = 0
            for j in range(i - 1, -1, -1):
                prev = self.mod_names[j]
                if prev in seen:
                    insert_at = result.index(prev) + 1
                    break
            result.insert(insert_at, name)
            seen.add(name)
            restored += 1

        if restored:
            self.progress_update.emit(f"AI omitted {restored} mod(s) - restored near their original position.")
        return result

    def _prune_empty_separators(self, result: List[str]) -> List[str]:
        """Drops AI-created separators that have no mod after them (empty sections)."""
        original_set = set(self.mod_names)
        pruned: List[str] = []
        for i, name in enumerate(result):
            if name.endswith(SEPARATOR_SUFFIX) and name not in original_set:
                nxt = result[i + 1] if i + 1 < len(result) else None
                if nxt is None or nxt.endswith(SEPARATOR_SUFFIX):
                    continue
            pruned.append(name)
        return pruned

    def _enforce_locked_order(self, items: List[str], locked: List[str]) -> List[str]:
        """Locked mods keep their original relative order no matter what the AI did."""
        locked_set = set(locked)
        present = set(items)
        ordered = [m for m in locked if m in present]
        if len(ordered) < 2:
            return items
        slots = [i for i, item in enumerate(items) if item in locked_set]
        new_items = list(items)
        for slot, mod_name in zip(slots, ordered):
            new_items[slot] = mod_name
        return new_items

    # ------------------------------------------------------------------- run
    def run(self):
        try:
            self.progress_update.emit("Preparing payload with custom constraints...")

            user_content = build_user_prompt(self.mod_names, self.locked_mods, self.custom_rules)

            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content}
                ],
                "temperature": 0.1,
                "reasoning_effort": "high"
            }

            self.progress_update.emit("AI is analyzing and organizing mods...")
            raw_response = self._request_with_fallbacks(payload)

            sorted_list = self._parse_response(raw_response)
            result = self._normalize_result(sorted_list)
            result = self._prune_empty_separators(result)
            if self.locked_mods:
                result = self._enforce_locked_order(result, self.locked_mods)

            self.sorted_ready.emit(result)

        except ApiHttpError as e:
            self.failed.emit(str(e))
        except urllib.error.URLError as e:
            self.failed.emit(f"Connection error: {e.reason}")
        except Exception as e:
            self.failed.emit(str(e) or type(e).__name__)


class SorterDialog(QDialog):
    def __init__(self, organizer: mobase.IOrganizer, parent=None):
        super().__init__(parent)
        self._organizer = organizer
        self.setWindowTitle("AI Left Panel Sorter v1.3.1")
        self.resize(1060, 780)

        self.settings = QSettings("MO2Community", "AILeftPanelSorter")

        self.profile_path = self._organizer.profilePath()
        self.modlist_path = os.path.join(self.profile_path, "modlist.txt")
        self.backup_path = os.path.join(self.profile_path, "modlist.txt.ai_backup")
        self.created_seps_path = os.path.join(self.profile_path, "modlist.txt.ai_separators.json")

        self.original_lines: List[str] = []
        self.raw_mods_order: List[str] = []         # file order (as in modlist.txt)
        self.mod_prefixes: Dict[str, str] = {}
        self.lead_foreign: List[str] = []           # '*' entries at the top of the file (kept in place)
        self.trail_foreign: List[str] = []          # '*' entries at the bottom of the file (kept in place)
        self.sortable_file_order: List[str] = []    # what is sent to the AI (file order)
        self.proposed_order: List[str] = []         # file order, ready to be written
        self.locked_mods_set: Set[str] = set()
        self.file_is_descending = True
        self.worker = None
        self.request_timeout = DEFAULT_REQUEST_TIMEOUT
        self._is_populating = False
        self._api_keys: Dict[str, str] = {}
        self._active_preset = ""

        # Cache for the mod/token counter (rebuilt whenever the modlist is (re)loaded).
        self._sortable_set: Set[str] = set()
        self._sortable_mod_count = 0
        self._sortable_sep_count = 0
        self._mods_json_cache = "[]"

        self._setup_ui()
        self._load_saved_settings()
        self._load_current_modlist()

    # ------------------------------------------------------------------- UI
    def _setup_ui(self):
        layout = QVBoxLayout(self)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Provider:"))
        self.preset_combo = QComboBox()
        for name in PRESETS.keys():
            self.preset_combo.addItem(name)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        top_row.addWidget(self.preset_combo, 2)

        top_row.addWidget(QLabel("Model:"))
        self.model_input = QLineEdit()
        top_row.addWidget(self.model_input, 2)
        layout.addLayout(top_row)

        creds_row = QHBoxLayout()
        creds_row.addWidget(QLabel("URL:"))
        self.url_input = QLineEdit()
        creds_row.addWidget(self.url_input, 3)

        creds_row.addWidget(QLabel("API Key:"))
        self.key_input = QLineEdit()
        if IS_QT6:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        else:
            self.key_input.setEchoMode(QLineEdit.Password)
        creds_row.addWidget(self.key_input, 2)
        layout.addLayout(creds_row)

        rules_group = QGroupBox("Custom Rules & Invariants (Optional Prompt Constraints)")
        rules_layout = QVBoxLayout(rules_group)
        rules_layout.setContentsMargins(6, 6, 6, 6)
        self.rules_input = QPlainTextEdit()
        self.rules_input.setPlaceholderText(
            "Enter custom rules or strict invariants here, e.g.:\n"
            "- Never move 'Nemesis Output' and keep it at the very bottom.\n"
            "- Load 'Lux' strictly after 'Lux - Resource Pack'.\n"
            "- Keep 'XP32 Maximum Skeleton' above animation mods."
        )
        self.rules_input.setMaximumHeight(80)
        rules_layout.addWidget(self.rules_input)
        layout.addWidget(rules_group)

        lock_bar = QHBoxLayout()
        lock_bar.addWidget(QLabel("Selection Controls:"))
        self.btn_lock_sel = QPushButton("🔒 Lock Selected")
        self.btn_lock_sel.clicked.connect(self._lock_selected)
        lock_bar.addWidget(self.btn_lock_sel)

        self.btn_unlock_sel = QPushButton("🔓 Unlock Selected")
        self.btn_unlock_sel.clicked.connect(self._unlock_selected)
        lock_bar.addWidget(self.btn_unlock_sel)

        self.btn_unlock_all = QPushButton("Clear All Locks")
        self.btn_unlock_all.clicked.connect(self._unlock_all)
        lock_bar.addWidget(self.btn_unlock_all)
        lock_bar.addStretch()

        # Live search: hides table rows that don't contain the text (see _apply_filter).
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search mods...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(220)
        self.search_input.setMaximumWidth(360)
        self.search_input.setToolTip(
            "Filters the table by the 'Current Order' and 'Proposed Order' columns (case-insensitive).\n"
            "Lock Selected / Unlock Selected only affect the rows that stay visible."
        )
        self.search_input.textChanged.connect(self._apply_filter)
        lock_bar.addWidget(self.search_input, 1)
        layout.addLayout(lock_bar)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([
            "Lock 🔒",
            "Current Order (Left Panel: top = lowest priority)",
            "Proposed Order (with Separators)"
        ])
        header = self.table.horizontalHeader()
        if IS_QT6:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        else:
            header.setSectionResizeMode(0, QHeaderView.Fixed)
            header.setSectionResizeMode(1, QHeaderView.Stretch)
            header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 85)
        self.table.setSelectionBehavior(SELECT_ROWS)
        self.table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.table)

        # Status line + compact info badge (mods / locked / estimated prompt tokens).
        status_row = QHBoxLayout()
        self.status_label = QLabel("Ready.")
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label, 1)

        self.stats_label = QLabel("")
        self.stats_label.setStyleSheet(
            "QLabel { border: 1px solid palette(mid); border-radius: 4px; padding: 2px 8px; }"
        )
        status_row.addWidget(self.stats_label, 0)
        layout.addLayout(status_row)
        # The estimate depends on the custom rules text, so refresh it while the user types.
        self.rules_input.textChanged.connect(self._update_stats)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        btn_layout = QHBoxLayout()
        self.btn_analyze = QPushButton("1. Analyze via AI")
        self.btn_analyze.clicked.connect(self._start_ai_sorting)
        btn_layout.addWidget(self.btn_analyze)

        self.btn_apply = QPushButton("2. Apply to MO2")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._apply_sorting)
        btn_layout.addWidget(self.btn_apply)

        self.btn_restore = QPushButton("Restore Backup")
        self.btn_restore.clicked.connect(self._restore_backup)
        btn_layout.addWidget(self.btn_restore)

        self.btn_advanced = QPushButton("Advanced Settings")
        self.btn_advanced.clicked.connect(self._open_advanced_settings)
        btn_layout.addWidget(self.btn_advanced)

        layout.addLayout(btn_layout)

    # -------------------------------------------------------------- settings
    def _on_preset_changed(self):
        new_preset = self.preset_combo.currentText()
        # remember the key typed for the previous provider, show the key of the new one
        if self._active_preset:
            self._api_keys[self._active_preset] = self.key_input.text().strip()
        self._active_preset = new_preset

        data = PRESETS.get(new_preset, {})
        if new_preset != "Custom / Other":
            self.url_input.setText(data.get("url", ""))
            self.model_input.setText(data.get("model", ""))
        self.key_input.setPlaceholderText(data.get("key_hint", ""))
        self.key_input.setText(self._api_keys.get(new_preset, ""))

    def _locked_settings_key(self) -> str:
        # Locks are stored per MO2 profile (mod names differ between profiles).
        profile_name = os.path.basename(os.path.normpath(self.profile_path)) or "default"
        return "locked_mods_json/" + profile_name

    @staticmethod
    def _to_str_list(raw) -> List[str]:
        """QSettings returns a str for 1-element lists and ''/None for empty ones - normalise it."""
        if raw is None:
            return []
        if isinstance(raw, (list, tuple)):
            return [str(x) for x in raw]
        if isinstance(raw, str):
            raw = raw.strip()
            if not raw:
                return []
            try:
                data = json.loads(raw)
                if isinstance(data, list):
                    return [str(x) for x in data]
            except ValueError:
                pass
            return [raw]
        return []

    def _load_saved_settings(self):
        saved_preset = str(self.settings.value("preset", "Google Gemini (Free tier)"))
        idx = self.preset_combo.findText(saved_preset)
        if idx == -1:
            idx = 0
        preset_name = self.preset_combo.itemText(idx)

        raw_keys = self.settings.value("api_keys_json", "")
        try:
            loaded = json.loads(raw_keys) if raw_keys else {}
            self._api_keys = {str(k): str(v) for k, v in loaded.items()} if isinstance(loaded, dict) else {}
        except ValueError:
            self._api_keys = {}
        legacy_key = self.settings.value("key", "")  # single key from v1.3.0
        if legacy_key and preset_name not in self._api_keys:
            self._api_keys[preset_name] = str(legacy_key)

        # setCurrentIndex() emits nothing when the index doesn't change (first start = index 0),
        # so URL/model/hint stayed empty. Set the index silently and call the handler explicitly.
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(idx)
        self.preset_combo.blockSignals(False)
        self._active_preset = ""
        self._on_preset_changed()

        saved_url = self.settings.value("url", "")
        saved_model = self.settings.value("model", "")
        saved_rules = self.settings.value("custom_rules", "")
        if saved_url:
            self.url_input.setText(str(saved_url))
        if saved_model:
            self.model_input.setText(str(saved_model))
        if saved_rules:
            self.rules_input.setPlainText(str(saved_rules))

        try:
            saved_timeout = int(self.settings.value("request_timeout", DEFAULT_REQUEST_TIMEOUT))
        except (TypeError, ValueError):
            saved_timeout = DEFAULT_REQUEST_TIMEOUT
        self.request_timeout = max(MIN_REQUEST_TIMEOUT, min(MAX_REQUEST_TIMEOUT, saved_timeout))

        saved_locked = self.settings.value(self._locked_settings_key(), None)
        if saved_locked is None:
            saved_locked = self.settings.value("locked_mods", [])  # legacy global key (v1.3.0)
        self.locked_mods_set = set(self._to_str_list(saved_locked))

    def _save_settings(self):
        if self._active_preset:
            self._api_keys[self._active_preset] = self.key_input.text().strip()
        self.settings.setValue("preset", self.preset_combo.currentText())
        self.settings.setValue("url", self.url_input.text().strip())
        self.settings.setValue("model", self.model_input.text().strip())
        self.settings.setValue("api_keys_json", json.dumps(self._api_keys, ensure_ascii=False))
        self.settings.remove("key")
        self.settings.setValue("custom_rules", self.rules_input.toPlainText())
        self.settings.setValue("request_timeout", int(self.request_timeout))
        self.settings.setValue(
            self._locked_settings_key(),
            json.dumps(sorted(self.locked_mods_set), ensure_ascii=False)
        )

    def done(self, result):
        # Persist URL/model/key/rules even if the user closes the dialog without pressing Analyze.
        try:
            self._save_settings()
        except Exception:
            pass
        super().done(result)

    # ---------------------------------------------------------- modlist I/O
    def _to_panel(self, file_order: List[str]) -> List[str]:
        """modlist.txt is stored highest-priority first; the MO2 Left Panel shows lowest first."""
        return list(reversed(file_order)) if self.file_is_descending else list(file_order)

    def _from_panel(self, panel_order: List[str]) -> List[str]:
        return list(reversed(panel_order)) if self.file_is_descending else list(panel_order)

    def _detect_descending(self) -> bool:
        try:
            mod_list = self._organizer.modList()
            existing = set(mod_list.allMods())
            valid = [
                m for m in self.raw_mods_order
                if m in existing and self.mod_prefixes.get(m) != "*"
            ]
            if len(valid) >= 2:
                return mod_list.priority(valid[0]) > mod_list.priority(valid[-1])
        except Exception:
            pass
        return True

    def _load_current_modlist(self):
        self.original_lines = []
        self.raw_mods_order = []
        self.mod_prefixes = {}
        self.lead_foreign = []
        self.trail_foreign = []
        self.sortable_file_order = []
        self.proposed_order = []
        self.btn_apply.setEnabled(False)
        self._rebuild_stats_cache()

        if not os.path.exists(self.modlist_path):
            QMessageBox.critical(self, "Error", f"File not found: {self.modlist_path}")
            self._populate_table([], [])
            self._update_stats()
            return

        with open(self.modlist_path, "r", encoding="utf-8-sig") as f:
            self.original_lines = [line.strip() for line in f.read().splitlines()]

        for line in self.original_lines:
            if not line or line.startswith("#"):
                continue
            prefix = line[0]
            name = line[1:]
            if prefix not in "+-*" or not name:
                continue
            self.raw_mods_order.append(name)
            self.mod_prefixes[name] = prefix

        self.file_is_descending = self._detect_descending()

        # '*' = unmanaged entries (official DLC / Creation Club). They must not be shuffled by the AI,
        # so leading/trailing blocks of them stay exactly where they are.
        names = self.raw_mods_order
        i = 0
        while i < len(names) and self.mod_prefixes[names[i]] == "*":
            i += 1
        j = len(names)
        while j > i and self.mod_prefixes[names[j - 1]] == "*":
            j -= 1
        self.lead_foreign = names[:i]
        self.trail_foreign = names[j:]
        self.sortable_file_order = names[i:j]

        self._rebuild_stats_cache()
        self._populate_table(self._to_panel(self.raw_mods_order), [])
        self._update_stats()

    # ----------------------------------------------------------------- table
    def _populate_table(self, current: List[str], proposed: List[str]):
        """current / proposed are in Left Panel order (lowest priority first)."""
        self._is_populating = True
        try:
            moved = compute_moved(current, proposed) if proposed else set()
            current_set = set(current)
            max_rows = max(len(current), len(proposed))
            self.table.setRowCount(max_rows)

            color_separator = QColor(60, 90, 130, 80)
            color_new_separator = QColor(30, 150, 170, 110)
            color_modified = QColor(255, 200, 120, 90)
            color_locked = QColor(40, 130, 80, 80)

            for i in range(max_rows):
                curr_text = current[i] if i < len(current) else ""
                prop_text = proposed[i] if i < len(proposed) else ""

                lock_item = QTableWidgetItem()
                if curr_text and not curr_text.endswith(SEPARATOR_SUFFIX):
                    lock_item.setFlags(FLAG_ENABLED | FLAG_USER_CHECKABLE | FLAG_SELECTABLE)
                    is_locked = curr_text in self.locked_mods_set
                    lock_item.setCheckState(CHECKED if is_locked else UNCHECKED)
                    lock_item.setText("Locked" if is_locked else "")
                    if is_locked:
                        lock_item.setForeground(QColor(60, 200, 110))
                else:
                    lock_item.setFlags(FLAG_ENABLED)
                    lock_item.setText("")
                lock_item.setTextAlignment(ALIGN_CENTER)
                self.table.setItem(i, 0, lock_item)

                item_curr = QTableWidgetItem(curr_text)
                item_curr.setFlags(FLAG_PLAIN)
                if curr_text.endswith(SEPARATOR_SUFFIX):
                    item_curr.setBackground(color_separator)
                elif curr_text in self.locked_mods_set:
                    item_curr.setBackground(color_locked)
                self.table.setItem(i, 1, item_curr)

                item_prop = QTableWidgetItem(prop_text)
                item_prop.setFlags(FLAG_PLAIN)
                if prop_text.endswith(SEPARATOR_SUFFIX):
                    item_prop.setBackground(color_new_separator if prop_text not in current_set else color_separator)
                elif prop_text in self.locked_mods_set:
                    item_prop.setBackground(color_locked)
                elif prop_text in moved:
                    item_prop.setBackground(color_modified)
                self.table.setItem(i, 2, item_prop)
        finally:
            self._is_populating = False

        # Row visibility is stored per row index and survives setRowCount(), so the filter has to be
        # re-applied after every rebuild (this also un-hides rows when the search box is empty).
        self._apply_filter()

    # ---------------------------------------------------------- search / filter
    def _apply_filter(self, *_args):
        """Hides every row whose 'Current Order' and 'Proposed Order' text both lack the search text
        (case-insensitive). setRowHidden() never touches items, so it can't trigger itemChanged;
        the lock state lives in locked_mods_set and in the items themselves, not in row visibility."""
        query = self.search_input.text().strip().casefold()
        self.table.setUpdatesEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                if not query:
                    hidden = False
                else:
                    curr_item = self.table.item(row, 1)
                    prop_item = self.table.item(row, 2)
                    curr_text = curr_item.text().casefold() if curr_item else ""
                    prop_text = prop_item.text().casefold() if prop_item else ""
                    hidden = not (query in curr_text or query in prop_text)
                self.table.setRowHidden(row, hidden)
        finally:
            self.table.setUpdatesEnabled(True)

    def _selected_visible_rows(self) -> List[int]:
        """Selected rows that are not hidden by the filter (hidden rows can stay in the selection model)."""
        rows = sorted(set(index.row() for index in self.table.selectedIndexes()))
        return [row for row in rows if not self.table.isRowHidden(row)]

    # ------------------------------------------------------- mod / token counter
    def _rebuild_stats_cache(self):
        """Caches what only changes when the modlist is (re)loaded, so the counter can be refreshed
        on every lock click / rules keystroke without serialising the whole modlist again."""
        entries = self.sortable_file_order
        self._sortable_set = set(entries)
        self._sortable_sep_count = sum(1 for n in entries if n.endswith(SEPARATOR_SUFFIX))
        self._sortable_mod_count = len(entries) - self._sortable_sep_count
        self._mods_json_cache = json.dumps(self._to_panel(entries), ensure_ascii=False)

    def _update_stats(self, *_args):
        """'Mods to sort | Locked | Est. prompt tokens'. Only entries that are really sent to the AI count:
        leading/trailing '*' blocks (DLC / Creation Club) are excluded, and so are locks on them."""
        locked_sent = [m for m in self.locked_mods_set if m in self._sortable_set]

        tokens = 0
        if self._sortable_set:
            user_content = build_user_prompt(
                self.sortable_file_order,
                locked_sent,
                self.rules_input.toPlainText(),
                mods_json=self._mods_json_cache
            )
            chars = len(SYSTEM_PROMPT) + len(user_content)
            tokens = (chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
            if tokens >= 100:
                tokens = int(round(tokens, -1))  # false precision looks silly for an estimate

        self.stats_label.setText(
            f"Mods to sort: {self._sortable_mod_count:,} | "
            f"Locked: {len(locked_sent):,} | "
            f"Est. prompt tokens: ~{tokens:,}"
        )
        self.stats_label.setToolTip(
            f"Entries sent to the AI: {len(self._sortable_set):,} "
            f"({self._sortable_mod_count:,} mods + {self._sortable_sep_count:,} separators).\n"
            "Leading/trailing '*' entries (DLC / Creation Club) are not sent.\n"
            "Estimate = (system prompt + locked list + custom rules + mod list as JSON) / "
            f"{CHARS_PER_TOKEN} characters per token.\n"
            "The real count depends on the model's tokenizer (non-Latin names cost more tokens)."
        )

    def _on_table_item_changed(self, item: QTableWidgetItem):
        if self._is_populating or item.column() != 0:
            return
        curr_item = self.table.item(item.row(), 1)
        if not curr_item:
            return
        mod_name = curr_item.text().strip()
        if not mod_name or mod_name.endswith(SEPARATOR_SUFFIX):
            return

        self._is_populating = True  # our own setText()/setBackground() below must not re-enter
        try:
            if item.checkState() == CHECKED:
                self.locked_mods_set.add(mod_name)
                item.setText("Locked")
                item.setForeground(QColor(60, 200, 110))
                curr_item.setBackground(QColor(40, 130, 80, 80))
            else:
                self.locked_mods_set.discard(mod_name)
                item.setText("")
                curr_item.setBackground(QColor(0, 0, 0, 0))
        finally:
            self._is_populating = False

        self._update_stats()
        self._save_settings()

    def _lock_selected(self):
        for row in self._selected_visible_rows():
            item_lock = self.table.item(row, 0)
            curr_item = self.table.item(row, 1)
            if item_lock and curr_item:
                mod_name = curr_item.text().strip()
                if mod_name and not mod_name.endswith(SEPARATOR_SUFFIX):
                    item_lock.setCheckState(CHECKED)

    def _unlock_selected(self):
        for row in self._selected_visible_rows():
            item_lock = self.table.item(row, 0)
            if item_lock:
                item_lock.setCheckState(UNCHECKED)

    def _unlock_all(self):
        self._is_populating = True
        try:
            self.locked_mods_set.clear()
            for row in range(self.table.rowCount()):
                item_lock = self.table.item(row, 0)
                curr_item = self.table.item(row, 1)
                if item_lock and (item_lock.flags() & FLAG_USER_CHECKABLE):
                    item_lock.setCheckState(UNCHECKED)
                    item_lock.setText("")
                if curr_item and not curr_item.text().endswith(SEPARATOR_SUFFIX):
                    curr_item.setBackground(QColor(0, 0, 0, 0))
        finally:
            self._is_populating = False
        self._update_stats()
        self._save_settings()

    # ------------------------------------------------------------------- AI
    def _start_ai_sorting(self):
        api_url = self.url_input.text().strip()
        api_key = self.key_input.text().strip()
        model = self.model_input.text().strip()

        if not api_url or not model:
            QMessageBox.warning(self, "Missing Configuration", "Please specify a valid URL and model name.")
            return

        is_local = any(h in api_url for h in ("localhost", "127.0.0.1", "[::1]", "0.0.0.0"))
        if not api_key and not is_local:
            yes_btn = QMessageBox.StandardButton.Yes if IS_QT6 else QMessageBox.Yes
            no_btn = QMessageBox.StandardButton.No if IS_QT6 else QMessageBox.No
            reply = QMessageBox.question(
                self, "API key is empty",
                "No API key entered for a remote provider - the request will most likely fail (HTTP 401/403).\nContinue anyway?",
                yes_btn | no_btn
            )
            if reply != yes_btn:
                return

        mods_to_send = self._to_panel(self.sortable_file_order)  # lowest -> highest priority
        if not mods_to_send:
            QMessageBox.warning(self, "Nothing to sort", "The modlist is empty.")
            return

        self._save_settings()

        locked_mods_in_order = [m for m in mods_to_send if m in self.locked_mods_set]
        custom_rules = self.rules_input.toPlainText().strip()

        self.btn_analyze.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        self.worker = AISortWorker(
            api_url=api_url,
            api_key=api_key,
            model=model,
            mod_names=mods_to_send,
            locked_mods=locked_mods_in_order,
            custom_rules=custom_rules,
            timeout=self.request_timeout
        )
        self.worker.progress_update.connect(self._on_progress)
        self.worker.sorted_ready.connect(self._on_ai_success)
        self.worker.failed.connect(self._on_ai_error)

        # keep the thread object alive even if the dialog is closed while the request is running
        _ACTIVE_WORKERS[:] = [w for w in _ACTIVE_WORKERS if w.isRunning()]
        _ACTIVE_WORKERS.append(self.worker)
        self.worker.start()

    def _open_advanced_settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Advanced Settings")
        lay = QVBoxLayout(dlg)

        row = QHBoxLayout()
        row.addWidget(QLabel("AI cooldown / request timeout (seconds):"))
        spin = QSpinBox()
        spin.setRange(MIN_REQUEST_TIMEOUT, MAX_REQUEST_TIMEOUT)
        spin.setSingleStep(10)
        spin.setValue(self.request_timeout)
        row.addWidget(spin)
        lay.addLayout(row)

        hint = QLabel(
            "How long the plugin waits for the AI to answer before giving up "
            f"(default: {DEFAULT_REQUEST_TIMEOUT}). Increase it for big modlists, slow providers "
            "or local models (Ollama)."
        )
        hint.setWordWrap(True)
        lay.addWidget(hint)

        btn_row = QHBoxLayout()
        btn_reset = QPushButton("Reset to default")
        btn_reset.clicked.connect(lambda _=False: spin.setValue(DEFAULT_REQUEST_TIMEOUT))
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        btn_ok = QPushButton("OK")
        btn_ok.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_ok)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addWidget(btn_cancel)
        lay.addLayout(btn_row)

        accepted = dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()
        if accepted:
            self.request_timeout = int(spin.value())
            self._save_settings()
            self.status_label.setText(f"AI request timeout set to {self.request_timeout} s.")

    def _on_progress(self, msg: str):
        self.status_label.setText(msg)

    def _on_ai_success(self, sorted_panel: List[str]):
        self.progress_bar.setVisible(False)
        self.btn_analyze.setEnabled(True)

        sorted_file = self._from_panel(sorted_panel)
        self.proposed_order = self.lead_foreign + sorted_file + self.trail_foreign

        current_panel = self._to_panel(self.raw_mods_order)
        proposed_panel = self._to_panel(self.proposed_order)
        self._populate_table(current_panel, proposed_panel)

        cur_set, prop_set = set(current_panel), set(proposed_panel)
        moved = len(compute_moved(current_panel, proposed_panel))
        new_seps = sum(1 for n in proposed_panel if n.endswith(SEPARATOR_SUFFIX) and n not in cur_set)
        removed_seps = sum(1 for n in current_panel if n.endswith(SEPARATOR_SUFFIX) and n not in prop_set)
        self.status_label.setText(
            f"Analysis complete: {moved} mod(s) moved, {new_seps} new separator(s), "
            f"{removed_seps} separator(s) removed. Review the proposed order below."
        )
        self.btn_apply.setEnabled(True)

    def _on_ai_error(self, err_msg: str):
        self.progress_bar.setVisible(False)
        self.btn_analyze.setEnabled(True)
        self.status_label.setText("Request failed.")
        QMessageBox.critical(self, "API Error", f"{err_msg}")

    # ------------------------------------------------------- apply / restore
    def _refresh_mo2(self) -> bool:
        """refresh(False): do NOT let MO2 save its in-memory profile first - that would overwrite
        the modlist.txt we just wrote with the old order."""
        try:
            self._organizer.refresh(False)
            return True
        except Exception:
            return False

    def _write_modlist_atomic(self, lines: List[str]):
        tmp_path = self.modlist_path + ".ai_tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp_path, self.modlist_path)

    def _apply_sorting(self):
        if not self.proposed_order:
            return

        yes_btn = QMessageBox.StandardButton.Yes if IS_QT6 else QMessageBox.Yes
        no_btn = QMessageBox.StandardButton.No if IS_QT6 else QMessageBox.No

        reply = QMessageBox.question(
            self,
            "Confirm Changes",
            "This will create new separators on disk and update your Left Panel mod order.\nProceed?",
            yes_btn | no_btn
        )
        if reply != yes_btn:
            return

        try:
            shutil.copyfile(self.modlist_path, self.backup_path)

            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            ts_backup = os.path.join(self.profile_path, f"modlist.txt.bak_{timestamp}")
            shutil.copyfile(self.modlist_path, ts_backup)

            mods_dir = self._organizer.modsPath()
            created: List[str] = []

            new_lines = ["# This file was automatically sorted by MO2 AI Sorter"]
            for item in self.proposed_order:
                if item.endswith(SEPARATOR_SUFFIX):
                    sep_folder = os.path.join(mods_dir, item)
                    if not os.path.exists(sep_folder):
                        os.makedirs(sep_folder, exist_ok=True)
                        # same meta.ini fields that MO2's own createMod() writes
                        with open(os.path.join(sep_folder, "meta.ini"), "w", encoding="utf-8") as meta:
                            meta.write(
                                "[General]\nmodid=0\nversion=\nnewestVersion=\n"
                                "category=0\ninstallationFile=\n"
                            )
                        created.append(item)
                    new_lines.append(f"-{item}")
                else:
                    prefix = self.mod_prefixes.get(item, "+")
                    new_lines.append(f"{prefix}{item}")

            self._write_modlist_atomic(new_lines)

            with open(self.created_seps_path, "w", encoding="utf-8") as f:
                json.dump({"created": created, "timestamp": timestamp}, f, ensure_ascii=False)

            refreshed = self._refresh_mo2()
            if refreshed:
                QMessageBox.information(
                    self, "Success",
                    "Separators created and mod order written.\n"
                    "MO2 refreshes asynchronously - check the Left Panel. If the order did not change, "
                    "restart MO2 (the new modlist.txt is already on disk; a backup was made)."
                )
            else:
                QMessageBox.warning(
                    self, "Written - restart MO2",
                    "modlist.txt was written, but MO2 could not be refreshed automatically.\n"
                    "Restart Mod Organizer (or switch profile and back) to load the new order."
                )
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Write Error", f"{e}")

    def _cleanup_created_separators(self) -> int:
        """Removes separator folders created by the last Apply (only if they are still empty and not
        part of the restored modlist), so Restore really returns to the previous state."""
        if not os.path.exists(self.created_seps_path):
            return 0
        removed = 0
        try:
            with open(self.created_seps_path, "r", encoding="utf-8") as f:
                names = json.load(f).get("created", [])
            mods_dir = os.path.normpath(self._organizer.modsPath())
            in_modlist = set(self.raw_mods_order)
            for name in names:
                if (not isinstance(name, str) or not name.endswith(SEPARATOR_SUFFIX)
                        or os.path.basename(name) != name or name in in_modlist):
                    continue
                folder = os.path.normpath(os.path.join(mods_dir, name))
                if os.path.dirname(folder) != mods_dir or not os.path.isdir(folder):
                    continue
                if set(os.listdir(folder)) <= {"meta.ini"}:
                    shutil.rmtree(folder, ignore_errors=True)
                    removed += 1
            os.remove(self.created_seps_path)
        except Exception:
            pass
        return removed

    def _restore_backup(self):
        if not os.path.exists(self.backup_path):
            QMessageBox.warning(self, "Backup Not Found", "No previous backup found.")
            return

        try:
            tmp_path = self.modlist_path + ".ai_tmp"
            shutil.copyfile(self.backup_path, tmp_path)
            os.replace(tmp_path, self.modlist_path)

            self._load_current_modlist()
            removed = self._cleanup_created_separators()
            refreshed = self._refresh_mo2()

            msg = "Original modlist successfully restored from backup."
            if removed:
                msg += f"\nRemoved {removed} empty separator folder(s) created by the last Apply."
            if not refreshed:
                msg += "\nRestart Mod Organizer to load the restored order."
            QMessageBox.information(self, "Restored", msg)
        except Exception as e:
            QMessageBox.critical(self, "Restore Error", str(e))


class AILeftPanelSorter(mobase.IPluginTool):
    def __init__(self):
        super().__init__()
        self._organizer = None
        self._parent_widget = None

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        return True

    def setParentWidget(self, widget) -> None:
        self._parent_widget = widget

    def name(self) -> str:
        return "AI Left Panel Sorter"

    def author(self) -> str:
        return "HiTenzOFF"

    def description(self) -> str:
        return "Intelligent Left Panel Overwrite Sorter, Dynamic Separators & Custom Rules Engine"

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(1, 3, 1, mobase.ReleaseType.FINAL)

    def settings(self) -> List[mobase.PluginSetting]:
        return []

    def displayName(self) -> str:
        return "AI Left Panel Sorter"

    def tooltip(self) -> str:
        return "Automatically categorize and sort resource overwrites, lock sensitive mods, and enforce custom rules"

    def icon(self) -> QIcon:
        icon_path = os.path.join(os.path.dirname(__file__), "ai_sorter_icon.png")
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        return QIcon()

    def display(self) -> None:
        try:
            dialog = SorterDialog(self._organizer, self._parent_widget)
        except TypeError:
            dialog = SorterDialog(self._organizer)
        if hasattr(dialog, "exec"):
            dialog.exec()
        else:
            dialog.exec_()


def createPlugin() -> mobase.IPlugin:
    return AILeftPanelSorter()
