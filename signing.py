"""Signed reports (ADR-004): Ed25519 from 0.10, HMAC-SHA256 still verified for earlier reports.

The private key never leaves the reports folder (a 600 file) unless RAQEEB_SIGN_KEY supplies it. The public key goes
into every report and can be handed to anyone: they can check a report and its evidence without being able to sign
one. This module only signs and checks signatures; modes.load_verified re-judges a verified report.

Third-party check:  python signing.py verify <run folder>/report.json --key <public key hex>
A third party checks Ed25519 reports only: an HMAC report (up to 0.9) proves nothing to someone who does not hold
the secret key, so with --key it is refused.
"""
import hashlib, hmac, json, os, re, sys, threading
from pathlib import Path

REPORT_MAX = 64_000
ALG, LEGACY = 'Ed25519', 'HMAC-SHA256'
HEX32 = re.compile(r'[0-9a-f]{64}')
_KEY_LOCK = threading.Lock()


class IntegrityError(ValueError):
    pass


def _canonical(body):
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def _private_file(path, data_hex):
    """Create the key file whole or not at all: write a private temporary file, then link it into place. If another
    caller won the race, its key stands and ours is discarded."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w') as fh:
            fh.write(data_hex)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
    finally:
        os.unlink(tmp)


# ---------------------------------------------------------------- Ed25519
def _private_key(reports_dir, create=True):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    seed = os.environ.get('RAQEEB_SIGN_KEY', '').strip()
    if not seed:
        path = Path(reports_dir) / '.sign_key'
        with _KEY_LOCK:
            if not path.exists():
                if not create:  # verifying never mints a key
                    return None
                _private_file(path, os.urandom(32).hex())
        seed = path.read_text().strip()
        if not HEX32.fullmatch(seed):
            raise IntegrityError(f'signing key file is damaged: {path}')
    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed))


def public_key(reports_dir, create=True):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = _private_key(reports_dir, create)
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex() if key else None


def fingerprint(pub_hex):
    """Short, readable form people compare by eye: the first 16 hex digits of SHA-256(public key), in groups of 4."""
    d = hashlib.sha256(bytes.fromhex(pub_hex)).hexdigest()[:16]
    return ' '.join(d[i:i + 4] for i in range(0, 16, 4))


def sign(body, reports_dir):
    key = _private_key(reports_dir)
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    return {**body, 'integrity': {'alg': ALG, 'key': pub, 'sig': key.sign(_canonical(body)).hex()}}


def _ed25519_ok(pub_hex, sig_hex, body):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex)).verify(bytes.fromhex(sig_hex), _canonical(body))
        return True
    except (InvalidSignature, ValueError):
        return False


# ---------------------------------------------------------------- HMAC (reports up to 0.9)
def _hmac_key(reports_dir):
    env = os.environ.get('RAQEEB_HMAC_KEY', '').strip()
    if env:
        return bytes.fromhex(env)
    path = Path(reports_dir) / '.hmac_key'
    if not path.exists():
        raise IntegrityError('no signing key found for this report')
    return bytes.fromhex(path.read_text().strip())


# ---------------------------------------------------------------- verify
def verify(doc, reports_dir, trusted_key=None):
    """Return the signed body. Ed25519 reports must be signed by `trusted_key`, or by this installation's own key.
    HMAC reports (up to 0.9) verify only locally, against this installation's key, never for a third party."""
    if not isinstance(doc, dict) or not isinstance(doc.get('integrity'), dict):
        raise IntegrityError('report is not signed')
    seal = doc['integrity']
    body = {k: v for k, v in doc.items() if k != 'integrity'}
    if seal.get('alg') == ALG:
        expected = trusted_key or public_key(reports_dir, create=False)
        if not expected:
            raise IntegrityError('no public key to verify this report against')
        if str(seal.get('key')) != expected:
            raise IntegrityError('report was signed by a different key')
        if not _ed25519_ok(expected, str(seal.get('sig')), body):
            raise IntegrityError('report signature does not verify: it was changed after it was issued')
        return body
    if seal.get('alg') == LEGACY:
        if trusted_key:
            raise IntegrityError('HMAC-signed reports (before 0.10) cannot be verified by a third party')
        good = hmac.new(_hmac_key(reports_dir), _canonical(body), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, str(seal.get('mac'))):
            raise IntegrityError('report signature does not verify: it was changed after it was issued')
        return body
    raise IntegrityError('unknown signature algorithm')


def algorithm(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    return (doc.get('integrity') or {}).get('alg')


def main(argv=None):
    """Exit 0: signature and every evidence file check out. 1: not verified. 2: bad arguments.
    3: signature good but an evidence file is missing or changed."""
    import argparse
    ap = argparse.ArgumentParser(description='Verify a Raqeeb report and re-judge it from its own evidence.')
    ap.add_argument('command', choices=['verify'])
    ap.add_argument('report', help='report.json, or error.json of a stopped run')
    ap.add_argument('--key', required=True, help='the public key (hex) the report owner gave you')
    a = ap.parse_args(argv)
    key = a.key.strip().lower()
    if not HEX32.fullmatch(key):
        print('NOT VERIFIED: --key must be 64 hex characters')
        return 2
    path = Path(a.report)
    try:
        if path.stat().st_size > REPORT_MAX:
            raise ValueError('report exceeds size cap')
        body = verify(json.loads(path.read_text(encoding='utf-8')), path.parent.parent, trusted_key=key)
        if body.get('status') == 'error':  # a stopped run: signed record, no cases to re-judge
            print('VERIFIED', fingerprint(key), '·', body.get('run'), '· stopped:', body.get('message', ''))
            return 0
        from modes import for_report
        mode = for_report(body)
        mode.validate(body.get('cases'))
        review = mode.judge(body['cases'], path.parent)
    except (ValueError, OSError) as e:
        print('NOT VERIFIED:', e)
        return 1
    from verdict import overall
    good = sum(r['evidence_valid'] for r in review)
    print('VERIFIED' if good == len(review) else 'SIGNATURE OK, EVIDENCE CHANGED OR MISSING', fingerprint(key), '·',
          body.get('run'), '·', overall(review)[0], '·', good, '/', len(review), 'evidence files match')
    return 0 if good == len(review) else 3


if __name__ == '__main__':
    sys.exit(main())
