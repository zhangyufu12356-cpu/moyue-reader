"""TXT / EPUB / PDF 解析、编码检测、章节识别。"""

from __future__ import annotations

import os
import posixpath
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from .models import BookContent, Chapter, count_words

SUPPORTED_EXTENSIONS = {".txt", ".epub", ".pdf"}
SUPPORTED_HINT = "TXT、EPUB、PDF"

_CN_NUM = r"[零〇一二三四五六七八九十百千万两0-9]{1,12}"
_HEADING_SEP = r"[\s　:：·、.\-—]+"
_CHAPTER_PATTERNS = (
    re.compile(rf"^第\s*{_CN_NUM}\s*[章节卷回部集篇](?:{_HEADING_SEP}[^\n]{{0,40}})?$"),
    re.compile(r"^(?:序章|序言|序|楔子|引子|前言|后记|尾声|终章|结局|大结局|尾章)(?:{sep}[^\n]{{0,40}})?$".format(sep=_HEADING_SEP)),
    re.compile(rf"^(?:番外|外传|特别篇)(?:[零〇一二三四五六七八九十0-9]+)?(?:{_HEADING_SEP}[^\n]{{0,40}})?$"),
    re.compile(r"^(?:Chapter|CHAPTER|chapter)\s+[0-9IVXLCDM]+(?:[\s:：.\-—]+[^\n]{0,60})?$"),
    re.compile(rf"^卷\s*{_CN_NUM}(?:{_HEADING_SEP}[^\n]{{0,40}})?$"),
    re.compile(r"^(?:上部|中部|下部|上卷|中卷|下卷)(?:{sep}[^\n]{{0,40}})?$".format(sep=_HEADING_SEP)),
)
_BAD_HEADING_END = tuple("。！？!?…；;，,")

_TITLE_RE = re.compile(r"^\s*(?:书名|小说名|标题|作品名)\s*[：:]\s*(.+?)\s*$")
_AUTHOR_RE = re.compile(r"^\s*(?:作者|作\s*者|著者)\s*[：:]\s*(.+?)\s*$")
_INTRO_RE = re.compile(r"^\s*(?:内容简介|简介|文案|内容介绍)\s*[：:]\s*(.*)$")

_SECTION_SIZE = 18000


class BookParseError(Exception):
    pass


class ScannedPdfError(BookParseError):
    """PDF 是图片/扫描件，没有可用的文字层。"""

    def __init__(self, message: str, page_count: int = 0) -> None:
        super().__init__(message)
        self.page_count = int(page_count or 0)


def _looks_like_heading(line: str) -> bool:
    text = line.strip().strip("\ufeff")
    if not text or len(text) > 64:
        return False
    if text.endswith(_BAD_HEADING_END):
        return False
    if text.startswith("【") and text.endswith("】"):
        text = text[1:-1].strip()
    return any(pattern.match(text) for pattern in _CHAPTER_PATTERNS)


def _heading_level(line: str) -> int:
    """1=卷/部级大标题，2=章/节级标题，0=不是标题。"""
    text = line.strip().strip("\ufeff")
    if text.startswith("【") and text.endswith("】"):
        text = text[1:-1].strip()
    if not _looks_like_heading(text):
        return 0
    if re.match(rf"^(?:第\s*{_CN_NUM}\s*[卷部集篇]|卷\s*{_CN_NUM}|上部|中部|下部|上卷|中卷|下卷)", text):
        return 1
    return 2


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = text.replace("\ufeff", "")
    # 限制连续空行，避免某些 TXT 出现整页空白。
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip("\n")


_COMMON_HANZI = set(
    "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题程展五果料象员位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处理世车价"
    "這個們來時說會為國對發後裡還沒種樣開關點麼無與學經當動過現實體還將從兩義進給間問見讓覺聽寫讀愛書頁麼"
)
_CJK_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF))


def _hanzi_score(value: str) -> float:
    sample = value[:12000]
    if not sample:
        return 0.0
    cjk = 0
    common = 0
    bad = 0
    for char in sample:
        code = ord(char)
        if any(start <= code <= end for start, end in _CJK_RANGES):
            cjk += 1
            if char in _COMMON_HANZI:
                common += 1
        elif char == "\ufffd":
            bad += 1
    length = len(sample)
    return (cjk + common * 2.5 - bad * 8) / length


