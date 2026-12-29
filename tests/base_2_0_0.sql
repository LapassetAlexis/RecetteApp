-- Base 2.0.0 fabriquée avec la 2.0.0 elle-même (commit e5938b5), par l'API, un soir
-- de janvier 2027 inventé. Livres : tests/livre_v2.py et tests/livre_brouillon.py.
BEGIN TRANSACTION;
CREATE TABLE app_prefs (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data_json TEXT NOT NULL
                );
INSERT INTO "app_prefs" VALUES(1,'{"foyer": {"personnes": [{"id": "p1", "nom": "Camille", "sub": ""}, {"id": "p2", "nom": "Sacha", "sub": ""}], "semaine": {"0:midi": ["p1", "p2"], "0:soir": ["p1", "p2"], "1:midi": ["p1", "p2"], "1:soir": ["p1", "p2"], "2:midi": ["p1", "p2"], "2:soir": ["p1", "p2"], "3:midi": ["p1", "p2"], "3:soir": ["p1", "p2"], "4:midi": ["p1", "p2"], "4:soir": ["p1", "p2"], "5:midi": ["p1", "p2"], "5:soir": ["p1", "p2"], "6:midi": ["p1", "p2"], "6:soir": ["p1", "p2"]}, "courses": []}, "reserve": [{"id": "bananes", "nom": "Bananes", "quantite": "1", "unite": "régime", "etat": "rade", "rayon": "Fruits & légumes"}, {"id": "fruits", "nom": "Fruits de saison", "quantite": "", "unite": "", "etat": "", "rayon": "Autre"}, {"id": "skyr", "nom": "Skyr ou fromage blanc 0 %", "quantite": "1", "unite": "pot", "etat": "", "rayon": "Crémerie & œufs"}, {"id": "oeufs", "nom": "Œufs", "quantite": "1", "unite": "boîte", "etat": "", "rayon": "Crémerie & œufs"}, {"id": "jambon", "nom": "Jambon", "quantite": "1", "unite": "paquet", "etat": "", "rayon": "Viande & poisson"}, {"id": "rape", "nom": "Gruyère râpé", "quantite": "1", "unite": "sachet", "etat": "", "rayon": "Crémerie & œufs"}], "ecartes": {"plats": ["v16"], "ingredients": ["champignon"]}, "placard": ["bouillon de legume"]}');
CREATE TABLE calendrier_avis (
        date TEXT NOT NULL,
        moment TEXT NOT NULL,
        plat TEXT NOT NULL,
        personne TEXT NOT NULL,
        avis TEXT NOT NULL,
        nom TEXT NOT NULL DEFAULT '',
        quand TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (date, moment, plat, personne)
    );
INSERT INTO "calendrier_avis" VALUES('2027-01-02','soir','v06','p1','adore','Colin','2026-12-29 11:05:33');
CREATE TABLE calendrier_migration (
        planning_id INTEGER PRIMARY KEY,
        statut TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        quand TEXT NOT NULL DEFAULT (datetime('now'))
    );
CREATE TABLE calendrier_passages (
        cle TEXT PRIMARY KEY,
        date TEXT NOT NULL,
        appoint INTEGER NOT NULL DEFAULT 0,
        share_token TEXT,
        data_json TEXT NOT NULL
    );
