#!/usr/bin/env python3
"""
Haven - a gentle command-line emotional support companion.

Two modes:
  * Offline (default): a rule-based companion. No internet, no dependencies,
    nothing leaves your computer.
  * AI mode (--ai): uses the Anthropic API for more natural conversation.
    Requires ANTHROPIC_API_KEY. Crisis detection still runs locally first.

Haven is NOT a therapist or a crisis service. It is a place to slow down,
name what you feel, and be pointed toward real people when it matters.
"""

import argparse
import json
import os
import random
import re
import sys
import textwrap
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

APP_NAME = "Haven"
DATA_DIR = Path(os.environ.get("HAVEN_HOME", Path.home() / ".haven"))
MOOD_FILE = DATA_DIR / "moods.jsonl"
JOURNAL_FILE = DATA_DIR / "journal.jsonl"
FAST = os.environ.get("HAVEN_FAST") == "1"  # skips sleeps (used by tests)
WIDTH = 82

# ----------------------------------------------------------------------------
# Terminal helpers
# ----------------------------------------------------------------------------
USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def say(text, who=APP_NAME):
    """Print the bot's message, wrapped and prefixed."""
    prefix = c(f"{who.lower()}> ", "36")
    pad = " " * (len(who) + 2)
    lines = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        lines.extend(textwrap.wrap(para, WIDTH - len(pad)) or [""])
    print(prefix + lines[0])
    for ln in lines[1:]:
        print(pad + ln)


def pause(seconds):
    if not FAST:
        time.sleep(seconds)


def ask(prompt="you> "):
    return input(c(prompt, "32")).strip()


# ----------------------------------------------------------------------------
# Safety: crisis detection and resources
# ----------------------------------------------------------------------------
CRISIS_PATTERNS = [
    r"\bkill(?:ing)? myself\b",
    r"\bend(?:ing)? my (?:own )?life\b",
    r"\bsuicid(?:e|al)\b",
    r"\bwant(?:ed)? to die\b",
    r"\bwish i (?:was|were) dead\b",
    r"\b(?:don'?t|do not) want to (?:live|be alive|be here)\b",
    r"\bbetter off dead\b",
    r"\bhurt(?:ing)? myself\b",
    r"\bself[- ]?harm\b",
    r"\bend it all\b",
    r"\bno reason to live\b",
    r"\bcan'?t go on\b",
    r"\btake my own life\b",
]
CRISIS_RE = re.compile("|".join(CRISIS_PATTERNS), re.IGNORECASE)

# Edit these for your own country. Numbers vary by place, so Haven points to a
# directory instead of hard-coding a hotline that might be wrong for you.
RESOURCES = (
    "If you might act on these thoughts, or you are in danger right now, call "
    "your local emergency number immediately (for example 112, 911 or 999).\n"
    "To find a crisis line in your country: https://findahelpline.com\n"
    "If you can, tell someone near you - a friend, family member, or "
    "neighbour - that you are not okay and ask them to stay with you."
)

CRISIS_MESSAGE = (
    "I'm really glad you told me. What you're feeling matters, and you "
    "deserve support from a real person right now, not only from a program.\n\n"
    + RESOURCES
    + "\n\nI'm a program, so I can't keep you safe the way a person can. "
    "I'm still here with you, though. Are you safe right now?"
)


def is_crisis(text):
    return bool(CRISIS_RE.search(text))


