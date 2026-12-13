# Struttura e confini

- cli.py espone i comandi e gestisce gli errori. config.py risolve percorsi, variabili di ambiente e impostazioni TOML.
- services organizza importazione, preparazione dei documenti, dashboard e registrazione manuale degli invii.
- ingestion legge email, valida link, recupera fonti web e interpreta HTML e JSON-LD. legacy conserva il controllo del vecchio benchmark.
- matching estrae requisiti e applica regole di idoneità, logistica e scadenza.
- providers contiene gli adattatori HTTP per Ollama e OpenAI, il gateway per fase e gli schemi JSON.
- generation seleziona le prove, impagina CV e lettere e crea il resoconto estrattivo.
- nlp e verification effettuano recupero locale tramite TF-IDF e verifiche separate per documento.
- persistence gestisce SQLite, lookup delle valutazioni, snapshot a filesystem e migrazione.
- tests include regressioni, test di integrazione e casi negativi con servizi simulati.

Il database conserva le tabelle storiche per compatibilità con V5.1. Le versioni dei documenti e le registrazioni manuali di invio risiedono sul filesystem. Un backup utile deve includere data, profile, applications, configurazione e .env. Proteggi il backup come materiale riservato. Non eseguire contemporaneamente due migrazioni o due generazioni per lo stesso annuncio.

La cartella .staging contiene eventuali generazioni interrotte. La versione attiva cambia solo dopo la preparazione del pacchetto completo. L'archivio non costituisce un servizio di invio.
