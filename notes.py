"""تبدیل متن کلاس به جزوه با مدل زبانی (اختیاری).

پشتیبانی از:
  - anthropic : Claude (کلید API)
  - openai    : هر سرویس سازگار با OpenAI، شامل OpenAI، OpenRouter و مدل‌های محلی
                (مثلاً Ollama با آدرس http://localhost:11434/v1)
"""
import html
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

SYSTEM = """تو دستیار تهیه جزوه دانشگاهی هستی. متنی که می‌گیری رونویسی خودکار بخشی از یک کلاس درس است و ممکن است اشتباهات تشخیص گفتار (به‌خصوص در اصطلاحات تخصصی و اسامی) داشته باشد.

وظیفه: تبدیل آن به جزوه‌ی مرتب و خوانا به زبان فارسی، با قالب Markdown.

قوانین:
- هیچ مطلب علمی از خودت اضافه نکن؛ فقط آنچه استاد گفته را سازمان‌دهی کن.
- اشتباهات واضح تشخیص گفتار و املا را با توجه به بافت درست کن. اگر درباره‌ی کلمه‌ای مطمئن نیستی، بعد از آن (؟) بگذار.
- حاشیه‌ها، احوال‌پرسی، تکرارها و مطالب غیردرسی را حذف کن.
- تعریف‌ها، قضیه‌ها، فرمول‌ها، مثال‌ها و مراحل حل را کامل نگه دار.
- هر جا استاد تأکید کرد یا گفت مهم است/در امتحان می‌آید، ابتدای آن خط ⭐ بگذار.
- ساختار: عنوان‌ها با ##، زیرعنوان‌ها با ###، فهرست‌های نقطه‌ای، اصطلاحات کلیدی به صورت **پررنگ**؛ معادل انگلیسی اصطلاحات را داخل پرانتز بنویس.
- فقط خود جزوه را بنویس، بدون مقدمه یا توضیح اضافه."""

STYLE = {
    "detailed": "جزوه باید مفصل باشد و تقریباً تمام نکات درسی و مثال‌ها را پوشش دهد.",
    "concise": "جزوه باید خلاصه و فشرده باشد و فقط نکات اصلی، تعریف‌ها و فرمول‌ها را شامل شود.",
}

EDIT_SYSTEM = """تو ویراستار حرفه‌ای زبان فارسی هستی. متنی که می‌گیری رونویسی خودکار (تبدیل گفتار به نوشتار) یک کلاس درس دانشگاهی است و پر از اشتباه تشخیص گفتار است: کلمات اشتباه یا شبیه‌به‌هم، جمله‌های ناقص یا بی‌معنی، املای نادرست، اصطلاحات تخصصی خراب‌شده و علائم نگارشی ناقص.

وظیفه: ویرایش متن، با رعایت این قوانین:
- کلمه‌ها و جمله‌های اشتباه را با توجه به بافت و موضوع درس به صورت درست و معنادار اصلاح کن.
- املا، نیم‌فاصله، علائم نگارشی و پاراگراف‌بندی را درست کن.
- تکرارهای بی‌معنی، لکنت و صداهای مکث (مثل «اِ»، «آ»، «خب خب») را حذف کن.
- معنا، محتوا و ترتیب مطالب را عیناً حفظ کن. خلاصه نکن، حذف مطلب درسی نکن و چیزی از خودت اضافه نکن.
- لحن گفتاری استاد را نگه دار، فقط جمله‌ها را روان و خوانا کن.
- فقط اگر درباره‌ی یک کلمه واقعاً مطمئن نیستی و حدس قابل‌اعتمادی نداری، بهترین حدس را بنویس و بلافاصله بعد از همان کلمه دقیقاً «(؟)» بگذار (بدون هیچ چیز دیگر داخل پرانتز). زیاد از آن استفاده نکن.
- خروجی فقط خود متن ویرایش‌شده باشد: بدون مقدمه، بدون توضیح، بدون عنوان و بدون Markdown. پاراگراف‌ها را با یک خط خالی جدا کن."""


