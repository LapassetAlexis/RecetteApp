"""Les avis : « J'adore », « Ça va », « Pas pour moi », « Pas fait ».

- Un avis est donné par une personne, sur un plat mangé un jour donné. Son
  dernier avis sur ce plat est celui qui compte.
- Aucune moyenne : le choix de la semaine regarde les avis de ceux qui sont à table.
- « Pas fait » vaut pour le repas : il n'est ni mangé, ni aimé. Un vrai avis
  donné par quelqu'un d'autre sur ce repas l'emporte.
- Les anciennes étoiles de Notion servent de point de départ pour un plat que
  personne n'a encore noté ici. Elles ne sont jamais modifiées."""

from app.deps import db

ADORE, CA_VA, NON, PAS_FAIT = "adore", "ca_va", "non", "pas_fait"
CHOIX = ((ADORE, "😋", "J'adore"), (CA_VA, "🙂", "Ça va"), (NON, "😕", "Pas pour moi"), (PAS_FAIT, "–", "Pas fait"))
VALEURS = frozenset(c[0] for c in CHOIX)
SYMBOLES = {c[0]: c[1] for c in CHOIX}


def etoiles(note: str | None) -> int:
    """« ⭐⭐⭐ » → 3. On compte les étoiles, pas les caractères : certaines notes
    écrites dans Notion portent un signe invisible (U+FE0F) après chacune."""
    return min(5, (note or "").count("\u2b50"))


def par_plat(lignes: list[dict]) -> dict[str, dict[str, str]]:
    """{plat: {personne: dernier avis}} (« Pas fait » n'en est pas un)."""
    out: dict[str, dict[str, str]] = {}
    for lg in lignes:                                  # du plus ancien au plus récent
        if lg["avis"] != PAS_FAIT:
            out.setdefault(lg["plat"], {})[lg["personne"]] = lg["avis"]
    return out


def par_repas(lignes: list[dict]) -> dict[tuple[str, str], dict[str, str]]:
    """{(« date:moment », plat): {personne: avis}}."""
    out: dict[tuple[str, str], dict[str, str]] = {}
    for lg in lignes:
        if lg["date"]:
            out.setdefault((f"{lg['date']}:{lg['moment']}", lg["plat"]), {})[lg["personne"]] = lg["avis"]
    return out


def non_faits(lignes: list[dict]) -> set[tuple[str, str]]:
    """(« date:moment », plat) des repas prévus qui n'ont pas été cuisinés."""
    return {k for k, v in par_repas(lignes).items() if v and set(v.values()) == {PAS_FAIT}}


def effet(donnes: dict[str, str], noms: dict[str, str]) -> str:
    """Ce que ces avis changent, en une phrase."""
    refus = [noms[p] for p, a in donnes.items() if a == NON and p in noms]
    if refus:
        return f"Proposé plutôt quand {' et '.join(refus)} ne mange{'nt' if len(refus) > 1 else ''} pas là."
    if ADORE in donnes.values():
        return "Reviendra plus souvent, pas avant 3 semaines."
    if CA_VA in donnes.values():
        return "Reviendra de temps en temps."
    return "Pas compté. Le plat pourra revenir bientôt." if donnes else ""


async def donner(jour: str, moment: str, plat: str, personne: str, valeur: str, nom: str = "") -> None:
    await db.ecrire_avis(jour, moment, plat, personne, valeur, nom)
