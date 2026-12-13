STRING = {'type':'string'}


def obj(fields):
    return {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}


def choices(values):
    return dict(STRING, enum=values)


def array(items):
    return {'type':'array','items':items}


def validate(value, schema):
    kind = schema['type']
    if kind == 'object':
        if not isinstance(value, dict) or set(value) != set(schema['properties']):
            raise ValueError('Struttura JSON incompleta')
        for k, field in schema['properties'].items():
            validate(value[k], field)
    elif kind == 'array':
        if not isinstance(value, list):
            raise ValueError('Lista attesa')
        for item in value:
            validate(item, schema['items'])
    elif kind == "integer":
        if type(value) is not int:
            raise ValueError("Indice prova non valido")
    elif not isinstance(value,str) or ('enum' in schema and value not in schema['enum']):
        raise ValueError('Valore JSON non valido')
