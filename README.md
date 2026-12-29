# 🍽️ Menu Planner

Planificateur de repas de la semaine, branché sur une base de recettes Notion.
On compose la semaine à la main, l'app en tire une liste de courses fusionnée
et rangée par rayon, qu'on peut partager par lien. Un LLM sert seulement à
importer et enrichir les recettes (lecture d'une page ou d'un texte collé) ;
il ne choisit pas les repas.

**Fonctionnalités :**
- 🍽️ Accueil : les repas du jour dès l'ouverture, « Cuisiner » en un geste, demain, courses et semaine à valider
- 📅 Constructeur manuel : grille midi/soir sur la période choisie, nombre de personnes par repas, midis groupés (même couleur = même plat cuisiné une fois)
- 💡 Cases vides : un repas complet proposé d'après les habitudes du foyer, à garder ou à changer ; 🥣 soupe et 🍱 restes du midi le soir
- 📝 Brouillons : plusieurs semaines en préparation en parallèle, réouvrables et modifiables jusqu'à validation
- 🧱 Briques (steak, riz, œuf…) et ➕ repas libres, créés à la volée depuis le planning
- 🥗 Accompagnements multiples par repas
- 🛒 Liste de courses calculée depuis les ingrédients enregistrés : quantités mises à l'échelle, fusionnées, groupées par rayon, cases à cocher, articles ajoutés à la main, articles masqués et placard
- 🔗 Partage de la liste par lien public, sans connexion : on y coche les articles, synchronisés avec la page planning
- 👨‍🍳 Mode cuisine : une recette en plein écran, étape par étape, avec minuteurs communs à toutes les recettes
- 💾 Page « Données » (`/admin`) : export, import et réhydratation ; sauvegarde périodique en cron
- 📶 Hors ligne : la liste partagée reste consultable et cochable sans réseau
- 📊 Estimation nutritionnelle de la semaine et par recette
- 📚 Historique des semaines validées, aperçu au survol, « Refaire » une semaine
- 📖 Livre de recettes Notion : filtres, notation ⭐, fiche détail avec portions ajustables, lien public révocable, impression, suppression annulable
- 🔗 Import de recette depuis une URL, un texte collé ou une saisie manuelle
- 🔒 Connexion optionnelle par session (formulaire de login), « Déconnecter partout »
- 💬 Bouton « Faire un retour » optionnel : un mot, une capture, des photos, envoyés au service de retours
- 📱 Installable (PWA)

---

## 🚀 Démarrage rapide (Docker)

### Prérequis

- Docker et Docker Compose
- Une intégration Notion ayant accès à la base de recettes
- Pour l'import de recettes (et Courses U) : une clé API DeepSeek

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

### Accueil (`/`)

Le repas de midi puis celui du soir (le soir seul en tête à partir de 15 h),
**🍳 Cuisiner**, **Changer ce repas**, demain, les courses restantes, la semaine
suivante ou celle qui reste à valider, et les recettes en cours sur le téléphone.

### 1. Construire la semaine (`/planifier`)

1. Choisir la période (**Du** / **Au**). L'app propose le premier jour pas
   encore prévu et les convives habituels de chaque jour ; elle prévient si la
   période recouvre une semaine déjà validée.
2. Dans chaque case midi/soir, **+ choisir un repas** ouvre le sélecteur de
   recettes (recherche par nom, filtres par nature et base, **💪 Protéines** : 25 g
   par part ou plus). Chaque résultat affiche ses protéines par part. **+ accompagnement** ajoute
   un ou plusieurs accompagnements. **⋯ → ➕ Ajouter un plat** met plusieurs plats
   principaux sur le même repas (deux pizzas, ou deux fois la même recette).
   Les convives du repas se répartissent sur les plats : convives ÷ plats,
   arrondi au supérieur (5 convives, 2 pizzas → 3 + 3), réglable plat par plat
   avec la pastille **👤**.
3. Régler le nombre de personnes de chaque repas (0 = absent, la case est ignorée).
4. Les midis d'un même groupe (G1, G2…, même couleur) partagent le plat du
   premier midi rempli : on cuisine une fois pour plusieurs jours.
5. **Le soir en deux temps** : **+ soupe** pose une soupe avant le plat (**⋯ → 🥣
   Choisir la soupe…** pour une autre). **⋯ → 🍱 Restes → ce soir** ou **→ midi
   suivant** prévoit les restes d'un repas : pas de second plat dans les courses,
   les quantités du repas d'origine augmentent. Le nom des restes suit ce repas.
6. **Cases vides** : l'app y propose un repas complet (💡, protéines par part).
   **✓ Garder** le pose dans la grille, **↻ Autre** passe au suivant,
   **Choisir…** ouvre le sélecteur, **✓ Tout garder** remplit la semaine ;
   **Annuler** revient en arrière. Rien n'est enregistré avant l'étape suivante.
