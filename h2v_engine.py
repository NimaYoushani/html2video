#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
h2v_engine.py — موتور تبدیل HTML (CSS / JavaScript / SVG) به ویدیو

روش کار:
  ۱. صفحه در مرورگر بدون‌سر (Playwright) باز می‌شود.
  ۲. یک «ساعت مجازی» به صفحه تزریق می‌شود تا زمان صفحه فقط با فرمان ما جلو برود
     (setTimeout، setInterval، requestAnimationFrame، Date، performance.now،
     انیمیشن‌های CSS / Web Animations و SVG-SMIL همه با این ساعت هماهنگ‌اند).
  ۳. برای هر فریم زمان را جلو می‌بریم، عکس می‌گیریم و مستقیم به FFmpeg می‌فرستیم.
     در نتیجه خروجی کاملاً روان و دقیق است، حتی اگر رندر کند باشد.

استفادهٔ مستقیم از خط فرمان:
  python h2v_engine.py motion.html -o out.mp4 --fps 30 --duration 5
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

try:  # در رابط گرافیکی، نبودن playwright را با پیام مناسب نشان می‌دهیم
    from playwright.sync_api import TimeoutError as PWTimeout
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None  # type: ignore
    PWTimeout = Exception  # type: ignore


# ───────────────────────────── خطاها ─────────────────────────────
class EngineError(Exception):
    """خطای قابل‌نمایش به کاربر."""


class BrowserMissing(EngineError):
    """هیچ مرورگر سازگاری پیدا نشد."""


class Canceled(Exception):
    """کاربر عملیات را لغو کرد."""


# ───────────────────────────── تنظیمات ─────────────────────────────
FORMATS = {
    "mp4": {"label": "MP4 — H.264 (سازگار با همه‌جا)", "ext": ".mp4", "alpha": False},
    "webm": {"label": "WebM — VP9", "ext": ".webm", "alpha": False},
    "webm_alpha": {"label": "WebM — VP9 با پس‌زمینهٔ شفاف", "ext": ".webm", "alpha": True},
    "mov_alpha": {"label": "MOV — ProRes 4444 با پس‌زمینهٔ شفاف", "ext": ".mov", "alpha": True},
    "gif": {"label": "GIF متحرک", "ext": ".gif", "alpha": False},
    "png_seq": {"label": "دنبالهٔ تصاویر PNG (یک پوشه)", "ext": "", "alpha": True},
}

QUALITY_LABELS = {"high": "عالی", "medium": "خوب", "low": "کم‌حجم"}
_CRF_H264 = {"high": 16, "medium": 20, "low": 25}
_CRF_VP9 = {"high": 24, "medium": 31, "low": 37}

BROWSER_LABELS = {
    "auto": "خودکار",
    "chromium": "Chromium (Playwright)",
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
}
_BROWSER_ORDER = {
    "auto": [("Chromium", None), ("Google Chrome", "chrome"), ("Microsoft Edge", "msedge")],
    "chromium": [("Chromium", None)],
    "chrome": [("Google Chrome", "chrome")],
    "edge": [("Microsoft Edge", "msedge")],
}
_LAUNCH_ARGS = [
    "--allow-file-access-from-files",
    "--autoplay-policy=no-user-gesture-required",
    "--hide-scrollbars",
    "--font-render-hinting=none",
    "--force-color-profile=srgb",
]


@dataclass
class RenderSettings:
    source: str = ""              # مسیر فایل HTML یا آدرس http(s)
    output: str = ""              # فایل خروجی (یا پوشه برای دنبالهٔ PNG)
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration: float = 5.0         # ثانیه
    fmt: str = "mp4"
    quality: str = "high"         # high / medium / low
    slow_encode: bool = False     # فشرده‌سازی بهتر ولی کندتر
    scale: float = 1.0            # ضریب پیکسل (۲ = خروجی دو برابر وضوح)
    audio: str = ""               # فایل صوتی اختیاری
    browser: str = "auto"
    fast_jpeg: bool = False       # عکس‌گیری JPEG برای سرعت بیشتر
    sync_css: bool = True         # کنترل انیمیشن‌های CSS / Web Animations
    tick_hz: int = 60             # نرخ داخلی صفحه برای requestAnimationFrame
    load_wait_ms: int = 500       # صبر واقعی بعد از بارگذاری (فونت و تصویر)

    @property
    def is_alpha(self) -> bool:
        return bool(FORMATS[self.fmt]["alpha"])

    @property
    def total_frames(self) -> int:
        return max(1, int(round(self.duration * self.fps)))


