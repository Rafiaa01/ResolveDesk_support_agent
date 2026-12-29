# English and Roman Urdu danger phrases
DANGER_PATTERNS = {
    "fire": [
        r"\bfire\b",
        r"\baag\b",
        r"\bon fire\b",
    ],
    "smoke": [
        r"\bsmoke\b",
        r"\bdhuan\b",
        r"\bdhuwaan\b",
    ],
    "sparks": [
        r"\bsparks?\b",
        r"\bchingari\b",
        r"\bchingariyan\b",
    ],
    "electric_shock": [
        r"\belectric shock\b",
        r"\bcurrent\s+lag\s+gaya\b",
        r"\bcurrent\s+lag\s+gayi\b",
        r"\bcurrent\s+lagta\b",
        r"\bcurrent\s+lagti\b",
        r"\bkarant\s+lag\s+gaya\b",
        r"\bkarant\s+lag\s+gayi\b",
        r"\bshock\s+lag\s+gaya\b",
        r"\bshock\s+lag\s+gayi\b",
    ],
    "burning_smell": [
        r"\bburning smell\b",
        r"\bjalne ki smell\b",
        r"\bjalne ki boo\b",
        r"\bjala hua smell\b",
    ],
    "overheating": [
        r"\boverheating\b",
        r"\btoo hot\b",
        r"\bbohat garam\b",
        r"\bbuhat garam\b",
        r"\bhad se zyada garam\b",
    ],
    "electrical_wiring": [
        r"\belectric wire\b",
        r"\bexposed wire\b",
        r"\bbijli ki taar\b",
        r"\bwire se current\b",
    ],
}
