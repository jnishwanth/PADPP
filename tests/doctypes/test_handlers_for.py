"""The document types are made from a config folder by one function, `handlers_for`, and
importing `padpp.doctypes` reads no file."""

import subprocess
import sys
from pathlib import Path

import pytest

from padpp.doctypes import HANDLERS
from padpp.doctypes.base import Handler
from padpp.doctypes.eb_bill import EbBill
from padpp.models import DocType
from tests.conftest import CONFIG

# Prints every yaml file opened while the package is imported, then the files a stray folder
# in the working directory could have changed.
IMPORT_AND_LIST = """
import sys
opened = []
sys.addaudithook(lambda event, args: event == "open" and opened.append(str(args[0])))
import padpp.doctypes
print([p for p in opened if p.endswith((".yaml", ".yml"))])
"""


def test_importing_the_package_reads_no_config_file(tmp_path):
    """Not the packaged config, and not a ./config that happens to be in the working folder."""
    stray = tmp_path / "config" / "boards"
    stray.mkdir(parents=True)
    (stray / "broken.yaml").write_text("board_name: [unclosed\n")
    done = subprocess.run(
        [sys.executable, "-c", IMPORT_AND_LIST],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-1000:]
    assert done.stdout.strip() == "[]"


def test_handlers_for_reads_the_folder_it_is_given(tmp_path):
    import shutil

    from padpp.doctypes import handlers_for

    config = tmp_path / "config"
    shutil.copytree(CONFIG, config)
    (config / "boards" / "extra.yaml").write_text(
        "board_name: EXTRA\nstate: Goa\nrecognise: [Extra Board Limited]\nlabels: {}\n"
    )
    handlers = handlers_for(config)
    bill = handlers[DocType.EB_BILL]
    assert "EXTRA" in {board.board_name for board in bill.boards}
    own = handlers_for(CONFIG)[DocType.EB_BILL]
    assert "EXTRA" not in {board.board_name for board in own.boards}


def test_handlers_for_never_looks_in_the_working_folder(tmp_path, monkeypatch):
    from padpp.doctypes import handlers_for

    (tmp_path / "config" / "boards").mkdir(parents=True)
    (tmp_path / "config" / "boards" / "broken.yaml").write_text("board_name: [unclosed\n")
    monkeypatch.chdir(tmp_path)
    assert DocType.EB_BILL in handlers_for(CONFIG)


def test_a_type_registered_without_config_is_passed_through_as_it_is(monkeypatch):
    from padpp.doctypes import handlers_for

    class Pretend(Handler):
        doc_type = DocType.PUBLIC_NOTICE

    pretend = Pretend()
    monkeypatch.setitem(HANDLERS, DocType.PUBLIC_NOTICE, pretend)
    assert handlers_for(CONFIG)[DocType.PUBLIC_NOTICE] is pretend


def test_handlers_for_does_not_change_the_registry():
    from padpp.doctypes import handlers_for

    before = dict(HANDLERS)
    handlers_for(CONFIG)
    assert dict(HANDLERS) == before


def test_a_handler_that_has_not_been_loaded_reads_the_packaged_config_when_first_used():
    handler = EbBill.unloaded()
    assert "_board_labels" not in vars(handler)
    assert handler.keywords and "_board_labels" in vars(handler)
    assert handler.doc_type == DocType.EB_BILL  # what the class says needs no file at all


def test_an_unknown_attribute_is_still_an_error():
    with pytest.raises(AttributeError):
        EbBill.unloaded().no_such_thing  # noqa: B018
    assert Path(CONFIG).is_dir()
