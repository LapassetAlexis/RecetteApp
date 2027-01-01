"""Configuration de l'application via variables d'environnement."""

import os
import secrets
from dataclasses import dataclass, field


def _oui(nom: str, defaut: bool = False) -> bool:
    """Réglage oui / non (« 1 », « oui », « true »… ; vide = `defaut`)."""
    valeur = os.getenv(nom, "").strip().lower()
    return defaut if not valeur else valeur in ("1", "oui", "true", "yes", "on")


@dataclass
class Settings:
    # Notion
    notion_token: str = field(default_factory=lambda: os.getenv("NOTION_TOKEN", ""))
    notion_database_id: str = field(
        default_factory=lambda: os.getenv(
            "NOTION_DATABASE_ID", "1a15a5863e1380e78ebaf2ec3927d33e"
        )
    )

    # Auth par session optionnelle (formulaire /login, cookie signé 30 jours).
    # Si AUTH_USER et AUTH_PASSWORD sont tous deux renseignés, toutes les routes
    # exigent une session, sauf les chemins publics (/health, /static, /sw.js,
    # /login, /logout et le partage /courses/<token>). Sinon, aucune
    # authentification (comportement par défaut).
    auth_user: str = field(default_factory=lambda: os.getenv("AUTH_USER", ""))
    auth_password: str = field(default_factory=lambda: os.getenv("AUTH_PASSWORD", ""))

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_user and self.auth_password)

    # « Entrer avec mon compte » : service de comptes de la maison (OpenID Connect,
    # ex. Pocket ID). Une des trois premières vide = pas de bouton, routes en 404.
    # Retour de connexion : `public_url` + /compte/retour.
    oidc_emetteur: str = field(default_factory=lambda: os.getenv("OIDC_EMETTEUR", "").strip().rstrip("/"))
    oidc_client_id: str = field(default_factory=lambda: os.getenv("OIDC_CLIENT_ID", "").strip())
    oidc_client_secret: str = field(default_factory=lambda: os.getenv("OIDC_CLIENT_SECRET", "").strip())
    oidc_groupe: str = field(default_factory=lambda: os.getenv("OIDC_GROUPE", "").strip() or "recettes")
    @property
    def compte_enabled(self) -> bool:
        return bool(self.auth_enabled and self.oidc_emetteur and self.oidc_client_id and self.oidc_client_secret)

    # API « pont » (serveur à serveur, ex. MuscuApp) : clé partagée envoyée
    # en en-tête `X-API-Key`. Vide = API désactivée (404). Indépendante de la
    # connexion par session ci-dessus.
    pont_api_key: str = field(default_factory=lambda: os.getenv("RECETTEAPP_API_KEY", "").strip())
    # Adresse publique de l'app, pour les liens renvoyés par l'API pont.
    public_url: str = field(
        default_factory=lambda: os.getenv("RECETTEAPP_PUBLIC_URL", "https://agonerecettes.duckdns.org").rstrip("/")
    )

    # Relais (Caddy) dont les en-têtes « vraie adresse » et « https » sont crus,
    # cf. `app.relais`. Vides = en-têtes ignorés.
    relais_cle: str = field(default_factory=lambda: os.getenv("RELAIS_CLE", "").strip())
    relais_adresses: str = field(default_factory=lambda: os.getenv("RELAIS_ADRESSES", "").strip())

    # « Faire un retour » : service de retours de la maison. Vides = pas de bouton.
    retours_url: str = field(default_factory=lambda: os.getenv("RETOURS_URL", "").strip())
    retours_cle: str = field(default_factory=lambda: os.getenv("RETOURS_CLE", "").strip())

    # DeepSeek : seule IA de l'app (import/enrichissement des recettes).
    # Vide = pas d'IA : import par JSON-LD seulement.
    deepseek_api_key: str = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", "").strip())
    deepseek_base_url: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    )
    deepseek_model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-flash"))

    # App
    app_title: str = field(default_factory=lambda: os.getenv("APP_TITLE", "Menu Planner"))
    # Si SECRET_KEY absent : on génère une clé aléatoire au démarrage plutôt
    # qu'une valeur statique devinable (les sessions seront invalidées à chaque
    # redémarrage : définir SECRET_KEY pour garder les sessions de 30 jours).
    secret_key: str = field(
        default_factory=lambda: os.getenv("SECRET_KEY") or secrets.token_hex(32)
    )

    # Version d'essai (cf. `app.essai`) : bandeau sur chaque page, et aucune
    # écriture vers Notion, ni retour envoyé.
    mode_essai: bool = field(default_factory=lambda: _oui("MODE_ESSAI"))
    ecritures_exterieures: bool = field(default_factory=lambda: _oui("ECRITURES_EXTERIEURES", True))

    @property
    def ecritures_coupees(self) -> bool:
        return self.mode_essai or not self.ecritures_exterieures

    # Écrans d'avant la 2.0 (grille, page Semaine, historique) : remplacés, leur code
    # part dans une version suivante. Ce réglage ne sert qu'à leurs tests.
    anciens_ecrans: bool = field(default_factory=lambda: _oui("ANCIENS_ECRANS"))

    # SQLite
    database_path: str = field(
        default_factory=lambda: os.getenv("DATABASE_PATH", "/data/app_recettes.db")
    )


