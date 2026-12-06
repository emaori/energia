# Verifica del rilascio

Il controllo pubblico usa esclusivamente dati sintetici. I PDF e i risultati dettagliati
verificati privatamente restano fuori da repository, CI, immagini e allegati di release.

## Flusso completo sintetico

`scripts/container_smoke.py` crea un progetto Compose e un volume vuoti, poi:

1. Importa marzo e completa gennaio/febbraio con uno ZIP fuori ordine, contenente anche un duplicato.
2. Sostituisce esplicitamente la fattura di marzo con una rettifica; conserva versione precedente e PDF.
3. Verifica che la ripetizione del PDF non aggiunga fatture e che il filtro di gennaio mostri i due documenti attesi.
4. Controlla quattro fatture attive, cinque versioni/PDF, tariffe, CSV e totali fittizi: Luce 6589 e Gas 12704 centesimi.
5. Riavvia e ricrea il container sullo stesso volume, verificando dati e impronte dei PDF.
6. Scarica il backup e lo ripristina su una seconda installazione pulita; ricontrolla lo stesso archivio.

Per verificare anche la sostituzione di un’immagine precedente con quella candidata:

```sh
python scripts/container_smoke.py --upgrade-from ghcr.io/emaori/energia:0.1.0-rc.1
```

Il controllo crea immagini/progetti con nomi univoci e rimuove soltanto le proprie risorse di prova.
La verifica della UI usa `tests/browser_smoke.py`: desktop, mobile 320/390 px, tariffe PUN/PSV,
percentuali e filtri indipendenti, tema, dettaglio/PDF, correzione, annullamento e backup/ripristino.

## Archivio privato

Il confronto è eseguito separatamente su copie temporanee fuori da Git:
lettura diretta dei PDF, migrazione JSON verificata, ripetizione senza duplicati,
aggiornamento dello schema con backup preventivo e ripristino su directory vuota.
Si confrontano dati contabili, precisione dei prezzi, provenienza, PDF e discrepanze conservate.
Gli input e l’archivio in uso devono restare identici prima e dopo la prova.
Nessun documento o valore della fornitura reale viene usato come fixture pubblica.

## Controlli prima del tag

- `make check`: modello, parser, calcoli, API, importazioni, migrazioni, backup e JavaScript.
- Browser e flusso Docker descritti sopra.
- `python scripts/check_artifacts.py --docker`: package installato fuori dal checkout, canary e contesto/strati Docker.
- `python scripts/check_registry.py --tag VERSIONE --revision COMMIT`: accesso anonimo, architetture e metadati pubblicati.
- Avvio del solo file Compose della versione rilasciata in una cartella nuova.

Le verifiche successive al tag riguardano gli artefatti realmente pubblicati, oltre alla build candidata.
Il workflow di pubblicazione riesegue la CI prima di produrre le immagini.

## v0.1.0

La versione dell’applicazione, il tag dell’immagine e il riferimento Compose sono allineati a `0.1.0`.
La release distribuisce Compose, README, licenza e relative impronte SHA-256; nessun archivio o dato demo.
L’avvio finale usa soltanto il Compose rilasciato, in una cartella vuota e su un nuovo volume.