ProgressCb = Callable[[int, int, float], None]   # (انجام‌شده، کل، ثانیهٔ سپری‌شده)
LogCb = Callable[[str], None]


# ───────────────────────────── ساعت مجازی (جاوااسکریپت) ─────────────────────────────
CLOCK_JS = r"""
(() => {
  'use strict';
  if (window.top !== window || window.__h2v) return;
  const cfg = window.__H2V_CFG || {};
  const RealDate = Date;
  const baseEpoch = RealDate.now();
  const vt = { now: 0, id: 1, timers: new Map(), rafs: [], started: false,
               inTimer: false, lastOneShot: 0, maxEnd: 0 };
  const animStart = new WeakMap();
  const err = (e) => { try { console.error('[h2v]', (e && e.stack) || e); } catch (_) {} };
  const flush = async () => { for (let i = 0; i < 30; i++) await Promise.resolve(); };

  // انیمیشن‌های CSS از همان لحظهٔ اول متوقف می‌شوند تا زمان واقعی روی آن‌ها اثر نگذارد
  if (cfg.syncCss !== false) {
    const css = '*,*::before,*::after{animation-play-state:paused !important}';
    const addStyle = () => {
      if (!document.documentElement) return false;
      const st = document.createElement('style');
      st.id = '__h2v_style'; st.textContent = css;
      document.documentElement.appendChild(st);
      return true;
    };
    if (!addStyle()) {
      const mo = new MutationObserver(() => { if (addStyle()) mo.disconnect(); });
      mo.observe(document, { childList: true });
    }
  }

  // ── تایمرها و فریم‌ها
  const mkTimer = (fn, delay, args, repeat) => {
    if (typeof fn === 'string') { const code = fn; fn = () => (0, eval)(code); }
    delay = Math.max(0, Number(delay) || 0);
    if ((vt.inTimer || repeat) && delay < 1) delay = 1;
    const id = vt.id++;
    vt.timers.set(id, { id, fn, args, due: vt.now + delay, every: repeat ? delay : 0, seq: id });
    return id;
  };
  window.setTimeout = (fn, d, ...a) => mkTimer(fn, d, a, false);
  window.setInterval = (fn, d, ...a) => mkTimer(fn, d, a, true);
  window.clearTimeout = window.clearInterval = (id) => { vt.timers.delete(id); };
  window.requestAnimationFrame = (cb) => { const id = vt.id++; vt.rafs.push({ id, cb }); return id; };
  window.cancelAnimationFrame = (id) => { vt.rafs = vt.rafs.filter((r) => r.id !== id); };
  window.requestIdleCallback = (cb) =>
    mkTimer(() => cb({ didTimeout: false, timeRemaining: () => 50 }), 1, [], false);
  window.cancelIdleCallback = window.clearTimeout;

  // ── زمان
  performance.now = () => vt.now;
  function VDate(...args) {
    if (!new.target) return new RealDate(baseEpoch + vt.now).toString();
    return args.length === 0 ? new RealDate(baseEpoch + vt.now) : new RealDate(...args);
  }
  VDate.prototype = RealDate.prototype;
  VDate.now = () => baseEpoch + vt.now;
  VDate.parse = RealDate.parse;
  VDate.UTC = RealDate.UTC;
  window.Date = VDate;
  try { Object.defineProperty(document.timeline, 'currentTime', { get: () => vt.now, configurable: true }); } catch (_) {}

  // ── هماهنگ‌سازی انیمیشن‌های CSS و Web Animations با ساعت مجازی
  const syncAnims = (now) => {
    if (cfg.syncCss === false) return;
    let list = [];
    try { list = document.getAnimations(); } catch (_) { return; }
    for (const a of list) {
      try {
        let s = animStart.get(a);
        if (s === undefined) { s = now; animStart.set(a, s); a.pause(); }
        a.currentTime = (now - s) * (a.playbackRate || 1);
        const t = a.effect && a.effect.getComputedTiming();
        if (t && isFinite(t.endTime)) vt.maxEnd = Math.max(vt.maxEnd, s + t.endTime);
      } catch (_) {}
    }
  };
  const syncSvg = (now) => {
    if (!document.querySelector('animate,animateTransform,animateMotion,set')) return;
    for (const s of document.querySelectorAll('svg')) {
      try { s.pauseAnimations(); s.setCurrentTime(now / 1000); } catch (_) {}
    }
  };

  // ── پیش‌بردن زمان
  const runTimers = async (target) => {
    for (let guard = 0; guard < 500000; guard++) {
      let next = null;
      for (const t of vt.timers.values()) {
        if (t.due <= target && (!next || t.due < next.due || (t.due === next.due && t.seq < next.seq))) next = t;
      }
      if (!next) return;
      vt.now = Math.max(vt.now, next.due);
      if (next.every) { next.due += next.every; next.seq = vt.id++; }
      else { vt.timers.delete(next.id); vt.lastOneShot = Math.max(vt.lastOneShot, vt.now); }
      vt.inTimer = true;
      try { next.fn(...next.args); } catch (e) { err(e); }
      vt.inTimer = false;
      await flush();
      syncAnims(vt.now);
    }
    throw new Error('تعداد تایمرها بیش از حد است (حلقهٔ بی‌پایان؟)');
  };
  const runRafs = async () => {
    const list = vt.rafs; vt.rafs = [];
    for (const r of list) { try { r.cb(vt.now); } catch (e) { err(e); } }
    await flush();
  };
  const advanceTo = async (target) => {
    const tick = 1000 / (cfg.tickHz || 60);
    if (!vt.started) {
      vt.started = true;
      await runTimers(0); syncAnims(0); await runRafs(); syncAnims(0);
    }
    while (vt.now < target) {
      let nxt = vt.now + tick;
      if (nxt > target - 1e-6) nxt = target;   // به هدف می‌چسبیم تا خطای اعشاری تایمرها را جا نیندازد
      await runTimers(nxt);
      vt.now = nxt;
      await runRafs();
      syncAnims(vt.now);
    }
    syncSvg(vt.now);
  };

  window.__h2v = {
    step: advanceTo,
    now: () => vt.now,
    seek: async (target, frameMs) => {
      await advanceTo(0);
      for (let t = frameMs; t < target - 1e-6; t += frameMs) await advanceTo(t);
      await advanceTo(target);
    },
    detect: async (maxMs, stepMs) => {
      // GSAP: انیمیشن‌های تمام‌شده از تایم‌لاین سراسری حذف می‌شوند، پس در هر گام نمونه می‌گیریم.
      // انیمیشن‌های بی‌پایان (repeat:-1) نادیده گرفته می‌شوند.
      let gsapEnd = 0;
      const probe = () => {
        try {
          const g = window.gsap;
          if (!g || !g.globalTimeline) return;
          for (const c of g.globalTimeline.getChildren(false, true, true)) {
            let rep = 0; try { rep = c.repeat(); } catch (_) {}
            if (rep === -1) continue;
            const e = c.endTime(true);
            if (isFinite(e) && e < 1e5) gsapEnd = Math.max(gsapEnd, e * 1000);
          }
        } catch (_) {}
      };
      await advanceTo(0); probe();
      for (let t = stepMs; t <= maxMs; t += stepMs) { await advanceTo(t); probe(); }
      const pending = [...vt.timers.values()];
      return { end: Math.max(vt.maxEnd, vt.lastOneShot, gsapEnd), raf: vt.rafs.length > 0,
               intervals: pending.filter((x) => x.every).length,
               oneShots: pending.filter((x) => !x.every).length,
               gsap: gsapEnd > 0 };
    },
  };
})();
"""


