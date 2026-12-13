import re

def norm(value):
    return ' '.join(re.findall(r'\w+', str(value or '').casefold()))


CLOSED = ('no longer accepting applications','non accetta più candidature','le candidature sono chiuse',
          'modtager ikke længere ansøgninger','job is no longer available','this job has been closed')


def postings(node):
    if isinstance(node, list):
        for item in node:
            yield from postings(item)
    elif isinstance(node, dict):
        types = node.get('@type', [])
        if 'JobPosting' in ([types] if isinstance(types, str) else types):
            yield node
        yield from postings(node.get('@graph', []))
