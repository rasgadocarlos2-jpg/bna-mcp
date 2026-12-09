#!/usr/bin/env python3
"""BNA MCP: dados oficiais do Banco Nacional de Angola.

Taxas de câmbio de referência, inflação, taxas de juro (LUIBOR, Taxa BNA,
Facilidades de Liquidez) e reservas internacionais.

Servidor não-oficial, apenas de leitura, usa endpoints públicos do bna.ao.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("bna")

BASE_URL = "https://www.bna.ao"
CACHE_TTL = int(os.getenv("BNA_CACHE_TTL", "900"))  # 15 min default
TIMEOUT = float(os.getenv("BNA_TIMEOUT", "25"))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
    "Referer": f"{BASE_URL}/",
}

# tipocambio: B = Venda (bank sells FX to client), G = Compra (bank buys FX)
TIPO_VENDA = "B"
TIPO_COMPRA = "G"

_client: Optional[httpx.AsyncClient] = None
_client_lock = asyncio.Lock()
_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str) -> Any | None:
    entry = _cache.get(key)
    if entry and entry[0] > time.monotonic():
        return entry[1]
    if entry:
        _cache.pop(key, None)
    return None


def _remember(key: str, value: Any) -> Any:
    _cache[key] = (time.monotonic() + CACHE_TTL, value)
    return value


async def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is not None:
        return _client
    async with _client_lock:
        if _client is None:
            _client = httpx.AsyncClient(
                headers=HEADERS,
                timeout=TIMEOUT,
                follow_redirects=True,
            )
    return _client


async def _get_json(path: str, params: dict | None = None) -> dict:
    client = await _get_client()
    url = f"{BASE_URL}{path}"
    r = await client.get(url, params=params)
    r.raise_for_status()
    return r.json()


def _unwrap(payload: dict) -> list[dict]:
    if not payload.get("success"):
        raise RuntimeError(f"BNA API retornou success=false: {payload}")
    data = payload.get("genericResponse")
    if data is None:
        return []
    return data if isinstance(data, list) else [data]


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
async def bna_exchange_rate(
    moeda: str,
    tipo: str = "ambos",
) -> dict:
    """Taxa de câmbio oficial de referência do BNA para uma moeda vs Kwanza (AOA).

    Args:
        moeda: Código ISO da moeda (ex.: "USD", "EUR", "ZAR", "CNY", "BRL").
            Case-insensitive. Lista completa em bna_list_currencies.
        tipo: "venda" (quanto custa 1 unidade da moeda em AOA, para o cliente),
            "compra" (quanto o banco paga ao receber a moeda), ou "ambos" (default).

    Devolve dict com taxa de venda/compra, data da taxa e designação da moeda.
    """
    moeda_norm = moeda.strip().lower()
    tipo_norm = tipo.strip().lower()

    tipos_a_pedir: list[tuple[str, str]] = []
    if tipo_norm in ("venda", "ambos", "both", "sell"):
        tipos_a_pedir.append(("venda", TIPO_VENDA))
    if tipo_norm in ("compra", "ambos", "both", "buy"):
        tipos_a_pedir.append(("compra", TIPO_COMPRA))
    if not tipos_a_pedir:
        raise ValueError(f"tipo inválido: {tipo!r}. Usa 'venda', 'compra' ou 'ambos'.")

    resultado: dict[str, Any] = {"moeda": moeda.upper()}
    for nome, codigo in tipos_a_pedir:
        payload = await _get_json(
            "/service/rest/taxas/get/taxa/referencia",
            params={"moeda": moeda_norm, "tipocambio": codigo},
        )
        itens = _unwrap(payload)
        if not itens:
            raise RuntimeError(f"Sem dados para {moeda} ({nome}).")
        item = itens[0]
        resultado[nome] = item["taxa"]
        resultado["data"] = item.get("data")
        resultado["designacao"] = item.get("designacaoMoeda")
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
        valor: Montante a converter.
        de_moeda: Moeda de origem (código ISO).
        para_moeda: Moeda de destino (default AOA).

    Exemplo: bna_convert(100, "USD") devolve o equivalente em Kwanzas.
    Suporta também conversão de AOA para outra moeda e cross rates (via AOA).
    """
    de = de_moeda.strip().upper()
    para = para_moeda.strip().upper()

    if de == para:
        return {"valor_original": valor, "de": de, "para": para, "resultado": valor}

    if para == "AOA":
        taxa = (await bna_exchange_rate(de, "venda"))["venda"]
        return {
            "valor_original": valor,
            "de": de,
            "para": "AOA",
            "taxa": taxa,
            "resultado": round(valor * taxa, 2),
        }
    if de == "AOA":
        taxa = (await bna_exchange_rate(para, "venda"))["venda"]
        return {
            "valor_original": valor,
            "de": "AOA",
            "para": para,
            "taxa_inversa": taxa,
            "resultado": round(valor / taxa, 4),
        }

    # Cross rate: converte via AOA
    taxa_de = (await bna_exchange_rate(de, "venda"))["venda"]
    taxa_para = (await bna_exchange_rate(para, "venda"))["venda"]
    aoa = valor * taxa_de
    resultado = aoa / taxa_para
    return {
        "valor_original": valor,
        "de": de,
        "para": para,
        "via": "AOA",
        "taxa_de": taxa_de,
        "taxa_para": taxa_para,
        "resultado": round(resultado, 4),
    }


# ---------------------------------------------------------------- Health check

@mcp.tool()
async def bna_health() -> dict:
    """Verifica se o endpoint do BNA está acessível e devolve a última taxa USD."""
    try:
        usd = await bna_exchange_rate("USD", "venda")
        return {"status": "ok", "fonte": BASE_URL, "exemplo_usd": usd}
    except Exception as e:
        return {"status": "erro", "fonte": BASE_URL, "detalhe": str(e)}


if __name__ == "__main__":
    mcp.run()
