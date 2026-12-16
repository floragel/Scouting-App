"""Season reference data shown on the "Season rules" page (/season).

Every text is an (English, French) pair; `localize()` picks one for the reader.
2026 comes from the REBUILT game manual (section 6 and 8, latest Team Updates).
2027 is what FIRST and the community had published before the January 9, 2027
kickoff; items marked `reported` come from third-party summaries, not FIRST itself.
Update this file when the 2027 manual is out.
"""
import datetime

KICKOFF_2027 = datetime.datetime(2027, 1, 9, 17, 0, tzinfo=datetime.timezone.utc)  # 12:00 ET


def _l(en, fr):
    return (en, fr)


SEASONS = {
    2026: {
        'game': 'REBUILT',
        'sponsor': 'Haas',
        'status': 'released',
        'tagline': _l('Score FUEL in your HUB while it is active, then climb the TOWER.',
                      'Marquez du FUEL dans votre HUB quand il est actif, puis montez sur la TOUR.'),
        'summary': _l(
            'Two alliances of three robots play 2 min 40 s matches. Robots collect foam balls (FUEL) and shoot '
            'them into their alliance HUB, which is only active during some parts of the match, then climb the '
            'TOWER at the end.',
            'Deux alliances de trois robots jouent des matchs de 2 min 40 s. Les robots ramassent des balles en '
            'mousse (FUEL) et les tirent dans le HUB de leur alliance, qui n’est actif qu’à certains moments, '
            'puis montent sur la TOUR à la fin.'),
        # Match timeline, seconds. `hub`: which hubs count during the segment.
        'timeline': [
            {'name': _l('Auto', 'Auto'), 's': 20, 'hub': 'both',
             'note': _l('Robots run alone. Both hubs active.', 'Les robots sont seuls. Les deux hubs sont actifs.')},
            {'name': _l('Transition', 'Transition'), 's': 10, 'hub': 'both',
             'note': _l('Drivers take over. Both hubs active.', 'Les pilotes prennent la main. Les deux hubs sont actifs.')},
            {'name': _l('Shift 1', 'Shift 1'), 's': 25, 'hub': 'b',
             'note': _l('Only one hub counts: the alliance that scored less in auto.',
                        'Un seul hub compte : celui de l’alliance qui a moins marqué en auto.')},
            {'name': _l('Shift 2', 'Shift 2'), 's': 25, 'hub': 'a', 'note': _l('Hubs swap.', 'Les hubs s’échangent.')},
            {'name': _l('Shift 3', 'Shift 3'), 's': 25, 'hub': 'b', 'note': _l('Hubs swap.', 'Les hubs s’échangent.')},
            {'name': _l('Shift 4', 'Shift 4'), 's': 25, 'hub': 'a', 'note': _l('Hubs swap.', 'Les hubs s’échangent.')},
            {'name': _l('Endgame', 'Fin de match'), 's': 30, 'hub': 'both',
             'note': _l('Both hubs active. Time to climb.', 'Les deux hubs sont actifs. C’est le moment de monter.')},
        ],
        'hub_rule': _l(
            'The alliance that scores more FUEL in auto has its hub turned off first (Shift 1); a tie is broken at '
            'random by the field. FUEL keeps counting for 3 s after a hub turns off.',
            'L’alliance qui marque le plus de FUEL en auto voit son hub s’éteindre en premier (Shift 1) ; en cas '
            'd’égalité, le terrain tire au sort. Le FUEL compte encore 3 s après l’extinction d’un hub.'),
        'scoring': [
            {'what': _l('FUEL in an active hub', 'FUEL dans un hub actif'), 'auto': '1', 'teleop': '1',
             'note': _l('0 in an inactive hub', '0 dans un hub inactif')},
            {'what': _l('TOWER level 1', 'TOUR niveau 1'), 'auto': '15', 'teleop': '10',
             'note': _l('Auto: 2 robots max', 'Auto : 2 robots max')},
            {'what': _l('TOWER level 2', 'TOUR niveau 2'), 'auto': '–', 'teleop': '20',
             'note': _l('Bumpers above the low rung', 'Pare-chocs au-dessus du barreau bas')},
            {'what': _l('TOWER level 3', 'TOUR niveau 3'), 'auto': '–', 'teleop': '30',
             'note': _l('Bumpers above the mid rung', 'Pare-chocs au-dessus du barreau du milieu')},
        ],
        'rp': [
            {'name': 'Win', 'value': '3 RP', 'desc': _l('Tie: 1 RP.', 'Égalité : 1 RP.')},
            {'name': 'ENERGIZED', 'value': '1 RP', 'desc': _l('100 FUEL in an active hub.', '100 FUEL dans un hub actif.')},
            {'name': 'SUPERCHARGED', 'value': '1 RP', 'desc': _l('360 FUEL in an active hub.', '360 FUEL dans un hub actif.')},
            {'name': 'TRAVERSAL', 'value': '1 RP', 'desc': _l('50 TOWER points.', '50 points de TOUR.')},
        ],
        'rp_note': _l('Regional and district thresholds; championship values are set by Team Updates.',
                      'Seuils des régionaux et districts ; ceux du championnat sont fixés par les Team Updates.'),
        'field': [
            _l('About 27 × 54 ft, split into two alliance zones and a neutral zone.',
               'Environ 8,2 × 16,5 m, en deux zones d’alliance et une zone neutre.'),
            _l('Each side has a HUB, a TOWER, an OUTPOST (corral and chute), a DEPOT, BUMPS and TRENCHES.',
               'Chaque côté a un HUB, une TOUR, un OUTPOST (enclos et goulotte), un DEPOT, des BUMPS et des TRENCHES.'),
            _l('504 FUEL (5.91 in foam balls): 24 per depot, 24 per outpost chute, up to 8 preloaded per robot, '
               'the rest in the neutral zone.',
               '504 FUEL (balles en mousse de 15 cm) : 24 par depot, 24 par goulotte d’outpost, jusqu’à 8 '
               'préchargées par robot, le reste en zone neutre.'),
        ],
        'robot': [
            _l('Frame perimeter: 110 in max.', 'Périmètre du châssis : 110 po (279 cm) max.'),
            _l('Height: 30 in max, at the start and during the match.', 'Hauteur : 30 po (76 cm) max, au départ et en match.'),
            _l('Extension: 12 in max beyond the frame, one side at a time.',
               'Extension : 12 po (30 cm) max hors du châssis, d’un seul côté à la fois.'),
            _l('Weight: 115 lb max without bumpers and battery.', 'Poids : 115 lb (52 kg) max sans pare-chocs ni batterie.'),
            _l('Bumpers in the alliance colour, 2.5–5.75 in above the floor.',
               'Pare-chocs aux couleurs de l’alliance, entre 6,4 et 14,6 cm du sol.'),
        ],
        'penalties': [
            {'name': _l('Minor foul', 'Faute mineure'), 'value': '5', 'desc': _l('points to the other alliance', 'points pour l’autre alliance')},
            {'name': _l('Major foul', 'Faute majeure'), 'value': '15', 'desc': _l('points to the other alliance', 'points pour l’autre alliance')},
            {'name': _l('Yellow card', 'Carton jaune'), 'value': '!', 'desc': _l('warning; a second one becomes red', 'avertissement ; un deuxième devient rouge')},
            {'name': _l('Red card', 'Carton rouge'), 'value': '0', 'desc': _l('team disqualified from the match', 'équipe disqualifiée du match')},
        ],
        'scouting_tips': [
            _l('Count FUEL shot in teleop and rate accuracy: only shots in an active hub score, so timing matters.',
               'Comptez le FUEL tiré en téléop et notez la précision : seuls les tirs dans un hub actif comptent, le timing compte donc.'),
            _l('Note who wins auto: it decides which hub turns off first.',
               'Notez qui gagne l’auto : c’est ce qui décide quel hub s’éteint en premier.'),
            _l('A level 3 climb (30) is worth as much as 30 FUEL. Track climb level and how reliable it is.',
               'Une montée niveau 3 (30) vaut autant que 30 FUEL. Suivez le niveau de montée et sa fiabilité.'),
        ],
        'sources': [
            ['FIRST – 2026 Game Manual', 'https://firstfrc.blob.core.windows.net/frc2026/Manual/2026GameManual.pdf'],
            ['frcmanual.com – Game details', 'https://www.frcmanual.com/2026/game-details'],
            ['Wikipedia – Rebuilt (FIRST)', 'https://en.wikipedia.org/wiki/Rebuilt_(FIRST)'],
        ],
    },
    2027: {
        'game': 'BIOCORE',
        'sponsor': 'Haas',
        'status': 'preview',
        'kickoff': KICKOFF_2027,
        'tagline': _l('Revealed at kickoff on January 9, 2027.', 'Dévoilé au kickoff le 9 janvier 2027.'),
        'summary': _l(
            'BIOCORE is the 2027 game, part of the FIRST CANOPY season. FIRST describes it as a challenge about '
            'what sustains life on Earth. The field, scoring and manual stay secret until kickoff.',
            'BIOCORE est le jeu 2027, dans la saison FIRST CANOPY. FIRST le présente comme un défi sur ce qui '
            'fait vivre la Terre. Le terrain, le pointage et le manuel restent secrets jusqu’au kickoff.'),
        'known': [
            {'text': _l('Kickoff: Saturday January 9, 2027 at noon ET, on the FRC YouTube channel.',
                        'Kickoff : samedi 9 janvier 2027 à midi (heure de l’Est), sur la chaîne YouTube FRC.'), 'reported': False},
            {'text': _l('SystemCore replaces the roboRIO as the robot controller; one is in the 2027 kit.',
                        'Le SystemCore remplace le roboRIO comme contrôleur du robot ; il y en a un dans le kit 2027.'), 'reported': False},
            {'text': _l('The 2027 Driver Station only works with SystemCore.',
                        'La Driver Station 2027 ne fonctionne qu’avec le SystemCore.'), 'reported': True},
            {'text': _l('A single type of game piece, and robots may hold more than one at a time.',
                        'Un seul type d’élément de jeu, et les robots pourront en tenir plus d’un à la fois.'), 'reported': True},
            {'text': _l('The REV A301 motor becomes legal.', 'Le moteur REV A301 devient légal.'), 'reported': True},
        ],
        'unknown': [
            _l('Field layout and game pieces', 'Le terrain et les éléments de jeu'),
            _l('Scoring and ranking points', 'Le pointage et les points de classement'),
            _l('Robot size, weight and bumper rules', 'Les règles de taille, de poids et de pare-chocs'),
            _l('District championship dates', 'Les dates des championnats de district'),
        ],
        'dates': [
            {'date': '2026-11-12', 'what': _l('Virtual kit, part 1', 'Kit virtuel, partie 1')},
            {'date': '2027-01-09', 'what': _l('Kickoff and game reveal, virtual kit part 2', 'Kickoff et dévoilement du jeu, kit virtuel partie 2')},
            {'date': '2027-01-13', 'what': _l('Official Q&A opens', 'Ouverture du Q&R officiel')},
            {'date': '2027-01-21', 'what': _l('Payment for added events', 'Paiement des événements ajoutés')},
            {'date': '2027-02-04', 'what': _l('Dean’s List and Woodie Flowers submissions close', 'Fin des dépôts Dean’s List et Woodie Flowers')},
            {'date': '2027-02-11', 'what': _l('Impact Award submissions close', 'Fin des dépôts du prix Impact')},
            {'date': '2027-02-20', 'what': _l('Week 0 events', 'Événements de la semaine 0')},
            {'date': '2027-03-03', 'what': _l('Competition season starts (week 1)', 'Début des compétitions (semaine 1)')},
            {'date': '2027-04-18', 'what': _l('Last regular week (week 7)', 'Dernière semaine régulière (semaine 7)')},
            {'date': '2027-04-28', 'what': _l('FIRST Championship, Houston (to May 1)', 'Championnat FIRST à Houston (jusqu’au 1er mai)')},
        ],
        'new_events': [
            {'name': 'Canadian Rockies Regional', 'where': 'Calgary, AB', 'week': 5, 'note': _l('Returns, first time since 2019', 'De retour, une première depuis 2019')},
            {'name': 'Buffalo Niagara Regional', 'where': 'Buffalo, NY', 'week': 7, 'note': _l('New', 'Nouveau')},
            {'name': 'Western Europe Regional', 'where': 'Eindhoven, NL', 'week': 5, 'note': _l('New', 'Nouveau')},
            {'name': 'Intermountain West Regional', 'where': 'Nampa, ID', 'week': None, 'note': _l('Merges Utah and Idaho', 'Fusionne l’Utah et l’Idaho')},
            {'name': 'Tiangong Regional', 'where': 'Guangzhou, CN', 'week': 3, 'note': _l('New', 'Nouveau')},
            {'name': 'Arizona Valley Regional', 'where': 'Tempe, AZ', 'week': 3, 'note': _l('Returns', 'De retour')},
        ],
        'prepare': [
            _l('Watch the kickoff together and read the manual the same day.',
               'Regardez le kickoff ensemble et lisez le manuel le jour même.'),
            _l('In Scouting form, pick 2027, hide the 2026 questions and add counters for the new game. '
               'Everyone’s phone gets the new form right away, even offline after one visit.',
               'Dans Formulaire de scouting, choisissez 2027, masquez les questions 2026 et ajoutez des compteurs '
               'pour le nouveau jeu. Tous les téléphones reçoivent le nouveau formulaire tout de suite, même hors '
               'ligne après une visite.'),
            _l('Set how many points each action is worth so predictions and data quality work from week 1.',
               'Indiquez combien vaut chaque action pour que les prédictions et le contrôle de qualité marchent dès la semaine 1.'),
            _l('Run a practice round at week 0 to train new scouts.',
               'Faites un essai à la semaine 0 pour former les nouveaux scouts.'),
        ],
        'sources': [
            ['FIRST – BIOCORE game & season', 'https://www.firstinspires.org/programs/frc/game-and-season'],
            ['FIRST – 2027 events', 'https://www.firstinspires.org/community-blog/2026-biocore-events-for-2027'],
            ['LearnFRC – BIOCORE before kickoff', 'https://learnfrc.com/blog/frc-2027-biocore'],
            ['LearnFRC – 2027 calendar', 'https://learnfrc.com/blog/frc-2027-season-calendar'],
        ],
    },
}


def localize(value, lang):
    """Pick the reader's language in a nested structure of (en, fr) pairs."""
    if isinstance(value, tuple) and len(value) == 2 and all(isinstance(v, str) for v in value):
        return value[1] if lang == 'fr' else value[0]
    if isinstance(value, dict):
        return {k: localize(v, lang) for k, v in value.items()}
    if isinstance(value, list):
        return [localize(v, lang) for v in value]
    return value


def get(year, lang='en'):
    data = SEASONS.get(int(year)) if year else None
    return localize(data, lang) if data else None


def known_years():
    return sorted(SEASONS)


def upcoming(now=None):
    """The next season whose kickoff has not happened yet, with days left, or None."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    for year in known_years():
        k = SEASONS[year].get('kickoff')
        if k and k > now:
            return {'year': year, 'game': SEASONS[year]['game'], 'kickoff': k,
                    'days': (k - now).days, 'iso': k.isoformat()}
    return None
