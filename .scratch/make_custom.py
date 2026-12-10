import json
import os

OUT = os.path.join(os.getcwd(), ".scratch", "scripts")
script = {
    "notes_after_each_turn": True,
    "turns": [
        {
            "question": "Tell me about a time you disagreed with a teammate about a design decision.",
            "answer": "I disagreed about the storage format, we measured both, and chose the one that was simpler to recover.",
        },
        {"question": None, "answer": "Yes, I wrote most of the storage layer and the tests around it."},
        {"question": None, "answer": "I don't remember the exact number."},
        {"question": None, "answer": "It parses the input, validates the fields, and writes one line per note."},
        {"question": None, "answer": "Because a partial write could corrupt the last line, so I keep the old lines untouched."},
    ],
}
json.dump(script, open(os.path.join(OUT, "candidate_01_custom.json"), "w", encoding="utf-8"), indent=2)
print("written")
