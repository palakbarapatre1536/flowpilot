# Two-minute video script (about 270 words)

Read this naturally. Use the screen steps in brackets. Aim for 1:45 to 2:00.

**[0:00, GitHub repo page]**
Hi, this is FlowPilot, a small agent that checks spreadsheets for mistakes so people don't have to do it by hand.

**[0:15, open the app, Upload page]**
The problem is simple: orders and invoices live in spreadsheets, and one wrong row, like a duplicate ID or an impossible date, can end up in a report people trust.

**[0:30, upload sample_orders.xlsx]**
Here I upload a sample file with sixty orders. FlowPilot reads it, checks every row against a set of rules, and rates each problem High, Medium or Low.

**[0:50, results page]**
Out of sixty rows, twelve have problems. For each one it tells me the row, the column, what's wrong and how to fix it. It also writes a short status note. All the counting is done in code, not by AI, so the numbers can be trusted.

**[1:10, review the exceptions]**
Now the important part: a person stays in control. I approve or reject each problem. [Try Finalize early.] If I try to finalize while some are unreviewed, it refuses. [Review all, then finalize.] Now it works, and the report is locked.

**[1:30, download report, then open docs/TEST_SET.md]**
I can download the report as CSV or PDF. To check the agent, I wrote thirty-three test cases. It got thirty-one right. It misses fractional quantities and gives a confusing message for a fully blank column, and I've documented both.

**[1:50, repo page]**
No personal data goes to any AI, everything is cited by row and column, and nothing is published without human approval. Thanks for watching.
