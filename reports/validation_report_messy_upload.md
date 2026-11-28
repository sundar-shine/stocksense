# Validation report: messy_sales_upload.xlsx
- Dataset: **sales**
- Rows in file: 306
- Rows loaded: 297
- Exact duplicates removed: 6
- Rows merged (same key): 0
- Rows rejected: 3
- Date formats seen: {'yyyy-mm-dd': 85, 'dd/mm/yyyy': 109, 'dd-mm-yyyy': 105}
- Column mapping: {'date': 'Bill Date', 'store_id': 'Branch Code', 'sku': 'Item Code', 'units_sold': 'Qty', 'unit_price': 'Rate'}

## Rejected rows (first 50)
| Row in file | Reason |
|---|---|
| 5 | missing units_sold |
| 7 | negative units_sold |
| 10 | invalid date |