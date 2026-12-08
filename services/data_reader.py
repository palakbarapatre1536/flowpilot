"""Tool 1: Spreadsheet Reader - reads and validates Excel/CSV files."""
import os
import pandas as pd

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50000


class SpreadsheetError(Exception):
    """A user-facing problem with an uploaded spreadsheet."""


def validate_file(path, filename):
    ext = os.path.splitext(filename or "")[1].lower()
    if not filename:
        raise SpreadsheetError("No file was provided.")
    if ext not in ALLOWED_EXTENSIONS:
        raise SpreadsheetError(f"Unsupported file type '{ext or 'none'}'. Upload a .csv, .xlsx or .xlsm file.")
    if not os.path.exists(path):
        raise SpreadsheetError("The uploaded file could not be found. Please upload it again.")
    size = os.path.getsize(path)
    if size == 0:
        raise SpreadsheetError("The file is empty (0 bytes).")
    if size > MAX_BYTES:
        raise SpreadsheetError(f"File is too large ({size / 1048576:.1f} MB). The limit is {MAX_BYTES // 1048576} MB.")
    if ext in {".xlsx", ".xlsm"}:
        with open(path, "rb") as fh:
            if fh.read(2) != b"PK":
                raise SpreadsheetError("This file is not a valid Excel workbook (it may be corrupted or renamed).")
    return ext


def read_spreadsheet(path, filename):
    """Return a cleaned DataFrame (index 0 == spreadsheet row 2) or raise SpreadsheetError."""
    ext = validate_file(path, filename)
    try:
        if ext == ".csv":
            try:
                df = pd.read_csv(path, dtype=object, encoding="utf-8-sig", skipinitialspace=True)
            except UnicodeDecodeError:
                df = pd.read_csv(path, dtype=object, encoding="latin-1", skipinitialspace=True)
        else:
            df = pd.read_excel(path, engine="openpyxl")
    except pd.errors.EmptyDataError:
        raise SpreadsheetError("The spreadsheet contains no data.")
    except pd.errors.ParserError as exc:
        raise SpreadsheetError(f"The CSV could not be parsed: {exc}")
    except Exception:  # corrupted workbook, bad zip, etc.
        raise SpreadsheetError("The spreadsheet could not be read. It may be corrupted or password protected.")

    df.columns = [str(c).strip() for c in df.columns]
    df = df.apply(lambda s: s.map(lambda v: v.strip() if isinstance(v, str) else v))
    df = df.replace({"": None})
    df = df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    if df.empty or len(df.columns) == 0:
        raise SpreadsheetError("The spreadsheet has headers but no data rows.")
    if len(df) > MAX_ROWS:
        raise SpreadsheetError(f"Too many rows ({len(df)}). The limit is {MAX_ROWS}.")
    return df


def preview(df, n=10):
    rows = [["" if pd.isna(v) else str(v)[:60] for v in r] for r in df.head(n).itertuples(index=False)]
    return {"columns": list(df.columns), "rows": rows, "total_rows": int(len(df)), "total_columns": int(len(df.columns))}
