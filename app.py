"""Golf league site. Run: python app.py

Any number of golfers, 25 weeks. Each golfer posts a new score for
the week. The first account is the admin and does not play. The admin
enters last year's 10 scores and can correct a score. The average uses
the 10 most recent scores.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from backup import BackupError, configured, restore, save
from qr import svg
from scoring import PRIOR_SLOTS, SEASON_LENGTH, SEASON_WEEKS, format_average, format_points, standings
from store import League, LeagueError, clean_name, clean_score

ROOT = Path(__file__).resolve().parent
COOKIE = "league"
ERRORS = {
    "login": "That name and password do not match.",
    "name": "Use a name, 2 to 40 characters.",
    "admin": "Only the admin can change another golfer's score.",
    "prior": "Only the admin enters last year's 10 scores.",
    "posted": "That week is already on the card. The admin can change it.",
    "missing": "That golfer is not on the card.",
    "taken": "That name is already in the league.",
    "password": "Use a password of 8 to 80 characters.",
    "score": "Enter a score from 30 to 200.",
    "week": f"Pick a week from 1 to {SEASON_LENGTH}.",
    "csrf": "The page expired. Try that again.",
    "auth": "Log in to post a score.",
    "play": "The admin does not play. Correct a golfer's score from Fix scores.",
    "stored": "Storage did not take that change. Try it again.",
}


def esc(value) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def same(left, right) -> bool:
    left = "" if left is None else str(left)
    right = "" if right is None else str(right)
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def sign(secret: bytes, payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def unsign(secret: bytes, token: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    expected = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
    if len(expected) != len(sig) or not hmac.compare_digest(expected, sig):
        return None
    pad = "=" * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(body + pad))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or int(data.get("exp", 0)) < time.time():
        return None
    return data


def lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def first_port(start: int) -> int:
    for port in range(start, start + 20):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            continue
        else:
            return port
        finally:
            sock.close()
    raise SystemExit("No free port from 8780.")


def hosted() -> bool:
    return os.environ.get("RENDER") == "true"


_PUBLIC_HOST = re.compile(r"^[A-Za-z0-9.-]+(?::\d+)?$")


def join_url(handler) -> str:
    """Address a phone can open. A loopback host is no use in a camera."""
    external = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if external.startswith("http://") or external.startswith("https://"):
        return external + "/login"
    host = (handler.headers.get("Host") or "").strip()
    name = host.split(":", 1)[0].lower()
    loopback = name == "localhost" or name.startswith("127.")
    if _PUBLIC_HOST.match(host) and not loopback:
        proto = (handler.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        scheme = "https" if proto == "https" else "http"
        return f"{scheme}://{host}/login"
    ip = lan_ip()
    if ip.startswith("127."):
        return ""
    return f"http://{ip}:{handler.server.server_address[1]}/login"


def cookie_suffix() -> str:
    if hosted():
        return "; Secure"
    return ""


def layout(title: str, body: str, user: dict | None, notice: str, warn: bool) -> bytes:
    who = ""
    if user:
        if user.get("admin"):
            enter = '<a href="/enter">Scores</a><a href="/enter#last-year">Last year</a><a href="/enter#fix">Fix scores</a>'
        else:
            enter = '<a href="/enter">My scores</a>'
        who = (
            f"{enter}"
            f'<form method="post" action="/logout"><button class="link" type="submit">Log out</button></form>'
        )
    else:
        who = '<a href="/login">Log in</a>'
    banner = ""
    if notice:
        kind = "warn" if warn else ""
        banner = f'<p class="banner {kind}">{esc(notice)}</p>'
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#1d4734">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="League">
<title>{esc(title)}</title>
<link rel="stylesheet" href="/style.css">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
</head>
<body>
<div class="wrap">
<header class="top">
  <div>
    <p class="eyebrow">25 weeks</p>
    <h1>Golf League</h1>
  </div>
  <nav>
    <a href="/">Card</a>
    <a href="/averages">Averages</a>
    <a href="/join-code">Join code</a>
    {who}
  </nav>
</header>
{banner}
{body}
<div id="install" hidden>
  <p id="install-text">Add League to your home screen. It opens like an app.</p>
  <button type="button" id="install-go" class="primary">Add to home screen</button>
  <button type="button" id="install-hide" class="link">Not now</button>
</div>
<footer>{'Each golfer signs in and posts their own score. After a quiet stretch, the first open can take a minute.' if hosted() else 'Scores stay on the computer that is running this page. Phones on the same Wi-Fi can open the address printed in the console.'}</footer>
</div>
<script>
(function () {{
  var box = document.getElementById("install");
  var text = document.getElementById("install-text");
  var go = document.getElementById("install-go");
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
  if (!box || standalone || localStorage.getItem("league-install") === "hide") {{
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
    return;
  }}
  var ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  document.getElementById("install-hide").addEventListener("click", function () {{
    localStorage.setItem("league-install", "hide");
    box.hidden = true;
  }});
  window.addEventListener("beforeinstallprompt", function (event) {{
    if (ios) return;
    event.preventDefault();
    box._prompt = event;
    text.textContent = "Add League to your home screen. It opens like an app.";
    go.hidden = false;
    box.hidden = false;
  }});
  go.addEventListener("click", function () {{
    if (!box._prompt) return;
    box._prompt.prompt();
    box._prompt.userChoice.then(function () {{
      box.hidden = true;
      box._prompt = null;
    }});
  }});
  if (ios) {{
    text.textContent = "In Safari, tap Share, then Add to Home Screen.";
    go.hidden = true;
    box.hidden = false;
  }}
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
}})();
</script>
</body>
</html>
"""
    return html.encode("utf-8")


