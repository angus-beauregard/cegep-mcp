import io
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pypdf import PdfWriter

ROOT = Path(__file__).parents[1] / "fixtures"
app = FastAPI()
scenario = {"name": "normal"}


@app.get("/Login/Account/Login", response_class=HTMLResponse)
def login():
    return '<form method="post"><input name="username" placeholder="0000000"><input name="password" type="password"><button>Log In</button></form>'


@app.post("/Login/Account/Login")
async def login_post(request: Request):
    form = await request.form()
    if (
        form.get("username") != "synthetic" or form.get("password") != "synthetic-only"
    ):  # pragma: allowlist secret
        return Response(status_code=401)
    return RedirectResponse("/apps/mfa/login/validate-method/synthetic", status_code=303)


@app.get("/apps/mfa/login/validate-method/synthetic", response_class=HTMLResponse)
def totp():
    return '<form method="post"><input name="code" type="text"><button>Validate</button></form>'


@app.post("/apps/mfa/login/validate-method/synthetic")
async def totp_post(request: Request):
    import pyotp

    form = await request.form()
    if not pyotp.TOTP("JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP").verify(  # pragma: allowlist secret
        str(form.get("code", "")), valid_window=1
    ):
        return Response(status_code=401)
    response = RedirectResponse("/intr/", status_code=303)
    response.set_cookie("synthetic_session", "valid", httponly=True)
    return response


@app.get("/intr/", response_class=HTMLResponse)
def home(request: Request):
    if scenario["name"] == "expired" or request.cookies.get("synthetic_session") != "valid":
        return RedirectResponse("/Login/Account/Login")
    news = (
        '<a class="carte-portail carte-actualite" title="Synthetic news" '
        'href="/intr/webpart.gestion?IdWebPart=00000000-0000-0000-0003-000000000007&amp;mode=one&amp;idNews=1&amp;idProv=2">x</a>'
    )
    return (
        '<a href="/intr/Module/ServicesExterne/Skytech.aspx?IdService=CVIE">Léa</a>'
        '<a href="/intr/Module/ServicesExterne/RedirigeMio.ashx">Mio</a>'
        '<a class="hlkConfig" href="/intr/UI/WebParts/SiteIntra_Actualites/WebPart_2_Liste.aspx?FSA=true">all</a>'
        + news
        + "<script>$.ajax({ url: \"/intr/webpart.ajax?IdWebPart=00000000-0000-0000-0003-000000000008&L=ANG&Ref=1\", type: 'GET' });</script>"
    )


@app.get("/intr/Module/ServicesExterne/Skytech.aspx")
def lea():
    return RedirectResponse("/cvir/doce/Default.aspx")


@app.get("/cvir/doce/Default.aspx", response_class=HTMLResponse)
def courses():
    content = (ROOT / "courses.html").read_text()
    if scenario["name"] == "layout":
        content = content.replace("card-panel-title", "changed-title")
    if scenario["name"] in ("new_document", "hidden_document"):
        content = content.replace("Distributed documents 1", "Distributed documents 2")
    if scenario["name"] == "with_links":
        content = content.replace("Distributed documents 1", "Distributed documents 3")
    return content


@app.get("/cvir/Service.aspx")
def service(Info: str):
    routes = {
        "synthetic-docs": "/cvir/ddle/ListeDocuments.aspx",
        "synthetic-grades": "/cvir/note/ListeEvalCVIR.ovx",
        "synthetic-assignments": "/cvir/dtrv/ListeTravauxEtu.aspx",
    }
    return RedirectResponse(routes[Info])


FAILS = {"left": 0}


@app.get("/cvir/ddle/ListeDocuments.aspx", response_class=HTMLResponse)
def documents():
    if scenario["name"] == "down" or (scenario["name"] == "flaky" and FAILS["left"] > 0):
        FAILS["left"] -= 1
        return HTMLResponse("unavailable", status_code=503)
    text = (ROOT / "documents.html").read_text()
    second = (
        '<tr class="itemDataGrid" id="synthetic-row-2"><td><a class="lblTitreDocumentDansListe" '
        'href="/cvir/ddle/VisualiseDocument.aspx?IDDocCoursDocument=second">Second reading</a>'
        '<span class="date-doc">Jan 2, 2026</span></td></tr>'
    )
    if scenario["name"] == "replaced_document":
        return text.replace("(1 KB)", "(2 KB)")
    if scenario["name"] == "with_links":
        extra = (
            '<tr class="itemDataGridAltern"><td><a class="lblTitreDocumentDansListe" '
            "href=\"javascript:CallPageVisualiseDocument('/cvir/ddle/VisualiseDocument.aspx?"
            "IDDocCoursDocument=link'); ValiderLienDocExterne('https%3a%2f%2fexample.org%2fa%3fb%3d1');"
            '">Web page</a></td></tr>'
            '<tr class="itemDataGrid"><td><a class="lblTitreDocumentDansListe" '
            "href=\"javascript:VisualiserVideo('/cvir/ddle/VisualiseVideo.aspx?"
            "IDDocCoursDocument=video', true);\">Lecture video</a></td></tr>"
        )
        return text.replace("</tbody>", extra + "</tbody>")
    if scenario["name"] == "remove_document":
        start, end = text.index('<tr class="itemDataGrid"'), text.index("</tr>") + 5
        return text[:start] + second + text[end:]
    if scenario["name"] == "empty_documents":
        start, end = text.index('<tr class="itemDataGrid"'), text.index("</tr>") + 5
        return text[:start] + text[end:]
    if scenario["name"] == "new_document":
        text = text.replace("</tbody>", second + "</tbody>")
    # hidden_document: the landing page counts 2 but the listing only shows 1.
    return text