# ───────────────────────────── ابزارهای کمکی ─────────────────────────────
def find_ffmpeg() -> str:
    env = os.environ.get("FFMPEG_BINARY")
    if env and Path(env).exists():
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise EngineError(
        "FFmpeg پیدا نشد.\n"
        "راه آسان: در ترمینال بنویسید  pip install imageio-ffmpeg\n"
        "یا FFmpeg را نصب کنید و در PATH قرار دهید (ffmpeg.org)."
    )


def source_to_url(source: str) -> str:
    src = (source or "").strip().strip('"')
    if not src:
        raise EngineError("فایل HTML یا آدرس صفحه مشخص نشده است.")
    if src.lower().startswith(("http://", "https://", "file://")):
        return src
    p = Path(src).expanduser()
    if not p.exists():
        raise EngineError(f"فایل پیدا نشد:\n{src}")
    return p.resolve().as_uri()


def install_browser_command() -> list[str]:
    """دستور نصب Chromium برای Playwright."""
    return [sys.executable, "-m", "playwright", "install", "chromium"]


def _launch(p, pref: str, log: LogCb):
    last: Optional[Exception] = None
    for name, channel in _BROWSER_ORDER.get(pref, _BROWSER_ORDER["auto"]):
        try:
            kw = {"headless": True, "args": _LAUNCH_ARGS}
            if channel:
                kw["channel"] = channel
            browser = p.chromium.launch(**kw)
            log(f"مرورگر: {name}")
            return browser
        except Exception as e:  # نبودن مرورگر یا خطای اجرا
            last = e
    raise BrowserMissing(
        "هیچ مرورگر سازگاری پیدا نشد.\n"
        "Google Chrome یا Microsoft Edge را نصب کنید، یا Chromium را با دستور زیر دانلود کنید:\n"
        "python -m playwright install chromium\n\n"
        f"جزئیات: {str(last).splitlines()[0] if last else ''}"
    )


