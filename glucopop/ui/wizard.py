"""First-run wizard: language → sensor → sign-in → widget settings → done."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from .. import i18n
from ..config import Config
from ..i18n import LANGUAGES, tr
from ..sources import SOURCE_INFO
from . import style
from .forms import CredentialForm, SettingsForm, scroll
from .style import Card


class SourceCard(QAbstractButton):
    def __init__(self, source_id: str, parent=None):
        super().__init__(parent)
        self.source_id = source_id
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retranslate()

    def retranslate(self) -> None:
        info = SOURCE_INFO[self.source_id]
        self.setToolTip(tr(info["desc"]))
        self.setAccessibleName(info["title"])
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(260, 76)

    def paintEvent(self, _e) -> None:  # noqa: N802
        info, c, on = SOURCE_INFO[self.source_id], style.worn(), self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = c.accent if on else c.label3 if self.hasFocus() or self.underMouse() else c.separator
        p.setPen(QPen(QColor(edge), 2 if on else 1))
        p.setBrush(QColor(c.surface))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        w = self.width() - 32
        for text, y, f, col in ((info["title"], 14, style.font(15, style.DEMI), c.label),
                                 (tr(info["sub"]), 38, style.font(12), c.label2)):
            p.setFont(f)
            p.setPen(QColor(col))
            p.drawText(QRectF(16, y, w, 22), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, w))


class SetupWizard(QDialog):
    """Returns accepted() when the user finished; config is updated in place (not saved)."""

    finished_ok = Signal()

    def __init__(self, cfg: Config, first_run: bool = True, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.first_run = first_run
        self.setWindowTitle(tr("wz_title"))
        self.setMinimumSize(660, 620)
        style.dress(self, style.colors(cfg))
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        self.stack = QStackedWidget()
        self.step = style.label("", "help")
        self.title = style.label("", "title")
        self.subtitle = style.label("", "help", True)

        self.back_btn = QPushButton(); self.next_btn = QPushButton(); self.cancel_btn = QPushButton()
        self.back_btn.clicked.connect(self.go_back)
        self.next_btn.clicked.connect(self.go_next)
        self.cancel_btn.clicked.connect(self.reject)
        self.next_btn.setDefault(True)
        self.credit = style.label("", "help")
        nav = QHBoxLayout()
        nav.addWidget(self.cancel_btn); nav.addSpacing(12); nav.addWidget(self.credit); nav.addStretch(1); nav.addWidget(self.back_btn); nav.addWidget(self.next_btn)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(self.step); root.addWidget(self.title); root.addWidget(self.subtitle); root.addSpacing(10)
        root.addWidget(self.stack, 1); root.addLayout(nav)

        self._build_pages()
        self.stack.setCurrentIndex(0)
        self._refresh_texts()

    # ------------------------------------------------------------------ pages
    def _build_pages(self) -> None:
        # 0 welcome / language
        self.welcome_text = QLabel(); self.welcome_text.setWordWrap(True)
        self.lang_combo = QComboBox(); self.lang_combo.setMinimumWidth(180)
        for code, name in LANGUAGES:
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.cfg["language"])))
        self.lang_combo.currentIndexChanged.connect(self._lang_changed)
        card = Card()
        self.lang_label = card.row("", self.lang_combo).findChild(QLabel)
        self.stack.addWidget(style.page(self.welcome_text, card, margin=0))

        # 1 source picker
        p1 = QWidget(); g = QGridLayout(p1); g.setSpacing(12); g.setContentsMargins(0, 0, 0, 0)
        self.cards = QButtonGroup(self); self.cards.setExclusive(True)
        for i, sid in enumerate(SOURCE_INFO):
            c = SourceCard(sid)
            self.cards.addButton(c)
            g.addWidget(c, i // 2, i % 2)
            if sid == self.cfg.get("source"):
                c.setChecked(True)
        g.setRowStretch(4, 1)
        self.cards.buttonClicked.connect(lambda *_: self._refresh_nav())
        self.stack.addWidget(p1)

        # 2 credentials
        self.cred = CredentialForm(unit_getter=lambda: self.cfg["unit"])
        self.cred.tested.connect(lambda *_: self._refresh_nav())
        self.stack.addWidget(scroll(style.page(self.cred, style.label(tr("wz_privacy"), "help", True), margin=0)))

        # 3 settings
        self.stack.addWidget(self._settings_page())

        # 4 done
        self.done_text = QLabel(); self.done_text.setWordWrap(True)
        self.stack.addWidget(style.page(self.done_text, margin=0))

    def _settings_page(self) -> QWidget:
        self.settings = SettingsForm(self.cfg)
        return scroll(style.page(self.settings.range_card(), self.settings.alerts_card(), margin=0))

    def _lang_changed(self) -> None:
        code = self.lang_combo.currentData()
        self.cfg["language"] = code
        i18n.set_language(code)
        self._refresh_texts()
        # rebuild translated pages
        cur_src = self.selected_source()
        if cur_src:
            self.cred.set_source(cur_src, self.cred.values() if self.cred.source_id == cur_src else self.cfg.get("source_cfg"))
        for b in self.cards.buttons():
            b.retranslate()
        old = self.stack.widget(3)
        self.stack.insertWidget(3, self._settings_page())
        self.stack.removeWidget(old)
        old.deleteLater()

    def _refresh_texts(self) -> None:
        self.setWindowTitle(tr("wz_title"))
        self.welcome_text.setText(tr("wz_welcome_text"))
        self.lang_label.setText(tr("wz_language"))
        self.done_text.setText(tr("wz_done_text"))
        self.back_btn.setText(tr("back")); self.cancel_btn.setText(tr("cancel"))
        self.credit.setText(tr("credit"))
        self.cred.test_btn.setText(tr("wz_test"))
        self._refresh_nav()

    def selected_source(self) -> str:
        b = self.cards.checkedButton()
        return b.source_id if b else ""

    # ------------------------------------------------------------------ nav
    def _refresh_nav(self) -> None:
        i = self.stack.currentIndex()
        titles = [("wz_welcome", "tagline"), ("wz_source", "wz_source_sub"), ("wz_login", "wz_login_sub"),
                  ("wz_settings", "wz_settings_sub"), ("wz_done", "")]
        t, s = titles[i]
        self.step.setText(tr("wz_step", n=i + 1, total=len(titles)))
        self.title.setText(tr(t)); self.subtitle.setText(tr(s) if s else "")
        self.back_btn.setVisible(i > 0)
        self.next_btn.setText(tr("finish") if i == 4 else tr("next"))
        ok = True
        if i == 1:
            ok = bool(self.selected_source())
        elif i == 2:
            ok = self.cred.ok
            if not ok:
                self.subtitle.setText(tr("wz_login_sub") + "  " + tr("wz_need_test"))
        self.next_btn.setEnabled(ok)

    def go_back(self) -> None:
        i = self.stack.currentIndex()
        if i > 0:
            self.stack.setCurrentIndex(i - 1)
            self._refresh_nav()

    def go_next(self) -> None:
        i = self.stack.currentIndex()
        if i == 1:
            sid = self.selected_source()
            prev = self.cfg.get("source_cfg") if self.cfg.get("source") == sid else {}
            if self.cred.source_id != sid:
                self.cred.set_source(sid, prev)
        elif i == 2:
            self.cfg["source"] = self.cred.source_id
            self.cfg["source_cfg"] = self.cred.values()
        elif i == 3:
            if not self.settings.valid():
                return
            self.settings.apply()
        if i == 4:
            self.cfg["setup_done"] = True
            self.accept()
            return
        self.stack.setCurrentIndex(i + 1)
        self._refresh_nav()
