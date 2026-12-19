"""Acinque-shaped test documents, entirely fictional, never real bills."""



def luce_pages():
    header = [
        "Fornitura 9000000001",
        "Bolletta n. X999990000000001",
        "Numero fattura elettronica valida ai fini fiscali.",
        "del 08 ottobre 2026",
        "Documento non valido ai fini IVA - copia analogica di fattura elettronica",
        "Energia Elettrica",
        "Mercato Libero",
        "Intestatario contratto: CLIENTE SINTETICO",
        "Totale da pagare",
        "134,77 €",
        "Entro il",
        "28",
        "ottobre",
        "2026",
        "OFFERTA ATTIVA",
        "OFFERTA SINTETICA - MONO",
        "DATA SCADENZA CONDIZIONI ECONOMICHE",
        "01 agosto 2027",
        "CONSUMO ANNUO",
        "1.800 kWh",
        "dal 01 ottobre 2025",
        "al 30 settembre 2026",
        "Consumo totale fatturato del periodo",
        "250 kWh",
        "di cui consumi stimati 0 kWh",
        "PERIODO",
        "dal 01 agosto 2026",
        "al 30 settembre 2026",
        "COMPRENSIVO DI",
        "Canone di 9 € per canone abbonamento alla televisione per uso privato",
        "Per maggiori dettagli sugli importi si veda lo Scontrino dell'energia nella pagina seguente",
        "Per reclami scritti Acinque Energia Srl",
        "www.acinque.it",
    ]
    scontrino = [
        "Fornitura 9000000001",
        "Bolletta n. X999990000000001",
        "del 08 ottobre 2026",
        "Pagina 1 di 6",
        "Scontrino dell'Energia",
        "Quantità Prezzo Medio Importi",
        "Quota per consumi",
        "250 kWh 0,29800 €/kWh 74,50 €",
        "di cui spesa per la vendita energia elettrica 0,25000 €/kWh 62,50 €",
        "di cui spesa per la rete e gli oneri generali di sistema 0,04800 €/kWh 12,00 €",
        "Quota fissa",
        "2 mesi 12,00000 €/mese 24,00 €",
        "di cui spesa per la vendita energia elettrica 10,00000 €/mese 20,00 €",
        "di cui spesa per la rete e gli oneri generali di sistema 2,00000 €/mese 4,00 €",
        "Quota potenza",
        "di cui spesa per la rete e gli oneri generali di sistema 1,50 €/kW 3 kW - 2 mesi 9,00 €",
        "Altre partite 0,59 €",
        "MORA 0,62 €",
        "ARROTONDAMENTI 0,02- €",
        "ARROTONDAMENTI 0,01- €",
        "Accise e IVA 17,68 €",
        "Totale bolletta 125,77 €",
        "Canone di abbonamento alla televisione per uso privato 9,00 €",
        "Totale da pagare 134,77 €",
        "POD (punto di riconsegna)",
        "IT999E00000001",
        "Potenza Impegnata:",
        "3,000 kW",
        "Box dell'Offerta",
        "Nome dell'offerta commerciale:",
        "OFFERTA SINTETICA - MONO",
        "Codice offerta:",
        "DEMO-ACINQUE-LUCE-001",
        "Tipologia di offerta:",
        "PREZZO VARIABILE",
        "Data di applicazione delle condizioni economiche:",
        "01/08/2025",
        "Data di scadenza delle condizioni economiche:",
        "01/08/2027",
        "Data di scadenza del contratto:",
        "Indeterminata",
        "Totale spesa dovuta per l'offerta: 82,50 € di cui spesa per la quota consumi: 62,50 € di cui spesa per la quota fissa: 20,00 €",
        "Tipologia di prezzo: MONORARIO",
        "Presenza di penali di recesso: NO",
        "Indice di riferimento:",
        "PUN",
        "Periodicità di aggiornamento dell'indice:",
        "MENSILE",
        "Valori assunti dall'indice nel periodo di riferimento:",
        "01/08/2026 - 31/08/2026 - 0,20000 EURO/KWH",
        "01/09/2026 - 30/09/2026 - 0,20754 EURO/KWH",
        "Formula calcolo prezzo della materia energia:",
        "(PUN + Spread) * (1 + l) + Prezzo di dispacciamento",
        "CDISPD",
        "Valori assunti dalle componenti della formula:",
        "DISPACCIAMENTO 0,01846 EURO/KWH; DISPACCIAMENTO 0,01506 EURO/KWH; SPREAD 0,02500 EURO/KWH",
    ]
    info = [
        "Fornitura 9000000001",
        "Bolletta n. X999990000000001",
        "del 08 ottobre 2026",
        "Elementi Informativi Essenziali",
        "Imposte",
        "Descrizione Imponibile Importo IVA",
        "Aliquota al 10% 120,10 € 12,01 €",
        "F.C. ART.2 COM.3 L.A 0,03- € 0,00 €",
        "F.C.IVA ART.15/1 N.3 0,62 € 0,00 €",
        "Accise (kWh) €/kWh Importo",
        "Uso domestico",
        "250 0,02268 5,67 €",
        "Oneri Generali di Sistema",
        "Componente ASOS a copertura dei costi per il sostegno delle fonti rinnovabili",
        "7,87 €",
        "Componente ARIM a copertura di altri oneri relativi ad attività di interesse generale 0,41 €",
        "Caratteristiche tecniche della fornitura",
        "Tipologia di cliente: DOMESTICI RESIDENTI Tensione di alimentazione: 220 V",
        "Dati relativi a letture e consumi",
        "Contatore matricola SN00000000000001",
        "Periodo dal al ENERGIA ATTIVA Lettura iniziale Tipo di lettura Lettura finale Tipo di lettura Delta letture Tipo di consumo Coeff. K Consumo kWh",
        "31/07/2026 31/08/2026 Fascia oraria F1 100 Rilevata 112 Rilevata 12 Effettivo 1 12",
        "31/07/2026 31/08/2026 Fascia oraria F2 200 Rilevata 240 Rilevata 40 Effettivo 1 40",
        "31/07/2026 31/08/2026 Fascia oraria F3 300 Rilevata 373 Rilevata 73 Effettivo 1 73",
        "31/08/2026 30/09/2026 Fascia oraria F1 112 Rilevata 126 Rilevata 14 Effettivo 1 14",
        "31/08/2026 30/09/2026 Fascia oraria F2 240 Rilevata 280 Rilevata 40 Effettivo 1 40",
        "31/08/2026 30/09/2026 Fascia oraria F3 373 Rilevata 444 Rilevata 71 Effettivo 1 71",
        "Totale consumo fatturato di energia attiva 250",
        "Informazioni storiche",
        "Spesa annua sostenuta 790,64 € determinata dal 05/12/2025 al 08/10/2026",
        "Consumo annuo 1.800 kWh 400 kWh F1 650 kWh F2 750 kWh F3 determinata dal 01/10/2025 al 30/09/2026",
        "Pagina 2 di 6",
    ]
    return [header, scontrino, info]