def decode_text(raw: bytes) -> Tuple[str, str]:
    """返回 (文本, 编码)。优先保留 BOM，再按中文小说常见编码尝试。"""
    if not raw:
        return "", "utf-8"

    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace"), "UTF-8 BOM"
    if raw.startswith(b"\xff\xfe\x00\x00"):
        return raw.decode("utf-32-le", errors="replace"), "UTF-32 LE"
    if raw.startswith(b"\x00\x00\xfe\xff"):
        return raw.decode("utf-32-be", errors="replace"), "UTF-32 BE"
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le", errors="replace"), "UTF-16 LE"
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be", errors="replace"), "UTF-16 BE"

    # 无 BOM 的 UTF-16：中文字节中通常伴随大量 0x00。
    if len(raw) > 8:
        sample = raw[:4096]
        even_nulls = sample[0::2].count(0) / max(1, len(sample[0::2]))
        odd_nulls = sample[1::2].count(0) / max(1, len(sample[1::2]))
        if even_nulls > 0.35 and odd_nulls < 0.05:
            try:
                return raw.decode("utf-16-le"), "UTF-16 LE"
            except UnicodeDecodeError:
                pass
        if odd_nulls > 0.35 and even_nulls < 0.05:
            try:
                return raw.decode("utf-16-be"), "UTF-16 BE"
            except UnicodeDecodeError:
                pass

    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass

    candidates: List[Tuple[str, str]] = []
    for encoding in ("gb18030", "big5", "big5hkscs"):
        try:
            decoded = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        candidates.append((encoding, decoded))

    if candidates:
        candidates.sort(key=lambda item: _hanzi_score(item[1]), reverse=True)
        encoding, decoded = candidates[0]
        return decoded, ("GB18030" if encoding == "gb18030" else "Big5")

    return raw.decode("utf-8", errors="replace"), "UTF-8（容错）"


def _metadata_from_filename(path: str) -> Tuple[str, str]:
    stem = Path(path).stem
    stem = re.sub(
        r"[\[【(（]\s*(?:完结|全本|精校|校对|未删减|TXT|EPUB|PDF|txt|epub|pdf|下载|全集)[^\]】)）]*[\]】)）]",
        "",
        stem,
    ).strip()
    title = stem
    author = "佚名"

    book_title = re.search(r"《(.+?)》", stem)
    if book_title:
        title = book_title.group(1).strip()
        rest = stem[book_title.end():].strip()
        rest = re.sub(r"^(?:作者|著者|by)\s*[:：]?\s*", "", rest, flags=re.I)
        rest = rest.strip(" -—_:：")
        if rest and len(rest) <= 30:
            author = rest
    else:
        by_match = re.search(r"(?<![A-Za-z])by\s*([^\s]{1,30})\s*$", stem, flags=re.I)
        if by_match:
            candidate_title = stem[:by_match.start()].strip(" -—_:：")
            if candidate_title:
                title = candidate_title
                author = by_match.group(1).strip()
        else:
            author_match = re.search(r"(?:作者|著者)\s*[：:]\s*([^\s]{1,30})", stem)
            if author_match:
                author = author_match.group(1).strip()
                title = stem[:author_match.start()].strip(" -—_:：")
            else:
                dash = re.match(r"^(.{2,60}?)\s*[-—_]\s*([^-—_]{1,24})$", stem)
                if dash:
                    title = dash.group(1).strip()
                    author = dash.group(2).strip()

    title = re.sub(r"\s+", " ", title).strip() or stem or "未命名"
    author = re.sub(r"\s+", " ", author).strip() or "佚名"
    if len(author) > 30:
        author = author[:30]
    return title, author


def _extract_metadata(text: str, path: str) -> Tuple[str, str, str]:
    title, author = _metadata_from_filename(path)
    description = ""
    head_lines = text[:8000].splitlines()
    for index, line in enumerate(head_lines[:80]):
        stripped = line.strip()
        if not stripped:
            continue
        match = _TITLE_RE.match(stripped)
        if match and not title:
            title = match.group(1).strip()
        match = _AUTHOR_RE.match(stripped)
        if match and author == "佚名":
            author = match.group(1).strip()
        match = _INTRO_RE.match(stripped)
        if match:
            parts = [match.group(1).strip()]
            for follow in head_lines[index + 1:index + 12]:
                following = follow.strip()
                if not following or _looks_like_heading(following):
                    break
                parts.append(following)
            description = " ".join(p for p in parts if p)[:500]
            break
    return title, author, description


def _split_plain_text(text: str) -> List[Chapter]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= _SECTION_SIZE:
        return [Chapter(title="正文", text=text, start=0)]

    chapters: List[Chapter] = []
    cursor = 0
    section = 1
    while cursor < len(text):
        hard_end = min(len(text), cursor + _SECTION_SIZE)
        if hard_end >= len(text):
            end = len(text)
        else:
            lower = max(cursor + int(_SECTION_SIZE * 0.65), hard_end - 2500)
            newline = text.rfind("\n", lower, hard_end)
            end = newline if newline > cursor else hard_end
        piece = text[cursor:end].strip()
        if piece:
            chapters.append(Chapter(title=f"第 {section} 节", text=piece, start=cursor))
            section += 1
        cursor = max(end, cursor + 1)
    return chapters


