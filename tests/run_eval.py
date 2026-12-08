"""FlowPilot evaluation: runs 30 test cases against the real pipeline and records pass/fail.

Usage (from the project root):   python tests/run_eval.py
Writes docs/TEST_SET.md with every expected vs. actual result.

Each case states what a careful human reviewer EXPECTS, written before the run.
Expected format: list of (spreadsheet_row, issue_label); issue None = "any issue on that row".
"""
import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FLOWPILOT_DB"] = os.path.join(tempfile.mkdtemp(), "eval.db")
os.environ.pop("LLM_API_KEY", None)  # evaluate the rule-based path only

from app import run_pipeline  # noqa: E402
from database import db  # noqa: E402
from services.data_reader import SpreadsheetError  # noqa: E402
from services.report_generator import to_csv  # noqa: E402

H = "order_id,customer,email,amount,quantity,date,status\n"
OK = "ORD-{n},Asha Rao,asha{n}@example.com,{a},2,2025-01-05,Paid\n"
def row(n, a=100): return OK.format(n=n, a=a)
def rows(k): return "".join(row(i) for i in range(1, k + 1))

# (id, description, filename, content, expectation)
CASES = [
 ("T01", "Clean file, 3 valid rows", "a.csv", H + rows(3), {"exc": []}),
 ("T02", "Missing email in one row", "a.csv", H + row(1) + "ORD-2,Asha Rao,,100,2,2025-01-05,Paid\n", {"exc": [(3, "Missing value")]}),
 ("T03", "Duplicate order_id, other fields differ", "a.csv", H + row(1) + row(2) + "ORD-1,Ravi Nair,ravi@example.com,250,1,2025-02-01,Paid\n", {"exc": [(4, "Duplicate key")]}),
 ("T04", "Fully identical duplicate row (reported once, as duplicate key)", "a.csv", H + row(1) + row(1), {"exc": [(3, "Duplicate key")]}),
 ("T05", "Negative amount", "a.csv", H + row(1, -5), {"exc": [(2, "Value out of range")]}),
 ("T06", "Amount exactly at upper limit (100000) is allowed", "a.csv", H + row(1, 100000), {"exc": []}),
 ("T07", "Amount just above limit (100001)", "a.csv", H + row(1, 100001), {"exc": [(2, "Value out of range")]}),
 ("T08", "Amount is text ('abc')", "a.csv", H + row(1, "abc"), {"exc": [(2, "Invalid number")]}),
 ("T09", "Amount typed with thousands comma ('1,200')", "a.csv", H + row(1, '"1,200"'), {"exc": [(2, "Invalid number")]}),
 ("T10", "Quantity is zero", "a.csv", H + "ORD-1,Asha Rao,a@example.com,100,0,2025-01-05,Paid\n", {"exc": [(2, "Value out of range")]}),
 ("T11", "Quantity is fractional (2.5 units)", "a.csv", H + "ORD-1,Asha Rao,a@example.com,100,2.5,2025-01-05,Paid\n", {"exc": [(2, None)]}),
 ("T12", "Invalid email ('john@')", "a.csv", H + "ORD-1,John,john@,100,2,2025-01-05,Paid\n", {"exc": [(2, "Invalid email")]}),
 ("T13", "Email with stray spaces around it is accepted", "a.csv", H + "ORD-1,Asha,  a@example.com  ,100,2,2025-01-05,Paid\n", {"exc": []}),
 ("T14", "Impossible date (2025-13-45)", "a.csv", H + "ORD-1,Asha,a@example.com,100,2,2025-13-45,Paid\n", {"exc": [(2, "Invalid date")]}),
 ("T15", "Day-first date (31/12/2025) accepted", "a.csv", H + "ORD-1,Asha,a@example.com,100,2,31/12/2025,Paid\n", {"exc": []}),
 ("T16", "Non-date text in date column", "a.csv", H + "ORD-1,Asha,a@example.com,100,2,yesterday,Paid\n", {"exc": [(2, "Invalid date")]}),
 ("T17", "Status not in allowed list ('Delivered')", "a.csv", H + "ORD-1,Asha,a@example.com,100,2,2025-01-05,Delivered\n", {"exc": [(2, "Unexpected category")]}),
 ("T18", "Lower-case status ('paid') accepted", "a.csv", H + "ORD-1,Asha,a@example.com,100,2,2025-01-05,paid\n", {"exc": []}),
 ("T19", "Required column (date) missing from header", "a.csv", "order_id,customer,email,amount\nORD-1,Asha,a@example.com,100\n", {"exc": [(1, "Missing required column")]}),
 ("T20", "Header written as 'Order ID' (space, capitals) still recognised", "a.csv", "Order ID,Customer,Email,Amount,Quantity,Date,Status\nORD-1,Asha,a@example.com,100,2,2025-01-05,Paid\n", {"exc": []}),
 ("T21", "One extreme amount (9000) among ten ~100-190 values", "a.csv", H + "".join(row(i, 100 + 10 * i) for i in range(1, 11)) + row(11, 9000), {"exc": [(12, "Unusual value")]}),
 ("T22", "Same extreme amount but only 3 rows (below outlier minimum of 8)", "a.csv", H + row(1) + row(2) + row(3, 9000), {"exc": []}),
 ("T23", "Three problems on one row (blank name, bad email, negative amount)", "a.csv", H + "ORD-1,,bad-email,-10,2,2025-01-05,Paid\n" + row(2),
        {"exc": [(2, "Missing value"), (2, "Invalid email"), (2, "Value out of range")]}),
 ("T24", "Whitespace-only customer name counts as missing", "a.csv", H + "ORD-1,   ,a@example.com,100,2,2025-01-05,Paid\n" + row(2), {"exc": [(2, "Missing value")]}),
 ("T29", "Whole 'customer' column left blank in a 2-row file", "a.csv", H + "ORD-1,,a@example.com,100,2,2025-01-05,Paid\nORD-2,,b@example.com,100,2,2025-01-05,Paid\n", {"exc": [(2, "Missing value"), (3, "Missing value")]}),
 ("T25", "Completely empty file (0 bytes)", "a.csv", "", {"error": "empty"}),
 ("T26", "Unsupported file type (.txt)", "a.txt", H + rows(1), {"error": "Unsupported"}),
 ("T27", "Header row only, no data", "a.csv", H, {"error": "no data"}),
 ("T28", "Text file renamed to .xlsx", "a.xlsx", H + rows(1), {"error": "not a valid Excel"}),
]

