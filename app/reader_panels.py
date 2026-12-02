"""阅读器的目录、排版设置与全书搜索面板。"""

from __future__ import annotations

import html as html_lib
import re
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .models import Chapter
from .notes import Note
from .storage import DEFAULT_SETTINGS
from .theme import THEME_ORDER, Theme, get_theme, preferred_ui_font
from .widgets import ChevronComboBox, IconButton, SearchBox


def _families() -> List[str]:
    try:
        return list(QFontDatabase.families())
    except Exception:
        return []


def default_reader_family() -> str:
    installed = set(_families())
    for family in ("LXGW WenKai", "Source Han Serif SC", "Noto Serif CJK SC"):
        if family in installed:
            return family
    return preferred_ui_font()


def reader_font_options(current: str = "") -> List[Tuple[str, str]]:
    installed = _families()
    installed_set = set(installed)
    labels = {
        "LXGW WenKai": "霞鹜文楷",
        "Microsoft YaHei": "微软雅黑",
        "Microsoft YaHei UI": "微软雅黑 UI",
        "SimSun": "宋体",
        "KaiTi": "楷体",
        "FangSong": "仿宋",
        "SimHei": "黑体",
        "DengXian": "等线",
        "Source Han Serif SC": "思源宋体",
        "Noto Serif CJK SC": "Noto Serif 宋体",
        "Source Han Sans SC": "思源黑体",
        "Noto Sans CJK SC": "Noto Sans 黑体",
    }
    curated = [
        "LXGW WenKai",
        "Microsoft YaHei",
        "SimSun",
        "KaiTi",
        "FangSong",
        "SimHei",
        "DengXian",
        "Source Han Serif SC",
        "Noto Serif CJK SC",
        "Source Han Sans SC",
        "Noto Sans CJK SC",
        "Microsoft YaHei UI",
    ]
    default_family = default_reader_family()
    options: List[Tuple[str, str]] = [(f"默认 · {labels.get(default_family, default_family)}", "")]
    for family in curated:
        if family in installed_set and family not in [value for _, value in options]:
            label = labels.get(family, family)
            options.append((label, family))
    if current and current not in [value for _, value in options]:
        options.append((current, current))
    return options


