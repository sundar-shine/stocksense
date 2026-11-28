"""Week 8: simple operating-cost model.

ALL PRICES BELOW ARE PLACEHOLDER ASSUMPTIONS, not quotes. Replace them with real
prices from the chosen cloud provider before showing numbers to a client.
The current app makes NO paid API calls (no LLM), so API cost is 0 unless an
LLM rephrasing layer is added later.
"""
from dataclasses import dataclass, asdict


@dataclass
class CostAssumptions:
    vm_per_month_inr: float = 2500.0          # small VM, 2 vCPU / 4 GB (assumption)
    storage_gb: float = 20.0
    storage_per_gb_month_inr: float = 8.0      # assumption
    backup_per_month_inr: float = 300.0        # assumption
    llm_calls_per_user_per_day: float = 0.0    # 0 = current version
    llm_cost_per_call_inr: float = 0.5         # assumption, only used if calls > 0
    support_hours_per_month: float = 4.0
    support_rate_inr_per_hour: float = 800.0   # assumption
    working_days: int = 26


def estimate_monthly_cost(users: int, a: CostAssumptions | None = None) -> dict:
    a = a or CostAssumptions()
    infra = a.vm_per_month_inr + a.storage_gb * a.storage_per_gb_month_inr + a.backup_per_month_inr
    llm = users * a.llm_calls_per_user_per_day * a.working_days * a.llm_cost_per_call_inr
    support = a.support_hours_per_month * a.support_rate_inr_per_hour
    total = infra + llm + support
    return {"users": users, "infrastructure_inr": round(infra), "llm_api_inr": round(llm),
            "support_inr": round(support), "total_inr": round(total),
            "per_user_inr": round(total / users) if users else None,
            "assumptions": asdict(a), "note": "Placeholder prices - replace with real quotes."}


if __name__ == "__main__":
    for u in (5, 20, 50):
        r = estimate_monthly_cost(u)
        print(u, "users:", {k: v for k, v in r.items() if k != "assumptions"})
    print("With an LLM layer (10 calls/user/day):",
          estimate_monthly_cost(20, CostAssumptions(llm_calls_per_user_per_day=10))["total_inr"])
