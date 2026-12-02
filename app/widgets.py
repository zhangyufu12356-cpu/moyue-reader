"""通用界面组件。"""

from __future__ import annotations

import hashlib
from typing import List, Optional

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import Theme, icon, icon_pixmap, preferred_ui_font


class FlowLayout(QLayout):
    """可按窗口宽度自动换行的网格布局。"""

    def __init__(self, parent: Optional[QWidget] = None, margin: int = 0, h_spacing: int = 20, v_spacing: int = 24):
        super().__init__(parent)
        self._items: List[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_spacing
            if next_x - self._h_spacing > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y = y + line_height + self._v_spacing
                next_x = x + hint.width() + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class IconButton(QToolButton):
    def __init__(
        self,
        icon_name: str,
        tooltip: str = "",
        color: str = "#333333",
        icon_size: int = 18,
        button_size: int = 36,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.icon_name = icon_name
        self._icon_size = icon_size
        self.setToolTip(tooltip)
        self.setIcon(icon(icon_name, color, icon_size))
        self.setIconSize(QSize(icon_size, icon_size))
        self.setFixedSize(button_size, button_size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoRaise(True)

    def refresh_color(self, color: str) -> None:
        self.setIcon(icon(self.icon_name, color, self._icon_size))


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self.icon_name = icon_name
        self._theme = theme
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.setMinimumHeight(42)
        self.setProperty("role", "nav")
        self._refresh_icon()
        self.toggled.connect(lambda _: self._refresh_icon())

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._refresh_icon()

    def _refresh_icon(self) -> None:
        current = self._theme.accent if self.isChecked() else self._theme.muted
        self.setIcon(icon(self.icon_name, current, 18))


class SearchBox(QFrame):
    textChanged = Signal(str)
    returnPressed = Signal()
    def __init__(self, placeholder: str, theme: Theme, width: int = 270, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("SearchBox")
        self.setFixedHeight(38)
        self.setMinimumWidth(180)
        self.setMaximumWidth(width)
        self._theme = theme
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 0, 9, 0)
        layout.setSpacing(7)
        self.icon_label = QLabel(self)
        self.icon_label.setPixmap(icon_pixmap("search", theme.faint, 15))
        self.icon_label.setFixedSize(16, 16)
        layout.addWidget(self.icon_label)
        self.edit = QLineEdit(self)
        self.edit.setObjectName("Bare")
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        layout.addWidget(self.edit, 1)
        self.edit.textChanged.connect(self.textChanged)
        self.edit.returnPressed.connect(self.returnPressed)

    def text(self) -> str:
        return self.edit.text()

    def clear(self) -> None:
        self.edit.clear()

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.icon_label.setPixmap(icon_pixmap("search", theme.faint, 15))

    def focus(self) -> None:
        self.edit.setFocus(Qt.ShortcutFocusReason)
        self.edit.selectAll()


class ChevronComboBox(QComboBox):
    """隐藏原生下拉箭头，用主题色自绘一个更轻的箭头。"""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        palette_color = self.palette().color(QPalette.Text)
        pen = QPen(palette_color, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        x = self.width() - 17
        y = self.height() // 2 - 2
        painter.drawLine(x, y, x + 4, y + 4)
        painter.drawLine(x + 4, y + 4, x + 8, y)
        painter.end()


_COVER_PALETTES = [
    ("#234D45", "#102823", "#D9C28D"),
    ("#4A2F2A", "#241614", "#DDB98C"),
    ("#303B55", "#171D30", "#C8B88F"),
    ("#4B3A55", "#251B2C", "#D5BBC4"),
    ("#3D4630", "#1D2417", "#D4C799"),
    ("#55392B", "#2A1812", "#DFBE90"),
    ("#294650", "#13262C", "#C9C8AA"),
    ("#4D3A28", "#281B11", "#E1CBA8"),
]


class CoverWidget(QWidget):
    """生成式封面：没有封面图时，用书名生成一张专属的纸质书封。"""

    def __init__(self, title: str = "", author: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._title = title or "未命名"
        self._author = author or "佚名"
        self._pixmap: Optional[QPixmap] = None
        self.setMinimumSize(80, 112)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_book(self, title: str, author: str) -> None:
        self._title = title or "未命名"
        self._author = author or "佚名"
        self.update()

    def set_cover(self, path: str) -> None:
        if not path:
            self._pixmap = None
            self.update()
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self._pixmap = None
        else:
            self._pixmap = pixmap
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 7, 7)
        painter.setClipPath(path)
        if self._pixmap is not None and not self._pixmap.isNull():
            source = self._pixmap
            scaled = source.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = rect.x() + (rect.width() - scaled.width()) // 2
            y = rect.y() + (rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            # 底部压暗，给书名留出可读空间。
            gradient = QLinearGradient(0, rect.height() * 0.55, 0, rect.height())
            gradient.setColorAt(0, QColor(0, 0, 0, 0))
            gradient.setColorAt(1, QColor(0, 0, 0, 90))
            painter.fillRect(rect, gradient)
            painter.setClipping(False)
            painter.setPen(QPen(QColor(255, 255, 255, 35), 1))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 7, 7)
            return

        digest = hashlib.sha256(self._title.encode("utf-8")).digest()
        start, end, gold = _COVER_PALETTES[digest[0] % len(_COVER_PALETTES)]
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0, QColor(start))
        gradient.setColorAt(1, QColor(end))
        painter.fillRect(rect, gradient)

        compact = rect.width() < 112
        inset = 6 if compact else 9
        margin = inset + (7 if compact else 12)

        # 背景装饰：巨大的首个汉字与细线
        if not compact:
            initial = self._title.strip()[:1] or "书"
            painter.setPen(QColor(255, 255, 255, 16))
            huge = QFont(preferred_ui_font(), max(42, int(rect.width() * 0.58)))
            huge.setWeight(QFont.Bold)
            painter.setFont(huge)
            painter.drawText(QRect(0, rect.height() * 0.36, rect.width() - 8, rect.height() * 0.52),
                             Qt.AlignRight | Qt.AlignVCenter, initial)

        painter.setPen(QPen(QColor(gold), 1.0 if compact else 1.1))
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), 3, 3)
        if not compact:
            painter.setPen(QPen(QColor(255, 255, 255, 36), 1))
            for index in range(3):
                y = inset + 15 + index * 5
                painter.drawLine(rect.width() - 38, y, rect.width() - inset - 8, y)

        title_font = QFont(preferred_ui_font(), 11 if compact else 15)
        title_font.setWeight(QFont.Bold)
        if not compact and len(self._title) > 12:
            title_font.setPointSize(13)
        if not compact and len(self._title) > 20:
            title_font.setPointSize(12)
        painter.setFont(title_font)
        painter.setPen(QColor("#F7F1E3"))
        text_width = max(20, rect.width() - margin * 2)
        metrics = QFontMetrics(title_font)
        lines: List[str] = []
        line = ""
        max_lines = 2 if compact else 3
        for char in self._title:
            if metrics.horizontalAdvance(line + char) > text_width and line:
                lines.append(line)
                line = char
                if len(lines) >= max_lines:
                    break
            else:
                line += char
        if line and len(lines) < max_lines:
            lines.append(line)
        if not lines:
            lines = [self._title[:6]]
        if len(lines) == max_lines and len("".join(lines)) < len(self._title):
            lines[-1] = lines[-1][:-1] + "…"
        line_height = metrics.lineSpacing() + (1 if compact else 2)
        y = margin + metrics.ascent()
        for item in lines:
            painter.drawText(margin, y, item)
            y += line_height

        if compact:
            painter.setPen(QColor(gold))
            painter.setFont(QFont(preferred_ui_font(), 6))
            painter.drawText(QRect(margin, rect.height() - 14, text_width, 10),
                             Qt.AlignLeft | Qt.AlignVCenter, self._author[:8])
        else:
            painter.setPen(QColor(gold))
            painter.setFont(QFont(preferred_ui_font(), 8))
            painter.drawText(QRect(margin, rect.height() - 28, text_width, 18),
                             Qt.AlignLeft | Qt.AlignVCenter, self._author[:12])

        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 7, 7)