def score_cell(label: int, strokes: int | None, marks: list[str], counting: set[int] | None) -> str:
    """counting is the set of labels in the current average. None means it is not ready."""
    shown = "·" if strokes is None else str(strokes)
    li = ""
    if strokes is not None and counting is not None:
        li = "counts" if label in counting else "aside"
    span = " ".join(["score", *marks])
    li_attr = f' class="{li}"' if li else ""
    return f'<li{li_attr}><span class="wk">{label}</span><span class="{span}">{shown}</span></li>'


def board_html(rows: list[dict], user: dict | None, count: int) -> str:
    best = {}
    for week in SEASON_WEEKS:
        posted = [row["scores"][week] for row in rows if row["scores"][week] is not None]
        if posted:
            best[week] = min(posted)
    cards = []
    for row in rows:
        mine = " mine" if user and user["id"] == row["id"] else ""
        cells = []
        for week in SEASON_WEEKS:
            strokes = row["scores"][week]
            classes = []
            if strokes is not None and strokes == best.get(week):
                classes.append("best")
            if row["met"].get(week):
                classes.append("met")
            cells.append(score_cell(
                week,
                strokes,
                classes,
                row["week_in"] if row["average"] is not None else None,
            ))
        prior_cells = []
        for slot in PRIOR_SLOTS:
            prior = row["priors"][slot]
            prior_cells.append(score_cell(slot, prior, [], row["prior_in"] if row["average"] is not None else None))
        cards.append(
            f'''<article class="golfer{mine}">
  <div class="head"><p class="rank">#{row["rank"]}</p><h2>{esc(row["name"])}</h2></div>
  <div class="stats">
    <div><b>{format_points(row["points"])}</b><span>points</span></div>
    <div><b>{format_average(row["average"])}</b><span>average</span></div>
  </div>
  <p class="note">{esc(row["average_note"])}{"" if row["rounds"] == 0 else f' {row["rounds"]} posted. {format_points(row["match_points"])} from matches, {format_points(row["average_points"])} for the average.'}</p>
  <p class="year">Last year</p>
  <ol class="weeks prior">{"".join(prior_cells)}</ol>
  <p class="year">This year</p>
  <ol class="weeks season">{"".join(cells)}</ol>
</article>'''
        )
    if not cards:
        cards.append('<div class="empty"><p>The card is empty. The first account is the admin and does not play. Each golfer joins from this page, creates a password, and posts a score for each new week. The admin enters last year\'s scores and can correct a week.</p></div>')
    if count == 1:
        heading = "1 golfer. How scoring works."
    elif count:
        heading = f"{count} golfers. How scoring works."
    else:
        heading = "How scoring works."
    return f'''
<p class="rules"><details>
<summary>{heading}</summary>
<p>The season is 25 weeks. The admin enters 10 scores from last year, oldest first. The highest score and the lowest score come out. The middle 8 is the average you shoot at in week 1.</p>
<p>Each score you post this year pushes the oldest score off. The average at the top of the card stays the middle 8 of the 10 most recent scores. A missed week does not take a place in those 10. Green scores are the ones in that average. A line through a score means it is out.</p>
<p>Each week keeps its own average on the Averages page. A score entered late is judged on that week's average, for you and for every other golfer, even when the average at the top has changed. You get one point when your score is the same as that week's average, or lower. An underlined score met it.</p>
<p>Each week you play a match against every other golfer who posted a score. The lower score wins one point. The same score splits that point, half each. A missed week is zero. The best score each week is marked.</p>
</details></p>
<p class="join-link"><a href="/averages">Week averages</a></p>
<p class="join-link"><a href="/join-code">Print a QR code for members to join</a></p>
{('<p class="join-link"><a href="/enter#last-year">Enter last year\'s scores</a></p>') if user and user.get("admin") else ""}
{('<p class="legend">Green scores count in the current average. A line through a score means it does not.</p>') if cards and not cards[0].startswith('<div class="empty"') else ""}
<div class="board">{"".join(cards)}</div>
'''


