"""Estimation nutritionnelle (façon CIQUAL) à partir d'ingrédients.

Approche : une table d'aliments ordonnée (motif → kcal, protéines, glucides,
lipides pour 100 g, poids d'une pièce), des conversions d'unités → chaque
ingrédient est converti en grammes, reconnu par son nom, puis on somme et on
divise par le nombre de parts.

- Le premier motif qui correspond gagne : les plus précis sont en tête
  (« pommes de terre » avant « pomme », « crème de coco » avant « crème »).
- Une quantité sans unité est un nombre de pièces : on la multiplie par le
  poids d'une pièce de l'aliment (œuf 55 g, avocat 150 g…). Sans poids
  connu, l'ingrédient n'est pas compté (pas de poids inventé).
- Les cuillères pèsent selon l'aliment (huile 13 g, farine 10 g, miel 21 g
  la cuillère à soupe…), 15 g / 5 g sinon.
- Sel, épices, herbes, eau… sont reconnus et comptent pour zéro.
- Un sachet ou un paquet pèse le poids de son conditionnement courant
  (fromage râpé à pizza 150 g, lardons 200 g…) ; l'hypothèse est renvoyée
  pour être affichée.
- Un aliment calorique sans quantité, ou à l'unité inconnue (« pt »), n'est
  pas compté : il est listé comme non chiffré et fait baisser la confiance.
- Fautes courantes des libellés corrigées avant la lecture (« sarasin »,
  « Éuf », « mozarella »…).

Volontairement approximatif (~10-20 %) : à afficher comme une ESTIMATION.
"""

import html
import re
import unicodedata
from functools import lru_cache

_ZERO = (0, 0, 0, 0)