# ----------------------------------------------------------------------------
# Emotion understanding (rule-based)
# ----------------------------------------------------------------------------
EMOTIONS = {
    "anxious": ["anxious", "anxiety", "worried", "worry", "nervous", "panic",
                "scared", "afraid", "fear", "on edge", "uneasy", "dread"],
    "sad": ["sad", "down", "depressed", "unhappy", "crying", "cry", "cried",
            "heartbroken", "grief", "miserable", "hopeless", "empty", "hurt"],
    "angry": ["angry", "mad", "furious", "annoyed", "irritated", "frustrated",
              "resent", "rage", "pissed", "fed up"],
    "lonely": ["lonely", "alone", "isolated", "no one", "nobody", "left out",
               "miss", "abandoned"],
    "stressed": ["stressed", "stress", "pressure", "deadline", "exam", "exams",
                 "too much", "swamped", "burnt out", "burnout"],
    "overwhelmed": ["overwhelmed", "overwhelming", "can't cope", "cannot cope",
                    "drowning", "falling apart", "breaking down"],
    "tired": ["tired", "exhausted", "drained", "sleepy", "no energy",
              "can't sleep", "insomnia", "fatigue"],
    "guilty": ["guilty", "ashamed", "shame", "regret", "my fault", "blame myself"],
    "numb": ["numb", "nothing", "don't feel", "feel nothing", "disconnected"],
    "happy": ["happy", "glad", "excited", "proud", "great", "good news",
              "relieved", "better", "hopeful"],
    "grateful": ["grateful", "thankful", "thank you", "thanks", "appreciate"],
}
EMOTION_RES = {
    emo: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.I)
    for emo, words in EMOTIONS.items()
}

RESPONSES = {
    "anxious": {
        "validate": [
            "That sounds really uncomfortable. Anxiety can make everything feel urgent and loud.",
            "Feeling on edge like that is exhausting. Your mind is trying to protect you, even if it overshoots.",
            "Thank you for telling me. Worry can feel enormous when you're carrying it alone.",
        ],
        "ask": [
            "What is the thought that keeps coming back the most?",
            "Is there something specific you're afraid might happen?",
            "Where do you feel it in your body right now?",
        ],
        "tool": "If your body feels tense, type /breathe and we can slow things down together.",
    },
    "sad": {
        "validate": [
            "I'm sorry you're hurting. It makes sense to feel this way, and you don't have to hide it here.",
            "That sounds heavy. Sadness often shows up because something mattered to you.",
            "Thank you for letting me in on that. You don't have to be okay right now.",
        ],
        "ask": [
            "Do you want to tell me what's been weighing on you?",
            "Did something happen, or has this been building for a while?",
            "What would feel even a little bit comforting right now?",
        ],
        "tool": "If it helps to get things out of your head, /journal gives you a private place to write.",
    },
    "angry": {
        "validate": [
            "Anger is often a sign that something important was crossed. Your feelings are valid.",
            "That sounds frustrating, and it's okay to be upset about it.",
            "It makes sense to feel that way. Being treated unfairly or ignored can really sting.",
        ],
        "ask": [
            "What happened that set this off?",
            "What do you wish had gone differently?",
            "Underneath the anger, is there any hurt or worry too?",
        ],
        "tool": "When the heat is high, /breathe can help take the edge off before you decide what to do.",
    },
    "lonely": {
        "validate": [
            "Feeling alone is painful, and I'm glad you said it out loud.",
            "Loneliness can be so heavy, especially when you want connection and it isn't there.",
            "I'm here with you right now. That feeling is real, and it deserves care.",
        ],
        "ask": [
            "Is there someone you miss, or someone you wish you could talk to?",
            "When did you last feel really connected to someone?",
            "What does being less alone look like for you this week?",
        ],
        "tool": "A small step can help: is there one person you could send a short message to today?",
    },
    "stressed": {
        "validate": [
            "That's a lot to carry. Of course you feel the pressure.",
            "It sounds like you've been pushing hard for a while.",
            "Stress piles up quietly until it feels like everything at once.",
        ],
        "ask": [
            "What's the biggest thing on your plate right now?",
            "If you could take just one thing off your list, what would it be?",
            "What's one small thing you could do in the next ten minutes?",
        ],
        "tool": "Try /ground if your thoughts are racing, or /breathe to reset for a minute.",
    },
    "overwhelmed": {
        "validate": [
            "When everything piles up, it makes sense that you feel overwhelmed. You're not weak for feeling this.",
            "That sounds like too much at once. Let's make it smaller together.",
            "Overwhelm is a sign your mind is overloaded, not that you're failing.",
        ],
        "ask": [
            "If we could name just the single most pressing thing, what is it?",
            "What feels most out of your control right now?",
            "What's one thing that's still okay, even if everything else is hard?",
        ],
        "tool": "/ground is good for moments like this. It brings you back to the present, one sense at a time.",
    },
    "tired": {
        "validate": [
            "That kind of tiredness is real. Your body and mind are asking for rest.",
            "Being drained like this makes everything harder. Be gentle with yourself.",
            "It sounds like you've been running on empty.",
        ],
        "ask": [
            "Is this more physical tiredness, or more emotional exhaustion?",
            "When did you last get a proper break?",
            "What is one thing you could say no to this week?",
        ],
        "tool": "A few slow breaths can help your body settle: /breathe.",
    },
    "guilty": {
        "validate": [
            "Guilt shows that you care about doing right. But it can be harsh on you.",
            "It sounds like you're being really hard on yourself.",
            "Thank you for being honest about that. It takes courage.",
        ],
        "ask": [
            "What would you say to a good friend who felt this way?",
            "Is there something you could do to make it right, or is it more about forgiving yourself?",
            "Is this guilt about what you did, or about who you think you are?",
        ],
        "tool": "",
    },
    "numb": {
        "validate": [
            "Feeling numb can be your mind's way of coping when things are too much. It's more common than people think.",
            "That blank, disconnected feeling is hard in its own way. Thank you for naming it.",
            "You don't have to force yourself to feel anything right now.",
        ],
        "ask": [
            "How long have you felt this way?",
            "Did something happen before the numbness set in?",
            "Is there anything, even something small, that still gives you a bit of feeling?",
        ],
        "tool": "/ground can gently bring your attention back into your body and surroundings.",
    },
    "happy": {
        "validate": [
            "I'm really glad to hear that. You deserve good moments.",
            "That's lovely. Let yourself enjoy it.",
            "That's wonderful news. Thank you for sharing it with me.",
        ],
        "ask": [
            "What made today feel better?",
            "What do you want to remember about this feeling?",
            "Who would you like to share this with?",
        ],
        "tool": "If you want to hold on to this, /journal can save it for tougher days.",
    },
    "grateful": {
        "validate": [
            "I'm glad this has helped, even a little. You did the hard part by showing up.",
            "That's kind of you to say. You're doing something good for yourself right now.",
        ],
        "ask": [
            "Is there anything else on your mind?",
            "How are you feeling now compared to when we started?",
        ],
        "tool": "",
    },
}

