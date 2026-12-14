# Dashboard locale

Dalla radice del progetto esegui `uv run python -m job_agent.web_dashboard`.
Si apre [Job Agent](http://127.0.0.1:8765/). Usa `--no-open` per lasciare chiuso il browser o `--port 8766` se la porta è occupata.
Ferma il server con Ctrl+C dopo il completamento della coda. Avvia una sola istanza per progetto.
Il server ascolta sul Mac e non richiede login. Chiudilo dopo l'uso su un computer condiviso.

## Operazioni

- **Aggiorna** rilegge l'archivio locale. **Importa da Apple Mail** aggiunge gli avvisi LinkedIn. Il Mac può richiedere il permesso di leggere Mail. Per gli annunci senza descrizione serve ancora il recupero del testo separato.
- **Analizza** valuta la descrizione disponibile usando il profilo corrente. Riutilizza la valutazione quando possibile.
- **Genera candidatura** prepara i PDF e calcola il matching se manca. **Rigenera** richiede nuovi testi per entrambi i documenti e mantiene lo storico.
- **Segna come inviata** registra una copia locale dei PDF della versione attiva. Usalo solo dopo aver inviato personalmente la candidatura.
- **Archivia** nasconde un annuncio senza eliminarlo. La scheda Archiviate consente il ripristino. Le preferenze sono in `data/dashboard-archive`.

Le operazioni confermate sono eseguite una alla volta. Puoi accodare offerte diverse e continuare a navigare. La coda conserva in memoria le ultime 30 operazioni e non riparte dopo un arresto forzato.
Analisi e generazione possono usare API a pagamento secondo la configurazione. Il totale stimato somma le chiamate OpenAI con prezzo noto in `data/provider-calls.jsonl`, anche precedenti alla sessione. Non comprende le ricerche web o i benchmark isolati.

## Interpretazione

La copertura è la percentuale arrotondata dei requisiti tecnici soddisfatti, senza pesi. I requisiti non confermati compaiono separatamente.
Per i ruoli full-time con idoneità compatibile e logistica da confermare, la dashboard mostra la priorità tecnica disponibile. La valutazione salvata e i blocchi di generazione restano invariati.
Le tipologie contrattuali derivano dalle parole presenti nel titolo e nella descrizione. Verificale sul testo originale.
