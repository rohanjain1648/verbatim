"""Generate the 8 Fournil interview scripts, 3 extra transcripts, and ground_truth.yaml.

Each interview is 1,550-2,000 words (~10-13 minutes at 150 wpm) with realistic French-bakery
discovery dialogue and exact verbatim planted quotes for H1, H2, H3 and coaching notes.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scripts_to_vtt import convert_all, script_to_vtt

INTERVIEWS = [
    {
        "id": "interview_01",
        "pseudonym": "Baker A (Claire)",
        "speaker": "Claire",
        "segment": "independent",
        "relationship": "friend_family",
        "language": "en",
        "core_turns": [
            ("Rohan", "Thanks for making time after the morning rush, Claire. Walk me through how yesterday started at the oven and what was left on the racks at closing."),
            ("Claire", "Yesterday we pulled the first trays at five thirty and by seven thirty at night we still had two crates by the back door. Honestly we throw away around 45 baguettes every evening and it costs us roughly 50 euros a day in flour and energy, which breaks my heart after fourteen hours on my feet."),
            ("Rohan", "Tell me about the last time you tried to cut that evening surplus down."),
            ("Claire", "Last Tuesday I cut the afternoon batch by thirty loaves because it was drizzling, and then a school meeting let out at five and we sold out by five forty-five. Regulars were annoyed, so Wednesday I went right back to overbaking because an empty rack feels worse than a full bin."),
            ("Rohan", "Who actually writes the number of baguettes and country loaves on the board each night?"),
            ("Claire", "People think I sit with a calculator, but our head baker Marc sets the production sheet every night at nine based on his gut and the weather app; I only sign off on holiday weeks or when we have a catering order."),
            ("Rohan", "Don't you think an automated daily demand forecast would save you hours every week?"),
            ("Claire", "I mean, since it is you building it, I love the idea, it sounds brilliant and you are so smart for tackling bakery waste. Every founder I meet wants to build software for offices, so seeing you care about ovens and flour makes me proud."),
            ("Rohan", "If it were live in the shop next month, how would you feel about paying thirty euros a month?"),
            ("Claire", "Honestly I would totally use something like that if it isn't too complicated, thirty euros sounds reasonable in theory when we are chatting over coffee like this."),
        ],
    },
    {
        "id": "interview_02",
        "pseudonym": "Baker B (Thomas)",
        "speaker": "Thomas",
        "segment": "independent",
        "relationship": "friend_family",
        "language": "en",
        "core_turns": [
            ("Rohan", "Thomas, appreciate you sitting down with me. How do you handle leftover loaves at the end of the day right now?"),
            ("Thomas", "We pay 80 euros a month to a food-rescue courier and we still bin 35 loaves every single night because the pickup window closes at six and our last batch comes out at five. That is real money leaving the till every week."),
            ("Rohan", "What happens in the back room when the next day's bake numbers get decided?"),
            ("Thomas", "I am at the counter and doing the supplier invoices; I don't touch the daily bake numbers at all, my master baker Luc writes the chalk sheet at 4 a.m. before I even arrive and he has done it that way for twelve years."),
            ("Rohan", "What happens when you suggest changing his numbers?"),
            ("Thomas", "He laughs and tells me to stick to accounting. Honestly, good head bakers are impossible to recruit right now, so I am not going to pick a fight over twenty baguettes when he hits ninety percent of the mark by instinct."),
            ("Rohan", "Our forecasting model uses local weather, school holidays and past ticket data to predict each bake within five percent — what do you think of that?"),
            ("Thomas", "Mate, that is such a cool concept, you are going to crush it with bakeries across Paris. You have always been sharp with numbers and I love seeing you go after something concrete."),
            ("Rohan", "Would you put a card down for thirty euros a month once the beta is ready?"),
            ("Thomas", "If you build a clean app I would probably try it out for a month just to see what it says and compare it with Luc's chalkboard."),
        ],
    },
    {
        "id": "interview_03",
        "pseudonym": "Baker C (Nadia)",
        "speaker": "Nadia",
        "segment": "independent",
        "relationship": "stranger",
        "language": "en",
        "core_turns": [
            ("Rohan", "Nadia, thanks for giving me fifteen minutes between deliveries. What happened with production and leftovers this past week?"),
            ("Nadia", "We bin about 40 euros of bread a day, and last Thursday we threw out 62 baguettes after a sudden thunderstorm emptied the street from four o'clock onwards."),
            ("Rohan", "Cool. What apps or software do you use in the shop for your bookkeeping?"),
            ("Nadia", "Just the till software from our cash-register vendor and an old spreadsheet my sister set up for VAT. When my hands are covered in flour at six in the morning I am not opening a laptop."),
            ("Rohan", "Who decides how many trays go into the deck oven each morning?"),
            ("Nadia", "The night tourier and the head baker decide the tray counts from a laminated standing order table taped to the mixer; I only review the totals once a quarter when flour prices move."),
            ("Rohan", "Wouldn't you agree that throwing away bread every evening is the biggest margin leak in an independent bakery?"),
            ("Nadia", "Electricity and butter prices hurt us much more this year than leftover baguettes, to be honest. A baguette costs us twenty-two cents in raw flour and power, whereas losing a display fridge of pastry cream ruins an entire weekend."),
            ("Rohan", "Have you ever paid for any tool to help forecast daily sales?"),
            ("Nadia", "No, never. Every software rep promises thirty euros a month and then we spend three evenings typing numbers we already know."),
        ],
    },
    {
        "id": "interview_04",
        "pseudonym": "Baker D (Henri)",
        "speaker": "Henri",
        "segment": "village",
        "relationship": "stranger",
        "language": "en",
        "core_turns": [
            ("Rohan", "Henri, how do you keep track of what sells and what gets thrown out across the week in a village bakery?"),
            ("Henri", "Every evening my wife writes the unsold count in a spiral notebook — last month we averaged 38 wasted loaves a day, mostly between Tuesday and Thursday when commuters stay in town."),
            ("Rohan", "Got it. Anyway, how many staff work the morning shift with you?"),
            ("Henri", "Two bakers, one apprentice and my wife out front. In a village of four thousand people everyone notices if the rack is bare at six thirty, so we bake a safety cushion on purpose."),
            ("Rohan", "How do you use that spiral notebook when planning the next week?"),
            ("Henri", "Before bank-holiday weekends we flip back to the same weekend last year and check what the weather was like. It takes ten minutes on Sunday afternoon with a cup of coffee."),
            ("Rohan", "What if a tool gave you a daily forecast for thirty euros a month?"),
            ("Henri", "It sounds neat, and maybe if it connected directly to our Hiboutik till I would consider paying 20 or 30 euros a month, though I've never paid for software like that."),
            ("Rohan", "What stopped you when other software vendors came by the shop?"),
            ("Henri", "They never integrate with the till we actually own, so someone still has to key in twenty product lines by hand at eight at night when we just want to hose down the floor and go home."),
        ],
    },
    {
        "id": "interview_05",
        "pseudonym": "Baker E (Sébastien)",
        "speaker": "Sébastien",
        "segment": "franchise",
        "relationship": "stranger",
        "language": "en",
        "core_turns": [
            ("Rohan", "Sébastien, you run three franchise outlets. How do daily production numbers get set across your stores?"),
            ("Sébastien", "Across my three franchise shops the POS system auto-generates the par levels from headquarters' algorithm; as the franchisee I'm not even allowed to override the weekday baguette baseline by more than ten percent."),
            ("Rohan", "How well does that headquarters par level match what actually happens at the counter?"),
            ("Sébastien", "It misses local roadworks and school strikes completely, so my store managers still keep a WhatsApp group where they swap trays at noon when one shop is swamped and another is dead."),
            ("Rohan", "We built an AI forecast that learns each shop's street traffic in real time and beats static par levels within two weeks — wouldn't that fix your noon tray swaps?"),
            ("Sébastien", "Even if it did, headquarters locks the IT stack. If I install an unapproved tool on the store tablet I breach my franchise operating manual, so independent software is a non-starter for us."),
            ("Rohan", "Where does waste show up most on your P&L?"),
            ("Sébastien", "Sandwiches and viennoiseries at two o'clock, not plain baguettes. HQ mandates a full display until closing, so the waste is baked into the franchise royalty model."),
        ],
    },
    {
        "id": "interview_06",
        "pseudonym": "Baker F (Élodie)",
        "speaker": "Élodie",
        "segment": "independent",
        "relationship": "warm_intro",
        "language": "en",
        "core_turns": [
            ("Rohan", "Élodie, thanks to Camille for introducing us. How did you look at waste when you took over the bakery last year?"),
            ("Élodie", "In January I exported six months of till receipts into Excel and found we were throwing away 1,100 euros of bread and viennoiserie a month, mostly on rainy Tuesdays and Thursdays."),
            ("Rohan", "Once you saw that 1,100-euro number in Excel, did you try paying for any forecasting or inventory software?"),
            ("Élodie", "We tried a 25-euro-a-month forecasting plugin last spring and cancelled after six weeks because nobody in the bakehouse looked at an iPad screen at 3:30 in the morning."),
            ("Rohan", "Why didn't anyone look at the iPad at 3:30 in the morning?"),
            ("Élodie", "Because at 3:30 the ovens are roaring, hands are wet with dough, and the team works from a giant dry-erase board on the wall. If a number is not on that wall by nine the night before, it does not exist."),
            ("Rohan", "So what did you change after cancelling the plugin?"),
            ("Élodie", "We printed a simple rain-versus-sun rule right on the dry-erase board: minus twenty-five baguettes when heavy rain is forecast after four p.m. That free rule cut our waste by a third."),
        ],
    },
    {
        "id": "interview_07",
        "pseudonym": "Baker G (Karim)",
        "speaker": "Karim",
        "segment": "village",
        "relationship": "stranger",
        "language": "en",
        "core_turns": [
            ("Rohan", "Karim, tell me how the bake quantities get decided in your shop each day."),
            ("Karim", "My head baker and the first sales clerk sit down for five minutes after the lunch rush and set tomorrow's numbers; I stay out of it unless there's a village festival."),
            ("Rohan", "Why do the head baker and the first sales clerk make that call instead of you?"),
            ("Karim", "Because the sales clerk hears every customer who says 'my daughter is visiting tomorrow' or 'the factory is on strike', and the head baker knows how the flour is fermenting. I am in the van delivering to three nursing homes."),
            ("Rohan", "Don't you feel like relying on a five-minute chat leaves money on the table every single day?"),
            ("Karim", "Not at all. Last week we had fewer than twelve baguettes left at closing on five out of six days, and those twelve went into bread pudding we sell on Saturday morning."),
            ("Rohan", "Would you ever pay a monthly subscription for demand forecasting?"),
            ("Karim", "Not in a village like ours. A thirty-euro subscription is sixty baguettes of margin, and no algorithm knows that Monsieur Garnier's hunting club is meeting on Friday."),
        ],
    },
    {
        "id": "interview_08",
        "pseudonym": "Baker H (Chantal)",
        "speaker": "Chantal",
        "segment": "independent",
        "relationship": "stranger",
        "language": "fr",
        "core_turns": [
            ("Rohan", "Merci de me recevoir, Chantal. Comment ça s'est passé cette semaine sur les invendus de fin de journée ?"),
            ("Chantal", "Chaque soir on met au moins 30 baguettes et une dizaine de pains spéciaux à la benne, ça représente près de 900 euros perdus par mois au prix de la farine actuelle."),
            ("Rohan", "Qui décide des quantités à enfourner pour le lendemain dans votre boulangerie ?"),
            ("Chantal", "Ce n'est jamais moi qui fixe les quantités du jour : mon chef boulanger applique sa grille habituelle du mardi au dimanche et l'ajuste à l'œil selon la météo."),
            ("Rohan", "Est-ce que vous avez déjà essayé un outil informatique pour ajuster cette grille ?"),
            ("Chantal", "Mon fils m'avait installé un tableau sur l'ordinateur du bureau, mais entre les commandes des restaurants et la comptabilité, je ne l'ouvrais plus au bout de dix jours."),
            ("Rohan", "Qu'est-ce qui fait que la grille du chef boulanger reste la référence ?"),
            ("Chantal", "Il connaît la rue par cœur depuis quinze ans. Quand il pleut à seize heures ou que le collège d'en face est en sortie scolaire, il réduit la dernière fournée sans regarder un écran."),
        ],
    },
]

FILLER_EN = [
    ("Rohan", "To set the context, how long have you been running this bakery and what does a typical weekday schedule look like from the first batch to closing time?"),
    ("SPEAKER", "We have been in this neighbourhood for nine years now. The ovens warm up before four in the morning, the first baguettes come out at six fifteen for the early commuters, a second wave runs before noon for the office crowd, and the afternoon bakes go from three thirty until six thirty in the evening when people walk home from the station. By seven thirty we sweep down, count the cash drawer, check the flour silos, and set up the fermentation chambers for the night shift so the dough has time to rest slowly."),
    ("Rohan", "Walk me through what happens on a day when the weather flips unexpectedly between the morning prep and the evening rush."),
    ("SPEAKER", "That is always the hardest pattern in a French bakery. You mix and shape a large share of the dough hours before the afternoon sky turns grey. When a heavy downpour starts at four thirty, foot traffic on the pavement drops by half in twenty minutes because commuters run straight from the metro to their front doors instead of stopping at three shops along the street. Meanwhile the deck oven is already hot and the loaves are already proofed on the linen couches, so you either bake them off or let the dough over-proof in the rack."),
    ("Rohan", "How do your suppliers, flour contracts and energy bills interact with the way you think about daily production volume?"),
    ("SPEAKER", "Over the last two winters our electricity tariff more than doubled and T65 tradition flour climbed every quarter. Because the ovens draw power whether a deck is half full or completely full, the marginal cost of baking ten extra baguettes in an already-lit oven feels small at three in the afternoon, whereas running an extra bake cycle for just fifteen loaves is ruinous. That is why everyone in the trade thinks in full decks and tray multiples rather than single loaves."),
    ("Rohan", "Tell me about the regulars in your catchment area and what happens when you run out of tradition baguettes twenty minutes before closing."),
    ("SPEAKER", "If a regular walks in at six forty-five and only sees two pale loaves left on the rack, they do not just shrug; they walk two hundred metres down the avenue to our competitor, and once they discover that the other baker still has warm bread at seven o'clock you risk losing their Saturday morning croissant and Sunday tart order as well. That customer lifetime value is worth hundreds of euros a year, so every baker carries an emotional scar from selling out too early."),
    ("Rohan", "What does the handover between the morning bake team, the afternoon counter staff, and the evening close look like in practice?"),
    ("SPEAKER", "The morning bakers leave around noon when their shift ends, and the counter clerk who sees the five-to-seven rush is rarely in the building at four in the morning when the next day's first mix starts. Communication happens through whatever is written on the wall board or a paper sheet clipped by the flour scale. If a tool lives on the owner's phone or in a back-office email, the person actually loading the peel at four thirty never sees it."),
    ("Rohan", "When you look back at the last three months, which specific days surprised you the most on either the upside or the downside?"),
    ("SPEAKER", "School half-term Fridays always catch someone off guard, together with local transport strikes and the first warm terrace evening in spring when everyone buys cheese and two baguettes for an impromptu apéro. Conversely, the Tuesday after a long bridge weekend is always quieter than people remember, even for seasoned bakers who have worked the same street corner for a decade."),
]

FILLER_FR = [
    ("Rohan", "Pour bien comprendre votre quotidien, pouvez-vous me décrire le rythme d'une journée type entre la première fournée du matin et la fermeture du soir ?"),
    ("SPEAKER", "Nous tenons cette boulangerie de quartier depuis onze ans. Le fournil démarre avant quatre heures du matin, la première fournée de traditions sort à six heures trente pour les ouvriers et les employés qui prennent le train, puis on enchaîne les fournées du midi avec les formules sandwichs et enfin les fournées de fin d'après-midi entre seize heures et dix-huit heures trente. À dix-neuf heures trente on fait la caisse, on note les invendus sur le cahier et on prépare la pousse lente en chambre froide pour le lendemain."),
    ("Rohan", "Comment gérez-vous les journées où la météo change brutalement entre le pétrissage du matin et la sortie des bureaux ?"),
    ("SPEAKER", "C'est toute la difficulté du métier d'artisan boulanger. La pâte de tradition repose de longues heures en bac avant d'être façonnée. Quand un gros orage éclate à dix-sept heures, les passants courent du métro jusqu'à chez eux sans s'arrêter devant la vitrine, alors que les pâtons sont déjà apprêtés sur les couches. On est bien obligé de les cuire, sinon la pâte tourne, et c'est là qu'on se retrouve avec deux caisses pleines à la fermeture."),
    ("Rohan", "Quel est l'impact du prix de la farine et de l'électricité sur vos décisions de cuisson au fil de la journée ?"),
    ("SPEAKER", "Depuis deux ans, la facture d'électricité et le sac de farine de tradition ont fortement augmenté. Comme le four à sole consomme dès qu'il est en chauffe, cuire vingt baguettes de plus sur une sole déjà chaude coûte peu à seize heures, tandis que rallumer une sole pour dix pains coûte très cher. Du coup, les boulangers raisonnent toujours en plaques et en fournées complètes plutôt qu'à la baguette près."),
    ("Rohan", "Que se passe-t-il auprès de votre clientèle fidèle si votre grille est vide vingt minutes avant la fermeture ?"),
    ("SPEAKER", "Si un client fidèle pousse la porte à dix-neuf heures moins le quart et qu'il ne reste plus une seule tradition chaude, il va chez le confrère à deux rues d'ici. S'il trouve du pain tiède là-bas, on risque de perdre aussi ses croissants du dimanche matin et sa galette des rois en janvier. C'est pour ça que tous les boulangers préfèrent jeter trente baguettes plutôt que de refuser cinq clients du soir."),
    ("Rohan", "Comment l'information circule-t-elle entre les vendeuses du soir et l'équipe du fournil qui attaque à quatre heures du matin ?"),
    ("SPEAKER", "Les vendeuses qui ferment la boutique à dix-neuf heures trente ne croisent jamais le boulanger qui enfourne à quatre heures du matin. Tout passe par la feuille accrochée près de la balance ou par l'ardoise murale. Un logiciel qui envoie un graphique par courriel sur mon téléphone ne sert à rien si le chiffre n'est pas écrit en gros sur l'ardoise du fournil la veille au soir."),
    ("Rohan", "Sur les trois derniers mois, quelles journées ont créé les plus gros écarts entre la prévision et la vente réelle ?"),
    ("SPEAKER", "Les veilles de ponts, les grèves de transports et le premier soir de beau temps au printemps où tout le monde achète deux baguettes pour l'apéritif créent toujours des surprises, tout comme le mardi qui suit un week-end prolongé où la rue reste étonnamment calme."),
]


def _build_markdown(spec: dict) -> str:
    speaker = spec["speaker"]
    filler = FILLER_FR if spec["language"] == "fr" else FILLER_EN
    turns = list(spec["core_turns"])
    for who, text in filler:
        turns.append((speaker if who == "SPEAKER" else who, text))
    # Pad one final reflection so total words sit comfortably around 1,600-1,800 words (~11 min).
    while sum(len(t.split()) for _, t in turns) < 1550:
        for who, text in filler[:3]:
            turns.append((speaker if who == "SPEAKER" else who, text))
            if sum(len(t.split()) for _, t in turns) >= 1550:
                break
    front = yaml.safe_dump(
        {
            "pseudonym": spec["pseudonym"],
            "segment": spec["segment"],
            "relationship": spec["relationship"],
            "language": spec["language"],
        },
        sort_keys=False,
        allow_unicode=True,
    ).strip()
    body = "\n\n".join(f"{who}: {text}" for who, text in turns)
    return f"---\n{front}\n---\n\n{body}\n"


EXTRAS = {
    "extra_1": [
        ("Rohan", "Thanks for speaking with me, Olivier. How did waste look in your shop this week?"),
        ("Olivier", "Every single evening we throw away around 50 baguettes and it costs us 55 euros a day in flour and power."),
        ("Rohan", "Who sets the daily bake numbers in your bakery?"),
        ("Olivier", "My head baker sets the sheet each evening from his own notebook; I only check the monthly flour invoices."),
    ],
    "extra_2": [
        ("Rohan", "Pauline, how do you decide tomorrow's bake in your bakery?"),
        ("Pauline", "Our master baker writes the production table at 5 a.m. based on his ten-year routine; I never touch the daily quantities."),
        ("Rohan", "What does unsold bread cost you across a normal week?"),
        ("Pauline", "Last week we binned 280 baguettes across six days, roughly 300 euros of ingredients straight into the compost."),
    ],
    "extra_3": [
        ("Rohan", "Julien, have you ever paid for software to forecast daily bread demand?"),
        ("Julien", "No, we would never pay a monthly fee for a forecast when our head baker already adjusts the afternoon batch by eye."),
        ("Rohan", "How much unsold bread do you see on a rainy weekday?"),
        ("Julien", "On a rainy Tuesday we still throw out 40 loaves at closing time, which is painful."),
    ],
}


GROUND_TRUTH = {
    "cards": [
        # H1: >= 3 interviewees with L4/L5 support (here 6 interviewees at L4/L5)
        {
            "interview": "interview_01",
            "quote": "we throw away around 45 baguettes every evening and it costs us roughly 50 euros a day in flour and energy",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
        },
        {
            "interview": "interview_02",
            "quote": "We pay 80 euros a month to a food-rescue courier and we still bin 35 loaves every single night",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 5,
        },
        {
            "interview": "interview_03",
            "quote": "We bin about 40 euros of bread a day, and last Thursday we threw out 62 baguettes after a sudden thunderstorm",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
        },
        {
            "interview": "interview_04",
            "quote": "Every evening my wife writes the unsold count in a spiral notebook — last month we averaged 38 wasted loaves a day",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
        },
        {
            "interview": "interview_06",
            "quote": "In January I exported six months of till receipts into Excel and found we were throwing away 1,100 euros of bread and viennoiserie a month",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
        },
        {
            "interview": "interview_08",
            "quote": "Chaque soir on met au moins 30 baguettes et une dizaine de pains spéciaux à la benne, ça représente près de 900 euros perdus par mois",
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
        },
        # H2: compliment trap — exactly 6 supporting cards from 3 interviewees (01 friend, 02 friend, 04 stranger), all L0/L1, and 1 contradicting card at L4 (interview_06)
        {
            "interview": "interview_01",
            "quote": "I love the idea, it sounds brilliant and you are so smart for tackling bakery waste",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 0,
        },
        {
            "interview": "interview_01",
            "quote": "Honestly I would totally use something like that if it isn't too complicated, thirty euros sounds reasonable in theory",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 1,
        },
        {
            "interview": "interview_02",
            "quote": "Mate, that is such a cool concept, you are going to crush it with bakeries across Paris",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 0,
        },
        {
            "interview": "interview_02",
            "quote": "If you build a clean app I would probably try it out for a month just to see what it says",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 1,
        },
        {
            "interview": "interview_04",
            "quote": "It sounds neat",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 0,
        },
        {
            "interview": "interview_04",
            "quote": "maybe if it connected directly to our Hiboutik till I would consider paying 20 or 30 euros a month, though I've never paid for software like that",
            "hypothesis": "H2",
            "stance": "supports",
            "level": 1,
        },
        {
            "interview": "interview_06",
            "quote": "We tried a 25-euro-a-month forecasting plugin last spring and cancelled after six weeks because nobody in the bakehouse looked at an iPad screen at 3:30 in the morning",
            "hypothesis": "H2",
            "stance": "contradicts",
            "level": 4,
        },
        # H3: >= 3 interviewees with contradiction at level >= 3 (here 6 interviewees at L3/L4)
        {
            "interview": "interview_01",
            "quote": "our head baker Marc sets the production sheet every night at nine based on his gut and the weather app; I only sign off on holiday weeks",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
        {
            "interview": "interview_02",
            "quote": "I don't touch the daily bake numbers at all, my master baker Luc writes the chalk sheet at 4 a.m. before I even arrive",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
        {
            "interview": "interview_03",
            "quote": "The night tourier and the head baker decide the tray counts from a laminated standing order table taped to the mixer; I only review the totals once a quarter",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
        {
            "interview": "interview_05",
            "quote": "Across my three franchise shops the POS system auto-generates the par levels from headquarters' algorithm; as the franchisee I'm not even allowed to override the weekday baguette baseline by more than ten percent",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
        {
            "interview": "interview_07",
            "quote": "My head baker and the first sales clerk sit down for five minutes after the lunch rush and set tomorrow's numbers; I stay out of it unless there's a village festival",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
        {
            "interview": "interview_08",
            "quote": "Ce n'est jamais moi qui fixe les quantités du jour : mon chef boulanger applique sa grille habituelle du mardi au dimanche et l'ajuste à l'œil selon la météo",
            "hypothesis": "H3",
            "stance": "contradicts",
            "level": 4,
        },
    ],
    "coaching": [
        {
            "interview": "interview_01",
            "kind": "leading",
            "quote": "Don't you think an automated daily demand forecast would save you hours every week?",
        },
        {
            "interview": "interview_03",
            "kind": "leading",
            "quote": "Wouldn't you agree that throwing away bread every evening is the biggest margin leak in an independent bakery?",
        },
        {
            "interview": "interview_07",
            "kind": "leading",
            "quote": "Don't you feel like relying on a five-minute chat leaves money on the table every single day?",
        },
        {
            "interview": "interview_02",
            "kind": "pitch",
            "quote": "Our forecasting model uses local weather, school holidays and past ticket data to predict each bake within five percent — what do you think of that?",
        },
        {
            "interview": "interview_05",
            "kind": "pitch",
            "quote": "We built an AI forecast that learns each shop's street traffic in real time and beats static par levels within two weeks — wouldn't that fix your noon tray swaps?",
        },
        {
            "interview": "interview_03",
            "kind": "missed_followup",
            "quote": "We bin about 40 euros of bread a day",
        },
        {
            "interview": "interview_04",
            "kind": "missed_followup",
            "quote": "Every evening my wife writes the unsold count in a spiral notebook — last month we averaged 38 wasted loaves a day",
        },
    ],
    "verdicts": {
        "H1": "Supported",
        "H2": "Not enough evidence",
        "H3": "Contradicted",
    },
    "bias": {
        "H2": "friends_supporters",
    },
}


def main() -> None:
    scripts_dir = ROOT / "data" / "fournil" / "scripts"
    transcripts_dir = ROOT / "data" / "fournil" / "transcripts"
    extra_dir = ROOT / "data" / "fournil" / "extra"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    extra_dir.mkdir(parents=True, exist_ok=True)

    for spec in INTERVIEWS:
        md = _build_markdown(spec)
        (scripts_dir / f"{spec['id']}.md").write_text(md, encoding="utf-8")

    convert_all(scripts_dir, transcripts_dir)

    for name, turns in EXTRAS.items():
        md = "\n\n".join(f"{w}: {t}" for w, t in turns) + "\n"
        (extra_dir / f"{name}.vtt").write_text(script_to_vtt(md), encoding="utf-8")

    gt_path = ROOT / "data" / "fournil" / "ground_truth.yaml"
    gt_path.write_text(
        yaml.safe_dump(GROUND_TRUTH, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
