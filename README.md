<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:172554,55:4F46E5,100:06B6D4&height=180&section=header&text=html2video&fontSize=46&fontColor=FFFFFF&fontAlignY=38&desc=Turn%20Web%20Animations%20Into%20Video&descAlignY=60&descSize=16" alt="html2video banner" width="100%" />
</p>
<p align="center">
  <img src="https://img.shields.io/badge/Python-3D?style=for-the-badge&logo=python&logoColor=white&color=3776AB" alt="Python" />
  <img src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?style=for-the-badge&logo=playwright&logoColor=white" alt="Playwright" />
  <img src="https://img.shields.io/badge/PySide6-Desktop%20GUI-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6" />
  <img src="https://img.shields.io/badge/FFmpeg-Video%20Rendering-007808?style=for-the-badge&logo=ffmpeg&logoColor=white" alt="FFmpeg" />
</p>

# html2video

**Render HTML, CSS, and JavaScript motion graphics into a video, frame by frame.**

html2video uses a virtual clock to drive the page, making animation capture repeatable rather than depending on real-time screen recording.

<p align="center">
  <img src="docs/app.png" alt="html2video desktop application" width="86%" />
</p>

## ✨ Highlights

- **Web-native motion graphics:** create visuals with HTML, CSS, and JavaScript.
- **Frame-by-frame rendering:** capture the page as a sequence of frames.
- **Virtual timeline:** use a controlled clock for smooth, repeatable output.
- **Two workflows:** use the desktop GUI or run the rendering engine from the command line.
- **Sample project:** start with [sample_motion.html](sample_motion.html).

## 🧰 Built with

- Python
- PySide6 for the desktop interface
- Playwright with Chromium for browser rendering
- FFmpeg / imageio-ffmpeg for video output

## 🚀 Getting started

### 1. Create an environment and install dependencies

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

Make sure FFmpeg is available on your system's PATH.

### 2. Launch the desktop app

```bash
python html2video_gui.py
```

### 3. Render the sample from the command line

```bash
python h2v_engine.py sample_motion.html -o out.mp4 --duration 5
```

The command above renders the sample page for five seconds and writes the result to **out.mp4**.

## 📚 Documentation

- [Persian user guide](README_FA.md)
- [Sample animation](sample_motion.html)

---

<p align="center"><sub>Build motion graphics with the web stack. Render them as video.</sub></p>