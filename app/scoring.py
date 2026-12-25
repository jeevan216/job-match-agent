POINTS = {"met": 1.0, "partial": 0.5, "missing": 0.0}
WEIGHT = {"must": 2, "nice": 1}


def score_match(requirements, blockers, scam_signs, fact_ids):
    if not requirements:
        raise ValueError("List at least one requirement")
    for r in requirements:
        if r["status"] != "missing" and r["fact_id"] not in fact_ids:
            raise ValueError(f"Unknown fact_id {r['fact_id']!r} for {r['name']}")
    total = sum(WEIGHT[r["importance"]] for r in requirements)
    earned = sum(WEIGHT[r["importance"]] * POINTS[r["status"]] for r in requirements)
    score = round(100 * earned / total)
    if scam_signs:
        verdict = "check_first"
    elif blockers:
        verdict = "skip"
    elif score >= 60:
        verdict = "apply"
    else:
        verdict = "skip"
    return {"score": score, "verdict": verdict}
