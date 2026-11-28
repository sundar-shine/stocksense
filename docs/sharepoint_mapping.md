# Microsoft Lists / SharePoint integration (Week 7)

Status: **mock adapter working and tested; real Graph adapter written but disabled and untested** (no tenant access / no authorization).

## List schema
### SalesList
| List column (internal name) | Type | → field |
|---|---|---|
| SaleDate | Date | date |
| StoreCode | Single line text | store_id |
| ItemCode | Single line text | sku |
| Quantity | Number | units_sold |
| UnitPrice | Currency (optional) | unit_price |

### StockList
| List column | Type | → field |
|---|---|---|
| StockDate | Date | date |
| StoreCode | Single line text | store_id |
| ItemCode | Single line text | sku |
| ClosingStock | Number | stock_on_hand |

SharePoint document library alternative: drop CSV/XLSX files into a library folder that is synced to `data/incoming/` (OneDrive sync) and the normal refresh job loads them.

## Sync behaviour (`app/sharepoint.py → sync_list`)
1. Fetch all items (Graph paging handled).
2. Same item id twice → keep newest `lastModifiedDateTime`.
3. Different items with the same date+store+sku → newest edit wins.
4. Same cleaning rules as file uploads; bad rows rejected with reasons.
5. Connection/permission errors are returned in `errors`, never crash the refresh.

## To enable the real connector (needs approval)
1. KGIT IT registers an Entra ID app with `Sites.Read.All` (application) – admin consent.
2. Get the site id: `GET https://graph.microsoft.com/v1.0/sites/{host}:/sites/{site-name}`.
3. Obtain a token at run time (MSAL client credentials); store the secret in a vault, not in files.
4. Set `KGA_GRAPH_ENABLED=true`, then `GraphSharePointAdapter(site_id, token)`.
5. Test first on a sandbox site with synthetic data.
