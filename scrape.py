"""Bot de ofertas de camisetas de futbol (VTEX). Uso: python scrape.py [--no-notify]"""
import json, os, re, sys, time, unicodedata
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DOCS = ROOT / "docs"
DOCS.mkdir(exist_ok=True)
DATA, SEEN = DOCS / "data.json", ROOT / "seen.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def has_word(text, words):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(norm(w)) + r"(?![a-z0-9])", text) for w in words)


def fetch_site(site):
    out, seen_ids = [], set()
    for term in CFG["search_terms"]:
        for page in range(CFG["max_pages_per_term"]):
            url = f"{site['base']}/api/catalog_system/pub/products/search"
            params = {"ft": term, "_from": page * 50, "_to": page * 50 + 49}
            try:
                r = requests.get(url, params=params, headers=HEADERS, timeout=30)
                if r.status_code not in (200, 206):
                    break
                prods = r.json()
            except Exception as e:
                print(f"  ! {site['name']} '{term}' p{page}: {e}")
                break
            if not prods:
                break
            for p in prods:
                if p["productId"] not in seen_ids:
                    seen_ids.add(p["productId"])
                    out.append(p)
            if len(prods) < 50:
                break
            time.sleep(0.4)
    return out


def first(p, key):
    for k, v in p.items():
        if norm(k) == norm(key) and v:
            return " ".join(v) if isinstance(v, list) else str(v)
    return ""


def evaluate(p, site):
    name = p["productName"]
    blob = norm(" ".join([name, first(p, "Género"), first(p, "Disciplina"), first(p, "Versión De la Camiseta"),
                          first(p, "Tipo De Camiseta"), " ".join(p.get("categories", []))]))
    is_training_tee = ("remera" in blob and has_word(blob, ["entrenamiento", "training", "precalentamiento", "pre match", "prematch", "tiro"])
                       and has_word(blob, CFG["team_words"]))
    if "camiseta" not in blob and "casaca" not in blob and not is_training_tee:
        return None
    if has_word(blob, CFG["exclude_words"]):
        return None
    if not (has_word(blob, ["futbol"]) or has_word(norm(name) + " " + norm(first(p, "Clubes")), CFG["football_words"])):
        return None
    best = None
    for it in p["items"]:
        sizes = [norm(x) for x in (it.get("Talle") or it.get("talles") or it.get("Talles") or [])]
        if not sizes:
            sizes = [norm(it.get("name", "")).split("talle:")[-1].strip()]
        if not set(sizes) & {CFG["size"].lower()} | set(CFG.get("size_aliases", [])) & set(sizes):
            continue
        for s in it["sellers"]:
            o = s["commertialOffer"]
            if o["AvailableQuantity"] <= 0 or o["Price"] <= 0:
                continue
            lst = o["ListPrice"] or o["Price"]
            disc = round((1 - o["Price"] / lst) * 100) if lst > o["Price"] else 0
            ins = [i for i in o["Installments"] if i["InterestRate"] == 0]
            cuotas = max([i["NumberOfInstallments"] for i in ins] or [1])
            cuota_val = next((i["Value"] for i in ins if i["NumberOfInstallments"] == cuotas), o["Price"])
            cards = sorted({i["PaymentSystemName"] for i in ins if i["NumberOfInstallments"] == cuotas and i.get("PaymentSystemName")}) if cuotas > 1 else []
            cand = {"price": o["Price"], "list_price": lst, "discount": disc, "installments": cuotas,
                    "installment_value": cuota_val, "cards": cards, "sku": it["itemId"], "image": (it["images"] or [{}])[0].get("imageUrl", "")}
            if best is None or cand["price"] < best["price"]:
                best = cand
    if not best:
        return None
    return {"id": f"{site['name']}:{p['productId']}", "store": site["name"], "name": name, "brand": p.get("brand", ""),
            "url": p["link"], "gender": first(p, "Género"), **best}


def notify(items):
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat or not items:
        print(f"Telegram: {'sin credenciales' if not token else 'nada nuevo'} ({len(items)} items)")
        return
    items = sorted(items, key=lambda i: i["price"])  # mas baratas primero
    for it in items[:20]:
        fmt = lambda n: f"{n:,.0f}".replace(",", ".")
        c = f"{it['installments']} cuotas sin interés de ${fmt(it['installment_value'])}" if it["installments"] > 1 else "sin cuotas"
        if it.get("cards"):
            c += f" ({', '.join(it['cards'])})"
        txt = f"🔥 {it['name']}\n{it['store']} · Talle {CFG['size']}\n${fmt(it['price'])} (-{it['discount']}%, antes ${fmt(it['list_price'])})\n💳 {c}\n{it['url']}"
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", data={"chat_id": chat, "text": txt}, timeout=30)
    if len(items) > 20:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": f"...y {len(items) - 20} más en la web"}, timeout=30)


def main():
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    first_run = not SEEN.exists()
    items = []
    for site in CFG["sites"]:
        try:
            if site.get("type") in ("sfcc", "vaypol", "solodeportes"):
                import importlib
                found = importlib.import_module(site["type"]).fetch(site, CFG, norm, has_word) or []
                print(f"{site['name']}: {len(found)} ofertas talle {CFG['size']}")
            else:
                raw = fetch_site(site)
                found = [x for x in (evaluate(p, site) for p in raw) if x]
                print(f"{site['name']}: {len(raw)} productos, {len(found)} camisetas talle {CFG['size']}")
        except Exception as e:  # una tienda caida no tumba al resto
            print(f"{site['name']}: ERROR {e}")
            continue
        items += found
    offers = [i for i in items if i["discount"] >= CFG["min_discount_pct"] and i["installments"] >= CFG["min_installments"]]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fresh = []
    for it in offers:
        prev = seen.get(it["id"])
        it["first_seen"] = prev["first_seen"] if prev else now
        if not prev or it["price"] < prev["price"]:
            fresh.append(it)
            it["is_new"] = True
        seen[it["id"]] = {"price": it["price"], "first_seen": it["first_seen"]}
    offers.sort(key=lambda i: (-i["discount"], i["price"]))
    DATA.write_text(json.dumps({"updated": now, "size": CFG["size"], "min_discount": CFG["min_discount_pct"],
                                "items": offers, "all_count": len(items)}, ensure_ascii=False, indent=1), encoding="utf-8")
    SEEN.write_text(json.dumps(seen, indent=0))
    print(f"{len(offers)} ofertas, {len(fresh)} nuevas")
    if "--no-notify" not in sys.argv and not first_run:
        notify(fresh)


if __name__ == "__main__":
    if "--test" in sys.argv:
        r = requests.post(f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage",
                          data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": "✅ Bot de camisetas conectado. Te voy a avisar cuando salgan ofertas talle L."}, timeout=30)
        print(r.status_code, r.text)
        sys.exit(0 if r.ok else 1)
    main()
