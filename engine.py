"""موتور تبدیل گفتار به متن: faster-whisper + GPU انویدیا (با بازگشت خودکار به CPU)."""
import os
import re
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "Jozveyar"
MODEL_DIR = APP_DIR / "models"
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# ts: آیا مدل با timestamp آموزش دیده؛ ctx: استفاده از متن قبلی برای هماهنگی املا
MODELS = {
    "large-v3": dict(
        label="Whisper large-v3 — پایدار و پیشنهادی",
        repo="large-v3", ts=True, ctx=True, beam=5, prompt=True),
    "parseh": dict(
        label="Whisper فارسی (nezamisafa v4) — آزمایشی، دقت بالاتر",
        repo="parseh/whisper-fa-accuracy-ct2", ts=True, ctx=True, beam=5, prompt=False),
    "nava": dict(
        label="Nava فارسی — آزمایشی",
        repo="Nimruz/Nava-ct2", ts=False, ctx=False, beam=1, prompt=False),
}

BASE_PROMPT = ("این یک جلسه کلاس درس دانشگاهی به زبان فارسی است. "
               "متن با املای صحیح، علائم نگارشی و نیم‌فاصله نوشته می‌شود.")


# ---------------------------------------------------------------- GPU / CUDA
def _setup_cuda_paths():
    """کتابخانه‌های cuBLAS و cuDNN (بسته‌بندی‌شده همراه برنامه) را به مسیر DLL اضافه می‌کند."""
    if os.name != "nt":
        return
    roots = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys._MEIPASS) / "nvidia")
    try:
        import nvidia  # namespace package
        roots += [Path(p) for p in nvidia.__path__]
    except Exception:
        pass
    for r in roots:
        for sub in ("cublas", "cudnn", "cuda_runtime"):
            b = r / sub / "bin"
            if b.is_dir():
                try:
                    os.add_dll_directory(str(b))
                except Exception:
                    pass
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


_setup_cuda_paths()


def gpu_info():
    try:
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, creationflags=flags).stdout.strip().splitlines()
        if not out:
            return None
        name, mem = [x.strip() for x in out[0].split(",")]
        return {"name": name, "vram_mb": int(float(mem))}
    except Exception:
        return None


def cuda_available():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


# ---------------------------------------------------------------- helpers
def hms(t):
    return f"{int(t // 3600):02}:{int(t % 3600 // 60):02}:{int(t % 60):02}"


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def normalize_fa(t):
    t = t.replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"[ \t]+", " ", t).strip()


def write_docx(text, path, font="Tahoma", size_pt=13):
    """ساخت فایل Word راست‌چین (RTL) از متن، بدون نیاز به کتابخانه‌ی اضافه.
    پاراگراف‌ها با یک خط خالی از هم جدا می‌شوند."""
    import zipfile
    from xml.sax.saxutils import escape
    sz = int(size_pt * 2)
    bad = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
    paras = [bad.sub("", " ".join(p.split())) for p in text.split("\n\n")]
    paras = [p for p in paras if p]

    mark = re.compile(r"(\(\s*؟[^()]*\))")  # علامت «(؟ 00:12:34)» که باید قرمز شود

    def run(t, red=False):
        extra = '<w:b/><w:bCs/><w:color w:val="FF0000"/>' if red else ""
        return (
            f'<w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>{extra}'
            f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/><w:rtl/><w:lang w:bidi="fa-IR"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(t)}</w:t></w:r>')

    def para(p):
        runs = "".join(run(t, red=bool(mark.fullmatch(t)))
                       for t in mark.split(p) if t)
        return ('<w:p><w:pPr><w:bidi/><w:spacing w:after="160" w:line="360" w:lineRule="auto"/></w:pPr>'
                + runs + '</w:p>')

    doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        + "".join(para(p) for p in paras) +
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
        '<w:bidi/></w:sectPr></w:body></w:document>')
    ctypes = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>')
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


