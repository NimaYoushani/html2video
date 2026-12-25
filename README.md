# html2video

Turns HTML/CSS/JavaScript motion graphics into video, frame by frame. A virtual clock drives the page, so the output is smooth and repeatable on any machine.

![Desktop app](docs/app.png)

**Stack:** Python, Playwright (Chromium), FFmpeg, PySide6

## Usage
Needs FFmpeg on your PATH.
```bash
python -m venv .venv && .venv\Scripts\activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python html2video_gui.py                                  # desktop app
python h2v_engine.py sample_motion.html -o out.mp4 --duration 5   # command line
```

Persian guide: [README_FA.md](README_FA.md)
