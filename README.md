# Job Agent 6

CLI locale per macOS e Linux. Avvia i comandi dalla directory che contiene questo README. Python 3.13 e uv. L'importazione da Apple Mail e gli appunti richiedono macOS. Le cartelle delle candidature usano collegamenti simbolici POSIX.

## Passaggio dalla V5.1

Posiziona job-agent-v6 accanto a job-agent e chiudi eventuali processi di generazione V5. Non usare init prima della migrazione. Se il vecchio progetto è altrove sostituisci ../job-agent con il suo percorso.

    uv sync --locked --python 3.13
    uv run job-agent migrate ../job-agent --dry-run
    uv run job-agent migrate ../job-agent
    uv run job-agent doctor
    uv run job-agent dashboard
    uv run job-agent status

La simulazione crea una copia temporanea locale e poi la rimuove. Controlla il numero di offerte, valutazioni e versioni prima della copia effettiva. Con le sei versioni del test V5 ti aspetti sei versioni storiche per tre posizioni. Le due operazioni non chiamano modelli né leggono la posta.

La migrazione legge jobs-v4.db, con jobs.db come ripiego se manca il primo. Non unisce due database. Copia tramite SQLite backup, controlla il database e salva i conteggi in data/migration.json. Copia experience.txt, preferences.txt se presente, profile.json se presente, web-results, cache dei CV e .env se il nuovo .env non esiste. JOB_AGENT_DB legacy non seleziona il database V6. La V6 usa data/jobs.db. Non crea sincronizzazione con V5. Le cartelle profile, data e applications devono essere assenti al primo import. Non cancellare quelle già presenti per forzare un nuovo import. Per tornare alla V5 usa la vecchia cartella. Le modifiche successive alla migrazione rimangono nella rispettiva versione.

Importa le versioni V5.1 che contengono Job.json e CV.pdf e recupera le bozze V5 non già contrassegnate da Original.txt. Conserva nella vecchia directory gli archivi pre-V5, i backup, gli script superati e i file estranei. In assenza di metadati storici usa la descrizione del database segnalando la limitazione. Una data di pubblicazione sconosciuta resta tale.

Per iniziare da zero, in alternativa alla migrazione, esegui uv run job-agent init e configura .env, profile/experience.txt, profile/profile.json e facoltativamente profile/preferences.txt nel formato V5.

## Uso quotidiano

    uv run job-agent fetch
    uv run job-agent fetch --eml alert.eml
    uv run job-agent fetch --skip-mail --web --limit 3
    uv run job-agent pending
    uv run job-agent approve 4501359715
    uv run job-agent match 4501359715 4467985442
    uv run job-agent match --category student
    uv run job-agent dashboard --priority high
    uv run job-agent apply 4501359715 4467985442 --letter --refresh
    uv run job-agent verify --all
    uv run job-agent verify 4501359715 --cv
    uv run job-agent verify --file "percorso/lettera.pdf" --letter --company Deloitte
    uv run job-agent status

Per un link singolo usa add URL. Aggiungi --title "Ruolo" --company "Azienda" e --clipboard oppure --text annuncio.txt per compilare una descrizione mancante. Il replay del vecchio benchmark resta disponibile con fetch --replay data/web-results/nome.jsonl per gli ID storici supportati.

run combina fetch e match. Senza ID match valuta tutte le offerte con descrizione recuperata. --web abilita la ricerca OpenAI a pagamento per un massimo di --limit offerte, anche quando il provider di matching è Ollama. --refresh ricalcola le valutazioni assenti o obsolete. --letter genera anche la lettera o la risposta motivazionale. La prima lettera V6 può comportare un costo, le successive usano la cache a parità di input. Senza --letter la nuova versione corrente contiene solo il CV. Il lavoro precedente resta in history.

## Come trovare i documenti

Apri applications, poi la sottocartella azienda e ruolo. current contiene solo i PDF da controllare per l'invio. job contiene descrizione, sintesi e metadati. review contiene checklist e verifiche. internal conserva le fonti e gli altri file generati. Le quattro cartelle puntano alla stessa versione in history. Le versioni storiche importate mantengono i report disponibili al momento della copia. Se mancano report esegui verify --all. Modificare manualmente current cambia anche la corrispondente versione in history.

Solo dopo aver inviato personalmente i PDF correnti, registra l'operazione.

    uv run job-agent submitted 4501359715

Questo comando non apre portali e non invia nulla. Copia i PDF correnti in submitted e registra l'ora di registrazione e le impronte SHA-256. Non attesta che il portale abbia ricevuto i documenti.

## Configurazione e prove

config/settings.toml consente di scegliere provider e model per extraction, matching, cv e letter, con fallback su .env. I prompt in config/prompts sono parte della chiave di cache. Le verifiche NLP sono locali e non garantiscono la correttezza semantica. Il comando doctor controlla la configurazione senza verificare la validità online delle chiavi. Le credenziali rimangono in .env. Evita di condividere archivi contenenti dati personali.

    uv run python -m unittest discover -s tests
    uv build --wheel

Se il resolver locale non riesce a scaricare pacchetti, puoi usare il virtualenv funzionante della V5 dalla directory V6. Per esempio:

    PYTHONPATH=src ../job-agent/.venv/bin/python -m job_agent migrate ../job-agent --dry-run

Sostituisci uv run job-agent con lo stesso prefisso anche per gli altri comandi. Consulta docs/architecture.md per la struttura.
