import string
import unittest

import i18n
from i18n import GERMAN, T, set_language


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class TranslationTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_language("en")

    def test_same_placeholders_in_both_languages(self) -> None:
        for english, german in GERMAN.items():
            self.assertEqual(placeholders(english), placeholders(german), english)

    def test_switch_and_fallback(self) -> None:
        set_language("en")
        self.assertEqual(T("CLEAR ROUTE"), "CLEAR ROUTE")
        self.assertEqual(T("ROUTE NOT SAVED  —  {error}", error="x"), "ROUTE NOT SAVED  —  x")
        set_language("de")
        self.assertEqual(i18n.language(), "de")
        self.assertEqual(T("CLEAR ROUTE"), "ROUTE LÖSCHEN")
        self.assertEqual(T("ROUTE NOT SAVED  —  {error}", error="x"), "ROUTE NICHT GESPEICHERT  —  x")
        self.assertEqual(T("Earth-like world"), "Earth-like world")  # planet types stay as they are
        set_language("fr")  # unknown: English
        self.assertEqual(T("CLEAR ROUTE"), "CLEAR ROUTE")


if __name__ == "__main__":
    unittest.main()
