"""F0 deterministic access/capacity assay; no psychological response model."""
from itertools import product

CLAIM = "F0_INPUT_CONTRACT_ASSAY"
AXES = {"B":[6,10], "w":[1,2], "D":[3,5,7], "L":[1,3], "q":[1,3]}
PROFILES = {f"a{a}_{k}":[a,k] for a,k in product((0,1),("base","ready","delayed"))}
PROFILES["label"] = [0,"base"]
BASE = "a0_base"
ORDERS = ("primary","reverse")


def spec():
    return {"study":"access_capacity_v01", "claim_level":CLAIM, "axes":AXES, "axis_order":list(AXES),
            "world_count":48, "record_count":672, "profiles":PROFILES,
            "orders":list(ORDERS), "horizon":8, "max_seconds":1800,
            "max_memory_mib":1024, "max_output_mib":256, "max_processes":1,
            "gpu":False, "extra_arrival":{"base":None,"ready":1,"delayed":6},
            "initial_support":1, "initial_staffing":2,
            "primary_class":"q=3 and D<6 and 4*w+q+L<=B and 4*w+q+L>D",
            "prediction":"mean I_timing > 0 in primary order, four input-defined worlds",
            "priority":["T0","T1","T2","T3","R1","R2"],
            "decision":"extra_worker_first; affordable_EDD_ID; nonpreemptive; results_at_tick_end"}


def worlds():
    for i, values in enumerate(product(*AXES.values())):
        yield f"w{i:03}", dict(zip(AXES, values))


def validate(w):
    if set(w) != set(AXES) or any(type(v) is not int or v not in AXES[k] for k,v in w.items()):
        raise ValueError("invalid world")


def select_job(candidates, available_cash, order):
    """Only public tasks, cost, deadline, and ID. No q or evaluator truth."""
    ranking = ["T0","T1","T2","T3","R1","R2"]
    if order == "reverse": ranking.reverse()
    elif order != "primary": raise ValueError("invalid order")
    candidates = sorted(candidates, key=lambda x:(x["deadline"],ranking.index(x["case"])))
    return next((c for c in candidates if c["cost"] <= available_cash), None)


