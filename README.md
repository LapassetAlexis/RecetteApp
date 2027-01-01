# 🍽️ Menu Planner

Les repas et les courses du foyer, branchés sur une base de recettes Notion.
L'app propose la semaine, on change ce qu'on veut, et elle en tire une liste de
courses par passage au magasin. Un LLM sert seulement à importer et enrichir les
recettes (lecture d'une page ou d'un texte collé) ; il ne choisit pas les repas.

**Fonctionnalités :**
- 🍽️ Aujourd'hui : le prochain repas, « Cuisiner » en un geste, demain, les prochaines courses
- 📅 Repas : un calendrier aux vraies dates, avec l'équilibre de la semaine
- 💡 Préparer la suite : avis, présences et jours de courses, puis une semaine proposée ; « Autre » change un plat
- 🍱 Le reste du dimanche placé au lundi ou au mardi midi ; un même plat pour deux midis
- 🛒 Une liste par passage au magasin, le frais acheté au bon moment, rayons, coches, articles à la main, placard
- 🥚 Réserve : ce qu'on veut toujours avoir, en « Il en reste » ou « En rade »
- 😋 Avis par personne, en un geste
- 🔎 Fiches à préciser une question à la fois, et portion de chacun, sans rien écrire dans Notion
- 🔗 Partage d'une liste par lien public, sans connexion : on y coche les articles
- 👨‍🍳 Mode cuisine : une recette en plein écran, étape par étape, avec minuteurs communs à toutes les recettes
- 💾 Page « Données » (`/admin`) : export, import et réhydratation ; sauvegarde périodique en cron
- 📶 Hors ligne : la liste partagée reste consultable et cochable sans réseau
- 📖 Livre de recettes Notion : filtres, fiche détail avec portions ajustables, lien public révocable, impression, suppression annulable
- 🔗 Import de recette depuis une URL, un texte collé ou une saisie manuelle
- 🔒 Connexion optionnelle par session (formulaire de login), « Déconnecter partout »
- 💬 Bouton « Faire un retour » optionnel : un mot, une capture, des photos, envoyés au service de retours
- 📱 Installable (PWA)

---

## 🚀 Démarrage rapide (Docker)

### Prérequis

- Docker et Docker Compose
- Une intégration Notion ayant accès à la base de recettes
- Pour l'import de recettes : une clé API DeepSeek

### Installation

```bash
git clone https://github.com/LapassetAlexis/RecetteApp.git
cd RecetteApp
cp .env.example .env
# Éditer .env avec vos clés
docker compose up -d
```

Accès : http://localhost:8020

---

## 💻 Lancer en local