INSERT INTO "calendrier_passages" VALUES('2027-01-02','2027-01-02',0,NULL,'{"courses_checked": ["dos de colin|masse", "epinard|masse", "gro oeuf|", "oignon|", "paprika|c a c"], "liste_courses": [{"nom": "citron", "quantite": "1", "unite": "", "recettes": ["Colin au citron et épinards"], "rayon": "Fruits & légumes", "key": "citron|", "pour": ["2027-01-02:soir"]}, {"nom": "dos de colin", "quantite": "300", "unite": "g", "recettes": ["Colin au citron et épinards"], "rayon": "Viande & poisson", "key": "dos de colin|masse", "pour": ["2027-01-02:soir"]}, {"nom": "Gros œufs", "quantite": "2", "unite": "", "recettes": ["Poêlée du port"], "rayon": "Crémerie & œufs", "key": "gro oeuf|", "pour": ["2027-01-05:midi"]}, {"nom": "oignons", "quantite": "1", "unite": "", "recettes": ["Poêlée du port"], "rayon": "Fruits & légumes", "key": "oignon|", "pour": ["2027-01-05:midi"]}, {"nom": "paprika", "quantite": "0.5", "unite": "c. à c.", "recettes": ["Poêlée du port"], "rayon": "Épicerie salée", "key": "paprika|c a c", "pour": ["2027-01-05:midi"]}, {"nom": "riz", "quantite": "120", "unite": "g", "recettes": ["Colin au citron et épinards"], "rayon": "Épicerie salée", "key": "riz|masse", "pour": ["2027-01-02:soir"]}, {"nom": "épinards", "quantite": "300", "unite": "g", "recettes": ["Colin au citron et épinards"], "rayon": "Fruits & légumes", "key": "epinard|masse", "pour": ["2027-01-02:soir"]}], "achats": [{"cle": "2027-01-02:soir", "id": "v06", "parts": 2, "noms": ["dos de colin", "epinard", "citron", "riz"]}, {"cle": "2027-01-05:midi", "id": "w03", "parts": 2, "noms": ["oignon", "gro oeuf", "paprika"]}], "sans_ingredients": [], "courses_lots": {"dos de colin|masse": 1, "epinard|masse": 2, "gro oeuf|": 3, "oignon|": 4, "paprika|c a c": 5}, "fait": true, "clos": true}');
INSERT INTO "calendrier_passages" VALUES('2027-01-09','2027-01-09',0,NULL,'{"courses_checked": [], "liste_courses": [{"nom": "brocolis", "quantite": "320", "unite": "g", "recettes": ["Saumon au four et brocolis"], "rayon": "Fruits & légumes", "key": "brocoli|masse", "pour": ["2027-01-10:soir"]}, {"nom": "pavés de saumon", "quantite": "250", "unite": "g", "recettes": ["Saumon au four et brocolis"], "rayon": "Viande & poisson", "key": "pave de saumon|masse", "pour": ["2027-01-10:soir"]}], "achats": [{"cle": "2027-01-10:soir", "id": "v07", "parts": 2, "noms": ["pave de saumon", "brocoli"]}], "sans_ingredients": []}');
INSERT INTO "calendrier_passages" VALUES('2027-01-05','2027-01-05',0,'lien-invente-2-0-0','{"courses_checked":["extra:pile|","huile d olive|c a s","oeuf|","oignon jaune|","oignon rouge|","reserve|bananes"],"liste_courses":[{"nom":"blancs d''œufs","quantite":"2","unite":"","recettes":["Marmite du phare"],"rayon":"Crémerie & œufs","key":"blanc d oeuf|","pour":["2027-01-07:soir"]},{"nom":"Bouillon de légumes","quantite":"1","unite":"","recettes":["Marmite du phare"],"rayon":"Épicerie salée","key":"bouillon de legume|","pour":["2027-01-07:soir"]},{"nom":"eau","quantite":"500","unite":"ml","recettes":["Marmite du phare"],"rayon":"Boissons","key":"eau|volume","pour":["2027-01-07:soir"]},{"nom":"escalope de poulet","quantite":"200","unite":"g","recettes":["Poêlée du port"],"rayon":"Viande & poisson","key":"escalope de poulet|masse","pour":["2027-01-05:midi"]},{"nom":"farine","quantite":"25","unite":"g","recettes":["Marmite du phare"],"rayon":"Épicerie salée","key":"farine|masse","pour":["2027-01-07:soir"]},{"nom":"filets de poulet","quantite":"250","unite":"g","recettes":["Marmite du phare"],"rayon":"Viande & poisson","key":"filet de poulet|masse","pour":["2027-01-07:soir"]},{"nom":"huile d''olive","quantite":"1","unite":"c. à s.","recettes":["Tourte de l''aviateur"],"rayon":"Épicerie salée","key":"huile d olive|c a s","pour":["2027-01-06:soir"]},{"nom":"Jaunes d''œufs","quantite":"1","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Crémerie & œufs","key":"jaune d oeuf|","pour":["2027-01-06:soir"]},{"nom":"lait","quantite":"10","unite":"cl","recettes":["Tourte de l''aviateur"],"rayon":"Crémerie & œufs","key":"lait|volume","pour":["2027-01-06:soir"]},{"nom":"lardons \"selon préférence\"","quantite":"100","unite":"g","recettes":["Tourte de l''aviateur"],"rayon":"Viande & poisson","key":"lardon selon preference|masse","pour":["2027-01-06:soir"]},{"nom":"moutarde de Dijon","quantite":"0.5","unite":"c. à s.","recettes":["Tourte de l''aviateur"],"rayon":"Épicerie salée","key":"moutarde de dijon|c a s","pour":["2027-01-06:soir"]},{"nom":"Oignon jaune","quantite":"1","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Fruits & légumes","key":"oignon jaune|","pour":["2027-01-06:soir"]},{"nom":"Oignon rouge","quantite":"1","unite":"","recettes":["Marmite du phare"],"rayon":"Fruits & légumes","key":"oignon rouge|","pour":["2027-01-07:soir"]},{"nom":"paprika","quantite":"0.5","unite":"c. à c.","recettes":["Marmite du phare"],"rayon":"Épicerie salée","key":"paprika|c a c","pour":["2027-01-07:soir"]},{"nom":"poivre + 5 baies","quantite":"","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Épicerie salée","key":"poivre 5 baie|","pour":["2027-01-06:soir"]},{"nom":"Quelques brins de ciboulette","quantite":"","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Fruits & légumes","key":"quelque brin de ciboulette|","pour":["2027-01-06:soir"]},{"nom":"quinoa","quantite":"120","unite":"g","recettes":["Saumon au four et brocolis"],"rayon":"Épicerie salée","key":"quinoa|masse","pour":["2027-01-10:soir"]},{"nom":"sel","quantite":"","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Épicerie salée","key":"sel|","pour":["2027-01-06:soir"]},{"nom":"Unité cube de bouillon de volaille","quantite":"1","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Épicerie salée","key":"unite cube de bouillon de volaille|","pour":["2027-01-06:soir"]},{"nom":"Unité oignon","quantite":"1","unite":"","recettes":["Marmite du phare"],"rayon":"Fruits & légumes","key":"unite oignon|","pour":["2027-01-07:soir"]},{"nom":"Œufs","quantite":"1","unite":"","recettes":["Tourte de l''aviateur"],"rayon":"Crémerie & œufs","key":"oeuf|","pour":["2027-01-06:soir"]},{"nom":"Bananes","quantite":"1","unite":"régime","rayon":"Fruits & légumes","key":"reserve|bananes","reserve":"bananes","seul":true,"pour":[],"conseil":""}],"achats":[{"cle":"2027-01-05:midi","id":"w03","parts":2,"noms":["escalope de poulet"]},{"cle":"2027-01-06:soir","id":"w01","parts":2,"noms":["oignon jaune","lardon selon preference","oeuf","jaune d oeuf","unite cube de bouillon de volaille","quelque brin de ciboulette","huile d olive","sel","poivre 5 baie","moutarde de dijon","lait"]},{"cle":"2027-01-07:soir","id":"w02","parts":2,"noms":["unite oignon","oignon rouge","filet de poulet","bouillon de legume","blanc d oeuf","farine","paprika","eau"]},{"cle":"2027-01-10:soir","id":"v07","parts":2,"noms":["quinoa"]}],"sans_ingredients":[],"courses_extra":[{"nom":"piles","quantite":"4","unite":"","rayon":"Autre","key":"extra:pile|"}],"courses_lots":{"reserve|bananes":1,"huile d olive|c a s":2,"oeuf|":3,"oignon jaune|":4,"oignon rouge|":5,"extra:pile|":6},"courses_masques":["lait|volume"],"share_token":"lien-invente-2-0-0"}');
CREATE TABLE calendrier_repas (
        date TEXT NOT NULL,
        moment TEXT NOT NULL CHECK (moment IN ('midi', 'soir')),
        data_json TEXT NOT NULL,
        PRIMARY KEY (date, moment)
    );