# (motif, (kcal, protéines, glucides, lipides) pour 100 g, poids d'une pièce en g)
# Ordre = priorité : le premier motif trouvé dans le libellé normalisé gagne.
_ALIMENTS: list[tuple[str, tuple[float, float, float, float], float]] = [
    (r"fanta|soda", (40, 0, 10, 0), 0),
    (r"^epices?\b|jus de pois chiches?|aquafaba", _ZERO, 0),
    (r"cannele|preparation|faconnage|pour la farce|os a moelle|\beau\b|bouillon|fond de volaille"
     r"|fumet|vinaigre(?!tte)|fleur d'oranger|extrait|^cafe|^sel et poivre", _ZERO, 0),
    # Avant « huile » : « sardines à l'huile », pesées égouttées.
    (r"sardines?", (200, 25, 0, 11), 25),
    (r"huile", (900, 0, 0, 100), 10),
    (r"beurre (allege|leger)", (400, 0.5, 0.5, 41), 10),
    (r"beurre de cacahuete", (600, 25, 15, 50), 0),
    (r"beurre", (745, 0.7, 0.7, 82), 10),
    (r"farine.*complet", (340, 12, 65, 2), 0),
    (r"maizena|fecule", (350, 0.3, 86, 0.1), 0),
    (r"farine", (350, 10, 73, 1), 60),
    (r"sirop d'agave", (310, 0, 76, 0), 0),
    (r"sirop d'erable", (260, 0, 67, 0), 0),
    (r"miel", (320, 0.4, 80, 0), 0),
    (r"sucre vanille", (400, 0, 100, 0), 7.5),
    (r"petit sucre", (400, 0, 100, 0), 5),
    (r"sauce soja sucree", (250, 3, 58, 0), 0),
    (r"sucre|cassonade|vergeoise", (400, 0, 100, 0), 5),
    (r"nutella|pate a tartiner", (540, 6, 57, 31), 0),
    (r"jaunes?\b.*oe?uf|jaune d", (320, 16, 0.5, 28), 18),
    (r"blancs? d'oeuf", (48, 10.5, 0.7, 0.1), 33),
    (r"\boe?ufs?\b|^eufs?|o.ufs", (145, 12.5, 0.7, 10), 55),
    (r"lait de coco|creme de coco", (200, 2, 3, 20), 0),
    (r"lait d'amande|lait de soja|boisson vegetale", (35, 1.5, 3, 1.5), 0),
    (r"lait ecreme", (34, 3.4, 5, 0.1), 0),
    (r"lait entier", (64, 3.2, 4.7, 3.6), 0),
    (r"^lait\b|de lait", (46, 3.3, 4.8, 1.6), 0),
    (r"creme de soja", (165, 2, 2, 17), 0),
    (r"creme.*(4 ?%)", (70, 3, 5, 4), 0),
    (r"creme.*(allege|12 ?%|15 ?%)", (160, 2.7, 3.5, 15), 0),
    (r"creme semi", (200, 2.5, 3, 20), 0),
    (r"creme", (300, 2.3, 2.8, 30), 0),
    (r"yaourt grec", (120, 4, 4, 10), 125),
    (r"sauce au yaourt", (80, 3, 5, 5), 0),
    (r"yaourt.*0 ?%", (40, 4.5, 5, 0.1), 125),
    (r"yaourt", (60, 4, 5, 3), 125),
    (r"skyr", (60, 10, 4, 0.2), 0),
    (r"fromage blanc.*20", (80, 7, 4, 3.5), 0),
    (r"fromage blanc", (48, 7.5, 4, 0.2), 0),
    (r"fromage frais 0", (50, 8, 4, 0.2), 0),
    (r"fromage frais|fromage a tartiner|carre frais|st moret|saint moret", (230, 6, 3, 22), 0),
    (r"philadelphia", (235, 5.5, 4, 21), 0),
    (r"boursin", (400, 7, 2, 40), 150),
    (r"ricotta", (160, 9, 3, 12), 0),
    (r"mascarpone allege", (250, 6, 4, 23), 0),
    (r"mascarpone", (430, 4.5, 4, 44), 0),
    (r"petits suisses", (140, 9, 3.5, 10), 60),
    (r"mozzarella allegee", (165, 20, 2, 9), 125),
    (r"mozzarella", (250, 18, 2, 19), 125),
    (r"feta allegee", (180, 18, 1, 12), 0),
    (r"feta", (265, 15, 1, 22), 0),
    (r"parmesan|grana padano", (400, 36, 0, 28), 0),
    (r"(gruyere|emmental).*allege", (270, 31, 0.5, 16), 0),
    (r"chevre frai", (200, 12, 2, 16), 0),
    (r"chevre", (290, 18, 1, 24), 0),
    (r"\bbleu\b|roquefort|gorgonzola", (350, 20, 1, 30), 0),
    (r"reblochon", (320, 20, 0, 27), 450),
    (r"raclette", (330, 21, 0.5, 27), 25),
    (r"camembert|brie|munster", (330, 21, 0.5, 27), 0),
    (r"toastinette|cheddar|fromages a pizza", (330, 22, 2, 26), 20),
    (r"gruyere|emmental|comte|^fromage", (390, 27, 0.5, 31), 0),
    (r"pilons", (170, 18, 0, 11), 70),
    (r"cuisse de poulet", (160, 19, 0, 9), 150),
    (r"poulet roti", (165, 27, 0, 6), 0),
    (r"des de jambon de poulet", (105, 19, 1.5, 2.5), 0),
    (r"poulet|dinde|volaille", (110, 23, 0, 1.8), 150),
    (r"canard", (200, 19, 0, 13), 0),
    (r"boeuf effiloche", (180, 26, 2, 8), 0),
    (r"braiser|macreuse|pot-au-feu", (185, 20, 0, 11.5), 0),
    (r"(steak|boeuf|viande|hache).*\b5 ?%", (130, 21, 0, 5), 125),
    (r"steaks?\b(?! de (thon|saumon|espadon|soja))", (190, 20, 0, 12), 125),
    (r"agneau", (230, 18, 0, 17), 0),
    (r"filet mignon", (120, 22, 0, 3.5), 0),
    (r"porc", (180, 19, 0, 11), 0),
    (r"\bveau\b", (150, 20, 0, 7), 0),
    (r"boeuf|\bviande\b", (200, 19, 0, 14), 0),
    (r"chair a saucisse", (300, 14, 1, 27), 0),
    (r"lardons?", (280, 15, 0.5, 24), 0),
    (r"bacon", (130, 20, 1, 5), 0),
    (r"fines de chorizo", (450, 24, 2, 38), 5),
    (r"chorizo", (450, 24, 2, 38), 0),
    (r"coppa", (300, 24, 0, 22), 0),
    (r"jambon (cru|de parme|de bayonne|fume)", (240, 27, 0.5, 14), 20),
    (r"jambon", (115, 20, 1, 3.5), 40),
    (r"merguez", (290, 15, 1, 25), 55),
    (r"saucisse", (300, 14, 1, 27), 100),
    (r"quenelle", (150, 6, 12, 9), 400),
    (r"saumon fume", (180, 22, 0, 10), 35),
    (r"saumon|truite", (200, 20, 0, 13), 0),
    (r"cabillaud|poisson blanc|colin|merlu|\blieu\b|\bsole\b", (80, 18, 0, 0.7), 125),
    (r"thon aux tomates", (140, 18, 4, 6), 120),
    (r"grosse boite de thon", (110, 25, 0, 1), 280),
    (r"thon", (110, 25, 0, 1), 140),
    (r"poulpe", (82, 15, 2, 1), 0),
    (r"crevettes?", (95, 20, 0.5, 1), 10),
    (r"fruits de mer", (80, 15, 2, 1.5), 0),
    (r"tofu", (150, 16, 2, 9), 0),
    (r"paquets de lasagnes", (355, 12.5, 71, 1.5), 300),
    (r"canneloni$", (355, 12.5, 71, 1.5), 250),
    (r"pates a cannellonis", (355, 12.5, 71, 1.5), 10),
    (r"^feuillete$", (520, 7, 40, 37), 45),
    (r"pate feuilletee|feuillete", (390, 5.5, 36, 25), 230),
    (r"pate brisee", (420, 6, 45, 24), 230),
    (r"pate sablee", (450, 6, 55, 23), 230),
    (r"fond de tarte", (380, 6, 45, 19), 200),
    (r"gnocchi", (170, 4.5, 35, 1), 0),  # pâte fraîche de pomme de terre, pas des pâtes sèches
    (r"feuilles? de brick|^bricks?\b", (310, 9, 62, 2.5), 17),
    (r"pates|petes|spaghetti|tagliatelle|penne|macaroni|lasagne|crozets|nouilles", (355, 12.5, 71, 1.5), 0),
    (r"\briz\b", (350, 7, 78, 0.8), 0),
    (r"quinoa", (360, 13, 62, 6), 0),
    (r"semoule", (355, 12, 72, 1.5), 0),
    (r"boulgour", (345, 12, 69, 1.5), 0),
    (r"lentilles?", (330, 25, 50, 1.5), 180),
    (r"pois casses", (335, 23, 52, 1.5), 0),
    (r"haricots? rouges?", (115, 8.5, 15, 0.6), 0),
    (r"haricots? blancs?", (105, 7, 14, 0.5), 0),
    (r"pois chiches?", (140, 8, 18, 2.5), 0),
    (r"petits? pois", (80, 5.5, 10, 0.5), 0),
    (r"patates? douces?", (86, 1.6, 18, 0.1), 200),
    (r"pommes? de terre|puree$|patates?", (80, 2, 17, 0.1), 130),
    (r"grandes tranches de pain", (265, 9, 52, 2), 60),
    (r"pain de mie", (270, 8, 50, 4), 25),
    (r"pains? a burger|pains? burger|buns?", (280, 9, 50, 5), 55),
    (r"ciabatta|pain a bruschetta", (265, 9, 52, 2), 70),
    (r"baguette", (265, 9, 52, 2), 250),
    (r"pain complet", (245, 9, 44, 2.5), 200),
    (r"pain pita", (265, 9, 53, 1.5), 70),
    (r"pain de campagne", (265, 9, 52, 2), 40),
    (r"^pains?\b", (265, 9, 52, 2), 40),
    (r"petits wraps", (310, 8.5, 52, 7), 40),
    (r"fajitas", (310, 8.5, 52, 7), 45),
    (r"galettes? de (sarrasin|ble noir)|galettes? bretonnes?", (163, 5.3, 30.5, 2.1), 95),
    (r"tortilla|galettes? de ble|wraps?", (310, 8.5, 52, 7), 60),
    (r"crepes salees", (190, 6, 25, 7), 50),
    (r"\btuc\b", (480, 8, 62, 22), 0),
    (r"biscuits?", (390, 8, 80, 4), 8),
    (r"corn.?flakes", (375, 7, 84, 1), 0),
    (r"flocons d'avoine", (370, 13, 59, 7), 0),
    (r"chapelure", (350, 11, 70, 2), 0),
    (r"concentre de tomate", (90, 4.5, 15, 0.5), 140),
    (r"sauce tomate au basilic|arrabiata", (60, 1.5, 7, 2.5), 400),
    (r"tomates? sechees?", (250, 5, 20, 14), 8),
    (r"tomates? cerises?", (20, 0.9, 3, 0.2), 12),
    (r"grosse boite de tomates", (25, 1.2, 4, 0.2), 800),
    (r"tomates? pelees?|tomates? concassees?", (25, 1.2, 4, 0.2), 400),
    (r"coulis de tomate|puree de tomate|pulpe de tomate|sauce tomate|jus de tomate|passata",
     (32, 1.4, 5.5, 0.3), 0),
    (r"ketchup", (100, 1.5, 24, 0.1), 0),
    (r"pesto", (450, 5, 4, 45), 0),
    (r"mayonnaise", (700, 1, 1, 77), 0),
    (r"moutarde", (150, 7, 4, 11), 10),
    (r"vinaigrette", (450, 0, 2, 50), 0),
    (r"sauce soja", (60, 8, 6, 0), 0),
    (r"sauce nems", (100, 1, 23, 0), 0),
    (r"guacamole", (150, 2, 4, 14), 0),
    (r"avocats?", (160, 2, 2, 15), 150),
    (r"olives?", (160, 1, 2, 16), 4),
    (r"chocolat.*70", (580, 9, 33, 42), 0),
    (r"chocolat", (540, 7, 45, 35), 0),
    (r"cacao", (350, 20, 12, 21), 0),
    (r"noisettes?", (650, 15, 7, 62), 0),
    (r"poudre d'amandes?|amandes?", (620, 21, 7, 54), 0),
    (r"noix de cajou", (590, 18, 27, 46), 1.5),
    (r"noix de coco", (650, 7, 7, 64), 0),
    (r"cerneaux?\b", (680, 15, 7, 65), 2.5),  # un cerneau = une moitié de noix
    (r"noix$|^noix de (?!beurre|muscade)", (680, 15, 7, 65), 0),
    (r"graines? de courge", (560, 30, 11, 49), 0),
    (r"graines de sesame", (590, 18, 10, 50), 0),
    (r"pralines", (480, 6, 70, 20), 0),
    (r"compote", (60, 0.3, 13, 0.2), 0),
    (r"bananes?", (90, 1.1, 20, 0.3), 120),
    (r"pommes?\b", (53, 0.3, 12, 0.2), 150),
    (r"poires?\b", (55, 0.4, 12, 0.1), 150),
    (r"fraises?", (33, 0.7, 6, 0.3), 0),
    (r"framboises?", (45, 1.2, 5, 0.7), 0),
    (r"myrtilles?", (57, 0.7, 12, 0.3), 150),
    (r"jus d'(orange|ananas|pomme)", (45, 0.6, 10, 0.1), 0),
    (r"ananas", (50, 0.5, 11, 0.2), 0),
    (r"mangues?", (62, 0.7, 14, 0.3), 0),
    (r"melon", (34, 0.8, 7, 0.2), 800),
    (r"nectarines?|peches?\b|abricots?", (45, 1, 9, 0.3), 130),
    (r"oranges?", (46, 0.8, 9.5, 0.2), 150),
    (r"raisins? secs?", (300, 3, 70, 0.5), 0),
    (r"coulis de fruits", (70, 0.7, 16, 0.2), 0),
    (r"confiture", (150, 0.5, 36, 0), 0),
    (r"\bvin\b", (70, 0, 0.3, 0), 0),
    (r"biere", (45, 0.4, 3.5, 0), 0),
    (r"alcool fort|rhum|cognac|calvados", (230, 0, 0, 0), 0),
    (r"carottes?", (36, 0.8, 7, 0.2), 100),
    (r"oignons? tiges?|oignons? nouveaux?|cebette", (30, 1.5, 5, 0.2), 20),
    (r"oignons?", (40, 1, 8, 0.1), 100),
    (r"echalotes?", (60, 1.5, 12, 0.1), 25),
    (r"\bail\b", (130, 6, 24, 0.3), 5),
    (r"tomates?", (20, 0.9, 3, 0.2), 120),
    (r"courgettes?", (17, 1.3, 2, 0.2), 250),
    (r"poivrons?", (27, 1, 5, 0.3), 150),
    (r"poireaux?", (30, 1.5, 5, 0.3), 150),
    (r"champignons?", (22, 3, 1, 0.3), 15),
    (r"epinards?", (23, 2.9, 1, 0.4), 30),
    (r"brocolis?", (30, 3, 3, 0.4), 0),
    (r"haricots verts", (30, 2, 4, 0.2), 0),
    (r"chou", (25, 1.5, 4, 0.2), 0),
    (r"aubergines?", (25, 1, 4, 0.2), 250),
    (r"concombres?", (12, 0.6, 2, 0.1), 350),
    (r"navets?", (22, 0.9, 3.5, 0.1), 100),
    (r"celeri", (15, 0.7, 2, 0.2), 40),
    (r"fenouil", (20, 1.2, 3, 0.2), 250),
    (r"betteraves?", (45, 1.6, 8, 0.1), 150),
    (r"asperges?", (22, 2.2, 2, 0.2), 20),
    (r"potiron|courge|butternut|potimarron", (26, 1, 5, 0.1), 0),
    (r"\bmais\b", (100, 3, 18, 1.5), 285),
    (r"germes de soja", (25, 2.5, 2.5, 0.2), 200),
    (r"edamame|feves?\b", (120, 11, 9, 5), 0),
    (r"ratatouille", (60, 1.2, 6, 3), 0),
    (r"(melange|poelee) de legumes(?! secs)|legumes surgeles", (40, 2, 6, 0.4), 0),
    (r"laitue|salade|roquette|mache|mesclun", (15, 1.3, 1.5, 0.2), 300),
    (r"\bsel\b|saler|poivre|baies|epice|herbe|thym|laurier|persil|basilic|ciboulette|coriandre"
     r"|menthe|aneth|estragon|romarin|marjolaine|origan|cumin|curry|curcuma|paprika|piment"
     r"|muscade|cannelle|girofle|garni|gingembre|ras el|vanille|levure|bicarbonate|gelatine"
     r"|agar|edulcorant|stevia|sucrant|citron|tabasco|worcestershire|harissa|capres|cornichon"
     r"|colombo|tandoori|massale?|zaatar|sumac|cardamome|anis|badiane|safran", _ZERO, 0),
]
_ALIMENTS_RX = [(re.compile(p), m, pg) for p, m, pg in _ALIMENTS]

