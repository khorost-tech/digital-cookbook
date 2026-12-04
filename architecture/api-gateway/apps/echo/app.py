"""Сервис за шлюзами: отвечает тем, что до него дошло.

GET /<что угодно>   → JSON {path, method, headers}: какой путь и какие заголовки дошли до сервиса
GET /slow...        → то же, но через SLOW_SECONDS секунд (проверка таймаутов шлюза)
GET /verify         → проверка JWT для forwardAuth (Traefik OSS сам JWT не проверяет):
                      200 и X-User-Id = sub или 401
GET /drip...        → 8 байт по одному каждые DRIP_SECONDS секунд: ответ идёт дольше минуты,
                      но паузы между байтами короткие (проверка семантики таймаутов)
"""
import base64
import hashlib
import hmac
import json
import math
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = os.environ['JWT_SECRET'].encode()
ISSUER = 'khorost-stand'
SLOW_SECONDS = int(os.environ.get('SLOW_SECONDS', '20'))
DRIP_SECONDS = int(os.environ.get('DRIP_SECONDS', '9'))


def b64d(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


# Допустимый диапазон отметок времени: от нуля до 2^53 — больше не представимо точно в binary64
# и не встречается в настоящих токенах.
MAX_TIME = 2 ** 53


def number(v):
    """Отметка времени в допустимом диапазоне. Порядок важен: int проверяется сравнением до любого
    преобразования во float (10**400 при преобразовании даёт OverflowError), float — на конечность
    (сравнения < и > с NaN ложны, бесконечность не истекает)."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return 0 <= v <= MAX_TIME
    return isinstance(v, float) and math.isfinite(v) and 0 <= v <= MAX_TIME


def reject_constant(name):
    raise ValueError('нестандартная константа JSON ' + name)


def verify(auth):
    """sub из верного HS256-токена или None: подпись, iss, обязательный числовой exp, nbf, если есть."""
    if not auth or not auth.startswith('Bearer '):
        return None
    try:
        head, body, sig = auth[len('Bearer '):].split('.')
        if json.loads(b64d(head)).get('alg') != 'HS256':
            return None
        good = hmac.new(SECRET, (head + '.' + body).encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(good, b64d(sig)):
            return None
        # NaN, Infinity, -Infinity — не JSON по RFC 8259, а json.loads их по умолчанию принимает
        claims = json.loads(b64d(body), parse_constant=reject_constant)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(claims, dict) or claims.get('iss') != ISSUER:
        return None
    now = time.time()
    if not number(claims.get('exp')) or claims['exp'] < now:
        return None
    if 'nbf' in claims and (not number(claims['nbf']) or claims['nbf'] > now):
        return None
    sub = claims.get('sub')
    return sub if isinstance(sub, str) else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def reply(self, code, body, headers=()):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith('/verify'):
            sub = verify(self.headers.get('Authorization'))
            if sub is None:
                return self.reply(401, {'error': 'invalid token'})
            return self.reply(200, {'sub': sub}, [('X-User-Id', sub)])
        if self.path.startswith('/drip'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', '8')
            self.end_headers()
            for i in range(8):
                if i:
                    time.sleep(DRIP_SECONDS)
                self.wfile.write(b'x')
                self.wfile.flush()
            return
        if self.path.startswith('/slow'):
            time.sleep(SLOW_SECONDS)
        self.reply(200, {'path': self.path, 'method': self.command,
                         'headers': {k.lower(): v for k, v in self.headers.items()}})

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
