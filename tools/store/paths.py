"""Every path and setting of the principal store, derived from PRINCIPAL_HOME (CONTRACT "Paths and environment").

Tests set PRINCIPAL_HOME to a temporary directory; nothing here creates a file."""
from __future__ import annotations

import os

SLOT, NSLOT = 512, 2048                      # journal.bin and calls.bin: 1 MiB each
SCHEMA_VERSION = 3
BACKUPS_KEPT = 7


def _env(env):
    return os.environ if env is None else env


def home(h: str | None = None, env=None) -> str:
    if h:
        return os.path.abspath(h)
    v = _env(env).get("PRINCIPAL_HOME")
    return os.path.abspath(v) if v else os.path.join(os.path.expanduser("~"), ".claude", "principal")


def confdir():
    """`hypo.confdir`, the one reader of where the plugin's state config lives (build10: PRINCIPAL_CONFIG_DIR)."""
    import sys
    tools = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if tools not in sys.path:
        sys.path.insert(0, tools)
    from hypo import confdir as module
    return module


def state_json(h=None):
    return os.path.join(home(h), "state.json")


def store_dir(h=None):
    return os.path.join(home(h), "store")


def db(h=None):
    return os.path.join(store_dir(h), "principal.db")


def backup_dir(h=None):
    return os.path.join(store_dir(h), "backup")


def journal_bin(h=None):
    return os.path.join(home(h), "journal.bin")


def calls_bin(h=None):
    return os.path.join(home(h), "calls.bin")


def payload_dir(h=None):
    return os.path.join(home(h), "payload")


def payload_file(attempt_id: str, h=None):
    return os.path.join(payload_dir(h), attempt_id + ".json")


def _int(name, default, env=None):
    try:
        return int(_env(env).get(name, default))
    except ValueError:
        return default


def min_free(env=None) -> int:
    return _int("PRINCIPAL_MIN_FREE", 209715200, env)


def warn_free(env=None) -> int:
    return _int("PRINCIPAL_WARN_FREE", 5368709120, env)


def busy_ms(env=None) -> int:
    return _int("PRINCIPAL_BUSY_MS", 10000, env)


def fault(env=None) -> str:
    """Test-only fault injection: kill_before_commit|kill_after_commit|readback|sleep_in_begin|kill_after_link."""
    return _env(env).get("PRINCIPAL_FAULT", "")
