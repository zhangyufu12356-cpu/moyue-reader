"""从正文中识别注释，供阅读页生成可点击标记和侧边栏。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

_NOTE_HEADING_RE = re.compile(
    r"^\s*(?:注\s*释|注|原注|脚注|注释与参考|注释和参考|参考文献)\s*[:：]?\s*$"
)
_NOTE_DEF_RE = re.compile(
    r"^\s*(?:注\s*)?"
    r"(?:(?P<open>[\(\[（〔【])\s*(?P<num>[0-9０-９]{1,4}|[一二三四五六七八九十百]{1,4})"
    r"\s*(?P<close>[\)\]）〕】])?"
    r"|(?P<plain>[0-9]{1,3})\s*(?P<sep>[.、:：])"
    r"|(?P<circle>[①-⑳]))"
    r"\s*(?P<text>.+?)\s*$"
)
_MARKER_RE = re.compile(
    r"(?P<bracket>[\(\[（〔【])\s*(?P<num>[0-9０-９]{1,4}|[一二三四五六七八九十百]{1,4})"
    r"\s*(?P<close>[\)\]）〕】])?"
    r"|(?P<circle>[①-⑳])"
)
_PAGE_NUMBER_RE = re.compile(r"^\s*(?:[-—–·]\s*)?[0-9]{1,4}\s*(?:[-—–·])?\s*$")
_CIRCLED = {chr(0x2460 + index): index + 1 for index in range(20)}
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


@dataclass(frozen=True)
class Note:
    key: str
    label: str
    text: str
    missing: bool = False


@dataclass(frozen=True)
class NoteExtraction:
    body: str
    notes: List[Note]

    @property
    def by_key(self) -> Dict[str, Note]:
        return {note.key: note for note in self.notes}


def _normalize_number(value: str) -> Optional[str]:
    value = value.strip().replace("０", "0").replace("１", "1").replace("２", "2").replace("３", "3")
    value = value.replace("４", "4").replace("５", "5").replace("６", "6").replace("７", "7")
    value = value.replace("８", "8").replace("９", "9")
    if not value:
        return None
    if value in _CIRCLED:
        return str(_CIRCLED[value])
    if value.isdigit():
        return str(int(value))
    if all(char in _CN_DIGITS for char in value):
        result = 0
        for char in value:
            result = result * 10 + _CN_DIGITS[char]
        return str(result) if result else None
    if value == "十":
        return "10"
    if value.endswith("十") and len(value) == 2 and value[0] in _CN_DIGITS:
        return str(_CN_DIGITS[value[0]] * 10)
    if "十" in value:
        left, _, right = value.partition("十")
        if left in _CN_DIGITS and (not right or all(char in _CN_DIGITS for char in right)):
            result = _CN_DIGITS[left] * 10
            if right:
                result += _CN_DIGITS[right] if len(right) == 1 else int(right)
            return str(result)
    return None


def _definition(value: re.Match) -> Optional[Tuple[str, str, str]]:
    if value.group("circle"):
        key = _normalize_number(value.group("circle"))
        label = value.group("circle")
    else:
        raw = value.group("num") if value.group("num") is not None else value.group("plain")
        key = _normalize_number(raw or "")
        label = (value.group("open") or "") + (raw or "") + (value.group("close") or "")
    if not key:
        return None
    text = (value.group("text") or "").strip()
    if not text:
        return None
    return key, label, text


def _find_heading(lines: List[str]) -> int:
    found = -1
    for index, line in enumerate(lines):
        if _NOTE_HEADING_RE.match(line):
            found = index
    return found


def _find_trailing_note_start(lines: List[str]) -> int:
    """没有“注释”标题时，仅把章节末尾连续的编号定义视为注释。"""
    nonempty = [index for index, line in enumerate(lines) if line.strip()]
    if len(nonempty) < 3:
        return -1
    definitions = [index for index, line in enumerate(lines) if _NOTE_DEF_RE.match(line)]
    if len(definitions) < 2:
        return -1
    start = definitions[0]
    if nonempty[-1] < start:
        return -1
    # 章节末尾必须是定义或定义续行；开头不能把正文中的编号列表误收。
    tail = [line for line in lines[start:] if line.strip()]
    if len(tail) > len(definitions) + 3:
        return -1
    return start


def looks_like_note_definition(text: str) -> bool:
    return bool(_NOTE_DEF_RE.match((text or "").strip()))


def _parse_notes(lines: Iterable[str]) -> List[Note]:
    notes: List[Note] = []
    current: Optional[List[str]] = None
    current_key = ""
    current_label = ""

    def flush() -> None:
        nonlocal current, current_key
        if current_key and current is not None:
            text = "\n".join(part for part in current if part).strip()
            if text:
                notes.append(Note(key=current_key, label=current_label or current_key, text=text))
        current = None
        current_key = ""

    for raw in lines:
        line = raw.strip()
        if not line or _PAGE_NUMBER_RE.match(line):
            continue
        match = _NOTE_DEF_RE.match(line)
        if match:
            parsed = _definition(match)
            if parsed:
                flush()
                current_key, current_label, text = parsed
                current = [text]
                continue
        if current is not None:
            current.append(line)
    flush()
    # 同一编号只保留第一次出现，避免 OCR 重复行。
    unique: List[Note] = []
    seen = set()
    for note in notes:
        if note.key in seen:
            continue
        seen.add(note.key)
        unique.append(note)
    return unique


def extract_notes(text: str) -> NoteExtraction:
    """把章节末尾的“注释”区拆出来；无法识别时原文保持不变。"""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    heading = _find_heading(lines)
    start = heading + 1 if heading >= 0 else _find_trailing_note_start(lines)
    if start < 0:
        return NoteExtraction(body=normalized, notes=[])
    notes = _parse_notes(lines[start:])
    if not notes:
        return NoteExtraction(body=normalized, notes=[])
    body = "\n".join(lines[:heading if heading >= 0 else start]).rstrip()
    known = {note.key for note in notes}
    numeric = [int(note.key) for note in notes if note.key.isdigit()]
    upper = (max(numeric) + 20) if numeric else 200
    for _, _, key in note_marker_matches(body):
        if key in known:
            continue
        if key.isdigit() and int(key) > upper:
            continue
        known.add(key)
        notes.append(
            Note(
                key=key,
                label=f"[{key}]",
                text="（未识别到对应注释内容，请核对原书扫描页）",
                missing=True,
            )
        )
    return NoteExtraction(body=body, notes=notes)


def note_marker_matches(text: str) -> List[Tuple[int, int, str]]:
    """返回正文中的注释标记（起止偏移、规范化编号）。"""
    matches: List[Tuple[int, int, str]] = []
    for match in _MARKER_RE.finditer(text or ""):
        raw = match.group("circle") or match.group("num")
        key = _normalize_number(raw or "")
        if key:
            matches.append((match.start(), match.end(), key))
    return matches
