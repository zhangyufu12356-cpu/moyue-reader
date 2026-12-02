"""墨阅 · 应用入口。"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME, APP_NAME_EN, __version__
from .main_window import MainWindow
from .parsers import SUPPORTED_EXTENSIONS, parse_book
from .storage import Store
from .theme import app_stylesheet, get_theme, preferred_ui_font


def resource_path(relative: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return str(base / relative)


def register_bundled_fonts() -> list[str]:
    fonts_dir = Path(resource_path("assets/fonts"))
    if not fonts_dir.is_dir():
        return []
    loaded = []
    for path in sorted(fonts_dir.glob("*")):
        if path.suffix.lower() in (".ttf", ".otf", ".ttc"):
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                loaded.extend(QFontDatabase.applicationFontFamilies(font_id))
    return loaded


def set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MoYue.Reader.1")
    except Exception:
        pass


def log_error(root: Path, message: str) -> None:
    try:
        root.mkdir(parents=True, exist_ok=True)
        with (root / "error.log").open("a", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except OSError:
        pass


def ensure_sample_path(store: Store) -> Optional[str]:
    """把随程序附带的示例复制到稳定的数据目录，避免 onefile 临时目录失效。"""
    source = Path(resource_path("samples/山海夜行.txt"))
    if not source.is_file():
        return None
    target = store.root / "samples" / source.name
    if not target.is_file():
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        except OSError:
            return str(source)
    return str(target)


def seed_sample(store: Store) -> None:
    if not store.first_run:
        return
    if store.books:
        store.finish_first_run()
        return
    sample = ensure_sample_path(store)
    if sample:
        try:
            content = parse_book(sample)
            store.add_book(content, sample)
        except Exception as exc:
            log_error(store.root, f"示例小说导入失败：{exc}")
    store.finish_first_run()


def run_smoke_test(
    app: QApplication,
    window: MainWindow,
    store: Store,
    out_dir: Path,
    target_file: Optional[str] = None,
) -> None:
    from PySide6.QtTest import QTest

    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        window.show()
        window.resize(1280, 840)
        QTest.qWait(700)
        library_path = out_dir / "library.png"
        window.grab().save(str(library_path))
        opened = ""
        if target_file:
            window.open_external_file(target_file)
            QTest.qWait(900)
        if target_file and window.reader.book is not None:
            opened = window.reader.book.title
            window.grab().save(str(out_dir / "reader.png"))
            window.reader.toggle_toc()
            QTest.qWait(400)
            window.grab().save(str(out_dir / "toc.png"))
            window.reader.close_panels()
        elif store.books:
            book = store.books[0]
            window.open_book(book.id)
            QTest.qWait(700)
            reader_path = out_dir / "reader.png"
            window.grab().save(str(reader_path))
            opened = book.title
            window.reader.toggle_toc()
            QTest.qWait(400)
            toc_path = out_dir / "toc.png"
            window.grab().save(str(toc_path))
            window.reader.close_panels()
        report = [
            "OK",
            f"version={__version__}",
            f"qt={app.applicationVersion()}",
            f"books={len(store.books)}",
            f"opened={opened}",
            f"format={window.reader.book.fmt if window.reader.book else ''}",
            f"library={library_path}",
            f"reader={out_dir / 'reader.png'}",
        ]
        (out_dir / "smoke-ok.txt").write_text("\n".join(report), encoding="utf-8")
        app.exit(0)
    except Exception:
        details = traceback.format_exc()
        log_error(store.root, details)
        try:
            (out_dir / "smoke-error.txt").write_text(details, encoding="utf-8")
        except OSError:
            pass
        app.exit(2)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} · 本地小说阅读器")
    parser.add_argument("files", nargs="*", help="启动时打开的 TXT / EPUB / PDF 文件")
    parser.add_argument("--data-dir", default="", help="自定义书库数据目录")
    parser.add_argument("--version", action="store_true", help="显示版本号")
    parser.add_argument("--smoke-test", nargs="?", const="", default=None, metavar="DIR", help=argparse.SUPPRESS)
    parser.add_argument(
        "--ocr-smoke",
        nargs=2,
        metavar=("PDF", "EPUB"),
        default=None,
        help=argparse.SUPPRESS,
    )
    args, qt_args = parser.parse_known_args(argv)

    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    if args.ocr_smoke:
        from .ocr import ocr_pdf_book, write_epub

        pdf_path, epub_path = args.ocr_smoke
        try:
            result = ocr_pdf_book(pdf_path)
            write_epub(result.content, Path(epub_path))
            print(f"OCR OK pages={result.page_count} chapters={len(result.content.chapters)}")
            return 0
        except Exception as exc:
            print(f"OCR FAILED: {exc}", file=sys.stderr)
            return 2

    smoke = args.smoke_test is not None
    if smoke:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    set_windows_app_id()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([sys.argv[0]] + list(qt_args))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("MoYue")
    app.setOrganizationDomain("moyue.local")
    app.setStyle("Fusion")
    register_bundled_fonts()
    app.setFont(QFont(preferred_ui_font(), 10))

    icon_path = Path(resource_path("assets/app.ico"))
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else None
    if data_dir is None and smoke:
        data_dir = Path(tempfile.gettempdir()) / "MoYueSmokeStore"
    store = Store(data_dir)

    def handle_exception(exc_type, exc_value, exc_tb) -> None:
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_error(store.root, details)
        try:
            QMessageBox.critical(None, "墨阅遇到了一点问题", f"程序遇到了未处理的错误：\n\n{exc_value}\n\n错误日志：{store.root / 'error.log'}")
        except Exception:
            pass

    sys.excepthook = handle_exception

    seed_sample(store)
    theme = get_theme(str(store.settings.get("theme", "sepia")))
    app.setStyleSheet(app_stylesheet(theme))
    window = MainWindow(store, theme)
    window.setWindowIcon(app.windowIcon())
    window.show()

    files = [os.path.abspath(path) for path in args.files if path]
    if files and not smoke:
        def open_files() -> None:
            if len(files) == 1:
                window.open_external_file(files[0])
            else:
                valid = [path for path in files if os.path.splitext(path)[1].lower() in SUPPORTED_EXTENSIONS]
                if valid:
                    window.import_files(valid)
                    if len(valid) == 1:
                        book = store.find_by_path(valid[0])
                        if book is not None:
                            window.open_book(book.id)
        QTimer.singleShot(180, open_files)

    if smoke:
        out_dir = Path(args.smoke_test).expanduser().resolve() if args.smoke_test else store.root / "smoke"
        target_file = files[0] if files else None
        QTimer.singleShot(350, lambda: run_smoke_test(app, window, store, out_dir, target_file))

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
