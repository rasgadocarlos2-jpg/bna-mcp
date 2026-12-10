#!/usr/bin/env python3
"""BNA MCP: dados oficiais do Banco Nacional de Angola.

Taxas de câmbio de referência e utilitários financeiros.

Servidor não-oficial, apenas de leitura, usa endpoints públicos do bna.ao.
Não constitui aconselhamento financeiro.
"""
from __future__ import annotations

import asyncio
import os
import random
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("bna")

BASE_URL = "https://www.bna.ao"
SOURCE = "bna.ao"
CACHE_TTL = max(0, int(os.getenv("BNA_CACHE_TTL", "900")))
TIMEOUT = max(1.0, float(os.getenv("BNA_TIMEOUT", "25")))
MAX_RETRIES = max(0, int(os.getenv("BNA_MAX_RETRIES", "3")))
BACKOFF_BASE = max(0.1, float(os.getenv("BNA_BACKOFF_BASE", "0.5")))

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


class BNAUnavailable(RuntimeError):
    """A API do BNA não respondeu ou devolveu um erro transitório."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await client.get(f"{BASE_URL}{path}", params=params)
            response.raise_for_status()
            try:
                payload = response.json()
            except ValueError as exc:
                raise RuntimeError("Resposta do BNA não é JSON válido.") from exc
            if not isinstance(payload, dict):
                raise RuntimeError("Formato inesperado na resposta do BNA.")
            return payload
        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
            last_exc = exc
        except httpx.HTTPStatusError as exc:
            if 500 <= exc.response.status_code < 600:
                last_exc = exc
            else:
                raise BNAUnavailable(
                    f"BNA respondeu {exc.response.status_code} ao pedido {path}."
                ) from exc
        if attempt < MAX_RETRIES:
            delay = BACKOFF_BASE * (2 ** attempt) + random.uniform(0, 0.1)
            await asyncio.sleep(delay)
    raise BNAUnavailable(
        f"BNA indisponível após {MAX_RETRIES + 1} tentativas: {last_exc}"
    ) from last_exc


def _unwrap(payload: dict) -> list[dict]:
    if payload.get("success") is not True:
        raise BNAUnavailable("BNA API indicou uma resposta sem sucesso.")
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


def _strict_positive_decimal(value: Any, field: str) -> Decimal:
    number = _positive_decimal(value, field)
    if number == 0:
        raise ValueError(f"{field} deve ser estritamente positivo.")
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


def _meta(as_of: str | None = None) -> dict:
    meta = {"source": SOURCE, "fetched_at": _now_iso()}
    if as_of:
        meta["as_of"] = as_of
    return meta


# ---------------------------------------------------------------- Currencies

@mcp.tool()
async def bna_list_currencies() -> dict:
    """Lista todas as moedas suportadas pelo BNA para taxas de câmbio.

    Devolve código ISO, designação em português e id interno. Útil antes de
    chamar bna_exchange_rate para ver que códigos aceita.
    """
    cached = _cached("currencies")
    if cached is None:
        payload = await _get_json("/service/rest/taxas/get/lista/moedas")
        cached = _remember("currencies", _unwrap(payload))
    return {"moedas": cached, "total": len(cached), "_meta": _meta()}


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
    data_ref: str | None = None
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
                raise BNAUnavailable(f"Sem dados para {moeda_norm} ({nome}).")
            item = itens[0]
            cached = {
                "taxa": str(_decimal_rate(item.get("taxa"))),
                "data": item.get("data"),
                "designacao": item.get("designacaoMoeda"),
            }
            _remember(cache_key, cached)
        resultado[nome] = float(_decimal_rate(cached["taxa"]))
        data_ref = cached.get("data")
        resultado["designacao"] = cached.get("designacao")
    resultado["data"] = data_ref
    resultado["_meta"] = _meta(as_of=data_ref)
    return resultado


@mcp.tool()
async def bna_exchange_rates_main() -> dict:
    """Taxas de câmbio do dia para as principais moedas: USD, EUR, ZAR.

    Atalho que devolve as três taxas num só pedido.
    """
    moedas = ["USD", "EUR", "ZAR"]
    results = await asyncio.gather(*(bna_exchange_rate(m, "venda") for m in moedas))
    data_ref = results[0].get("data")
    return {
        "data": data_ref,
        "taxas": {r["moeda"]: r["venda"] for r in results},
        "_meta": _meta(as_of=data_ref),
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

    base = {
        "valor_original": float(amount),
        "de": de,
        "para": para,
    }

    if de == para:
        return {
            **base,
            "resultado": float(amount),
            "metodo": "identidade",
            "_meta": _meta(),
        }

    if para == "AOA":
        rate_data = await bna_exchange_rate(de, "venda")
        taxa = _decimal_rate(rate_data["venda"])
        return {
            **base,
            "taxa": float(taxa),
            "resultado": _rounded(amount * taxa),
            "metodo": "directo",
            "taxas_usadas": {de: float(taxa)},
            "_meta": _meta(as_of=rate_data.get("data")),
        }
    if de == "AOA":
        rate_data = await bna_exchange_rate(para, "venda")
        taxa = _decimal_rate(rate_data["venda"])
        return {
            **base,
            "taxa_inversa": float(taxa),
            "resultado": _rounded(amount / taxa, "0.0001"),
            "metodo": "inverso",
            "taxas_usadas": {para: float(taxa)},
            "_meta": _meta(as_of=rate_data.get("data")),
        }

    # Cross rate: converte via AOA
    rate_de, rate_para = await asyncio.gather(
        bna_exchange_rate(de, "venda"),
        bna_exchange_rate(para, "venda"),
    )
    taxa_de = _decimal_rate(rate_de["venda"])
    taxa_para = _decimal_rate(rate_para["venda"])
    aoa = amount * taxa_de
    return {
        **base,
        "via": "AOA",
        "taxa_de": float(taxa_de),
        "taxa_para": float(taxa_para),
        "resultado": _rounded(aoa / taxa_para, "0.0001"),
        "metodo": "cross_rate_via_AOA",
        "taxas_usadas": {de: float(taxa_de), para: float(taxa_para)},
        "_meta": _meta(as_of=rate_de.get("data")),
    }


# ---------------------------------------------------------------- Comparison

@mcp.tool()
async def bna_compare_to_main(moeda: str) -> dict:
    """Compara uma moeda contra USD, EUR e ZAR.

    Args:
        moeda: Código ISO da moeda a comparar (ex.: "GBP", "CHF", "JPY").

    Devolve a taxa da moeda vs AOA e o rácio relativo às três principais.
    Um rácio > 1 significa que a moeda vale mais que a de referência.
    """
    if not isinstance(moeda, str) or not moeda.strip():
        raise ValueError("moeda deve ser um código ISO não vazio.")
    base = moeda.strip().upper()
    referencias = ["USD", "EUR", "ZAR"]

    tasks = [bna_exchange_rate(m, "venda") for m in [base] + referencias]
    rates = await asyncio.gather(*tasks)
    base_rate = _decimal_rate(rates[0]["venda"])
    ratios: dict[str, dict] = {}
    for nome, rate_data in zip(referencias, rates[1:]):
        ref_rate = _decimal_rate(rate_data["venda"])
        ratio = base_rate / ref_rate
        ratios[nome] = {
            "taxa_vs_aoa": float(ref_rate),
            "ratio": _rounded(ratio, "0.0001"),
            "interpretacao": (
                f"1 {base} vale {_rounded(ratio, '0.0001')} {nome}"
            ),
        }
    return {
        "moeda": base,
        "taxa_vs_aoa": float(base_rate),
        "comparacoes": ratios,
        "data": rates[0].get("data"),
        "_meta": _meta(as_of=rates[0].get("data")),
    }


# ---------------------------------------------------------------- Spread calc

@mcp.tool()
def bna_calculate_spread(buy: float, sell: float) -> dict:
    """Calcula spread cambial entre taxa de compra e venda.

    Função pura (sem rede). Usa Decimal com ROUND_HALF_UP para precisão.

    Args:
        buy: Taxa de compra (banco compra divisa). Positiva.
        sell: Taxa de venda (banco vende divisa). Positiva, >= buy.

    Devolve spread absoluto, percentual e ponto médio.
    """
    buy_dec = _strict_positive_decimal(buy, "buy")
    sell_dec = _strict_positive_decimal(sell, "sell")
    if sell_dec < buy_dec:
        raise ValueError("sell não pode ser inferior a buy.")

    spread_abs = sell_dec - buy_dec
    mid = (buy_dec + sell_dec) / 2
    spread_pct = (spread_abs / mid) * 100 if mid > 0 else Decimal(0)

    return {
        "buy": float(buy_dec),
        "sell": float(sell_dec),
        "spread_absoluto": _rounded(spread_abs, "0.0001"),
        "spread_percentual": _rounded(spread_pct, "0.0001"),
        "ponto_medio": _rounded(mid, "0.0001"),
        "_meta": _meta(),
    }


# ---------------------------------------------------------------- Health check

@mcp.tool()
async def bna_health() -> dict:
    """Verifica se o endpoint do BNA está acessível e devolve a última taxa USD."""
    try:
        usd = await bna_exchange_rate("USD", "venda")
        return {"status": "ok", "fonte": BASE_URL, "exemplo_usd": usd, "_meta": _meta()}
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return {
            "status": "erro",
            "fonte": BASE_URL,
            "detalhe": str(exc),
            "_meta": _meta(),
        }


if __name__ == "__main__":
    mcp.run()
