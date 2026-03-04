#!/usr/bin/env python3
"""
Price Comparison Scraper
Busca y compara precios de artículos en múltiples tiendas online.
Uso: python price_scraper.py "ssd 1tb"
"""

import argparse
import time
import random
import re
import sys
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup
from tabulate import tabulate


# ── Configuración global ────────────────────────────────────────────────────

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0",
]

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

REQUEST_TIMEOUT = 15   # segundos
DELAY_BETWEEN_REQUESTS = (1.5, 3.5)   # rango aleatorio en segundos


# ── Modelo de datos ─────────────────────────────────────────────────────────

@dataclass
class Product:
    name: str
    price: float
    currency: str
    store: str
    url: str
    availability: str = "Disponible"
    rating: Optional[float] = None
    reviews: Optional[int] = None

    def price_str(self) -> str:
        symbols = {"USD": "$", "EUR": "€", "MXN": "MX$", "ARS": "AR$", "COP": "COP$"}
        sym = symbols.get(self.currency, self.currency + " ")
        return f"{sym}{self.price:,.2f}"


# ── Utilidades ──────────────────────────────────────────────────────────────

def get_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["User-Agent"] = random.choice(USER_AGENTS)
    return session


def safe_get(session: requests.Session, url: str) -> Optional[requests.Response]:
    try:
        resp = session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp
    except requests.RequestException as e:
        print(f"  [!] Error al conectar con {url[:60]}...: {e}", file=sys.stderr)
        return None


def parse_price(raw: str) -> Optional[float]:
    """Extrae un número flotante de una cadena de precio arbitraria."""
    raw = raw.replace("\u00a0", " ").strip()
    # Detecta formato europeo: 1.299,99 → 1299.99
    if re.search(r"\d\.\d{3},\d{2}", raw):
        raw = raw.replace(".", "").replace(",", ".")
    else:
        raw = raw.replace(",", "")
    numbers = re.findall(r"\d+\.?\d*", raw)
    return float(numbers[0]) if numbers else None


def random_delay():
    time.sleep(random.uniform(*DELAY_BETWEEN_REQUESTS))


# ── Scrapers por tienda ─────────────────────────────────────────────────────

def scrape_google_shopping(query: str, session: requests.Session) -> list[Product]:
    """Google Shopping – sección de resultados de compras."""
    products: list[Product] = []
    url = f"https://www.google.com/search?tbm=shop&q={quote_plus(query)}&hl=es&gl=es"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    # Selectores conocidos para la página de Google Shopping (pueden cambiar)
    for card in soup.select("div.sh-dgr__content, div.KZmu8e")[:10]:
        try:
            name_el = card.select_one("h3.tAxDx, h4.A2sOrd, [data-sh-gr]")
            price_el = card.select_one("span.a8Pemb, span.HRLxBb")
            store_el = card.select_one("div.aULzUe, div.E5ocAb")
            link_el = card.select_one("a")

            if not (name_el and price_el):
                continue

            price = parse_price(price_el.text)
            if price is None:
                continue

            link = link_el["href"] if link_el else url
            if link.startswith("/"):
                link = "https://www.google.com" + link

            products.append(Product(
                name=name_el.text.strip()[:120],
                price=price,
                currency="EUR",
                store=store_el.text.strip() if store_el else "Google Shopping",
                url=link,
            ))
        except Exception:
            continue

    return products


