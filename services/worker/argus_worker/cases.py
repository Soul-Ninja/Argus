"""What the owner of the demo store declares. Expectations come from its fixture contract."""

from .planner import Target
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
