# -*- coding: utf-8 -*-
"""
AI Left Panel Sorter for Mod Organizer 2
English Release Edition: Presets, Settings Persistence & Dynamic Separator Generation
"""

import os
import json
import shutil
import datetime
import urllib.request
import urllib.error
from typing import List, Dict

import mobase

try:
    from PyQt6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox
    )
    from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSettings
    from PyQt6.QtGui import QIcon, QColor
    IS_QT6 = True
except ImportError:
    from PyQt5.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
        QProgressBar, QMessageBox, QTableWidget, QTableWidgetItem,
        QHeaderView, QLineEdit, QComboBox
    )
    from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSettings
    from PyQt5.QtGui import QIcon, QColor
    IS_QT6 = False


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

REQUIREMENTS FOR SEPARATORS:
- Group mods into clear logical sections using separators.
- A separator MUST strictly end with the suffix "_separator" (e.g., "[01] Core & Frameworks_separator", "[02] User Interface_separator", "[03] Audio & Sounds_separator", "[04] Environment & Textures_separator", "[05] Body & Skeletons_separator", "[06] Weapons & Armor_separator", "[07] Animations & Combat_separator", "[08] NPC & Overhauls_separator", "[09] Weather & Lighting_separator", "[10] Patches & Output_separator").
- You are ENCOURAGED to create new separators to make the modlist clean and structured, and remove or replace redundant ones.
- In ascending priority order, place the separator DIRECTLY BEFORE the group of mods it categorizes (so the separator has a lower priority number and sits at the top of that section).

