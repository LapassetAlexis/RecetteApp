# Journal des versions

Les versions d'avant la 1.23.0 sont décrites dans leurs PR.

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