INSERT INTO "calendrier_repas" VALUES('2027-01-02','soir','{"personnes": ["p1", "p2"], "invites": 0, "plats": [{"nom": "Colin au citron et épinards", "id": "v06"}], "cotes": [], "reste_de": "", "duo": false, "raison": "", "choisi": true, "vus": []}');
INSERT INTO "calendrier_repas" VALUES('2027-01-05','midi','{"personnes": ["p1", "p2"], "invites": 0, "plats": [{"nom": "Poêlée du port", "id": "w03"}], "cotes": [], "reste_de": "", "duo": false, "raison": "", "choisi": true, "vus": []}');
INSERT INTO "calendrier_repas" VALUES('2027-01-06','soir','{"personnes": ["p1", "p2"], "invites": 0, "plats": [{"nom": "Tourte de l''aviateur", "id": "w01"}], "cotes": [], "reste_de": "", "duo": false, "raison": "", "choisi": true, "vus": []}');
INSERT INTO "calendrier_repas" VALUES('2027-01-07','soir','{"personnes": ["p1", "p2"], "invites": 0, "plats": [{"nom": "Marmite du phare", "id": "w02"}], "cotes": [], "reste_de": "", "duo": false, "raison": "", "choisi": true, "vus": []}');
INSERT INTO "calendrier_repas" VALUES('2027-01-10','soir','{"personnes": ["p1", "p2"], "invites": 0, "plats": [{"nom": "Saumon au four et brocolis", "id": "v07"}], "cotes": [], "reste_de": "", "duo": false, "raison": "", "choisi": true, "vus": []}');
CREATE TABLE coupures (
                    qui TEXT PRIMARY KEY,
                    quand REAL NOT NULL
                );