class ThemeSwatch(QAbstractButton):
    def __init__(self, key: str, panel_theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key = key
        self.data = get_theme(key)
        self._panel_theme = panel_theme
        self.setCheckable(True)
        self.setFixedSize(60, 60)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(self.data.label)

    def set_panel_theme(self, theme: Theme) -> None:
        self._panel_theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        center = QPoint(self.width() // 2, 22)
        if self.isChecked():
            painter.setPen(QPen(QColor(self._panel_theme.accent), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(center, 18, 18)
        painter.setPen(QPen(QColor(self._panel_theme.border if self.data.dark == self._panel_theme.dark else self._panel_theme.scroll), 1))
        painter.setBrush(QColor(self.data.reader_bg))
        painter.drawEllipse(center, 14, 14)
        painter.setPen(QColor(self.data.reader_text))
        painter.setFont(QFont(preferred_ui_font(), 8))
        painter.drawText(center.x() - 8, center.y() + 4, "文")
        label_color = self._panel_theme.accent if self.isChecked() else self._panel_theme.muted
        painter.setPen(QColor(label_color))
        painter.setFont(QFont(preferred_ui_font(), 9))
        painter.drawText(0, 45, self.width(), 16, Qt.AlignHCenter | Qt.AlignTop, self.data.label)


class TocPanel(QFrame):
    chapter_selected = Signal(int)
    closed = Signal()

    def __init__(self, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setFixedWidth(380)
        self._theme = theme
        self._chapters: List[Chapter] = []
        self._current = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 18, 18)
        layout.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("目录", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel("", self)
        self.count_label.setObjectName("PanelHint")
        header.addWidget(self.count_label)
        self.close_button = IconButton("close", "关闭目录", theme.muted, 16, 30, self)
        self.close_button.clicked.connect(self.closed)
        header.addWidget(self.close_button)
        layout.addLayout(header)
        hint = QLabel("点击章节可直接跳转，Esc 关闭", self)
        hint.setObjectName("PanelHint")
        layout.addWidget(hint)
        self.search = SearchBox("搜索章节", theme, width=9999, parent=self)
        self.search.setMaximumWidth(9999)
        self.search.setFixedHeight(36)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QListWidget(self)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(0)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list, 1)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.search.set_theme(theme)
        self.close_button.refresh_color(theme.muted)

    def set_book(self, book_title: str, chapters: List[Chapter], current: int) -> None:
        self._chapters = chapters
        self._current = current
        self.search.clear()
        self.list.clear()
        digits = max(2, len(str(max(1, len(chapters)))))
        for index, chapter in enumerate(chapters):
            prefix = str(index + 1).rjust(digits)
            indent = "    " * max(0, min(int(chapter.level or 1), 3) - 1)
            item = QListWidgetItem(f"{indent}{prefix}   {chapter.title}")
            item.setData(Qt.UserRole, index)
            item.setToolTip(chapter.title)
            self.list.addItem(item)
        self.count_label.setText(f"{len(chapters)} 章")
        self.update_current(current, scroll=True)

    def update_current(self, index: int, scroll: bool = False) -> None:
        self._current = index
        if 0 <= index < self.list.count():
            self.list.blockSignals(True)
            self.list.setCurrentRow(index)
            self.list.blockSignals(False)
            if scroll:
                self.list.scrollToItem(self.list.item(index), QListWidget.PositionAtCenter)

    def focus_filter(self) -> None:
        self.search.focus()

    def _filter(self, query: str) -> None:
        query = query.strip().lower()
        visible = 0
        for index in range(self.list.count()):
            item = self.list.item(index)
            title = self._chapters[index].title if index < len(self._chapters) else ""
            matched = not query or query in title.lower() or query in str(index + 1)
            item.setHidden(not matched)
            if matched:
                visible += 1
        self.count_label.setText(f"找到 {visible} 章" if query else f"{len(self._chapters)} 章")

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        index = item.data(Qt.UserRole)
        if isinstance(index, int):
            self.chapter_selected.emit(index)


class NotesPanel(QFrame):
    note_selected = Signal(int)
    closed = Signal()

    def __init__(self, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setFixedWidth(400)
        self._theme = theme
        self._notes: List[Note] = []
        self._chapter_title = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("注释", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel("", self)
        self.count_label.setObjectName("PanelHint")
        header.addWidget(self.count_label)
        self.close_button = IconButton("close", "关闭注释", theme.muted, 16, 30, self)
        self.close_button.clicked.connect(self.closed)
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.chapter_label = QLabel("", self)
        self.chapter_label.setObjectName("PanelHint")
        self.chapter_label.setWordWrap(True)
        layout.addWidget(self.chapter_label)
        hint = QLabel("点击注释可回到正文标记，Esc 关闭", self)
        hint.setObjectName("PanelHint")
        layout.addWidget(hint)

        self.browser = QTextBrowser(self)
        self.browser.setObjectName("NotesBrowser")
        self.browser.setFrameShape(QFrame.NoFrame)
        self.browser.setReadOnly(True)
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.browser.document().setDocumentMargin(0)
        self.browser.anchorClicked.connect(self._on_anchor)
        layout.addWidget(self.browser, 1)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.close_button.refresh_color(theme.muted)
        self._render()

    def set_notes(self, chapter_title: str, notes: List[Note]) -> None:
        self._chapter_title = chapter_title or ""
        self._notes = list(notes)
        self.chapter_label.setText(self._chapter_title)
        missing = sum(1 for note in self._notes if note.missing)
        if self._notes:
            text = f"{len(self._notes)} 条" + (f" · {missing} 条缺失" if missing else "")
        else:
            text = "0 条"
        self.count_label.setText(text)
        self._render()

    def highlight_note(self, index: int) -> None:
        if not 0 <= index < len(self._notes):
            return
        try:
            self.browser.scrollToAnchor(f"note-{index}")
        except Exception:
            pass

    def focus_first(self) -> None:
        self.browser.setFocus(Qt.OtherFocusReason)

    def _on_anchor(self, url) -> None:
        value = url.toString()
        if not value.startswith("note:"):
            return
        try:
            index = int(value.split(":", 1)[1])
        except (TypeError, ValueError):
            return
        if 0 <= index < len(self._notes):
            self.note_selected.emit(index)

    def _render(self) -> None:
        if not hasattr(self, "browser"):
            return
        theme = self._theme
        if not self._notes:
            text_color = html_lib.escape(theme.muted)
            self.browser.setHtml(
                '<html><body style="margin:0; background:transparent; '
                f'color:{text_color}; font-size:13px; line-height:1.6;">'
                "<p style=\"margin-top:28px; text-align:center;\">本章没有注释</p>"
                "</body></html>"
            )
            return
        parts = [
            '<html><body style="margin:0; background:transparent; '
            f'color:{html_lib.escape(theme.text)}; font-family:{html_lib.escape(preferred_ui_font())}; '
            'font-size:13px; line-height:1.62;">'
        ]
        for index, note in enumerate(self._notes):
            marker = html_lib.escape(note.label or f"[{note.key}]")
            body = html_lib.escape(note.text).replace("\n", "<br/>")
            marker_color = theme.muted if note.missing else theme.accent
            parts.append(
                f'<p style="margin:0 0 14px 0;"><a name="note-{index}"></a>'
                f'<a href="note:{index}" style="color:{html_lib.escape(theme.text)}; text-decoration:none;">'
                f'<span style="color:{html_lib.escape(marker_color)}; font-weight:600;">{marker}</span>'
                f'&nbsp;&nbsp;{body}</a></p>'
            )
        parts.append("</body></html>")
        self.browser.setHtml("".join(parts))
        self.browser.verticalScrollBar().setValue(0)


class SettingsPanel(QFrame):
    settings_changed = Signal(dict)
    closed = Signal()

    def __init__(self, theme: Theme, settings: Dict[str, object], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setFixedWidth(394)
        self._theme = theme
        self._settings = dict(settings)
        self._loading = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._emit_current)
        self._theme_key = str(settings.get("theme", theme.key))
        self._swatches: Dict[str, ThemeSwatch] = {}
        self._swatch_group = QButtonGroup(self)
        self._swatch_group.setExclusive(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 18, 0)
        layout.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("阅读设置", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.close_button = IconButton("close", "关闭设置", theme.muted, 16, 30, self)
        self.close_button.clicked.connect(self.closed)
        header.addWidget(self.close_button)
        layout.addLayout(header)
        subtitle = QLabel("所有更改都会自动保存，并在下次打开时沿用。", self)
        subtitle.setObjectName("PanelHint")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        scroll = QScrollArea(self)
        scroll.setObjectName("PanelScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget(scroll)
        body.setObjectName("PanelScrollBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 4, 4, 24)
        self.body_layout.setSpacing(4)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self.body_layout.addWidget(self._section_label("背景"))
        theme_row = QHBoxLayout()
        theme_row.setSpacing(4)
        for key in THEME_ORDER:
            swatch = ThemeSwatch(key, theme, body)
            swatch.setChecked(key == self._theme_key)
            swatch.clicked.connect(lambda _checked=False, k=key: self._choose_theme(k))
            self._swatch_group.addButton(swatch)
            self._swatches[key] = swatch
            theme_row.addWidget(swatch)
        theme_row.addStretch(1)
        self.body_layout.addLayout(theme_row)
        self.body_layout.addSpacing(7)

        self.body_layout.addWidget(self._section_label("字体"))
        self.font_combo = ChevronComboBox(body)
        for label, value in reader_font_options(str(settings.get("font_family", ""))):
            self.font_combo.addItem(label, value)
        current_font = str(settings.get("font_family", ""))
        index = self.font_combo.findData(current_font)
        self.font_combo.setCurrentIndex(max(0, index))
        self.font_combo.currentIndexChanged.connect(lambda _: self._timer.start(30))
        self.body_layout.addWidget(self.font_combo)
        self.body_layout.addSpacing(8)

        self.font_size_value = QLabel("", body)
        self.font_size_value.setObjectName("SettingValue")
        self.font_size_slider = self._slider_row(
            "字号", 14, 34, int(settings.get("font_size", 20)), self.font_size_value,
            lambda value: f"{value} px",
        )
        self.font_size_slider.valueChanged.connect(
            lambda value: self._on_slider_value(self.font_size_value, f"{value} px")
        )
        self.body_layout.addSpacing(4)

        self.line_value = QLabel("", body)
        self.line_value.setObjectName("SettingValue")
        self.line_height_slider = self._slider_row(
            "行距", 14, 26, int(round(float(settings.get("line_height", 1.9)) * 10)), self.line_value,
            lambda value: f"{value / 10:.1f} 倍",
        )
        self.line_height_slider.valueChanged.connect(
            lambda value: self._on_slider_value(self.line_value, f"{value / 10:.1f} 倍")
        )
        self.body_layout.addSpacing(4)

        self.para_value = QLabel("", body)
        self.para_value.setObjectName("SettingValue")
        self.paragraph_slider = self._slider_row(
            "段距", 0, 20, int(round(float(settings.get("paragraph_spacing", 0.8)) * 10)), self.para_value,
            lambda value: f"{value / 10:.1f} 字",
        )
        self.paragraph_slider.valueChanged.connect(
            lambda value: self._on_slider_value(self.para_value, f"{value / 10:.1f} 字")
        )
        self.body_layout.addSpacing(4)

        self.width_value = QLabel("", body)
        self.width_value.setObjectName("SettingValue")
        self.width_slider = self._slider_row(
            "版心宽度", 560, 1040, int(settings.get("page_width", 760)), self.width_value,
            lambda value: f"{value} px",
        )
        self.width_slider.setSingleStep(20)
        self.width_slider.setPageStep(40)
        self.width_slider.valueChanged.connect(
            lambda value: self._on_slider_value(self.width_value, f"{value} px")
        )
        self.body_layout.addSpacing(10)

        self.body_layout.addWidget(self._section_label("段落对齐"))
        align_row = QHBoxLayout()
        align_row.setSpacing(8)
        self.justify_button = QPushButton("两端对齐", body)
        self.justify_button.setProperty("role", "segment")
        self.justify_button.setCheckable(True)
        self.justify_button.setCursor(Qt.PointingHandCursor)
        self.left_button = QPushButton("左对齐", body)
        self.left_button.setProperty("role", "segment")
        self.left_button.setCheckable(True)
        self.left_button.setCursor(Qt.PointingHandCursor)
        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        self.align_group.addButton(self.justify_button)
        self.align_group.addButton(self.left_button)
        align_row.addWidget(self.justify_button, 1)
        align_row.addWidget(self.left_button, 1)
        self.body_layout.addLayout(align_row)
        self.justify_button.clicked.connect(lambda: self._timer.start(30))
        self.left_button.clicked.connect(lambda: self._timer.start(30))

        self.body_layout.addSpacing(12)
        hint = QLabel("小提示：Ctrl + 鼠标滚轮也可以快速调整字号。", body)
        hint.setObjectName("PanelHint")
        hint.setWordWrap(True)
        self.body_layout.addWidget(hint)
        self.body_layout.addSpacing(10)
        reset = QPushButton("恢复默认排版", body)
        reset.setObjectName("Ghost")
        reset.setCursor(Qt.PointingHandCursor)
        reset.clicked.connect(self._reset_typography)
        self.body_layout.addWidget(reset)
        self.body_layout.addStretch(1)

        self.set_values(settings)
        self._loading = False

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("SettingLabel")
        label.setContentsMargins(0, 8, 0, 2)
        return label

    def _slider_row(self, label_text: str, minimum: int, maximum: int, value: int, value_label: QLabel, formatter) -> QSlider:
        row = QHBoxLayout()
        label = QLabel(label_text, self)
        label.setObjectName("SettingLabel")
        row.addWidget(label)
        row.addStretch(1)
        value_label.setText(formatter(value))
        row.addWidget(value_label)
        self.body_layout.addLayout(row)
        slider = QSlider(Qt.Horizontal, self)
        slider.setRange(minimum, maximum)
        slider.setValue(max(minimum, min(maximum, value)))
        slider.setCursor(Qt.PointingHandCursor)
        self.body_layout.addWidget(slider)
        return slider

    def _on_slider_value(self, label: QLabel, text: str) -> None:
        label.setText(text)
        if not self._loading:
            self._timer.start(220)

    def _choose_theme(self, key: str) -> None:
        self._theme_key = key
        for swatch_key, swatch in self._swatches.items():
            swatch.setChecked(swatch_key == key)
        if not self._loading:
            self.settings_changed.emit({"theme": key})

    def _emit_current(self) -> None:
        if self._loading:
            return
        align = "justify" if self.justify_button.isChecked() else "left"
        values = {
            "font_family": str(self.font_combo.currentData() or ""),
            "font_size": int(self.font_size_slider.value()),
            "line_height": round(self.line_height_slider.value() / 10.0, 2),
            "paragraph_spacing": round(self.paragraph_slider.value() / 10.0, 2),
            "page_width": int(self.width_slider.value()),
            "text_align": align,
        }
        self.settings_changed.emit(values)

    def _reset_typography(self) -> None:
        defaults = {
            "font_family": DEFAULT_SETTINGS["font_family"],
            "font_size": DEFAULT_SETTINGS["font_size"],
            "line_height": DEFAULT_SETTINGS["line_height"],
            "paragraph_spacing": DEFAULT_SETTINGS["paragraph_spacing"],
            "page_width": DEFAULT_SETTINGS["page_width"],
            "text_align": DEFAULT_SETTINGS["text_align"],
        }
        self.set_values({**self._settings, **defaults})
        if not self._loading:
            self.settings_changed.emit(defaults)

    def set_values(self, settings: Dict[str, object]) -> None:
        self._settings = dict(settings)
        self._loading = True
        self._timer.stop()
        font = str(settings.get("font_family", ""))
        index = self.font_combo.findData(font)
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentIndex(max(0, index))
        self.font_combo.blockSignals(False)
        size = int(settings.get("font_size", 20))
        self.font_size_slider.blockSignals(True)
        self.font_size_slider.setValue(max(14, min(34, size)))
        self.font_size_slider.blockSignals(False)
        self.font_size_value.setText(f"{self.font_size_slider.value()} px")
        line = int(round(float(settings.get("line_height", 1.9)) * 10))
        self.line_height_slider.blockSignals(True)
        self.line_height_slider.setValue(max(14, min(26, line)))
        self.line_height_slider.blockSignals(False)
        self.line_value.setText(f"{self.line_height_slider.value() / 10:.1f} 倍")
        para = int(round(float(settings.get("paragraph_spacing", 0.8)) * 10))
        self.paragraph_slider.blockSignals(True)
        self.paragraph_slider.setValue(max(0, min(20, para)))
        self.paragraph_slider.blockSignals(False)
        self.para_value.setText(f"{self.paragraph_slider.value() / 10:.1f} 字")
        width = int(settings.get("page_width", 760))
        self.width_slider.blockSignals(True)
        self.width_slider.setValue(max(560, min(1040, width)))
        self.width_slider.blockSignals(False)
        self.width_value.setText(f"{self.width_slider.value()} px")
        align = str(settings.get("text_align", "justify"))
        self.justify_button.setChecked(align != "left")
        self.left_button.setChecked(align == "left")
        self._loading = False

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._theme_key = theme.key
        for key, swatch in self._swatches.items():
            swatch.set_panel_theme(theme)
            swatch.setChecked(key == theme.key)
        self.close_button.refresh_color(theme.muted)
        self.update()

    def focus_first(self) -> None:
        self.font_combo.setFocus()


class SearchDialog(QDialog):
    result_selected = Signal(int, int, str)

    def __init__(
        self,
        chapters: List[Chapter],
        theme: Theme,
        current_chapter: int = 0,
        preselected: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("SearchDialog")
        self.setWindowTitle("全书搜索 · 墨阅")
        self.setModal(True)
        self.resize(760, 580)
        self.setMinimumSize(560, 400)
        self.chapters = chapters
        self._theme = theme
        self._current_chapter = current_chapter
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._perform_search)
        self._query = ""
        self._results_count = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("全书搜索", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.summary = QLabel("输入关键词，搜索整本小说", self)
        self.summary.setObjectName("SearchSummary")
        header.addWidget(self.summary)
        layout.addLayout(header)

        options = QHBoxLayout()
        options.setSpacing(9)
        self.search = SearchBox("搜索全书内容", theme, width=9999, parent=self)
        self.search.setMaximumWidth(9999)
        self.search.setFixedHeight(38)
        self.search.edit.setText(preselected)
        self.search.textChanged.connect(self._on_text_changed)
        self.search.returnPressed.connect(self._open_first)
        options.addWidget(self.search, 1)
        self.scope = ChevronComboBox(self)
        self.scope.addItem("整本书", "book")
        self.scope.addItem("当前章", "chapter")
        self.scope.setFixedWidth(104)
        self.scope.currentIndexChanged.connect(lambda _: self._timer.start(20))
        options.addWidget(self.scope)
        layout.addLayout(options)

        self.results = QTreeWidget(self)
        self.results.setHeaderLabels(["章节", "原文片段"])
        self.results.setRootIsDecorated(False)
        self.results.setUniformRowHeights(True)
        self.results.setAlternatingRowColors(False)
        self.results.setSelectionMode(QTreeWidget.SingleSelection)
        self.results.setColumnWidth(0, 220)
        self.results.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.results.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.results.header().setStretchLastSection(True)
        self.results.itemDoubleClicked.connect(self._open_item)
        self.results.itemActivated.connect(self._open_item)
        layout.addWidget(self.results, 1)

        footer = QHBoxLayout()
        hint = QLabel("双击结果跳转 · Enter 打开第一条 · Esc 关闭", self)
        hint.setObjectName("PanelHint")
        footer.addWidget(hint)
        footer.addStretch(1)
        close = QPushButton("关闭", self)
        close.setObjectName("Ghost")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)

        if preselected:
            self._timer.start(30)
        self.search.focus()

    def _on_text_changed(self, _text: str) -> None:
        self._timer.start(260)

    def _perform_search(self) -> None:
        query = self.search.text().strip()
        self.results.clear()
        self._query = query
        if not query:
            self.summary.setText("输入关键词，搜索整本小说")
            self._results_count = 0
            return
        scope = self.scope.currentData()
        indices = [self._current_chapter] if scope == "chapter" else list(range(len(self.chapters)))
        if scope == "chapter" and not (0 <= self._current_chapter < len(self.chapters)):
            indices = []
        results = []
        lower_query = query.lower()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for chapter_index in indices:
                chapter = self.chapters[chapter_index]
                text = chapter.text or ""
                lower = text.lower()
                start = 0
                while len(results) < 300:
                    found = lower.find(lower_query, start)
                    if found < 0:
                        break
                    snippet_start = max(0, found - 24)
                    snippet_end = min(len(text), found + len(query) + 38)
                    snippet = re.sub(r"\s+", " ", text[snippet_start:snippet_end]).strip()
                    prefix = "…" if snippet_start > 0 else ""
                    suffix = "…" if snippet_end < len(text) else ""
                    results.append((chapter_index, found, chapter.title, prefix + snippet + suffix))
                    start = found + max(1, len(query))
            for chapter_index, offset, chapter_title, snippet in results:
                item = QTreeWidgetItem([chapter_title, snippet])
                item.setData(0, Qt.UserRole, (chapter_index, offset, query))
                item.setToolTip(0, chapter_title)
                item.setToolTip(1, snippet)
                self.results.addTopLevelItem(item)
        finally:
            QApplication.restoreOverrideCursor()
        self._results_count = len(results)
        if results:
            if len(results) >= 300:
                self.summary.setText(f"结果较多，先显示前 300 处 · “{query}”")
            else:
                self.summary.setText(f"找到 {len(results)} 处 · “{query}”")
            self.results.setCurrentItem(self.results.topLevelItem(0))
        else:
            self.summary.setText(f"没有找到“{query}”")
        self.results.setColumnWidth(0, 220)

    def _open_first(self) -> None:
        if self.results.topLevelItemCount():
            self._open_item(self.results.topLevelItem(0), 0)

    def _open_item(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        if item is None:
            return
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        chapter_index, offset, query = data
        self.result_selected.emit(int(chapter_index), int(offset), str(query))
        self.accept()