class BookCard(QFrame):
    clicked = Signal(str)
    context_requested = Signal(str, QPoint)

    def __init__(self, book, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.book = book
        self._theme = theme
        self._press_pos: Optional[QPoint] = None
        self.setObjectName("BookCard")
        self.setFixedSize(192, 316)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{book.title}\n{book.author_display} · {book.word_display}\n左键阅读，右键更多")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 8)
        outer.setSpacing(0)
        self.cover = CoverWidget(book.title, book.author_display, self)
        self.cover.setFixedSize(168, 226)
        outer.addWidget(self.cover, 0, Qt.AlignHCenter)
        outer.addSpacing(9)

        self.title_label = QLabel(self)
        self.title_label.setObjectName("CardTitle")
        self.title_label.setFixedWidth(168)
        self.title_label.setText(QFontMetrics(self.title_label.font()).elidedText(book.title, Qt.ElideRight, 166))
        outer.addWidget(self.title_label, 0, Qt.AlignHCenter)
        self.author_label = QLabel(book.author_display, self)
        self.author_label.setObjectName("CardMeta")
        self.author_label.setFixedWidth(168)
        self.author_label.setText(
            QFontMetrics(self.author_label.font()).elidedText(book.author_display, Qt.ElideRight, 166)
        )
        outer.addWidget(self.author_label, 0, Qt.AlignHCenter)

        outer.addStretch(1)
        progress_row = QHBoxLayout()
        progress_row.setSpacing(6)
        progress_row.setContentsMargins(2, 0, 2, 0)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(book.progress_percent)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        progress_row.addWidget(self.progress, 1)
        self.percent_label = QLabel("未读" if not book.last_opened else f"{book.progress_percent}%", self)
        self.percent_label.setObjectName("CardProgress")
        progress_row.addWidget(self.percent_label)
        outer.addLayout(progress_row)

        if not book.available:
            missing = QLabel("文件已移动", self)
            missing.setObjectName("MissingBadge")
            outer.addWidget(missing)

    def set_cover_path(self, path: str) -> None:
        self.cover.set_cover(path)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._press_pos is not None:
            distance = (event.position().toPoint() - self._press_pos).manhattanLength()
            self._press_pos = None
            if distance <= 6:
                self.clicked.emit(self.book.id)
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_requested.emit(self.book.id, event.globalPos())
        event.accept()


class ContinueCard(QFrame):
    continue_requested = Signal()

    def __init__(self, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("ContinueCard")
        self.setFixedHeight(158)
        self.book = None
        self.chapter_title = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(26, 21, 26, 20)
        layout.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.kicker = QLabel("继续阅读  ·  CONTINUE READING", self)
        self.kicker.setObjectName("HeroKicker")
        left.addWidget(self.kicker)
        self.title_label = QLabel("", self)
        self.title_label.setObjectName("HeroTitle")
        left.addWidget(self.title_label)
        self.meta_label = QLabel("", self)
        self.meta_label.setObjectName("HeroMeta")
        left.addWidget(self.meta_label)
        left.addStretch(1)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("HeroProgress")
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        left.addWidget(self.progress)
        left.addSpacing(7)
        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        self.quote = QLabel("在文字里，慢下来。", self)
        self.quote.setObjectName("HeroQuote")
        bottom.addWidget(self.quote)
        bottom.addStretch(1)
        self.button = QPushButton("接着读  →", self)
        self.button.setObjectName("OnHero")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.continue_requested)
        bottom.addWidget(self.button)
        left.addLayout(bottom)
        layout.addLayout(left, 1)
        self.cover = CoverWidget("", "", self)
        self.cover.setFixedSize(78, 108)
        layout.addWidget(self.cover, 0, Qt.AlignVCenter)
        for label in (self.kicker, self.title_label, self.meta_label, self.quote):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setCursor(Qt.PointingHandCursor)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def set_book(self, book, chapter_title: str) -> None:
        self.book = book
        self.chapter_title = chapter_title or ""
        self.title_label.setText(book.title)
        meta = f"{chapter_title or '从第一章开始'}   ·   已读 {book.progress_percent}%   ·   {book.word_display}"
        self.meta_label.setText(meta)
        self.progress.setValue(int(book.progress * 1000))
        self.cover.set_book(book.title, book.author_display)
        if book.cover:
            self.cover.set_cover(str(book.cover))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)
        painter.setClipPath(path)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0, QColor(self._theme.hero_start))
        gradient.setColorAt(1, QColor(self._theme.hero_end))
        painter.fillRect(rect, gradient)
        painter.setPen(QPen(QColor(255, 255, 255, 17), 1))
        painter.drawEllipse(rect.width() - 230, -110, 330, 330)
        painter.setPen(QPen(QColor(255, 255, 255, 11), 1))
        painter.drawEllipse(rect.width() - 160, -40, 210, 210)
        painter.setPen(QPen(QColor(216, 192, 138, 65), 1))
        painter.drawLine(26, rect.height() - 1, min(rect.width() - 26, 380), rect.height() - 1)
        painter.end()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.continue_requested.emit()
        super().mouseReleaseEvent(event)


