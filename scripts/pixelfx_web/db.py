"""SQLite persistence for sequences, strips, and groups."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import themes

# scripts/pixelfx_web/db.py -> project root is two parents up (scripts/, repo/).
_DEFAULT_DB = Path(__file__).resolve().parents[2] / "db" / "lights.db"
DB_PATH = Path(os.environ.get("PIXELFX_DB", str(_DEFAULT_DB)))

STRIP_DEFAULTS: dict = {
    "name": "Main strip",
    "pin": "D18",
    "num_pixels": 100,
    "pixel_order": "GRB",
    "chipset": "WS2812B",
    "frequency": 800000,
    "dma": 10,
    "invert": False,
    "is_active": False,
    "hardware_enabled": False,
    "hardware_backend": "auto",
    "max_brightness": 1.0,
}
GROUP_DEFAULTS: dict = {
    "name": "New group",
    "hours_enabled": False,
    "hours_start": "00:00",
    "hours_end": "23:59",
}
GROUP_COLUMNS = "id, name, sequence_id, hours_enabled, hours_start, hours_end, created_at, updated_at"
STRIP_COLUMNS = (
    "id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, "
    "hardware_enabled, hardware_backend, max_brightness, created_at, updated_at"
)
VALID_PIXEL_ORDERS = {"RGB", "GRB", "BGR", "BRG", "RGBW", "GRBW"}
VALID_CHIPSETS = {"WS2812B", "WS2811", "SK6812", "NEOPIXEL"}
VALID_HARDWARE_BACKENDS = {"auto", "neopixel", "rpi_ws281x"}


def _db_connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _db():
    """Open a DB connection and always close it (a sqlite3 `with` only commits)."""
    conn = _db_connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sequences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                repeat_count INTEGER NOT NULL DEFAULT 0,
                items_json TEXT NOT NULL DEFAULT '[]',
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                pin TEXT NOT NULL,
                num_pixels INTEGER NOT NULL,
                pixel_order TEXT NOT NULL,
                chipset TEXT NOT NULL,
                frequency INTEGER NOT NULL,
                dma INTEGER NOT NULL,
                invert INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 0,
                hardware_enabled INTEGER NOT NULL DEFAULT 0,
                hardware_backend TEXT NOT NULL DEFAULT 'auto',
                max_brightness REAL NOT NULL DEFAULT 1.0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strip_sequences (
                strip_id INTEGER NOT NULL,
                sequence_id INTEGER NOT NULL,
                PRIMARY KEY (strip_id, sequence_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sequence_strips (
                sequence_id INTEGER NOT NULL,
                strip_id INTEGER NOT NULL,
                PRIMARY KEY (sequence_id, strip_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS strip_links (
                strip_id INTEGER NOT NULL,
                linked_strip_id INTEGER NOT NULL,
                PRIMARY KEY (strip_id, linked_strip_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sequence_id INTEGER,
                hours_enabled INTEGER NOT NULL DEFAULT 0,
                hours_start TEXT NOT NULL DEFAULT '00:00',
                hours_end TEXT NOT NULL DEFAULT '23:59',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS group_strips (
                group_id INTEGER NOT NULL,
                strip_id INTEGER NOT NULL,
                PRIMARY KEY (group_id, strip_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS themes (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                config_json TEXT NOT NULL,
                is_builtin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        # Seed default themes from themes.py once; later edits live only in the DB.
        now = _now_iso()
        for theme_id, cfg in themes.BUILTIN_THEMES.items():
            conn.execute(
                "INSERT OR IGNORE INTO themes (id, label, config_json, is_builtin, created_at, updated_at) "
                "VALUES (?, ?, ?, 1, ?, ?)",
                (theme_id, cfg["label"], json.dumps(cfg), now, now),
            )
        # Older databases included a brightness column; effects now own brightness.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(strips)").fetchall()}
        if "brightness" in columns:
            conn.execute("ALTER TABLE strips RENAME TO strips_old")
            conn.execute(
                """
                CREATE TABLE strips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    pin TEXT NOT NULL,
                    num_pixels INTEGER NOT NULL,
                    pixel_order TEXT NOT NULL,
                    chipset TEXT NOT NULL,
                    frequency INTEGER NOT NULL,
                    dma INTEGER NOT NULL,
                    invert INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    hardware_enabled INTEGER NOT NULL DEFAULT 0,
                    hardware_backend TEXT NOT NULL DEFAULT 'auto',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO strips (id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, created_at, updated_at) "
                "SELECT id, name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, created_at, updated_at FROM strips_old"
            )
            conn.execute("DROP TABLE strips_old")
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(strips)").fetchall()}

        if "hardware_enabled" not in columns:
            conn.execute("ALTER TABLE strips ADD COLUMN hardware_enabled INTEGER NOT NULL DEFAULT 0")
        if "hardware_backend" not in columns:
            conn.execute("ALTER TABLE strips ADD COLUMN hardware_backend TEXT NOT NULL DEFAULT 'auto'")
        if "max_brightness" not in columns:
            conn.execute("ALTER TABLE strips ADD COLUMN max_brightness REAL NOT NULL DEFAULT 1.0")

        # Add group columns for databases created before groups owned sequences/hours.
        group_columns = {row["name"] for row in conn.execute("PRAGMA table_info(groups)").fetchall()}
        if "sequence_id" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN sequence_id INTEGER")
        if "hours_enabled" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_enabled INTEGER NOT NULL DEFAULT 0")
        if "hours_start" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_start TEXT NOT NULL DEFAULT '00:00'")
        if "hours_end" not in group_columns:
            conn.execute("ALTER TABLE groups ADD COLUMN hours_end TEXT NOT NULL DEFAULT '23:59'")

        # Move legacy sequence.group_id attachments to the group they targeted.
        if "group_id" in {row["name"] for row in conn.execute("PRAGMA table_info(sequences)").fetchall()}:
            for row in conn.execute(
                "SELECT id, group_id FROM sequences WHERE group_id IS NOT NULL ORDER BY id"
            ).fetchall():
                conn.execute(
                    "UPDATE groups SET sequence_id = ? WHERE id = ? AND sequence_id IS NULL",
                    (int(row["id"]), int(row["group_id"])),
                )
            conn.execute("UPDATE sequences SET group_id = NULL")

        # A strip may belong to only one group. Keep the oldest membership when
        # migrating databases created before that rule was enforced.
        seen_strips = set()
        for row in conn.execute("SELECT rowid, strip_id FROM group_strips ORDER BY strip_id, group_id").fetchall():
            strip_id = int(row["strip_id"])
            if strip_id in seen_strips:
                conn.execute("DELETE FROM group_strips WHERE rowid = ?", (row["rowid"],))
            else:
                seen_strips.add(strip_id)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_group_strips_strip ON group_strips(strip_id)")

        # Add explicit saved-sequence ordering for databases created before reordering existed.
        seq_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sequences)").fetchall()}
        if "sort_order" not in seq_columns:
            conn.execute("ALTER TABLE sequences ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
            rows = conn.execute("SELECT id FROM sequences ORDER BY updated_at DESC, id DESC").fetchall()
            for position, row in enumerate(rows):
                conn.execute("UPDATE sequences SET sort_order = ? WHERE id = ?", (position, int(row["id"])))
        if "group_id" not in seq_columns:
            conn.execute("ALTER TABLE sequences ADD COLUMN group_id INTEGER")
        conn.commit()
    sync_themes()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_THEME_COLUMNS = "id, label, config_json, is_builtin, created_at, updated_at"


def _row_to_theme(row: sqlite3.Row) -> dict:
    try:
        config = json.loads(row["config_json"] or "{}")
    except Exception:
        config = {}
    if not isinstance(config, dict):
        config = {}
    theme = {k: config.get(k) for k in themes.THEME_CONFIG_KEYS}
    theme = themes.normalize_theme(theme, themes.BUILTIN_THEMES.get(row["id"]))
    # Canonicalize to tuples so DB-loaded themes match built-in definitions.
    for key in themes.THEME_COLOR_KEYS:
        theme[key] = tuple(theme[key])
    for key in themes.THEME_LIST_KEYS:
        theme[key] = [tuple(c) for c in theme[key]]
    for key in themes.THEME_GRADIENT_KEYS:
        theme[key] = (tuple(theme[key][0]), tuple(theme[key][1]))
    theme[themes.THEME_GRADIENTS_KEY] = [
        tuple(tuple(stop) for stop in grad) for grad in (theme[themes.THEME_GRADIENTS_KEY] or [])
    ]
    theme["id"] = row["id"]
    theme["label"] = row["label"] or theme["label"]
    theme["is_builtin"] = bool(row["is_builtin"])
    theme["created_at"] = row["created_at"]
    theme["updated_at"] = row["updated_at"]
    return theme


def list_themes() -> list[dict]:
    with _db() as conn:
        rows = conn.execute(
            f"SELECT {_THEME_COLUMNS} FROM themes ORDER BY is_builtin DESC, label, id"
        ).fetchall()
        return [_row_to_theme(row) for row in rows]


def get_theme(theme_id: str) -> dict | None:
    with _db() as conn:
        row = conn.execute(
            f"SELECT {_THEME_COLUMNS} FROM themes WHERE id = ?", (str(theme_id),)
        ).fetchone()
        return _row_to_theme(row) if row else None


def sync_themes() -> None:
    """Load persisted themes into the active themes.THEMES catalog."""
    themes.sync_from_records(list_themes())


def save_theme(data: dict, theme_id: str | None = None) -> dict:
    """Create or update a theme in the DB and refresh the active catalog."""
    data = data or {}
    now = _now_iso()
    with _db() as conn:
        existing = None
        is_builtin = 0
        if theme_id is not None:
            theme_id = str(theme_id).strip()
            row = conn.execute(
                f"SELECT {_THEME_COLUMNS} FROM themes WHERE id = ?", (theme_id,)
            ).fetchone()
            if row:
                existing = _row_to_theme(row)
                is_builtin = int(existing["is_builtin"])
                cfg = themes.normalize_theme(data, existing)
            elif theme_id in themes.BUILTIN_THEMES:
                is_builtin = 1
                cfg = themes.normalize_theme(data, themes.BUILTIN_THEMES[theme_id])
            else:
                raise ValueError("Theme not found")
        else:
            base = themes.theme_slug(data.get("id") or data.get("label") or "")
            theme_id = base
            suffix = 2
            while conn.execute("SELECT 1 FROM themes WHERE id = ?", (theme_id,)).fetchone():
                theme_id = f"{base}_{suffix}"
                suffix += 1
            cfg = themes.normalize_theme(data)
        config_json = json.dumps(cfg)
        if existing is not None:
            conn.execute(
                "UPDATE themes SET label = ?, config_json = ?, updated_at = ? WHERE id = ?",
                (cfg["label"], config_json, now, theme_id),
            )
        else:
            conn.execute(
                "INSERT INTO themes (id, label, config_json, is_builtin, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (theme_id, cfg["label"], config_json, is_builtin, now, now),
            )
        conn.commit()
    sync_themes()
    saved = get_theme(theme_id)
    if saved is None:
        raise RuntimeError("Failed to save theme")
    return saved


def generate_random_theme(data: dict | None = None) -> dict:
    """Generate a Coolors-style theme config without persisting it."""
    data = data or {}
    return themes.random_theme_config(
        method=data.get("method"),
        count=data.get("count", 5),
        locked=data.get("locked"),
        label=data.get("label"),
    )


def create_random_theme(data: dict | None = None) -> dict:
    """Generate a random theme, save it to the DB, and refresh the active catalog."""
    return save_theme(generate_random_theme(data))


def delete_theme(theme_id: str) -> bool:
    theme_id = str(theme_id)
    with _db() as conn:
        row = conn.execute("SELECT is_builtin FROM themes WHERE id = ?", (theme_id,)).fetchone()
        if not row:
            return False
        if row["is_builtin"]:
            raise ValueError("Built-in themes cannot be deleted")
        conn.execute("DELETE FROM themes WHERE id = ?", (theme_id,))
        conn.commit()
    sync_themes()
    return True


def reset_theme(theme_id: str) -> dict | None:
    """Restore a built-in theme's DB row from themes.py."""
    theme_id = str(theme_id)
    builtin = themes.BUILTIN_THEMES.get(theme_id)
    if builtin is None:
        return None
    now = _now_iso()
    with _db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO themes (id, label, config_json, is_builtin, created_at, updated_at) "
            "VALUES (?, ?, ?, 1, ?, ?)",
            (theme_id, builtin["label"], json.dumps(builtin), now, now),
        )
        conn.commit()
    sync_themes()
    return get_theme(theme_id)