def parse_txt(path: str) -> BookContent:
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise BookParseError(f"无法读取文件：{exc}") from exc
    text, encoding = decode_text(raw)
    text = _clean_text(text)
    if not text.strip():
        raise BookParseError("这个文件是空的，或者编码无法识别。")

    title, author, description = _extract_metadata(text, path)

    lines = text.splitlines(keepends=True)
    headings: List[Tuple[int, int, str, int]] = []
    offset = 0
    for line in lines:
        stripped = line.strip()
        level = _heading_level(stripped)
        if level:
            start = offset + line.find(stripped) if stripped else offset
            headings.append((start, offset + len(line), stripped, level))
        offset += len(line)

    chapters: List[Chapter] = []
    if headings:
        has_volume = any(level == 1 for _, _, _, level in headings)
        preamble = text[: headings[0][0]].strip()
        if len(preamble) >= 120:
            chapters.append(Chapter(title="前言", text=preamble, start=0))
        for index, (heading_start, heading_end, heading_title, heading_level) in enumerate(headings):
            content_start = heading_end
            content_end = headings[index + 1][0] if index + 1 < len(headings) else len(text)
            body = text[content_start:content_end].strip()
            level = 2 if has_volume and heading_level == 2 else 1
            if body:
                chapters.append(
                    Chapter(title=heading_title, text=body, start=content_start, level=level)
                )
            elif heading_level == 1:
                # 只有卷名、没有卷首正文时也保留这一级目录，供层级目录显示。
                chapters.append(
                    Chapter(title=heading_title, text="", start=content_start, level=1)
                )
    if not any(chapter.text.strip() for chapter in chapters):
        chapters = _split_plain_text(text)
    if not chapters:
        raise BookParseError("没有解析到可阅读的正文。")

    word_count = count_words(text)
    return BookContent(
        title=title,
        author=author,
        fmt="txt",
        chapters=chapters,
        encoding=encoding,
        description=description,
        source_path=os.path.abspath(path),
        word_count=word_count,
    )