TAG_RE = re.compile(r"\[\[(\d+)\]\]")
Q_RE = re.compile(r"\(\s*[؟?]\s*\)")
TAG_INSTRUCTION = (
    "\n\nمتن ورودی به قطعه‌هایی تقسیم شده که هر کدام با برچسب [[عدد]] شروع می‌شود (نشان‌دهنده‌ی زمان آن قطعه در فایل صوتی). "
    "این برچسب‌ها را عیناً و دقیقاً در همان جایی که محتوای آن قطعه شروع می‌شود در خروجی نگه دار؛ "
    "هیچ برچسبی را حذف، تغییر یا اضافه نکن. اگر دو قطعه را در یک جمله ادغام کردی، هر دو برچسب را به ترتیب نگه دار.")


def _untag(s):
    s = TAG_RE.sub("", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return re.sub(r"(^|\n)[ \t]+", r"\1", s).strip()


def strip_times(text):
    """علامت‌های «(؟ 00:12:34)» را به «(؟)» ساده برمی‌گرداند (برای ساخت جزوه)."""
    return re.sub(r"\(\s*؟[^()]*\)", "(؟)", text)


def _resolve(res, first_idx, last_idx, segs):
    """برچسب‌های [[n]] را حذف و هر (؟) را به «(؟ زمان)» تبدیل می‌کند."""
    import difflib
    import engine
    tags = [(m.start(), int(m.group(1))) for m in TAG_RE.finditer(res)
            if first_idx <= int(m.group(1)) <= last_idx]
    state = {"cur": None}

    def seg_time(i):
        return engine.hms(segs[i][0])

    def repl(m):
        if m.group(1) is not None:  # برچسب [[n]]
            i = int(m.group(1))
            if first_idx <= i <= last_idx:
                state["cur"] = i
            return ""
        # علامت (؟)
        p = m.start()
        before = [t for t in tags if t[0] < p]
        after = [t for t in tags if t[0] > p]
        prefix = ""
        if before:
            t = before[-1][1]
            hi = max(t, (after[0][1] - 1) if after else t)
            cands = range(t, min(hi, t + 4) + 1)
            words = TAG_RE.sub("", res[max(0, p - 60):p]).split()
            if len(cands) > 1 and words:
                w = words[-1].strip("«»\"'.,،؛:!؟?()")
                best, best_r = t, -1.0
                for i in cands:
                    for sw in segs[i][2].split():
                        r = difflib.SequenceMatcher(None, w, sw.strip("«»\"'.,،؛:!؟?()")).ratio()
                        if r > best_r:
                            best, best_r = i, r
                t = best
        else:  # برچسبی در دسترس نیست: تخمین از روی موقعیت نسبی در متن
            frac = p / max(len(res), 1)
            t = first_idx + int(frac * (last_idx - first_idx))
            prefix = "≈"
        return f"(؟ {prefix}{seg_time(t)})"

    out = re.sub(TAG_RE.pattern + "|" + Q_RE.pattern, repl, res)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n[ \t]+", "\n", out)
    return out.strip()


def edit_text(text, cfg, progress, log, cancel, keywords="", segs=None, para_idx=None):
    """ویراستاری هوشمند؛ خروجی: متن اصلاح‌شده (پاراگراف‌ها با خط خالی) یا None در صورت لغو."""
    if cfg.get("provider") == "anthropic" and not (cfg.get("api_key") or "").strip():
        raise RuntimeError("کلید API وارد نشده است.")
    sys_prompt = EDIT_SYSTEM
    course = (cfg.get("course") or "").strip()
    if course:
        sys_prompt += f"\nموضوع درس: {course}"
    if (keywords or "").strip():
        sys_prompt += f"\nاصطلاحات و اسامی مهم این درس (املای درست): {keywords.strip()}"

    tagged = bool(segs and para_idx)
    if tagged:
        sys_prompt += TAG_INSTRUCTION
        text = "\n\n".join(" ".join(f"[[{k}]] {segs[k][2]}" for k in idxs) for idxs in para_idx)
    parts = _chunks(text, 800)
    out = []
    for i, part in enumerate(parts, 1):
        if cancel.is_set():
            return None
        log(f"ویراستاری: بخش {i} از {len(parts)} ...")
        ctx = ""
        if out:
            ctx = ("(پایان بخش قبلی، فقط برای پیوستگی؛ دوباره ننویس:\n"
                   + out[-1][-300:] + ")\n\n")
        try:
            res = _ask(cfg, sys_prompt, f"{ctx}متن بخش {i} از {len(parts)}:\n\n{part}", log).strip()
        except TransientError as e:
            log(f"⚠ بخش {i} به‌دلیل مشکل سرویس ویرایش نشد و متن اصلی آن نگه داشته شد ({e}).")
            out.append(_untag(part))
            progress(i / len(parts))
            continue
        res = res.replace("```", "").strip()
        plain_part = TAG_RE.sub("", part)
        # محافظ: اگر مدل به جای ویرایش، متن را خلاصه کرد، همان بخش اصلی را نگه دار
        if len(TAG_RE.sub("", res).split()) < 0.6 * len(plain_part.split()):
            log(f"⚠ بخش {i} بیش از حد کوتاه شد؛ متن اصلی همین بخش نگه داشته شد.")
            out.append(_untag(plain_part))
            progress(i / len(parts))
            continue
        if tagged:
            ids = [int(x) for x in TAG_RE.findall(part)]
            res = _resolve(res, ids[0], ids[-1], segs) if ids else _untag(res)
        out.append(res)
        progress(i / len(parts))
    return "\n\n".join(out)


def save_edited(text, base):
    import engine
    Path(f"{base}.edited.txt").write_text(text, encoding="utf-8")
    engine.write_docx(text, f"{base}.edited.docx")
    return f"{base}.edited.docx"



class TransientError(RuntimeError):
    """خطای موقتی سرویس (شلوغی، محدودیت سرعت، قطع اینترنت) که بعد از چند تلاش هم برطرف نشد."""


def _post(url, headers, payload, timeout=600, retries=6, log=None):
    data = json.dumps(payload).encode("utf-8")
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:400]
            last = f"HTTP {e.code}: {body}"
            if e.code in (429, 500, 502, 503, 504, 529):
                if attempt < retries - 1:
                    wait = min(5 * 2 ** attempt, 60)  # ۵، ۱۰، ۲۰، ۴۰، ۶۰ ثانیه
                    if log:
                        log(f"سرویس شلوغ است (HTTP {e.code})؛ تلاش مجدد تا {wait} ثانیه دیگر ...")
                    time.sleep(wait)
                continue
            raise RuntimeError(last)  # خطای دائمی (کلید اشتباه، نام مدل اشتباه، ...)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(e)
            if attempt < retries - 1:
                time.sleep(min(5 * 2 ** attempt, 60))
    raise TransientError(f"ارتباط با سرویس هوش مصنوعی ناموفق بود: {last}")


