# Journal des versions

Les versions d'avant la 1.23.0 sont décrites dans leurs PR.

## 2.5.3

- **Historique plus lisible** : une semaine par carte, de la plus récente à la plus
  ancienne, avec les jours en colonnes sur tablette large et ordinateur. Au téléphone,
  chaque semaine se déplie.
- Chaque semaine a un titre court et un résumé : plats faits, pas faits, avis. Un plat
  pas fait est barré, sans répéter « Pas fait ».
- Un avis n'est signé que si plusieurs personnes en donnent. « Personne 1 » est le nom
  par défaut du foyer : l'historique propose alors de mettre les vrais noms.
- **Très grands écrans** : Repas, la proposition, l'historique et le livre prennent la
  place ; le menu reste près du contenu. Réglages n'a plus de trous entre les cartes.

## 2.5.2

- Courses : ouvrir « ⋯ » n'écrase plus l'article ; les boutons s'affichent dessous.
  Une longue quantité ne serre plus le nom.
- Courses : chaque article dit pour quel plat il est, et quel jour.
- Courses : « Je l'ai déjà » ne fait plus descendre d'un coup tous les articles cochés
  dans « Déjà pris » ; ils restent à leur place, barrés.

## 2.5.1

- **Choisir** est sur chaque repas, à côté de « Autre » : un plat du livre, ou un nom
  écrit à la main. Avant, il fallait passer par le nom du plat.

## 2.5.0

- **Brouillon** : une semaine proposée reste en brouillon, hors des courses, jusqu'à
  « Ça nous va ». On peut la garder, la reprendre depuis l'accueil, ou la jeter.
  Une semaine déjà validée peut repasser en brouillon.
- **Historique** : les semaines passées, avec les avis donnés (Repas, puis Historique).

## 2.4.0

- **Glisser un plat** sur un autre repas : il s'y déplace, ou les deux s'échangent.
  Au doigt, appui long d'abord. Ses restes le suivent quand c'est possible.
- **Étirer un plat** sur un autre repas, avec sa poignée ou « Le manger aussi » dans
  sa fiche : cuisiné une seule fois, acheté pour les deux, deux jours d'écart au plus.
- **✕** retire un plat. Annulable.
- **Changer plusieurs plats** : on les coche, et l'app les remplace ensemble en
  gardant la semaine équilibrée. Annulable.
- La grille prend toute la largeur quand il y a moins de sept jours.

## 2.3.0

- **Courses pour le lendemain.** On prépare les repas du lendemain des courses
  jusqu'au jour des suivantes, compris. Une case permet de prévoir aussi le jour même.
- La liste suit la même règle : le repas du soir d'un jour de courses est acheté
  au passage d'avant, sauf le frais qui ne tiendrait pas.
- Un plat dont le frais ne tient pas depuis les courses n'est plus proposé, sauf si
  le livre est trop court. Le saumon « en cubes » et les tomates en boîte sont bien classés.
- Des courses prévues la veille et pas faites glissent au jour choisi, avec leurs ajouts.

## 2.2.0

- **D'une course à l'autre** : on prépare les repas du jour des courses à la veille
  des suivantes, avec une seule liste. Les deux dates se choisissent en premier.
  L'équilibre compte aussi les jours déjà prévus juste avant.
- **Compteur − / +** à la place des pastilles pour dire combien on est à table. « Combien à table ? » permet encore de préciser qui.

## 2.1.0

- **Saison.** Un plat dont le légume principal n'est pas de saison n'est plus
  proposé. Surgelé ou en boîte, il reste permis si la fiche le dit.
- **Plats de reste.** « Du reste de… » n'est proposé que dans les deux jours après
  le plat d'origine.
- **Midi d'une seule personne** : rien au four, 20 minutes et 8 ingrédients au plus.
- **Légumes secs** : l'app essaie vraiment d'atteindre deux repas, sans toucher à
  la règle des soirs rapides.
