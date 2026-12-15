# Clinic Scribe : Rencontre Notée sur Place

![Clinic Scribe: Rencontre Notée sur Place](docs/banner.svg)

Une couche de structuration et de registre sur place pour les
notes de rencontres cliniques. Le texte des transcriptions entre;
une note brouillon structurée et un registre daté en sortent. Le
tout fonctionne entièrement sur du matériel local avec la seule
bibliothèque standard Python : aucun audio ne quitte le bâtiment
parce qu'aucun audio n'entre dans le système, et aucun appel
réseau n'est fait nulle part.

## Ce que fait le système

- Lit un fichier CSV de rencontres, un ensemble de modèles par
  spécialité, et le fichier texte de transcription nommé par
  chaque ligne.
- Refuse toute rencontre dont la ligne n'enregistre aucun
  consentement. Le refus survient avant l'ouverture du fichier
  de transcription, et le registre nomme la rencontre refusée.
- Structure chaque transcription dans les sections de l'ensemble
  de modèles (antécédents, examen, évaluation, plan, ou l'ensemble
  propre au modèle) au moyen des règles de titres et de mots-clés
  du modèle, en français et en anglais, accents compris.
- Relie chaque énoncé du brouillon à la ligne de transcription
  qui le soutient. Un passage qu'aucune règle ne peut placer est
  signalé comme non soutenu et gardé hors de la note. Un champ
  de modèle sans ligne à l'appui est énuméré comme manquant.
  Signalé, jamais rempli par invention.
- Rédige les documents d'accompagnement que le modèle demande
  (lettre de référence, résumé de renouvellement d'ordonnance,
  feuille d'instructions au patient), et uniquement à partir de
  contenu soutenu. Un document d'accompagnement sans contenu
  soutenu est enregistré comme non généré, avec la raison.
- Classe chaque brouillon non signé dans une étape de relance
  de signature selon la date d'exécution : rappel le jour même,
  rappel le lendemain, escalade.
- Écrit un registre daté par clinique, en Markdown et en JSON :
  rencontres enregistrées, refus, brouillons produits, minutes
  entre la fin de la rencontre et la signature lorsque les deux
  heures existent, passages signalés, champs manquants, et taux
  de signature le jour même.

## Exécution

```bash
cd clinic-scribe
python -m clinic_scribe samples/encounters-sample.csv \
    --packs samples/packs \
    --transcripts samples/transcripts \
    --out out --today 2026-12-13
python -m unittest discover -s tests -v
```

`--packs` accepte un fichier JSON de modèle ou un répertoire de
modèles, classés par spécialité. `--today` fixe la date de
référence pour le classement des relances; sans elle, la date
réelle du jour est utilisée.

## Données d'entrée

Colonnes du CSV de rencontres : `encounter_id, clinic, clinician,
specialty, date, end_time, consent_recorded, transcript_ref,
signed_time`. Le consentement compte comme enregistré uniquement
pour yes, oui, true, 1, y ou o. `signed_time` demeure vide tant qu'une
note n'est pas signée, puis contient une date et une heure
(`2026-12-12 11:08`) ou une heure seule lue par rapport à la
date de la rencontre.

Un ensemble de modèles est un fichier JSON nommant sa
spécialité, ses sections avec titres et mots-clés dans tout
mélange de français et d'anglais, les champs que chaque section
doit contenir avec leurs propres mots-clés et un indicateur
d'obligation, et les documents d'accompagnement que le modèle
demande. Deux modèles fictifs sont fournis dans `samples/packs/`
(médecine générale, physiothérapie). Toutes les cliniques, tous
les cliniciens et toutes les transcriptions des exemples sont
fictifs.

## Limites, en toute honnêteté

- Le texte de transcription est la donnée d'entrée. Ce système
  ne capte aucun audio et ne transcrit rien. La transcription
  est la couche ultérieure nommée : reconnaissance vocale locale
  sur le matériel propre de la clinique, avec accélération GPU
  là où la clinique en dispose. Rien dans ce système ne simule
  cette étape.
- La structuration repose sur des règles, à partir des titres
  et des mots-clés propres au modèle. Aucun modèle clinique
  n'intervient. Une suite commencée par un titre tient jusqu'au
  titre suivant; une suite commencée par un mot-clé cède la
  place à une ligne qui obtient un score strictement supérieur
  pour une autre section. Une dictée qui ne suit ni l'un ni
  l'autre de ces motifs aboutit dans la liste des passages
  signalés, à placer par une personne.
- Le soutien d'un champ est une preuve par mot-clé, non un
  jugement clinique. Un champ peut passer pour soutenu sur une
  ligne mince, et un résultat réel formulé hors des mots-clés
  du modèle passe pour manquant. Le modèle est une
  configuration propre à chaque clinique, réglée à la mise en
  service.
- La clinicienne ou le clinicien relit, corrige et signe chaque
  note. Le diagnostic et le traitement demeurent du ressort de
  la clinicienne ou du clinicien, jamais de la machine. Un
  brouillon non signé est un brouillon, non un dossier.
- Un seul CSV, des fichiers locaux, une seule exécution. Aucun
  compte, aucun horaire, aucun flux en direct depuis un
  quelconque système de clinique.
