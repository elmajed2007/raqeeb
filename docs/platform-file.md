# ملف المنصة · Platform file

ضع الملف في `~/.config/raqeeb/platforms/<اسم>.json`، واحفظ بيانات الدخول لعنوانه في «⚙ الإعدادات ← 07».

| الحقل | المعنى |
|---|---|
| `name` | اسم يظهر في «دقّق منصة» |
| `origin` | عنوان المنصة دون مسار، مثل `http://localhost:8069` |
| `login.path` | صفحة الدخول. يملأ رقيب أول حقل نصي وحقل كلمة المرور ثم Enter |
| `cases[].steps` | ما يفعله بصير: `goto` (path)، `fill` (label، value)، `click` (role=button، name). يحتاج تأكيد الكتابة |
| `cases[].verify` | صفحات قراءة فقط (`goto`) يقرأها بصير وبرهان كلاهما |
| `cases[].observe` | `text` (selector)، `count` (selector)، `sum_check` (rows، total)، ولكلٍّ `expected` |
| `reviewer` (اختياري، 0.10) | قناة برهان المستقلة: يقرأ الحقول المذكورة من البيانات المخزّنة عبر Odoo XML-RPC للقراءة فقط. انظر أدناه |

`{run}` في أي قيمة أو مسار يُستبدل برمز التشغيل.

## مثال Odoo 17: إنشاء عميل والتحقق منه

```json
{
 "name": "Odoo — العملاء",
 "origin": "http://localhost:8069",
 "login": {"path": "/web/login"},
 "cases": [
  {"id": "create_partner", "label": "إنشاء عميل والتحقق من ظهوره",
   "steps": [{"action": "goto", "path": "/web#model=res.partner&view_type=form"},
             {"action": "fill", "label": "Name", "value": "عميل رقيب {run}"},
             {"action": "click", "role": "button", "name": "Save manually"}],
   "verify": [{"action": "goto", "path": "/web#model=res.partner&view_type=list"}],
   "observe": [{"field": "found", "name": "العميل في القائمة", "kind": "count",
                "selector": "td:has-text('عميل رقيب {run}')", "expected": "1"}]}
 ],
 "reviewer": {"channel": "odoo-rpc", "db": "اسم_قاعدتك",
              "reads": {"create_partner": {"found": {"op": "count", "model": "res.partner",
                                                     "domain": [["name", "=", "عميل رقيب {run}"]]}}}}
}
```

## قناة برهان المستقلة · `reviewer` (0.10)

بدونها يقرأ برهان الصفحات نفسها في متصفح ثانٍ: يكشف ما يختلف بين جلستين، لا ما يخطئ فيه المحدِّد نفسه. معها يقرأ برهان **ما خُزّن فعلًا** عبر واجهة Odoo البرمجية، بينما يقرأ بصير الواجهة. لا يشتركان في طريقة قراءة، فاتفاقهما دليل، واختلافهما يقول أين الخلل: في العرض أم في البيانات.

| الحقل | المعنى |
|---|---|
| `channel` | `"odoo-rpc"` |
| `db` | اسم قاعدة بيانات Odoo |
| `reads.<حالة>.<حقل>.op` | `count` (عدد السجلات)، `value` (قيمة حقل في أول سجل)، `sum` (مجموع حقل) |
| `model` | نموذج Odoo، مثل `account.move` |
| `domain` | شروط ثلاثية فقط `[حقل، عملية، قيمة]`؛ العمليات: `= != ilike like in not in > < >= <=`؛ و`{run}` يُستبدل |
| `field` | مع `value` و`sum` فقط |

- القراءة فقط مضمونة في البوابة: الاستدعاءات المسموحة `authenticate` و`search_count` و`search_read`، وأي استدعاء آخر (`write`، `create`، `unlink`…) يُرفض ولا يُرسَل.
- يستعمل برهان بيانات الدخول المحفوظة نفسها (كلمة المرور أو مفتاح API من Odoo). الأفضل مستخدم للقراءة فقط إن أمكن.
- الحقول غير المذكورة في `reads` يقرؤها برهان من الواجهة في متصفح B كما في السابق.
- الحكم: اتفقا وطابقا = نجح؛ اتفقا وخالفا = عيب مؤكَّد؛ اختلفا وكلاهما يخالف المرجع = عيب مؤكَّد (الواجهة تعرض قيمة والمخزّن قيمة أخرى، وكلتاهما خطأ)؛ اختلفا وأحدهما يطابق = يحتاج مراجعة.

التسميات (`label`، `name`) هي ما يظهر في واجهة Odoo بلغة حسابك. جرّب الملف أولًا على قاعدة تجريبية.