7. **Voir une recette** : toucher le nom d'un plat, proposé ou choisi, ouvre son
   détail par-dessus la grille (photo, temps, protéines, ingrédients, étapes).
   ✕, Échap ou le bouton Retour ramènent à la grille, inchangée. Pour changer de
   plat : **↻ Autre**, **Choisir…** ou **⋯ → ↻ Changer le plat…**.
8. Finir avec :
   - **Relire et valider** : ouvre la page du planning, où l'on valide ;
   - **Finir plus tard** : garde un brouillon, rappelé sur l'accueil, dans la
     page Semaine et ici.

**⚙️ Habitudes** (`/habitudes`) liste les plats où l'app pioche : ceux des
semaines validées (au moins deux fois, « Soupe » et « Restes » en texte libre
compris) et quelques assemblages de départ. On y ajoute un plat, on règle ses
accompagnements, on en écarte un, on coupe la soupe ou les restes.

**Ce que l'app propose** (règles et barème en tête de `app/services/propositions.py`) :
- jamais deux fois le même plat, ni deux du même genre (deux tartes, deux plats
  de pâtes), ni la même base qu'au repas voisin ; des plats de saison ;
- environ un soir sur deux et un ou deux midis : des recettes **à essayer**, c'est-à-dire
  à l'état « À essayer », avec le moment « Soir » ou « Midi », et jamais faites ;
- les soirs suivants : restes d'un midi (deux par semaine) et habitudes ;
- un midi de plusieurs jours : un plat qui se cuisine en quantité ;
- à choix comparable, le plat le plus protéiné ; d'une semaine à l'autre, d'autres plats ;
- une soupe devant les petits plats du soir seulement, en automne et en hiver.

### 2. Ajuster le planning (`/planning/{id}`)

- **💡 Cases vides** : mêmes propositions que dans le constructeur, pour les jours
  à venir, et le nom d'un plat ouvre sa recette. **✓ Garder** enregistre le repas et met à jour les courses ;
  **↶ Annuler** le retire.
- **⋯ → 🥣 Ajouter une soupe** avant le plat du soir.
- **↻ Changer** un repas pour une autre recette.
- **⋯ → ⇄ Déplacer ce repas** vers un autre créneau (les deux repas s'échangent
  s'il est pris) ; **✕ Retirer ce repas**. Chaque modification propose
  **Annuler** ; elle est refusée si la semaine a changé entre-temps.
- **Même semaine ouverte sur deux appareils** : si le repas a changé ailleurs
  depuis l'ouverture de la page, rien n'est écrasé. L'app montre ce qui a changé
  et propose de garder l'autre version ou d'enregistrer quand même. Dans le
  constructeur, la grille en cours reste à l'écran.
- **‹ semaine d'avant · semaine d'après ›** en haut, sans quitter la vue.
- **➕ accompagnement** / **✕** pour composer les accompagnements.
- **⋯ → ＋ Ajouter un plat**, **👤 Parts par plat…**, **✕ Retirer** : plusieurs
  plats sur un repas ; la liste de courses, la nutrition et **🍳 Cuisiner…**
  (choix du plat) tiennent compte de chacun.
- **➕ Repas libre** : un plat qui n'existe pas encore en base (nom + quelques
  ingrédients), créé dans Notion et placé dans la case.
- **➕ Nouvelle brique** : un composant simple (steak, riz…) réutilisable, placé
  en plat ou en accompagnement.
- **🍲 Enrichir ma semaine** : extrait les ingrédients manquants des recettes de
  la semaine.
- **📋 Copier le menu**, **🖨️** imprimer, **📊 Nutrition** pour l'estimation.
- **✅ Valider la semaine** : le brouillon rejoint l'historique.

### 3. Liste de courses

