# Vocabulary Data Directory (`data/vocab/`)

This directory stores external, schema-versioned vocabulary packs strictly separated from application code and university course modules.

## Naming Convention
- Seed packs: `<lang>_seed.json` or `<lang>_<source>_seed.json` (e.g., `en_oxford_seed.json`, `de_seed.json`)
- User imports & AI-approved additions: `<lang>_custom.json` (created automatically on first confirmed import)

## Multi-Language Expansion (e.g. German in September)
Run:
```bash
python -m src.scaffold language de --name "German" --native-name "Deutsch" --locale "de-DE"
```
This creates `data/vocab/de_seed.json` and activates `de` in `data/languages.json` without touching `en` progress or decks in `data/progress/state.json`.
