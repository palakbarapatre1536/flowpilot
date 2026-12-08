# FlowPilot: Project Write-up

## 1. The problem

Teams that run on spreadsheets (orders, invoices, stock lists) spend a lot of time checking them by hand: hunting for blank cells, duplicate IDs, impossible dates, mistyped amounts. It is slow, boring, and easy to get wrong, and a single bad row can end up in a report that people trust.

FlowPilot is a small workflow agent for that job. You upload an Excel or CSV file, it checks every row, lists the problems by severity, writes a short plain-English status note, and then **stops and waits for a person** to review each problem before the report can be finalized.

## 2. The approach

FlowPilot is a chain of four small tools, run in order by `run_pipeline()` in `app.py`:

1. **Spreadsheet reader** (`services/data_reader.py`): checks the file type, size and format, then loads it into a table. Rejects empty, corrupted or oversized files with a clear message.
2. **Data analyzer** (`services/data_analyzer.py`): applies configurable rules (required columns, unique IDs, number ranges, email format, dates, allowed values, statistical outliers).
3. **Exception detector** (`services/exception_detector.py`): turns each finding into an exception with a severity (High / Medium / Low), a plain explanation and a suggested fix.
4. **Status note generator** (`services/status_generator.py`): builds one structured JSON result and a short status note.

Key design decisions:

- **Python does the counting, not the AI.** Every number (total rows, flagged rows, severity counts) is computed in code. An AI model is optional and is only asked to *word* the note from those numbers, with the instruction not to invent details. If no AI key is set, or the AI call fails, a built-in template writes the note instead, so the app never depends on an AI service.
- **A person stays in charge.** Each exception must be approved, rejected or resolved by a reviewer. The report cannot be finalized while any exception is unreviewed, and a finalized report is locked.
- **Same output every time.** The result is always the same JSON shape, which makes it easy to test and to export as CSV or PDF.

## 3. What failed

Being honest about the problems found while testing:

- **A fractional quantity (2.5 units) is not flagged.** The rules only check that quantity is between 1 and 10,000, not that it is a whole number. Fix idea: add an "integer only" option to the rules.
- **A fully blank column is reported misleadingly.** The reader drops any column that is empty in every row, so the analyzer then says the required column is *missing from the header* when it is actually present but empty. The row-level "missing value" findings a reviewer would expect do not appear.
- **Outlier detection stays silent on small files.** It needs at least 8 rows to work, by design, so one extreme value in a 3-row file is not flagged.
- **My first test run showed 3 failures, but 2 of them were bad tests.** I had used one-row files, which made a whole column blank and triggered the blank-column behavior above. I rewrote those two tests to use realistic two-row files and kept the blank-column situation as its own test (T29). The expected results were not changed to match the output.
- **The optional AI-written note was not part of the test set.** The tests run the rule-based path only, because no API key was set. The AI wording has not been measured.

## 4. How it was measured

- **Test set:** 33 cases in `tests/run_eval.py`, covering each rule (missing values, duplicates, ranges, numbers, emails, dates, categories, outliers), tricky acceptable inputs (extra spaces, lower-case status, day-first dates), bad files (empty, wrong type, header only, renamed file), and the human-approval steps.
- **Method:** for each case, the expected result was written down *before* running it. The script then runs the real pipeline and compares the flagged rows and issue types exactly. Run it yourself with `python tests/run_eval.py`.
- **Result:** **31 of 33 cases right (94%).** The two wrong answers are the fractional quantity and the blank column described above. Every case, with expected vs. actual output, is recorded in [TEST_SET.md](TEST_SET.md).
- **Sample file check:** on `sample_data/sample_orders.csv` (60 rows with planted problems) the agent flagged 12 exceptions across 12 rows and rated the file "Attention Required".
- **Limits of this measurement:** the cases are small and written by the author, so they show the rules behave as designed, not that FlowPilot would catch every error in real company data.
