import http.client
import os
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

from app import App, averages_html, board_html, join_url
from scoring import standings
from qr import matrix, svg
from store import League


class Client:
    def __init__(self, port: int):
        self.port = port
        self.cookie = ""

    def go(self, method: str, path: str, form: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        body = None
        if self.cookie:
            headers["Cookie"] = self.cookie
        if form is not None:
            body = urlencode(form)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        cookie = resp.getheader("Set-Cookie")
        if cookie:
            self.cookie = cookie.split(";", 1)[0]
        status = resp.status
        location = resp.getheader("Location")
        conn.close()
        return status, raw, location

    def body(self, path: str) -> tuple[int, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path)
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
        conn.close()
        return status, raw

    def follow(self, method: str, path: str, form: dict | None = None):
        seen = 0
        while seen < 5:
            status, raw, location = self.go(method, path, form)
            if status not in (301, 302, 303, 307, 308) or not location:
                return status, raw
            method = "GET"
            path = location
            form = None
            seen += 1
        raise AssertionError("too many redirects")


def csrf_of(page: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', page)
    if not match:
        raise AssertionError("page has no csrf token")
    return match.group(1)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.league = League(Path(self.dir.name) / "league.sqlite")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), App(self.league, b"k" * 32).handler())
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.dir.cleanup()

    def join(self, name: str) -> Client:
        client = Client(self.port)
        _status, page = client.follow("GET", "/login")
        client.follow(
            "POST",
            "/join",
            {"csrf": csrf_of(page), "name": name, "password": "fairway1"},
        )
        return client

    def test_the_admin_can_correct_another_golfer_and_a_player_cannot(self):
        guest = Client(self.port)
        _status, login = guest.follow("GET", "/login")
        self.assertIn("The admin does not play", login)
        self.assertNotIn("The first golfer is the admin", login)

        ada = self.join("Ada")
        _status, ada_page = ada.follow("GET", "/enter")
        self.assertIn("Fix scores", ada_page)
        self.assertIn('href="/enter#last-year"', ada_page)
        self.assertIn("No golfer has joined yet", ada_page)
        self.assertNotIn("Fix a score", ada_page)
        self.assertNotIn("This year", ada_page)
        self.assertNotIn('action="/score"', ada_page)
        self.assertIn(">Scores</a>", ada_page)
        ada.follow(
            "POST",
            "/score",
            {"csrf": csrf_of(ada_page), "week": "1", "strokes": "80"},
        )
        self.assertNotIn((1, 1), self.league.scores())
        _status, blocked_play = ada.follow("GET", "/enter?err=play")
        self.assertIn("The admin does not play", blocked_play)
        _status, home = ada.follow("GET", "/")
        self.assertNotIn("<h2>Ada</h2>", home)
        self.assertIn("The card is empty", home)
        self.assertNotIn("1 golfer", home)

        bea = self.join("Bea")
        _status, bea_page = bea.follow("GET", "/enter")
        self.assertNotIn("Fix a score", bea_page)
        self.assertNotIn("Fix scores", bea_page)
        self.assertIn("This year", bea_page)
        self.assertIn('action="/score"', bea_page)

        _status, ada_later = ada.follow("GET", "/enter")
        self.assertIn("Last year for Bea", ada_later)
        self.assertIn("Fix a score", ada_later)
        self.assertNotIn("This year", ada_later)
        self.assertNotIn('action="/score"', ada_later)
        self.assertNotIn(">Ada</option>", ada_later)
        self.assertIn(">Bea</option>", ada_later)
        self.assertNotIn(">My scores</a>", ada_later)

        ada.follow(
            "POST",
            "/fix-score",
            {"csrf": csrf_of(ada_page), "player": "2", "week": "1", "strokes": "91"},
        )
        self.assertEqual(self.league.scores()[(2, 1)], 91)
        _status, fixed = ada.follow("GET", "/enter?golfer=2")
        self.assertIn("Last year for Bea", fixed)
        self.assertIn('value="91"', fixed)
        last_form = fixed.split('action="/fix-prior"', 1)[1].split("</form>", 1)[0]
        self.assertIn('<select name="player"', last_form)
        self.assertIn('value="2" selected', last_form)
        self.assertNotIn('type="hidden" name="player"', last_form)

        _status, cleared = ada.follow(
            "POST",
            "/fix-score",
            {"csrf": csrf_of(ada_page), "player": "2", "week": "1", "strokes": ""},
        )
        self.assertNotIn((2, 1), self.league.scores())
        self.assertIn("Week 1 taken off the card.", cleared)

        slots = {f"s{slot}": str(80 + slot) for slot in range(1, 11)}
        ada.follow(
            "POST",
            "/fix-prior",
            {"csrf": csrf_of(ada_page), "player": "2", **slots},
        )
        self.assertEqual(self.league.priors()[(2, 1)], 81)
        ada.follow(
            "POST",
            "/fix-prior",
            {"csrf": csrf_of(ada_page), "player": "1", **slots},
        )
        self.assertNotIn((1, 1), self.league.priors())
        self.assertEqual(self.league.priors()[(2, 1)], 81)
        ada.follow(
            "POST",
            "/fix-score",
            {"csrf": csrf_of(ada_page), "player": "1", "week": "3", "strokes": "70"},
        )
        self.assertNotIn((1, 3), self.league.scores())

        _status, blocked = bea.follow(
            "POST",
            "/prior",
            {"csrf": csrf_of(bea_page), "s1": "70", "s2": "71", "s3": "72", "s4": "73", "s5": "74", "s6": "75", "s7": "76", "s8": "77", "s9": "78", "s10": "79"},
        )
        self.assertEqual(self.league.priors(), {(2, slot): 80 + slot for slot in range(1, 11)})
        self.assertIn("Only the admin enters last year's 10 scores.", blocked)
        self.assertNotIn('action="/prior"', blocked)
        self.assertNotIn("Save last year", blocked)

        bea.follow(
            "POST",
            "/score",
            {"csrf": csrf_of(bea_page), "week": "4", "strokes": "88"},
        )
        self.assertEqual(self.league.scores()[(2, 4)], 88)
        _status, posted = bea.follow("GET", "/enter")
        self.assertIn("Posted", posted)
        self.assertNotIn('aria-label="Week 4 score"', posted)
        bea.follow(
            "POST",
            "/score",
            {"csrf": csrf_of(bea_page), "week": "4", "strokes": "99"},
        )
        self.assertEqual(self.league.scores()[(2, 4)], 88)
        _status, kept = bea.follow("GET", "/enter?err=posted")
        self.assertIn("That week is already on the card.", kept)

        bea.follow(
            "POST",
            "/fix-score",
            {"csrf": csrf_of(bea_page), "player": "2", "week": "3", "strokes": "70"},
        )
        self.assertNotIn((2, 3), self.league.scores())
        _status, refused = bea.follow("GET", "/enter?err=admin")
        self.assertIn("Only the admin can change another golfer", refused)

        self.league.save_score(1, 2, 70)
        _status, home = ada.follow("GET", "/")
        self.assertIn("1 golfer", home)
        self.assertIn("<h2>Bea</h2>", home)
        self.assertNotIn("<h2>Ada</h2>", home)
        self.assertNotIn(">70<", home)
        self.assertIn(">88<", home)

    def test_the_join_page_stays_open_after_seven_golfers(self):
        for number in range(1, 8):
            self.league.add_player(f"Golfer {number}", "fairway1")
        client = Client(self.port)
        _status, page = client.follow("GET", "/login")
        self.assertIn("Join the league", page)
        self.assertNotIn("The league is full", page)
        client.follow(
            "POST",
            "/join",
            {"csrf": csrf_of(page), "name": "Golfer 8", "password": "fairway1"},
        )
        self.assertEqual(self.league.player_count(), 8)

    def test_the_join_code_opens_the_login_page(self):
        sample = "https://league.example/login"
        picture = svg(sample)
        grid = matrix(sample)
        self.assertIn("<path", picture)
        self.assertIn('aria-label="Join QR code"', picture)
        self.assertEqual(len(grid), len(grid[0]))
        self.assertEqual(grid, matrix(sample))
        self.assertGreaterEqual(len(matrix("x" * 213)), 21)
        with self.assertRaises(ValueError):
            svg("x" * 400)

        class Fake:
            def __init__(self, host, proto="", port=8780):
                self.headers = {"Host": host, "X-Forwarded-Proto": proto}
                self.server = type("S", (), {"server_address": ("0.0.0.0", port)})()

        saved = os.environ.pop("RENDER_EXTERNAL_URL", None)
        try:
            self.assertEqual(join_url(Fake("192.168.1.20:8780")), "http://192.168.1.20:8780/login")
            self.assertEqual(join_url(Fake("league.example", "https")), "https://league.example/login")
            local = join_url(Fake("127.0.0.1:9999", port=9999))
            self.assertNotIn("127.0.0.1", local)
            self.assertTrue(local == "" or local.endswith(":9999/login"))
            os.environ["RENDER_EXTERNAL_URL"] = "https://cards.example/"
            self.assertEqual(join_url(Fake("127.0.0.1:1")), "https://cards.example/login")
        finally:
            if saved is None:
                os.environ.pop("RENDER_EXTERNAL_URL", None)
            else:
                os.environ["RENDER_EXTERNAL_URL"] = saved

        client = Client(self.port)
        os.environ["RENDER_EXTERNAL_URL"] = "https://league.example"
        try:
            status, page = client.follow("GET", "/join-code")
        finally:
            os.environ.pop("RENDER_EXTERNAL_URL", None)
        self.assertEqual(status, 200)
        self.assertIn("<svg", page)
        self.assertIn("https://league.example/login", page)
        self.assertIn("creates a password", page)
        self.assertIn("Print this page", page)
        self.assertIn("window.print()", page)
        self.assertIn("Any phone can scan this.", page)
        self.assertNotIn("127.0.0.1", page)
        status, css, _location = client.go("GET", "/style.css")
        self.assertEqual(status, 200)
        self.assertIn("@media print", css)
        self.assertIn("3.8in", css)
        status, local_page = client.follow("GET", "/join-code")
        self.assertEqual(status, 200)
        self.assertIn("this Wi-Fi", local_page)
        self.assertNotIn("127.0.0.1", local_page)
        _status, home = client.follow("GET", "/")
        self.assertIn('href="/join-code"', home)
        self.assertIn('href="/averages"', home)
        status, averages = client.follow("GET", "/averages")
        self.assertEqual(status, 200)
        self.assertIn("No golfer has joined yet", averages)
        self.assertNotIn('class="wkavg"', home)
        _status, login = client.follow("GET", "/login")
        self.assertIn('href="/join-code"', login)

    def test_the_home_screen_app_is_served(self):
        client = Client(self.port)
        status, page = client.follow("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn('rel="manifest"', page)
        self.assertIn('apple-mobile-web-app-capable', page)
        self.assertIn('serviceWorker.register("/sw.js")', page)
        self.assertIn("Add to Home Screen", page)
        status, manifest, _location = client.go("GET", "/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn('"display": "standalone"', manifest)
        self.assertIn("/icon-192.png", manifest)
        self.assertIn("/icon-512.png", manifest)
        status, script, _location = client.go("GET", "/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("fetch", script)
        for path in ("/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
            status, body = client.body(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(body.startswith(b"\x89PNG"), path)


class AveragePageTests(unittest.TestCase):
    def test_the_card_shows_only_the_score(self):
        players = [{"id": 1, "name": "Bea"}]
        priors = {(1, slot): 79 + slot for slot in range(1, 11)}
        scores = {(1, week): 70 for week in range(2, 12)}
        scores[(1, 1)] = 84
        rows = standings(players, scores, priors)
        card = board_html(rows, None, 1)
        averages = averages_html(rows)
        self.assertIn('<span class="wk">1</span><span class="score best met">84</span>', card)
        self.assertNotIn("wkavg", card)
        self.assertIn('class="score met">84.5</span>', averages)
        self.assertNotIn(">84</span>", averages)
        self.assertIn("Current average 70.0", averages)


if __name__ == "__main__":
    unittest.main()