settings = Settings()


def recipe_types(recette: dict) -> list[str]:
    """Types (Repas) d'une recette, toujours sous forme de liste."""
    v = recette.get("repas")
    if isinstance(v, list):
        return [t for t in v if t]
    return [v] if v else []


def recipe_base(recette: dict) -> list[str]:
    """Base (ingrédient principal) d'une recette, toujours sous forme de liste."""
    v = recette.get("base")
    if isinstance(v, list):
        return [b for b in v if b]
    return [v] if v else []


def recipe_nature(recette: dict) -> str:
    """Nature d'une recette : « Recette » (défaut) ou « Ingrédient » (brique)."""
    return recette.get("nature") or "Recette"


# Valeurs autorisées des champs Notion (source unique, partagée par l'app et le
# client LLM pour la classification). Doivent correspondre EXACTEMENT aux options
# de la base Notion.
#
# Taxonomie « une dimension = une propriété » :
#   Nature (select)        : Recette | Ingrédient          (défaut Recette)
#   Repas (multi_select)   : cours du repas                 (REPAS_OPTIONS)
#   Base (multi_select)    : ingrédient principal           (BASE_OPTIONS)
#   Moment (select)        : Midi | Soir | Les deux
#   Tag (multi_select)     : attributs libres               (TAG_OPTIONS)
NATURE_OPTIONS = ["Recette", "Ingrédient"]

REPAS_OPTIONS = [
    "Plat",
    "Entrée",
    "Dessert",
    "Goûter",
    "Apéro",
    "Petit dej",
    "Boisson",
]

BASE_OPTIONS = ["Viande", "Poisson", "Œuf", "Légume", "Féculent", "Végé"]

TAG_OPTIONS = [
    "Soupe",
    "Salade",
    "Quiche/tarte",
    "Tartines",
    "Gratin",
    "Wok",
    "Burger",
    "Pâtes",
    "Sandwich",
    "Pizza",
    "Bowl",
    "Diet",
    "Végétarien",
    "Fun",
    "Invités",
    "Sur le pouce",
    "1 personne",
    # Effort/temps (rapide en semaine, mijoté le week-end)
    "Rapide",
    "Mijoté",
    # Légèreté (léger plutôt le soir, copieux plutôt le midi)
    "Léger",
    "Copieux",
    # Météo du plat (croise avec la température)
    "Plat chaud",
    "Plat froid",
    # Saison
    "Printemps",
    "Été",
    "Automne",
    "Hiver",
]

# Tags de saison (sous-ensemble de TAG_OPTIONS). Une recette sans aucun de ces
# tags est considérée « toutes saisons ».
SAISON_TAGS = ["Printemps", "Été", "Automne", "Hiver"]

# Regroupement des tags par catégorie pour l'affichage des formulaires.
# Doit couvrir l'ensemble de TAG_OPTIONS (l'ingrédient principal est désormais
# la propriété Base, et le moment la propriété Moment — plus des tags).
TAG_GROUPS = [
    {"label": "🍽️ Type de plat", "tags": ["Soupe", "Salade", "Quiche/tarte", "Tartines",
                                           "Gratin", "Wok", "Burger", "Pâtes", "Sandwich", "Pizza", "Bowl"]},
    {"label": "🥗 Régime", "tags": ["Diet", "Végétarien"]},
    {"label": "👥 Occasion", "tags": ["Fun", "Invités", "Sur le pouce", "1 personne"]},
    {"label": "⏱️ Effort", "tags": ["Rapide", "Mijoté"]},
    {"label": "⚖️ Légèreté", "tags": ["Léger", "Copieux"]},
    {"label": "🌡️ Météo du plat", "tags": ["Plat chaud", "Plat froid"]},
    {"label": "🗓️ Saison", "tags": SAISON_TAGS},
]
