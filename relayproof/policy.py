"""Release decisions cover the reported failure and a smoke test only."""

POLICY = (
    "CSV staging rule 7. Hold a build if the ordinary smoke test or the matching customer "
    "replay failed. Send it for review if a matching current replay is missing. "
    "Stage only when both passed. Retired importer reports cannot count."
)

LABELS = {"stage": "Stage", "hold": "Hold", "review": "Review"}


def decide(smoke, replay, rule):
    if rule != POLICY:
        return "review", "No verified copy of rule 7 was found.", "Confirm the staging rule."
    if not smoke["passed"]:
        return "hold", "The importer lost data in an ordinary row.", "Fix the ordinary import first."
    if replay is None:
        return "review", "There is no verified example for this importer edition.", "Obtain a current customer sample."
    if not replay["passed"]:
        n_in, n_out = len(replay["expected"]), len(replay["actual"])
        if n_out != n_in:
            why = f"One customer row became {n_out} rows."
        else:
            a, b = replay["expected"][0], replay["actual"][0]
            if len(a) != len(b):
                why = f"The customer expected {len(a)} field{'s' if len(a) != 1 else ''} and got {len(b)}."
            else:
                why = "The importer changed the text inside a field."
        return "hold", why, "Fix the importer and replay this exact example."
    return "stage", "Both the ordinary row and the saved customer example survived.", "Run the wider staging suite."