def _require_playwright():
    if sync_playwright is None:
        raise EngineError("کتابخانهٔ playwright نصب نیست.\nدستور نصب:  pip install playwright")


def _open_page(browser, s: RenderSettings, log: LogCb):
    ctx = browser.new_context(
        viewport={"width": int(s.width), "height": int(s.height)},
        device_scale_factor=float(s.scale),
    )
    page = ctx.new_page()
    cfg = {"syncCss": bool(s.sync_css), "tickHz": int(s.tick_hz)}
    page.add_init_script("window.__H2V_CFG = " + json.dumps(cfg) + ";\n" + CLOCK_JS)

    failed = {"n": 0}

    def on_failed(req):
        failed["n"] += 1
        if failed["n"] <= 8:
            log(f"[بارگذاری ناموفق] {req.url[:140]}")

    if s.sync_css:
        # زمان واقعی را برای انیمیشن‌ها/ترنزیشن‌ها صفر می‌کنیم تا چیزی (مثلاً ترنزیشنِ شروعِ بارگذاری)
        # پیش از شروع ضبط تمام نشود؛ بعد خودمان با ساعت مجازی جلو می‌بریم.
        try:
            cdp = ctx.new_cdp_session(page)
            cdp.send("Animation.enable")
            cdp.send("Animation.setPlaybackRate", {"playbackRate": 0})
        except Exception as e:  # در مرورگرهای قدیمی ممکن است در دسترس نباشد
            log(f"هشدار: توقف انیمیشن‌های زمان‌واقعی ممکن نشد ({str(e)[:80]})")

    page.on("pageerror", lambda e: log(f"[خطای صفحه] {str(e)[:300]}"))
    page.on("console", lambda m: log(f"[console] {m.text[:300]}") if m.type == "error" else None)
    page.on("requestfailed", on_failed)

    url = source_to_url(s.source)
    try:
        page.goto(url, wait_until="load", timeout=30000)
    except PWTimeout:
        log("هشدار: بارگذاری کامل صفحه بیش از ۳۰ ثانیه طول کشید؛ با همین وضعیت ادامه می‌دهیم.")
    try:
        page.wait_for_load_state("networkidle", timeout=6000)
    except PWTimeout:
        pass
    page.evaluate("document.fonts ? document.fonts.ready.then(() => true) : true")
    page.evaluate(
        "Promise.all(Array.from(document.images).map(i => i.decode ? i.decode().catch(() => {}) : null))"
        ".then(() => true)"
    )
    if s.load_wait_ms > 0:
        page.wait_for_timeout(int(s.load_wait_ms))
    if not page.evaluate("!!window.__h2v"):
        raise EngineError("ساعت مجازی در صفحه فعال نشد (صفحه ممکن است درون iframe یا نامعتبر باشد).")
    return ctx, page


def _vf(pix: str) -> str:
    # ابعاد زوج + ماتریس رنگ BT.709 تا رنگ‌ها با مرورگر یکسان بمانند
    return f"crop=trunc(iw/2)*2:trunc(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv,format={pix}"


