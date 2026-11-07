"""Caracterisation de outils/dossier-mutants.py.

Contrat : depuis un fichier de survivants cargo-mutants (`fichier:ligne:col: desc`),
ecrit en Markdown, pour chaque survivant, la ligne mutee dans son contexte, la
fonction englobante, les bancs qui l'appellent deja et un pre-tri ; code 0, ou 2
si le fichier de survivants est illisible. Un arbre Rust factice sous tmp_path.
"""

import importlib.util
import subprocess
import sys

import pytest

LIB = """\
pub fn additionner(a: i32, b: i32) -> i32 {
    a + b
}

pub fn journaliser_etat(x: i32) {
    info!("etat {}", x);
}

pub fn garde(x: i32) -> i32 {
    if x > 3 {
        warn!(
            "grand {}",
            x
        );
    }
    x
}

pub fn branche(x: i32) -> i32 {
    if x > 3 {
        warn!("grand");
    } else {
        return 0;
    }
    x
}

pub fn orpheline() -> i32 {
    7
}

impl fmt::Display for Priorite {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        write!(f, "p")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn teste_addition() {
        assert_eq!(additionner(1, 2), 3);
    }
}
"""

IT = """\
#[test]
fn integration() {
    assert_eq!(caisse::additionner(2, 2), 4);
}
"""


@pytest.fixture
def arbre(tmp_path, ecrit):
    d = tmp_path / "arbre"
    ecrit(d, {"caisse/src/lib.rs": LIB, "caisse/tests/it.rs": IT})
    return d


