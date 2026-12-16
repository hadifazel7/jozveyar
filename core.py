"""جزوه‌یار — برنامه‌ی دسکتاپ تبدیل صوت/ویدیوی کلاس به متن و جزوه (آفلاین، با GPU انویدیا)."""
import base64
import json
import os
import re
import sys
import threading
import traceback
from pathlib import Path

import webview

import engine
import notes
import updater

CFG_PATH = engine.APP_DIR / "config.json"
FONT_DIR = engine.APP_DIR / "fonts"
FONT_TYPES = {".woff2": ("font/woff2", "woff2"), ".woff": ("font/woff", "woff"),
              ".ttf": ("font/ttf", "truetype"), ".otf": ("font/otf", "opentype")}


def _font_weight(name):
    n = name.lower()
    for pat, w in (("extrabold|ultrabold|800", 800), ("black|heavy|900", 900), ("semibold|demibold|600", 600),
                   ("bold|700", 700), ("medium|500", 500), ("extralight|ultralight|200", 200),
                   ("thin|100", 100), ("light|300", 300)):
        if re.search(pat, n):
            return w
    return 400


MEDIA_EXT = ["mp3", "wav", "m4a", "aac", "ogg", "opus", "flac", "wma",
             "mp4", "mkv", "avi", "mov", "webm", "flv", "wmv", "m4v"]


class Job:
    def __init__(self):
        self.logs = []
        self.progress = 0.0
        self.current = ""
        self.results = []
        self.running = False
        self.done = False
        self.error = None
        self.cancel = threading.Event()


job = Job()


def log(msg):
    job.logs.append(str(msg))


tr = engine.Transcriber(log)


def load_cfg():
    try:
        return json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cfg(s):
    try:
        CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in s.items() if k != "files"}
        CFG_PATH.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def worker(s):
    try:
        save_cfg(s)
        files = s["files"]
        want_edit = bool(s.get("make_edit"))
        want_notes = bool(s.get("make_notes"))
        n_ai = int(want_edit) + int(want_notes)
        t_share = 1.0 if n_ai == 0 else 0.5
        ai_share = 0.5 / n_ai if n_ai else 0.0
        ai_cfg = s.get("notes", {})

        def setp(base, share):
            return lambda x: setattr(job, "progress", base + share * x)

        for i, f in enumerate(files):
            if job.cancel.is_set():
                break
            p = Path(f)
            job.current = f"({i + 1}/{len(files)}) {p.name}"
            job.progress = 0.0
            res = engine.transcribe_file(tr, p, s, setp(0.0, t_share), log, job.cancel)
            if res is None:
                break
            entry = {"name": p.name, "folder": str(p.parent), "files": [res["docx"], res["txt"]]}
            text = res["text"]
            pos = t_share

            if want_edit:
                try:
                    edited = notes.edit_text(text, ai_cfg, setp(pos, ai_share), log,
                                             job.cancel, s.get("keywords", ""),
                                             segs=res.get("segs"), para_idx=res.get("para_idx"))
                    if edited:
                        entry["files"].insert(0, notes.save_edited(edited, res["base"]))
                        text = notes.strip_times(edited)  # جزوه از متن ویراستاری‌شده ساخته شود
                        log("✔ ویراستاری انجام شد.")
                except Exception as e:  # متن خام ذخیره شده؛ خطا نباید کل کار را متوقف کند
                    log(f"✘ ویراستاری ناموفق بود: {e}")
                pos += ai_share

            if want_notes and not job.cancel.is_set():
                try:
                    md = notes.make_notes(text, ai_cfg, setp(pos, ai_share), log, job.cancel)
                    if md:
                        entry["files"].append(notes.save(md, res["base"], p.stem))
                        log("✔ جزوه ساخته شد.")
                except Exception as e:
                    log(f"✘ ساخت جزوه ناموفق بود: {e}")
            job.results.append(entry)
        job.progress = 1.0 if not job.cancel.is_set() else job.progress
    except Exception as e:
        job.error = str(e)
        log(traceback.format_exc())
    finally:
        job.running = False
        job.done = True


class Api:
    def get_info(self):
        return {
            "gpu": engine.gpu_info(),
            "models": [{"key": k, "label": v["label"]} for k, v in engine.MODELS.items()],
            "config": load_cfg(),
        }

    def pick_files(self):
        w = webview.windows[0]
        dlg = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        types = (f"Media files ({';'.join('*.' + e for e in MEDIA_EXT)})", "All files (*.*)")
        res = w.create_file_dialog(dlg, allow_multiple=True, file_types=types)
        return list(res) if res else []

    def start(self, settings):
        if job.running:
            return False
        job.__init__()
        job.running = True
        threading.Thread(target=worker, args=(settings,), daemon=True).start()
        return True

    def stop(self):
        job.cancel.set()
        return True

    def poll(self, since):
        return {
            "logs": job.logs[since:], "next": len(job.logs),
            "progress": job.progress, "current": job.current,
            "running": job.running, "done": job.done,
            "error": job.error, "results": job.results,
        }

    def open_folder(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa
        except Exception:
            pass

    def open_file(self, path):
        self.open_folder(path)

    def set_theme(self, mode):
        if mode in ("light", "dark", "auto"):
            cfg = load_cfg()
            cfg["theme"] = mode
            try:
                CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
                CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return True

    def get_font_css(self):
        """فایل‌های فونت داخل %APPDATA%/Jozveyar/fonts را به @font-face تبدیل می‌کند."""
        css = []
        try:
            for f in sorted(FONT_DIR.glob("*")):
                spec = FONT_TYPES.get(f.suffix.lower())
                if not spec or f.stat().st_size > 8_000_000:
                    continue
                b64 = base64.b64encode(f.read_bytes()).decode("ascii")
                css.append("@font-face{font-family:'AppFont';src:url(data:%s;base64,%s) format('%s');"
                           "font-weight:%d;font-style:normal;font-display:swap}"
                           % (spec[0], b64, spec[1], _font_weight(f.stem)))
        except Exception:
            pass
        return "".join(css)

    def open_fonts_folder(self):
        try:
            FONT_DIR.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(str(FONT_DIR))  # noqa
        except Exception:
            pass

    def get_version(self):
        return updater.local_version()

    def check_update(self):
        return updater.check()

    def apply_update(self):
        try:
            return {"ok": True, "version": updater.apply()}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def main():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    ui = os.path.join(base, "ui", "index.html")
    new_ui = updater.CODE_DIR / "ui" / "index.html"
    if updater.ACTIVE and new_ui.exists():
        ui = str(new_ui)
    webview.create_window(
        "جزوه‌یار", ui,
        js_api=Api(), width=980, height=860, min_size=(760, 640))
    webview.start()


if __name__ == "__main__":
    main()
