# English and Roman Urdu danger phrases
DANGER_PATTERNS = {
    "fire": [
        r"\bfire\b",
        r"\bon fire\b",
        r"\baag\b",
        r"\bflames?\b",
        r"\bcatching fire\b",
        r"\baag lag(?:i| gayi| gaya)\b",
    ],
    "smoke": [
        r"\bsmoke\b",
        r"\bsmoking\b",
        r"\bdhuan\b",
        r"\bdhuwaan\b",
        r"\bdhuaan\b",
        r"\bdhuwan\b",
        r"\bdhuwaan?\s+nikal\s+raha\b",
        r"\bdhuwaan?\s+nikal\s+rahi\b",
        r"\bdhuwan\s+nikal\s+raha\b",
        r"\bdhuwan\s+nikal\s+rahi\b",
    ],
    "sparks": [
        r"\bsparks?\b",
        r"\bsparking\b",
        r"\bchingari\b",
        r"\bchingariyan\b",
    ],
    "electric_shock": [
        r"\belectric shock\b",
        r"\belectrical shock\b",
        r"\bgot shocked\b",
        r"\bgave me a shock\b",
        r"\b(?:got|getting|received) an? electric shock\b",
        r"\bshock(?:ed)?\s+(?:me|him|her)\b",
        r"\bcurrent\s+lag\s+(?:gaya|gayi|raha|rahi)\b",
        r"\bkarant\s+lag\s+(?:gaya|gayi|raha|rahi)\b",
        r"\bshock\s+lag\s+(?:gaya|gayi|raha|rahi)\b",
        r"\bbijli\s+ka\s+current\b",
        r"\bcurrent\s+mara\b",
        r"\bcurrent\s+maar(?:a|i)\b",
        r"\bne\s+current\s+mara\b",
        r"\bcurrent\s+lagta\s+hai\b",
        r"\bcurrent\s+lagti\s+hai\b",
        r"\bkarant\s+mara\b",
        r"\bne\s+karant\s+mara\b",
        r"\bbijli\s+ka\s+jhatka\b",
    ],
    "burning_smell": [
        r"\bburning smell\b",
        r"\bburnt smell\b",
        r"\bburned smell\b",
        r"\bsmell of burning\b",
        r"\bsmell of something burning\b",
        r"\bburnt smell from\b",
        r"\bburning odor\b",
        r"\bburnt odor\b",
        r"\bburning cable\b",
        r"\bjalne ki smell\b",
        r"\bjalne ki boo\b",
        r"\bjala hua smell\b",
        r"\bjalne ki badboo\b",
        r"\bjalne ki boo aa rahi\b",
    ],
    "overheating": [
        r"\boverheating\b",
        r"\boverheated\b",
        (
            r"\b(?:my|the)\s+(?:blender|kettle|toaster|appliance|motor)"
            r".{0,40}\b(?:getting|becoming|became|is|feels)\b"
            r".{0,30}\b(?:too hot|very hot|overheated)\b"
        ),
        (
            r"\b(?:mera|meri)\s+\w+"
            r".{0,40}\b(?:bohat garam|buhat garam|zyada garam|had se zyada garam)"
            r".{0,20}\b(?:ho raha|ho rahi|hogaya|hogayi)\b"
        ),
    ],
    "electrical_wiring": [
        r"\belectric wire\b",
        r"\bexposed wires?\b",
        r"\bdamaged wires?\b",
        r"\bburnt cable\b",
        r"\bburning cable\b",
        r"\bbijli ki taar\b",
        r"\bwire se current\b",
        r"\btar jal rahi\b",
        r"\btar jal gaya\b",
        r"\bcable\s+is\s+burning\b",
        r"\bcable\s+burning\b",
        r"\bwire\s+is\s+burning\b",
    ],
}
