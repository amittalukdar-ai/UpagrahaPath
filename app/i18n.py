"""Simple translation system.

Every on-screen text lives in translations/<lang>.json. To add a language,
copy en.json, translate the values (keep the keys and the {placeholders}),
and add it to LANGUAGES below.
"""

import json

from .resources import resource

# (code, name shown in the language menu - always in its own script)
LANGUAGES = [
    ("as", "অসমীয়া"),
    ("en", "English"),
    ("hi", "हिन्दी"),
]


class Translator:
    def __init__(self) -> None:
        self.lang = "en"
        self.tables: dict[str, dict[str, str]] = {}
        for code, _ in LANGUAGES:
            try:
                with open(resource("translations", f"{code}.json"), "r", encoding="utf-8") as f:
                    self.tables[code] = json.load(f)
            except (OSError, ValueError):
                self.tables[code] = {}

    def set_language(self, lang: str) -> None:
        self.lang = lang if lang in self.tables else "en"

    def tr(self, key: str, **kwargs) -> str:
        text = self.tables.get(self.lang, {}).get(key) or self.tables.get("en", {}).get(key) or key
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return text
        return text


T = Translator()


def tr(key: str, **kwargs) -> str:
    return T.tr(key, **kwargs)