def _linked_sequence_ids(conn: sqlite3.Connection, strip_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT sequence_id FROM strip_sequences WHERE strip_id = ? ORDER BY sequence_id",
        (strip_id,),
    ).fetchall()
    return [int(row["sequence_id"]) for row in rows]


def _normalize_linked_sequence_ids(conn: sqlite3.Connection, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            seq_id = int(item)
        except (TypeError, ValueError):
            continue
        if seq_id <= 0 or seq_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM sequences WHERE id = ?", (seq_id,)).fetchone()
        if exists:
            result.append(seq_id)
    return result


def _sync_strip_sequences(conn: sqlite3.Connection, strip_id: int, sequence_ids: list[int]) -> None:
    conn.execute("DELETE FROM strip_sequences WHERE strip_id = ?", (strip_id,))
    conn.executemany(
        "INSERT INTO strip_sequences (strip_id, sequence_id) VALUES (?, ?)",
        [(strip_id, seq_id) for seq_id in sequence_ids],
    )


def _linked_strip_ids(conn: sqlite3.Connection, strip_id: int) -> list[int]:
    rows = conn.execute(
        """
        SELECT linked_strip_id AS other_id FROM strip_links WHERE strip_id = ?
        UNION
        SELECT strip_id AS other_id FROM strip_links WHERE linked_strip_id = ?
        ORDER BY other_id
        """,
        (strip_id, strip_id),
    ).fetchall()
    return [int(row["other_id"]) for row in rows if int(row["other_id"]) != strip_id]


def _normalize_linked_strip_ids(conn: sqlite3.Connection, strip_id: int | None, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            other_id = int(item)
        except (TypeError, ValueError):
            continue
        if other_id <= 0 or other_id == strip_id or other_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (other_id,)).fetchone()
        if exists:
            result.append(other_id)
    return result


def _sync_strip_links(conn: sqlite3.Connection, strip_id: int, linked_strip_ids: list[int]) -> None:
    conn.execute("DELETE FROM strip_links WHERE strip_id = ? OR linked_strip_id = ?", (strip_id, strip_id))
    conn.executemany(
        "INSERT OR IGNORE INTO strip_links (strip_id, linked_strip_id) VALUES (?, ?)",
        [(strip_id, other_id) for other_id in linked_strip_ids],
    )


def linked_strip_group(strip_id: int) -> list[int]:
    """Return strip_id plus all directly/indirectly linked strips (stable order)."""
    with _db() as conn:
        rows = conn.execute("SELECT strip_id, linked_strip_id FROM strip_links").fetchall()
    adjacency: dict[int, set[int]] = {}
    for row in rows:
        a, b = int(row["strip_id"]), int(row["linked_strip_id"])
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    if strip_id not in adjacency and strip_id > 0:
        return [strip_id]
    seen = set()
    ordered = []
    queue = [strip_id]
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        ordered.append(current)
        for nxt in sorted(adjacency.get(current, set())):
            if nxt not in seen:
                queue.append(nxt)
    return ordered or [strip_id]


def _group_strip_ids(conn: sqlite3.Connection, group_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT strip_id FROM group_strips WHERE group_id = ? ORDER BY strip_id",
        (group_id,),
    ).fetchall()
    return [int(row["strip_id"]) for row in rows]


def _strip_group_id(conn: sqlite3.Connection, strip_id: int) -> int | None:
    row = conn.execute(
        "SELECT group_id FROM group_strips WHERE strip_id = ? LIMIT 1",
        (strip_id,),
    ).fetchone()
    return int(row["group_id"]) if row else None


def _normalize_group_strip_ids(conn: sqlite3.Connection, value) -> list[int]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        try:
            strip_id = int(item)
        except (TypeError, ValueError):
            continue
        if strip_id <= 0 or strip_id in result:
            continue
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (strip_id,)).fetchone()
        if exists:
            result.append(strip_id)
    return result