_COLOR_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def build_ffmpeg_cmd(ffmpeg: str, s: RenderSettings, in_codec: str) -> list[str]:
    q = s.quality if s.quality in _CRF_H264 else "high"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats", "-y",
           "-f", "image2pipe", "-framerate", str(s.fps), "-c:v", in_codec, "-i", "pipe:0"]
    has_audio = bool(s.audio) and s.fmt in ("mp4", "webm", "webm_alpha", "mov_alpha")
    if has_audio:
        cmd += ["-i", s.audio, "-map", "0:v:0", "-map", "1:a:0"]

    if s.fmt == "mp4":
        cmd += ["-vf", _vf("yuv420p"), "-c:v", "libx264",
                "-preset", "slow" if s.slow_encode else "veryfast",
                "-crf", str(_CRF_H264[q]), *_COLOR_TAGS, "-color_range", "tv",
                "-movflags", "+faststart"]
        audio_codec = ["-c:a", "aac", "-b:a", "192k"]
    elif s.fmt in ("webm", "webm_alpha"):
        alpha = s.fmt == "webm_alpha"
        cmd += ["-vf", _vf("yuva420p" if alpha else "yuv420p"), "-c:v", "libvpx-vp9",
                "-b:v", "0", "-crf", str(_CRF_VP9[q]), "-row-mt", "1",
                "-cpu-used", "2" if s.slow_encode else "4", *_COLOR_TAGS]
        if alpha:
            cmd += ["-auto-alt-ref", "0", "-metadata:s:v:0", "alpha_mode=1"]
        audio_codec = ["-c:a", "libopus", "-b:a", "128k"]
    elif s.fmt == "mov_alpha":
        cmd += ["-vf", _vf("yuva444p10le"), "-c:v", "prores_ks", "-profile:v", "4444",
                "-vendor", "apl0", *_COLOR_TAGS]
        audio_codec = ["-c:a", "pcm_s16le"]
    elif s.fmt == "gif":
        g = min(int(s.fps), 25)
        cmd += ["-vf", f"fps={g},split[a][b];[a]palettegen=stats_mode=diff[p];"
                       "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle",
                "-loop", "0"]
        audio_codec = []
    else:
        raise EngineError(f"قالب نامعتبر: {s.fmt}")

    if has_audio:
        cmd += audio_codec + ["-af", "apad", "-shortest", "-t", f"{s.total_frames / s.fps:.3f}"]
    cmd.append(s.output)
    return cmd


_ENCODER_CACHE: dict[str, str] = {}


def check_ffmpeg_support(ffmpeg: str, fmt: str, with_audio: bool = False) -> None:
    """مطمئن می‌شود FFmpeg موجود، رمزگذار لازم برای قالب انتخابی را دارد."""
    need = {"mp4": ["libx264"], "webm": ["libvpx-vp9"], "webm_alpha": ["libvpx-vp9"],
            "mov_alpha": ["prores_ks"], "gif": ["gif"], "png_seq": []}.get(fmt, [])
    if with_audio:
        need += {"mp4": ["aac"], "webm": ["libopus"], "webm_alpha": ["libopus"]}.get(fmt, [])
    if not need:
        return
    if ffmpeg not in _ENCODER_CACHE:
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}  # type: ignore[attr-defined]
        try:
            _ENCODER_CACHE[ffmpeg] = subprocess.run(
                [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                timeout=30, **kw).stdout
        except Exception as e:
            raise EngineError(f"اجرای FFmpeg ممکن نشد:\n{ffmpeg}\n{e}")
    listing = _ENCODER_CACHE[ffmpeg]
    missing = [n for n in need if f" {n} " not in listing]
    if missing:
        raise EngineError(
            "این نسخه از FFmpeg از رمزگذار لازم پشتیبانی نمی‌کند: " + "، ".join(missing) + "\n"
            "یک نسخهٔ کامل FFmpeg نصب کنید (ffmpeg.org) یا قالب دیگری را انتخاب کنید (مثلاً MP4).")


def _spawn(cmd: list[str]):
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, **kw)
    tail: deque[str] = deque(maxlen=40)

    def drain():
        for line in iter(proc.stderr.readline, b""):  # type: ignore[union-attr]
            tail.append(line.decode("utf-8", "replace").rstrip())

    th = threading.Thread(target=drain, daemon=True)
    th.start()
    return proc, tail, th


