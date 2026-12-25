"""Property-based fuzz test for the customer search use case."""

from __future__ import annotations

import unittest
from hypothesis import given, settings, strategies as st

from shike import App, seed_demo
from shike.models import DomainError


class FuzzSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = App(":memory:")
        cls.ids = seed_demo(cls.app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.app.close()

    @settings(max_examples=150, deadline=None)
    @given(st.text(alphabet="0123456789.eE+-abcx._", max_size=10))
    def test_max_price_never_raises_unexpected_error(self, raw: str) -> None:
        try:
            self.app.catalog.search_for_customer(
                self.ids["customer"], self.ids["address"], max_price=raw
            )
        except DomainError:
            pass
        # Any other exception is an unhandled crash and fails the test.
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