@app.get("/cvir/note/ListeEvalCVIR.ovx", response_class=HTMLResponse)
def grades():
    text = (ROOT / "grades.html").read_text()
    return text.replace("18/20", "19/20") if scenario["name"] == "new_grade" else text


@app.get("/cvir/dtrv/ListeTravauxEtu.aspx", response_class=HTMLResponse)
def evaluations():
    return (ROOT / "evaluations.html").read_text()


@app.get("/cvir/dtrv/DepotTravail.aspx", response_class=HTMLResponse)
def instructions():
    return '<span id="lblEnonce">Synthetic instructions. Never submit this automatically.</span><form method="post" action="/send"><button>Send</button></form>'


@app.get("/cvir/ddle/VisualiseVideo.aspx", response_class=HTMLResponse)
def video():
    return '<iframe src="https://www.youtube.com/embed/abc123_-X"></iframe>'


@app.get("/cvir/ddle/VisualiseDocument.aspx")
def pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    if scenario["name"] == "replaced_document":
        writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    return Response(
        output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="synthetic.pdf"'},
    )


NEWS_ITEM = (
    '<a class="carte-portail carte-actualite" title="Synthetic news" '
    'href="/intr/webpart.gestion?IdWebPart=00000000-0000-0000-0003-000000000007&amp;mode=one&amp;idNews=1&amp;idProv=2">x</a>'
)


@app.get("/intr/UI/WebParts/SiteIntra_Actualites/WebPart_2_Liste.aspx", response_class=HTMLResponse)
def news_list():
    return NEWS_ITEM


@app.get("/intr/webpart.gestion", response_class=HTMLResponse)
def news_detail():
    return (
        '<div class="nouvelle"><h1 class="titre">Synthetic news</h1>'
        '<div class="description">Body text <a href="https://example.org/x">link</a></div></div>'
    )


@app.get("/intr/webpart.ajax", response_class=HTMLResponse)
def whats_new():
    return (
        '<a class="carte-portail carte-QDN" data-type-service="MIO" title="Access your Mio">'
        '<div class="carte-portail-titre">3 new Mio</div></a>'
        '<a class="carte-portail carte-QDN" data-type-service="cvir_docu" title="View them now">'
        '<div class="carte-portail-titre">1 new documents from your teachers</div></a>'
    )


@app.get("/cvir/clre/default.aspx", response_class=HTMLResponse)
def class_calendar(mois: int = 11):
    month = {10: "October", 11: "November", 12: "December"}.get(mois, "January")
    event = ""
    if mois == 11 and scenario["name"] != "event_removed":
        event = (
            '<td class="TexteDansCelluleMois"><div class="divToolTip"><div>Class:101-ABC-05 sect. 00001<br/>'
            '<span style="font-weight:bold">Assessment</span><br/>Midterm<br/>Weight 20%<br/><br/>'
            'Date November 20, 2026<br/></div></div><span><a class="LienModifEvenement" '
            'href="/cvir/Service.aspx?IDEval=555&amp;Info=x">Midterm</a></span></td>'
        )
        if scenario["name"] == "new_event":
            event += event.replace("555", "556").replace("Midterm", "Quiz")
    return (
        f'<table><tr><td id="uCalendrierUnMois_tdLienMoisPrec"><a class="LienMoisPrecSuiv" '
        f'href="default.aspx?mode=mois&amp;annee=2026&amp;mois={mois - 1}&amp;jour=1&amp;cal=classe">prev</a></td>'
        f'<td class="NomMois"> {month} 2026 </td>'
        f'<td id="uCalendrierUnMois_tdLienMoisSuiv"><a class="LienMoisPrecSuiv" '
        f'href="default.aspx?mode=mois&amp;annee=2026&amp;mois={mois + 1}&amp;jour=1&amp;cal=classe">next</a></td></tr>'
        f"<tr>{event}</tr></table>"
    )


