"""Dashboard example — an analytics dashboard with live filters.

Run it with:

    zolvane run examples/dashboard.py

then open http://127.0.0.1:8000. The sidebar filters (region, minimum
revenue) re-render everything on the page: the metric cards, both
charts and the sortable/paginated dataframe all follow the filtered
rows. Data is a fixed in-code table — no network, no database.
"""

import zolvane as ui

app = ui.App(title="Sales Dashboard")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]

# (monthly revenue, monthly orders) per region, Jan..Jun.
SERIES: dict[str, tuple[list[int], list[int]]] = {
    "North": ([12_000, 13_500, 12_800, 15_200, 16_100, 17_400], [320, 350, 340, 390, 410, 430]),
    "South": ([9_400, 9_900, 11_200, 10_800, 12_300, 13_100], [260, 275, 300, 290, 330, 345]),
    "East": ([15_600, 14_900, 16_400, 17_200, 16_800, 18_900], [400, 385, 420, 445, 430, 470]),
    "West": ([7_800, 8_600, 9_100, 9_700, 10_400, 11_200], [210, 230, 240, 255, 275, 290]),
}

ROWS: list[dict[str, object]] = [
    {"Month": month, "Region": region, "Revenue": revenue, "Orders": orders}
    for region, (revenues, orders_list) in SERIES.items()
    for month, revenue, orders in zip(MONTHS, revenues, orders_list, strict=True)
]


def _num(row: dict[str, object], column: str) -> int:
    """One numeric cell of a data row (the rows above hold ints)."""
    return int(str(row[column]))


@app.page("/")
def dashboard(page: ui.Page) -> None:
    with page.sidebar():
        page.heading("Filters", level=2)
        region = page.select("Region", ["All regions", *SERIES], key="region")
        minimum = page.slider(
            "Minimum monthly revenue", min=0, max=20_000, value=0, key="min-revenue"
        )
        page.text("Every widget on the page follows these filters.")

    filtered = [
        row
        for row in ROWS
        if (region == "All regions" or row["Region"] == region) and _num(row, "Revenue") >= minimum
    ]

    page.heading("Sales dashboard")
    page.text(f"Showing {len(filtered)} of {len(ROWS)} monthly rows.")

    total_revenue = sum(_num(row, "Revenue") for row in filtered)
    total_orders = sum(_num(row, "Orders") for row in filtered)
    average_order = total_revenue / total_orders if total_orders else 0

    # A real computed delta: revenue in the second half of the period
    # (Apr–Jun) versus the first half (Jan–Mar), over the filtered rows.
    first_half = sum(_num(r, "Revenue") for r in filtered if r["Month"] in MONTHS[:3])
    second_half = sum(_num(r, "Revenue") for r in filtered if r["Month"] in MONTHS[3:])
    if first_half:
        growth = (second_half - first_half) / first_half * 100
        revenue_delta = f"{growth:+.1f}% Apr–Jun vs Jan–Mar"
    else:
        revenue_delta = None

    with page.grid(columns=3):
        with page.card(title="Revenue"):  # noqa: SIM117
            page.metric("Total revenue", f"${total_revenue:,}", delta=revenue_delta)
        with page.card(title="Orders"):  # noqa: SIM117
            page.metric("Total orders", f"{total_orders:,}")
        with page.card(title="Basket"):  # noqa: SIM117
            page.metric("Average order", f"${average_order:,.0f}")

    monthly_revenue = [
        {
            "label": month,
            "value": sum(_num(r, "Revenue") for r in filtered if r["Month"] == month),
        }
        for month in MONTHS
    ]
    monthly_orders = [
        {
            "label": month,
            "value": sum(_num(r, "Orders") for r in filtered if r["Month"] == month),
        }
        for month in MONTHS
    ]
    with page.grid(columns=2):
        with page.card(title="Revenue by month"):  # noqa: SIM117
            if any(point["value"] for point in monthly_revenue):
                page.chart("bar", monthly_revenue, title="Revenue by month")
            else:
                page.text("No rows match the filters.")
        with page.card(title="Orders by month"):  # noqa: SIM117
            if any(point["value"] for point in monthly_orders):
                page.chart("line", monthly_orders, title="Orders by month")
            else:
                page.text("No rows match the filters.")

    page.heading("Monthly detail", level=2)
    page.text("Click a column header to sort; the footer pages through the rows.")
    page.dataframe(filtered, page_size=5, key="sales-table")
