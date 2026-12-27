"""Lector Vaypol: usa los datos JSON publicos de su sitio Next.js (con filtro de talle y ofertas)."""
import re, time
import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
BASE = "https://www.vaypol.com.ar"


def fetch(site, cfg, norm, has_word):
    home = requests.get(BASE + "/", headers=HEADERS, timeout=30).text
    build = re.search(r'"buildId":"([^"]+)"', home).group(1)
    size, out, seen = cfg["size"].lower(), [], set()
    for term in ["camiseta", "entrenamiento"]:
        for page in range(1, 6):
            url = f"{BASE}/_next/data/{build}/futbolva/productos/o/ofertas/t/{size}/k/{term}/p/{page}.json"
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code != 200:
                break
            pr = r.json()["pageProps"]["initialReduxState"]["products"]
            for it in pr["items"]:
                if it["id"] in seen:
                    continue
                seen.add(it["id"])
                blob = norm(f"{it['name']} {it.get('gender', '')}")
                is_tr = ("remera" in blob and has_word(blob, ["entrenamiento", "training", "precalentamiento", "pre match", "prematch", "tiro"])
                         and has_word(blob, cfg["team_words"]))
                if ("camiseta" not in blob and not is_tr) or has_word(blob, cfg["exclude_words"] + ["nino", "nina"]):
                    continue
                if not has_word(blob, cfg["football_words"] + ["futbol"]):
                    continue
                p = it["all_prices"]
                price, lst = p.get("sale_price"), p.get("original")
                if not price or not lst or lst <= price:
                    continue
                disc = p.get("discount") or round((1 - price / lst) * 100)
                if disc < cfg["min_discount_pct"]:
                    continue
                ins = p.get("installments") or {}
                imgs = it.get("dummy_images") or [{}]
                out.append({"id": f"{site['name']}:{it['id']}", "store": site["name"], "name": it["name"], "brand": it.get("brand_name", ""),
                            "url": f"{BASE}/futbolva/{it['url'].rsplit('-', 1)[0]}", "gender": it.get("gender", ""),
                            "price": price, "list_price": lst, "discount": disc, "installments": ins.get("quantity", 1),
                            "installment_value": ins.get("value", price), "sku": it["sku"], "image": imgs[0].get("url", "")})
            if page >= pr["pagination"]["total"]:
                break
            time.sleep(0.4)
    return out
