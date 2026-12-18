# Study Hub

An offline-first, babader-inspired Python/Streamlit study application built around strict data/code separation, versioned persistent progress, multi-language vocabulary readiness, isolated university course namespaces, and an opt-in local Ollama AI assistant with silent offline fallback.

---

## Folder Tree

```text
study-hub/
├── app.py                              # Main Streamlit app (Study Workspace, Library & Decks, Import & AI Studio, Courses)
├── requirements.txt                    # Python dependencies
├── README.md                           # Architecture, schemas, setup & expansion guide
├── src/
│   ├── __init__.py
│   ├── schemas.py                      # Versioned schema constants, validation, deterministic IDs, normalization
│   ├── storage.py                      # External loaders, atomic JSON writes, non-destructive migration & namespace isolation
│   ├── importer.py                     # Bulk CSV / JSON / line parsers + Quizlet TSV exporter
│   ├── ai_assistant.py                 # Local Ollama-first AI helper + optional external API slot + silent offline fallback
│   ├── scaffold.py                     # CLI/programmatic scaffolder for language packs & isolated course modules
│   └── ui/
│       ├── __init__.py
│       ├── theme.py                    # Babader-inspired dark/light CSS themes and palette tokens
│       └── components.py               # Flashcards, compact KPI strip, Space/1/2/3 keyboard bridge, SpeechSynthesis bar
├── data/
│   ├── languages.json                  # Language registry (`en` active, `de` reserved)
│   ├── vocab/
│   │   ├── en_oxford_seed.json         # Starter Oxford 5000 (A1-C1) + separate phrasal_verbs seed bank
│   │   └── README.md
│   ├── progress/
│   │   └── state.json                  # Schema-versioned progress, multi-decks, review queues & UI preferences
│   └── courses/
│       └── README.md                   # Isolated university course namespace docs (unpopulated in initial core release)
├── templates/
│   ├── vocab_import_template.csv       # Starter CSV template for bulk vocabulary import
│   ├── vocab_import_template.json      # Starter JSON template
│   └── course_cards_template.json      # Starter course cards schema template
└── tests/
    └── test_core.py                    # Unit tests for migrations, safe merges, isolation, import/export & offline AI
```

---

## Quick Start

```bash
cd study-hub
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

Run unit tests:
```bash
python -m unittest discover -s tests -v
```

### Optional Local Ollama Setup
If you want opt-in AI explanations, practice generation, or staged candidate drafting:
```bash
ollama serve
ollama pull llama3.1:8b
```
Then open **AI Assistant (Local Ollama)** in the sidebar, toggle **Enable AI Assistant**, and optionally click **Check Local Ollama**. If Ollama is stopped or unreachable, Study Hub stays silently in offline mode without crashing or touching your study progress.

---

## Data Schemas

### 1. Vocabulary Pack (`data/vocab/<lang>_seed.json` and `<lang>_custom.json`)
- Oxford 5000 single/headword entries (`A1`–`C1`) are grouped into `daily_spoken`, `formal_written`, and `business_economics`.
- Multi-word phrasal verbs are stored in the separate `phrasal_verbs` group (`source_list: "phrasal_verbs_supplement"`).
- `pos` is informational metadata only; custom decks can freely mix levels, groups, and POS tags, and a card can belong to multiple decks.

```json
{
  "schema_version": 1,
  "language": "en",
  "source": "Oxford 5000 Starter Core (A1-C1) + Phrasal Verbs",
  "updated_at": "2026-12-18T00:00:00Z",
  "entries": [
    {
      "id": "en:allocate:verb",
      "term": "allocate",
      "language": "en",
      "level": "B2",
      "group": "business_economics",
      "pos": "verb",
      "meaning": "to distribute resources, money, or time for a specific purpose",
      "example": "Managers must allocate scarce capital to the highest-return projects.",
      "notes": "Noun: allocation ('resource allocation').",
      "source_list": "oxford_5000",
      "tags": ["economics", "strategy"]
    }
  ]
}
```

### 2. Bulk CSV Schema (`templates/vocab_import_template.csv`)
```csv
term,level,group,pos,meaning,example,notes,source_list,tags
mitigate,C1,formal_written,verb,to make something less harmful or severe,Diversification helps mitigate portfolio risk.,Collocation: mitigate risk,oxford_5000,risk;finance
```

### 3. Persistent Progress State (`data/progress/state.json`)
Strictly isolates `vocab.<lang>` from `courses.<course_slug>`, supports schema-versioned non-destructive migration (with automatic backup on version bump), and never persists secret external API keys on disk.

```json
{
  "schema_version": 1,
  "updated_at": "2026-12-18T00:00:00Z",
  "preferences": {
    "theme": "dark",
    "active_language": "en",
    "speech_rate": 1.0,
    "ai": {
      "enabled": false,
      "provider": "ollama",
      "ollama_base_url": "http://localhost:11434",
      "ollama_model": "llama3.1:8b",
      "timeout_seconds": 15,
      "external_base_url": "https://api.openai.com/v1",
      "external_model": "gpt-4o-mini"
    }
  },
  "namespaces": {
    "vocab": {
      "en": {
        "progress": {},
        "decks": {},
        "review_queue": []
      }
    },
    "courses": {}
  }
}
```

### 4. Isolated Course Module (`data/courses/<course_slug>/cards.json` & `notes.md`)
```json
{
  "schema_version": 1,
  "course_slug": "genel_isletme",
  "title": "Genel İşletme",
  "language": "tr",
  "term": "2026-Fall",
  "description": "Isolated university course flashcard module.",
  "cards": [
    {
      "id": "course:genel_isletme:a1b2c3d4e5",
      "topic": "Ünite 1",
      "prompt": "Question or concept prompt",
      "answer": "Concise core answer",
      "explanation": "Context, citations, or exam cues",
      "tags": ["unite-1"],
      "difficulty": "core"
    }
  ]
}
```

---

## Step-by-Step Expansion Commands

### Add German (`de`) in September (or Any New Language)
```bash
python -m src.scaffold language de --name "German" --native-name "Deutsch" --locale "de-DE"
```
Then switch **Vocabulary Language** to **German (de)** in the sidebar and import your German CSV/JSON/line list in **Import & AI Studio**. Your English decks, ratings, and review queue remain untouched under `namespaces.vocab.en`.

### Add Isolated University Course Modules Later
```bash
python -m src.scaffold course genel_isletme --title "Genel İşletme" --language tr --term "2026-Fall"
python -m src.scaffold course hukuka_giris --title "Hukuka Giriş" --language tr --term "2026-Fall"
python -m src.scaffold course iktisada_giris --title "İktisada Giriş" --language tr --term "2026-Fall"
```
Each module gets its own `data/courses/<slug>/cards.json`, `data/courses/<slug>/notes.md`, and isolated progress/wrong-answer queue under `namespaces.courses.<slug>`.
