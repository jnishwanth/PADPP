"""GW-1's check, run now on the readers, so a hidden import cannot arrive before Task 12.

The check itself is the requirement test's: a network library, another program started, or a
module imported by a name worked out at run time. Only the gateway and setup_models.py may.
"""

from pathlib import Path

from tests.acceptance.test_gateway import ALLOWED, imports_in, network, sneaky_calls
from tests.plugin import REPO


def test_the_readers_import_nothing_by_a_computed_name_and_start_no_program():
    found = {}
    for path in sorted((REPO / "src/padpp/readers").rglob("*.py")):
        source = path.read_text("utf-8")
        hits = network(imports_in(source)) | sneaky_calls(source)
        if hits:
            found[path.name] = hits
    assert found == {}


def test_nothing_in_the_service_outside_the_gateway_imports_a_network_library():
    src = REPO / "src/padpp"
    outside = {}
    for path in sorted(src.rglob("*.py")):
        name = path.relative_to(src).as_posix()
        source = path.read_text("utf-8")
        found = network(imports_in(source)) | sneaky_calls(source)
        if found and not name.startswith(ALLOWED):
            outside[name] = found
    assert outside == {}
    assert Path(src).is_dir()