def luce_arera_pages():
    """Same bill preceded by regulatory notice pages: the front page moves."""
    notice = [
        "Gentile cliente, ti informiamo che dalla bolletta dei consumi relativi",
        "al periodo da aprile 2026 in poi abbiamo applicato la razionalizzazione",
        "dei corrispettivi prevista dalla deliberazione 386/2025/R/COM.",
        "Stima della spesa annua calcolata sui consumi di riferimento ARERA.",
    ]
    return [notice, notice, *luce_pages()]


def gas_tiers_pages():
    """Tiered excise, zero regional surcharge, zero detraction, mixed-case row."""
    header, scontrino, info = gas_pages()
    scontrino = [line.replace("SPESE POSTALI 5,00 €", "Spese postali 5,00 €") for line in scontrino]
    info = [line for line in info if line != "114 0,18596 21,20 €"]
    out = []
    for line in info:
        if line == "Uso domestico":
            out += ["100 0,18596 18,60 €", "14 0,18571 2,60 €"]
        if line == "Oneri Generali di Sistema":
            out += ["Add. Regionale (Smc) €/Smc Importo", "Addizionale uso domestico",
                    "114 0,00000 0,00 €", "Detrazione Acconti Importo", "Imposte di consumo 0,00 €"]
        out.append(line)
    return [header, scontrino, out]


def gas_ricalcoli_pages():
    """Recalculation total row increases the service total by the same amount."""
    header, scontrino, info = gas_pages()
    scontrino = [line.replace("Totale bolletta 222,00 €", "Totale bolletta 232,22 €").replace(
        "Totale da pagare 222,00 €", "Totale da pagare 232,22 €") for line in scontrino]
    out = []
    for line in scontrino:
        out.append(line)
        if line == "ARROTONDAMENTI 0,01 €":
            out.append("Totale ricalcoli 10,22 €")
    return [header, out, info]


