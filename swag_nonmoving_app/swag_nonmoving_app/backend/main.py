
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import xmlrpc.client
import pandas as pd
from datetime import datetime, timedelta

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ODOO_URL = "https://db.swag.com.sa"
ODOO_DB = "db2"
ODOO_USER = "ziad.m@swag.com.sa"
ODOO_PASS = "7cda7ec6fccb6afc78fd1968d93b09240572ee2b"

chunk_size = 500

def get_odoo_models():
    common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common")
    uid = common.authenticate(ODOO_DB, ODOO_USER, ODOO_PASS, {})
    if not uid:
        raise Exception("Odoo auth failed")
    models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
    return uid, models

def num(v):
    try:
        return float(v or 0)
    except:
        return 0.0

def m2o(v):
    if isinstance(v, list) and len(v) >= 2:
        return v[1]
    return str(v).strip() if v else ""

@app.get("/api/non_moving")
async def non_moving():
    today = datetime.today()
    cutoff_days = 60
    history_days = 365
    history_from = (today - timedelta(days=history_days)).strftime("%Y-%m-%d %H:%M:%S")
    history_to   = today.strftime("%Y-%m-%d %H:%M:%S")

    uid, models = get_odoo_models()

    def fields_get(model):
        return models.execute_kw(
            ODOO_DB, uid, ODOO_PASS,
            model, "fields_get", [],
            {"attributes": ["string","type"]}
        )

    def search(model, domain):
        return models.execute_kw(
            ODOO_DB, uid, ODOO_PASS,
            model, "search", [domain]
        )

    def read(model, ids, fields):
        if not ids:
            return []
        res = []
        for i in range(0, len(ids), chunk_size):
            res.extend(
                models.execute_kw(
                    ODOO_DB, uid, ODOO_PASS,
                    model, "read", [ids[i:i+chunk_size]],
                    {"fields": fields}
                )
            )
        return res

    # POS history
    pos_fields = ["date_order","state","config_id","company_id"]
    pos_ids = search("pos.order", [
        ("date_order",">=",history_from),
        ("date_order","<=",history_to),
        ("state","=","paid")
    ])
    pos_map = {}
    for o in read("pos.order", pos_ids, pos_fields):
        dt = pd.to_datetime(o.get("date_order"), errors="coerce")
        pos_map[o["id"]] = {
            "Branch": m2o(o.get("config_id")),
            "Company": m2o(o.get("company_id")),
            "SaleDate": dt
        }

    pos_lines = read("pos.order.line",
                     search("pos.order.line",[("order_id","in",pos_ids)]),
                     ["order_id","product_id","qty"])
    pos_rows = []
    for ln in pos_lines:
        if not ln.get("order_id") or not ln.get("product_id"):
            continue
        oid = ln["order_id"][0]; pid = ln["product_id"][0]
        od = pos_map.get(oid,{})
        pos_rows.append({
            "Branch": od.get("Branch","Unknown"),
            "ProductID": pid,
            "Qty": num(ln.get("qty")),
            "SaleDate": od.get("SaleDate")
        })
    pos_df = pd.DataFrame(pos_rows)

    # SO history
    so_meta = fields_get("sale.order")
    so_fields = ["confirmation_date","date_order","state","warehouse_id","company_id"]
    date_field = "confirmation_date" if "confirmation_date" in so_meta else "date_order"
    so_ids = search("sale.order", [
        (date_field,">=",history_from),
        (date_field,"<=",history_to),
        ("state","in",["sale","done"])
    ])
    so_map = {}
    for o in read("sale.order", so_ids, so_fields):
        dt = pd.to_datetime(o.get(date_field), errors="coerce")
        so_map[o["id"]] = {
            "Branch": m2o(o.get("warehouse_id")),
            "Company": m2o(o.get("company_id")),
            "SaleDate": dt
        }

    so_lines = read("sale.order.line",
                    search("sale.order.line",[("order_id","in",so_ids)]),
                    ["order_id","product_id","product_uom_qty"])
    so_rows = []
    for ln in so_lines:
        if not ln.get("order_id") or not ln.get("product_id"):
            continue
        oid = ln["order_id"][0]; pid = ln["product_id"][0]
        od = so_map.get(oid,{})
        so_rows.append({
            "Branch": od.get("Branch","Unknown"),
            "ProductID": pid,
            "Qty": num(ln.get("product_uom_qty")),
            "SaleDate": od.get("SaleDate")
        })
    so_df = pd.DataFrame(so_rows)

    # aggregate POS/SO
    if not pos_df.empty:
        pos_df = pos_df.dropna(subset=["SaleDate"])
        pos_agg = (
            pos_df.groupby(["Branch","ProductID"], as_index=False)
                  .agg({"SaleDate":"max","Qty":"sum"})
                  .rename(columns={"SaleDate":"LastSaleDatePOS","Qty":"TotalQtyPOS"})
        )
    else:
        pos_agg = pd.DataFrame(columns=["Branch","ProductID","LastSaleDatePOS","TotalQtyPOS"])

    if not so_df.empty:
        so_df = so_df.dropna(subset=["SaleDate"])
        so_agg = (
            so_df.groupby(["Branch","ProductID"], as_index=False)
                 .agg({"SaleDate":"max","Qty":"sum"})
                 .rename(columns={"SaleDate":"LastSaleDateSO","Qty":"TotalQtySO"})
        )
    else:
        so_agg = pd.DataFrame(columns=["Branch","ProductID","LastSaleDateSO","TotalQtySO"])

    last_sale = pd.merge(pos_agg, so_agg, on=["Branch","ProductID"], how="outer")
    last_sale["LastSaleDatePOS"] = pd.to_datetime(last_sale["LastSaleDatePOS"], errors="coerce")
    last_sale["LastSaleDateSO"] = pd.to_datetime(last_sale["LastSaleDateSO"], errors="coerce")
    last_sale["LastSaleDate"] = last_sale[["LastSaleDatePOS","LastSaleDateSO"]].max(axis=1)

    last_sale["TotalQtyPOS"] = pd.to_numeric(last_sale["TotalQtyPOS"], errors="coerce").fillna(0)
    last_sale["TotalQtySO"] = pd.to_numeric(last_sale["TotalQtySO"], errors="coerce").fillna(0)
    last_sale["TotalQty"] = last_sale["TotalQtyPOS"] + last_sale["TotalQtySO"]

    # stock
    quant_fields = ["product_id","location_id","quantity","reserved_quantity","company_id","warehouse_id"]
    quant_ids = search("stock.quant",[("quantity",">",0)])
    quants = read("stock.quant", quant_ids, quant_fields)
    stock_rows = []
    for q in quants:
        if not q.get("product_id"):
            continue
        pid = q["product_id"][0]
        branch = (m2o(q.get("warehouse_id")) or m2o(q.get("location_id")) or "Unknown")
        stock_rows.append({
            "Branch": branch,
            "ProductID": pid,
            "OnHandQty": num(q.get("quantity")),
            "ReservedQty": num(q.get("reserved_quantity")),
        })
    stock_df = pd.DataFrame(stock_rows)
    stock_agg = (
        stock_df.groupby(["Branch","ProductID"], as_index=False)
                .agg({"OnHandQty":"sum","ReservedQty":"sum"})
    )

    nm = pd.merge(stock_agg, last_sale, on=["Branch","ProductID"], how="left")
    nm["LastSaleDate"] = pd.to_datetime(nm["LastSaleDate"], errors="coerce")
    nm["DaysSinceLastSale"] = (today - nm["LastSaleDate"]).dt.days
    nm["DaysSinceLastSale"] = nm["DaysSinceLastSale"].fillna(999999)

    cutoff_days = cutoff_days
    def status(row):
        if pd.isna(row["LastSaleDate"]):
            return "Never Sold"
        if row["DaysSinceLastSale"] > cutoff_days:
            return f"No Sale > {cutoff_days} days"
        return "Active"

    nm["Status"] = nm.apply(status, axis=1)
    nm_non = nm[(nm["OnHandQty"] > 0) & (nm["DaysSinceLastSale"] > cutoff_days)].copy()

    return {
        "generated_at": today.isoformat(),
        "cutoff_days": cutoff_days,
        "non_moving": nm_non.to_dict(orient="records"),
    }