- **Courses regroupées** : un seul article pour les oignons, les œufs ou les
  bouillons, des libellés nettoyés (« Unité… », « Quelques brins de… »).
- **« À vérifier chez toi »** : huile, farine, épices et autres basiques sont
  repliés sous la liste. « Il m'en faut » les y met.
- **Rayons** : les surgelés sont tous au rayon surgelés, et moins d'articles
  tombent dans « Autre ».
- **« Autre »** répond plus vite : le carnet et les fiches sont préparés au démarrage.
- **Préciser les fiches** (`/corriger`) : une question à la fois quand les
  protéines sont « à vérifier ». La réponse reste dans l'app, Notion ne change pas.
- **Portion de chacun** (Réglages) : de la moitié au double. Elle compte pour les
  quantités à acheter et les protéines de chaque personne.
- Données : une base 2.0.0 est mise à jour au démarrage, sans commande. Repas,
  avis, coches, réserve et liens partagés sont gardés.

## 2.0.0

L'app part du calendrier, plus d'un « planning » à valider. Quatre entrées :
Aujourd'hui, Repas, Courses, Recettes.

- **Repas aux vraies dates.** Un repas est une date et un moment. Plus de
  brouillon ni de validation : ce qui est affiché est prévu.
- **Préparer la suite** en trois écrans : noter les plats passés, dire qui est là
  et quand on fait les courses, relire la proposition.
- **Proposition de la semaine** : soirs rapides, gros plat du dimanche dont le
  reste va au lundi ou au mardi midi, un même plat pour les midis de jeudi et
  vendredi, légumes, poisson, légumes secs et protéines.
- **« Autre »** change un seul plat et garde la semaine équilibrée. Annulable.
- **Courses par passage** : autant de jours qu'on veut, deux par défaut. Le sec
  part au premier passage, le frais attend. Ce qui est acheté n'est pas racheté.
- **Réserve** : « Il en reste » ou « En rade », sans compter les stocks.
- **Avis en un geste**, par personne : J'adore, Ça va, Pas pour moi, Pas fait.
- **Protéines** : par repas et pour la semaine. Un chiffre douteux devient
  « à vérifier ».
- **Version d'essai** : `MODE_ESSAI=1` affiche un bandeau et coupe toute écriture
  vers Notion et le service de retours.
- Données : `python -m scripts.migrer_v2` remplit le calendrier depuis les anciens
  plannings. Il les lit sans les modifier, et peut être relancé.
- Les anciennes adresses mènent aux nouveaux écrans. L'API pont, `/recette/{id}`
  et `/recette/{id}/cuisine` ne changent pas.

## 1.24.0

- L'automatisation Courses U est retirée : page « Courses U », lien du menu,
  bouton de la liste de courses, remplissage du panier.
- La liste de courses ne change pas : rayons, coches, ajouts à la main, placard,
  partage, copie, impression. Sur téléphone, l'onglet « Courses » y mène toujours.
- L'ancienne adresse `/coursesu` ouvre la liste de courses.
- Rien n'est effacé en base : les tables `cu_produits`, `cu_commandes` et
  `cu_correspondances` restent, dans les sauvegardes aussi.
- `COURSESU_MCP_URL` et `COURSESU_MCP_TOKEN` ne servent plus. L'app les ignore
  si elles sont encore là.

## 1.23.0

- Planifier : toucher le nom d'un plat, proposé ou déjà choisi, ouvre sa recette
  (photo, temps, protéines, ingrédients, étapes) par-dessus la grille. Quand une
  idée compte plusieurs plats, chaque nom ouvre le sien. ✕, Échap ou le bouton
  Retour ramènent à la grille, sans rien perdre.
- Depuis ce détail, on peut garder l'idée ou en demander une autre.
- Toucher le nom ne change plus de plat : « Autre », « Choisir… » ou le menu
  « ⋯ » (« Changer le plat… ») s'en chargent.
- Page de la semaine : même détail pour les idées des cases vides.
- Aujourd'hui et page de la semaine : les noms qui mènent à une recette sont
  soulignés.
