# Dashboard dinamica

La UI legge le API SQLite a ogni aggiornamento: non contiene dataset incorporati e non richiede build.
Navigazione Luce/Gas, sintesi combinata, discrepanze, grafici, totali annui, dettaglio e PDF
usano l’archivio configurato con `--data-dir`. I file del prototipo personale restano separati.

Il filtro generale modifica riepiloghi e bollette. Il confronto tariffario conserva una selezione
indipendente per Luce e Gas e usa tutto lo storico della fornitura, anche quando il periodo generale cambia. Grafico e tabella seguono invece il periodo generale.
Se ci sono più fatture nello stesso mese, i selettori riportano anche il numero di fattura.
Anni, mesi e ultima tariffa disponibile provengono dai dati, senza limiti sui dodici mesi iniziali.

Il selettore specifica che il prezzo variabile comprende PUN/PSV. L’indice del box resta separato
e non viene tracciato come validato se è segnalato come incoerente. Le spiegazioni distinguono
vendita, rete/oneri, quote fisse e imposte. Le tariffe sono osservazioni delle fatture, non quotazioni in tempo reale.

I vuoti non diventano zero. Le somme note parziali e i periodi non allocabili sono indicati;
un dettaglio di fattura su più mesi mostra il totale dell’intero documento.
Il confronto dei consumi preferisce i dati documentati; i dati precedenti ricostruiti dall’archivio
verificato restano riconoscibili. kWh e Smc non vengono sommati.

Grafici SVG locali, tabelle scorrevoli, controlli da tastiera, tema chiaro/scuro e layout mobile.
Nessun servizio di grafici, font o libreria remota è necessario alla consultazione.
Il pulsante CSV esporta i dati della vista: sintesi mensile, discrepanze filtrate oppure fatture.
Il PDF è aperto o scaricato tramite l’API con verifica dell’impronta.

## Verifica browser

In un ambiente supportato da Chromium/Playwright:

```sh
python -m pip install -e ".[browser]"
python -m playwright install chromium
python tests/browser_smoke.py
```

Il test genera un archivio sintetico temporaneo e avvia il server su una porta libera.
Controlla desktop, mobile 320/390 px, filtri indipendenti, PDF, tema e assenza di overflow della pagina.
L’opzione `--screenshots /percorso/temporaneo` salva soltanto schermate sintetiche.
In ambienti musl/Alpine usare un ambiente browser compatibile separato; il test è verificato
anche nell’immagine Ubuntu ufficiale di Playwright. I browser non sono dipendenze del servizio.

La vista Storico e il controllo della ripartizione per giorni sono descritti in [copertura e annullamento](history.md).

## Confronti tariffari

Dalla sintesi o dalla panoramica di Luce/Gas si può aprire **Confronta tariffe e variazioni**.
Nella scheda Tariffe, scegliere fattura iniziale/finale e **Confronta**: percentuale, prezzi,
differenza assoluta e fonti restano separati dal filtro generale. Un intervallo invertito è rifiutato
senza perdere l’ultimo confronto valido. Le scelte sono distinte anche per fornitura.

Passando su un mese o raggiungendolo con la tastiera, il tooltip mostra per ogni serie il prezzo e le
percentuali sul mese precedente e sullo stesso mese dell’anno prima, con mese di riferimento e motivo
dei confronti non disponibili. Su mobile il tocco apre il dettaglio con gli stessi confronti.

Il clic su un mese del grafico aggiorna **Variazioni del mese**: valori, percentuali sul mese precedente
e sullo stesso mese dell’anno precedente. I riferimenti sono cercati nell’intero archivio,
anche se non compresi nel grafico. Mesi mancanti, base zero, indici non validati e osservazioni
incompatibili hanno spiegazioni esplicite; più fatture nel mese richiedono una scelta della fonte.
Le componenti dell’offerta mantengono precisione stampata, stato di validazione e pagina del PDF.

## Riepiloghi di consumi e spese

Le percentuali dei consumi confrontano solo la stessa fornitura e gli stessi mesi dell’anno precedente,
con copertura del mese completa. Il numero di mesi confrontati e l’eventuale uso di ricostruzioni o stime
sono visibili. Una base zero o l’assenza di mesi omologhi non produce una percentuale.

La sintesi ripartisce la spesa nota tra Luce e Gas. La pagina Spese mostra componenti, media mensile,
mese massimo e incidenza delle quote fisse. Quote variabili, fisse, imposte e TV restano distinte;
la somma coincide con gli importi disponibili. Differenze di quadratura sono esposte a parte.
Le componenti seguono il periodo generale; una stima per giorni conserva i centesimi ed è indicata.
Media e massimo non sono calcolati se i mesi non sono interamente allocabili.

## Bollette e discrepanze

La ricerca delle bollette riconosce numero, mese italiano, mesi coperti da una fattura multiperiodo,
emissione e scadenza. Ricerca e ordine sono distinti per utenza/fornitura e valgono anche per il CSV;
i riepiloghi restano legati al periodo generale. L’elenco mostra consumi, scadenza, avvisi e download PDF.
Nel dettaglio, **Precedente/Successiva nell’elenco** segue la stessa selezione e lo stesso ordine.
Nello Storico segue anche il filtro di stato.

Le discrepanze hanno filtri per utenza, stato, mese, rilevanza e categoria, conteggio visibile e reset.
Quando disponibili, mostrano valori confrontati, scostamento, spiegazione e link alle pagine PDF registrate.
Lo scostamento tra due valori resta distinto dall’effetto economico: un impatto sconosciuto è vuoto nel CSV,
mentre un impatto verificato nullo è zero. Non vengono creati collegamenti a percorsi locali arbitrari.

Il CSV della sintesi conserva centesimi, canone TV, totale noto e totale completo separati.
Dati mancanti e totali incompleti non diventano zero; le ripartizioni stimate sono indicate.