class Transcriber:
    def __init__(self, log):
        self.log = log
        self.model = None
        self.key = None
        self.device = None
        self.compute = None
        self.force_cpu = False
        self.low_mem = False

    def load(self, key):
        if self.model is not None and self.key == key:
            return
        from faster_whisper import WhisperModel
        spec = MODELS[key]
        gpu = gpu_info()
        use_cuda = (not self.force_cpu) and gpu is not None and cuda_available()
        if use_cuda:
            device = "cuda"
            compute = "float16" if (gpu["vram_mb"] >= 6000 and not self.low_mem) else "int8_float16"
            self.log(f"کارت گرافیک: {gpu['name']} ({gpu['vram_mb']} MB) → حالت {compute}")
        else:
            device, compute = "cpu", "int8"
            self.log("GPU انویدیا استفاده نمی‌شود؛ پردازش روی CPU انجام می‌شود (کندتر).")
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        kw = dict(device=device, compute_type=compute, download_root=str(MODEL_DIR))
        self.log(f"بارگذاری مدل «{key}» ...")
        try:
            self.model = WhisperModel(spec["repo"], local_files_only=True, **kw)
        except Exception:
            self.log("مدل هنوز روی سیستم نیست؛ در حال دانلود (فقط بار اول، نیازمند اینترنت) ...")
            self.model = WhisperModel(spec["repo"], **kw)
        self.key, self.device, self.compute = key, device, compute

    def degrade(self, out_of_memory):
        """بعد از خطا: اول حالت کم‌مصرف GPU، بعد CPU."""
        self.model = None
        if out_of_memory and self.compute == "float16":
            self.low_mem = True
        else:
            self.force_cpu = True


def _run(tr, audio, duration, spec, lang, s, progress, cancel):
    kw = dict(
        language=None if lang == "auto" else lang,
        beam_size=spec["beam"],
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=600, speech_pad_ms=300),
        condition_on_previous_text=spec["ctx"],
        temperature=[0.0, 0.2, 0.4],
        compression_ratio_threshold=2.4,
    )
    if not spec["ts"]:
        kw["without_timestamps"] = True
    if spec["prompt"] and lang == "fa":
        kw["initial_prompt"] = BASE_PROMPT
    kws = (s.get("keywords") or "").strip()
    if kws:
        kw["hotwords"] = kws
    segments, info = tr.model.transcribe(audio, **kw)
    tr.log(f"زبان تشخیص‌داده‌شده: {info.language}")
    out = []
    for seg in segments:
        if cancel.is_set():
            return None
        out.append(seg)
        progress(min(seg.end / max(duration, 1), 1.0))
    return out


def transcribe_file(tr, path, s, progress, log, cancel):
    """خروجی: dict شامل مسیر فایل‌ها و متن کامل، یا None در صورت لغو."""
    from faster_whisper.audio import decode_audio
    spec = MODELS[s.get("model", "large-v3")]
    lang = s.get("language", "fa")
    log(f"خواندن صدا از «{path.name}» ...")
    audio = decode_audio(str(path), sampling_rate=16000)
    lim = float(s.get("limit_minutes") or 0)
    if lim > 0:
        audio = audio[: int(lim * 60 * 16000)]
        log(f"حالت تست: فقط {lim:g} دقیقه اول")
    duration = len(audio) / 16000
    log(f"مدت: {hms(duration)}")

    segs = None
    for attempt in range(3):
        tr.load(s["model"])
        try:
            segs = _run(tr, audio, duration, spec, lang, s, progress, cancel)
            break
        except Exception as e:
            if tr.device == "cuda" and attempt < 2:
                oom = "out of memory" in str(e).lower()
                log(f"خطا روی GPU: {e}\nتلاش مجدد با تنظیم امن‌تر ...")
                tr.degrade(oom)
            else:
                raise
    if segs is None:
        return None

    # --- پس‌پردازش: نرمال‌سازی املا و حذف تکرارهای پشت‌سرهم ---
    cleaned, prev = [], None
    for sg in segs:
        txt = normalize_fa(sg.text) if lang in ("fa", "auto") else sg.text.strip()
        if not txt or txt == prev:
            continue
        cleaned.append((sg.start, sg.end, txt))
        prev = txt

    paragraphs, para_idx, cur, cur_idx, last_end = [], [], [], [], 0.0
    for k, (st, en, txt) in enumerate(cleaned):
        if cur and (st - last_end > 2.0 or sum(map(len, cur)) > 650):
            paragraphs.append(" ".join(cur))
            para_idx.append(cur_idx)
            cur, cur_idx = [], []
        cur.append(txt)
        cur_idx.append(k)
        last_end = en
    if cur:
        paragraphs.append(" ".join(cur))
        para_idx.append(cur_idx)

    base = path.with_suffix("")
    text = "\n\n".join(paragraphs)
    Path(f"{base}.txt").write_text(text, encoding="utf-8")
    Path(f"{base}.timestamps.txt").write_text(
        "\n".join(f"[{hms(a)}] {t}" for a, _, t in cleaned), encoding="utf-8")
    Path(f"{base}.srt").write_text(
        "\n".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n"
                  for i, (a, b, t) in enumerate(cleaned, 1)), encoding="utf-8")
    write_docx(text, f"{base}.docx")
    log(f"✔ متن ذخیره شد: {base}.txt و {base}.docx")
    return {"base": str(base), "txt": f"{base}.txt", "docx": f"{base}.docx", "text": text,
            "segs": cleaned, "para_idx": para_idx}
