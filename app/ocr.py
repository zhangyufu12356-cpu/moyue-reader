"""本地离线 OCR：把扫描版 PDF 识别成可阅读的 EPUB。

只依赖 RapidOCR / ONNX Runtime，不上传任何图片或文字。
"""

from __future__ import annotations

import io
import os
import re
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Callable, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

from .models import BookContent, Chapter, count_words
from .notes import looks_like_note_definition

OCR_DPI = 220
AUX_PREFIX = "\u200b\u200b"
ProgressCallback = Callable[[int, int, str], bool]


class OcrError(Exception):
    """OCR 失败。"""


class OcrUnavailableError(OcrError):
    """OCR 组件没有随当前版本安装。"""


class OcrCancelled(OcrError):
    """用户取消了识别。"""


@dataclass
class OcrLine:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float = 1.0

    @property
    def height(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def width(self) -> float:
        return max(1.0, self.x1 - self.x0)


@dataclass
class OcrParagraph:
    text: str
    height: float
    page: int
    x0: float
    x1: float
    line_count: int = 1
    auxiliary: bool = False


@dataclass
class OcrBook:
    content: BookContent
    page_count: int


_TERMINAL_PUNCT = tuple("。！？!?…；;：:，,")
_PAGE_NUMBER_RE = re.compile(r"^\s*(?:[-—–·]\s*)?[0-9]{1,4}\s*(?:[-—–·])?\s*$")
_ROMAN_PAGE_RE = re.compile(r"^\s*[ivxlcdm]{1,8}\s*$", re.I)


def ocr_available() -> bool:
    """OCR 依赖是否可用。导入检查很轻，不会加载模型。"""
    try:
        import importlib.util

        return (
            importlib.util.find_spec("rapidocr") is not None
            and importlib.util.find_spec("onnxruntime") is not None
        )
    except Exception:
        return False


def _normalize_line(text: str) -> str:
    text = (text or "").replace("\ufeff", "").replace("\x00", "")
    text = re.sub(r"\s+", " ", text).strip()
    # OCR 常在汉字之间插空格；去掉这些空格，但保留英文单词间距。
    text = re.sub(r"(?<=[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])\s+(?=[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])", "", text)
    text = re.sub(r"\s+(?=[，。！？；：、）》”’…])", "", text)
    text = re.sub(r"(?<=[（《“])\s+", "", text)
    return text.strip()


def _is_page_number(text: str) -> bool:
    return bool(_PAGE_NUMBER_RE.match(text) or _ROMAN_PAGE_RE.match(text))


def _box_values(box) -> Tuple[float, float, float, float]:
    xs = [float(point[0]) for point in box]
    ys = [float(point[1]) for point in box]
    return min(xs), min(ys), max(xs), max(ys)


def _lines_from_result(result, page_index: int) -> List[OcrLine]:
    if result is None:
        return []
    texts = list(result.txts) if getattr(result, "txts", None) is not None else []
    scores = list(result.scores) if getattr(result, "scores", None) is not None else []
    boxes = result.boxes if getattr(result, "boxes", None) is not None else []
    lines: List[OcrLine] = []
    for index, raw_text in enumerate(texts):
        if index >= len(boxes):
            continue
        text = _normalize_line(str(raw_text))
        if not text:
            continue
        x0, y0, x1, y1 = _box_values(boxes[index])
        try:
            score = float(scores[index]) if index < len(scores) else 1.0
        except (TypeError, ValueError):
            score = 1.0
        lines.append(OcrLine(text=text, x0=x0, y0=y0, x1=x1, y1=y1, score=score))
    lines.sort(key=lambda line: (round(line.y0 / 4), line.x0))
    return lines


def _join_line_text(lines: Sequence[OcrLine]) -> str:
    output = ""
    for line in lines:
        piece = line.text.strip()
        if not piece:
            continue
        if not output:
            output = piece
            continue
        previous = output[-1]
        following = piece[0]
        if previous == "-" and following.islower():
            output = output[:-1] + piece
        elif (
            re.match(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", previous)
            or re.match(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", following)
            or previous in "，。！？；：、）》”’…"
            or following in "，。！？；：、）》”’…"
        ):
            output += piece
        else:
            output += " " + piece
    return re.sub(r"[ \t]+", " ", output).strip()


def _split_line_blocks(
    lines: List[OcrLine], body_height: float, rule_y: Optional[float] = None
) -> List[List[OcrLine]]:
    """按大的垂直间距/页脚横线切分正文块，避免把助读文字当成正文段落。"""
    blocks: List[List[OcrLine]] = []
    current: List[OcrLine] = []
    for line in lines:
        separated = bool(
            current
            and (
                line.y0 - current[-1].y1 > max(body_height * 1.15, 20.0)
                or (rule_y is not None and current[-1].y0 < rule_y <= line.y0)
            )
        )
        if separated:
            blocks.append(current)
            current = []
        current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _find_horizontal_rule(image: bytes) -> Optional[float]:
    """检测扫描页中的短横线；用于识别横线下方的助读/说明文字。"""
    try:
        import numpy as np
        from PIL import Image

        array = np.asarray(Image.open(io.BytesIO(image)).convert("L"))
        height, width = array.shape
        dark = array < 200
        counts = dark.sum(axis=1)
        candidates = np.flatnonzero(counts > max(20, int(width * 0.08)))
        best_length = 0
        best_y: Optional[float] = None
        for y in candidates:
            y = int(y)
            if y < height * 0.10 or y > height * 0.94:
                continue
            indexes = np.flatnonzero(dark[y])
            if indexes.size == 0:
                continue
            splits = np.flatnonzero(np.diff(indexes) > 1)
            starts = np.concatenate(([0], splits + 1))
            ends = np.concatenate((splits, [indexes.size - 1]))
            longest = int((indexes[ends] - indexes[starts] + 1).max())
            if longest > best_length:
                best_length = longest
                best_y = float(y)
        if best_y is not None and best_length >= max(80, int(width * 0.10)):
            return best_y
    except Exception:
        return None
    return None


def _paragraphs_for_page(
    lines: List[OcrLine], page_index: int, rule_y: Optional[float] = None
) -> List[OcrParagraph]:
    usable = [line for line in lines if line.text and not _is_page_number(line.text)]
    if not usable:
        return []
    heights = [line.height for line in usable if len(line.text) >= 3]
    body_height = median(heights) if heights else median(line.height for line in usable) or 40.0

    paragraphs: List[OcrParagraph] = []
    group: List[OcrLine] = []
    group_auxiliary = False

    def flush() -> None:
        if not group:
            return
        text = _join_line_text(group)
        if text:
            paragraphs.append(
                OcrParagraph(
                    text=text,
                    height=max(line.height for line in group),
                    page=page_index,
                    x0=min(line.x0 for line in group),
                    x1=max(line.x1 for line in group),
                    line_count=len(group),
                    auxiliary=group_auxiliary,
                )
            )
        group.clear()

    for block in _split_line_blocks(usable, body_height, rule_y):
        if group:
            flush()
        block_auxiliary = bool(rule_y is not None and block[0].y0 >= rule_y - 2)
        group_auxiliary = block_auxiliary
        left_values = [line.x0 for line in block if len(line.text) >= 3]
        block_left = min(left_values) if left_values else min(line.x0 for line in block)
        indent_limit = max(body_height * 1.15, 18.0)
        in_note = False
        for line in block:
            note_start = looks_like_note_definition(line.text)
            is_heading = (
                not note_start
                and len(line.text) <= 40
                and line.height >= body_height * 1.22
                and not line.text.endswith(_TERMINAL_PUNCT)
            )
            if group:
                indent = line.x0 - block_left
                if note_start:
                    flush()
                elif not in_note and (is_heading or indent > indent_limit):
                    flush()
            group.append(line)
            if is_heading:
                flush()
                in_note = False
            elif note_start:
                in_note = True
    flush()
    return paragraphs


def _is_heading(paragraph: OcrParagraph, body_height: float, body_left: float) -> bool:
    text = paragraph.text.strip()
    if not text or len(text) > 30:
        return False
    if text.endswith(_TERMINAL_PUNCT):
        return False
    if _is_page_number(text):
        return False
    # 标准章节标题（第 X 章、序章等）优先；PDF 扫描件的文章标题通常字号更大、居中。
    from .parsers import _looks_like_heading

    if _looks_like_heading(text):
        return True
    if paragraph.line_count > 2:
        return False
    if paragraph.height < body_height * 1.32:
        return False
    # 排除左对齐的正文短句 / 数字；标题通常从版心左侧再缩进。
    if paragraph.x0 < body_left + body_height * 1.4:
        return False
    return True


def _merge_page_boundary_paragraphs(paragraphs: List[OcrParagraph], body_height: float) -> List[OcrParagraph]:
    merged: List[OcrParagraph] = []
    for paragraph in paragraphs:
        if not merged:
            merged.append(paragraph)
            continue
        previous = merged[-1]
        if (
            paragraph.page == previous.page + 1
            and not previous.auxiliary
            and not paragraph.auxiliary
            and previous.text
            and not previous.text.endswith(_TERMINAL_PUNCT + ("”", "’", "）", "】", "》"))
            and paragraph.x0 < previous.x0 + max(body_height * 1.3, 24.0)
            and paragraph.height < body_height * 1.3
        ):
            previous.text = _join_line_text(
                [
                    OcrLine(previous.text, previous.x0, 0, previous.x1, previous.height),
                    OcrLine(paragraph.text, paragraph.x0, 0, paragraph.x1, paragraph.height),
                ]
            )
            previous.x1 = max(previous.x1, paragraph.x1)
        else:
            merged.append(paragraph)
    return merged


def _paragraphs_to_chapters(paragraphs: List[OcrParagraph]) -> List[Chapter]:
    if not paragraphs:
        return []
    body_height = median(paragraph.height for paragraph in paragraphs if len(paragraph.text) >= 5) or 40.0
    paragraphs = _merge_page_boundary_paragraphs(paragraphs, body_height)
    left_values = sorted(paragraph.x0 for paragraph in paragraphs if len(paragraph.text) >= 5)
    body_left = left_values[max(0, int(len(left_values) * 0.1) - 1)] if left_values else 0.0

    chapters: List[Chapter] = []
    current_title: Optional[str] = None
    buffer: List[str] = []

    def flush() -> None:
        nonlocal current_title, buffer
        text = "\n\n".join(part for part in buffer if part).strip()
        if text:
            chapters.append(Chapter(title=(current_title or "正文").strip() or "正文", text=text))
        current_title = None
        buffer = []

    for paragraph in paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        if _is_heading(paragraph, body_height, body_left):
            if current_title is None and not buffer:
                current_title = text
            else:
                flush()
                current_title = text
        else:
            if current_title is None:
                current_title = "前言"
            buffer.append((AUX_PREFIX if paragraph.auxiliary else "") + text)
    flush()

    # 连续标题页可能产生空章节；只有一个标题的扫描书回退到按长度分段。
    if len(chapters) <= 1:
        return []
    return chapters


def _render_page(page, dpi: int = OCR_DPI) -> bytes:
    import pymupdf

    scale = max(0.8, float(dpi) / 72.0)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return pixmap.tobytes("png")


def _cover_bytes(doc) -> Optional[bytes]:
    try:
        import pymupdf

        page = doc.load_page(0)
        width = float(page.rect.width or 595)
        scale = min(2.0, max(0.8, 900.0 / width))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return pixmap.tobytes("png")
    except Exception:
        return None


def _guess_metadata(path: str, metadata: dict) -> Tuple[str, str]:
    from .parsers import _metadata_from_filename, _pdf_meta

    title, author = _metadata_from_filename(path)
    stem = Path(path).stem
    bracket = re.match(r"^(.{1,60}?)[（(]([^（）()]{1,20})[)）]$", stem)
    if bracket and author == "佚名":
        title = bracket.group(1).strip()
        author = bracket.group(2).strip()
    title = _pdf_meta(metadata.get("title")) or title
    author = _pdf_meta(metadata.get("author")) or author
    return title or Path(path).stem, author or "佚名"


def _report(progress: Optional[ProgressCallback], current: int, total: int, message: str) -> None:
    if progress is not None and not progress(current, total, message):
        raise OcrCancelled("已取消 OCR。")


def ocr_pdf_book(path: str, progress: Optional[ProgressCallback] = None) -> OcrBook:
    """识别整本扫描 PDF。进度回调返回 False 表示取消。"""
    if not os.path.isfile(path):
        raise OcrError("文件不存在，可能已被移动或删除。")
    if not ocr_available():
        raise OcrUnavailableError("当前版本没有安装 OCR 组件。")
    try:
        import pymupdf
    except ImportError as exc:
        raise OcrError("PDF 支持组件未安装。") from exc
    try:
        from rapidocr import RapidOCR
    except Exception as exc:
        raise OcrUnavailableError("OCR 引擎加载失败。") from exc

    doc = pymupdf.open(path)
    page_count = int(doc.page_count)
    if page_count <= 0:
        doc.close()
        raise OcrError("这个 PDF 没有页面。")
    if getattr(doc, "needs_pass", False):
        doc.close()
        raise OcrError("这个 PDF 有密码保护，无法识别。")

    _report(progress, 0, page_count, "正在加载 OCR 引擎…")
    try:
        engine = RapidOCR()
    except Exception as exc:
        doc.close()
        raise OcrUnavailableError("OCR 引擎初始化失败，OCR 组件可能不完整。") from exc
    all_paragraphs: List[OcrParagraph] = []
    try:
        with tempfile.TemporaryDirectory(prefix="moyue-ocr-") as temp_dir:
            for index in range(page_count):
                _report(progress, index, page_count, f"正在识别第 {index + 1}/{page_count} 页…")
                page = doc.load_page(index)
                image = _render_page(page)
                rule_y = _find_horizontal_rule(image)
                image_path = Path(temp_dir) / f"page-{index:04d}.png"
                image_path.write_bytes(image)
                try:
                    result = engine(str(image_path))
                except Exception as exc:
                    raise OcrError(f"第 {index + 1} 页识别失败：{exc}") from exc
                lines = _lines_from_result(result, index)
                all_paragraphs.extend(_paragraphs_for_page(lines, index, rule_y))
                _report(progress, index + 1, page_count, f"已识别 {index + 1}/{page_count} 页")

        if not all_paragraphs:
            raise OcrError("没有识别到文字。请确认 PDF 页面清晰、方向正确。")
        chapters = _paragraphs_to_chapters(all_paragraphs)
        full_text = "\n\n".join(
            (AUX_PREFIX if paragraph.auxiliary else "") + paragraph.text
            for paragraph in all_paragraphs
        ).strip()
        if not chapters:
            from .parsers import _split_plain_text

            chapters = _split_plain_text(full_text)
        chapters = [chapter for chapter in chapters if chapter.text.strip()]
        if not chapters:
            raise OcrError("识别完成，但没有生成可阅读的章节。")

        metadata = doc.metadata or {}
        title, author = _guess_metadata(path, metadata)
        description = f"OCR · {page_count} 页"
        content = BookContent(
            title=title,
            author=author,
            fmt="ocr",
            chapters=chapters,
            encoding=f"OCR · {page_count} 页",
            cover_bytes=_cover_bytes(doc),
            description=description,
            source_path=os.path.abspath(path),
            word_count=count_words(full_text),
        )
        return OcrBook(content=content, page_count=page_count)
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _chapter_html(chapter: Chapter) -> str:
    title = xml_escape(chapter.title.strip() or "正文")
    paragraphs = [part.strip() for part in chapter.text.split("\n\n") if part.strip()]
    body = "\n".join(f"<p>{xml_escape(part)}</p>" for part in paragraphs)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">'
        f"<head><meta charset=\"utf-8\"/><title>{title}</title></head>"
        f"<body><h1>{title}</h1>\n{body}\n</body></html>"
    )


def write_epub(content: BookContent, destination: Path) -> Path:
    """把 OCR 结果写成 EPUB，保留章节和封面。"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    book_id = f"urn:uuid:{uuid.uuid4()}"
    modified = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    chapters = [chapter for chapter in content.chapters if chapter.text.strip()]
    if not chapters:
        raise OcrError("没有可写入的章节。")
    chapter_files = [f"chap{index + 1:03d}.xhtml" for index in range(len(chapters))]
    title = xml_escape(content.title.strip() or "未命名")
    author = xml_escape(content.author.strip() or "佚名")

    nav_items = "\n".join(
        f'<li><a href="{chapter_files[index]}">{xml_escape(chapter.title.strip() or f"第 {index + 1} 章")}</a></li>'
        for index, chapter in enumerate(chapters)
    )
    nav = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        'xml:lang="zh-CN" lang="zh-CN"><head><meta charset="utf-8"/><title>目录</title></head>'
        f'<body><nav epub:type="toc" id="toc"><h1>目录</h1><ol>{nav_items}</ol></nav></body></html>'
    )
    manifest = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
    ]
    for index, chapter_file in enumerate(chapter_files):
        manifest.append(
            f'<item id="chap{index + 1}" href="{chapter_file}" media-type="application/xhtml+xml"/>'
        )
    if content.cover_bytes:
        manifest.append('<item id="cover" href="cover.png" media-type="image/png" properties="cover-image"/>')
    spine = "\n".join(
        f'<itemref idref="chap{index + 1}"/>' for index in range(len(chapters))
    )
    cover_meta = '<meta name="cover" content="cover"/>' if content.cover_bytes else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="bookid">{book_id}</dc:identifier>'
        f'<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>'
        '<dc:language>zh-CN</dc:language>'
        f'<meta property="dcterms:modified">{modified}</meta>{cover_meta}'
        '</metadata><manifest>'
        + "".join(manifest)
        + '</manifest><spine toc="ncx">'
        + spine
        + '</spine></package>'
    )
    ncx = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{book_id}"/></head><docTitle><text>{title}</text></docTitle><navMap>'
        + "".join(
            f'<navPoint id="nav{index + 1}" playOrder="{index + 1}"><navLabel><text>'
            f'{xml_escape(chapter.title.strip() or f"第 {index + 1} 章")}</text></navLabel>'
            f'<content src="{chapter_files[index]}"/></navPoint>'
            for index, chapter in enumerate(chapters)
        )
        + '</navMap></ncx>'
    )
    container = (
        '<?xml version="1.0"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
        '</container>'
    )
    with zipfile.ZipFile(destination, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/toc.ncx", ncx, compress_type=zipfile.ZIP_DEFLATED)
        if content.cover_bytes:
            archive.writestr("OEBPS/cover.png", content.cover_bytes, compress_type=zipfile.ZIP_DEFLATED)
        for chapter_file, chapter in zip(chapter_files, chapters):
            archive.writestr(
                f"OEBPS/{chapter_file}",
                _chapter_html(chapter),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    return destination


def save_ocr_epub(content: BookContent, directory: Path) -> Path:
    """把 OCR 结果保存到应用数据目录，返回 EPUB 路径。"""
    safe_title = re.sub(r'[<>:"/\\|?*\s]+', "_", content.title or "ocr").strip("._")[:60] or "ocr"
    digest = uuid.uuid4().hex[:8]
    return write_epub(content, directory / f"{safe_title}-{digest}.epub")