class EmptyState(QWidget):
    import_requested = Signal()
    sample_requested = Signal()

    def __init__(
        self,
        theme: Theme,
        parent: Optional[QWidget] = None,
        title_text: str = "书架还是空的",
        desc_text: str = "把本地的小说放进来，留住每一个读到深夜的故事。",
        show_sample: bool = True,
    ):
        super().__init__(parent)
        self._theme = theme
        self.setMinimumHeight(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 50, 20, 30)
        layout.setSpacing(0)
        layout.addStretch(1)
        icon_frame = QFrame(self)
        icon_frame.setObjectName("EmptyIcon")
        icon_frame.setFixedSize(72, 72)
        icon_layout = QVBoxLayout(icon_frame)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_label = QLabel(icon_frame)
        icon_label.setPixmap(icon_pixmap("book-open", theme.accent, 30))
        icon_label.setAlignment(Qt.AlignCenter)
        icon_layout.addWidget(icon_label)
        layout.addWidget(icon_frame, 0, Qt.AlignHCenter)
        layout.addSpacing(20)
        title = QLabel(title_text, self)
        title.setObjectName("PageTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        layout.addSpacing(8)
        description = QLabel(desc_text, self)
        description.setObjectName("Muted")
        description.setAlignment(Qt.AlignCenter)
        layout.addWidget(description)
        layout.addSpacing(22)
        row = QHBoxLayout()
        row.addStretch(1)
        button = QPushButton("＋  导入第一本书", self)
        button.setObjectName("Primary")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.import_requested)
        row.addWidget(button)
        if show_sample:
            sample = QPushButton("先看看示例", self)
            sample.setObjectName("Ghost")
            sample.setCursor(Qt.PointingHandCursor)
            sample.clicked.connect(self.sample_requested)
            row.addWidget(sample)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addSpacing(16)
        hint = QLabel("支持 TXT / EPUB / PDF  ·  也可以直接拖拽到窗口", self)
        hint.setObjectName("Faint")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(hint)
        layout.addStretch(2)


