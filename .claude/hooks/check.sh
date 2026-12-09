#!/usr/bin/env bash
# Stop hook : refuse la fin du tour si des changements existent et que la vérification échoue.
# Au second blocage d'affilée (stop_hook_active), laisse finir pour éviter une boucle sans fin.
entree=$(cat)
cd "$(dirname "$0")/../.." || exit 2
if ! etat=$(git status --porcelain 2>&1); then
  echo "git status a échoué : $etat" >&2
  exit 2
fi
[[ -z "$etat" ]] && exit 0
if ! sortie=$(bash scripts/check.sh 2>&1); then
  if [[ "$entree" == *'"stop_hook_active":true'* || "$entree" == *'"stop_hook_active": true'* ]]; then
    exit 0
  fi
  echo "$sortie" | tail -40 >&2
  echo "La vérification (bash scripts/check.sh) échoue : corrige avant de terminer." >&2
  exit 2
fi
exit 0
