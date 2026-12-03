"""Post-hoc manuscript checks on the already sealed inputs; no output files."""
import csv
import json
from fractions import Fraction as F
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RETRY = ROOT / "2026-12-04-deadline-retry"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def position_probabilities(flat):
    # This direct partition of the last two slots does not use the primary scheduler.
    # At least two early failures -> two retries; one -> retry then household 7;
    # zero -> household 7 then (retry 7 or call household 8).
    weights = dict(F=2, R=1, N=1)
    reached = [[0]*8 for _ in range(2)]
    offered = [[0]*8 for _ in range(2)]  # received at least one call; not all attempts
    total = 0
    for types in product(weights, repeat=8):
        weight = 2**types.count("F")  # common denominator 4**8
        total += weight
        pending = [i for i,t in enumerate(types[:6]) if t != "F"]
        if len(pending) >= 2:
            initial, retries = range(6), pending[:2]
        elif pending:
            initial, retries = range(7), pending
        elif types[6] != "F":
            initial, retries = range(7), [6]
        else:
            initial, retries = range(8), []
        for policy, (first, second) in enumerate([(range(8), []), (initial, retries)]):
            for i in first:
                offered[policy][i] += weight
                if types[i] == "F":
                    reached[policy][i] += weight
            for i in second:
                if types[i] == "R":
                    reached[policy][i] += weight
    check(total == 4**8, "flat probability mass")
    for policy, label in enumerate(["breadth", "reserve"]):
        for tally, field in [(reached, "reached"), (offered, "first_attempts")]:
            check(F(sum(tally[policy]),total) == F(flat[label+"_"+field]),
                  f"{label} {field} vs frozen row")
    for i, expected in [(0,(1,1,F(1,2),F(3,4))),(7,(1,F(1,128),F(1,2),F(1,256)))]:
        got = tuple(F(t[j][i],total) for t in [offered,reached] for j in range(2))
        check(got == expected, f"position {i+1}: {got}")
        print(f"#{i+1}  first call B/P: {got[0]} / {got[1]};  reached B/P: {got[2]} / {got[3]}")


def sign_boundary(hard, masks):
    first = F(hard["reserve_first_hit"])-F(hard["breadth_first_hit"])
    second = F(hard["reserve_retry_hit"])-F(hard["breadth_retry_hit"])
    check(first < 0 < second and -first/second == F(3,2), "strict recording threshold")
    # No new masks are simulated. The exact critical ratio checks the equality case;
    # the recorded differences at the three registered masks check either side.
    check(first + F(3,2)*second == 0, "equality gives no recording difference")
    for label, (a,b) in masks.items():
        w1,w2 = F(a),F(b)
        delta = w1*first+w2*second
        check(delta == F(hard["delta_rec_"+label]), f"{label}: observed expectation")
        check((delta > 0)-(delta < 0) == (2*w2 > 3*w1)-(2*w2 < 3*w1),
              f"{label}: sign")
    print("front_hard/8: recorded difference has sign(2*w2 - 3*w1); all three stored masks agree")


def mortality():
    rows = read_csv(ROOT/"2026-12-04-heat-evidence"/"health-contrasts.csv")
    signs = {(r["region"],int(r["budget_pct"])): F(r["absolute_contrast"])-F(r["departure_contrast"]) for r in rows}
    regions = {reg for reg,_ in signs}-{ "Chicago" }
    check(len(regions)==10 and len(signs)==len(rows)==22 and all(
        (reg,b) in signs for reg in regions|{"Chicago"} for b in [5,10]), "region/budget coverage")
    check(signs["Chicago",5]>0>signs["Chicago",10], "Chicago comparison")
    sets = [{r for r in regions if signs[r,b]>0} for b in [5,10]]
    check(len(sets[0])==len(sets[1])==9 and len(sets[0]&sets[1])==8, "absolute contrasts")
    check({r for r in regions if signs[r,5]>0>signs[r,10]}=={"N-West"}, "same reversal")
    print("England/Wales absolute contrast larger: 9/10 at 5%, 9/10 at 10%, 8/10 at both; Chicago-direction reversal 1/10")


def main():
    plan = json.loads((RETRY/"plan.json").read_bytes())
    check(plan["primary"]["budget"]==8 and plan["reserve_slots"]==2 and plan["eligible"]==8, "design assumptions")
    check(plan["profiles"]["flat"]=={"p_first_quarters":[2]*8, "q_retry_quarters":2}, "flat type weights")
    check(plan["profiles"]["front_hard"]=={"p_first_quarters":[1]*4+[3]*4, "q_retry_quarters":2}, "reversed primary")
    cells = {r["profile"]:r for r in read_csv(RETRY/"run/cells.csv") if r["slots"]=="8"}
    position_probabilities(cells["flat"])
    sign_boundary(cells["front_hard"],plan["recording_expected_probability"])
    mortality()


if __name__ == "__main__":
    main()