# ───────────────────────────── عملیات اصلی ─────────────────────────────
def render(s: RenderSettings, progress: Optional[ProgressCb] = None, log: Optional[LogCb] = None,
           cancel: Optional[threading.Event] = None) -> str:
    """صفحه را فریم‌به‌فریم ضبط می‌کند و خروجی را می‌سازد؛ مسیر خروجی را برمی‌گرداند."""
    log = log or (lambda m: None)
    progress = progress or (lambda a, b, c: None)
    _require_playwright()
    if s.fmt not in FORMATS:
        raise EngineError(f"قالب نامعتبر: {s.fmt}")
    if not s.output:
        raise EngineError("مسیر فایل خروجی مشخص نشده است.")
    total = s.total_frames
    seq = s.fmt == "png_seq"
    out = Path(s.output)
    alpha = s.is_alpha
    use_jpeg = s.fast_jpeg and not alpha and not seq
    shot = {"type": "jpeg", "quality": 95} if use_jpeg else {"type": "png", "omit_background": alpha}

    if s.audio and not Path(s.audio).is_file():
        raise EngineError(f"فایل صوتی پیدا نشد:\n{s.audio}")
    if s.audio and s.fmt in ("gif", "png_seq"):
        log("توجه: این قالب صدا ندارد؛ فایل صوتی نادیده گرفته شد.")
        s = RenderSettings(**{**s.__dict__, "audio": ""})
    ffmpeg = None if seq else find_ffmpeg()
    if ffmpeg:
        check_ffmpeg_support(ffmpeg, s.fmt, bool(s.audio))
    if seq:
        if out.exists() and not out.is_dir():
            raise EngineError(f"برای دنبالهٔ تصاویر باید یک پوشه انتخاب شود، ولی این یک فایل است:\n{out}")
        out.mkdir(parents=True, exist_ok=True)
    else:
        if out.is_dir():
            raise EngineError(f"مسیر خروجی یک پوشه است؛ نام فایل را هم بنویسید:\n{out}")
        out.parent.mkdir(parents=True, exist_ok=True)

    log(f"شروع: {total} فریم، {s.width}×{s.height}، {s.fps} فریم بر ثانیه")
    t0 = time.time()
    proc = tail = th = None
    with sync_playwright() as p:
        browser = _launch(p, s.browser, log)
        try:
            ctx, page = _open_page(browser, s, log)
            if not seq:
                cmd = build_ffmpeg_cmd(ffmpeg, s, "mjpeg" if use_jpeg else "png")
                proc, tail, th = _spawn(cmd)
            t_start = time.time()
            for i in range(total):
                if cancel is not None and cancel.is_set():
                    raise Canceled()
                page.evaluate("t => window.__h2v.step(t)", i * 1000.0 / s.fps)
                data = page.screenshot(**shot)
                if seq:
                    (out / f"frame_{i:05d}.png").write_bytes(data)
                else:
                    try:
                        proc.stdin.write(data)  # type: ignore[union-attr]
                    except (BrokenPipeError, OSError):
                        proc.wait()
                        th.join(timeout=2)
                        raise EngineError("FFmpeg متوقف شد:\n" + "\n".join(tail))  # type: ignore[arg-type]
                progress(i + 1, total, time.time() - t_start)
            if proc is not None:
                proc.stdin.close()  # type: ignore[union-attr]
                rc = proc.wait()
                th.join(timeout=5)
                if rc != 0:
                    raise EngineError("FFmpeg خطا داد:\n" + "\n".join(tail))  # type: ignore[arg-type]
        except BaseException:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            if not seq and out.exists():
                try:
                    out.unlink()
                except OSError:
                    pass
            raise
        finally:
            try:
                browser.close()
            except Exception:
                pass

    if seq:
        log(f"پایان: {total} تصویر در پوشه ذخیره شد ({time.time() - t0:.1f} ثانیه)")
    else:
        mb = out.stat().st_size / 1024 / 1024
        log(f"پایان: {out.name} — {mb:.1f} مگابایت ({time.time() - t0:.1f} ثانیه)")
    return str(out)


