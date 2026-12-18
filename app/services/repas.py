"""Repas à plusieurs plats : regroupement des plats d'un planning par créneau
(jour, moment) et répartition des convives sur les plats. Fonctions pures.

Un repas (jour, moment) porte un ou plusieurs plats principaux : ce sont les
entrées de `plats` qui partagent ce créneau, dans l'ordre de la liste. Le
premier porte les accompagnements du repas. Un repas à un seul plat garde
exactement l'ancien format ; à partir de deux plats, chaque plat porte
`convives` (convives du repas), `persons` (ses parts) et, s'il a été réglé à
la main, `parts` (sinon parts par défaut = convives ÷ nombre de plats, arrondi
au supérieur)."""


def entier(v) -> int:
    """Entier >= 0 (0 si absent ou illisible)."""
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def repas_par_creneau(plats: list[dict]) -> dict[tuple, list[dict]]:
    """{(jour, moment): [plat, …]} dans l'ordre de `plats` (premier = principal)."""
    out: dict[tuple, list[dict]] = {}
    for p in plats:
        if isinstance(p, dict):
            out.setdefault((p.get("jour"), p.get("moment")), []).append(p)
    return out


def premiers_par_creneau(plats: list[dict]) -> dict[tuple, dict]:
    """{(jour, moment): plat principal} : le premier plat de chaque repas."""
    return {k: v[0] for k, v in repas_par_creneau(plats).items()}


def parts_par_defaut(convives: int, nb_plats: int) -> int:
    """Parts d'un plat sans réglage : convives ÷ plats, arrondi au supérieur
    (jamais moins d'une part). 5 convives, 2 pizzas → 3 + 3."""
    if nb_plats <= 1:
        return max(0, convives)
    return max(1, -(-max(0, convives) // nb_plats))


def convives_du_repas(repas: list[dict]) -> int:
    """Convives d'un repas : `convives` (plusieurs plats), sinon les parts du
    plat unique (ancien format)."""
    if not repas:
        return 0
    return entier(repas[0].get("convives")) or entier(repas[0].get("persons"))


def repartir(repas: list[dict], convives: int | None = None) -> None:
    """Répartit les convives du repas sur ses plats, EN PLACE.

    Un seul plat : il sert tous les convives (`convives`/`parts` retirés,
    format historique). Plusieurs : `convives` sur chaque plat, `persons` =
    `parts` réglées à la main, sinon parts par défaut."""
    if not repas:
        return
    n = convives_du_repas(repas) if convives is None else max(0, convives)
    if len(repas) == 1:
        p = repas[0]
        p.pop("convives", None)
        p.pop("parts", None)
        if n:
            p["persons"] = n
        return
    defaut = parts_par_defaut(n, len(repas))
    for p in repas:
        p["convives"] = n
        p["persons"] = entier(p.get("parts")) or defaut
