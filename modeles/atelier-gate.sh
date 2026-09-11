#!/usr/bin/env bash
# Executeur de portes de l'atelier. Stack-agnostique : il ne connait aucune
# commande, il les lit dans .claude/project.json.
#   usage: atelier-gate.sh <nom-de-porte>
set -uo pipefail

PORTE="${1:-}"
if [ -z "$PORTE" ]; then echo "usage: $0 <porte>" >&2; exit 2; fi

RACINE="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
MANIFESTE="$RACINE/.claude/project.json"

if [ ! -f "$MANIFESTE" ]; then
  echo "atelier: pas de manifeste ($MANIFESTE) — projet non amorce." >&2
  echo "atelier: lancer /atelier-init dans Claude Code." >&2
  exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "atelier: python3 requis pour lire le manifeste." >&2; exit 2
fi

# Rend une ligne "cle<TAB>commande" par etape de la porte.
ETAPES="$(python3 - "$MANIFESTE" "$PORTE" <<'PY'
import json,sys
try:
    m=json.load(open(sys.argv[1]))
except Exception as e:
    print("MANIFESTE_INVALIDE\t%s"%e); sys.exit(0)
porte=sys.argv[2]
portes=m.get("portes") or m.get("gates") or {}
cmds=m.get("commandes") or m.get("commands") or {}
if porte not in portes:
    print("PORTE_INCONNUE\t%s"%", ".join(sorted(portes)) or "(aucune)"); sys.exit(0)
for cle in portes[porte]:
    if cle in cmds: print("%s\t%s"%(cle,cmds[cle]))
    else:           print("ABSENTE\t%s"%cle)
PY
)"

case "$ETAPES" in
  MANIFESTE_INVALIDE*) echo "atelier: manifeste illisible — ${ETAPES#*$'\t'}" >&2; exit 2 ;;
  PORTE_INCONNUE*)     echo "atelier: porte '$PORTE' absente du manifeste. Portes connues : ${ETAPES#*$'\t'}" >&2; exit 2 ;;
esac
if [ -z "$ETAPES" ]; then echo "atelier: porte '$PORTE' vide, rien a faire."; exit 0; fi

echo "atelier: porte '$PORTE'"
ECHECS=0; MANQUANTES=0
while IFS=$'\t' read -r CLE CMD; do
  [ -z "$CLE" ] && continue
  if [ "$CLE" = "ABSENTE" ]; then
    echo "  ~ $CMD : absente du manifeste (etape sautee)"
    MANQUANTES=$((MANQUANTES+1)); continue
  fi
  echo "  → $CLE"
  DEBUT=$SECONDS
  # Shell **login** : un hook git tourne dans un shell non interactif et non
  # login, qui ne lit ni ~/.bashrc ni ~/.profile. Les gestionnaires de version
  # de langage — rustup, nvm, pyenv, sdkman — s'y installent pourtant tous, si
  # bien qu'une porte lancee depuis une IHM git echoue sur « commande
  # introuvable » alors que le code est bon : un echec pour la mauvaise raison,
  # qui apprend a se mefier de la porte.
  #
  # `-l` reste **agnostique** : on ne nomme aucune stack, on lit la
  # configuration que l'usager a deja ecrite, quelle qu'elle soit. Verifie :
  # la sortie n'est pas polluee, le repertoire courant est conserve, le code de
  # sortie est propage.
  if ( cd "$RACINE" && bash -lc "$CMD" ); then
    echo "  ✓ $CLE ($((SECONDS-DEBUT))s)"
  else
    echo "  ✗ $CLE — echec" >&2
    ECHECS=$((ECHECS+1))
  fi
done <<< "$ETAPES"

if [ "$ECHECS" -gt 0 ]; then
  echo "PORTE $PORTE : FAIL ($ECHECS etape(s))" >&2; exit 1
fi
if [ "$MANQUANTES" -gt 0 ]; then
  # Une porte incomplete ne PASSE pas : sinon on croit qu'une etape a tourne
  # alors qu'elle a ete sautee, ce qui est pire qu'un echec visible.
  echo "PORTE $PORTE : MANIFESTE INCOMPLET ($MANQUANTES etape(s) introuvable(s))" >&2
  echo "atelier: ajouter ces cles a 'commandes', ou les retirer de la porte." >&2
  exit 2
fi
echo "PORTE $PORTE : PASS"