def login_html(count: int, csrf: str) -> str:
    note = "This name is how the card lists you."
    if count == 0:
        note = "The first account is the admin. The admin does not play. Golfers join after that and post their own scores."
    join = f'''<form class="card" method="post" action="/join">
  <h3>Create your password</h3>
  <p class="note">{note}</p>
  <input type="hidden" name="csrf" value="{esc(csrf)}">
  <label>Name<input name="name" autocomplete="username" required></label>
  <label>Password<input name="password" type="password" autocomplete="new-password" required></label>
  <button class="primary" type="submit">Join the league</button>
</form>'''
    return f'''<p class="join-link"><a href="/join-code">Print a QR code for members to join</a></p>
<div class="panel two">
{join}
<form class="card" method="post" action="/login">
  <h3>Log in</h3>
  <p class="note">The admin does not play. The admin enters last year's 10 scores and can correct a week. A golfer posts a new score each week.</p>
  <input type="hidden" name="csrf" value="{esc(csrf)}">
  <label>Name<input name="name" autocomplete="username" required></label>
  <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
  <button class="primary" type="submit">Log in</button>
</form>
</div>'''


def join_code_html(url: str) -> str:
    if not url:
        return '''<section class="qr">
  <h2>Scan to join</h2>
  <p>This computer has no Wi-Fi address for a code. Open the address printed in the console.</p>
</section>'''
    if url.startswith("https://"):
        reach = "Any phone can scan this."
    else:
        reach = "This sign works on this Wi-Fi while this computer is running."
    return f'''<section class="qr">
  <p class="eyebrow">Golf League</p>
  <h2>Scan to join</h2>
  <p class="no-print">Point a phone camera at this code. It opens the page where a golfer creates a password. {esc(reach)} Print this page and hang it where everyone can see it.</p>
  {svg(url)}
  <p class="url">{esc(url)}</p>
  <p class="print-only">Create a password, then post your score each week.</p>
  <p class="print-only">{esc(reach)}</p>
  <button type="button" class="primary no-print" onclick="window.print()">Print this page</button>
</section>'''


def golfer_options(golfers: list[dict], selected: dict) -> str:
    options = []
    for golfer in golfers:
        mark = " selected" if golfer["id"] == selected["id"] else ""
        options.append(f'<option value="{golfer["id"]}"{mark}>{esc(golfer["name"])}</option>')
    return "".join(options)


def golfer_picker(golfers: list[dict], selected: dict) -> str:
    return f'''<form class="picker" method="get" action="/enter">
  <label>Golfer<select name="golfer" onchange="location='/enter?golfer=' + encodeURIComponent(this.value) + '#fix'">{golfer_options(golfers, selected)}</select></label>
  <button class="primary" type="submit">Show this golfer</button>
</form>'''


