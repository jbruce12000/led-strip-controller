"""Utility helpers for pixelfx."""

from __future__ import annotations

from .colors import BLACK, normalize_color


class MockStrip:
    """
    A simple in-memory fake NeoPixel strip for testing without hardware.

    It mimics the minimal API used by pixelfx: len(), indexing, fill(), show(),
    brightness.
    """

    def __init__(self, n: int, brightness: float = 1.0, auto_write: bool = True):
        self._n = int(n)
        self.brightness = brightness
        self.auto_write = auto_write
        self._pixels = [BLACK] * self._n
        self.show_calls = 0

    def __len__(self):
        return self._n

    def __getitem__(self, index):
        return self._pixels[index]

    def __setitem__(self, index, value):
        self._pixels[index] = normalize_color(value)
        if self.auto_write:
            self.show()

    def fill(self, color):
        c = normalize_color(color)
        for i in range(self._n):
            self._pixels[i] = c
        if self.auto_write:
            self.show()

    def show(self):
        self.show_calls += 1

    def __repr__(self):
        return f"MockStrip({self._pixels!r})"

    def as_list(self):
        return list(self._pixels)
