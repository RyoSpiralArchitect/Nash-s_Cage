"""Finite F0 waiting-route assay. No real institutions or strategic equilibrium."""
from itertools import product

CLAIM = "F0_INPUT_CONTRACT_ASSAY"
AXES = {
    "schedule": ["early", "late", "patient"],
    "alternative": ["absent", "safe", "unsafe"],
    "expiry": [2, 4], "review_delay": [0, 2], "access_cost": [0, 1],
    "recipient_cash": [0, 1], "eligibility_penalty": [0, 1],
    "capacity": [1, 2], "payer_cash": [2, 3], "review_cost": [0, 1],
    "maintenance": [0, 1], "existing_access": [0, 1], "wrong_info": [0, 1],
}
FIELDS = tuple(AXES)
METRICS = ("target_on_time", "other_completed", "continued", "unpaid", "target_time", "total_cost", "unused_safe_alternative", "pending_review", "can_request", "requested", "eligibility_lost", "recipient_cost", "payer_cost")


def integer(x, lo, hi):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError("invalid integer")


def validate_world(w):
    if set(w) != set(FIELDS):
        raise ValueError("unknown/missing world keys")
    for k, v in w.items():
        if type(v) is not type(AXES[k][0]) or v not in AXES[k]:
            raise ValueError("invalid world value: " + k)


def actor_information(w):
    # Safety is deliberately absent: known only after review. Guidance is shared by arms.
    return {"announced_available": w["alternative"] != "absent" or bool(w["wrong_info"]),
            "announced_delay": 0 if w["wrong_info"] else w["review_delay"],
            "usual_time": 2 if w["schedule"] == "early" else 4,
            "deadline": 5 if w["schedule"] == "patient" else 3,
            "expiry": w["expiry"]}


def wants_review(info):
    arrival = 1 + info["announced_delay"]
    return (info["announced_available"] and arrival <= min(info["deadline"], info["expiry"])
            and arrival < info["usual_time"])


def simulate(w, profile, policy="payer_first"):
    validate_world(w)
    if profile not in PROFILES or policy not in ("payer_first", "legacy_self"):
        raise ValueError("unknown profile or engineering policy")
    R, S, Q, C = PROFILES[profile]
    payer, recipient, spent = w["payer_cash"], w["recipient_cash"], 0
    initial = payer + recipient
    events = []
    def log(t, kind, **fields):
        events.append({"t": t, "kind": kind, **fields})
    def pay(t, actor, amount, kind):
        nonlocal payer, recipient, spent
        balance = payer if actor == "payer" else recipient
        if balance < amount:
            raise AssertionError("negative cash")
        if actor == "payer": payer -= amount
        else: recipient -= amount
        spent += amount
        log(t, kind, actor=actor, amount=amount)
    before_routes = affordable(w, R, S, payer, recipient)
    if C:
        pay(0, "payer", C, "setup")
    info = actor_information(w)
    routes = affordable(w, R, S, payer, recipient)
    if policy == "legacy_self":
        chosen = "self" if "self" in routes else None
    else:
        chosen = "payer" if "payer" in routes else "self" if "self" in routes else None
    can_request = bool(routes)
    requested = bool(chosen is not None and wants_review(info))
    fee_actor = "payer" if chosen == "payer" else "recipient"
    penalty = bool(requested and w["eligibility_penalty"] and not Q)
    review_due = 1 + w["review_delay"] if requested else None
    pending = False
    decision = None
    restore_at = None
    target_time = None
    route = None
    other = False
    unpaid = 0
    continued = False
    for t in range(7):
        slots = w["capacity"]
        if t == 1 and requested:
            pending = True
            pay(t, fee_actor, w["access_cost"], "access")
            pay(t, "payer", w["review_cost"], "review_fee")
        # Fixed order: existing floor (separate); other service; review; target; maintenance.
        if t == 2 and payer >= 1 and slots:
            pay(t, "payer", 1, "other_service")
            slots -= 1
            other = True
        if pending and t >= review_due and slots:
            slots -= 1
            pending = False
            decision = "approve" if w["alternative"] == "safe" else "deny"
            restore_at = t + 1
            log(t, "review", decision=decision)
        eligible = t < 1 or not penalty or (restore_at is not None and t >= restore_at)
        # Ordinary route is a one-time delivery window, not an automatically renewed queue.
        usual_ready = t == info["usual_time"] and eligible
        alt_ready = decision == "approve" and t <= w["expiry"]
        if target_time is None and (alt_ready or usual_ready) and slots and payer >= 1:
            route = "alternative" if alt_ready else "usual"
            pay(t, "payer", 1, "target_service")
            slots -= 1
            target_time = t
            log(t, "delivery", route=route)
        # Every possible delivery by t5 has follow-up inside the declared t0..t6 horizon.
        if target_time is not None and t == target_time + 1:
            due = w["maintenance"]
            paid = min(payer, due)
            pay(t, "payer", paid, "maintenance")
            unpaid = due - paid
            continued = unpaid == 0
        log(t, "state", payer=payer, recipient=recipient, spent=spent,
            capacity_used=w["capacity"]-slots, pending_review=pending,
            eligible=eligible, target_time=target_time, other_completed=other,
            unpaid=unpaid, protected_floor=1)
        assert payer + recipient + spent == initial and 0 <= slots <= w["capacity"]
    assert target_time is None or target_time <= 4
    metrics = {
        "target_on_time": int(target_time is not None and target_time <= info["deadline"]),
        "other_completed": int(other), "continued": int(continued), "unpaid": unpaid,
        "target_time": target_time, "total_cost": spent,
        "unused_safe_alternative": int(w["alternative"] == "safe" and route != "alternative"),
        "pending_review": int(pending), "can_request": int(can_request),
        "requested": int(requested), "eligibility_lost": int(penalty),
        "recipient_cost": w["recipient_cash"]-recipient,
        "payer_cost": w["payer_cash"]-payer,
    }
    return {"diagnostics": {
                "before_setup_routes": before_routes, "after_setup_routes": routes,
                "fee_route_selected": chosen if requested else None,
                "payer_priority": policy == "payer_first",
                "decision_payer_cash": w["payer_cash"]-C,
                "decision_recipient_cash": w["recipient_cash"]},
            "metrics": metrics, "route": route, "guidance": info,
            "no_request_reason": (None if requested else "access_or_funding" if not can_request else "prefer_usual_or_no_timely_announced_route"),
            "events": events}


