from __future__ import annotations

import asyncio
import html
import json
import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl


APP_NAME = "Extractor Falabella Perú"
MAX_URL_LENGTH = 2000
REQUEST_TIMEOUT_SECONDS = 35
MAX_RETRIES = 2

ALLOWED_HOSTS = {
    "www.falabella.com.pe",
    "falabella.com.pe",
}

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-PE,es;q=0.9,en;q=0.8",
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Cache-Control": "no-cache",
}

app = FastAPI(
    title=APP_NAME,
    version="1.0.0",
    docs_url="/docs",
    redoc_url=None,
)

app.mount("/static", StaticFiles(directory="static"), name="static")


class ExtractRequest(BaseModel):
    url: HttpUrl


def clean_text(value: Any) -> str:
    """Convierte texto/HTML a texto legible."""
    if value is None:
        return ""

    value = html.unescape(str(value))
    value = value.replace("\\n", " ").replace("\\r", " ").replace("\\t", " ")
    value = value.replace("&lt;", "<").replace("&gt;", ">")
    value = value.replace("&quot;", '"').replace("&#x27;", "'")

    soup = BeautifulSoup(value, "lxml")
    text = soup.get_text(" ", strip=True)

    return re.sub(r"\s+", " ", text).strip()


def parse_product_url(url: str) -> dict[str, str]:
    """Extrae productId y variantId visibles desde la URL."""
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]

    product_id = ""
    variant_id = ""

    if "product" in parts:
        index = parts.index("product")

        if index + 1 < len(parts):
            product_id = parts[index + 1]

        if len(parts) >= index + 3:
            variant_id = parts[-1]

    return {
        "product_id": product_id,
        "variant_id": variant_id,
    }


def normalize_price(value: Any) -> float | None:
    """Convierte precios de Falabella a número."""
    if value is None:
        return None

    if isinstance(value, list):
        value = value[0] if value else None

    if value is None:
        return None

    clean_value = str(value).replace("S/", "").replace(",", "").strip()
    match = re.search(r"\d+(?:\.\d+)?", clean_value)

    return float(match.group()) if match else None


def normalize_specifications(specifications: Any) -> list[dict[str, str]]:
    """Normaliza la ficha técnica."""
    if not isinstance(specifications, list):
        return []

    result = []

    for item in specifications:
        if not isinstance(item, dict):
            continue

        name = clean_text(item.get("name") or item.get("label") or "")
        value = clean_text(item.get("value") or item.get("data") or "")

        if name or value:
            result.append({
                "name": name,
                "value": value,
            })

    return result


def build_thumbnail_url(url: str) -> str:
    """Genera una miniatura sin reemplazar el enlace original."""
    if not url:
        return ""

    if "media.falabella.com" not in url:
        return url

    if "/public" not in url:
        return url

    return url.replace(
        "/public",
        "/w=350,h=350,fit=pad"
    )


def extract_image_urls(
    product: dict[str, Any],
    variant: dict[str, Any],
) -> list[dict[str, str]]:
    """Obtiene imágenes de variante y producto sin repetir enlaces."""
    output: list[dict[str, str]] = []
    seen: set[str] = set()

    def add_image(url: Any, media_type: str = "image") -> None:
        if not isinstance(url, str):
            return

        if not url.startswith("http"):
            return

        if url in seen:
            return

        seen.add(url)

        output.append({
            "original": url,
            "thumbnail": build_thumbnail_url(url),
            "media_type": media_type,
        })

    for media in variant.get("medias") or []:
        if isinstance(media, dict):
            add_image(
                media.get("url"),
                str(media.get("mediaType") or "image"),
            )

    for media in product.get("medias") or []:
        if isinstance(media, dict):
            add_image(
                media.get("url"),
                str(media.get("mediaType") or "image"),
            )

    return output


