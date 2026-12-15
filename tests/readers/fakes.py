"""Readers that misbehave. They are here, not in a test, because the sandbox starts a new
process and sends the reader to it by name, so a class must be importable."""

import os
import time

from padpp.readers.base import PageWords, RawWord, ReadError

ONE_PAGE = [PageWords(600, 800, [RawWord("hello", (10, 10, 40, 20), 1.0)])]


class Fine:
    name = "fine"

    def read_words(self, data):
        return ONE_PAGE


class Sleeper:
    name = "sleeper"

    def read_words(self, data):
        time.sleep(60)


class Hog:
    """Takes memory a megabyte at a time, quickly, and keeps it."""

    name = "hog"

    def read_words(self, data):
        held = []
        for _ in range(4000):
            held.append(bytearray(b"x" * 2**20))
            time.sleep(0.002)


class Crasher:
    name = "crasher"

    def read_words(self, data):
        os._exit(1)


class Raiser:
    name = "raiser"

    def read_words(self, data):
        raise ValueError("Murugan Selvaraj, 3841 2753 5946")


class Refuser:
    name = "refuser"

    def read_words(self, data):
        raise ReadError("password_protected")


class ThirtyOnePages:
    name = "careless"

    def read_words(self, data):
        return [PageWords(600, 800, [])] * 31


class Spinner:
    """Busy, not asleep, so that it uses the processor until something stops it."""

    name = "spinner"

    def read_words(self, data):
        while True:
            pass


class Garbage:
    name = "garbage"

    def read_words(self, data):
        return ["not", "pages"]


class Chatty:
    """Prints, as a library may, about what it reads."""

    name = "chatty"

    def read_words(self, data):
        import sys

        print("Murugan Selvaraj")
        print("Murugan Selvaraj", file=sys.stderr)
        return ONE_PAGE


class Slow:
    """Takes about a second, so that the parent looks at its memory a few times."""

    name = "slow"

    def read_words(self, data):
        time.sleep(1)
        return ONE_PAGE
