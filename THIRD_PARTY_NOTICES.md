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
- IBM Plex Sans Arabic — © IBM Corp. (https://github.com/IBM/plex)
- Rajdhani — © Indian Type Foundry (https://github.com/itfoundry/rajdhani)
- JetBrains Mono — © The JetBrains Mono Project Authors (https://github.com/JetBrains/JetBrainsMono)

Taken from the Fontsource npm packages (@fontsource/*), subset per script.

## Control room design and characters
The control room design and the BASEER (بصير) and BURHAN (برهان) robot characters are the project owner's
(raqeeb_audit_room_v0.7.html, RAQEEB-Characters-SVG). `raq/robots.js` carries their drawing code unchanged.
