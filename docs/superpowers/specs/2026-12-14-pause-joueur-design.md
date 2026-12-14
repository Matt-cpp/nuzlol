# Pause par joueur + parties hors roster — design

Date : 2026-12-14

## Intention

Permettre à un joueur de jouer à LoL en dehors du défi (normales entre amis, etc.) sans que
ces parties touchent à la run : il se met en pause, ses parties ne comptent plus, il reprend
et elles comptent à nouveau.

Corriger au passage un défaut : une partie jouée avec un champion hors roster ou mort ne doit
jamais faire avancer le compte à rebours avant la partie de capture.

## Pause

### Règles

- Pause **par joueur**, déclenchée **par le joueur lui-même** (pas par l'owner pour un autre).
- **Pas de pause automatique** quand on quitte le site (on ferme souvent l'onglet pour jouer).
- Une partie compte si elle a **commencé** hors pause. Une partie lancée avant la pause et
  finie pendant compte ; une partie lancée pendant la pause et finie après ne compte pas.
- Les parties jouées en pause n'apparaissent nulle part dans la run (ni historique, ni stats).
- Pause possible seulement dans une run en cours (`active`), pour un membre non éliminé.
  Les pauses n'ont plus d'effet une fois la run terminée.

### Approches

- **A. Filtrage dans le suivi des parties (retenue).** Les périodes de pause sont stockées
  à part ; le tracker écarte, avant le moteur, toute partie dont le début tombe dans une
  période de pause. Simple, et robuste aux résultats qui arrivent en retard (rattrapage,
  match-v5 lent), puisque le filtre porte sur l'heure de début de la partie.
- B. Pause comme événement du journal de la run. Visible dans le fil, mais le moteur ne
  connaît pas l'heure de début des parties : il faudrait refaire le filtrage de A dans le
  tracker de toute façon. Écartée.

### Ce qui change

- **Données** : nouvelle table des périodes de pause (run, joueur, début, fin nullable),
  migration Alembic `0003`. Une seule pause ouverte par (run, joueur).
- **API** : le joueur met en pause / reprend sa participation à une run
  (`POST /runs/{id}/pause`, `POST /runs/{id}/resume`). `MemberView` expose `paused`
  (et depuis quand). Notification temps réel aux autres membres.
- **Tracker** :
  - `poll` : une nouvelle partie détectée alors que le joueur est en pause n'est ni suivie
    ni signalée (`GameDetected`). Une partie déjà suivie avant la pause continue d'être
    suivie jusqu'à sa fin.
  - `ingest` : si l'heure de début du match tombe dans une période de pause du joueur pour
    cette run, le job est clos sans rien soumettre (même mécanisme que `before_run`,
    raison `paused`). Couvre la détection, le rattrapage et la synchronisation manuelle.
- **Interface** (page de la run) : bouton « Mettre en pause » / « Reprendre » pour le joueur
  connecté, à côté de « Synchroniser les parties » ; badge « En pause » sur la carte du
  joueur, visible de tous ; rappel bien visible « Tu es en pause » quand le joueur revient
  sur la page.

## Parties hors roster

### Constat

Une fois traitée, une partie hors roster est déjà invalide et ne fait pas avancer le
compteur. Mais tant qu'elle est en attente, `next_ordinal` (`engine/rules/game_type.py`) la
suppose valide : le compte à rebours affiché baisse de 1 pendant la partie, et une partie
détectée avant que la précédente (hors roster) soit traitée saute un rang.

### Correction

Une partie dont le champion n'est pas vivant dans le roster au moment de la détection ne
compte pas dans le rang des parties suivantes (ni dans le compte à rebours). Rejouer le
journal d'une run existante (correction manuelle) recalculera les rangs avec la nouvelle
règle.

## Laissé au constructeur

- Nom exact de la table et des champs, forme des réponses API.
- Comment le tracker connaît les périodes de pause (requête à l'ingestion, jointure dans
  `tracked_accounts`…).
- Rang et type affichés pour la partie hors roster elle-même pendant qu'elle se joue.
