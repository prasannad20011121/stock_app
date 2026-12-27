"""Reads the holdings file that Groww, Zerodha and other brokers let people download (Excel or CSV).
Brokers name their columns differently and put personal details above the table, so the header row is searched for."""
import csv
import io
import re
import zipfile

LARGEST = 5_000_000
COLUMNS = {
    "isin": {"isin", "isincode", "isinno"},
    "symbol": {"symbol", "tradingsymbol", "stocksymbol", "nsesymbol", "instrument", "scrip", "scripcode", "ticker"},
    "name": {"stockname", "companyname", "company", "name", "scripname", "securityname", "stock", "security"},
    "quantity": {"quantity", "qty", "quantityavailable", "netquantity", "netqty", "totalquantity", "totalqty", "holdingquantity", "holdingsquantity", "shares", "noofshares"},
    "price": {"averagebuyprice", "averageprice", "avgprice", "avgcost", "averagecost", "avgbuyprice", "buyaverage", "buyavg", "averagecostprice", "avgcostprice", "averagetradedprice", "buyprice"},
}


class Unreadable(Exception):
    pass


def _plain(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _number(text) -> float | None:
    if isinstance(text, (int, float)):
        return float(text)
    clean = re.sub(r"[₹,\s]|Rs\.?|INR", "", str(text or ""), flags=re.I)
    try:
        return float(clean)
    except ValueError:
        return None


def _rows(data: bytes) -> list[list]:
    if len(data) > LARGEST:
        raise Unreadable("That file is too large to be a holdings file")
    if data[:4] == b"PK\x03\x04":
        import openpyxl
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 60_000_000:
                    raise Unreadable("That file is too large to be a holdings file")
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            return [list(row) for sheet in book.worksheets for row in sheet.iter_rows(values_only=True, max_row=5000, max_col=60)]
        except Unreadable:
            raise
        except Exception:
            raise Unreadable("That Excel file could not be opened. Try saving it as CSV first") from None
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise Unreadable("This is an old Excel format (.xls). Open it in Excel and save it as .xlsx or CSV")
    if data[:4] == b"%PDF":
        raise Unreadable("This is a PDF. Download the Excel or CSV version of your holdings instead")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    first = next((line for line in text.splitlines() if _plain(line) and any(d in line for d in ",;\t")), "")
    split = max(",;\t", key=first.count)
    return list(csv.reader(io.StringIO(text), delimiter=split))


def _header(row: list) -> dict[str, int] | None:
    at: dict[str, int] = {}
    for i, cell in enumerate(row):
        word = _plain(cell)
        for kind, words in COLUMNS.items():
            if word in words and kind not in at:
                at[kind] = i
    return at if "quantity" in at and "price" in at and at.keys() & {"isin", "symbol", "name"} else None


def _short(name: str) -> str:
    return _plain(re.sub(r"\b(ltd|limited|the|co|company|corporation|corp|india)\b\.?", "", str(name or "").lower()))


def read(data: bytes, stocks: list[dict]) -> dict:
    """stocks are the app's own (symbol, name, isin). Returns what was recognised and what was not, and why."""
    by_isin, by_symbol = {s["isin"]: s for s in stocks if s["isin"]}, {s["symbol"]: s for s in stocks}
    by_name: dict[str, list] = {}
    for s in stocks:
        by_name.setdefault(_short(s["name"]), []).append(s)
    at, found, missing = None, {}, []
    for row in _rows(data):
        header = _header(row)
        if header:
            at = header
            continue
        if not at:
            continue
        cell = lambda kind: row[at[kind]] if kind in at and at[kind] < len(row) else None
        isin, symbol, name = (str(cell(k) or "").strip() for k in ("isin", "symbol", "name"))
        quantity, price = _number(cell("quantity")), _number(cell("price"))
        shown = name or symbol or isin
        if not shown or quantity is None or _plain(shown) in ("total", "grandtotal"):
            continue
        symbol = re.sub(r"(\.NS|-(EQ|BE|BZ|SM|ST))$", "", symbol.upper())
        same = by_name.get(_short(name or symbol), [])
        s = by_isin.get(isin.upper()) or by_symbol.get(symbol) or (same[0] if len(same) == 1 else None)
        if quantity <= 0:
            continue
        if not s:
            missing.append({"name": shown, "why": "not in the app: it covers NSE shares, not funds, ETFs, bonds or the SME market"})
        elif not price or price <= 0:
            missing.append({"name": shown, "why": "the file has no buy price for it"})
        elif s["symbol"] in found:  # the same share in two lines, for example pledged and free
            f = found[s["symbol"]]
            f["price"] = (f["quantity"] * f["price"] + quantity * price) / (f["quantity"] + quantity)
            f["quantity"] += quantity
        else:
            found[s["symbol"]] = {"symbol": s["symbol"], "name": s["name"], "quantity": quantity, "price": price}
    if at is None:
        raise Unreadable("No holdings table was found. The file needs columns for the stock, the quantity and the average buy price")
    return {"found": list(found.values()), "missing": missing}
