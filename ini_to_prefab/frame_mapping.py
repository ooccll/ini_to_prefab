"""Official JSON frame numbers are authoritative; filenames are opaque keys."""
from pathlib import Path
import re

from .toolkit import read_json


def legacy_key(name: str) -> tuple[int, int | None]:
    match = re.search(r'_(\d+)(?:__slice(10|11|12|17|18|19))?\.(?:png|tga)$', name, re.I)
    if not match:
        raise ValueError(f'Cannot reliably identify existing atlas frame: {name}')
    return int(match[1]), int(match[2]) if match[2] else None


def frame_mapping(names, entries=None, *, require_explicit=False) -> dict[str, tuple[int, int | None]]:
    """Map names to (source index, old alias kind), validating a whole bundle.

    Mixed/malformed explicit indices never fall back to filename parsing. Legacy
    aliases are recognized only in bundles with no explicit frame fields.
    """
    names = list(names)
    if any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
        raise ValueError('Invalid or duplicate atlas frame names')
    rows = []
    if entries is not None:
        if not isinstance(entries, list) or any(not isinstance(e, dict) for e in entries):
            raise ValueError('Atlas JSON must be a list of objects')
        rows = [e for e in entries if not (e.get('name') == 'animates' and isinstance(e.get('animates'), dict))]
        keys = [e.get('name') for e in rows]
        if any(not isinstance(k, str) or not k for k in keys) or len(set(keys)) != len(keys):
            raise ValueError('Invalid or duplicate JSON frame names')
        if set(keys) != set(names):
            raise ValueError('Atlas JSON and PLIST/META frame names differ')
    explicit = any('frame' in e for e in rows)
    if require_explicit and (not rows or not explicit):
        raise ValueError('Official atlas JSON is missing frame fields')
    if explicit:
        indices = [e.get('frame') for e in rows]
        if any(type(i) is not int or i < 0 for i in indices) or len(set(indices)) != len(indices):
            raise ValueError('Invalid, missing or duplicate JSON frame indices')
        return {e['name']: (e['frame'], None) for e in rows}
    result = {name: legacy_key(name) for name in names}
    if len(set(result.values())) != len(result):
        raise ValueError('Ambiguous existing atlas frame identities')
    return result


def read_frame_mapping(base: Path, names) -> dict[str, tuple[int, int | None]]:
    json_path = Path(str(base) + '.json')
    return frame_mapping(names, read_json(json_path) if json_path.is_file() else None)


def text_dependency(source: Path) -> tuple[Path, str | None]:
    from .toolkit import sha256
    txt = source.with_suffix('.txt').resolve()
    return txt, sha256(txt) if txt.is_file() else None
