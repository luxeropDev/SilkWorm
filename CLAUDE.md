# SilkWorm: notes for contributors

- Run: `streamlit run app.py`. Tests: `python -m pytest`. Regenerate the submission file: `python -m core.cli`.
- `core/` must not import Streamlit. The interface, CLI and exports all go through `core/analytics/pipeline.analyze`.
- Detectors report strength (0..1) and text; only `core/analytics/risk_engine.py` makes scores. All parameters live in `config/settings.py`.
- After any change to scoring, regenerate `results.csv`; a test compares it byte for byte. Update the figures in `README.md` and `docs/methodology.md` too, then run `python tools/build_submission.py` (keep the `--team`, `--repo` and `--video` values).
- The Isolation Forest is a second opinion with weight 0 (`docs/ml.md`). Never report precision or recall for the organizer dataset: it has no labels.
- The assistant may send only what `core/assistant/evidence.py` builds.
- Results must stay deterministic: sort before iterating over groups or sets.
- City, channel and account age must never produce a high score on their own.
- `st.html` removes inline SVG; draw small shapes with CSS. Escape every value that comes from a dataset.
- Everything the user sees is in Russian: interface, reports, CLI, documentation. Column names such as `risk_score` stay as they are.
- Level keys stay `Low/Medium/High` in code; show them through `LEVEL_LABELS`. Format numbers, dates and plurals with `core/text.py`.
- `static/ru.js` translates Streamlit's own strings; recheck it after a Streamlit upgrade. Lexend has no Cyrillic, so Russian text uses Montserrat.
- Git: work on the current branch, do not push, no co-author trailers.
