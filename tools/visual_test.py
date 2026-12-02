"""生成一组具有真实数据的界面截图，并做交互冒烟检查。"""

from __future__ import annotations

import shutil
import sys
import traceback
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from app.dialogs import BookDetailsDialog, SettingsDialog
from app.main import register_bundled_fonts, seed_sample
from app.main_window import MainWindow
from app.parsers import parse_book
from app.reader_panels import SearchDialog
from app.storage import Store
from app.theme import app_stylesheet, get_theme, preferred_ui_font
from PySide6.QtGui import QFont


OUT = ROOT / "shots_visual"
DATA = ROOT / "visual_data"
BOOKS = DATA / "books"
RUN = datetime.now().strftime("%H%M%S")
DATA_RUN = DATA / f"store-{RUN}"


def build_store() -> Store:
    if DATA_RUN.exists():
        shutil.rmtree(DATA_RUN, ignore_errors=True)
    BOOKS.mkdir(parents=True, exist_ok=True)
    store = Store(DATA_RUN)
    sample = ROOT / "samples" / "山海夜行.txt"
    base_text = sample.read_text(encoding="utf-8")
    seeds = [
        ("山海夜行.txt", None),
        ("长夜将尽 - 沈砚.txt", None),
        ("雪落长安 - 顾青.txt", None),
        ("星槎渡 - 江鹤.txt", None),
        ("荒原来信 - 周野.txt", None),
        ("南方有座不眠的城 - 林晚.txt", None),
    ]
    contents = {}
    for name, _ in seeds:
        path = BOOKS / name
        if not path.exists():
            path.write_text(base_text, encoding="utf-8")
        if store.find_by_path(str(path)) is None:
            content = parse_book(str(path))
            book = store.add_book(content, str(path))
            contents[book.id] = content
        else:
            book = store.find_by_path(str(path))
            contents[book.id] = parse_book(str(path))
    now = datetime.now()
    progress_values = [0.08, 0.42, 0.23, 0.61, 0.0, 0.87]
    last_values = [8, 1, 27, 55, None, 190]
    for index, book in enumerate(store.books):
        chapter = min(5, int(progress_values[index] * 6))
        chapter_title = contents[book.id].chapters[chapter].title
        store.record_progress(
            book.id,
            chapter,
            0.35,
            6,
            total_progress=progress_values[index],
            chapter_title=chapter_title,
        )
        book.progress = progress_values[index]
        if last_values[index] is None:
            book.last_opened = ""
        else:
            book.last_opened = (now - timedelta(minutes=last_values[index])).isoformat(timespec="seconds")
        book.chapter_title = chapter_title
    store.save_library()
    if not store.bookmarks:
        first = store.books[1]
        store.add_bookmark(first.id, 2, "第三章 一封没有地址的信", 0.28, 0.4,
                           snippet="那封信没有地址。信封是旧黄色的，正面只写着三个字。")
        second = store.books[3]
        store.add_bookmark(second.id, 4, "第五章 山那边的海", 0.65, 0.75,
                           snippet="原来他走了这么远。原来岸一直都在。")
    store.finish_first_run()
    return store


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    register_bundled_fonts()
    app.setFont(QFont(preferred_ui_font(), 10))
    store = build_store()
    theme = get_theme("sepia")
    app.setStyleSheet(app_stylesheet(theme))
    window = MainWindow(store, theme)
    window.resize(1320, 900)
    window.show()
    QTest.qWait(800)
    report = ["VISUAL TEST", f"books={len(store.books)}"]
    try:
        window.grab().save(str(OUT / "01_library.png"))
        assert len(store.books) == 6
        hero = store.recently_read(1)[0]
        window.open_book(hero.id)
        QTest.qWait(700)
        assert window.stack.currentWidget() is window.reader
        assert window.reader._chapter_index >= 0
        window.grab().save(str(OUT / "02_reader.png"))
        report.append(f"reader={window.reader.book.title}")

        window.reader.toggle_settings()
        QTest.qWait(450)
        window.grab().save(str(OUT / "03_settings_panel.png"))
        window.reader.close_panels()
        QTest.qWait(250)

        chapters = window.reader.chapters
        dialog = SearchDialog(chapters, theme, current_chapter=window.reader._chapter_index, preselected="潮声")
        dialog.show()
        QTest.qWait(200)
        dialog.search.edit.setText("潮声")
        dialog._perform_search()
        QTest.qWait(300)
        assert dialog.results.topLevelItemCount() > 0
        dialog.grab().save(str(OUT / "04_search.png"))
        report.append(f"search_results={dialog.results.topLevelItemCount()}")
        dialog.close()

        window.reader.toggle_toc()
        QTest.qWait(450)
        window.grab().save(str(OUT / "05_toc.png"))
        window.reader.close_panels()

        before = len(store.bookmarks)
        existing_ids = {mark.id for mark in store.bookmarks}
        window.reader.add_bookmark()
        QTest.qWait(200)
        new_marks = [mark for mark in store.bookmarks if mark.id not in existing_ids]
        assert new_marks
        report.append(f"bookmark_added={new_marks[0].chapter_title}")
        for mark in new_marks:
            store.remove_bookmark(mark.id)
        assert len(store.bookmarks) == before
        window.reader.persist_progress()
        window.back_to_library()
        QTest.qWait(500)
        window.show_section("bookmarks")
        QTest.qWait(500)
        window.grab().save(str(OUT / "06_bookmarks.png"))

        details = BookDetailsDialog(store, store.books[1], theme, window)
        details.show()
        QTest.qWait(250)
        details.grab().save(str(OUT / "07_book_details.png"))
        details.close()

        settings = SettingsDialog(store, theme, window)
        settings.show()
        QTest.qWait(250)
        settings.grab().save(str(OUT / "08_settings_dialog.png"))
        settings.close()

        window.apply_theme("night")
        QTest.qWait(650)
        window.show_section("all")
        QTest.qWait(400)
        window.grab().save(str(OUT / "09_library_night.png"))
        window.open_book(store.books[2].id)
        QTest.qWait(650)
        window.grab().save(str(OUT / "10_reader_night.png"))
        window.back_to_library()
        window.apply_theme("sepia")
        QTest.qWait(300)

        # 修改排版并验证持久化
        window.open_book(store.books[2].id)
        QTest.qWait(500)
        old_font = window.reader.settings.get("font_size")
        window.reader._change_font_size(2)
        QTest.qWait(300)
        assert int(store.settings.get("font_size", 0)) == int(old_font) + 2
        window.reader.toggle_toc()
        QTest.qWait(300)
        window.reader.close_panels()
        window.back_to_library()

        # 全书搜索跳转、翻页、导入
        window.open_book(store.books[0].id)
        QTest.qWait(300)
        window.reader._on_search_result(0, 0, "潮声")
        QTest.qWait(300)
        assert len(window.reader.browser.extraSelections()) > 0
        start_value = window.reader.browser.verticalScrollBar().value()
        window.reader.next_page()
        QTest.qWait(250)
        assert window.reader.browser.verticalScrollBar().value() >= start_value
        report.append("search_jump=OK")
        window.back_to_library()

        imported_path = DATA / f"导入测试-{RUN}.txt"
        imported_path.write_text(
            "书名：导入测试\n作者：测试\n\n第一章 开始\n\n这是一次导入测试。\n\n第二章 继续\n\n导入之后仍然可以阅读。",
            encoding="utf-8",
        )
        before_count = len(store.books)
        window.import_files([str(imported_path)])
        QTest.qWait(500)
        assert len(store.books) == before_count + 1
        imported_book = store.find_by_path(str(imported_path))
        assert imported_book is not None
        report.append(f"import={imported_book.title}")
        store.remove_book(imported_book.id)
        window.library.refresh()
        report.append("OK")
        (OUT / "report.txt").write_text("\n".join(report), encoding="utf-8")
        window.close()
        QTest.qWait(100)
        print("\n".join(report))
        app.quit()
        return 0
    except Exception:
        details = traceback.format_exc()
        (OUT / "error.txt").write_text(details, encoding="utf-8")
        print(details)
        app.quit()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