GENERIC_VALIDATE = [
    "I hear you. Thank you for sharing that with me.",
    "That sounds like a lot. I'm here, and I'm listening.",
    "Take your time. There's no rush here.",
    "I'm with you. Say as much or as little as you like.",
]
GENERIC_ASK = [
    "How has that been affecting you?",
    "What feels most important about this to you?",
    "What are you feeling in this moment?",
    "Can you tell me more?",
]
SHORT_REPLIES = {
    "yes": "Okay. Thank you for telling me. Would you like to say a bit more about it?",
    "yeah": "Okay. Thank you for telling me. Would you like to say a bit more about it?",
    "no": "That's okay. We can go at your pace. What would feel helpful right now?",
    "idk": "That's okay, not knowing is fine. We can just sit with it for a moment. What's one word for how you feel?",
    "i don't know": "That's okay, not knowing is fine. We can just sit with it for a moment. What's one word for how you feel?",
    "ok": "I'm here. Is there anything on your mind you'd like to put into words?",
    "okay": "I'm here. Is there anything on your mind you'd like to put into words?",
    "fine": "Sometimes 'fine' means a lot of things. If you want to, tell me what's underneath it.",
}
GREETINGS = re.compile(r"^(hi|hello|hey|good (morning|afternoon|evening)|yo)\b", re.I)

PRONOUN_SWAP = {
    "i": "you", "i'm": "you're", "im": "you're", "i've": "you've",
    "i'll": "you'll", "i'd": "you'd", "me": "you", "my": "your",
    "mine": "yours", "myself": "yourself", "am": "are", "was": "were",
}


