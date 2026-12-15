# جزوه‌یار

تبدیل آفلاین صوت/ویدیوی کلاس به متن فارسی (GPU انویدیا) + ساخت اختیاری جزوه با هوش مصنوعی.

## اجرای مستقیم (برای تست، بدون ساخت نصب‌کننده)
    py -3.11 -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python app.py

## ساخت نصب‌کننده (Jozveyar-Setup.exe)
روش ۱ (ساده): پوشه را در یک مخزن GitHub بگذارید، در تب Actions روی
"build-windows-installer" بزنید و Run workflow. بعد از چند دقیقه فایل نصب‌کننده
را از بخش Artifacts دانلود کنید.

روش ۲ (روی سیستم خودتان): Python 3.11 و Inno Setup 6 را نصب کنید و `build_windows.bat` را اجرا کنید.

## خروجی کنار هر فایل
- `x.txt` متن پاراگراف‌بندی‌شده
- `x.timestamps.txt` متن با زمان
- `x.srt` زیرنویس
- `x.jozve.md` و `x.jozve.html` جزوه (اگر فعال باشد)