CREATE TABLE cu_commandes (
                    order_id TEXT PRIMARY KEY,
                    date TEXT,
                    importee_le TEXT NOT NULL DEFAULT (datetime('now'))
                );
CREATE TABLE cu_correspondances (
                    article TEXT PRIMARY KEY,
                    article_saisi TEXT NOT NULL,
                    pid TEXT NOT NULL,
                    libelle TEXT,
                    maj_le TEXT NOT NULL DEFAULT (datetime('now'))
                );
CREATE TABLE cu_produits (
                    pid TEXT PRIMARY KEY,
                    ean TEXT,
                    libelle TEXT NOT NULL,
                    marque TEXT,
                    format TEXT,
                    rayon TEXT,
                    prix REAL,
                    unite_valeur REAL,
                    unite_per TEXT,
                    frequence INTEGER NOT NULL DEFAULT 0,
                    quantite_totale INTEGER NOT NULL DEFAULT 0,
                    dernier_achat TEXT,
                    maj_le TEXT NOT NULL DEFAULT (datetime('now'))
                );
CREATE TABLE enriched_recipes (
                    notion_id TEXT PRIMARY KEY,
                    recipe_name TEXT NOT NULL,
                    ingredients TEXT,
                    cuisson_minutes INTEGER,
                    saison TEXT,
                    dernier_usage TEXT,
                    nutrition TEXT,
                    base_servings INTEGER DEFAULT 4,
                    unite TEXT NOT NULL DEFAULT ''
                );
