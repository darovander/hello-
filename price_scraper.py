#!/usr/bin/env python3
"""
Comparador de Precios Argentina
Busca y compara precios en las principales tiendas online argentinas.
Uso: python price_scraper.py "ssd 1tb"
"""

import argparse
import time
import random
import re
import sys
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup
from tabulate import tabulate


# ── Configuración ───────────────────────────────────────────────────────────

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0",
]

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

REQUEST_TIMEOUT = 15
DELAY = (1.5, 3.5)


# ── Modelo de datos ─────────────────────────────────────────────────────────

@dataclass
class Product:
    name: str
    price: float
    store: str
    url: str
    availability: str = "Disponible"

    def price_str(self) -> str:
        return f"$ {self.price:,.0f}"


# ── Utilidades ──────────────────────────────────────────────────────────────

def get_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    s.headers["User-Agent"] = random.choice(USER_AGENTS)
    return s


def safe_get(session: requests.Session, url: str) -> Optional[requests.Response]:
    try:
        resp = session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp
    except requests.RequestException as e:
        print(f"  [!] Error: {e}", file=sys.stderr)
        return None


def parse_price(raw: str) -> Optional[float]:
    """Convierte texto de precio a float, soportando formato argentino (1.299.999)."""
    raw = raw.replace("\u00a0", "").replace(" ", "").strip()
    # Formato AR: 1.299.999 (puntos como separador de miles, sin decimales)
    raw = re.sub(r"[^\d.,]", "", raw)
    # Si termina en ,XX (centavos) → conservar como decimal
    if re.search(r",\d{1,2}$", raw):
        raw = raw.replace(".", "").replace(",", ".")
    else:
        # Solo miles con puntos
        raw = raw.replace(",", "").replace(".", "")
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def random_delay():
    time.sleep(random.uniform(*DELAY))


# ── Scrapers por tienda ─────────────────────────────────────────────────────

def scrape_mercadolibre(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://listado.mercadolibre.com.ar/{quote_plus(query)}"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("li.ui-search-layout__item")[:15]:
        try:
            name_el = item.select_one("h2.ui-search-item__title, h3.ui-search-item__title")
            price_int = item.select_one("span.andes-money-amount__fraction")
            link_el = item.select_one("a.ui-search-link, a.ui-search-item__image-link")

            if not (name_el and price_int and link_el):
                continue

            price = parse_price(price_int.text)
            if not price:
                continue

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="MercadoLibre",
                url=link_el["href"].split("#")[0],
            ))
        except Exception:
            continue
    return products


def scrape_fravega(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.fravega.com/l/?keyword={quote_plus(query)}&sort=price_asc"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("article.sc-eFwBKN, li[class*='product']")[:15]:
        try:
            name_el = item.select_one("span[class*='title'], h2, h3")
            price_el = item.select_one("span[class*='price'], b[class*='price']")
            link_el = item.select_one("a")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.fravega.com" + link

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Fravega",
                url=link,
            ))
        except Exception:
            continue
    return products


def scrape_garbarino(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.garbarino.com/search?q={quote_plus(query)}&sort=price_asc"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div.product-item, div[class*='product-card'], article")[:15]:
        try:
            name_el = item.select_one("h2, h3, span[class*='name'], a[class*='name']")
            price_el = item.select_one("span[class*='price']:not([class*='old'])")
            link_el = item.select_one("a[href]")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.garbarino.com" + link

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Garbarino",
                url=link,
            ))
        except Exception:
            continue
    return products


def scrape_musimundo(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.musimundo.com/search?q={quote_plus(query)}&sortBy=price"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div.product-item, li.product, div[class*='product']")[:15]:
        try:
            name_el = item.select_one("h2, h3, p[class*='name'], span[class*='name']")
            price_el = item.select_one("span[class*='price']:not([class*='old']):not([class*='from'])")
            link_el = item.select_one("a[href]")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.musimundo.com" + link

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Musimundo",
                url=link,
            ))
        except Exception:
            continue
    return products


def scrape_cetrogar(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.cetrogar.com.ar/catalogsearch/result/?q={quote_plus(query)}"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("li.product-item, div.product-item")[:15]:
        try:
            name_el = item.select_one("a.product-item-link, strong.product-item-name")
            price_el = item.select_one("span.price")
            link_el = item.select_one("a.product-item-link")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Cetrogar",
                url=link_el.get("href", ""),
            ))
        except Exception:
            continue
    return products


def scrape_ribeiro(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.ribeiro.com.ar/busca?q={quote_plus(query)}"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div.product-box, div[class*='product-card'], article")[:15]:
        try:
            name_el = item.select_one("h2, h3, span[class*='name'], p[class*='name']")
            price_el = item.select_one("span[class*='price']:not([class*='old'])")
            link_el = item.select_one("a[href]")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.ribeiro.com.ar" + link

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Ribeiro",
                url=link,
            ))
        except Exception:
            continue
    return products


