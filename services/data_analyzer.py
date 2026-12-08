"""Tool 2: Data Analyzer - missing values, duplicates, rule validation, unusual records."""
import json, logging, os, re
import pandas as pd

log = logging.getLogger(__name__)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Configurable rules. Override any key by creating rules.json in the project root.
DEFAULT_RULES = {
    "required_columns": ["order_id", "customer", "email", "amount", "date"],
    "unique_columns": ["order_id"],
    "numeric_rules": {"amount": {"min": 0, "max": 100000}, "quantity": {"min": 1, "max": 10000}},
    "email_columns": ["email"],
    "date_columns": ["date"],
    "allowed_values": {"status": ["Pending", "Paid", "Shipped", "Cancelled", "Refunded"]},
    "outlier_iqr_multiplier": 3.0,
    "outlier_min_rows": 8,
}


def norm(name):
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def load_rules(path=None):
    rules = json.loads(json.dumps(DEFAULT_RULES))
    path = path or os.path.join(ROOT, "rules.json")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                rules.update(json.load(fh))
        except (OSError, ValueError) as exc:
            log.warning("Ignoring invalid rules.json: %s", exc)
    return rules


def _to_dates(series):
    try:
        return pd.to_datetime(series, errors="coerce", format="mixed")
    except (TypeError, ValueError):
        return pd.to_datetime(series, errors="coerce")


def analyze_data(df, rules):
    colmap = {norm(c): c for c in df.columns}
    col = lambda name: colmap.get(norm(name))
    findings = []

    def add(idx, column, ftype, detail, value=None):
        findings.append({"row": int(idx) + 2, "column": column, "type": ftype, "detail": detail,
                         "value": None if value is None else str(value)})

    missing_columns = [c for c in rules.get("required_columns", []) if col(c) is None]
    required = {col(c) for c in rules.get("required_columns", []) if col(c)}

    missing_by_col = {}
    for c in df.columns:
        mask = df[c].isna()
        missing_by_col[c] = int(mask.sum())
        for idx in df.index[mask]:
            add(idx, c, "missing_value", "required" if c in required else "optional")

    for name in rules.get("unique_columns", []):
        c = col(name)
        if c is None:
            continue
        first = {}
        for idx, v in df[c].items():
            if pd.isna(v):
                continue
            if v in first:
                add(idx, c, "duplicate_key", f"first seen in row {first[v] + 2}", v)
            else:
                first[v] = idx
    seen = {}
    for idx, row in df.iterrows():
        key = tuple("" if pd.isna(v) else str(v) for v in row)
        if key in seen:
            add(idx, None, "duplicate_record", f"identical to row {seen[key] + 2}")
        else:
            seen[key] = idx

    numeric_cols = {}
    for name, spec in rules.get("numeric_rules", {}).items():
        c = col(name)
        if c is not None:
            numeric_cols[c] = spec
    unique_norm = {norm(u) for u in rules.get("unique_columns", [])}
    for c in df.columns:
        if c not in numeric_cols and pd.api.types.is_numeric_dtype(df[c]) and norm(c) not in unique_norm:
            numeric_cols[c] = {}
    for c, spec in numeric_cols.items():
        nums = pd.to_numeric(df[c], errors="coerce")
        for idx in df.index[df[c].notna() & nums.isna()]:
            add(idx, c, "invalid_number", "not a number", df.at[idx, c])
        ranged = pd.Series(False, index=df.index)
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None:
            ranged |= nums < lo
        if hi is not None:
            ranged |= nums > hi
        for idx in df.index[ranged]:
            add(idx, c, "out_of_range", f"allowed range {lo if lo is not None else '-inf'} to {hi if hi is not None else 'inf'}", df.at[idx, c])
        valid = nums.dropna()
        if len(valid) >= rules.get("outlier_min_rows", 8):
            q1, q3 = valid.quantile(0.25), valid.quantile(0.75)
            iqr, k = q3 - q1, rules.get("outlier_iqr_multiplier", 3.0)
            if iqr > 0:
                out = ((nums < q1 - k * iqr) | (nums > q3 + k * iqr)) & ~ranged
                for idx in df.index[out]:
                    add(idx, c, "outlier", f"typical range is {q1 - k * iqr:.2f} to {q3 + k * iqr:.2f}", df.at[idx, c])

    for name in rules.get("email_columns", []):
        c = col(name)
        if c is not None:
            for idx, v in df[c].dropna().items():
                if not EMAIL_RE.match(str(v)):
                    add(idx, c, "invalid_email", "not a valid email address", v)
    for name in rules.get("date_columns", []):
        c = col(name)
        if c is not None:
            parsed = _to_dates(df[c])
            for idx in df.index[df[c].notna() & parsed.isna()]:
                add(idx, c, "invalid_date", "not a recognizable date", df.at[idx, c])
    for name, allowed in rules.get("allowed_values", {}).items():
        c = col(name)
        if c is not None:
            ok = {str(a).lower() for a in allowed}
            for idx, v in df[c].dropna().items():
                if str(v).strip().lower() not in ok:
                    add(idx, c, "invalid_category", "allowed: " + ", ".join(map(str, allowed)), v)

    return {"total_records": int(len(df)), "columns": list(df.columns), "missing_columns": missing_columns,
            "missing_by_column": missing_by_col, "findings": findings}