# Poids d'une cuillère (soupe, café) en grammes selon l'aliment ; 15 / 5 sinon.
_CUILLERES: dict[str, tuple[float, float]] = {
    "huile": (13, 4.5), "farine": (10, 3), "maizena": (10, 3), "fecule": (10, 3),
    "sucre": (15, 5), "cassonade": (15, 5), "miel": (21, 7), "agave": (21, 7), "sirop": (20, 7),
    "flocons": (8, 3), "parmesan": (8, 3), "cacao": (7, 2.5), "sesame": (9, 3),
    "nutella": (20, 10), "confiture": (20, 7), "beurre": (14, 5),
}

# Unités saisies → unité canonique.
_UNITES = {
    "g": "g", "gr": "g", "gramme": "g", "grammes": "g", "gramme(s)": "g",
    "kg": "kg", "kilo": "kg", "mg": "mg",
    "ml": "ml", "cl": "cl", "dl": "dl", "l": "l", "litre": "l", "litres": "l",
    "cs": "cs", "c.s": "cs", "c.s.": "cs", "cas": "cs", "c. a s": "cs", "c. a s.": "cs",
    "c.a.s": "cs", "c.a.s.": "cs", "c a s": "cs", "cuillere a soupe": "cs",
    "cuilleres a soupe": "cs", "cuil. a soupe": "cs", "c. a soupe": "cs", "cuillere": "cs",
    "cuilleres": "cs", "cuilleree a soupe": "cs", "cuillerees a soupe": "cs",
    "cuilleree a cafe": "cc", "cuillerees a cafe": "cc",
    "cc": "cc", "c.c": "cc", "c.c.": "cc", "cac": "cc", "c. a c": "cc", "c. a c.": "cc",
    "c.a.c": "cc", "c.a.c.": "cc", "c a c": "cc", "cuillere a cafe": "cc",
    "cuilleres a cafe": "cc", "cuil. a cafe": "cc", "c. a cafe": "cc",
    "cuillere a cafe rase": "cc", "cuillere a the": "cc",
    "pincee": "zero", "pincees": "zero", "pince": "zero", "pinces": "zero",
    "gousse": "gousse", "gousses": "gousse", "gousse(s)": "gousse",
    "verre": "verre", "verres": "verre", "tasse": "tasse", "tasses": "tasse",
    "poignee": "poignee", "poignees": "poignee", "noix": "noix", "noisette": "noix",
    "bouquet": "herbe", "bouquets": "herbe", "brin": "herbe", "brins": "herbe",
    "branche": "herbe", "branches": "herbe", "feuille": "feuille", "feuilles": "feuille",
    "feuilles(s)": "feuille", "tige": "herbe", "tiges": "herbe", "baton": "herbe",
    "batons": "herbe", "sp": "herbe", "zeste": "herbe", "jus": "herbe",
}
# Unités qui comptent des pièces (poids d'une pièce de l'aliment).
_UNITES_PIECE = {
    "unite", "unites", "piece", "pieces", "piece(s)", "petit", "petits", "grand", "grands",
    "gros", "boule", "boules", "filet", "filets", "filet(s)", "wrap", "wraps", "wrap(s)",
    "tranche", "tranches", "tranche(s)", "sachet", "sachets", "sachet(s)", "boite", "boites",
    "boite(s)", "pot", "pots", "pot(s)", "barquette", "barquettes", "paquet", "paquets",
    "rouleau", "rouleaux", "biscuits", "oeufs", "jaune(s)", "pave", "paves", "steak", "steaks",
    "morceau", "morceaux",
}
# Sachets et paquets : poids du conditionnement courant de l'aliment, plutôt
# que le poids d'une pièce (une pincée de fromage râpé n'est pas un sachet).
_CONDITIONNES = {"sachet", "sachets", "sachet(s)", "paquet", "paquets"}
_CONDITIONNEMENT: list[tuple[re.Pattern, float]] = [(re.compile(p), g) for p, g in (
    (r"fromages? a pizza|fromages? rape|(emmental|gruyere|mozzarella|comte|cheddar) rape", 150),
    (r"lardons?|allumettes", 200),
    (r"pates|spaghetti|tagliatelle|penne|macaroni|coquillettes|fusilli|gnocchi", 500),
    (r"salade|mache|roquette|mesclun|pousses", 125),
)]
# Poids par défaut d'une unité-pièce quand l'aliment n'a pas de poids de pièce.
_PIECE_DEFAUT = {"tranche": 20, "tranches": 20, "tranche(s)": 20, "boite": 400, "boites": 400,
                 "boite(s)": 400, "pot": 125, "pots": 125, "pot(s)": 125,
                 "morceau": 30, "morceaux": 30}