def scrape_megatone(query: str, session: requests.Session) -> list[Product]:
    products = []
    url = f"https://www.megatone.net/Search/?Criteria={quote_plus(query)}"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div.product, li.product, article[class*='product']")[:15]:
        try:
            name_el = item.select_one("h2, h3, span[class*='name'], a[class*='title']")
            price_el = item.select_one("span[class*='price']:not([class*='old'])")
            link_el = item.select_one("a[href]")

            if not (name_el and price_el and link_el):
                continue

            price = parse_price(price_el.text)
            if not price:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.megatone.net" + link

            products.append(Product(
                name=name_el.text.strip()[:100],
                price=price,
                store="Megatone",
                url=link,
            ))
        except Exception:
            continue
    return products


# ── Registro de scrapers ────────────────────────────────────────────────────

SCRAPERS = {
    "mercadolibre": scrape_mercadolibre,
    "fravega":      scrape_fravega,
    "garbarino":    scrape_garbarino,
    "musimundo":    scrape_musimundo,
    "cetrogar":     scrape_cetrogar,
    "ribeiro":      scrape_ribeiro,
    "megatone":     scrape_megatone,
}


# ── Presentación ────────────────────────────────────────────────────────────

def display_results(products: list[Product], sort_by: str = "price") -> None:
    if not products:
        print("\nNo se encontraron resultados.")
        return

    if sort_by == "price":
        products.sort(key=lambda p: p.price)
    else:
        products.sort(key=lambda p: p.store)

    rows = []
    for i, p in enumerate(products, 1):
        name = p.name[:58] + "…" if len(p.name) > 58 else p.name
        url  = p.url[:50] + "…" if len(p.url) > 50 else p.url
        rows.append([i, p.store, name, p.price_str(), url])

    headers = ["#", "Tienda", "Producto", "Precio (ARS)", "URL"]
    print("\n" + tabulate(rows, headers=headers, tablefmt="rounded_outline"))

    if products:
        cheapest = min(products, key=lambda p: p.price)
        priciest = max(products, key=lambda p: p.price)
        avg = sum(p.price for p in products) / len(products)
        print(f"\n  Total encontrados : {len(products)} productos")
        print(f"  Mas barato        : {cheapest.price_str()}  →  {cheapest.store}")
        print(f"  Mas caro          : {priciest.price_str()}  →  {priciest.store}")
        print(f"  Precio promedio   : $ {avg:,.0f}\n")


def export_csv(products: list[Product], filename: str) -> None:
    import csv
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Tienda", "Producto", "Precio ARS", "Disponibilidad", "URL"])
        for p in products:
            writer.writerow([p.store, p.name, p.price, p.availability, p.url])
    print(f"  Exportado a: {filename}")


# ── CLI ─────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    tiendas = ", ".join(SCRAPERS)
    parser = argparse.ArgumentParser(
        description="Comparador de precios - Tiendas Argentina",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Tiendas disponibles: {tiendas}

Ejemplos:
  python price_scraper.py "ssd 1tb"
  python price_scraper.py "notebook lenovo" --stores mercadolibre fravega
  python price_scraper.py "monitor 27" --max 500000 --csv resultados.csv
  python price_scraper.py "auriculares" --sort store
        """,
    )
    parser.add_argument("query", help="Producto a buscar (ej: 'ssd 1tb samsung')")
    parser.add_argument(
        "--stores", nargs="+",
        choices=list(SCRAPERS.keys()),
        default=list(SCRAPERS.keys()),
        metavar="TIENDA",
        help="Tiendas a consultar (default: todas)",
    )
    parser.add_argument(
        "--sort", choices=["price", "store"], default="price",
        help="Ordenar por precio (default) o tienda",
    )
    parser.add_argument(
        "--max", type=float, metavar="PRECIO",
        help="Mostrar solo productos con precio <= PRECIO (en ARS)",
    )
    parser.add_argument(
        "--csv", metavar="ARCHIVO.csv",
        help="Exportar resultados a CSV",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    print(f"\n Buscando : \"{args.query}\"")
    print(f" Tiendas  : {', '.join(args.stores)}")
    print(" " + "─" * 55)

    session = get_session()
    all_products: list[Product] = []

    for key in args.stores:
        print(f"  → {SCRAPERS[key].__name__.replace('scrape_','').capitalize():15}", end=" ", flush=True)
        try:
            results = SCRAPERS[key](args.query, session)
            print(f"{len(results)} resultados")
            all_products.extend(results)
        except Exception as e:
            print(f"Error: {e}")
        random_delay()

    if args.max:
        all_products = [p for p in all_products if p.price <= args.max]
        print(f"\n  Filtro: precio ≤ $ {args.max:,.0f}")

    display_results(all_products, sort_by=args.sort)

    if args.csv:
        export_csv(all_products, args.csv)


if __name__ == "__main__":
    main()
