-- Schéma exact d'une base 1.24.0 (sqlite3 .schema), pour les essais de migration.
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
CREATE INDEX idx_planning_recipes_recipe
                    ON planning_recipes(recipe_name);
CREATE INDEX idx_planning_history_week
                    ON planning_history(week_start);
CREATE TABLE app_prefs (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data_json TEXT NOT NULL
                );
CREATE TABLE coupures (
                    qui TEXT PRIMARY KEY,
                    quand REAL NOT NULL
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
CREATE INDEX idx_planning_history_share_token ON planning_history(share_token);