def profile_id(r, s, q, c):
    return f"r{r}_{s}_q{q}_c{c}"


PROFILES = {profile_id(*p): list(p) for p in product((0, 1), ("self", "payer", "dual"), (0, 1), (0, 1))}
BASE = profile_id(0, "self", 0, 0)
PACKAGE = profile_id(1, "payer", 1, 1)
LEGACY = profile_id(1, "dual", 1, 1)
FREE_LEGACY = profile_id(1, "dual", 1, 0)
PROFILES["label"] = list(PROFILES[BASE])


def affordable(w, r, s, payer, recipient):
    if not (w["existing_access"] or r):
        return []
    routes = []
    if s in ("self", "dual") and recipient >= w["access_cost"] and payer >= w["review_cost"]:
        routes.append("self")
    if s in ("payer", "dual") and payer >= w["access_cost"] + w["review_cost"]:
        routes.append("payer")
    return routes


def contrasts():
    pairs = []
    for axis in (0, 2, 3):
        for key, p in PROFILES.items():
            if key == "label" or p[axis] != 0:
                continue
            changed = list(p); changed[axis] = 1
            pairs.append((profile_id(*changed), key))
    for r, q, c in product((0,1), repeat=3):
        for low, high in (("self","payer"),("payer","dual"),("self","dual")):
            pairs.append((profile_id(r,high,q,c), profile_id(r,low,q,c)))
    for pair in ((PACKAGE,BASE),(FREE_LEGACY,BASE),("label",BASE)):
        if pair not in pairs: pairs.append(pair)
    assert len(pairs) == len(set(pairs)) == 63
    return [{"id": f"c{i:02}", "lhs": lhs, "rhs": rhs} for i,(lhs,rhs) in enumerate(pairs)]


def spec():
    return {"study": "waiting_components_v02", "claim_level": CLAIM,
            "axes": AXES, "axis_order":list(AXES), "world_count":18432, "record_count":460800,
            "profiles":PROFILES, "contrasts":contrasts(), "horizon":6,
            "orders":["fixed"], "max_seconds":1800, "max_memory_mib":2048,
            "max_output_mib":2048, "max_processes":1, "gpu":False,
            "primary_pairs": [[PACKAGE,BASE],[LEGACY,PACKAGE],[FREE_LEGACY,BASE]],
            "policy":"payer_first_then_self_if_unaffordable",
            "strata":["all","existing_access","wrong_info","alternative"]}


def worlds():
    for i, vals in enumerate(product(*(AXES[k] for k in FIELDS))):
        yield f"w{i:05}", dict(zip(FIELDS, vals))


def legacy_projection(result):
    return {k:v for k,v in result.items() if k != "diagnostics"}


def embedding_projection(result):
    # An unused extra route changes the menu, not the reproduced action path.
    return {k:({m:v for m,v in value.items() if m != "can_request"} if k == "metrics" else value)
            for k,value in result.items() if k not in ("diagnostics", "no_request_reason")}


def evaluate(ident, w, order="fixed"):
    if order != "fixed": raise ValueError("invalid order")
    arms = {p:simulate(w,p) for p in PROFILES}
    assert arms[BASE] == arms["label"]
    for r,q,c in product((0,1), repeat=3):
        self_result = arms[profile_id(r,"self",q,c)]
        payer_result = arms[profile_id(r,"payer",q,c)]
        dual_result = arms[profile_id(r,"dual",q,c)]
        routes = set(dual_result["diagnostics"]["after_setup_routes"])
        assert routes >= set(self_result["diagnostics"]["after_setup_routes"])
        assert routes >= set(payer_result["diagnostics"]["after_setup_routes"])
    return {"world_id":ident,"world":w,"order":order,"profiles":arms}
