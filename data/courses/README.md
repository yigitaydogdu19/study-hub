# Isolated Course Modules (`data/courses/`)

University course decks live here in strictly isolated per-course namespaces:

```text
data/courses/<course_slug>/
├── cards.json
└── notes.md
```

Reserved future slugs (intentionally unpopulated in the initial vocabulary core release):
- `genel_isletme`
- `hukuka_giris`
- `iktisada_giris`

## Namespace Isolation Guarantee
- Course cards are never merged into `data/vocab/` pools.
- Course progress, custom decks, and review/wrong-answer queues are stored under `data/progress/state.json -> namespaces.courses.<course_slug>`, completely separated from `namespaces.vocab.<lang>`.

## Scaffolding a Course Module Later
```bash
python -m src.scaffold course genel_isletme --title "Genel İşletme" --language tr
python -m src.scaffold course hukuka_giris --title "Hukuka Giriş" --language tr
python -m src.scaffold course iktisada_giris --title "İktisada Giriş" --language tr
```
