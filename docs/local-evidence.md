# Verifica locale

Eseguire dalla radice dopo avere scaricato i tre modelli con il benchmark sintetico.
Usare lo stesso ambiente uv con le dipendenze opzionali per i comandi successivi.

```sh
uv run --with 'sentence-transformers>=5.1,<6' --with 'transformers>=4.48,<5' --with sentencepiece python -m job_agent.evaluate_drafts
```

Legge le cartelle internal dei dossier correnti, usa il profilo per le lettere se presente
e scrive data/draft-benchmark.json. Il report contiene dati personali. Non pubblicarlo.
Per ciascuna frase del CV esclusa la lista di competenze, cerca una delle sue fonti
nel gruppo di tutte le righe citate nei dossier. Le fonti sono quelle scelte dal generatore.
Il punteggio misura concordanza, senza annotazioni umane indipendenti. NLI esamina invece
la frase rispetto alle prove citate. Per le lettere usa i passaggi recuperati dal profilo.
La confidenza NLI non è una probabilità calibrata di verità.

In presenza di modelli in cache, il ranking ibrido combina TF-IDF ed embedding,
poi usa il cross-encoder per riordinare i primi tre conservandone la composizione.
Il benchmark sintetico continua a misurare il reranking libero originale.
Se MPS fallisce si prova CPU, quindi si omette la fase indisponibile.
JOB_AGENT_DEVICE=cpu forza CPU. JOB_AGENT_NLP=off disattiva la parte neurale.
La cache in data/cache/embeddings contiene vettori privati. Il percorso del modello
e il testo delle fonti determinano la chiave. Sostituendo pesi nello stesso percorso,
rimuovere la cache obsoleta. Non sono richiesti download automatici dei modelli.

## Prova facoltativa di Ollama

Per un controllo di configurazione senza scaricare o avviare Qwen:

```sh
LLM_PROVIDER=ollama OLLAMA_MODEL=qwen4:35b-a3b uv run job-agent doctor
```

Le impostazioni per singola fase in settings.toml hanno precedenza. Per un test sintetico
con il modello già installato e Ollama locale in esecuzione:

```sh
OLLAMA_URL=http://localhost:11434/api/chat uv run python - <<'PY'
import httpx
from job_agent.providers.ollama import complete
from job_agent.providers.schema import obj, STRING
with httpx.Client(timeout=600,trust_env=False) as client:
    print(complete(client,'Extract the programming language.',obj({'language':STRING}),
                   {'example':'Built a service with Python.'},'qwen4:35b-a3b'))
PY
```

Questa prova non cambia la configurazione delle candidature.
