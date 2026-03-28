# Anki LLM Checker

Simple Anki add-on for optional free-text answer checking with Google AI Studio (Gemini API).

## Quick start

1. Install the add-on in Anki:

   - AnkiWeb add-on ID: `696252875`
   - Or install from local files with `./install_to_anki.sh` / `.\install_to_anki.ps1`.

2. Generate a Google AI Studio API key:

   - Open `https://aistudio.google.com/`.
   - Sign in with your Google account.
   - Go to **Get API key** (or API keys section), then create a new key.
   - Copy the key.
   - Optional video guide for API key generation: https://www.youtube.com/watch?v=VPOSSQI-aJ4

3. Configure the add-on:

   - In Anki: `Tools -> Anki LLM Checker Settings`.
   - Paste your API key.
   - Set your preferred model/options.
   - Edit your own system/persona prompt.

4. Start reviewing:
   - Open any deck.
   - Use the `LLM Check` panel in review mode.
   - Type your answer and press `Check`.

## What v1 does

- Adds a small floating panel in review mode (`LLM Check`).
- Lets you type your own answer in a text input.
- Sends your answer + **all note fields with field names** to Gemini.
- Returns:
  - `PASS` / `FAIL`
  - missing elements list
  - one-sentence feedback
- Does not block normal Anki grading (`Again/Hard/Good/Easy`).

## Privacy note

Google AI Studio Free Tier may use submitted data for model improvement. Do not send highly sensitive personal or confidential data.

### Install

macOS/Linux:

```sh
./install_to_anki.sh
```

Windows:

```powershell
.\install_to_anki.ps1
```

Then restart Anki.

### Build `.ankiaddon`

macOS/Linux:

```sh
./build_ankiaddon.sh
```

Windows:

```powershell
.\build_ankiaddon.ps1
```
