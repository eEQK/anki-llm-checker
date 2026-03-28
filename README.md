# Anki LLM Checker

Simple Anki add-on for optional free-text answer checking with Google AI Studio (Gemini API).

## What v1 does

- Adds a small floating panel in review mode (`LLM Check`).
- Lets you type your own answer in an optional text input.
- Sends your answer + **all note fields with field names** to Gemini.
- Returns:
  - `PASS` / `FAIL`
  - missing elements list
  - one-sentence feedback
- Does not block normal Anki grading (`Again/Hard/Good/Easy`).

## Privacy note

Google AI Studio Free Tier may use submitted data for model improvement. Do not send highly sensitive personal or confidential data.

## Configure

1. Open Anki.
2. Go to `Tools -> Anki LLM Checker Settings`.
3. Paste your API key.
4. Optionally change model (default: `gemini-3.1-flash-lite-preview`) and timeout.

## Install (macOS)

```sh
./install_to_anki.sh
```

Then restart Anki.

## Install (Windows)

```powershell
.\install_to_anki.ps1
```

Then restart Anki.

## Build `.ankiaddon`

macOS/Linux:

```sh
./build_ankiaddon.sh
```

Windows:

```powershell
.\build_ankiaddon.ps1
```
