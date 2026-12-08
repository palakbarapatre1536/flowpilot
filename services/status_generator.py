"""Tool 4: Status Note Generator - structured JSON result + AI (or fallback) status note."""
import json, logging, os, urllib.request
from collections import Counter

log = logging.getLogger(__name__)


def _call_llm(prompt):
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        raise RuntimeError("LLM_API_KEY is not set")
    provider = os.environ.get("LLM_PROVIDER", "openai").lower()
    model = os.environ.get("LLM_MODEL", "claude-sonnet-4-5" if provider == "anthropic" else "gpt-4o-mini")
    if provider == "anthropic":
        url = os.environ.get("LLM_API_URL") or "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        body = {"model": model, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
    else:
        url = os.environ.get("LLM_API_URL") or "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "content-type": "application/json"}
        body = {"model": model, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.load(resp)
    return (data["content"][0]["text"] if provider == "anthropic" else data["choices"][0]["message"]["content"]).strip()


def _fallback_note(total, flagged, sev, top_issue):
    if not flagged and not sum(sev.values()):
        return f"All {total} records passed validation. No action is needed."
    if not flagged:
        return f"No individual records were flagged, but {sum(sev.values())} file-level exception(s) need review (for example missing required columns)."
    note = f"{flagged} of {total} records require review ({sev['High']} high, {sev['Medium']} medium, {sev['Low']} low severity exceptions)."
    return note + (f" The most common issue is '{top_issue[0]}' ({top_issue[1]} cases)." if top_issue else "")


def build_result(filename, total, exceptions, analysis, use_ai=True):
    """Build the structured JSON. All numbers come from Python; the AI only words the note."""
    flagged_rows = {e["row"] for e in exceptions if e["row"] > 1}
    valid = max(total - len(flagged_rows), 0)
    sev = Counter({"High": 0, "Medium": 0, "Low": 0})
    sev.update(e["severity"] for e in exceptions)
    issues = Counter(e["issue"] for e in exceptions)
    cols = Counter(e["column"] for e in exceptions if e["column"])

    observations = [f"{n} x {name}" for name, n in issues.most_common()]
    if cols:
        c, n = cols.most_common(1)[0]
        observations.append(f"Column '{c}' has the most exceptions ({n}).")
    if analysis["missing_columns"]:
        observations.append("Missing required columns: " + ", ".join(analysis["missing_columns"]) + ".")
    if not exceptions:
        observations.append("No exceptions were detected.")

    seen, actions = set(), []
    from services.exception_detector import CATALOG
    label_to_action = {v[0]: v[1] for v in CATALOG.values()}
    for name, _ in issues.most_common():
        a = label_to_action.get(name, "Review the affected records.")
        if a not in seen:
            seen.add(a)
            actions.append(f"{name}: {a}")
    actions.append("Review each flagged record, then approve or reject the suggestions and finalize the report." if exceptions
                   else "No corrective action required. You can finalize the report.")

    ratio = len(flagged_rows) / total if total else 0
    status = "Clean" if not exceptions else ("Critical" if sev["High"] and ratio >= 0.25 else "Attention Required")

    note, source, ai_error = _fallback_note(total, len(flagged_rows), sev, issues.most_common(1)[0] if issues else None), "fallback", None
    if use_ai and os.environ.get("LLM_API_KEY", "").strip():
        prompt = ("Write a 2-3 sentence plain-language status note for a spreadsheet quality check. Use only these facts: "
                  f"{total} records, {valid} valid, {len(flagged_rows)} flagged, severities {dict(sev)}, "
                  f"issue counts {dict(issues)}, overall status {status}. Do not invent details.")
        try:
            note, source = _call_llm(prompt), "ai"
        except Exception as exc:  # network, auth, quota, malformed response...
            ai_error = f"AI unavailable ({type(exc).__name__}); used the built-in note generator."
            log.warning(ai_error)

    return {"file_name": filename, "total_records": total, "valid_records": valid, "exceptions_count": len(exceptions),
            "exceptions": exceptions, "observations": observations, "recommended_actions": actions,
            "status_note": note, "overall_status": status, "note_source": source, "ai_error": ai_error}