# Unités qui pèsent selon l'aliment, avant toute règle générale : une tranche
# de pain n'est pas le pain entier, une feuille de pâte n'est pas une herbe.
_POIDS_UNITE: dict[str, list[tuple[re.Pattern, float]]] = {
    "tranche": [(re.compile(r"baguette"), 15), (re.compile(r"pain complet"), 40)],
    "feuille": [(re.compile(r"loni"), 10), (re.compile(r"lasagne"), 18), (re.compile(r"brick"), 17)],
    "carre": [(re.compile(r"chocolat"), 8)],
    "boite": [(re.compile(r"sardine"), 95)],
}

_GRAMMES = {"g": 1, "kg": 1000, "mg": 0.001}
_VOLUMES = {"ml": 1, "cl": 10, "dl": 100, "l": 1000}

# Unité écrite en tête du libellé (« c. à soupe Huile », « g de pâtes »,
# « noix Beurre ») quand le champ unité est vide.
_UNITE_EN_TETE = re.compile(
    r"^(cuill?e?r[eé]e?s? a (?:soupe|cafe)|cuil\. a (?:soupe|cafe)|c\.? ?a\.? ?(?:soupe|cafe|s|c)\.?|cs|cc|kg|g|gr|mg"
    r"|ml|cl|dl|l|litres?|unites?|pieces?|pincees?|gousses?|tranches?|sachets?|boites?|pots?|verres?|tasses?"
    r"|poignees?|noix(?! de (?:cajou|coco|muscade))|noisette|brins?|feuilles?|bouquets?|morceaux?"
    r"|carres?(?= de chocolat))(?=\s|$)\s*(?:de |d')?")

