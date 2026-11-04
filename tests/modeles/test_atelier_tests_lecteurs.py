"""Caracterisation de modeles/atelier-tests.py : lecture des sorties de suite.

Chaque lecteur rend (total | None, [(nom, binaire, details)], [(erreur, lieu)]).
"""

import pytest


@pytest.fixture
def at(charger):
    return charger("modeles/atelier-tests.py", "atelier_tests_lect")


# ---------------------------------------------------------------- pytest


def test_pytest_bilan_q(at):
    total, echecs, comp = at.lire_pytest(["..F", "1 failed, 3 passed, 1 skipped in 0.12s"])
    assert total == {"reussis": 3, "echecs": 1, "ignores": 1}
    assert echecs == [] and comp == []


def test_pytest_bilan_encadre_et_categories(at):
    lignes = [
        "==== 2 passed, 1 error, 2 errors, 1 xfailed, 1 deselected, 3 warnings in 1.50s ====",
    ]
    total = at.lire_pytest(lignes)[0]
    assert total == {"reussis": 2, "echecs": 3, "ignores": 2}


def test_pytest_dernier_bilan_gagne(at):
    lignes = ["9 passed in 0.1s", "texte", "1 passed in 0.2s"]
    assert at.lire_pytest(lignes)[0]["reussis"] == 1


def test_pytest_sans_bilan(at):
    assert at.lire_pytest(["rien de reconnaissable"]) == (None, [], [])


def test_pytest_echecs_et_lieux_apparies(at):
    lignes = [
        "tests/test_a.py:12: AssertionError",
        "tests/test_b.py:7: ValueError",
        "FAILED tests/test_a.py::test_un - assert 1 == 2",
        "ERROR tests/test_b.py::test_deux",
        "FAILED tests/test_c.py::test_trois - boom",
        "1 failed in 0.1s",
    ]
    _, echecs, _ = at.lire_pytest(lignes)
    assert echecs == [
        ("tests/test_a.py::test_un", "", ["tests/test_a.py:12: AssertionError", "assert 1 == 2"]),
        ("tests/test_b.py::test_deux", "", ["tests/test_b.py:7: ValueError"]),
        ("tests/test_c.py::test_trois", "", ["boom"]),
    ]


# ---------------------------------------------------------------- cargo

CARGO = [
    "     Running unittests src/lib.rs (target/debug/deps/ma_caisse-0123abcd)",
    "test a::ok ... ok",
    "test a::rouge ... FAILED",
    "",
    "failures:",
    "",
    "---- a::rouge stdout ----",
    "thread 'a::rouge' (4242) panicked at src/a.rs:10:5:",
    "assertion `left == right` failed",
    "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace",
    "",
    "failures:",
    "    a::rouge",
    "",
    "test result: FAILED. 1 passed; 1 failed; 2 ignored; 0 measured; 0 filtered out",
    "     Running tests/it.rs (target/debug/deps/it-89abcdef)",
    "test vieux ... FAILED",
    "---- vieux stdout ----",
    "thread 'vieux' panicked at tests/it.rs:3:1:",
    "test result: FAILED. 4 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out",
    "   Doc-tests ma_caisse",
    "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out",
    "error: test failed, to rerun pass `--lib`",
]


def test_cargo_totaux_sommes(at):
    total = at.lire_cargo(CARGO)[0]
    assert total == {"reussis": 7, "echecs": 2, "ignores": 2}


def test_cargo_echecs_binaire_et_details(at):
    _, echecs, comp = at.lire_cargo(CARGO)
    assert echecs == [
        (
            "a::rouge",
            "ma_caisse, unittests src/lib.rs",
            ["src/a.rs:10:5", "assertion `left == right` failed"],
        ),
        ("vieux", "it, tests/it.rs", ["tests/it.rs:3:1"]),
    ]
    # « error: test failed » est le bilan de cargo, pas une erreur de code.
    assert comp == []


def test_cargo_erreur_de_compilation_avec_lieu(at):
    lignes = [
        "error[E0425]: cannot find value `x` in this scope",
        "  |",
        " --> src/lib.rs:3:5",
        "error: could not compile `ma_caisse`",
        "error: 2 targets failed",
        "error: sans lieu",
    ]
    total, echecs, comp = at.lire_cargo(lignes)
    assert total is None and echecs == []
    assert comp == [
        ("error[E0425]: cannot find value `x` in this scope", "src/lib.rs:3:5"),
        ("error: sans lieu", ""),
    ]


# ---------------------------------------------------------------- go


def test_go(at):
    lignes = [
        "--- FAIL: TestUn (0.00s)",
        "    un_test.go:12: attendu 1, obtenu 2",
        "    autre ligne ignoree",
        "FAIL\texemple.com/a\t0.01s",
        "ok  \texemple.com/b\t0.02s",
        "ok  \texemple.com/c\t0.02s",
        "a/x.go:3:4: undefined: y",
    ]
    total, echecs, comp = at.lire_go(lignes)
    assert total == {"reussis": 2, "echecs": 1, "ignores": 0, "unite": "paquet(s)"}
    assert echecs == [("TestUn", "", ["un_test.go:12: attendu 1, obtenu 2"])]
    assert comp == [("a/x.go:3:4: undefined: y", "")]


def test_go_sans_paquet(at):
    assert at.lire_go(["rien"]) == (None, [], [])


# ---------------------------------------------------------------- generique


def test_generique_dedoublonne_et_plafonne(at):
    lignes = ["ok", "  FAIL un", "FAIL un", "Error deux", "✗ trois"] + [
        f"panic {i}" for i in range(30)
    ]
    total, echecs, comp = at.lire_generique(lignes)
    assert total is None and comp == []
    assert len(echecs) == 1
    nom, binaire, vues = echecs[0]
    assert (nom, binaire) == ("", "")
    assert vues[:3] == ["FAIL un", "Error deux", "✗ trois"]
    assert len(vues) == 20


def test_generique_rien(at):
    assert at.lire_generique(["tout va bien"]) == (None, [], [])


def test_table_des_lecteurs(at):
    assert set(at.LECTEURS) == {"cargo", "pytest", "go", "generique", "unittest"}
