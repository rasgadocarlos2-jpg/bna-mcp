#!/usr/bin/env python3
"""BNA MCP: dados oficiais do Banco Nacional de Angola.

Taxas de câmbio de referência, inflação, taxas de juro (LUIBOR, Taxa BNA,
Facilidades de Liquidez) e reservas internacionais.

Servidor não-oficial, apenas de leitura, usa endpoints públicos do bna.ao.
Não constitui aconselhamento financeiro.
"""
from __future__ import annotations

import asyncio
import os
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("bna")

BASE_URL = "https://www.bna.ao"
CACHE_TTL = max(0, int(os.getenv("BNA_CACHE_TTL", "900")))
TIMEOUT = max(1.0, float(os.getenv("BNA_TIMEOUT", "25")))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
    "Referer": f"{BASE_URL}/",
}

# API do BNA: B = venda (banco vende divisas); G = compra (banco compra divisas).
# Na prática ambos devolvem a taxa de referência única do BNA.
TIPO_VENDA = "B"
TIPO_COMPRA = "G"

_client: Optional[httpx.AsyncClient] = None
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
    if _client is not None and not _client.is_closed:
        return _client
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


def _positive_decimal(value: Any, field: str = "valor") -> Decimal:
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


# ---------------------------------------------------------------- Currencies

@mcp.tool()
async def bna_list_currencies() -> list[dict]:
    """Lista todas as moedas suportadas pelo BNA para taxas de câmbio.

    Devolve código ISO, designação em português e id interno. Útil antes de
    chamar bna_exchange_rate para ver que códigos aceita.
    """
    cached = _cached("currencies")
    if cached is not None:
        return cached
    payload = await _get_json("/service/rest/taxas/get/lista/moedas")
    return _remember("currencies", _unwrap(payload))


# ---------------------------------------------------------------- Exchange rates

@mcp.tool()
async def bna_exchange_rate(moeda: str, tipo: str = "ambos") -> dict:
    """Taxa de câmbio oficial de referência do BNA para uma moeda vs Kwanza (AOA).

    Args:
        moeda: Código ISO da moeda (ex.: "USD", "EUR", "ZAR", "CNY", "BRL").
            Case-insensitive. Lista completa em bna_list_currencies.
        tipo: "venda", "compra" ou "ambos" (default). Na taxa de referência
            do BNA ambos retornam o mesmo valor; a distinção existe
            nominalmente para espelhar o endpoint oficial.

    Devolve dict com taxa de venda/compra, data da referência e designação.
    """
    if not isinstance(moeda, str) or not moeda.strip():
        raise ValueError("moeda deve ser um código ISO não vazio.")
    moeda_norm = moeda.strip().upper()
    tipo_norm = tipo.strip().lower() if isinstance(tipo, str) else ""

    choices: dict[str, list[tuple[str, str]]] = {
        "venda": [("venda", TIPO_VENDA)],
        "sell": [("venda", TIPO_VENDA)],
        "compra": [("compra", TIPO_COMPRA)],
        "buy": [("compra", TIPO_COMPRA)],
        "ambos": [("venda", TIPO_VENDA), ("compra", TIPO_COMPRA)],
        "both": [("venda", TIPO_VENDA), ("compra", TIPO_COMPRA)],
    }
    if tipo_norm not in choices:
        raise ValueError("tipo inválido: usa 'venda', 'compra' ou 'ambos'.")

    resultado: dict[str, Any] = {"moeda": moeda_norm}
    for nome, codigo in choices[tipo_norm]:
        cache_key = f"rate:{moeda_norm}:{codigo}"
        cached = _cached(cache_key)
        if cached is None:
            payload = await _get_json(
                "/service/rest/taxas/get/taxa/referencia",
                params={"moeda": moeda_norm.lower(), "tipocambio": codigo},
            )
            itens = _unwrap(payload)
            if not itens:
                raise RuntimeError(f"Sem dados para {moeda_norm} ({nome}).")
            item = itens[0]
            cached = {
                "taxa": str(_decimal_rate(item.get("taxa"))),
                "data": item.get("data"),
                "designacao": item.get("designacaoMoeda"),
            }
            _remember(cache_key, cached)
        resultado[nome] = float(_decimal_rate(cached["taxa"]))
        resultado["data"] = cached.get("data")
        resultado["designacao"] = cached.get("designacao")
    return resultado


@mcp.tool()
async def bna_exchange_rates_main() -> dict:
    """Taxas de câmbio do dia para as principais moedas: USD, EUR, ZAR.

    Atalho que devolve as três taxas num só pedido.
    """
    moedas = ["USD", "EUR", "ZAR"]
    results = await asyncio.gather(*(bna_exchange_rate(m, "venda") for m in moedas))
    return {
        "data": results[0].get("data"),
        "taxas": {r["moeda"]: r["venda"] for r in results},
    }


@mcp.tool()
async def bna_convert(
    valor: float,
    de_moeda: str,
    para_moeda: str = "AOA",
) -> dict:
    """Converte um valor entre duas moedas usando a taxa oficial BNA.

    Args:
        valor: Montante a converter. Deve ser não-negativo e finito.
        de_moeda: Moeda de origem (código ISO).
        para_moeda: Moeda de destino (default AOA).

    Usa a taxa de referência única do BNA. Para operações reais, bancos
    comerciais aplicam o seu próprio spread sobre esta referência.
    Exemplo: bna_convert(100, "USD") devolve o equivalente em Kwanzas.
    Suporta AOA→divisas e cross rates via AOA.
    """
    amount = _positive_decimal(valor)
    if not isinstance(de_moeda, str) or not de_moeda.strip():
        raise ValueError("de_moeda deve ser um código ISO não vazio.")
    if not isinstance(para_moeda, str) or not para_moeda.strip():
        raise ValueError("para_moeda deve ser um código ISO não vazio.")
    de = de_moeda.strip().upper()
    para = para_moeda.strip().upper()

    if de == para:
        return {
            "valor_original": float(amount),
            "de": de,
            "para": para,
            "resultado": float(amount),
        }

    if para == "AOA":
        taxa = _decimal_rate((await bna_exchange_rate(de, "venda"))["venda"])
        return {
            "valor_original": float(amount),
            "de": de,
            "para": "AOA",
            "taxa": float(taxa),
            "resultado": _rounded(amount * taxa),
        }
    if de == "AOA":
        taxa = _decimal_rate((await bna_exchange_rate(para, "venda"))["venda"])
        return {
            "valor_original": float(amount),
            "de": "AOA",
            "para": para,
            "taxa_inversa": float(taxa),
            "resultado": _rounded(amount / taxa, "0.0001"),
        }

    # Cross rate: converte via AOA
    taxa_de = _decimal_rate((await bna_exchange_rate(de, "venda"))["venda"])
    taxa_para = _decimal_rate((await bna_exchange_rate(para, "venda"))["venda"])
    aoa = amount * taxa_de
    return {
        "valor_original": float(amount),
        "de": de,
        "para": para,
        "via": "AOA",
        "taxa_de": float(taxa_de),
        "taxa_para": float(taxa_para),
        "resultado": _rounded(aoa / taxa_para, "0.0001"),
    }


# ---------------------------------------------------------------- Health check

@mcp.tool()
async def bna_health() -> dict:
    """Verifica se o endpoint do BNA está acessível e devolve a última taxa USD."""
    try:
        usd = await bna_exchange_rate("USD", "venda")
        return {"status": "ok", "fonte": BASE_URL, "exemplo_usd": usd}
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return {"status": "erro", "fonte": BASE_URL, "detalhe": str(exc)}


if __name__ == "__main__":
    mcp.run()
