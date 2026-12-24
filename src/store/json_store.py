
import json
import os
import tempfile
from pathlib import Path

from filelock import FileLock

PROJECT_ROOT = Path(__file__).resolve().parents[2]

SEED_DIR = PROJECT_ROOT / "data"
STATE_DIR = PROJECT_ROOT / "state"


def _get_state_path(filename: str) -> Path:
    """Return a safe path inside the state directory."""
    if Path(filename).name != filename:
        raise ValueError("Invalid state filename")

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / filename


def _atomic_write(file_path: Path, data):
    """
    Write JSON through a temporary file and atomic replacement.
    Caller must already hold the file lock.
    """
    fd, temp_path = tempfile.mkstemp(
        dir=STATE_DIR,
        suffix=".tmp"
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp_path, file_path)

    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


def read_json(filename: str, default=None):
    """Read a JSON file from live application state."""
    file_path = _get_state_path(filename)
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            if default is not None:
                return default

            raise FileNotFoundError(
                f"State file not found: {file_path}"
            )

        with file_path.open("r", encoding="utf-8") as file:
            return json.load(file)


def write_json(filename: str, data):
    """Safely replace a live JSON file."""
    file_path = _get_state_path(filename)
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        _atomic_write(file_path, data)


def initialize_store():
    """
    Initialize live state from original data files.
    Never overwrite existing live files.
    """
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    seed_files = [
        "customers.json",
        "orders.json",
        "products.json",
    ]

    for filename in seed_files:
        seed_path = SEED_DIR / filename
        state_path = _get_state_path(filename)

        if not seed_path.exists():
            raise FileNotFoundError(
                f"Seed file not found: {seed_path}"
            )

        lock = FileLock(str(state_path) + ".lock")

        with lock:
            if not state_path.exists():
                data = json.loads(
                    seed_path.read_text(encoding="utf-8")
                )

                if not isinstance(data, list):
                    raise ValueError(
                        f"{filename} must contain a JSON list"
                    )

                _atomic_write(state_path, data)


def append_json(filename: str, record: dict):
    """Append a record to a JSON list without losing existing records."""
    file_path = _get_state_path(filename)
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if file_path.exists():
            with file_path.open("r", encoding="utf-8") as file:
                records = json.load(file)
        else:
            records = []

        if not isinstance(records, list):
            raise ValueError(  # noqa: TRY004
                f"{filename} must contain a JSON list"
            )

        records.append(record)
        _atomic_write(file_path, records)


def update_json(
    filename: str,
    key: str,
    value: str,
    updates: dict
):
    """Update one record matching a key and value."""
    file_path = _get_state_path(filename)
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            raise FileNotFoundError(
                f"State file not found: {file_path}"
            )

        with file_path.open("r", encoding="utf-8") as file:
            records = json.load(file)

        if not isinstance(records, list):
            raise ValueError(  # noqa: TRY004
                f"{filename} must contain a JSON list"
            )

        found = False

        for record in records:
            if isinstance(record, dict) and record.get(key) == value:
                record.update(updates)
                found = True
                break

        if not found:
            raise ValueError(
                f"No record found where {key}={value}"
            )

        _atomic_write(file_path, records)

def append_to_json_list_field(
    filename: str,
    key: str,
    value: str,
    field: str,
    item: dict,
):
    """Atomically append an item to a list inside a matching JSON record."""

    file_path = _get_state_path(filename)
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            raise FileNotFoundError(
                f"State file not found: {file_path}"
            )

        with file_path.open("r", encoding="utf-8") as file:
            records = json.load(file)

        if not isinstance(records, list):
            raise ValueError(  # noqa: TRY004
                f"{filename} must contain a JSON list"
            )

        for record in records:
            if isinstance(record, dict) and record.get(key) == value:
                if not isinstance(record.get(field), list):
                    raise ValueError(
                        f"{field} must be a list"
                    )

                record[field].append(item)
                _atomic_write(file_path, records)
                return

        raise ValueError(
            f"No record found where {key}={value}"
        )