def _sync_group_strips(conn: sqlite3.Connection, group_id: int, strip_ids: list[int]) -> None:
    # Moving a strip into this group removes it from whichever group held it.
    if strip_ids:
        placeholders = ", ".join("?" for _ in strip_ids)
        conn.execute(
            f"DELETE FROM group_strips WHERE group_id != ? AND strip_id IN ({placeholders})",
            [group_id, *strip_ids],
        )
    conn.execute("DELETE FROM group_strips WHERE group_id = ?", (group_id,))
    conn.executemany(
        "INSERT INTO group_strips (group_id, strip_id) VALUES (?, ?)",
        [(group_id, strip_id) for strip_id in strip_ids],
    )


def _row_to_group(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        strip_ids = _group_strip_ids(conn, int(row["id"]))
    finally:
        if owns_conn:
            conn.close()
    keys = row.keys()
    sequence_id = row["sequence_id"] if "sequence_id" in keys else None
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "sequence_id": int(sequence_id) if sequence_id not in (None, "") else None,
        "hours_enabled": bool(row["hours_enabled"]) if "hours_enabled" in keys else False,
        "hours_start": (row["hours_start"] if "hours_start" in keys else None) or GROUP_DEFAULTS["hours_start"],
        "hours_end": (row["hours_end"] if "hours_end" in keys else None) or GROUP_DEFAULTS["hours_end"],
        "strip_ids": strip_ids,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def normalize_group(data: dict, base: dict | None = None) -> dict:
    """Validate/coerce a group payload; hours belong to the group, not its strips."""
    src = dict(base or GROUP_DEFAULTS)
    src.update({k: v for k, v in (data or {}).items() if v is not None})
    name = str(src.get("name") or "").strip() or GROUP_DEFAULTS["name"]
    try:
        sequence_id = int(src.get("sequence_id")) if src.get("sequence_id") not in (None, "") else None
    except (TypeError, ValueError):
        sequence_id = None
    return {
        "name": name,
        "sequence_id": sequence_id,
        "hours_enabled": bool(src.get("hours_enabled")),
        "hours_start": _normalize_hhmm(src.get("hours_start"), GROUP_DEFAULTS["hours_start"]),
        "hours_end": _normalize_hhmm(src.get("hours_end"), GROUP_DEFAULTS["hours_end"]),
    }


def list_groups() -> list[dict]:
    with _db() as conn:
        rows = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups ORDER BY name, id").fetchall()
        return [_row_to_group(row, conn) for row in rows]


def get_group(group_id: int) -> dict | None:
    with _db() as conn:
        row = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups WHERE id = ?", (group_id,)).fetchone()
        return _row_to_group(row, conn) if row else None


def get_group_for_strip(strip_id: int) -> dict | None:
    """Return the single group containing a strip, if any."""
    with _db() as conn:
        row = conn.execute(
            f"SELECT g.{', g.'.join(GROUP_COLUMNS.split(', '))} "
            "FROM groups g JOIN group_strips gs ON gs.group_id = g.id "
            "WHERE gs.strip_id = ? ORDER BY g.id LIMIT 1",
            (strip_id,),
        ).fetchone()
        return _row_to_group(row, conn) if row else None


def save_group(data: dict, group_id: int | None = None) -> dict:
    base = get_group(group_id) if group_id is not None else None
    group_cfg = normalize_group(data, base)
    now = _now_iso()
    with _db() as conn:
        strip_ids = _normalize_group_strip_ids(conn, (data or {}).get("strip_ids"))
        if group_cfg["sequence_id"] is not None:
            exists = conn.execute("SELECT 1 FROM sequences WHERE id = ?", (group_cfg["sequence_id"],)).fetchone()
            if not exists:
                group_cfg["sequence_id"] = None
        if group_id is None:
            cur = conn.execute(
                "INSERT INTO groups (name, sequence_id, hours_enabled, hours_start, hours_end, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (group_cfg["name"], group_cfg["sequence_id"], int(group_cfg["hours_enabled"]),
                 group_cfg["hours_start"], group_cfg["hours_end"], now, now),
            )
            group_id = int(cur.lastrowid)
        else:
            conn.execute(
                "UPDATE groups SET name = ?, sequence_id = ?, hours_enabled = ?, hours_start = ?, hours_end = ?, updated_at = ? WHERE id = ?",
                (group_cfg["name"], group_cfg["sequence_id"], int(group_cfg["hours_enabled"]),
                 group_cfg["hours_start"], group_cfg["hours_end"], now, group_id),
            )
        _sync_group_strips(conn, int(group_id), strip_ids)
        conn.commit()
        row = conn.execute(f"SELECT {GROUP_COLUMNS} FROM groups WHERE id = ?", (int(group_id),)).fetchone()
        group = _row_to_group(row, conn) if row else None
    if group is None:
        raise RuntimeError("Failed to save group")
    return group


