"""Contrat du lecteur `unittest` et des durees (lot 1a, cas 25, 26, 28, 30).

Les sorties sont reelles (python3 -m unittest, 3.14), figees en donnees ; les
formats anciens (< 3.11) sont ecrits a la main.
"""

import pytest


@pytest.fixture
def at(charger):
    return charger("modeles/atelier-tests.py", "atelier_tests_unittest")


SEP_E = "=" * 70
SEP_T = "-" * 70

# Sortie reelle : 3 failures (dont 2 sous-tests), 1 error, 1 skipped, 1 xfail, 1 unexpected success.
MIXTE = f"""EF.sFFxu
{SEP_E}
ERROR: test_err (mod_ut.C.test_err)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 7, in test_err
    def test_err(self): f(1)
                        ~^^^
  File "/x/mod_ut.py", line 2, in f
    def f(x): return g(x)
                     ~^^^
  File "/x/mod_ut.py", line 3, in g
    def g(x): raise ValueError("boum")
              ^^^^^^^^^^^^^^^^^^^^^^^^
ValueError: boum

{SEP_E}
FAIL: test_fail (mod_ut.C.test_fail)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 6, in test_fail
    def test_fail(self): self.assertEqual(1, 2)
                         ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

{SEP_E}
FAIL: test_sub (mod_ut.C.test_sub) (i=0)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 16, in test_sub
    with self.subTest(i=i): self.assertEqual(i, 5)
                            ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 0 != 5

{SEP_E}
FAIL: test_sub (mod_ut.C.test_sub) (i=1)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_ut.py", line 16, in test_sub
    with self.subTest(i=i): self.assertEqual(i, 5)
                            ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 5

{SEP_E}
UNEXPECTED SUCCESS: test_xs (mod_ut.C.test_xs)
{SEP_T}
Ran 7 tests in 0.001s

FAILED (failures=3, errors=1, skipped=1, expected failures=1, unexpected successes=1)
""".splitlines()

DURATIONS = f"""..s
Slowest test durations
{SEP_T}
0.020s     test_a (mod_ok.C.test_a)

(durations < 0.001s were hidden; use -v to show these durations)
{SEP_T}
Ran 3 tests in 0.020s

OK (skipped=1)
""".splitlines()

NO_TESTS = f"""
{SEP_T}
Ran 0 tests in 0.000s

NO TESTS RAN
""".splitlines()

VERBOSE = f"""test_a (mod_ok.C.test_a) ... ok
test_b (mod_ok.C.test_b) ... ok
test_c (mod_ok.C.test_c) ... skipped 'x'

{SEP_T}
Ran 3 tests in 0.020s

OK (skipped=1)
""".splitlines()


def total(at, lignes):
    return at.lire_unittest(lignes)[0]


# ---------------------------------------------------------------- bilans (cas 25)


def test_ok_simple(at):
    assert total(at, ["..", SEP_T, "Ran 2 tests in 0.001s", "", "OK"]) == {
        "reussis": 2,
        "echecs": 0,
        "ignores": 0,
    }


def test_ok_avec_ignores(at):
    lignes = [SEP_T, "Ran 5 tests in 0.1s", "", "OK (skipped=2, expected failures=1)"]
    assert total(at, lignes) == {"reussis": 2, "echecs": 0, "ignores": 3}


def test_ran_un_seul_test_singulier(at):
    assert total(at, [SEP_T, "Ran 1 test in 0.000s", "", "OK"]) == {
        "reussis": 1,
        "echecs": 0,
        "ignores": 0,
    }


@pytest.mark.parametrize(
    "statut",
    [
        "FAILED (failures=1, errors=2, skipped=1)",
        "FAILED (skipped=1, errors=2, failures=1)",
        "FAILED (errors=2, skipped=1, failures=1)",
    ],
)
def test_failed_ordre_des_compteurs_indifferent(at, statut):
    t = total(at, [SEP_T, "Ran 10 tests in 0.1s", "", statut])
    assert t == {"reussis": 6, "echecs": 3, "ignores": 1}


