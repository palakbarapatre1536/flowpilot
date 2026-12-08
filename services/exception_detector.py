"""Tool 3: Exception Detector - turns analyzer findings into severity-rated exceptions."""
import pandas as pd

SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}

CATALOG = {
    "missing_value": ("Missing value", "Add the missing value or confirm it is not needed."),
    "duplicate_key": ("Duplicate key", "Check whether this record is a repeat; remove it or assign a unique ID."),
    "duplicate_record": ("Duplicate record", "Remove the repeated row after confirming it is not a separate entry."),
    "invalid_number": ("Invalid number", "Replace the text with a numeric value."),
    "out_of_range": ("Value out of range", "Verify the value against the source and correct it."),
    "outlier": ("Unusual value", "Confirm the value is genuine; correct it if it is a typo."),
    "invalid_email": ("Invalid email", "Correct the email address format."),
    "invalid_date": ("Invalid date", "Enter the date in a standard format such as YYYY-MM-DD."),
    "invalid_category": ("Unexpected category", "Use one of the allowed values."),
}


def _severity(f, rules):
    t = f["type"]
    unique = {c.lower() for c in rules.get("unique_columns", [])}
    if t == "missing_value":
        if f["column"] and f["column"].lower() in unique:
            return "High"
        return "Medium" if f["detail"] == "required" else "Low"
    return {"duplicate_key": "High", "invalid_number": "High", "out_of_range": "Medium", "duplicate_record": "Medium",
            "invalid_email": "Medium", "invalid_date": "Medium", "invalid_category": "Low", "outlier": "Low"}.get(t, "Low")


def _explain(f):
    label, col, val = CATALOG[f["type"]][0], f["column"], f["value"]
    where = f" in column '{col}'" if col else ""
    if f["type"] == "missing_value":
        return f"{'A required' if f['detail'] == 'required' else 'An optional'} field is empty{where}."
    shown = f" (value: '{val[:40]}')" if val else ""
    return f"{label}{where}{shown}: {f['detail']}."


def detect_exceptions(df, analysis, rules):
    exceptions = []
    for c in analysis["missing_columns"]:
        exceptions.append({"row": 1, "column": c, "issue": "Missing required column", "severity": "High",
                           "explanation": f"The required column '{c}' was not found in the header row.",
                           "suggestion": f"Add a '{c}' column or update rules.json to match your file.",
                           "status": "Pending", "record": {}})
    key_rows = {f["row"] for f in analysis["findings"] if f["type"] == "duplicate_key"}
    for f in analysis["findings"]:
        if f["type"] == "duplicate_record" and f["row"] in key_rows:
            continue  # already reported as a duplicate key
        label, suggestion = CATALOG[f["type"]]
        row = df.iloc[f["row"] - 2]
        rec = {str(k)[:30]: ("" if pd.isna(v) else str(v)[:40]) for k, v in row.items()}
        exceptions.append({"row": f["row"], "column": f["column"], "issue": label, "severity": _severity(f, rules),
                           "explanation": _explain(f), "suggestion": suggestion, "status": "Pending",
                           "record": dict(list(rec.items())[:8])})
    exceptions.sort(key=lambda e: (SEVERITY_ORDER[e["severity"]], e["row"]))
    return exceptions
