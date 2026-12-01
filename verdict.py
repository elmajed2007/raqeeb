"""Verdict: one decision rule shared by every audit mode (ADR-004).

Each mode says, per observed field, whether BASEER and BURHAN read something, whether they agree, and whether each
reading meets the reference. This module turns that into pass / fail / review. No browser code, no mode knowledge.
"""
import hashlib, re, unicodedata
from datetime import datetime, timezone

# One glossary for every surface (report, UI, model review). Codes are stable; labels are what people read.
CASE_LABEL = {'pass': 'نجح', 'fail': 'فشل', 'review': 'يحتاج مراجعة'}
RUN_LABEL = {'pass': 'ناجح', 'fail': 'لا يطابق التوقعات', 'review': 'يحتاج مراجعة'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


# ---------------------------------------------------------------- normalization (A3-001)
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_BIDI = dict.fromkeys(map(ord, '؜‎‏‪‫‬‭‮⁦⁧⁨⁩'))
_INT = re.compile(r'-?(0|[1-9]\d*)')
_GROUPED = re.compile(r'-?[1-9]\d{0,2}(?:([,٬٬])\d{3})(?:\1\d{3})*')


def normalize_number(text):
    """Strict: '٣٦٠' / '۳۶۰' / '1,200' / '١٬٢٠٠' -> '360' / '1200'. Bidi marks around the number are ignored.
    Malformed renderings ('3 6 0', '36,0', '0360', superscripts, decimals) -> None, so they never pass."""
    if text is None:
        return None
    s = str(text).translate(_BIDI).strip().translate(_DIGITS)
    if _INT.fullmatch(s):
        return str(int(s))
    if _GROUPED.fullmatch(s):
        return str(int(re.sub(r'[,٬٬]', '', s)))
    return None


def same(a, b):
    """Equal after digit normalization for numbers, NFC for text. A missing side is never equal."""
    if a is None or b is None:
        return False
    na, nb = normalize_number(a), normalize_number(b)
    if na is not None and nb is not None:
        return na == nb
    return unicodedata.normalize('NFC', str(a).strip()) == unicodedata.normalize('NFC', str(b).strip())


# ---------------------------------------------------------------- the rule
def field_status(read, agree, examiner_ok, reviewer_ok, independent=False):
    """One field.
    - a side read nothing                      -> review
    - both agree and meet the reference        -> pass
    - both agree and miss it                   -> fail (a confirmed defect)
    - they disagree                            -> review, except when BURHAN read through an independent channel
      (e.g. the platform's stored data) and BOTH readings miss the reference: two sources that cannot share a
      mistake both contradict it -> fail."""
    if not read:
        return 'review'
    if agree:
        return 'pass' if examiner_ok else 'fail'
    if independent and not examiner_ok and not reviewer_ok:
        return 'fail'
    return 'review'


def case_status(statuses, evidence_valid):
    """review beats fail beats pass; evidence that does not verify is always review."""
    statuses = set(statuses)
    if not evidence_valid or 'review' in statuses:
        return 'review'
    return 'fail' if 'fail' in statuses else 'pass'


def evidence_ok(folder, case):
    img = folder / case['evidence']
    return img.is_file() and hashlib.sha256(img.read_bytes()).hexdigest() == case['sha256']


def case_result(case, status, valid, rows):
    return {'id': case['id'], 'status': status, 'label': CASE_LABEL[status], 'evidence_valid': valid,
            'fields': rows, 'evidence': case['evidence']}


def overall(review):
    codes = {r['status'] for r in review}
    code = 'review' if 'review' in codes else 'fail' if 'fail' in codes else 'pass'
    return code, RUN_LABEL[code]


SHA256 = re.compile(r'[0-9a-f]{64}')
