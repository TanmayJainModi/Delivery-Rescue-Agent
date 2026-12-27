import pytest

from app.cities import city_named, take_out_city


@pytest.mark.parametrize("text,city", [
    ("banglore", "Bengaluru"), ("Banglaore", "Bengaluru"), ("BLR", "Bengaluru"), ("बेंगलुरु", "Bengaluru"),
    ("பெங்களூரு", "Bengaluru"), ("new delhi", "Delhi"), ("hydrabad", "Hyderabad"), ("nagpur", None), ("patan", None)])
def test_city_names_and_small_typos(text, city):
    assert city_named(text) == city


@pytest.mark.parametrize("line,left,city", [
    ("84 street, banglore, shima mall", "84 street, shima mall", "Bengaluru"),
    ("12 mg road bangalore", "12 mg road", "Bengaluru"), ("7, Delhi Road", "7, Delhi Road", None),
    ("Flat 302, Shanti Apartments", "Flat 302, Shanti Apartments", None), ("Mumbai", "Mumbai", "Mumbai")])
def test_city_is_taken_out_of_the_address(line, left, city):
    assert take_out_city(line) == (left, city)
