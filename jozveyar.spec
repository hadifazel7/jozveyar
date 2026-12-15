# -*- mode: python ; coding: utf-8 -*-
# ساخت پوشه‌ی برنامه:  pyinstaller jozveyar.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = [("ui", "ui")], [], []
for pkg in ("faster_whisper", "ctranslate2", "av", "tokenizers", "onnxruntime",
            "huggingface_hub", "webview", "markdown"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception as e:
        print("skip", pkg, e)

# کتابخانه‌های CUDA (cuBLAS و cuDNN) برای اجرای روی GPU، همراه برنامه
try:
    import nvidia
    for base in nvidia.__path__:
        for sub in ("cublas", "cudnn"):
            p = os.path.join(base, sub, "bin")
            if os.path.isdir(p):
                datas.append((p, f"nvidia/{sub}/bin"))
except Exception as e:
    print("nvidia libs not found:", e)

a = Analysis(["app.py"], pathex=["."], binaries=binaries, datas=datas,
             hiddenimports=hidden + ["engine", "notes", "core", "updater"], excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Jozveyar", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Jozveyar")
