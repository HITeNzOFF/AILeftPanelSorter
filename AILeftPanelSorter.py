from __future__ import annotations
import os
import re
import json
import time
import bisect
import shutil
import datetime
import urllib.request
import urllib.error
from typing import List, Dict, Set, Union

import mobase

try:
    from PyQt6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox, QPlainTextEdit,
        QAbstractItemView, QSpinBox, QCheckBox, QMenu, QWidget,
        QApplication, QInputDialog
    )
    from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSettings, QPoint
    from PyQt6.QtGui import QIcon, QColor, QKeySequence, QShortcut
    IS_QT6 = True
    CHECKED = Qt.CheckState.Checked
    UNCHECKED = Qt.CheckState.Unchecked
    FLAG_USER_CHECKABLE = Qt.ItemFlag.ItemIsUserCheckable
    FLAG_ENABLED = Qt.ItemFlag.ItemIsEnabled
    FLAG_SELECTABLE = Qt.ItemFlag.ItemIsSelectable
    ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter
    SELECT_ROWS = QAbstractItemView.SelectionBehavior.SelectRows
    NO_EDIT_TRIGGERS = QAbstractItemView.EditTrigger.NoEditTriggers
    CUSTOM_CONTEXT_MENU = Qt.ContextMenuPolicy.CustomContextMenu
    ECHO_PASSWORD = QLineEdit.EchoMode.Password
    ECHO_NORMAL = QLineEdit.EchoMode.Normal
    RESIZE_FIXED = QHeaderView.ResizeMode.Fixed
    RESIZE_STRETCH = QHeaderView.ResizeMode.Stretch
except ImportError:
    from PyQt5.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox, QPlainTextEdit,
        QAbstractItemView, QSpinBox, QCheckBox, QMenu, QWidget,
        QApplication, QInputDialog, QShortcut
    )
    from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSettings, QPoint
    from PyQt5.QtGui import QIcon, QColor, QKeySequence
    IS_QT6 = False
    CHECKED = Qt.Checked
    UNCHECKED = Qt.Unchecked
    FLAG_USER_CHECKABLE = Qt.ItemIsUserCheckable
    FLAG_ENABLED = Qt.ItemIsEnabled
    FLAG_SELECTABLE = Qt.ItemIsSelectable
    ALIGN_CENTER = Qt.AlignCenter
    SELECT_ROWS = QAbstractItemView.SelectRows
    NO_EDIT_TRIGGERS = QAbstractItemView.NoEditTriggers
    CUSTOM_CONTEXT_MENU = Qt.CustomContextMenu
    ECHO_PASSWORD = QLineEdit.Password
    ECHO_NORMAL = QLineEdit.Normal
    RESIZE_FIXED = QHeaderView.Fixed
    RESIZE_STRETCH = QHeaderView.Stretch

FLAG_PLAIN = FLAG_ENABLED | FLAG_SELECTABLE

SEPARATOR_SUFFIX = "_separator"
ICON_LOCK = "\U0001f512"
ICON_UNLOCK = "\U0001f513"


PRESETS = {
    "Google Gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "model": "gemini-2.5-flash"
    },
    "OpenRouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "meta-llama/llama-3.3-70b-instruct:free"
    },
    "DeepSeek": {
        "url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat"
    },
    "OpenAI": {
        "url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini"
    },
    "Ollama": {
        "url": "http://localhost:11434/v1/chat/completions",
        "model": "llama3.1:8b"
    },
    "Custom": {
        "url": "",
        "model": ""
    }
}

SYSTEM_PROMPT = """You are an expert game modding assistant for Bethesda games (Skyrim, Fallout, Starfield).
Your task is to organize and sort the provided list of mods for the Mod Organizer 2 Left Panel (resource overwrite order).

CRITICAL OVERRIDE RULES:
- User Custom Rules and Locked Mods have ABSOLUTE PRIORITY over the general overwrite hierarchy. If the user specifies that a mod must stay in a certain position or follow another mod, you MUST obey that rule regardless of category.

REQUIREMENTS FOR SEPARATORS:
- Group mods into clear logical sections using separators.
- A separator MUST strictly end with the suffix "_separator" (e.g., "[01] Core & Frameworks_separator", "[02] User Interface_separator", "[03] Audio & Sounds_separator", "[04] Environment & Textures_separator", "[05] Body & Skeletons_separator", "[06] Weapons & Armor_separator", "[07] Animations & Combat_separator", "[08] NPC & Overhauls_separator", "[09] Weather & Lighting_separator", "[10] Patches & Output_separator").
- Existing separators in the input may be kept, renamed or replaced unless instructed otherwise. Never leave a separator empty: every separator must be followed by at least one mod.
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
Return ONLY a valid JSON array containing the exact sorted order (including all mods and newly created/retained separators) from LOWEST to HIGHEST priority.
Copy every existing mod name (or numeric ID if indexed mode is requested) EXACTLY as given. Never rename mods.
Do not omit any existing mods. Do not output markdown commentary or explanations outside the JSON array.
"""

LOCKED_HEADER = "CRITICAL LOCKED MODS (DO NOT CHANGE THEIR RELATIVE POSITIONS OR DEMOTE THEM):\n"
KEEP_SEPS_RULE = "STRICT SEPARATOR RULE: Do NOT invent new separators. Keep ONLY the existing '_separator' items from the input and sort mods into them."
RULES_HEADER = "USER CUSTOM RULES & INVARIANTS (STRICT PRIORITY OVER STANDARD HIERARCHY):\n"
SORT_HEADER = "Sort and categorize the following mods from lowest overwrite priority to highest overwrite priority:\n"
COMPACT_SORT_HEADER = (
    "COMPACT ID MODE: Each input item is given as \"ID: ModName\".\n"
    "Return a JSON array containing ONLY the integer IDs of the mods and string names of separators "
    "(ending with \"_separator\"), ordered from LOWEST to HIGHEST priority.\n"
    "Example output: [\"[01] Core_separator\", 0, 3, \"[02] UI_separator\", 1, 2]\n"
    "Input items:\n"
)

CHARS_PER_TOKEN = 4
OPTIONAL_PAYLOAD_PARAMS = ("reasoning_effort", "temperature")
RETRYABLE_HTTP_CODES = (429, 500, 502, 503, 504)
MAX_RETRIES = 2

