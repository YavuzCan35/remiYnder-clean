
from __future__ import annotations

# Environment note:
# Developed and tested in isolated Windows project environments.

import json
import os
import shutil
import sys
import tempfile
import threading
import wave
from datetime import date, datetime, timedelta
from pathlib import Path


_NULL_STD_STREAM = None


def _ensure_std_streams() -> None:
    global _NULL_STD_STREAM
    if sys.stdout is not None and sys.stderr is not None:
        return
    if _NULL_STD_STREAM is None:
        _NULL_STD_STREAM = open(os.devnull, "w", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _NULL_STD_STREAM
    if sys.stderr is None:
        sys.stderr = _NULL_STD_STREAM


_ensure_std_streams()


def _configure_qt_plugin_paths() -> None:
    plugin_env = os.environ.get("QT_PLUGIN_PATH", "").strip()
    platform_env = os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH", "").strip()
    if plugin_env and platform_env:
        if Path(plugin_env).exists() and Path(platform_env).exists():
            return

    candidates: list[Path] = []
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / "Lib" / "site-packages" / "PySide6" / "plugins")
    candidates.append(Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages" / "PySide6" / "plugins")
    for entry in sys.path:
        if not entry:
            continue
        try:
            base = Path(entry).resolve()
        except OSError:
            continue
        candidates.append(base / "PySide6" / "plugins")

    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        platform_dir = candidate / "platforms"
        if candidate.exists() and platform_dir.exists():
            os.environ["QT_PLUGIN_PATH"] = str(candidate)
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(platform_dir)
            return


_configure_qt_plugin_paths()

try:
    from PySide6.QtCore import Qt, QTimer, QPointF, QUrl, Signal
    from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
    from PySide6.QtWidgets import (
        QAbstractSpinBox,
        QApplication,
        QCheckBox,
        QComboBox,
        QFormLayout,
        QGridLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPushButton,
        QProgressBar,
        QSlider,
        QSpinBox,
        QSplitter,
        QTabWidget,
        QTableWidget,
        QTableWidgetItem,
        QTextEdit,
        QHeaderView,
        QVBoxLayout,
        QWidget,
    )
except ImportError as exc:
    raise SystemExit(
        "PySide6 is required. Install it with: python -m pip install PySide6"
    ) from exc

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    QT_MULTIMEDIA_AVAILABLE = True
except ImportError:
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    QT_MULTIMEDIA_AVAILABLE = False

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    sd = None  # type: ignore[assignment]
    SOUNDDEVICE_AVAILABLE = False


APP_DIR = Path(__file__).resolve().parent
DEFAULT_USER_DATA_DIR = (
    Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    / "NebulaMissionConsole"
)
DATA_DIR = Path(
    os.environ.get("NEBULA_MISSION_DATA_DIR", str(DEFAULT_USER_DATA_DIR))
).expanduser()
DATA_FILE = DATA_DIR / "data.json"
METHODS_DB_FILE = DATA_DIR / "methods_database.json"
TTS_CONFIG_FILE = DATA_DIR / "kokoro_tts_config.json"
LEGACY_DATA_FILE = APP_DIR / "data" / "data.json"
METHODS_DB_TEMPLATE_FILE = APP_DIR / "methods_database.json"
TTS_CONFIG_TEMPLATE_FILE = APP_DIR / "kokoro_tts_config.json"


def ensure_user_data_files() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not DATA_FILE.exists() and LEGACY_DATA_FILE.exists():
        try:
            shutil.copy2(LEGACY_DATA_FILE, DATA_FILE)
        except OSError:
            pass

    if not METHODS_DB_FILE.exists() and METHODS_DB_TEMPLATE_FILE.exists():
        try:
            shutil.copy2(METHODS_DB_TEMPLATE_FILE, METHODS_DB_FILE)
        except OSError:
            pass

    if not TTS_CONFIG_FILE.exists():
        if TTS_CONFIG_TEMPLATE_FILE.exists():
            try:
                shutil.copy2(TTS_CONFIG_TEMPLATE_FILE, TTS_CONFIG_FILE)
                return
            except OSError:
                pass
        try:
            with TTS_CONFIG_FILE.open("w", encoding="utf-8") as f:
                json.dump(default_tts_config(), f, indent=2)
        except OSError:
            pass


def _huggingface_cache_roots() -> list[Path]:
    roots: list[Path] = []
    candidates = [
        os.environ.get("HF_HUB_CACHE", "").strip(),
        os.environ.get("HUGGINGFACE_HUB_CACHE", "").strip(),
    ]
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        candidates.append(str(Path(hf_home).expanduser() / "hub"))
    candidates.append(str(Path.home() / ".cache" / "huggingface" / "hub"))

    seen: set[str] = set()
    for raw_path in candidates:
        if not raw_path:
            continue
        try:
            path = Path(raw_path).expanduser()
        except OSError:
            continue
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        roots.append(path)
    return roots


def _is_huggingface_repo_cached(repo_id: str) -> bool:
    normalized_repo = str(repo_id).strip()
    if not normalized_repo:
        return False

    repo_dir_name = f"models--{normalized_repo.replace('/', '--')}"
    for cache_root in _huggingface_cache_roots():
        repo_dir = cache_root / repo_dir_name
        if not repo_dir.exists():
            continue
        try:
            snapshots_dir = repo_dir / "snapshots"
            blobs_dir = repo_dir / "blobs"
            if snapshots_dir.exists() and any(snapshots_dir.iterdir()):
                return True
            if blobs_dir.exists() and any(blobs_dir.iterdir()):
                return True
        except OSError:
            continue

    return False

PRIORITY_LEVELS = ("Critical", "High", "Medium", "Low")
PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
PERIOD_UNIT_OPTIONS = (
    ("time(s)", "time"),
    ("minute(s)", "min"),
    ("hour(s)", "hrs"),
    ("day(s)", "day"),
    ("forever", "forever"),
)

COL_CHECK = 0
COL_ORDER = 1
COL_PRIORITY = 2
COL_TITLE = 3
COL_PERIOD = 4
COL_TIMES_DONE = 5
COL_PERIOD_DONE = 6
COL_CREATED = 7
TASK_TABLE_HEADERS = [
    "Check",
    "Order",
    "Priority",
    "Mission",
    "Repeat",
    "Times Done",
    "Cycle Done",
    "Created",
]

COLORS = {
    "space_bg": "#050A16",
    "panel": "#0F1C34",
    "panel_alt": "#0A1428",
    "line": "#274B86",
    "text": "#DDEBFF",
    "muted": "#97B3DE",
    "accent": "#42D7FF",
    "danger": "#FF7E8F",
    "success": "#8DFF83",
    "warn": "#FFC771",
}


def default_data() -> dict:
    return {
        "tasks": [],
        "side_quests": [],
        "unresolved_items": [],
        "detailed_psych": {
            "profile": {
                "parental_issues": False,
                "physical_abuse_history": False,
                "emotional_neglect_history": False,
                "economic_pressure": False,
                "academic_pressure": False,
                "visa_pressure": False,
            },
            "entries": [],
        },
        "questionnaire": {"entries": []},
        "settings": {"reminder_minutes": 30, "ui_state": {}},
    }


def default_tts_config() -> dict:
    return {
        "repo_id": "hexgrad/Kokoro-82M",
        # Kokoro language code "a" = American English.
        "lang_code": "a",
        # Same voice blend used in the user's working project.
        "voice": "af_bella,af_nicole",
        "speed": 1.0,
        "split_pattern": r"\n+",
        "device": "auto",
    }


KOKORO_LANGUAGE_OPTIONS: list[tuple[str, str]] = [
    ("American English (a)", "a"),
    ("British English (b)", "b"),
    ("Turkish (tr)", "tr"),
    ("German (de)", "de"),
    ("Spanish (e)", "e"),
    ("French (f)", "f"),
    ("Hindi (h)", "h"),
    ("Italian (i)", "i"),
    ("Portuguese Brazil (p)", "p"),
    ("Japanese (j)", "j"),
    ("Mandarin Chinese (z)", "z"),
]


def normalize_kokoro_lang_code(value: object) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"a", "en", "en-us", "english", "american", "us"}:
        return "a"
    if raw in {"b", "en-gb", "british", "uk"}:
        return "b"
    if raw in {"tr", "tr-tr", "turkish", "t"}:
        return "tr"
    if raw in {"de", "de-de", "german", "g"}:
        return "de"
    if raw in {"e", "es", "spanish"}:
        return "e"
    if raw in {"f", "fr", "fr-fr", "french"}:
        return "f"
    if raw in {"h", "hi", "hindi"}:
        return "h"
    if raw in {"i", "it", "italian"}:
        return "i"
    if raw in {"p", "pt", "pt-br", "portuguese", "brazilian-portuguese"}:
        return "p"
    if raw in {"j", "ja", "japanese"}:
        return "j"
    if raw in {"z", "zh", "zh-cn", "mandarin", "chinese"}:
        return "z"
    return default_tts_config()["lang_code"]


def register_extra_kokoro_espeak_language(lang_code: str) -> str:
    normalized = normalize_kokoro_lang_code(lang_code)
    extra_map: dict[str, tuple[str, str]] = {
        "tr": ("t", "tr"),
        "de": ("g", "de"),
    }
    mapping = extra_map.get(normalized)
    if mapping is None:
        return normalized

    try:
        from kokoro import pipeline as kokoro_pipeline  # type: ignore
    except Exception:
        return normalized

    short_code, espeak_lang = mapping
    kokoro_pipeline.LANG_CODES.setdefault(short_code, espeak_lang)
    kokoro_pipeline.ALIASES.setdefault(espeak_lang, short_code)
    kokoro_pipeline.ALIASES.setdefault(normalized, short_code)
    return short_code


def default_methods_db() -> dict:
    return {
        "methods": [
            {
                "id": "self_affirmation",
                "name": "Self-Affirmation Writing",
                "summary": "Write one kind, true sentence about yourself.",
                "use_when": "low_mood_or_self_doubt",
                "steps": "Write: I am trying, and that matters.",
            },
            {
                "id": "paced_breathing",
                "name": "Paced Breathing",
                "summary": "Longer exhales calm the nervous system.",
                "use_when": "high_stress",
                "steps": "Inhale 4 seconds, exhale 6 seconds for 6 rounds.",
            },
            {
                "id": "body_relax",
                "name": "Progressive Muscle Relaxation",
                "summary": "Release physical tension to soften emotional tension.",
                "use_when": "high_stress_or_low_energy",
                "steps": "Relax jaw, shoulders, hands for 60-90 seconds each.",
            },
            {
                "id": "grounding_5_4_3_2_1",
                "name": "5-4-3-2-1 Grounding",
                "summary": "Ground attention in the present moment.",
                "use_when": "overwhelm_or_racing_thoughts",
                "steps": "Name 5 things you see, 4 feel, 3 hear, 2 smell, 1 taste.",
            },
            {
                "id": "micro_step",
                "name": "Micro-Step Activation",
                "summary": "Start with a very small action to reduce friction.",
                "use_when": "low_energy_or_avoidance",
                "steps": "Choose one 10-minute task and begin immediately.",
            },
            {
                "id": "self_compassion_break",
                "name": "Self-Compassion Break",
                "summary": "Speak to yourself as you would to a close friend.",
                "use_when": "emotional_pain",
                "steps": "Say: This is hard, I am human, and I can be kind to myself.",
            },
            {
                "id": "focus_sprint",
                "name": "Gentle Focus Sprint",
                "summary": "Work in short focused windows with recovery.",
                "use_when": "low_focus",
                "steps": "15 minutes focused work, 5 minutes reset.",
            },
            {
                "id": "gratitude_note",
                "name": "Gratitude + Progress Note",
                "summary": "Anchor the mind in safety and progress cues.",
                "use_when": "end_of_checkin",
                "steps": "Write one thing you are grateful for and one thing you completed.",
            },
            {
                "id": "memory_externalization",
                "name": "Memory Externalization",
                "summary": "Use external systems instead of mental load.",
                "use_when": "memory_difficulty",
                "steps": "Write tasks immediately into one trusted list and set reminder alarms.",
            },
            {
                "id": "adhd_external_structure",
                "name": "External Structure for Attention",
                "summary": "Reduce friction with short, visible structure.",
                "use_when": "adhd_like_attention_difficulty",
                "steps": "Use a visible 15-minute timer, one-task-only tab, and a 5-minute reset break.",
            },
            {
                "id": "trauma_safe_grounding",
                "name": "Safe Grounding Sequence",
                "summary": "Re-orient to present safety before tasks.",
                "use_when": "trauma_history_or_triggered_state",
                "steps": "Look around and name three safe things in the room, then breathe slowly for one minute.",
            },
        ]
    }


