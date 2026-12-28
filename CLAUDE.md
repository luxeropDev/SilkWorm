# SilkWorm: notes for contributors

- Run: `streamlit run app.py`. Tests: `python -m pytest`. Regenerate the submission file: `python -m core.cli`.
- `core/` must not import Streamlit. The interface, CLI and exports all go through `core/analytics/pipeline.analyze`.
- Detectors report strength (0..1) and text; only `core/analytics/risk_engine.py` makes scores. All parameters live in `config/settings.py`.
- After any change to scoring, regenerate `results.csv`; a test compares it byte for byte. Update the figures in `README.md` and `docs/methodology.md` too.
- Results must stay deterministic: sort before iterating over groups or sets.
- City, channel and account age must never produce a high score on their own.
- `st.html` removes inline SVG; draw small shapes with CSS. Escape every value that comes from a dataset.
- Documentation is in Russian, the interface is in English.
- Git: work on the current branch, do not push, no co-author trailers.
