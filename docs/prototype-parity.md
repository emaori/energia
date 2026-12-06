# Confronto funzionale con il prototipo

L’audit della versione 0.1.0 confronta le funzioni del prototipo con la dashboard alimentata da SQLite.
Usa codice e fixture sintetiche; nessun dataset o screenshot privato viene copiato nel repository.

| Area | Regressione rilevata | Intervento |
| --- | --- | --- |
| Confronto tariffe | Tabella poco evidente; assenti riepilogo percentuale, differenza assoluta e fonti dirette | ZSY-101: ripristinato |
| Variazioni tariffarie | Clic sul grafico apriva le fatture; assente pannello mensile/annuo, seconda serie delle quote fisse | ZSY-101: ripristinato |
| Periodi tariffari | Grafico e tabella ignoravano il periodo generale; confronto senza controllo cronologico | ZSY-101: filtri separati e intervalli verificati |
| Offerta | Componenti visibili soltanto nel dettaglio della fattura | ZSY-101: tabella con stato e pagina PDF |
| Consumi | Percentuale annua sui mesi omologhi assente dai riepiloghi | ZSY-102: ripristinato |
| Spese | Assenti ripartizione Luce/Gas, composizione e indicatori della pagina Spese | ZSY-102: ripristinato |
| Discrepanze | Mancavano mese, rilevanza, categoria, conteggi e dati del confronto | ZSY-103: ripristinato |
| Bollette | Ricerca per nome del mese e ordinamento assenti; meno informazioni e controlli, CSV scollegato dalla ricerca | ZSY-103: ripristinato |
| Esportazioni | Sintesi mensile e discrepanze filtrate senza CSV dedicato | ZSY-103: ripristinato |
| Dettaglio | Navigazione precedente/successiva assente | ZSY-103: ripristinato |

Le verifiche mantengono mesi mancanti, più fatture nello stesso mese, revisioni e più forniture.
La selezione delle tariffe resta indipendente per utenza e fornitura.
Per ogni intervento: test dei calcoli, flussi browser desktop/mobile, fonti PDF e coerenza con i filtri.
