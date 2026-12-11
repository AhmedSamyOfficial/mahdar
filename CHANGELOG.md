# سجل التغييرات — Changelog

كل التغييرات المهمة في محضر مسجّلة هنا. الصيغة مبنية على [Keep a Changelog](https://keepachangelog.com/)، والترقيم يتبع [SemVer](https://semver.org/).

All notable changes to Mahdar are recorded here. The format follows Keep a Changelog and the versioning follows SemVer.

## [1.0.0] — 2026-12-11

### أضيف / Added
- قضايا مولّدة بقواعد، مع إثبات قبل عرض القضية أن كلام المتهمين يوصل لجاني واحد فقط.
- أربعة مستويات صعوبة (easy, medium, hard, expert) بعدد متهمين وأماكن وشهادات مختلف.
- استبعاد المتهمين، وتلميح يستبعد متهمًا بريئًا، وعدّاد محاولات لكل قضية.
- سجل نتائج محفوظ محليًا (المحلولة، الفاشلة، السلسلة الحالية وأفضلها، عدد التلميحات).
- سبعة اختصارات لا تتعارض مع اختصارات NVDA الافتراضية.
- توثيق داخل الإضافة بالعربية والإنجليزية (`addon/doc/ar`, `addon/doc/en`).

### البناء والاختبار / Build and tests
- `tools/build_addon.py` لبناء حزمة `.nvda-addon` مع بصمة SHA-256.
- `tools/test_addon.py` لاختبار التحميل والمنطق وتدفق اللعبة بدون NVDA أو ويندوز.
- GitHub Actions تشغّل الاختبارات وتبني الحزمة عند كل push.
