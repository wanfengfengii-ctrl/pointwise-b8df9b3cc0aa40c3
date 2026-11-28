from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from rehearsal.transport import request_json, segment
from tests.support import Classroom, Relay, _RelayHandler, call


class DelayingHandler(_RelayHandler):
    def _relay(self, method, body=None):
        relay = self.server.relay
        with relay.lock:
            delay = relay.delay
            if delay is not None and delay[:2] == (method, self.path):
                relay.delay = None
            else:
                delay = None
        if delay is None:
            return super()._relay(method, body)
        response = request_json(relay.site, method, self.path, body)
        delivered, resume = delay[2:]
        delivered.set()
        if response is None or not resume.wait(3):
            self.close_connection = True
            return
        try:
            self.send_json(response[1], response[0])
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class SectionRelay(Relay):
    def __init__(self):
        super().__init__()
        self.delay = None

    def bind(self, site):
        self.site = site
        server = ThreadingHTTPServer(("127.0.0.1", 0), DelayingHandler)
        server.relay = self
        self.url = f"http://127.0.0.1:{server.server_port}"
        return server

    @contextmanager
    def delay_response(self, method, path):
        delivered, resume = Event(), Event()
        delay = (method, path, delivered, resume)
        with self.lock:
            if self.delay is not None:
                raise RuntimeError("a response delay is already armed")
            self.delay = delay
        try:
            yield delivered
        finally:
            with self.lock:
                if self.delay is delay:
                    self.delay = None
            resume.set()


def sample():
    path = Path(__file__).resolve().parents[1] / "samples" / "sections.json"
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def classroom():
    with TemporaryDirectory() as directory:
        room = Classroom(directory)
        room.relay = SectionRelay()
        room.start()
        try:
            yield room
        finally:
            room.stop()


def post(room, path, body, expected=200):
    status, response = call(room.teacher, "POST", path, body)
    if status != expected:
        raise AssertionError((path, expected, status, response))
    return response


def prepare(room, case):
    edition = post(room, "/editions", {"draft_id": case["draft_id"], "rules": case["rules"]})
    post(room, "/rounds", {"round_id": case["round_id"], "edition_id": edition["edition_id"]})
    path = "/rounds/" + segment(case["round_id"])
    for beat in case["beats"]:
        post(room, path + "/beats", beat)
    return path


def preflight():
    case = sample()
    for when, expected in (("before", [1]), ("after", [1, 2])):
        with classroom() as room:
            path = prepare(room, case)
            first = post(room, path + "/shows", {"request_id": "qA", "card_id": "A"})
            room.relay.interrupt(case["round_id"], "qB", when)
            reply = post(room, path + "/shows", {"request_id": "qB", "card_id": "B"}, expected=202)
            attempt = path + "/attempts/qB"
            hidden = request_json(room.relay.url, "GET", attempt)
            status, visible = call(room.site, "GET", path + "/appearances")
            sequences = [row["sequence"] for row in visible["rows"]]
            if (first["sequence"], reply["status"], hidden, status, sequences) != (1, "pending", None, 200, expected):
                raise AssertionError((when, first, reply, hidden, status, visible))
            if when == "before":
                delivered_status, delivered = room.relay.release(case["round_id"], "qB")
                if (delivered_status, delivered.get("status"), delivered.get("sequence")) != (200, "shown", 2):
                    raise AssertionError((delivered_status, delivered))
            print(json.dumps({"interruption": when, "teacher": reply["status"], "site_sequence": sequences}))


if __name__ == "__main__":
    preflight()
