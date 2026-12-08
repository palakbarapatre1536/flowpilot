"""SQLite persistence for analyses, exceptions and human review."""
import json, os, sqlite3
from contextlib import contextmanager
from datetime import datetime

DB_PATH = os.environ.get("FLOWPILOT_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "flowpilot.db")


class DatabaseError(Exception):
    pass


class ReviewError(Exception):
    """Invalid review action (locked report, bad value, unreviewed items)."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL, analyzed_at TEXT NOT NULL,
  total_records INTEGER, valid_records INTEGER, exceptions_count INTEGER, overall_status TEXT,
  status_note TEXT, note_source TEXT, result_json TEXT,
  finalized INTEGER DEFAULT 0, finalized_at TEXT, final_comment TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS exceptions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
  row_num INTEGER, column_name TEXT, issue TEXT, severity TEXT, explanation TEXT, suggestion TEXT,
  status TEXT DEFAULT 'Pending', decision TEXT DEFAULT 'None', comment TEXT DEFAULT '', record TEXT);
"""


@contextmanager
def get_conn():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
    except sqlite3.Error as exc:
        raise DatabaseError(str(exc)) from exc
    try:
        yield conn
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise DatabaseError(str(exc)) from exc
    finally:
        conn.close()


def init_db():
    with get_conn() as c:
        c.executescript(SCHEMA)


def _exc(r):
    return {"id": r["id"], "row": r["row_num"], "column": r["column_name"], "issue": r["issue"], "severity": r["severity"],
            "explanation": r["explanation"], "suggestion": r["suggestion"], "status": r["status"], "decision": r["decision"],
            "comment": r["comment"] or "", "record": json.loads(r["record"] or "{}")}


def save_analysis(filename, result):
    meta = {k: v for k, v in result.items() if k != "exceptions"}
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO analyses (filename, analyzed_at, total_records, valid_records, exceptions_count, overall_status, status_note, note_source, result_json)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (filename, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), result["total_records"], result["valid_records"],
             result["exceptions_count"], result["overall_status"], result["status_note"], result["note_source"], json.dumps(meta)))
        aid = cur.lastrowid
        c.executemany(
            "INSERT INTO exceptions (analysis_id,row_num,column_name,issue,severity,explanation,suggestion,status,record) VALUES (?,?,?,?,?,?,?,?,?)",
            [(aid, e["row"], e["column"], e["issue"], e["severity"], e["explanation"], e["suggestion"], "Pending", json.dumps(e["record"]))
             for e in result["exceptions"]])
    return aid


def get_analysis(aid):
    with get_conn() as c:
        a = c.execute("SELECT * FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            return None
        rows = c.execute("SELECT * FROM exceptions WHERE analysis_id=? ORDER BY "
                         "CASE severity WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, row_num, id", (aid,)).fetchall()
    out = json.loads(a["result_json"] or "{}")
    out.update({"id": a["id"], "filename": a["filename"], "analyzed_at": a["analyzed_at"], "total_records": a["total_records"],
                "valid_records": a["valid_records"], "exceptions_count": a["exceptions_count"], "overall_status": a["overall_status"],
                "status_note": a["status_note"], "finalized": bool(a["finalized"]), "finalized_at": a["finalized_at"],
                "final_comment": a["final_comment"] or "", "exceptions": [_exc(r) for r in rows]})
    return out


def list_analyses():
    with get_conn() as c:
        rows = c.execute("SELECT a.*, (SELECT COUNT(*) FROM exceptions e WHERE e.analysis_id=a.id AND e.status='Pending' AND e.decision='None') AS open_count "
                         "FROM analyses a ORDER BY a.id DESC").fetchall()
    keys = ["id", "filename", "analyzed_at", "total_records", "valid_records", "exceptions_count", "overall_status", "finalized", "finalized_at", "open_count"]
    return [{k: (bool(r[k]) if k == "finalized" else r[k]) for k in keys} for r in rows]


def update_exception(aid, eid, status=None, decision=None, comment=None):
    if status not in (None, "Pending", "Resolved"):
        raise ReviewError("Invalid status.")
    if decision not in (None, "None", "Approved", "Rejected"):
        raise ReviewError("Invalid decision.")
    if comment is not None and len(comment) > 1000:
        raise ReviewError("Comment is too long (max 1000 characters).")
    with get_conn() as c:
        a = c.execute("SELECT finalized FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            return None
        if a["finalized"]:
            raise ReviewError("This report is finalized and can no longer be edited.")
        e = c.execute("SELECT * FROM exceptions WHERE id=? AND analysis_id=?", (eid, aid)).fetchone()
        if not e:
            return None
        c.execute("UPDATE exceptions SET status=?, decision=?, comment=? WHERE id=?",
                  (status or e["status"], decision or e["decision"], e["comment"] if comment is None else comment.strip(), eid))
        return _exc(c.execute("SELECT * FROM exceptions WHERE id=?", (eid,)).fetchone())


def finalize(aid, comment=""):
    with get_conn() as c:
        a = c.execute("SELECT finalized FROM analyses WHERE id=?", (aid,)).fetchone()
        if not a:
            return False
        if a["finalized"]:
            raise ReviewError("This report is already finalized.")
        n = c.execute("SELECT COUNT(*) FROM exceptions WHERE analysis_id=? AND status='Pending' AND decision='None'", (aid,)).fetchone()[0]
        if n:
            raise ReviewError(f"{n} exception(s) have not been reviewed. Approve, reject or resolve them first.")
        c.execute("UPDATE analyses SET finalized=1, finalized_at=?, final_comment=? WHERE id=?",
                  (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), (comment or "").strip()[:1000], aid))
    return True


def delete_analysis(aid):
    with get_conn() as c:
        return c.execute("DELETE FROM analyses WHERE id=?", (aid,)).rowcount > 0


def stats():
    with get_conn() as c:
        t = c.execute("SELECT COUNT(*) f, COALESCE(SUM(total_records),0) r, COALESCE(SUM(valid_records),0) v, COALESCE(SUM(exceptions_count),0) x FROM analyses").fetchone()
        sev = {r["severity"]: r["n"] for r in c.execute("SELECT severity, COUNT(*) n FROM exceptions GROUP BY severity")}
        rev = {"Pending": 0, "Approved": 0, "Rejected": 0, "Resolved": 0}
        for r in c.execute("SELECT status, decision, COUNT(*) n FROM exceptions GROUP BY status, decision"):
            k = "Resolved" if r["status"] == "Resolved" else (r["decision"] if r["decision"] != "None" else "Pending")
            rev[k] += r["n"]
        trend = [dict(r) for r in c.execute("SELECT filename, valid_records valid, exceptions_count exceptions FROM analyses ORDER BY id DESC LIMIT 8")][::-1]
    return {"files": t["f"], "records": t["r"], "valid": t["v"], "exceptions": t["x"],
            "severity": {k: sev.get(k, 0) for k in ("High", "Medium", "Low")}, "review": rev, "trend": trend, "recent": list_analyses()[:5]}
