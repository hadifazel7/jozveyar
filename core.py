"""جزوه‌یار — برنامه‌ی دسکتاپ تبدیل صوت/ویدیوی کلاس به متن و جزوه (آفلاین، با GPU انویدیا)."""
import json
import os
import sys
import threading
import traceback
from pathlib import Path

import webview

import engine
import notes
import updater

CFG_PATH = engine.APP_DIR / "config.json"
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
        want_notes = bool(s.get("make_notes"))
        t_share = 0.7 if want_notes else 1.0
        for i, f in enumerate(files):
            if job.cancel.is_set():
                break
            p = Path(f)
            job.current = f"({i + 1}/{len(files)}) {p.name}"
            job.progress = 0.0
            res = engine.transcribe_file(
                tr, p, s, lambda x: setattr(job, "progress", x * t_share), log, job.cancel)
            if res is None:
                break
            entry = {"name": p.name, "folder": str(p.parent), "files": [res["txt"]]}
            if want_notes:
                try:
                    md = notes.make_notes(
                        res["text"], s.get("notes", {}),
                        lambda x: setattr(job, "progress", 0.7 + 0.3 * x), log, job.cancel)
                    if md:
                        entry["files"].append(notes.save(md, res["base"], p.stem))
                        log("✔ جزوه ساخته شد.")
                except Exception as e:  # متن ذخیره شده؛ خطای جزوه نباید کل کار را متوقف کند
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
