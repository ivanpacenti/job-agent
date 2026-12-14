"""Generate local application drafts. Never submits."""
import argparse
from job_agent.generation.dossier import folder_for,dossier,audits
from pathlib import Path
from datetime import datetime,date
import json
import httpx
from job_agent.persistence.reviews import cached
from job_agent.generation.cv import generate
from job_agent.matching.analyzer import category,review


from job_agent.generation.letter import write_letter
from job_agent.persistence.archive import publish
def prepare(db,ident,cv,prefs,contact,output,letter=False,refresh=False,*,schedule_draft=False,fresh=False):
    if not ident.isdigit():
        raise ValueError('ID non valido')
    j=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
    if not j or j['fetch_status']!='retrieved':
        raise ValueError('Annuncio assente o non disponibile')
    v=cached(db,j,cv,prefs)
    if not v and refresh:
        print(ident,'Valutazione mancante o non aggiornata. Avvio matching.')
        with httpx.Client(trust_env=False,timeout=120) as client:
            v,_=review(db,client,j,category(j['title'],j['description']),cv,prefs)
    if not v:
        count=db.execute('SELECT count(*) FROM reviews WHERE job_id=?',(ident,)).fetchone()[0]
        raise ValueError(f'Valutazioni salvate: {count}. Nessuna valida per gli input correnti. Aggiungi --refresh oppure esegui:\nuv run job-agent match {ident}')
    if v['deadline_iso'] and v['deadline_iso']<date.today().isoformat():
        raise ValueError('Scadenza superata')
    if schedule_draft:
        from job_agent.shortlist import schedule_only
        if not schedule_only(v):
            raise ValueError('Conflitto non limitato all’orario')
        v = dict(v, flags=[*v['flags'], 'Solo bozza: orario incompatibile da discutere'])
    if v['eligibility']=='incompatibile' or (v['logistics']=='incompatibile' and not schedule_draft):
        raise ValueError('Vincolo incompatibile. '+ ' '.join(v['flags']))
    folder=folder_for(output/".staging",j,datetime.now().astimezone())
    md,pdf=generate(cv,j,v,contact,folder,fresh=fresh)
    (folder/'CV.md').write_text(md)
    (folder/'CV.pdf').write_bytes(pdf)
    dossier(folder,j,v,datetime.now().astimezone())
    audits(folder,cv,j)
    items=['Controllare date, contatti e requisiti','Verificare sede e disponibilità',*v['flags'],*v['checklist']]
    (folder/'Checklist.md').write_text(f"# {j['company']} | {j['title']}\n\n{j['source_url']}\n\n"+
        '\n'.join('- [ ] '+item for item in items)+'\n')

    if letter:
        name=write_letter(items,j,md,cv,folder,fresh=fresh)
        from job_agent.verification.letter import verify
        verify(folder/(name+'.txt'),cv,j['company'],j['description'])
    return publish(output,folder,dict(j),cv,v)
