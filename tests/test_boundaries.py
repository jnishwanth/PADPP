"""Which parts of the service may use which (DECISIONS.md, "Rules the code enforces", 3 and 5).

"Only the gateway may reach the network" is checked for all of src/padpp by
tests/test_no_hidden_imports.py and by GW-1 in tests/acceptance/test_gateway.py, with the same
helpers used here, so it is not written a third time. This file adds what they do not check.
"""

import ast

from tests.acceptance.test_gateway import imports_in, network, sneaky_calls
from tests.plugin import REPO

SRC = REPO / "src/padpp"
NOT_FOR_DOCTYPES = ("padpp.privacy", "padpp.gateway", "padpp.storage", "padpp.api")


def imports_of(folder: str) -> set[str]:
    """Every module the files of a folder import, with a relative import made absolute."""
    found = set()
    for path in sorted((SRC / folder).rglob("*.py")):
        package = ".".join(("padpp", *path.relative_to(SRC).parent.parts))
        source = path.read_text("utf-8")
        found |= imports_in(source)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom) and node.level:
                base = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                found.add(f"{base}.{node.module}" if node.module else base)
    return found


def test_document_types_know_nothing_about_privacy_or_the_gateway():
    """A document type reads fields. If it could reach the vault or the gateway, a new type
    added later could send text out without the checks."""
    reached = {
        module
        for module in imports_of("doctypes")
        if any(module == banned or module.startswith(banned + ".") for banned in NOT_FOR_DOCTYPES)
    }
    assert reached == set()


def test_the_check_on_document_types_can_fail():
    source = "from padpp.privacy.vault import Vault\nimport padpp.gateway\n"
    assert {"padpp.privacy.vault", "padpp.gateway"} <= imports_in(source)


def test_inside_the_gateway_only_a_provider_may_reach_the_network():
    """The checks, the policy and the mock never need the network. A connector to a real model
    lives in gateway/providers/ and is the only file there that may."""
    found = {}
    for path in sorted((SRC / "gateway").rglob("*.py")):
        name = path.relative_to(SRC / "gateway").as_posix()
        source = path.read_text("utf-8")
        hits = network(imports_in(source)) | sneaky_calls(source)
        if hits and (not name.startswith("providers/") or name.endswith(("base.py", "mock.py"))):
            found[name] = hits
    assert found == {}
    assert (SRC / "gateway/providers/mock.py").is_file()
