"""Every ready-made Cypher example in scripts/cypher.py (and so in docs/using-relate.md) must run and return rows."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("fg_cypher", ROOT / "scripts" / "cypher.py")
cy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cy)


@pytest.mark.parametrize("i", range(len(cy.EXAMPLES)))
def test_example_runs(i, seed_file):
    title, params, query = cy.EXAMPLES[i]
    rows = cy.run(query, params, str(seed_file))
    assert rows, f"no rows for: {title}"


def test_known_answers(seed_file):
    q = lambda n: cy.run(cy.EXAMPLES[n][2], cy.EXAMPLES[n][1], str(seed_file))
    pantry = q(2)
    assert pantry[0]["recipe"] == "Banana oat porridge" and pantry[0]["missing"] == ["ing_oats"]
    swaps = {r["swap"] for r in q(3)}
    assert "sub_egg_flax" in swaps and "sub_egg_banana" not in swaps                 # context rule, straight from the graph
    assert q(4)[0]["only_valid_for"] == ["Cakes, muffins and quick breads"]
    assert len(q(5)) == 3                                                          # three sources behind the flax swap
    assert len(q(6)) >= 3 and all(r["prices"] >= 0 for r in q(6))


def test_graph_questions_beyond_two_hops(seed_file):
    q = lambda n: cy.run(cy.EXAMPLES[n][2], cy.EXAMPLES[n][1], str(seed_file))
    unlock = q(12)                                                   # pantry-gap query: recipes missing exactly one ingredient
    assert unlock[0]["buy_this"] == "Egg" and unlock[0]["recipes_it_unlocks"] == 2 and set(unlock[0]["which"]) == {"Fluffy pancakes", "Simple crêpes"}
    net = q(13)                                                      # ingredient network through shared recipes
    assert net[0]["recipes"] >= net[-1]["recipes"] and {net[0]["ingredient"], net[0]["used_together_with"]} <= {"Baking powder", "Butter (80% fat, unsalted)", "Egg", "Semi-skimmed milk", "Wheat flour (T55)"}
    journey = q(14)                                                  # product -> ingredient -> recipe -> dish kind -> swap -> source
    assert {"Banana bread", "Fluffy pancakes"} <= {r["recipe"] for r in journey} and any(r["swap"] == "sub_egg_flax" and r["recipe"] == "Fluffy pancakes" for r in journey)
    assert not any(r["swap"] == "sub_egg_banana" and r["recipe"] == "Fluffy pancakes" for r in journey)    # the context rule, seven hops from a barcode


def test_store_is_never_modified(seed_file):
    import hashlib
    h = lambda: hashlib.sha256(seed_file.read_bytes()).hexdigest()
    before = h()
    cy.run(cy.EXAMPLES[0][2], {}, str(seed_file))
    assert h() == before
    with pytest.raises(Exception):
        cy.run("CREATE (:Ingredient {id: 'x'})", {}, str(seed_file))              # read-only copy: writes are refused
