"""The sentences of the skill's part `page.md`, the contract for the page
and its documents, held word for word. The asserts on it from before this
file stay in `test_office_hours_skill.py`; new ones come here."""

import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PAGE_PART = os.path.join(ROOT, "skills", "office-hours", "parts", "page.md")


class PagePartTest(unittest.TestCase):
    """The part's sentences."""

    @classmethod
    def setUpClass(cls):
        with open(PAGE_PART, encoding="utf-8") as fh:
            cls.text = " ".join(fh.read().split())


if __name__ == "__main__":
    unittest.main()
