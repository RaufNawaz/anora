from pk import pk_context


def test_pakistan_context():
    c = pk_context()
    assert [len(c.tables[u]) for u in c.units] == [19197, 577, 160, 7]
    assert c.has("literacy", "district") and not c.has("literacy", "hex")
    assert c.cuts_for("hex") == [50, 100, 200] and c.cuts_for("district") == [50, 100, 200, 500]
    assert c.lahore == "PK617"
    i = c.tables["district"].ids.index("PK617")
    assert c.tables["district"].names[i] == "Lahore"
    assert c.group_of("province", "district")[i] == "PK6"
    assert len(c.geometry["tehsil"].polygons) == 577
