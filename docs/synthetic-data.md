# Demo e fixture sintetiche

```sh
make demo
# Oppure:
make demo DEMO_DIR=data/demo-alternativa
```

Il generatore crea sei PDF di tre pagine, `expected.json` e `energia.sqlite`.
La destinazione predefinita è `data/demo`, separata da `data/energia.sqlite`.
Una directory già popolata viene rifiutata. Per rigenerare, scegliere un’altra directory nuova o vuota.
Per aprire la demo nella UI: `energia --data-dir data/demo --port 8099`, poi visitare <http://127.0.0.1:8099>. Non usarla come destinazione per fatture reali.

## Scenari e risultati attesi

Tutte le date sono nel 2030. Importi e condizioni sono fittizi, non offerte commerciali.

| Identificativo | Caso | Totale utenza, centesimi |
| --- | --- | ---: |
| luce-jan | Luce, fasce e canone TV separato | 3190 |
| gas-jan | Distribuzione a scaglioni dimostrativi e IVA 10%/22% | 8304 |
| gas-feb | Box PSV/Fee non riconciliato, dettaglio coerente | 4400 |
| luce-mar | Versione superata, conservata nello storico | 3608 |
| luce-mar-r2 | Rettifica attiva della fattura precedente | 3399 |
| gas-mar-apr | Una fattura con due periodi mensili documentati | 11440 |

Manca la Luce di febbraio. Le fatture attive sono cinque: totale utenze **30733 centesimi**,
canone TV **1800 centesimi**, totale da pagare **32533 centesimi**.
La versione superata non va sommata ai totali attivi.
Nel gas di febbraio il valore originale dell’indice è conservato ma non validato; l’effetto economico resta non determinato.

## Origine e utilizzo

I PDF vengono costruiti da `energia.demo` senza leggere documenti o archivi dell’utente.
Ogni pagina è marcata come sintetica e non valida. Sono riprese le sezioni Sorgenia utili
ai test: frontespizio, scontrino, box offerta ed elementi di dettaglio. L’impaginazione è semplificata;
queste fixture non dimostrano da sole la compatibilità con tutti i formati reali Sorgenia.

Il manifest contiene il modello comune atteso, con decimali come stringhe, provenienza e SHA-256 dei PDF.
PDF e manifest sono deterministici. Il database contiene anche timestamp di inizializzazione e non è identico byte per byte tra generazioni.

Il repository distribuisce codice e risultati numerici dichiarati nei test. I PDF, JSON e database
generati restano ignorati da Git ed esclusi dall’immagine standard. Gli autori di nuovi parser
possono generare localmente le fixture e confrontare l’estrazione con `expected.json`.

Le verifiche usano pypdf per leggere i PDF indipendentemente dal generatore e controllano
importi, imposte, hash, precisione, revisioni e isolamento della demo.