- **🛒 Générer la liste de courses** : calcul à partir des ingrédients déjà
  enregistrés pour chaque recette (pas d'appel LLM), mis à l'échelle du nombre
  de personnes, fusionnés par nom et unité, groupés par rayon. Les recettes
  sans ingrédients sont signalées : il faut d'abord les enrichir.
- Un ingrédient demandé dans des unités différentes tient sur une ligne
  (« Tomates 3 + 150 g »), sans conversion. Ce qui s'achète à la pièce est
  arrondi au-dessus (2,25 œufs → 3).
- Les cases cochées sont enregistrées côté serveur, article par article ; sans
  réseau, elles sont mises en file et envoyées au retour de la connexion. Les
  coches faites ailleurs (lien public) arrivent toutes les 20 s, sans recharger.
- **↻** régénère la liste ; si des articles sont cochés, l'app demande
  confirmation (leurs coches sont perdues, sauf celles des articles manuels).
- **Articles ajoutés à la main** (« 2 l jus d'orange », « Papier toilette
  (x6) ») : ils rejoignent la liste dans leur rayon, qu'on peut changer dans le
  menu **⋯** ; **✕ Retirer de la liste** les enlève. Un nom sans lettre est refusé.
- **Je l'ai déjà** masque un article pour cette semaine ; **🏠 Toujours à la
  maison** le range dans le placard, un réglage du foyer qui le masque dans
  toutes les listes. Les articles masqués restent listés sous **Masqués**, d'où
  on les restaure (ou on les retire du placard). **🏠 Placard (n)** liste tout
  le placard et permet d'en retirer un article sans passer par un planning.
- Un article coché reste à sa place, barré ; **Ranger les pris** le descend sous
  **Déjà pris** (fait aussi au rechargement).
- **Repas sans recette** (« Côte de porc ») : une ligne à cocher par nom.
- Un article déjà pris dont il faut davantage après un changement de repas
  redevient à prendre, pour la différence (« en plus, 6 déjà pris »).
- Semaine en cours : ce qui ne sert qu'à des repas passés est mis à part, pas compté.
- Chaque article indique les recettes qui l'utilisent (🍽).
- **📋 Copier** copie les articles non cochés.

### 4. Courses partagées (`/courses/<jeton>`)

**🔗 Partager la liste** crée un lien public, ouvert sans connexion (possible
dès que la liste a un article, même ajouté à la main). Le jeton ne donne accès
qu'à cette liste et ne permet que de cocher (120 coches par minute au plus).
**Révoquer le lien** le désactive : il répond 404, la page publique ouverte
affiche « Ce lien n'est plus valide », oublie ses coches en attente, et le
service worker le retire de son cache. Partager à nouveau crée un autre lien.

- articles restants groupés par rayon, articles cochés repliés sous
  **Déjà pris** (on peut les décocher) ;
- coches partagées avec la page planning, dans les deux sens : la page
  publique se met à jour toutes les 20 s quand l'onglet est visible ;
- **📋 Copier** la liste restante.

Sans réseau, la page reste utilisable (voir la section Hors ligne).

### 5. Mode cuisine (`/recette/{id}/cuisine`)

Depuis une fiche recette, **👨‍🍳 Mode cuisine** ouvre la recette en plein
écran, au nombre de portions choisi sur la fiche : ingrédients cochables,
étapes une à une (boutons, balayage ou flèches du clavier), écran maintenu
allumé, et minuteurs proposés pour les durées lues dans le texte (« 20 min »,
« 1 h 30 »). Les quantités citées par l'étape sont rappelées dessous. Depuis un
repas, **Avec : Riz ›** ouvre le reste du repas pour le même nombre de personnes.
Les minuteurs continuent d'une page à l'autre, et on reprend où on en était
pendant 12 h sur le même appareil.

### 6. Historique (`/historique`)

Brouillons en cours et semaines validées, avec aperçu au survol.
**🔁 Refaire** recopie une semaine en nouveau brouillon ; **🗑️ Supprimer**
efface un planning.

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

### 9. Courses U (`/coursesu`)

Remplit le panier du drive Courses U à partir d'une liste, par le serveur MCP
[magasins-u-mcp-server](https://github.com/Cohozen/magasins-u-mcp-server) qui
tourne sur le réseau local (vrai navigateur, connexion faite à la main par
noVNC, 3 à 8 s entre deux requêtes au site). RecetteApp ne connaît ni
identifiant ni mot de passe, ne passe aucune commande et ne réserve aucun
créneau.

1. **Importer l'historique** : achats récents et lignes des commandes pas
   encore lues (quantité tirée du badge « Qté : n »). Par produit : EAN,
   libellé, marque, format, rayon, fréquence et dernier achat.
2. **Coller la liste** : un article par ligne, quantité optionnelle
   (« 2 lait », « lait x2 », « Carotte (6) », « Brocolis (150 g) »,
   « Concentré de tomates (2 boîte) »). La liste du planning se colle telle
   quelle : titres de rayon (« — Fruits & légumes — », lignes finissant par
   « : ») ignorés, le rayon restant affiché ; repas sans ingrédients
   (« Soupe (dimanche soir) », lignes sous « Repas … ») mis à part, jamais
   cherchés.
3. **Trouver les produits** : article déjà connu → produit retenu la dernière
   fois (« Repris »). Sinon : produits déjà achetés qui ressemblent (le nom
   principal de l'article doit être celui du produit : « Poivron rouge » ne
   donne pas « Oignon rouge », « Tomates » pas « Purée de tomates »), puis
   recherche Courses U ; l'IA (DeepSeek) choisit seulement si elle est sûre,
   sinon la ligne reste « À choisir ». Un équivalent en promo (même rayon fin,
   format proche, au moins 15 % moins cher au kg / L une fois l'offre
   décodée : « 20% EN € », « 2+1 OFFERT », « -80% SUR LE 2ÈME »…) est proposé
   (« Promo plus intéressante »).
4. **Valider** : changer le produit, la quantité, décocher une ligne. Les
   choix sont retenus pour la prochaine fois. La liste déroulante va du moins
   cher au plus cher au kg / L (puis à la pièce, puis sans prix unitaire),
   prix au kg affiché, ★ pour un produit déjà acheté. La quantité suit le
   conditionnement du produit choisi, arrondie au supérieur, avec le calcul
   affiché (« 6 carotte ≈ 900 g → 1 × 2 kg ») : poids moyen par pièce des
   fruits et légumes courants (`POIDS_PIECE` dans `coursesu_liste.py`),
   contenance lue dans le format ou déduite du prix et du prix au kg.
5. **Remplir le panier** : seules les lignes cochées avec un produit sont
   ajoutées (en plus de ce que contient déjà le panier), puis le panier réel
   est relu : compte rendu des ajouts et des échecs (indisponible, quantité
   limitée). Le créneau et la validation se font sur coursesu.com.
   Un remplissage interrompu puis relancé dans les 3 jours n'ajoute que ce qui
   manque, d'après le panier réel.

Session Courses U expirée : la page l'indique avec le lien noVNC local où se
reconnecter ; rien ne se reconnecte tout seul.

## 💾 Données (`/admin`)

Les recettes vivent dans Notion, mais les plannings, listes de courses,
ingrédients structurés et réglages du foyer n'existent que dans la base SQLite
du volume `/data`. La page **Données** (lien en pied de page, protégée par la
connexion quand elle est active) permet de :

- **Exporter** toute la base locale, correspondances Courses U comprises, dans
  un fichier JSON ;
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
n'a pas de données structurées, texte collé, classement) et pour choisir un
produit Courses U. Un seul fournisseur : DeepSeek (API compatible OpenAI),
`DEEPSEEK_API_KEY` + `DEEPSEEK_MODEL`. Chaque appel est retenté sur les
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
| `RECETTEAPP_API_KEY` | — | Clé partagée de l'[API pont](#-api-pont-muscuapp). Vide = API désactivée |
| `RECETTEAPP_PUBLIC_URL` | `https://agonerecettes.duckdns.org` | Adresse publique, pour les liens de l'API pont et le retour du [compte commun](#entrer-avec-mon-compte-pocket-id) |
| `COURSESU_MCP_URL` | — | Adresse locale du serveur MCP Courses U (`http://<ip>:<port>/mcp`). Vide = page `/coursesu` inactive |
| `COURSESU_MCP_TOKEN` | — | Jeton du serveur MCP Courses U (son `MCP_TOKEN`) |
| `DEEPSEEK_API_KEY` | — | Clé DeepSeek : import/enrichissement des recettes et choix d'un produit Courses U. Vide = pas d'IA |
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
│   ├── routers/             # Routes HTTP par domaine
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
│   │   ├── coursesu.py          # Courses U : liste préparée, recherche, remplissage du panier
│   │   ├── pont.py              # API pont serveur à serveur (MuscuApp), clé partagée
│   │   ├── compte.py            # Entrer par le compte commun, « Déconnecter partout »
│   │   ├── retours.py           # « Faire un retour »
│   │   └── auth.py              # Connexion / déconnexion
│   ├── services/            # Règles métier, sans HTTP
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
│   │   ├── coursesu*.py         # Courses U : client MCP, liste, historique, remplissage du panier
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
1. Constructeur (/planifier) : la grille est envoyée en JSON à POST /construire
2. Sauvegarde d'un BROUILLON en SQLite (planning_history, valide=0)
   + grille d'origine dans data_json["builder"] pour la réouverture
3. Page planning : changements de repas, accompagnements, briques, repas libres
4. Liste de courses : ingrédients du cache local (enriched_recipes),
   mis à l'échelle, fusionnés, rangés par rayon → data_json["liste_courses"]
5. Validation → la semaine rejoint l'historique
```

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

- **`planning_history`** : plannings (brouillons et semaines validées) ; le
  détail (repas, liste de courses, cases cochées, jeton de partage) est dans `data_json`
- **`planning_recipes`** : recettes utilisées par chaque planning
- **`enriched_recipes`** : cache des ingrédients, portions et nutrition par recette
- **`app_prefs`** : réglages du foyer, dont le placard ; recettes
  partagées, dernières suppressions, remplissage Courses U en cours
- **`coupures`** : date du dernier « Déconnecter partout » ; absente des sauvegardes

---

## 📝 Licence

Projet personnel — Tristabeau © 2024