MIO = "/WebApplication/Module.MIOE"
MESSAGES = {
    "inbox": [f"11111111-0000-0000-0000-00000000000{n}" for n in range(1, 6)],
    "sent": ["22222222-0000-0000-0000-000000000001", "11111111-0000-0000-0000-000000000002"],
}


@app.get("/intr/Module/ServicesExterne/RedirigeMio.ashx")
def mio_redirect():
    return RedirectResponse(f"{MIO}/Default.aspx")


@app.get(f"{MIO}/Default.aspx", response_class=HTMLResponse)
def mio_root():
    return (
        '<frameset rows="10%,*"><frame name="frHaut" src="about:blank"/>'
        f'<frame name="frMilieu" src="{MIO}/Commun/Message/MioListeDetailFrameset.aspx"/></frameset>'
    )


@app.get(f"{MIO}/Commun/Message/MioListeDetailFrameset.aspx", response_class=HTMLResponse)
def mio_frameset():
    return (
        '<frameset rows="50%,50%"><frame name="FrListeHaut" '
        f'src="{MIO}/Commun/Message/MioListe.aspx?NomCategorie=SEARCH_FOLDER_MioRecu&amp;C=X&amp;E=X&amp;L=X"/>'
        '<frame name="FrListeBas" src="about:blank"/></frameset>'
    )


def _mio_page(folder: str, page_number: int) -> str:
    ids = MESSAGES.get(folder, [])
    per_page = 2
    chunk = ids[page_number * per_page : (page_number + 1) * per_page]
    rows = "".join(
        f'<tr class="norm{" newmsg" if n == 0 else ""}" data-ismioenvoi="{int(folder == "sent")}" id="tr{n + 1}">'
        f'<td><div data-message="{m}"></div></td><td class="name"><span class="msgUser">Teacher {n}</span></td>'
        f'<td class="lsTdTitle"><div><em>Subject {m[-1]}</em> preview</div></td>'
        f'<td class="fileSize">{"1 Kb" if m.endswith("1") else ""}{"PieceJointe" if m.endswith("1") else ""}</td>'
        f'<td class="date">2026-11-2{n} at 10:00</td></tr>'
        for n, m in enumerate(chunk)
    )
    pages = max(1, -(-len(ids) // per_page))
    nxt = (
        f"<a href=\"javascript:__doPostBack('ctl00$cntFormulaire$btnChangerPage','{page_number + 1}')\">&gt;</a>"
        if page_number + 1 < pages
        else ""
    )
    pager = nxt + "".join(
        f"<a href=\"javascript:__doPostBack('ctl00$cntFormulaire$btnChangerPage','{p}')\">{p + 1}</a>"
        for p in range(max(1, -(-len(ids) // per_page)))
    )
    return (
        '<form name="aspnetForm" method="post"><input type="hidden" name="__EVENTTARGET" value=""/>'
        '<input type="hidden" name="__EVENTARGUMENT" value=""/>'
        '<input type="hidden" name="ctl00$cntFormulaire$hidIDDeleteID" value=""/>'
        f'<table id="lstMIO">{rows}</table>{pager}</form>'
        "<script>function __doPostBack(t,a){var f=document.forms[0];f.__EVENTTARGET.value=t;"
        "f.__EVENTARGUMENT.value=a;f.submit();}</script>"
    )


@app.api_route(
    f"{MIO}/Commun/Message/MioListe.aspx", methods=["GET", "POST"], response_class=HTMLResponse
)
async def mio_list(request: Request, NomCategorie: str = "SEARCH_FOLDER_MioRecu"):
    folder = {"SEARCH_FOLDER_MioRecu": "inbox", "SEARCH_FOLDER_MioEnvoye": "sent"}.get(
        NomCategorie, "other"
    )
    number = 0
    if request.method == "POST":
        form = await request.form()
        number = int(str(form.get("__EVENTARGUMENT", "0")))
    return _mio_page(folder, number)


@app.get(f"{MIO}/Commun/Message/MioDetail.aspx", response_class=HTMLResponse)
def mio_detail(m: str = "", c: str = ""):
    attachment = ""
    if m.endswith("1"):
        attachment = f'<a href="{MIO}/Commun/Message/ReadAttachement.ashx?IdMessage={m}&amp;IdAttachement=att-{m[-12:]}">notes.pdf</a>'
    return (
        f'<div class="cDe">Teacher</div><div class="cA">Me</div><div class="cDate">2026-11-20</div>'
        f'<div class="cSujet">Subject</div><div class="cBody">Body of {m}</div><div class="cAttach">{attachment}</div>'
    )


@app.get(f"{MIO}/Commun/Message/ReadAttachement.ashx")
def mio_attachment(IdMessage: str, IdAttachement: str):
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    return Response(
        output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="notes.pdf"'},
    )
