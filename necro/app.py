"""Local web app: choose samples, run the gate live, read the results.

It listens on 127.0.0.1 only. Running a check executes code generated from the
schema, so this server must never be exposed to other machines. Requests that
change anything need a token that is only written into this app's own pages, and
requests addressed to any other host name are refused.
"""

import base64
import os
import difflib
import hashlib
import json
import re
import secrets
import shutil
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .gate import STAGES, verify
from .session import DEFAULT_ROOT, IMPORTS, MAX_SCHEMA_BYTES, Session, SessionError
from .toolchain import ROOT

PAGES = ROOT / "app"
COVER = ROOT / "demo" / "site" / "index.html"
FIXTURES = ROOT / "tests" / "fixtures"
DEFAULT_PORT = 8731
MAX_BODY = 96 * 1024 * 1024
MAX_FILES = 200
MAX_UPLOAD = 64 * 1024 * 1024
HEAD_BYTES = 16
COOKIE = "necro_session"
MAX_JUDGE_CHECKS = 300  # per session in the judges' version, so a public copy cannot fill its disk
SHOWN_DETAIL = 40
STATIC = {"style.css": "text/css", "nav.css": "text/css", "app.js": "text/javascript",
          "checks.js": "text/javascript", "samples.js": "text/javascript", "verify.js": "text/javascript",
          "agent.js": "text/javascript", "results.js": "text/javascript"}
PAGE_NAMES = ("samples", "agent", "verify", "results")
MAX_DIFF_LINES = 400
MAX_LOG = 500
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
# A host that shows the judges' version inside its own page (Hugging Face Spaces does)
# names that one origin here. Only an https origin is accepted.
EMBED_ORIGIN = os.environ.get("NECRO_EMBED_ORIGIN", "")
if not re.fullmatch(r"https://[a-z0-9.-]+", EMBED_ORIGIN):
    EMBED_ORIGIN = ""

EXAMPLES = {
    "rlq": {
        "title": "RLQ",
        "note": "The first invented test format. The checks were designed around it.",
        "schemas": [
            ("schemas/truth", "The true format"),
            ("schemas/rep1", "Proposal A"),
            ("schemas/rep2", "Proposal B: assumes back-to-back sections"),
            ("schemas/rep3", "Proposal C"),
            ("schemas/opaque", "One opaque block"),
            ("cheats/soup_u1", "Every byte a number"),
            ("cheats/soup_pairs", "Pairs of numbers"),
            ("cheats/overfit", "Fitted to the training files"),
            ("cheats/blob_before_directory", "Swallows the middle"),
            ("cheats/shallow_container", "Finds every section, describes none"),
        ],
    },
    "pinfold": {
        "title": "Pinfold notebook",
        "note": "A second invented format, with offsets counted in blocks. The checks failed on it "
                "and were then changed for it.",
        "schemas": [
            ("truth", "The true format"),
            ("wrong/fixed_unit", "Wrong: block size fixed at 16"),
            ("wrong/no_slack", "Wrong: ignores slack bytes"),
            ("wrong/short_strings", "Wrong: no long-string escape"),
            ("wrong/single_segment", "Wrong: one directory segment only"),
            ("wrong/stamp_by_version", "Wrong: timestamps tied to version"),
            ("wrong/unsigned_coords", "Wrong: coordinates read as unsigned"),
        ],
    },
    "gloomspire": {
        "title": "Gloomspire save file",
        "note": "A third invented format. The checks cannot accept its true schema: its directory "
                "sits in the same place in every sample.",
        "schemas": [
            ("truth", "The true format"),
            ("wrong/charges_by_category", "Wrong: charges depend on item category"),
            ("wrong/current_map_as_slot", "Wrong: current map read as a slot number"),
            ("wrong/directory_after_header", "Wrong: directory right after the header"),
            ("wrong/journal_short_length", "Wrong: one-byte journal lengths"),
            ("wrong/monster_hp_unsigned", "Wrong: monster health read as unsigned"),
            ("wrong/name_padding_zero", "Wrong: name padding is zeros"),
        ],
    },
}


class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _example_schema(example, schema_id) -> Path:
    for key, _ in EXAMPLES[example]["schemas"]:
        if key == schema_id:
            return FIXTURES / example / f"{key}.ksy"
    raise AppError("unknown example schema")


def _safe_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(str(name)).name).lstrip(".")
    if not base:
        raise AppError("a file has no usable name")
    return base[:120]


