"""书架页面。"""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .models import LibraryBook
from .parsers import SUPPORTED_EXTENSIONS
from .storage import Store
from .theme import Theme, icon, icon_pixmap
from .widgets import BookCard, ChevronComboBox, ContinueCard, EmptyState, FlowLayout, SearchBox


class LibraryPage(QWidget):
    open_book = Signal(str)
    import_requested = Signal()
    sample_requested = Signal()
    files_dropped = Signal(list)
    context_requested = Signal(str, QPoint)

    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self._theme = theme
        self.mode = "all"
        self._cards: List[BookCard] = []
        self.setObjectName("ContentArea")
        self.setAcceptDrops(True)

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
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(40, 28, 40, 40)
        self.body_layout.setSpacing(0)

        # 页头
        header = QHBoxLayout()
        header.setSpacing(18)
        heading = QVBoxLayout()
        heading.setSpacing(3)
        self.title_label = QLabel("我的书架", self.body)
        self.title_label.setObjectName("PageTitle")
        heading.addWidget(self.title_label)
        self.subtitle_label = QLabel("", self.body)
        self.subtitle_label.setObjectName("PageSubtitle")
        heading.addWidget(self.subtitle_label)
        header.addLayout(heading)
        header.addStretch(1)

        self.search = SearchBox("搜索书名、作者", theme, width=264, parent=self.body)
        self.search.textChanged.connect(self._on_search)
        header.addWidget(self.search, 0, Qt.AlignVCenter)

        self.import_button = QPushButton("  导入书籍", self.body)
        self.import_button.setObjectName("Primary")
        self.import_button.setCursor(Qt.PointingHandCursor)
        self.import_button.setFixedHeight(38)
        self.import_button.setIcon(icon("plus", "#FFFFFF", 16))
        self.import_button.setIconSize(QSize(16, 16))
        self.import_button.clicked.connect(self.import_requested)
        header.addWidget(self.import_button, 0, Qt.AlignVCenter)
        self.body_layout.addLayout(header)
        self.body_layout.addSpacing(26)

        self.continue_card = ContinueCard(theme, self.body)
        self.continue_card.continue_requested.connect(self._open_continue)
        self.body_layout.addWidget(self.continue_card)
        self.body_layout.addSpacing(28)

        section = QHBoxLayout()
        section.setSpacing(10)
        self.section_title = QLabel("全部书籍", self.body)
        self.section_title.setObjectName("SectionTitle")
        section.addWidget(self.section_title)
        self.section_meta = QLabel("", self.body)
        self.section_meta.setObjectName("SectionMeta")
        section.addWidget(self.section_meta)
        section.addStretch(1)
        self.sort_combo = ChevronComboBox(self.body)
        self.sort_combo.setFixedWidth(126)
        self.sort_combo.setFixedHeight(34)
        self.sort_combo.setCursor(Qt.PointingHandCursor)
        sort_items = [
            ("最近阅读", "recent"),
            ("最近添加", "added"),
            ("书名排序", "title"),
            ("阅读进度", "progress"),
        ]
        for label, value in sort_items:
            self.sort_combo.addItem(label, value)
        current_sort = str(store.settings.get("sort", "recent"))
        index = max(0, self.sort_combo.findData(current_sort))
        self.sort_combo.setCurrentIndex(index)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        section.addWidget(self.sort_combo, 0, Qt.AlignVCenter)
        self.body_layout.addLayout(section)
        self.body_layout.addSpacing(17)

        self.grid_container = QWidget(self.body)
        self.grid_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.flow = FlowLayout(self.grid_container, margin=0, h_spacing=22, v_spacing=24)
        self.body_layout.addWidget(self.grid_container)

        self.empty_holder = QWidget(self.body)
        self.empty_layout = QVBoxLayout(self.empty_holder)
        self.empty_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.addWidget(self.empty_holder)
        self.body_layout.addStretch(1)

        self._empty_widget: Optional[QWidget] = None
        self._last_grid_width = 0
        self.refresh()

    # ---------- data / view ----------
    def set_mode(self, mode: str) -> None:
        if mode not in ("all", "recent"):
            return
        if self.mode == mode:
            return
        self.mode = mode
        if mode == "all":
            self.title_label.setText("我的书架")
            self.section_title.setText("全部书籍")
            self.sort_combo.show()
        else:
            self.title_label.setText("最近阅读")
            self.section_title.setText("阅读记录")
            self.sort_combo.hide()
        self.search.clear()
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.search.set_theme(theme)
        self.continue_card.set_theme(theme)
        # 空状态和卡片封面都是自绘的，重建一次确保图标颜色跟随主题。
        self.refresh(preserve_scroll=True)

    def refresh(self, preserve_scroll: bool = True) -> None:
        scroll_value = self.scroll.verticalScrollBar().value() if preserve_scroll else 0
        query = self.search.text().strip().lower()
        all_books = list(self.store.books)
        reading_count = sum(1 for book in all_books if book.progress > 0.001 and book.progress < 0.999)

        if self.mode == "recent":
            source = self.store.recently_read(50)
            if not query:
                self.subtitle_label.setText("最近打开过的书，都在这里。")
        else:
            source = self.store.sorted_books(str(self.store.settings.get("sort", "recent")))
            if all_books:
                self.subtitle_label.setText(f"共 {len(all_books)} 本藏书  ·  {reading_count} 本在读")
            else:
                self.subtitle_label.setText("把喜欢的故事，留在手边。")

        books = [
            book for book in source
            if not query
            or query in (book.title or "").lower()
            or query in (book.author or "").lower()
        ]

        recent = self.store.recently_read(1)
        if self.mode == "all" and recent and not query:
            self.continue_card.set_book(recent[0], recent[0].chapter_title or self._chapter_hint(recent[0]))
            self.continue_card.show()
            self.continue_card.book = recent[0]
        else:
            self.continue_card.hide()

        self._clear_grid()
        self.section_meta.setText(f"{len(books)} 本" if books else "")
        self._clear_empty()

        if not all_books and self.mode == "all":
            self._show_empty(
                "书架还是空的",
                "把本地的小说放进来，留住每一个读到深夜的故事。",
                show_sample=True,
            )
        elif self.mode == "recent" and not source:
            self._show_empty(
                "还没有阅读记录",
                "打开一本书，这里会留下你的阅读足迹。",
                show_sample=False,
            )
        elif query and not books:
            self._show_no_results(query)
        else:
            self.grid_container.show()
            self.empty_holder.hide()
            for book in books:
                card = BookCard(book, self._theme, self.grid_container)
                cover_path = self.store.cover_path(book)
                if book.cover and cover_path.exists():
                    card.set_cover_path(str(cover_path))
                card.clicked.connect(self.open_book)
                card.context_requested.connect(self.context_requested)
                self.flow.addWidget(card)
                self._cards.append(card)
            self.grid_container.show()
            QTimer.singleShot(0, self._sync_grid_height)
        self._update_scroll(scroll_value)

    def _chapter_hint(self, book: LibraryBook) -> str:
        if book.chapter_count:
            return f"第 {min(book.chapter_index + 1, book.chapter_count)} 章"
        return ""

    def _open_continue(self) -> None:
        book = self.continue_card.book
        if book is not None:
            self.open_book.emit(book.id)

    def _show_empty(self, title: str, description: str, show_sample: bool) -> None:
        empty = EmptyState(
            self._theme,
            self.empty_holder,
            title_text=title,
            desc_text=description,
            show_sample=show_sample,
        )
        empty.import_requested.connect(self.import_requested)
        empty.sample_requested.connect(self.sample_requested)
        self.empty_layout.addWidget(empty)
        self._empty_widget = empty
        self.grid_container.hide()
        self.empty_holder.show()

    def _show_no_results(self, query: str) -> None:
        widget = QWidget(self.empty_holder)
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(20, 70, 20, 40)
        layout.setSpacing(9)
        icon_frame = QFrame(widget)
        icon_frame.setObjectName("EmptyIcon")
        icon_frame.setFixedSize(56, 56)
        icon_layout = QVBoxLayout(icon_frame)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_label = QLabel(icon_frame)
        icon_label.setPixmap(icon_pixmap("search", self._theme.muted, 23))
        icon_label.setAlignment(Qt.AlignCenter)
        icon_layout.addWidget(icon_label)
        layout.addWidget(icon_frame, 0, Qt.AlignHCenter)
        label = QLabel(f"没有找到与「{query}」相关的书", widget)
        label.setObjectName("SectionTitle")
        label.setAlignment(Qt.AlignCenter)
        layout.addWidget(label)
        hint = QLabel("换个关键词试试，或者清空搜索条件。", widget)
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(hint)
        layout.addSpacing(8)
        clear = QPushButton("清除搜索", widget)
        clear.setObjectName("Ghost")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(self.search.clear)
        layout.addWidget(clear, 0, Qt.AlignHCenter)
        self.empty_layout.addWidget(widget)
        self._empty_widget = widget
        self.grid_container.hide()
        self.empty_holder.show()

    def _clear_grid(self) -> None:
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards = []
        while self.flow.count():
            item = self.flow.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.grid_container.setMinimumHeight(0)
        self.grid_container.hide()

    def _clear_empty(self) -> None:
        if self._empty_widget is not None:
            self._empty_widget.setParent(None)
            self._empty_widget.deleteLater()
            self._empty_widget = None
        while self.empty_layout.count():
            item = self.empty_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.empty_holder.hide()

    def _update_scroll(self, value: int) -> None:
        def restore() -> None:
            bar = self.scroll.verticalScrollBar()
            bar.setValue(min(value, bar.maximum()))
        QTimer.singleShot(0, restore)

    def _sync_grid_height(self) -> None:
        width = self.grid_container.width()
        if width <= 0 or not self._cards:
            self.grid_container.setMinimumHeight(0)
            self._last_grid_width = width
            return
        height = self.flow.heightForWidth(width)
        if abs(self.grid_container.minimumHeight() - height) > 1:
            self.grid_container.setMinimumHeight(max(0, height))
        self._last_grid_width = width

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._sync_grid_height)

    # ---------- events ----------
    def _on_search(self, _text: str) -> None:
        self.refresh(preserve_scroll=False)
        self.scroll.verticalScrollBar().setValue(0)

    def _on_sort_changed(self, _index: int) -> None:
        value = str(self.sort_combo.currentData() or "recent")
        self.store.set_setting("sort", value)
        self.refresh(preserve_scroll=False)
        self.scroll.verticalScrollBar().setValue(0)

    def focus_search(self) -> None:
        self.search.focus()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if os.path.isfile(path) and os.path.splitext(path)[1].lower() in SUPPORTED_EXTENSIONS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:
        paths = []
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if os.path.isfile(path) and os.path.splitext(path)[1].lower() in SUPPORTED_EXTENSIONS:
                paths.append(path)
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()
