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

    def test_the_address_is_the_notebook_s_page_key(self):
        """build9: the first import reads the page's address only there (PAGE-DELTA §4, P7)."""
        self.assertIn("Its address is the `page` key of `.principal/notebook.json`.", self.text)


if __name__ == "__main__":
    unittest.main()
