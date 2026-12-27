"""Lector Solo Deportes (Magento): listado HTML + ficha de producto para confirmar talle."""
import html, re, time
import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
BASE = "https://www.solodeportes.com.ar"


def _num(s):
    return float(re.sub(r"[^\d]", "", s))


def fetch(site, cfg, norm, has_word):
    out, seen = [], set()
    for term in ["camiseta futbol", "camiseta seleccion", "camiseta titular", "camiseta entrenamiento", "remera entrenamiento futbol"]:
        for page in range(1, cfg["max_pages_per_term"] + 1):
            try:
                r = requests.get(f"{BASE}/catalogsearch/result/", params={"q": term, "p": page}, headers=HEADERS, timeout=30)
            except Exception as e:
                print(f"  ! Solo Deportes: {e}")
                break
            tiles = r.text.split('<li class="item product product-item">')[1:]
            if r.status_code != 200 or not tiles:
                break
            for tile in tiles:
                m = re.search(r'<a class="product-item-link"\s+href="([^"]+)"[^>]*>\s*(.*?)\s*</a>', tile, re.S)
                old = re.search(r'data-price-type="oldPrice"[^>]*data-price-amount="([\d.]+)"|data-price-amount="([\d.]+)"[^>]*data-price-type="oldPrice"', tile)
                fin = re.search(r'data-price-amount="([\d.]+)"\s+data-price-type="finalPrice"', tile)
                if not (m and old and fin) or m.group(1) in seen:
                    continue
                seen.add(m.group(1))
                url, name = m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
                blob = norm(name)
                is_tr = ("remera" in blob and has_word(blob, ["entrenamiento", "training", "precalentamiento", "pre match", "prematch", "tiro"])
                         and has_word(blob, cfg["team_words"]))
                if ("camiseta" not in blob and not is_tr) or has_word(blob, cfg["exclude_words"] + ["nino", "nina"]):
                    continue
                if not has_word(blob, cfg["football_words"] + ["futbol"]):
                    continue
                price, lst = float(fin.group(1)), float(old.group(1) or old.group(2))
                disc = round((1 - price / lst) * 100)
                if disc < cfg["min_discount_pct"]:
                    continue
                pdp = requests.get(url, headers=HEADERS, timeout=30).text
                labels = [norm(x) for x in re.findall(r'"label":"([^"]+)","products":\[[^\]]+\]', pdp)]
                if cfg["size"].lower() not in labels:
                    continue
                cu = re.search(r"(\d+)\s*cuotas\s*sin\s*inter[eé]s\s*de\s*\$\s*([\d.]+)", html.unescape(pdp), re.I)
                n, val = (int(cu.group(1)), _num(cu.group(2))) if cu else (1, price)
                img = re.search(r'<img class="product-image-photo"\s+src="([^"]+)"', tile)
                pid = re.search(r'data-product-id="(\d+)"', tile)
                out.append({"id": f"{site['name']}:{pid.group(1) if pid else url}", "store": site["name"], "name": name, "brand": "",
                            "url": url, "gender": "", "price": price, "list_price": lst, "discount": disc, "installments": n,
                            "installment_value": val, "sku": pid.group(1) if pid else "", "image": html.unescape(img.group(1)) if img else ""})
            time.sleep(0.4)
    return out
