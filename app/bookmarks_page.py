"""书签管理页。"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .models import Bookmark, LibraryBook
from .storage import Store
from .theme import Theme, icon, icon_pixmap
from .widgets import CoverWidget, IconButton


class BookmarkRow(QFrame):
    open_requested = Signal(str, int, float)
    delete_requested = Signal(str)

    def __init__(
        self,
        bookmark: Bookmark,
        book: LibraryBook,
        theme: Theme,
        cover_path: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.bookmark = bookmark
        self.book = book
        self.setObjectName("BookRow")
        self.setCursor(Qt.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 13, 14, 13)
        layout.setSpacing(14)
        cover = CoverWidget(book.title, book.author_display, self)
        cover.setFixedSize(54, 75)
        if cover_path:
            cover.set_cover(cover_path)
        layout.addWidget(cover, 0, Qt.AlignTop)

        content = QVBoxLayout()
        content.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel(book.title, self)
        title.setStyleSheet("font-size: 14px; font-weight: 600;")
        title_row.addWidget(title)
        format_tag = QLabel(book.format_display, self)
        format_tag.setObjectName("Faint")
        title_row.addWidget(format_tag)
        if not book.available:
            missing = QLabel("文件已移动", self)
            missing.setObjectName("MissingBadge")
            title_row.addWidget(missing)
        title_row.addStretch(1)
        self.percent = QLabel(f"{bookmark.progress_percent}%", self)
        self.percent.setObjectName("Faint")
        title_row.addWidget(self.percent)
        content.addLayout(title_row)
        chapter = QLabel(f"{bookmark.chapter_title}   ·   {bookmark.date_display}", self)
        chapter.setObjectName("CardMeta")
        content.addWidget(chapter)
        snippet_text = bookmark.snippet or "（此处没有摘录）"
        if bookmark.note:
            snippet_text = f"笔记：{bookmark.note}   {snippet_text}"
        snippet = QLabel(snippet_text, self)
        snippet.setObjectName("Muted")
        snippet.setWordWrap(True)
        snippet.setMaximumHeight(40)
        content.addWidget(snippet)
        content.addStretch(1)
        layout.addLayout(content, 1)

        actions = QVBoxLayout()
        actions.setSpacing(6)
        open_button = QPushButton("继续阅读", self)
        open_button.setObjectName("Ghost")
        open_button.setCursor(Qt.PointingHandCursor)
        open_button.clicked.connect(self._open)
        actions.addWidget(open_button, 0, Qt.AlignRight)
        self.delete_button = IconButton("trash", "删除书签", theme.faint, 16, 30, self)
        self.delete_button.clicked.connect(self._delete)
        actions.addWidget(self.delete_button, 0, Qt.AlignRight)
        actions.addStretch(1)
        layout.addLayout(actions)

    def _open(self) -> None:
        self.open_requested.emit(self.book.id, self.bookmark.chapter_index, self.bookmark.chapter_ratio)

    def _delete(self) -> None:
        self.delete_requested.emit(self.bookmark.id)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.position().toPoint())
            # 点击按钮时不触发整行打开。
            if child is None or not isinstance(child, (QPushButton, IconButton)):
                self._open()
        super().mouseReleaseEvent(event)


class BookmarksPage(QWidget):
    open_bookmark = Signal(str, int, float)
    delete_bookmark = Signal(str)

    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self._theme = theme
        self._rows = []
        self.setObjectName("ContentArea")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        root.addWidget(self.scroll)
        self.body = QWidget(self.scroll)
        self.body.setObjectName("ScrollBody")
        self.scroll.setWidget(self.body)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(40, 28, 40, 40)
        layout.setSpacing(0)
        self.title = QLabel("书签", self.body)
        self.title.setObjectName("PageTitle")
        layout.addWidget(self.title)
        self.subtitle = QLabel("把喜欢的段落留在此处，随时回来。", self.body)
        self.subtitle.setObjectName("PageSubtitle")
        layout.addWidget(self.subtitle)
        layout.addSpacing(26)
        self.list_holder = QWidget(self.body)
        self.list_layout = QVBoxLayout(self.list_holder)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(10)
        layout.addWidget(self.list_holder)
        layout.addStretch(1)
        self.empty_holder = QWidget(self.body)
        self.empty_layout = QVBoxLayout(self.empty_holder)
        self.empty_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.empty_holder)
        layout.addStretch(1)
        self.refresh()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.refresh(preserve_scroll=True)

    def refresh(self, preserve_scroll: bool = True) -> None:
        position = self.scroll.verticalScrollBar().value() if preserve_scroll else 0
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows = []
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        while self.empty_layout.count():
            item = self.empty_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        marks = sorted(self.store.bookmarks, key=lambda mark: mark.created_at, reverse=True)
        valid = []
        for mark in marks:
            book = self.store.find_book(mark.book_id)
            if book is not None:
                valid.append((mark, book))
        self.subtitle.setText(f"共 {len(valid)} 条书签  ·  把喜欢的段落留在此处。" if valid else "把喜欢的段落留在此处，随时回来。")

        if not valid:
            self.list_holder.hide()
            self.empty_holder.show()
            self._build_empty()
        else:
            self.empty_holder.hide()
            self.list_holder.show()
            for mark, book in valid:
                cover_path = ""
                path = self.store.cover_path(book)
                if book.cover and path.exists():
                    cover_path = str(path)
                row = BookmarkRow(mark, book, self._theme, cover_path, self.list_holder)
                row.open_requested.connect(self.open_bookmark)
                row.delete_requested.connect(self.delete_bookmark)
                self.list_layout.addWidget(row)
                self._rows.append(row)
            self.list_layout.addStretch(1)
        self.scroll.verticalScrollBar().setValue(position)

    def _build_empty(self) -> None:
        holder = QWidget(self.empty_holder)
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(20, 60, 20, 40)
        layout.setSpacing(8)
        icon_frame = QFrame(holder)
        icon_frame.setObjectName("EmptyIcon")
        icon_frame.setFixedSize(64, 64)
        icon_layout = QVBoxLayout(icon_frame)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon = QLabel(icon_frame)
        icon.setPixmap(icon_pixmap("bookmark", self._theme.accent, 26))
        icon.setAlignment(Qt.AlignCenter)
        icon_layout.addWidget(icon)
        layout.addWidget(icon_frame, 0, Qt.AlignHCenter)
        layout.addSpacing(12)
        title = QLabel("还没有书签", holder)
        title.setObjectName("SectionTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        hint = QLabel("阅读时按 Ctrl+B，或点击阅读页右上角的书签按钮。", holder)
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(hint)
        self.empty_layout.addWidget(holder)
