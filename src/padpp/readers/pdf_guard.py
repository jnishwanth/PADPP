"""A cheap look at a PDF before the full reader parses it.

A PDF a few kilobytes long can hold a page with hundreds of thousands of characters, because
its text is compressed. Reading that page word by word took gigabytes of memory and minutes.
pdfium counts the characters of a page without building each word, so a page that is too
crowded is refused before the reader starts.

This is also what refuses a file with too many pages before any page is read.
"""

import pypdfium2

from padpp.readers.base import ReadError


def check_pdf(data: bytes, max_pages: int, max_page_chars: int) -> None:
    """Raise ReadError if the PDF has too many pages or a page with too many characters."""
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        # The library's message is dropped: it may quote the file.
        locked = error.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD
        raise ReadError("password_protected" if locked else "damaged_file") from None
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None
    try:
        if len(pdf) > max_pages:
            raise ReadError("too_many_pages")
        for page in pdf:
            if page.get_textpage().count_chars() > max_page_chars:
                raise ReadError("too_large")
    except ReadError:
        raise
    except Exception:  # noqa: BLE001
        raise ReadError("damaged_file") from None
    finally:
        pdf.close()
