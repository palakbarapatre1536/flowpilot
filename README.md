# FlowPilot – AI Workflow Automation Agent

Upload an Excel/CSV file → Python tools analyze it → exceptions are flagged with severity → a structured status note is generated → a human reviews, finalizes and downloads the report.

## Setup
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add LLM_API_KEY for AI-written notes
python app.py                   # open http://127.0.0.1:5000
```
Try it with `sample_data/sample_orders.xlsx` (60 orders with planted problems).

## How it demonstrates the three skills
- **Tool use** – `services/` holds four callable tools: `read_spreadsheet`, `analyze_data`, `detect_exceptions`, `build_result`, plus `report_generator` (CSV/PDF). `run_pipeline()` in `app.py` chains them.
- **Structured output** – every analysis returns the same JSON (`total_records`, `valid_records`, `exceptions_count`, `exceptions[]`, `observations`, `recommended_actions`, `status_note`, `overall_status`). All counts are computed in Python.
- **Error handling** – invalid type, empty/corrupted/oversized files, missing columns, bad values, duplicates, AI outage (falls back to a built-in note), DB errors and unexpected errors all return clear messages instead of crashing.

## Configurable rules
Defaults live in `services/data_analyzer.py` (`DEFAULT_RULES`). Create a `rules.json` in the project root to override any key, e.g.
```json
{"required_columns": ["invoice_id", "total"], "unique_columns": ["invoice_id"],
 "numeric_rules": {"total": {"min": 0, "max": 50000}}, "email_columns": [], "date_columns": ["issued"], "allowed_values": {}}
```

## Privacy
Uploaded files are deleted right after analysis. Only aggregate counts (never cell values) are sent to the AI service, and only if `LLM_API_KEY` is set. Reports are never published automatically.


## Project documentation

- [Write-up](docs/WRITEUP.md): the problem, the approach, what failed, and how it was measured
- [Test set and results](docs/TEST_SET.md): 33 test cases with expected vs. actual answers (31 right, 2 wrong)
- [Responsible use](docs/RESPONSIBLE_USE.md): no personal data in prompts, sources cited, human approval before finalizing
- [Video walkthrough](https://drive.google.com/drive/folders/1lgguN47Qw9hcAuexu6vFyM26BwQx2V_y?usp=sharing)

## Run the tests

```bash
python tests/run_eval.py
```