class Toast(QLabel):
    """悬浮提示，自动淡出。"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setDuration(160)
        self._animation.finished.connect(self._on_animation_finished)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)

    def show_message(self, text: str, duration: int = 2200) -> None:
        self.setText(text)
        self.adjustSize()
        self.setFixedWidth(min(max(self.sizeHint().width() + 10, 120), max(160, self.parentWidget().width() - 80)))
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._animation.stop()
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(1.0)
        self._animation.start()
        self._timer.start(duration)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - 88
        self.move(max(20, x), max(20, y))

    def _fade_out(self) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(0.0)
        self._animation.start()

    def _on_animation_finished(self) -> None:
        if self._effect.opacity() <= 0.01:
            self.hide()


class StatDivider(QFrame):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("TopDivider")
        self.setFixedHeight(1)


class LogoMark(QWidget):
    def __init__(self, theme: Theme, size: int = 40, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._theme = theme
        self._size = size
        self.setFixedSize(size, size)
        self._pixmap = icon_pixmap("book-open", "#F7F1E3", max(18, int(size * 0.52)))

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self._theme.accent))
        painter.drawRoundedRect(rect, self._size * 0.28, self._size * 0.28)

        # 页面中缝
        painter.setPen(QPen(QColor(247, 241, 227, 110), 1))
        painter.drawLine(self.width() // 2, int(self.height() * 0.27), self.width() // 2, int(self.height() * 0.78))
        icon_size = self._pixmap.width() / max(1, self._pixmap.devicePixelRatio())
        x = (self.width() - icon_size) / 2
        y = (self.height() - icon_size) / 2
        painter.drawPixmap(int(x), int(y), self._pixmap)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#D7B77D") if not self._theme.dark else QColor(self._theme.accent_hover))
        painter.drawEllipse(self.width() - int(self._size * 0.28), int(self._size * 0.12),
                            max(4, int(self._size * 0.10)), max(4, int(self._size * 0.10)))


def elide(label: QLabel, text: str, width: int) -> None:
    label.setText(QFontMetrics(label.font()).elidedText(text, Qt.ElideRight, width))
    label.setToolTip(text)
