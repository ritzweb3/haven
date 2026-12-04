# Haven - a command-line emotional support companion

A gentle terminal chatbot that listens, reflects your feelings back, and offers
simple tools: guided breathing, grounding, mood tracking and a private journal.

Haven is **not** a therapist or a crisis service. If you are in danger, contact
local emergency services or a crisis line (https://findahelpline.com).

## Run it

    python3 haven.py            # offline mode: no internet, no dependencies
    python3 haven.py --ai       # AI mode (needs ANTHROPIC_API_KEY)

Requires Python 3.8+. No packages to install.

AI mode:

    export ANTHROPIC_API_KEY="your-key"
    export HAVEN_MODEL="claude-sonnet-5-5"   # optional
    python3 haven.py --ai

If the API is unreachable, Haven falls back to offline mode automatically.

## Commands

| Command | What it does |
|---|---|
| /breathe | Guided box breathing (4-4-4-4) |
| /ground | 5-4-3-2-1 grounding exercise |
| /mood, /moods | Log and view mood check-ins (1-10) |
| /journal, /history | Write and read private journal entries |
| /resources | Crisis and support resources |
| /erase | Delete all saved data |
| /help, /quit | Help and exit |

## Design notes

- **Safety first.** Every message is checked locally for crisis language
  *before* anything else (including before any API call). Matches get a
  caring response and pointers to emergency services and real people.
  Edit `CRISIS_PATTERNS` and `RESOURCES` in `haven.py` for your country.
- **Privacy.** Moods and journal live in `~/.haven/` (change with `HAVEN_HOME`).
  Offline mode sends nothing anywhere. In AI mode your messages go to the API.
- **How offline replies work.** Keyword-based emotion detection (11 emotions),
  pronoun-swapping reflection ("I'm tired" -> "I hear that you're tired"),
  varied validation + gentle follow-up question, and a suggested tool every few turns.

## Test

    python3 test_haven.py

## Ideas to extend

- Add emotions or phrases to `EMOTIONS` and `RESPONSES`
- Export journal to a text file
- Daily check-in reminder via cron
- Swap the rule engine for a local model
