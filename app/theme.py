"""主题、图标与全局样式。"""

from __future__ import annotations

from dataclasses import dataclass
from string import Template
from typing import Dict, List

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


@dataclass(frozen=True)
class Theme:
    key: str
    label: str
    dark: bool
    bg: str
    panel: str
    card: str
    card_hover: str
    text: str
    muted: str
    faint: str
    border: str
    accent: str
    accent_hover: str
    accent_soft: str
    reader_bg: str
    reader_text: str
    reader_muted: str
    selection: str
    scroll: str
    track: str
    highlight: str
    danger: str
    hero_start: str
    hero_end: str
    toast_bg: str


THEMES: Dict[str, Theme] = {
    "sepia": Theme(
        key="sepia", label="米黄", dark=False,
        bg="#F3EEE4", panel="#FAF7F0", card="#FFFDF9", card_hover="#FFFCF5",
        text="#2B2925", muted="#857D70", faint="#A99F8F", border="#E5DDCF",
        accent="#2F6659", accent_hover="#265448", accent_soft="#E0EAE5",
        reader_bg="#F5EDDC", reader_text="#2C2924", reader_muted="#9A8D76",
        selection="#C9DCD2", scroll="#CFC5B3", track="#E9E0D0", highlight="#EAD59D",
        danger="#B3584E", hero_start="#2B5A4E", hero_end="#1F4038", toast_bg="#26241F",
    ),
    "snow": Theme(
        key="snow", label="素白", dark=False,
        bg="#F4F5F2", panel="#FFFFFF", card="#FFFFFF", card_hover="#FDFDFB",
        text="#252825", muted="#7B827D", faint="#A6ADA7", border="#E4E7E2",
        accent="#2C6754", accent_hover="#225241", accent_soft="#E4EEE8",
        reader_bg="#FBFBF8", reader_text="#252824", reader_muted="#929A91",
        selection="#D5E5DC", scroll="#C9CFC9", track="#E8EBE7", highlight="#F0DFA8",
        danger="#B3584E", hero_start="#315E50", hero_end="#203F36", toast_bg="#242A26",
    ),
    "mint": Theme(
        key="mint", label="护眼", dark=False,
        bg="#EAF0E7", panel="#F5F9F1", card="#FBFDF8", card_hover="#F7FBF3",
        text="#293228", muted="#778275", faint="#A1AB9D", border="#DCE6D7",
        accent="#436F4C", accent_hover="#355A3D", accent_soft="#DFEBDD",
        reader_bg="#E8EFDF", reader_text="#2A3328", reader_muted="#939B8B",
        selection="#C9DDC2", scroll="#C3CEBD", track="#DDE7D8", highlight="#E8D79C",
        danger="#A9584E", hero_start="#3D6042", hero_end="#2B4530", toast_bg="#253026",
    ),
    "night": Theme(
        key="night", label="夜间", dark=True,
        bg="#14181A", panel="#1B2023", card="#22282B", card_hover="#252C2F",
        text="#DAD7CE", muted="#8E9693", faint="#6E7775", border="#30383A",
        accent="#7BB8A4", accent_hover="#8DCAB6", accent_soft="#22352F",
        reader_bg="#181C1E", reader_text="#C8C5BC", reader_muted="#7F8986",
        selection="#2F4A42", scroll="#3B4445", track="#252B2D", highlight="#5C4A22",
        danger="#D9877C", hero_start="#233B34", hero_end="#182924", toast_bg="#E5E1D7",
    ),
    "ink": Theme(
        key="ink", label="墨黑", dark=True,
        bg="#0C0E10", panel="#131618", card="#191D20", card_hover="#1D2225",
        text="#E4E0D4", muted="#8A8C88", faint="#626663", border="#282D2F",
        accent="#C7A76B", accent_hover="#D8B87C", accent_soft="#2A2418",
        reader_bg="#0B0D0E", reader_text="#D7D2C6", reader_muted="#807F77",
        selection="#3B3322", scroll="#353B3D", track="#202527", highlight="#5A471F",
        danger="#D9877C", hero_start="#2A261C", hero_end="#17150F", toast_bg="#EAE4D5",
    ),
}

