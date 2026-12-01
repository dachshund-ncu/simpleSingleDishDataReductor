import pytest

from simpleSingleDishDataReductor.UI.preferences import BbcPreferences


def test_defaults_and_independent_persistence(tmp_path):
    path = tmp_path / "nested" / "preferences.ini"
    first = BbcPreferences(path)
    assert first.load() == (3, 2)
    assert not path.exists()
    assert first.save("RHC", 4)
    second = BbcPreferences(path)
    assert second.load() == (3, 4)
    assert second.save("LHC", 1)
    assert BbcPreferences(path).load() == (1, 4)


@pytest.mark.parametrize("value", ["5", "0", "true", "1.5", "invalid"])
def test_invalid_preference_falls_back_independently(tmp_path, value):
    path = tmp_path / "preferences.ini"
    path.write_text(f"[BBC]\nLHC={value}\nRHC=1\n")
    preferences = BbcPreferences(path)
    assert preferences.load() == (3, 1)
    with pytest.raises(ValueError):
        preferences.save("LHC", 0)


def test_corrupt_preferences_use_defaults(tmp_path):
    path = tmp_path / "preferences.ini"
    path.write_text("[BBC\nLHC=1\nRHC=1\n")
    preferences = BbcPreferences(path)
    assert preferences.load() == (3, 2)
    assert preferences.save("LHC", 4)
    assert BbcPreferences(path).load() == (4, 2)


def test_theme_defaults_and_bbc_preferences_share_one_file(tmp_path):
    path = tmp_path / "preferences.ini"
    path.write_text("[Appearance]\ntheme=invalid\n[BBC]\nLHC=1\nRHC=4\n")
    preferences = BbcPreferences(path)
    assert preferences.load_theme() == "dark"
    assert preferences.save_theme("light")
    preferences = BbcPreferences(path)
    assert preferences.load_theme() == "light"
    assert preferences.load() == (1, 4)
    assert preferences.save("LHC", 2)
    assert preferences.save_theme("dark")
    assert BbcPreferences(path).load_theme() == "dark"
    assert BbcPreferences(path).load() == (2, 4)
    with pytest.raises(ValueError):
        preferences.save_theme("invalid")
