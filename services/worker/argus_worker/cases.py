"""What the owner of the demo store declares. Expectations come from its fixture contract."""

from .planner import Target, plan_cases
from .records import Case, Category, Click, Fill, Goto, Severity, Visible


def checkout(viewport: str) -> Case:
    return Case(
        key=f"checkout.confirm.{viewport}",
        page="/cart",
        viewport=viewport,
        category=Category.FUNCTIONALITY,
        preconditions=("The cart is empty",),
        steps=(
            Goto("/"),
            Click("button", "Add Field Notebook to cart"),
            Fill("Email for receipt", "shopper@example.test"),
            Click("button", "Checkout"),
        ),
        expected=Visible("heading", "Order confirmed", 3000, "Demo store fixture contract"),
        severity=Severity.CRITICAL,
        severity_reason="Shoppers cannot complete a purchase, which is the store's core journey",
        critical=True,
        writes=True,
    )


CHECKOUT = checkout("desktop")
DEMO_STORE = Target(
    journeys=(CHECKOUT, checkout("mobile")),
    scroll_budgets_ms={"/catalog": 300},
)


def select_cases(report: dict, keys: list[str], target: Target = DEMO_STORE) -> list[Case]:
    """Rebuild chosen cases from the parent's inventory, so their meaning cannot drift."""
    pages = report["inventory"]["pages"]
    loaded = [p["url"] for p in pages if p["status"] == "loaded"]
    unreachable = [p["url"] for p in pages if p["status"] == "unreachable"]
    # A retest records its pages as selected, and its own cases can be retested in turn.
    loaded += [p["url"] for p in pages if p["status"] == "selected"]
    menus = dict.fromkeys(loaded, target.viewports)  # The caller has checked that the parent had these keys
    known = {c.key: c for c in plan_cases(target, loaded, unreachable, menus)}
    return [known[key] for key in keys]
