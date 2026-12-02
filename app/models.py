"""应用的数据模型。保持为普通 dataclass，便于 JSON 持久化与单元测试。"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class Chapter:
    title: str
    text: str
    start: int = 0
    level: int = 1


@dataclass
class BookContent:
    title: str
    author: str
    fmt: str
    chapters: List[Chapter]
    encoding: str = ""
    cover_bytes: Optional[bytes] = None
    description: str = ""
    source_path: str = ""
    word_count: int = 0

    def __post_init__(self) -> None:
        if not self.word_count:
            self.word_count = count_words("".join(c.text for c in self.chapters))


@dataclass
class LibraryBook:
    id: str
    path: str
    title: str
    original_path: str = ""
    author: str = "佚名"
    fmt: str = "txt"
    size: int = 0
    added_at: str = field(default_factory=now_iso)
    last_opened: str = ""
    progress: float = 0.0
    chapter_index: int = 0
    chapter_ratio: float = 0.0
    chapter_count: int = 0
    chapter_title: str = ""
    word_count: int = 0
    cover: str = ""
    description: str = ""

    @property
    def available(self) -> bool:
        try:
            return os.path.isfile(self.path)
        except OSError:
            return False

    @property
    def source_path(self) -> str:
        """原文件路径；OCR 书籍的阅读副本 path 与原件 original_path 不同。"""
        return self.original_path or self.path

    @property
    def source_available(self) -> bool:
        try:
            return os.path.isfile(self.source_path)
        except OSError:
            return False

    @property
    def progress_percent(self) -> int:
        return max(0, min(100, int(round(self.progress * 100))))

    @property
    def author_display(self) -> str:
        return (self.author or "佚名").strip()

    @property
    def format_display(self) -> str:
        return (self.fmt or "txt").upper()

    @property
    def word_display(self) -> str:
        if self.word_count >= 10000:
            value = self.word_count / 10000
            text = f"{value:.1f}".rstrip("0").rstrip(".")
            return f"{text} 万字"
        return f"{self.word_count} 字"

    def touch(self) -> None:
        self.last_opened = now_iso()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "path": self.path,
            "title": self.title,
            "original_path": self.original_path,
            "author": self.author,
            "fmt": self.fmt,
            "size": self.size,
            "added_at": self.added_at,
            "last_opened": self.last_opened,
            "progress": self.progress,
            "chapter_index": self.chapter_index,
            "chapter_ratio": self.chapter_ratio,
            "chapter_count": self.chapter_count,
            "chapter_title": self.chapter_title,
            "word_count": self.word_count,
            "cover": self.cover,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LibraryBook":
        values = dict(data or {})
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        values = {k: v for k, v in values.items() if k in allowed}
        values.setdefault("id", new_id())
        values.setdefault("path", "")
        values.setdefault("title", "未命名")
        values.setdefault("original_path", "")
        values.setdefault("author", "佚名")
        values.setdefault("fmt", "txt")
        try:
            values["progress"] = float(values.get("progress", 0.0) or 0.0)
            values["chapter_ratio"] = float(values.get("chapter_ratio", 0.0) or 0.0)
            values["chapter_index"] = int(values.get("chapter_index", 0) or 0)
            values["chapter_count"] = int(values.get("chapter_count", 0) or 0)
            values["word_count"] = int(values.get("word_count", 0) or 0)
            values["size"] = int(values.get("size", 0) or 0)
        except (TypeError, ValueError):
            pass
        values["progress"] = max(0.0, min(1.0, values.get("progress", 0.0)))
        return cls(**values)


@dataclass
class Bookmark:
    id: str
    book_id: str
    chapter_index: int
    chapter_title: str
    chapter_ratio: float
    progress: float
    snippet: str = ""
    note: str = ""
    created_at: str = field(default_factory=now_iso)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "book_id": self.book_id,
            "chapter_index": self.chapter_index,
            "chapter_title": self.chapter_title,
            "chapter_ratio": self.chapter_ratio,
            "progress": self.progress,
            "snippet": self.snippet,
            "note": self.note,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Bookmark":
        values = dict(data or {})
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        values = {k: v for k, v in values.items() if k in allowed}
        values.setdefault("id", new_id())
        values.setdefault("book_id", "")
        values.setdefault("chapter_index", 0)
        values.setdefault("chapter_title", "")
        values.setdefault("chapter_ratio", 0.0)
        values.setdefault("progress", 0.0)
        values.setdefault("snippet", "")
        values.setdefault("note", "")
        try:
            values["chapter_index"] = int(values.get("chapter_index", 0))
            values["chapter_ratio"] = max(0.0, min(1.0, float(values.get("chapter_ratio", 0.0))))
            values["progress"] = max(0.0, min(1.0, float(values.get("progress", 0.0))))
        except (TypeError, ValueError):
            pass
        return cls(**values)

    @property
    def date_display(self) -> str:
        try:
            dt = datetime.fromisoformat(self.created_at)
            return dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            return self.created_at

    @property
    def progress_percent(self) -> int:
        return int(round(self.progress * 100))


CJK_RE = None


def count_words(text: str) -> int:
    """中文按字、英文按词估算字数，和常见阅读器的口径接近。"""
    import re

    if not text:
        return 0
    cjk = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", text)
    latin = re.findall(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*", text)
    return len(cjk) + len(latin)
