# Rigenerare candidature esistenti

Dalla radice del progetto eseguire prima l'anteprima.

```sh
uv run python -m job_agent.regenerate
uv run python -m job_agent.regenerate --run --allow-hours
```

Per limitare la selezione, aggiungere gli ID separati da spazi. L'anteprima elenca i dossier
locali prima del matching. Il comando esclude le candidature con cartella submitted e
ricontrolla scadenze e incompatibilità durante la generazione. --allow-hours consente
solo bozze per conflitti di orario riconosciuti. Nessuna ricerca web o invio.
Matching e generazione possono usare API a pagamento. Le versioni precedenti restano
in history. La cache riusa gli input invariati. Controllare i report in review.

## Prove

Le fonti conservano il contesto professionale, accademico o personale quando identificabile.
Teoria e aspirazioni sono individuate tramite espressioni esplicite. Un contesto sconosciuto
resta unspecified. Le regole cercano termini tecnici e qualificatori nel testo citato.
Non interpretano tutte le negazioni o le alternative. Una segnalazione richiede revisione.
Per documentare Git, aggiungere al profilo una frase veritiera sul suo uso concreto.
GitHub Actions da solo non è una prova sufficiente.

## Modelli opzionali

La modalità standard usa TF-IDF e regole locali. Per modelli già presenti sul computer,
usare directory locali affidabili con sentence-transformers. Le tre variabili sono indipendenti.
La prima esecuzione di uv con --with può scaricare dipendenze.

```sh
export JOB_AGENT_EMBED=/absolute/path/to/sentence-transformer
export JOB_AGENT_RERANK=/absolute/path/to/single-score-cross-encoder
export JOB_AGENT_NLI=/absolute/path/to/three-class-nli-cross-encoder
uv run --with sentence-transformers python -m job_agent.regenerate --run
```

EMBED affianca la similarità semantica al ranking lessicale. RERANK riordina i candidati
prima della stesura. NLI deve dichiarare entailment, contradiction e neutral in id2label.
Il verificatore controlla la frase rispetto alle righe vicine del profilo e segnala i casi
incerti o contraddittori. Non decide se inviare. Le frasi di motivazione semplici sono
escluse dalle verifiche fattuali. Per tornare alla modalità standard usare
`unset JOB_AGENT_EMBED JOB_AGENT_RERANK JOB_AGENT_NLI`.
