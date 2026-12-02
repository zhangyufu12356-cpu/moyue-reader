"""主窗口、侧边栏与页面调度。"""

from __future__ import annotations

import os
from typing import List, Optional, Tuple
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .bookmarks_page import BookmarksPage
from .dialogs import BookDetailsDialog, SettingsDialog
from .files_page import FilesPage
from .library import LibraryPage
from .models import LibraryBook
from .notes import extract_notes
from .ocr import (
    OcrCancelled,
    OcrError,
    OcrUnavailableError,
    ocr_available,
    ocr_pdf_book,
    save_ocr_epub,
)
from .parsers import BookParseError, ScannedPdfError, SUPPORTED_EXTENSIONS, parse_book
from .reader import ReaderPage
from .storage import Store
from .theme import Theme, app_stylesheet, get_theme
from .widgets import LogoMark, NavButton, Toast
from . import __version__

APP_TITLE = "墨阅 · 本地小说阅读器"


class MainWindow(QMainWindow):
    def __init__(self, store: Store, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.store = store
        self.theme = theme
        self.theme_key = theme.key
        self._section = "all"
        self._return_section = "all"
        self._settings_dialog: Optional[SettingsDialog] = None
        self._toast: Optional[Toast] = None
        self._write_error_notice_shown = False
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(1000, 700)
        self.resize(1280, 830)
        self._build_ui()
        self.store.on_write_error = self._on_store_write_error
        self._build_shortcuts()
        self._restore_geometry()
        QTimer.singleShot(0, self._after_show)

    # ---------------- shell ----------------
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("Root")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self.sidebar = self._build_sidebar()
        shell.addWidget(self.sidebar)

        self.stack = QStackedWidget(root)
        self.stack.setObjectName("ContentStack")
        shell.addWidget(self.stack, 1)

        self.library = LibraryPage(self.store, self.theme, self.stack)
        self.library.open_book.connect(self.open_book)
        self.library.import_requested.connect(self.choose_files)
        self.library.sample_requested.connect(self._open_sample)
        self.library.files_dropped.connect(self.import_files)
        self.library.context_requested.connect(self.show_book_menu)
        self.stack.addWidget(self.library)

        self.bookmarks = BookmarksPage(self.store, self.theme, self.stack)
        self.bookmarks.open_bookmark.connect(self.open_bookmark)
        self.bookmarks.delete_bookmark.connect(self.delete_bookmark)
        self.stack.addWidget(self.bookmarks)

        self.files = FilesPage(self.store, self.theme, self.stack)
        self.files.open_requested.connect(self.open_book)
        self.files.locate_requested.connect(self.locate_original)
        self.files.relink_requested.connect(self.relink_original)
        self.files.remove_requested.connect(self.remove_book)
        self.stack.addWidget(self.files)

        self.reader = ReaderPage(self.store, self.theme, self.stack)
        self.reader.back_requested.connect(self.back_to_library)
        self.reader.theme_requested.connect(self.apply_theme)
        self.reader.fullscreen_requested.connect(self.toggle_fullscreen)
        self.reader.title_changed.connect(self._on_reader_title_changed)
        self.stack.addWidget(self.reader)
        self.stack.setCurrentWidget(self.library)

        self._toast = Toast(root)
        self._toast.hide()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame(self)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(226)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 24, 16, 18)
        layout.setSpacing(0)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        self.logo = LogoMark(self.theme, 42, sidebar)
        brand.addWidget(self.logo, 0, Qt.AlignTop)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        name = QLabel("墨阅", sidebar)
        name.setObjectName("BrandName")
        brand_text.addWidget(name)
        sub = QLabel("MOYUE  READER", sidebar)
        sub.setObjectName("BrandSub")
        brand_text.addWidget(sub)
        brand.addLayout(brand_text)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(36)

        caption = QLabel("书  架", sidebar)
        caption.setObjectName("SidebarCaption")
        layout.addWidget(caption)
        layout.addSpacing(8)

        self.nav_buttons = {}
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for key, text, icon_name in (
            ("all", "全部书籍", "books"),
            ("recent", "最近阅读", "clock"),
            ("bookmarks", "书签", "bookmark"),
            ("files", "原文件", "file"),
        ):
            button = NavButton(text, icon_name, self.theme, sidebar)
            button.clicked.connect(lambda _checked=False, k=key: self.show_section(k))
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            layout.addWidget(button)
            layout.addSpacing(3)
        self.nav_buttons["all"].setChecked(True)
        layout.addStretch(1)

        footer = QFrame(sidebar)
        footer.setObjectName("SidebarFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(13, 12, 13, 12)
        footer_layout.setSpacing(3)
        quote = QLabel("在文字里，慢下来。", footer)
        quote.setObjectName("SidebarQuote")
        footer_layout.addWidget(quote)
        quote_sub = QLabel("阅读，是一种缓慢的抵达。", footer)
        quote_sub.setObjectName("SidebarQuoteSub")
        footer_layout.addWidget(quote_sub)
        layout.addWidget(footer)
        layout.addSpacing(10)

        self.settings_button = NavButton("设置", "settings", self.theme, sidebar)
        self.settings_button.setCheckable(False)
        self.settings_button.clicked.connect(self.open_settings)
        layout.addWidget(self.settings_button)
        layout.addSpacing(10)
        version = QLabel(f"v{__version__}   ·   本地阅读", sidebar)
        version.setObjectName("BrandSub")
        version.setContentsMargins(12, 0, 0, 0)
        layout.addWidget(version)
        return sidebar

    def _build_shortcuts(self) -> None:
        def add(sequence: str, callback) -> None:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(callback)

        add("Ctrl+F", self._focus_search)
        add("Ctrl+O", self._shortcut_import)
        add("Ctrl+1", lambda: self.show_section("all"))
        add("Ctrl+2", lambda: self.show_section("recent"))
        add("Ctrl+3", lambda: self.show_section("bookmarks"))
        add("Ctrl+4", lambda: self.show_section("files"))

    def _focus_search(self) -> None:
        if self.stack.currentWidget() is self.reader:
            self.reader.open_search()
        elif self.stack.currentWidget() is self.library:
            self.library.focus_search()
        elif self.stack.currentWidget() is self.files:
            self.files.focus_search()

    def _shortcut_import(self) -> None:
        if self.stack.currentWidget() is not self.reader:
            self.choose_files()

    # ---------------- navigation ----------------
    def show_section(self, section: str) -> None:
        if section not in ("all", "recent", "bookmarks", "files"):
            return
        if self.stack.currentWidget() is self.reader:
            return
        self._section = section
        self._return_section = section
        self._set_nav_checked(section)
        if section == "bookmarks":
            self.bookmarks.refresh(preserve_scroll=False)
            self.stack.setCurrentWidget(self.bookmarks)
        elif section == "files":
            self.files.refresh(preserve_scroll=False)
            self.stack.setCurrentWidget(self.files)
        else:
            self.library.set_mode(section)
            if section == "all":
                self.library.refresh(preserve_scroll=False)
            self.stack.setCurrentWidget(self.library)
        self.sidebar.show()
        self.setWindowTitle(APP_TITLE)
        self.library.scroll.verticalScrollBar().setValue(0)

    def _set_nav_checked(self, section: str) -> None:
        for key, button in self.nav_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == section)
            button.blockSignals(False)
            button._refresh_icon()

    def back_to_library(self) -> None:
        self.reader.persist_progress()
        self.reader.close_panels()
        if self.isFullScreen():
            self.showNormal()
        self.reader.set_fullscreen_state(False)
        self.sidebar.show()
        if self._return_section == "bookmarks":
            self.bookmarks.refresh(preserve_scroll=True)
            self.stack.setCurrentWidget(self.bookmarks)
        elif self._return_section == "files":
            self.files.refresh(preserve_scroll=True)
            self.stack.setCurrentWidget(self.files)
        else:
            self.library.refresh(preserve_scroll=True)
            self.stack.setCurrentWidget(self.library)
        self._section = self._return_section
        self._set_nav_checked(self._return_section)
        self.setWindowTitle(APP_TITLE)
        self._toast.hide()

    def _on_reader_title_changed(self, title: str) -> None:
        chapter = title.strip()
        self.setWindowTitle(f"{chapter} · 墨阅" if chapter else APP_TITLE)

    def _after_show(self) -> None:
        if self._toast is not None:
            self._toast.raise_()
        if self.store.data_notice:
            if self.store.read_only:
                self._show_toast("数据目录不可写，本次设置可能无法保存")
            else:
                self._show_toast("原数据目录不可写，已切换到备用目录")

    def _on_store_write_error(self, message: str) -> None:
        if self._write_error_notice_shown:
            return
        self._write_error_notice_shown = True
        self._show_toast("保存失败：无法写入数据目录")

    # ---------------- opening books ----------------
    def open_book(
        self,
        book_id: str,
        start_chapter: Optional[int] = None,
        start_ratio: Optional[float] = None,
    ) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        if not book.available:
            QMessageBox.warning(
                self,
                "找不到这本书",
                f"《{book.title}》的原文件可能已经被移动或删除。\n\n{book.path}\n\n"
                "你可以在书籍信息里重新查看文件位置，或把它从书架移除。",
            )
            return
        self._return_section = self._section
        if self.stack.currentWidget() is self.bookmarks:
            self._return_section = "bookmarks"
        elif self.stack.currentWidget() is self.files:
            self._return_section = "files"
        elif self.stack.currentWidget() is self.library:
            self._return_section = self.library.mode

        progress = QProgressDialog(f"正在打开《{book.title}》…", "", 0, 0, self)
        progress.setWindowTitle("墨阅")
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumWidth(420)
        progress.setMinimumDuration(180)
        progress.show()
        QApplication.processEvents()
        try:
            content = parse_book(book.path)
        except BookParseError as exc:
            progress.close()
            QMessageBox.critical(self, "打开失败", str(exc))
            return
        except Exception as exc:  # 防止损坏文件导致崩溃
            progress.close()
            QMessageBox.critical(self, "打开失败", f"解析这本书时遇到问题：\n{exc}")
            return
        progress.close()
        self.store.touch_book(book.id)
        self.reader.load_book(book, content, start_chapter, start_ratio)
        self.sidebar.hide()
        self.stack.setCurrentWidget(self.reader)
        self.reader.setFocus(Qt.OtherFocusReason)
        chapter = content.chapters[self.reader._chapter_index].title if content.chapters else ""
        self.setWindowTitle(f"{book.title} · {chapter} · 墨阅" if chapter else f"{book.title} · 墨阅")
        self._toast.hide()

    def open_bookmark(self, book_id: str, chapter_index: int, chapter_ratio: float) -> None:
        self.open_book(book_id, start_chapter=chapter_index, start_ratio=chapter_ratio)

    def delete_bookmark(self, bookmark_id: str) -> None:
        if self.store.remove_bookmark(bookmark_id):
            self.bookmarks.refresh(preserve_scroll=True)
            self._show_toast("书签已删除")

    # ---------------- import ----------------
    def _last_import_dir(self) -> str:
        value = str(self.store.settings.get("last_import_dir", "") or "")
        if value and os.path.isdir(value):
            return value
        for book in self.store.books:
            if book.available:
                return os.path.dirname(book.path)
        return os.path.expanduser("~")

    def choose_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "导入本地小说",
            self._last_import_dir(),
            "小说文件 (*.txt *.epub *.pdf);;文本文件 (*.txt);;EPUB 电子书 (*.epub);;PDF 文档 (*.pdf);;所有文件 (*.*)",
        )
        if paths:
            self.store.update_settings(last_import_dir=os.path.dirname(paths[0]))
            self.import_files(paths)

    def import_files(self, paths: List[str], open_after: bool = False) -> None:
        unique = []
        seen = set()
        for path in paths:
            try:
                real = os.path.normcase(os.path.abspath(path))
            except (OSError, TypeError):
                continue
            if real in seen:
                continue
            seen.add(real)
            if os.path.splitext(path)[1].lower() not in SUPPORTED_EXTENSIONS:
                continue
            unique.append(path)
        if not unique:
            QMessageBox.information(self, "没有可导入的文件", "目前支持 TXT、EPUB 和 PDF 格式。")
            return

        progress = QProgressDialog("正在导入书籍…", "", 0, len(unique), self)
        progress.setWindowTitle("导入书籍")
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumWidth(460)
        progress.setMinimumDuration(0)
        progress.show()
        QApplication.processEvents()

        imported: List[LibraryBook] = []
        duplicates = 0
        errors = []
        scanned: List[Tuple[str, int]] = []
        for index, path in enumerate(unique):
            progress.setValue(index)
            progress.setLabelText(f"正在导入  {os.path.basename(path)}")
            QApplication.processEvents()
            if self.store.find_by_path(path) is not None:
                duplicates += 1
                continue
            try:
                content = parse_book(path)
                book = self.store.add_book(content, path)
                imported.append(book)
            except ScannedPdfError as exc:
                scanned.append((path, exc.page_count))
            except BookParseError as exc:
                errors.append(f"{os.path.basename(path)}：{exc}")
            except Exception as exc:
                errors.append(f"{os.path.basename(path)}：{exc}")
        progress.setValue(len(unique))
        progress.close()

        if scanned:
            imported.extend(self._ocr_scanned_pdfs(scanned, errors))

        self.library.refresh(preserve_scroll=True)
        self.bookmarks.refresh(preserve_scroll=True)
        self.files.refresh(preserve_scroll=True)
        if self.stack.currentWidget() is self.bookmarks:
            pass
        if imported:
            if self._section != "all":
                self.show_section("all")
            else:
                self.library.refresh(preserve_scroll=False)
            if len(imported) == 1:
                self._show_toast(f"已导入《{imported[0].title}》")
            else:
                self._show_toast(f"已导入 {len(imported)} 本书")
            if open_after and len(imported) == 1:
                self.open_book(imported[0].id)
        elif duplicates and not errors:
            self._show_toast("这些书已经在书架上了")
        if errors:
            details = "\n".join(errors[:6])
            if len(errors) > 6:
                details += f"\n…另有 {len(errors) - 6} 个文件失败"
            QMessageBox.warning(
                self,
                "部分文件未能导入",
                f"有 {len(errors)} 个文件导入失败：\n\n{details}",
            )

    def _ocr_scanned_pdfs(
        self, scanned: List[Tuple[str, int]], errors: List[str]
    ) -> List[LibraryBook]:
        if not scanned:
            return []
        if not ocr_available():
            for path, _ in scanned:
                errors.append(f"{os.path.basename(path)}：扫描版 PDF 需要 OCR 组件，当前版本未安装")
            return []
        total_pages = sum(max(0, pages) for _, pages in scanned)
        dialog = QMessageBox(self)
        dialog.setWindowTitle("扫描版 PDF")
        dialog.setIcon(QMessageBox.Question)
        if len(scanned) == 1:
            detail = f"《{Path(scanned[0][0]).stem}》共 {scanned[0][1]} 页，没有文字层。"
        else:
            detail = f"发现 {len(scanned)} 个扫描版 PDF，共 {total_pages} 页，没有文字层。"
        dialog.setText(f"{detail}\n\n是否使用内置 OCR 识别并加入书架？")
        dialog.setInformativeText(
            "识别在本机离线进行，不会上传文件。页数较多时需要几分钟，期间可以取消。"
        )
        start_button = dialog.addButton("开始 OCR", QMessageBox.AcceptRole)
        dialog.addButton("暂不", QMessageBox.RejectRole)
        dialog.exec()
        if dialog.clickedButton() is not start_button:
            self._show_toast("已跳过扫描版 PDF")
            return []

        imported: List[LibraryBook] = []
        for path, page_count in scanned:
            progress = QProgressDialog(
                "正在准备 OCR…", "取消", 0, max(1, page_count), self
            )
            progress.setWindowTitle("OCR 识别")
            progress.setWindowModality(Qt.WindowModal)
            progress.setMinimumWidth(520)
            progress.setMinimumDuration(0)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            progress.setValue(0)
            progress.show()
            QApplication.processEvents()

            def report(current: int, total: int, message: str) -> bool:
                progress.setMaximum(max(1, total))
                progress.setValue(max(0, min(current, total)))
                progress.setLabelText(message)
                QApplication.processEvents()
                return not progress.wasCanceled()

            try:
                result = ocr_pdf_book(path, report)
                content = result.content
                note_count = 0
                missing_notes = 0
                for chapter in content.chapters:
                    extraction = extract_notes(chapter.text)
                    note_count += len(extraction.notes)
                    missing_notes += sum(1 for note in extraction.notes if note.missing)
                description = f"OCR · {result.page_count} 页"
                if note_count:
                    description += f" · {note_count} 条注释"
                    if missing_notes:
                        description += f"（{missing_notes} 条待核对）"
                content.description = f"{description}\n原文件：{os.path.basename(path)}"
                ocr_dir = self.store.root / "ocr"
                epub_path = save_ocr_epub(content, ocr_dir)
                book = self.store.add_book(content, str(epub_path), original_path=path)
                imported.append(book)
                message = f"OCR 完成：{content.title}"
                if missing_notes:
                    message += f"（{missing_notes} 条注释待核对）"
                self._show_toast(message)
            except OcrCancelled:
                progress.close()
                self._show_toast("已取消 OCR")
                break
            except OcrUnavailableError as exc:
                errors.append(f"{os.path.basename(path)}：{exc}")
                break
            except (OcrError, OSError) as exc:
                errors.append(f"{os.path.basename(path)}：{exc}")
            except Exception as exc:
                errors.append(f"{os.path.basename(path)}：OCR 失败：{exc}")
            finally:
                progress.close()
        return imported

    def open_external_file(self, path: str) -> None:
        if not os.path.isfile(path):
            QMessageBox.warning(self, "找不到文件", f"文件不存在：\n{path}")
            return
        if os.path.splitext(path)[1].lower() not in SUPPORTED_EXTENSIONS:
            QMessageBox.information(self, "不支持的格式", "墨阅支持 TXT、EPUB 和 PDF 文件。")
            return
        existing = self.store.find_by_path(path)
        if existing is not None:
            self.open_book(existing.id)
            return
        self.import_files([path], open_after=True)

    def _open_sample(self) -> None:
        from .main import ensure_sample_path

        sample = ensure_sample_path(self.store)
        if not sample or not os.path.isfile(sample):
            QMessageBox.information(self, "示例不可用", "示例文件没有随程序一起安装。")
            return
        existing = self.store.find_by_path(sample)
        if existing is not None:
            self.open_book(existing.id)
            return
        self.import_files([sample], open_after=True)

    # ---------------- context menu / details ----------------
    def show_book_menu(self, book_id: str, global_pos: QPoint) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        menu = QMenu(self)
        read_action = menu.addAction("继续阅读" if book.progress > 0 else "开始阅读")
        read_action.setEnabled(book.available)
        info_action = menu.addAction("书籍信息")
        locate_action = menu.addAction("在文件夹中显示")
        menu.addSeparator()
        remove_action = menu.addAction("从书架移除")
        chosen = menu.exec(global_pos)
        if chosen is read_action:
            self.open_book(book_id)
        elif chosen is info_action:
            self.show_book_details(book_id)
        elif chosen is locate_action:
            self._locate_book(book)
        elif chosen is remove_action:
            self.remove_book(book_id)

    def show_book_details(self, book_id: str) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        dialog = BookDetailsDialog(self.store, book, self.theme, self)
        dialog.exec()
        if dialog.removed:
            self.library.refresh(preserve_scroll=True)
            self.bookmarks.refresh(preserve_scroll=True)
            self.files.refresh(preserve_scroll=True)
            self._show_toast("已从书架移除")
        else:
            self.library.refresh(preserve_scroll=True)
            self.bookmarks.refresh(preserve_scroll=True)
            self.files.refresh(preserve_scroll=True)

    def locate_original(self, book_id: str) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        path = book.source_path
        try:
            if os.path.isfile(path):
                import subprocess

                subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])
            else:
                QMessageBox.information(self, "文件不存在", f"找不到原文件：\n{path}")
        except OSError:
            QMessageBox.information(self, "无法打开", "无法打开文件所在目录。")

    def relink_original(self, book_id: str) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        start = os.path.dirname(book.source_path) if book.source_path else self._last_import_dir()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "重新关联原文件",
            start,
            "书籍文件 (*.txt *.epub *.pdf *.md);;所有文件 (*)",
        )
        if not path:
            return
        updated = self.store.relink_source(book_id, path)
        if updated is None:
            return
        self.library.refresh(preserve_scroll=True)
        self.files.refresh(preserve_scroll=True)
        self._show_toast("原文件路径已更新")

    def _locate_book(self, book: LibraryBook) -> None:
        try:
            source = book.source_path
            if os.path.isfile(source):
                import subprocess

                subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(source)])
            else:
                QMessageBox.information(self, "文件不存在", f"找不到文件：\n{source}")
        except OSError:
            QMessageBox.information(self, "无法打开", "无法打开文件所在目录。")

    def remove_book(self, book_id: str) -> None:
        book = self.store.find_book(book_id)
        if book is None:
            return
        if bool(self.store.settings.get("confirm_remove", True)):
            box = QMessageBox(self)
            box.setWindowTitle("移除书籍")
            box.setIcon(QMessageBox.Question)
            box.setText(f"要从书架移除《{book.title}》吗？")
            box.setInformativeText("只移除书架记录，不会删除你电脑上的原文件。")
            yes = box.addButton("移除", QMessageBox.AcceptRole)
            box.addButton("取消", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
        if self.store.remove_book(book_id):
            self.library.refresh(preserve_scroll=True)
            self.bookmarks.refresh(preserve_scroll=True)
            self.files.refresh(preserve_scroll=True)
            self._show_toast("已从书架移除")

    # ---------------- settings / theme ----------------
    def apply_theme(self, key: str) -> None:
        theme = get_theme(key)
        self.theme = theme
        self.theme_key = theme.key
        self.store.update_settings(theme=theme.key)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(app_stylesheet(theme))
        self.logo.set_theme(theme)
        for button in self.nav_buttons.values():
            button.set_theme(theme)
        self.settings_button.set_theme(theme)
        self.library.apply_theme(theme)
        self.bookmarks.apply_theme(theme)
        self.files.apply_theme(theme)
        self.reader.apply_theme(theme)
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            self._settings_dialog.set_theme(theme)
        if self._toast is not None:
            self._toast.raise_()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.store, self.theme, self)
        dialog.theme_selected.connect(self.apply_theme)
        self._settings_dialog = dialog
        dialog.exec()
        self._settings_dialog = None

    def toggle_fullscreen(self) -> None:
        if self.stack.currentWidget() is not self.reader:
            return
        if self.isFullScreen():
            self.showNormal()
            self.reader.set_fullscreen_state(False)
        else:
            self.showFullScreen()
            self.reader.set_fullscreen_state(True)

    # ---------------- misc ----------------
    def _show_toast(self, message: str) -> None:
        if self._toast is None:
            return
        self._toast.show_message(message)

    def _restore_geometry(self) -> None:
        encoded = str(self.store.settings.get("window_geometry", "") or "")
        restored = False
        if encoded:
            try:
                restored = self.restoreGeometry(QByteArray.fromBase64(encoded.encode("ascii")))
            except Exception:
                restored = False
        if not restored:
            screen = self.screen()
            if screen is not None:
                available = screen.availableGeometry()
                width = min(1280, max(1000, available.width() - 80))
                height = min(830, max(700, available.height() - 80))
                self.resize(width, height)
                self.move(available.center() - self.rect().center())
        self._clamp_to_screen()

    def _clamp_to_screen(self) -> None:
        screen = self.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        geometry = self.frameGeometry()
        if not available.intersects(geometry):
            self.resize(min(1280, available.width() - 40), min(830, available.height() - 40))
            self.move(available.center() - self.rect().center())

    def closeEvent(self, event) -> None:
        try:
            self.reader.persist_progress()
        except Exception:
            pass
        try:
            encoded = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.store.update_settings(window_geometry=encoded)
        except Exception:
            pass
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._toast is not None and self._toast.isVisible():
            self._toast.reposition()