INSERT INTO "enriched_recipes" VALUES('v01','Blanquette de dinde aux carottes','[{"nom": "sauté de dinde", "quantite": "600", "unite": "g"}, {"nom": "carottes", "quantite": "600", "unite": "g"}, {"nom": "riz", "quantite": "280", "unite": "g"}, {"nom": "crème", "quantite": "20", "unite": "cl"}]',90,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v02','Chili aux haricots rouges','[{"nom": "boeuf haché", "quantite": "400", "unite": "g"}, {"nom": "haricots rouges", "quantite": "480", "unite": "g"}, {"nom": "poivrons", "quantite": "400", "unite": "g"}, {"nom": "riz", "quantite": "240", "unite": "g"}]',60,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v03','Bourguignon aux carottes','[{"nom": "boeuf", "quantite": "600", "unite": "g"}, {"nom": "carottes", "quantite": "600", "unite": "g"}, {"nom": "pommes de terre", "quantite": "800", "unite": "g"}]',150,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v04','Curry de pois chiches aux épinards','[{"nom": "pois chiches", "quantite": "600", "unite": "g"}, {"nom": "épinards", "quantite": "500", "unite": "g"}, {"nom": "skyr", "quantite": "300", "unite": "g"}, {"nom": "riz complet", "quantite": "260", "unite": "g"}]',35,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v05','Parmentier aux lentilles','[{"nom": "lentilles vertes", "quantite": "320", "unite": "g"}, {"nom": "carottes", "quantite": "500", "unite": "g"}, {"nom": "pommes de terre", "quantite": "800", "unite": "g"}, {"nom": "gruyère râpé", "quantite": "100", "unite": "g"}]',50,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v06','Colin au citron et épinards','[{"nom": "dos de colin", "quantite": "600", "unite": "g"}, {"nom": "épinards", "quantite": "600", "unite": "g"}, {"nom": "citron", "quantite": "1", "unite": ""}, {"nom": "riz", "quantite": "240", "unite": "g"}]',20,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v07','Saumon au four et brocolis','[{"nom": "pavés de saumon", "quantite": "500", "unite": "g"}, {"nom": "brocolis", "quantite": "640", "unite": "g"}, {"nom": "quinoa", "quantite": "240", "unite": "g"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v08','Omelette aux champignons','[{"nom": "oeufs", "quantite": "10", "unite": ""}, {"nom": "champignons", "quantite": "400", "unite": "g"}, {"nom": "gruyère râpé", "quantite": "100", "unite": "g"}, {"nom": "pain complet", "quantite": "240", "unite": "g"}]',15,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v09','Soupe de lentilles corail','[{"nom": "lentilles corail", "quantite": "320", "unite": "g"}, {"nom": "carottes", "quantite": "500", "unite": "g"}, {"nom": "chèvre frais", "quantite": "160", "unite": "g"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v10','Escalopes de dinde au paprika et petits pois','[{"nom": "escalopes de dinde", "quantite": "500", "unite": "g"}, {"nom": "petits pois surgelés", "quantite": "500", "unite": "g"}, {"nom": "semoule", "quantite": "240", "unite": "g"}]',20,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v11','Nouilles sautées au tofu','[{"nom": "tofu", "quantite": "500", "unite": "g"}, {"nom": "carottes", "quantite": "400", "unite": "g"}, {"nom": "nouilles", "quantite": "280", "unite": "g"}, {"nom": "oeufs", "quantite": "3", "unite": ""}]',20,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v12','Pizza jambon et crudités','[{"nom": "pâte à pizza", "quantite": "600", "unite": "g"}, {"nom": "jambon", "quantite": "160", "unite": "g"}, {"nom": "mozzarella", "quantite": "250", "unite": "g"}, {"nom": "carottes", "quantite": "400", "unite": "g"}]',30,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v13','Salade tiède de poulet aux haricots verts','[{"nom": "filets de poulet", "quantite": "500", "unite": "g"}, {"nom": "haricots verts", "quantite": "600", "unite": "g"}, {"nom": "pommes de terre", "quantite": "700", "unite": "g"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v14','Pâtes aux poireaux et petits pois','[{"nom": "pâtes complètes", "quantite": "360", "unite": "g"}, {"nom": "poireaux", "quantite": "600", "unite": "g"}, {"nom": "petits pois surgelés", "quantite": "300", "unite": "g"}, {"nom": "parmesan", "quantite": "100", "unite": "g"}]',20,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v15','Salade de lentilles aux œufs','[{"nom": "lentilles vertes", "quantite": "240", "unite": "g"}, {"nom": "oeufs", "quantite": "8", "unite": ""}, {"nom": "betteraves", "quantite": "480", "unite": "g"}]',15,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v16','Sardines et crudités','[{"nom": "sardines", "quantite": "400", "unite": "g"}, {"nom": "carottes", "quantite": "480", "unite": "g"}, {"nom": "pain complet", "quantite": "240", "unite": "g"}]',10,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v17','Poulet aux poivrons','[{"nom": "cuisses de poulet", "quantite": "700", "unite": "g"}, {"nom": "poivrons", "quantite": "600", "unite": "g"}, {"nom": "tomates", "quantite": "400", "unite": "g"}, {"nom": "riz", "quantite": "240", "unite": "g"}]',55,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v18','Truite aux courgettes','[{"nom": "filets de truite", "quantite": "520", "unite": "g"}, {"nom": "courgettes", "quantite": "700", "unite": "g"}, {"nom": "boulgour", "quantite": "240", "unite": "g"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v19','Gratin du voisin','[]',40,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v20','Steak grillé','[{"nom": "steaks", "quantite": "480", "unite": "g"}]',10,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('v21','Tajine sans quantités','[{"nom": "agneau", "quantite": "", "unite": ""}, {"nom": "carottes", "quantite": "600", "unite": "g"}]',60,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('g01','Haricots verts à l''ail','[{"nom": "haricots verts surgelés", "quantite": "600", "unite": "g"}]',15,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('g02','Poêlée de champignons','[{"nom": "champignons", "quantite": "600", "unite": "g"}]',15,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('w01','Tourte de l''aviateur','[{"nom": "Oignon jaune", "quantite": "2", "unite": ""}, {"nom": "lardons \"selon préférence\"", "quantite": "200", "unite": "g"}, {"nom": "Œufs", "quantite": "2", "unite": ""}, {"nom": "Jaunes d''œufs", "quantite": "2", "unite": ""}, {"nom": "Unité cube de bouillon de volaille", "quantite": "1", "unite": ""}, {"nom": "Quelques brins de ciboulette", "quantite": "", "unite": ""}, {"nom": "huile d''olive", "quantite": "2", "unite": "c. à s."}, {"nom": "sel", "quantite": "", "unite": ""}, {"nom": "poivre + 5 baies", "quantite": "", "unite": ""}, {"nom": "moutarde de Dijon", "quantite": "1", "unite": "c. à s."}, {"nom": "lait", "quantite": "20", "unite": "cl"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('w02','Marmite du phare','[{"nom": "Unité oignon", "quantite": "1", "unite": ""}, {"nom": "Oignon rouge", "quantite": "1", "unite": ""}, {"nom": "filets de poulet", "quantite": "500", "unite": "g"}, {"nom": "Bouillon de légumes", "quantite": "1", "unite": ""}, {"nom": "blancs d''œufs", "quantite": "3", "unite": ""}, {"nom": "farine", "quantite": "50", "unite": "g"}, {"nom": "paprika", "quantite": "1", "unite": "c. à c."}, {"nom": "eau", "quantite": "1", "unite": "l"}]',25,'','2026-12-29 11:05:33','',4,'');
INSERT INTO "enriched_recipes" VALUES('w03','Poêlée du port','[{"nom": "oignons", "quantite": "2", "unite": ""}, {"nom": "escalope de poulet", "quantite": "400", "unite": "g"}, {"nom": "Gros œufs", "quantite": "4", "unite": ""}, {"nom": "paprika", "quantite": "1", "unite": "c. à c."}]',20,'','2026-12-29 11:05:33','',4,'');
CREATE TABLE planning_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    week_start TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    saison TEXT,
                    nb_personnes INTEGER DEFAULT 4,
                    ingredients_force TEXT,
                    data_json TEXT NOT NULL,
                    valide INTEGER NOT NULL DEFAULT 0
                , share_token TEXT);
CREATE TABLE planning_recipes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    planning_id INTEGER NOT NULL,
                    notion_id TEXT,
                    recipe_name TEXT NOT NULL,
                    repas_type TEXT,
                    jour INTEGER NOT NULL,
                    moment TEXT NOT NULL,
                    FOREIGN KEY (planning_id) REFERENCES planning_history(id)
                );
CREATE INDEX idx_planning_recipes_recipe
                    ON planning_recipes(recipe_name);
CREATE INDEX idx_planning_history_week
                    ON planning_history(week_start);
CREATE INDEX idx_passages_jeton ON calendrier_passages(share_token);
CREATE INDEX idx_planning_history_share_token ON planning_history(share_token);
DELETE FROM "sqlite_sequence";
COMMIT;
