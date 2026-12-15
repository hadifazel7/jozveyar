"""به‌روزرسانی کوچک (بدون دانلود دوباره‌ی نصب‌کننده).

فقط فایل‌های engine.py، notes.py، core.py و ui/index.html از مخزن GitHub دانلود می‌شوند
و در %APPDATA%/Jozveyar/code ذخیره می‌گردند. اگر نسخه‌ی آن‌جا از نسخه‌ی داخل نصب‌کننده
جدیدتر باشد، برنامه هنگام شروع از آن‌ها استفاده می‌کند.
(کتابخانه‌های جدید یا تغییر در app.py/updater.py به نصب‌کننده‌ی تازه نیاز دارند.)
"""
import importlib.util
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

BUNDLED_VERSION = "1.1.0"
RAW = "https://raw.githubusercontent.com/hadifazel7/jozveyar/main/"
APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "Jozveyar"
CODE_DIR = APP_DIR / "code"
FILES = ["engine.py", "notes.py", "core.py", "ui/index.html"]
ACTIVE = False  # آیا نسخه‌ی به‌روزشده بارگذاری شده؟


def _ver(s):
    return tuple(int(x) for x in s.strip().split("."))


def installed_override_version():
    try:
        return (CODE_DIR / "version.txt").read_text().strip()
    except Exception:
        return None


def local_version():
    ov = installed_override_version()
    try:
        if ov and _ver(ov) > _ver(BUNDLED_VERSION):
            return ov
    except Exception:
        pass
    return BUNDLED_VERSION


def activate_overrides():
    """قبل از import کردن engine/notes/core صدا زده می‌شود."""
    global ACTIVE
    names = ("engine", "notes", "core")
    try:
        ov = installed_override_version()
        if not ov or _ver(ov) <= _ver(BUNDLED_VERSION):
            return
        for n in names:
            spec = importlib.util.spec_from_file_location(n, CODE_DIR / f"{n}.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules[n] = mod
            spec.loader.exec_module(mod)
        ACTIVE = True
    except Exception:
        for n in names:  # هر مشکلی بود، به نسخه‌ی داخل نصب‌کننده برگرد
            sys.modules.pop(n, None)
        ACTIVE = False


def _get(path, timeout=10):
    url = f"{RAW}{path}?t={int(time.time())}"
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def check():
    try:
        remote = _get("version.txt", timeout=6).decode("utf-8").strip()
        return {"available": _ver(remote) > _ver(local_version()),
                "remote": remote, "local": local_version()}
    except Exception as e:
        return {"available": False, "local": local_version(), "error": str(e)}


def apply():
    """دانلود، اعتبارسنجی و نصب. ثبت نسخه در آخرین مرحله انجام می‌شود."""
    remote = _get("version.txt").decode("utf-8").strip()
    _ver(remote)
    tmp = APP_DIR / "code_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    for f in FILES:
        data = _get(f)
        if f.endswith(".py"):
            compile(data.decode("utf-8"), f, "exec")  # اگر فایل خراب بود همین‌جا خطا می‌دهد
        dest = tmp / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    for f in FILES:
        dest = CODE_DIR / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / f, dest)
    (CODE_DIR / "version.txt").write_text(remote)
    shutil.rmtree(tmp, ignore_errors=True)
    return remote
