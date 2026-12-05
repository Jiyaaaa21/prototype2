# Retired Streamlit interface

The BizTwin interface is now the React app in `web/`, served by the API in `src/api/`. This folder keeps the old
Streamlit pages for one release so they can be compared against the new ones. **It is not maintained.** Nothing outside
this folder imports it, and it can be deleted whenever you are ready (`git rm -r legacy`).

What is here

| Path | Contents |
|---|---|
| `app.py` | The Streamlit entry point |
| `dashboard/` | Overview, Month-by-month (Dynamic Twin) pages and the theme |
| `scenario_page.py` | The What-If page |
| `tests/`, `scripts/` | The tests that belong to these pages |

Run it (from the repository root)

```bash
pip install -r legacy/requirements-legacy.txt
PYTHONPATH=. streamlit run legacy/app.py            # PowerShell: $env:PYTHONPATH="."; streamlit run legacy/app.py
PYTHONPATH=. python -m pytest legacy/tests           # its tests (the main `pytest` does not run them)
```

The first start runs the full historical replay and takes about two minutes.