def last_year_html(golfers: list[dict], selected: dict, priors: dict, csrf: str) -> str:
    fields = []
    for slot in PRIOR_SLOTS:
        current = priors.get((selected["id"], slot))
        value = "" if current is None else str(current)
        fields.append(
            f'''<li>
  <label>{slot}<input name="s{slot}" inputmode="numeric" value="{esc(value)}" aria-label="Last year {slot} for {esc(selected["name"])}"></label>
</li>'''
        )
    return f'''<section class="score-list" id="last-year">
  <h3>Last year for {esc(selected["name"])}</h3>
  <p class="note">Enter the 10 scores from last year. Put the oldest in 1 and the newest in 10. The high score and the low score come out. Leave a box empty to clear that round. Saving writes these scores to the golfer named in the list.</p>
  <form method="post" action="/fix-prior">
    <input type="hidden" name="csrf" value="{esc(csrf)}">
    <div class="picker">
      <label>Golfer<select name="player">{golfer_options(golfers, selected)}</select></label>
      <button class="primary" type="button" onclick="location='/enter?golfer=' + encodeURIComponent(this.form.querySelector('[name=player]').value) + '#last-year'">Show this golfer</button>
    </div>
    <ol class="prior-entry">{"".join(fields)}</ol>
    <button class="primary" type="submit">Save last year</button>
  </form>
</section>'''


def averages_html(rows: list[dict]) -> str:
    """One number per week: the average that week was played against."""
    if not rows:
        return '''<div class="empty"><p>No golfer has joined yet. Each week's average shows here after a golfer joins and last year's 10 scores are entered.</p></div>'''
    cards = []
    for row in rows:
        cells = []
        for week in SEASON_WEEKS:
            target = row["week_targets"].get(week)
            shown = "·" if target is None else format_average(target)
            mark = " met" if row["met"].get(week) else ""
            cells.append(f'<li><span class="wk">{week}</span><span class="score{mark}">{shown}</span></li>')
        cards.append(
            f'''<article class="golfer">
  <div class="head"><h2>{esc(row["name"])}</h2></div>
  <p class="note">Current average {format_average(row["average"])}. {esc(row["average_note"])}</p>
  <ol class="weeks season">{"".join(cells)}</ol>
</article>'''
        )
    return f'''
<p class="note">Each number is the average that golfer carried into that week. A score entered late is judged on that number, even when the current average has changed. An underlined number was met.</p>
<div class="board">{"".join(cards)}</div>
'''


def fix_html(golfers: list[dict], selected: dict, scores: dict, csrf: str) -> str:
    rows = []
    for week in SEASON_WEEKS:
        current = scores.get((selected["id"], week))
        value = "" if current is None else str(current)
        rows.append(
            f'''<li>
  <form class="week" method="post" action="/fix-score" onsubmit="var pick=document.querySelector('#fix select[name=golfer]'); if (pick) this.querySelector('[name=player]').value=pick.value;">
    <span>Week {week}</span>
    <input name="strokes" inputmode="numeric" value="{esc(value)}" placeholder="Score" aria-label="Fix week {week} for {esc(selected["name"])}">
    <input type="hidden" name="csrf" value="{esc(csrf)}">
    <input type="hidden" name="player" value="{selected["id"]}">
    <input type="hidden" name="week" value="{week}">
    <button class="save" type="submit">Save</button>
  </form>
</li>'''
        )
    return f'''<section class="score-list" id="fix">
  <h3>Fix a score</h3>
  <p class="note">Correct a week for {esc(selected["name"])}. A late score uses that week's average from the Averages page. Leave a box empty and save it to take that score off the card.</p>
  {golfer_picker(golfers, selected)}
  <ol>{"".join(rows)}</ol>
</section>'''


def enter_html(
    user: dict,
    scores: dict,
    priors: dict,
    csrf: str,
    golfers: list[dict] | None = None,
    selected: dict | None = None,
) -> str:
    if user.get("admin"):
        if not golfers or selected is None:
            return f'''<section class="score-list" id="last-year">
  <h3>Scores</h3>
  <p class="note" id="fix">No golfer has joined yet. A golfer joins from the card and creates a password. Then you can enter last year's 10 scores and correct a week.</p>
  <input type="hidden" name="csrf" value="{esc(csrf)}">
</section>'''
        return (
            last_year_html(golfers, selected, priors, csrf)
            + fix_html(golfers, selected, scores, csrf)
        )
    rows = []
    for week in SEASON_WEEKS:
        current = scores.get((user["id"], week))
        if current is None:
            rows.append(
                f'''<li>
  <form class="week" method="post" action="/score">
    <span>Week {week}</span>
    <input name="strokes" inputmode="numeric" placeholder="Score" aria-label="Week {week} score">
    <input type="hidden" name="csrf" value="{esc(csrf)}">
    <input type="hidden" name="week" value="{week}">
    <button class="save" type="submit">Save</button>
  </form>
</li>'''
            )
        else:
            rows.append(
                f'''<li>
  <div class="week posted">
    <span>Week {week}</span>
    <span class="posted-score">{current}</span>
    <span class="posted-note">Posted</span>
  </div>
</li>'''
            )
    return f'''<section class="score-list">
  <h3>{esc(user["name"])}</h3>
  <h3>This year</h3>
  <p class="note">Enter the gross score for a week that is still open. A score at that week's average, or lower, is worth a point. Week averages are on the Averages page. A posted score stays until the admin changes it.</p>
  <ol>{"".join(rows)}</ol>
</section>'''


