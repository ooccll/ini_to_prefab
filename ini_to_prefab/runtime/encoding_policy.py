"""Shared text encoding policy for encoding-safe text rewrites."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, NamedTuple


DEFAULT_TEXT_ENCODING = "utf-8"
FORCE_GB18030_PATHS: list[str] = [
    r"assets\Tab\UIViewTab.xls",
    r"assets\Tab\UIPrefabTab.xls",
]
FORCE_GB18030_SUFFIXES: set[str] = {
    ".ini",
    ".lua",
}

class EncodingDecision(NamedTuple):
    encoding: str
    had_bom: bool
    source: str
    # Original line ending of the file: "lf", "crlf", "mixed", or "none".
    # Preserved on write-back so LF repos are not silently converted to CRLF.
    line_ending: str = "lf"


class LoadedTextFile(NamedTuple):
    path: Path
    text: str
    decision: EncodingDecision


def has_utf8_bom(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as fh:
        return fh.read(3) == b"\xef\xbb\xbf"


def normalize_rule_path(path: Path | str) -> str:
    return str(Path(path)).replace("\\", "/").lower()


def should_force_gb18030(path: Path) -> bool:
    normalized = normalize_rule_path(path)
    if path.suffix.lower() in {suffix.lower() for suffix in FORCE_GB18030_SUFFIXES}:
        return True
    for rule in FORCE_GB18030_PATHS:
        raw_rule = str(rule)
        normalized_rule = normalize_rule_path(raw_rule)
        if Path(raw_rule).is_absolute():
            if normalized == normalized_rule or normalized.startswith(normalized_rule.rstrip("/") + "/"):
                return True
            continue
        suffix_rule = "/" + normalized_rule.lstrip("/")
        if normalized.endswith(suffix_rule):
            return True
    return False


def detect_text_encoding(path: Path) -> EncodingDecision:
    if should_force_gb18030(path):
        return EncodingDecision("gb18030", False, "forced_gb18030_rule")
    if has_utf8_bom(path):
        return EncodingDecision("utf-8-sig", True, "utf8_bom")

    raw = path.read_bytes()
    try:
        raw.decode("utf-8")
        return EncodingDecision("utf-8", False, "utf8")
    except UnicodeDecodeError:
        pass

    try:
        raw.decode("gb18030")
        return EncodingDecision("gb18030", False, "gb18030_fallback")
    except UnicodeDecodeError as exc:
        raise UnicodeDecodeError(
            exc.encoding,
            exc.object,
            exc.start,
            exc.end,
            f"Unable to decode {path} as UTF-8 or GB18030",
        ) from exc


def detect_line_ending(path: Path) -> str:
    """Probe the dominant line ending from raw bytes.

    Returns "lf", "crlf", "mixed", or "none" (no newlines at all).
    Based on byte counts so it is independent of how the text was decoded.
    """
    raw = path.read_bytes()
    crlf = raw.count(b"\r\n")
    lf_only = raw.count(b"\n") - crlf
    if crlf == 0 and lf_only == 0:
        return "none"
    if lf_only == 0:
        return "crlf"
    if crlf == 0:
        return "lf"
    return "mixed"


def load_text_with_resolved_encoding(path: Path) -> tuple[str, EncodingDecision]:
    if not path:
        raise ValueError("Path is empty.")
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    decision = detect_text_encoding(path)
    line_ending = detect_line_ending(path)
    decision = decision._replace(line_ending=line_ending)
    return path.read_text(encoding=decision.encoding), decision


def resolve_write_decision(
    input_path: Path,
    output_path: Path,
    input_decision: EncodingDecision,
) -> EncodingDecision:
    if output_path != input_path and output_path.is_file():
        detected = detect_text_encoding(output_path)
        return detected._replace(line_ending=detect_line_ending(output_path))
    return input_decision


def save_text_atomic(path: Path, text: str, decision: EncodingDecision) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    # Loading normalized line endings to single LF. Restore the original line ending
    # now so LF repos are not silently converted to CRLF. Python's default newline=None
    # would translate LF to os.linesep on write; newline="" disables that.
    line_ending = decision.line_ending
    if line_ending == "crlf":
        text = text.replace("\n", "\r\n")
    temp_path.write_text(text, encoding=decision.encoding, newline="")
    temp_path.replace(path)


def load_text_file(path: Path | str) -> LoadedTextFile:
    resolved_path = Path(path)
    text, decision = load_text_with_resolved_encoding(resolved_path)
    return LoadedTextFile(resolved_path, text, decision)


def write_text_file(
    path: Path | str,
    text: str,
    decision: EncodingDecision,
) -> LoadedTextFile:
    resolved_path = Path(path)
    save_text_atomic(resolved_path, text, decision)
    return load_text_file(resolved_path)


def verify_expected_texts(text: str, expected_texts: list[str]) -> None:
    if not expected_texts:
        return
    missing = [item for item in expected_texts if item not in text]
    if missing:
        raise ValueError(f"Expected text not found after write: {missing}")


def verify_no_obvious_encoding_damage(
    text: str,
    *,
    fail_on_replacement_char: bool = True,
    fail_on_question_run: bool = False,
) -> None:
    if fail_on_replacement_char and "\ufffd" in text:
        raise ValueError("Detected replacement character '\\ufffd' in text.")
    if fail_on_question_run and re.search(r"\?{2,}", text):
        raise ValueError("Detected suspicious question-mark run in text.")


def rewrite_text_file(
    input_path: Path | str,
    transform: Callable[[str], str],
    *,
    output_path: Path | str | None = None,
    expected_texts: list[str] | None = None,
    fail_on_replacement_char: bool = True,
    fail_on_question_run: bool = False,
) -> LoadedTextFile:
    loaded = load_text_file(input_path)
    target_path = Path(output_path) if output_path else loaded.path
    output_text = transform(loaded.text)
    if output_text is None:
        raise RuntimeError("transform() returned None.")
    write_decision = resolve_write_decision(loaded.path, target_path, loaded.decision)
    written = write_text_file(target_path, output_text, write_decision)
    verify_expected_texts(written.text, expected_texts or [])
    verify_no_obvious_encoding_damage(
        written.text,
        fail_on_replacement_char=fail_on_replacement_char,
        fail_on_question_run=fail_on_question_run,
    )
    return written


def replace_text_once(text: str, old: str, new: str) -> str:
    if old not in text:
        raise ValueError(f"Text to replace was not found: {old!r}")
    return text.replace(old, new, 1)


def replace_text_all(text: str, old: str, new: str) -> str:
    if old not in text:
        raise ValueError(f"Text to replace was not found: {old!r}")
    return text.replace(old, new)


def ensure_contains(text: str, needle: str) -> None:
    if needle not in text:
        raise ValueError(f"Expected text not found: {needle!r}")