THEME_ORDER = ["sepia", "snow", "mint", "night", "ink"]


def get_theme(key: str) -> Theme:
    return THEMES.get(key, THEMES["sepia"])


def color(value: str, alpha: int = 255) -> QColor:
    current = QColor(value)
    current.setAlpha(alpha)
    return current


def rgba(value: str, alpha: float) -> str:
    current = QColor(value)
    return f"rgba({current.red()}, {current.green()}, {current.blue()}, {alpha:.2f})"


_QSS = Template(
    """
* { outline: none; }
QWidget {
    color: $text;
    font-family: "$ui_font";
    font-size: 13px;
}
QMainWindow, QWidget#Root { background: $bg; }
QDialog { background: $bg; }
QWidget#ContentArea { background: $bg; }
QScrollArea, QAbstractScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollArea QWidget#ScrollBody { background: $bg; }
QToolTip {
    background: $toast_bg;
    color: $panel;
    border: 1px solid $border;
    padding: 6px 9px;
    border-radius: 6px;
}
QLabel { background: transparent; }
QLabel#BrandName {
    font-family: "$display_font";
    font-size: 24px;
    font-weight: 700;
    color: $text;
}
QLabel#BrandSub {
    color: $faint;
    font-size: 9px;
    letter-spacing: 2px;
}
QLabel#SidebarCaption {
    color: $faint;
    font-size: 10px;
    font-weight: 600;
    padding-left: 12px;
}
QLabel#PageTitle {
    font-family: "$display_font";
    font-size: 30px;
    font-weight: 700;
    color: $text;
}
QLabel#PageSubtitle { color: $muted; font-size: 12px; }
QLabel#SectionTitle { font-size: 16px; font-weight: 600; color: $text; }
QLabel#SectionMeta { color: $faint; font-size: 11px; }
QLabel#HeroKicker {
    color: $accent_hero_text;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel#HeroTitle {
    color: #FFFFFF;
    font-family: "$display_font";
    font-size: 27px;
    font-weight: 700;
}
QLabel#HeroMeta { color: rgba(255,255,255,0.72); font-size: 12px; }
QLabel#HeroQuote { color: rgba(255,255,255,0.48); font-size: 11px; }
QLabel#CardTitle { font-size: 14px; font-weight: 600; color: $text; }
QLabel#CardMeta { font-size: 11px; color: $muted; }
QLabel#CardProgress { font-size: 10px; color: $faint; }
QLabel#MissingBadge { color: $danger; font-size: 10px; }
QLabel#Muted { color: $muted; }
QLabel#Faint { color: $faint; }
QLabel#Danger { color: $danger; }
QLabel#SidebarQuote {
    font-family: "$display_font";
    font-size: 12px;
    font-weight: 600;
    color: $text;
}
QLabel#SidebarQuoteSub { font-size: 9px; color: $faint; }
QLabel#PanelTitle { font-family: "$display_font"; font-size: 22px; font-weight: 700; }
QLabel#PanelHint { color: $muted; font-size: 11px; }
QLabel#ChapterEyebrow { color: $faint; font-size: 10px; font-weight: 600; }
QLabel#SettingLabel { font-size: 12px; font-weight: 600; color: $text; }
QLabel#SettingValue { color: $muted; font-size: 11px; }
QLabel#Toast {
    background: $toast_bg;
    color: $panel;
    border-radius: 10px;
    padding: 9px 18px;
    font-size: 12px;
}
QFrame#Sidebar { background: $panel; border-right: 1px solid $border; }
QFrame#SidebarFooter {
    background: $bg;
    border: 1px solid $border;
    border-radius: 10px;
}
QFrame#TopDivider { background: $border; max-height: 1px; min-height: 1px; }
QFrame#ContinueCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $hero_start, stop:1 $hero_end);
    border-radius: 16px;
}
QFrame#BookCard {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
}
QFrame#BookCard:hover {
    background: $card;
    border: 1px solid $border;
}
QFrame#BookRow {
    background: $card;
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#BookRow:hover { background: $card_hover; border-color: $scroll; }
QFrame#Panel {
    background: $panel;
    border-left: 1px solid $border;
}
QFrame#TopBar { background: $bg; border-bottom: 1px solid $border; }
QFrame#BottomBar { background: $bg; border-top: 1px solid $border; }
QWidget#ReaderBody { background: $reader_bg; }
QLabel#ReaderBookTitle { font-size: 14px; font-weight: 600; color: $text; }
QLabel#ReaderChapter { font-size: 11px; color: $muted; }
QLabel#ProgressText { font-size: 11px; color: $muted; }
QLabel#SearchSummary { font-size: 11px; color: $muted; }
QFrame#SearchBox {
    background: $card;
    border: 1px solid $border;
    border-radius: 10px;
}
QFrame#SearchBox:focus-within { border-color: $accent; }
QFrame#EmptyIcon {
    background: $accent_soft;
    border-radius: 26px;
}
QFrame#Scrim { background: rgba(7, 9, 9, 0.34); }
QPushButton {
    background: transparent;
    border: none;
    color: $text;
    border-radius: 8px;
    padding: 7px 12px;
}
QPushButton:hover { background: $accent_soft; }
QPushButton:pressed { background: $border; }
QPushButton[role="nav"] {
    text-align: left;
    padding: 10px 12px;
    color: $muted;
    font-size: 13px;
    border: 1px solid transparent;
}
QPushButton[role="nav"]:hover { background: $card; color: $text; }
QPushButton[role="nav"]:checked {
    background: $accent_soft;
    color: $accent;
    font-weight: 600;
    border: 1px solid $accent_soft;
}
QPushButton#Primary {
    background: $accent;
    color: #FFFFFF;
    border-radius: 9px;
    padding: 9px 17px;
    font-weight: 600;
}
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Primary:pressed { background: $accent_hover; }
QPushButton#OnHero {
    background: rgba(255,255,255,0.95);
    color: $hero_end;
    border-radius: 8px;
    padding: 8px 18px;
    font-weight: 600;
}
QPushButton#OnHero:hover { background: #FFFFFF; }
QPushButton#Ghost {
    background: transparent;
    border: 1px solid $border;
    color: $muted;
    border-radius: 8px;
    padding: 7px 13px;
}
QPushButton#Ghost:hover { color: $text; border-color: $scroll; background: $card; }
QPushButton#DangerGhost {
    background: transparent;
    border: 1px solid $border;
    color: $danger;
    border-radius: 8px;
    padding: 7px 13px;
}
QPushButton#DangerGhost:hover { background: $card; }
QPushButton#LinkButton {
    color: $accent;
    padding: 4px 6px;
    font-size: 12px;
}
QPushButton#LinkButton:hover { color: $accent_hover; background: transparent; }
QPushButton[role="segment"] {
    background: $card;
    border: 1px solid $border;
    border-radius: 7px;
    color: $muted;
    padding: 7px 12px;
    font-size: 12px;
}
QPushButton[role="segment"]:hover { border-color: $scroll; color: $text; }
QPushButton[role="segment"]:checked {
    background: $accent;
    border-color: $accent;
    color: #FFFFFF;
    font-weight: 600;
}
QToolButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 6px;
}
QToolButton:hover { background: $accent_soft; }
QToolButton:pressed { background: $border; }
QToolButton:checked { background: $accent_soft; }
QToolButton[role="chapter"] {
    color: $muted;
    font-size: 12px;
    padding: 5px 9px;
}
QToolButton[role="chapter"]:hover { color: $text; }
QLineEdit {
    background: $card;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 8px 10px;
    color: $text;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
}
QLineEdit:focus { border-color: $accent; }
QLineEdit#Bare {
    background: transparent;
    border: none;
    padding: 0;
}
QComboBox {
    background: $card;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 7px 26px 7px 10px;
    color: $text;
    min-height: 18px;
}
QComboBox:hover { border-color: $scroll; }
QComboBox:focus { border-color: $accent; }
QComboBox::drop-down { border: none; width: 0px; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox QAbstractItemView {
    background: $card;
    border: 1px solid $border;
    selection-background-color: $accent_soft;
    selection-color: $text;
    padding: 4px;
    outline: none;
}
QSlider::groove:horizontal {
    height: 4px;
    background: $track;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: $accent;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: $accent;
    border: 2px solid $panel;
    width: 12px;
    height: 12px;
    margin: -6px 0;
    border-radius: 8px;
}
QSlider::handle:horizontal:hover { background: $accent_hover; }
QProgressBar {
    background: $track;
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}
QProgressBar::chunk { background: $accent; border-radius: 2px; }
QProgressBar#HeroProgress {
    background: rgba(255,255,255,0.18);
    max-height: 3px;
    min-height: 3px;
}
QProgressBar#HeroProgress::chunk { background: #E8C98F; }
QListWidget {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget::item {
    color: $muted;
    padding: 9px 12px;
    border-radius: 7px;
    margin: 1px 8px;
}
QListWidget::item:hover { background: $card; color: $text; }
QListWidget::item:selected {
    background: $accent_soft;
    color: $accent;
    font-weight: 600;
}
QTextBrowser#Reader {
    background: transparent;
    border: none;
    color: $reader_text;
    selection-background-color: $selection;
    selection-color: $reader_text;
}
QTextBrowser#Reader QScrollBar:vertical { width: 8px; }
QTextBrowser#NotesBrowser {
    background: transparent;
    border: none;
    color: $text;
    selection-background-color: $selection;
}
QTextBrowser#NotesBrowser QScrollBar:vertical { width: 8px; }
QMenu {
    background: $card;
    border: 1px solid $border;
    padding: 5px;
    border-radius: 8px;
}
QMenu::item {
    padding: 7px 24px 7px 12px;
    border-radius: 5px;
    color: $text;
}
QMenu::item:selected { background: $accent_soft; color: $accent; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px 1px 2px 1px;
}
QScrollBar::handle:vertical {
    background: $scroll;
    min-height: 36px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal {
    background: transparent;
    height: 8px;
}
QScrollBar::handle:horizontal { background: $scroll; min-width: 30px; border-radius: 4px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QMessageBox { background: $panel; }
QMessageBox QLabel { color: $text; font-size: 13px; }
QMessageBox QPushButton {
    background: $card;
    border: 1px solid $border;
    border-radius: 7px;
    padding: 7px 18px;
    min-width: 64px;
}
QMessageBox QPushButton:hover { border-color: $accent; color: $accent; }
QCheckBox { color: $text; spacing: 7px; }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab {
    background: transparent;
    color: $muted;
    padding: 8px 14px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: $accent; border-bottom: 2px solid $accent; }
QSplitter::handle { background: $border; }
QTreeWidget {
    background: $card;
    border: 1px solid $border;
    border-radius: 9px;
    alternate-background-color: $bg;
    outline: none;
    color: $text;
}
QTreeWidget::item { padding: 8px 6px; border-bottom: 1px solid $border; }
QTreeWidget::item:selected { background: $accent_soft; color: $text; }
QTreeWidget::item:hover { background: $bg; }
QHeaderView::section {
    background: $bg;
    color: $muted;
    border: none;
    border-bottom: 1px solid $border;
    padding: 8px 10px;
    font-size: 11px;
    font-weight: 600;
}
QScrollArea#PanelScroll { background: $panel; }
QWidget#PanelScrollBody { background: $panel; }
QDialog#SearchDialog { background: $bg; }
"""
)


