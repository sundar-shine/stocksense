"""Week 2 ingestion test suite: invalid and mixed-format files."""
import io

import pandas as pd
import pytest

from app.ingestion import IngestionError, detect_dataset, ingest, parse_dates, read_file, suggest_mapping


def csv_bytes(text: str) -> bytes:
    return text.strip().encode("utf-8")


def test_clean_sample_files_load_without_rejects(sample_dir):
    for ds in ["stores", "products", "sales", "inventory"]:
        df, rep = ingest(sample_dir / f"{ds}.csv")
        assert rep.dataset == ds
        assert rep.rejected == []
        assert rep.rows_out == rep.rows_in


def test_messy_excel_is_mapped_and_cleaned(sample_dir):
    df, rep = ingest(sample_dir / "messy_sales_upload.xlsx")
    assert rep.dataset == "sales"
    assert rep.mapping["date"] == "Bill Date" and rep.mapping["units_sold"] == "Qty"
    assert rep.duplicates_removed == 6
    reasons = {r["reason"] for r in rep.rejected}
    assert {"missing units_sold", "negative units_sold", "invalid date"} <= reasons
    assert df["store_id"].str.isupper().all()
    assert df["unit_price"].notna().all()  # rupee symbol + commas parsed
    assert len(rep.date_formats_seen) >= 3


def test_mixed_date_formats_and_excel_serial():
    s = pd.Series(["2026-03-05", "05/03/2026", "05-03-2026", "05.03.2026", "46086", "rubbish"])
    out, seen = parse_dates(s)
    assert (out.iloc[:4] == pd.Timestamp("2026-03-05")).all()
    assert out.iloc[4] == pd.Timestamp("2026-03-05")   # Excel serial 46086
    assert pd.isna(out.iloc[5])
    assert "excel serial" in seen


def test_duplicate_keys_are_summed_for_sales():
    raw = csv_bytes("""
date,store_id,sku,units_sold,unit_price
2026-01-01,S001,P001,2,10
2026-01-01,S001,P001,3,10
""")
    df, rep = ingest(raw, "x.csv")
    assert len(df) == 1 and df.iloc[0]["units_sold"] == 5
    assert rep.rows_merged == 1


def test_duplicate_keys_keep_last_for_inventory():
    raw = csv_bytes("""
date,store_id,sku,stock_on_hand
2026-01-01,S001,P001,10
2026-01-01,S001,P001,7
""")
    df, rep = ingest(raw, "x.csv")
    assert df.iloc[0]["stock_on_hand"] == 7


def test_empty_file_rejected():
    with pytest.raises(IngestionError, match="empty"):
        read_file(b"", "a.csv")


def test_wrong_extension_rejected():
    with pytest.raises(IngestionError, match="Unsupported"):
        read_file(b"hello", "a.pdf")


def test_corrupt_excel_rejected():
    with pytest.raises(IngestionError, match="Could not read"):
        read_file(b"this is not an excel file", "a.xlsx")


def test_unknown_columns_rejected():
    with pytest.raises(IngestionError, match="recognise"):
        ingest(csv_bytes("foo,bar\n1,2"), "a.csv")


def test_missing_required_column_with_forced_dataset():
    with pytest.raises(IngestionError, match="units_sold"):
        ingest(csv_bytes("date,store_id,sku\n2026-01-01,S1,P1"), "a.csv", dataset="sales")


def test_header_only_file():
    with pytest.raises(IngestionError):
        ingest(csv_bytes("date,store_id,sku,units_sold"), "a.csv")


def test_all_rows_bad_gives_zero_rows_and_warning():
    df, rep = ingest(csv_bytes("date,store_id,sku,units_sold\nxx,S1,P1,1\n2026-01-01,S1,P1,-5"), "a.csv")
    assert rep.rows_out == 0 and len(rep.rejected) == 2
    assert any("No valid rows" in w for w in rep.warnings)


def test_detect_dataset_and_synonyms():
    assert detect_dataset(["Bill Date", "Branch Code", "Item Code", "Qty"]) == "sales"
    assert detect_dataset(["Stock Date", "Store", "SKU", "Closing Stock"]) == "inventory"
    assert detect_dataset(["Item Code", "Item Name", "MRP"]) == "products"
    m = suggest_mapping(["Bill Date", "Branch Code", "Item Code", "Qty", "Rate"], "sales")
    assert m["unit_price"] == "Rate"


def test_cp1252_csv_is_read():
    raw = "date,store_id,sku,units_sold\n2026-01-01,S1,Caf\xe9,1\n".encode("cp1252")
    df = read_file(raw, "a.csv")
    assert len(df) == 1


def test_non_numeric_quantity_rejected():
    df, rep = ingest(csv_bytes("date,store_id,sku,units_sold\n2026-01-01,S1,P1,ten"), "a.csv")
    assert rep.rejected[0]["reason"] == "units_sold is not a number"


def test_report_markdown_lists_rejections(sample_dir):
    _, rep = ingest(sample_dir / "messy_sales_upload.xlsx")
    md = rep.to_markdown()
    assert "Rejected rows" in md and "invalid date" in md