_MAX_GRAMS = 5000  # garde-fou : au-delà, c'est une erreur de saisie → on ignore

# Fautes courantes des libellés (après minuscules et accents retirés).
_FAUTES = [(re.compile(a), b) for a, b in (
    (r"\bsarasin\b", "sarrasin"),
    (r"(?<![a-z])eufs?\b", "oeufs"),       # « Éuf » : le « Œ » perdu à l'import
    (r"\bmozarell?a", "mozzarella"),
    (r"\bmozzarela\b", "mozzarella"),
    (r"\bemmenthal", "emmental"),
    (r"\bparmesant\b", "parmesan"),
    (r"\bgruy[ie]re?\b", "gruyere"),
    (r"\bcourgete", "courgette"),
    (r"\bchampigon", "champignon"),
)]


@lru_cache(maxsize=16384)            # les mêmes noms reviennent des milliers de fois
def _norm(s: str | None) -> str:
    s = html.unescape(str(s or "")).lower()
    s = s.replace("œ", "oe").replace("æ", "ae").replace("’", "'").replace("\xa0", " ")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"\b(sans|non) sucre.*", "", s)
    for rx, bon in _FAUTES:
        s = rx.sub(bon, s)
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=8192)
def _aliment(label: str) -> tuple[tuple[float, float, float, float], float] | None:
    """(macros pour 100 g, poids d'une pièce) du premier aliment reconnu."""
    n = _norm(label)
    for rx, macros, piece in _ALIMENTS_RX:
        if rx.search(n):
            return macros, piece
    return None