def scrape_ebay(query: str, session: requests.Session) -> list[Product]:
    """eBay España / global."""
    products: list[Product] = []
    url = (
        f"https://www.ebay.es/sch/i.html?_nkw={quote_plus(query)}"
        f"&_sop=12&LH_BIN=1&_ipg=20"
    )
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("li.s-item")[:15]:
        try:
            name_el = item.select_one("div.s-item__title")
            price_el = item.select_one("span.s-item__price")
            link_el = item.select_one("a.s-item__link")

            if not (name_el and price_el and link_el):
                continue
            if "Shop on eBay" in name_el.text:
                continue

            price_text = price_el.text.split(" a ")[0]   # rango: tomar el primero
            price = parse_price(price_text)
            if price is None:
                continue

            currency = "USD"
            if "EUR" in price_el.text or "€" in price_el.text:
                currency = "EUR"
            elif "MXN" in price_el.text:
                currency = "MXN"

            products.append(Product(
                name=name_el.text.strip()[:120],
                price=price,
                currency=currency,
                store="eBay",
                url=link_el["href"],
            ))
        except Exception:
            continue

    return products


def scrape_mercadolibre(query: str, session: requests.Session) -> list[Product]:
    """MercadoLibre México (ajusta el dominio según tu región)."""
    products: list[Product] = []
    url = f"https://listado.mercadolibre.com.mx/{quote_plus(query)}"
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("li.ui-search-layout__item")[:15]:
        try:
            name_el = item.select_one("h2.ui-search-item__title")
            price_int = item.select_one("span.andes-money-amount__fraction")
            price_dec = item.select_one("span.andes-money-amount__cents")
            link_el = item.select_one("a.ui-search-link")

            if not (name_el and price_int and link_el):
                continue

            price_raw = price_int.text.replace(",", "")
            if price_dec:
                price_raw += "." + price_dec.text
            price = parse_price(price_raw)
            if price is None:
                continue

            products.append(Product(
                name=name_el.text.strip()[:120],
                price=price,
                currency="MXN",
                store="MercadoLibre",
                url=link_el["href"].split("#")[0],
            ))
        except Exception:
            continue

    return products


def scrape_newegg(query: str, session: requests.Session) -> list[Product]:
    """Newegg.com (principalmente tecnología)."""
    products: list[Product] = []
    url = (
        f"https://www.newegg.com/p/pl?d={quote_plus(query)}"
        f"&N=4131&Order=1"
    )
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div.item-cell")[:15]:
        try:
            name_el = item.select_one("a.item-title")
            price_el = item.select_one("li.price-current")

            if not (name_el and price_el):
                continue

            price = parse_price(price_el.get_text())
            if price is None or price == 0:
                continue

            link = name_el.get("href", "")
            if not link.startswith("http"):
                link = "https://www.newegg.com" + link

            products.append(Product(
                name=name_el.text.strip()[:120],
                price=price,
                currency="USD",
                store="Newegg",
                url=link,
            ))
        except Exception:
            continue

    return products


def scrape_amazon_es(query: str, session: requests.Session) -> list[Product]:
    """Amazon España (resultados de búsqueda)."""
    products: list[Product] = []
    url = f"https://www.amazon.es/s?k={quote_plus(query)}&s=price-asc-rank"
    # Amazon usa cabeceras más estrictas
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    )
    resp = safe_get(session, url)
    if not resp:
        return products

    soup = BeautifulSoup(resp.text, "html.parser")

    for item in soup.select("div[data-component-type='s-search-result']")[:15]:
        try:
            name_el = item.select_one("h2 a span")
            price_whole = item.select_one("span.a-price-whole")
            price_frac = item.select_one("span.a-price-fraction")
            link_el = item.select_one("h2 a")

            if not (name_el and price_whole and link_el):
                continue

            price_raw = price_whole.text.replace(".", "").replace(",", "")
            if price_frac:
                price_raw += "." + price_frac.text
            price = parse_price(price_raw)
            if price is None:
                continue

            link = link_el.get("href", "")
            if link.startswith("/"):
                link = "https://www.amazon.es" + link

            products.append(Product(
                name=name_el.text.strip()[:120],
                price=price,
                currency="EUR",
                store="Amazon ES",
                url=link,
            ))
        except Exception:
            continue

    return products


# ── Registro de scrapers ────────────────────────────────────────────────────