def test_failed_compteur_optionnel_absent(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (errors=1)"])
    assert t == {"reussis": 3, "echecs": 1, "ignores": 0}


def test_unexpected_successes_comptent_comme_echecs(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (unexpected successes=2)"])
    assert t == {"reussis": 2, "echecs": 2, "ignores": 0}


def test_expected_failures_comptent_comme_ignores(at):
    t = total(at, [SEP_T, "Ran 4 tests in 0.1s", "", "FAILED (failures=1, expected failures=2)"])
    assert t == {"reussis": 1, "echecs": 1, "ignores": 2}


def test_sortie_reelle_mixte(at):
    # 7 Ran, echecs 3+1+1 = 5, ignores 1+1 = 2 -> plancher a 0
    assert total(at, MIXTE) == {"reussis": 0, "echecs": 5, "ignores": 2}


def test_errors_superieur_a_ran_plancher_zero(at):
    t = total(at, [SEP_T, "Ran 1 test in 0.0s", "", "FAILED (errors=3)"])
    assert t == {"reussis": 0, "echecs": 3, "ignores": 0}


def test_no_tests_ran(at):
    assert total(at, NO_TESTS) == {"reussis": 0, "echecs": 0, "ignores": 0}


def test_sans_ran_total_none(at):
    assert at.lire_unittest(["rien de reconnaissable", "OK"]) == (None, [], [])


def test_vide(at):
    assert at.lire_unittest([]) == (None, [], [])


def test_sortie_verbeuse_lignes_ok_ignorees(at):
    assert at.lire_unittest(VERBOSE) == ({"reussis": 2, "echecs": 0, "ignores": 1}, [], [])


def test_sortie_durees_ok(at):
    assert at.lire_unittest(DURATIONS) == ({"reussis": 2, "echecs": 0, "ignores": 1}, [], [])


def test_derniere_ligne_de_statut_gagne(at):
    lignes = [
        SEP_T,
        "Ran 3 tests in 0.1s",
        "",
        "FAILED (failures=1)",
        SEP_T,
        "Ran 3 tests in 0.1s",
        "",
        "OK",
    ]
    assert total(at, lignes) == {"reussis": 3, "echecs": 0, "ignores": 0}


def test_ran_sans_statut_tout_reussi(at):
    assert total(at, [SEP_T, "Ran 3 tests in 0.1s"]) == {"reussis": 3, "echecs": 0, "ignores": 0}


def test_cles_de_total_exactes(at):
    assert set(total(at, VERBOSE)) == {"reussis", "echecs", "ignores"}


# ---------------------------------------------------------------- echecs (cas 26)


def test_echecs_reels_noms_et_details(at):
    _, echecs, comp = at.lire_unittest(MIXTE)
    assert comp == []
    assert echecs == [
        ("mod_ut.C.test_err", "", ["/x/mod_ut.py:3", "ValueError: boum"]),
        ("mod_ut.C.test_fail", "", ["/x/mod_ut.py:6", "AssertionError: 1 != 2"]),
        ("mod_ut.C.test_sub (i=0)", "", ["/x/mod_ut.py:16", "AssertionError: 0 != 5"]),
        ("mod_ut.C.test_sub (i=1)", "", ["/x/mod_ut.py:16", "AssertionError: 1 != 5"]),
    ]


def test_dernier_file_du_bloc_gagne(at):
    # Le bloc ERROR reel a 3 File : le lieu rapporte est le dernier (mod_ut.py:3).
    _, echecs, _ = at.lire_unittest(MIXTE)
    assert echecs[0][2][0].endswith("mod_ut.py:3")


def test_ancien_format_id_sans_methode(at):
    lignes = [
        SEP_E,
        "FAIL: test_x (mod.Cls)",
        SEP_T,
        "Traceback (most recent call last):",
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    _, echecs, _ = at.lire_unittest(lignes)
    assert echecs == [("mod.Cls.test_x", "", ["/a/mod.py:9", "AssertionError: no"])]


def test_nouveau_format_id_termine_par_la_methode(at):
    lignes = [
        SEP_E,
        "FAIL: test_x (mod.Cls.test_x)",
        SEP_T,
        "Traceback:",
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    assert at.lire_unittest(lignes)[1][0][0] == "mod.Cls.test_x"


def test_doublon_d_en_tete_complet_dedoublonne(at):
    bloc = [
        SEP_E,
        "FAIL: test_x (mod.Cls.test_x)",
        SEP_T,
        '  File "/a/mod.py", line 9, in test_x',
        "AssertionError: no",
        "",
    ]
    lignes = bloc + bloc + [SEP_T, "Ran 1 test in 0.0s", "", "FAILED (failures=1)"]
    assert [e[0] for e in at.lire_unittest(lignes)[1]] == ["mod.Cls.test_x"]


def test_bloc_final_sans_separateur_de_fin(at):
    lignes = [
        "Ran 1 test in 0.0s",
        "FAILED (failures=1)",
        SEP_E,
        "ERROR: test_z (m.C.test_z)",
        SEP_T,
        '  File "/a/m.py", line 4, in test_z',
        "  boom",
        "KeyError: 'k'",
    ]
    echecs = at.lire_unittest(lignes)[1]
    assert echecs == [("m.C.test_z", "", ["/a/m.py:4", "KeyError: 'k'"])]


def test_bloc_sans_file_garde_la_derniere_ligne(at):
    lignes = [
        SEP_E,
        "FAIL: test_x (m.C.test_x)",
        SEP_T,
        "Traceback",
        "AssertionError: seul",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (failures=1)",
    ]
    echecs = at.lire_unittest(lignes)[1]
    assert echecs[0][0] == "m.C.test_x"
    assert echecs[0][2][-1] == "AssertionError: seul"


def test_unexpected_success_n_est_pas_un_echec_detaille(at):
    noms = [e[0] for e in at.lire_unittest(MIXTE)[1]]
    assert not any("test_xs" in n for n in noms)


# ---------------------------------------------------------------- durees (cas 28, 30)


def test_durees_unittest_reelles(at):
    assert at.lire_durees("unittest", DURATIONS) == [(0.02, "test_a (mod_ok.C.test_a)")]


def test_durees_unittest_decroissant(at):
    lignes = [
        "Slowest test durations",
        SEP_T,
        "0.500s     test_b (m.C.test_b)",
        "1.250s     test_a (m.C.test_a)",
        "0.010s     test_c (m.C.test_c)",
        "",
        "(durations < 0.001s were hidden)",
    ]
    assert at.lire_durees("unittest", lignes) == [
        (1.25, "test_a (m.C.test_a)"),
        (0.5, "test_b (m.C.test_b)"),
        (0.01, "test_c (m.C.test_c)"),
    ]


def test_durees_unittest_sans_section(at):
    assert at.lire_durees("unittest", VERBOSE) == []


def test_durees_pytest_call_setup_teardown(at):
    lignes = [
        "====== slowest 3 durations ======",
        "1.50s call     tests/test_a.py::test_un",
        "0.40s setup    tests/test_a.py::test_un",
        "0.05s teardown tests/test_b.py::test_deux",
        "",
        "3 passed in 2.00s",
    ]
    d = at.lire_durees("pytest", lignes)
    assert d == [
        (1.5, "tests/test_a.py::test_un"),
        (0.4, "tests/test_a.py::test_un"),
        (0.05, "tests/test_b.py::test_deux"),
    ]


def test_durees_pytest_sans_section(at):
    assert at.lire_durees("pytest", ["3 passed in 2.00s"]) == []


def test_durees_go(at):
    lignes = ["--- PASS: TestA (0.10s)", "--- FAIL: TestB (2.50s)", "ok pkg 2.7s"]
    assert at.lire_durees("go", lignes) == [(2.5, "TestB"), (0.1, "TestA")]


@pytest.mark.parametrize("forme", ["cargo", "generique", "inconnue", ""])
def test_durees_formes_sans_durees(at, forme):
    assert at.lire_durees(forme, ["--- PASS: TestA (0.10s)", "0.020s test_a"]) == []


def test_lecteurs_existants_triplet_et_cles_exactes(at):
    assert at.lire_pytest(["rien"]) == (None, [], [])
    t = at.lire_pytest(["1 failed, 3 passed, 1 skipped in 0.12s"])
    assert len(t) == 3 and set(t[0]) == {"reussis", "echecs", "ignores"}
    assert at.LECTEURS["unittest"] is at.lire_unittest


# ---------------------------------------------------------------- constat 10 : `..s` ne leve pas


def test_durees_go_point_point_s_ne_leve_pas(at):
    lignes = ["--- PASS: TestA (..s)", "--- PASS: TestB (0.10s)"]
    assert at.lire_durees("go", lignes) == [(0.1, "TestB")]


def test_durees_pytest_point_point_s_ne_leve_pas(at):
    lignes = [
        "====== slowest 2 durations ======",
        "..s call     tests/t.py::test_x",
        "0.20s call     tests/t.py::test_y",
        "",
        "2 passed in 1.00s",
    ]
    assert at.lire_durees("pytest", lignes) == [(0.2, "tests/t.py::test_y")]


def test_durees_unittest_point_point_s_ne_leve_pas(at):
    lignes = [
        "Slowest test durations",
        SEP_T,
        "..s     test_x (m.C.test_x)",
        "0.300s     test_y (m.C.test_y)",
    ]
    assert at.lire_durees("unittest", lignes) == [(0.3, "test_y (m.C.test_y)")]


# ---------------------------------------------------------------- #15, #16 (sorties reelles, 3.14)

# #15 : un banc fait print("OK") ; son stdout, tamponne, sort apres le bilan stderr.
STDOUT_APRES_BILAN = f"""FF.
{SEP_E}
FAIL: test_a (mod_p.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_p.py", line 3, in test_a
    def test_a(self): self.assertEqual(1, 2)
                      ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

{SEP_E}
FAIL: test_b (mod_p.C.test_b)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_p.py", line 4, in test_b
    def test_b(self): self.assertEqual(3, 4)
                      ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 3 != 4

{SEP_T}
Ran 3 tests in 0.001s

FAILED (failures=2)
OK
"""

# #16 : `unittest -b`, le bloc finit par la sortie capturee
AVEC_B = f"""F
{SEP_E}
FAIL: test_a (mod_b.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_b.py", line 5, in test_a
    self.assertEqual(1, 2)
    ~~~~~~~~~~~~~~~~^^^^^^
AssertionError: 1 != 2

Stdout:
connexion etablie

{SEP_T}
Ran 1 test in 0.000s

FAILED (failures=1)

Stdout:
connexion etablie
"""

# #16 : assertEqual multiligne, le diff suit l'exception
MULTILIGNE = f"""F
{SEP_E}
FAIL: test_a (mod_m.C.test_a)
{SEP_T}
Traceback (most recent call last):
  File "/x/mod_m.py", line 3, in test_a
    def test_a(self): self.assertEqual("alpha\\nbeta\\n", "alpha\\ngamma\\n")
                      ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'alpha\\nbeta\\n' != 'alpha\\ngamma\\n'
  alpha
- beta
+ gamma


{SEP_T}
Ran 1 test in 0.000s

FAILED (failures=1)
"""


def test_stdout_tamponne_apres_le_bilan_ne_fausse_pas_le_compte(at):
    # #15 : le bilan est `FAILED (failures=2)`, pas le `OK` imprime par un banc
    tot, echecs, _ = at.lire_unittest(STDOUT_APRES_BILAN.splitlines())
    assert tot == {"reussis": 1, "echecs": 2, "ignores": 0}
    assert [e[0] for e in echecs] == ["mod_p.C.test_a", "mod_p.C.test_b"]


def test_detail_avec_b_est_l_exception_pas_stdout(at):
    # #16
    _, echecs, _ = at.lire_unittest(AVEC_B.splitlines())
    assert echecs == [("mod_b.C.test_a", "", ["/x/mod_b.py:5", "AssertionError: 1 != 2"])]


def test_detail_assert_equal_multiligne_est_l_exception(at):
    # #16 : pas `+ gamma`
    _, echecs, _ = at.lire_unittest(MULTILIGNE.splitlines())
    assert echecs[0][2][-1] == "AssertionError: 'alpha\\nbeta\\n' != 'alpha\\ngamma\\n'"


# ---------------------------------------------------------------- sorties reelles py3.14 (registre #18, #19)
# Figees avec python3 -m unittest sur des modules jetables ; chemin ramene a /x/.

TASKGROUP = """E
======================================================================
ERROR: test_taskgroup (test_tg.T.test_taskgroup)
----------------------------------------------------------------------
  + Exception Group Traceback (most recent call last):
  |   File "/usr/lib64/python3.14/asyncio/runners.py", line 128, in run
  |     return self._loop.run_until_complete(task)
  |            ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  |   File "/usr/lib64/python3.14/asyncio/base_events.py", line 720, in run_until_complete
  |     return future.result()
  |            ~~~~~~~~~~~~~^^
  |   File "/x/test_tg.py", line 6, in test_taskgroup
  |     async with asyncio.TaskGroup() as tg:
  |                ~~~~~~~~~~~~~~~~~^^
  |   File "/usr/lib64/python3.14/asyncio/taskgroups.py", line 72, in __aexit__
  |     return await self._aexit(et, exc)
  |            ^^^^^^^^^^^^^^^^^^^^^^^^^^
  |   File "/usr/lib64/python3.14/asyncio/taskgroups.py", line 174, in _aexit
  |     raise BaseExceptionGroup(
  |     ...<2 lines>...
  |     ) from None
  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  +-+---------------- 1 ----------------
    | Traceback (most recent call last):
    |   File "/x/test_tg.py", line 5, in boum
    |     raise ValueError("tache")
    | ValueError: tache
    +------------------------------------

----------------------------------------------------------------------
Ran 1 test in 0.004s

FAILED (errors=1)
""".splitlines()

CHAINES = """EE
======================================================================
ERROR: test_during (test_from.T.test_during)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_from.py", line 10, in test_during
    {}["k"]
    ~~^^^^^
KeyError: 'k'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/x/test_from.py", line 12, in test_during
    raise RuntimeError("pendant")
RuntimeError: pendant

======================================================================
ERROR: test_from (test_from.T.test_from)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_from.py", line 5, in test_from
    {}["k"]
    ~~^^^^^
KeyError: 'k'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/x/test_from.py", line 7, in test_from
    raise RuntimeError("final") from e
RuntimeError: final

----------------------------------------------------------------------
Ran 2 tests in 0.001s

FAILED (errors=2)
""".splitlines()

SYNTAXE = """E
======================================================================
ERROR: test_syn (unittest.loader._FailedTest.test_syn)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_syn
Traceback (most recent call last):
  File "/usr/lib64/python3.14/unittest/loader.py", line 433, in _find_test_path
    module = self._get_module_from_name(name)
  File "/usr/lib64/python3.14/unittest/loader.py", line 374, in _get_module_from_name
    __import__(name)
    ~~~~~~~~~~^^^^^^
  File "/x/test_syn.py", line 4
    x = = 1
        ^
SyntaxError: invalid syntax


----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
""".splitlines()

CAPTUREE = """EF
Stderr:
ERROR:root:cle absente, repli sur 0
Traceback (most recent call last):
  File "/x/test_b.py", line 5, in charger
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'
F
Stderr:
Traceback (most recent call last):
  File "/x/test_b.py", line 12, in charger2
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

======================================================================
ERROR: test_locale_et_stdout (test_b.B.test_locale_et_stdout)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 28, in test_locale_et_stdout
    raise Refus("refuse")
test_b.B.test_locale_et_stdout.<locals>.Refus: refuse

Stdout:
INFO: connexion etablie

======================================================================
FAIL: test_log_puis_assert (test_b.B.test_log_puis_assert)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 19, in test_log_puis_assert
    self.assertEqual(charger("b"), 2)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
AssertionError: 0 != 2

Stderr:
ERROR:root:cle absente, repli sur 0
Traceback (most recent call last):
  File "/x/test_b.py", line 5, in charger
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

======================================================================
FAIL: test_print_exc_puis_assert (test_b.B.test_print_exc_puis_assert)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_b.py", line 22, in test_print_exc_puis_assert
    self.assertEqual(charger2("b"), 2)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^
AssertionError: 0 != 2

Stderr:
Traceback (most recent call last):
  File "/x/test_b.py", line 12, in charger2
    return {"a": 1}[cle]
           ~~~~~~~~^^^^^
KeyError: 'b'

----------------------------------------------------------------------
Ran 3 tests in 0.001s

FAILED (failures=2, errors=1)

Stdout:
INFO: connexion etablie
""".splitlines()

STDLIB = """E
======================================================================
ERROR: test_json (test_js.T.test_json)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/x/test_js.py", line 4, in test_json
    json.loads("{pas json")
    ~~~~~~~~~~^^^^^^^^^^^^^
  File "/usr/lib64/python3.14/json/__init__.py", line 352, in loads
    return _default_decoder.decode(s)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^
  File "/usr/lib64/python3.14/json/decoder.py", line 345, in decode
    obj, end = self.raw_decode(s, idx=_w(s, 0).end())
               ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib64/python3.14/json/decoder.py", line 361, in raw_decode
    obj, end = self.scan_once(s, idx)
               ~~~~~~~~~~~~~~^^^^^^^^
json.decoder.JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)

----------------------------------------------------------------------
Ran 1 test in 0.002s

FAILED (errors=1)
""".splitlines()


def echecs_de(at, lignes):
    return {nom: det for nom, _, det in at.lire_unittest(lignes)[1]}


def test_exception_group_lieu_dans_le_test_et_detail_de_la_sous_exception(at):
    # #18 : cadres prefixes `  | `, la sortie ne doit pas etre ni sans lieu ni sans exception
    det = echecs_de(at, TASKGROUP)["test_tg.T.test_taskgroup"]
    assert det[0].startswith("/x/test_tg.py:")
    assert det[-1] == "ValueError: tache"


def test_raise_from_le_detail_est_l_exception_finale(at):
    det = echecs_de(at, CHAINES)["test_from.T.test_from"]
    assert det == ["/x/test_from.py:7", "RuntimeError: final"]


def test_during_handling_le_detail_est_l_exception_finale(at):
    det = echecs_de(at, CHAINES)["test_from.T.test_during"]
    assert det == ["/x/test_from.py:12", "RuntimeError: pendant"]


def test_syntax_error_du_discover_lieu_dans_le_fichier_du_projet(at):
    echecs = at.lire_unittest(SYNTAXE)[1]
    assert len(echecs) == 1
    det = echecs[0][2]
    assert det[0] == "/x/test_syn.py:4"
    assert "loader.py" not in " ".join(det)
    assert det[-1] == "SyntaxError: invalid syntax"


def test_b_log_exception_rattrapee_ne_masque_pas_l_assertion(at):
    # #19 : l'exception rattrapee est capturee sous `Stderr:`, apres l'echec
    det = echecs_de(at, CAPTUREE)["test_b.B.test_log_puis_assert"]
    assert det == ["/x/test_b.py:19", "AssertionError: 0 != 2"]


def test_b_print_exc_rattrape_ne_masque_pas_l_assertion(at):
    det = echecs_de(at, CAPTUREE)["test_b.B.test_print_exc_puis_assert"]
    assert det == ["/x/test_b.py:22", "AssertionError: 0 != 2"]


def test_b_exception_de_classe_locale_et_print_info(at):
    det = echecs_de(at, CAPTUREE)["test_b.B.test_locale_et_stdout"]
    assert det[0] == "/x/test_b.py:28"
    assert det[-1].endswith("Refus: refuse")
    assert not any(d.startswith("INFO") for d in det)


def test_lieu_est_le_dernier_cadre_hors_bibliotheque_standard(at):
    # regle acceptee : un echec leve dans json.loads rend le cadre du test
    det = echecs_de(at, STDLIB)["test_js.T.test_json"]
    assert det[0] == "/x/test_js.py:4"
    assert det[-1].startswith("json.decoder.JSONDecodeError")


def _bloc_dernier_cadre(dernier):
    return [
        SEP_E,
        "ERROR: test_x (mod_l.T.test_x)",
        SEP_T,
        "Traceback (most recent call last):",
        '  File "/x/test_l.py", line 4, in test_x',
        f'  File "{dernier}", line 9, in f',
        "ValueError: boum",
        "",
        SEP_T,
        "Ran 1 test in 0.0s",
        "",
        "FAILED (errors=1)",
    ]


@pytest.mark.parametrize(
    "dernier",
    [
        "/usr/lib64/python3.12/json/decoder.py",
        "/usr/lib/python3.9/json/decoder.py",
        "/usr/lib64/python3.99/json/decoder.py",
        "C:\\Python312\\Lib\\json\\decoder.py",
        "<frozen importlib._bootstrap>",
    ],
)
def test_stdlib_reconnue_par_chemin_quelle_que_soit_la_version(at, dernier):
    # le lieu est le cadre du test, pas celui de la stdlib d'une autre version
    det = echecs_de(at, _bloc_dernier_cadre(dernier))["mod_l.T.test_x"]
    assert det[0] == "/x/test_l.py:4"


@pytest.mark.parametrize(
    "dernier",
    [
        "/usr/lib/python3/dist-packages/x.py",
        "/usr/lib/python3.12/site-packages/x.py",
        "/home/u/.venv/lib/python3.12/site-packages/x.py",
    ],
)
def test_dependance_n_est_pas_la_stdlib(at, dernier):
    # sous site-packages / dist-packages : c'est ce cadre-la qui est le lieu
    det = echecs_de(at, _bloc_dernier_cadre(dernier))["mod_l.T.test_x"]
    assert det[0] == f"{dernier}:9"
