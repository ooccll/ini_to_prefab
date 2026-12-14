"""Shared metadata preview and format-preserving JSON serialization."""
import codecs
from dataclasses import dataclass, field
import json
from pathlib import Path
import re


@dataclass
class SlicePlan:
    target_root: Path
    allowed_roots: tuple[Path, ...]
    changes: list[dict] = field(default_factory=list)
    matching: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    expected: dict[Path, str | None] = field(default_factory=dict, repr=False)
    png_sizes: dict[Path, tuple[int, int]] = field(default_factory=dict, repr=False)
    outputs: dict[Path, bytes] = field(default_factory=dict, repr=False)

    @property
    def unchanged(self):
        return len(self.matching)


def encode_json(value, original):
    # Keep key order, unknown fields, existing paths, and the original file's
    # indentation, newline style and BOM. The atlas generator also normalizes
    # strings as paths, which would change unrelated fields in an existing file.
    text = original.decode('utf-8-sig')
    indentation = re.search(r'\n([ \t]*)\S', text)
    if indentation:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indentation[1])
    else:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    if text.endswith('\n'):
        result += '\n'
    if '\r\n' in text:
        result = result.replace('\n', '\r\n')
    return result.encode('utf-8-sig' if original.startswith(codecs.BOM_UTF8) else 'utf-8')
