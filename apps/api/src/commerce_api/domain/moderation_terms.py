"""Words refused in custom text: English profanity and slurs, and common transliterated Hindi
abuse. Lower case, letters only; matched as whole words after normalisation (moderation.py).
Extend through review; an admin-editable list arrives with the content settings (CP-9)."""

from typing import Final

BLOCKED_TERMS: Final = frozenset(
    {
        # English profanity
        "fuck",
        "fucker",
        "fucking",
        "fuk",
        "fck",
        "motherfucker",
        "shit",
        "bullshit",
        "cunt",
        "cock",
        "dick",
        "dickhead",
        "prick",
        "pussy",
        "twat",
        "wanker",
        "bastard",
        "bitch",
        "slut",
        "whore",
        "asshole",
        "arsehole",
        "bollocks",
        "porn",
        "rape",
        "rapist",
        # Slurs
        "nigger",
        "nigga",
        "faggot",
        "fag",
        "retard",
        "spastic",
        "chink",
        "paki",
        "kike",
        "spic",
        "tranny",
        "dyke",
        # Hindi / Hinglish abuse (transliterated)
        "madarchod",
        "behenchod",
        "bhenchod",
        "chutiya",
        "chutiye",
        "bhosdike",
        "bhosdi",
        "gaand",
        "gandu",
        "lund",
        "lauda",
        "randi",
        "harami",
        "kamina",
        "chod",
    }
)
