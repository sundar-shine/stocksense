# Data dictionary

All sample files are in `data/sample/` (synthetic, 01 Nov 2025 – 31 Oct 2026, 3 stores × 10 products).

## stores
| Column | Type | Required | Meaning |
|---|---|---|---|
| store_id | text | yes | Short code, e.g. S001 (stored upper-case) |
| store_name | text | yes | Display name |
| city | text | no | City |

## products
| Column | Type | Required | Meaning |
|---|---|---|---|
| sku | text | yes | Product code (upper-case) |
| product_name | text | yes | Display name |
| category | text | no | Group used in dashboards |
| unit_price | number ₹ | no | Default selling price (used when a sales row has no price) |
| unit_cost | number ₹ | no | Purchase cost (needed for margin and turnover) |
| lead_time_days | integer | no | Days from order to delivery (used by LOW_STOCK alert) |
| reorder_point | number | no | Stock level at which to reorder |

## sales (one row per date + store + sku)
| Column | Type | Required | Meaning |
|---|---|---|---|
| date | date | yes | Sale date |
| store_id | text | yes | Must match stores (unknown ids become placeholders + warning) |
| sku | text | yes | Must match products (unknown become placeholders + warning) |
| units_sold | number ≥ 0 | yes | Units sold that day |
| unit_price | number ₹ | no | Price; product master price used if blank |
| revenue | number ₹ | calculated | units_sold × unit_price |

## inventory (one row per date + store + sku)
| Column | Type | Required | Meaning |
|---|---|---|---|
| date | date | yes | Snapshot date (end of day) |
| store_id, sku | text | yes | As above |
| stock_on_hand | number ≥ 0 | yes | Closing stock |

## Column names that are recognised automatically
| Field | Also accepted (case/spaces ignored) |
|---|---|
| date | sale date, bill date, txn date, invoice date, stock date |
| store_id | store, store code, branch, branch code, outlet, location, shop id |
| sku | item code, product code, product id, item, barcode |
| units_sold | qty, quantity, units, sales qty |
| unit_price | price, rate, selling price, MRP |
| stock_on_hand | stock, closing stock, on hand, SOH, balance qty |

## Cleaning rules
| Problem | What happens | Shown in report |
|---|---|---|
| Exact duplicate row | Removed | duplicates_removed |
| Same date+store+sku in sales | Summed (treated as separate bills) | rows_merged + warning |
| Same date+store+sku in inventory | Last row kept | rows_merged + warning |
| Date in yyyy-mm-dd, dd/mm/yyyy, dd-mm-yyyy, dd.mm.yyyy, yyyy/mm/dd, Excel serial | Converted | date_formats_seen |
| Unreadable date | Row rejected | rejected (row number + reason) |
| ₹, commas, spaces in numbers | Removed | – |
| Text in a number column | Row rejected | rejected |
| Missing required value | Row rejected (never guessed) | rejected |
| Negative quantity or stock | Row rejected (returns need a separate process) | rejected |
| Missing price | Product master price used | warning |

Day-first is assumed for ambiguous dates like 05/03/2026 (= 5 March), as is normal in India.
