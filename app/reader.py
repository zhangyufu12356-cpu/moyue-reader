"""沉浸式阅读页。"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QKeySequence,
    QPainter,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QSlider,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .models import BookContent, LibraryBook
from .notes import Note, NoteExtraction, extract_notes, note_marker_matches
from .ocr import AUX_PREFIX
from .reader_panels import (
    NotesPanel,
    SearchDialog,
    SettingsPanel,
    TocPanel,
    default_reader_family,
)
from .storage import Store
from .theme import Theme, icon
from .widgets import IconButton, Toast


class ReaderBrowser(QTextBrowser):
    zoom_requested = Signal(int)
    bookmark_requested = Signal()
    search_selection_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Reader")
        self.setReadOnly(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumWidth(320)
        self.document().setDocumentMargin(0)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y() or event.pixelDelta().y()
            if delta:
                self.zoom_requested.emit(1 if delta > 0 else -1)
                event.accept()
                return
        super().wheelEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        cursor = self.textCursor()
        has_selection = cursor.hasSelection()
        copy_action = menu.addAction("复制")
        copy_action.setEnabled(has_selection)
        copy_action.triggered.connect(self.copy)
        if has_selection:
            selected = cursor.selectedText().strip()
            search_action = menu.addAction("在书中搜索选中内容")
            search_action.setEnabled(bool(selected))
            search_action.triggered.connect(lambda: self.search_selection_requested.emit(selected))
        menu.addSeparator()
        bookmark_action = menu.addAction("添加书签")
        bookmark_action.triggered.connect(self.bookmark_requested)
        select_all = menu.addAction("全选")
        select_all.triggered.connect(self.selectAll)
        menu.exec(event.globalPos())
        event.accept()


class ClickCatcher(QFrame):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class ReaderPage(QWidget):
    back_requested = Signal()
    theme_requested = Signal(str)
    fullscreen_requested = Signal()
    title_changed = Signal(str)

    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self._theme = theme
        self.settings = dict(store.settings)
        self.book: Optional[LibraryBook] = None
        self.content: Optional[BookContent] = None
        self.chapters = []
        self._chapter_index = 0
        self._suppress_scroll = False
        self._updating_slider = False
        self._fullscreen = False
        self._doc_generation = 0
        self._active_panel: Optional[QWidget] = None
        self._panel_anim: Optional[QPropertyAnimation] = None
        self._current_query = ""
        self._last_resize_ratio: Optional[float] = None
        self._syncing_width = False
        self._note_cache: Dict[int, NoteExtraction] = {}

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.persist_progress)
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.timeout.connect(self._seek_from_slider_soon)
        self._resize_restore_timer = QTimer(self)
        self._resize_restore_timer.setSingleShot(True)
        self._resize_restore_timer.timeout.connect(self._restore_after_resize)

        self._build_ui()
        self._build_shortcuts()
        self._sync_icons()
        self.toast = Toast(self)

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.topbar = QFrame(self)
        self.topbar.setObjectName("TopBar")
        self.topbar.setFixedHeight(62)
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(16, 0, 16, 0)
        top.setSpacing(7)
        self.back_button = IconButton("arrow-left", "返回书架 (Ctrl+W)", self._theme.text, 19, 38)
        self.back_button.clicked.connect(self.request_back)
        top.addWidget(self.back_button)

        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_box.setContentsMargins(4, 0, 0, 0)
        title_box.addStretch(1)
        self.book_title_label = QLabel("", self.topbar)
        self.book_title_label.setObjectName("ReaderBookTitle")
        self.book_title_label.setMaximumWidth(420)
        title_box.addWidget(self.book_title_label)
        self.chapter_label = QLabel("", self.topbar)
        self.chapter_label.setObjectName("ReaderChapter")
        self.chapter_label.setMaximumWidth(520)
        title_box.addWidget(self.chapter_label)
        title_box.addStretch(1)
        top.addLayout(title_box)
        top.addStretch(1)

        self.search_button = self._top_button("search", "全书搜索 (Ctrl+F)", self.open_search)
        self.bookmark_button = self._top_button("bookmark", "添加书签 (Ctrl+B)", self.add_bookmark)
        self.notes_button = self._top_button("note", "本章注释", self.toggle_notes)
        self.toc_button = self._top_button("toc", "目录 (Ctrl+T)", self.toggle_toc)
        self.settings_button = self._top_button("type", "阅读设置 (Ctrl+,)", self.toggle_settings)
        self.fullscreen_button = self._top_button(
            "expand", "全屏 (F11)", lambda: self.fullscreen_requested.emit()
        )
        for button in (
            self.search_button,
            self.bookmark_button,
            self.notes_button,
            self.toc_button,
            self.settings_button,
            self.fullscreen_button,
        ):
            top.addWidget(button)
        root.addWidget(self.topbar)

        self.body = QWidget(self)
        self.body.setObjectName("ReaderBody")
        self.body.setAttribute(Qt.WA_StyledBackground, True)
        self.body_layout = QHBoxLayout(self.body)
        self.body_layout.setContentsMargins(30, 8, 30, 4)
        self.body_layout.setSpacing(0)
        self.body_layout.addStretch(1)
        self.browser = ReaderBrowser(self.body)
        self.browser.zoom_requested.connect(self._change_font_size)
        self.browser.bookmark_requested.connect(self.add_bookmark)
        self.browser.search_selection_requested.connect(self.open_search)
        self.browser.anchorClicked.connect(self._on_anchor_clicked)
        self.browser.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.body_layout.addWidget(self.browser, 0)
        self.body_layout.addStretch(1)
        root.addWidget(self.body, 1)

        self.bottombar = QFrame(self)
        self.bottombar.setObjectName("BottomBar")
        self.bottombar.setFixedHeight(46)
        bottom = QHBoxLayout(self.bottombar)
        bottom.setContentsMargins(16, 0, 18, 0)
        bottom.setSpacing(10)
        self.prev_button = QToolButton(self.bottombar)
        self.prev_button.setProperty("role", "chapter")
        self.prev_button.setText("上一章")
        self.prev_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.prev_button.setIconSize(QSize(14, 14))
        self.prev_button.setCursor(Qt.PointingHandCursor)
        self.prev_button.setToolTip("上一章 (Ctrl+←)")
        self.prev_button.clicked.connect(self.previous_chapter)
        bottom.addWidget(self.prev_button)

        self.progress_slider = QSlider(Qt.Horizontal, self.bottombar)
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.setValue(0)
        self.progress_slider.setCursor(Qt.PointingHandCursor)
        self.progress_slider.setToolTip("拖动跳转到全书任意位置")
        self.progress_slider.valueChanged.connect(self._on_slider_value)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)
        bottom.addWidget(self.progress_slider, 1)

        self.progress_label = QLabel("", self.bottombar)
        self.progress_label.setObjectName("ProgressText")
        self.progress_label.setMinimumWidth(150)
        self.progress_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bottom.addWidget(self.progress_label)

        self.next_button = QToolButton(self.bottombar)
        self.next_button.setProperty("role", "chapter")
        self.next_button.setText("下一章")
        self.next_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.next_button.setIconSize(QSize(14, 14))
        self.next_button.setCursor(Qt.PointingHandCursor)
        self.next_button.setToolTip("下一章 (Ctrl+→)")
        self.next_button.clicked.connect(self.next_chapter)
        bottom.addWidget(self.next_button)
        root.addWidget(self.bottombar)

        self.scrim = ClickCatcher(self)
        self.scrim.setObjectName("Scrim")
        self.scrim.clicked.connect(self.close_panels)
        self.scrim.hide()

        self.toc_panel = TocPanel(self._theme, self)
        self.toc_panel.closed.connect(self.close_panels)
        self.toc_panel.chapter_selected.connect(self._on_toc_chapter)
        self.toc_panel.hide()
        self.notes_panel = NotesPanel(self._theme, self)
        self.notes_panel.closed.connect(self.close_panels)
        self.notes_panel.note_selected.connect(self._on_note_selected)
        self.notes_panel.hide()
        self.settings_panel = SettingsPanel(self._theme, self.settings, self)
        self.settings_panel.closed.connect(self.close_panels)
        self.settings_panel.settings_changed.connect(self._on_settings_changed)
        self.settings_panel.hide()

        self._sync_reader_width()

    def _top_button(self, icon_name: str, tooltip: str, callback) -> IconButton:
        button = IconButton(icon_name, tooltip, self._theme.muted, 19, 36, self.topbar)
        button.clicked.connect(callback)
        return button

    def _build_shortcuts(self) -> None:
        self._shortcuts: List[QShortcut] = []

        def add(sequence: str, callback) -> None:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

        add("Space", self.next_page)
        add("Shift+Space", self.previous_page)
        add("Ctrl+Right", self.next_chapter)
        add("Ctrl+Left", self.previous_chapter)
        add("Ctrl+B", self.add_bookmark)
        add("Ctrl+Shift+N", self.toggle_notes)
        add("Ctrl+T", self.toggle_toc)
        add("Ctrl+,", self.toggle_settings)
        add("F11", self.fullscreen_requested.emit)
        add("Esc", self._on_escape)
        add("Ctrl+W", self.request_back)
        add("Alt+Left", self.request_back)
        add("Ctrl+=", lambda: self._change_font_size(1))
        add("Ctrl++", lambda: self._change_font_size(1))
        add("Ctrl+-", lambda: self._change_font_size(-1))
        add("Ctrl+0", self._reset_font_size)
        add("Ctrl+Home", self.first_chapter)
        add("Ctrl+End", self.last_chapter)

    def _sync_reader_width(self) -> None:
        if self._syncing_width:
            return
        self._syncing_width = True
        try:
            margins = self.body_layout.contentsMargins()
            available = self.body.width() - margins.left() - margins.right()
            target = max(360, min(int(self.settings.get("page_width", 760)), max(360, available)))
            if self.browser.width() != target:
                self.browser.setFixedWidth(target)
        finally:
            self._syncing_width = False

    def _sync_icons(self) -> None:
        theme = self._theme
        self.back_button.refresh_color(theme.text)
        for button in (
            self.search_button,
            self.bookmark_button,
            self.notes_button,
            self.toc_button,
            self.settings_button,
            self.fullscreen_button,
        ):
            button.refresh_color(theme.muted)
        self.fullscreen_button.icon_name = "shrink" if self._fullscreen else "expand"
        self.fullscreen_button.setIcon(icon(self.fullscreen_button.icon_name, theme.muted, 19))
        self.prev_button.setIcon(icon("chevron-left", theme.muted, 14))
        self.next_button.setIcon(icon("chevron-right", theme.muted, 14))

    # ---------------- book lifecycle ----------------
    def load_book(
        self,
        book: LibraryBook,
        content: BookContent,
        start_chapter: Optional[int] = None,
        start_ratio: Optional[float] = None,
        keyword: str = "",
        keyword_offset: int = -1,
    ) -> None:
        if not content.chapters:
            return
        self.persist_progress()
        self.book = book
        self.content = content
        self.chapters = content.chapters
        self.settings = dict(self.store.settings)
        self._note_cache.clear()
        self.notes_panel.set_notes("", [])
        index = book.chapter_index if start_chapter is None else start_chapter
        ratio = book.chapter_ratio if start_ratio is None else start_ratio
        index = max(0, min(len(self.chapters) - 1, int(index or 0)))
        self._chapter_index = index
        self.book_title_label.setText(
            QFontMetrics(self.book_title_label.font()).elidedText(book.title, Qt.ElideRight, 410)
        )
        self.book_title_label.setToolTip(book.title)
        self.toc_panel.set_book(book.title, self.chapters, index)
        self.settings_panel.set_values(self.settings)
        self._sync_reader_width()
        self._build_document(float(ratio or 0.0), keyword, keyword_offset)
        self._update_chapter_header()
        self.browser.setFocus(Qt.OtherFocusReason)

    def _chapter(self):
        if not self.chapters:
            return None
        index = max(0, min(len(self.chapters) - 1, self._chapter_index))
        return self.chapters[index]

    def _chapter_title(self, index: int) -> str:
        if 0 <= index < len(self.chapters):
            return self.chapters[index].title or f"第 {index + 1} 章"
        return ""

    def _update_chapter_header(self) -> None:
        chapter = self._chapter()
        if chapter is None or self.book is None:
            return
        title = chapter.title or f"第 {self._chapter_index + 1} 章"
        total = len(self.chapters)
        text = f"{title}   ·   第 {self._chapter_index + 1} / {total} 章"
        self.chapter_label.setText(QFontMetrics(self.chapter_label.font()).elidedText(text, Qt.ElideRight, 510))
        self.chapter_label.setToolTip(text)
        self.toc_panel.update_current(self._chapter_index)
        self._refresh_notes_panel()
        if self.book is not None:
            self.title_changed.emit(f"{self.book.title} · {title}")

    def _build_document(self, target_ratio: float = 0.0, keyword: str = "", keyword_offset: int = -1) -> None:
        chapter = self._chapter()
        if chapter is None:
            return
        self._doc_generation += 1
        generation = self._doc_generation
        self._current_query = keyword or ""
        family = str(self.settings.get("font_family") or default_reader_family())
        size = max(12, min(48, int(self.settings.get("font_size", 20))))
        line_height = max(1.2, min(3.0, float(self.settings.get("line_height", 1.9))))
        paragraph_spacing = max(0.0, min(2.5, float(self.settings.get("paragraph_spacing", 0.8))))
        alignment = Qt.AlignLeft if str(self.settings.get("text_align", "justify")) == "left" else Qt.AlignJustify
        theme = self._theme

        document = QTextDocument(self.browser)
        document.setDocumentMargin(12)
        document.setDefaultFont(QFont(family, size))
        cursor = QTextCursor(document)

        # 顶部章节信息
        eyebrow_font = QFont(family, max(9, int(size * 0.52)))
        eyebrow_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.6)
        eyebrow_format = QTextCharFormat()
        eyebrow_format.setFont(eyebrow_font)
        eyebrow_format.setForeground(QColor(theme.reader_muted))
        eyebrow_block = QTextBlockFormat()
        eyebrow_block.setTopMargin(18.0)
        eyebrow_block.setBottomMargin(max(6, int(size * 0.45)))
        eyebrow_block.setAlignment(Qt.AlignLeft)
        cursor.setBlockFormat(eyebrow_block)
        cursor.setCharFormat(eyebrow_format)
        total = len(self.chapters)
        cursor.insertText(f"第 {self._chapter_index + 1} 章  /  共 {total} 章")

        # 章标题
        title_font = QFont(family, int(size * 1.55))
        title_font.setWeight(QFont.DemiBold)
        title_format = QTextCharFormat()
        title_format.setFont(title_font)
        title_format.setForeground(QColor(theme.reader_text))
        title_block = QTextBlockFormat()
        title_block.setLineHeight(135.0, QTextBlockFormat.ProportionalHeight.value)
        title_block.setBottomMargin(max(22, int(size * 1.25)))
        title_block.setAlignment(Qt.AlignLeft)
        cursor.insertBlock(title_block)
        cursor.setCharFormat(title_format)
        cursor.insertText(chapter.title or f"第 {self._chapter_index + 1} 章")

        body_format = QTextCharFormat()
        body_format.setFont(QFont(family, size))
        body_format.setForeground(QColor(theme.reader_text))
        paragraph_block = QTextBlockFormat()
        paragraph_block.setLineHeight(float(line_height * 100), QTextBlockFormat.ProportionalHeight.value)
        paragraph_block.setBottomMargin(max(2, int(size * (0.35 + paragraph_spacing))))
        paragraph_block.setTextIndent(size * 2.0)
        paragraph_block.setAlignment(alignment)

        aux_size = max(10, int(size * 0.80))
        aux_format = QTextCharFormat()
        aux_format.setFont(QFont(family, aux_size))
        aux_format.setForeground(QColor(theme.reader_text))
        aux_block = QTextBlockFormat()
        aux_block.setLineHeight(float(line_height * 88), QTextBlockFormat.ProportionalHeight.value)
        aux_block.setBottomMargin(max(2, int(aux_size * 0.55)))
        aux_block.setTextIndent(aux_size * 1.6)
        aux_block.setAlignment(alignment)

        extraction = self._chapter_notes()
        lines = self._display_paragraphs(extraction.body if extraction.notes else (chapter.text or ""))
        note_map = extraction.by_key
        if not lines:
            muted = QTextCharFormat()
            muted.setFont(QFont(family, max(12, int(size * 0.8))))
            muted.setForeground(QColor(theme.reader_muted))
            empty_block = QTextBlockFormat()
            empty_block.setAlignment(Qt.AlignHCenter)
            empty_block.setTopMargin(size * 2)
            empty_block.setBottomMargin(size * 3)
            cursor.insertBlock(empty_block)
            cursor.setCharFormat(muted)
            cursor.insertText("（本章暂无正文）")
        else:
            aux_started = False
            for raw_line in lines:
                is_aux = raw_line.startswith(AUX_PREFIX)
                line = raw_line
                while line.startswith(AUX_PREFIX):
                    line = line[len(AUX_PREFIX):]
                if is_aux:
                    if not aux_started:
                        self._insert_auxiliary_rule(cursor, family, size)
                        aux_started = True
                    cursor.insertBlock(aux_block)
                    cursor.setCharFormat(aux_format)
                    if line:
                        self._insert_note_linked_text(cursor, line, aux_format, note_map)
                    continue
                aux_started = False
                cursor.insertBlock(paragraph_block)
                cursor.setCharFormat(body_format)
                if self._is_divider(line):
                    divider_format = QTextCharFormat()
                    divider_format.setFont(QFont(family, max(11, int(size * 0.72))))
                    divider_format.setForeground(QColor(theme.reader_muted))
                    divider_block = QTextBlockFormat()
                    divider_block.setAlignment(Qt.AlignHCenter)
                    divider_block.setTopMargin(int(size * 0.4))
                    divider_block.setBottomMargin(int(size * 0.9))
                    cursor.setBlockFormat(divider_block)
                    cursor.setCharFormat(divider_format)
                    cursor.insertText(line)
                else:
                    self._insert_note_linked_text(cursor, line, body_format, note_map)

            end_format = QTextCharFormat()
            end_format.setFont(QFont(family, max(10, int(size * 0.6))))
            end_format.setForeground(QColor(theme.reader_muted))
            end_block = QTextBlockFormat()
            end_block.setAlignment(Qt.AlignHCenter)
            end_block.setTopMargin(int(size * 2.0))
            end_block.setBottomMargin(int(size * 9.0))
            cursor.insertBlock(end_block)
            cursor.setCharFormat(end_format)
            cursor.insertText("·  本章完  ·")

        self._suppress_scroll = True
        self.browser.setDocument(document)
        self.browser.setExtraSelections([])
        QTimer.singleShot(
            0,
            lambda: self._finish_document_load(generation, target_ratio, keyword, keyword_offset),
        )

    def _finish_document_load(self, generation: int, target_ratio: float, keyword: str, keyword_offset: int) -> None:
        if generation != self._doc_generation:
            return
        bar = self.browser.verticalScrollBar()
        bar.setValue(int(round(max(0.0, min(1.0, target_ratio)) * bar.maximum())))
        if not keyword:
            self._snap_top_line()
        if keyword:
            self._apply_highlights(keyword, keyword_offset)
        self._suppress_scroll = False
        self._update_progress_ui()
        self._save_timer.start(450)

    def _snap_top_line(self) -> None:
        """把恢复位置微调到行首，避免视口最上方出现半截文字。"""
        try:
            cursor = self.browser.cursorForPosition(QPoint(12, 2))
            if not cursor.block().isValid():
                return
            rect = self.browser.cursorRect(cursor)
            if rect.top() < 0:
                bar = self.browser.verticalScrollBar()
                bar.setValue(max(bar.minimum(), bar.value() + rect.top()))
        except Exception:
            pass

    def _insert_auxiliary_rule(self, cursor: QTextCursor, family: str, size: int) -> None:
        content_width = max(
            280,
            int(self.settings.get("page_width", 760)) - 24,
        )
        rule_width = max(120, int(content_width * 0.34))
        image = QImage(rule_width, 2, QImage.Format.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setPen(QColor(self._theme.reader_muted))
        painter.drawLine(0, 0, rule_width - 1, 0)
        painter.end()
        rule_block = QTextBlockFormat()
        rule_block.setTopMargin(max(14, int(size * 0.9)))
        rule_block.setBottomMargin(max(2, int(size * 0.3)))
        rule_block.setAlignment(Qt.AlignLeft)
        cursor.insertBlock(rule_block)
        cursor.insertImage(image)

    def _insert_note_linked_text(
        self,
        cursor: QTextCursor,
        text: str,
        base_format: QTextCharFormat,
        by_key: Dict[str, "Note"],
    ) -> None:
        last = 0
        for start, end, key in note_marker_matches(text):
            if key not in by_key or start < last:
                continue
            if start > last:
                cursor.insertText(text[last:start], base_format)
            link_format = QTextCharFormat(base_format)
            link_format.setAnchor(True)
            link_format.setAnchorHref(f"note:{key}")
            link_format.setForeground(QColor(self._theme.accent))
            link_format.setFontUnderline(True)
            cursor.insertText(text[start:end], link_format)
            last = end
        if last < len(text):
            cursor.insertText(text[last:], base_format)

    # ---------------- notes ----------------
    def _chapter_notes(self) -> NoteExtraction:
        chapter = self._chapter()
        if chapter is None:
            return NoteExtraction(body="", notes=[])
        if self._chapter_index not in self._note_cache:
            self._note_cache[self._chapter_index] = extract_notes(chapter.text or "")
        return self._note_cache[self._chapter_index]

    def _refresh_notes_panel(self) -> None:
        if not hasattr(self, "notes_panel"):
            return
        extraction = self._chapter_notes()
        notes = extraction.notes
        chapter = self._chapter()
        title = chapter.title if chapter is not None else ""
        if notes:
            self.notes_button.setEnabled(True)
            self.notes_button.setToolTip(f"注释（{len(notes)}） (Ctrl+Shift+N)")
        else:
            self.notes_button.setEnabled(False)
            self.notes_button.setToolTip("本章没有注释")
        if self._active_panel is self.notes_panel:
            self.notes_panel.set_notes(title, notes)

    def _on_anchor_clicked(self, url) -> None:
        value = url.toString()
        if not value.startswith("note:"):
            return
        key = value.split(":", 1)[1]
        self._show_note_by_key(key)

    def _show_note_by_key(self, key: str) -> None:
        extraction = self._chapter_notes()
        notes = extraction.notes
        index = next((position for position, note in enumerate(notes) if note.key == key), -1)
        if index < 0:
            self.toast.show_message("没有找到这条注释")
            return
        self.notes_panel.set_notes(self._chapter_title_value(), notes)
        self.open_panel(self.notes_panel)
        self.notes_panel.highlight_note(index)

    def _on_note_selected(self, index: int) -> None:
        extraction = self._chapter_notes()
        if not 0 <= index < len(extraction.notes):
            return
        note = extraction.notes[index]
        cursor = self._find_note_marker_cursor(note.key)
        if cursor is None:
            self.toast.show_message("没有找到正文中的注释标记")
            return
        self.browser.setTextCursor(cursor)
        self.browser.ensureCursorVisible()
        self._nudge_after_jump()

    def _find_note_marker_cursor(self, key: str):
        document = self.browser.document()
        candidates = [
            f"[{key}]",
            f"（{key}）",
            f"({key})",
            f"〔{key}〕",
            f"【{key}】",
            f"[{key}",
            f"（{key}",
            f"({key}",
        ]
        seen = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            cursor = document.find(candidate)
            if not cursor.isNull():
                cursor.setPosition(cursor.selectionStart())
                cursor.setPosition(cursor.selectionEnd(), QTextCursor.KeepAnchor)
                return cursor
        plain = document.toPlainText()
        for start, end, found_key in note_marker_matches(plain):
            if found_key == key:
                cursor = QTextCursor(document)
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                return cursor
        return None

    def _chapter_title_value(self) -> str:
        chapter = self._chapter()
        return chapter.title if chapter is not None else ""

    def toggle_notes(self) -> None:
        extraction = self._chapter_notes()
        if not extraction.notes:
            self.toast.show_message("本章没有注释")
            return
        if self._active_panel is self.notes_panel:
            self.close_panels()
            return
        self.notes_panel.set_notes(self._chapter_title_value(), extraction.notes)
        self.open_panel(self.notes_panel)

    def _display_paragraphs(self, text: str) -> List[str]:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        raw_lines = [line.strip() for line in normalized.split("\n") if line.strip()]
        paragraphs: List[str] = []
        for line in raw_lines:
            line = re.sub(r"[ \t]{2,}", " ", line)
            if len(line) <= 1400:
                paragraphs.append(line)
                continue
            remaining = line
            while len(remaining) > 1400:
                lower = 500
                upper = 1400
                cut = -1
                for mark in ("。", "！", "？", "…", "；"):
                    position = remaining.rfind(mark, lower, upper)
                    if position > cut:
                        cut = position
                cut = cut + 1 if cut >= 0 else upper
                piece = remaining[:cut].strip()
                if piece:
                    paragraphs.append(piece)
                remaining = remaining[cut:].strip()
            if remaining:
                paragraphs.append(remaining)
        return paragraphs

    def _is_divider(self, line: str) -> bool:
        stripped = line.strip()
        return len(stripped) >= 3 and bool(re.fullmatch(r"[\s＊*·.。…—\-~～◇◆※]+", stripped))

    # ---------------- progress / navigation ----------------
    def _scroll_ratio(self) -> float:
        if not self.chapters:
            return 0.0
        maximum = self.browser.verticalScrollBar().maximum()
        if maximum <= 0:
            return 1.0
        return max(0.0, min(1.0, self.browser.verticalScrollBar().value() / maximum))

    def _bookmark_ratio(self) -> float:
        maximum = self.browser.verticalScrollBar().maximum()
        if maximum <= 0:
            return 0.0
        return max(0.0, min(1.0, self.browser.verticalScrollBar().value() / maximum))

    def current_progress(self) -> float:
        total = len(self.chapters)
        if total <= 0:
            return 0.0
        ratio = self._scroll_ratio()
        return max(0.0, min(1.0, (self._chapter_index + ratio) / total))

    def _progress_text(self, progress: Optional[float] = None) -> str:
        if progress is None:
            progress = self.current_progress()
        return f"第 {self._chapter_index + 1} / {max(1, len(self.chapters))} 章   ·   {int(round(progress * 100))}%"

    def _update_progress_ui(self) -> None:
        if not self.chapters:
            return
        progress = self.current_progress()
        self.progress_label.setText(self._progress_text(progress))
        self._updating_slider = True
        self.progress_slider.blockSignals(True)
        self.progress_slider.setValue(int(round(progress * 1000)))
        self.progress_slider.blockSignals(False)
        self._updating_slider = False
        self.prev_button.setEnabled(self._chapter_index > 0)
        self.next_button.setEnabled(self._chapter_index < len(self.chapters) - 1)
        self.toc_panel.update_current(self._chapter_index)
        if self.book is not None:
            chapter = self._chapter()
            title = chapter.title if chapter is not None else ""
            self.chapter_label.setText(
                QFontMetrics(self.chapter_label.font()).elidedText(
                    f"{title}   ·   第 {self._chapter_index + 1} / {len(self.chapters)} 章",
                    Qt.ElideRight,
                    510,
                )
            )

    def _on_scroll(self, value: int) -> None:
        if self._suppress_scroll or not self.chapters:
            return
        self._update_progress_ui()
        if not self._save_timer.isActive():
            self._save_timer.start(1100)

    def _on_slider_value(self, value: int) -> None:
        if self._updating_slider or not self.chapters:
            return
        progress = value / 1000.0
        self._preview_progress(progress)
        if not self.progress_slider.isSliderDown():
            self._seek_timer.start(240)

    def _preview_progress(self, progress: float) -> None:
        total = len(self.chapters)
        if total <= 0:
            return
        raw = max(0.0, min(1.0, progress)) * total
        index = min(total - 1, int(raw))
        if progress >= 1.0:
            index = total - 1
        self.progress_label.setText(f"第 {index + 1} / {total} 章   ·   {int(round(progress * 100))}%")

    def _on_slider_released(self) -> None:
        self._seek_timer.stop()
        self._seek_to_progress(self.progress_slider.value() / 1000.0)

    def _seek_from_slider_soon(self) -> None:
        if self.progress_slider.isSliderDown():
            return
        self._seek_to_progress(self.progress_slider.value() / 1000.0)

    def _seek_to_progress(self, progress: float) -> None:
        if not self.chapters:
            return
        progress = max(0.0, min(1.0, progress))
        total = len(self.chapters)
        raw = progress * total
        index = min(total - 1, int(raw))
        ratio = raw - index
        if progress >= 1.0:
            index = total - 1
            ratio = 1.0
        if index == self._chapter_index:
            bar = self.browser.verticalScrollBar()
            self._suppress_scroll = True
            bar.setValue(int(round(ratio * bar.maximum())))
            self._suppress_scroll = False
            self._update_progress_ui()
            self._save_timer.start(500)
        else:
            self.go_to_chapter(index, ratio)

    def _animate_scroll(self, target: int) -> None:
        bar = self.browser.verticalScrollBar()
        target = max(bar.minimum(), min(bar.maximum(), target))
        animation = QPropertyAnimation(bar, b"value", self)
        animation.setDuration(150)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.setStartValue(bar.value())
        animation.setEndValue(target)
        # 将动画挂在 scrollbar 上，后一次翻页会自然覆盖并停止前一次。
        if hasattr(self, "_scroll_animation") and self._scroll_animation is not None:
            try:
                self._scroll_animation.stop()
            except RuntimeError:
                pass
        self._scroll_animation = animation
        animation.start()

    def next_page(self) -> None:
        if not self.chapters or self._active_panel is not None:
            return
        bar = self.browser.verticalScrollBar()
        if bar.value() >= bar.maximum() - 4:
            self.next_chapter()
            return
        step = max(80, int(self.browser.viewport().height() * 0.86))
        self._animate_scroll(bar.value() + step)

    def previous_page(self) -> None:
        if not self.chapters or self._active_panel is not None:
            return
        bar = self.browser.verticalScrollBar()
        if bar.value() <= 4:
            self.previous_chapter()
            return
        step = max(80, int(self.browser.viewport().height() * 0.86))
        self._animate_scroll(bar.value() - step)

    def go_to_chapter(self, index: int, ratio: float = 0.0, keyword: str = "", keyword_offset: int = -1) -> None:
        if not self.chapters:
            return
        index = max(0, min(len(self.chapters) - 1, int(index)))
        if index == self._chapter_index and not keyword:
            bar = self.browser.verticalScrollBar()
            self._suppress_scroll = True
            bar.setValue(int(round(max(0.0, min(1.0, ratio)) * bar.maximum())))
            self._suppress_scroll = False
            self._update_progress_ui()
            self._save_timer.start(450)
            return
        self.persist_progress()
        self._chapter_index = index
        self._update_chapter_header()
        self._build_document(max(0.0, min(1.0, ratio)), keyword, keyword_offset)
        self.browser.setFocus(Qt.OtherFocusReason)
        if self.book is not None:
            self.book.chapter_title = self._chapter_title(index)

    def next_chapter(self) -> None:
        if self._chapter_index < len(self.chapters) - 1:
            self.go_to_chapter(self._chapter_index + 1, 0.0)

    def previous_chapter(self) -> None:
        if self._chapter_index > 0:
            self.go_to_chapter(self._chapter_index - 1, 0.0)

    def first_chapter(self) -> None:
        if self.chapters:
            self.go_to_chapter(0, 0.0)

    def last_chapter(self) -> None:
        if self.chapters:
            self.go_to_chapter(len(self.chapters) - 1, 0.0)

    def _on_toc_chapter(self, index: int) -> None:
        self.close_panels()
        self.go_to_chapter(index, 0.0)

    def _on_escape(self) -> None:
        if self._active_panel is not None:
            self.close_panels()
            return
        if self.window().isFullScreen():
            self.fullscreen_requested.emit()

    def persist_progress(self) -> None:
        if self.book is None or not self.chapters:
            return
        self._save_timer.stop()
        ratio = self._bookmark_ratio()
        progress = self.current_progress()
        self.store.record_progress(
            self.book.id,
            self._chapter_index,
            ratio,
            len(self.chapters),
            total_progress=progress,
            chapter_title=self._chapter_title(self._chapter_index),
        )

    # ---------------- search / bookmarks ----------------
    def open_search(self, preselected: str = "") -> None:
        if not self.chapters:
            return
        if not isinstance(preselected, str):
            preselected = ""
        text = preselected.strip()
        if not text:
            selected = self.browser.textCursor().selectedText().strip()
            if selected:
                text = selected.replace("\u2029", " ")
        dialog = SearchDialog(
            self.chapters,
            self._theme,
            current_chapter=self._chapter_index,
            preselected=text,
            parent=self,
        )
        dialog.result_selected.connect(self._on_search_result)
        dialog.exec()

    def _on_search_result(self, chapter_index: int, offset: int, query: str) -> None:
        if chapter_index == self._chapter_index:
            self._apply_highlights(query, offset)
            self._update_progress_ui()
            self.browser.setFocus(Qt.OtherFocusReason)
        else:
            self.go_to_chapter(chapter_index, 0.0, keyword=query, keyword_offset=offset)
            self.browser.setFocus(Qt.OtherFocusReason)

    def _apply_highlights(self, query: str, offset: int = -1) -> None:
        if not query:
            self.browser.setExtraSelections([])
            return
        document = self.browser.document()
        highlight_format = QTextCharFormat()
        highlight_format.setBackground(QColor(self._theme.highlight))
        highlight_format.setForeground(QColor(self._theme.reader_text))
        selections = []
        target = None
        cursor = QTextCursor(document)
        while len(selections) < 500:
            found = document.find(query, cursor)
            if found.isNull():
                break
            selection = QTextEdit.ExtraSelection()
            selection.cursor = found
            selection.format = highlight_format
            selections.append(selection)
            if offset >= 0 and target is None and found.selectionStart() >= max(0, offset - 1):
                target = QTextCursor(found)
            cursor = found
        self.browser.setExtraSelections(selections)
        if offset >= 0 and target is not None:
            self.browser.setTextCursor(target)
            self.browser.ensureCursorVisible()
            QTimer.singleShot(0, self._nudge_after_jump)

    def _nudge_after_jump(self) -> None:
        bar = self.browser.verticalScrollBar()
        bar.setValue(max(bar.minimum(), bar.value() - max(30, self.browser.viewport().height() // 4)))
        self._update_progress_ui()

    def add_bookmark(self) -> None:
        if self.book is None or not self.chapters:
            return
        chapter = self._chapter()
        if chapter is None:
            return
        ratio = self._bookmark_ratio()
        existing = self.store.recent_bookmark(self.book.id, self._chapter_index, ratio)
        if existing is not None:
            self.toast.show_message("当前页已经有书签了")
            return
        position = QPoint(max(20, self.browser.viewport().width() // 2), 38)
        cursor = self.browser.cursorForPosition(position)
        snippet = cursor.block().text().strip() if cursor.block().isValid() else ""
        if not snippet:
            snippet = (chapter.text or "").strip()[:100]
        snippet = re.sub(r"\s+", " ", snippet)[:140]
        self.store.add_bookmark(
            self.book.id,
            self._chapter_index,
            chapter.title or f"第 {self._chapter_index + 1} 章",
            ratio,
            self.current_progress(),
            snippet=snippet,
        )
        self.toast.show_message("已添加书签")

    # ---------------- settings & theme ----------------
    def _on_settings_changed(self, values: Dict[str, object]) -> None:
        if not values:
            return
        if "theme" in values:
            theme_key = str(values.get("theme") or self._theme.key)
            self.store.update_settings(theme=theme_key)
            self.theme_requested.emit(theme_key)
            return
        old_ratio = self._scroll_ratio()
        old_width = int(self.settings.get("page_width", 760))
        self.store.update_settings(**values)
        self.settings = dict(self.store.settings)
        if "page_width" in values:
            self._sync_reader_width()
            new_width = int(self.settings.get("page_width", 760))
            if old_width != new_width and self.book is not None:
                self._last_resize_ratio = old_ratio
                self._suppress_scroll = True
                self._resize_restore_timer.start(30)
        typography_changed = any(
            key in values
            for key in ("font_family", "font_size", "line_height", "paragraph_spacing", "text_align")
        )
        if typography_changed and self.book is not None:
            self._build_document(old_ratio)

    def _restore_after_resize(self) -> None:
        if not self.book or not self.chapters:
            self._suppress_scroll = False
            return
        bar = self.browser.verticalScrollBar()
        ratio = self._last_resize_ratio if self._last_resize_ratio is not None else self._scroll_ratio()
        bar.setValue(int(round(ratio * bar.maximum())))
        self._last_resize_ratio = None
        self._suppress_scroll = False
        self._update_progress_ui()

    def _change_font_size(self, delta: int) -> None:
        if self.book is None:
            return
        current = int(self.settings.get("font_size", 20))
        size = max(14, min(34, current + int(delta)))
        if size == current:
            return
        ratio = self._scroll_ratio()
        self.store.update_settings(font_size=size)
        self.settings = dict(self.store.settings)
        self.settings_panel.set_values(self.settings)
        self._build_document(ratio)
        self.toast.show_message(f"字号 {size} px", 1000)

    def _reset_font_size(self) -> None:
        if self.book is None:
            return
        current = int(self.settings.get("font_size", 20))
        if current == int(DEFAULT_FONT_SIZE):
            return
        ratio = self._scroll_ratio()
        self.store.update_settings(font_size=DEFAULT_FONT_SIZE)
        self.settings = dict(self.store.settings)
        self.settings_panel.set_values(self.settings)
        self._build_document(ratio)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._sync_icons()
        self.toc_panel.set_theme(theme)
        self.notes_panel.set_theme(theme)
        self.settings_panel.set_theme(theme)
        if self.book is not None and self.chapters:
            ratio = self._scroll_ratio()
            self._build_document(ratio)

    def set_fullscreen_state(self, fullscreen: bool) -> None:
        self._fullscreen = fullscreen
        self.fullscreen_button.icon_name = "shrink" if fullscreen else "expand"
        self.fullscreen_button.setIcon(
            icon(self.fullscreen_button.icon_name, self._theme.muted, 19)
        )
        self.fullscreen_button.setToolTip("退出全屏 (F11)" if fullscreen else "全屏 (F11)")

    # ---------------- panels ----------------
    def toggle_toc(self) -> None:
        if self._active_panel is self.toc_panel:
            self.close_panels()
        else:
            self.open_panel(self.toc_panel)

    def toggle_settings(self) -> None:
        if self._active_panel is self.settings_panel:
            self.close_panels()
        else:
            self.open_panel(self.settings_panel)

    def open_panel(self, panel: QWidget) -> None:
        if self._panel_anim is not None:
            self._panel_anim.stop()
        if self._active_panel is not None and self._active_panel is not panel:
            self._active_panel.hide()
        self._active_panel = panel
        self.scrim.setGeometry(self.rect())
        self.scrim.show()
        self.scrim.raise_()
        panel.setGeometry(self.width(), 0, panel.width(), self.height())
        panel.show()
        panel.raise_()
        animation = QPropertyAnimation(panel, b"pos", self)
        animation.setDuration(210)
        animation.setEasingCurve(QEasingCurve.OutCubic)
        animation.setStartValue(QPoint(self.width(), 0))
        animation.setEndValue(QPoint(max(0, self.width() - panel.width()), 0))
        self._panel_anim = animation
        animation.start()
        if panel is self.toc_panel:
            self.toc_panel.update_current(self._chapter_index, scroll=True)
            QTimer.singleShot(220, self.toc_panel.focus_filter)
        elif panel is self.notes_panel:
            QTimer.singleShot(220, self.notes_panel.focus_first)
        else:
            QTimer.singleShot(220, self.settings_panel.focus_first)

    def close_panels(self) -> None:
        if self._panel_anim is not None:
            self._panel_anim.stop()
            self._panel_anim = None
        panel = self._active_panel
        self._active_panel = None
        self.scrim.hide()
        if panel is not None:
            animation = QPropertyAnimation(panel, b"pos", self)
            animation.setDuration(150)
            animation.setEasingCurve(QEasingCurve.InCubic)
            animation.setStartValue(panel.pos())
            animation.setEndValue(QPoint(self.width(), 0))
            animation.finished.connect(lambda p=panel: self._hide_panel_if_inactive(p))
            self._panel_anim = animation
            animation.start()
        if self.book is not None:
            self.browser.setFocus(Qt.OtherFocusReason)

    def _hide_panel_if_inactive(self, panel: QWidget) -> None:
        if self._active_panel is not panel:
            panel.hide()

    def request_back(self) -> None:
        self.persist_progress()
        self.close_panels()
        self.back_requested.emit()

    # ---------------- resize / close ----------------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        old_width = self.browser.width()
        old_ratio = self._scroll_ratio() if self.book and self.chapters else None
        self._sync_reader_width()
        if self._suppress_scroll:
            # 文档仍在装载/恢复位置，等 _finish_document_load 统一恢复。
            return
        if (
            self.book
            and self.chapters
            and self.browser.width() != old_width
            and old_ratio is not None
            and old_ratio > 0.0001
        ):
            self._last_resize_ratio = old_ratio
            self._suppress_scroll = True
            self._resize_restore_timer.start(40)
        self.scrim.setGeometry(self.rect())
        if self._active_panel is not None:
            self._active_panel.setGeometry(
                max(0, self.width() - self._active_panel.width()),
                0,
                self._active_panel.width(),
                self.height(),
            )
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.reposition()


DEFAULT_FONT_SIZE = 20
