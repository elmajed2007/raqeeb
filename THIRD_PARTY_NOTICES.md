# Third-party components | المكونات الخارجية

رقيب تطبيق مستقل باسمه وأيقونته. يعتمد على المكونات مفتوحة المصدر التالية، وتُثبَّت كحزم منفصلة ولا تُدمج في كود رقيب. عند توزيع رقيب، أرفق هذا الملف ونصوص التراخيص التي تأتي مع كل حزمة.

| المكوّن | الاستخدام في رقيب | الترخيص |
|---|---|---|
| Qt for Python (PySide6, PySide6-WebEngine) 6.12 | نافذة التطبيق ومحرك العرض المدمج (Qt WebEngine المبني على Chromium) | LGPL-3.0 (تُستخدم كمكتبات مرتبطة ديناميكيًا دون تعديل) |
| Chromium (داخل Qt WebEngine، وكمتصفح للفاحص والمراجع عبر Playwright) | محرك الويب | BSD-3-Clause ومكونات أخرى. انظر `chrome://credits` |
| Playwright for Python 1.62 | تشغيل متصفحي الفاحص والمراجع | Apache-2.0 |
| browser-use 1.0.9 (نسخة elmajed2007، الفرع `raqeeb/before-tool-hook`) | الفاحص الذي يقوده نموذج (اختياري) | MIT — Copyright (c) 2024 Gregor Zunic |

**شروط LGPL لمكتبات Qt:** يجب أن يتمكن المستخدم من استبدال مكتبات Qt بإصدار آخر. هذا متحقق لأن PySide6 تُثبَّت عبر pip كحزمة مستقلة. وإذا عدّلت مكتبات Qt نفسها، يجب نشر التعديلات.

## Fonts (raq/fonts/) — SIL Open Font License 1.1
- Inter — © The Inter Project Authors (https://github.com/rsms/inter)
- JetBrains Mono — © The JetBrains Mono Project Authors (https://github.com/JetBrains/JetBrainsMono)
- IBM Plex Sans Arabic — © IBM Corp. (https://github.com/IBM/plex)

Subsets were taken from the owner's "AI Agents Control Room" design file, where they are embedded. The visual design and robot characters of the control room are the owner's (src/scene.js), ported to `raq/room.js`.
