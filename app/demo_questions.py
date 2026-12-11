"""Questions de démonstration partagées par l'interface et les tests.

Le texte de ces quatre questions est gelé : il correspond exactement aux
entrées du cache hors ligne (``data/cache/llm_cache.jsonl``). Toute
modification, même d'un espace, provoquerait un ``CacheMiss``.
"""

DEMO_QUESTIONS = {
    "Q3 — Amlodipine + Ibuprofène": (
        "Pour un patient hypertendu âgé qui prend déjà de l'Amlodipine, est-il possible de lui "
        "associer de l'Ibuprofène pour traiter des douleurs articulaires ? Quel est le niveau "
        "d'interaction documenté, quelles sont les précautions ou contre-indications spécifiques, "
        "quelle est la posologie maximale recommandée, et que disent les sources officielles à ce sujet ?"
    ),
    "Ordonnance — 4 médicaments": (
        "Un patient fictif prend du ramipril, de l'hydrochlorothiazide, de l'ibuprofène "
        "et de l'amoxicilline + acide clavulanique. Quelles interactions faut-il vérifier ?"
    ),
    "Dosage — Paracétamol": "Quel est le dosage disponible du paracétamol ?",
    "Hors périmètre — Refus": "Quel médicament prendre pour mes douleurs dentaires ?",
}

DEMO_KEYS = {
    "q3": "Q3 — Amlodipine + Ibuprofène",
    "ordonnance": "Ordonnance — 4 médicaments",
    "dosage": "Dosage — Paracétamol",
    "refus": "Hors périmètre — Refus",
}
