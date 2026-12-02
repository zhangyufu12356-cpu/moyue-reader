"""书库、阅读进度、书签与设置的本地持久化。"""

from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .models import BookContent, Bookmark, LibraryBook, new_id, now_iso

APP_DIR_NAME = "MoYueReader"

DEFAULT_SETTINGS: Dict[str, object] = {
    "theme": "sepia",
    "font_family": "",
    "font_size": 20,
    "line_height": 1.9,
    "paragraph_spacing": 0.8,
    "page_width": 760,
    "text_align": "justify",
    "library_view": "grid",
    "sort": "recent",
    "sidebar_collapsed": False,
    "show_progress": True,
    "first_run": True,
    "window_geometry": "",
    "reader_topbar": True,
    "confirm_remove": True,
    "last_import_dir": "",
}


def default_data_dir() -> Path:
    override = os.environ.get("MOYUE_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / f".{APP_DIR_NAME.lower()}"


def application_dir() -> Path:
    """程序所在目录。打包后是 exe 所在目录，源码运行时是项目根目录。"""
    if getattr(sys, "frozen", False):
        try:
            return Path(sys.executable).resolve().parent
        except OSError:
            pass
    return Path(__file__).resolve().parent.parent


def _fallback_data_dirs() -> List[Path]:
    candidates: List[Path] = [application_dir() / "墨阅数据"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / APP_DIR_NAME)
    candidates.append(Path.home() / "Documents" / APP_DIR_NAME)
    candidates.append(Path(tempfile.gettempdir()) / f"{APP_DIR_NAME}-data")
    return candidates


def _same_path(left: Path, right: Path) -> bool:
    try:
        return os.path.normcase(os.path.abspath(str(left))) == os.path.normcase(os.path.abspath(str(right)))
    except (OSError, TypeError):
        return False


def _probe_data_dir(directory: Path) -> Tuple[bool, str]:
    """确认目录、配置文件和临时文件都能写入，而不是只看 ACL。"""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if not directory.is_dir():
            return False, "数据路径不是文件夹"
        probe = directory / f".moyue-write-test-{os.getpid()}-{time.time_ns()}"
        with probe.open("wb") as handle:
            handle.write(b"ok")
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            # 某些沙箱允许写入但不允许删除；保留探测文件，但不阻塞读取。
            pass
        for name in ("library.json", "bookmarks.json", "settings.json"):
            config = directory / name
            if not config.exists():
                continue
            try:
                with config.open("r+b"):
                    pass
            except OSError:
                try:
                    os.chmod(config, stat.S_IWRITE)
                    with config.open("r+b"):
                        pass
                except OSError as exc:
                    return False, f"{name} 不可写：{exc}"
        return True, ""
    except OSError as exc:
        return False, str(exc)


class Store:
    def __init__(
        self,
        root: Optional[Path] = None,
        fallback_roots: Optional[List[Path]] = None,
    ) -> None:
        requested = Path(root).expanduser() if root is not None else default_data_dir()
        self.requested_root = requested
        self.original_root = requested
        candidates = [requested]
        candidates.extend(Path(item).expanduser() for item in (fallback_roots if fallback_roots is not None else _fallback_data_dirs()))

        chosen: Optional[Path] = None
        selected_error = ""
        seen = set()
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                resolved = candidate
            key = os.path.normcase(os.path.abspath(str(resolved)))
            if key in seen:
                continue
            seen.add(key)
            writable, error = _probe_data_dir(resolved)
            if writable:
                chosen = resolved
                break
            selected_error = error

        self.read_only = chosen is None
        self.data_notice = ""
        self.root = chosen if chosen is not None else requested
        if chosen is not None and not _same_path(chosen, requested):
            self._migrate_data(requested, chosen)
            self.data_notice = "原数据目录不可写，已自动切换到备用数据目录。"
        elif self.read_only:
            self.data_notice = f"数据目录不可写，本次修改可能无法保存。{selected_error}".strip()

        self.covers_dir = self.root / "covers"
        self.cache_dir = self.root / "cache"
        self._ensure_dirs()
        self.library_file = self.root / "library.json"
        self.bookmarks_file = self.root / "bookmarks.json"
        self.settings_file = self.root / "settings.json"
        self.books: List[LibraryBook] = []
        self.bookmarks: List[Bookmark] = []
        self.settings: Dict[str, object] = dict(DEFAULT_SETTINGS)
        self.last_write_error = ""
        self.on_write_error: Optional[Callable[[str], None]] = None
        self._write_error_notified = False
        self._load_all()

    # ---------- paths & files ----------
    def _ensure_dirs(self) -> None:
        for directory in (self.root, self.covers_dir, self.cache_dir):
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    def _migrate_data(self, source: Path, target: Path) -> None:
        """旧目录不可写时，把已有书库/设置/封面复制到备用目录。"""
        if _same_path(source, target):
            return
        for name in ("library.json", "bookmarks.json", "settings.json"):
            src = source / name
            dst = target / name
            if not src.is_file() or dst.exists():
                continue
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
            except OSError:
                continue
        for subdir in ("covers", "samples"):
            src_dir = source / subdir
            if not src_dir.is_dir():
                continue
            dst_dir = target / subdir
            try:
                dst_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            try:
                children = list(src_dir.iterdir())
            except OSError:
                continue
            for child in children:
                if not child.is_file():
                    continue
                destination = dst_dir / child.name
                if destination.exists():
                    continue
                try:
                    shutil.copyfile(child, destination)
                except OSError:
                    continue

    def cover_path(self, book: LibraryBook) -> Path:
        if not book.cover:
            return Path()
        candidate = Path(book.cover)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        return candidate

    def _report_write_error(self, message: str) -> None:
        self.last_write_error = message
        if self._write_error_notified:
            return
        self._write_error_notified = True
        callback = self.on_write_error
        if callback is not None:
            try:
                callback(message)
            except Exception:
                pass

    def _write_succeeded(self) -> None:
        self.last_write_error = ""
        self._write_error_notified = False

    def _write_json(self, path: Path, data: object) -> bool:
        payload = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        if self.read_only:
            self._report_write_error("数据目录不可写")
            return False
        errors: List[str] = []
        for attempt in range(3):
            temp_path = None
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    try:
                        os.chmod(path, stat.S_IWRITE)
                    except OSError:
                        pass
                fd, temp_name = tempfile.mkstemp(prefix=path.stem + "-", suffix=".tmp", dir=str(path.parent))
                temp_path = Path(temp_name)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_path, path)
                temp_path = None
                self._write_succeeded()
                return True
            except OSError as exc:
                errors.append(str(exc))
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                time.sleep(0.05 * (attempt + 1))
        # 最后退回直接写入；失败也绝不让异常冒到界面。
        try:
            path.write_text(payload, encoding="utf-8")
            self._write_succeeded()
            return True
        except OSError as exc:
            errors.append(str(exc))
        self._report_write_error(errors[-1] if errors else "无法写入数据文件")
        return False

    def _read_json(self, path: Path, default: object) -> object:
        try:
            if not path.exists():
                return default
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError, TypeError):
            return default

    def _load_all(self) -> None:
        library_data = self._read_json(self.library_file, {"books": []})
        if isinstance(library_data, dict):
            raw_books = library_data.get("books", [])
        elif isinstance(library_data, list):
            raw_books = library_data
        else:
            raw_books = []
        self.books = []
        for raw in raw_books:
            if not isinstance(raw, dict):
                continue
            try:
                self.books.append(LibraryBook.from_dict(raw))
            except (TypeError, ValueError):
                continue

        bookmark_data = self._read_json(self.bookmarks_file, {"bookmarks": []})
        raw_bookmarks = bookmark_data.get("bookmarks", []) if isinstance(bookmark_data, dict) else bookmark_data
        self.bookmarks = []
        for raw in raw_bookmarks if isinstance(raw_bookmarks, list) else []:
            if not isinstance(raw, dict):
                continue
            try:
                self.bookmarks.append(Bookmark.from_dict(raw))
            except (TypeError, ValueError):
                continue

        raw_settings = self._read_json(self.settings_file, {})
        if isinstance(raw_settings, dict):
            self.settings = dict(DEFAULT_SETTINGS)
            self.settings.update({k: v for k, v in raw_settings.items() if k in DEFAULT_SETTINGS or k.startswith("_")})

    def save_library(self) -> bool:
        return self._write_json(self.library_file, {"version": 1, "books": [book.to_dict() for book in self.books]})

    def save_bookmarks(self) -> bool:
        return self._write_json(
            self.bookmarks_file,
            {"version": 1, "bookmarks": [bookmark.to_dict() for bookmark in self.bookmarks]},
        )

    def save_settings(self) -> bool:
        return self._write_json(self.settings_file, self.settings)

    # ---------- books ----------
    def find_book(self, book_id: str) -> Optional[LibraryBook]:
        return next((book for book in self.books if book.id == book_id), None)

    def find_by_path(self, path: str) -> Optional[LibraryBook]:
        try:
            target = os.path.normcase(os.path.abspath(path))
        except (OSError, TypeError):
            return None
        for book in self.books:
            candidates = [book.path]
            if book.original_path:
                candidates.append(book.original_path)
            for candidate in candidates:
                try:
                    current = os.path.normcase(os.path.abspath(candidate))
                except (OSError, TypeError):
                    continue
                if current == target:
                    return book
        return None

    def save_cover_bytes(self, book_id: str, data: Optional[bytes]) -> str:
        if not data:
            return ""
        destination = self.covers_dir / f"{book_id}.img"
        try:
            destination.write_bytes(data)
        except OSError:
            return ""
        return str(Path("covers") / destination.name).replace("\\", "/")

    def set_cover_from_file(self, book_id: str, image_path: str) -> str:
        source = Path(image_path)
        try:
            data = source.read_bytes()
        except OSError:
            return ""
        return self.save_cover_bytes(book_id, data)

    def add_book(
        self,
        content: BookContent,
        source_path: str,
        original_path: str = "",
    ) -> LibraryBook:
        existing = self.find_by_path(original_path or source_path)
        if existing is not None:
            return existing
        book_id = new_id()
        cover = self.save_cover_bytes(book_id, content.cover_bytes)
        try:
            size = os.path.getsize(source_path)
        except OSError:
            size = 0
        book = LibraryBook(
            id=book_id,
            path=os.path.abspath(source_path),
            title=(content.title or Path(source_path).stem).strip(),
            original_path=os.path.abspath(original_path or source_path),
            author=(content.author or "佚名").strip(),
            fmt=(content.fmt or "txt").lower(),
            size=size,
            added_at=now_iso(),
            chapter_count=len(content.chapters),
            word_count=content.word_count,
            cover=cover,
            description=content.description,
        )
        self.books.append(book)
        self.save_library()
        return book

    def relink_source(self, book_id: str, path: str) -> Optional[LibraryBook]:
        book = self.find_book(book_id)
        if book is None:
            return None
        target = os.path.abspath(path)
        book.original_path = target
        if book.fmt != "ocr" or not os.path.isfile(book.path):
            book.path = target
            try:
                book.size = os.path.getsize(target)
            except OSError:
                pass
        self.save_library()
        return book

    def update_book_metadata(self, book_id: str, title: str, author: str) -> None:
        book = self.find_book(book_id)
        if not book:
            return
        book.title = title.strip() or book.title
        book.author = author.strip() or "佚名"
        self.save_library()

    def touch_book(self, book_id: str) -> Optional[LibraryBook]:
        book = self.find_book(book_id)
        if not book:
            return None
        book.touch()
        self.save_library()
        return book

    def record_progress(
        self,
        book_id: str,
        chapter_index: int,
        chapter_ratio: float,
        chapter_count: int,
        total_progress: Optional[float] = None,
        chapter_title: str = "",
    ) -> None:
        book = self.find_book(book_id)
        if not book:
            return
        book.chapter_index = max(0, int(chapter_index))
        book.chapter_count = max(0, int(chapter_count or book.chapter_count))
        book.chapter_title = chapter_title or book.chapter_title
        ratio = max(0.0, min(1.0, float(chapter_ratio)))
        book.chapter_ratio = ratio
        if total_progress is None:
            if book.chapter_count > 0:
                total_progress = (book.chapter_index + ratio) / book.chapter_count
            else:
                total_progress = 0.0
        book.progress = max(0.0, min(1.0, float(total_progress)))
        book.touch()
        self.save_library()

    def remove_book(self, book_id: str) -> bool:
        book = self.find_book(book_id)
        if not book:
            return False
        self.books = [item for item in self.books if item.id != book_id]
        self.bookmarks = [mark for mark in self.bookmarks if mark.book_id != book_id]
        if book.cover:
            try:
                self.cover_path(book).unlink(missing_ok=True)
            except OSError:
                pass
        self.save_library()
        self.save_bookmarks()
        return True

    def sorted_books(self, sort: str = "recent") -> List[LibraryBook]:
        books = list(self.books)
        if sort == "title":
            books.sort(key=lambda book: (book.title or "").lower())
        elif sort == "added":
            books.sort(key=lambda book: book.added_at or "", reverse=True)
        elif sort == "progress":
            books.sort(key=lambda book: book.progress, reverse=True)
        else:
            books.sort(key=lambda book: book.last_opened or book.added_at or "", reverse=True)
        return books

    def recently_read(self, limit: int = 12) -> List[LibraryBook]:
        books = [book for book in self.books if book.last_opened]
        books.sort(key=lambda book: book.last_opened, reverse=True)
        return books[:limit]

    # ---------- bookmarks ----------
    def bookmarks_for_book(self, book_id: str) -> List[Bookmark]:
        result = [mark for mark in self.bookmarks if mark.book_id == book_id]
        result.sort(key=lambda mark: (mark.chapter_index, mark.chapter_ratio))
        return result

    def add_bookmark(
        self,
        book_id: str,
        chapter_index: int,
        chapter_title: str,
        chapter_ratio: float,
        progress: float,
        snippet: str = "",
        note: str = "",
    ) -> Bookmark:
        ratio = max(0.0, min(1.0, float(chapter_ratio)))
        for existing in self.bookmarks:
            if (
                existing.book_id == book_id
                and existing.chapter_index == int(chapter_index)
                and abs(existing.chapter_ratio - ratio) < 0.012
            ):
                if note:
                    existing.note = note
                    self.save_bookmarks()
                return existing
        mark = Bookmark(
            id=new_id(),
            book_id=book_id,
            chapter_index=int(chapter_index),
            chapter_title=chapter_title,
            chapter_ratio=ratio,
            progress=max(0.0, min(1.0, float(progress))),
            snippet=snippet[:160],
            note=note[:300],
            created_at=now_iso(),
        )
        self.bookmarks.append(mark)
        self.save_bookmarks()
        return mark

    def remove_bookmark(self, bookmark_id: str) -> bool:
        before = len(self.bookmarks)
        self.bookmarks = [mark for mark in self.bookmarks if mark.id != bookmark_id]
        if len(self.bookmarks) != before:
            self.save_bookmarks()
            return True
        return False

    def recent_bookmark(self, book_id: str, chapter_index: int, chapter_ratio: float) -> Optional[Bookmark]:
        for mark in self.bookmarks:
            if (
                mark.book_id == book_id
                and mark.chapter_index == chapter_index
                and abs(mark.chapter_ratio - chapter_ratio) < 0.02
            ):
                return mark
        return None

    # ---------- settings ----------
    def update_settings(self, **values: object) -> None:
        self.settings.update(values)
        self.save_settings()

    def set_setting(self, key: str, value: object) -> None:
        self.settings[key] = value
        self.save_settings()

    @property
    def first_run(self) -> bool:
        return bool(self.settings.get("first_run", True))

    def finish_first_run(self) -> None:
        self.settings["first_run"] = False
        self.save_settings()
