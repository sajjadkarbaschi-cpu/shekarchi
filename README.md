# شکارچی
داشبورد مستقل تخفیف‌های شگفت‌انگیز دیجی‌کالا. بدون وابستگی بیرونی یا اشتراک پولی.
- GitHub Pages: Settings → Pages → Source: GitHub Actions
- Actions → Refresh and publish deals → Run workflow
- به‌روزرسانی ساعتی با cron؛ ممکن است تأخیر داشته باشد. مخزن عمومی و runner استاندارد لینوکس.
- تست اتصال: python collector.py --probe
- اجرای محلی: python collector.py سپس python -m http.server 8000 -d docs
- API غیررسمی؛ در خطا آخرین داده موجود با هشدار حفظ می‌شود. هیچ حساب یا کلید API نیاز نیست.