def app_stylesheet(theme: Theme) -> str:
    installed = available_font_families()
    installed_set = set(installed)
    ui_font = "Microsoft YaHei UI"
    if ui_font not in installed_set:
        for candidate in ("Microsoft YaHei", "LXGW WenKai", "Segoe UI", "Arial"):
            if candidate in installed_set:
                ui_font = candidate
                break
    display_font = "LXGW WenKai" if "LXGW WenKai" in installed_set else ui_font
    values = {
        "ui_font": ui_font,
        "display_font": display_font,
        "bg": theme.bg,
        "panel": theme.panel,
        "card": theme.card,
        "card_hover": theme.card_hover,
        "text": theme.text,
        "muted": theme.muted,
        "faint": theme.faint,
        "border": theme.border,
        "accent": theme.accent,
        "accent_hover": theme.accent_hover,
        "accent_soft": theme.accent_soft,
        "reader_bg": theme.reader_bg,
        "reader_text": theme.reader_text,
        "selection": theme.selection,
        "scroll": theme.scroll,
        "track": theme.track,
        "danger": theme.danger,
        "hero_start": theme.hero_start,
        "hero_end": theme.hero_end,
        "accent_hero_text": "#D9C08B" if not theme.dark else "#DCC28B",
        "toast_bg": theme.toast_bg,
    }
    return _QSS.safe_substitute(values)