def _match_food(label: str) -> tuple[float, float, float, float] | None:
    """Macros pour 100 g de l'aliment reconnu dans le libellé, None sinon."""
    a = _aliment(label)
    return a[0] if a else None


_NOMBRE = r"\d+(?:\.\d+)?"


def _quantite(quantite) -> tuple[float | None, str]:
    """(nombre, reste) d'une quantité saisie : « 2 », « 1/2 », « 1 1/2 »,
    « 2-3 » (→ 2), « 90g » ou « 1 cuillère à soupe » (reste = l'unité)."""
    s = _norm(quantite if quantite is not None else "").replace(",", ".")
    if not s:
        return None, ""
    m = re.match(rf"({_NOMBRE})\s+(\d+)/(\d+)(?![\d.])", s)  # « 1 1/2 »
    if m and float(m.group(3)):
        return float(m.group(1)) + float(m.group(2)) / float(m.group(3)), s[m.end():].strip()
    m = re.match(rf"({_NOMBRE})\s*/\s*({_NOMBRE})", s)
    if m:
        q = float(m.group(1)) / float(m.group(2)) if float(m.group(2)) else None
        return q, s[m.end():].strip()
    m = re.match(rf"({_NOMBRE})(?:\s*(?:-|a)\s*{_NOMBRE})?", s)  # « 2-3 » → 2
    if m:
        return float(m.group(1)), s[m.end():].strip()
    return None, s


