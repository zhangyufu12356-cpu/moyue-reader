"""书籍信息与全局设置对话框。"""

from __future__ import annotations

import os
import subprocess
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .models import LibraryBook
from .reader_panels import ThemeSwatch
from .storage import Store
from .theme import THEME_ORDER, Theme, app_stylesheet
from .widgets import CoverWidget, IconButton
from . import __version__


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


class BookDetailsDialog(QDialog):
    def __init__(self, store: Store, book: LibraryBook, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self.book = book
        self._theme = theme
        self._new_cover_source = ""
        self.removed = False
        self.setWindowTitle(f"书籍信息 · {book.title}")
        self.setModal(True)
        self.resize(680, 520)
        self.setMinimumWidth(620)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)
        header = QHBoxLayout()
        title = QLabel("书籍信息", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        close = IconButton("close", "关闭", theme.muted, 16, 30, self)
        close.clicked.connect(self.reject)
        header.addWidget(close)
        root.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(22)
        cover_box = QVBoxLayout()
        self.cover = CoverWidget(book.title, book.author_display, self)
        self.cover.setFixedSize(150, 202)
        path = store.cover_path(book)
        if book.cover and path.exists():
            self.cover.set_cover(str(path))
        cover_box.addWidget(self.cover)
        cover_box.addSpacing(8)
        cover_button = QPushButton("更换封面", self)
        cover_button.setObjectName("Ghost")
        cover_button.setCursor(Qt.PointingHandCursor)
        cover_button.clicked.connect(self._choose_cover)
        cover_box.addWidget(cover_button)
        cover_box.addStretch(1)
        content.addLayout(cover_box)

        info = QVBoxLayout()
        info.setSpacing(6)
        info.addWidget(self._field_label("书名"))
        self.title_edit = QLineEdit(book.title, self)
        self.title_edit.setMaxLength(120)
        info.addWidget(self.title_edit)
        info.addSpacing(4)
        info.addWidget(self._field_label("作者"))
        self.author_edit = QLineEdit(book.author, self)
        self.author_edit.setMaxLength(60)
        info.addWidget(self.author_edit)
        info.addSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(7)
        details = [
            ("格式", book.format_display),
            ("字数", book.word_display),
            ("章节", f"{book.chapter_count} 章"),
            ("大小", format_size(book.size)),
            ("进度", f"{book.progress_percent}%"),
            ("导入", book.added_at.replace("T", " ")[:16]),
        ]
        for index, (label, value) in enumerate(details):
            row = index // 2
            column = (index % 2) * 2
            key = QLabel(label, self)
            key.setObjectName("Faint")
            value_label = QLabel(value, self)
            value_label.setObjectName("Muted")
            grid.addWidget(key, row, column)
            grid.addWidget(value_label, row, column + 1)
        info.addLayout(grid)
        info.addSpacing(8)
        info.addWidget(self._field_label("文件位置"))
        path_edit = QLineEdit(book.path, self)
        path_edit.setReadOnly(True)
        path_edit.setToolTip(book.path)
        path_edit.setCursorPosition(0)
        info.addWidget(path_edit)
        path_row = QHBoxLayout()
        path_row.addStretch(1)
        locate = QPushButton("在文件夹中显示", self)
        locate.setObjectName("LinkButton")
        locate.setCursor(Qt.PointingHandCursor)
        locate.clicked.connect(self._show_in_folder)
        path_row.addWidget(locate)
        info.addLayout(path_row)
        info.addStretch(1)
        content.addLayout(info, 1)
        root.addLayout(content, 1)

        divider = QFrame(self)
        divider.setObjectName("TopDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        actions = QHBoxLayout()
        remove = QPushButton("移除书籍", self)
        remove.setObjectName("DangerGhost")
        remove.setCursor(Qt.PointingHandCursor)
        remove.clicked.connect(self._remove)
        actions.addWidget(remove)
        actions.addStretch(1)
        cancel = QPushButton("取消", self)
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        save = QPushButton("保存信息", self)
        save.setObjectName("Primary")
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self._save)
        actions.addWidget(save)
        root.addLayout(actions)

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("SettingLabel")
        return label

    def _choose_cover(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择封面图片", os.path.dirname(self.book.path),
            "图片 (*.jpg *.jpeg *.png *.webp *.bmp);;所有文件 (*.*)",
        )
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            QMessageBox.warning(self, "无法使用这张图片", "请选择 JPG、PNG 或 WebP 格式的图片。")
            return
        self._new_cover_source = path
        self.cover.set_cover(path)

    def _save(self) -> None:
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "书名不能为空", "请给这本书起一个名字。")
            return
        self.store.update_book_metadata(self.book.id, title, self.author_edit.text().strip())
        if self._new_cover_source:
            cover = self.store.set_cover_from_file(self.book.id, self._new_cover_source)
            if cover:
                self.book.cover = cover
                self.store.save_library()
        self.accept()

    def _show_in_folder(self) -> None:
        try:
            if os.path.isfile(self.book.path):
                subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(self.book.path)])
            else:
                os.startfile(os.path.dirname(self.book.path))
        except OSError:
            QMessageBox.information(self, "无法打开文件夹", "文件可能已经被移动。")

    def _remove(self) -> None:
        if bool(self.store.settings.get("confirm_remove", True)):
            box = QMessageBox(self)
            box.setWindowTitle("移除书籍")
            box.setIcon(QMessageBox.Question)
            box.setText(f"要从书架移除《{self.book.title}》吗？")
            box.setInformativeText("只移除书架记录，不会删除你电脑上的原文件。")
            yes = box.addButton("移除", QMessageBox.AcceptRole)
            box.addButton("取消", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
        self.store.remove_book(self.book.id)
        self.removed = True
        self.accept()


class SettingsDialog(QDialog):
    theme_selected = Signal(str)

    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self._theme = theme
        self.setWindowTitle("设置 · 墨阅")
        self.setModal(True)
        self.resize(660, 580)
        self.setMinimumWidth(620)
        self._theme_key = theme.key

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("设置", self)
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        self._close_button = IconButton("close", "关闭", theme.muted, 16, 30, self)
        self._close_button.clicked.connect(self.accept)
        header.addWidget(self._close_button)
        root.addLayout(header)
        subtitle = QLabel("墨阅是一款完全本地的小说阅读器，你的书和阅读记录只保存在这台电脑上。", self)
        subtitle.setObjectName("PanelHint")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)
        root.addSpacing(6)

        root.addWidget(self._section("界面与阅读主题"))
        theme_row = QHBoxLayout()
        theme_row.setSpacing(6)
        self._swatches = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for key in THEME_ORDER:
            swatch = ThemeSwatch(key, theme, self)
            swatch.setChecked(key == self._theme_key)
            swatch.clicked.connect(lambda _checked=False, k=key: self._choose_theme(k))
            group.addButton(swatch)
            self._swatches[key] = swatch
            theme_row.addWidget(swatch)
        theme_row.addStretch(1)
        root.addLayout(theme_row)
        root.addWidget(self._divider())

        root.addWidget(self._section("书架"))
        self.confirm_remove = QCheckBox("移除书籍前弹出确认", self)
        self.confirm_remove.setChecked(bool(store.settings.get("confirm_remove", True)))
        self.confirm_remove.stateChanged.connect(self._save_confirm)
        root.addWidget(self.confirm_remove)
        root.addSpacing(8)
        data_row = QHBoxLayout()
        self.data_path = QLineEdit(str(store.root), self)
        self.data_path.setReadOnly(True)
        self.data_path.setToolTip(str(store.root))
        self.data_path.setCursorPosition(0)
        data_row.addWidget(self.data_path, 1)
        open_folder = QPushButton("打开数据目录", self)
        open_folder.setObjectName("Ghost")
        open_folder.setCursor(Qt.PointingHandCursor)
        open_folder.clicked.connect(self._open_data_dir)
        data_row.addWidget(open_folder)
        root.addLayout(data_row)
        if store.data_notice:
            warning = QLabel(
                "当前数据目录不可写，已自动切换到备用目录；原有数据若可读取已自动迁移。"
                if not store.read_only
                else "没有找到可写的数据目录，本次修改可能无法保存。",
                self,
            )
            warning.setObjectName("Danger")
            warning.setWordWrap(True)
            warning.setToolTip(f"原数据目录：{store.original_root}")
            root.addWidget(warning)
        root.addWidget(self._divider())

        root.addWidget(self._section("阅读小贴士"))
        tips = QLabel(
            "空格 / PageDown 翻页   ·   Ctrl+F 全书搜索   ·   Ctrl+B 书签\n"
            "Ctrl+T 目录   ·   Ctrl+, 阅读设置   ·   F11 全屏   ·   Ctrl+滚轮 字号",
            self,
        )
        tips.setObjectName("Muted")
        tips.setWordWrap(True)
        root.addWidget(tips)
        root.addSpacing(7)
        about = QLabel(
            f"墨阅 {__version__}   ·   TXT / EPUB / PDF 本地阅读\n"
            "支持 UTF-8、GBK/GB18030、UTF-16 编码与自动章节识别。",
            self,
        )
        about.setObjectName("PanelHint")
        about.setWordWrap(True)
        root.addWidget(about)
        root.addStretch(1)
        root.addWidget(self._divider())

        footer = QHBoxLayout()
        version = QLabel("MoYue Reader  ·  Made for slow reading", self)
        version.setObjectName("Faint")
        footer.addWidget(version)
        footer.addStretch(1)
        done = QPushButton("完成", self)
        done.setObjectName("Primary")
        done.setCursor(Qt.PointingHandCursor)
        done.clicked.connect(self.accept)
        footer.addWidget(done)
        root.addLayout(footer)

    def _section(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("SectionTitle")
        label.setContentsMargins(0, 8, 0, 2)
        return label

    def _divider(self) -> QFrame:
        frame = QFrame(self)
        frame.setObjectName("TopDivider")
        frame.setFixedHeight(1)
        return frame

    def _choose_theme(self, key: str) -> None:
        self._theme_key = key
        for swatch_key, swatch in self._swatches.items():
            swatch.setChecked(swatch_key == key)
        self.theme_selected.emit(key)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._theme_key = theme.key
        for key, swatch in self._swatches.items():
            swatch.set_panel_theme(theme)
            swatch.setChecked(key == theme.key)
        self._close_button.refresh_color(theme.muted)
        # 顶层对话框不会总是随 QApplication 样式表自动重绘，显式刷新一次。
        self.setStyleSheet(app_stylesheet(theme))
        self.update()

    def _save_confirm(self, _state: int) -> None:
        self.store.update_settings(confirm_remove=self.confirm_remove.isChecked())

    def _open_data_dir(self) -> None:
        try:
            os.startfile(str(self.store.root))
        except OSError:
            QMessageBox.information(self, "无法打开", "数据目录可能不存在。")
