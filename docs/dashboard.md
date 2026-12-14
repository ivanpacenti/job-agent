# Dashboard locale

Dalla radice del progetto esegui `uv run python -m job_agent.web_dashboard`.
Si apre [Job Agent](http://127.0.0.1:8765/). Usa `--no-open` per lasciare chiuso il browser o `--port 8766` se la porta è occupata.
Ferma il server con Ctrl+C dopo il completamento della coda. Avvia una sola istanza per progetto.
Il server ascolta sul Mac e non richiede login. Chiudilo dopo l'uso su un computer condiviso.

## Operazioni

- **Aggiorna** rilegge l'archivio locale. **Importa da Apple Mail** aggiunge gli avvisi LinkedIn. Il Mac può richiedere il permesso di leggere Mail. Per gli annunci senza descrizione usa **Recupera descrizioni**.
- **Analizza** valuta la descrizione disponibile usando il profilo corrente. Riutilizza la valutazione quando possibile.
- **Genera candidatura** prepara i PDF e calcola il matching se manca. **Rigenera** richiede nuovi testi per entrambi i documenti e mantiene lo storico.
- **Segna come inviata** registra una copia locale dei PDF della versione attiva. Usalo solo dopo aver inviato personalmente la candidatura.
- **Archivia** nasconde un annuncio senza eliminarlo. La scheda Archiviate consente il ripristino. Le preferenze sono in `data/dashboard-archive`.

Le operazioni confermate sono eseguite una alla volta. Puoi accodare offerte diverse e continuare a navigare. La coda conserva in memoria le ultime 30 operazioni e non riparte dopo un arresto forzato.
Analisi e generazione possono usare API a pagamento secondo la configurazione. Il totale stimato somma le chiamate OpenAI con prezzo noto in `data/provider-calls.jsonl`, anche precedenti alla sessione. Include anche le ricerche in blocco registrate in `data/dashboard-web.jsonl`. Esclude i benchmark isolati e le ricerche avviate dalla CLI.

## Interpretazione

La copertura è la percentuale arrotondata dei requisiti tecnici soddisfatti, senza pesi. I requisiti non confermati compaiono separatamente.
Per i ruoli full-time con idoneità compatibile e logistica da confermare, la dashboard mostra la priorità tecnica disponibile. La valutazione salvata e i blocchi di generazione restano invariati.
Le tipologie contrattuali derivano dalle parole presenti nel titolo e nella descrizione. Verificale sul testo originale.

## Ripartire da zero

Ferma il server e gli altri processi Job Agent prima di sostituire i dati. Esegui i comandi dalla radice del progetto.

1. `uv run python -m job_agent.restart` controlla la disponibilità delle offerte Ashby senza cambiare l'archivio.
2. `uv run python -m job_agent.restart --reset` sposta le cartelle data e applications in un backup locale, crea un database nuovo e importa Ashby e Apple Mail. Rimangono invariati profilo, prompt, credenziali e configurazione. Il reset si interrompe se Ashby non restituisce annunci. Un errore di importazione Mail durante il reset ripristina i dati precedenti.
3. `uv run python -m job_agent.web_dashboard` avvia il server. Usa Aggiornamento completo per cercare le descrizioni e analizzare le offerte. I PDF si generano su richiesta.
4. Per annullare il reset, ferma il server e usa `uv run python -m job_agent.restart --restore NOME_BACKUP` con il nome esatto stampato al reset. I dati correnti vengono salvati in un nuovo backup e quelli scelti tornano attivi per spostamento.

## Elaborazione in blocco

Le operazioni ignorano i filtri di visualizzazione ed escludono le offerte archiviate e chiuse. Non inviano candidature.

- **Recupera descrizioni** usa OpenAI per cercare i testi mancanti con titolo e azienda disponibili. Una ricerca senza conferma viene riprovata dopo almeno 24 ore. Verifica la fonte delle descrizioni proposte prima di approvarle.
- **Analizza tutte** elabora le offerte con descrizione recuperata prive di valutazione aggiornata. Usa questa azione anche dopo aver approvato una descrizione.
- **Aggiornamento completo** importa dai portali e da Apple Mail, recupera descrizioni e valuta le offerte. Riutilizza i risultati disponibili. Le offerte già note sono identificate tramite ID.
- La soglia iniziale di 1 USD è modificabile per singola esecuzione. Il costo stimato è verificato prima della successiva richiesta OpenAI. L'ultima risposta può superare la soglia. Se un prezzo è sconosciuto o la risposta non consente una stima, l'elaborazione si ferma. Le operazioni singole restano separate. La soglia non è un limite di fatturazione.
- La coda mostra la fase, gli avanzamenti per offerta, la durata all'ultimo aggiornamento, la spesa stimata e gli ultimi cinque errori. Se si interrompe puoi rilanciare il comando. Le valutazioni complete rimangono nel database.

## Fonti e recupero dopo il reset

- **Recupera dal backup** controlla prima le proposte locali degli ultimi sette giorni. Per i risultati senza ID LinkedIn verificato richiede un portale incluso nella lista aziendale, corrispondenza di azienda e titolo, sede univoca compatibile e nessuna scadenza passata nota. L'esito dipende dai dati estratti dalla pagina. Controlla sempre l'annuncio prima dell'invio.
- Per i record ancora privi di testo cerca in `backups-shortlist-*/data/jobs.db` descrizioni già accettate negli ultimi sette giorni, a parità di ID, azienda e ruolo. Scarta fonti non riconosciute, conflitti tra sedi note e URL discordanti. Non ripristina le vecchie valutazioni o i PDF. Il recupero avviene anche prima di ricerca, analisi in blocco e aggiornamento completo.
- **Da approvare** indica testi proposti che puoi controllare dalla scheda. **Non trovata** indica una ricerca senza testo utilizzabile. **In attesa** comprende annunci senza tentativo o con dati incompleti.
- **Importa portali** interroga Ashby (Teton, Pandektes, Corti, Spaak), Greenhouse (Airtame, AutoProff), Lever (Veo) e SmartRecruiters (Deloitte Nordic, Netcompany, Devoteam). Non chiama OpenAI. Per SmartRecruiters la scansione è limitata alla prima pagina di 100 risultati danesi per azienda. Ruoli e sedi sono filtrati per l'area di Copenhagen. Le fonti possono cambiare o essere temporaneamente indisponibili.
- Per risparmiare token, le operazioni in blocco saltano titoli hardware, firmware, embedded Linux, Swedish speaking, Sales Engineer e GTM Engineer. Gli annunci già presenti restano visibili e analizzabili singolarmente.
- Il matching raggruppa possibili duplicati con azienda, ruolo e sede coincidenti. Usa testo identico oppure, quando il modello di embedding è disponibile, similarità coseno almeno 0,98, sovrapposizione lessicale almeno 0,90 e numeri uguali. Non elimina annunci.
- **Prepara fino a 5 bozze** è separato dagli aggiornamenti. Richiede valutazioni correnti, idoneità compatibile, priorità diversa da bassa e nessuna incompatibilità logistica. Ammette la logistica da confermare. Ordina con il punteggio della shortlist, considera anche l'affinità con cloud, DevOps e ML, ed evita i dossier già presenti nell'archivio attivo. I dossier nei backup non contano come attivi. Controlla gli invii storici prima di candidarti. Il limite è di cinque tentativi per esecuzione entro la soglia stimata. Nessun invio esterno.