class _HTMLTextExtractor(HTMLParser):
    """把 XHTML 正文尽量干净地转成带段落换行的纯文本。"""

    _BLOCK_TAGS = {
        "address", "article", "aside", "blockquote", "body", "div", "dl", "dt", "dd",
        "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
        "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
        "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
    }
    _SKIP_TAGS = {"script", "style", "head", "svg", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.skip_depth = 0
        self.in_heading = 0
        self.heading_buffer: List[str] = []
        self.headings: List[str] = []
        self.title = ""
        self.in_title = False
        self.title_buffer: List[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = True
        if tag in self._SKIP_TAGS:
            self.skip_depth += 1
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_heading += 1
            self.heading_buffer = []
        if tag == "br":
            self.parts.append("\n")
        elif tag in self._BLOCK_TAGS:
            self.parts.append("\n\n")
        elif tag == "li":
            self.parts.append("· ")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self.parts.append(f"（{alt}）")

    def handle_startendtag(self, tag: str, attrs) -> None:
        if tag.lower() == "br":
            self.parts.append("\n")
        elif tag.lower() == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self.parts.append(f"（{alt}）")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
            self.title = "".join(self.title_buffer).strip()
        if tag in self._SKIP_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = max(0, self.in_heading - 1)
            heading = re.sub(r"\s+", " ", "".join(self.heading_buffer)).strip()
            if heading:
                self.headings.append(heading)
            self.heading_buffer = []
        if tag in self._BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_buffer.append(data)
        if self.skip_depth:
            return
        if self.in_heading:
            self.heading_buffer.append(data)
        self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts).replace("\xa0", " ").replace("\u3000", " ")
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        lines = []
        for line in raw.splitlines():
            line = re.sub(r"[ \t\f\v]+", " ", line).strip()
            if line:
                lines.append(line)
        return "\n".join(lines)


def _strip_tags(value: str) -> str:
    if not value:
        return ""
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"&nbsp;", " ", value, flags=re.I)
    value = re.sub(r"&amp;", "&", value, flags=re.I)
    value = re.sub(r"&lt;", "<", value, flags=re.I)
    value = re.sub(r"&gt;", ">", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip()


@dataclass
class _EpubManifestItem:
    item_id: str
    href: str
    path: str
    media_type: str
    properties: str


class _EpubBook:
    def __init__(self, path: str) -> None:
        self.path = path
        self.zip: Optional[zipfile.ZipFile] = None
        self.opf_path = ""
        self.manifest: dict[str, _EpubManifestItem] = {}
        self.spine: List[str] = []
        self.title = ""
        self.author = "佚名"
        self.description = ""
        self.cover_bytes: Optional[bytes] = None
        self.toc_title_by_path: dict[str, str] = {}
        self._names: dict[str, str] = {}

    def __enter__(self) -> "_EpubBook":
        try:
            self.zip = zipfile.ZipFile(self.path)
        except (OSError, zipfile.BadZipFile) as exc:
            raise BookParseError("EPUB 文件损坏或不是有效的压缩包。") from exc
        self._names = {name.lower().replace("\\", "/"): name for name in self.zip.namelist()}
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.zip is not None:
            self.zip.close()

    def read(self, archive_path: str) -> bytes:
        if self.zip is None:
            raise BookParseError("EPUB 未打开。")
        key = archive_path.lower().lstrip("/")
        actual = self._names.get(key)
        if actual is None:
            # 有些 EPUB 使用 URL 编码或多余的前缀，做一次宽松匹配。
            for name, original in self._names.items():
                if name.endswith(key):
                    actual = original
                    break
        if actual is None:
            return b""
        try:
            return self.zip.read(actual)
        except KeyError:
            return b""

    def load_opf(self) -> None:
        container = self.read("META-INF/container.xml")
        if not container:
            raise BookParseError("EPUB 缺少 META-INF/container.xml。")
        try:
            root = ET.fromstring(container)
        except ET.ParseError as exc:
            raise BookParseError("EPUB 容器信息解析失败。") from exc
        rootfile = None
        for node in root.iter():
            if node.tag.split("}")[-1] == "rootfile":
                rootfile = node
                break
        if rootfile is None:
            raise BookParseError("EPUB 中没有找到内容清单。")
        self.opf_path = unquote(rootfile.attrib.get("full-path", ""))
        if not self.opf_path:
            raise BookParseError("EPUB 内容清单路径为空。")
        raw_opf = self.read(self.opf_path)
        try:
            opf = ET.fromstring(raw_opf)
        except ET.ParseError as exc:
            raise BookParseError("EPUB 内容清单损坏。") from exc

        ns_opf = "{http://www.idpf.org/2007/opf}"
        manifest_node = next((n for n in opf.iter() if n.tag == ns_opf + "manifest"), None)
        if manifest_node is None:
            raise BookParseError("EPUB 内容清单缺少 manifest。")
        for item in list(manifest_node):
            if item.tag != ns_opf + "item":
                continue
            item_id = item.attrib.get("id", "")
            href = item.attrib.get("href", "")
            path = self.resolve(self.opf_path, href)
            entry = _EpubManifestItem(
                item_id=item_id,
                href=href,
                path=path,
                media_type=item.attrib.get("media-type", ""),
                properties=item.attrib.get("properties", ""),
            )
            self.manifest[item_id] = entry
            if not self.cover_bytes and "cover-image" in entry.properties.split():
                self.cover_bytes = self.read(path)

        spine_node = next((n for n in opf.iter() if n.tag == ns_opf + "spine"), None)
        if spine_node is not None:
            for itemref in list(spine_node):
                if itemref.tag == ns_opf + "itemref":
                    item_id = itemref.attrib.get("idref", "")
                    if item_id in self.manifest and itemref.attrib.get("linear", "yes") != "no":
                        self.spine.append(self.manifest[item_id].path)

        meta_cover = None
        for node in opf.iter():
            local = node.tag.split("}")[-1]
            if local == "meta" and node.attrib.get("name") == "cover":
                meta_cover = node.attrib.get("content")
        if not self.cover_bytes and meta_cover and meta_cover in self.manifest:
            self.cover_bytes = self.read(self.manifest[meta_cover].path)

        for node in opf.iter():
            local = node.tag.split("}")[-1]
            if local == "title" and not self.title:
                self.title = (node.text or "").strip()
            elif local == "creator" and self.author == "佚名":
                self.author = (node.text or "").strip() or "佚名"
            elif local == "description" and not self.description:
                self.description = _strip_tags(node.text or "")[:800]

        # EPUB3 导航
        nav_item = None
        for item in self.manifest.values():
            if "nav" in item.properties.split():
                nav_item = item
                break
        if nav_item:
            self._parse_nav_html(nav_item.path)

        # EPUB2 NCX 导航，作为补充
        ncx_item = None
        for item in self.manifest.values():
            if item.media_type == "application/x-dtbncx+xml":
                ncx_item = item
                break
        if ncx_item:
            self._parse_ncx(ncx_item.path)

    def resolve(self, base_file: str, href: str) -> str:
        href = unquote(href).split("#", 1)[0]
        if not href:
            return ""
        base_dir = posixpath.dirname(base_file.replace("\\", "/"))
        return posixpath.normpath(posixpath.join(base_dir, href)).lstrip("/")

    def _parse_nav_html(self, nav_path: str) -> None:
        raw = self.read(nav_path)
        if not raw:
            return
        html_text, _ = decode_text(raw)
        for match in re.finditer(
            r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
            html_text,
            flags=re.I | re.S,
        ):
            href = match.group(1)
            label = _strip_tags(match.group(2))
            if not label:
                continue
            target = self.resolve(nav_path, href)
            if target and target not in self.toc_title_by_path:
                self.toc_title_by_path[target] = label[:80]

    def _parse_ncx(self, ncx_path: str) -> None:
        raw = self.read(ncx_path)
        if not raw:
            return
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return
        for node in root.iter():
            if node.tag.split("}")[-1] != "navPoint":
                continue
            label = ""
            src = ""
            for child in node.iter():
                local = child.tag.split("}")[-1]
                if local == "text" and not label:
                    label = (child.text or "").strip()
                elif local == "content" and not src:
                    src = child.attrib.get("src", "")
            if label and src:
                target = self.resolve(ncx_path, src)
                if target and target not in self.toc_title_by_path:
                    self.toc_title_by_path[target] = label[:80]

    def chapters(self) -> List[Chapter]:
        chapters: List[Chapter] = []
        seen_paths = set()
        spine = list(self.spine)
        if not spine:
            spine = [
                item.path for item in self.manifest.values()
                if item.media_type in ("application/xhtml+xml", "text/html")
            ]
        for index, path in enumerate(spine, start=1):
            if not path or path in seen_paths:
                continue
            seen_paths.add(path)
            raw = self.read(path)
            if not raw:
                continue
            html_text, _ = decode_text(raw)
            parser = _HTMLTextExtractor()
            try:
                parser.feed(html_text)
                parser.close()
            except Exception:
                continue
            text = parser.text()
            if not text.strip():
                continue
            nav_title = self.toc_title_by_path.get(path, "")
            heading = parser.headings[0] if parser.headings else ""
            html_title = parser.title.strip()
            title = nav_title or heading
            if not title and html_title and html_title != self.title and len(html_title) <= 80:
                title = html_title
            title = re.sub(r"\s+", " ", title).strip()
            if not title:
                title = f"第 {index} 章"
            if title == self.title and len(spine) > 1:
                title = f"第 {index} 章"
            # 正文开头重复了章节标题时去掉，阅读页会单独显示标题。
            if title and text.startswith(title):
                text = text[len(title):].lstrip()
            if text.strip():
                chapters.append(Chapter(title=title, text=text, level=1))
        if not chapters:
            raise BookParseError("EPUB 中没有找到可阅读的文本。")
        return chapters


def parse_epub(path: str) -> BookContent:
    with _EpubBook(path) as book:
        book.load_opf()
        chapters = book.chapters()
        title = book.title.strip() or _metadata_from_filename(path)[0]
        author = book.author.strip() or "佚名"
        return BookContent(
            title=title,
            author=author,
            fmt="epub",
            chapters=chapters,
            encoding="EPUB",
            cover_bytes=book.cover_bytes,
            description=book.description,
            source_path=os.path.abspath(path),
            word_count=count_words("".join(chapter.text for chapter in chapters)),
        )


_PDF_PAGE_NUMBER_RE = re.compile(
    r"^\s*(?:(?:page|p\.?)\s*)?(?:[-—–·•.]?\s*)?(?:第\s*)?\d{1,4}(?:\s*页)?(?:\s*[-—–·•.]?)\s*$",
    re.I,
)
_PDF_TOC_IGNORED = {
    "封面", "目录", "版权", "扉页", "书名页", "正文目录", "tableofcontents",
    "contents", "cover", "copyright", "titlepage",
}
_PDF_CJK_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF))


