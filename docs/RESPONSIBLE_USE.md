# Responsible Use

## No personal data in prompts

- If an AI key is set, the only thing sent to the AI service is a short prompt of **aggregate numbers**: total rows, valid rows, flagged rows, counts by severity, counts by issue type, and the overall status. **No cell values, names, emails or file contents are sent.** The prompt also tells the AI to use only those facts and not invent details (`services/status_generator.py`).
- With no key set (the default), nothing leaves the computer at all.
- The sample data (`sample_data/`) is made up and uses `example.com` emails.

**Known caveat:** the local database (`database/flowpilot.db`) stores a short snippet of each flagged row (up to 8 fields) so a reviewer can see it. That can include names or emails from a real file. It stays on your machine, it is excluded from Git by `.gitignore`, and an analysis can be deleted from the app. Uploaded files themselves are deleted right after analysis. Do not upload real personal data without a plan for that database.

## Sources cited

- Every exception points to its **source location**: the spreadsheet row, the column, the rule that was broken, and (for outliers) the typical range it was compared with. A reviewer can open the file and check each claim.
- The status note is built only from counts the code computed, so every number in it can be traced back to the exception list.
- Tools and data used: Flask, pandas, openpyxl and ReportLab (see `requirements.txt`); the sample data was created by the author.

## Human approval before anything is published

- FlowPilot never publishes or sends anything anywhere. Output is only a downloadable CSV or PDF.
- Each flagged exception needs a human decision (Approved, Rejected or Resolved). **The report cannot be finalized while any exception is unreviewed**, and a finalized report cannot be edited. This is tested in `tests/run_eval.py` (T30 to T32).
- Reports exported before finalization are labelled "Draft - not finalized".
- Reviewer comments are protected against spreadsheet formula injection when exported to CSV (tested in T33).

## Limits to keep in mind

- FlowPilot checks format and consistency. It cannot tell whether a correctly formatted value is actually true.
- Its rules (for example the 100,000 maximum amount) are defaults and should be adjusted for each data set in `rules.json`.
