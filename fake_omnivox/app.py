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
    return '<a href="/intr/Module/ServicesExterne/Skytech.aspx?IdService=CVIE">Léa</a><a href="/intr/Module/ServicesExterne/RedirigeMio.ashx">Mio</a>'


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


@app.get("/cvir/ddle/ListeDocuments.aspx", response_class=HTMLResponse)
def documents():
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
