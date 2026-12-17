from __PKG__.transformations.country import normalize_country


def test_variants_of_the_same_country():
    assert normalize_country("US") == "US"
    assert normalize_country("USA") == "US"
    assert normalize_country("United States") == "US"
    assert normalize_country("Germany") == "DE"


def test_empty_is_missing():
    assert normalize_country("") is None