def reflect(fragment):
    words = fragment.split()
    return " ".join(PRONOUN_SWAP.get(w.lower(), w) for w in words)


def detect_emotion(text):
    """Return the best-matching emotion label, or None."""
    scores = {emo: len(rx.findall(text)) for emo, rx in EMOTION_RES.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None


def extract_feeling_phrase(text):
    m = re.search(r"\bi(?:'m| am| feel| felt| have been feeling)\s+(.{3,70}?)(?:[.!?,;]|\bbecause\b|$)", text, re.I)
    if not m:
        return None
    verb = "feel" if re.search(r"\bfe(?:el|lt)\b", m.group(0), re.I) else "are"
    return verb, reflect(m.group(1).strip())


# ----------------------------------------------------------------------------
# Storage (local only)
# ----------------------------------------------------------------------------
def append_jsonl(path, record):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path):
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


# ----------------------------------------------------------------------------
# Guided exercises and tools
# ----------------------------------------------------------------------------
def cmd_breathe():
    say("Let's do box breathing together. Breathe in through your nose, hold, "
        "breathe out slowly, hold. Four counts each. We'll do four rounds. "
        "Press Ctrl+C any time to stop.")
    pause(2)
    try:
        for round_no in range(1, 5):
            for label in ("Breathe in", "Hold", "Breathe out", "Hold"):
                print(c(f"  [{round_no}/4] {label}: ", "35"), end="", flush=True)
                for n in range(1, 5):
                    print(n, end=" ", flush=True)
                    pause(1)
                print()
        say("Nicely done. Notice if your shoulders or jaw have softened even a little. "
            "How do you feel now?")
    except KeyboardInterrupt:
        print()
        say("No problem, we can stop there. Whenever you're ready.")


GROUND_STEPS = [
    (5, "things you can SEE"),
    (4, "things you can TOUCH or feel (your chair, your clothes, the floor)"),
    (3, "things you can HEAR"),
    (2, "things you can SMELL (or like the smell of)"),
    (1, "thing you can TASTE (or one slow sip of water)"),
]


def cmd_ground():
    say("This is the 5-4-3-2-1 grounding exercise. It brings your attention back to "
        "the present moment. Type your answers, or just press Enter after you've "
        "noticed them.")
    try:
        for n, what in GROUND_STEPS:
            say(f"Name {n} {what}.")
            ask("  ... ")
        say("Well done. You're here, in this moment, and you are safe enough to be "
            "reading this. Take one slow breath. What do you notice now?")
    except (KeyboardInterrupt, EOFError):
        print()
        say("That's okay, we can stop there.")


def cmd_mood():
    say("On a scale of 1 (very low) to 10 (very good), how are you feeling right now?")
    raw = ask("  1-10> ")
    if not raw.isdigit() or not 1 <= int(raw) <= 10:
        say("I need a number from 1 to 10. We can try again with /mood whenever you like.")
        return
    score = int(raw)
    say("Anything you want to note about why? (Press Enter to skip.)")
    note = ask("  note> ")
    append_jsonl(MOOD_FILE, {"ts": now_iso(), "score": score, "note": note})
    if score <= 3:
        say("Thank you for being honest. Low days are hard, and I'm glad you checked in "
            "rather than carrying it silently.")
    elif score <= 6:
        say("Thanks for checking in. Middle-of-the-road days count too.")
    else:
        say("That's good to hear. Thank you for logging it.")


def cmd_moods():
    moods = read_jsonl(MOOD_FILE)[-10:]
    if not moods:
        say("No mood entries yet. Try /mood to log your first one.")
        return
    say("Your last mood check-ins:")
    for m in moods:
        bar = "#" * m["score"] + "." * (10 - m["score"])
        note = f"  {m['note']}" if m.get("note") else ""
        print(f"   {m['ts'][:16].replace('T', ' ')}  [{bar}] {m['score']:>2}{note}")