# مدل جایگزین برای وقتی مدل اصلی شلوغ است (فقط برای Gemini)
GEMINI_FALLBACKS = ["gemini-flash-lite-latest", "gemini-flash-latest"]


def _ask(cfg, system, user, log=None):
    prov = cfg.get("provider", "anthropic")
    model = (cfg.get("model") or "").strip()
    key = (cfg.get("api_key") or "").strip()
    if prov == "anthropic":
        res = _post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            {"model": model or "claude-sonnet-5-5", "max_tokens": 8000, "system": system,
             "messages": [{"role": "user", "content": user}]}, log=log)
        return "".join(b.get("text", "") for b in res.get("content", []))
    base = (cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    headers = {"content-type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    models = [model]
    if "generativelanguage.googleapis.com" in base:
        models += [m for m in GEMINI_FALLBACKS if m != model]

    last_err = None
    transient = None
    for idx, m in enumerate(models):
        last_model = idx == len(models) - 1
        try:
            res = _post(f"{base}/chat/completions", headers,
                        {"model": m, "temperature": 0.2,
                         "messages": [{"role": "system", "content": system},
                                      {"role": "user", "content": user}]},
                        retries=6 if last_model else 3, log=log)
            return res["choices"][0]["message"]["content"]
        except TransientError as e:
            last_err = e
            transient = transient or e
            if not last_model and log:
                log(f"مدل «{m}» در دسترس نبود؛ تلاش با مدل «{models[idx + 1]}» ...")
        except RuntimeError as e:
            # مدل اصلی خطای دائمی داد (مثلاً کلید یا نام مدل اشتباه) → همان‌جا متوقف شو؛
            # اگر مدل جایگزین نام نامعتبر داشت، فقط از آن رد شو.
            if idx == 0:
                raise
            last_err = e
    raise transient or last_err


def _chunks(text, max_words=4500):
    out, cur, n = [], [], 0
    for p in text.split("\n\n"):
        w = len(p.split())
        if cur and n + w > max_words:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(p)
        n += w
    if cur:
        out.append("\n\n".join(cur))
    return out


def make_notes(text, cfg, progress, log, cancel):
    if cfg.get("provider") == "anthropic" and not (cfg.get("api_key") or "").strip():
        raise RuntimeError("کلید API وارد نشده است.")
    style = STYLE.get(cfg.get("style", "detailed"), STYLE["detailed"])
    course = (cfg.get("course") or "").strip()
    sys_prompt = SYSTEM + "\n" + style
    if course:
        sys_prompt += f"\nموضوع درس: {course}"

    parts = _chunks(text)
    notes = []
    for i, part in enumerate(parts, 1):
        if cancel.is_set():
            return None
        log(f"ساخت جزوه: بخش {i} از {len(parts)} ...")
        ctx = ""
        if notes:
            tail = "\n".join(l for l in notes[-1].splitlines() if l.startswith("#"))[-400:]
            ctx = f"(عنوان‌های بخش قبلی برای ادامه‌ی منطقی:\n{tail})\n\n"
        notes.append(_ask(cfg, sys_prompt,
                          f"{ctx}بخش {i} از {len(parts)} رونویسی کلاس:\n\n{part}", log).strip())
        progress(i / (len(parts) + 1))

    body = "\n\n".join(notes)
    overview = ""
    if not cancel.is_set():
        log("ساخت مرور کلی و نکات کلیدی ...")
        try:
            overview = _ask(
                cfg,
                "به فارسی و با Markdown بنویس. فقط بر اساس جزوه‌ی داده‌شده، بدون افزودن مطلب تازه.",
                "از جزوه‌ی زیر یک «مرور کلی جلسه» (۵ تا ۸ خط) و یک فهرست «نکات کلیدی برای مرور امتحان» "
                "بساز. عنوان‌ها را با ## بنویس.\n\n" + body[:60000]).strip()
        except Exception as e:  # noqa
            log(f"مرور کلی ساخته نشد: {e}")
    progress(1.0)
    return (overview + "\n\n---\n\n" if overview else "") + body


def save(md, base, title):
    Path(f"{base}.jozve.md").write_text(md, encoding="utf-8")
    try:
        import markdown
        body = markdown.markdown(md, extensions=["extra", "sane_lists"])
    except Exception:
        body = "<pre>" + html.escape(md) + "</pre>"
    page = (
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        'body{font-family:Vazirmatn,Tahoma,"Segoe UI",sans-serif;max-width:820px;margin:2rem auto;'
        "line-height:2;padding:0 1rem;color:#1f2937}h1,h2,h3{color:#3730a3}"
        "code{background:#f3f4f6;padding:0 .3em;border-radius:4px}</style></head><body>"
        f"{body}</body></html>")
    Path(f"{base}.jozve.html").write_text(page, encoding="utf-8")
    return f"{base}.jozve.html"