class App:
    def __init__(self, league: League, secret: bytes):
        self.league = league
        self.secret = secret

    def handler(self):
        app = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                app.get(self)

            def do_POST(self):
                app.post(self)

            def log_message(self, fmt, *args):
                print("[league]", self.address_string(), fmt % args)

        return Handler

    def get(self, handler: BaseHTTPRequestHandler):
        path = urlparse(handler.path).path
        if path == "/health":
            body = b"ok"
            handler.send_response(200)
            handler.send_header("Content-Type", "text/plain; charset=utf-8")
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)
            return
        if path == "/style.css":
            self.file(handler, ROOT / "web" / "style.css", "text/css; charset=utf-8")
            return
        if path == "/manifest.webmanifest":
            self.file(handler, ROOT / "web" / "manifest.webmanifest", "application/manifest+json")
            return
        if path == "/sw.js":
            self.file(handler, ROOT / "web" / "sw.js", "text/javascript; charset=utf-8", "no-cache")
            return
        if path == "/icon-192.png":
            self.file(handler, ROOT / "web" / "icon-192.png", "image/png")
            return
        if path == "/icon-512.png":
            self.file(handler, ROOT / "web" / "icon-512.png", "image/png")
            return
        if path == "/apple-touch-icon.png":
            self.file(handler, ROOT / "web" / "apple-touch-icon.png", "image/png")
            return
        user, session = self.user(handler)
        query = parse_qs(urlparse(handler.path).query)
        notice, warn = self.notice(query)
        if path == "/join-code":
            self.html(handler, "Join code", join_code_html(join_url(handler)), user, notice, warn)
            return
        if path == "/":
            golfers = self.league.golfers()
            body = board_html(
                standings(golfers, self.league.scores(), self.league.priors()),
                user,
                len(golfers),
            )
            self.html(handler, "Golf League", body, user, notice, warn)
            return
        if path == "/averages":
            golfers = self.league.golfers()
            body = averages_html(standings(golfers, self.league.scores(), self.league.priors()))
            self.html(handler, "Week averages", body, user, notice, warn)
            return
        if path == "/login":
            if user:
                self.redirect(handler, "/")
                return
            guest = session or self.guest_session()
            if session is None:
                query = urlparse(handler.path).query
                target = "/login" + (("?" + query) if query else "")
                self.set_session(handler, guest, redirect=target)
                return
            body = login_html(self.league.player_count(), guest["csrf"])
            self.html(handler, "Log in", body, None, notice, warn, session=guest)
            return
        if path == "/enter":
            if not user:
                self.redirect(handler, "/login?err=auth")
                return
            scores = self.league.scores()
            priors = self.league.priors()
            golfers = self.league.golfers()
            selected = self.selected_golfer(query) if user.get("admin") else None
            body = enter_html(user, scores, priors, session["csrf"], golfers, selected)
            saved = (query.get("saved") or [""])[0]
            if saved == "prior":
                notice = "Last year's scores saved."
                warn = False
            elif saved.startswith("clear") and saved[5:].isdigit():
                notice = f"Week {int(saved[5:])} taken off the card."
                warn = False
            elif saved.isdigit():
                notice = f"Week {int(saved)} saved."
                warn = False
            title = "Scores" if user.get("admin") else "My scores"
            self.html(handler, title, body, user, notice, warn)
            return
        self.html(handler, "Not found", "<p>That page is not on the card.</p>", user, "", False, status=404)

    def post(self, handler: BaseHTTPRequestHandler):
        path = urlparse(handler.path).path
        form = self.form(handler)
        user, session = self.user(handler)
        if path == "/logout":
            self.clear_session(handler)
            return
        token = form.get("csrf", "")
        if not session or not same(session.get("csrf", ""), token):
            self.redirect(handler, "/login?err=csrf")
            return
        if path == "/join":
            self.join(handler, form, session)
            return
        if path == "/login":
            self.login(handler, form)
            return
        if path == "/score":
            if not user:
                self.redirect(handler, "/login?err=auth")
                return
            self.score(handler, user, form)
            return
        if path == "/prior":
            if not user:
                self.redirect(handler, "/login?err=auth")
                return
            self.priors(handler, user, form)
            return
        if path == "/fix-score":
            if not user:
                self.redirect(handler, "/login?err=auth")
                return
            self.fix_score(handler, user, form)
            return
        if path == "/fix-prior":
            if not user:
                self.redirect(handler, "/login?err=auth")
                return
            self.fix_prior(handler, user, form)
            return
        self.redirect(handler, "/")

    def join(self, handler, form, session):
        try:
            name = clean_name(form.get("name", ""))
        except ValueError:
            self.redirect(handler, "/login?err=name")
            return
        password = form.get("password", "")
        try:
            user = self.league.add_player(name, password)
        except ValueError:
            self.redirect(handler, "/login?err=password")
            return
        except BackupError:
            self.redirect(handler, "/login?err=stored")
            return
        except LeagueError:
            self.redirect(handler, "/login?err=taken")
            return
        fresh = self.session_for(user["id"], session["csrf"])
        self.set_session(handler, fresh, redirect="/enter")

    def login(self, handler, form):
        user = self.league.authenticate(form.get("name", ""), form.get("password", ""))
        if not user:
            self.redirect(handler, "/login?err=login")
            return
        fresh = self.session_for(user["id"])
        self.set_session(handler, fresh, redirect="/enter")

    def score(self, handler, user, form):
        if user.get("admin"):
            self.redirect(handler, "/enter?err=play")
            return
        try:
            week = int(form.get("week", ""))
            if not 1 <= week <= SEASON_LENGTH:
                raise ValueError
        except ValueError:
            self.redirect(handler, "/enter?err=week")
            return
        raw = form.get("strokes", "")
        if str(raw).strip() == "":
            self.redirect(handler, "/enter?err=score")
            return
        if (user["id"], week) in self.league.scores():
            self.redirect(handler, "/enter?err=posted")
            return
        try:
            self.league.save_score(user["id"], week, clean_score(raw))
        except BackupError:
            self.redirect(handler, "/enter?err=stored")
            return
        except ValueError:
            self.redirect(handler, "/enter?err=score")
            return
        except LeagueError:
            self.redirect(handler, "/login?err=auth")
            return
        self.redirect(handler, f"/enter?saved={week}")

    def priors(self, handler, user, form):
        self.redirect(handler, "/enter?err=prior")

    def selected_golfer(self, query) -> dict | None:
        golfers = self.league.golfers()
        raw = (query.get("golfer") or query.get("player") or [""])[0]
        try:
            player_id = int(raw)
        except ValueError:
            return golfers[0] if golfers else None
        for golfer in golfers:
            if golfer["id"] == player_id:
                return golfer
        return golfers[0] if golfers else None

    def target_golfer(self, form) -> int | None:
        try:
            player_id = int(form.get("player", ""))
        except ValueError:
            return None
        person = self.league.player(player_id)
        if person is None or person.get("admin"):
            return None
        return player_id

    def fix_score(self, handler, user, form):
        if not user.get("admin"):
            self.redirect(handler, "/enter?err=admin")
            return
        player_id = self.target_golfer(form)
        if player_id is None:
            self.redirect(handler, "/enter?err=missing")
            return
        try:
            week = int(form.get("week", ""))
            if not 1 <= week <= SEASON_LENGTH:
                raise ValueError
        except ValueError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=week")
            return
        raw = form.get("strokes", "")
        try:
            if str(raw).strip() == "":
                self.league.clear_score(player_id, week)
                self.redirect(handler, f"/enter?golfer={player_id}&saved=clear{week}")
                return
            self.league.save_score(player_id, week, clean_score(raw))
        except BackupError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=stored")
            return
        except ValueError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=score")
            return
        except LeagueError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=missing")
            return
        self.redirect(handler, f"/enter?golfer={player_id}&saved={week}")

    def fix_prior(self, handler, user, form):
        if not user.get("admin"):
            self.redirect(handler, "/enter?err=admin")
            return
        player_id = self.target_golfer(form)
        if player_id is None:
            self.redirect(handler, "/enter?err=missing")
            return
        slots = {}
        try:
            for slot in range(1, 11):
                raw = form.get(f"s{slot}", "")
                slots[slot] = None if str(raw).strip() == "" else clean_score(raw)
            self.league.save_priors(player_id, slots)
        except BackupError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=stored")
            return
        except ValueError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=score")
            return
        except LeagueError:
            self.redirect(handler, f"/enter?golfer={player_id}&err=missing")
            return
        self.redirect(handler, f"/enter?golfer={player_id}&saved=prior")

    def notice(self, query) -> tuple[str, bool]:
        code = (query.get("err") or [""])[0]
        if code in ERRORS:
            return ERRORS[code], True
        return "", False

    def user(self, handler):
        session = self.read_session(handler)
        if not session or "id" not in session:
            return None, session
        person = self.league.player(int(session["id"]))
        if person is None:
            return None, None
        return person, session

    def guest_session(self) -> dict:
        return {"csrf": secrets.token_hex(16), "exp": int(time.time()) + 3600}

    def session_for(self, player_id: int, csrf: str | None = None) -> dict:
        return {
            "id": player_id,
            "csrf": csrf or secrets.token_hex(16),
            "exp": int(time.time()) + 30 * 24 * 3600,
        }

    def read_session(self, handler) -> dict | None:
        raw = handler.headers.get("Cookie", "")
        token = ""
        for part in raw.split(";"):
            part = part.strip()
            if part.startswith(COOKIE + "="):
                token = part.split("=", 1)[1]
        return unsign(self.secret, token)

    def set_session(self, handler, session: dict, redirect: str):
        token = sign(self.secret, session)
        handler.send_response(303)
        handler.send_header("Location", redirect)
        handler.send_header("Set-Cookie", f"{COOKIE}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000{cookie_suffix()}")
        handler.end_headers()

    def clear_session(self, handler):
        handler.send_response(303)
        handler.send_header("Location", "/")
        handler.send_header("Set-Cookie", f"{COOKIE}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0{cookie_suffix()}")
        handler.end_headers()

    def html(self, handler, title, body, user, notice, warn, status=200, session=None):
        payload = layout(title, body, user, notice, warn)
        handler.send_response(status)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(payload)))
        if session is not None and "id" not in session:
            token = sign(self.secret, session)
            handler.send_header("Set-Cookie", f"{COOKIE}={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000{cookie_suffix()}")
        handler.end_headers()
        handler.wfile.write(payload)

    def file(self, handler, path: Path, content_type: str, cache: str = "public, max-age=86400"):
        data = path.read_bytes()
        handler.send_response(200)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", cache)
        handler.end_headers()
        handler.wfile.write(data)

    def form(self, handler) -> dict:
        length = int(handler.headers.get("Content-Length", "0") or 0)
        if length > 20000:
            return {}
        raw = handler.rfile.read(length).decode("utf-8", "replace")
        parsed = parse_qs(raw, keep_blank_values=True)
        return {key: values[0] for key, values in parsed.items()}

    def redirect(self, handler, location: str):
        handler.send_response(303)
        handler.send_header("Location", location)
        handler.end_headers()


