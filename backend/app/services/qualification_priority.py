"""Explainable work priority, not a probability of buying or a customer value score."""


def priority(state, status="active", *, closed=False):
    stage = state.get("stage", "start")
    if closed or status == "resolved":
        return "resolved", 0, ["Marked resolved by the team"]
    if stage in ("payment_support", "order_support"):
        return "support", 100, ["Payment needs verification" if stage == "payment_support" else "Existing order needs help"]
    if status == "stopped" or state.get("blocker") == "opt_out":
        return "stopped", 0, ["Customer opted out - do not follow up"]
    if state.get("human_requested") or stage == "human_requested":
        return "advice", 90, ["Customer asked to talk to the team"]
    if stage == "ready_order":
        return "ready", 80, ["Customer explicitly asked to order"]
    if state.get("price_accepted") and state.get("design"):
        return "ready", 70, ["Accepted the price and shared a design preference"]
    if status == "error":
        return "advice", 50, ["Automation interrupted - recovery needed"]
    if state.get("owner") == "human" or status == "handoff":
        return "advice", 60, ["Team is handling this conversation"]
    if state.get("design") or state.get("service"):
        return "exploring", 35, ["Shared a design or service preference"]
    if state.get("last_faq"):
        return "exploring", 20, ["Asked a product question"]
    return "exploring", 10, ["Still exploring - buying intent unknown"]