DEFAULT_REQUEST_TIMEOUT = 300
MIN_REQUEST_TIMEOUT = 10
MAX_REQUEST_TIMEOUT = 3600

_INVALID_FS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_ACTIVE_WORKERS: List["AISortWorker"] = []


MINIMAL_STYLESHEET = """
QDialog {
    background-color: #141417;
    color: #e4e4e7;
    font-size: 12px;
}
QLabel {
    color: #e4e4e7;
    background: transparent;
}
QCheckBox {
    color: #e4e4e7;
    spacing: 6px;
}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background-color: #1f1f24;
    color: #f4f4f5;
    border: 1px solid #32323a;
    border-radius: 4px;
    padding: 4px 8px;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #3b82f6;
    background-color: #242429;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #1f1f24;
    color: #f4f4f5;
    border: 1px solid #32323a;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
    outline: 0;
}
QPushButton {
    background-color: #242429;
    color: #e4e4e7;
    border: 1px solid #34343d;
    border-radius: 4px;
    padding: 4px 10px;
}
QPushButton:hover {
    background-color: #2e2e36;
    border-color: #4a4a57;
}
QPushButton:pressed {
    background-color: #1c1c21;
}
QPushButton:disabled {
    background-color: #1a1a1f;
    color: #52525b;
    border-color: #27272e;
}
QPushButton:checked {
    background-color: #1e3a8a;
    color: #ffffff;
    border-color: #3b82f6;
}
QPushButton#btnPrimary {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: 600;
    border: 1px solid #1d4ed8;
}
QPushButton#btnPrimary:hover {
    background-color: #1d4ed8;
}
QPushButton#btnPrimary:disabled {
    background-color: #1f2430;
    color: #52525b;
    border-color: #27272e;
}
QPushButton#btnDanger {
    background-color: #dc2626;
    color: #ffffff;
    font-weight: 600;
    border: 1px solid #b91c1c;
}
QPushButton#btnDanger:hover {
    background-color: #b91c1c;
}
QPushButton#btnSuccess {
    background-color: #16a34a;
    color: #ffffff;
    font-weight: 600;
    border: 1px solid #15803d;
}
QPushButton#btnSuccess:hover {
    background-color: #15803d;
}
QPushButton#btnSuccess:disabled {
    background-color: #1a241e;
    color: #52525b;
    border-color: #27272e;
}
QTableWidget {
    background-color: #18181c;
    alternate-background-color: #1c1c21;
    color: #e4e4e7;
    border: 1px solid #2d2d35;
    border-radius: 4px;
    outline: 0;
    selection-background-color: #27374d;
    selection-color: #ffffff;
}
QTableWidget::item {
    padding: 2px 6px;
    color: #e4e4e7;
}
QTableWidget::item:selected {
    background-color: rgba(59, 130, 246, 75);
    color: #ffffff;
}
QHeaderView::section {
    background-color: #202026;
    color: #a1a1aa;
    border: none;
    border-bottom: 1px solid #2d2d35;
    border-right: 1px solid #27272e;
    padding: 5px 6px;
    font-weight: 600;
}
QMenu {
    background-color: #1f1f24;
    color: #e4e4e7;
    border: 1px solid #32323a;
    padding: 4px;
}
QMenu::item {
    padding: 5px 20px;
    border-radius: 3px;
}
QMenu::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: #32323a;
    margin: 4px 0;
}
QProgressBar {
    border: none;
    background-color: #242429;
    border-radius: 2px;
}
QProgressBar::chunk {
    background-color: #3b82f6;
    border-radius: 2px;
}
"""


def sanitize_separator(name: str) -> str:
    base = name[:-len(SEPARATOR_SUFFIX)] if name.endswith(SEPARATOR_SUFFIX) else name
    base = _INVALID_FS_CHARS.sub("-", base).strip().rstrip(". ")
    base = base[:100].strip()
    if not base:
        base = "Section"
    return base + SEPARATOR_SUFFIX


def build_user_prompt(
    mod_names: List[str],
    locked_mods: List[str],
    custom_rules: str,
    mods_json: str = None,
    compact_mode: bool = False,
    keep_separators: bool = False
) -> str:
    parts = []
    if locked_mods:
        parts.append(LOCKED_HEADER + "\n".join(f"- {m}" for m in locked_mods))

    rules_block = []
    if keep_separators:
        rules_block.append(KEEP_SEPS_RULE)
    custom_rules = (custom_rules or "").strip()
    if custom_rules:
        rules_block.append(custom_rules)
    if rules_block:
        parts.append(RULES_HEADER + "\n".join(rules_block))

    if mods_json is None:
        if compact_mode:
            indexed = [f"{i}: {name}" for i, name in enumerate(mod_names)]
            mods_json = json.dumps(indexed, ensure_ascii=False)
        else:
            mods_json = json.dumps(mod_names, ensure_ascii=False)

    header = COMPACT_SORT_HEADER if compact_mode else SORT_HEADER
    parts.append(header + mods_json)
    return "\n\n".join(parts)


def compute_moved(current: List[str], proposed: List[str]) -> Set[str]:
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
    def __init__(self, code: int, body: str, retry_after=None):
        super().__init__(f"HTTP {code}: {body[:1500]}")
        self.code = code
        self.body = body
        self.retry_after = retry_after


