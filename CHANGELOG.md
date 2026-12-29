# Journal des versions

Les versions d'avant la 1.23.0 sont décrites dans leurs PR.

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
