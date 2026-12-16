"""Internal API. Start as a separate process from the web tier."""
import datetime as dt
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import policy


class Policy(Exception):
    pass


def date_field(value):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError
        return dt.date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise Policy("Use a valid date as YYYY-MM-DD") from exc


class Database:
    def __init__(self, path):
        self.postgres = path.startswith(("postgresql://", "postgres://"))
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            self.raw = psycopg.connect(path, row_factory=dict_row, connect_timeout=3, autocommit=True)
        else:
            self.raw = sqlite3.connect(path, timeout=3)
            self.raw.row_factory = sqlite3.Row
            self.raw.execute("PRAGMA foreign_keys=ON")

    def execute(self, sql, params=()):
        if self.postgres:
            sql = sql.replace("?", "%s")
        return self.raw.execute(sql, params)

    @contextmanager
    def writer(self):
        if self.postgres:
            with self.raw.transaction():
                # One short lock per app; protects capacity/range checks across replicas.
                self.execute("SET LOCAL statement_timeout = '3s'")
                self.execute("SELECT pg_advisory_xact_lock(417051)")
                yield
        else:
            with self.raw:
                self.raw.execute("BEGIN IMMEDIATE")
                yield

    def close(self):
        self.raw.close()


def storage_error(error):
    return isinstance(error, sqlite3.Error) or error.__class__.__module__.startswith("psycopg")


policy.Policy = Policy
policy.date_field = date_field


def checked(data, spec):
    if not isinstance(data, dict) or set(data) != {f[0] for f in spec}:
        raise Policy("Provide exactly the documented fields")
    out = {}
    for key, _, kind, *args in spec:
        value = data[key]
        if kind == "number":
            if type(value) is not int or not 1 <= value <= 100_000:
                raise Policy(f"{key}: enter an integer from 1 to 100000")
        elif not isinstance(value, str) or not value.strip() or len(value) > 180 or any(ord(ch) < 32 for ch in value):
            raise Policy(f"{key}: enter 1 to 180 printable characters")
        else:
            value = value.strip()
            if kind == "select" and value not in args[0]:
                raise Policy(f"{key}: invalid selection")
            if kind == "date":
                date_field(value)
        out[key] = value
    return out


def schema(db):
    # Fixed app-owned DDL. Bootstrap is serialized across all API replicas.
    key = "BIGSERIAL" if db.postgres else "INTEGER"
    ref = "BIGINT" if db.postgres else "INTEGER"
    with db.writer():
        db.execute("CREATE TABLE IF NOT EXISTS records(id " + key + " PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS revisions(id " + key + " PRIMARY KEY, record_id " + ref + " NOT NULL REFERENCES records(id), created_at TEXT NOT NULL DEFAULT (CAST(CURRENT_TIMESTAMP AS TEXT)), body TEXT NOT NULL)")
        db.execute("CREATE INDEX IF NOT EXISTS revisions_record_id ON revisions(record_id)")


def connect(path):
    return Database(str(path))


def listing(db):
    return [{"id": row["id"], **policy.decorate(json.loads(row["body"]))}
            for row in db.execute("SELECT id,body FROM records ORDER BY id DESC")]


def save(db, data, record_id=None):
    fields = policy.SPEC["fields" if record_id is None else "change"]
    payload = checked(data, fields)
    with db.writer():
        records = listing(db)
        if record_id is None:
            if len(records) >= 250:
                raise Policy("Demo record limit reached")
            body = policy.initialize(payload, records)
            record_id = db.execute("INSERT INTO records(body) VALUES (?) RETURNING id", (json.dumps(body),)).fetchone()["id"]
        else:
            rec = db.execute("SELECT body FROM records WHERE id = ?", (record_id,)).fetchone()
            if rec is None:
                raise LookupError
            revs = db.execute("SELECT count(*) AS total FROM revisions WHERE record_id = ?", (record_id,)).fetchone()["total"]
            if revs >= 50:
                raise Policy("Demo history limit reached")
            body = policy.transition(payload, json.loads(rec["body"]), records)
            db.execute("UPDATE records SET body = ? WHERE id = ?", (json.dumps(body), record_id))
        db.execute("INSERT INTO revisions(record_id,body) VALUES (?,?)", (record_id, json.dumps(body)))
    return {"id": record_id, **policy.decorate(body)}


class Handler(BaseHTTPRequestHandler):
    server_version = "PlatformLab"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, fmt, *args):
        # Journal rows contain the evidence; do not log untrusted request input.
        pass

    def send_json(self, code, value):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            with closing(connect(self.server.db_path)) as db:
                if self.path == "/api/schema":
                    self.send_json(200, policy.SPEC)
                elif self.path == "/api/health":
                    db.execute("SELECT id FROM records LIMIT 1").fetchone()
                    self.send_json(200, {"status": "ok"})
                elif self.path == "/api/records":
                    self.send_json(200, listing(db))
                elif match := re.fullmatch(r"/api/records/([1-9][0-9]{0,8})/history", self.path):
                    rid = int(match.group(1))
                    rows = db.execute("SELECT created_at,body FROM revisions WHERE record_id=? ORDER BY id DESC", (rid,))
                    self.send_json(200, [{"recorded_utc": row["created_at"], **json.loads(row["body"])} for row in rows])
                else:
                    self.send_json(404, {"error": "Resource not found"})
        except Exception as exc:
            if not storage_error(exc):
                raise
            self.send_json(503, {"error": "Storage unavailable"})

    def do_POST(self):
        match = re.fullmatch(r"/api/records/([1-9][0-9]{0,8})/action", self.path)
        if self.path != "/api/records" and not match:
            self.send_json(404, {"error": "Resource not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "JSON body required"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 4096:
                self.send_json(413, {"error": "Request body must be 1 to 4096 bytes"})
                return
            data = json.loads(self.rfile.read(size))
            with closing(connect(self.server.db_path)) as db:
                result = save(db, data, int(match.group(1)) if match else None)
            self.send_json(200 if match else 201, result)
        except (ValueError, RecursionError, TimeoutError):
            self.send_json(400, {"error": "Malformed or incomplete JSON"})
        except LookupError:
            self.send_json(404, {"error": "Record not found"})
        except Policy as exc:
            self.send_json(422, {"error": str(exc)})
        except Exception as exc:
            if not storage_error(exc):
                raise
            self.send_json(503, {"error": "Storage unavailable"})


def server(path, host="127.0.0.1", port=8090):
    path = str(path)
    if not path.startswith(("postgresql://", "postgres://")):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db:
        if not db.postgres:
            db.execute("PRAGMA journal_mode=WAL")
        schema(db)
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.db_path = path
    return httpd


if __name__ == "__main__":
    os.umask(0o077)
    with server(os.getenv("DATABASE_URL") or os.getenv("DB_PATH", "data/lab.sqlite3"),
                os.getenv("API_HOST", "127.0.0.1"), int(os.getenv("API_PORT", "8090"))) as app:
        app.serve_forever()
