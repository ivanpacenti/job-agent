from io import BytesIO
def pdf_bytes(markdown,cv=None,*,metrics=None):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    best=None
    for size in (11,10.5,10,9.5):
        buf=BytesIO()
        c=Canvas(buf,pagesize=A4)
        c.setTitle(markdown.splitlines()[0][2:]+' | CV')
        y=800
        section=""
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
            if level==2:
                section=value
            if section=='Education' and not level:
                while pt>10 and c.stringWidth(value,font,pt)>A4[0]-82:
                    pt-=.5
                c.setFont(font,pt)
            if value.startswith('- '):
                value='-  '+value[2:]
            for fragment in simpleSplit(value,font,pt,A4[0]-82):
                if c.stringWidth(fragment,font,pt)>A4[0]-81:
                    y=-1
                    break
                c.drawString(41,y,fragment)
                y-=pt*1.25
            y-=3
        if y>=27:
            use=(800-y)/773
            c.save()
            candidate=(buf.getvalue(),dict(font_pt=size, utilization=round(use,3),
                                           remaining_pt=round(y-27,1)))
            if best is None or (size>=10 and .85<=use<=.95):
                best=candidate
            if use<=.95 or size<=10:
                break
    if best:
        if metrics is not None:
            metrics.update(best[1])
        return best[0]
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