def delete_group(group_id: int) -> bool:
    with _db() as conn:
        cur = conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
        conn.execute("DELETE FROM group_strips WHERE group_id = ?", (group_id,))
        conn.execute("UPDATE sequences SET group_id = NULL WHERE group_id = ?", (group_id,))
        conn.commit()
        return cur.rowcount > 0


def _row_to_sequence(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    try:
        items = json.loads(row["items_json"] or "[]")
    except Exception:
        items = []
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "repeat_count": int(row["repeat_count"] or 0),
        "items": normalize_sequence_items(items),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _sequence_exists(seq_id: int) -> bool:
    with _db() as conn:
        return conn.execute("SELECT 1 FROM sequences WHERE id = ?", (seq_id,)).fetchone() is not None


def _raw_sequence_items(seq_id: int, conn: sqlite3.Connection | None = None) -> list:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        row = conn.execute("SELECT items_json FROM sequences WHERE id = ?", (seq_id,)).fetchone()
    finally:
        if owns_conn:
            conn.close()
    if not row:
        return []
    try:
        items = json.loads(row["items_json"] or "[]")
        return items if isinstance(items, list) else []
    except Exception:
        return []


def _sequence_references_sequence(
    seq_id: int,
    target_id: int,
    seen: set | None = None,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """Return True if seq_id contains target_id anywhere in its nested steps."""
    if seq_id == target_id:
        return True
    if seen is None:
        seen = set()
    if seq_id in seen:
        return False
    seen.add(seq_id)
    for item in _raw_sequence_items(seq_id, conn):
        if not isinstance(item, dict):
            continue
        if str(item.get("kind") or "effect").strip().lower() != "sequence":
            continue
        try:
            ref = int(item.get("sequence_id"))
        except (TypeError, ValueError):
            continue
        if ref == target_id or _sequence_references_sequence(ref, target_id, seen, conn):
            return True
    return False


def normalize_sequence_items(items, valid_sequence_ids: set[int] | None = None) -> list[dict]:
    out = []
    if not isinstance(items, list):
        return out
    valid_effects = set(themes.discover_effects()) | {"clear"}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            cycles = int(item.get("cycles", 1))
        except (TypeError, ValueError):
            cycles = 1
        cycles = max(1, min(100, cycles))

        kind = str(item.get("kind") or "effect").strip().lower()
        if kind == "sequence":
            try:
                ref = int(item.get("sequence_id"))
            except (TypeError, ValueError):
                continue
            if ref <= 0:
                continue
            if valid_sequence_ids is not None:
                if ref not in valid_sequence_ids:
                    continue
            elif not _sequence_exists(ref):
                continue
            out.append({"kind": "sequence", "sequence_id": ref, "cycles": cycles})
            continue

        if kind != "effect":
            continue
        effect = str(item.get("effect") or "").strip()
        if not effect or effect not in valid_effects:
            continue
        theme = str(item.get("theme") or themes.DEFAULT_THEME)
        if theme not in themes.THEMES:
            theme = themes.DEFAULT_THEME
        params = themes.coerce_effect_params(effect, item.get("params") or {}, theme)
        out.append({"kind": "effect", "effect": effect, "theme": theme, "cycles": cycles, "params": params})
    return out


def list_sequences() -> list[dict]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences ORDER BY sort_order, id"
        ).fetchall()
        return [_row_to_sequence(r, conn) for r in rows]


def get_sequence(seq_id: int) -> dict | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences WHERE id = ?",
            (seq_id,),
        ).fetchone()
        return _row_to_sequence(row, conn) if row else None


