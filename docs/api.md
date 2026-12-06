# API e server locale

`energia --data-dir ../archivio-privato --port 8097` serve UI, API e PDF con lo stesso backend.
La directory può essere configurata anche con `ENERGIA_DATA_DIR`. Il default è `data`.
La lettura apre SQLite in sola lettura: un archivio vuoto non viene creato e lo schema precedente
non viene aggiornato fino alla prima scrittura confermata.

| Metodo e percorso | Risultato |
| --- | --- |
| `GET /api/health` | Stato e versione |
| `GET /api/session` | Token della sessione e limite upload |
| `GET /api/dashboard` / `/api/summary` | Dati correnti, riepiloghi, tariffe, copertura e discrepanze |
| `GET /api/invoices` | Fatture attive; `include_inactive=1` include lo storico |
| `GET /api/invoices/{id}` | Dettaglio completo con prezzi decimali esatti |
| `GET /api/invoices/{id}/pdf` | PDF originale verificato tramite SHA-256 |
| `GET /api/tariffs` | Serie e componenti tariffarie |
| `GET /api/discrepancies` | Discrepanze con riferimenti alla fattura |
| `GET /api/exports/invoices.csv` | Esportazione delle fatture filtrate, importi in centesimi |
| `POST /api/backups/download` | ZIP completo in streaming, body JSON `{}` |
| `POST /api/backups/restore-preview` | ZIP binario (`application/zip`), anteprima senza sostituire i dati |
| `POST /api/backups/restore` | JSON `token` e `confirm: true` |
| `POST /api/backups/discard` | JSON `token`, elimina l’anteprima |
| `GET /api/imports` | Cronologia, stato di annullamento e disponibilità della verifica |
| `POST /api/imports/{batch_id}/undo-preview` | Anteprima protetta dell’annullamento |
| `POST /api/imports/{batch_id}/undo` | Conferma con token dell’anteprima |
| `POST /api/imports/preview` | Multipart: file PDF/ZIP nel campo ripetibile `files`; `supply_mapping` JSON facoltativo |
| `GET /api/imports/{token}/files/{file_token}/pdf` | PDF temporaneo dell’anteprima, senza scritture |
| `POST /api/imports/{token}/corrections` | Lista di correzioni motivate, con nuova anteprima |
| `POST /api/imports/{token}/discard` | Elimina il piano temporaneo |
| `POST /api/imports/{token}/confirm` | Conferma JSON delle selezioni e decisioni |

Filtri: `start`/`end` in `AAAA-MM`, `supply_id`, `utility=electricity|gas`,
`basis=consumption|issue|due` e `allocation=none|days`.
Il periodo generale seleziona la competenza dei consumi; `basis` cambia il raggruppamento annuo
senza perdere le fatture selezionate con emissione/scadenza in altri mesi.
Anni e limiti del periodo provengono dall’archivio. I filtri sconosciuti o ripetuti sono rifiutati.
Gli endpoint di riepilogo non restituiscono percorsi locali assoluti.

Solo `/api/invoices` e `/api/exports/invoices.csv` accettano anche `search` (massimo 200 caratteri)
e `sort=asc|desc`. La ricerca comprende numero, mesi di competenza in italiano e date ISO o `GG/MM/AAAA`.
L’ordine esplicito segue fine competenza, emissione e ID; senza `sort` resta l’ordine storico dell’API.
Lista e CSV usano gli stessi filtri.

Le discrepanze del riepilogo espongono anche `category`, `comparisons`, `difference`, `display_rule`,
`resolution_note` e `pdf_sources`. Le fonti rinviano a fatture registrate e pagine valide;
i dettagli originali restano conservati. Importi in `EUR_cent` e prezzi decimali mantengono unità distinte.
Uno scostamento non viene trasformato automaticamente in `financial_effect_cents`: `null` significa non accertato.

Il riepilogo distingue totale documentato nel periodo, allocazioni mensili e somme note parziali.
Una bolletta su più mesi non viene assegnata interamente a un singolo mese filtrato.
`allocation=days` richiede esplicitamente una stima proporzionale ai giorni, conservando i centesimi totali.
Senza questa opzione gli importi mensili non determinabili sono `null`, con gli ID delle fatture coinvolte.
I prezzi restano stringhe decimali; i totali sono interi in centesimi. Non sommare kWh e Smc.

## Richieste e documenti

Le scritture richiedono `X-Energia-Token`, ottenuto da `/api/session`.
Il server verifica Host, origine browser, tipo e dimensione del contenuto. Non abilita CORS.
L’ascolto predefinito è locale; `--allow-host` consente un Host aggiuntivo per un proxy configurato.
Le operazioni sulle anteprime condividono un lock; ogni lettura usa una connessione SQLite propria.

Un PDF si scarica soltanto tramite l’ID di una fattura registrata. Non si servono directory,
percorsi arbitrari o symlink; un file alterato rispetto all’impronta produce un errore 409.
Le risposte non sono memorizzabili in cache. Il CSV protegge i campi testuali interpretabili come formule.

Gli errori JSON hanno forma `{"error":{"code":"...","message":"..."}}`.
Codici HTTP principali: 400 input errato, 403 origine non autorizzata, 404 risorsa assente,
409 anteprima superata o decisione necessaria, 413 upload troppo grande, 415 tipo non supportato.

Backup e ripristino richiedono il token HTTP anche per il download. I limiti dei backup e il recupero sono descritti in [backup](backups.md).