class AISortWorker(QThread):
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
        timeout: int = DEFAULT_REQUEST_TIMEOUT,
        compact_mode: bool = False,
        keep_separators: bool = False
    ):
        super().__init__()
        self.api_url = api_url.strip()
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.mod_names = mod_names
        self.locked_mods = locked_mods or []
        self.custom_rules = custom_rules.strip()
        self.timeout = int(timeout)
        self.compact_mode = bool(compact_mode)
        self.keep_separators = bool(keep_separators)
        self._aborted = False

    def abort(self):
        self._aborted = True

    def _send_request(self, payload: dict) -> str:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "MO2-AI-Sorter/1.4.0"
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
        payload = dict(payload)
        retries = 0
        while not self._aborted:
            try:
                return self._send_request(payload)
            except ApiHttpError as err:
                if self._aborted:
                    raise RuntimeError("Cancelled.")
                if err.code in (400, 422):
                    body = err.body.lower()
                    present = [p for p in OPTIONAL_PAYLOAD_PARAMS if p in payload]
                    mentioned = [p for p in present if p in body]
                    candidates = mentioned or present
                    if not candidates:
                        raise
                    dropped = candidates[0]
                    payload.pop(dropped)
                    self.progress_update.emit(f"Retrying without '{dropped}'...")
                    continue
                if err.code in RETRYABLE_HTTP_CODES and retries < MAX_RETRIES:
                    retries += 1
                    delay = err.retry_after if err.retry_after is not None else 5 * retries
                    delay = min(max(delay, 1), 30)
                    self.progress_update.emit(f"HTTP {err.code}, retry {retries}/{MAX_RETRIES} in {int(delay)}s...")
                    for _ in range(int(delay * 2)):
                        if self._aborted:
                            raise RuntimeError("Cancelled.")
                        time.sleep(0.5)
                    continue
                raise
        raise RuntimeError("Cancelled.")

    @staticmethod
    def _extract_json_array(text: str) -> list:
        text = text.strip()
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()

        parsed = None
        try:
            parsed = json.loads(text)
        except ValueError:
            decoder = json.JSONDecoder()
            for match in re.finditer(r"\[", text):
                try:
                    obj, _ = decoder.raw_decode(text[match.start():])
                except ValueError:
                    continue
                if isinstance(obj, list) and obj and all(isinstance(x, (str, int)) for x in obj):
                    parsed = obj
                    break

        if isinstance(parsed, dict):
            for value in parsed.values():
                if isinstance(value, list):
                    parsed = value
                    break

        if not isinstance(parsed, list):
            raise ValueError("Invalid or truncated JSON array in response.")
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
            raise ValueError("Empty response from model.")

        for think_tag in ("</think>", "</thought>"):
            if think_tag in ai_text:
                ai_text = ai_text.split(think_tag)[-1].strip()

        return self._extract_json_array(ai_text)

    def _normalize_result(self, sorted_list: List[Union[str, int]]) -> List[str]:
        original_set = set(self.mod_names)
        num_mods = len(self.mod_names)
        result: List[str] = []
        seen: Set[str] = set()

        for item in sorted_list:
            clean_item = None
            if isinstance(item, int):
                if 0 <= item < num_mods:
                    clean_item = self.mod_names[item]
            elif isinstance(item, str):
                s = item.strip()
                if not s:
                    continue
                if s in original_set:
                    clean_item = s
                elif s.isdigit() and 0 <= int(s) < num_mods:
                    clean_item = self.mod_names[int(s)]
                elif ":" in s:
                    prefix_id, _, rest = s.partition(":")
                    if prefix_id.strip().isdigit() and 0 <= int(prefix_id.strip()) < num_mods:
                        clean_item = self.mod_names[int(prefix_id.strip())]
                    elif rest.strip() in original_set:
                        clean_item = rest.strip()
                if clean_item is None and s.endswith(SEPARATOR_SUFFIX) and not self.keep_separators:
                    clean_item = sanitize_separator(s)

            if not clean_item or clean_item in seen:
                continue
            result.append(clean_item)
            seen.add(clean_item)

        for i, name in enumerate(self.mod_names):
            if name in seen:
                continue
            if name.endswith(SEPARATOR_SUFFIX) and not self.keep_separators:
                continue
            insert_at = 0
            for j in range(i - 1, -1, -1):
                prev = self.mod_names[j]
                if prev in seen:
                    insert_at = result.index(prev) + 1
                    break
            result.insert(insert_at, name)
            seen.add(name)

        return result

    def _prune_empty_separators(self, result: List[str]) -> List[str]:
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
        locked_set = set(locked)
        present = set(items)
        ordered = [m for m in locked if m in present]
        if not ordered:
            return items

        new_items = list(items)
        if len(ordered) >= 2:
            slots = [i for i, item in enumerate(new_items) if item in locked_set]
            for slot, mod_name in zip(slots, ordered):
                new_items[slot] = mod_name

        orig_non_sep = [m for m in self.mod_names if not m.endswith(SEPARATOR_SUFFIX)]
        trailing_locked = []
        for m in reversed(orig_non_sep):
            if m in locked_set:
                trailing_locked.append(m)
            else:
                break
        if trailing_locked:
            trailing_locked.reverse()
            trail_set = set(trailing_locked)
            new_items = [x for x in new_items if x not in trail_set] + trailing_locked

        leading_locked = []
        for m in orig_non_sep:
            if m in locked_set and m not in set(trailing_locked):
                leading_locked.append(m)
            else:
                break
        if leading_locked:
            lead_set = set(leading_locked)
            new_items = leading_locked + [x for x in new_items if x not in lead_set]

        return new_items

    def run(self):
        try:
            self.progress_update.emit("Sending request...")

            user_content = build_user_prompt(
                self.mod_names,
                self.locked_mods,
                self.custom_rules,
                compact_mode=self.compact_mode,
                keep_separators=self.keep_separators
            )

            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content}
                ],
                "temperature": 0.1,
                "reasoning_effort": "high"
            }

            raw_response = self._request_with_fallbacks(payload)
            if self._aborted:
                return

            sorted_list = self._parse_response(raw_response)
            result = self._normalize_result(sorted_list)
            if self.locked_mods:
                result = self._enforce_locked_order(result, self.locked_mods)
            result = self._prune_empty_separators(result)

            if not self._aborted:
                self.sorted_ready.emit(result)

        except ApiHttpError as e:
            if not self._aborted:
                self.failed.emit(str(e))
        except urllib.error.URLError as e:
            if not self._aborted:
                self.failed.emit(f"Connection error: {e.reason}")
        except Exception as e:
            if not self._aborted:
                self.failed.emit(str(e) or type(e).__name__)