@dataclass
class _PdfLine:
    page: int
    block: int
    text: str
    size: float
    bold: bool
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class _PdfParagraph:
    page: int
    text: str
    size: float
    bold: bool
    y0: float
    y1: float


def _pdf_normalize_text(value: str) -> str:
    value = (value or "").replace("\u00a0", " ").replace("\u3000", " ")
    value = re.sub(r"[ \t]+", " ", value)
    return value.strip()


def _pdf_is_cjk(char: str) -> bool:
    if not char:
        return False
    code = ord(char)
    return any(start <= code <= end for start, end in _PDF_CJK_RANGES)


def _pdf_extract_lines(page, page_index: int) -> List[_PdfLine]:
    try:
        data = page.get_text("dict", sort=True)
    except Exception:
        return []
    lines: List[_PdfLine] = []
    for block_index, block in enumerate(data.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = _pdf_normalize_text("".join(str(span.get("text", "")) for span in spans))
            if not text:
                continue
            sizes = [
                float(span.get("size", 0) or 0)
                for span in spans
                if str(span.get("text", "")).strip()
            ]
            size = max(sizes) if sizes else 0.0
            bold = any(
                (int(span.get("flags", 0) or 0) & 16)
                or "bold" in str(span.get("font", "")).lower()
                for span in spans
            )
            bbox = line.get("bbox") or (0, 0, 0, 0)
            try:
                x0, y0, x1, y1 = [float(value) for value in bbox[:4]]
            except (TypeError, ValueError):
                x0 = y0 = x1 = y1 = 0.0
            lines.append(_PdfLine(page_index, block_index, text, size, bold, x0, y0, x1, y1))
    return lines


def _pdf_body_size(lines: List[_PdfLine]) -> float:
    sizes: Counter = Counter()
    for line in lines:
        if len(line.text) < 3 or _PDF_PAGE_NUMBER_RE.match(line.text):
            continue
        size = round(line.size * 2) / 2
        if size > 0:
            sizes[size] += len(line.text)
    if not sizes:
        return 12.0
    return float(sizes.most_common(1)[0][0])


def _pdf_clean_pages(pages: List[List[_PdfLine]], heights: List[float]) -> List[List[_PdfLine]]:
    """去掉页眉、页脚以及页码；正文里的数字不会动。"""
    page_count = len(pages)
    threshold = max(3, int(page_count * 0.3) + 1)
    edge_counts: Counter = Counter()
    for page_lines, height in zip(pages, heights):
        height = height or 842.0
        for line in page_lines:
            at_edge = line.y0 <= height * 0.09 or line.y1 >= height * 0.91
            if not at_edge:
                continue
            text = re.sub(r"\s+", "", line.text)
            if len(text) <= 80 and not _PDF_PAGE_NUMBER_RE.match(line.text):
                edge_counts[text] += 1
    repeated = {text for text, count in edge_counts.items() if count >= threshold and text}
    cleaned: List[List[_PdfLine]] = []
    for page_lines, height in zip(pages, heights):
        height = height or 842.0
        kept: List[_PdfLine] = []
        for line in page_lines:
            at_edge = line.y0 <= height * 0.09 or line.y1 >= height * 0.91
            normalized = re.sub(r"\s+", "", line.text)
            if at_edge and (
                _PDF_PAGE_NUMBER_RE.match(line.text)
                or (normalized in repeated and len(line.text) <= 80)
            ):
                continue
            kept.append(line)
        cleaned.append(kept)
    return cleaned


def _pdf_join_lines(lines: List[_PdfLine]) -> str:
    text = ""
    for line in lines:
        piece = line.text.strip()
        if not piece:
            continue
        if not text:
            text = piece
            continue
        previous = text[-1]
        following = piece[0]
        if previous == "-" and following.islower():
            text = text[:-1] + piece
        elif _pdf_is_cjk(previous) or _pdf_is_cjk(following):
            text += piece
        elif previous in "，。！？；：、）》”’…" or following in "，。！？；：、）》”’…":
            text += piece
        else:
            text += " " + piece
    return re.sub(r"[ \t]+", " ", text).strip()


def _pdf_make_paragraphs(lines: List[_PdfLine], body_size: float) -> List[_PdfParagraph]:
    paragraphs: List[_PdfParagraph] = []
    group: List[_PdfLine] = []
    current_block: Optional[int] = None

    def flush() -> None:
        if not group:
            return
        text = _pdf_join_lines(group)
        if text:
            paragraphs.append(
                _PdfParagraph(
                    page=group[0].page,
                    text=text,
                    size=max((line.size for line in group), default=body_size),
                    bold=any(line.bold for line in group),
                    y0=group[0].y0,
                    y1=group[-1].y1,
                )
            )
        group.clear()

    for line in lines:
        if current_block is None or line.block != current_block:
            flush()
            current_block = line.block
        if group:
            previous = group[-1]
            gap = line.y0 - previous.y1
            size_jump = abs(line.size - previous.size) > max(1.5, body_size * 0.2)
            if gap > max(8.0, body_size * 0.9) or size_jump:
                flush()
        group.append(line)
    flush()
    return paragraphs


def _pdf_is_heading(paragraph: _PdfParagraph, body_size: float) -> bool:
    text = paragraph.text.strip()
    if not text or len(text) > 90:
        return False
    if text.endswith(tuple("。！？!?…；;，,")):
        return False
    if _PDF_PAGE_NUMBER_RE.match(text):
        return False
    if re.search(r"\.{3,}|…{3,}", text) and re.search(r"\d+\s*$", text):
        return False
    if _looks_like_heading(text):
        return True
    if paragraph.size >= body_size * 1.28 and (paragraph.bold or paragraph.size >= body_size * 1.5):
        return True
    if paragraph.size >= body_size * 1.7:
        return True
    return False


def _pdf_toc_title(value: str) -> str:
    value = _pdf_normalize_text(value)
    value = re.sub(r"[.．·…]{2,}\s*(?:[0-9ivxlcdm]+)?\s*$", "", value, flags=re.I)
    value = re.sub(r"\s+[0-9]{1,4}\s*$", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:120]


def _pdf_ignored_toc_title(title: str) -> bool:
    normalized = re.sub(r"[\s:：·.\-—_]+", "", title).lower()
    return normalized in _PDF_TOC_IGNORED


def _pdf_strip_duplicate_title(body: str, title: str) -> str:
    if not body or not title:
        return body
    first, separator, rest = body.partition("\n\n")
    if not separator or not rest.strip():
        return body
    normalize = lambda value: re.sub(r"\s+", "", value)
    first_normalized = normalize(first)
    title_normalized = normalize(title)
    if first_normalized == title_normalized:
        return rest.lstrip()
    if first_normalized.startswith(title_normalized) and len(first_normalized) <= len(title_normalized) + 6:
        return rest.lstrip()
    # PDF 的目录标题和页内标题经常不完全一致（如“第一章”与“第1章”），
    # 只要正文第一段仍是明显的章节标题，就把它交给阅读页标题栏展示。
    if len(first) <= 80 and _looks_like_heading(first):
        return rest.lstrip()
    return body


def _pdf_toc_chapters(doc, page_texts: List[str]) -> List[Chapter]:
    try:
        raw_toc = doc.get_toc(simple=True)
    except Exception:
        return []
    entries: List[Tuple[int, str, int]] = []
    for item in raw_toc:
        if not item or len(item) < 3:
            continue
        level, title, page = item[0], _pdf_toc_title(str(item[1] or "")), item[2]
        if not title or _pdf_ignored_toc_title(title):
            continue
        try:
            page_number = int(page)
            level = int(level)
        except (TypeError, ValueError):
            continue
        if page_number < 1 or page_number > len(page_texts):
            continue
        if entries and page_number == entries[-1][2]:
            previous_level, previous_title, previous_page = entries[-1]
            if title not in previous_title:
                merged = f"{previous_title} · {title}"[:120]
                entries[-1] = (min(level, previous_level), merged, previous_page)
            continue
        if entries and page_number < entries[-1][2]:
            continue
        entries.append((level, title, page_number))

    chapters: List[Chapter] = []
    for index, (level, title, start) in enumerate(entries):
        end = entries[index + 1][2] if index + 1 < len(entries) else len(page_texts) + 1
        body = "\n\n".join(page_texts[start - 1:end - 1]).strip()
        body = _pdf_strip_duplicate_title(body, title)
        if body:
            chapters.append(Chapter(title=title, text=body, level=max(1, min(level, 6))))
    return chapters


def _pdf_auto_chapters(paragraphs: List[_PdfParagraph], body_size: float) -> List[Chapter]:
    chapters: List[Chapter] = []
    title: Optional[str] = None
    buffer: List[str] = []

    def flush() -> None:
        nonlocal title, buffer
        if title is not None:
            body = "\n\n".join(buffer).strip()
            if body:
                chapters.append(Chapter(title=title, text=body, level=1))
        title = None
        buffer = []

    for paragraph in paragraphs:
        if _pdf_is_heading(paragraph, body_size):
            flush()
            title = paragraph.text.strip()
        elif title is not None:
            buffer.append(paragraph.text)
    flush()
    return chapters


def _pdf_cover(doc) -> Optional[bytes]:
    try:
        import pymupdf

        page = doc.load_page(0)
        width = float(page.rect.width or 595)
        zoom = min(2.0, max(0.8, 900.0 / width))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pixmap.tobytes("png")
    except Exception:
        return None


def _pdf_meta(value: object) -> str:
    text = _pdf_normalize_text(str(value or ""))
    text = re.sub(r"^(?:microsoft word|microsoft powerpoint)\s*[-–—]\s*", "", text, flags=re.I)
    if text.lower() in {"untitled", "unknown", "无标题", "未命名"}:
        return ""
    return text[:160]


def parse_pdf(path: str) -> BookContent:
    try:
        import pymupdf
    except ImportError as exc:
        raise BookParseError("PDF 支持组件未安装，请重新安装完整版本。") from exc

    doc = None
    try:
        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            raise BookParseError("无法打开这个 PDF，文件可能损坏或格式不受支持。") from exc
        if getattr(doc, "needs_pass", False):
            raise BookParseError("这个 PDF 有密码保护，暂时无法打开。")
        page_count = int(doc.page_count)
        if page_count <= 0:
            raise BookParseError("这个 PDF 没有页面。")

        pages_lines: List[List[_PdfLine]] = []
        page_heights: List[float] = []
        for index in range(page_count):
            try:
                page = doc.load_page(index)
                page_heights.append(float(page.rect.height or 842.0))
                pages_lines.append(_pdf_extract_lines(page, index))
            except Exception:
                page_heights.append(842.0)
                pages_lines.append([])
        all_lines = [line for lines in pages_lines for line in lines]
        if not all_lines:
            raise ScannedPdfError(
                "这个 PDF 没有可提取的文字，可能是扫描版/图片版。"
                "可以使用墨阅的 OCR 识别，或先用 OCR 工具转成文字版。",
                page_count=page_count,
            )

        body_size = _pdf_body_size(all_lines)
        cleaned_pages = _pdf_clean_pages(pages_lines, page_heights)
        page_paragraphs = [_pdf_make_paragraphs(lines, body_size) for lines in cleaned_pages]
        page_texts = ["\n\n".join(paragraph.text for paragraph in paragraphs).strip()
                      for paragraphs in page_paragraphs]
        total_text = "\n\n".join(text for text in page_texts if text).strip()
        compact_length = len(re.sub(r"\s+", "", total_text))
        if len(total_text) < 20 or (page_count >= 5 and compact_length < page_count * 2):
            raise ScannedPdfError(
                "这个 PDF 几乎没有可提取的文字，可能是扫描版/图片版。"
                "可以使用墨阅的 OCR 识别，或先用 OCR 工具转成文字版。",
                page_count=page_count,
            )
        if total_text.count("\ufffd") > max(10, len(total_text) * 0.08):
            raise BookParseError("PDF 的文字编码异常，无法可靠提取正文。")

        toc_chapters = _pdf_toc_chapters(doc, page_texts)
        flat_paragraphs = [paragraph for paragraphs in page_paragraphs for paragraph in paragraphs]
        auto_chapters = _pdf_auto_chapters(flat_paragraphs, body_size)
        if len(toc_chapters) >= 2:
            chapters = toc_chapters
        elif auto_chapters:
            chapters = auto_chapters
        elif toc_chapters:
            chapters = toc_chapters
        else:
            chapters = _split_plain_text(total_text)
        chapters = [chapter for chapter in chapters if chapter.text.strip()]
        if not chapters:
            raise BookParseError("PDF 中没有解析到可阅读的正文。")

        metadata = doc.metadata or {}
        file_title, file_author = _metadata_from_filename(path)
        title = _pdf_meta(metadata.get("title")) or file_title
        author = _pdf_meta(metadata.get("author")) or file_author
        subject = _pdf_meta(metadata.get("subject"))
        description = f"PDF · {page_count} 页"
        if subject:
            description += f"\n{subject}"

        return BookContent(
            title=title,
            author=author,
            fmt="pdf",
            chapters=chapters,
            encoding=f"PDF · {page_count} 页",
            cover_bytes=_pdf_cover(doc),
            description=description,
            source_path=os.path.abspath(path),
            word_count=count_words("".join(chapter.text for chapter in chapters)),
        )
    except BookParseError:
        raise
    except Exception as exc:
        raise BookParseError(f"PDF 解析失败：{exc}") from exc
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def parse_book(path: str) -> BookContent:
    if not os.path.isfile(path):
        raise BookParseError("文件不存在，可能已被移动或删除。")
    suffix = Path(path).suffix.lower()
    if suffix == ".txt":
        return parse_txt(path)
    if suffix == ".epub":
        return parse_epub(path)
    if suffix == ".pdf":
        return parse_pdf(path)
    raise BookParseError(f"暂不支持这种格式，请使用 {SUPPORTED_HINT} 文件。")


def detect_encoding_name(path: str) -> str:
    raw = Path(path).read_bytes()[:200000]
    _, encoding = decode_text(raw)
    return encoding