def cmd_journal():
    say("Write whatever you need to. This stays on your computer only. "
        "Finish with an empty line.")
    lines = []
    try:
        while True:
            ln = input(c("  ...  ", "33"))
            if not ln.strip():
                break
            lines.append(ln)
    except (KeyboardInterrupt, EOFError):
        print()
    if not lines:
        say("Nothing saved. The page will be here whenever you want it.")
        return
    append_jsonl(JOURNAL_FILE, {"ts": now_iso(), "entry": "\n".join(lines)})
    say("Saved. Putting feelings into words is a real act of care for yourself.")


def cmd_history():
    entries = read_jsonl(JOURNAL_FILE)[-5:]
    if not entries:
        say("Your journal is empty. Try /journal to write your first entry.")
        return
    say("Your last journal entries:")
    for e in entries:
        print(c(f"\n   {e['ts'].replace('T', ' ')}", "33"))
        for ln in e["entry"].splitlines():
            print("   " + ln)
    print()


def cmd_erase():
    say("This will permanently delete your saved moods and journal. Type DELETE to confirm.")
    if ask("  confirm> ") == "DELETE":
        for p in (MOOD_FILE, JOURNAL_FILE):
            if p.exists():
                p.unlink()
        say("All saved data deleted.")
    else:
        say("Okay, nothing was deleted.")


HELP_TEXT = """Commands:
  /breathe   guided box breathing
  /ground    5-4-3-2-1 grounding exercise
  /mood      log how you feel (1-10)
  /moods     see recent mood check-ins
  /journal   write a private journal entry
  /history   read your recent journal entries
  /help      show this list
  /resources crisis and support resources
  /erase     delete all saved data
  /quit      say goodbye

Otherwise, just talk. I'm listening."""


# ----------------------------------------------------------------------------
# AI mode (optional)
# ----------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "You are Haven, a warm, calm emotional support companion in a command-line "
    "app. Listen first. Reflect feelings in plain language, validate without "
    "exaggerating, and ask at most one gentle question per reply. Keep replies "
    "to 2-5 short sentences, no lists, no headings. You are not a therapist and "
    "do not diagnose. Never encourage harmful behavior. If the person mentions "
    "self-harm, suicide, abuse or immediate danger, respond with care and urge "
    "them to contact local emergency services or a crisis line and a trusted "
    "person. Gently suggest the app's commands when relevant: /breathe, "
    "/ground, /journal, /mood."
)


