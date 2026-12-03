# Portal map

This inventory contains route templates only. Runtime SID, Info and MFA challenge
parameters must never enter fixtures, logs, tool results, or documentation.

- Main origin: https://johnabbott.omnivox.ca
- Login: /Login/Account/Login; student ID, password; authenticator challenge
  under /apps/mfa/login/validate-method/. Challenge accepts generated TOTP.
- Home: /intr/; Latest News, What's new, Events. Communities and other service
  menu entries are excluded.
- Léa bridge: /intr/Module/ServicesExterne/Skytech.aspx with IdService=CVIE.
  Do not allow other services at this same route.
- Léa origin: https://johnabbott-lea.omnivox.ca
- Léa course overview: /cvir/doce/Default.aspx. Cards link documents, assignments,
  grades and events. /cvir/Service.aspx multiplexes read AND write actions with
  opaque Info parameters; a path-only allow-list is insufficient.
- Documents: /cvir/ddle/ListeDocuments.aspx. Titles use
  a.lblTitreDocumentDansListe. /cvir/ddle/VisualiseDocument.aspx with
  IDDocCoursDocument returns PDF directly for the observed sample, opening a
  child tab. Content requires the authenticated browser session.
- MIO bridge: /intr/Module/ServicesExterne/RedirigeMio.ashx.
- MIO root: /WebApplication/Module.MIOE/Default.aspx. Frames frHaut,
  frGauche, frMilieu; frMilieu nests FrListeHaut and FrListeBas.
- Inbox: Commun/Message/MioListe.aspx; table #lstMIO, rows tr.norm,
  unread class newmsg; .name, .lsTdTitle, .date. 50 visible rows initially.
- Message: Commun/Message/MioDetail.aspx; .cDe, .cA, .cDate, .cSujet, .cBody.
  Composer, Delete, categorization, flags and settings are prohibited.

Findings 2026-11-24 (live, read-only):
- Léa entry is a redirect chain: Skytech.aspx -> /cvir/Service.aspx (no Info) ->
  /cvir/InitialiseLea.ovx -> /cvir/Service.aspx -> /cvir/doce/Default.aspx. The guard
  accepts those hops only as redirect targets of an approved navigation.
- Landing cards print the portal's own checksums: "Distributed documents N" and
  "Assignment instructions N" per course; the grades card prints "Your current grade
  earned/possible" (weighted points). Selectors file `counts:` holds the patterns.
- Document listing: rows alternate classes itemDataGrid / itemDataGridAltern; the title
  anchor a.lblTitreDocumentDansListe is the unit (163 anchors = 163 landing total).
  Three kinds: file (VisualiseDocument.aspx), external link (javascript with
  ValiderLienDocExterne(<url-encoded target>)), video (VisualiserVideo, VisualiseVideo.aspx).
  Group = enclosing tbody id; "[PLAN_COURS]" is the course outline. Each row lists the
  original filename and size, a "since <date>", a description, and an unseen star.
- Assignments with none: the page says "No assignment is available for the class selected"
  instead of a table.
- Categories can drop lowest results; nominal weights then do not sum to the landing total.
- The mobile app counted 160 documents; the web landing and listings count 163.
- Static scripts must not be fetched in parallel through route.fetch (it stalls); the guard
  caps concurrent fetches at 2.

Findings 2026-11-24 (M4, live read-only):
- News: home cards a.carte-actualite with detail pages /intr/webpart.gestion?mode=one&idNews=;
  the "Display all" list gives 20. What's new is a plain GET to /intr/webpart.ajax (its URL
  is in the home page script); one card per service with the portal's own count in its text.
  Both web-part ids are product-wide constants allow-listed in the guard.
- Class calendar: /cvir/clre/default.aspx, GET month links; events are tooltip cells
  (type, title, weight, date, evaluation id). The add-event routes are never visited.
- MIO: folders are GET lists via NomCategorie (MioRecu, MioEnvoye, Brouillon, MioSupprimer;
  Categorise/Drapeau are views). Paging is an ASP.NET postback on the list frame; the only
  POST the guard allows is that page change. Details are GET MioDetail.aspx?m=<id>. The
  row id attribute (tr1...) is a position; the message id is data-message. Attachments are
  GET ReadAttachement.ashx. A message can sit in two folders (sent and inbox).
- Sessions expire after roughly two hours; stored-credentials mode re-logs in once.

- The code page has an unchecked "I use a trusted device" box (seen live 2026-11-26). The login
  ticks it (the code request carries `saveDevice: true`) and keeps long-lived cookies; a
  password-only sign-in with those cookies then reached the home page.
- Notice emails: with a fresh browser each time, the owner got a "Connect from a new device"
  notice about every 3 hours (53 between 2026-11-24 and 2026-12-01, last labelled "Linux
  HeadlessChrome"). None arrived from 2026-12-01 20:49 UTC to 2026-12-03 00:07 UTC while the
  scheduler kept refreshing.
- Unexplained: during rapid repeated test sign-ins on one machine, a code was asked for again
  with the same stored cookies. A rotating trust token (lost by a test that did not save it) is
  a guess, not verified.

Still to measure: pagination, attachments, semester selector, grades/evaluations
field layout, news details, calendar, standalone headless behavior, trusted-session
lifetime. Viewing may mark content read; owner explicitly accepts this.