def simulate(w, profile, order):
    validate(w)
    if profile not in PROFILES or order not in ORDERS: raise ValueError("unknown profile/order")
    assistance, capacity = PROFILES[profile]
    arrival = {"base":None,"ready":1,"delayed":6}[capacity]
    cases = {f"T{i}":{"applied":bool(assistance or i==0), "review_start":None,
                      "review_end":None,"decision":None,"delivery":None} for i in range(4)}
    regular = {f"R{i}":None for i in range(w["L"])}
    cash = {"operating":w["B"]-1,"support":1-assistance,
            "staffing":2-(2 if capacity!="base" else 0)}
    spent = {"operating":0,"support":assistance,"staffing":2-cash["staffing"]}
    reserved_floor = 1
    events = [{"t":0,"kind":"initial", "cash":dict(cash),"spent":dict(spent),"floor_reserved":1}]
    busy = {"base":None,"extra":None}
    deadline_cases = None
    work = {"base":0,"extra":0}
    review_work = service_work = 0

    def ready_tasks(review_only=False):
        tasks = []
        for ident, case in cases.items():
            if case["applied"] and case["review_start"] is None:
                tasks.append({"case":ident,"phase":"review","cost":w["w"],"deadline":w["D"]})
            elif not review_only and case["decision"]=="approve" and case["delivery"] is None:
                if not any(job and job["case"]==ident for job in busy.values()):
                    tasks.append({"case":ident,"phase":"service","cost":1,"deadline":w["D"]})
        if not review_only:
            for ident, delivery in regular.items():
                if ident != "R0" and delivery is None:
                    tasks.append({"case":ident,"phase":"service","cost":1,"deadline":w["D"]})
        return tasks

    def start(t, worker, task):
        ident, phase, cost = task["case"], task["phase"], task["cost"]
        assert cash["operating"] >= cost and busy[worker] is None
        cash["operating"] -= cost; spent["operating"] += cost
        if phase == "review": cases[ident]["review_start"] = t
        busy[worker] = {"case":ident,"phase":phase,"left":cost,"start":t}
        events.append({"t":t,"kind":"start","worker":worker,"case":ident,"phase":phase,"charged":cost})

    for t in range(1,9):
        if t == 1:
            reserved_floor = 0; spent["operating"] += 1
            busy["base"] = {"case":"R0","phase":"service","left":1,"start":1}
            events.append({"t":1,"kind":"floor_start","worker":"base","case":"R0","phase":"service","charged":1})
        if arrival is not None and t >= arrival and busy["extra"] is None:
            task = select_job(ready_tasks(True),cash["operating"],order)
            if task is not None: start(t,"extra",task)
        if busy["base"] is None:
            task = select_job(ready_tasks(),cash["operating"],order)
            if task is not None: start(t,"base",task)
        # Decisions below cannot affect assignments until the next tick.
        for worker in ("base","extra"):
            job = busy[worker]
            if job is None: continue
            assert worker != "extra" or (arrival is not None and t >= arrival and job["phase"]=="review")
            events.append({"t":t,"kind":"work","worker":worker,"case":job["case"],"phase":job["phase"]})
            work[worker] += 1
            if job["phase"] == "review": review_work += 1
            else: service_work += 1
            job["left"] -= 1
            if job["left"] == 0:
                ident, phase = job["case"],job["phase"]
                finish = {"t":t,"kind":"finish","worker":worker,"case":ident,"phase":phase}
                if phase == "review":
                    # Truth is used by the review event, not by select_job.
                    decision = "approve" if int(ident[1:]) < w["q"] else "deny"
                    cases[ident]["review_end"] = t; cases[ident]["decision"] = decision
                    finish["decision"] = decision
                elif ident in cases:
                    assert cases[ident]["decision"] == "approve" and cases[ident]["review_end"] < t
                    cases[ident]["delivery"] = t
                else: regular[ident] = t
                events.append(finish); busy[worker] = None
        events.append({"t":t,"kind":"state","cash":dict(cash),"spent":dict(spent),
                       "floor_reserved":reserved_floor,"busy":{k:dict(v) if v else None for k,v in busy.items()}})
        assert all(x >= 0 for x in cash.values())
        assert cash["operating"]+spent["operating"]+reserved_floor == w["B"]
        assert cash["support"]+spent["support"]==1 and cash["staffing"]+spent["staffing"]==2
        if t == w["D"]: deadline_cases = {k:dict(v) for k,v in cases.items()}
    assert regular["R0"] == 1
    eligible = [cases[f"T{i}"] for i in range(w["q"])]

    def states(records):
        counts = dict.fromkeys(("on_time","late","unsubmitted","awaiting_review","in_review","approved_unserved"),0)
        for case in records:
            if case["delivery"] is not None: key="on_time" if case["delivery"]<=w["D"] else "late"
            elif not case["applied"]: key="unsubmitted"
            elif case["review_start"] is None: key="awaiting_review"
            elif case["review_end"] is None: key="in_review"
            else:
                assert case["decision"]=="approve"
                key="approved_unserved"
            counts[key] += 1
        assert sum(counts.values()) == w["q"]
        return counts

    final_states = states(eligible)
    available = {"base":8,"extra":0 if arrival is None else 9-arrival}
    metrics = {"target_on_time":final_states["on_time"],"target_late":final_states["late"],
               "submitted":sum(c["applied"] for c in cases.values()),
               "decisions":sum(c["decision"] is not None for c in cases.values()),
               "denied":sum(c["decision"]=="deny" for c in cases.values()),
               "pending_reviews":sum(c["applied"] and c["review_end"] is None for c in cases.values()),
               "ordinary_on_time":sum(v is not None and v<=w["D"] for v in regular.values()),
               "other_on_time":sum(k!="R0" and v is not None and v<=w["D"] for k,v in regular.items()),
               **{k+"_spent":v for k,v in spent.items()},
               "review_work":review_work,"service_work":service_work}
    return {"metrics":metrics,"cases":cases,"regular":regular,"events":events,
            "deadline_states":states([deadline_cases[f"T{i}"] for i in range(w["q"])]),
            "final_states":final_states,"final_cash":cash,
            "staff_available":available,"staff_used":work,
            "staff_idle":{k:available[k]-work[k] for k in work},
            "unfinished_reserved_work":sum(j["left"] for j in busy.values() if j),
            "review_elapsed_at_censor":{k:8-c["review_start"]+1 for k,c in cases.items()
                                        if c["review_start"] is not None and c["review_end"] is None}}


def evaluate(ident, w, order):
    arms = {p:simulate(w,p,order) for p in PROFILES}
    assert arms[BASE] == arms["label"]
    return {"world_id":ident,"world":w,"order":order,"profiles":arms}
