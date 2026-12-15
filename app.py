"""راه‌انداز جزوه‌یار. (این فایل ثابت است؛ منطق برنامه در core.py قرار دارد.)"""
import updater

updater.activate_overrides()  # اگر نسخه‌ی به‌روزشده‌ای از قبل دانلود شده باشد، همان بارگذاری می‌شود

import engine  # noqa: E402,F401
import notes   # noqa: E402,F401
import core    # noqa: E402

if __name__ == "__main__":
    core.main()
