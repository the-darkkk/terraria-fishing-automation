"""Reads config.toml. Anything missing from it falls back to DEFAULTS."""
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

FILE = Path(__file__).with_name("config.toml")

DEFAULTS = {
    "detection": {"threshold": 0.85},
    "audio": {"source": "game"},
    "keys": {"start_pause": "F5", "quit": "F6"},
    "panel": {"show": True, "opacity": 0.8, "top": 8},
    "timing": {"reaction": [0.08, 0.25], "recast": [1.2, 1.8],
               "land_timeout": 3.0, "settle": 0.7, "bite_timeout": 90.0},
    "limits": {"failed_casts": 10, "casts_without_bite": 3},
    "game": {"window_titles": ["Terraria:", "tModLoader"],
             "processes": ["Terraria.exe", "tModLoader.exe", "dotnet.exe"]},
}


def key_code(name):
    """Windows virtual-key code of F1-F24, a letter or a digit; None if it is something else."""
    name = name.upper()
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name)
    if name[:1] == "F" and name[1:].isdecimal() and 1 <= int(name[1:]) <= 24:
        return 0x6F + int(name[1:])
    return None


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def problem(name, value, default):
    """What is wrong with a value, or None."""
    if isinstance(default, bool):
        return None if isinstance(value, bool) else "must be true or false"
    if name in ("threshold", "opacity"):
        return None if number(value) and 0 < value <= 1 else "must be between 0 and 1"
    if name == "source":
        return None if value in ("game", "all") else 'must be "game" or "all"'
    if name in ("reaction", "recast"):
        good = isinstance(value, list) and len(value) == 2 and all(map(number, value)) and 0 <= value[0] <= value[1]
        return None if good else "must be two numbers, smallest first, like [0.1, 0.3]"
    if name in ("start_pause", "quit"):
        return None if isinstance(value, str) and key_code(value) else "must be F1-F24, a letter or a digit"
    if isinstance(default, list):
        good = isinstance(value, list) and value and all(isinstance(v, str) and v for v in value)
        return None if good else "must be a list of texts"
    if isinstance(default, int):
        return None if type(value) is int and value >= 0 else "must be a whole number"
    return None if number(value) and value >= 0 else "must be a number"


def load(path=FILE):
    """Return the settings as cfg.section.name, or exit with a readable message."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        sys.exit(f"{path.name}: {error}")
    errors = [f"unknown section [{s}]" for s in data if s not in DEFAULTS]
    result = SimpleNamespace()
    for section, defaults in DEFAULTS.items():
        given = data.get(section, {})
        if not isinstance(given, dict):
            errors.append(f"{section} must be a [section]")
            continue
        errors += [f"unknown setting {section}.{k}" for k in given if k not in defaults]
        values = {k: given.get(k, default) for k, default in defaults.items()}
        for k, value in values.items():
            wrong = problem(k, value, defaults[k])
            if wrong:
                errors.append(f"{section}.{k} {wrong}, not {value!r}")
        setattr(result, section, SimpleNamespace(**values))
    if not errors and key_code(result.keys.start_pause) == key_code(result.keys.quit):
        errors.append("keys.start_pause and keys.quit must be different")
    if errors:
        sys.exit("\n".join(f"{path.name}: {e}" for e in errors))
    return result