def _unite(unite: str, n: str) -> tuple[str, str]:
    """(unité canonique ou brute normalisée, libellé sans l'unité de tête)."""
    u = _norm(unite)
    if u:
        canon = _UNITES.get(u) or _UNITES.get(u.rstrip("."))
        if canon is None and u.startswith("cuil"):  # saisies abîmées (« cuillère àéº »)
            canon = "cc" if ("cafe" in u or "the" in u) else "cs"
        return canon or u.rstrip("."), n
    m = _UNITE_EN_TETE.match(n)
    if not m:
        return "", n
    brute = m.group(1).rstrip(".")
    reste = n[m.end():].strip() or n
    brute = re.sub(r"^c\.? ?a\.? ?s$", "cs", brute)
    brute = re.sub(r"^c\.? ?a\.? ?c$", "cc", brute)
    return _UNITES.get(brute, _UNITES.get(brute.rstrip("s"), brute.rstrip("s"))), reste


def _lire(quantite, unite: str, label: str) -> tuple[float | None, str, str]:
    """(nombre, unité canonique, libellé sans unité) d'un ingrédient ; une
    unité écrite dans la quantité (« 90g ») vaut si le champ unité est vide."""
    qty, reste = _quantite(quantite)
    u, nom = _unite((unite or "").strip() or reste, _norm(label))
    return qty, u, nom


def _to_grams(quantite, label: str, unite: str = "") -> float | None:
    """Convertit (quantité, libellé, unité) en grammes. None si indéterminable."""
    return _convertir(quantite, label, unite)[0]


def _conditionnement(nom: str) -> float | None:
    for rx, g in _CONDITIONNEMENT:
        if rx.search(nom):
            return g
    return None


def _convertir(quantite, label: str, unite: str = "") -> tuple[float | None, str, str]:
    """(grammes ou None, hypothèse de poids à afficher, raison si non chiffré)."""
    qty, u, nom = _lire(quantite, unite, label)
    n = _norm(label)
    a = _aliment(nom)
    piece = a[1] if a else 0
    q = qty if qty is not None else 1
    grams: float | None = None
    hypothese = ""

    poids_unite = next((g for rx, g in _POIDS_UNITE.get(re.sub(r"(\(s\)|s)$", "", u), []) if rx.search(nom)), None)
    if poids_unite is not None and qty is not None:
        grams = qty * poids_unite
    elif u in _GRAMMES or u in _VOLUMES:
        if qty is None:
            return None, "", "sans quantité"  # « g de farine » sans nombre
        grams = qty * _GRAMMES[u] if u in _GRAMMES else qty * _VOLUMES[u] * (0.92 if "huile" in nom else 1)
    elif u in ("cs", "cc"):
        poids = 15 if u == "cs" else 5
        for k, (cs, cc) in _CUILLERES.items():
            if k in nom:
                poids = cs if u == "cs" else cc
                break
        grams = q * poids
    elif u == "gousse":
        grams = q * 5
    elif u == "verre":
        grams = q * (180 if "lentille" in nom else 150)
    elif u == "tasse":
        grams = q * (150 if "myrtille" in nom else 240)
    elif u == "poignee":
        grams = q * 30
    elif u == "noix":
        grams = q * 10
    elif u in ("herbe", "feuille", "zero"):
        if "salade" in nom or "laitue" in nom:
            grams = q * 10
        elif "celeri" in nom:
            grams = q * 40
        elif "huile" in nom or "beurre" in nom:
            grams = q * 10
        else:
            grams = 0
    elif re.search(r"(\d+)\s*g\b", u):  # « environ 300 g sans les extrémités »
        grams = float(re.search(r"(\d+)\s*g\b", u).group(1))
    elif qty is None:
        return None, "", "sans quantité"
    elif u in _CONDITIONNES and _conditionnement(nom):
        poids = _conditionnement(nom)
        grams = qty * poids
        hypothese = f"{qty:g} {u.rstrip('s')} = {grams:g} g (conditionnement courant de {poids:g} g)"
    elif not u or u in _UNITES_PIECE:
        if re.match(r"dl de", n):
            grams = qty * 100
        elif not u and qty >= 50 and (not piece or qty * piece > _MAX_GRAMS):
            grams = qty  # « 500 farine », « 800 pommes de terre » : des grammes
        elif piece:
            grams = qty * piece
        elif u in _PIECE_DEFAUT:
            grams = qty * _PIECE_DEFAUT[u]
        else:
            return None, "", "poids inconnu"
    else:
        return None, "", f"unité « {unite or u} » inconnue"
    if grams is None:
        return None, "", "sans quantité"
    if grams > _MAX_GRAMS:
        return None, "", "quantité aberrante"
    if qty is None and grams and not hypothese:
        hypothese = f"sans quantité, 1 {unite.strip() or u} supposé = {grams:g} g"
    return grams, hypothese, ""