class SorterDialog(QDialog):
    def __init__(self, organizer: mobase.IOrganizer, parent=None):
        super().__init__(parent)
        self._organizer = organizer
        self.setWindowTitle("AI Left Panel Sorter v1.4.0")
        self.resize(1120, 780)
        self.setStyleSheet(MINIMAL_STYLESHEET)

        self.settings = QSettings("MO2Community", "AILeftPanelSorter")

        self.profile_path = self._organizer.profilePath()
        self.modlist_path = os.path.join(self.profile_path, "modlist.txt")
        self.backup_path = os.path.join(self.profile_path, "modlist.txt.ai_backup")
        self.created_seps_path = os.path.join(self.profile_path, "modlist.txt.ai_separators.json")

        self.original_lines: List[str] = []
        self.raw_mods_order: List[str] = []
        self.mod_prefixes: Dict[str, str] = {}
        self.lead_foreign: List[str] = []
        self.trail_foreign: List[str] = []
        self.sortable_file_order: List[str] = []
        self.proposed_order: List[str] = []
        self.locked_mods_set: Set[str] = set()
        self.file_is_descending = True
        self.worker: AISortWorker = None
        self.request_timeout = DEFAULT_REQUEST_TIMEOUT
        self.compact_mode = False
        self.keep_separators = False
        self._is_populating = False
        self._api_keys: Dict[str, str] = {}
        self._active_preset = ""

        self._sortable_set: Set[str] = set()
        self._sortable_mod_count = 0
        self._sortable_sep_count = 0
        self._mods_json_cache = "[]"
        self._mods_compact_json_cache = "[]"
        self._last_moved_set: Set[str] = set()

        self._setup_ui()
        self._load_saved_settings()
        self._load_current_modlist()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        conn_bar = QHBoxLayout()
        conn_bar.setSpacing(6)

        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(135)
        for name in PRESETS.keys():
            self.preset_combo.addItem(name)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        conn_bar.addWidget(self.preset_combo)

        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("Model")
        self.model_input.setMinimumWidth(160)
        conn_bar.addWidget(self.model_input, 2)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Endpoint URL")
        conn_bar.addWidget(self.url_input, 3)

        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("API Key")
        self.key_input.setEchoMode(ECHO_PASSWORD)
        conn_bar.addWidget(self.key_input, 2)

        self.btn_toggle_key = QPushButton("Show")
        self.btn_toggle_key.setCheckable(True)
        self.btn_toggle_key.setFixedWidth(52)
        self.btn_toggle_key.toggled.connect(self._toggle_api_key_visibility)
        conn_bar.addWidget(self.btn_toggle_key)

        self.btn_advanced = QPushButton("Options")
        self.btn_advanced.clicked.connect(self._open_advanced_settings)
        conn_bar.addWidget(self.btn_advanced)

        layout.addLayout(conn_bar)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self.btn_lock_sel = QPushButton(f"{ICON_LOCK} Lock")
        self.btn_lock_sel.clicked.connect(self._lock_selected)
        toolbar.addWidget(self.btn_lock_sel)

        self.btn_unlock_sel = QPushButton(f"{ICON_UNLOCK} Unlock")
        self.btn_unlock_sel.clicked.connect(self._unlock_selected)
        toolbar.addWidget(self.btn_unlock_sel)

        self.btn_unlock_all = QPushButton("Clear Locks")
        self.btn_unlock_all.clicked.connect(self._unlock_all)
        toolbar.addWidget(self.btn_unlock_all)

        self.btn_toggle_rules = QPushButton("Rules")
        self.btn_toggle_rules.setCheckable(True)
        self.btn_toggle_rules.toggled.connect(self._toggle_rules_panel)
        toolbar.addWidget(self.btn_toggle_rules)

        self.btn_move_up = QPushButton("\u2191")
        self.btn_move_up.setFixedWidth(30)
        self.btn_move_up.setEnabled(False)
        self.btn_move_up.clicked.connect(lambda: self._nudge_proposed(-1))
        toolbar.addWidget(self.btn_move_up)

        self.btn_move_down = QPushButton("\u2193")
        self.btn_move_down.setFixedWidth(30)
        self.btn_move_down.setEnabled(False)
        self.btn_move_down.clicked.connect(lambda: self._nudge_proposed(1))
        toolbar.addWidget(self.btn_move_down)

        toolbar.addStretch()

        self.filter_combo = QComboBox()
        self.filter_combo.addItems([
            "All",
            "Moved",
            "Locked",
            "Separators",
            "Active Only",
            "Disabled Only"
        ])
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        toolbar.addWidget(self.filter_combo)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(240)
        self.search_input.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search_input)

        layout.addLayout(toolbar)

        self.rules_input = QPlainTextEdit()
        self.rules_input.setPlaceholderText("Custom rules...")
        self.rules_input.setFixedHeight(72)
        self.rules_input.setVisible(False)
        self.rules_input.textChanged.connect(self._update_stats)
        layout.addWidget(self.rules_input)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([
            "Lock",
            "Current Order",
            "\u0394",
            "Proposed Order"
        ])
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(25)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, RESIZE_FIXED)
        header.setSectionResizeMode(1, RESIZE_STRETCH)
        header.setSectionResizeMode(2, RESIZE_FIXED)
        header.setSectionResizeMode(3, RESIZE_STRETCH)
        self.table.setColumnWidth(0, 68)
        self.table.setColumnWidth(2, 64)
        self.table.setSelectionBehavior(SELECT_ROWS)
        self.table.setEditTriggers(NO_EDIT_TRIGGERS)
        self.table.setContextMenuPolicy(CUSTOM_CONTEXT_MENU)
        self.table.customContextMenuRequested.connect(self._show_table_context_menu)
        self.table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.table, 1)

        QShortcut(QKeySequence("Alt+Up"), self, activated=lambda: self._nudge_proposed(-1))
        QShortcut(QKeySequence("Alt+Down"), self, activated=lambda: self._nudge_proposed(1))

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(8)

        self.status_label = QLabel("Ready")
        bottom_bar.addWidget(self.status_label, 1)

        self.stats_label = QLabel("")
        self.stats_label.setStyleSheet("color: #a1a1aa; font-weight: 600;")
        bottom_bar.addWidget(self.stats_label)

        self.btn_restore = QPushButton("Restore")
        self.btn_restore.setMinimumHeight(32)
        self.btn_restore.clicked.connect(self._restore_backup)
        bottom_bar.addWidget(self.btn_restore)

        self.btn_analyze = QPushButton("Analyze")
        self.btn_analyze.setObjectName("btnPrimary")
        self.btn_analyze.setMinimumHeight(32)
        self.btn_analyze.setMinimumWidth(120)
        self.btn_analyze.clicked.connect(self._on_analyze_or_cancel_clicked)
        bottom_bar.addWidget(self.btn_analyze)

        self.btn_apply = QPushButton("Apply")
        self.btn_apply.setObjectName("btnSuccess")
        self.btn_apply.setMinimumHeight(32)
        self.btn_apply.setMinimumWidth(120)
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._apply_sorting)
        bottom_bar.addWidget(self.btn_apply)

        layout.addLayout(bottom_bar)

    def _toggle_api_key_visibility(self, checked: bool):
        self.key_input.setEchoMode(ECHO_NORMAL if checked else ECHO_PASSWORD)
        self.btn_toggle_key.setText("Hide" if checked else "Show")

    def _toggle_rules_panel(self, checked: bool):
        self.rules_input.setVisible(checked)

    def _show_table_context_menu(self, pos: QPoint):
        item = self.table.itemAt(pos)
        if not item:
            return
        row = item.row()
        curr_item = self.table.item(row, 1)
        prop_item = self.table.item(row, 3)
        curr_name = curr_item.text().strip() if curr_item else ""
        prop_name = prop_item.text().strip() if prop_item else ""
        mod_name = curr_name or prop_name

        menu = QMenu(self)
        act_lock = menu.addAction(f"{ICON_LOCK} Lock")
        act_unlock = menu.addAction(f"{ICON_UNLOCK} Unlock")

        act_up = None
        act_down = None
        act_ins_sep = None
        act_ren_sep = None
        act_del_sep = None

        if self.proposed_order:
            menu.addSeparator()
            act_up = menu.addAction("Move Up in Proposed (Alt+Up)")
            act_down = menu.addAction("Move Down in Proposed (Alt+Down)")
            act_ins_sep = menu.addAction("Insert Separator Above...")
            if prop_name.endswith(SEPARATOR_SUFFIX):
                act_ren_sep = menu.addAction("Rename Separator...")
                act_del_sep = menu.addAction("Delete Separator")

        act_rule_bottom = None
        act_rule_top = None
        act_copy = None

        if mod_name and not mod_name.endswith(SEPARATOR_SUFFIX):
            menu.addSeparator()
            act_rule_bottom = menu.addAction(f"Rule: Keep '{mod_name}' at Bottom")
            act_rule_top = menu.addAction(f"Rule: Keep '{mod_name}' at Top")
            act_copy = menu.addAction("Copy Name")

        global_pos = self.table.viewport().mapToGlobal(pos)
        chosen = menu.exec(global_pos) if hasattr(menu, "exec") else menu.exec_(global_pos)
        if not chosen:
            return

        if chosen == act_lock:
            self._lock_selected()
        elif chosen == act_unlock:
            self._unlock_selected()
        elif chosen == act_up:
            self._nudge_proposed(-1)
        elif chosen == act_down:
            self._nudge_proposed(1)
        elif chosen == act_ins_sep:
            self._insert_separator_at(row)
        elif chosen == act_ren_sep:
            self._rename_separator_at(row)
        elif chosen == act_del_sep:
            self._delete_separator_at(row)
        elif chosen == act_rule_bottom:
            self._append_custom_rule(f"- Keep '{mod_name}' at the very bottom (highest overwrite priority).")
        elif chosen == act_rule_top:
            self._append_custom_rule(f"- Keep '{mod_name}' at the very top (lowest overwrite priority).")
        elif chosen == act_copy:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(mod_name)

    def _append_custom_rule(self, rule_line: str):
        existing = self.rules_input.toPlainText().strip()
        if rule_line not in existing:
            updated = (existing + "\n" + rule_line).strip() if existing else rule_line
            self.rules_input.setPlainText(updated)
        if not self.btn_toggle_rules.isChecked():
            self.btn_toggle_rules.setChecked(True)

    def _nudge_proposed(self, direction: int):
        if not self.proposed_order:
            return
        rows = self._selected_visible_rows()
        if not rows:
            return
        row = rows[0]
        panel_prop = self._to_panel(self.proposed_order)
        target = row + direction
        if row < 0 or row >= len(panel_prop) or target < 0 or target >= len(panel_prop):
            return
        panel_prop[row], panel_prop[target] = panel_prop[target], panel_prop[row]
        self.proposed_order = self._from_panel(panel_prop)
        self._populate_table(self._to_panel(self.raw_mods_order), panel_prop)
        self.table.selectRow(target)

    def _insert_separator_at(self, row: int):
        if not self.proposed_order:
            return
        text, ok = QInputDialog.getText(self, "New Separator", "Separator name:")
        if not ok or not text.strip():
            return
        sep_name = sanitize_separator(text.strip())
        panel_prop = self._to_panel(self.proposed_order)
        if sep_name in panel_prop:
            return
        idx = max(0, min(row, len(panel_prop)))
        panel_prop.insert(idx, sep_name)
        self.proposed_order = self._from_panel(panel_prop)
        self._populate_table(self._to_panel(self.raw_mods_order), panel_prop)

    def _rename_separator_at(self, row: int):
        panel_prop = self._to_panel(self.proposed_order)
        if row < 0 or row >= len(panel_prop):
            return
        old_name = panel_prop[row]
        if not old_name.endswith(SEPARATOR_SUFFIX):
            return
        base_old = old_name[:-len(SEPARATOR_SUFFIX)]
        text, ok = QInputDialog.getText(self, "Rename Separator", "New name:", text=base_old)
        if not ok or not text.strip():
            return
        new_name = sanitize_separator(text.strip())
        if new_name in panel_prop and new_name != old_name:
            return
        panel_prop[row] = new_name
        self.proposed_order = self._from_panel(panel_prop)
        self._populate_table(self._to_panel(self.raw_mods_order), panel_prop)

    def _delete_separator_at(self, row: int):
        panel_prop = self._to_panel(self.proposed_order)
        if row < 0 or row >= len(panel_prop):
            return
        if not panel_prop[row].endswith(SEPARATOR_SUFFIX):
            return
        panel_prop.pop(row)
        self.proposed_order = self._from_panel(panel_prop)
        self._populate_table(self._to_panel(self.raw_mods_order), panel_prop)

    def _on_preset_changed(self):
        new_preset = self.preset_combo.currentText()
        if self._active_preset:
            self._api_keys[self._active_preset] = self.key_input.text().strip()
        self._active_preset = new_preset

        data = PRESETS.get(new_preset, {})
        if new_preset != "Custom":
            self.url_input.setText(data.get("url", ""))
            self.model_input.setText(data.get("model", ""))
        self.key_input.setText(self._api_keys.get(new_preset, ""))

    def _locked_settings_key(self) -> str:
        profile_name = os.path.basename(os.path.normpath(self.profile_path)) or "default"
        return "locked_mods_json/" + profile_name

    @staticmethod
    def _to_str_list(raw) -> List[str]:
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
        saved_preset = str(self.settings.value("preset", "Google Gemini"))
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
        legacy_key = self.settings.value("key", "")
        if legacy_key and preset_name not in self._api_keys:
            self._api_keys[preset_name] = str(legacy_key)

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
            if str(saved_rules).strip():
                self.btn_toggle_rules.setChecked(True)

        try:
            saved_timeout = int(self.settings.value("request_timeout", DEFAULT_REQUEST_TIMEOUT))
        except (TypeError, ValueError):
            saved_timeout = DEFAULT_REQUEST_TIMEOUT
        self.request_timeout = max(MIN_REQUEST_TIMEOUT, min(MAX_REQUEST_TIMEOUT, saved_timeout))

        raw_compact = self.settings.value("compact_mode", "false")
        self.compact_mode = str(raw_compact).lower() in ("true", "1", "yes")

        raw_keep_seps = self.settings.value("keep_separators", "false")
        self.keep_separators = str(raw_keep_seps).lower() in ("true", "1", "yes")

        saved_locked = self.settings.value(self._locked_settings_key(), None)
        if saved_locked is None:
            saved_locked = self.settings.value("locked_mods", [])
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
        self.settings.setValue("compact_mode", "true" if self.compact_mode else "false")
        self.settings.setValue("keep_separators", "true" if self.keep_separators else "false")
        self.settings.setValue(
            self._locked_settings_key(),
            json.dumps(sorted(self.locked_mods_set), ensure_ascii=False)
        )

    def done(self, result):
        if self.worker is not None and self.worker.isRunning():
            self.worker.abort()
            try:
                self.worker.progress_update.disconnect()
                self.worker.sorted_ready.disconnect()
                self.worker.failed.disconnect()
            except Exception:
                pass
        try:
            self._save_settings()
        except Exception:
            pass
        super().done(result)

    def _to_panel(self, file_order: List[str]) -> List[str]:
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
        self.btn_move_up.setEnabled(False)
        self.btn_move_down.setEnabled(False)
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

        for m in self.sortable_file_order:
            if self.mod_prefixes.get(m) == "*":
                self.locked_mods_set.add(m)

        self._rebuild_stats_cache()
        self._populate_table(self._to_panel(self.raw_mods_order), [])
        self._update_stats()

    def _populate_table(self, current: List[str], proposed: List[str]):
        self._is_populating = True
        try:
            moved = compute_moved(current, proposed) if proposed else set()
            self._last_moved_set = moved
            current_set = set(current)

            curr_mod_rank: Dict[str, int] = {}
            for name in current:
                if not name.endswith(SEPARATOR_SUFFIX):
                    curr_mod_rank[name] = len(curr_mod_rank)

            prop_mod_rank: Dict[str, int] = {}
            for name in proposed:
                if not name.endswith(SEPARATOR_SUFFIX):
                    prop_mod_rank[name] = len(prop_mod_rank)

            max_rows = max(len(current), len(proposed))
            self.table.setRowCount(max_rows)

            color_separator = QColor(30, 58, 138, 110)
            color_new_separator = QColor(8, 145, 178, 130)
            color_modified = QColor(180, 83, 9, 110)
            color_locked = QColor(21, 128, 61, 110)
            color_text_bright = QColor(244, 244, 245)

            for i in range(max_rows):
                curr_text = current[i] if i < len(current) else ""
                prop_text = proposed[i] if i < len(proposed) else ""

                lock_item = QTableWidgetItem()
                if curr_text and not curr_text.endswith(SEPARATOR_SUFFIX):
                    lock_item.setFlags(FLAG_ENABLED | FLAG_USER_CHECKABLE | FLAG_SELECTABLE)
                    is_locked = curr_text in self.locked_mods_set
                    lock_item.setCheckState(CHECKED if is_locked else UNCHECKED)
                else:
                    lock_item.setFlags(FLAG_ENABLED)
                lock_item.setTextAlignment(ALIGN_CENTER)
                self.table.setItem(i, 0, lock_item)

                item_curr = QTableWidgetItem(curr_text)
                item_curr.setFlags(FLAG_PLAIN)
                item_curr.setForeground(color_text_bright)
                if curr_text.endswith(SEPARATOR_SUFFIX):
                    item_curr.setBackground(color_separator)
                elif curr_text in self.locked_mods_set:
                    item_curr.setBackground(color_locked)
                self.table.setItem(i, 1, item_curr)

                delta_item = QTableWidgetItem("")
                delta_item.setFlags(FLAG_PLAIN)
                delta_item.setTextAlignment(ALIGN_CENTER)
                if prop_text:
                    if prop_text.endswith(SEPARATOR_SUFFIX):
                        if prop_text not in current_set:
                            delta_item.setText("NEW")
                            delta_item.setForeground(QColor(56, 189, 248))
                        else:
                            delta_item.setText("SEP")
                            delta_item.setForeground(QColor(148, 163, 184))
                    elif prop_text in self.locked_mods_set:
                        delta_item.setText(ICON_LOCK)
                        delta_item.setForeground(QColor(74, 222, 128))
                    elif prop_text in moved:
                        old_r = curr_mod_rank.get(prop_text, 0)
                        new_r = prop_mod_rank.get(prop_text, 0)
                        diff = new_r - old_r
                        if diff > 0:
                            delta_item.setText(f"\u2193+{diff}")
                        elif diff < 0:
                            delta_item.setText(f"\u2191{diff}")
                        else:
                            delta_item.setText("\u2194")
                        delta_item.setForeground(QColor(251, 191, 36))
                    else:
                        delta_item.setText("\u00b7")
                        delta_item.setForeground(QColor(161, 161, 170))
                self.table.setItem(i, 2, delta_item)

                item_prop = QTableWidgetItem(prop_text)
                item_prop.setFlags(FLAG_PLAIN)
                item_prop.setForeground(color_text_bright)
                if prop_text.endswith(SEPARATOR_SUFFIX):
                    item_prop.setBackground(
                        color_new_separator if prop_text not in current_set else color_separator
                    )
                elif prop_text in self.locked_mods_set:
                    item_prop.setBackground(color_locked)
                elif prop_text in moved:
                    item_prop.setBackground(color_modified)
                self.table.setItem(i, 3, item_prop)
        finally:
            self._is_populating = False

        self._apply_filter()

    def _apply_filter(self, *_args):
        query = self.search_input.text().strip().casefold()
        mode = self.filter_combo.currentIndex()

        self.table.setUpdatesEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                curr_item = self.table.item(row, 1)
                prop_item = self.table.item(row, 3)
                curr_raw = curr_item.text() if curr_item else ""
                prop_raw = prop_item.text() if prop_item else ""

                if query:
                    matches_text = (query in curr_raw.casefold()) or (query in prop_raw.casefold())
                else:
                    matches_text = True

                matches_mode = True
                if mode == 1:
                    matches_mode = (prop_raw in self._last_moved_set) or (curr_raw in self._last_moved_set)
                elif mode == 2:
                    matches_mode = (curr_raw in self.locked_mods_set) or (prop_raw in self.locked_mods_set)
                elif mode == 3:
                    matches_mode = curr_raw.endswith(SEPARATOR_SUFFIX) or prop_raw.endswith(SEPARATOR_SUFFIX)
                elif mode == 4:
                    p1 = self.mod_prefixes.get(curr_raw, "")
                    p2 = self.mod_prefixes.get(prop_raw, "")
                    matches_mode = (p1 in ("+", "*")) or (p2 in ("+", "*"))
                elif mode == 5:
                    p1 = self.mod_prefixes.get(curr_raw, "")
                    p2 = self.mod_prefixes.get(prop_raw, "")
                    matches_mode = (p1 == "-" and not curr_raw.endswith(SEPARATOR_SUFFIX)) or (
                        p2 == "-" and not prop_raw.endswith(SEPARATOR_SUFFIX)
                    )

                self.table.setRowHidden(row, not (matches_text and matches_mode))
        finally:
            self.table.setUpdatesEnabled(True)

    def _selected_visible_rows(self) -> List[int]:
        rows = sorted(set(index.row() for index in self.table.selectedIndexes()))
        return [row for row in rows if not self.table.isRowHidden(row)]

    def _rebuild_stats_cache(self):
        entries = self.sortable_file_order
        panel_entries = self._to_panel(entries)
        self._sortable_set = set(entries)
        self._sortable_sep_count = sum(1 for n in entries if n.endswith(SEPARATOR_SUFFIX))
        self._sortable_mod_count = len(entries) - self._sortable_sep_count
        self._mods_json_cache = json.dumps(panel_entries, ensure_ascii=False)
        indexed = [f"{i}: {name}" for i, name in enumerate(panel_entries)]
        self._mods_compact_json_cache = json.dumps(indexed, ensure_ascii=False)

    def _update_stats(self, *_args):
        locked_sent = [m for m in self.locked_mods_set if m in self._sortable_set]

        tokens = 0
        if self._sortable_set:
            cached_json = self._mods_compact_json_cache if self.compact_mode else self._mods_json_cache
            user_content = build_user_prompt(
                self.sortable_file_order,
                locked_sent,
                self.rules_input.toPlainText(),
                mods_json=cached_json,
                compact_mode=self.compact_mode,
                keep_separators=self.keep_separators
            )
            chars = len(SYSTEM_PROMPT) + len(user_content)
            tokens = (chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN
            if tokens >= 100:
                tokens = int(round(tokens, -1))

        flags = []
        if self.compact_mode:
            flags.append("ID")
        if self.keep_separators:
            flags.append("KeepSep")
        flag_str = f"  [{', '.join(flags)}]" if flags else ""

        self.stats_label.setText(
            f"{self._sortable_mod_count:,} mods  \u00b7  "
            f"{len(locked_sent):,} locked  \u00b7  "
            f"~{tokens:,} tok{flag_str}"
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

        self._is_populating = True
        try:
            if item.checkState() == CHECKED:
                self.locked_mods_set.add(mod_name)
                curr_item.setBackground(QColor(21, 128, 61, 110))
            else:
                self.locked_mods_set.discard(mod_name)
                curr_item.setBackground(QColor(24, 24, 28))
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
                if curr_item and not curr_item.text().endswith(SEPARATOR_SUFFIX):
                    curr_item.setBackground(QColor(24, 24, 28))
        finally:
            self._is_populating = False
        self._update_stats()
        self._save_settings()

    def _set_running_ui(self, running: bool):
        if running:
            self.btn_analyze.setText("Cancel")
            self.btn_analyze.setObjectName("btnDanger")
            self.btn_apply.setEnabled(False)
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, 0)
        else:
            self.btn_analyze.setText("Analyze")
            self.btn_analyze.setObjectName("btnPrimary")
            self.progress_bar.setVisible(False)
        self.btn_analyze.style().unpolish(self.btn_analyze)
        self.btn_analyze.style().polish(self.btn_analyze)

    def _on_analyze_or_cancel_clicked(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.abort()
            try:
                self.worker.progress_update.disconnect()
                self.worker.sorted_ready.disconnect()
                self.worker.failed.disconnect()
            except Exception:
                pass
            self._set_running_ui(False)
            self.status_label.setText("Cancelled")
            return
        self._start_ai_sorting()

    def _start_ai_sorting(self):
        api_url = self.url_input.text().strip()
        api_key = self.key_input.text().strip()
        model = self.model_input.text().strip()

        if not api_url or not model:
            QMessageBox.warning(self, "Configuration", "Specify URL and Model.")
            return

        is_local = any(h in api_url for h in ("localhost", "127.0.0.1", "[::1]", "0.0.0.0"))
        if not api_key and not is_local:
            yes_btn = QMessageBox.StandardButton.Yes if IS_QT6 else QMessageBox.Yes
            no_btn = QMessageBox.StandardButton.No if IS_QT6 else QMessageBox.No
            reply = QMessageBox.question(
                self, "API Key",
                "API key is empty. Continue?",
                yes_btn | no_btn
            )
            if reply != yes_btn:
                return

        mods_to_send = self._to_panel(self.sortable_file_order)
        if not mods_to_send:
            return

        self._save_settings()

        locked_mods_in_order = [m for m in mods_to_send if m in self.locked_mods_set]
        custom_rules = self.rules_input.toPlainText().strip()

        self._set_running_ui(True)

        self.worker = AISortWorker(
            api_url=api_url,
            api_key=api_key,
            model=model,
            mod_names=mods_to_send,
            locked_mods=locked_mods_in_order,
            custom_rules=custom_rules,
            timeout=self.request_timeout,
            compact_mode=self.compact_mode,
            keep_separators=self.keep_separators
        )
        self.worker.progress_update.connect(self._on_progress)
        self.worker.sorted_ready.connect(self._on_ai_success)
        self.worker.failed.connect(self._on_ai_error)

        _ACTIVE_WORKERS[:] = [w for w in _ACTIVE_WORKERS if w.isRunning()]
        _ACTIVE_WORKERS.append(self.worker)
        self.worker.start()

    def _open_advanced_settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Options")
        dlg.setMinimumWidth(340)
        dlg.setStyleSheet(MINIMAL_STYLESHEET)
        lay = QVBoxLayout(dlg)

        row = QHBoxLayout()
        row.addWidget(QLabel("Timeout (s):"))
        spin = QSpinBox()
        spin.setRange(MIN_REQUEST_TIMEOUT, MAX_REQUEST_TIMEOUT)
        spin.setSingleStep(10)
        spin.setValue(self.request_timeout)
        row.addWidget(spin)
        lay.addLayout(row)

        compact_cb = QCheckBox("Compact ID Mode")
        compact_cb.setChecked(self.compact_mode)
        lay.addWidget(compact_cb)

        keep_seps_cb = QCheckBox("Keep Existing Separators Only")
        keep_seps_cb.setChecked(self.keep_separators)
        lay.addWidget(keep_seps_cb)

        btn_row = QHBoxLayout()
        btn_reset = QPushButton("Reset")
        btn_reset.clicked.connect(
            lambda _=False: (
                spin.setValue(DEFAULT_REQUEST_TIMEOUT),
                compact_cb.setChecked(False),
                keep_seps_cb.setChecked(False)
            )
        )
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        btn_ok = QPushButton("OK")
        btn_ok.setObjectName("btnPrimary")
        btn_ok.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_ok)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addWidget(btn_cancel)
        lay.addLayout(btn_row)

        accepted = dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()
        if accepted:
            self.request_timeout = int(spin.value())
            self.compact_mode = bool(compact_cb.isChecked())
            self.keep_separators = bool(keep_seps_cb.isChecked())
            self._update_stats()
            self._save_settings()

    def _on_progress(self, msg: str):
        self.status_label.setText(msg)

    def _on_ai_success(self, sorted_panel: List[str]):
        self._set_running_ui(False)

        sorted_file = self._from_panel(sorted_panel)
        self.proposed_order = self.lead_foreign + sorted_file + self.trail_foreign

        current_panel = self._to_panel(self.raw_mods_order)
        proposed_panel = self._to_panel(self.proposed_order)
        self._populate_table(current_panel, proposed_panel)

        cur_set, prop_set = set(current_panel), set(proposed_panel)
        moved = len(self._last_moved_set)
        new_seps = sum(1 for n in proposed_panel if n.endswith(SEPARATOR_SUFFIX) and n not in cur_set)
        removed_seps = sum(1 for n in current_panel if n.endswith(SEPARATOR_SUFFIX) and n not in prop_set)
        self.status_label.setText(
            f"Done: {moved} moved, +{new_seps} / -{removed_seps} separators"
        )
        self.btn_apply.setEnabled(True)
        self.btn_move_up.setEnabled(True)
        self.btn_move_down.setEnabled(True)

    def _on_ai_error(self, err_msg: str):
        self._set_running_ui(False)
        self.status_label.setText("Error")
        QMessageBox.critical(self, "Error", f"{err_msg}")

    def _refresh_mo2(self) -> bool:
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
            "Apply",
            "Apply proposed order to Mod Organizer 2?",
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

            self._refresh_mo2()
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Write Error", f"{e}")

    def _cleanup_created_separators(self) -> int:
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
        candidates = []
        if os.path.exists(self.backup_path):
            candidates.append(("Latest (.ai_backup)", self.backup_path))
        try:
            for fname in sorted(os.listdir(self.profile_path), reverse=True):
                if fname.startswith("modlist.txt.bak_"):
                    full = os.path.join(self.profile_path, fname)
                    candidates.append((fname, full))
        except Exception:
            pass

        if not candidates:
            QMessageBox.warning(self, "Restore", "No backup found.")
            return

        chosen_path = candidates[0][1]
        if len(candidates) > 1:
            labels = [c[0] for c in candidates]
            item, ok = QInputDialog.getItem(self, "Restore Backup", "Select backup:", labels, 0, False)
            if not ok:
                return
            for label, path in candidates:
                if label == item:
                    chosen_path = path
                    break

        try:
            tmp_path = self.modlist_path + ".ai_tmp"
            shutil.copyfile(chosen_path, tmp_path)
            os.replace(tmp_path, self.modlist_path)

            self._load_current_modlist()
            self._cleanup_created_separators()
            self._refresh_mo2()
            self.status_label.setText("Backup restored")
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
        return "AI Left Panel Sorter"

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(1, 4, 0, mobase.ReleaseType.FINAL)

    def isActive(self) -> bool:
        return True

    def requirements(self) -> list:
        return []

    def settings(self) -> List[mobase.PluginSetting]:
        return []

    def displayName(self) -> str:
        return "AI Left Panel Sorter"

    def tooltip(self) -> str:
        return ""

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


def createPlugins() -> list:
    return [AILeftPanelSorter()]