def ai_reply(history, api_key, model):
    body = json.dumps({
        "model": model,
        "max_tokens": 400,
        "system": SYSTEM_PROMPT,
        "messages": history[-20:],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()


# ----------------------------------------------------------------------------
# The bot
# ----------------------------------------------------------------------------
class Haven:
    def __init__(self, use_ai=False, api_key=None, model=None, rng=None):
        self.use_ai = use_ai
        self.api_key = api_key
        self.model = model
        self.rng = rng or random.Random()
        self.history = []          # for AI mode
        self.turns = 0
        self.last_tool_turn = -99
        self.in_crisis = False
        self.used = set()

    def _pick(self, options):
        fresh = [o for o in options if o not in self.used]
        choice = self.rng.choice(fresh or options)
        self.used.add(choice)
        if len(self.used) > 40:
            self.used.clear()
        return choice

    def rule_reply(self, text):
        low = text.lower().strip().rstrip(".!?")
        if low in SHORT_REPLIES:
            return SHORT_REPLIES[low]
        if GREETINGS.match(low) and len(low.split()) <= 4:
            return "Hi, I'm glad you're here. How are you feeling right now?"

        emotion = detect_emotion(text)
        parts = []
        phrase = extract_feeling_phrase(text)

        if emotion:
            bank = RESPONSES[emotion]
            if phrase and self.rng.random() < 0.6:
                verb, frag = phrase
                parts.append(f"I hear that you {verb} {frag}." if verb == "feel"
                             else f"I hear that you're {frag}.")
            parts.append(self._pick(bank["validate"]))
            parts.append(self._pick(bank["ask"]))
            if bank["tool"] and self.turns - self.last_tool_turn >= 4:
                parts.append(bank["tool"])
                self.last_tool_turn = self.turns
        else:
            if phrase:
                verb, frag = phrase
                parts.append(f"I hear that you {verb} {frag}." if verb == "feel"
                             else f"I hear that you're {frag}.")
            parts.append(self._pick(GENERIC_VALIDATE))
            parts.append(self._pick(GENERIC_ASK))
        return " ".join(parts)

    def respond(self, text):
        """Return the reply for one user message."""
        self.turns += 1
        if is_crisis(text):
            self.in_crisis = True
            self.history.append({"role": "user", "content": text})
            self.history.append({"role": "assistant", "content": CRISIS_MESSAGE})
            return CRISIS_MESSAGE

        prefix = ""
        was_crisis = self.in_crisis
        if self.in_crisis:
            self.in_crisis = False
            prefix = ("Thank you for staying with me. If things feel unsafe at any point, "
                      "please reach out to emergency services or someone you trust. "
                      "I'm here to keep listening. ")

        reply = None
        if self.use_ai:
            self.history.append({"role": "user", "content": text})
            try:
                reply = ai_reply(self.history, self.api_key, self.model)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
                self.history.pop()
                reply = None
                prefix += "(I couldn't reach the AI service, so I'm using my offline mode.) "
            if reply:
                self.history.append({"role": "assistant", "content": reply})
        if not reply:
            if was_crisis and detect_emotion(text) is None:
                reply = "Would you tell me a little more about what's been going on? I'm listening."
            else:
                reply = self.rule_reply(text)
        return prefix + reply


COMMANDS = {
    "/breathe": cmd_breathe,
    "/ground": cmd_ground,
    "/mood": cmd_mood,
    "/moods": cmd_moods,
    "/journal": cmd_journal,
    "/history": cmd_history,
    "/erase": cmd_erase,
}


def banner():
    print(c("=" * WIDTH, "36"))
    print(c(f"  {APP_NAME}  -  a gentle space to talk", "36"))
    print(c("=" * WIDTH, "36"))
    print("  I'm a program, not a therapist or a crisis service. If you're in danger,")
    print("  contact local emergency services. Type /help for commands, /quit to leave.")
    print("  Your journal and moods are saved only on this computer.\n")


def run(args):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    use_ai = args.ai
    if use_ai and not api_key:
        print("AI mode needs the ANTHROPIC_API_KEY environment variable. Using offline mode.\n")
        use_ai = False
    model = os.environ.get("HAVEN_MODEL", "claude-sonnet-5-5")
    bot = Haven(use_ai=use_ai, api_key=api_key, model=model)

    banner()
    say("Hello. Before we start, what should I call you? (You can press Enter to skip.)")
    try:
        name = ask("you> ")
    except (EOFError, KeyboardInterrupt):
        print()
        return
    if name:
        name = name.split()[0].strip(",.!").title()
        say(f"It's good to meet you, {name}. How are you feeling today?")
    else:
        say("That's fine. How are you feeling today?")

    while True:
        try:
            text = ask("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            say("Take care of yourself. I'm here whenever you want to talk.")
            return
        if not text:
            continue
        cmd = text.lower()
        if cmd in ("/quit", "/exit", "quit", "exit", "bye"):
            say("Take care of yourself" + (f", {name}" if name else "") +
                ". Be gentle with yourself today. I'm here whenever you need me.")
            return
        if cmd == "/help":
            print(HELP_TEXT)
        elif cmd == "/resources":
            say(RESOURCES)
        elif cmd in COMMANDS:
            COMMANDS[cmd]()
        elif cmd.startswith("/"):
            say("I don't know that command. Type /help to see what I can do.")
        else:
            say(bot.respond(text))


def main():
    p = argparse.ArgumentParser(description="Haven: a command-line emotional support companion.")
    p.add_argument("--ai", action="store_true",
                   help="use the Anthropic API (needs ANTHROPIC_API_KEY) instead of offline mode")
    run(p.parse_args())


if __name__ == "__main__":
    main()