_NIVEAUX = ("Bonne", "Moyenne", "Mauvaise")

# Protéines par part : un aliment non pesé sous ce taux (g pour 100 g) ne les
# fausse pas (huile, crème, oignon) ; au-delà des maxima, c'est le nombre de
# parts ou une quantité qui est faux, pas un plat copieux.
_PROT_NEGLIGEABLE = 3
_KCAL_MAX_PART = 1100
_PROT_MAX_PART = 70


def estimate_nutrition(ingredients: list[dict], servings: int = 4) -> dict | None:
    """Estime les valeurs nutritionnelles PAR PART à partir des ingrédients.

    Renvoie {calories, proteines, glucides, lipides, matched, total, source,
    confiance, non_chiffres, hypotheses} ou None si rien d'exploitable.
    `matched/total` = qualité du calcul ; un ingrédient sans apport (sel,
    épices, eau) compte comme reconnu. `non_chiffres` liste les aliments
    caloriques reconnus mais sans poids (« Huile d'olive : sans quantité »,
    « œufs : unité « pt » inconnue ») : chacun fait perdre un niveau de
    confiance (deux au plus). `hypotheses` liste les poids supposés
    (sachet, paquet) à montrer avec l'estimation. `doutes` liste ce qui rend
    les PROTÉINES peu fiables : aliment non reconnu, aliment protéiné sans
    poids, valeur par part invraisemblable. Vide = protéines fiables.
    """
    if not ingredients or servings <= 0:
        return None
    tot = {"calories": 0.0, "proteines": 0.0, "glucides": 0.0, "lipides": 0.0}
    matched = 0
    utiles = 0
    non_chiffres: list[str] = []
    hypotheses: list[str] = []
    doutes: list[str] = []
    for ing in ingredients:
        label = ing.get("comme") or ing.get("nom", "")      # « comme » : corrigé par quelqu'un
        _, _, nom = _lire(ing.get("quantite", ""), ing.get("unite", "") or "", label)
        a = _aliment(nom)
        if a is None:
            doutes.append(f"{str(label).strip()} : non reconnu")
            continue
        macros = a[0]
        if macros == _ZERO:
            matched += 1
            continue
        grams, hypothese, raison = _convertir(ing.get("quantite", ""), label, ing.get("unite", "") or "")
        if grams is None:
            non_chiffres.append(f"{str(label).strip()} : {raison}")
            if macros[1] >= _PROT_NEGLIGEABLE and "sesame" not in nom:  # pincée de décor
                doutes.append(non_chiffres[-1])
            continue
        grams *= ing.get("facteur") or 1
        if hypothese:
            hypotheses.append(f"{str(label).strip()} : {hypothese}")
        matched += 1
        utiles += 1
        f = grams / 100.0
        tot["calories"] += macros[0] * f
        tot["proteines"] += macros[1] * f
        tot["glucides"] += macros[2] * f
        tot["lipides"] += macros[3] * f
    if utiles == 0:
        return None
    ratio = matched / len(ingredients)
    niveau = 0 if ratio >= 0.7 else (1 if ratio >= 0.4 else 2)
    niveau = min(2, niveau + min(2, len(non_chiffres)))
    if tot["calories"] / servings > _KCAL_MAX_PART or tot["proteines"] / servings > _PROT_MAX_PART:
        niveau = 2
        doutes.append("valeur par part trop élevée, portions ou quantités à vérifier")
    return {
        "calories": round(tot["calories"] / servings),
        "proteines": round(tot["proteines"] / servings, 1),
        "glucides": round(tot["glucides"] / servings, 1),
        "lipides": round(tot["lipides"] / servings, 1),
        "matched": matched,
        "total": len(ingredients),
        "source": "estimation",
        "confiance": _NIVEAUX[niveau],
        "non_chiffres": non_chiffres,
        "hypotheses": hypotheses,
        "doutes": doutes,
    }
