"""Atomic triage records with a path that does not depend on the launch folder.

BLASTTRACE_TRIAGE_STORE may override the path. Relative overrides are resolved
against this project directory, just like the graph and vector database paths.
When upgrading, a valid legacy store in the initial working directory is copied
only if the project store is absent. The original file is kept intact.
"""
import json
import os
import tempfile
import warnings
from threading import RLock
from pathlib import Path

_PROJECT_DIR = Path(__file__).resolve().parent
_DEFAULT_STORE = _PROJECT_DIR / "triage_store.json"
_CONFIGURED_STORE = os.getenv("BLASTTRACE_TRIAGE_STORE", "").strip()
_configured_path = Path(_CONFIGURED_STORE).expanduser() if _CONFIGURED_STORE else _DEFAULT_STORE
if not _configured_path.is_absolute():
    _configured_path = _PROJECT_DIR / _configured_path
# Keep this public name so existing callers/tests can select an isolated store.
STORE_FILE = str(_configured_path.resolve())
_LEGACY_STORE = (Path.cwd() / "triage_store.json").resolve()
_legacy_handled = False
_lock = RLock()


def _store_path():
    return Path(STORE_FILE).expanduser().resolve()


def _read_store(path):
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or any(
        not isinstance(record, dict) or str(record.get("alert_id")) != str(alert_id)
        for alert_id, record in data.items()
    ):
        raise ValueError(f"Invalid triage store format: {path}")
    return data


def _atomic_save(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            temp=f.name
            json.dump(data,f,indent=4,ensure_ascii=False)
        os.replace(temp,path)
    finally:
        if temp and os.path.exists(temp): os.unlink(temp)


def _load():
    global _legacy_handled
    path = _store_path()
    if (not _legacy_handled and not _CONFIGURED_STORE and path == _DEFAULT_STORE
            and _LEGACY_STORE != path and _LEGACY_STORE.is_file()):
        if not path.exists():
            # Validate before writing anything; malformed legacy data is never
            # replaced with an empty store or silently discarded.
            data = _read_store(_LEGACY_STORE)
            _atomic_save(data, path)
        else:
            warnings.warn(
                f"Using triage store {path}. A legacy store also exists at "
                f"{_LEGACY_STORE}; its records were not merged or overwritten.",
                RuntimeWarning,
                stacklevel=2,
            )
        _legacy_handled = True
    return _read_store(path) if path.exists() else {}


def _save(data):
    _atomic_save(data, _store_path())


def save_triage(triage_record, *, preserve_validated=False):
    with _lock:
        store=_load()
        previous=store.get(triage_record["alert_id"])
        if preserve_validated and previous and previous.get("status")=="validated":
            return previous
        store[triage_record["alert_id"]]=triage_record
        _save(store)
        return triage_record


def get_triage(alert_id):
    with _lock:
        return _load().get(alert_id)


def list_triage():
    with _lock:
        return list(_load().values())


def record_feedback(alert_id, feedback):
    with _lock:
        store=_load()
        if alert_id not in store:return False
        store[alert_id]["feedback"]=feedback
        store[alert_id]["status"]="validated"
        _save(store)
        return True


def reset_triage_store():
    with _lock:
        # An explicit empty store also prevents an older legacy file from being
        # re-imported on the next restart after a user-requested system reset.
        _save({})
