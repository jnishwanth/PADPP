"""The limits on what is read, in one place. Settings may replace them by building their own."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 20 * 1024 * 1024
    max_pages: int = 30
    # What one PDF page may hold. Real pages are far below: the samples have at most 143
    # objects and 10 KB of content, and a full page of small print about 6,000 characters.
    max_page_objects: int = 5_000
    max_page_bytes: int = 2 * 1024 * 1024  # of content, once decompressed, forms included
    max_page_chars: int = 20_000
    # Dots in one picture or drawn page. A4 at 300 dots per inch is 8.7 million and A3 is 17, so
    # this leaves room for a big scan but not for a crafted 100,000 by 100,000.
    max_page_pixels: int = 40_000_000
    # The packed pages of one document that the worker holds at once, while it waits to read them.
    # Thirty ordinary scanned pages take about 130 MB, and thirty A4 pages of pure noise about
    # 260 MB. Past this a document is refused: a crafted file can otherwise make thirty large
    # pages out of one picture.
    max_drawn_bytes: int = 320 * 1024 * 1024
    # The process that reads a PDF: how long it may run, and how much memory it may hold.
    max_seconds: float = 30.0
    max_memory_bytes: int = 1024 * 1024 * 1024
    # What a Word file may unpack to. Far above any real one.
    max_unpacked_bytes: int = 100 * 1024 * 1024