Python 3.12 (version de la CI).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# Base SQLite locale (le défaut /data/app_recettes.db est celui du conteneur)
DATABASE_PATH=./dev.db .venv/bin/uvicorn app.main:app --reload --port 8020
```

Sans `NOTION_TOKEN`, l'app démarre mais la liste de recettes est vide. Les
autres variables sont lues dans l'environnement (voir plus bas).

Vérifications, tout en une commande et en parallèle (ruff, tests unitaires,
parcours navigateur) :

```bash
.venv/bin/python scripts/tester.py             # quelques lignes si tout passe, sinon les échecs
.venv/bin/python scripts/tester.py --rapide    # sans les parcours navigateur
```

La CI lance les mêmes suites, avec un seuil de couverture (65 %). Elle ne
tourne pas sur une PR en brouillon : seulement à la sortie du brouillon, aux
envois sur une PR prête, à la fusion dans `main` et à la demande (onglet
Actions, « Run workflow »). Un nouvel envoi annule le passage précédent.

Les tests n'appellent ni Notion ni un LLM : ils tournent sur une base SQLite
temporaire avec des clients simulés.

### Tests de bout en bout (Playwright)

Les parcours navigateur sont dans `tests/e2e/` et exclus de la suite par
défaut (`addopts = "-m 'not e2e'"`). Ils démarrent l'app dans un sous-processus,
sur une base temporaire, avec un faux Notion (`tests/e2e/fake_notion.py`).

```bash
.venv/bin/playwright install chromium          # une fois
.venv/bin/python -m pytest -m e2e
.venv/bin/python -m pytest -m e2e --headed     # voir le navigateur
```

Le service worker est bloqué dans ces tests, sauf dans
`test_parcours_hors_ligne.py` qui ouvre son propre contexte pour le vérifier.
En CI, le job `e2e` tourne à part ; un parcours en échec fait
échouer la CI, comme les tests rapides.

Pour essayer l'app à la main avec ce faux Notion (sans clé ni réseau) :

```bash
.venv/bin/python -m tests.e2e.fake_notion /tmp/menu.db 8799   # http://127.0.0.1:8799
```

---

## 📖 Guide d'utilisation

### Aujourd'hui (`/`)

Le prochain repas (le soir seul à partir de 15 h), **Cuisiner**, **Changer**,
demain, les prochaines courses et les plats à noter. Quand il ne reste
presque plus rien de prévu, **Préparer la suite** passe en tête.

### 1. Préparer la suite (`/preparer`)

1. **Noter** les plats passés pas encore notés : *J'adore*, *Ça va*, *Pas pour
   moi*, *Pas fait*. Un geste par plat, et on peut passer.
2. **Quels jours, et combien ?** On prépare les repas d'une course à la suivante :
   le jour des courses, celui des prochaines, puis − / + pour le nombre de
   personnes à chaque repas. On fait les courses pour le lendemain : celles du
   mercredi servent du jeudi au jour des suivantes, compris. Une case ajoute les
   repas du jour même. 🛒 ajoute un jour de courses si besoin. L'équilibre
   compte aussi les jours déjà prévus juste avant. **Retenir pour les prochaines
   fois** garde ces choix comme habitude.
3. **On mange quoi ?** La semaine est remplie. **Autre** change un seul plat, son
   nom ouvre le détail (choisir un plat précis, déplacer, ne pas cuisiner). On
   peut aussi glisser un plat sur un autre repas (au doigt : appui long), le
   retirer avec ✕, l'étirer sur un autre repas (cuisiné une fois, acheté pour les
   deux), ou en cocher plusieurs et les changer d'un coup.
   Tout est enregistré au fur et à mesure, en **brouillon** : les courses n'en
   tiennent compte qu'après « Ça nous va ». « Garder en brouillon » pour finir plus tard.

**Ce que l'app propose** (règles en tête de `app/services/moteur_semaine.py`) :
- soirs rapides (30 min au plus en semaine), midis simples ; pour une seule
  personne, rien au four, 20 min et 8 ingrédients au plus ;
- des légumes de saison (`app/services/saisons.py`). Surgelé ou en boîte, un
  légume passe toute l'année si la fiche le dit. Les mois sont des repères
  courants, un peu larges ;
- un plat « du reste de… » seulement dans les deux jours après son plat d'origine ;
- un gros plat le dimanche midi. Son reste va au lundi ou au mardi midi, là où il
  y a le plus de monde, même dans la semaine suivante ;
- un même plat pour les midis de jeudi et vendredi ;
- des légumes à chaque repas, deux poissons dont un gras, deux repas de légumes
  secs, et des protéines (25 g par part ou plus) ;
- les avis des personnes à table ; un plat aimé attend trois semaines pour revenir ;
- des ingrédients qui tiennent jusqu'au repas, selon les jours de courses.

Un poids douteux ou absent dans la fiche donne « protéines à vérifier ».
**Préciser la fiche** (`/corriger`) pose alors une question à la fois : nombre de
parts, poids, aliment inconnu, légumes secs ou déjà cuits. La réponse reste dans
la base de l'app et peut être retirée. Si la fiche change dans Notion, la réponse
devenue fausse est ignorée. L'API pont garde les valeurs de la fiche.

### 2. Repas (`/repas`)

La semaine à partir d'aujourd'hui, **Avant** et **Après** pour les autres jours,
et l'équilibre en quatre repères. Chaque changement met les courses à jour.

### 3. Courses (`/courses`)

- **Une liste par passage.** Ce qui se garde part au premier passage, le frais au
  dernier qui convient. Un article qui ne tient pas jusqu'à son repas va dans un
  petit **appoint**, le jour même.
- **Il en reste ?** Avant de partir, on dit ce qui manque dans la réserve. Sans
  réponse, rien n'est acheté. Si un repas demande le même article, il n'y a
  qu'une ligne, avec les deux raisons.
- **À vérifier chez toi** : huile, farine, épices et autres basiques, repliés sous
  la liste et pas comptés dedans. **Il m'en faut** les ajoute.
- **⋯** : *Je l'ai déjà* (pour cette fois) ou *Toujours à la maison* (placard).
- **Courses faites** fige la liste. Ce qui est acheté n'est pas racheté, même si
  le plat change de jour ; ce qui manque peut partir sur la liste suivante.
- Les coches sont enregistrées article par article ; sans réseau, elles partent
  au retour de la connexion. Celles des autres téléphones arrivent toutes les 20 s.

### 4. Courses partagées (`/courses/<jeton>`)

**Partager le lien** ouvre une liste sans connexion. Le jeton ne donne accès qu'à
cette liste et ne permet que de cocher (120 coches par minute au plus). **Couper
le lien** le désactive : il répond 404, la page ouverte affiche « Ce lien n'est
plus valide » et oublie ses coches en attente.

### 5. Mode cuisine (`/recette/{id}/cuisine`)

Depuis une fiche recette, **👨‍🍳 Mode cuisine** ouvre la recette en plein
écran, au nombre de portions choisi sur la fiche : ingrédients cochables,
étapes une à une (boutons, balayage ou flèches du clavier), écran maintenu
allumé, et minuteurs proposés pour les durées lues dans le texte (« 20 min »,
« 1 h 30 »). Les quantités citées par l'étape sont rappelées dessous. Depuis un
repas, **Avec : Riz ›** ouvre le reste du repas pour le même nombre de personnes.
Les minuteurs continuent d'une page à l'autre, et on reprend où on en était
pendant 12 h sur le même appareil.

### 6. Réglages (`/reglages`)

Les personnes du foyer et la portion de chacune (quantités à acheter et protéines
de chacun), « C'est moi » (relie le compte connecté), les jours de
courses habituels, et ce qu'on ne veut plus se voir proposer.

### 7. Recettes (`/recettes`, `/recette/{id}`)

- Liste des recettes Notion, recherche (nom ou ingrédient, tolérante aux accents et aux fautes), filtres par nature, type, base, état et tags, notation ⭐
  (enregistrée dans Notion).
- **Protéines par part** sur chaque résultat (liste, sélecteur du constructeur,
  « Changer » et « Ajouter un plat » du planning) et tri **💪 Protéines**. Même calcul que
  la fiche, fait à l'affichage : rien n'est stocké. « ~ 48 g prot./part (peu
  fiable) » : un ingrédient protéiné n'est pas pesé ou pas reconnu, ou la part
  dépasse 1 100 kcal ou 70 g de protéines. « prot. inconnues » : pas d'ingrédients.
  `python -m scripts.proteines_catalogue` (lecture seule) liste ces recettes et leur raison.
- **🔄 Enrichir toutes les recettes** : extraction des ingrédients manquants,
  avec la progression en direct.
- Fiche détail : ingrédients avec portions ajustables, instructions,
  nutrition, bloc d'export au format Cooklang, suppression (archive la page Notion).
  L'estimation nutritionnelle liste les ingrédients caloriques non comptés (sans
  quantité, unité inconnue comme « pt ») : chacun fait perdre un niveau de
  confiance. Un sachet ou un paquet pèse son conditionnement courant (fromage
  râpé à pizza 150 g, lardons 200 g, pâtes 500 g), affiché comme poids supposé.
- **Partager** (menu ⋯) : **Partager le texte**, ou **Lien à partager**, une page
  publique `/partage/recette/<jeton>` qui ne montre que cette recette.
  **Révoquer le lien** le coupe aussitôt. **Imprimer / PDF** : la fiche seule.
- **Supprimer** archive la page Notion. **Annuler** juste après, ou **Restaurer**
  sur la fiche supprimée (les 20 dernières suppressions).
- **📑 Dupliquer** (menu ⋯ de la fiche) : ouvre « Ajouter » sur « À la main »
  avec tous les champs de la recette (nom suffixé « (copie) », portions,
  ingrédients et sous-recettes, étapes, durée, classement, état, source, image,
  nutrition). Rien n'est créé avant **💾 Enregistrer** ; l'originale ne change pas.
- **Enrichir** une recette (`/recette/{id}/enrichir`) : relit la source,
  pré-remplit un formulaire éditable, puis enregistre dans Notion après validation.
- **Rendement** (Modifier, Ajouter, Dupliquer) : **En portions** (défaut) ou
  **À l'unité** (pizza, gâteau, quiche…) : la recette entière fait une unité,
  quel que soit le nombre de convives, et la base devient « parts par unité »
  (1 pizza = 2 parts) pour les calories et protéines par part. Au constructeur
  et au planning, un plat à l'unité se règle en unités (« 1 pizza », − / +) ;
  la liste de courses compte unités × recette (2 pizzas = 2 paquets de
  fromage), la nutrition de la semaine partage les unités prévues entre les
  convives. Rendement local à l'app (cache `enriched_recipes.unite`), pas dans Notion.

### 8. Ajouter une recette (`/ajouter`)

Trois entrées :
- **🔗 Depuis une URL** (site, vidéo) → **🔍 Analyser** : lecture des données
  structurées de la page (JSON-LD) quand elles existent, sinon extraction par le LLM ;
- **📋 Depuis un texte** (note perso, réponse d'un assistant…) → **✨ Structurer** ;
- **✍️ Saisir manuellement**.

Le formulaire pré-rempli (nom, nature, type, base, tags, moment, portions,
ingrédients, instructions, image) reste éditable avant **💾 Ajouter la recette**,
qui crée la page dans Notion.

---

## 💾 Données (`/admin`)

Les recettes vivent dans Notion, mais les plannings, listes de courses,
ingrédients structurés et réglages du foyer n'existent que dans la base SQLite
du volume `/data`. La page **Données** (lien en pied de page, protégée par la
connexion quand elle est active) permet de :

- **Exporter** toute la base locale dans un fichier JSON ;
- **Importer** un tel fichier, en **fusion** ou en **remplacement** : le
  fichier est d'abord validé et un récapitulatif est affiché ; rien n'est écrit
  avant la confirmation, puis tout s'applique en une seule transaction (20 Mo
  au plus ; les autres envois sont limités à 2 Mo) ;
- **Réhydrater** le cache d'ingrédients depuis Notion : les ingrédients
  manquants en local sont reconstruits à partir de la copie texte que Notion
  garde de chaque recette.

### Sauvegarde périodique

`scripts/backup.py` écrit un export (même format que la page **Données**)
dans un dossier et ne garde que les N plus récents (8 par défaut) :

```bash
python -m scripts.backup /data/backups            # garde 8 fichiers
python -m scripts.backup /data/backups --keep 14
```

Exemple de crontab sur l'hôte, chaque nuit à 3 h :

```
0 3 * * * docker exec -u appuser menu-planner python -m scripts.backup /data/backups
```

### Remplir les ingrédients manquants, importer des recettes

Deux scripts ponctuels, à blanc par défaut (`--apply` pour écrire) et relançables :

```bash
E="docker exec -u appuser -w /app -e PYTHONPATH=/app menu-planner python -m"
$E scripts.remplir_ingredients /data/ingredients.json          # [{notion_id, base, ingredients}]
$E scripts.importer_recettes /data/recettes.json --numeros 1,2,5
```

- `remplir_ingredients` écrit dans le cache local des seules recettes sans
  ingrédients, après un export complet dans `/data/backups/avant-ingredients-<date>.json`
  (réimportable depuis la page **Données**). Ni Notion ni l'IA ne sont appelés.
- `importer_recettes` crée les recettes par la même fonction que le formulaire
  **Ajouter** et saute les titres déjà présents. Une page restée sans
  ingrédients après une coupure est signalée « à compléter », jamais recréée.
- `scripts/fiches_habitudes.json` contient les 7 fiches d'habitude (soupe de
  légumes, côte de porc, poulet rôti, steak haché, croque-monsieur, crêpes,
  sardines) : `$E scripts.importer_recettes scripts/fiches_habitudes.json`.
  Sans elles, ces plats restent proposés, en repas libres.

### Nettoyage des étapes

Les étapes sont le corps des pages Notion (paragraphes et liste numérotée).
`app/etapes.py` en écarte ce qui n'est pas une étape, à la lecture, à l'import
et à l'enregistrement : titres « Préparation » / « Ingrédients », « Étape 1 »,
numéros recopiés, lignes d'ingrédients, lignes d'info (« Pour 4 personnes •
Temps de cuisson : 15 min », « 1 Personne Préparation 5mn 384 cal »), texte de
blog (intro, anecdote), légendes et mots-clés, mentions (« Partagez », « © »,
Weight Watchers), doublons et second jeu d'étapes repris d'un premier (on
garde la réécriture, ou l'original s'il est plus complet). Les étapes collées
avec « • » sont découpées, les sous-parties (« Pour la sauce : », « Étape 2 :
Cuisson ») fusionnées en préfixe de l'étape suivante. Une courte étape répétée
entre deux étapes différentes (couvercle d'un Thermomix) est gardée.

`scripts/nettoyer_etapes.py` applique ces règles aux pages enregistrées et
renseigne les portions (Notion) et la durée (cache local) lues dans une ligne
d'info quand elles sont vides. Une recette douteuse n'est jamais modifiée :
elle est listée « à vérifier ».

```bash
E="docker exec -u appuser -w /app -e PYTHONPATH=/app menu-planner python -m scripts.nettoyer_etapes"
$E --dry-run                       # --recette "wok" pour cibler
$E --apply                         # sauvegarde /data/backups/etapes-<date>.json, puis écrit
$E --restaurer /data/backups/etapes-AAAA-MM-JJ-HHMMSS.json
$E --export /data/backups/pages-etapes.json   # copie des pages, pour un test hors ligne
python -m scripts.nettoyer_etapes --depuis pages-etapes.json   # dry-run hors ligne
```

---

## 📶 Hors ligne

L'app est installable (PWA) et enregistre un service worker, **seulement en
contexte sécurisé : HTTPS, ou `localhost` / `127.0.0.1`**. Servie en HTTP
simple sur une autre adresse (IP du réseau local, par exemple), elle marche
normalement mais sans mode hors ligne.

- La **liste partagée** `/courses/<jeton>` est mise en cache à chaque visite :
  sans réseau, elle se recharge depuis le cache avec le dernier état connu, un
  bandeau signale le mode hors ligne, et les coches sont mises en file puis
  envoyées au retour du réseau. Au plus 20 listes sont gardées (les plus
  anciennes sont retirées).
- Les **autres pages** ne sont jamais gardées en cache (elles peuvent être
  privées) : sans réseau, elles affichent une page « Hors ligne », avec un lien
  vers la liste de courses si elle a déjà été partagée.
- Les fichiers statiques (CSS, JS, icônes) sont servis depuis le cache puis
  rafraîchis en arrière-plan ; une seule version de chaque fichier est gardée.

---

## ⚙️ Configuration

### IA (DeepSeek)

Utilisée pour l'import et l'enrichissement des recettes (repli quand la page
n'a pas de données structurées, texte collé, classement). Un seul
fournisseur : DeepSeek (API compatible OpenAI), `DEEPSEEK_API_KEY` + `DEEPSEEK_MODEL`. Chaque appel est retenté sur les
erreurs transitoires (timeout, 429, 5xx). Sans clé, l'import marche encore
pour les sites à données structurées (JSON-LD) ; le reste se saisit à la main.

### Variables d'environnement

| Variable | Défaut | Description |
|---|---|---|
| `NOTION_TOKEN` | — | Token d'intégration Notion |
| `NOTION_DATABASE_ID` | _base du projet_ | ID de la base de recettes Notion |
| `APP_TITLE` | `Menu Planner` | Titre affiché |
| `SECRET_KEY` | _aléatoire_ | Clé de signature des sessions. Si vide, une clé est générée à chaque démarrage et les sessions sont perdues au redémarrage |
| `AUTH_USER` | — | Identifiant de connexion (optionnel) |
| `AUTH_PASSWORD` | — | Mot de passe de connexion (optionnel) |
| `DATABASE_PATH` | `/data/app_recettes.db` | Fichier SQLite |
| `MODE_ESSAI` | — | `1` : [version d'essai](#passer-à-la-20). Bandeau sur chaque page, aucune écriture vers l'extérieur |
| `ECRITURES_EXTERIEURES` | `1` | `0` : coupe les écritures vers Notion et les retours, sans bandeau |
| `ANCIENS_ECRANS` | — | `1` : écrans d'avant la 2.0, le temps de retirer leur code |
| `RECETTEAPP_API_KEY` | — | Clé partagée de l'[API pont](#-api-pont-muscuapp). Vide = API désactivée |
| `RECETTEAPP_PUBLIC_URL` | `https://agonerecettes.duckdns.org` | Adresse publique, pour les liens de l'API pont et le retour du [compte commun](#entrer-avec-mon-compte-pocket-id) |
| `DEEPSEEK_API_KEY` | — | Clé DeepSeek : import/enrichissement des recettes. Vide = pas d'IA |
| `DEEPSEEK_MODEL` | `deepseek-flash` | Modèle DeepSeek |
| `RELAIS_CLE` | — | Clé que le relais (Caddy) joint à chaque visite, cf. [Derrière un relais](#derrière-un-relais-caddy). Vide = clé non exigée |
| `RELAIS_ADRESSES` | — | Adresses du relais, séparées par des virgules (IP, plage, ou `passerelle`). Vide = adresse non exigée |
| `OIDC_EMETTEUR` | — | Adresse du [service de comptes](#entrer-avec-mon-compte-pocket-id), sans `/` final. Vide = pas de bouton |
| `OIDC_CLIENT_ID` | — | Identifiant de l'app, donné par le service. Vide = pas de bouton |
| `OIDC_CLIENT_SECRET` | — | Secret de l'app, donné par le service. Vide = pas de bouton |
| `OIDC_GROUPE` | `recettes` | Groupe exigé pour entrer |
| `OIDC_HOTE` | — | Compose : nom seul du service (sans `https://`), joint par le Caddy de la même machine |
| `RETOURS_URL` | — | Adresse du service de retours. Vide = pas de bouton |
| `RETOURS_CLE` | — | Clé de cette app auprès du service de retours. Vide = pas de bouton |
| `RETOURS_RESEAU` | _réseau vide de l'app_ | Compose : réseau Docker du service de retours |
| `RETOURS_RESEAU_EXISTE` | `false` | Compose : `true` pour rejoindre `RETOURS_RESEAU`, qui doit alors exister |

> 🔒 **Connexion optionnelle** : renseigner `AUTH_USER` **et** `AUTH_PASSWORD`
> active un formulaire de connexion (`/login`). La session dure 30 jours (cookie
> signé avec `SECRET_KEY` : la fixer pour ne pas être déconnecté à chaque
> redémarrage). Restent publics : `/health`, `/static`, `/login`, `/logout`,
> `/compte/entrer`, `/compte/retour`, `/compte/fin` et
> les listes partagées `/courses/<jeton>` (lecture et coches) et les recettes
> partagées `/partage/recette/<jeton>` (lecture). Les deux vides = accès libre.

> **« Déconnecter partout »** (menu, sous « Déconnexion ») ferme toutes les
> sessions, y compris celle en cours, sans changer `SECRET_KEY`. Les listes et
> recettes partagées par lien et l'API pont ne sont pas concernées.

### Passer à la 2.0

La 2.0 range les repas dans un calendrier. Une commande le remplit depuis une base
1.24.0, à lancer sur une **copie** de la base, conteneur démarré ou non :

```bash
docker compose exec app python -m scripts.migrer_v2 --a-blanc   # dit ce qui serait fait
docker compose exec app python -m scripts.migrer_v2
```

`--ignorer-semaine AAAA-MM-JJ` laisse de côté les plannings qui commencent ce
jour. Les anciennes tables sont lues, jamais modifiées ; la base est d'abord
copiée dans `<base>.avant-v2`. Relancée, la commande saute ce qui est déjà repris.

Pour essayer à côté de l'app en service : un autre projet Compose (donc un autre
volume), `NOM_CONTENEUR`, `APP_PORT`, `RECETTEAPP_PUBLIC_URL` et une `SECRET_KEY`
à elle, et `MODE_ESSAI=1`. Les recettes se lisent, mais ne se modifient pas. Les
avis et les repas saisis à l'essai restent dans sa base.

De la 2.0.0 aux versions suivantes, rien à lancer : la base est mise à jour au démarrage et
garde ce qui a été saisi. Ne pas relancer `migrer_v2` sur une copie fraîche, elle
n'aurait pas ces saisies.

### Entrer avec mon compte (Pocket ID)

Un bouton en haut de la page de connexion envoie vers un service de comptes
OpenID Connect ([Pocket ID](https://pocket-id.org)) : on entre avec son
empreinte. Le mot de passe commun reste en dessous. Sans réglage, rien ne change.

Dans le service, créer une app :

| Champ | Valeur |
|---|---|
| Retour | `RECETTEAPP_PUBLIC_URL` + `/compte/retour` |
| Fin de session (« backchannel logout ») | `RECETTEAPP_PUBLIC_URL` + `/compte/fin` |
| PKCE | activé |
| Client public | désactivé |
| Groupe | restreinte à `recettes` |
| Signature | RS256 |

Puis, dans `.env` (adresses fictives) :

```
RECETTEAPP_PUBLIC_URL=https://recettes.example.org
OIDC_EMETTEUR=https://comptes.example.org
OIDC_HOTE=comptes.example.org
OIDC_CLIENT_ID=
OIDC_CLIENT_SECRET=
```

`SECRET_KEY`, `AUTH_USER` et `AUTH_PASSWORD` doivent être remplis, et
`RECETTEAPP_PUBLIC_URL` être l'adresse de cette app : le bouton y mène.

- **Service en panne** : les sessions ouvertes continuent, et la page de connexion
  propose le mot de passe.
- **Retirer un accès** : enlever la personne du groupe, ou fermer ses sessions
  dans le service. Il prévient l'app, qui ferme les sessions de cette personne. Si
  l'app était arrêtée à ce moment-là, toucher « Déconnecter partout ». Les sessions
  ouvertes avec le mot de passe commun ne sont à personne : même remède, après
  avoir changé le mot de passe.
- Lever la restriction de groupe dans Pocket ID efface la liste des groupes : la
  remettre sans les choisir de nouveau ferme les sessions de tout le monde.
- Le bouton mène toujours à l'adresse publique, même depuis l'adresse locale.

### Derrière un relais (Caddy)

Sans réglage, l'app ignore les en-têtes `X-Forwarded-*` : n'importe qui peut
les écrire. Tous les visiteurs ont alors l'adresse du relais, partagent la même
limite d'essais de connexion, et le cookie n'est pas `Secure`. Pour déclarer le
relais, générer une clé (`openssl rand -hex 32`), la mettre dans `RELAIS_CLE`
et la faire joindre par Caddy :

```
reverse_proxy <app>:8020 {
	header_up X-Relais-Cle "<la même clé>"
}
```

- Sans toucher à Caddy : `RELAIS_ADRESSES` (`passerelle` = la passerelle Docker
  de l'app). Moins sûr : tout ce qui passe par cette adresse est cru.
- Les deux remplis : les deux sont exigés.
- Connexion : 5 essais par minute et par adresse, 30 par minute en tout
  (les adresses privées et Tailscale échappent à cette seconde limite). Pendant
  une attaque venue de beaucoup d'adresses, une nouvelle connexion depuis
  Internet peut donc être refusée ; les sessions ouvertes continuent.
- En https par le relais, le cookie devient `Secure`. L'accès direct en http
  reste possible, avec sa propre connexion, par l'adresse IP : sous le même nom
  de domaine, le navigateur garde le cookie `Secure` et refuse celui du http.

Toutes les réponses portent une politique de contenu (CSP), `X-Frame-Options`,
`nosniff` et `Referrer-Policy`.

### Bouton « Faire un retour »

Il apparaît quand `RETOURS_URL` et `RETOURS_CLE` sont remplis. L'app garde le
retour sur son disque (`retours-attente`, à côté de la base) si le service ne
répond pas, et le renvoie toute seule. Service dans Docker sur la même machine :
`RETOURS_RESEAU=retours-recettes`, `RETOURS_RESEAU_EXISTE=true`,
`RETOURS_URL=http://retours:8000`.

### Sécurité des appels sortants

- La clé DeepSeek passe dans l'en-tête `Authorization`, jamais dans l'URL.
- Les pages de recettes ne sont téléchargées que depuis des adresses publiques
  (http/https, IP non privées), avec une taille et une durée limitées. Les
  redirections (3 au plus) sont revalidées à chaque saut.

---

## 🔗 API pont (MuscuApp)

API serveur à serveur pour d'autres applis (MuscuApp) : lister les recettes,
en retrouver une par son nom, en importer une depuis son URL.

**Activation** : poser `RECETTEAPP_API_KEY` dans le `.env` (une longue valeur
aléatoire, par exemple `openssl rand -hex 32`), la même côté MuscuApp, puis
`docker compose up -d`. Sans clé, les routes `/api/pont/...` répondent 404.

**Authentification** : en-tête `X-API-Key: <clé>` (ou
`Authorization: Bearer <clé>`), comparé à temps constant. Clé absente ou
fausse : 401. Ces routes ne demandent pas de session ; la clé n'ouvre rien
d'autre, la connexion habituelle de l'app ne change pas.

Les erreurs ont la forme `{"error": "…"}`. Les liens `url` pointent vers la
fiche publique (`RECETTEAPP_PUBLIC_URL/recette/<id>`, qui demande la
connexion habituelle) ; `source_url` est le site d'origine. `kcal` et
`proteines` sont par portion : valeurs du site si on les a
(`nutrition_source: "source"`), sinon estimées depuis les ingrédients
(`"estimation"`), sinon `null`.

| Méthode | Chemin | Entrée | Sortie |
|---|---|---|---|
| `GET` | `/api/pont/recettes` | — | `{"total", "recettes": [fiche…]}` triées par titre |
| `GET` | `/api/pont/recettes/recherche` | `?q=<nom>` (requis), `&limite=5` (1 à 50) | `{"requete", "resultats": [fiche + "score"…], "meilleur": fiche \| null}` |
| `POST` | `/api/pont/recettes/import` | JSON `{"url": "https://…"}` | `201` fiche + `"cree": true` ; `200` fiche + `"cree": false` si déjà là |
| `GET` | `/api/pont/recettes/{id}` | id Notion (avec ou sans tirets) | détail ; `404` si inconnu |
| `POST` | `/api/pont/recettes/ingredients` | JSON `{"ids": ["…", …]}` (1 à 30) | `{"recettes": [détail…], "inconnus": ["…"]}` |

Une **fiche** : `{"id", "titre", "url", "source_url", "nature", "repas",
"kcal", "proteines", "nutrition_source"}`.

Un **détail** : la fiche, plus `"nombre_portions"` (portions de base de la
recette, 4 par défaut), `"ingredients"` et `"ingredients_source"` (`"cache"`
pour le cache local, `"notion"` pour la copie texte Notion, `null` si aucun).
Chaque ingrédient : `{"nom", "quantite", "unite", "rayon"}`, avec `quantite`
un nombre pour `nombre_portions` (`600`, `1.5`) ou `null` (« sel »),
`unite` une chaîne (`"g"`, `"l"`, `"c. à s."`…) ou `null`, et `rayon` un
rayon de la liste de courses (`"Fruits & légumes"`, `"Viande & poisson"`…,
`"Autre"` par défaut). Les champs vides de Notion ou du cache donnent `""`,
`[]` ou `null`.

**Sous-recettes** : une recette peut en utiliser une autre comme ingrédient
(« Pâte à pizza » dans « Pizza 4 fromages », réglé dans « Modifier »).
`ingredients` est alors **déplié** : les ingrédients de la sous-recette,
mis à l'échelle, remplacent sa ligne et portent `"via"` (`"Pâte à pizza"`,
ou `"Pâte à pizza › Levain"` sur plusieurs niveaux, 3 au plus). Le détail
liste aussi `"sous_recettes"` : `[{"id", "titre", "url", "portions"}]`
(`portions` = portions de la sous-recette pour `nombre_portions`). Sans
sous-recette, la réponse est inchangée, avec `"sous_recettes": []`. Une
sous-recette supprimée, vide ou en boucle reste une ligne simple.

**Fiches fusionnées** : quand deux fiches en double ont été fusionnées,
l'id de la fiche supprimée reste valable. `GET /api/pont/recettes/{id}` et
`/ingredients` renvoient la fiche gardée, avec `"fusion_de": "<id demandé>"`,
et `/recette/<ancien id>` redirige vers la fiche gardée.

**Ingrédients de plusieurs recettes** : un seul appel pour une semaine ; ids
en double fusionnés, ordre de la demande gardé ; les ids inconnus (ou
illisibles, journalisés) sont listés dans `inconnus`. Plus de 30 ids, liste
vide ou ids non texte : 400.

**Recherche** : accents, casse, ponctuation, mots vides (« à la », « de »…),
pluriels simples, petites fautes et ordre des mots ignorés ; suffixe de site
(« - Marmiton ») retiré. Score de 0 à 1 ; `resultats` garde les scores ≥ 0,6,
`meilleur` est le premier résultat si son score est ≥ 0,8.

**Import** : même extraction que la page « Ajouter » (JSON-LD, sinon LLM),
pour Marmiton, 750g, Cuisine AZ et tout site public. Pas de doublon : si une
recette a déjà la même URL source (hôte sans `www.`, chemin sans requête ni
ancre) ou le même titre (mêmes mots), elle est renvoyée avec
`"doublon": "url"` ou `"titre"`. Un champ `avertissement` signale une
création partielle (page créée, mais ingrédients ou image non écrits).
Erreurs : 400 URL invalide, 422 page sans recette lisible, 502 Notion ou
page injoignable.

```bash
CLE=exemple-cle-factice-0123456789abcdef
BASE=https://agonerecettes.duckdns.org

curl -s -H "X-API-Key: $CLE" "$BASE/api/pont/recettes"
curl -s -H "X-API-Key: $CLE" -G "$BASE/api/pont/recettes/recherche" \
     --data-urlencode "q=poulet à la basquaise"
curl -s -H "X-API-Key: $CLE" -H "Content-Type: application/json" \
     -d '{"url": "https://www.marmiton.org/recettes/recette_exemple_12345.aspx"}' \
     "$BASE/api/pont/recettes/import"
curl -s -H "X-API-Key: $CLE" "$BASE/api/pont/recettes/<id>"
curl -s -H "X-API-Key: $CLE" -H "Content-Type: application/json" \
     -d '{"ids": ["<id1>", "<id2>"]}' "$BASE/api/pont/recettes/ingredients"
```

---

## 🏗️ Architecture

```
RecetteApp/
├── app/
│   ├── main.py              # Application FastAPI : middlewares (auth) et routeurs
│   ├── deps.py              # Instances partagées (base, Notion, LLM, templates)
│   ├── ecrans.py            # Anciennes adresses, refus de la version d'essai
│   ├── essai.py             # Version d'essai : verrou des écritures extérieures
│   ├── calendrier_db.py     # SQLite : tables de la 2.0
│   ├── routers/             # Routes HTTP par domaine
│   │   ├── table.py             # Écrans de la 2.0 (lecture)
│   │   ├── table_api.py         # Repas, préparation, avis, foyer (écriture)
│   │   ├── table_courses.py     # Courses par passage, réserve
│   │   ├── corriger.py          # Préciser les fiches
│   │   ├── pages.py             # Accueil, constructeur, historique, /sw.js, /health
│   │   ├── planning.py          # Construction, page planning, changements de repas
│   │   ├── construire.py        # Enregistrer la semaine du constructeur
│   │   ├── partage.py           # Lien public d'une recette
│   │   ├── repas.py             # Déplacer un repas, annuler
│   │   ├── propositions.py      # Repas proposés, « Garder », « Mes habitudes »
│   │   ├── courses.py           # Liste de courses, coches, lien public, articles manuels, placard
│   │   ├── recettes.py          # Livre de recettes, fiche, enrichissement, ajout, import
│   │   ├── cuisine.py           # Mode cuisine
│   │   ├── catalogue.py         # Catalogue JSON du sélecteur
│   │   ├── admin.py             # Page « Données » : export, import, réhydratation
│   │   ├── pont.py              # API pont serveur à serveur (MuscuApp), clé partagée
│   │   ├── compte.py            # Entrer par le compte commun, « Déconnecter partout »
│   │   ├── retours.py           # « Faire un retour »
│   │   └── auth.py              # Connexion / déconnexion
│   ├── services/            # Règles métier, sans HTTP
│   │   ├── calendrier.py        # Repas par date : lire, modifier sous verrou, annuler
│   │   ├── semaine.py           # Préparer la suite, restes, « Autre »
│   │   ├── periodes.py          # D'une course à l'autre : jours de repas et de courses
│   │   ├── brouillon.py         # semaine en préparation : garder, valider, jeter
│   │   ├── provenance.py        # pour quel plat on achète un article
│   │   ├── historique.py        # semaines passées
│   │   ├── changer.py           # « Autre », pour un plat ou plusieurs
│   │   ├── moteur_semaine.py    # Choix des plats (fonctions pures)
│   │   ├── fiches_plats.py      # Ce que le moteur sait d'une recette
│   │   ├── saisons.py           # Mois où un plat est de saison
│   │   ├── corrections.py       # Précisions apportées aux fiches, sans toucher à Notion
│   │   ├── aliments.py          # Groupes d'aliments, durée de garde, protéines sûres
│   │   ├── passages.py          # Courses par passage au magasin
│   │   ├── articles.py          # Un nom par article, libellés, basiques
│   │   ├── listes.py            # Basiques demandés, listes de la 2.0.0
│   │   ├── reserve.py           # Articles qu'on veut toujours avoir
│   │   ├── avis.py, foyer.py    # Avis par personne ; personnes et habitudes
│   │   ├── migration_v2.py      # Reprise d'une base 1.24.0
│   │   ├── vues_*.py            # Ce qu'affichent les écrans
│   │   ├── planning.py          # Construction et modification des plannings
│   │   ├── accueil.py           # Repas du jour
│   │   ├── semaines.py          # Semaines voisines, jours libres, recouvrement
│   │   ├── repas_deplacer.py    # Déplacer, retirer, annuler
│   │   ├── conflits.py          # Repas changé ailleurs depuis l'ouverture de la page
│   │   ├── courses_lignes.py    # Un ingrédient, plusieurs unités : une ligne
│   │   ├── partage_recette.py   # Jetons des recettes partagées
│   │   ├── corbeille.py         # Suppression annulable d'une recette
│   │   ├── courses_repas.py     # Repas sans recette, repas passés, article à compléter
│   │   ├── restes.py            # Restes liés à leur repas d'origine
│   │   ├── profils.py           # Profil d'un plat (base, légume, simple…) et noms libres
│   │   ├── habitudes.py         # Plats qui reviennent, réglages du foyer
│   │   ├── propositions.py      # Règles des propositions (fonction pure)
│   │   ├── propositions_semaine.py  # Propositions d'une semaine réelle, « Garder »
│   │   ├── creations.py         # Briques et repas libres
│   │   ├── shopping.py          # Calcul de la liste, coches, masques
│   │   ├── courses_partage.py   # Jeton du lien public de la liste
│   │   ├── placard.py           # Toujours à la maison
│   │   ├── sessions.py          # Sessions ouvertes, coupures
│   │   ├── retours_envoi.py     # Envoi des retours, file d'attente (composant commun, copié tel quel)
│   │   ├── recettes.py          # Recettes : détail, étapes, import
│   │   ├── enrichissement.py    # Enrichissement d'une recette par le LLM
│   │   ├── nutrition_week.py    # Nutrition de la semaine
│   │   ├── pont.py              # API pont : fiches, recherche tolérante, import idempotent
│   │   ├── pont_ingredients.py  # API pont : ingrédients d'une ou plusieurs recettes
│   │   ├── sous_recettes.py     # Sous-recettes : dépliage, mise à l'échelle, boucles
│   │   └── backup.py            # Export, import, réhydratation
│   ├── relais.py            # Vraie adresse et https transmis par le relais déclaré
│   ├── entetes.py           # En-têtes de sécurité, cookie Secure
│   ├── oidc.py              # Compte commun : OpenID Connect, code + PKCE
│   ├── config.py            # Variables d'env, taxonomie (Nature, Repas, Base, Tag)
│   ├── notion_client.py     # API Notion (lecture/écriture des recettes)
│   ├── llm_client.py        # Client LLM (DeepSeek) + extraction de pages
│   ├── database.py          # SQLite : plannings, cache des recettes, préférences
│   ├── categories.py        # Rayon de magasin d'un ingrédient
│   ├── text_utils.py        # Parsing et fusion des ingrédients, nettoyage des titres
│   ├── nutrition.py         # Estimation nutritionnelle
│   ├── templates/           # Pages Jinja2
│   │   ├── base.html            # Layout commun
│   │   ├── accueil.html         # Accueil : repas du jour
│   │   ├── index.html           # Constructeur de semaine
│   │   ├── planning.html        # Planning + liste de courses
│   │   ├── habitudes.html       # « Mes habitudes »
│   │   ├── courses_public.html  # Liste partagée (coches)
│   │   ├── cuisine.html         # Mode cuisine
│   │   ├── historique.html      # Brouillons et semaines validées
│   │   ├── recettes.html        # Livre de recettes
│   │   ├── recette_detail.html  # Fiche recette
│   │   ├── enrichir.html        # Enrichissement d'une recette
│   │   ├── ajouter.html         # Ajout de recette
│   │   ├── admin.html           # Page « Données »
│   │   ├── login.html           # Connexion
│   │   ├── table/               # Écrans de la 2.0
│   │   └── partials/            # Morceaux partagés (grille, repas, liste de courses, modales)
│   └── static/
│       ├── style.css            # Styles communs
│       ├── css/                 # Styles par page
│       ├── js/                  # Scripts par page ; common.js = utilitaires partagés
│       ├── sw.js                # Service worker (hors ligne)
│       ├── offline.html         # Page de secours hors ligne
│       └── manifest.json        # PWA, avec les icônes
├── scripts/                 # Tests (tester.py), sauvegarde (backup.py) et scripts ponctuels (migration Notion, briques, portions)
├── tests/                   # pytest (Notion et LLM simulés)
│   └── e2e/                 # Parcours Playwright (faux Notion, pytest -m e2e)
├── docker-compose.yml       # App
├── Dockerfile
├── pyproject.toml           # Config pytest et ruff
├── requirements.txt
└── requirements-dev.txt
```

### Cycle d'une semaine

```
1. Présences et jours de courses → calendrier_repas, calendrier_passages
2. moteur_semaine (fonctions pures) choisit les plats ; semaine les enregistre
3. Chaque écriture passe par calendrier.modifier : un verrou, un retour en
   arrière possible, puis passages.recalculer met les listes à jour
4. Les pages (GET) ne font que lire ; table.js envoie un geste et relit la page
```

Les écrans d'avant la 2.0 (`/planifier`, `/planning/{id}`…) mènent aux nouveaux.
Leur code reste derrière `ANCIENS_ECRANS`, avant d'être retiré.

### Import d'une recette

```
1. URL → téléchargement sécurisé de la page
2. Données JSON-LD (schema.org/Recipe) si présentes, sinon texte visible → LLM
3. Classification (type, base, tags) : LLM + heuristique par mots-clés
4. Formulaire pré-rempli et éditable
5. Validation → page Notion + cache local des ingrédients
```

---

## 🔌 Base Notion attendue

| Propriété | Type | Description |
|---|---|---|
| `Nom` | Title | Nom de la recette |
| `URL` | URL | Lien vers la recette d'origine |
| `Nature` | Select | `Recette` (défaut) ou `Ingrédient` (brique) |
| `Repas` | Multi-select | Cours du repas : Plat, Entrée, Dessert… |
| `Base` | Multi-select | Ingrédient principal : Viande, Poisson, Œuf, Légume, Féculent, Végé |
| `Tag` | Multi-select | Attributs libres |
| `Moment` | Select | Midi, Soir, Les deux (créé automatiquement) |
| `État` | Status | À essayer, Réussie… |
| `Note` | Select | ⭐ à ⭐⭐⭐⭐⭐ |
| `Portions` | Number | Nombre de portions de la recette |
| `Ingrédients` | Rich text | Ingrédients (créé automatiquement) |

Les valeurs autorisées sont dans `app/config.py` et doivent correspondre aux
options de la base. `Ingrédients` et `Moment` sont créés au démarrage s'ils
manquent ; une propriété absente donne une valeur vide sans bloquer l'app.

---

## 📊 Stockage local (SQLite)

- **`calendrier_repas`** : un repas par date et par moment
- **`calendrier_passages`** : un passage au magasin, sa liste, ses coches et son lien
- **`calendrier_avis`** : l'avis d'une personne sur un plat
- **`calendrier_corrections`** : les précisions apportées à une fiche
- **`calendrier_migration`** : ce que `migrer_v2` a fait de chaque ancien planning
- **`planning_history`**, **`planning_recipes`** : plannings d'avant la 2.0, gardés
  et plus modifiés
- **`enriched_recipes`** : cache des ingrédients, portions et nutrition par recette
- **`app_prefs`** : réglages du foyer : personnes, semaine habituelle, réserve, placard ; recettes
  partagées, dernières suppressions
- **`cu_produits`**, **`cu_commandes`**, **`cu_correspondances`** : données de
  l'ancienne automatisation Courses U, retirée en 1.24.0. L'app ne s'en sert plus ;
  elles restent en base et dans les sauvegardes
- **`coupures`** : date du dernier « Déconnecter partout » ; absente des sauvegardes

---

## 📝 Licence

Projet personnel — Tristabeau © 2024
