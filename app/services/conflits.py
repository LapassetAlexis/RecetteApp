"""Même semaine modifiée sur deux appareils : prévenir au lieu d'écraser.

Chaque page qui modifie des repas reçoit l'empreinte des créneaux qu'elle
affiche (`vu`) et la renvoie avec sa modification. Sous le verrou du planning,
un créneau visé qui n'a plus cette empreinte a été changé ailleurs entre-temps :
rien n'est écrit, la personne garde sa saisie et choisit. Les autres créneaux ne
gênent pas. Sans `vu` (page ouverte avant cette version), rien n'est vérifié."""

import hashlib
import json

from app.services.planning import day_labels, plat_accompagnements
from app.services.repas import repas_par_creneau

CHAMPS = ("nom_recette", "notion_id", "persons", "parts", "unites", "reste_de")
DEBUT = "debut"             # date du jour 1 : décalée, « jour 2 » n'est plus le même jour


class Conflit(str):
    """Message d'erreur d'un conflit : la route répond 409 avec ce `code`."""

    statut = 409
    code = "conflit"        # la page propose « Remplacer quand même »

    def __new__(cls, message: str, vu: dict[str, str]):
        e = super().__new__(cls, message)
        e.vu = vu           # ce que la personne voit dans l'avertissement : à renvoyer pour remplacer
        return e


class DatesChangees(Conflit):
    code = "conflit-dates"  # à relire d'abord : les jours ne correspondent plus


def empreintes(debut: str, data: dict) -> dict[str, str]:
    """{"debut": date du jour 1, "2:soir": empreinte…}. Une case libre n'y est
    pas ; une absence compte."""
    out = {DEBUT: str(debut or "")}
    for (jour, moment), repas in repas_par_creneau(data.get("plats") or []).items():
        vue = [[p.get(k) for k in CHAMPS]
               + [[a.get("nom_recette"), bool(a.get("entree"))] for a in plat_accompagnements(p)] for p in repas]
        out[f"{jour}:{moment}"] = hashlib.sha256(json.dumps(vue, ensure_ascii=False).encode()).hexdigest()[:12]
    for cle in data.get("off_meals") or []:
        out.setdefault(str(cle), "absent")
    return out


def lire_vu(vu) -> dict | None:
    """`vu` reçu (objet, ou texte JSON d'un champ de formulaire) ; None s'il manque."""
    if isinstance(vu, str):
        try:
            vu = json.loads(vu)
        except json.JSONDecodeError:
            return None
    return vu if isinstance(vu, dict) and vu else None


def _libelle(cle: str, debut: str, data: dict) -> str:
    """« Lundi soir (Quiche) », « Mardi midi (vide) »."""
    jour, moment = cle.split(":")
    repas = repas_par_creneau(data.get("plats") or []).get((int(jour), moment), [])
    noms = " & ".join(str(p.get("nom_recette") or "") for p in repas)
    return f"{day_labels(debut)[int(jour) - 1]['long']} {moment} ({noms or 'vide'})"


def _cles(creneaux) -> list[str]:
    return [f"{j}:{m}" for j, m in creneaux]


def verifier(planning: dict, data: dict, body: dict, creneaux) -> Conflit | None:
    """Conflit si l'un des `creneaux` [(jour, moment)] a changé depuis `body["vu"]`.
    Pour remplacer, la page renvoie le `vu` reçu avec le conflit : un changement
    fait pendant l'avertissement prévient de nouveau."""
    vu, debut = lire_vu(body.get("vu")), planning.get("week_start", "")
    if vu is None:
        return None
    actuelles = empreintes(debut, data)
    if DEBUT in vu and vu[DEBUT] != actuelles[DEBUT]:
        return DatesChangees("Les dates de cette semaine ont été changées ailleurs. "
                             "Rien n'est enregistré : ouvre la version à jour.", actuelles)
    changes = [c for c in _cles(creneaux) if vu.get(c) != actuelles.get(c)]
    if not changes:
        return None
    return Conflit("Modifié ailleurs depuis l'ouverture de cette page : "
                   + ", ".join(_libelle(c, debut, data) for c in changes) + ".", actuelles)


def ecarts(debut: str, data: dict, vu: dict | None, nouveau_debut: str, nouvelles: dict) -> list[str]:
    """Constructeur (toute la grille d'un coup) : ce qui a changé ailleurs ET que
    l'enregistrement remplacerait par autre chose. [] : rien à signaler."""
    if vu is None:
        return []
    actuelles, voulues = empreintes(debut, data), empreintes(nouveau_debut, nouvelles)
    out = [_libelle(c, debut, data) for c in sorted(({*vu} | {*actuelles}) - {DEBUT})
           if ":" in c and vu.get(c) != actuelles.get(c) != voulues.get(c)]
    if vu.get(DEBUT) != actuelles[DEBUT] != voulues[DEBUT]:
        out.insert(0, "Les dates de la semaine")
    return out