def load_methods_db() -> dict:
    ensure_user_data_files()
    default_db = default_methods_db()
    if not METHODS_DB_FILE.exists():
        with METHODS_DB_FILE.open("w", encoding="utf-8") as f:
            json.dump(default_db, f, indent=2)
        return default_db

    try:
        with METHODS_DB_FILE.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        with METHODS_DB_FILE.open("w", encoding="utf-8") as f:
            json.dump(default_db, f, indent=2)
        return default_db

    if not isinstance(raw, dict) or not isinstance(raw.get("methods"), list):
        with METHODS_DB_FILE.open("w", encoding="utf-8") as f:
            json.dump(default_db, f, indent=2)
        return default_db

    # Merge in any new default methods without deleting user edits.
    merged = {"methods": []}
    default_methods = {
        str(item.get("id")): item
        for item in default_db["methods"]
        if isinstance(item, dict) and item.get("id")
    }
    raw_methods = []
    for item in raw.get("methods", []):
        if isinstance(item, dict) and item.get("id"):
            raw_methods.append(item)
            merged["methods"].append(item)

    existing_ids = {str(item.get("id")) for item in raw_methods}
    changed = False
    for method_id, method in default_methods.items():
        if method_id not in existing_ids:
            merged["methods"].append(method)
            changed = True

    if changed:
        with METHODS_DB_FILE.open("w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
        return merged

    return raw


def _normalize_task_collection(raw_items: object) -> list[dict]:
    normalized: list[dict] = []
    used_ids: set[int] = set()
    if not isinstance(raw_items, list):
        return normalized

    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            continue

        title = str(raw.get("title", "")).strip()
        if not title:
            continue

        try:
            item_id = int(raw.get("id", idx))
        except (ValueError, TypeError):
            item_id = idx
        while item_id in used_ids:
            item_id += 1
        used_ids.add(item_id)

        priority = str(raw.get("priority", "Medium")).title()
        if priority not in PRIORITY_LEVELS:
            priority = "Medium"

        try:
            order = int(raw.get("order", idx))
        except (ValueError, TypeError):
            order = idx
        if order < 1:
            order = idx

        period_value = safe_int(
            raw.get("period_value", raw.get("period", 1)),
            1,
        )
        if period_value < 1:
            period_value = 1
        period_unit = normalize_period_unit(
            raw.get("period_unit", raw.get("period_type", "time"))
        )
        times_done = safe_int(
            raw.get("times_done", raw.get("done_count", 0)),
            0,
        )
        if times_done < 0:
            times_done = 0

        normalized.append(
            {
                "id": item_id,
                "title": title,
                "priority": priority,
                "order": order,
                "done": bool(raw.get("done", False)),
                "created_at": normalize_datetime_text(raw.get("created_at", "")),
                "completed_at": normalize_datetime_text(raw.get("completed_at")),
                "period_value": period_value,
                "period_unit": period_unit,
                "times_done": times_done,
            }
        )

    return normalized


def _normalize_questionnaire(raw_questionnaire: object) -> dict:
    entries: list[dict] = []
    if isinstance(raw_questionnaire, dict):
        if isinstance(raw_questionnaire.get("entries"), list):
            source_entries = raw_questionnaire["entries"]
            for idx, raw in enumerate(source_entries, start=1):
                if not isinstance(raw, dict):
                    continue
                submitted_at = str(
                    raw.get("submitted_at") or raw.get("saved_at") or ""
                ).strip()
                if not submitted_at:
                    submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M")
                submitted_at = normalize_datetime_text(submitted_at)
                entries.append(
                    {
                        "id": safe_int(raw.get("id", idx), idx),
                        "submitted_at": submitted_at,
                        "mood": safe_int(raw.get("mood", 3), 3),
                        "stress": safe_int(raw.get("stress", 3), 3),
                        "energy": safe_int(raw.get("energy", 3), 3),
                        "focus": safe_int(raw.get("focus", 3), 3),
                        "notes": str(raw.get("notes", "")),
                        "feedback": str(raw.get("feedback", "")),
                    }
                )
        else:
            # Backward compatibility for old {date: entry} format.
            for idx, (key, raw) in enumerate(sorted(raw_questionnaire.items()), start=1):
                if not isinstance(raw, dict):
                    continue
                saved_at = str(raw.get("saved_at", "")).strip()
                submitted_at = saved_at if saved_at else f"{key} 12:00"
                submitted_at = normalize_datetime_text(submitted_at)
                entries.append(
                    {
                        "id": idx,
                        "submitted_at": submitted_at,
                        "mood": safe_int(raw.get("mood", 3), 3),
                        "stress": safe_int(raw.get("stress", 3), 3),
                        "energy": safe_int(raw.get("energy", 3), 3),
                        "focus": safe_int(raw.get("focus", 3), 3),
                        "notes": str(raw.get("notes", "")),
                        "feedback": str(raw.get("feedback", "")),
                    }
                )

    entries.sort(key=lambda item: str(item.get("submitted_at", "")))
    for idx, entry in enumerate(entries, start=1):
        entry["id"] = idx
    return {"entries": entries}


def _normalize_detailed_psych(raw_detailed: object) -> dict:
    default_profile = default_data()["detailed_psych"]["profile"]
    profile = dict(default_profile)
    entries: list[dict] = []

    if isinstance(raw_detailed, dict):
        raw_profile = raw_detailed.get("profile")
        if isinstance(raw_profile, dict):
            for key in default_profile:
                profile[key] = bool(raw_profile.get(key, False))

        raw_entries = raw_detailed.get("entries")
        if isinstance(raw_entries, list):
            for idx, raw in enumerate(raw_entries, start=1):
                if not isinstance(raw, dict):
                    continue
                submitted_at = normalize_datetime_text(raw.get("submitted_at", ""))
                if not submitted_at:
                    submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M")
                entries.append(
                    {
                        "id": safe_int(raw.get("id", idx), idx),
                        "submitted_at": submitted_at,
                        "low_energy": max(0, min(4, safe_int(raw.get("low_energy", 0), 0))),
                        "memory_problems": max(
                            0, min(4, safe_int(raw.get("memory_problems", 0), 0))
                        ),
                        "sleep_disruption": max(
                            0, min(4, safe_int(raw.get("sleep_disruption", 0), 0))
                        ),
                        "adhd_organization": max(
                            0, min(4, safe_int(raw.get("adhd_organization", 0), 0))
                        ),
                        "adhd_focus": max(
                            0, min(4, safe_int(raw.get("adhd_focus", 0), 0))
                        ),
                        "adhd_forgetfulness": max(
                            0, min(4, safe_int(raw.get("adhd_forgetfulness", 0), 0))
                        ),
                        "adhd_avoid_effort": max(
                            0, min(4, safe_int(raw.get("adhd_avoid_effort", 0), 0))
                        ),
                        "adhd_restless": max(
                            0, min(4, safe_int(raw.get("adhd_restless", 0), 0))
                        ),
                        "adhd_driven": max(
                            0, min(4, safe_int(raw.get("adhd_driven", 0), 0))
                        ),
                        "notes": str(raw.get("notes", "")),
                        "summary": str(raw.get("summary", "")),
                    }
                )

    entries.sort(key=lambda item: str(item.get("submitted_at", "")))
    for idx, entry in enumerate(entries, start=1):
        entry["id"] = idx

    return {"profile": profile, "entries": entries}


def load_data() -> dict:
    ensure_user_data_files()
    if not DATA_FILE.exists():
        return default_data()

    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return default_data()

    result = default_data()
    if isinstance(data, dict):
        result.update(data)

    result["tasks"] = _normalize_task_collection(result.get("tasks"))
    result["side_quests"] = _normalize_task_collection(result.get("side_quests"))
    unresolved_raw = result.get("unresolved_items")
    if not isinstance(unresolved_raw, list):
        # Backward compatibility for old unresolved_issues text field.
        legacy = result.get("unresolved_issues", "")
        legacy_lines = []
        if isinstance(legacy, str):
            legacy_lines = [line.strip() for line in legacy.splitlines() if line.strip()]
        unresolved_raw = [
            {
                "id": idx,
                "title": line,
                "priority": "Medium",
                "order": idx,
                "done": False,
                "created_at": "",
                "completed_at": None,
            }
            for idx, line in enumerate(legacy_lines, start=1)
        ]
    result["unresolved_items"] = _normalize_task_collection(unresolved_raw)
    result["detailed_psych"] = _normalize_detailed_psych(result.get("detailed_psych"))
    result["questionnaire"] = _normalize_questionnaire(result.get("questionnaire"))
    if not isinstance(result.get("settings"), dict):
        result["settings"] = {}
    result["settings"].setdefault("reminder_minutes", 30)
    if not isinstance(result["settings"].get("ui_state"), dict):
        result["settings"]["ui_state"] = {}
    result.pop("unresolved_issues", None)
    return result


def save_data(data: dict) -> None:
    ensure_user_data_files()
    temp_path = DATA_FILE.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    temp_path.replace(DATA_FILE)


def load_tts_config() -> dict:
    ensure_user_data_files()
    defaults = default_tts_config()
    if not TTS_CONFIG_FILE.exists():
        save_tts_config(defaults)
        return defaults

    try:
        with TTS_CONFIG_FILE.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        save_tts_config(defaults)
        return defaults

    merged = dict(defaults)
    if isinstance(raw, dict):
        merged.update(raw)

    merged["repo_id"] = str(merged.get("repo_id", defaults["repo_id"])).strip() or defaults["repo_id"]
    merged["lang_code"] = (
        normalize_kokoro_lang_code(merged.get("lang_code", defaults["lang_code"]))
    )
    merged["voice"] = str(merged.get("voice", defaults["voice"])).strip() or defaults["voice"]
    merged["split_pattern"] = str(
        merged.get("split_pattern", defaults["split_pattern"])
    ).strip() or defaults["split_pattern"]
    merged["device"] = (
        str(merged.get("device", defaults["device"])).strip().lower() or defaults["device"]
    )

    try:
        merged["speed"] = float(merged.get("speed", defaults["speed"]))
    except (TypeError, ValueError):
        merged["speed"] = float(defaults["speed"])
    if merged["speed"] <= 0:
        merged["speed"] = float(defaults["speed"])

    return merged


def save_tts_config(config: dict) -> None:
    ensure_user_data_files()
    normalized = default_tts_config()
    if isinstance(config, dict):
        normalized.update(config)
    normalized["lang_code"] = normalize_kokoro_lang_code(
        normalized.get("lang_code", default_tts_config()["lang_code"])
    )
    temp_path = TTS_CONFIG_FILE.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as f:
        json.dump(normalized, f, indent=2)
    temp_path.replace(TTS_CONFIG_FILE)


def normalize_datetime_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    return text.replace("T", " ")


def normalize_period_unit(value: object) -> str:
    raw = str(value or "time").strip().lower()
    if raw in {"time", "times", "count", "occurrence", "occurrences"}:
        return "time"
    if raw in {"min", "mins", "minute", "minutes"}:
        return "min"
    if raw in {"hr", "hrs", "hour", "hours"}:
        return "hrs"
    if raw in {"day", "days"}:
        return "day"
    if raw in {"forever", "always", "continuous", "infinite"}:
        return "forever"
    return "time"


def period_unit_label(value: object) -> str:
    normalized = normalize_period_unit(value)
    for label, internal_value in PERIOD_UNIT_OPTIONS:
        if internal_value == normalized:
            return label
    return "time(s)"


def period_unit_from_label(value: object) -> str:
    raw = str(value or "").strip().lower()
    for label, internal_value in PERIOD_UNIT_OPTIONS:
        if raw == label.lower():
            return internal_value
    return normalize_period_unit(value)


def parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        normalized = normalize_datetime_text(value)
        return date.fromisoformat(normalized[:10])
    except ValueError:
        return None


def safe_int(value: object, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class TodayMetricsGraph(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.metrics = {"Mood": 0, "Stress": 0, "Energy": 0, "Focus": 0}

    def set_metrics(self, mood: int, stress: int, energy: int, focus: int) -> None:
        self.metrics = {
            "Mood": max(0, min(5, int(mood))),
            "Stress": max(0, min(5, int(stress))),
            "Energy": max(0, min(5, int(energy))),
            "Focus": max(0, min(5, int(focus))),
        }
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(COLORS["panel_alt"]))

        width = max(1, self.width())
        height = max(1, self.height())

        values = list(self.metrics.values())
        if sum(values) == 0:
            p.setPen(QColor(COLORS["muted"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No check-in for today")
            return

        left = 26
        right = width - 12
        top = 18
        bottom = height - 26
        graph_width = max(1, right - left)
        graph_height = max(1, bottom - top)

        p.setPen(QPen(QColor(COLORS["line"]), 1))
        p.drawLine(left, top, left, bottom)
        p.drawLine(left, bottom, right, bottom)

        bar_colors = [
            QColor("#83E8FF"),
            QColor("#FF9AAA"),
            QColor("#9EFF9A"),
            QColor("#FFD390"),
        ]
        labels = list(self.metrics.keys())
        bar_w = max(24, int((graph_width - 24) / 4))
        spacing = 8

        for i, label in enumerate(labels):
            val = self.metrics[label]
            x = left + 8 + i * (bar_w + spacing)
            bar_h = int((val / 5.0) * graph_height)
            y = bottom - bar_h
            p.fillRect(x, y, bar_w, bar_h, bar_colors[i])
            p.setPen(QColor(COLORS["text"]))
            p.setFont(QFont("Consolas", 9))
            p.drawText(x, y - 4, str(val))
            p.setPen(QColor(COLORS["muted"]))
            p.drawText(x, bottom + 14, label[:3])

class TrendGraph(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.points: list[tuple[str, int | None, int | None]] = []

    def set_points(self, points: list[tuple[str, int | None, int | None]]) -> None:
        self.points = points
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(COLORS["panel_alt"]))

        if not self.points or not any(
            mood is not None or stress is not None for _, mood, stress in self.points
        ):
            p.setPen(QColor(COLORS["muted"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No trend data yet")
            return

        width = max(1, self.width())
        height = max(1, self.height())
        left = 30
        right = width - 12
        top = 16
        bottom = height - 30
        graph_w = max(1, right - left)
        graph_h = max(1, bottom - top)

        p.setPen(QPen(QColor(COLORS["line"]), 1))
        p.drawLine(left, top, left, bottom)
        p.drawLine(left, bottom, right, bottom)

        p.setPen(QColor(COLORS["muted"]))
        p.setFont(QFont("Consolas", 8))
        for val in range(1, 6):
            y = bottom - int(((val - 1) / 4.0) * graph_h)
            p.drawText(8, y + 3, str(val))

        def point_xy(idx: int, value: int) -> tuple[float, float]:
            x = left + (idx / max(1, len(self.points) - 1)) * graph_w
            y = bottom - ((value - 1) / 4.0) * graph_h
            return (x, y)

        def draw_series(getter, color: str) -> None:
            prev: tuple[float, float] | None = None
            p.setPen(QPen(QColor(color), 2))
            for i, item in enumerate(self.points):
                value = getter(item)
                if value is None:
                    prev = None
                    continue
                x, y = point_xy(i, value)
                p.setBrush(QColor(color))
                p.drawEllipse(int(x) - 3, int(y) - 3, 6, 6)
                if prev is not None:
                    p.drawLine(int(prev[0]), int(prev[1]), int(x), int(y))
                prev = (x, y)

        draw_series(lambda item: item[1], "#9EFF9A")
        draw_series(lambda item: item[2], "#FF9AAA")

        p.setPen(QColor("#9EFF9A"))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(left + 6, top + 12, "Mood")
        p.setPen(QColor("#FF9AAA"))
        p.drawText(left + 48, top + 12, "Stress")

        p.setPen(QColor(COLORS["muted"]))
        p.setFont(QFont("Consolas", 7))
        for i, (label, _m, _s) in enumerate(self.points):
            if i % 2 == 0:
                x = left + (i / max(1, len(self.points) - 1)) * graph_w
                p.drawText(int(x - 10), bottom + 14, label)


class MissionGraph(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.total = 0
        self.done = 0
        self.pending = 0

    def set_counts(self, total: int, done: int, pending: int) -> None:
        self.total = max(0, int(total))
        self.done = max(0, int(done))
        self.pending = max(0, int(pending))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(COLORS["panel_alt"]))

        if self.total <= 0:
            p.setPen(QColor(COLORS["muted"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No missions yet")
            return

        w = max(1, self.width())
        h = max(1, self.height())
        center_x = int(w * 0.35)
        center_y = int(h * 0.50)
        radius = max(40, min(w, h) // 4)

        done_angle = int(360 * (self.done / max(1, self.total)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2A3F67"))
        p.drawEllipse(center_x - radius, center_y - radius, radius * 2, radius * 2)

        p.setBrush(QColor(COLORS["success"]))
        p.drawPie(
            center_x - radius,
            center_y - radius,
            radius * 2,
            radius * 2,
            90 * 16,
            -done_angle * 16,
        )
        p.setBrush(QColor(COLORS["panel_alt"]))
        p.drawEllipse(
            center_x - int(radius * 0.58),
            center_y - int(radius * 0.58),
            int(radius * 1.16),
            int(radius * 1.16),
        )

        p.setPen(QColor(COLORS["text"]))
        p.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        pct = int((self.done / max(1, self.total)) * 100)
        p.drawText(center_x - 22, center_y + 4, f"{pct}%")

        x_text = int(w * 0.62)
        p.setFont(QFont("Consolas", 9))
        p.setPen(QColor(COLORS["success"]))
        p.drawText(x_text, int(h * 0.38), f"Done: {self.done}")
        p.setPen(QColor(COLORS["danger"]))
        p.drawText(x_text, int(h * 0.50), f"Pending: {self.pending}")
        p.setPen(QColor(COLORS["text"]))
        p.drawText(x_text, int(h * 0.62), f"Total: {self.total}")

class BattleWidget(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(280)
        self.total = 0
        self.done = 0
        self.pending = 0

    def set_state(self, total: int, done: int, pending: int) -> None:
        self.total = max(0, int(total))
        self.done = max(0, int(done))
        self.pending = max(0, int(pending))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#030814"))

        w = max(1, self.width())
        h = max(1, self.height())

        for i in range(85):
            x = (i * 71) % w
            y = (i * 53 + (w // 5)) % h
            size = 1 if i % 5 else 2
            color = QColor("#3E5C92") if i % 3 else QColor("#7AA8FF")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(x, y, size, size)

        ship_x = 95
        ship_y = h // 2
        p.setBrush(QColor("#79DFFF"))
        p.setPen(QPen(QColor("#B9F0FF"), 2))
        points = QPolygonF(
            [
                QPointF(ship_x - 30, ship_y),
                QPointF(ship_x + 14, ship_y - 24),
                QPointF(ship_x + 34, ship_y),
                QPointF(ship_x + 14, ship_y + 24),
            ]
        )
        p.drawPolygon(points)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3FAEFF"))
        p.drawRect(ship_x - 38, ship_y - 6, 16, 12)

        enemy_count = min(12, self.pending)
        enemy_positions: list[tuple[int, int]] = []
        for idx in range(enemy_count):
            row = idx // 4
            col = idx % 4
            ex = w - 70 - col * 48
            ey = 55 + row * 66
            enemy_positions.append((ex, ey))

            p.setPen(QPen(QColor("#FFC2CC"), 2))
            p.setBrush(QColor("#FF5C76"))
            p.drawEllipse(ex - 14, ey - 14, 28, 28)
            p.drawLine(ex - 18, ey, ex + 18, ey)
            p.drawLine(ex, ey - 18, ex, ey + 18)

        if enemy_count == 0:
            p.setPen(QColor(COLORS["success"]))
            p.setFont(QFont("Consolas", 15, QFont.Weight.Bold))
            p.drawText(w - 180, h // 2, "Sector Clear")

        lasers = min(self.done, len(enemy_positions))
        p.setPen(QPen(QColor("#9DFF8A"), 2))
        for idx in range(lasers):
            ex, ey = enemy_positions[idx]
            p.drawLine(ship_x + 28, ship_y, ex - 16, ey)

        capture = int((self.done / max(1, self.total)) * 100) if self.total else 0
        caption = (
            f"Missions: {self.done}/{self.total}   Enemy Drones: {self.pending}   Sector Capture: {capture}%"
        )
        p.setPen(QColor(COLORS["text"]))
        p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        p.drawText(12, h - 12, caption)


class DailyReminderWindow(QMainWindow):
    tts_engine_loaded = Signal(bool, str)
    tts_synth_ready = Signal(str, float)
    tts_synth_failed = Signal(str)
    tts_status_update = Signal(str)
    tts_playback_finished = Signal()
    tts_playback_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Nebula Mission Console")
        self.resize(1360, 880)

        self.data = load_data()
        self.tts_config = load_tts_config()
        self.methods_db = load_methods_db()
        self.next_task_id = self._get_next_item_id("tasks")
        self.next_side_quest_id = self._get_next_item_id("side_quests")
        self.next_unresolved_id = self._get_next_item_id("unresolved_items")
        self.next_checkin_id = self._get_next_checkin_id()
        self.next_detailed_id = self._get_next_detailed_id()
        self.saved_keys: list[int] = []
        self.detailed_saved_keys: list[int] = []
        self._loading_task_table = False
        self._loading_side_table = False
        self._loading_unresolved_table = False

        # Lazy-loaded Kokoro TTS runtime state.
        self.kokoro_pipeline = None
        self.kokoro_np = None
        self.kokoro_loaded = False
        self._tts_load_thread: threading.Thread | None = None
        self._tts_synth_thread: threading.Thread | None = None
        self._tts_temp_audio_path: Path | None = None
        self._tts_cancel_event = threading.Event()
        self._tts_stream = None
        self._tts_audio_buffer = None
        self._tts_audio_sample_rate = 24000
        self._tts_audio_channels = 1
        self._tts_audio_position = 0.0
        self._tts_playback_rate = float(self.tts_config.get("speed", 1.0))
        self._tts_stream_finished = False
        self._tts_playback_lock = threading.Lock()
        self._tts_slider_dragging = False
        self._tts_resume_after_seek = False
        self.tts_duration_ms = 0
        self.tts_position_ms = 0
        self.kokoro_requested_device = str(self.tts_config.get("device", "auto")).strip().lower()
        self.kokoro_effective_device = "not-loaded"
        self.kokoro_loaded_repo_id = ""
        self.kokoro_loaded_lang_code = ""

        self.tts_audio_output = None
        self.tts_player = None
        if QT_MULTIMEDIA_AVAILABLE and QAudioOutput is not None and QMediaPlayer is not None:
            self.tts_audio_output = QAudioOutput(self)
            self.tts_audio_output.setVolume(1.0)
            self.tts_player = QMediaPlayer(self)
            self.tts_player.setAudioOutput(self.tts_audio_output)
        self.tts_backend = "qt" if self.tts_player is not None else ("sounddevice" if SOUNDDEVICE_AVAILABLE else "none")
        self.tts_position_timer = QTimer(self)
        self.tts_position_timer.setInterval(120)
        self.tts_position_timer.timeout.connect(self._on_tts_position_timer)
        self._ui_state_save_timer = QTimer(self)
        self._ui_state_save_timer.setInterval(350)
        self._ui_state_save_timer.setSingleShot(True)
        self._ui_state_save_timer.timeout.connect(self._save_ui_state)
        self._restoring_ui_state = False

        reminder_minutes = int(self.data["settings"].get("reminder_minutes", 30))
        self.next_reminder_at = datetime.now() + timedelta(minutes=max(1, reminder_minutes))

        self._apply_styles()
        self._build_ui()
        self._bind_signals()
        self._bind_tts_signals()
        self._bind_ui_state_signals()
        QTimer.singleShot(0, self._restore_ui_state)

        self._load_latest_entry_to_form()
        self._load_detailed_profile_to_form()
        self._load_latest_detailed_to_form()
        self._load_unresolved_issues()
        changed = False
        for key in ("tasks", "side_quests", "unresolved_items"):
            changed = self._reindex_collection_orders(key) or changed
        if changed:
            save_data(self.data)
        self.refresh_all()

        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self._on_reminder_tick)
        self.reminder_timer.start(60_000)
        self.tts_position_timer.start()

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            f"""
            QMainWindow, QWidget {{
                background: {COLORS['space_bg']};
                color: {COLORS['text']};
                font-family: 'Segoe UI';
                font-size: 12px;
            }}
            QTabWidget::pane {{
                border: 1px solid {COLORS['line']};
                background: {COLORS['panel']};
            }}
            QTabBar::tab {{
                background: #0D1D39;
                color: {COLORS['text']};
                border: 1px solid {COLORS['line']};
                padding: 8px 14px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background: #123364;
                color: {COLORS['accent']};
            }}
            QGroupBox {{
                border: 1px solid {COLORS['line']};
                border-radius: 6px;
                margin-top: 10px;
                background: {COLORS['panel']};
                font-weight: 600;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 4px;
                color: {COLORS['accent']};
            }}
            QPushButton {{
                background: #19427B;
                color: {COLORS['text']};
                border: 1px solid {COLORS['line']};
                border-radius: 4px;
                padding: 6px 10px;
            }}
            QPushButton:hover {{
                background: #2661AC;
            }}
            QPushButton:pressed {{
                background: #12355D;
            }}
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QListWidget, QTableWidget {{
                background: {COLORS['panel_alt']};
                color: {COLORS['text']};
                border: 1px solid {COLORS['line']};
                border-radius: 4px;
                selection-background-color: #1E4A85;
                selection-color: {COLORS['text']};
            }}
            QHeaderView::section {{
                background: #11284A;
                color: {COLORS['accent']};
                border: 1px solid {COLORS['line']};
                padding: 5px;
                font-weight: 600;
            }}
            QProgressBar {{
                border: 1px solid {COLORS['line']};
                border-radius: 4px;
                text-align: center;
                background: {COLORS['panel_alt']};
            }}
            QProgressBar::chunk {{
                background: {COLORS['success']};
            }}
            """
        )

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self.command_tab = QWidget()
        self.mission_tab = QWidget()
        self.side_quest_tab = QWidget()
        self.detailed_tab = QWidget()
        self.saved_tab = QWidget()
        self.tts_tab = QWidget()

        self.tabs.addTab(self.command_tab, "Command Deck")
        self.tabs.addTab(self.mission_tab, "Mission Control")
        self.tabs.addTab(self.side_quest_tab, "Side Quests")
        self.tabs.addTab(self.detailed_tab, "Detailed Psychology")
        self.tabs.addTab(self.saved_tab, "Saved Entries")
        self.tabs.addTab(self.tts_tab, "Kokoro TTS")

        self._build_command_tab()
        self._build_mission_tab()
        self._build_side_quest_tab()
        self._build_detailed_tab()
        self._build_saved_tab()
        self._build_tts_tab()

    def _build_command_tab(self) -> None:
        layout = QVBoxLayout(self.command_tab)

        self.stats_box = QGroupBox("Fleet Statistics")
        stats_layout = QGridLayout(self.stats_box)
        self.lbl_total = QLabel("Missions: 0")
        self.lbl_completed = QLabel("Secured: 0")
        self.lbl_pending = QLabel("Enemy: 0")
        self.lbl_capture = QLabel("Capture: 0%")
        self.lbl_rank = QLabel("Rank: Rookie Navigator")
        self.lbl_today = QLabel("Secured today: 0")
        self.lbl_streak = QLabel("Check-in streak: 0 day(s)")
        self.lbl_mood_avg = QLabel("Mood avg recent 7: N/A")
        self.lbl_xp = QLabel("Mission XP: 0")

        for label in [
            self.lbl_total,
            self.lbl_completed,
            self.lbl_pending,
            self.lbl_capture,
            self.lbl_rank,
        ]:
            label.setFont(QFont("Consolas", 11, QFont.Weight.Bold))

        stats_layout.addWidget(self.lbl_total, 0, 0)
        stats_layout.addWidget(self.lbl_completed, 0, 1)
        stats_layout.addWidget(self.lbl_pending, 0, 2)
        stats_layout.addWidget(self.lbl_capture, 0, 3)
        stats_layout.addWidget(self.lbl_rank, 0, 4)
        stats_layout.addWidget(self.lbl_today, 1, 0)
        stats_layout.addWidget(self.lbl_streak, 1, 1)
        stats_layout.addWidget(self.lbl_mood_avg, 1, 2)
        stats_layout.addWidget(self.lbl_xp, 1, 3, 1, 2)

        reminder_row = QHBoxLayout()
        reminder_row.addWidget(QLabel("Reminder interval (minutes):"))
        self.reminder_spin = QSpinBox()
        self.reminder_spin.setRange(1, 720)
        self.reminder_spin.setValue(int(self.data["settings"].get("reminder_minutes", 30)))
        self.reminder_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.reminder_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        reminder_row.addWidget(self.reminder_spin)
        self.btn_save_reminder = QPushButton("Update Interval")
        reminder_row.addWidget(self.btn_save_reminder)
        self.btn_clear_past = QPushButton("Clear Past Data")
        reminder_row.addWidget(self.btn_clear_past)
        reminder_row.addStretch(1)
        stats_layout.addLayout(reminder_row, 2, 0, 1, 5)

        layout.addWidget(self.stats_box)

        self.command_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.command_splitter.setChildrenCollapsible(False)
        layout.addWidget(self.command_splitter, 1)

        self.questionnaire_box = QGroupBox("Psychology Check-In")
        q_layout = QVBoxLayout(self.questionnaire_box)

        form = QFormLayout()
        self.cmb_mood = QComboBox()
        self.cmb_stress = QComboBox()
        self.cmb_energy = QComboBox()
        self.cmb_focus = QComboBox()
        for combo in [self.cmb_mood, self.cmb_stress, self.cmb_energy, self.cmb_focus]:
            combo.addItems(["1", "2", "3", "4", "5"])
            combo.setCurrentText("3")

        form.addRow("Mood (1-5):", self.cmb_mood)
        form.addRow("Stress (1-5):", self.cmb_stress)
        form.addRow("Energy (1-5):", self.cmb_energy)
        form.addRow("Focus (1-5):", self.cmb_focus)
        q_layout.addLayout(form)

        q_layout.addWidget(QLabel("Notes:"))
        self.txt_notes = QTextEdit()
        self.txt_notes.setMinimumHeight(120)
        q_layout.addWidget(self.txt_notes)

        q_btn_row = QHBoxLayout()
        self.btn_submit_checkin = QPushButton("Submit Check-In")
        self.btn_clear_notes = QPushButton("Clear Notes")
        q_btn_row.addWidget(self.btn_submit_checkin)
        q_btn_row.addWidget(self.btn_clear_notes)
        q_btn_row.addStretch(1)
        q_layout.addLayout(q_btn_row)

        self.lbl_q_status = QLabel("No check-ins submitted yet.")
        self.lbl_q_status.setStyleSheet(f"color: {COLORS['muted']};")
        q_layout.addWidget(self.lbl_q_status)

        self.lbl_feedback = QLabel(
            "When you submit, you will receive a gentle relaxation suggestion."
        )
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setStyleSheet(
            f"color: {COLORS['accent']}; border: 1px solid {COLORS['line']}; padding: 8px; border-radius: 4px;"
        )
        q_layout.addWidget(self.lbl_feedback)

        self.command_graphs_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.command_graphs_splitter.setChildrenCollapsible(False)
        self.graph_today_box = QGroupBox("Latest Check-In Graph")
        self.graph_trend_box = QGroupBox("Recent Mind Trend")
        self.graph_mission_box = QGroupBox("Mission Completion Graph")

        g1 = QVBoxLayout(self.graph_today_box)
        g2 = QVBoxLayout(self.graph_trend_box)
        g3 = QVBoxLayout(self.graph_mission_box)
        self.today_graph = TodayMetricsGraph()
        self.trend_graph = TrendGraph()
        self.mission_graph = MissionGraph()
        g1.addWidget(self.today_graph)
        g2.addWidget(self.trend_graph)
        g3.addWidget(self.mission_graph)
        self.command_graphs_splitter.addWidget(self.graph_today_box)
        self.command_graphs_splitter.addWidget(self.graph_trend_box)
        self.command_graphs_splitter.addWidget(self.graph_mission_box)
        self.command_graphs_splitter.setSizes([320, 320, 320])
        q_layout.addWidget(self.command_graphs_splitter)

        self.battle_box = QGroupBox("Space War Task Visualizer")
        b_layout = QVBoxLayout(self.battle_box)
        self.lbl_battle_status = QLabel("Enemy drones: 0 | Completed strikes: 0")
        self.lbl_battle_status.setStyleSheet(f"color: {COLORS['muted']};")
        b_layout.addWidget(self.lbl_battle_status)
        self.battle_widget = BattleWidget()
        b_layout.addWidget(self.battle_widget)
        b_layout.addWidget(QLabel("Sector Capture Progress"))
        self.progress_capture = QProgressBar()
        self.progress_capture.setRange(0, 100)
        b_layout.addWidget(self.progress_capture)

        self.issues_box = QGroupBox("Unresolved Issues")
        i_layout = QVBoxLayout(self.issues_box)
        add_issue_row = QHBoxLayout()
        self.edit_new_issue = QLineEdit()
        self.edit_new_issue.setPlaceholderText("Add unresolved issue...")
        self.cmb_issue_priority = QComboBox()
        self.cmb_issue_priority.addItems(list(PRIORITY_LEVELS))
        self.cmb_issue_priority.setCurrentText("Medium")
        self.btn_add_issue = QPushButton("Add Issue")
        add_issue_row.addWidget(self.edit_new_issue, 2)
        add_issue_row.addWidget(self.cmb_issue_priority)
        add_issue_row.addWidget(self.btn_add_issue)
        i_layout.addLayout(add_issue_row)

        self.unresolved_table = QTableWidget(0, len(TASK_TABLE_HEADERS))
        self.unresolved_table.setHorizontalHeaderLabels(
            [
                "Check",
                "Order",
                "Priority",
                "Issue",
                "Repeat",
                "Times Done",
                "Cycle Done",
                "Created",
            ]
        )
        self.unresolved_table.verticalHeader().setVisible(False)
        self.unresolved_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.unresolved_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.unresolved_table.setColumnWidth(COL_CHECK, 52)
        self.unresolved_table.setColumnWidth(COL_ORDER, 64)
        self.unresolved_table.setColumnWidth(COL_PRIORITY, 88)
        self.unresolved_table.setColumnWidth(COL_TITLE, 320)
        self.unresolved_table.setColumnWidth(COL_PERIOD, 150)
        self.unresolved_table.setColumnWidth(COL_TIMES_DONE, 96)
        self.unresolved_table.setColumnWidth(COL_PERIOD_DONE, 128)
        self.unresolved_table.setColumnWidth(COL_CREATED, 120)
        unresolved_header = self.unresolved_table.horizontalHeader()
        for column in range(len(TASK_TABLE_HEADERS)):
            unresolved_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        i_layout.addWidget(self.unresolved_table)

        issue_btns = QHBoxLayout()
        self.btn_toggle_issue = QPushButton("Toggle")
        self.btn_issue_done = QPushButton("Done")
        self.btn_issue_undone = QPushButton("Undone")
        self.btn_issue_period_done = QPushButton("Cycle Done")
        self.btn_delete_issue = QPushButton("Delete")
        self.btn_clear_issue_done = QPushButton("Clear Done")
        issue_btns.addWidget(self.btn_toggle_issue)
        issue_btns.addWidget(self.btn_issue_done)
        issue_btns.addWidget(self.btn_issue_undone)
        issue_btns.addWidget(self.btn_issue_period_done)
        issue_btns.addWidget(self.btn_delete_issue)
        issue_btns.addWidget(self.btn_clear_issue_done)
        issue_btns.addStretch(1)
        i_layout.addLayout(issue_btns)
        self.lbl_issues_status = QLabel("")
        self.lbl_issues_status.setStyleSheet(f"color: {COLORS['muted']};")
        i_layout.addWidget(self.lbl_issues_status)
        self.command_right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.command_right_splitter.setChildrenCollapsible(False)
        self.command_right_splitter.addWidget(self.battle_box)
        self.command_right_splitter.addWidget(self.issues_box)
        self.command_right_splitter.setSizes([420, 380])

        self.command_splitter.addWidget(self.questionnaire_box)
        self.command_splitter.addWidget(self.command_right_splitter)
        self.command_splitter.setSizes([860, 560])

    def _build_mission_tab(self) -> None:
        layout = QVBoxLayout(self.mission_tab)

        add_box = QGroupBox("Add New Mission")
        add_layout = QGridLayout(add_box)
        self.edit_new_task = QLineEdit()
        self.cmb_task_priority = QComboBox()
        self.cmb_task_priority.addItems(list(PRIORITY_LEVELS))
        self.cmb_task_priority.setCurrentText("Medium")
        self.btn_add_task = QPushButton("Add Mission")
        add_layout.addWidget(QLabel("Mission task:"), 0, 0)
        add_layout.addWidget(self.edit_new_task, 1, 0)
        add_layout.addWidget(QLabel("Priority:"), 0, 1)
        add_layout.addWidget(self.cmb_task_priority, 1, 1)
        add_layout.addWidget(self.btn_add_task, 1, 2)
        layout.addWidget(add_box)

        table_box = QGroupBox("Mission Table (Checkbox + Priority)")
        table_layout = QVBoxLayout(table_box)
        self.task_table = QTableWidget(0, len(TASK_TABLE_HEADERS))
        self.task_table.setHorizontalHeaderLabels(TASK_TABLE_HEADERS)
        self.task_table.verticalHeader().setVisible(False)
        self.task_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.task_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.task_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.task_table.setColumnWidth(COL_CHECK, 62)
        self.task_table.setColumnWidth(COL_ORDER, 72)
        self.task_table.setColumnWidth(COL_PRIORITY, 98)
        self.task_table.setColumnWidth(COL_TITLE, 340)
        self.task_table.setColumnWidth(COL_PERIOD, 170)
        self.task_table.setColumnWidth(COL_TIMES_DONE, 96)
        self.task_table.setColumnWidth(COL_PERIOD_DONE, 128)
        self.task_table.setColumnWidth(COL_CREATED, 162)
        task_header = self.task_table.horizontalHeader()
        for column in range(len(TASK_TABLE_HEADERS)):
            task_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        table_layout.addWidget(self.task_table)

        buttons = QHBoxLayout()
        self.btn_toggle_checkbox = QPushButton("Toggle Checkbox")
        self.btn_mark_done = QPushButton("Mark Done")
        self.btn_mark_undone = QPushButton("Mark Undone")
        self.btn_mark_period_done = QPushButton("Cycle Done")
        self.btn_delete_task = QPushButton("Delete Mission")
        self.btn_clear_completed = QPushButton("Clear Completed")
        buttons.addWidget(self.btn_toggle_checkbox)
        buttons.addWidget(self.btn_mark_done)
        buttons.addWidget(self.btn_mark_undone)
        buttons.addWidget(self.btn_mark_period_done)
        buttons.addWidget(self.btn_delete_task)
        buttons.addWidget(self.btn_clear_completed)
        buttons.addStretch(1)
        table_layout.addLayout(buttons)
        table_layout.addWidget(
            QLabel(
                "Use checkbox for final completion. Use Cycle Done each time one repeat is completed while keeping the task active."
            )
        )
        layout.addWidget(table_box, 1)

    def _build_side_quest_tab(self) -> None:
        layout = QVBoxLayout(self.side_quest_tab)

        add_box = QGroupBox("Add New Side Quest")
        add_layout = QGridLayout(add_box)
        self.edit_new_side = QLineEdit()
        self.cmb_side_priority = QComboBox()
        self.cmb_side_priority.addItems(list(PRIORITY_LEVELS))
        self.cmb_side_priority.setCurrentText("Medium")
        self.btn_add_side = QPushButton("Add Side Quest")
        add_layout.addWidget(QLabel("Side quest task:"), 0, 0)
        add_layout.addWidget(self.edit_new_side, 1, 0)
        add_layout.addWidget(QLabel("Priority:"), 0, 1)
        add_layout.addWidget(self.cmb_side_priority, 1, 1)
        add_layout.addWidget(self.btn_add_side, 1, 2)
        layout.addWidget(add_box)

        table_box = QGroupBox("Side Quest Table (Checkbox + Priority)")
        table_layout = QVBoxLayout(table_box)
        self.side_table = QTableWidget(0, len(TASK_TABLE_HEADERS))
        self.side_table.setHorizontalHeaderLabels(
            [
                "Check",
                "Order",
                "Priority",
                "Side Quest",
                "Repeat",
                "Times Done",
                "Cycle Done",
                "Created",
            ]
        )
        self.side_table.verticalHeader().setVisible(False)
        self.side_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.side_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.side_table.setColumnWidth(COL_CHECK, 62)
        self.side_table.setColumnWidth(COL_ORDER, 72)
        self.side_table.setColumnWidth(COL_PRIORITY, 98)
        self.side_table.setColumnWidth(COL_TITLE, 340)
        self.side_table.setColumnWidth(COL_PERIOD, 170)
        self.side_table.setColumnWidth(COL_TIMES_DONE, 96)
        self.side_table.setColumnWidth(COL_PERIOD_DONE, 128)
        self.side_table.setColumnWidth(COL_CREATED, 162)
        side_header = self.side_table.horizontalHeader()
        for column in range(len(TASK_TABLE_HEADERS)):
            side_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        table_layout.addWidget(self.side_table)

        buttons = QHBoxLayout()
        self.btn_toggle_side = QPushButton("Toggle Checkbox")
        self.btn_mark_side_done = QPushButton("Mark Done")
        self.btn_mark_side_undone = QPushButton("Mark Undone")
        self.btn_mark_side_period_done = QPushButton("Cycle Done")
        self.btn_delete_side = QPushButton("Delete Side Quest")
        self.btn_clear_side_completed = QPushButton("Clear Completed")
        buttons.addWidget(self.btn_toggle_side)
        buttons.addWidget(self.btn_mark_side_done)
        buttons.addWidget(self.btn_mark_side_undone)
        buttons.addWidget(self.btn_mark_side_period_done)
        buttons.addWidget(self.btn_delete_side)
        buttons.addWidget(self.btn_clear_side_completed)
        buttons.addStretch(1)
        table_layout.addLayout(buttons)
        table_layout.addWidget(
            QLabel(
                "Use checkbox for final completion. Use Cycle Done each time one repeat is completed while keeping the task active."
            )
        )
        layout.addWidget(table_box, 1)

    def _build_detailed_tab(self) -> None:
        layout = QVBoxLayout(self.detailed_tab)

        disclaimer = QLabel(
            "Research-informed self-screening only, not diagnosis. Use results as guidance and discuss with a qualified professional."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setStyleSheet(f"color: {COLORS['muted']};")
        layout.addWidget(disclaimer)

        self.detailed_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.detailed_splitter.setChildrenCollapsible(False)
        layout.addWidget(self.detailed_splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)

        profile_box = QGroupBox("Context Profile (Persistent)")
        profile_layout = QVBoxLayout(profile_box)
        self.chk_parental_issues = QCheckBox("Childhood parental issues")
        self.chk_physical_abuse = QCheckBox("History of physical abuse")
        self.chk_emotional_neglect = QCheckBox("History of emotional neglect")
        self.chk_economic_pressure = QCheckBox("Current economic pressure")
        self.chk_academic_pressure = QCheckBox("Current academic pressure")
        self.chk_visa_pressure = QCheckBox("Current visa/residency pressure")
        for checkbox in [
            self.chk_parental_issues,
            self.chk_physical_abuse,
            self.chk_emotional_neglect,
            self.chk_economic_pressure,
            self.chk_academic_pressure,
            self.chk_visa_pressure,
        ]:
            profile_layout.addWidget(checkbox)
        self.btn_save_profile = QPushButton("Save Context Profile")
        profile_layout.addWidget(self.btn_save_profile)
        left_layout.addWidget(profile_box)

        screen_box = QGroupBox("Detailed Screening (Last 2 Weeks)")
        screen_layout = QVBoxLayout(screen_box)
        form = QFormLayout()
        self.cmb_deep_low_energy = self._new_frequency_combo()
        self.cmb_deep_memory = self._new_frequency_combo()
        self.cmb_deep_sleep = self._new_frequency_combo()
        self.cmb_adhd_org = self._new_frequency_combo()
        self.cmb_adhd_focus = self._new_frequency_combo()
        self.cmb_adhd_forget = self._new_frequency_combo()
        self.cmb_adhd_avoid = self._new_frequency_combo()
        self.cmb_adhd_restless = self._new_frequency_combo()
        self.cmb_adhd_driven = self._new_frequency_combo()

        form.addRow("Low energy/fatigue:", self.cmb_deep_low_energy)
        form.addRow("Memory slips:", self.cmb_deep_memory)
        form.addRow("Sleep disruption:", self.cmb_deep_sleep)
        form.addRow("ADHD-like: organization difficulty:", self.cmb_adhd_org)
        form.addRow("ADHD-like: sustaining focus:", self.cmb_adhd_focus)
        form.addRow("ADHD-like: forgetfulness:", self.cmb_adhd_forget)
        form.addRow("ADHD-like: avoid mental effort:", self.cmb_adhd_avoid)
        form.addRow("ADHD-like: restlessness:", self.cmb_adhd_restless)
        form.addRow("ADHD-like: driven/overactive feeling:", self.cmb_adhd_driven)
        screen_layout.addLayout(form)

        screen_layout.addWidget(QLabel("Notes:"))
        self.txt_deep_notes = QTextEdit()
        self.txt_deep_notes.setMinimumHeight(90)
        screen_layout.addWidget(self.txt_deep_notes)

        deep_btns = QHBoxLayout()
        self.btn_submit_detailed = QPushButton("Save Detailed Entry")
        self.btn_clear_detailed_notes = QPushButton("Clear Notes")
        deep_btns.addWidget(self.btn_submit_detailed)
        deep_btns.addWidget(self.btn_clear_detailed_notes)
        deep_btns.addStretch(1)
        screen_layout.addLayout(deep_btns)

        self.lbl_detailed_status = QLabel("No detailed entry submitted yet.")
        self.lbl_detailed_status.setStyleSheet(f"color: {COLORS['muted']};")
        screen_layout.addWidget(self.lbl_detailed_status)

        self.lbl_detailed_summary = QLabel(
            "Detailed summary will appear here after saving."
        )
        self.lbl_detailed_summary.setWordWrap(True)
        self.lbl_detailed_summary.setStyleSheet(
            f"color: {COLORS['accent']}; border: 1px solid {COLORS['line']}; padding: 8px; border-radius: 4px;"
        )
        screen_layout.addWidget(self.lbl_detailed_summary)
        left_layout.addWidget(screen_box, 1)

        refs_box = QGroupBox("Scientific References")
        refs_layout = QVBoxLayout(refs_box)
        self.txt_references = QTextEdit()
        self.txt_references.setReadOnly(True)
        self.txt_references.setPlainText(
            "PHQ-9: Kroenke et al. 2001 (PMID: 11556941)\n"
            "GAD-7: Spitzer et al. 2006 (PMID: 16717171)\n"
            "ACE Study: Felitti et al. 1998 (PMID: 9635069)\n"
            "PCL-5: Blevins et al. 2015 (PMID: 26606250)\n"
            "ASRS (Adult ADHD Screener): Kessler et al. 2005 (PMID: 15841682)\n"
            "Cognitive Failures Questionnaire: Broadbent et al. 1982 (PMID: 7126941)\n"
            "\nThese tools support screening and reflection, not clinical diagnosis."
        )
        refs_layout.addWidget(self.txt_references)
        left_layout.addWidget(refs_box)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        saved_box = QGroupBox("Saved Detailed Entries")
        saved_layout = QVBoxLayout(saved_box)
        self.detailed_list = QListWidget()
        saved_layout.addWidget(self.detailed_list)
        saved_btns = QHBoxLayout()
        self.btn_refresh_detailed = QPushButton("Refresh")
        self.btn_delete_detailed = QPushButton("Delete Selected")
        saved_btns.addWidget(self.btn_refresh_detailed)
        saved_btns.addWidget(self.btn_delete_detailed)
        saved_btns.addStretch(1)
        saved_layout.addLayout(saved_btns)
        right_layout.addWidget(saved_box)

        detail_box = QGroupBox("Detailed Entry Details")
        detail_layout = QVBoxLayout(detail_box)
        self.txt_detailed_detail = QTextEdit()
        self.txt_detailed_detail.setReadOnly(True)
        detail_layout.addWidget(self.txt_detailed_detail)
        right_layout.addWidget(detail_box, 1)

        self.detailed_splitter.addWidget(left)
        self.detailed_splitter.addWidget(right)
        self.detailed_splitter.setSizes([800, 520])

    def _build_saved_tab(self) -> None:
        layout = QVBoxLayout(self.saved_tab)
        self.saved_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.saved_splitter.setChildrenCollapsible(False)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_box = QGroupBox("Saved Check-Ins")
        left_box_layout = QVBoxLayout(left_box)
        self.saved_list = QListWidget()
        left_box_layout.addWidget(self.saved_list)
        saved_btns = QHBoxLayout()
        self.btn_refresh_saved = QPushButton("Refresh List")
        self.btn_delete_saved = QPushButton("Delete Selected")
        saved_btns.addWidget(self.btn_refresh_saved)
        saved_btns.addWidget(self.btn_delete_saved)
        saved_btns.addStretch(1)
        left_box_layout.addLayout(saved_btns)
        left_layout.addWidget(left_box)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        detail_box = QGroupBox("Entry Details")
        detail_layout = QVBoxLayout(detail_box)
        self.txt_saved_detail = QTextEdit()
        self.txt_saved_detail.setReadOnly(True)
        detail_layout.addWidget(self.txt_saved_detail)
        right_layout.addWidget(detail_box)

        self.saved_splitter.addWidget(left)
        self.saved_splitter.addWidget(right)
        self.saved_splitter.setSizes([360, 860])
        layout.addWidget(self.saved_splitter)

    def _build_tts_tab(self) -> None:
        layout = QVBoxLayout(self.tts_tab)

        top_box = QGroupBox("Kokoro Text To Speech")
        top_layout = QGridLayout(top_box)
        row = 0

        self.btn_load_kokoro = QPushButton("Load Kokoro")
        top_layout.addWidget(self.btn_load_kokoro, row, 0)
        self.lbl_tts_engine_status = QLabel("Engine not loaded.")
        self.lbl_tts_engine_status.setStyleSheet(f"color: {COLORS['muted']};")
        top_layout.addWidget(self.lbl_tts_engine_status, row, 1, 1, 4)
        row += 1

        top_layout.addWidget(QLabel("Repo ID:"), row, 0)
        self.edit_tts_repo = QLineEdit(str(self.tts_config.get("repo_id", "")))
        top_layout.addWidget(self.edit_tts_repo, row, 1, 1, 2)
        top_layout.addWidget(QLabel("Language:"), row, 3)
        self.cmb_tts_lang = QComboBox()
        for label, code in KOKORO_LANGUAGE_OPTIONS:
            self.cmb_tts_lang.addItem(label, code)
        current_lang = normalize_kokoro_lang_code(self.tts_config.get("lang_code", "a"))
        lang_idx = self.cmb_tts_lang.findData(current_lang)
        self.cmb_tts_lang.setCurrentIndex(lang_idx if lang_idx >= 0 else 0)
        top_layout.addWidget(self.cmb_tts_lang, row, 4)
        row += 1

        top_layout.addWidget(QLabel("Voice:"), row, 0)
        self.edit_tts_voice = QLineEdit(str(self.tts_config.get("voice", "")))
        top_layout.addWidget(self.edit_tts_voice, row, 1, 1, 2)
        top_layout.addWidget(QLabel("Device:"), row, 3)
        self.cmb_tts_device = QComboBox()
        self.cmb_tts_device.addItems(["auto", "cuda", "cpu"])
        current_device = str(self.tts_config.get("device", "auto")).lower()
        idx = self.cmb_tts_device.findText(current_device)
        self.cmb_tts_device.setCurrentIndex(idx if idx >= 0 else 0)
        top_layout.addWidget(self.cmb_tts_device, row, 4)
        row += 1

        top_layout.addWidget(QLabel("Split Pattern:"), row, 0)
        self.edit_tts_split = QLineEdit(str(self.tts_config.get("split_pattern", r"\n+")))
        top_layout.addWidget(self.edit_tts_split, row, 1, 1, 2)
        self.btn_save_tts_config = QPushButton("Save TTS Config")
        top_layout.addWidget(self.btn_save_tts_config, row, 4)
        row += 1

        top_layout.addWidget(QLabel("Playback Speed:"), row, 0)
        self.slider_tts_speed = QSlider(Qt.Orientation.Horizontal)
        self.slider_tts_speed.setRange(50, 200)
        speed_value = int(round(float(self.tts_config.get("speed", 1.0)) * 100))
        self.slider_tts_speed.setValue(max(50, min(200, speed_value)))
        top_layout.addWidget(self.slider_tts_speed, row, 1, 1, 3)
        self.lbl_tts_speed = QLabel("1.00x")
        top_layout.addWidget(self.lbl_tts_speed, row, 4)
        row += 1

        top_layout.addWidget(
            QLabel("Paste text (no character limit):"),
            row,
            0,
            1,
            5,
        )
        row += 1
        self.txt_tts_input = QTextEdit()
        self.txt_tts_input.setPlaceholderText("Paste or type English text here...")
        self.txt_tts_input.setMinimumHeight(260)
        top_layout.addWidget(self.txt_tts_input, row, 0, 1, 5)
        row += 1

        controls = QHBoxLayout()
        self.btn_tts_play = QPushButton("Play")
        self.btn_tts_pause = QPushButton("Pause")
        self.btn_tts_stop = QPushButton("Stop")
        controls.addWidget(self.btn_tts_play)
        controls.addWidget(self.btn_tts_pause)
        controls.addWidget(self.btn_tts_stop)
        controls.addStretch(1)
        top_layout.addLayout(controls, row, 0, 1, 5)
        row += 1

        seek_row = QHBoxLayout()
        seek_row.addWidget(QLabel("Duration:"))
        self.lbl_tts_elapsed = QLabel("00:00")
        seek_row.addWidget(self.lbl_tts_elapsed)
        self.slider_tts_position = QSlider(Qt.Orientation.Horizontal)
        self.slider_tts_position.setRange(0, 0)
        self.slider_tts_position.setEnabled(False)
        seek_row.addWidget(self.slider_tts_position, 1)
        self.lbl_tts_total = QLabel("00:00")
        seek_row.addWidget(self.lbl_tts_total)
        top_layout.addLayout(seek_row, row, 0, 1, 5)
        row += 1

        self.lbl_tts_status = QLabel("Ready. Load Kokoro when needed.")
        self.lbl_tts_status.setStyleSheet(f"color: {COLORS['muted']};")
        top_layout.addWidget(self.lbl_tts_status, row, 0, 1, 5)

        layout.addWidget(top_box)

        if self.tts_backend == "sounddevice":
            self.lbl_tts_status.setText(
                "Using sounddevice playback backend. Load Kokoro when needed."
            )
        elif self.tts_backend == "none":
            self.lbl_tts_status.setText(
                "No playback backend available. Install PySide6 multimedia or sounddevice."
            )
            for widget in [self.btn_tts_play, self.btn_tts_pause, self.btn_tts_stop]:
                widget.setEnabled(False)

        self._update_tts_speed_label(self.slider_tts_speed.value())
        self._set_tts_controls_enabled(False)

    def _bind_signals(self) -> None:
        self.btn_submit_checkin.clicked.connect(self.submit_checkin)
        self.btn_clear_notes.clicked.connect(self.txt_notes.clear)
        self.btn_save_reminder.clicked.connect(self.save_reminder_interval)
        self.btn_clear_past.clicked.connect(self.clear_past_data)

        self.btn_add_task.clicked.connect(self.add_task)
        self.edit_new_task.returnPressed.connect(self.add_task)
        self.task_table.itemChanged.connect(
            lambda item: self.on_collection_item_changed("tasks", item)
        )
        self.task_table.customContextMenuRequested.connect(self.on_task_context_menu)
        self.task_table.cellDoubleClicked.connect(
            lambda _r, _c: self.toggle_selected_checkbox("tasks")
        )
        self.btn_toggle_checkbox.clicked.connect(
            lambda: self.toggle_selected_checkbox("tasks")
        )
        self.btn_mark_done.clicked.connect(
            lambda: self.set_selected_done_state("tasks", True)
        )
        self.btn_mark_undone.clicked.connect(
            lambda: self.set_selected_done_state("tasks", False)
        )
        self.btn_mark_period_done.clicked.connect(
            lambda: self.mark_selected_period_done("tasks")
        )
        self.btn_delete_task.clicked.connect(lambda: self.delete_selected_items("tasks"))
        self.btn_clear_completed.clicked.connect(
            lambda: self.clear_completed_items("tasks")
        )

        self.btn_add_side.clicked.connect(self.add_side_quest)
        self.edit_new_side.returnPressed.connect(self.add_side_quest)
        self.side_table.itemChanged.connect(
            lambda item: self.on_collection_item_changed("side_quests", item)
        )
        self.side_table.cellDoubleClicked.connect(
            lambda _r, _c: self.toggle_selected_checkbox("side_quests")
        )
        self.btn_toggle_side.clicked.connect(
            lambda: self.toggle_selected_checkbox("side_quests")
        )
        self.btn_mark_side_done.clicked.connect(
            lambda: self.set_selected_done_state("side_quests", True)
        )
        self.btn_mark_side_undone.clicked.connect(
            lambda: self.set_selected_done_state("side_quests", False)
        )
        self.btn_mark_side_period_done.clicked.connect(
            lambda: self.mark_selected_period_done("side_quests")
        )
        self.btn_delete_side.clicked.connect(
            lambda: self.delete_selected_items("side_quests")
        )
        self.btn_clear_side_completed.clicked.connect(
            lambda: self.clear_completed_items("side_quests")
        )

        self.btn_add_issue.clicked.connect(self.add_unresolved_item)
        self.edit_new_issue.returnPressed.connect(self.add_unresolved_item)
        self.unresolved_table.itemChanged.connect(
            lambda item: self.on_collection_item_changed("unresolved_items", item)
        )
        self.unresolved_table.cellDoubleClicked.connect(
            lambda _r, _c: self.toggle_selected_checkbox("unresolved_items")
        )
        self.btn_toggle_issue.clicked.connect(
            lambda: self.toggle_selected_checkbox("unresolved_items")
        )
        self.btn_issue_done.clicked.connect(
            lambda: self.set_selected_done_state("unresolved_items", True)
        )
        self.btn_issue_undone.clicked.connect(
            lambda: self.set_selected_done_state("unresolved_items", False)
        )
        self.btn_issue_period_done.clicked.connect(
            lambda: self.mark_selected_period_done("unresolved_items")
        )
        self.btn_delete_issue.clicked.connect(
            lambda: self.delete_selected_items("unresolved_items")
        )
        self.btn_clear_issue_done.clicked.connect(
            lambda: self.clear_completed_items("unresolved_items")
        )

        self.btn_refresh_saved.clicked.connect(self.refresh_saved_entries)
        self.btn_delete_saved.clicked.connect(self.delete_selected_saved_entry)
        self.saved_list.currentRowChanged.connect(self.on_saved_row_changed)

        self.btn_save_profile.clicked.connect(self.save_detailed_profile)
        self.btn_submit_detailed.clicked.connect(self.submit_detailed_entry)
        self.btn_clear_detailed_notes.clicked.connect(self.txt_deep_notes.clear)
        self.btn_refresh_detailed.clicked.connect(self.refresh_detailed_entries)
        self.btn_delete_detailed.clicked.connect(self.delete_selected_detailed_entry)
        self.detailed_list.currentRowChanged.connect(self.on_detailed_row_changed)

        self.btn_load_kokoro.clicked.connect(self.load_kokoro_engine)
        self.btn_save_tts_config.clicked.connect(self.save_tts_settings)
        self.btn_tts_play.clicked.connect(self.play_tts_text)
        self.btn_tts_pause.clicked.connect(self.toggle_pause_tts)
        self.btn_tts_stop.clicked.connect(self.stop_tts)
        self.slider_tts_speed.valueChanged.connect(self._update_tts_speed_label)
        self.slider_tts_position.sliderPressed.connect(self._on_tts_seek_pressed)
        self.slider_tts_position.sliderMoved.connect(self._on_tts_seek_moved)
        self.slider_tts_position.sliderReleased.connect(self._on_tts_seek_released)

    def _bind_tts_signals(self) -> None:
        self.tts_engine_loaded.connect(self._on_tts_engine_loaded)
        self.tts_synth_ready.connect(self._on_tts_synth_ready)
        self.tts_synth_failed.connect(self._on_tts_synth_failed)
        self.tts_status_update.connect(self.lbl_tts_status.setText)
        self.tts_playback_finished.connect(self._on_tts_playback_finished)
        self.tts_playback_failed.connect(self._on_tts_playback_failed)
        if self.tts_player is not None:
            self.tts_player.durationChanged.connect(self._on_qt_tts_duration_changed)
            self.tts_player.positionChanged.connect(self._on_qt_tts_position_changed)
            self.tts_player.playbackStateChanged.connect(self._on_tts_playback_state_changed)
            self.tts_player.errorOccurred.connect(self._on_tts_playback_error)

    def _tracked_tables(self) -> dict[str, QTableWidget]:
        return {
            "tasks": self.task_table,
            "side_quests": self.side_table,
            "unresolved_items": self.unresolved_table,
        }

    def _tracked_splitters(self) -> dict[str, QSplitter]:
        return {
            "command_main": self.command_splitter,
            "command_graphs": self.command_graphs_splitter,
            "command_right": self.command_right_splitter,
            "detailed_main": self.detailed_splitter,
            "saved_main": self.saved_splitter,
        }

    def _bind_ui_state_signals(self) -> None:
        for splitter in self._tracked_splitters().values():
            splitter.splitterMoved.connect(lambda *_args: self._schedule_ui_state_save())
        for table in self._tracked_tables().values():
            table.horizontalHeader().sectionResized.connect(
                lambda *_args: self._schedule_ui_state_save()
            )

    def _restore_ui_state(self) -> None:
        self._restoring_ui_state = True
        try:
            ui_state = self.data["settings"].get("ui_state", {})
            splitter_sizes = ui_state.get("splitter_sizes", {})
            if isinstance(splitter_sizes, dict):
                for key, splitter in self._tracked_splitters().items():
                    sizes = splitter_sizes.get(key)
                    if isinstance(sizes, list) and sizes:
                        safe_sizes = [
                            max(1, int(size))
                            for size in sizes
                            if isinstance(size, (int, float))
                        ]
                        if safe_sizes:
                            splitter.setSizes(safe_sizes)

            table_widths = ui_state.get("table_widths", {})
            if isinstance(table_widths, dict):
                for key, table in self._tracked_tables().items():
                    widths = table_widths.get(key)
                    if isinstance(widths, list):
                        self._apply_table_widths(table, widths)
        finally:
            self._restoring_ui_state = False

    def _table_widths(self, table: QTableWidget) -> list[int]:
        return [max(32, table.columnWidth(column)) for column in range(table.columnCount())]

    def _apply_table_widths(self, table: QTableWidget, widths: list[int]) -> None:
        for column, width in enumerate(widths[: table.columnCount()]):
            if isinstance(width, (int, float)):
                table.setColumnWidth(column, max(32, int(width)))

    def _schedule_ui_state_save(self) -> None:
        if self._restoring_ui_state:
            return
        self._ui_state_save_timer.start()

    def _save_ui_state(self) -> None:
        if self._restoring_ui_state:
            return
        settings = self.data.setdefault("settings", {})
        ui_state = settings.setdefault("ui_state", {})
        ui_state["splitter_sizes"] = {
            key: splitter.sizes() for key, splitter in self._tracked_splitters().items()
        }
        ui_state["table_widths"] = {
            key: self._table_widths(table) for key, table in self._tracked_tables().items()
        }
        save_data(self.data)

    def _set_tts_controls_enabled(self, enabled: bool) -> None:
        playback_available = self.tts_backend in {"qt", "sounddevice"}
        self.btn_tts_play.setEnabled(enabled and self.kokoro_loaded and playback_available)
        self.btn_tts_pause.setEnabled(False)
        self.btn_tts_stop.setEnabled(False)

    def _format_duration_ms(self, value_ms: int) -> str:
        total_seconds = max(0, int(round(value_ms / 1000.0)))
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def _set_tts_duration(self, duration_ms: int) -> None:
        self.tts_duration_ms = max(0, int(duration_ms))
        self.slider_tts_position.blockSignals(True)
        self.slider_tts_position.setRange(0, self.tts_duration_ms)
        self.slider_tts_position.blockSignals(False)
        self.slider_tts_position.setEnabled(self.tts_duration_ms > 0)
        self.lbl_tts_total.setText(self._format_duration_ms(self.tts_duration_ms))
        if self.tts_duration_ms == 0:
            self._set_tts_position_ui(0)

    def _set_tts_position_ui(self, position_ms: int) -> None:
        bounded = max(0, min(int(position_ms), self.tts_duration_ms))
        self.tts_position_ms = bounded
        self.lbl_tts_elapsed.setText(self._format_duration_ms(bounded))
        if not self._tts_slider_dragging:
            self.slider_tts_position.blockSignals(True)
            self.slider_tts_position.setValue(bounded)
            self.slider_tts_position.blockSignals(False)

    def _current_tts_playback_rate(self) -> float:
        return max(0.5, min(2.0, float(self.slider_tts_speed.value()) / 100.0))

    def _update_tts_speed_label(self, value: int) -> None:
        speed = max(0.5, min(2.0, float(value) / 100.0))
        self._tts_playback_rate = speed
        self.lbl_tts_speed.setText(f"{speed:.2f}x")
        if self.tts_player is not None:
            self.tts_player.setPlaybackRate(speed)

    def _current_sounddevice_position_ms(self) -> int:
        if self._tts_audio_sample_rate <= 0:
            return 0
        return int((float(self._tts_audio_position) / float(self._tts_audio_sample_rate)) * 1000.0)

    def _sounddevice_is_playing(self) -> bool:
        return self._tts_stream is not None and bool(self._tts_stream.active)

    def _on_tts_position_timer(self) -> None:
        if self._tts_slider_dragging:
            return
        if self.tts_backend == "sounddevice" and self._tts_audio_buffer is not None:
            self._set_tts_position_ui(self._current_sounddevice_position_ms())

    def _on_tts_seek_pressed(self) -> None:
        if self.tts_duration_ms <= 0:
            return
        self._tts_slider_dragging = True
        self._tts_resume_after_seek = False
        if self.tts_backend == "qt" and self.tts_player is not None:
            if self.tts_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._tts_resume_after_seek = True
                self.tts_player.pause()
        elif self.tts_backend == "sounddevice" and self._sounddevice_is_playing():
            self._tts_resume_after_seek = True
            try:
                self._tts_stream.stop()
            except Exception:
                self._tts_resume_after_seek = False

    def _on_tts_seek_moved(self, value: int) -> None:
        if self.tts_duration_ms <= 0:
            return
        self.lbl_tts_elapsed.setText(self._format_duration_ms(value))

    def _seek_tts_to(self, position_ms: int) -> None:
        target_ms = max(0, min(int(position_ms), self.tts_duration_ms))
        if self.tts_backend == "qt" and self.tts_player is not None:
            self.tts_player.setPosition(target_ms)
            self._set_tts_position_ui(target_ms)
            if self._tts_resume_after_seek:
                self.tts_player.play()
            return

        if self.tts_backend == "sounddevice" and self._tts_audio_buffer is not None:
            with self._tts_playback_lock:
                target_sample = float(
                    (target_ms / 1000.0) * float(self._tts_audio_sample_rate)
                )
                max_sample = max(0.0, float(self._tts_audio_buffer.shape[0]))
                self._tts_audio_position = max(0.0, min(target_sample, max_sample))
                self._tts_stream_finished = False
            self._set_tts_position_ui(target_ms)
            if self._tts_resume_after_seek and self._tts_stream is not None:
                try:
                    self._tts_stream.start()
                except Exception as exc:
                    self._on_tts_playback_failed(str(exc))

    def _on_tts_seek_released(self) -> None:
        if self.tts_duration_ms <= 0:
            self._tts_slider_dragging = False
            return
        target = self.slider_tts_position.value()
        self._tts_slider_dragging = False
        self._seek_tts_to(target)
        self._tts_resume_after_seek = False

    def _stop_sounddevice_stream(self, reset_position: bool) -> None:
        if self._tts_stream is not None:
            try:
                self._tts_stream.stop()
            except Exception:
                pass
            try:
                self._tts_stream.close()
            except Exception:
                pass
        self._tts_stream = None
        self._tts_stream_finished = False
        if reset_position:
            self._tts_audio_position = 0.0

    def _read_wav_for_playback(self, audio_path: str):
        np_module = self.kokoro_np
        if np_module is None:
            raise RuntimeError("NumPy runtime is not available.")
        with wave.open(audio_path, "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            sample_rate = wav_file.getframerate()
            frames = wav_file.readframes(wav_file.getnframes())

        if sample_width != 2:
            raise RuntimeError(f"Unsupported WAV sample width: {sample_width}")

        audio = np_module.frombuffer(frames, dtype=np_module.int16).astype(np_module.float32)
        audio = audio / 32767.0
        if channels > 1:
            audio = audio.reshape(-1, channels)
        else:
            audio = audio.reshape(-1, 1)
        return audio, sample_rate, channels

    def _start_sounddevice_playback(self, audio_path: str, duration_sec: float) -> None:
        if not SOUNDDEVICE_AVAILABLE or sd is None:
            raise RuntimeError("sounddevice is not installed.")
        np_module = self.kokoro_np
        if np_module is None:
            raise RuntimeError("NumPy runtime is not available.")

        audio, sample_rate, channels = self._read_wav_for_playback(audio_path)
        self._stop_sounddevice_stream(reset_position=True)
        self._tts_audio_buffer = audio
        self._tts_audio_sample_rate = sample_rate
        self._tts_audio_channels = channels
        self._tts_audio_position = 0.0
        self._tts_playback_rate = self._current_tts_playback_rate()
        self._tts_stream_finished = False
        self._set_tts_duration(int(duration_sec * 1000.0))
        self._set_tts_position_ui(0)

        def callback(outdata, frames, _time_info, status) -> None:
            if status:
                self.tts_playback_failed.emit(str(status))
            with self._tts_playback_lock:
                if self._tts_audio_buffer is None:
                    outdata.fill(0)
                    raise sd.CallbackStop()

                outdata.fill(0)
                total_samples = int(self._tts_audio_buffer.shape[0])
                if total_samples <= 0:
                    raise sd.CallbackStop()

                start = float(self._tts_audio_position)
                rate = max(0.5, min(2.0, float(self._tts_playback_rate)))
                positions = start + (np_module.arange(frames, dtype=np_module.float64) * rate)
                valid_mask = positions < float(total_samples)
                valid_count = int(valid_mask.sum())

                if valid_count > 0:
                    positions = positions[:valid_count]
                    left = np_module.floor(positions).astype(np_module.int64)
                    right = np_module.minimum(left + 1, total_samples - 1)
                    frac = (positions - left).astype(np_module.float32).reshape(-1, 1)
                    left_chunk = self._tts_audio_buffer[left]
                    right_chunk = self._tts_audio_buffer[right]
                    chunk = (left_chunk * (1.0 - frac)) + (right_chunk * frac)
                    outdata[:valid_count, : self._tts_audio_channels] = chunk.astype(
                        np_module.float32, copy=False
                    )
                    self._tts_audio_position = float(positions[-1] + rate)
                else:
                    self._tts_audio_position = float(total_samples)

                if self._tts_audio_position >= float(total_samples):
                    if not self._tts_stream_finished:
                        self._tts_stream_finished = True
                        self.tts_playback_finished.emit()
                    raise sd.CallbackStop()

        try:
            self._tts_stream = sd.OutputStream(
                samplerate=self._tts_audio_sample_rate,
                channels=self._tts_audio_channels,
                dtype="float32",
                callback=callback,
            )
            self._tts_stream.start()
        except Exception as exc:
            self._stop_sounddevice_stream(reset_position=True)
            raise RuntimeError(f"sounddevice playback failed: {exc}") from exc

        self.btn_tts_pause.setText("Pause")
        self.btn_tts_pause.setEnabled(True)
        self.btn_tts_stop.setEnabled(True)
        self.lbl_tts_status.setText(
            f"Playing audio ({duration_sec:.1f}s source) via sounddevice at {self._tts_playback_rate:.2f}x."
        )

    def _resolve_kokoro_device(self, requested: str) -> tuple[str, str]:
        requested_norm = (requested or "auto").strip().lower()
        if requested_norm == "cpu":
            return "cpu", "CPU explicitly selected in the TTS config."
        torch_error = ""
        if requested_norm == "cuda":
            try:
                import torch  # type: ignore

                if torch.cuda.is_available():
                    return "cuda", "CUDA explicitly selected in the TTS config."
            except Exception as exc:
                torch_error = str(exc)
            fallback = "CUDA was requested, but torch.cuda.is_available() is False."
            if torch_error:
                fallback = f"CUDA was requested, but PyTorch CUDA could not be used: {torch_error}"
            return "cpu", fallback
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                return "cuda", "Auto selected CUDA."
            return "cpu", "Auto selected CPU because CUDA is unavailable."
        except Exception as exc:
            return "cpu", f"Auto selected CPU because PyTorch CUDA probing failed: {exc}"

    def _cleanup_tts_temp_audio(self) -> None:
        if self._tts_temp_audio_path is None:
            return
        try:
            self._tts_temp_audio_path.unlink(missing_ok=True)
        except OSError:
            pass
        self._tts_temp_audio_path = None

    def _reset_kokoro_engine(self) -> None:
        self.stop_tts()
        self.kokoro_pipeline = None
        self.kokoro_np = None
        self.kokoro_loaded = False
        self.kokoro_requested_device = str(self.tts_config.get("device", "auto")).strip().lower()
        self.kokoro_effective_device = "not-loaded"
        self.kokoro_loaded_repo_id = ""
        self.kokoro_loaded_lang_code = ""
        self._set_tts_controls_enabled(False)

    def save_tts_settings(self) -> None:
        config = dict(self.tts_config)
        config["repo_id"] = self.edit_tts_repo.text().strip() or default_tts_config()["repo_id"]
        config["lang_code"] = normalize_kokoro_lang_code(self.cmb_tts_lang.currentData() or "a")
        config["voice"] = self.edit_tts_voice.text().strip() or default_tts_config()["voice"]
        config["split_pattern"] = (
            self.edit_tts_split.text().strip() or default_tts_config()["split_pattern"]
        )
        config["device"] = self.cmb_tts_device.currentText().strip().lower() or "auto"
        config["speed"] = max(0.5, min(2.0, self.slider_tts_speed.value() / 100.0))
        save_tts_config(config)
        self.tts_config = load_tts_config()
        self.lbl_tts_status.setText(f"TTS config saved to: {TTS_CONFIG_FILE}")

    def load_kokoro_engine(self) -> None:
        if self._tts_load_thread is not None and self._tts_load_thread.is_alive():
            self.lbl_tts_engine_status.setText("Kokoro is currently loading...")
            return

        self.save_tts_settings()
        repo_id = str(self.tts_config.get("repo_id", default_tts_config()["repo_id"])).strip()
        lang_code = normalize_kokoro_lang_code(self.tts_config.get("lang_code", "a"))
        if (
            self.kokoro_loaded
            and repo_id == self.kokoro_loaded_repo_id
            and lang_code == self.kokoro_loaded_lang_code
        ):
            self.lbl_tts_engine_status.setText("Engine already loaded for this language.")
            self._set_tts_controls_enabled(True)
            return
        if self.kokoro_loaded:
            self._reset_kokoro_engine()
        if _is_huggingface_repo_cached(repo_id):
            self.lbl_tts_engine_status.setText("Loading Kokoro model from local cache...")
            self.lbl_tts_status.setText(f"Loading model from local cache: {repo_id} ({lang_code})")
        else:
            self.lbl_tts_engine_status.setText("Downloading Kokoro model files...")
            self.lbl_tts_status.setText(f"Downloading model files for first use: {repo_id} ({lang_code})")
        self.btn_load_kokoro.setEnabled(False)

        self._tts_load_thread = threading.Thread(
            target=self._load_kokoro_engine_worker,
            daemon=True,
        )
        self._tts_load_thread.start()

    def _load_kokoro_engine_worker(self) -> None:
        try:
            import importlib

            np_module = importlib.import_module("numpy")
            kokoro_module = importlib.import_module("kokoro")
            pipeline_class = getattr(kokoro_module, "KPipeline")
            if pipeline_class is None:
                raise RuntimeError("KPipeline not found in kokoro package.")

            repo_id = str(self.tts_config.get("repo_id", default_tts_config()["repo_id"]))
            lang_code = normalize_kokoro_lang_code(self.tts_config.get("lang_code", "a"))
            pipeline_lang_code = register_extra_kokoro_espeak_language(lang_code)
            requested_device = str(self.tts_config.get("device", "auto")).strip().lower() or "auto"
            device, device_note = self._resolve_kokoro_device(requested_device)

            pipeline = pipeline_class(
                lang_code=pipeline_lang_code,
                repo_id=repo_id,
                device=device,
            )

            self.kokoro_np = np_module
            self.kokoro_pipeline = pipeline
            self.kokoro_loaded = True
            self.kokoro_requested_device = requested_device
            self.kokoro_effective_device = device
            self.kokoro_loaded_repo_id = repo_id
            self.kokoro_loaded_lang_code = lang_code
            message = (
                f"Kokoro loaded (repo={repo_id}, lang={lang_code}, requested={requested_device}, using={device})."
            )
            if device_note:
                message = f"{message} {device_note}"
            self.tts_engine_loaded.emit(
                True,
                message,
            )
        except Exception as exc:
            self.tts_engine_loaded.emit(False, f"Failed to load Kokoro: {exc}")

    def _on_tts_engine_loaded(self, ok: bool, message: str) -> None:
        self.btn_load_kokoro.setEnabled(True)
        self.lbl_tts_engine_status.setText(message)
        self._set_tts_controls_enabled(ok)
        if ok:
            if self.tts_backend in {"qt", "sounddevice"}:
                self.lbl_tts_status.setText("Kokoro ready. Paste text and press Play.")
            else:
                self.lbl_tts_status.setText(
                    "Kokoro loaded, but no playback backend is available."
                )
        else:
            self.lbl_tts_status.setText("Kokoro load failed. Check dependencies and retry.")

    def _on_qt_tts_duration_changed(self, duration: int) -> None:
        self._set_tts_duration(duration)

    def _on_qt_tts_position_changed(self, position: int) -> None:
        self._set_tts_position_ui(position)

    def play_tts_text(self) -> None:
        if self.tts_backend not in {"qt", "sounddevice"}:
            QMessageBox.warning(
                self,
                "Playback Unavailable",
                "No playback backend is available in this environment.",
            )
            return
        if not self.kokoro_loaded or self.kokoro_pipeline is None:
            QMessageBox.warning(
                self,
                "Engine Not Loaded",
                "Load Kokoro first from this tab.",
            )
            return

        text = self.txt_tts_input.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, "Missing Text", "Paste text first.")
            return

        if self._tts_synth_thread is not None and self._tts_synth_thread.is_alive():
            self.lbl_tts_status.setText("Synthesis in progress. Please wait.")
            return

        self.save_tts_settings()
        self._tts_cancel_event.clear()
        self.btn_tts_play.setEnabled(False)
        self.lbl_tts_status.setText("Synthesizing speech...")

        self._tts_synth_thread = threading.Thread(
            target=self._synthesize_tts_worker,
            args=(text,),
            daemon=True,
        )
        self._tts_synth_thread.start()

    def _synthesize_tts_worker(self, text: str) -> None:
        try:
            if self.kokoro_pipeline is None or self.kokoro_np is None:
                raise RuntimeError("Kokoro engine is not loaded.")

            voice = str(self.tts_config.get("voice", default_tts_config()["voice"])).strip()
            split_pattern = str(
                self.tts_config.get("split_pattern", default_tts_config()["split_pattern"])
            ).strip() or default_tts_config()["split_pattern"]

            chunks = []
            for result in self.kokoro_pipeline(
                text=text,
                voice=voice,
                speed=1.0,
                split_pattern=split_pattern,
            ):
                if self._tts_cancel_event.is_set():
                    return
                chunk_audio = result.audio
                if chunk_audio is None:
                    continue
                if hasattr(chunk_audio, "detach"):
                    chunk_np = chunk_audio.detach().cpu().numpy().astype(self.kokoro_np.float32)
                else:
                    chunk_np = self.kokoro_np.asarray(chunk_audio, dtype=self.kokoro_np.float32)
                chunks.append(chunk_np)

            if not chunks:
                raise RuntimeError("Kokoro returned no audio chunks.")

            audio = self.kokoro_np.concatenate(chunks).astype(self.kokoro_np.float32)
            output_path = self._write_wav_file(audio, sample_rate=24000)
            duration_sec = float(audio.shape[0]) / 24000.0
            self.tts_synth_ready.emit(str(output_path), duration_sec)
        except Exception as exc:
            self.tts_synth_failed.emit(f"Synthesis failed: {exc}")

    def _write_wav_file(self, audio, sample_rate: int) -> Path:
        np_module = self.kokoro_np
        if np_module is None:
            raise RuntimeError("NumPy runtime is not available.")
        clipped = np_module.clip(audio, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype(np_module.int16)

        ensure_user_data_files()
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".wav",
            dir=str(DATA_DIR),
        ) as tmp:
            temp_path = Path(tmp.name)

        with wave.open(str(temp_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(sample_rate)
            wav_file.writeframes(pcm16.tobytes())
        return temp_path

    def _on_tts_synth_ready(self, audio_path: str, duration_sec: float) -> None:
        self.btn_tts_play.setEnabled(True)
        self._cleanup_tts_temp_audio()
        self._tts_temp_audio_path = Path(audio_path)
        self._set_tts_duration(int(duration_sec * 1000.0))
        self._set_tts_position_ui(0)
        if self.tts_backend == "qt" and self.tts_player is not None:
            self.tts_player.setSource(QUrl.fromLocalFile(audio_path))
            self.tts_player.setPlaybackRate(self._current_tts_playback_rate())
            self.tts_player.play()
            self.lbl_tts_status.setText(
                f"Playing audio ({duration_sec:.1f}s source) at {self._current_tts_playback_rate():.2f}x."
            )
            return
        if self.tts_backend == "sounddevice":
            try:
                self._start_sounddevice_playback(audio_path, duration_sec)
            except Exception as exc:
                self._on_tts_synth_failed(str(exc))
            return
        self._on_tts_synth_failed("No playback backend is available.")

    def _on_tts_synth_failed(self, message: str) -> None:
        self.btn_tts_play.setEnabled(True)
        self.lbl_tts_status.setText(message)
        QMessageBox.warning(self, "Kokoro TTS Error", message)

    def toggle_pause_tts(self) -> None:
        if self.tts_backend == "sounddevice":
            if self._tts_stream is None:
                return
            try:
                if self._tts_stream.active:
                    self._tts_stream.stop()
                    self.btn_tts_pause.setText("Resume")
                    self.lbl_tts_status.setText("Paused.")
                else:
                    self._tts_stream.start()
                    self.btn_tts_pause.setText("Pause")
                    self.lbl_tts_status.setText("Resumed.")
            except Exception as exc:
                self._on_tts_playback_failed(str(exc))
            return
        if self.tts_player is None:
            return
        state = self.tts_player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.tts_player.pause()
            self.btn_tts_pause.setText("Resume")
            self.lbl_tts_status.setText("Paused.")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.tts_player.play()
            self.btn_tts_pause.setText("Pause")
            self.lbl_tts_status.setText("Resumed.")

    def stop_tts(self) -> None:
        self._tts_cancel_event.set()
        if self.tts_backend == "sounddevice":
            self._stop_sounddevice_stream(reset_position=True)
            if self._tts_audio_buffer is not None:
                self._set_tts_position_ui(0)
        if self.tts_player is not None:
            self.tts_player.stop()
        self._set_tts_position_ui(0)
        self.btn_tts_pause.setText("Pause")
        self.btn_tts_pause.setEnabled(False)
        self.btn_tts_stop.setEnabled(False)
        self.btn_tts_play.setEnabled(True)
        self.lbl_tts_status.setText("Stopped.")

    def _on_tts_playback_state_changed(self, state) -> None:
        if self.tts_player is None:
            return
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_tts_pause.setText("Pause")
            self.btn_tts_pause.setEnabled(True)
            self.btn_tts_stop.setEnabled(True)
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.btn_tts_pause.setText("Resume")
            self.btn_tts_pause.setEnabled(True)
            self.btn_tts_stop.setEnabled(True)
        else:
            self.btn_tts_pause.setText("Pause")
            self.btn_tts_pause.setEnabled(False)
            self.btn_tts_stop.setEnabled(False)

    def _on_tts_playback_error(self, *_args) -> None:
        if self.tts_player is None:
            return
        self.lbl_tts_status.setText(f"Playback error: {self.tts_player.errorString()}")

    def _on_tts_playback_finished(self) -> None:
        if self.tts_backend == "sounddevice":
            self._stop_sounddevice_stream(reset_position=True)
        self._set_tts_position_ui(self.tts_duration_ms)
        self.btn_tts_pause.setText("Pause")
        self.btn_tts_pause.setEnabled(False)
        self.btn_tts_stop.setEnabled(False)
        self.btn_tts_play.setEnabled(True)
        self.lbl_tts_status.setText("Playback finished.")

    def _on_tts_playback_failed(self, message: str) -> None:
        self.stop_tts()
        self.lbl_tts_status.setText(f"Playback error: {message}")

    def _collection_label(self, collection_key: str, plural: bool = False) -> str:
        if collection_key == "side_quests":
            return "side quests" if plural else "side quest"
        if collection_key == "unresolved_items":
            return "unresolved items" if plural else "unresolved item"
        return "missions" if plural else "mission"

    def _collection_for(self, collection_key: str) -> list[dict]:
        return self.data[collection_key]

    def _table_for(self, collection_key: str) -> QTableWidget:
        if collection_key == "side_quests":
            return self.side_table
        if collection_key == "unresolved_items":
            return self.unresolved_table
        return self.task_table

    def _is_table_loading(self, collection_key: str) -> bool:
        if collection_key == "side_quests":
            return self._loading_side_table
        if collection_key == "unresolved_items":
            return self._loading_unresolved_table
        return self._loading_task_table

    def _set_table_loading(self, collection_key: str, value: bool) -> None:
        if collection_key == "side_quests":
            self._loading_side_table = value
        elif collection_key == "unresolved_items":
            self._loading_unresolved_table = value
        else:
            self._loading_task_table = value

    def _get_next_item_id(self, collection_key: str) -> int:
        items = self._collection_for(collection_key)
        if not items:
            return 1
        return max(int(item.get("id", 0)) for item in items) + 1

    def _get_next_checkin_id(self) -> int:
        entries = self.data["questionnaire"].get("entries", [])
        if not entries:
            return 1
        return max(int(entry.get("id", 0)) for entry in entries) + 1

    def _detailed_data(self) -> dict:
        return self.data["detailed_psych"]

    def _detailed_profile(self) -> dict:
        return self._detailed_data()["profile"]

    def _detailed_entries(self) -> list[dict]:
        return self._detailed_data()["entries"]

    def _get_next_detailed_id(self) -> int:
        entries = self._detailed_entries()
        if not entries:
            return 1
        return max(int(entry.get("id", 0)) for entry in entries) + 1

    def _new_frequency_combo(self) -> QComboBox:
        combo = QComboBox()
        combo.addItems(
            [
                "0 - Never",
                "1 - Rarely",
                "2 - Sometimes",
                "3 - Often",
                "4 - Very Often",
            ]
        )
        combo.setCurrentIndex(0)
        return combo

    def _set_frequency_combo(self, combo: QComboBox, score: int) -> None:
        combo.setCurrentIndex(max(0, min(4, int(score))))

    def _get_frequency_score(self, combo: QComboBox) -> int:
        return int(combo.currentIndex())

    def _next_order(self, collection_key: str) -> int:
        items = self._collection_for(collection_key)
        if not items:
            return 1
        pending_orders = [
            safe_int(item.get("order", 0), 0)
            for item in items
            if not bool(item.get("done", False))
        ]
        return max(pending_orders, default=0) + 1

    def _order_sort_key(self, item: dict) -> tuple[int, int]:
        return (
            safe_int(item.get("order", 999999), 999999),
            safe_int(item.get("id", 0), 0),
        )

    def _reindex_collection_orders(self, collection_key: str) -> bool:
        items = self._collection_for(collection_key)
        pending = [item for item in items if not bool(item.get("done", False))]
        pending.sort(key=self._order_sort_key)

        changed = False
        for next_order, item in enumerate(pending, start=1):
            if safe_int(item.get("order", next_order), next_order) != next_order:
                item["order"] = next_order
                changed = True

        for item in items:
            if bool(item.get("done", False)) and safe_int(item.get("order", 0), 0) != 0:
                item["order"] = 0
                changed = True

        return changed

    def _sorted_items(self, collection_key: str) -> list[dict]:
        return sorted(
            self._collection_for(collection_key),
            key=lambda item: (
                bool(item.get("done", False)),
                int(item.get("order", 999999)),
                int(item.get("id", 0)),
            ),
        )

    def _find_item(self, collection_key: str, item_id: int) -> dict | None:
        for item in self._collection_for(collection_key):
            if int(item.get("id", -1)) == item_id:
                return item
        return None

    def _selected_item_ids(self, collection_key: str) -> list[int]:
        table = self._table_for(collection_key)
        rows = sorted({index.row() for index in table.selectedIndexes()})
        ids: list[int] = []
        for row in rows:
            item = table.item(row, COL_CHECK)
            if item is None:
                continue
            item_id = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(item_id, int):
                ids.append(item_id)
        return ids

    def _period_value(self, item: dict) -> int:
        return max(1, safe_int(item.get("period_value", 1), 1))

    def _times_done_value(self, item: dict) -> int:
        return max(0, safe_int(item.get("times_done", 0), 0))

    def _is_periodic_item(self, item: dict) -> bool:
        unit = normalize_period_unit(item.get("period_unit", "time"))
        value = self._period_value(item)
        if unit in {"min", "hrs", "day", "forever"}:
            return True
        return value > 1

    def _increment_times_done(self, item: dict, amount: int = 1) -> None:
        increment = max(0, int(amount))
        item["times_done"] = self._times_done_value(item) + increment

    def _set_item_priority(self, collection_key: str, item_id: int, priority: str) -> None:
        if self._is_table_loading(collection_key):
            return
        if priority not in PRIORITY_LEVELS:
            return
        item = self._find_item(collection_key, item_id)
        if item is None:
            return
        if str(item.get("priority", "")) == priority:
            return
        item["priority"] = priority
        save_data(self.data)
        self.refresh_all()

    def _set_item_period(
        self,
        collection_key: str,
        item_id: int,
        period_value: int,
        period_unit: str,
    ) -> None:
        if self._is_table_loading(collection_key):
            return
        target = self._find_item(collection_key, item_id)
        if target is None:
            return
        value = max(1, int(period_value))
        unit = normalize_period_unit(period_unit)
        changed = False
        if self._period_value(target) != value:
            target["period_value"] = value
            changed = True
        if normalize_period_unit(target.get("period_unit", "time")) != unit:
            target["period_unit"] = unit
            changed = True
        if not changed:
            return
        save_data(self.data)

    def _set_item_times_done(self, collection_key: str, item_id: int, times_done: int) -> None:
        if self._is_table_loading(collection_key):
            return
        target = self._find_item(collection_key, item_id)
        if target is None:
            return
        value = max(0, int(times_done))
        if self._times_done_value(target) == value:
            return
        target["times_done"] = value
        save_data(self.data)

    def _mark_period_done_single(self, collection_key: str, item_id: int) -> None:
        target = self._find_item(collection_key, item_id)
        if target is None or not self._is_periodic_item(target):
            return
        self._increment_times_done(target, 1)
        save_data(self.data)
        self.refresh_all()

    def mark_selected_period_done(self, collection_key: str) -> None:
        ids = self._selected_item_ids(collection_key)
        if not ids:
            label = self._collection_label(collection_key, plural=True)
            QMessageBox.warning(self, "No Selection", f"Select one or more {label} first.")
            return

        changed = 0
        for item_id in ids:
            target = self._find_item(collection_key, item_id)
            if target is None or not self._is_periodic_item(target):
                continue
            self._increment_times_done(target, 1)
            changed += 1

        if changed <= 0:
            QMessageBox.information(
                self,
                "No Recurring Tasks",
                "Selected rows are one-time tasks. Use the checkbox when the task is fully done.",
            )
            return

        save_data(self.data)
        self.refresh_all()

    def _set_item_order(self, collection_key: str, item_id: int, order: int) -> None:
        if self._is_table_loading(collection_key):
            return
        if order < 1:
            return

        target_item = self._find_item(collection_key, item_id)
        if target_item is None or bool(target_item.get("done", False)):
            return

        ordered_items = sorted(
            [item for item in self._collection_for(collection_key) if not bool(item.get("done", False))],
            key=self._order_sort_key,
        )
        if not ordered_items:
            return

        current_index = -1
        for index, item in enumerate(ordered_items):
            if safe_int(item.get("id", -1), -1) == item_id:
                current_index = index
                break
        if current_index < 0:
            return

        target_index = max(0, min(len(ordered_items) - 1, int(order) - 1))
        moving_item = ordered_items.pop(current_index)
        ordered_items.insert(target_index, moving_item)

        changed = False
        for next_order, item in enumerate(ordered_items, start=1):
            if safe_int(item.get("order", next_order), next_order) != next_order:
                item["order"] = next_order
                changed = True
        changed = self._reindex_collection_orders(collection_key) or changed
        if not changed:
            return

        save_data(self.data)
        self.refresh_all()

    def _priority_combo_cell(
        self, collection_key: str, item_id: int, current_priority: str
    ) -> QComboBox:
        combo = QComboBox()
        combo.addItems(list(PRIORITY_LEVELS))
        combo.setCurrentText(current_priority)
        combo.currentTextChanged.connect(
            lambda text, key=collection_key, row_id=item_id: self._set_item_priority(
                key, row_id, text
            )
        )
        return combo

    def _order_combo_cell(
        self, collection_key: str, item_id: int, current_order: int
    ) -> QComboBox:
        combo = QComboBox()
        max_order = max(
            1,
            sum(1 for item in self._collection_for(collection_key) if not bool(item.get("done", False))),
        )
        combo.addItems([str(i) for i in range(1, max_order + 1)])
        combo.setCurrentText(str(max(1, min(int(current_order), max_order))))
        combo.currentTextChanged.connect(
            lambda text, key=collection_key, row_id=item_id: self._set_item_order(
                key, row_id, safe_int(text, 1)
            )
        )
        return combo

    def _period_cell(
        self,
        collection_key: str,
        item_id: int,
        period_value: int,
        period_unit: str,
    ) -> QWidget:
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(4)

        spin = QSpinBox()
        spin.setRange(1, 999999)
        spin.setValue(max(1, int(period_value)))
        spin.setFixedWidth(68)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)

        unit_combo = QComboBox()
        unit_combo.addItems([label for label, _value in PERIOD_UNIT_OPTIONS])
        unit_combo.setCurrentText(period_unit_label(period_unit))
        unit_combo.setFixedWidth(96)

        def commit() -> None:
            self._set_item_period(
                collection_key,
                item_id,
                spin.value(),
                period_unit_from_label(unit_combo.currentText()),
            )

        spin.valueChanged.connect(lambda _v: commit())
        unit_combo.currentTextChanged.connect(lambda _text: commit())

        holder_layout.addWidget(spin)
        holder_layout.addWidget(unit_combo)
        holder_layout.addStretch(1)
        return holder

    def _times_done_cell(self, collection_key: str, item_id: int, times_done: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(0, 999999)
        spin.setValue(max(0, int(times_done)))
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.valueChanged.connect(
            lambda value, key=collection_key, row_id=item_id: self._set_item_times_done(
                key, row_id, int(value)
            )
        )
        return spin

    def _period_done_button_cell(
        self, collection_key: str, item_id: int, is_periodic: bool
    ) -> QPushButton:
        btn = QPushButton("Done")
        btn.setEnabled(is_periodic)
        if is_periodic:
            btn.setToolTip(
                "Record one completed cycle. This increases Times Done by 1 and keeps the task active."
            )
        else:
            btn.setToolTip("This is a one-time task. Use the checkbox when it is fully done.")
        btn.clicked.connect(
            lambda _checked=False, key=collection_key, row_id=item_id: self._mark_period_done_single(
                key, row_id
            )
        )
        return btn

    def _refresh_collection_table(self, collection_key: str) -> None:
        table = self._table_for(collection_key)
        self._set_table_loading(collection_key, True)
        table.setRowCount(0)

        for row, item in enumerate(self._sorted_items(collection_key)):
            table.insertRow(row)
            item_id = int(item.get("id", 0))
            done = bool(item.get("done", False))
            order = int(item.get("order", row + 1))
            priority = str(item.get("priority", "Medium"))
            period_value = self._period_value(item)
            period_unit = normalize_period_unit(item.get("period_unit", "time"))
            times_done = self._times_done_value(item)
            is_periodic = self._is_periodic_item(item)

            check_item = QTableWidgetItem()
            check_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            check_item.setCheckState(
                Qt.CheckState.Checked if done else Qt.CheckState.Unchecked
            )
            check_item.setData(Qt.ItemDataRole.UserRole, item_id)

            title_item = QTableWidgetItem(str(item.get("title", "")))
            title_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsEditable
            )
            title_item.setData(Qt.ItemDataRole.UserRole, item_id)

            created_item = QTableWidgetItem(
                normalize_datetime_text(item.get("created_at", ""))
            )
            created_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            created_item.setData(Qt.ItemDataRole.UserRole, item_id)

            if done:
                for base_item in [check_item, title_item, created_item]:
                    base_item.setForeground(QColor(COLORS["muted"]))

            table.setItem(row, COL_CHECK, check_item)
            if done:
                order_item = QTableWidgetItem("")
                order_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                order_item.setData(Qt.ItemDataRole.UserRole, item_id)
                order_item.setForeground(QColor(COLORS["muted"]))
                table.setItem(row, COL_ORDER, order_item)
            else:
                table.setCellWidget(
                    row, COL_ORDER, self._order_combo_cell(collection_key, item_id, order)
                )
            table.setCellWidget(
                row, COL_PRIORITY, self._priority_combo_cell(collection_key, item_id, priority)
            )
            table.setItem(row, COL_TITLE, title_item)
            table.setCellWidget(
                row,
                COL_PERIOD,
                self._period_cell(collection_key, item_id, period_value, period_unit),
            )
            table.setCellWidget(
                row,
                COL_TIMES_DONE,
                self._times_done_cell(collection_key, item_id, times_done),
            )
            table.setCellWidget(
                row,
                COL_PERIOD_DONE,
                self._period_done_button_cell(collection_key, item_id, is_periodic),
            )
            table.setItem(row, COL_CREATED, created_item)

        # Keep left-side control columns visible after repopulating rows.
        table.horizontalScrollBar().setValue(0)
        self._set_table_loading(collection_key, False)

    def add_task(self) -> None:
        self._add_collection_item(
            collection_key="tasks",
            title=self.edit_new_task.text().strip(),
            priority=self.cmb_task_priority.currentText(),
        )
        self.edit_new_task.clear()
        self.cmb_task_priority.setCurrentText("Medium")

    def add_side_quest(self) -> None:
        self._add_collection_item(
            collection_key="side_quests",
            title=self.edit_new_side.text().strip(),
            priority=self.cmb_side_priority.currentText(),
        )
        self.edit_new_side.clear()
        self.cmb_side_priority.setCurrentText("Medium")

    def add_unresolved_item(self) -> None:
        self._add_collection_item(
            collection_key="unresolved_items",
            title=self.edit_new_issue.text().strip(),
            priority=self.cmb_issue_priority.currentText(),
        )
        self.edit_new_issue.clear()
        self.cmb_issue_priority.setCurrentText("Medium")

    def _add_collection_item(self, collection_key: str, title: str, priority: str) -> None:
        if not title:
            label = self._collection_label(collection_key)
            QMessageBox.warning(self, "Missing Item", f"Enter a {label} before adding.")
            return

        if priority not in PRIORITY_LEVELS:
            priority = "Medium"

        if collection_key == "side_quests":
            next_id = self.next_side_quest_id
        elif collection_key == "unresolved_items":
            next_id = self.next_unresolved_id
        else:
            next_id = self.next_task_id

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._collection_for(collection_key).append(
            {
                "id": next_id,
                "title": title,
                "priority": priority,
                "order": self._next_order(collection_key),
                "done": False,
                "created_at": now,
                "completed_at": None,
                "period_value": 1,
                "period_unit": "time",
                "times_done": 0,
            }
        )

        if collection_key == "side_quests":
            self.next_side_quest_id += 1
        elif collection_key == "unresolved_items":
            self.next_unresolved_id += 1
        else:
            self.next_task_id += 1

        save_data(self.data)
        self.refresh_all()

    def on_collection_item_changed(
        self, collection_key: str, item: QTableWidgetItem
    ) -> None:
        if self._is_table_loading(collection_key):
            return

        item_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(item_id, int):
            return
        target = self._find_item(collection_key, item_id)
        if target is None:
            return

        if item.column() == COL_CHECK:
            was_done = bool(target.get("done", False))
            done = item.checkState() == Qt.CheckState.Checked
            target["done"] = done
            target["completed_at"] = (
                datetime.now().isoformat(timespec="seconds") if done else None
            )
            if done and not was_done:
                self._increment_times_done(target, 1)
            if done:
                target["order"] = 0
            elif was_done:
                target["order"] = self._next_order(collection_key)
            self._reindex_collection_orders(collection_key)
        elif item.column() == COL_TITLE:
            title = item.text().strip()
            if not title:
                self._set_table_loading(collection_key, True)
                item.setText(str(target.get("title", "")))
                self._set_table_loading(collection_key, False)
                return
            if title == str(target.get("title", "")):
                return
            target["title"] = title
        else:
            return

        save_data(self.data)
        self.refresh_all()

    def on_task_context_menu(self, position) -> None:
        item = self.task_table.itemAt(position)
        if item is None or item.column() != COL_TITLE:
            return

        row = item.row()
        self.task_table.selectRow(row)
        menu = QMenu(self)
        edit_action = menu.addAction("Edit Mission")
        selected = menu.exec(self.task_table.viewport().mapToGlobal(position))
        if selected != edit_action:
            return

        title_item = self.task_table.item(row, COL_TITLE)
        if title_item is not None:
            self.task_table.editItem(title_item)

    def toggle_selected_checkbox(self, collection_key: str) -> None:
        ids = self._selected_item_ids(collection_key)
        if not ids:
            label = self._collection_label(collection_key, plural=True)
            QMessageBox.warning(self, "No Selection", f"Select one or more {label} first.")
            return
        for item_id in ids:
            target = self._find_item(collection_key, item_id)
            if target is None:
                continue
            was_done = bool(target.get("done", False))
            new_state = not bool(target.get("done", False))
            target["done"] = new_state
            target["completed_at"] = (
                datetime.now().isoformat(timespec="seconds") if new_state else None
            )
            if new_state and not was_done:
                self._increment_times_done(target, 1)
            if new_state:
                target["order"] = 0
            else:
                target["order"] = self._next_order(collection_key)
        self._reindex_collection_orders(collection_key)
        save_data(self.data)
        self.refresh_all()

    def set_selected_done_state(self, collection_key: str, done: bool) -> None:
        ids = self._selected_item_ids(collection_key)
        if not ids:
            label = self._collection_label(collection_key, plural=True)
            QMessageBox.warning(self, "No Selection", f"Select one or more {label} first.")
            return

        for item_id in ids:
            target = self._find_item(collection_key, item_id)
            if target is None:
                continue
            was_done = bool(target.get("done", False))
            target["done"] = done
            target["completed_at"] = (
                datetime.now().isoformat(timespec="seconds") if done else None
            )
            if done and not was_done:
                self._increment_times_done(target, 1)
            if done:
                target["order"] = 0
            else:
                target["order"] = self._next_order(collection_key)
        self._reindex_collection_orders(collection_key)
        save_data(self.data)
        self.refresh_all()

    def delete_selected_items(self, collection_key: str) -> None:
        ids = set(self._selected_item_ids(collection_key))
        if not ids:
            label = self._collection_label(collection_key, plural=True)
            QMessageBox.warning(self, "No Selection", f"Select one or more {label} first.")
            return

        self.data[collection_key] = [
            item for item in self._collection_for(collection_key) if int(item.get("id", -1)) not in ids
        ]
        self._reindex_collection_orders(collection_key)
        save_data(self.data)
        self.refresh_all()

    def clear_completed_items(self, collection_key: str) -> None:
        completed = [item for item in self._collection_for(collection_key) if item.get("done")]
        if not completed:
            return

        label = self._collection_label(collection_key, plural=True)
        confirm = QMessageBox.question(
            self,
            "Clear Completed",
            f"Delete {len(completed)} completed {label}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.data[collection_key] = [item for item in self._collection_for(collection_key) if not item.get("done")]
        self._reindex_collection_orders(collection_key)
        save_data(self.data)
        self.refresh_all()

    def save_reminder_interval(self) -> None:
        minutes = int(self.reminder_spin.value())
        self.data["settings"]["reminder_minutes"] = max(1, minutes)
        save_data(self.data)
        self.next_reminder_at = datetime.now() + timedelta(minutes=max(1, minutes))
        QMessageBox.information(self, "Saved", "Reminder interval updated.")

    def clear_past_data(self) -> None:
        confirm = QMessageBox.question(
            self,
            "Clear Past Data",
            "Delete all saved missions, side quests, unresolved items, check-ins, and detailed psychology entries?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.data = default_data()
        self.methods_db = load_methods_db()
        self.next_task_id = 1
        self.next_side_quest_id = 1
        self.next_unresolved_id = 1
        self.next_checkin_id = 1
        self.next_detailed_id = 1

        self.reminder_spin.setValue(int(self.data["settings"].get("reminder_minutes", 30)))
        self.edit_new_task.clear()
        self.edit_new_side.clear()
        self.edit_new_issue.clear()
        self.txt_notes.clear()
        self.txt_deep_notes.clear()
        for combo in [
            self.cmb_deep_low_energy,
            self.cmb_deep_memory,
            self.cmb_deep_sleep,
            self.cmb_adhd_org,
            self.cmb_adhd_focus,
            self.cmb_adhd_forget,
            self.cmb_adhd_avoid,
            self.cmb_adhd_restless,
            self.cmb_adhd_driven,
        ]:
            self._set_frequency_combo(combo, 0)
        self.lbl_feedback.setText(
            "When you submit, you will receive a gentle relaxation suggestion."
        )
        self.lbl_q_status.setText("No check-ins submitted yet.")
        self.lbl_issues_status.setText("All past data was cleared.")
        self.lbl_detailed_status.setText("No detailed entry submitted yet.")
        self.lbl_detailed_summary.setText("Detailed summary will appear here after saving.")
        self.txt_detailed_detail.setPlainText("Select a detailed entry to see details.")
        self._load_detailed_profile_to_form()

        save_data(self.data)
        self.refresh_all()

    def _load_detailed_profile_to_form(self) -> None:
        profile = self._detailed_profile()
        self.chk_parental_issues.setChecked(bool(profile.get("parental_issues", False)))
        self.chk_physical_abuse.setChecked(
            bool(profile.get("physical_abuse_history", False))
        )
        self.chk_emotional_neglect.setChecked(
            bool(profile.get("emotional_neglect_history", False))
        )
        self.chk_economic_pressure.setChecked(bool(profile.get("economic_pressure", False)))
        self.chk_academic_pressure.setChecked(bool(profile.get("academic_pressure", False)))
        self.chk_visa_pressure.setChecked(bool(profile.get("visa_pressure", False)))

    def save_detailed_profile(self) -> None:
        profile = self._detailed_profile()
        profile["parental_issues"] = self.chk_parental_issues.isChecked()
        profile["physical_abuse_history"] = self.chk_physical_abuse.isChecked()
        profile["emotional_neglect_history"] = self.chk_emotional_neglect.isChecked()
        profile["economic_pressure"] = self.chk_economic_pressure.isChecked()
        profile["academic_pressure"] = self.chk_academic_pressure.isChecked()
        profile["visa_pressure"] = self.chk_visa_pressure.isChecked()
        save_data(self.data)
        self.lbl_detailed_status.setText("Context profile saved.")

    def _latest_detailed_entry(self) -> dict | None:
        entries = self._detailed_entries()
        if not entries:
            return None
        return max(entries, key=lambda item: str(item.get("submitted_at", "")))

    def _load_latest_detailed_to_form(self) -> None:
        entry = self._latest_detailed_entry()
        if not isinstance(entry, dict):
            self.lbl_detailed_status.setText("No detailed entry submitted yet.")
            self.lbl_detailed_summary.setText(
                "Detailed summary will appear here after saving."
            )
            return
        self._set_frequency_combo(self.cmb_deep_low_energy, int(entry.get("low_energy", 0)))
        self._set_frequency_combo(self.cmb_deep_memory, int(entry.get("memory_problems", 0)))
        self._set_frequency_combo(self.cmb_deep_sleep, int(entry.get("sleep_disruption", 0)))
        self._set_frequency_combo(self.cmb_adhd_org, int(entry.get("adhd_organization", 0)))
        self._set_frequency_combo(self.cmb_adhd_focus, int(entry.get("adhd_focus", 0)))
        self._set_frequency_combo(
            self.cmb_adhd_forget, int(entry.get("adhd_forgetfulness", 0))
        )
        self._set_frequency_combo(
            self.cmb_adhd_avoid, int(entry.get("adhd_avoid_effort", 0))
        )
        self._set_frequency_combo(
            self.cmb_adhd_restless, int(entry.get("adhd_restless", 0))
        )
        self._set_frequency_combo(self.cmb_adhd_driven, int(entry.get("adhd_driven", 0)))
        self.txt_deep_notes.setPlainText(str(entry.get("notes", "")))
        self.lbl_detailed_status.setText(
            f"Last detailed entry at {normalize_datetime_text(entry.get('submitted_at', 'unknown'))}."
        )
        summary = str(entry.get("summary", "")).strip()
        if summary:
            self.lbl_detailed_summary.setText(summary)

    def _build_detailed_summary(self, entry: dict) -> str:
        adhd_total = (
            int(entry.get("adhd_organization", 0))
            + int(entry.get("adhd_focus", 0))
            + int(entry.get("adhd_forgetfulness", 0))
            + int(entry.get("adhd_avoid_effort", 0))
            + int(entry.get("adhd_restless", 0))
            + int(entry.get("adhd_driven", 0))
        )
        fatigue_memory = int(entry.get("low_energy", 0)) + int(
            entry.get("memory_problems", 0)
        )
        trauma_flags = sum(
            1
            for key in [
                "parental_issues",
                "physical_abuse_history",
                "emotional_neglect_history",
            ]
            if self._detailed_profile().get(key)
        )

        adhd_band = "low"
        if adhd_total >= 14:
            adhd_band = "high"
        elif adhd_total >= 8:
            adhd_band = "moderate"

        fatigue_band = "low"
        if fatigue_memory >= 6:
            fatigue_band = "high"
        elif fatigue_memory >= 3:
            fatigue_band = "moderate"

        context_note = (
            "Trauma-sensitive support recommended."
            if trauma_flags > 0
            else "General support profile."
        )
        return (
            f"ADHD-like burden: {adhd_band} (score {adhd_total}/24). "
            f"Energy+memory strain: {fatigue_band}. {context_note} "
            "This is a screening summary, not a diagnosis."
        )

    def submit_detailed_entry(self) -> None:
        entry = {
            "id": self.next_detailed_id,
            "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "low_energy": self._get_frequency_score(self.cmb_deep_low_energy),
            "memory_problems": self._get_frequency_score(self.cmb_deep_memory),
            "sleep_disruption": self._get_frequency_score(self.cmb_deep_sleep),
            "adhd_organization": self._get_frequency_score(self.cmb_adhd_org),
            "adhd_focus": self._get_frequency_score(self.cmb_adhd_focus),
            "adhd_forgetfulness": self._get_frequency_score(self.cmb_adhd_forget),
            "adhd_avoid_effort": self._get_frequency_score(self.cmb_adhd_avoid),
            "adhd_restless": self._get_frequency_score(self.cmb_adhd_restless),
            "adhd_driven": self._get_frequency_score(self.cmb_adhd_driven),
            "notes": self.txt_deep_notes.toPlainText().strip(),
            "summary": "",
        }
        entry["summary"] = self._build_detailed_summary(entry)
        self._detailed_entries().append(entry)
        self.next_detailed_id += 1
        save_data(self.data)

        self.lbl_detailed_status.setText(
            f"Detailed entry saved at {entry['submitted_at']}."
        )
        self.lbl_detailed_summary.setText(entry["summary"])
        self.refresh_all()

    def refresh_detailed_entries(self) -> None:
        self.detailed_list.clear()
        entries = sorted(
            self._detailed_entries(),
            key=lambda item: str(item.get("submitted_at", "")),
            reverse=True,
        )
        self.detailed_saved_keys = [int(entry.get("id", 0)) for entry in entries]
        for entry in entries:
            entry_id = int(entry.get("id", 0))
            stamp = normalize_datetime_text(entry.get("submitted_at", ""))
            adhd_total = (
                int(entry.get("adhd_organization", 0))
                + int(entry.get("adhd_focus", 0))
                + int(entry.get("adhd_forgetfulness", 0))
                + int(entry.get("adhd_avoid_effort", 0))
                + int(entry.get("adhd_restless", 0))
                + int(entry.get("adhd_driven", 0))
            )
            item = QListWidgetItem(f"{stamp} | ADHD-like {adhd_total}/24")
            item.setData(Qt.ItemDataRole.UserRole, entry_id)
            self.detailed_list.addItem(item)
        self.txt_detailed_detail.setPlainText("Select a detailed entry to see details.")

    def on_detailed_row_changed(self, row: int) -> None:
        if row < 0 or row >= self.detailed_list.count():
            return
        item = self.detailed_list.item(row)
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry_id, int):
            return
        entry = next(
            (
                e
                for e in self._detailed_entries()
                if int(e.get("id", -1)) == entry_id
            ),
            None,
        )
        if not isinstance(entry, dict):
            return
        detail = (
            f"Detailed Entry ID: {entry_id}\n"
            f"Submitted at: {normalize_datetime_text(entry.get('submitted_at', 'unknown'))}\n\n"
            f"Low energy: {entry.get('low_energy', 0)}/4\n"
            f"Memory problems: {entry.get('memory_problems', 0)}/4\n"
            f"Sleep disruption: {entry.get('sleep_disruption', 0)}/4\n\n"
            f"ADHD-like organization: {entry.get('adhd_organization', 0)}/4\n"
            f"ADHD-like focus: {entry.get('adhd_focus', 0)}/4\n"
            f"ADHD-like forgetfulness: {entry.get('adhd_forgetfulness', 0)}/4\n"
            f"ADHD-like avoid effort: {entry.get('adhd_avoid_effort', 0)}/4\n"
            f"ADHD-like restless: {entry.get('adhd_restless', 0)}/4\n"
            f"ADHD-like driven: {entry.get('adhd_driven', 0)}/4\n\n"
            f"Summary:\n{entry.get('summary', '')}\n\n"
            f"Notes:\n{entry.get('notes', '')}"
        )
        self.txt_detailed_detail.setPlainText(detail)

    def delete_selected_detailed_entry(self) -> None:
        row = self.detailed_list.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Select a detailed entry first.")
            return
        item = self.detailed_list.item(row)
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry_id, int):
            return

        confirm = QMessageBox.question(
            self,
            "Delete Detailed Entry",
            f"Delete detailed entry #{entry_id}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.data["detailed_psych"]["entries"] = [
            entry
            for entry in self._detailed_entries()
            if int(entry.get("id", -1)) != entry_id
        ]
        save_data(self.data)
        self.refresh_all()

    def _questionnaire_entries(self) -> list[dict]:
        return self.data["questionnaire"]["entries"]

    def _latest_checkin(self) -> dict | None:
        entries = self._questionnaire_entries()
        if not entries:
            return None
        return max(entries, key=lambda item: str(item.get("submitted_at", "")))

    def _load_latest_entry_to_form(self) -> None:
        entry = self._latest_checkin()
        if not isinstance(entry, dict):
            self.lbl_q_status.setText("No check-ins submitted yet.")
            self.lbl_feedback.setText(
                "When you submit, you will receive a gentle relaxation suggestion."
            )
            return

        self.cmb_mood.setCurrentText(str(entry.get("mood", 3)))
        self.cmb_stress.setCurrentText(str(entry.get("stress", 3)))
        self.cmb_energy.setCurrentText(str(entry.get("energy", 3)))
        self.cmb_focus.setCurrentText(str(entry.get("focus", 3)))
        self.txt_notes.setPlainText(str(entry.get("notes", "")))
        self.lbl_q_status.setText(
            f"Last check-in submitted at {normalize_datetime_text(entry.get('submitted_at', 'unknown'))}."
        )
        feedback = str(entry.get("feedback", "")).strip()
        if feedback:
            self.lbl_feedback.setText(feedback)

    def submit_checkin(self) -> None:
        mood = int(self.cmb_mood.currentText())
        stress = int(self.cmb_stress.currentText())
        energy = int(self.cmb_energy.currentText())
        focus = int(self.cmb_focus.currentText())
        notes = self.txt_notes.toPlainText().strip()

        feedback = self._build_relaxation_feedback(mood, stress, energy, focus)
        submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M")

        self._questionnaire_entries().append(
            {
                "id": self.next_checkin_id,
                "submitted_at": submitted_at,
                "mood": mood,
                "stress": stress,
                "energy": energy,
                "focus": focus,
                "notes": notes,
                "feedback": feedback,
            }
        )
        self.next_checkin_id += 1
        save_data(self.data)

        self.lbl_q_status.setText(f"Check-in submitted at {submitted_at}.")
        self.lbl_feedback.setText(feedback)
        self.refresh_all()

    def _build_relaxation_feedback(
        self, mood: int, stress: int, energy: int, focus: int
    ) -> str:
        methods_raw = self.methods_db.get("methods", [])
        methods: dict[str, dict] = {}
        if isinstance(methods_raw, list):
            for method in methods_raw:
                if isinstance(method, dict) and isinstance(method.get("id"), str):
                    methods[method["id"]] = method

        selected_ids = ["self_compassion_break", "self_affirmation"]
        if stress >= 4:
            selected_ids.extend(["paced_breathing", "body_relax"])
        if stress >= 4 and focus <= 2:
            selected_ids.append("grounding_5_4_3_2_1")
        if focus <= 2:
            selected_ids.append("focus_sprint")
        if energy <= 2 or mood <= 2:
            selected_ids.append("micro_step")

        profile = self._detailed_profile()
        trauma_related = any(
            [
                profile.get("parental_issues"),
                profile.get("physical_abuse_history"),
                profile.get("emotional_neglect_history"),
            ]
        )
        if trauma_related:
            selected_ids.append("trauma_safe_grounding")

        detailed = self._latest_detailed_entry()
        if isinstance(detailed, dict):
            memory_score = int(detailed.get("memory_problems", 0))
            adhd_total = (
                int(detailed.get("adhd_organization", 0))
                + int(detailed.get("adhd_focus", 0))
                + int(detailed.get("adhd_forgetfulness", 0))
                + int(detailed.get("adhd_avoid_effort", 0))
                + int(detailed.get("adhd_restless", 0))
                + int(detailed.get("adhd_driven", 0))
            )
            if memory_score >= 3:
                selected_ids.append("memory_externalization")
            if adhd_total >= 10:
                selected_ids.append("adhd_external_structure")

        selected_ids.append("gratitude_note")

        deduped_ids: list[str] = []
        for method_id in selected_ids:
            if method_id in methods and method_id not in deduped_ids:
                deduped_ids.append(method_id)

        openers = [
            "I am proud of you for checking in with yourself.",
            "You are worthy of care, even on difficult days.",
            "You are allowed to be gentle with yourself right now.",
            "You are doing better than your anxious thoughts may suggest.",
        ]
        closings = [
            "Small, kind steps still count as real progress.",
            "You can move slowly and still move forward.",
            "Be on your own side while you keep going.",
            "You deserve patience from yourself today.",
        ]
        opener = openers[(mood + energy + focus + stress) % len(openers)]
        closing = closings[(stress + mood + focus) % len(closings)]

        method_lines: list[str] = []
        for method_id in deduped_ids[:4]:
            method = methods.get(method_id, {})
            name = str(method.get("name", method_id))
            steps = str(method.get("steps", "")).strip()
            if steps:
                method_lines.append(f"{name}: {steps}")

        if not method_lines:
            method_lines.append(
                "Self-Affirmation Writing: Write one kind sentence about yourself."
            )

        combined = "\n".join(f"- {line}" for line in method_lines)
        return f"{opener}\nTry this supportive method blend:\n{combined}\n{closing}"

    def _questionnaire_streak(self) -> int:
        days: set[date] = set()
        for entry in self._questionnaire_entries():
            submitted = str(entry.get("submitted_at", ""))
            parsed = parse_iso_date(submitted)
            if parsed is not None:
                days.add(parsed)

        streak = 0
        current = date.today()
        while current in days:
            streak += 1
            current -= timedelta(days=1)
        return streak

    def _avg_mood_recent(self) -> float | None:
        entries = sorted(
            self._questionnaire_entries(), key=lambda item: str(item.get("submitted_at", ""))
        )
        if not entries:
            return None
        recent = entries[-7:]
        values = [int(entry.get("mood", 3)) for entry in recent]
        if not values:
            return None
        return sum(values) / len(values)

    def _calculate_xp(self) -> int:
        done_main = sum(1 for t in self.data["tasks"] if t.get("done"))
        done_side = sum(1 for t in self.data["side_quests"] if t.get("done"))
        done_unresolved = sum(1 for t in self.data["unresolved_items"] if t.get("done"))
        entries = len(self._questionnaire_entries())
        streak = self._questionnaire_streak()
        return (done_main + done_side + done_unresolved) * 35 + entries * 20 + streak * 5

    def _rank_from_xp(self, xp: int) -> str:
        if xp >= 1800:
            return "Fleet Admiral"
        if xp >= 1200:
            return "Battle Captain"
        if xp >= 700:
            return "Wing Commander"
        if xp >= 350:
            return "Star Pilot"
        if xp >= 120:
            return "Cadet Pilot"
        return "Rookie Navigator"

    def refresh_stats(self) -> None:
        main_items = self.data["tasks"]
        side_items = self.data["side_quests"]
        unresolved_items = self.data["unresolved_items"]
        all_items = main_items + side_items + unresolved_items
        total = len(all_items)
        done = sum(1 for t in all_items if t.get("done"))
        pending = total - done
        capture = int((done / total) * 100) if total else 0
        today = date.today()

        done_today = 0
        for t in all_items:
            comp = parse_iso_date(str(t.get("completed_at") or ""))
            if comp == today:
                done_today += 1

        streak = self._questionnaire_streak()
        avg_mood = self._avg_mood_recent()
        xp = self._calculate_xp()
        rank = self._rank_from_xp(xp)

        self.lbl_total.setText(
            f"Operations: {total} (M:{len(main_items)} + S:{len(side_items)} + U:{len(unresolved_items)})"
        )
        self.lbl_completed.setText(f"Secured: {done}")
        self.lbl_pending.setText(f"Enemy: {pending}")
        self.lbl_capture.setText(f"Capture: {capture}%")
        self.lbl_rank.setText(f"Rank: {rank}")
        self.lbl_today.setText(f"Secured today: {done_today}")
        self.lbl_streak.setText(f"Check-in streak: {streak} day(s)")
        self.lbl_mood_avg.setText(
            f"Mood avg recent 7: {avg_mood:.2f}/5"
            if avg_mood is not None
            else "Mood avg recent 7: N/A"
        )
        self.lbl_xp.setText(f"Mission XP: {xp}")
        self.lbl_battle_status.setText(
            f"Enemy drones: {pending} | Completed strikes: {done} | Rank: {rank}"
        )
        self.progress_capture.setValue(capture)
        unresolved_open = sum(1 for item in unresolved_items if not item.get("done"))
        self.lbl_issues_status.setText(
            f"Open unresolved items: {unresolved_open} / {len(unresolved_items)}"
        )

    def refresh_graphs(self) -> None:
        latest = self._latest_checkin()
        if isinstance(latest, dict):
            self.today_graph.set_metrics(
                int(latest.get("mood", 0)),
                int(latest.get("stress", 0)),
                int(latest.get("energy", 0)),
                int(latest.get("focus", 0)),
            )
        else:
            self.today_graph.set_metrics(0, 0, 0, 0)

        points: list[tuple[str, int | None, int | None]] = []
        entries = sorted(
            self._questionnaire_entries(), key=lambda item: str(item.get("submitted_at", ""))
        )
        recent = entries[-7:]
        for entry in recent:
            stamp = normalize_datetime_text(entry.get("submitted_at", ""))
            label = stamp[5:16] if len(stamp) >= 16 else stamp
            mood = int(entry.get("mood", 0)) or None
            stress = int(entry.get("stress", 0)) or None
            points.append((label, mood, stress))
        self.trend_graph.set_points(points)

        total = (
            len(self.data["tasks"])
            + len(self.data["side_quests"])
            + len(self.data["unresolved_items"])
        )
        done = sum(1 for t in self.data["tasks"] if t.get("done")) + sum(
            1 for t in self.data["side_quests"] if t.get("done")
        ) + sum(1 for t in self.data["unresolved_items"] if t.get("done"))
        pending = total - done
        self.mission_graph.set_counts(total, done, pending)
        self.battle_widget.set_state(total, done, pending)

    def _load_unresolved_issues(self) -> None:
        self.lbl_issues_status.setText("Unresolved issues are tracked as task items.")

    def refresh_saved_entries(self) -> None:
        self.saved_list.clear()
        entries = sorted(
            self._questionnaire_entries(),
            key=lambda item: str(item.get("submitted_at", "")),
            reverse=True,
        )
        self.saved_keys = [int(entry.get("id", 0)) for entry in entries]
        for entry in entries:
            entry_id = int(entry.get("id", 0))
            stamp = normalize_datetime_text(entry.get("submitted_at", ""))
            mood = entry.get("mood", "?")
            stress = entry.get("stress", "?")
            text = f"{stamp} | mood {mood}/5 | stress {stress}/5"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, entry_id)
            self.saved_list.addItem(item)
        self.txt_saved_detail.setPlainText("Select an entry to see details.")

    def on_saved_row_changed(self, row: int) -> None:
        if row < 0 or row >= self.saved_list.count():
            return
        item = self.saved_list.item(row)
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry_id, int):
            return
        entry = next(
            (
                e
                for e in self._questionnaire_entries()
                if int(e.get("id", -1)) == entry_id
            ),
            None,
        )
        if not isinstance(entry, dict):
            return
        detail = (
            f"Submission ID: {entry_id}\n"
            f"Submitted at: {normalize_datetime_text(entry.get('submitted_at', 'unknown'))}\n\n"
            f"Mood: {entry.get('mood', 'n/a')}/5\n"
            f"Stress: {entry.get('stress', 'n/a')}/5\n"
            f"Energy: {entry.get('energy', 'n/a')}/5\n"
            f"Focus: {entry.get('focus', 'n/a')}/5\n\n"
            f"Notes:\n{entry.get('notes', '')}\n\n"
            f"Relaxation Response:\n{entry.get('feedback', '')}"
        )
        self.txt_saved_detail.setPlainText(detail)

    def delete_selected_saved_entry(self) -> None:
        row = self.saved_list.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Selection", "Select a saved entry first.")
            return
        item = self.saved_list.item(row)
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry_id, int):
            return

        confirm = QMessageBox.question(
            self,
            "Delete Entry",
            f"Delete check-in entry #{entry_id}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.data["questionnaire"]["entries"] = [
            entry
            for entry in self._questionnaire_entries()
            if int(entry.get("id", -1)) != entry_id
        ]
        save_data(self.data)
        self.refresh_all()

    def _on_reminder_tick(self) -> None:
        now = datetime.now()
        if now < self.next_reminder_at:
            return

        pending_main = [item for item in self._sorted_items("tasks") if not item.get("done")]
        pending_side = [
            item for item in self._sorted_items("side_quests") if not item.get("done")
        ]
        pending_unresolved = [
            item for item in self._sorted_items("unresolved_items") if not item.get("done")
        ]
        pending_items = pending_main + pending_side + pending_unresolved
        if pending_items:
            preview = "\n".join(
                f"- [{item.get('priority', 'Medium')}] {item.get('title', '')}"
                for item in pending_items[:4]
            )
            remaining = len(pending_items) - min(4, len(pending_items))
            tail = f"\n... and {remaining} more item(s)." if remaining > 0 else ""
            message = (
                "Command Alert: open items remain.\n\n"
                f"{preview}{tail}\n\n"
                "Run one small task now to lower anxiety load."
            )
            QMessageBox.information(self, "Nebula Reminder", message)

        minutes = int(self.data["settings"].get("reminder_minutes", self.reminder_spin.value()))
        self.next_reminder_at = now + timedelta(minutes=max(1, minutes))

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._ui_state_save_timer.isActive():
            self._ui_state_save_timer.stop()
        self._save_ui_state()
        self._tts_cancel_event.set()
        self._stop_sounddevice_stream(reset_position=True)
        if self.tts_player is not None:
            self.tts_player.stop()
        self._cleanup_tts_temp_audio()
        super().closeEvent(event)

    def refresh_all(self) -> None:
        self._refresh_collection_table("tasks")
        self._refresh_collection_table("side_quests")
        self._refresh_collection_table("unresolved_items")
        self.refresh_detailed_entries()
        self.refresh_saved_entries()
        self.refresh_stats()
        self.refresh_graphs()


def main() -> int:
    app = QApplication([])
    app.setApplicationName("Nebula Mission Console")
    window = DailyReminderWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