def run_case(cid, desc, fname, content, exp):
    path = os.path.join(tempfile.mkdtemp(), fname)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(content)
    try:
        res = run_pipeline(path, fname)
    except SpreadsheetError as e:
        got = f"Error: {e}"
        ok = "error" in exp and exp["error"].lower() in str(e).lower()
        return ok, "Error containing '%s'" % exp.get("error", "-") if "error" in exp else str(exp["exc"]), got
    if "error" in exp:
        return False, f"Error containing '{exp['error']}'", f"{res['exceptions_count']} exceptions, no error raised"
    got = sorted((e["row"], e["issue"]) for e in res["exceptions"])
    want = sorted(exp["exc"], key=lambda x: (x[0], x[1] or ""))
    if all(w[1] is not None for w in want):
        ok = got == want
    else:  # wildcard issue: just require an exception on each expected row
        ok = {w[0] for w in want} <= {g[0] for g in got}
    return ok, str(want) if want else "no exceptions", str(got) if got else "no exceptions"

def gate_tests():
    out = []
    r = run_pipeline(os.path.join(ROOT, "sample_data", "sample_orders.csv"), "sample_orders.csv")
    aid = db.save_analysis("sample_orders.csv", r)
    try:
        db.finalize(aid, "try early"); out.append(False)
    except db.ReviewError:
        out.append(True)
    for e in db.get_analysis(aid)["exceptions"]:
        db.update_exception(aid, e["id"], decision="Approved", comment="=1+1" if e["id"] == 1 else None)
    out.append(bool(db.finalize(aid, "reviewed")))
    try:
        db.update_exception(aid, 1, decision="Rejected"); out.append(False)
    except db.ReviewError:
        out.append(True)
    out.append("'=1+1" in to_csv(db.get_analysis(aid)))
    return out

if __name__ == "__main__":
    results = []
    for c in CASES:
        ok, want, got = run_case(*c)
        results.append((c[0], c[1], want, got, ok))
    g = gate_tests()
    gates = [
        ("T30", "Human approval: finalizing with unreviewed exceptions is blocked", "Blocked (ReviewError)", "Blocked" if g[0] else "Allowed", g[0]),
        ("T31", "Human approval: finalizing after every exception is reviewed works", "Finalized", "Finalized" if g[1] else "Failed", g[1]),
        ("T32", "A finalized report can no longer be edited", "Edit rejected", "Edit rejected" if g[2] else "Edit allowed", g[2]),
        ("T33", "Reviewer comment starting with '=' is neutralised in CSV export", "'=1+1 in file", "Neutralised" if g[3] else "Raw formula in file", g[3]),
    ]
    results += gates
    results.sort(key=lambda r: r[0])
    passed = sum(r[4] for r in results)
    lines = ["# Test set and results", "",
             f"**{passed} of {len(results)} test cases passed.** Generated by `python tests/run_eval.py` against the real pipeline (no AI key set, so the rule-based path is what was tested).", "",
             "Each case's *expected* result was written down before running it. A row is `(spreadsheet row, issue)`.", "",
             "| ID | Test case | Expected | Actual | Result |", "|---|---|---|---|---|"]
    for cid, d, w, a, ok in results:
        lines.append(f"| {cid} | {d} | {w} | {a} | {'✅ Right' if ok else '❌ Wrong'} |")
    wrong = [r for r in results if not r[4]]
    lines += ["", "## Wrong answers (what the agent got wrong)", ""]
    lines += [f"- **{r[0]}** {r[1]}: expected {r[2]}, got {r[3]}." for r in wrong] or ["- None."]
    out = os.path.join(ROOT, "docs", "TEST_SET.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))
