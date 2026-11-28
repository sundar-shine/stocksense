"""Week 9: reusable industry KPI templates.

Each template lists the KPIs a client in that industry usually wants, the
formula, and whether this version of the app already calculates it.
'implemented': True means it is on the dashboard today.
"""

KPI_TEMPLATES = {
    "retail_grocery": {
        "label": "Retail / grocery (pilot)",
        "data_needed": ["sales", "inventory", "products", "stores"],
        "kpis": [
            {"name": "Revenue", "formula": "sum(units_sold x unit_price)", "implemented": True},
            {"name": "Units sold", "formula": "sum(units_sold)", "implemented": True},
            {"name": "Gross margin %", "formula": "(revenue - units x unit_cost) / revenue", "implemented": True},
            {"name": "Month-on-month growth", "formula": "(this month - last month) / last month", "implemented": True},
            {"name": "Revenue share by store/category", "formula": "group revenue / total revenue", "implemented": True},
            {"name": "Days of cover", "formula": "stock on hand / avg daily units (28d)", "implemented": True},
            {"name": "Stock-out rate", "formula": "stock-out store-sku-days / all store-sku-days (90d)", "implemented": True},
            {"name": "Inventory turnover", "formula": "COGS / average stock value, annualised", "implemented": True},
            {"name": "Forecast accuracy (WAPE)", "formula": "sum|forecast-actual| / sum actual", "implemented": True},
            {"name": "Average basket value", "formula": "revenue / number of bills", "implemented": False,
             "note": "needs bill-level data"},
        ],
    },
    "pharmacy": {
        "label": "Pharmacy",
        "data_needed": ["sales", "inventory", "products (with expiry_date, batch)"],
        "kpis": [
            {"name": "Revenue, units, margin", "formula": "as retail", "implemented": True},
            {"name": "Near-expiry stock value", "formula": "stock value with expiry < 90 days", "implemented": False,
             "note": "needs batch + expiry columns"},
            {"name": "Days of cover", "formula": "as retail", "implemented": True},
        ],
    },
    "services": {
        "label": "Service business (salon, clinic, repair)",
        "data_needed": ["bookings/invoices (date, branch, service, amount)"],
        "kpis": [
            {"name": "Revenue by branch/service", "formula": "sum(amount)", "implemented": True,
             "note": "load invoices as 'sales' with service code as sku and units=1"},
            {"name": "Bookings forecast", "formula": "same forecast engine on daily booking counts", "implemented": True},
            {"name": "Utilisation %", "formula": "booked hours / available hours", "implemented": False,
             "note": "needs staff roster data"},
            {"name": "Repeat customer rate", "formula": "customers with 2+ visits / all customers", "implemented": False,
             "note": "needs customer id (personal data - needs approval)"},
        ],
    },
}