@pytest.fixture
def dossier(racine):
    script = racine / "outils" / "dossier-mutants.py"

    def _dossier(cwd, missed, *args):
        if missed is not None:
            (cwd / "missed.txt").write_text(missed)
        return subprocess.run(
            [sys.executable, str(script), "missed.txt", *args],
            check=False,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

    return _dossier


def sortie(r):
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_survivant_nominal(dossier, arbre):
    r = dossier(arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n")
    out = sortie(r)
    assert out.startswith("# Dossier de tri — 1 survivant(s)\n\n\n## caisse/src/lib.rs\n\n")
    assert "### M1 — `caisse/src/lib.rs:2:7` — replace + with - in additionner\n" in out
    assert "- pre-tri : **a tuer**\n" in out
    assert "- fonction : `additionner`, lignes 1-3\n" in out
    # Le contexte est borne a la fonction englobante.
    assert "```rust\n      1 pub fn additionner(a: i32, b: i32) -> i32 {\n" in out
    assert ">>    2     a + b\n      3 }\n```\n" in out
    assert "- bancs qui l'appellent deja :\n" in out
    assert "  - `teste_addition` — caisse/src/lib.rs:44\n" in out
    assert "  - `integration` — caisse/tests/it.rs:3\n" in out
    assert out.endswith("\n## Pre-tri\n\n- a tuer : 1\n")


def test_contexte_reglable(dossier, arbre):
    out = sortie(dossier(arbre, "caisse/src/lib.rs:21:5: x in branche\n", "--contexte", "1"))
    bloc = out.split("```rust\n")[1].split("```")[0]
    assert bloc.splitlines() == [
        "     20     if x > 3 {",
        '>>   21         warn!("grand");',
        "     22     } else {",
    ]


def test_bancs_plafonnes(dossier, arbre):
    out = sortie(dossier(arbre, "caisse/src/lib.rs:2:7: x in additionner\n", "--bancs", "1"))
    assert "  - `teste_addition` — caisse/src/lib.rs:44\n" in out
    assert "integration" not in out


def test_aucun_banc(dossier, arbre):
    out = sortie(dossier(arbre, "caisse/src/lib.rs:29:5: replace -> 0 in orpheline\n"))
    assert (
        "- bancs qui l'appellent deja : aucun trouve (appel indirect, ou fonction jamais exercee)"
        in out
    )


@pytest.mark.parametrize(
    "ligne,tri",
    [
        (
            (
                "caisse/src/lib.rs:33:9: replace <impl fmt::Display for Priorite>::fmt -> "
                "fmt::Result with Ok(Default::default())"
            ),
            "equivalent probable (affichage/journal)",
        ),
        (
            "caisse/src/lib.rs:6:5: replace journaliser_etat with () in journaliser_etat",
            "equivalent probable (affichage/journal)",
        ),
        (
            "caisse/src/lib.rs:6:5: replace body with ()",
            "equivalent probable (fonction de journal seul)",
        ),
        (
            "caisse/src/lib.rs:10:10: replace > with >= in garde",
            "equivalent probable (la condition ne garde qu'un journal)",
        ),
        ("caisse/src/lib.rs:20:10: replace > with >= in branche", "a tuer"),
    ],
)
def test_pre_tri(dossier, arbre, ligne, tri):
    assert f"- pre-tri : **{tri}**\n" in sortie(dossier(arbre, ligne + "\n"))


def test_affichage_nomme_hors_caisse(dossier, arbre, ecrit):
    ecrit(arbre, {"autre/src/main.rs": "use caisse::Priorite;\nfn main() {}\n"})
    ligne = "caisse/src/lib.rs:33:9: replace <impl fmt::Display for Priorite>::fmt -> x\n"
    out = sortie(dossier(arbre, ligne))
    assert "- pre-tri : **a verifier (affichage nomme hors caisse : lu par un appelant ?)**" in out
    assert "- type affiche, nomme hors de sa caisse (verifier lequel par la ligne `use`) :\n" in out
    assert "  - autre/src/main.rs:1 — `use caisse::Priorite;`\n" in out


def test_position_perimee(dossier, arbre):
    out = sortie(dossier(arbre, "caisse/src/lib.rs:999:1: x\nabsent/src/x.rs:1:1: y\n"))
    assert (
        out.count(
            "_source illisible ou position hors fichier : le fichier a change depuis la passe._"
        )
        == 2
    )
    assert out.endswith("## Pre-tri\n\n- position perimee : 2\n")


def test_filtre_par_motif_et_lignes_invalides(dossier, arbre, ecrit):
    ecrit(arbre, {"autre/src/b.rs": "fn b() {\n    1\n}\n"})
    missed = (
        "ligne qui ne suit pas le format\n\n"
        "caisse/src/lib.rs:2:7: x in additionner\n"
        "autre/src/b.rs:2:5: y in b\n"
    )
    out = sortie(dossier(arbre, missed, "autre/"))
    assert out.startswith("# Dossier de tri — 1 survivant(s)\n")
    assert "## autre/src/b.rs" in out and "caisse/src" not in out.split("## Pre-tri")[0]


def test_fichier_vide(dossier, arbre):
    assert sortie(dossier(arbre, "")) == "# Dossier de tri — 0 survivant(s)\n\n\n## Pre-tri\n\n"


def test_features_par_en_tete(dossier, arbre, ecrit):
    ecrit(arbre, {"caisse/src/bancs.rs": '#![cfg(feature = "bancs")]\nfn f() {\n    1\n}\n'})
    out = sortie(dossier(arbre, "caisse/src/bancs.rs:3:5: x in f\n"))
    assert "> **Compile seulement avec `--features bancs`** : lancer ses bancs par " in out
    assert "`atelier-tests.py delta -- --features bancs`." in out


def test_features_par_declaration_de_module(dossier, arbre, ecrit):
    ecrit(
        arbre,
        {
            "c2/src/lib.rs": '#[cfg(feature = "b")]\n#[cfg(feature = "a")]\npub mod sup;\n',
            "c2/src/sup.rs": "fn f() {\n    1\n}\n",
        },
    )
    out = sortie(dossier(arbre, "c2/src/sup.rs:2:5: x in f\n"))
    assert "Compile seulement avec `--features a,b`" in out


def test_sans_argument(dossier, arbre, racine):
    script = racine / "outils" / "dossier-mutants.py"
    r = subprocess.run(
        [sys.executable, str(script)], check=False, cwd=arbre, capture_output=True, text=True
    )
    assert r.returncode == 2
    assert "dossier-mutants.py MISSED [MOTIF...]" in r.stderr


def test_missed_absent(dossier, arbre):
    r = dossier(arbre, None)
    assert r.returncode == 2
    assert r.stderr.startswith("dossier-mutants: [Errno 2] ")


def refus(r, *mots):
    """Convention d'erreur d'entree : code 2, une ligne qui nomme ce qui ne va pas."""
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "Traceback" not in r.stderr, r.stderr
    lignes = r.stderr.strip().splitlines()
    assert len(lignes) == 1, r.stderr
    assert lignes[0].startswith("dossier-mutants: "), r.stderr
    for mot in mots:
        assert mot in lignes[0], r.stderr
    assert r.stdout == ""


def test_missed_non_utf8(dossier, arbre):
    # [F4]
    (arbre / "missed.txt").write_bytes(b"\xff\xfe:1:1: x\n")
    refus(dossier(arbre, None), "missed.txt")


@pytest.mark.parametrize("option", ["--contexte", "--bancs"])
@pytest.mark.parametrize(
    "valeur", [[], ["abc"], ["1.5"], [""]], ids=["sans", "mot", "float", "vide"]
)
def test_option_sans_entier_erreur_d_usage(dossier, arbre, option, valeur):
    # [F4] les quatre entrees d'usage, et leurs voisines.
    refus(dossier(arbre, "", option, *valeur), option)


@pytest.mark.parametrize(
    "option, valeur",
    [("--contexte", "-1"), ("--contexte", "-3"), ("--bancs", "-1"), ("--bancs", "0")],
)
def test_option_hors_bornes_refusee(dossier, arbre, option, valeur):
    # [G7] les bornes : `--contexte` a partir de 0, `--bancs` a partir de 1.
    r = dossier(arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n", option, valeur)
    refus(r, option)


def test_contexte_zero_garde_la_ligne_du_survivant(dossier, arbre):
    r = dossier(
        arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n", "--contexte", "0"
    )
    out = sortie(r)
    assert "a + b" in out
    assert "      1 pub fn additionner" not in out
    assert "      3 }" not in out


def test_bancs_un_accepte(dossier, arbre):
    r = dossier(arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n", "--bancs", "1")
    assert sortie(r).startswith("# Dossier de tri — 1 survivant(s)\n")


def test_option_entiere_acceptee(dossier, arbre):
    r = dossier(
        arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n", "--contexte", "1"
    )
    assert sortie(r).startswith("# Dossier de tri — 1 survivant(s)\n")


def test_source_non_utf8_n_interrompt_pas_le_dossier(dossier, arbre, ecrit):
    # [F4] la source citee d'abord porte un octet invalide sur la ligne mutee ; le
    # survivant suivant, dans un autre fichier, sort quand meme.
    brut = LIB.encode().replace(b"    a + b\n", b"    a + b // \xff\n")
    assert b"\xff" in brut
    ecrit(arbre, {"caisse/src/lib.rs": brut, "caisse/src/z.rs": "pub fn z() -> i32 {\n    1\n}\n"})
    r = dossier(
        arbre,
        "caisse/src/lib.rs:2:7: replace + with - in additionner\n"
        "caisse/src/z.rs:2:5: replace z -> i32 with 0\n",
    )
    out = sortie(r)
    assert out.startswith("# Dossier de tri — 2 survivant(s)\n")
    assert "## caisse/src/lib.rs" in out
    assert "a + b // " in out
    assert "## caisse/src/z.rs" in out


def test_banc_non_utf8_n_interrompt_pas_le_dossier(dossier, arbre, ecrit):
    # [F4] meme entree par l'autre lecture : la recherche des bancs appelants.
    ecrit(arbre, {"caisse/tests/it.rs": IT.encode() + b"// \xff\n"})
    r = dossier(arbre, "caisse/src/lib.rs:2:7: replace + with - in additionner\n")
    assert "## caisse/src/lib.rs" in sortie(r)


@pytest.fixture
def module_dossier(racine, monkeypatch):
    """Charge le module (nom a tiret) ; son cache global est isole par banc."""
    spec = importlib.util.spec_from_file_location(
        "dossier_mutants_banc", racine / "outils" / "dossier-mutants.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_CACHE_LECTURE", {})
    return mod


def test_lire_cache_partage_entre_appels(module_dossier, tmp_path):
    f = tmp_path / "a.rs"
    f.write_text("un\ndeux", encoding="utf-8")
    assert module_dossier.lire(str(f)) == ["un", "deux"]
    f.write_text("autre", encoding="utf-8")
    assert module_dossier.lire(str(f)) == ["un", "deux"]
    f.unlink()
    assert module_dossier.lire(str(f)) == ["un", "deux"]
    assert str(f) in module_dossier._CACHE_LECTURE


def test_lire_cache_explicite_remplace_le_global(module_dossier, tmp_path):
    f = tmp_path / "b.rs"
    f.write_text("v1", encoding="utf-8")
    local = {}
    assert module_dossier.lire(str(f), local) == ["v1"]
    assert str(f) in local
    assert str(f) not in module_dossier._CACHE_LECTURE
    f.write_text("v2", encoding="utf-8")
    assert module_dossier.lire(str(f), local) == ["v1"]
    assert module_dossier.lire(str(f)) == ["v2"]
