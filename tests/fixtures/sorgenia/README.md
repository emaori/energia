# Fixture Sorgenia sintetiche

Generare gli esempi con `make demo DEMO_DIR=data/test-fixtures`.

Il generatore è `src/energia/demo.py`; i risultati attesi sono prodotti in `expected.json`
e verificati contro importi indipendenti in `tests/test_demo.py`.
I PDF sono creati da zero e non contengono dati estratti dalle bollette personali.

Vedere [scenari e limiti](../../../docs/synthetic-data.md).
Non aggiungere qui documenti reali o copie semplicemente rinominate.