def normalize_prices(variant: dict[str, Any]) -> dict[str, Any]:
    """Clasifica precios de evento, normal, CMR y otros."""
    prices = variant.get("prices") or []

    result = {
        "current": None,
        "normal": None,
        "cmr": None,
        "currency": "PEN",
        "discount_percent": None,
        "validity": None,
        "all_prices": [],
    }

    for item in prices:
        if not isinstance(item, dict):
            continue

        price_type = str(item.get("type") or "").lower()
        price = normalize_price(item.get("price"))
        currency = item.get("currencyCode") or "PEN"
        crossed = bool(item.get("crossed"))

        price_item = {
            "type": item.get("type") or "",
            "price": price,
            "currency": currency,
            "crossed": crossed,
            "label": clean_text(item.get("label") or ""),
            "validity": item.get("validity"),
        }

        result["all_prices"].append(price_item)
        result["currency"] = currency

        if item.get("validity"):
            result["validity"] = item.get("validity")

        if "cmr" in price_type:
            result["cmr"] = price
        elif "normal" in price_type or crossed:
            result["normal"] = price
        elif price is not None:
            result["current"] = price

    if result["current"] is None and variant.get("minPrice") is not None:
        result["current"] = normalize_price(variant.get("minPrice"))

    badge = variant.get("discountBadge") or {}

    if isinstance(badge, dict):
        result["discount_percent"] = badge.get("label")

    return result


def normalize_variant(
    product: dict[str, Any],
    variant: dict[str, Any],
) -> dict[str, Any]:
    """Normaliza una variante individual."""
    variant_attributes = variant.get("attributes") or {}
    offerings = variant.get("offerings") or []
    first_offering = offerings[0] if offerings else {}

    return {
        "sku": str(
            variant.get("id")
            or variant.get("offeringId")
            or ""
        ),
        "name": clean_text(
            variant.get("name")
            or product.get("name")
            or ""
        ),
        "sort_order": variant.get("sortOrder"),
        "attributes": variant_attributes,
        "prices": normalize_prices(variant),
        "cmr_points": variant.get("cmrPoints"),
        "images": extract_image_urls(product, variant),
        "specifications": normalize_specifications(
            variant_attributes.get("specifications")
        ),
        "availability": {
            "purchaseable": variant.get("isPurchaseable"),
            "online_sellable": variant.get("isOnlineSellable"),
            "home_delivery_available": variant.get("isHDAvailable"),
            "pickup_available": variant.get("isCCAvailable"),
            "max_on_cart_amount": variant.get("maxOnCartAmount"),
            "stock_units": variant.get("stockUnits"),
        },
        "shipping_labels": variant.get("meatStickers") or [],
        "badges": variant.get("badges") or [],
        "discount_badge": variant.get("discountBadge") or {},
        "seller_offering": {
            "seller_id": first_offering.get("sellerId"),
            "seller_name": first_offering.get("sellerName"),
            "seller_sku_id": first_offering.get("sellerSkuId"),
            "offering_id": first_offering.get("offeringId"),
        },
    }


def get_json_ld_product(soup: BeautifulSoup) -> dict[str, Any] | None:
    """Respaldo: busca schema.org Product si falla __NEXT_DATA__."""
    scripts = soup.find_all("script", attrs={"type": "application/ld+json"})

    for script in scripts:
        if not script.string:
            continue

        try:
            payload = json.loads(script.string)
        except json.JSONDecodeError:
            continue

        candidates = payload if isinstance(payload, list) else [payload]

        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "Product":
                return candidate

    return None