def listen_port() -> int:
    raw = os.environ.get("PORT", "").strip()
    if not raw:
        return first_port(8780)
    try:
        port = int(raw)
    except ValueError:
        raise SystemExit("PORT has to be a number.")
    if not 1 <= port <= 65535:
        raise SystemExit("PORT has to be a number.")
    return port


def main():
    data = Path(os.environ["LEAGUE_DATA"]) if os.environ.get("LEAGUE_DATA") else ROOT / "data"
    data.mkdir(exist_ok=True)
    if configured():
        restore(data)
    secret_path = data / "secret.key"
    if secret_path.exists():
        secret = secret_path.read_bytes()
    else:
        secret = os.urandom(32)
        secret_path.write_bytes(secret)

    def publish():
        save(data)

    league = League(data / "league.sqlite", on_save=publish if configured() else None)
    if configured():
        publish()
    port = listen_port()
    server = ThreadingHTTPServer(("0.0.0.0", port), App(league, secret).handler())
    if hosted():
        print(f"Golf league is listening on port {port}")
    else:
        print(f"Golf league is at http://127.0.0.1:{port}")
        print(f"On this Wi-Fi, phones can use http://{lan_ip()}:{port}")
        print("Close this window to stop it.")
    server.serve_forever()


if __name__ == "__main__":
    main()