def gas_pages():
    header = [
        "Fornitura 9000000002",
        "Bolletta n. V999990000000001",
        "Numero fattura elettronica valida ai fini fiscali.",
        "del 07 ottobre 2026",
        "Gas",
        "Mercato libero",
        "Intestatario contratto: CLIENTE SINTETICO",
        "Totale da pagare",
        "222,00 €",
        "Entro il",
        "27",
        "ottobre",
        "2026",
        "OFFERTA ATTIVA",
        "OFFERTA SINTETICA GAS",
        "DATA SCADENZA CONDIZIONI ECONOMICHE",
        "01 febbraio 2028",
        "CONSUMO ANNUO",
        "500 Smc",
        "dal 01 ottobre 2025",
        "al 30 settembre 2026",
        "Consumo totale fatturato del periodo",
        "114 Smc",
        "di cui consumi stimati 0 Smc",
        "PERIODO",
        "dal 01 settembre 2026",
        "al 30 settembre 2026",
        "Per maggiori dettagli sugli importi si veda lo Scontrino dell'energia nella pagina seguente",
        "Per reclami scritti Acinque Energia Srl",
        "www.acinque.it",
    ]
    scontrino = [
        "Fornitura 9000000002",
        "Bolletta n. V999990000000001",
        "del 07 ottobre 2026",
        "Pagina 1 di 6",
        "Scontrino dell'Energia",
        "Quantità Prezzo Medio Importi",
        "Quota per consumi",
        "114 Smc 1,24368 €/Smc 141,78 €",
        "di cui spesa per la vendita di gas naturale 0,99631 €/Smc 113,58 €",
        "di cui spesa per la rete e gli oneri generali di sistema 0,24737 €/Smc 28,20 €",
        "Quota fissa",
        "1 mese 13,97000 €/mese 13,97 €",
        "di cui spesa per la vendita di gas naturale 10,00000 €/mese 10,00 €",
        "di cui spesa per la rete e gli oneri generali di sistema 3,97000 €/mese 3,97 €",
        "Altre partite 6,12 €",
        "MORA 1,11 €",
        "SPESE POSTALI 5,00 €",
        "ARROTONDAMENTI 0,01 €",
        "Accise e IVA 60,13 €",
        "Totale bolletta 222,00 €",
        "Totale da pagare 222,00 €",
        "PDR (punto di riconsegna)",
        "90000000000001",
        "Box dell'Offerta",
        "Nome dell'offerta commerciale:",
        "OFFERTA SINTETICA GAS",
        "Codice offerta:",
        "DEMO-ACINQUE-GAS-001",
        "Tipologia di offerta:",
        "PREZZO VARIABILE",
        "Data di applicazione delle condizioni economiche:",
        "01/02/2026",
        "Data di scadenza delle condizioni economiche:",
        "01/02/2028",
        "Data di scadenza del contratto:",
        "Indeterminata",
        "Totale spesa dovuta per l'offerta: 123,58 € di cui spesa per la quota consumi: 113,58 € di cui spesa per la quota fissa: 10,00 €",
        "Presenza di penali di recesso: NO",
        "Indice di riferimento:",
        "PSV",
        "Periodicità di aggiornamento dell'indice:",
        "MENSILE",
        "Valori assunti dall'indice nel periodo di riferimento:",
        "01/09/2026 - 30/09/2026 - 0,86528 EURO/MC",
        "Formula calcolo prezzo della materia energia:",
        "PSV + Spread (quota consumi)",
        "Valori assunti dalle componenti della formula:",
        "QUOTA CONSUMI (SPREAD) 0,13102 EURO/MC",
    ]
    info = [
        "Fornitura 9000000002",
        "Bolletta n. V999990000000001",
        "del 07 ottobre 2026",
        "Elementi Informativi Essenziali",
        "Imposte",
        "Descrizione Imponibile Importo IVA",
        "Aliquota al 22% 176,95 € 38,93 €",
        "F.C. ART.2 COM.3 L.A 0,01 € 0,00 €",
        "F.C.IVA ART.15/1 N.3 6,11 € 0,00 €",
        "Accise (Smc) €/Smc Importo",
        "Uso domestico",
        "114 0,18596 21,20 €",
        "Oneri Generali di Sistema",
        "Totale complessivo 5,09 €",
        "Caratteristiche tecniche della fornitura",
        "Tipologia di cliente: DOMESTICO Codice REMI: 90000001",
        "Tipologia d'uso: USO COTTURA CIBI Classe Misuratore: G4",
        "Potere Calorifico Superiore (P): 0,03850 GJ/Smc Coefficiente di correzione (C): 1,00000",
        "Dati relativi a letture e consumi",
        "Contatore matricola SN00000000000002",
        "Periodo dal al Lettura iniziale Tipo di lettura Lettura finale Tipo di lettura Consumo mc Tipo di consumo Coeff. di correzione C Consumo fatturato Smc",
        "31/08/2026 30/09/2026 20.000 Rilevata 20.114 Rilevata 114 Effettivo 1,00000 114",
        "Totale consumo fatturato di gas naturale 114",
        "Informazioni storiche",
        "Spesa annua sostenuta 450,00 € determinato dal 11/10/2025 al 07/10/2026",
        "Consumo annuo 500 Smc determinato dal 01/10/2025 al 30/09/2026",
        "Pagina 2 di 6",
    ]
    return [header, scontrino, info]
