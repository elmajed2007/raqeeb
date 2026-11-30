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

`{run}` في أي قيمة أو مسار يُستبدل برمز التشغيل.

## مثال Odoo 17: إنشاء عميل والتحقق منه

```json
{
 "name": "Odoo — العملاء",
 "origin": "http://localhost:8069",
 "login": {"path": "/web/login"},
 "cases": [
  {"id": "create_partner", "label": "إنشاء عميل والتحقق من ظهوره",
   "steps": [{"action": "goto", "path": "/odoo/action-base.action_partner_form/new"},
             {"action": "fill", "label": "Name", "value": "عميل رقيب {run}"},
             {"action": "click", "role": "button", "name": "Save manually"}],
   "verify": [{"action": "goto", "path": "/odoo/action-base.action_partner_form?view_type=list"}],
   "observe": [{"field": "found", "name": "العميل في القائمة", "kind": "count",
                "selector": "td:has-text('عميل رقيب {run}')", "expected": "1"}]}
 ]
}
```

التسميات (`label`، `name`) هي ما يظهر في واجهة Odoo بلغة حسابك. جرّب الملف أولًا على قاعدة تجريبية.
