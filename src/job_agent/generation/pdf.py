from io import BytesIO
def pdf_bytes(markdown,cv=None):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    for size in (11,10.5,10,9.5):
        buf=BytesIO()
        c=Canvas(buf,pagesize=A4)
        c.setTitle(markdown.splitlines()[0][2:]+' | CV')
        y=800
        for line in markdown.splitlines():
            if not line:
                continue
            level=len(line)-len(line.lstrip('#'))
            font='Helvetica-Bold' if level else 'Helvetica'
            pt=[size,23,size+1,size][level]
            y-=[0,0,9,3][level]
            c.setFillColor('#006B70' if level==2 else '#172F42')
            c.setFont(font,pt)
            value=line[level:].strip()
            if value.startswith('- '):
                value='•  '+value[2:]
            for fragment in simpleSplit(value,font,pt,A4[0]-82):
                c.drawString(41,y,fragment)
                y-=pt*1.25
            y-=3
        if y>=27:
            c.save()
            return buf.getvalue()
    raise OverflowError('CV troppo lungo')


def letter_pdf(content):
    from io import BytesIO
    from xml.sax.saxutils import escape
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.pagesizes import A4
    buf=BytesIO()
    style=getSampleStyleSheet()['BodyText']
    style.fontSize=11
    style.leading=16
    flow=[]
    for block in content.split('\n\n'):
        flow.extend([Paragraph(escape(block).replace('\n','<br/>'),style),Spacer(1,10)])
    SimpleDocTemplate(buf,pagesize=A4).build(flow)
    return buf.getvalue()
