from smoothstone import match, recipes


def test_clearance_must_fit_the_slot_range(tmp_path):
    slot = recipes.Param("slot", "number", 5, min=1, max=10, unit="mm", fit_add=.5)
    recipe = recipes.Recipe("clip", "Clip", "", [], "basic", [slot], {}, 0, 1, 1, 1, {}, [], tmp_path,
                            aliases={"slot": ["cable"]})
    assert match.suggest_full(recipe, "9.5 mm cables") == ({"slot": 10}, [])
    assert match.suggest_full(recipe, "10 mm cables") == ({}, ["10 mm cables"])
    assert match.suggest_full(recipe, "10 mm slot") == ({"slot": 10}, [])
