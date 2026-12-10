# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-10

### Added
- `bna_calculate_spread(buy, sell)` — pure function to calculate currency spread (absolute, percentage, midpoint).
- `bna_compare_to_main(moeda)` — compares a currency against USD, EUR, ZAR with ratios.
- Response metadata on every tool: `_meta.source`, `_meta.fetched_at`, `_meta.as_of` (ISO 8601).
- `metodo` and `taxas_usadas` fields on `bna_convert` for explainability.
- Automatic retries with exponential backoff on 5xx and network errors (`BNA_MAX_RETRIES`, `BNA_BACKOFF_BASE`).
- Dedicated `BNAUnavailable` exception for transient upstream failures.
- Dockerfile with non-root user and `.dockerignore`.
- GitHub Actions CI running pytest on Python 3.11 and 3.12.

### Changed
- `bna_list_currencies` now returns `{moedas, total, _meta}` instead of a bare list.
- HTTP client raises `BNAUnavailable` (not generic `RuntimeError`) on transient failures.

## [0.1.0] - 2026-12-09

### Added
- Initial 5 tools: `bna_list_currencies`, `bna_exchange_rate`, `bna_exchange_rates_main`, `bna_convert`, `bna_health`.
- Decimal precision with `ROUND_HALF_UP` for financial calculations.
- Input validation (positive/finite values, valid currency codes).
- Per-key cache with configurable TTL (`BNA_CACHE_TTL`).
- Response validation (shape of BNA API payloads).
- 9 unit tests.
- Claude Desktop config example, MIT license.
