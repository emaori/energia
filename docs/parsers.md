# Parser dei fornitori

L’API pubblica è in `energia.parsers`. La pipeline legge il PDF localmente con pypdf,
poi esegue riconoscimento, estrazione e normalizzazione. Non usa AI, OCR o servizi esterni.
Non scrive file né apre il database. Il salvataggio spetta all’[importatore](imports.md).

## Contratto

Ogni modulo implementa `InvoiceParser`, con `id` stabile (es. `sorgenia.electricity`) e
`version` esplicita. Il registro generico parte vuoto. `energia.parsers.sorgenia.sorgenia_parsers()` restituisce i parser incorporati disponibili.

| Metodo | Input → output | Responsabilità |
| --- | --- | --- |
| `detect` | `PdfInput` → `Detection` | Riconoscere fornitore e formato; rispondere `match`, `no_match` o `missing_details` |
| `extract` | `PdfInput` → `ExtractedFields` | Estrarre campi e avvisi specifici del fornitore, senza inventare dati assenti |
| `normalize` | `ExtractedFields`, `ParseContext` → `NormalizedBatch` | Convertire in Document, Supply, Contract, Invoice e relativi dettagli del modello comune |

`PdfInput` contiene byte originali, testo per pagina e testo con layout conservato.
Le pagine sono tuple indicizzate da zero; `context.source(page, locator)` usa invece pagine **da 1**.
Il documento ha SHA-256, dimensioni e percorso suggerito `originals/<sha256>.pdf`.
La lettura non crea quel file. Il nome originale è solo un metadato.

`ExtractedFields.data` è una mappa con chiavi stringa, interna al parser.
Gli avvisi sono una tupla di stringhe. Per campi indispensabili assenti anche dopo il riconoscimento,
sollevare `ParseError("missing_details", "Required detail is missing")`.
Messaggi e avvisi non devono contenere dati personali o estratti della fattura.

`NormalizedBatch` contiene un documento, tuple di forniture, contratti e fatture.
Può rappresentare più fatture nello stesso PDF. Un contratto non disponibile può essere omesso;
la fattura avrà `contract_id=None`. I metadati specifici restano in `attributes` o `details`.
Usare identificativi deterministici: stessa fattura riletta con la stessa versione, stessi ID.
Duplicati e revisioni sono gestiti dall’importatore.

## Provenienza e precisione

Ogni entità dotata di `source` deve indicare documento, pagina, posizione leggibile e
firma `parser_id@version`, creata da `context.source(2, "Elementi di dettaglio / vendita")`.
Un dato ricostruito deve usare `method="reconstructed"`, mantenendo pagina e motivo nel locator.
Non usare la provenienza manuale predefinita. Il registro controlla anche riferimenti a forniture,
contratti e periodi, unità dei consumi e identificativi duplicati nel batch.
La versione viene salvata anche in `invoice.attributes["parser"]`.

Importi finali in centesimi; prezzi, quantità e aliquote in `Decimal`, preservando gli zeri stampati.
Non correggere silenziosamente valori discordanti. Conservare il valore originale,
marcare le tariffe non validate e descrivere l’anomalia con `Discrepancy`.
Il registro verifica il contratto tecnico; la riconciliazione economica è un controllo separato.

Per l’integrazione completa e i test richiesti vedere [aggiungere un parser](adding-a-parser.md).

## Uso e aggiunta di un fornitore

```python
from energia.parsers import ParserRegistry, read_pdf

registry = ParserRegistry([MyProviderParser()])
pdf = read_pdf(uploaded_bytes, original_name="fattura.pdf")
result = registry.parse(pdf)
# result.parser_id, result.parser_version, result.warnings
# result.batch.document / supplies / contracts / invoices
```

Aggiungere un modulo con i tre metodi e registrare esplicitamente l’istanza nell’applicazione.
Non occorre modificare modello, calcoli o UI. Non vengono caricati plugin da upload o moduli esterni automaticamente.
I parser devono essere senza stato tra documenti e non effettuare scritture o chiamate di rete.
Aumentare la versione quando cambia l’interpretazione dei dati o il formato supportato.

