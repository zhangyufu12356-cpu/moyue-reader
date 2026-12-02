from __future__ import annotations

import unittest
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pymupdf

from app.models import BookContent, Chapter
from app.notes import extract_notes, note_marker_matches
from app.ocr import (
    AUX_PREFIX,
    OcrLine,
    OcrParagraph,
    _find_horizontal_rule,
    _is_heading,
    _paragraphs_for_page,
    _paragraphs_to_chapters,
    write_epub,
)
from app.parsers import (
    BookParseError,
    ScannedPdfError,
    decode_text,
    parse_book,
    parse_epub,
    parse_pdf,
    parse_txt,
)
from app.storage import Store


SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "山海夜行.txt"
TEMP_ROOT = Path(__file__).resolve().parent / "_tmp"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


@contextmanager
def temp_dir():
    """测试目录固定在 workspace 内，避免沙箱拦截系统 Temp。"""
    path = TEMP_ROOT / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    yield str(path)


class ParserTests(unittest.TestCase):
    def test_sample_metadata_and_chapters(self):
        content = parse_book(str(SAMPLE))
        self.assertEqual(content.title, "山海夜行")
        self.assertEqual(content.author, "墨阅示例")
        self.assertEqual(content.fmt, "txt")
        self.assertEqual(len(content.chapters), 6)
        self.assertGreater(content.word_count, 3000)
        self.assertIn("潮声不在的夜晚", content.chapters[0].title)
        self.assertIn("那天夜里，海没有响", content.chapters[0].text)
        self.assertFalse(content.chapters[0].text.startswith("第一章"))

    def test_filename_metadata_by_author(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "仙人消失之后by九方烨.txt"
            path.write_text("第一章 开始\n\n这是一个测试故事。", encoding="utf-8")
            content = parse_txt(str(path))
            self.assertEqual(content.title, "仙人消失之后")
            self.assertEqual(content.author, "九方烨")

    def test_square_bracket_metadata_and_cleanup(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "《长夜行》作者：测试者[完结].txt"
            path.write_text("第一章 风起\n\n正文。", encoding="utf-8")
            content = parse_txt(str(path))
            self.assertEqual(content.title, "长夜行")
            self.assertEqual(content.author, "测试者")

    def test_gb18030_encoding(self):
        text = "第一章 旧梦\n\n" + "青石巷里落着细雨，林照听见远处的潮声。" * 30
        raw = text.encode("gb18030")
        decoded, encoding = decode_text(raw)
        self.assertIn("潮声", decoded)
        self.assertIn("GB", encoding)
        with temp_dir() as tmp:
            path = Path(tmp) / "gbk小说.txt"
            path.write_bytes(raw)
            content = parse_txt(str(path))
            self.assertEqual(content.title, "gbk小说")
            self.assertEqual(len(content.chapters), 1)
            self.assertIn("青石巷", content.chapters[0].text)

    def test_utf16_bom(self):
        raw = "第一章 无题\n\n内容".encode("utf-16")
        decoded, encoding = decode_text(raw)
        self.assertEqual(encoding, "UTF-16 LE")
        self.assertIn("内容", decoded)

    def test_chapter_heading_false_positive(self):
        text = "第一章 开端\n\n第一天早上，他醒得很早。第一回合的比试还没有开始。这一段不应该成为标题。\n\n第二章 继续\n\n后来，他出发了。"
        with temp_dir() as tmp:
            path = Path(tmp) / "小说.txt"
            path.write_text(text, encoding="utf-8")
            content = parse_txt(str(path))
            self.assertEqual(len(content.chapters), 2)
            self.assertIn("第一天早上", content.chapters[0].text)

    def test_long_text_without_headings_splits(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "无章节.txt"
            body = ("山与海之间有一条很长很长的路。" * 2500)
            path.write_text(body, encoding="utf-8")
            content = parse_txt(str(path))
            self.assertGreaterEqual(len(content.chapters), 2)
            self.assertTrue(all(chapter.text for chapter in content.chapters))

    def test_empty_file(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "空.txt"
            path.write_text("   \n\n", encoding="utf-8")
            with self.assertRaises(BookParseError):
                parse_txt(str(path))

    def test_unsupported_format(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "book.mobi"
            path.write_bytes(b"fake")
            with self.assertRaises(BookParseError):
                parse_book(str(path))

    def test_epub(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "测试书.epub"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr(
                    "META-INF/container.xml",
                    """<?xml version="1.0"?>
                    <container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
                      <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
                    </container>""",
                )
                archive.writestr(
                    "OEBPS/content.opf",
                    """<?xml version="1.0" encoding="utf-8"?>
                    <package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
                      <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                        <dc:title>山外之海</dc:title>
                        <dc:creator>测试作者</dc:creator>
                        <dc:description>一个关于潮声的故事。</dc:description>
                      </metadata>
                      <manifest>
                        <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
                        <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
                        <item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
                        <item id="cover" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>
                      </manifest>
                      <spine><itemref idref="ch1"/><itemref idref="ch2"/></spine>
                    </package>""",
                )
                archive.writestr(
                    "OEBPS/nav.xhtml",
                    """<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
                    <body><nav epub:type="toc"><ol>
                    <li><a href="ch1.xhtml">第一章 海</a></li>
                    <li><a href="ch2.xhtml">第二章 山</a></li>
                    </ol></nav></body></html>""",
                )
                archive.writestr(
                    "OEBPS/ch1.xhtml",
                    """<html><head><title>第一章 海</title></head><body>
                    <h1>第一章 海</h1><p>潮水从很远的地方赶来。</p><p>他站在岸边。</p>
                    </body></html>""",
                )
                archive.writestr(
                    "OEBPS/ch2.xhtml",
                    """<html><body><h1>第二章 山</h1><p>山上有一盏灯。</p>
                    <p>灯亮着，船就不会迷路。</p></body></html>""",
                )
                archive.writestr("OEBPS/cover.jpg", b"\xff\xd8\xff\xd9")
            content = parse_epub(str(path))
            self.assertEqual(content.title, "山外之海")
            self.assertEqual(content.author, "测试作者")
            self.assertEqual(content.fmt, "epub")
            self.assertEqual([c.title for c in content.chapters], ["第一章 海", "第二章 山"])
            self.assertIn("潮水从很远的地方赶来", content.chapters[0].text)
            self.assertNotIn("<p>", content.chapters[0].text)
            self.assertIsNotNone(content.cover_bytes)
            self.assertIn("潮声", content.description)


class PdfParserTests(unittest.TestCase):
    def make_pdf(self, path: Path, with_toc: bool = True, scanned: bool = False) -> None:
        doc = pymupdf.open()
        if scanned:
            for _ in range(2):
                page = doc.new_page(width=595, height=842)
                page.draw_rect(pymupdf.Rect(80, 80, 500, 700), color=(0.5, 0.5, 0.5), fill=(0.9, 0.9, 0.9))
            doc.save(path)
            doc.close()
            return
        chapter_defs = [
            ("第一章 起风", ["潮声从很远的地方传来。", "林照抬头，看见一盏灯。"]),
            ("第二章 灯火", ["灯塔里有一封没有地址的信。", "天亮以前，潮水回来了。"]),
        ]
        page_number = 0
        for chapter_index, (title, paragraphs) in enumerate(chapter_defs):
            for part in range(2):
                page_number += 1
                page = doc.new_page(width=595, height=842)
                page.insert_text((60, 25), "测试书名", fontname="china-s", fontsize=9)
                if part == 0:
                    page.insert_text((60, 75), title, fontname="china-s", fontsize=24)
                page.insert_text(
                    (60, 130),
                    paragraphs[0] if part == 0 else "第二页继续阅读，风从海面吹来。",
                    fontname="china-s",
                    fontsize=12,
                )
                page.insert_text(
                    (60, 165),
                    paragraphs[1] if part == 0 else "他在灯下坐了很久。",
                    fontname="china-s",
                    fontsize=12,
                )
                page.insert_text((60, 806), str(page_number), fontname="helv", fontsize=9)
        doc.set_metadata({"title": "PDF 测试书", "author": "测试作者", "subject": "测试简介"})
        if with_toc:
            doc.set_toc([[1, "第一章 起风", 1], [1, "第二章 灯火", 3]])
        doc.save(path)
        doc.close()

    def test_pdf_with_toc_and_cover(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "测试书.pdf"
            self.make_pdf(path, with_toc=True)
            content = parse_pdf(str(path))
            self.assertEqual(content.title, "PDF 测试书")
            self.assertEqual(content.author, "测试作者")
            self.assertEqual(content.fmt, "pdf")
            self.assertEqual(len(content.chapters), 2)
            self.assertEqual([chapter.title for chapter in content.chapters], ["第一章 起风", "第二章 灯火"])
            self.assertIn("潮声", content.chapters[0].text)
            self.assertIn("潮水回来了", content.chapters[1].text)
            self.assertNotIn("测试书名", content.chapters[0].text)
            self.assertFalse(content.chapters[0].text.startswith("第一章 起风"))
            self.assertTrue(content.cover_bytes and content.cover_bytes.startswith(b"\x89PNG"))
            self.assertIn("PDF · 4 页", content.description)

    def test_pdf_without_toc_detects_headings(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "无目录.pdf"
            self.make_pdf(path, with_toc=False)
            content = parse_pdf(str(path))
            self.assertGreaterEqual(len(content.chapters), 2)
            self.assertIn("起风", content.chapters[0].title)
            self.assertIn("灯火", content.chapters[1].title)
            self.assertIn("潮声", content.chapters[0].text)
            self.assertNotIn("测试书名", "".join(chapter.text for chapter in content.chapters))

    def test_scanned_pdf_is_rejected(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "扫描件.pdf"
            self.make_pdf(path, scanned=True)
            with self.assertRaises(ScannedPdfError) as caught:
                parse_pdf(str(path))
            self.assertGreater(caught.exception.page_count, 0)

    def test_encrypted_pdf_is_rejected(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "加密.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((60, 80), "secret", fontname="helv", fontsize=12)
            doc.save(
                path,
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                owner_pw="owner",
                user_pw="user",
            )
            doc.close()
            with self.assertRaises(BookParseError):
                parse_pdf(str(path))


class NotesTests(unittest.TestCase):
    def test_extract_footnotes_and_remove_section(self):
        text = (
            "正文开始（1），这里还有[2]和〔3〕。\n\n"
            "注释\n"
            "（1）第一条注释。\n"
            "[2] 第二条注释。\n"
            "〔3〕第三条注释。"
        )
        extraction = extract_notes(text)
        self.assertEqual(len(extraction.notes), 3)
        self.assertEqual([note.key for note in extraction.notes], ["1", "2", "3"])
        self.assertNotIn("注释", extraction.body)
        self.assertIn("正文开始", extraction.body)
        self.assertEqual(extraction.by_key["2"].text, "第二条注释。")

    def test_marker_matches_variants(self):
        matches = note_marker_matches("甲(1)，乙[2]，丙〔3〕，丁①。")
        self.assertEqual([key for _, _, key in matches], ["1", "2", "3", "1"])

    def test_no_notes_keeps_text(self):
        text = "只有正文，没有注释。"
        extraction = extract_notes(text)
        self.assertEqual(extraction.body, text)
        self.assertEqual(extraction.notes, [])

    def test_missing_note_marker_is_flagged(self):
        text = "正文里有(4)和(5)。\n\n注释\n（4）已有注释。\n（6）另一条。"
        extraction = extract_notes(text)
        self.assertTrue(extraction.by_key["5"].missing)
        self.assertFalse(extraction.by_key["4"].missing)
        self.assertIn("未识别", extraction.by_key["5"].text)

    def test_note_definition_lines_stay_separate(self):
        lines = [
            OcrLine("正文第一段。", 100, 100, 700, 140),
            OcrLine("注释", 100, 210, 300, 240),
            OcrLine("（1）第一条注释。", 100, 270, 700, 300),
            OcrLine("（2）第二条注释。", 100, 330, 700, 360),
        ]
        paragraphs = _paragraphs_for_page(lines, 0)
        note_paragraphs = [paragraph.text for paragraph in paragraphs if "第一条" in paragraph.text or "第二条" in paragraph.text]
        self.assertEqual(len(note_paragraphs), 2)
        self.assertIn("第一条", note_paragraphs[0])
        self.assertIn("第二条", note_paragraphs[1])


class OcrTests(unittest.TestCase):
    def test_horizontal_rule_detection(self):
        import io
        from PIL import Image, ImageDraw

        image = Image.new("L", (800, 1000), 255)
        draw = ImageDraw.Draw(image)
        draw.line((100, 700, 500, 700), fill=0, width=2)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        rule = _find_horizontal_rule(buffer.getvalue())
        self.assertIsNotNone(rule)
        self.assertTrue(690 <= rule <= 710)

    def test_auxiliary_block_is_flagged(self):
        lines = [
            OcrLine("正文第一段。", 100, 100, 700, 140),
            OcrLine("正文第二段。", 100, 160, 700, 200),
            OcrLine("助读文字第一行。", 100, 500, 700, 530),
            OcrLine("助读文字第二行。", 100, 550, 700, 580),
        ]
        paragraphs = _paragraphs_for_page(lines, 0, rule_y=400)
        normal = [p for p in paragraphs if not p.auxiliary]
        auxiliary = [p for p in paragraphs if p.auxiliary]
        self.assertTrue(normal)
        self.assertTrue(auxiliary)
        self.assertEqual(auxiliary[0].text, "助读文字第一行。助读文字第二行。")

    def test_auxiliary_prefix_survives_epub(self):
        with temp_dir() as tmp:
            content = BookContent(
                title="助读测试",
                author="测试",
                fmt="ocr",
                chapters=[Chapter("一", AUX_PREFIX + "这是助读文字。")],
                word_count=10,
            )
            path = Path(tmp) / "aux.epub"
            write_epub(content, path)
            parsed = parse_epub(str(path))
            self.assertTrue(parsed.chapters[0].text.startswith(AUX_PREFIX))

    def test_paragraph_grouping_uses_indentation_and_headings(self):
        lines = [
            OcrLine("这是第一段的第一行。", 100, 100, 700, 130),
            OcrLine("这是第一段的第二行。", 100, 150, 700, 180),
            OcrLine("这是第二段。", 145, 210, 700, 240),
            OcrLine("狂人日记", 320, 280, 480, 330),
        ]
        paragraphs = _paragraphs_for_page(lines, 0)
        self.assertGreaterEqual(len(paragraphs), 3)
        self.assertEqual(paragraphs[-1].text, "狂人日记")
        self.assertGreater(paragraphs[-1].height, paragraphs[0].height * 1.5)

    def test_chapters_from_ocr_paragraphs(self):
        paragraphs = [
            OcrParagraph("自序", 58, 0, 300, 500),
            OcrParagraph("我要给阿Q做正传。", 38, 0, 100, 700),
            OcrParagraph("狂人日记", 58, 1, 300, 500),
            OcrParagraph("今天晚上，很好的月光。", 38, 1, 100, 700),
        ]
        chapters = _paragraphs_to_chapters(paragraphs)
        self.assertEqual([chapter.title for chapter in chapters], ["自序", "狂人日记"])
        self.assertIn("阿Q", chapters[0].text)
        self.assertIn("月光", chapters[1].text)

    def test_body_short_lines_are_not_headings(self):
        self.assertFalse(_is_heading(OcrParagraph("七", 44, 0, 100, 180, 1), 38, 100))
        self.assertFalse(
            _is_heading(OcrParagraph("他不以为然了。", 38, 0, 100, 600, 2), 38, 100)
        )
        self.assertTrue(_is_heading(OcrParagraph("狂人日记", 58, 0, 300, 500, 1), 38, 100))

    def test_txt_major_headings_create_levels(self):
        with temp_dir() as tmp:
            path = Path(tmp) / "hierarchy.txt"
            path.write_text(
                "第一卷 风起\n\n第一章 初见\n\n正文一。\n\n第二章 再会\n\n正文二。\n",
                encoding="utf-8",
            )
            book = parse_txt(str(path))
            self.assertEqual([chapter.title for chapter in book.chapters], ["第一卷 风起", "第一章 初见", "第二章 再会"])
            self.assertEqual([chapter.level for chapter in book.chapters], [1, 2, 2])

    def test_ocr_epub_roundtrip(self):
        with temp_dir() as tmp:
            content = BookContent(
                title="OCR 测试书",
                author="测试作者",
                fmt="ocr",
                chapters=[
                    Chapter("自序", "第一段。\n\n第二段。"),
                    Chapter("狂人日记", "今天晚上，很好的月光。"),
                ],
                word_count=20,
            )
            path = Path(tmp) / "ocr-test.epub"
            write_epub(content, path)
            parsed = parse_epub(str(path))
            self.assertEqual(parsed.title, "OCR 测试书")
            self.assertEqual(parsed.author, "测试作者")
            self.assertEqual([chapter.title for chapter in parsed.chapters], ["自序", "狂人日记"])
            self.assertIn("月光", parsed.chapters[1].text)


class StorageTests(unittest.TestCase):
    def make_content(self):
        return BookContent(
            title="测试小说",
            author="某作者",
            fmt="txt",
            chapters=[Chapter("第一章", "正文一。"), Chapter("第二章", "正文二。")],
            cover_bytes=None,
            word_count=8,
        )

    def test_add_progress_and_reload(self):
        with temp_dir() as tmp:
            root = Path(tmp) / "data"
            book_path = Path(tmp) / "测试小说.txt"
            book_path.write_text("第一章\n正文", encoding="utf-8")
            store = Store(root)
            book = store.add_book(self.make_content(), str(book_path))
            self.assertIsNotNone(store.find_by_path(str(book_path)))
            store.record_progress(book.id, 1, 0.5, 2, chapter_title="第二章")
            store.update_settings(theme="night")
            store.add_bookmark(book.id, 1, "第二章", 0.5, 0.75, snippet="正文二")
            self.assertEqual(len(store.bookmarks), 1)

            store2 = Store(root)
            loaded = store2.find_book(book.id)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.chapter_index, 1)
            self.assertEqual(loaded.chapter_title, "第二章")
            self.assertAlmostEqual(loaded.progress, 0.75)
            self.assertEqual(store2.settings.get("theme"), "night")
            self.assertEqual(len(store2.bookmarks), 1)
            self.assertEqual(store2.bookmarks[0].snippet, "正文二")

    def test_bookmark_dedupe_and_remove_book(self):
        with temp_dir() as tmp:
            root = Path(tmp) / "data"
            path = Path(tmp) / "book.txt"
            path.write_text("hello", encoding="utf-8")
            store = Store(root)
            book = store.add_book(self.make_content(), str(path))
            first = store.add_bookmark(book.id, 0, "第一章", 0.2, 0.1, snippet="a")
            second = store.add_bookmark(book.id, 0, "第一章", 0.21, 0.11, snippet="b")
            self.assertEqual(first.id, second.id)
            self.assertEqual(store.remove_bookmark(first.id), True)
            self.assertEqual(len(store.bookmarks), 0)
            store.add_bookmark(book.id, 0, "第一章", 0.5, 0.25)
            self.assertTrue(store.remove_book(book.id))
            self.assertIsNone(store.find_book(book.id))
            self.assertEqual(len(store.bookmarks), 0)

    def test_cover_saved(self):
        with temp_dir() as tmp:
            root = Path(tmp) / "data"
            path = Path(tmp) / "book.txt"
            path.write_text("hello", encoding="utf-8")
            content = self.make_content()
            content.cover_bytes = b"fake-image-bytes"
            store = Store(root)
            book = store.add_book(content, str(path))
            self.assertTrue(book.cover)
            saved = store.cover_path(book)
            self.assertTrue(saved.exists())
            self.assertEqual(saved.read_bytes(), b"fake-image-bytes")

    def test_original_path_and_relink(self):
        with temp_dir() as tmp:
            root = Path(tmp) / "data"
            original = Path(tmp) / "original.pdf"
            original.write_bytes(b"%PDF-1.4")
            copy = Path(tmp) / "copy.epub"
            copy.write_bytes(b"epub")
            store = Store(root)
            book = store.add_book(self.make_content(), str(copy), original_path=str(original))
            self.assertEqual(Path(book.source_path), original)
            self.assertTrue(book.source_available)
            store2 = Store(root)
            loaded = store2.find_book(book.id)
            self.assertEqual(Path(loaded.original_path), original)
            moved = Path(tmp) / "moved.pdf"
            moved.write_bytes(b"%PDF-1.4")
            store2.relink_source(book.id, str(moved))
            self.assertEqual(Path(store2.find_book(book.id).source_path), moved)

    def test_fallback_when_data_path_is_not_writable(self):
        with temp_dir() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_text("this path is a file, not a directory", encoding="utf-8")
            fallback = Path(tmp) / "fallback"
            store = Store(blocked, fallback_roots=[fallback])
            self.assertTrue(store.data_notice)
            self.assertEqual(store.root, fallback.resolve())
            self.assertFalse(store.read_only)
            store.update_settings(theme="night")
            self.assertTrue((fallback / "settings.json").is_file())
            reopened = Store(blocked, fallback_roots=[fallback])
            self.assertEqual(reopened.settings.get("theme"), "night")

    def test_migrate_existing_data_to_fallback(self):
        with temp_dir() as tmp:
            source = Path(tmp) / "source"
            target = Path(tmp) / "target"
            source.mkdir()
            target.mkdir()
            (source / "settings.json").write_text('{"theme": "mint"}', encoding="utf-8")
            (source / "library.json").write_text('{"version": 1, "books": []}', encoding="utf-8")
            covers = source / "covers"
            covers.mkdir()
            (covers / "a.img").write_bytes(b"cover")
            store = Store(target, fallback_roots=[])
            store._migrate_data(source, target)
            self.assertTrue((target / "settings.json").is_file())
            self.assertTrue((target / "library.json").is_file())
            self.assertEqual((target / "covers" / "a.img").read_bytes(), b"cover")

    def test_startup_fallback_migrates_readable_data(self):
        with temp_dir() as tmp:
            source = Path(tmp) / "source"
            target = Path(tmp) / "target"
            source.mkdir()
            (source / "settings.json").write_text('{"theme": "mint"}', encoding="utf-8")
            (source / "library.json").write_text(
                '{"version": 1, "books": [{"id": "one", "path": "x", "title": "旧书"}]}',
                encoding="utf-8",
            )
            source_resolved = source.resolve()

            def probe(path: Path):
                if Path(path).resolve() == source_resolved:
                    return False, "permission denied"
                return True, ""

            with patch("app.storage._probe_data_dir", side_effect=probe):
                store = Store(source, fallback_roots=[target])
            self.assertEqual(store.root, target.resolve())
            self.assertTrue(store.data_notice)
            self.assertEqual(store.settings.get("theme"), "mint")
            self.assertEqual(len(store.books), 1)
            self.assertEqual(store.books[0].title, "旧书")
            self.assertTrue((target / "settings.json").is_file())
            store.update_settings(font_size=22)
            self.assertTrue((target / "settings.json").is_file())
            self.assertIn('"font_size": 22', (target / "settings.json").read_text(encoding="utf-8"))

    def test_write_failure_never_raises(self):
        with temp_dir() as tmp:
            root = Path(tmp) / "data"
            store = Store(root, fallback_roots=[])
            blocked_parent = Path(tmp) / "not-a-directory"
            blocked_parent.write_text("x", encoding="utf-8")
            errors = []
            store.on_write_error = errors.append
            result = store._write_json(blocked_parent / "settings.json", {"theme": "sepia"})
            self.assertFalse(result)
            self.assertTrue(errors)
            self.assertTrue(store.last_write_error)


if __name__ == "__main__":
    unittest.main(verbosity=2)