def save_sequence(data: dict, seq_id: int | None = None) -> dict:
    name = str(data.get("name") or "").strip() or "Untitled sequence"
    try:
        repeat_count = int(data.get("repeat_count", 0))
    except (TypeError, ValueError):
        repeat_count = 0
    repeat_count = max(0, repeat_count)
    items = normalize_sequence_items(data.get("items") or [])
    if seq_id is not None:
        for item in items:
            if item.get("kind") == "sequence":
                ref = item["sequence_id"]
                if ref == seq_id or _sequence_references_sequence(ref, seq_id):
                    raise ValueError(f"Sequence #{seq_id} cannot include itself, directly or indirectly")
    items_json = json.dumps(items)
    now = _now_iso()
    with _db() as conn:
        if seq_id is None:
            next_order = int(conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM sequences"
            ).fetchone()[0])
            cur = conn.execute(
                "INSERT INTO sequences (name, repeat_count, items_json, sort_order, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (name, repeat_count, items_json, next_order, now, now),
            )
            seq_id = int(cur.lastrowid)
        else:
            conn.execute(
                "UPDATE sequences SET name = ?, repeat_count = ?, items_json = ?, updated_at = ? WHERE id = ?",
                (name, repeat_count, items_json, now, seq_id),
            )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, repeat_count, items_json, created_at, updated_at FROM sequences WHERE id = ?",
            (int(seq_id),),
        ).fetchone()
        seq = _row_to_sequence(row, conn) if row else None
    if seq is None:
        raise RuntimeError("Failed to save sequence")
    return seq


