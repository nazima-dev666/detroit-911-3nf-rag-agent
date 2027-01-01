# Test report

Run: 2027-01-01 19:52, backend duckdb, model gemini-3.5-flash-lite

| Set | Passed | Total |
|---|---|---|
| examples | 30 | 30 |
| holdout | 11 | 11 |
| **all** | **41** | **41** |

Models that answered: gemini-3.5-flash-lite (41)

| Business problem | Passed | Total |
|---|---|---|
| BP1 | 6 | 6 |
| BP2 | 6 | 6 |
| BP3 | 5 | 5 |
| BP4 | 4 | 4 |
| BP5 | 4 | 4 |
| BP6 | 6 | 6 |
| BP7 | 5 | 5 |
| BP8 | 5 | 5 |

## Failed tests: 0

The first run on the same day passed 40 of 41: q02 failed and was fixed with one rule in the prompt and the RAG (see `docs/technical_report.md`).
