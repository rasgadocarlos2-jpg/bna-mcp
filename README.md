# BNA MCP

Servidor **MCP (Model Context Protocol)** não-oficial para o [Banco Nacional de Angola](https://www.bna.ao). Permite que assistentes como Claude e ChatGPT consultem dados oficiais do BNA em linguagem natural.

**Apenas de leitura.** Usa endpoints públicos de `bna.ao` que já alimentam o site oficial.

## O que faz

- **Taxas de câmbio oficiais** — 73 moedas vs Kwanza (AOA), taxa de venda e compra.
- **Atalho para moedas principais** — USD, EUR, ZAR num só pedido.
- **Conversor de moedas** — qualquer par, com cross rates via AOA.
- **Health check** — verifica se o BNA está acessível.

## Ferramentas MCP

| Ferramenta | O que faz |
|---|---|
| `bna_list_currencies` | Lista as 73 moedas suportadas (código ISO + designação). |
| `bna_exchange_rate(moeda, tipo)` | Taxa oficial da moeda vs AOA. `tipo`: "venda", "compra" ou "ambos". |
| `bna_exchange_rates_main` | Atalho: USD, EUR, ZAR num só pedido. |
| `bna_convert(valor, de_moeda, para_moeda)` | Converte entre moedas usando taxa oficial. |
| `bna_health` | Diagnóstico — confirma que a API do BNA responde. |

## Exemplos de uso

```
> Quanto vale 500 USD em kwanzas hoje?
> Qual a taxa EUR/AOA de referência?
> Converte 1000 EUR para ZAR
> Lista todas as moedas que o BNA cota
```

## Instalação

```bash
git clone https://github.com/Rasgado-Labs/bna-mcp
cd bna-mcp
pip install -e .
```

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

## Fonte dos dados

Todas as consultas vão aos endpoints `/service/rest/taxas/*` de `bna.ao`, os mesmos que o próprio site do BNA usa para alimentar a homepage. Os dados são públicos por mandato do banco central.

## Variáveis de ambiente

- `BNA_CACHE_TTL` — segundos a cachear respostas (default 900 = 15 min).
- `BNA_TIMEOUT` — timeout HTTP em segundos (default 25).

## Roadmap

- [ ] Taxa BNA, LUIBOR e Facilidades de Liquidez
- [ ] Taxa de inflação (série mensal)
- [ ] Reservas internacionais
- [ ] Taxas de câmbio históricas
- [ ] Dados de CPM (Comité de Política Monetária)

## Licença

MIT — vê [LICENSE](LICENSE).

## Disclaimer

Projeto independente, sem qualquer afiliação com o Banco Nacional de Angola. Os dados vêm de endpoints públicos do site oficial; para decisões financeiras, consulta sempre a fonte directamente.