def preview_frame(s: RenderSettings, seconds: float, log: Optional[LogCb] = None) -> bytes:
    """تصویر PNG صفحه را در ثانیهٔ مشخص برمی‌گرداند."""
    log = log or (lambda m: None)
    _require_playwright()
    with sync_playwright() as p:
        browser = _launch(p, s.browser, log)
        try:
            ctx, page = _open_page(browser, s, log)
            page.evaluate("([t, f]) => window.__h2v.seek(t, f)",
                          [max(0.0, seconds) * 1000.0, 1000.0 / max(1, s.fps)])
            return page.screenshot(type="png", omit_background=s.is_alpha)
        finally:
            try:
                browser.close()
            except Exception:
                pass


def detect_duration(s: RenderSettings, log: Optional[LogCb] = None, max_seconds: int = 60) -> dict:
    """
    مدت انیمیشن را تخمین می‌زند. خروجی: {"seconds": float|None, "raf": bool, "intervals": int}
    seconds بر اساس انیمیشن‌های CSS/WAAPI و setTimeهای تک‌باره محاسبه می‌شود.
    """
    log = log or (lambda m: None)
    _require_playwright()
    with sync_playwright() as p:
        browser = _launch(p, s.browser, log)
        try:
            ctx, page = _open_page(browser, s, log)
            r = page.evaluate("([m, st]) => window.__h2v.detect(m, st)", [max_seconds * 1000, 100])
        finally:
            try:
                browser.close()
            except Exception:
                pass
    end = float(r.get("end") or 0)
    # اگر آخرین رویداد تقریباً در انتهای بازهٔ بررسی باشد، یعنی صفحه حلقهٔ بی‌پایان دارد
    # (مثلاً setTimeout بازگشتی) و «پایان» معنی ندارد.
    endless = end >= max_seconds * 1000 - 1000
    secs = math.ceil((end + 200) / 100) / 10 if (end > 0 and not endless) else None
    return {"seconds": secs, "raf": bool(r.get("raf")), "intervals": int(r.get("intervals") or 0),
            "endless": endless, "gsap": bool(r.get("gsap"))}


# ───────────────────────────── خط فرمان ─────────────────────────────
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="تبدیل HTML به ویدیو")
    ap.add_argument("source", help="مسیر فایل HTML یا آدرس صفحه")
    ap.add_argument("-o", "--output", help="فایل خروجی")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--duration", type=float, default=5.0, help="ثانیه")
    ap.add_argument("--auto-duration", action="store_true", help="تشخیص خودکار مدت")
    ap.add_argument("--format", dest="fmt", default="mp4", choices=list(FORMATS))
    ap.add_argument("--quality", default="high", choices=list(QUALITY_LABELS))
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--audio", default="")
    ap.add_argument("--browser", default="auto", choices=list(BROWSER_LABELS))
    ap.add_argument("--fast-jpeg", action="store_true")
    ap.add_argument("--slow-encode", action="store_true")
    a = ap.parse_args(argv)

    s = RenderSettings(source=a.source, width=a.width, height=a.height, fps=a.fps,
                       duration=a.duration, fmt=a.fmt, quality=a.quality, scale=a.scale,
                       audio=a.audio, browser=a.browser, fast_jpeg=a.fast_jpeg,
                       slow_encode=a.slow_encode)
    default_out = Path(a.source).with_suffix(FORMATS[a.fmt]["ext"] or "")
    s.output = a.output or (str(default_out) if FORMATS[a.fmt]["ext"] else str(default_out) + "_frames")

    def on_progress(done, total, elapsed):
        eta = elapsed / done * (total - done) if done else 0
        print(f"\r  فریم {done}/{total}  ({done * 100 // total}%)  باقی‌مانده ≈ {eta:.0f}s ", end="", flush=True)

    try:
        if a.auto_duration:
            r = detect_duration(s, log=print)
            if r["seconds"]:
                s.duration = r["seconds"]
                print(f"مدت تشخیص‌داده‌شده: {s.duration} ثانیه")
            else:
                print("مدت تشخیص داده نشد؛ مقدار --duration استفاده می‌شود.")
        render(s, progress=on_progress, log=lambda m: print("\n" + m))
        print()
        return 0
    except EngineError as e:
        print(f"\nخطا: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