def available_font_families() -> List[str]:
    try:
        from PySide6.QtGui import QFontDatabase

        return list(QFontDatabase.families())
    except Exception:
        return []


def preferred_ui_font() -> str:
    installed = set(available_font_families())
    for candidate in ("Microsoft YaHei UI", "Microsoft YaHei", "LXGW WenKai", "Segoe UI", "Arial"):
        if candidate in installed:
            return candidate
    return "Microsoft YaHei UI"


_ICONS = {
    "books": '<path d="M4 19V5a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v14"/><path d="M4 19a2 2 0 0 0 2 2h13V5a2 2 0 0 0-2-2h-4"/><path d="M11 7h3M11 11h3M11 15h3"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "bookmark": '<path d="M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5V21l-6-4-6 4z"/>',
    "note": '<path d="M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-4 3v-3H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z"/><path d="M8 9h8M8 13h5"/>',
    "settings": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="10.7" cy="10.7" r="6.2"/><path d="m15.4 15.4 4.3 4.3"/>',
    "import": '<path d="M12 3v11"/><path d="m8 10 4 4 4-4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
    "grid": '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>',
    "list": '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="4" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="4" cy="18" r="1" fill="currentColor" stroke="none"/>',
    "arrow-left": '<path d="M19 12H5"/><path d="m11 18-6-6 6-6"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "toc": '<path d="M8 6h12M8 12h12M8 18h12"/><path d="M4 6h.01M4 12h.01M4 18h.01"/>',
    "type": '<path d="M4 6V4h16v2M12 4v16M8 20h8"/>',
    "expand": '<path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "shrink": '<path d="M8 3v3a2 2 0 0 1-2 2H3M16 3v3a2 2 0 0 0 2 2h3M8 21v-3a2 2 0 0 0-2-2H3M16 21v-3a2 2 0 0 1 2-2h3"/>',
    "more": '<circle cx="5" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.6" fill="currentColor" stroke="none"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4z"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "check": '<path d="m5 12 5 5L20 7"/>',
    "reset": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
    "book-open": '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
    "sparkles": '<path d="m12 3 1.2 3.6L17 8l-3.8 1.4L12 13l-1.2-3.6L7 8l3.8-1.4z"/><path d="m19 14 .7 2.1L22 17l-2.3.9L19 20l-.7-2.1L16 17l2.3-.9zM5 14l.6 1.7 1.9.8-1.9.7L5 19l-.6-1.8-1.9-.7 1.9-.8z"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
    "file": '<path d="M6 2h8l4 4v16H6z"/><path d="M14 2v5h5M9 13h6M9 17h6"/>',
    "external": '<path d="M14 3h7v7M10 14 21 3"/><path d="M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>',
    "star": '<path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1L3.2 9.4l6.1-.9z"/>',
}


def icon(name: str, color_value: str, size: int = 18) -> QIcon:
    return QIcon(icon_pixmap(name, color_value, size))


def icon_pixmap(name: str, color_value: str, size: int = 18) -> QPixmap:
    body = _ICONS.get(name, _ICONS["info"])
    body = body.replace("currentColor", color_value)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color_value}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap
