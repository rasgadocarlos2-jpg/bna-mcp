#!/usr/bin/env python3
"""BNA MCP: taxas de câmbio públicas do Banco Nacional de Angola.

Servidor não-oficial, read-only. Não constitui aconselhamento financeiro.
"""
from __future__ import annotations

import asyncio
import math
import os
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("bna")

BASE_URL = "https://www.bna.ao"
CACHE_TTL = max(0, int(os.getenv("BNA_CACHE_TTL", "900")))
TIMEOUT = max(1.0, float(os.getenv("BNA_TIMEOUT", "25")))
HEADERS = {
    "User-Agent": "bna-mcp/0.1.0 (unofficial read-only client)",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
    "Referer": f"{BASE_URL}/",
}

# API do BNA: B = venda do banco; G = compra pelo banco.
TIPO_VENDA = "B"
TIPO_COMPRA = "G"

_client: httpx.AsyncClient | None = None
_client_lock = asyncio.Lock()
_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str) -> Any | None:
    entry = _cache.get(key)
    if entry and entry[0] > time.monotonic():
        return entry[1]
    _cache.pop(key, None)
    return None


def _remember(key: str, value: Any) -> Any:
    if CACHE_TTL:
        _cache[key] = (time.monotonic() + CACHE_TTL, value)
    return value


async def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        async with _client_lock:
            if _client is None or _client.is_closed:
                _client = httpx.AsyncClient(
                    headers=HEADERS,
                    timeout=httpx.Timeout(TIMEOUT),
                    follow_redirects=True,
                )
    return _client


async def _get_json(path: str, params: dict[str, str] | None = None) -> dict:
    client = await _get_client()
    response = await client.get(f"{BASE_URL}{path}", params=params)
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("Resposta do BNA não é JSON válido.") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Formato inesperado na resposta do BNA.")
    return payload


def _unwrap(payload: dict) -> list[dict]:
    if payload.get("success") is not True:
        raise RuntimeError("BNA API indicou uma resposta sem sucesso.")
    data = payload.get("genericResponse")
    if data is None:
        return []
    items = data if isinstance(data, list) else [data]
    if not all(isinstance(item, dict) for item in items):
        raise RuntimeError("Formato inesperado dos dados do BNA.")
    return items


def _positive_decimal(value: float, field: str = "valor") -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} deve ser um número válido.") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"{field} deve ser finito e não negativo.")
    return number


def _decimal_rate(value: Any) -> Decimal:
    try:
        rate = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise RuntimeError("Taxa de câmbio inválida recebida do BNA.") from exc
    if not rate.is_finite() or rate <= 0:
        raise RuntimeError("Taxa de câmbio do BNA deve ser positiva e finita.")
    return rate


def _rounded(value: Decimal, places: str = "0.01") -> float:
    return float(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


@mcp.tool()
async def bna_list_currencies() -> list[dict]:
    """Lista as moedas disponíveis no BNA (código, designação e identificador)."""
    cached = _cached("currencies")
    if cached is not None:
        return cached
    payload = await _get_json("/service/rest/taxas/get/lista/moedas")
    return _remember("currencies", _unwrap(payload))


@mcp.tool()
async def bna_exchange_rate(moeda: str, tipo: str = "ambos") -> dict:
    """Taxas de referência BNA para moeda/AOA: venda, compra ou ambas.

    venda: preço a que o banco vende divisas ao cliente.
    compra: preço a que o banco compra divisas ao cliente.
    """
    if not isinstance(moeda, str) or not moeda.strip():
        raise ValueError("moeda deve ser um código ISO não vazio.")
    moeda_norm = moeda.strip().upper()
    tipo_norm = tipo.strip().lower() if isinstance(tipo, str) else ""
    choices = {
        "venda": [("venda", TIPO_VENDA)],
        "sell": [("venda", TIPO_VENDA)],
        "compra": [("compra", TIPO_COMPRA)],
        "buy": [("compra", TIPO_COMPRA)],
        "ambos": [("venda", TIPO_VENDA), ("compra", TIPO_COMPRA)],
        "both": [("venda", TIPO_VENDA), ("compra", TIPO_COMPRA)],
    }
    if tipo_norm not in choices:
        raise ValueError("tipo inválido: usa 'venda', 'compra' ou 'ambos'.")

    result: dict[str, Any] = {"moeda": moeda_norm}
    for label, api_type in choices[tipo_norm]:
        cache_key = f"rate:{moeda_norm}:{api_type}"
        cached = _cached(cache_key)
        if cached is None:
            payload = await _get_json(
                "/service/rest/taxas/get/taxa/referencia",
                params={"moeda": moeda_norm.lower(), "tipocambio": api_type},
            )
            items = _unwrap(payload)
            if not items:
                raise RuntimeError(f"Sem dados de taxa para {moeda_norm} ({label}).")
            item = items[0]
            cached = {
                "taxa": str(_decimal_rate(item.get("taxa"))),
                "data": item.get("data"),
                "designacao": item.get("designacaoMoeda"),
            }
            _remember(cache_key, cached)
        result[label] = float(_decimal_rate(cached["taxa"]))
        result["data"] = cached.get("data")
        result["designacao"] = cached.get("designacao")
    return result


@mcp.tool()
async def bna_exchange_rates_main() -> dict:
    """Taxas de venda de referência para USD, EUR e ZAR."""
    results = await asyncio.gather(*(bna_exchange_rate(currency, "venda") for currency in ("USD", "EUR", "ZAR")))
    return {"data": results[0].get("data"), "taxas": {item["moeda"]: item["venda"] for item in results}}


@mcp.tool()
async def bna_convert(valor: float, de_moeda: str, para_moeda: str = "AOA") -> dict:
    """Converte usando taxas BNA e a perspectiva correta compra/venda.

    Divisas→AOA aplica compra (BNA compra a moeda do cliente).
    AOA→divisas aplica venda (BNA vende a moeda ao cliente).
    Cross-rate: origem compra e destino venda, via AOA.
    """
    amount = _positive_decimal(valor)
    if not isinstance(de_moeda, str) or not de_moeda.strip():
        raise ValueError("de_moeda deve ser um código ISO não vazio.")
    if not isinstance(para_moeda, str) or not para_moeda.strip():
        raise ValueError("para_moeda deve ser um código ISO não vazio.")
    source, target = de_moeda.strip().upper(), para_moeda.strip().upper()

    if source == target:
        return {"valor_original": float(amount), "de": source, "para": target, "resultado": float(amount)}

    if target == "AOA":
        rate = _decimal_rate((await bna_exchange_rate(source, "compra"))["compra"])
        result = amount * rate
        return {"valor_original": float(amount), "de": source, "para": target, "taxa": float(rate), "tipo_taxa": "compra", "resultado": _rounded(result)}

    if source == "AOA":
        rate = _decimal_rate((await bna_exchange_rate(target, "venda"))["venda"])
        result = amount / rate
        return {"valor_original": float(amount), "de": source, "para": target, "taxa": float(rate), "tipo_taxa": "venda", "resultado": _rounded(result, "0.0001")}

    source_rate = _decimal_rate((await bna_exchange_rate(source, "compra"))["compra"])
    target_rate = _decimal_rate((await bna_exchange_rate(target, "venda"))["venda"])
    result = (amount * source_rate) / target_rate
    return {
        "valor_original": float(amount), "de": source, "para": target, "via": "AOA",
        "taxa_de_compra": float(source_rate), "taxa_para_venda": float(target_rate),
        "resultado": _rounded(result, "0.0001"),
    }


@mcp.tool()
async def bna_health() -> dict:
    """Verifica acesso ao endpoint de taxas BNA; não expõe detalhes internos."""
    try:
        usd = await bna_exchange_rate("USD", "venda")
        return {"status": "ok", "fonte": BASE_URL, "exemplo_usd": usd}
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return {"status": "erro", "fonte": BASE_URL, "detalhe": type(exc).__name__}


if __name__ == "__main__":
    mcp.run()