def delete_sequence(seq_id: int) -> bool:
    with _db() as conn:
        cur = conn.execute("DELETE FROM sequences WHERE id = ?", (seq_id,))
        conn.execute("DELETE FROM strip_sequences WHERE sequence_id = ?", (seq_id,))
        conn.execute("DELETE FROM sequence_strips WHERE sequence_id = ?", (seq_id,))
        conn.execute("UPDATE groups SET sequence_id = NULL WHERE sequence_id = ?", (seq_id,))
        conn.commit()
        return cur.rowcount > 0


def reorder_sequences(ids) -> list[dict]:
    """Persist the saved-sequence order supplied by the UI."""
    with _db() as conn:
        valid = [int(row["id"]) for row in conn.execute(
            "SELECT id FROM sequences ORDER BY sort_order, id"
        ).fetchall()]
        requested = []
        for value in ids if isinstance(ids, (list, tuple)) else []:
            try:
                seq_id = int(value)
            except (TypeError, ValueError):
                continue
            if seq_id in valid and seq_id not in requested:
                requested.append(seq_id)
        ordered = requested + [seq_id for seq_id in valid if seq_id not in requested]
        for position, seq_id in enumerate(ordered):
            conn.execute("UPDATE sequences SET sort_order = ? WHERE id = ?", (position, seq_id))
        conn.commit()
    return list_sequences()


def import_sequences(data: dict) -> list[dict]:
    """Import exported sequences, remapping nested sequence IDs to the new copies."""
    entries = data.get("sequences") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Expected a JSON object with a sequences list")

    cleaned = []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        try:
            old_id = int(raw.get("id")) if raw.get("id") is not None else None
        except (TypeError, ValueError):
            old_id = None
        try:
            repeat_count = max(0, int(raw.get("repeat_count", 0)))
        except (TypeError, ValueError):
            repeat_count = 0
        items = raw.get("items") if isinstance(raw.get("items"), list) else []
        cleaned.append({
            "name": str(raw.get("name") or "").strip() or "Imported sequence",
            "repeat_count": repeat_count,
            "items": items,
            "old_id": old_id,
        })
    if not cleaned:
        raise ValueError("No valid sequences found in import")

    now = _now_iso()
    with _db() as conn:
        existing_ids = {int(row["id"]) for row in conn.execute("SELECT id FROM sequences").fetchall()}
        next_order = int(conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM sequences"
        ).fetchone()[0])
        id_map: dict[int, int] = {}
        new_ids: list[int] = []
        for offset, entry in enumerate(cleaned):
            cur = conn.execute(
                "INSERT INTO sequences (name, repeat_count, items_json, sort_order, created_at, updated_at) "
                "VALUES (?, ?, '[]', ?, ?, ?)",
                (entry["name"], entry["repeat_count"], next_order + offset, now, now),
            )
            new_id = int(cur.lastrowid)
            new_ids.append(new_id)
            if entry["old_id"] is not None and entry["old_id"] not in id_map:
                id_map[entry["old_id"]] = new_id


        valid_ids = existing_ids | set(new_ids)
        for new_id, entry in zip(new_ids, cleaned):
            remapped = []
            for item in entry["items"]:
                if not isinstance(item, dict):
                    continue
                copied = dict(item)
                if str(copied.get("kind") or "effect").strip().lower() == "sequence":
                    try:
                        ref = int(copied.get("sequence_id"))
                    except (TypeError, ValueError):
                        continue
                    copied["sequence_id"] = id_map.get(ref, ref)
                remapped.append(copied)
            normalized = normalize_sequence_items(remapped, valid_ids)
            conn.execute(
                "UPDATE sequences SET items_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(normalized), now, new_id),
            )

        for seq_id in new_ids:
            for item in _raw_sequence_items(seq_id, conn):
                if not isinstance(item, dict) or str(item.get("kind") or "effect").strip().lower() != "sequence":
                    continue
                try:
                    ref = int(item.get("sequence_id"))
                except (TypeError, ValueError):
                    continue
                if ref == seq_id or _sequence_references_sequence(ref, seq_id, None, conn):
                    raise ValueError("Imported sequences contain a circular reference")
    imported = [get_sequence(seq_id) for seq_id in new_ids]
    return [seq for seq in imported if seq is not None]