def fallback_from_json_ld(
    soup: BeautifulSoup,
    source_url: str,
) -> dict[str, Any]:
    """Respuesta básica cuando no se encuentra __NEXT_DATA__."""
    data = get_json_ld_product(soup)

    if not data:
        raise ValueError(
            "No se encontró __NEXT_DATA__ ni JSON-LD Product en la página."
        )

    offers = data.get("offers") or []
    offers = offers if isinstance(offers, list) else [offers]

    extracted_prices = []

    for offer in offers:
        if isinstance(offer, dict):
            extracted_prices.append({
                "type": "offer",
                "price": normalize_price(offer.get("price")),
                "currency": offer.get("priceCurrency") or "PEN",
                "crossed": False,
                "label": "",
                "validity": None,
            })

    images = data.get("image") or []
    images = images if isinstance(images, list) else [images]

    return {
        "source_url": source_url,
        "canonical_url": data.get("url") or source_url,
        "product_id": str(data.get("productID") or data.get("sku") or ""),
        "primary_variant_id": str(data.get("sku") or ""),
        "name": clean_text(data.get("name")),
        "brand": clean_text((data.get("brand") or {}).get("name")),
        "product_type": "UNKNOWN",
        "published": True,
        "seller": {},
        "category": {},
        "description_short": clean_text(data.get("description")),
        "description_html": data.get("description") or "",
        "description_text": clean_text(data.get("description")),
        "specifications": [],
        "top_specifications": [],
        "has_variants": False,
        "variant_count": 1,
        "prices": {
            "current": extracted_prices[0]["price"] if extracted_prices else None,
            "normal": None,
            "cmr": None,
            "currency": extracted_prices[0]["currency"] if extracted_prices else "PEN",
            "discount_percent": None,
            "validity": None,
            "all_prices": extracted_prices,
        },
        "images": [
            {
                "original": image,
                "thumbnail": build_thumbnail_url(image),
                "media_type": "image",
            }
            for image in images
            if isinstance(image, str)
        ],
        "variants": [],
        "return_policy": {},
        "international_shipping": {},
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "parser": "json_ld_fallback",
    }


def normalize_product(
    next_data: dict[str, Any],
    source_url: str,
) -> dict[str, Any]:
    """Transforma el JSON interno de Falabella en una respuesta utilizable."""
    page_props = next_data.get("props", {}).get("pageProps", {})
    product = page_props.get("productData") or {}

    if not product:
        raise ValueError("No se encontró productData dentro de __NEXT_DATA__.")

    variants_raw = product.get("variants") or []
    variants = [
        normalize_variant(product, variant)
        for variant in variants_raw
        if isinstance(variant, dict)
    ]

    url_info = parse_product_url(source_url)

    if not variants:
        variants = [{
            "sku": str(
                product.get("primaryVariantId")
                or url_info["variant_id"]
                or ""
            ),
            "name": clean_text(product.get("name") or ""),
            "sort_order": None,
            "attributes": {},
            "prices": {},
            "cmr_points": None,
            "images": [],
            "specifications": [],
            "availability": {},
            "shipping_labels": [],
            "badges": [],
            "discount_badge": {},
            "seller_offering": {},
        }]

    main_variant = next(
        (
            item for item in variants
            if item["sku"] == str(product.get("primaryVariantId"))
        ),
        variants[0],
    )

    seller = product.get("sellerInfo") or {}
    attributes = product.get("attributes") or {}
    breadcrumb = product.get("breadCrumb") or []
    open_graph = page_props.get("openGraphData") or {}

    all_variant_attributes = set()

    for variant in variants:
        for key, value in (variant.get("attributes") or {}).items():
            if key in {"specifications", "topSpecifications", "measurement"}:
                continue

            if value not in (None, "", [], {}):
                all_variant_attributes.add(key)

    return {
        "source_url": source_url,
        "canonical_url": (
            open_graph.get("canonicalUrl")
            or open_graph.get("url")
            or source_url
        ),
        "product_id": str(product.get("id") or url_info["product_id"]),
        "primary_variant_id": str(
            product.get("primaryVariantId")
            or main_variant.get("sku")
            or ""
        ),
        "name": clean_text(product.get("name") or ""),
        "brand": clean_text(product.get("brandName") or ""),
        "brand_id": product.get("brandId"),
        "slug": product.get("slug"),
        "product_type": product.get("productType"),
        "layout_type": product.get("layoutType"),
        "published": bool(product.get("isPublished")),
        "seller": {
            "id": seller.get("sellerId"),
            "name": seller.get("sellerName"),
            "business_name": seller.get("businessName"),
            "ruc": seller.get("regNumber"),
            "ruc_type": seller.get("regNumberType"),
            "rating": seller.get("rating") or {},
        },
        "category": {
            "id": product.get("defaultParentCategoryId"),
            "name": breadcrumb[-1].get("label") if breadcrumb else "",
            "breadcrumb": breadcrumb,
            "gsc_category_id": attributes.get("GSCCategoryId"),
        },
        "description_short": clean_text(product.get("description")),
        "description_html": product.get("longDescription") or "",
        "description_text": clean_text(product.get("longDescription")),
        "specifications": normalize_specifications(
            attributes.get("specifications")
        ),
        "top_specifications": normalize_specifications(
            attributes.get("topSpecifications")
        ),
        "has_variants": len(variants) > 1,
        "variant_count": len(variants),
        "variant_attributes": sorted(all_variant_attributes),
        "prices": main_variant.get("prices") or {},
        "images": main_variant.get("images") or [],
        "main_variant_availability": main_variant.get("availability") or {},
        "shipping_labels": main_variant.get("shipping_labels") or [],
        "return_policy": product.get("returnPolicy") or {},
        "international_shipping": product.get("internationalShipping") or {},
        "variants": variants,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "parser": "next_data",
    }


async def download_html(url: str) -> str:
    """Descarga HTML con reintentos simples."""
    timeout = httpx.Timeout(
        timeout=REQUEST_TIMEOUT_SECONDS,
        connect=12.0,
    )

    last_error = None

    async with httpx.AsyncClient(
        timeout=timeout,
        headers=REQUEST_HEADERS,
        follow_redirects=True,
    ) as client:
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await client.get(url)
                response.raise_for_status()

                if len(response.text) < 1000:
                    raise ValueError(
                        "La página descargada está incompleta o vacía."
                    )

                return response.text

            except Exception as error:
                last_error = error

                if attempt < MAX_RETRIES:
                    await asyncio.sleep(1.25 * (attempt + 1))

    raise last_error or RuntimeError("No se pudo descargar la página.")


def validate_falabella_url(url: str) -> None:
    """Evita solicitudes a dominios ajenos."""
    if len(url) > MAX_URL_LENGTH:
        raise HTTPException(
            status_code=400,
            detail="La URL es demasiado extensa.",
        )

    parsed = urlparse(url)

    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(
            status_code=400,
            detail="La URL debe iniciar con http:// o https://",
        )

    hostname = (parsed.hostname or "").lower()

    if hostname not in ALLOWED_HOSTS:
        raise HTTPException(
            status_code=400,
            detail=(
                "Solo se permiten enlaces de Falabella Perú "
                "(falabella.com.pe)."
            ),
        )

    if "/product/" not in parsed.path:
        raise HTTPException(
            status_code=400,
            detail="La URL no parece corresponder a un producto de Falabella.",
        )


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": APP_NAME,
    }


@app.post("/api/extract")
async def extract_product(payload: ExtractRequest) -> JSONResponse:
    source_url = str(payload.url)
    validate_falabella_url(source_url)

    try:
        raw_html = await download_html(source_url)
        soup = BeautifulSoup(raw_html, "lxml")

        next_script = soup.find("script", id="__NEXT_DATA__")

        if next_script and next_script.string:
            try:
                next_data = json.loads(next_script.string)
                result = normalize_product(next_data, source_url)
                return JSONResponse(result)
            except (json.JSONDecodeError, ValueError):
                pass

        result = fallback_from_json_ld(soup, source_url)
        return JSONResponse(result)

    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status_code=502,
            detail=(
                "Falabella respondió con un error "
                f"({error.response.status_code})."
            ),
        ) from error

    except httpx.RequestError as error:
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo conectar con Falabella: {error}",
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Error interno procesando el producto: {error}",
        ) from error


@app.exception_handler(HTTPException)
async def http_exception_handler(
    request: Request,
    exc: HTTPException,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "detail": exc.detail,
        },
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))

    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=port,
        reload=False,
    )