SCRAPERS = {
    "google":       scrape_google_shopping,
    "ebay":         scrape_ebay,
    "mercadolibre": scrape_mercadolibre,
    "newegg":       scrape_newegg,
    "amazon":       scrape_amazon_es,
}


# ── Presentación de resultados ──────────────────────────────────────────────

def display_results(products: list[Product], sort_by: str = "price") -> None:
    if not products:
        print("\nNo se encontraron resultados.")
        return

    if sort_by == "price":
        products.sort(key=lambda p: p.price)
    elif sort_by == "store":
        products.sort(key=lambda p: p.store)

    rows = []
    for i, p in enumerate(products, 1):
        rows.append([
            i,
            p.store,
            p.name[:60] + ("…" if len(p.name) > 60 else ""),
            p.price_str(),
            p.availability,
            p.url[:55] + "…" if len(p.url) > 55 else p.url,
        ])

    headers = ["#", "Tienda", "Producto", "Precio", "Estado", "URL"]
    print("\n" + tabulate(rows, headers=headers, tablefmt="rounded_outline"))

    # Resumen estadístico
    prices = [p.price for p in products]
    print(f"\n  Resultados: {len(products)} productos")
    print(f"  Precio mínimo : {min(products, key=lambda p: p.price).price_str()}  "
          f"({min(products, key=lambda p: p.price).store})")
    print(f"  Precio máximo : {max(products, key=lambda p: p.price).price_str()}  "
          f"({max(products, key=lambda p: p.price).store})")
    avg = sum(prices) / len(prices)
    print(f"  Precio promedio: {avg:,.2f}\n")


def export_csv(products: list[Product], filename: str) -> None:
    import csv
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Tienda", "Producto", "Precio", "Moneda", "Disponibilidad", "URL"])
        for p in products:
            writer.writerow([p.store, p.name, p.price, p.currency, p.availability, p.url])
    print(f"  Resultados exportados a: {filename}")


# ── CLI ─────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Comparador de precios multi-tienda",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python price_scraper.py "ssd 1tb"
  python price_scraper.py "rtx 4070" --stores ebay newegg --sort price
  python price_scraper.py "auriculares sony" --stores amazon --csv resultados.csv
        """,
    )
    parser.add_argument("query", help="Artículo a buscar (ej: 'ssd 1tb samsung')")
    parser.add_argument(
        "--stores",
        nargs="+",
        choices=list(SCRAPERS.keys()),
        default=list(SCRAPERS.keys()),
        metavar="TIENDA",
        help=f"Tiendas a consultar. Disponibles: {', '.join(SCRAPERS)}",
    )
    parser.add_argument(
        "--sort",
        choices=["price", "store"],
        default="price",
        help="Ordenar resultados por precio (default) o por tienda",
    )
    parser.add_argument(
        "--csv",
        metavar="ARCHIVO.csv",
        help="Exportar resultados a CSV",
    )
    parser.add_argument(
        "--max",
        type=float,
        metavar="PRECIO",
        help="Filtrar: mostrar solo productos con precio ≤ PRECIO",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    print(f"\n Buscando: \"{args.query}\"")
    print(f" Tiendas  : {', '.join(args.stores)}")
    print(" " + "─" * 50)

    session = get_session()
    all_products: list[Product] = []

    for store_key in args.stores:
        scraper = SCRAPERS[store_key]
        print(f"  → Consultando {store_key.capitalize()}...", end=" ", flush=True)
        try:
            results = scraper(args.query, session)
            print(f"{len(results)} resultados")
            all_products.extend(results)
        except Exception as e:
            print(f"Error: {e}")
        random_delay()

    # Filtro de precio máximo
    if args.max:
        all_products = [p for p in all_products if p.price <= args.max]
        print(f"\n  Filtro aplicado: precio ≤ {args.max}")

    display_results(all_products, sort_by=args.sort)

    if args.csv:
        export_csv(all_products, args.csv)


if __name__ == "__main__":
    main()