def _row_to_strip(row: sqlite3.Row, conn: sqlite3.Connection | None = None) -> dict:
    owns_conn = conn is None
    if owns_conn:
        conn = _db_connect()
    try:
        linked_strip_ids = _linked_strip_ids(conn, int(row["id"]))
        group_id = _strip_group_id(conn, int(row["id"]))
    finally:
        if owns_conn:
            conn.close()
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "pin": row["pin"],
        "num_pixels": int(row["num_pixels"]),
        "pixel_order": row["pixel_order"],
        "chipset": row["chipset"],
        "frequency": int(row["frequency"]),
        "dma": int(row["dma"]),
        "invert": bool(row["invert"]),
        "is_active": bool(row["is_active"]),
        "hardware_enabled": bool(row["hardware_enabled"]),
        "hardware_backend": str(row["hardware_backend"] or "auto").lower(),
        "max_brightness": float(row["max_brightness"]) if row["max_brightness"] is not None else 1.0,
        "group_id": group_id,
        "linked_strip_ids": linked_strip_ids,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _normalize_hhmm(value, default: str) -> str:
    raw = str(value or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", raw)
    if not m:
        return default
    hour = int(m.group(1))
    minute = int(m.group(2))
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return default
    return f"{hour:02d}:{minute:02d}"


def group_hours_active(cfg: dict, now: datetime | None = None) -> bool:
    """Return True when a group is within its operating window; ungrouped runs are unrestricted."""
    if not cfg or not cfg.get("hours_enabled"):
        return True

    def as_minutes(value):
        hour, minute = _normalize_hhmm(value, "00:00").split(":")
        return int(hour) * 60 + int(minute)

    start = as_minutes(cfg.get("hours_start"))
    end = as_minutes(cfg.get("hours_end"))
    current_dt = now or datetime.now()
    current = current_dt.hour * 60 + current_dt.minute
    if start <= end:
        return start <= current <= end
    # Overnight window, e.g. 22:00-06:00.
    return current >= start or current <= end


def normalize_strip(data: dict, base: dict | None = None) -> dict:
    """Validate/coerce a strip configuration payload."""
    src = dict(base or STRIP_DEFAULTS)
    src.update({k: v for k, v in (data or {}).items() if v is not None})

    def as_int(value, default, lo, hi):
        try:
            return max(lo, min(hi, int(value)))
        except (TypeError, ValueError):
            return default

    pin = str(src.get("pin") or STRIP_DEFAULTS["pin"])
    pixel_order = str(src.get("pixel_order") or STRIP_DEFAULTS["pixel_order"]).upper()
    if pixel_order not in VALID_PIXEL_ORDERS:
        pixel_order = STRIP_DEFAULTS["pixel_order"]
    chipset = str(src.get("chipset") or STRIP_DEFAULTS["chipset"]).upper()
    if chipset not in VALID_CHIPSETS:
        chipset = STRIP_DEFAULTS["chipset"]
    hardware_backend = str(src.get("hardware_backend") or STRIP_DEFAULTS["hardware_backend"]).lower()
    if hardware_backend not in VALID_HARDWARE_BACKENDS:
        hardware_backend = STRIP_DEFAULTS["hardware_backend"]
    try:
        max_brightness = max(0.0, min(1.0, float(src.get("max_brightness", STRIP_DEFAULTS["max_brightness"]))))
    except (TypeError, ValueError):
        max_brightness = STRIP_DEFAULTS["max_brightness"]

    return {
        "name": str(src.get("name") or STRIP_DEFAULTS["name"]).strip() or STRIP_DEFAULTS["name"],
        "pin": pin,
        "num_pixels": as_int(src.get("num_pixels"), STRIP_DEFAULTS["num_pixels"], 1, 300),
        "pixel_order": pixel_order,
        "chipset": chipset,
        "frequency": as_int(src.get("frequency"), STRIP_DEFAULTS["frequency"], 1, 10_000_000),
        "dma": as_int(src.get("dma"), STRIP_DEFAULTS["dma"], 0, 15),
        "invert": bool(src.get("invert")),
        "is_active": bool(src.get("is_active")),
        "hardware_enabled": bool(src.get("hardware_enabled")),
        "hardware_backend": hardware_backend,
        "max_brightness": max_brightness,
    }


def list_strips() -> list[dict]:
    with _db() as conn:
        rows = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips ORDER BY is_active DESC, updated_at DESC, id DESC"
        ).fetchall()
        return [_row_to_strip(r, conn) for r in rows]


