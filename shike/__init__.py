"""Shike: a teaching implementation of the Lab 2 food-delivery design."""

from .app import App
from .seed import DEMO_PASSWORD, seed_demo

__all__ = ["App", "seed_demo", "DEMO_PASSWORD"]
__version__ = "1.0.0"