Un esempio completo e verificato è `AlphaParser` in [test_parsers.py](../tests/test_parsers.py):
`BetaParser` aggiunge un secondo fornitore Gas usando la stessa pipeline e lo stesso SQLite.
Usare soltanto PDF sintetici nei test pubblici. Coprire formato completo, dettagli mancanti,
precisione, provenienza e differenze rispetto ai valori attesi.

## Errori espliciti

`ParseError` espone `code`, `stage`, `parser_id` e `candidates`, dove applicabili.
Il registro non sceglie in base all’ordine se due parser riconoscono lo stesso formato.
Un errore di un parser non provoca un tentativo silenzioso con un altro.

| Codice | Significato |
| --- | --- |
| `unsupported_format` | Nessun parser riconosce il formato |
| `missing_details` | Formato riconosciuto, elementi indispensabili assenti |
| `ambiguous_format` | Più parser dichiarano un riconoscimento completo |
| `invalid_pdf` / `encrypted_pdf` | PDF non leggibile o cifrato |
| `text_unavailable` | Testo non estraibile, ad esempio una scansione; OCR non disponibile |
| `input_limit` | Superato un limite configurato della lettura |
| `invalid_parser_output` | Risultato incompatibile con il contratto comune |
| `parser_failed` | Errore inatteso, con indicazione della fase senza esporre l’eccezione originale |

`PdfLimits` limita byte, pagine, testo estratto complessivo e dimensione del contenuto di ogni pagina.
Il controllo del contenuto avviene dopo la decompressione: questi limiti non sostituiscono
limiti di memoria e tempo del processo per upload non fidati, da prevedere nella distribuzione server.
Riferimento: [estrazione testo con pypdf](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).

## Sorgenia Luce

`SorgeniaElectricityParser` supporta PDF completi con Scontrino dell’energia, Box dell’offerta
ed Elementi di dettaglio. Legge anche le fixture dimostrative del progetto.
Conserva fasce F1/F2/F3, letture, singole quote, imposte e componenti del box, anche su più pagine.
I prezzi medi dello scontrino restano distinti dai prezzi esatti delle righe.
Date e identificativi vengono dal documento; non è imposto un anno o un numero di mesi.
Un periodo esplicito prevale sul nome del mese. Formati diversi o campi essenziali assenti
producono un errore esplicito. La compatibilità non si estende automaticamente a tutti i formati Sorgenia.

## Sorgenia Gas

`SorgeniaGasParser` usa le righe con layout per mantenere separati scaglioni, quote e basi IVA.
PSV e Fee del box restano valori stampati distinti dal prezzo esatto fatturato nelle righe di vendita.
Le letture conservano data, mc, Smc, coefficiente e pagina, anche se la numerazione diminuisce.
Conversione C e potere calorifico sono conservati nei metadati con la pagina di origine;
se assenti restano `None`. Non si calcola il consumo sottraendo automaticamente le letture.
Periodi espliciti multipli sono conservati, senza limitare l’archivio ai dodici mesi iniziali.

## Acinque Luce

`AcinqueElectricityParser` supporta bollette con Scontrino dell’energia, Box dell’offerta,
imposte (aliquote, fuori campo, accise, oneri di sistema informativi) e letture del contatore.
Conserva quote consumi/fissa/potenza dalla ripartizione stampata, fasce F1/F2/F3 per periodo
di lettura, matricola, potenza impegnata e caratteristiche della fornitura.
Le pagine informative ARERA prima del frontespizio vengono ignorate senza perdere la posizione.
Il canone TV, quando presente, resta distinto dal totale della fornitura.
Il contratto usa nome, codice e date delle condizioni economiche; PUN, spread e dispacciamento
restano tariffe stampate. I periodi seguono le date delle letture, anche a cavallo dei mesi.

## Acinque Gas

`AcinqueGasParser` usa lo stesso Scontrino e Box; conserva letture in mc con coefficiente C,
consumo fatturato in Smc, potere calorifico superiore, codice REMI, uso e classe del misuratore.
L’indice PSV e lo spread quota consumi restano tariffe stampate con la formula dell’offerta.
Righe fuori campo IVA e oneri di sistema sono conservati informativi, senza duplicare gli importi.
Accise a scaglioni, addizionale regionale, detrazioni da acconti, totali di ricalcolo e storni
di consumo precedente sono conservati come stampati; eventuali quadrature sono discrepanze esplicite.
