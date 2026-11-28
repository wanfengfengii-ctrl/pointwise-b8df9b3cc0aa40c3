from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
import json
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

from lesson.rules import ContractError


_HTTP_STATUS = {'pending': 202, 'invalid': 400, 'not_found': 404,
                'conflict': 409, 'terminated': 409, 'rejected': 422}


def route_parts(path):
    return tuple(unquote(part) for part in urlsplit(path).path.strip('/').split('/') if part)


def segment(value):
    return quote(value, safe='')


def request_json(base_url, method, path, body=None, timeout=3):
    data = None if body is None else json.dumps(body).encode('utf-8')
    request = Request(base_url + path, data=data, method=method,
                      headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        try:
            response = urlopen(request, timeout=timeout)
        except HTTPError as error:
            response = error
        with response:
            result = json.loads(response.read())
            if isinstance(result, dict):
                return response.status, result
    except (OSError, HTTPException, ValueError):
        return None
    return None


class JSONHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def read_body(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 8 * 1024 * 1024:
                raise ValueError
            body = json.loads(self.rfile.read(size))
        except (ValueError, OSError) as error:
            raise ContractError('invalid_json', 'invalid') from error
        if not isinstance(body, dict):
            raise ContractError('expected_object', 'invalid')
        return body

    def send_json(self, result, status=None):
        payload = json.dumps(result).encode('utf-8')
        self.send_response(_HTTP_STATUS.get(result['status'], 200) if status is None else status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def handle_route(self, router, read_body=False):
        try:
            body = self.read_body() if read_body else None
            result = router(route_parts(self.path), body)
        except ContractError as error:
            result = error.result
        try:
            self.send_json(result)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class SiteClient:
    def __init__(self, base_url):
        parsed = urlsplit(base_url)
        if (parsed.scheme != 'http' or parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}
                or parsed.port is None or parsed.username is not None or parsed.password is not None
                or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
            raise ValueError('site address must be a loopback HTTP origin with a port')
        self.base_url = base_url.rstrip('/')

    def show(self, request):
        return self._attempt('POST', request.round_id, request.request_id,
                             {'card_id': request.card_id, 'authorization': request.authorization})

    def lookup(self, round_id, request_id):
        return self._attempt('GET', round_id, request_id)

    def resolve(self, request):
        return self._attempt('POST', request.round_id, request.request_id,
                             {'card_id': request.card_id}, suffix='/resolve')

    def _attempt(self, method, round_id, request_id, body=None, suffix=''):
        path = f'/rounds/{segment(round_id)}/attempts/{segment(request_id)}{suffix}'
        response = request_json(self.base_url, method, path, body)
        return None if response is None else response[1]

    def read_appearances(self, round_id):
        response = request_json(self.base_url, 'GET', f'/rounds/{segment(round_id)}/appearances')
        if response is None or response[1].get('status') != 'appearances':
            return None
        return response[1]['rows']

    def read_mark(self, round_id, mark_id):
        return request_json(
            self.base_url, 'GET',
            f'/rounds/{segment(round_id)}/marks/{segment(mark_id)}')
