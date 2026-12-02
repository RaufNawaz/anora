"""Level keys: the identifiers generated Stata, R and Python code use for a project's levels."""
import re

import pytest

from anora.analysis.context import MAX_KEY, resolve_level_keys, slug

STATA_R_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


@pytest.mark.parametrize("name, want", [
    ("province", "province"),
    ("province or territory", "province_or_territory"),
    ("Union Council", "union_council"),
    ("département", "departement"),
    ("2nd-order division", "l_2nd_order_division"),
    ("first-level administrative subdivision of the country", "first_level_administrative_sub"),
    ("محافظة", ""),
])
def test_slug(name, want):
    assert slug(name) == want
    assert len(slug(name)) <= MAX_KEY


def test_keys_are_identifiers_of_at_most_32_characters():
    names = {0: "country", 1: "province or territory", 2: "first-level administrative subdivision of the country",
             3: "محافظة", 4: "hex", 5: "Province or Territory", 6: "if"}
    keys = resolve_level_keys(names)
    assert 0 not in keys
    assert keys[1] == "province_or_territory"
    assert keys[3] == "level3"
    assert keys[4] == "hex_l4"                       # "hex" is the grid's unit
    assert keys[5] == "province_or_territory_l5"     # unique
    assert keys[6] == "if_l6"                        # a reserved word in Stata and R
    assert len(set(keys.values())) == len(keys)
    for k in keys.values():
        assert STATA_R_NAME.match(k) and len(k) <= MAX_KEY and len("g_" + k) <= 32, k


def test_given_keys_from_anora_toml():
    names = {1: "province or territory", 2: "district"}
    assert resolve_level_keys(names, {"1": "prov"}) == {1: "prov", 2: "district"}
    # A default that collides with a given key is renamed; two given keys alike are refused.
    assert resolve_level_keys(names, {1: "district"}) == {1: "district", 2: "district_l2"}
    with pytest.raises(ValueError, match="two levels"):
        resolve_level_keys(names, {1: "a", 2: "a"})
    for bad in ("1st", "has space", "x" * 31, "y", "x1", "hex", 7):
        with pytest.raises(ValueError, match="cannot be used"):
            resolve_level_keys(names, {1: bad})
