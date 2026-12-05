# Controlli e copertura

`validate_invoice(invoice, utility)` restituisce fattura e findings senza cambiare importi,
quantità o prezzi stampati. Le discrepanze generate sono salvabili insieme alla fattura.
Una seconda esecuzione non duplica i risultati dei controlli.

| Categoria | Significato | Comportamento |
| --- | --- | --- |
| Errore di estrazione | Campo illeggibile o riga incompleta nel parser | Errore esplicito, niente fattura parziale |
| `missing_data` | Dato assente, diverso da zero | Blocca solo se essenziale; altrimenti segnala il limite della verifica |
| `document_discrepancy` | Valori estratti non coerenti tra loro | Mantiene gli originali e richiede revisione dell’avviso |

I controlli coprono totale delle righe, totale da pagare/canone, quantità × prezzo,
aliquote e basi d’imposta, fasce, riepilogo consumi, periodi sovrapposti, conversione gas
e formule del box riconosciute. Le righe e le imposte ammettono una tolleranza di un centesimo.
Per il box si considerano i mezzi passi della precisione stampata, convertendo le percentuali.
Formule arbitrarie non vengono eseguite. Più prezzi/periodi non confrontabili vengono segnalati.

Una formula discordante rende l’indice non validato, mantenendone il valore originale.
Uno scostamento di ripartizione con totale verificato uguale ha effetto zero e stato esplicito.
Per le altre incoerenze l’effetto economico resta `None`: una differenza nel box non dimostra un sovrapprezzo.
Il confronto con il prezzo fatturato e la tolleranza sono conservati nei dettagli.

## Riepiloghi annui

`energia.coverage` calcola giorni documentati, intervalli mancanti e giorni stimati.
`annual_summary(invoices, year)` va chiamato separatamente per fornitura e valuta.
Le revisioni inattive sono escluse. Una fattura che attraversa due anni non viene ripartita
senza una base documentata: l’ID è restituito in `excluded_invoice_ids` e il totale è parziale.

`annual_change(first, second)` restituisce la percentuale solo se entrambi gli anni sono completi
oppure coprono gli stessi giorni di calendario. In presenza di stime, importi non allocabili,
periodi diversi o base zero restituisce `None`. Non si riempiono mesi mancanti con zero.
La spesa combinata dovrà comporre i riepiloghi e le coperture delle singole forniture.

`validate_archive` ricontrolla i riepiloghi mobili del fornitore solo quando tutte le date del relativo periodo sono documentate. La verifica si aggiorna anche importando un mese passato.
