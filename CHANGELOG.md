# Changelog

## Non pubblicato

- Parser Acinque Luce e Gas: Scontrino con quote consumi/fissa/potenza, canone TV distinto,
  imposte, letture del contatore, offerte a prezzo variabile (PUN/PSV, spread, dispacciamento)
  e contratti dalle condizioni economiche; totali riconciliati al centesimo con fixture sintetiche.
- Varianti Acinque: pagine ARERA prima del frontespizio, accise a scaglioni, addizionale regionale,
  detrazioni da acconti, totali di ricalcolo e storni letture; quadrature non stampate esplicite.

## 0.1.0 — 6 dicembre 2026

Prima versione self-hosted con licenza MIT.

- Importazione locale di PDF/ZIP Sorgenia Luce e Gas con dettaglio: anteprima, duplicati, revisioni e correzioni tracciate.
- Dashboard responsive: tariffe, confronti percentuali indipendenti, consumi, spese annue, PDF e discrepanze.
- Copertura dei mesi, stime esplicite, storico e annullamento controllato delle importazioni.
- Archivio SQLite, backup/ripristino verificato e copie prima delle migrazioni.
- Docker Compose e immagine GHCR `ghcr.io/emaori/energia:0.1.0` per amd64/arm64.
- Parser estendibili e controlli automatici con soli dati sintetici.

Supporto iniziale limitato ai formati Sorgenia verificati con testo estraibile ed Elementi di dettaglio.
Nessun OCR, AI, accesso ai portali o servizio multiutente; supporto best effort.
I dati personali rimangono nel volume dell’installazione e non sono inclusi nell’immagine standard.