JUDGE_REFUSAL = ("not available in the judges' version, which runs only the schemas that ship with the "
                 "project; run the app locally to use your own files and schemas")


class App:
    def __init__(self, sessions_root=DEFAULT_ROOT, port=DEFAULT_PORT, judge=False, hosts=()):
        self.root = Path(sessions_root)
        self.port = port
        self.judge = judge
        self.extra_hosts = tuple(hosts)
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()  # guards jobs and the running flag
        self.jobs = {}
        self.running = None
        # judges' version: each viewer picks a session through a cookie, never the shared pointer
        self.viewer = threading.local()

    def allowed_hosts(self):
        names = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        return names | set(self.extra_hosts)

    def refuse_in_judge_mode(self):
        if self.judge:
            raise AppError(JUDGE_REFUSAL, 403)

    # ----- sessions -----

    def session(self, required=True):
        try:
            chosen = getattr(self.viewer, "selected", None) if self.judge else None
            if chosen and re.fullmatch(r"[A-Za-z0-9_-]+", chosen) and (self.root / chosen / "manifest.json").is_file():
                return Session(self.root / chosen)
            return Session.current(self.root)
        except (SessionError, OSError, ValueError):
            if required:
                raise AppError("there is no session yet; choose samples first", 409)
            return None

    def _new_name(self, prefix):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name, number = f"{prefix}-{stamp}", 2
        while (self.root / name).exists():
            name, number = f"{prefix}-{stamp}-{number}", number + 1
        return name

    def create_session(self, body):
        self.refuse_in_judge_mode()
        with self.lock:
            if self.running is not None:
                raise AppError("a check is running; wait for it to finish", 409)
        if "example" in body:
            key = body["example"]
            if key not in EXAMPLES:
                raise AppError("unknown example")
            folder = FIXTURES / key
            Session.create(self.root, self._new_name(key), train=folder / "train", heldout=folder / "heldout",
                           origin={"example": key})
            return self.state()
        files = body.get("files")
        if not isinstance(files, list) or not files:
            raise AppError("choose some sample files")
        if len(files) > MAX_FILES:
            raise AppError(f"at most {MAX_FILES} files")
        with tempfile.TemporaryDirectory(prefix="necro_upload_") as tmp:
            total, names = 0, set()
            for item in files:
                name = _safe_name(item.get("name", ""))
                if name in names:
                    raise AppError(f"two files are called {name}")
                names.add(name)
                try:
                    data = base64.b64decode(item.get("data", ""), validate=True)
                except ValueError:
                    raise AppError(f"{name} could not be read") from None
                if not data:
                    raise AppError(f"{name} is empty")
                total += len(data)
                if total > MAX_UPLOAD:
                    raise AppError(f"the files add up to more than {MAX_UPLOAD // (1024 * 1024)} MB")
                (Path(tmp) / name).write_bytes(data)
            hold = body.get("hold")
            seed = body.get("seed", 0)
            if not isinstance(hold, int) or not isinstance(seed, int):
                raise AppError("held-out count and seed must be whole numbers")
            if len(files) - hold < 2 or hold < 3:
                raise AppError("keep at least 2 files for training and hold back at least 3")
            try:
                Session.create(self.root, self._new_name("upload"), samples=Path(tmp), hold=hold, seed=seed,
                               origin={"upload": len(files)})
            except SessionError as exc:
                raise AppError(str(exc)) from None
        return self.state()

    def state(self):
        session = self.session(required=False)
        examples = [{"id": key, "title": item["title"], "note": item["note"]} for key, item in EXAMPLES.items()]
        if session is None:
            return {"session": None, "examples": examples, "sessions": self.sessions(), "judge": self.judge}
        origin = session.manifest.get("origin") or {}
        train = []
        for path in session.samples():
            with open(path, "rb") as handle:
                head = handle.read(HEAD_BYTES)
            train.append({"name": path.name, "size": path.stat().st_size, "head": head.hex(" ")})
        heldout = [{"name": p.name, "size": p.stat().st_size}
                   for p in sorted((session.path / "heldout").iterdir()) if p.is_file()]
        schemas = []
        if origin.get("example") in EXAMPLES:
            schemas = [{"id": key, "label": label} for key, label in EXAMPLES[origin["example"]]["schemas"]]
        return {
            "session": _describe(session),
            "train": train, "heldout": heldout, "schemas": schemas, "examples": examples,
            "checks": self.checks(session), "sessions": self.sessions(), "judge": self.judge,
        }

    def sessions(self):
        found = []
        for path in sorted(self.root.iterdir()) if self.root.is_dir() else []:
            if (path / "manifest.json").is_file():
                try:
                    found.append(_describe(Session(path)))
                except (OSError, ValueError, KeyError):
                    continue
        return sorted(found, key=lambda item: item["created"], reverse=True)

    def use_session(self, body):
        name = body.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise AppError("unknown session")
        if not (self.root / name / "manifest.json").is_file():
            raise AppError("unknown session", 404)
        if self.judge:
            # each viewer's choice travels in a cookie; the shared pointer never moves
            self.viewer.selected = name
            return self.state()
        with self.lock:
            if self.running is not None:
                raise AppError("a check is running; wait for it to finish", 409)
            (self.root / "current").write_text(name, encoding="utf-8")
        return self.state()

    # ----- the agent's work -----

    def agent_state(self):
        session = self.session()
        attempts, previous = [], None
        for folder in sorted((session.path / "attempts").glob("[0-9]*")):
            schema = (folder / "schema.ksy").read_text(encoding="utf-8")
            report_path = folder / "report.json"
            report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
            diff = []
            if previous is not None:
                diff = list(difflib.unified_diff(previous.splitlines(), schema.splitlines(), lineterm="", n=1))[2:]
            attempts.append({
                "n": int(folder.name), "schema": schema, "report": _summarise(report) if report else None,
                "added": sum(1 for line in diff if line.startswith("+")),
                "removed": sum(1 for line in diff if line.startswith("-")),
                "diff": diff[:MAX_DIFF_LINES], "first": previous is None,
                "time": time.strftime("%H:%M:%S", time.localtime(folder.stat().st_mtime)),
            })
            previous = schema
        log = []
        log_path = session.path / "log.jsonl"
        if log_path.is_file():
            for line in log_path.read_text(encoding="utf-8").splitlines()[-MAX_LOG:]:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                log.append({"time": entry.get("time", "")[11:19], "tool": entry.get("tool"), "ok": entry.get("ok"),
                            "arguments": entry.get("arguments") or {}, "result": (entry.get("result") or "")[:400]})
        return {"session": _describe(session), "attempts": attempts, "log": log, "judge": self.judge}

    def final_state(self):
        session = self.session()
        with self.lock:
            job = self.jobs.get((str(session.path), "final"))
        attempts = sorted((session.path / "attempts").glob("[0-9]*"))
        if job is not None and not job["done"]:
            return {"session": _describe(session), "job": self.job_view(job),
                    "last_attempt": int(attempts[-1].name) if attempts else None,
                    "heldout": len(session.manifest["heldout"]), "final": None}
        result = {"session": _describe(session), "judge": self.judge, "job": self.job_view(job) if job else None,
                  "last_attempt": int(attempts[-1].name) if attempts else None,
                  "heldout": len(session.manifest["heldout"]), "final": None}
        final_path = session.path / "final.json"
        if final_path.is_file():
            report = json.loads(final_path.read_text(encoding="utf-8"))
            number = report.get("attempt")
            schema_path = session.path / "attempts" / f"{number:02d}" / "schema.ksy"
            result["final"] = {"attempt": number, "report": _summarise(report),
                               "schema": schema_path.read_text(encoding="utf-8") if schema_path.is_file() else ""}
        return result

    def start_final(self):
        self.refuse_in_judge_mode()
        session = self.session()
        if session.finished():
            raise AppError("this session has already been judged; held-out files are used only once", 409)
        if not session.attempts_used():
            raise AppError("nothing has been submitted in this session yet", 409)
        with self.lock:
            if self.running is not None:
                raise AppError("a check is already running", 409)
            job = {"id": "final", "label": "the last submitted schema", "done": False, "error": None,
                   "report": None, "stages": {key: {"id": key, "name": name, "status": "waiting", "detail": []}
                                              for key, name in STAGES}}
            self.jobs[(str(session.path), "final")] = job
            self.running = job
        threading.Thread(target=self._run, args=(job, lambda progress: session.finish(progress)), daemon=True).start()
        return self.final_state()

    # ----- checks -----

    def checks(self, session):
        folder = session.path / "checks"
        found = []
        for path in sorted(folder.glob("[0-9]*")) if folder.is_dir() else []:
            meta_path = path / "meta.json"
            if meta_path.is_file():
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                found.append({"id": int(path.name), "label": meta["label"], "verdict": meta.get("verdict"),
                              "finished": meta.get("finished")})
        return found

    def start_check(self, body):
        session = self.session()
        if body.get("source") == "example":
            example = (session.manifest.get("origin") or {}).get("example")
            if example not in EXAMPLES:
                raise AppError("this session has no example schemas")
            source_path = _example_schema(example, body.get("id"))
            schema = source_path.read_text(encoding="utf-8")
            label = dict(EXAMPLES[example]["schemas"])[body["id"]]
        elif body.get("source") == "text":
            self.refuse_in_judge_mode()
            schema = body.get("schema")
            if not isinstance(schema, str) or not schema.strip():
                raise AppError("paste or open a schema first")
            if len(schema.encode("utf-8")) > MAX_SCHEMA_BYTES:
                raise AppError("the schema is too large")
            if IMPORTS.search(schema):
                raise AppError("imports are not supported; use one self-contained schema")
            label = str(body.get("label") or "Your schema")[:80]
        else:
            raise AppError("choose a schema")
        with self.lock:
            if self.running is not None:
                raise AppError("a check is already running", 409)
            folder = session.path / "checks"
            folder.mkdir(exist_ok=True)
            number = len(list(folder.glob("[0-9]*"))) + 1
            if self.judge and number > MAX_JUDGE_CHECKS:
                raise AppError("this public copy has run enough checks for this session; reload it later", 429)
            check = folder / f"{number:02d}"
            check.mkdir()
            (check / "schema.ksy").write_text(schema, encoding="utf-8", newline="\n")
            meta = {"label": label, "source": body.get("source"), "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "schema_sha256": hashlib.sha256(schema.encode("utf-8")).hexdigest()}
            (check / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            job = {"id": number, "label": label, "done": False, "error": None, "report": None,
                   "stages": {key: {"id": key, "name": name, "status": "waiting", "detail": []}
                              for key, name in STAGES}}
            self.jobs[(str(session.path), number)] = job
            self.running = job
        def work(progress):
            started = time.time()
            report = verify(check / "schema.ksy", session.path / "train", session.path / "heldout", progress=progress)
            (check / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
            meta = json.loads((check / "meta.json").read_text(encoding="utf-8"))
            meta.update(verdict=report["verdict"], seconds=round(time.time() - started, 1),
                        finished=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            (check / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            return report

        threading.Thread(target=self._run, args=(job, work), daemon=True).start()
        return self.job_view(job)

    def _run(self, job, work):
        """Run `work(progress)` for a job; it returns the gate report."""
        def progress(event):
            with self.lock:
                stage = job["stages"][event["stage"]]
                stage["status"] = event["status"]
                stage["detail"] = event["detail"][:SHOWN_DETAIL]
                stage["more"] = max(0, len(event["detail"]) - SHOWN_DETAIL)
                if "done" in event:
                    stage["done"], stage["total"] = event["done"], event["total"]
                else:
                    stage.pop("done", None)
                    stage.pop("total", None)

        try:
            report = work(progress)
            with self.lock:
                job["report"] = report
        except Exception as exc:  # reported to the page; the server keeps running
            with self.lock:
                job["error"] = f"{type(exc).__name__}: {exc}"[:600]
        finally:
            with self.lock:
                job["done"] = True
                if self.running is job:
                    self.running = None

    def job_view(self, job):
        with self.lock:
            view = json.loads(json.dumps({k: v for k, v in job.items() if k != "report"}))
            report = job["report"]
        if report is not None:
            view["report"] = _summarise(report)
        return view

    def get_check(self, number):
        session = self.session()
        with self.lock:
            job = self.jobs.get((str(session.path), number))
        if job is not None:
            return self.job_view(job)
        check = session.path / "checks" / f"{number:02d}"
        if not (check / "report.json").is_file():
            raise AppError("no such check", 404)
        meta = json.loads((check / "meta.json").read_text(encoding="utf-8"))
        report = json.loads((check / "report.json").read_text(encoding="utf-8"))
        summary = _summarise(report)
        return {"id": number, "label": meta["label"], "done": True, "error": None,
                "stages": {s["id"]: s for s in summary["stages"]}, "report": summary}


def _summarise(report):
    """What the page needs from a report, with long lists cut short."""
    stages = []
    for stage in report["stages"]:
        stages.append({"id": stage["id"], "name": stage["name"], "status": stage["status"],
                       "detail": stage["detail"][:SHOWN_DETAIL],
                       "more": max(0, len(stage["detail"]) - SHOWN_DETAIL)})
    files = {}
    for group, records in report["files"].items():
        files[group] = [{"name": r["name"], "parse": r["parse"], "roundtrip": r["roundtrip"],
                         "bytes": (r.get("bytes") or {}).get("counts"), "size": (r.get("bytes") or {}).get("size")}
                        for r in records]
    coverage = {}
    for group, summary in (report.get("coverage") or {}).items():
        coverage[group] = {**summary, "raw_fields": summary.get("raw_fields", [])[:20]}
    return {"verdict": report["verdict"], "stages": stages, "files": files,
            "train_totals": report.get("train_totals"), "heldout_totals": report.get("heldout_totals"),
            "fields": report.get("fields"), "limitations": report["limitations"],
            "schema_sha256": report["schema_sha256"],
            # absent from reports made before the coverage checks existed
            "coverage": coverage or None, "coverage_cap": report.get("coverage_cap")}


def _describe(session):
    manifest = session.manifest
    return {"name": manifest["name"], "created": manifest["created"], "origin": manifest.get("origin") or {},
            "seed": manifest.get("seed"), "attempts": session.attempts_used(),
            "max_attempts": manifest["max_attempts"], "finished": session.finished(),
            "train": len(manifest["train"]), "heldout": len(manifest["heldout"])}


def _nav(current: str) -> str:
    text = (PAGES / "nav.html").read_text(encoding="utf-8")
    marker = f'data-page="{current}"'
    return text.replace(marker, marker + ' aria-current="page"', 1)


def _handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "necro"

        def log_message(self, *args):
            pass

        def _send(self, status, body: bytes, kind, csp=True, cookie=None):
            self.send_response(status)
            if cookie is not None:
                # Inside another site's frame a strict cookie is never sent back; requests that
                # change anything still need the page token, so a cross-site cookie is safe here.
                attributes = ("SameSite=None; Secure; Partitioned" if app.judge and EMBED_ORIGIN
                              else "SameSite=Strict")
                self.send_header("Set-Cookie", f"{COOKIE}={cookie}; Path=/; HttpOnly; {attributes}")
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if csp:
                policy = CSP
                if app.judge and EMBED_ORIGIN:
                    policy = CSP.replace("frame-ancestors 'none'", f"frame-ancestors {EMBED_ORIGIN}")
                self.send_header("Content-Security-Policy", policy)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, value, cookie=None):
            self._send(status, json.dumps(value).encode("utf-8"), "application/json", cookie=cookie)

        def _host_ok(self):
            if self.headers.get("Host") not in app.allowed_hosts():
                self._send(403, b"forbidden host", "text/plain")
                return False
            app.viewer.selected = _cookie(self.headers.get("Cookie", "")) if app.judge else None
            return True

        def _page(self, name):
            text = (PAGES / name).read_text(encoding="utf-8").replace("{{TOKEN}}", app.token)
            text = text.replace("{{NAV}}", _nav(name.split(".")[0]))
            self._send(200, text.encode("utf-8"), "text/html; charset=utf-8")

        def do_GET(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            try:
                if path == "/":
                    if not COVER.is_file():
                        self._page("missing-cover.html")
                        return
                    text = COVER.read_text(encoding="utf-8")
                    text = text.replace("<body>", "<body>\n" + _nav("overview"), 1).replace(
                        "</head>", '<link rel="stylesheet" href="/static/nav.css">\n</head>', 1)
                    # The cover keeps its own inline script and styles, so it gets no CSP.
                    self._send(200, text.encode("utf-8"), "text/html; charset=utf-8", csp=False)
                elif path[1:] in PAGE_NAMES:
                    self._page(path[1:] + ".html")
                elif path == "/api/agent":
                    self._json(200, app.agent_state())
                elif path == "/api/final":
                    self._json(200, app.final_state())
                elif path.startswith("/static/") and path[8:] in STATIC:
                    self._send(200, (PAGES / path[8:]).read_bytes(), STATIC[path[8:]] + "; charset=utf-8")
                elif path == "/api/state":
                    self._json(200, app.state())
                elif re.fullmatch(r"/api/checks/\d{1,4}", path):
                    self._json(200, app.get_check(int(path.rsplit("/", 1)[1])))
                else:
                    self._send(404, b"not found", "text/plain")
            except AppError as exc:
                self._json(exc.status, {"error": str(exc)})

        def do_POST(self):
            if not self._host_ok():
                return
            if not secrets.compare_digest(self.headers.get("X-Necro-Token", ""), app.token):
                self._json(403, {"error": "this request did not come from the app; reload the page"})
                return
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                self._json(415, {"error": "expected JSON"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "too large"})
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise AppError("expected an object")
                path = urlparse(self.path).path
                if path == "/api/sessions":
                    self._json(200, app.create_session(body))
                elif path == "/api/checks":
                    self._json(200, app.start_check(body))
                elif path == "/api/sessions/current":
                    state = app.use_session(body)
                    self._json(200, state, cookie=body["name"] if app.judge else None)
                elif path == "/api/final":
                    self._json(200, app.start_final())
                else:
                    self._json(404, {"error": "not found"})
            except AppError as exc:
                self._json(exc.status, {"error": str(exc)})
            except SessionError as exc:
                self._json(400, {"error": str(exc)})
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"error": f"bad request: {exc}"[:300]})

    return Handler


def make_server(port=DEFAULT_PORT, sessions_root=DEFAULT_ROOT, host="127.0.0.1", judge=False, hosts=()):
    """Bind to 127.0.0.1 (port 0 picks a free one). Returns (server, app).

    Only the judges' version may listen on another address: the full app runs
    schemas anyone can paste, so it stays on this machine.
    """
    if host != "127.0.0.1" and not judge:
        raise AppError("only the judges' version (--judge) may listen on an address other than 127.0.0.1")
    app = App(sessions_root, port, judge=judge, hosts=hosts)
    server = ThreadingHTTPServer((host, port), _handler(app))
    app.port = server.server_address[1]
    return server, app


def _cookie(header: str):
    for part in header.split(";"):
        key, _, value = part.strip().partition("=")
        if key == COOKIE and re.fullmatch(r"[A-Za-z0-9_-]{1,120}", value):
            return value
    return None


def _fixture_index():
    """sha256 -> path for every sample file that ships in tests/fixtures."""
    index = {}
    for path in FIXTURES.rglob("*"):
        if path.is_file() and path.parent.name in ("train", "heldout", "gaps"):
            index.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), path)
    return index


def build_judge_root(root, runs=ROOT / "runs") -> Path:
    """Fill an empty folder with the sessions the judges' version shows.

    One fresh session per example format, plus every recorded agent run in runs/
    with its sample files put back from the fixtures (the export leaves them out).
    A recorded run whose files cannot all be found by hash is skipped.
    """
    root, runs = Path(root), Path(runs)
    root.mkdir(parents=True, exist_ok=True)
    first = None
    for key in EXAMPLES:
        folder = FIXTURES / key
        Session.create(root, f"example-{key}", train=folder / "train", heldout=folder / "heldout",
                       origin={"example": key})
        first = first or f"example-{key}"
    index = _fixture_index() if runs.is_dir() else {}
    for source in sorted(runs.iterdir()) if runs.is_dir() else []:
        manifest_path = source / "manifest.json"
        if not manifest_path.is_file() or not re.fullmatch(r"[A-Za-z0-9_-]+", source.name):
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        wanted = [(group, name, digest) for group in ("train", "heldout")
                  for name, digest in (manifest.get(group) or {}).items()]
        if not wanted or any(digest not in index for _, _, digest in wanted):
            continue
        target = root / source.name
        shutil.copytree(source, target)
        for group, name, digest in wanted:
            (target / group).mkdir(exist_ok=True)
            shutil.copyfile(index[digest], target / group / _safe_name(name))
    (root / "current").write_text(first, encoding="utf-8")
    return root


def serve(port=DEFAULT_PORT, sessions_root=DEFAULT_ROOT, open_browser=True, judge=False, host="127.0.0.1",
          hosts=()):
    scratch = None
    if judge:
        scratch = tempfile.TemporaryDirectory(prefix="necro_judge_")
        sessions_root = build_judge_root(Path(scratch.name) / "sessions")
    server, app = make_server(port, sessions_root, host=host, judge=judge, hosts=hosts)
    url = f"http://127.0.0.1:{app.port}/"
    kind = "judges' version" if judge else "full version"
    print(f"Format Necromancer ({kind}) is listening on {host}:{app.port}; on this machine open {url}"
          "  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if scratch is not None:
            scratch.cleanup()
