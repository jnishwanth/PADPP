import json

import pytest

from padpp.models import Sensitivity


@pytest.mark.parametrize("level", list(Sensitivity))
def test_a_level_is_written_to_json_by_name(level):
    # The reply says "RESTRICTED", never 3. str() is what the result writer calls.
    body = json.dumps({"sensitivity_level": str(level)})
    assert json.loads(body) == {"sensitivity_level": level.name}
    assert f"{level}" == level.name


def test_the_name_reads_back_as_the_same_level():
    for level in Sensitivity:
        assert Sensitivity.from_name(str(level)) is level
    with pytest.raises(ValueError):
        Sensitivity.from_name("SECRET")


def test_levels_stay_ordered_so_the_stricter_one_is_the_larger():
    assert Sensitivity.PUBLIC < Sensitivity.INTERNAL < Sensitivity.CONFIDENTIAL
    assert max(Sensitivity.INTERNAL, Sensitivity.RESTRICTED) is Sensitivity.RESTRICTED
