# BNA MCP

[![tests](https://github.com/rasgadocarlos2-jpg/bna-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/rasgadocarlos2-jpg/bna-mcp/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![glama.ai/mcp](https://img.shields.io/badge/glama.ai-MCP-purple.svg)](https://glama.ai/mcp/servers)

Servidor **MCP (Model Context Protocol)** não-oficial para o [Banco Nacional de Angola](https://www.bna.ao). Permite que assistentes como Claude e ChatGPT consultem dados oficiais do BNA em linguagem natural.

**Apenas de leitura.** Usa endpoints públicos de `bna.ao` que já alimentam o site oficial. Precisão financeira com `Decimal` e `ROUND_HALF_UP`.

---

## O que faz

- **Taxas de câmbio oficiais** — 73 moedas vs Kwanza (AOA), taxa de venda e compra.
- **Atalho para moedas principais** — USD, EUR, ZAR num só pedido.
- **Conversor com cross rates** — qualquer par via AOA, método explícito na resposta.
- **Comparação de moedas** — qualquer moeda vs USD/EUR/ZAR em paralelo.
- **Calculadora de spread** — função pura, sem rede.
- **Health check** — diagnóstico da API.

## Ferramentas MCP

| Ferramenta | O que faz |
|---|---|
| `bna_list_currencies` | Lista as 73 moedas suportadas (código ISO + designação). |
| `bna_exchange_rate(moeda, tipo)` | Taxa oficial da moeda vs AOA. `tipo`: `"venda"`, `"compra"` ou `"ambos"`. |
| `bna_exchange_rates_main` | Atalho: USD, EUR, ZAR num só pedido. |
| `bna_convert(valor, de_moeda, para_moeda)` | Converte entre moedas usando taxa oficial. Devolve método e taxas usadas. |
| `bna_compare_to_main(moeda)` | Compara uma moeda contra USD, EUR, ZAR (rácios). |
| `bna_calculate_spread(buy, sell)` | Spread absoluto, percentual e ponto médio. Função pura. |
| `bna_health` | Diagnóstico — confirma que a API do BNA responde. |

Todas as respostas incluem um bloco `_meta` com `source`, `fetched_at` (ISO 8601) e `as_of` (data da taxa), para que o assistente saiba quando os dados foram emitidos.

## Exemplos de uso

```
> Quanto vale 500 USD em kwanzas hoje?
> Qual a taxa EUR/AOA de referência?
> Converte 1000 EUR para ZAR
> Lista todas as moedas que o BNA cota
> Compara a libra com USD, EUR e ZAR
> Qual é o spread se compra for 910 e venda for 920?
```

## Instalação

```bash
git clone https://github.com/rasgadocarlos2-jpg/bna-mcp
cd bna-mcp
pip install -e .
```

Requer Python 3.11+.

## Configuração no Claude Desktop

`~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) ou `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "bna": {
      "command": "python",
      "args": ["-m", "server"],
      "cwd": "/caminho/para/bna-mcp"
    }
  }
}
```

## Docker

```bash
docker build -t bna-mcp .
docker run --rm -i bna-mcp
```

Executa como utilizador não-root. Configurável via variáveis de ambiente (ver abaixo).

## Variáveis de ambiente

| Variável | Default | Descrição |
|---|---|---|
| `BNA_CACHE_TTL` | `900` | Segundos a cachear respostas. `0` desactiva. |
| `BNA_TIMEOUT` | `25` | Timeout HTTP em segundos. |
| `BNA_MAX_RETRIES` | `3` | Tentativas adicionais em falhas transitórias (5xx, timeouts). |
| `BNA_BACKOFF_BASE` | `0.5` | Base do backoff exponencial em segundos. |

## Fontes de dados

Todas as consultas vão aos endpoints `/service/rest/taxas/*` de `bna.ao`, os mesmos que o próprio site do BNA usa para alimentar a homepage:

- `GET /service/rest/taxas/get/lista/moedas` — lista de moedas suportadas.
- `GET /service/rest/taxas/get/taxa/referencia?moeda={iso}&tipocambio={B|G}` — taxa de referência (B = venda, G = compra).

Os endpoints são públicos e não requerem autenticação, mas não têm documentação oficial. Resposta no formato `{success: bool, genericResponse: [...] | {...}}`.

## Limitações conhecidas

- **Sem histórico.** A API do BNA só expõe a taxa de referência do dia. Para análises longitudinais é preciso fazer colecção própria.
- **Sem intra-dia.** A taxa é fixada uma vez por dia útil pelo BNA.
- **Dependente do uptime do bna.ao.** O servidor faz retries automáticos com backoff, mas não tem fallback.
- **Taxa única de referência.** Os campos `venda` e `compra` devolvem o mesmo valor; a distinção existe nominalmente no endpoint oficial. Bancos comerciais aplicam o seu spread sobre esta referência.
- **LUIBOR, inflação, reservas** estão no roadmap mas requerem fontes adicionais (PDFs do BNA), ainda não implementadas.

## Testes

```bash
pip install pytest
pytest tests/ -v
```

CI corre em cada push via GitHub Actions (Python 3.11 e 3.12).

## Roadmap

- [ ] Taxa BNA, LUIBOR e Facilidades de Liquidez
- [ ] Taxa de inflação (série mensal)
- [ ] Reservas internacionais
- [ ] Taxas de câmbio históricas (colecção própria)
- [ ] Dados de CPM (Comité de Política Monetária)

## Licença

MIT — vê [LICENSE](LICENSE).

## Disclaimer

Projecto independente, sem qualquer afiliação com o Banco Nacional de Angola. Os dados vêm de endpoints públicos do site oficial; para decisões financeiras, consulta sempre a fonte directamente. Não constitui aconselhamento financeiro.