def get_strip(strip_id: int) -> dict | None:
    with _db() as conn:
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE id = ?",
            (strip_id,),
        ).fetchone()
        return _row_to_strip(row, conn) if row else None


def get_active_strip() -> dict | None:
    with _db() as conn:
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE is_active = 1 ORDER BY updated_at DESC, id DESC LIMIT 1"
        ).fetchone()
        return _row_to_strip(row, conn) if row else None


def save_strip(data: dict, strip_id: int | None = None) -> dict:
    base = get_strip(strip_id) if strip_id is not None else None
    cfg = normalize_strip(data, base)
    now = _now_iso()
    with _db() as conn:
        linked_strip_ids = _normalize_linked_strip_ids(conn, strip_id, (data or {}).get("linked_strip_ids"))
        if strip_id is None:
            has_active = conn.execute("SELECT 1 FROM strips WHERE is_active = 1 LIMIT 1").fetchone() is not None
            if cfg["is_active"] or not has_active:
                conn.execute("UPDATE strips SET is_active = 0")
                cfg["is_active"] = True
            cur = conn.execute(
                "INSERT INTO strips (name, pin, num_pixels, pixel_order, chipset, frequency, dma, invert, is_active, hardware_enabled, hardware_backend, max_brightness, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cfg["name"], cfg["pin"], cfg["num_pixels"], cfg["pixel_order"], cfg["chipset"],
                 cfg["frequency"], cfg["dma"], int(cfg["invert"]), int(cfg["is_active"]),
                 int(cfg["hardware_enabled"]), cfg["hardware_backend"], cfg["max_brightness"], now, now),
            )
            strip_id = int(cur.lastrowid)
        else:
            if cfg["is_active"]:
                conn.execute("UPDATE strips SET is_active = 0 WHERE id != ?", (strip_id,))
            conn.execute(
                "UPDATE strips SET name = ?, pin = ?, num_pixels = ?, pixel_order = ?, chipset = ?, frequency = ?, dma = ?, "
                "invert = ?, is_active = ?, hardware_enabled = ?, hardware_backend = ?, max_brightness = ?, updated_at = ? WHERE id = ?",
                (cfg["name"], cfg["pin"], cfg["num_pixels"], cfg["pixel_order"], cfg["chipset"],
                 cfg["frequency"], cfg["dma"], int(cfg["invert"]), int(cfg["is_active"]),
                 int(cfg["hardware_enabled"]), cfg["hardware_backend"], cfg["max_brightness"], now, strip_id),
            )
        _sync_strip_links(conn, int(strip_id), linked_strip_ids)
        conn.commit()
        row = conn.execute(
            f"SELECT {STRIP_COLUMNS} FROM strips WHERE id = ?",
            (strip_id,),
        ).fetchone()
        strip = _row_to_strip(row, conn) if row else None
    if strip is None:
        raise RuntimeError("Failed to save strip")
    return strip


def set_active_strip(strip_id: int) -> dict | None:
    with _db() as conn:
        exists = conn.execute("SELECT 1 FROM strips WHERE id = ?", (strip_id,)).fetchone()
        if not exists:
            return None
        conn.execute("UPDATE strips SET is_active = 0")
        conn.execute("UPDATE strips SET is_active = 1, updated_at = ? WHERE id = ?", (_now_iso(), strip_id))
        conn.commit()
    return get_strip(strip_id)


def delete_strip(strip_id: int) -> bool:
    with _db() as conn:
        was_active = conn.execute("SELECT is_active FROM strips WHERE id = ?", (strip_id,)).fetchone()
        cur = conn.execute("DELETE FROM strips WHERE id = ?", (strip_id,))
        conn.execute("DELETE FROM strip_sequences WHERE strip_id = ?", (strip_id,))
        conn.execute("DELETE FROM sequence_strips WHERE strip_id = ?", (strip_id,))
        conn.execute("DELETE FROM strip_links WHERE strip_id = ? OR linked_strip_id = ?", (strip_id, strip_id))
        conn.execute("DELETE FROM group_strips WHERE strip_id = ?", (strip_id,))
        if cur.rowcount and was_active and was_active["is_active"]:
            next_row = conn.execute("SELECT id FROM strips ORDER BY updated_at DESC, id DESC LIMIT 1").fetchone()
            if next_row:
                conn.execute("UPDATE strips SET is_active = 1 WHERE id = ?", (next_row["id"],))
        conn.commit()
        return cur.rowcount > 0

