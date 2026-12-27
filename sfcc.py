"""Lector para tiendas Salesforce Commerce Cloud: Dexter, Stock Center, Moov."""
import html, re, time
import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
SIZE_RE = re.compile(r'data-attr-value="([^"]+)"\s+variation-available="(true|false)"')


def _money(s):
    return float(s)


def _tiles(base, term, cfg):
    for page in range(cfg["max_pages_per_term"]):
        try:
            r = requests.get(f"{base}/buscar", params={"q": term, "start": page * 48, "sz": 48}, headers=HEADERS, timeout=30)
        except Exception as e:
            print(f"  ! {base} '{term}': {e}")
            return
        if r.status_code != 200:
            return
        parts = r.text.split('<div class="product" data-pid="')[1:]
        if not parts:
            return
        for part in parts:
            yield html.unescape(part)
        if len(parts) < 48:
            return
        time.sleep(0.4)


def _size_available(base, href, size, aliases):
    try:
        r = requests.get(base + href, headers=HEADERS, timeout=30)
    except Exception:
        return False
    wanted = {size.lower(), *aliases}
    return any(v == "true" and k.strip().lower() in wanted for k, v in SIZE_RE.findall(r.text))


def fetch(site, cfg, norm, has_word):
    base, seen, out = site["base"], set(), []
    for term in cfg["search_terms"][:3]:
        for tile in _tiles(base, term, cfg):
            pid = tile.split('"', 1)[0]
            if pid in seen:
                continue
            seen.add(pid)
            m = re.search(r'class="pdp-link">\s*<a class="link" href="([^"]+)" title="([^"]*)"', tile)
            sale = re.search(r'class="sales">\s*<span class="value" content="([\d.]+)"', tile)
            lst = re.search(r'strike-through list">\s*<span class="value" content="([\d.]+)"', tile)
            if not (m and sale and lst):
                continue
            href, name = m.group(1), m.group(2)
            cat = re.search(r'"item_category":"([^"]*)"', tile)
            cat = cat.group(1) if cat else ""
            blob = norm(f"{name} {cat}")
            is_tr = ("remera" in blob and has_word(blob, ["entrenamiento", "training", "precalentamiento", "pre match", "prematch", "tiro"])
                     and has_word(blob, cfg["team_words"]))
            if ("camiseta" not in blob and not is_tr) or has_word(blob, cfg["exclude_words"]) or has_word(blob, ["infantil", "nino", "nina"]):
                continue
            if not has_word(blob, cfg["football_words"] + ["futbol"]):
                continue
            price, list_price = _money(sale.group(1)), _money(lst.group(1))
            if list_price <= price:
                continue
            disc = round((1 - price / list_price) * 100)
            if disc < cfg["min_discount_pct"]:
                continue
            if not _size_available(base, href, cfg["size"], cfg.get("size_aliases", [])):
                continue
            cu = re.search(r"(\d+) cuotas sin inter.{0,20}?de \$([\d.]+)", tile)
            n, val = (int(cu.group(1)), float(cu.group(2).replace(".", ""))) if cu else (1, price)
            img = re.search(r'class="tile-image primary-image"\s+src="([^"]+)"', tile)
            out.append({"id": f"{site['name']}:{pid}", "store": site["name"], "name": name, "brand": "", "url": base + href,
                        "gender": cat, "price": price, "list_price": list_price, "discount": disc, "installments": n,
                        "installment_value": val, "sku": pid, "image": img.group(1) if img else ""})
    return out
