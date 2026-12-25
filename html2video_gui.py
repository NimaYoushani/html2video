#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
html2video_gui.py — تبدیل HTML (موشن‌گرافیک) به ویدیو، با رابط گرافیکی

اجرا:
    pip install -r requirements.txt
    python html2video_gui.py

موتور ضبط در فایل h2v_engine.py است (همان پوشه).
"""
from __future__ import annotations

import html
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fatal(msg: str) -> None:
    """خطای راه‌اندازی را هم در ترمینال و هم (اگر ممکن بود) در یک پنجره نشان می‌دهد."""
    print(msg, file=sys.stderr)
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("HTML to Video", msg)
    except Exception:
        pass
    sys.exit(1)


try:
    from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThread, QUrl, Signal
    from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPalette,
                               QPixmap, QPolygonF)
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
                                   QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                                   QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                                   QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget)
except ImportError:
    fatal("کتابخانهٔ PySide6 نصب نیست.\nدر ترمینال بنویسید:\n\n    pip install PySide6")

try:
    import h2v_engine as E
except ImportError:
    fatal("فایل h2v_engine.py کنار این برنامه پیدا نشد.\nهر دو فایل باید در یک پوشه باشند.")


# ───────────────────────────── ثابت‌ها و ظاهر ─────────────────────────────
APP_TITLE = "تبدیل HTML به ویدیو"

PRESETS = [
    ("افقی · Full HD · 1920×1080", 1920, 1080),
    ("افقی · HD · 1280×720", 1280, 720),
    ("افقی · 4K · 3840×2160", 3840, 2160),
    ("عمودی · استوری / ریلز · 1080×1920", 1080, 1920),
    ("مربع · اینستاگرام · 1080×1080", 1080, 1080),
    ("سفارشی", 0, 0),
]
FPS_CHOICES = [24, 25, 30, 50, 60]
SCALE_CHOICES = [("1× (معمولی)", 1.0), ("1.5×", 1.5), ("2× (وضوح دو برابر)", 2.0), ("3×", 3.0)]

FORMAT_HINTS = {
    "mp4": "بهترین انتخاب برای اشتراک‌گذاری؛ روی همه‌جا پخش می‌شود.",
    "webm": "حجم کم؛ مناسب وب‌سایت‌ها.",
    "webm_alpha": "با پس‌زمینهٔ شفاف (برای وب). در HTML باید background شفاف باشد.",
    "mov_alpha": "شفاف و باکیفیت برای After Effects / Premiere / DaVinci؛ حجم زیاد.",
    "gif": "حداکثر 25 فریم بر ثانیه، رنگ محدود، بدون صدا؛ برای انیمیشن‌های کوتاه.",
    "png_seq": "هر فریم یک فایل PNG (با شفافیت) در یک پوشه.",
}

C_BG, C_CARD, C_BORDER = "#f3f4f8", "#ffffff", "#e2e5ee"
C_TEXT, C_MUTED, C_ACCENT = "#1f2430", "#6b7280", "#4f46e5"

def build_qss(arrow: str) -> str:
    return f"""
QWidget {{ color: {C_TEXT}; }}
QWidget#root, QWidget#panel {{ background: {C_BG}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cbd0e0; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QGroupBox {{ background: {C_CARD}; border: 1px solid {C_BORDER}; border-radius: 12px;
            margin-top: 0; padding: 38px 14px 14px 14px; font-weight: 700; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; padding: 11px 16px; color: #34385a; }}
QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QPushButton, QGroupBox QToolButton {{ font-weight: 400; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: #fbfbfd; border: 1px solid #d5d9e5; border-radius: 8px; padding: 5px 10px; min-height: 24px;
    selection-background-color: #c7d2fe; selection-color: {C_TEXT}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: #6366f1; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background: #eff0f5; color: #9aa0b4; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid #d5d9e5; outline: 0;
    selection-background-color: #e0e7ff; selection-color: {C_TEXT}; }}

QPushButton, QToolButton {{ background: #eef0f7; border: 1px solid #d5d9e5; border-radius: 8px; padding: 6px 14px; }}
QPushButton:hover, QToolButton:hover {{ background: #e3e6f3; }}
QPushButton:pressed, QToolButton:pressed {{ background: #d8dcee; }}
QPushButton:disabled, QToolButton:disabled {{ color: #a3a8bd; background: #f3f4f8; }}
QPushButton#primary {{ background: {C_ACCENT}; color: white; border: none; font-weight: 700;
    padding: 11px 30px; font-size: 12pt; }}
QPushButton#primary:hover {{ background: #4338ca; }}
QPushButton#primary:pressed {{ background: #3730a3; }}
QPushButton#primary:disabled {{ background: #b8b5ee; color: #f1f0ff; }}
QPushButton#danger {{ background: #fee2e2; color: #b91c1c; border: 1px solid #fecaca; font-weight: 700; padding: 11px 22px; }}
QPushButton#danger:hover {{ background: #fecaca; }}
QPushButton#danger:disabled {{ background: #f6eded; color: #d3a5a5; border-color: #f1dede; }}
QToolButton#link {{ background: transparent; border: none; color: {C_ACCENT}; padding: 2px 4px; }}
QToolButton#link:hover {{ text-decoration: underline; }}

QProgressBar {{ background: #e8eaf3; border: none; border-radius: 9px; min-height: 18px; max-height: 18px;
    text-align: center; color: #1f2430; font-size: 9pt; }}
QProgressBar::chunk {{ background: #6366f1; border-radius: 9px; }}

QSlider::groove:horizontal {{ height: 6px; background: #e1e4ef; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: #a5b4fc; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; background: {C_ACCENT}; }}

QCheckBox {{ spacing: 8px; }}
QPlainTextEdit {{ background: #0f172a; color: #cbd5e1; border: none; border-radius: 8px; padding: 6px;
    font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 9pt; }}

QLabel#title {{ font-size: 21pt; font-weight: 800; color: #1e1b4b; }}
QLabel#subtitle, QLabel#muted {{ color: {C_MUTED}; }}
QLabel#hint {{ color: {C_MUTED}; font-size: 9.5pt; }}
QLabel#summary {{ background: #eef2ff; color: #3730a3; border-radius: 8px; padding: 7px 10px; }}

QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; border: none; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 30px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 10px; height: 10px; }}
"""


def light_palette() -> QPalette:
    p = QPalette()
    for role, color in [
        (QPalette.ColorRole.Window, C_BG), (QPalette.ColorRole.WindowText, C_TEXT),
        (QPalette.ColorRole.Base, "#ffffff"), (QPalette.ColorRole.AlternateBase, C_BG),
        (QPalette.ColorRole.Text, C_TEXT), (QPalette.ColorRole.Button, "#eef0f7"),
        (QPalette.ColorRole.ButtonText, C_TEXT), (QPalette.ColorRole.Highlight, "#6366f1"),
        (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.ToolTipBase, "#1f2430"),
        (QPalette.ColorRole.ToolTipText, "#ffffff"), (QPalette.ColorRole.PlaceholderText, "#9aa0b4"),
    ]:
        p.setColor(role, QColor(color))
    return p


def make_arrow_png() -> str:
    """فلش کوچک کشوی ComboBox را می‌سازد و مسیرش را برای QSS برمی‌گرداند."""
    d = Path(tempfile.gettempdir()) / "html2video_ui"
    d.mkdir(parents=True, exist_ok=True)
    path = d / "arrow_down.png"
    pm = QPixmap(20, 20)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#6b7280"))
    p.drawPolygon(QPolygonF([QPointF(4, 7), QPointF(16, 7), QPointF(10, 14)]))
    p.end()
    pm.save(str(path), "PNG")
    return path.as_posix()


def make_icon() -> QIcon:
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(C_ACCENT))
    p.drawRoundedRect(8, 8, 240, 240, 56, 56)
    p.setBrush(QColor("white"))
    p.drawPolygon(QPolygonF([QPointF(102, 74), QPointF(102, 182), QPointF(192, 128)]))
    p.end()
    return QIcon(pm)


# ───────────────────────────── ابزارهای کوچک ─────────────────────────────
LRI, PDI = "\u2066", "\u2069"   # جداساز bidi: اعداد داخل متن راست‌به‌چپ وارونه نشوند


def fmt_time(sec: float) -> str:
    sec = max(0, int(round(sec)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def is_url(text: str) -> bool:
    return text.lower().startswith(("http://", "https://", "file://"))


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 1000):
        q = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not q.exists():
            return q
    return p


def reveal_in_folder(path: str) -> None:
    p = Path(path)
    try:
        if sys.platform.startswith("win"):
            if p.is_dir():
                os.startfile(str(p))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["explorer", "/select,", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)] if p.is_file() else ["open", str(p)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))
    except Exception:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))


# ───────────────────────────── کارگر پس‌زمینه ─────────────────────────────
class Job(QThread):
    progress = Signal(int, int, float)
    log = Signal(str)
    result = Signal(object)
    failed = Signal(str, bool)      # (پیام، آیا مرورگر پیدا نشده؟)
    canceled = Signal()

    def __init__(self, kind: str, settings: "E.RenderSettings", extra=None, parent=None):
        super().__init__(parent)
        self.kind, self.settings, self.extra = kind, settings, extra
        self.cancel_event = threading.Event()

    def run(self) -> None:
        last = [0.0]

        def prog(done: int, total: int, elapsed: float) -> None:
            now = time.monotonic()
            if done >= total or now - last[0] >= 0.05:
                last[0] = now
                self.progress.emit(done, total, elapsed)

        try:
            if self.kind == "render":
                self.result.emit(E.render(self.settings, prog, self.log.emit, self.cancel_event))
            elif self.kind == "preview":
                self.result.emit(E.preview_frame(self.settings, float(self.extra), self.log.emit))
            elif self.kind == "detect":
                self.result.emit(E.detect_duration(self.settings, self.log.emit))
            elif self.kind == "install":
                self.result.emit(self._install_browser())
        except E.Canceled:
            self.canceled.emit()
        except E.BrowserMissing as e:
            self.failed.emit(str(e), True)
        except E.EngineError as e:
            self.failed.emit(str(e), False)
        except Exception:
            self.failed.emit(traceback.format_exc(), False)

    def _install_browser(self) -> str:
        self.log.emit("در حال دانلود Chromium … (ممکن است چند دقیقه طول بکشد)")
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}  # type: ignore[attr-defined]
        proc = subprocess.Popen(E.install_browser_command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", **kw)
        for line in proc.stdout:  # type: ignore[union-attr]
            line = line.strip()
            if line:
                self.log.emit(line[:200])
            if self.cancel_event.is_set():
                proc.kill()
                raise E.Canceled()
        if proc.wait() != 0:
            raise E.EngineError("نصب Chromium ناموفق بود.\nاتصال اینترنت (یا VPN) را بررسی کنید، "
                                "یا Google Chrome / Microsoft Edge را نصب کنید؛ برنامه از آن‌ها هم استفاده می‌کند.")
        return "installed"


# ───────────────────────────── ویجت پیش‌نمایش ─────────────────────────────
class PreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pm: QPixmap | None = None
        self._checker = False
        self._msg = "برای دیدن پیش‌نمایش، دکمهٔ «نمایش این لحظه» را بزنید"
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_pixmap(self, pm: QPixmap, checker: bool = False) -> None:
        self._pm, self._checker = pm, checker
        self.update()

    def set_message(self, msg: str) -> None:
        self._pm, self._msg = None, msg
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 10, 10)
        p.setClipPath(clip)
        p.fillRect(r, QColor("#0f172a"))
        if self._pm is not None and not self._pm.isNull():
            pw, ph = self._pm.width(), self._pm.height()
            k = min(r.width() / pw, r.height() / ph)
            tw, th = pw * k, ph * k
            target = QRectF(r.center().x() - tw / 2, r.center().y() - th / 2, tw, th)
            if self._checker:
                p.save()
                p.setClipRect(target)
                size = 12
                y, row = target.top(), 0
                while y < target.bottom():
                    x, col = target.left(), 0
                    while x < target.right():
                        p.fillRect(QRectF(x, y, size, size), QColor("#d1d5db" if (row + col) % 2 else "#f3f4f6"))
                        x += size
                        col += 1
                    y += size
                    row += 1
                p.restore()
            p.drawPixmap(target, self._pm, QRectF(self._pm.rect()))
        else:
            p.setPen(QColor("#94a3b8"))
            flags = int(Qt.AlignmentFlag.AlignCenter.value) | int(Qt.TextFlag.TextWordWrap.value)
            p.drawText(r.adjusted(18, 10, -18, -10), flags, self._msg)
        p.end()


# ───────────────────────────── پنجرهٔ اصلی ─────────────────────────────
def ltr(widget: QWidget) -> QWidget:
    widget.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    return widget


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(make_icon())
        self.setAcceptDrops(True)
        self.resize(1080, 760)
        self.setMinimumSize(900, 620)

        self.qs = QSettings("html2video", "html2video")
        self.job: Job | None = None
        self.last_output = ""
        self.last_dir = str(Path.home())
        self.out_user_edited = False
        self._pending_install = False
        self._building = True

        self._build_ui()
        self._load_settings()
        self._building = False
        self._on_format_changed()
        self._update_summary()

    # ── ساخت رابط ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(12)

        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        sub = QLabel("موشن‌گرافیکی که با HTML / CSS / JavaScript ساخته‌اید را فریم‌به‌فریم و دقیق به ویدیو تبدیل کنید.")
        sub.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(sub)

        body = QHBoxLayout()
        body.setSpacing(14)
        root.addLayout(body, 1)

        # ستون تنظیمات (قابل اسکرول برای صفحه‌های کوچک)
        panel = QWidget()
        panel.setObjectName("panel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 6, 0)
        pv.setSpacing(12)
        pv.addWidget(self._group_source())
        pv.addWidget(self._group_size())
        pv.addWidget(self._group_format())
        pv.addWidget(self._group_advanced())
        pv.addStretch(1)
        self.settings_panel = panel
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body.addWidget(scroll, 11)

        # ستون پیش‌نمایش و پیشرفت
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self._group_preview(), 1)
        right.addWidget(self._group_run())
        body.addLayout(right, 9)

    def _group_source(self) -> QGroupBox:
        g = QGroupBox("منبع و خروجی")
        v = QVBoxLayout(g)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(QLabel("فایل HTML (یا آدرس صفحه)"))
        head.addStretch(1)
        sample = HERE / "sample_motion.html"
        if sample.exists():
            self.sample_btn = QToolButton()
            self.sample_btn.setObjectName("link")
            self.sample_btn.setText("امتحان با فایل نمونه")
            self.sample_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.sample_btn.clicked.connect(lambda: self.src_edit.setText(str(sample)))
            head.addWidget(self.sample_btn)
        v.addLayout(head)

        row = QHBoxLayout()
        self.src_edit = ltr(QLineEdit())
        self.src_edit.setPlaceholderText("C:\\path\\to\\motion.html   یا   https://…")
        self.src_btn = QPushButton("انتخاب فایل…")
        row.addWidget(self.src_edit, 1)
        row.addWidget(self.src_btn)
        v.addLayout(row)

        v.addWidget(QLabel("ذخیرهٔ ویدیو در"))
        row2 = QHBoxLayout()
        self.out_edit = ltr(QLineEdit())
        self.out_btn = QPushButton("تغییر…")
        row2.addWidget(self.out_edit, 1)
        row2.addWidget(self.out_btn)
        v.addLayout(row2)

        self.src_edit.textChanged.connect(self._on_source_changed)
        self.src_btn.clicked.connect(self._browse_source)
        self.out_edit.textEdited.connect(lambda _t: setattr(self, "out_user_edited", True))
        self.out_btn.clicked.connect(self._browse_output)
        return g

    def _group_size(self) -> QGroupBox:
        g = QGroupBox("اندازه و زمان")
        grid = QGridLayout(g)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for c in range(4):
            grid.setColumnStretch(c, 1)

        self.preset_combo = QComboBox()
        for name, w, h in PRESETS:
            self.preset_combo.addItem(name, (w, h))
        grid.addWidget(QLabel("اندازهٔ ویدیو"), 0, 0, 1, 4)
        grid.addWidget(self.preset_combo, 1, 0, 1, 4)

        self.w_spin, self.h_spin = ltr(QSpinBox()), ltr(QSpinBox())
        for sp in (self.w_spin, self.h_spin):
            sp.setRange(16, 7680)
            sp.setSingleStep(2)
            sp.setSuffix(" px")
        self.fps_combo = ltr(QComboBox())
        for f in FPS_CHOICES:
            self.fps_combo.addItem(str(f), f)
        self.dur_spin = ltr(QDoubleSpinBox())
        self.dur_spin.setRange(0.1, 3600)
        self.dur_spin.setDecimals(1)
        self.dur_spin.setSingleStep(0.5)
        self.dur_spin.setSuffix(" s")
        for col, (text, widget) in enumerate([("عرض", self.w_spin), ("ارتفاع", self.h_spin),
                                              ("نرخ فریم (fps)", self.fps_combo), ("مدت ویدیو", self.dur_spin)]):
            grid.addWidget(QLabel(text), 2, col)
            grid.addWidget(widget, 3, col)

        self.detect_btn = QPushButton("تشخیص خودکار مدت")
        self.detect_btn.setToolTip("صفحه را در پس‌زمینه اجرا می‌کند و پایان انیمیشن‌های CSS، تایمرها و GSAP را پیدا می‌کند.")
        grid.addWidget(self.detect_btn, 4, 0, 1, 4)

        self.summary = QLabel()
        self.summary.setObjectName("summary")
        self.summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.summary, 5, 0, 1, 4)

        self.preset_combo.currentIndexChanged.connect(self._on_preset)
        self.w_spin.valueChanged.connect(self._on_size_edited)
        self.h_spin.valueChanged.connect(self._on_size_edited)
        self.fps_combo.currentIndexChanged.connect(self._update_summary)
        self.dur_spin.valueChanged.connect(self._update_summary)
        self.detect_btn.clicked.connect(self._detect_duration)
        return g

    def _group_format(self) -> QGroupBox:
        g = QGroupBox("قالب و کیفیت")
        grid = QGridLayout(g)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for c in range(4):
            grid.setColumnStretch(c, 1)

        self.fmt_combo = QComboBox()
        for key, info in E.FORMATS.items():
            self.fmt_combo.addItem(info["label"], key)
        self.fmt_hint = QLabel()
        self.fmt_hint.setObjectName("hint")
        self.fmt_hint.setWordWrap(True)
        self.q_combo = QComboBox()
        self.q_combo.addItem("عالی", "high")
        self.q_combo.addItem("خوب", "medium")
        self.q_combo.addItem("کم‌حجم", "low")
        self.q_label = QLabel("کیفیت")
        grid.addWidget(QLabel("قالب خروجی"), 0, 0, 1, 3)
        grid.addWidget(self.q_label, 0, 3)
        grid.addWidget(self.fmt_combo, 1, 0, 1, 3)
        grid.addWidget(self.q_combo, 1, 3)
        grid.addWidget(self.fmt_hint, 2, 0, 1, 4)

        self.audio_label = QLabel("فایل صوتی / موسیقی (اختیاری)")
        arow = QHBoxLayout()
        self.audio_edit = ltr(QLineEdit())
        self.audio_edit.setPlaceholderText("mp3 / wav / m4a …")
        self.audio_btn = QPushButton("انتخاب…")
        self.audio_clear = QToolButton()
        self.audio_clear.setText("✕")
        self.audio_clear.setToolTip("حذف صدا")
        arow.addWidget(self.audio_edit, 1)
        arow.addWidget(self.audio_btn)
        arow.addWidget(self.audio_clear)
        grid.addWidget(self.audio_label, 3, 0, 1, 4)
        grid.addLayout(arow, 4, 0, 1, 4)

        self.fmt_combo.currentIndexChanged.connect(self._on_format_changed)
        self.audio_btn.clicked.connect(self._browse_audio)
        self.audio_clear.clicked.connect(lambda: self.audio_edit.clear())
        return g

    def _group_advanced(self) -> QGroupBox:
        g = QGroupBox("تنظیمات پیشرفته")
        g.setCheckable(True)
        g.setChecked(False)
        outer = QVBoxLayout(g)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for c in range(2):
            grid.setColumnStretch(c, 1)

        self.browser_combo = QComboBox()
        for key, label in E.BROWSER_LABELS.items():
            self.browser_combo.addItem(label, key)
        self.scale_combo = QComboBox()
        for label, val in SCALE_CHOICES:
            self.scale_combo.addItem(label, val)
        self.scale_combo.setToolTip("همان صفحه با وضوح بیشتر رندر می‌شود؛ مثلاً 1920×1080 با 2× یک ویدیوی 4K می‌دهد.")
        grid.addWidget(QLabel("مرورگر"), 0, 0)
        grid.addWidget(QLabel("ضریب وضوح"), 0, 1)
        grid.addWidget(self.browser_combo, 1, 0)
        grid.addWidget(self.scale_combo, 1, 1)

        self.wait_spin = ltr(QSpinBox())
        self.wait_spin.setRange(0, 30000)
        self.wait_spin.setSingleStep(250)
        self.wait_spin.setSuffix(" ms")
        self.wait_spin.setToolTip("صبر پس از بارگذاری صفحه، برای آماده شدن فونت‌ها و تصاویر.")
        grid.addWidget(QLabel("انتظار پس از بارگذاری صفحه"), 2, 0, 1, 2)
        grid.addWidget(self.wait_spin, 3, 0, 1, 2)

        self.sync_chk = QCheckBox("کنترل دقیق انیمیشن‌های CSS و Web Animations")
        self.sync_chk.setChecked(True)
        self.jpeg_chk = QCheckBox("عکس‌گیری سریع‌تر با JPEG (کیفیت کمی پایین‌تر)")
        self.slow_chk = QCheckBox("فشرده‌سازی بهتر (کندتر)")
        grid.addWidget(self.sync_chk, 4, 0, 1, 2)
        grid.addWidget(self.jpeg_chk, 5, 0, 1, 2)
        grid.addWidget(self.slow_chk, 6, 0, 1, 2)

        inner.setVisible(False)
        outer.addWidget(inner)
        g.toggled.connect(inner.setVisible)
        self.adv_group = g
        self.scale_combo.currentIndexChanged.connect(self._update_summary)
        return g

    def _group_preview(self) -> QGroupBox:
        g = QGroupBox("پیش‌نمایش")
        v = QVBoxLayout(g)
        v.setSpacing(8)
        self.preview = PreviewWidget()
        v.addWidget(self.preview, 1)

        row = QHBoxLayout()
        self.time_slider = ltr(QSlider(Qt.Orientation.Horizontal))
        self.time_slider.setRange(0, 50)
        self.time_label = ltr(QLabel("0.0 / 5.0 s"))
        self.time_label.setObjectName("muted")
        self.time_label.setMinimumWidth(90)
        row.addWidget(self.time_slider, 1)
        row.addWidget(self.time_label)
        v.addLayout(row)

        self.preview_btn = QPushButton("نمایش این لحظه")
        v.addWidget(self.preview_btn)
        self.time_slider.valueChanged.connect(self._update_time_label)
        self.preview_btn.clicked.connect(self._preview)
        return g

    def _group_run(self) -> QGroupBox:
        g = QGroupBox("تبدیل")
        v = QVBoxLayout(g)
        v.setSpacing(8)

        self.status = QLabel("آماده است.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        v.addWidget(self.status)
        v.addWidget(self.bar)

        row = QHBoxLayout()
        self.start_btn = QPushButton("شروع تبدیل به ویدیو")
        self.start_btn.setObjectName("primary")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn = QPushButton("لغو")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        row.addWidget(self.start_btn, 1)
        row.addWidget(self.cancel_btn)
        v.addLayout(row)

        self.result_row = QWidget()
        rr = QHBoxLayout(self.result_row)
        rr.setContentsMargins(0, 0, 0, 0)
        self.open_btn = QPushButton("نمایش در پوشه")
        self.play_btn = QPushButton("پخش ویدیو")
        rr.addWidget(self.open_btn)
        rr.addWidget(self.play_btn)
        self.result_row.setVisible(False)
        v.addWidget(self.result_row)

        self.log_toggle = QToolButton()
        self.log_toggle.setObjectName("link")
        self.log_toggle.setText("نمایش گزارش جزئیات ▾")
        self.log_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        v.addWidget(self.log_toggle, 0, Qt.AlignmentFlag.AlignRight)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        self.log_view.setFixedHeight(110)
        self.log_view.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.log_view.setVisible(False)
        v.addWidget(self.log_view)

        self.start_btn.clicked.connect(self._start)
        self.cancel_btn.clicked.connect(self._cancel)
        self.open_btn.clicked.connect(lambda: self.last_output and reveal_in_folder(self.last_output))
        self.play_btn.clicked.connect(self._play)
        self.log_toggle.clicked.connect(self._toggle_log)
        return g

    # ── تنظیمات ماندگار ──
    def _load_settings(self) -> None:
        q = self.qs

        def sel(combo: QComboBox, key: str, default) -> None:
            val = q.value(key, default)
            for i in range(combo.count()):
                if str(combo.itemData(i)) == str(val):
                    combo.setCurrentIndex(i)
                    return

        self.w_spin.setValue(int(q.value("width", 1920)))
        self.h_spin.setValue(int(q.value("height", 1080)))
        sel(self.fps_combo, "fps", 30)
        self.dur_spin.setValue(float(q.value("duration", 5.0)))
        sel(self.fmt_combo, "fmt", "mp4")
        sel(self.q_combo, "quality", "high")
        sel(self.browser_combo, "browser", "auto")
        sel(self.scale_combo, "scale", 1.0)
        self.wait_spin.setValue(int(q.value("load_wait", 500)))
        self.sync_chk.setChecked(q.value("sync_css", True, type=bool))
        self.jpeg_chk.setChecked(q.value("fast_jpeg", False, type=bool))
        self.slow_chk.setChecked(q.value("slow_encode", False, type=bool))
        self.last_dir = str(q.value("last_dir", str(Path.home())))
        self._sync_preset_combo()

    def _save_settings(self) -> None:
        q = self.qs
        q.setValue("width", self.w_spin.value())
        q.setValue("height", self.h_spin.value())
        q.setValue("fps", self.fps_combo.currentData())
        q.setValue("duration", self.dur_spin.value())
        q.setValue("fmt", self.fmt_combo.currentData())
        q.setValue("quality", self.q_combo.currentData())
        q.setValue("browser", self.browser_combo.currentData())
        q.setValue("scale", self.scale_combo.currentData())
        q.setValue("load_wait", self.wait_spin.value())
        q.setValue("sync_css", self.sync_chk.isChecked())
        q.setValue("fast_jpeg", self.jpeg_chk.isChecked())
        q.setValue("slow_encode", self.slow_chk.isChecked())
        q.setValue("last_dir", self.last_dir)

    def collect_settings(self) -> "E.RenderSettings":
        return E.RenderSettings(
            source=self.src_edit.text().strip().strip('"'),
            output=self.out_edit.text().strip().strip('"'),
            width=self.w_spin.value(), height=self.h_spin.value(),
            fps=int(self.fps_combo.currentData()), duration=float(self.dur_spin.value()),
            fmt=self.fmt_combo.currentData(), quality=self.q_combo.currentData(),
            slow_encode=self.slow_chk.isChecked(), scale=float(self.scale_combo.currentData()),
            audio=self.audio_edit.text().strip().strip('"'), browser=self.browser_combo.currentData(),
            fast_jpeg=self.jpeg_chk.isChecked(), sync_css=self.sync_chk.isChecked(),
            load_wait_ms=self.wait_spin.value())

    # ── واکنش به تغییرها ──
    def _sync_preset_combo(self) -> None:
        wh = (self.w_spin.value(), self.h_spin.value())
        idx = next((i for i, (_n, w, h) in enumerate(PRESETS) if (w, h) == wh), len(PRESETS) - 1)
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(idx)
        self.preset_combo.blockSignals(False)

    def _on_preset(self) -> None:
        w, h = self.preset_combo.currentData()
        if w and h:
            for sp, val in ((self.w_spin, w), (self.h_spin, h)):
                sp.blockSignals(True)
                sp.setValue(val)
                sp.blockSignals(False)
        self._update_summary()

    def _on_size_edited(self) -> None:
        self._sync_preset_combo()
        self._update_summary()

    def _update_summary(self) -> None:
        if getattr(self, "_building", False):
            return
        s = self.collect_settings()
        w, h = int(s.width * s.scale), int(s.height * s.scale)
        self.summary.setText(f"{s.total_frames} فریم  •  خروجی {LRI}{w}×{h}{PDI}  •  {fmt_time(s.duration)}")
        self.time_slider.setMaximum(max(1, int(round(s.duration * 10))))
        self._update_time_label()

    def _update_time_label(self) -> None:
        self.time_label.setText(f"{self.time_slider.value() / 10:.1f} / {self.dur_spin.value():.1f} s")

    def _on_format_changed(self) -> None:
        if getattr(self, "_building", False):
            return
        fmt = self.fmt_combo.currentData()
        info = E.FORMATS[fmt]
        self.fmt_hint.setText(FORMAT_HINTS.get(fmt, ""))
        has_audio = fmt in ("mp4", "webm", "webm_alpha", "mov_alpha")
        for w in (self.audio_label, self.audio_edit, self.audio_btn, self.audio_clear):
            w.setEnabled(has_audio)
        quality_matters = fmt in ("mp4", "webm", "webm_alpha")
        self.q_label.setEnabled(quality_matters)
        self.q_combo.setEnabled(quality_matters)
        self.slow_chk.setEnabled(quality_matters)
        self.jpeg_chk.setEnabled(not info["alpha"])
        self._refresh_output_name()

    def _on_source_changed(self) -> None:
        self._refresh_output_name()

    def _refresh_output_name(self) -> None:
        """نام پیشنهادی خروجی را کنار فایل HTML می‌سازد (مگر کاربر خودش نوشته باشد)."""
        fmt = self.fmt_combo.currentData()
        ext = E.FORMATS[fmt]["ext"]
        cur = self.out_edit.text().strip()
        if self.out_user_edited and cur:
            p = Path(cur)
            if ext and p.suffix.lower() in (".mp4", ".webm", ".mov", ".gif"):
                self.out_edit.setText(str(p.with_suffix(ext)))
            return
        src = self.src_edit.text().strip().strip('"')
        if not src:
            self.out_edit.clear()
            return
        base = Path(self.last_dir) / "output" if is_url(src) else Path(src).expanduser().with_suffix("")
        cand = unique_path(Path(str(base) + ext)) if ext else Path(str(base) + "_frames")
        self.out_edit.setText(str(cand))

    # ── انتخاب فایل‌ها ──
    def _browse_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "انتخاب فایل HTML", self.last_dir,
                                              "صفحهٔ وب (*.html *.htm);;همهٔ فایل‌ها (*)")
        if path:
            self.last_dir = str(Path(path).parent)
            self.out_user_edited = False
            self.src_edit.setText(path)

    def _browse_output(self) -> None:
        fmt = self.fmt_combo.currentData()
        ext = E.FORMATS[fmt]["ext"]
        start = self.out_edit.text().strip() or self.last_dir
        if not ext:
            path = QFileDialog.getExistingDirectory(self, "پوشهٔ ذخیرهٔ تصاویر", start)
        else:
            path, _ = QFileDialog.getSaveFileName(self, "ذخیرهٔ ویدیو", start, f"{fmt.upper()} (*{ext})")
            if path and not path.lower().endswith(ext):
                path += ext
        if path:
            self.out_user_edited = True
            self.out_edit.setText(path)

    def _browse_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "انتخاب فایل صوتی", self.last_dir,
                                              "صدا (*.mp3 *.wav *.m4a *.aac *.ogg *.flac);;همهٔ فایل‌ها (*)")
        if path:
            self.audio_edit.setText(path)

    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        urls = ev.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith((".html", ".htm")):
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:  # noqa: N802
        path = ev.mimeData().urls()[0].toLocalFile()
        self.out_user_edited = False
        self.src_edit.setText(path)

    # ── اجرای کارها ──
    def _busy(self) -> bool:
        return self.job is not None and self.job.isRunning()

    def _set_busy(self, busy: bool, kind: str = "") -> None:
        self.settings_panel.setEnabled(not busy)
        self.start_btn.setEnabled(not busy)
        self.preview_btn.setEnabled(not busy)
        self.time_slider.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        if busy:
            self.result_row.setVisible(False)

    def _say(self, text: str, color: str = C_TEXT) -> None:
        self.status.setText(f'<span style="color:{color}">{text}</span>')

    def _log(self, msg: str) -> None:
        self.log_view.appendPlainText(msg)

    def _toggle_log(self) -> None:
        show = not self.log_view.isVisible()
        self.log_view.setVisible(show)
        self.log_toggle.setText("پنهان کردن گزارش ▴" if show else "نمایش گزارش جزئیات ▾")

    def _run_job(self, kind: str, settings, extra=None) -> None:
        job = Job(kind, settings, extra, self)
        self.job = job
        job.log.connect(self._log)
        job.progress.connect(self._on_progress)
        job.result.connect(lambda r, k=kind: self._on_result(k, r))
        job.failed.connect(lambda m, missing, k=kind: self._on_failed(k, m, missing))
        job.canceled.connect(lambda k=kind: self._on_canceled(k))
        job.finished.connect(self._on_job_finished)
        self._set_busy(True, kind)
        job.start()

    def _on_job_finished(self) -> None:
        job, self.job = self.job, None
        if job is not None:
            job.deleteLater()
        self._set_busy(False)
        if self.bar.maximum() == 0:           # نوار نامعین (حالت نصب مرورگر) را به حالت عادی برمی‌گردانیم
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
        if self._pending_install:
            self._pending_install = False
            self._say("در حال دانلود و نصب Chromium … (چند دقیقه صبر کنید)", C_MUTED)
            self.bar.setRange(0, 0)
            self._run_job("install", self.collect_settings())

    def _cancel(self) -> None:
        if self._busy():
            self.job.cancel_event.set()
            self.cancel_btn.setEnabled(False)
            self._say("در حال لغو…", C_MUTED)

    # شروع تبدیل
    def _start(self) -> None:
        s = self.collect_settings()
        if not s.source:
            return self._warn("ابتدا فایل HTML را انتخاب کنید (یا آن را روی پنجره بکشید و رها کنید).")
        if not is_url(s.source) and not Path(s.source).expanduser().is_file():
            return self._warn(f"فایل پیدا نشد:\n{s.source}")
        if not s.output:
            return self._warn("مسیر ذخیرهٔ خروجی را مشخص کنید.")
        if s.audio and not Path(s.audio).is_file():
            return self._warn(f"فایل صوتی پیدا نشد:\n{s.audio}")
        out = Path(s.output)
        if s.fmt == "png_seq":
            if out.is_dir() and any(out.iterdir()):
                if not self._ask("این پوشه خالی نیست؛ فریم‌های هم‌نام جایگزین می‌شوند. ادامه می‌دهید؟"):
                    return
        elif out.exists():
            if not self._ask(f"فایل زیر از قبل وجود دارد. جایگزین شود؟\n{out}"):
                return
        self.last_output = ""
        self.bar.setRange(0, max(1, s.total_frames))
        self.bar.setValue(0)
        self._say("در حال باز کردن صفحه در مرورگر…", C_MUTED)
        self._log("────────────")
        self._run_job("render", s)

    def _on_progress(self, done: int, total: int, elapsed: float) -> None:
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        if done >= total:
            self._say("در حال نهایی‌سازی ویدیو…", C_MUTED)
            return
        rate = done / elapsed if elapsed > 0 else 0
        eta = (total - done) / rate if rate > 0 else 0
        self._say(f"ضبط فریم {done} از {total}  •  باقی‌مانده حدود {fmt_time(eta)}  •  {rate:.1f} فریم در ثانیه", C_TEXT)

    def _on_result(self, kind: str, res) -> None:
        if kind == "render":
            self.last_output = str(res)
            p = Path(self.last_output)
            if p.is_dir():
                detail = f"{len(list(p.glob('*.png')))} تصویر در پوشه"
            else:
                detail = f"{p.stat().st_size / 1024 / 1024:.1f} مگابایت"
            self.bar.setValue(self.bar.maximum())
            self._say(f"✓ تمام شد — {detail}"
                      f"<div dir='ltr' style='color:{C_MUTED}'>{html.escape(str(p))}</div>", "#15803d")
            self.play_btn.setVisible(not p.is_dir())
            self.result_row.setVisible(True)
            self.last_dir = str(p.parent)
        elif kind == "preview":
            pm = QPixmap()
            pm.loadFromData(res)
            self.preview.set_pixmap(pm, checker=E.FORMATS[self.fmt_combo.currentData()]["alpha"])
            self._say("پیش‌نمایش آماده است.", C_MUTED)
        elif kind == "detect":
            self._on_detected(res)
        elif kind == "install":
            self._say("✓ Chromium نصب شد. دوباره روی «شروع تبدیل» بزنید.", "#15803d")

    def _on_detected(self, r: dict) -> None:
        notes = []
        if r.get("seconds"):
            self.dur_spin.setValue(float(r["seconds"]))
            notes.append(f"✓ مدت تشخیص‌داده‌شده: {r['seconds']} ثانیه.")
            if r.get("raf") or r.get("intervals"):
                notes.append("این صفحه انیمیشن پیوسته (JavaScript) هم دارد؛ اگر لازم است مدت را دستی اصلاح کنید.")
        elif r.get("endless"):
            notes.append("این صفحه انیمیشنِ بی‌پایان (حلقه) دارد؛ مدت مورد نظر را خودتان وارد کنید.")
        else:
            notes.append("پایان مشخصی پیدا نشد (احتمالاً انیمیشن با JavaScript کنترل می‌شود). مدت را دستی وارد کنید.")
        self._say("<br>".join(notes), "#15803d" if r.get("seconds") else "#b45309")

    def _on_failed(self, kind: str, msg: str, browser_missing: bool) -> None:
        self._say("✗ انجام نشد.", "#b91c1c")
        self._log(msg)
        if browser_missing:
            ans = QMessageBox.question(
                self, APP_TITLE,
                msg + "\n\nمی‌خواهید همین الان Chromium دانلود و نصب شود؟ (حدود 150 مگابایت، نیاز به اینترنت)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ans == QMessageBox.StandardButton.Yes:
                self._pending_install = True
            return
        box = QMessageBox(QMessageBox.Icon.Critical, APP_TITLE, msg.strip().splitlines()[0] if msg.strip() else "خطا", parent=self)
        if len(msg.strip().splitlines()) > 1:
            box.setDetailedText(msg)
        box.exec()

    def _on_canceled(self, kind: str) -> None:
        self.bar.setValue(0)
        self._say("لغو شد.", C_MUTED)

    # ── پیش‌نمایش و تشخیص مدت ──
    def _preview(self) -> None:
        s = self.collect_settings()
        if not s.source:
            return self._warn("ابتدا فایل HTML را انتخاب کنید.")
        if not is_url(s.source) and not Path(s.source).expanduser().is_file():
            return self._warn(f"فایل پیدا نشد:\n{s.source}")
        self._say("در حال ساخت پیش‌نمایش…", C_MUTED)
        self._run_job("preview", s, self.time_slider.value() / 10)

    def _detect_duration(self) -> None:
        s = self.collect_settings()
        if not s.source:
            return self._warn("ابتدا فایل HTML را انتخاب کنید.")
        if not is_url(s.source) and not Path(s.source).expanduser().is_file():
            return self._warn(f"فایل پیدا نشد:\n{s.source}")
        self._say("در حال بررسی انیمیشن‌های صفحه…", C_MUTED)
        self._run_job("detect", s)

    def _play(self) -> None:
        if self.last_output:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_output))

    # ── پیام‌ها ──
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, APP_TITLE, text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, APP_TITLE, text,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                                    ) == QMessageBox.StandardButton.Yes

    def closeEvent(self, ev) -> None:  # noqa: N802
        if self._busy():
            if not self._ask("یک عملیات در حال انجام است. لغو شود و برنامه بسته شود؟"):
                ev.ignore()
                return
            self.job.cancel_event.set()
            self.job.wait(15000)
        self._save_settings()
        ev.accept()


def create_app() -> "QApplication":
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    font = QFont()
    font.setFamilies(["Vazirmatn", "Segoe UI", "Tahoma", "Noto Sans Arabic", "DejaVu Sans"])
    font.setPointSizeF(10.5)
    app.setFont(font)
    app.setPalette(light_palette())
    app.setStyleSheet(build_qss(make_arrow_png()))
    return app


def main() -> int:
    app = create_app()
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
