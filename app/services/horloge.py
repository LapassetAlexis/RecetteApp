"""L'heure de l'app (Paris dans le conteneur), lue ici et nulle part ailleurs :
les tests n'ont qu'une fonction à figer."""

from datetime import date, datetime

FIN_DE_MIDI = 15        # heure à partir de laquelle le repas de midi est passé


def maintenant() -> datetime:
    return datetime.now()


def aujourdhui() -> date:
    return maintenant().date()


def passe(jour: str, moment: str) -> bool:
    """Ce repas a-t-il déjà eu lieu ? Le soir compte comme passé le lendemain."""
    ici = maintenant()
    auj = ici.date().isoformat()
    return jour < auj or (jour == auj and moment == "midi" and ici.hour >= FIN_DE_MIDI)