OVERWRITE ORDER RULES (from LOWEST priority to HIGHEST priority):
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
Do not omit any existing mods. Do not output markdown commentary or explanations outside the JSON array.
"""


class AISortWorker(QThread):
    finished = pyqtSignal(list)
    error = pyqtSignal(str)
    progress_update = pyqtSignal(str)

    def __init__(self, api_url: str, api_key: str, model: str, mod_names: List[str]):
        super().__init__()
        self.api_url = api_url.strip()
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.mod_names = mod_names

    def _send_request(self, payload: dict) -> str:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "MO2-AI-Sorter/1.0"
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.api_url, data=data, headers=headers, method="POST")

        with urllib.request.urlopen(req, timeout=300) as response:
            return response.read().decode("utf-8")

    def run(self):
        try:
            self.progress_update.emit("Preparing modlist payload...")

            user_content = (
                "Sort and categorize the following mods from lowest overwrite priority to highest overwrite priority:\n"
                + json.dumps(self.mod_names, ensure_ascii=False)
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

            self.progress_update.emit("AI is analyzing and organizing mods...")

            try:
                raw_response = self._send_request(payload)
            except urllib.error.HTTPError as http_err:
                if http_err.code == 400 and "reasoning_effort" in payload:
                    payload.pop("reasoning_effort", None)
                    raw_response = self._send_request(payload)
                else:
                    raise

            res_json = json.loads(raw_response)
            ai_text = res_json["choices"][0]["message"]["content"].strip()

            for think_tag in ["</think>", "</thought>"]:
                if think_tag in ai_text:
                    ai_text = ai_text.split(think_tag)[-1].strip()

            start_idx = ai_text.find("[")
            end_idx = ai_text.rfind("]")
            if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                ai_text = ai_text[start_idx:end_idx + 1]

            sorted_list = json.loads(ai_text)
            if not isinstance(sorted_list, list):
                raise ValueError("API response is not a valid JSON array.")

            original_set = set(self.mod_names)
            result = []
            seen = set()

            for item in sorted_list:
                if not isinstance(item, str):
                    continue
                clean_item = item.strip()
                if not clean_item or clean_item in seen:
                    continue
                if clean_item in original_set or clean_item.endswith("_separator"):
                    result.append(clean_item)
                    seen.add(clean_item)

            for original_mod in self.mod_names:
                if original_mod not in seen:
                    result.append(original_mod)
                    seen.add(original_mod)

            self.finished.emit(result)

        except urllib.error.HTTPError as e:
            try:
                err_text = e.read().decode("utf-8")
                self.error.emit(f"HTTP {e.code}: {err_text}")
            except Exception:
                self.error.emit(f"HTTP {e.code}: {e.reason}")
        except Exception as e:
            self.error.emit(str(e))


class SorterDialog(QDialog):
    def __init__(self, organizer: mobase.IOrganizer, parent=None):
        super().__init__(parent)
        self._organizer = organizer
        self.setWindowTitle("AI Left Panel Sorter")
        self.resize(1020, 720)

        self.settings = QSettings("MO2Community", "AILeftPanelSorter")

        self.profile_path = self._organizer.profilePath()
        self.modlist_path = os.path.join(self.profile_path, "modlist.txt")
        self.backup_path = os.path.join(self.profile_path, "modlist.txt.ai_backup")

        self.original_lines: List[str] = []
        self.raw_mods_order: List[str] = []
        self.mod_prefixes: Dict[str, str] = {}
        self.proposed_order: List[str] = []
        self.file_is_descending = True

        self._setup_ui()
        self._load_saved_settings()
        self._load_current_modlist()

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

        self.table = QTableWidget()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["Current Order (modlist.txt)", "Proposed Order (with Separators)"])
        header = self.table.horizontalHeader()
        if IS_QT6:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        else:
            header.setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)

        self.status_label = QLabel("Ready.")
        layout.addWidget(self.status_label)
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

        layout.addLayout(btn_layout)

    def _on_preset_changed(self):
        preset_name = self.preset_combo.currentText()
        data = PRESETS.get(preset_name, {})
        if preset_name != "Custom / Other":
            self.url_input.setText(data.get("url", ""))
            self.model_input.setText(data.get("model", ""))
        self.key_input.setPlaceholderText(data.get("key_hint", ""))

    def _load_saved_settings(self):
        saved_preset = self.settings.value("preset", "Google Gemini (Free tier)")
        idx = self.preset_combo.findText(saved_preset)
        if idx != -1:
            self.preset_combo.setCurrentIndex(idx)
        else:
            self._on_preset_changed()

        saved_url = self.settings.value("url", "")
        saved_model = self.settings.value("model", "")
        saved_key = self.settings.value("key", "")

        if saved_url:
            self.url_input.setText(saved_url)
        if saved_model:
            self.model_input.setText(saved_model)
        if saved_key:
            self.key_input.setText(saved_key)

    def _save_settings(self):
        self.settings.setValue("preset", self.preset_combo.currentText())
        self.settings.setValue("url", self.url_input.text().strip())
        self.settings.setValue("model", self.model_input.text().strip())
        self.settings.setValue("key", self.key_input.text().strip())

    def _load_current_modlist(self):
        if not os.path.exists(self.modlist_path):
            QMessageBox.critical(self, "Error", f"File not found: {self.modlist_path}")
            return

        with open(self.modlist_path, "r", encoding="utf-8") as f:
            self.original_lines = [line.strip() for line in f.readlines()]

        self.raw_mods_order = []
        self.mod_prefixes = {}

        for line in self.original_lines:
            if not line or line.startswith("#"):
                continue
            prefix = line[0]
            name = line[1:]
            self.raw_mods_order.append(name)
            self.mod_prefixes[name] = prefix

        mod_list = self._organizer.modList()
        valid_mods = [m for m in self.raw_mods_order if mod_list.state(m) is not None]
        if len(valid_mods) >= 2:
            p_first = mod_list.priority(valid_mods[0])
            p_last = mod_list.priority(valid_mods[-1])
            self.file_is_descending = (p_first > p_last)
        else:
            self.file_is_descending = True

        self._populate_table(self.raw_mods_order, [])

    def _populate_table(self, current: List[str], proposed: List[str]):
        max_rows = max(len(current), len(proposed))
        self.table.setRowCount(max_rows)

        color_separator = QColor(60, 90, 130, 80)
        color_modified = QColor(255, 230, 200, 70)

        for i in range(max_rows):
            curr_text = current[i] if i < len(current) else ""
            prop_text = proposed[i] if i < len(proposed) else ""

            item_curr = QTableWidgetItem(curr_text)
            item_prop = QTableWidgetItem(prop_text)

            if prop_text.endswith("_separator"):
                item_prop.setBackground(color_separator)
            elif prop_text and curr_text != prop_text:
                item_prop.setBackground(color_modified)

            self.table.setItem(i, 0, item_curr)
            self.table.setItem(i, 1, item_prop)

    def _start_ai_sorting(self):
        api_url = self.url_input.text().strip()
        api_key = self.key_input.text().strip()
        model = self.model_input.text().strip()

        if not api_url or not model:
            QMessageBox.warning(self, "Missing Configuration", "Please specify a valid URL and model name.")
            return

        self._save_settings()

        mods_to_send = list(self.raw_mods_order)
        if self.file_is_descending:
            mods_to_send.reverse()

        self.btn_analyze.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        self.worker = AISortWorker(api_url, api_key, model, mods_to_send)
        self.worker.progress_update.connect(lambda msg: self.status_label.setText(msg))
        self.worker.finished.connect(self._on_ai_success)
        self.worker.error.connect(self._on_ai_error)
        self.worker.start()

    def _on_ai_success(self, sorted_low_to_high: List[str]):
        self.progress_bar.setVisible(False)
        self.btn_analyze.setEnabled(True)
        self.status_label.setText("Analysis complete. Review the proposed order below.")

        if self.file_is_descending:
            self.proposed_order = list(reversed(sorted_low_to_high))
        else:
            self.proposed_order = list(sorted_low_to_high)

        self._populate_table(self.raw_mods_order, self.proposed_order)
        self.btn_apply.setEnabled(True)

    def _on_ai_error(self, err_msg: str):
        self.progress_bar.setVisible(False)
        self.btn_analyze.setEnabled(True)
        self.status_label.setText("Request failed.")
        QMessageBox.critical(self, "API Error", f"{err_msg}")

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

            new_lines = ["# This file was automatically sorted by MO2 AI Sorter"]
            for item in self.proposed_order:
                if item.endswith("_separator"):
                    sep_folder = os.path.join(mods_dir, item)
                    if not os.path.exists(sep_folder):
                        os.makedirs(sep_folder, exist_ok=True)
                    new_lines.append(f"-{item}")
                else:
                    prefix = self.mod_prefixes.get(item, "+")
                    new_lines.append(f"{prefix}{item}")

            with open(self.modlist_path, "w", encoding="utf-8") as f:
                f.write("\n".join(new_lines) + "\n")

            self._organizer.refresh()
            QMessageBox.information(self, "Success", "Separators created and mod order updated successfully!")
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Write Error", f"{e}")

    def _restore_backup(self):
        if not os.path.exists(self.backup_path):
            QMessageBox.warning(self, "Backup Not Found", "No previous backup found.")
            return

        try:
            shutil.copyfile(self.backup_path, self.modlist_path)
            self._organizer.refresh()
            self._load_current_modlist()
            QMessageBox.information(self, "Restored", "Original modlist successfully restored from backup.")
        except Exception as e:
            QMessageBox.critical(self, "Restore Error", str(e))


class AILeftPanelSorter(mobase.IPluginTool):
    def __init__(self):
        super().__init__()
        self._organizer = None

    def init(self, organizer: mobase.IOrganizer) -> bool:
        self._organizer = organizer
        return True

    def name(self) -> str:
        return "AI Left Panel Sorter"

    def author(self) -> str:
        return "HITenzOFF"

    def description(self) -> str:
        return "Intelligent Left Panel Overwrite Sorter & Separator Generator using LLMs"

    def version(self) -> mobase.VersionInfo:
        return mobase.VersionInfo(1, 2, 0, mobase.ReleaseType.FINAL)

    def settings(self) -> List[mobase.PluginSetting]:
        return []

    def displayName(self) -> str:
        return "AI Left Panel Sorter"

    def tooltip(self) -> str:
        return "Automatically categorize and sort resource overwrites and separators"

    def icon(self) -> QIcon:
        icon_path = os.path.join(os.path.dirname(__file__), "ai_sorter_icon.png")
        if os.path.exists(icon_path):
            return QIcon(icon_path)
        return QIcon()

    def display(self) -> None:
        dialog = SorterDialog(self._organizer)
        if hasattr(dialog, "exec"):
            dialog.exec()
        else:
            dialog.exec_()


def createPlugin() -> mobase.IPlugin:
    return AILeftPanelSorter()
