# Aggiungere un parser

Il contratto completo è in [parser](parsers.md). Esempi eseguibili: `AlphaParser` e `BetaParser`
in [test_parsers.py](../tests/test_parsers.py); implementazioni reali in `src/energia/parsers/sorgenia/`.

1. Creare un modulo sotto `energia.parsers` per il fornitore/formato, con `id` stabile e `version`.
2. Implementare `detect`, `extract` e `normalize`, senza rete, database o file generati.
3. Restituire `Document`, `Supply`, `Contract` facoltativi e `Invoice` del modello comune; non oggetti specifici del fornitore nella UI.
4. Registrare esplicitamente il parser e aggiungere i test sintetici elencati sotto.
5. Aggiornare compatibilità, documentazione e piano di verifica. Aumentare la versione quando cambia l’interpretazione.

## Riconoscimento e normalizzazione

`detect(PdfInput)` deve riconoscere sia il fornitore sia le sezioni del formato supportato.
Restituire `no_match` per altri formati e `missing_details` se mancano elementi indispensabili.
Due riconoscimenti completi producono un errore di ambiguità: l’ordine dei parser non decide.
`extract` produce `ExtractedFields` interni al modulo; `normalize` li converte in `NormalizedBatch`.

Usare `ParseContext.source(pagina, posizione)` per ogni entità con provenienza.
Le pagine partono da 1. I campi ricostruiti devono indicare metodo e motivo; i valori assenti
restano assenti. Non usare fonti manuali per dati estratti automaticamente.
Conservare documento originale, SHA-256, precisione dei decimali, periodi e righe stampate.
Gli importi finali sono centesimi interi; prezzi, quantità e aliquote sono `Decimal`, mai `float`.
Non modificare dati discordanti per far quadrare i totali: i controlli economici restano separati.

## Registrazione

L’API permette di costruire un registro esplicito senza cambiare calcoli o persistenza:

```python
from energia.importer import Importer
from energia.parsers import ParserRegistry
from energia.parsers.sorgenia import sorgenia_parsers
from energia.parsers.my_provider import MyProviderParser  # modulo da implementare

registry = ParserRegistry([*sorgenia_parsers(), MyProviderParser()])
importer = Importer("data", registry=registry)
```

Per includerlo nel server e nella CLI standard, aggiungerlo all’elenco predefinito costruito
in `Importer.__init__`. Non caricare codice o plugin da PDF/ZIP caricati dall’utente.
Il parser deve essere senza stato tra documenti e usare ID deterministici: duplicati e revisioni
sono responsabilità dell’importatore.

## Test richiesti

Creare PDF da dati fittizi con `energia.demo.pdf_bytes` o un generatore equivalente.
La fixture deve essere autonoma: oscurare una bolletta reale non la rende sintetica.

- Riconoscimento completo, fornitore diverso, dettaglio assente e riconoscimento ambiguo.
- Precisione, unità, periodi multipli, riferimenti e provenienza per pagina.
- Totali e righe attese, anomalie conservate e campi assenti distinti dagli zeri.
- Importazione nello stesso SQLite, duplicato, ristampa e revisione con scelta esplicita.
- Date nuove o passate, senza vincoli su anno o numero di mesi.

Eseguire `make check`, controllo degli artefatti e flussi UI se influenzati; vedere [CONTRIBUTING](../CONTRIBUTING.md).
Non introdurre formule, eccezioni o campi della UI legati al singolo fornitore se il modello comune è già sufficiente.
