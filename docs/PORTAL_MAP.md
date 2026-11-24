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

Still to measure: pagination, attachments, semester selector, grades/evaluations
field layout, news details, calendar, standalone headless behavior, trusted-session
lifetime. Viewing may mark content read; owner explicitly accepts this.
