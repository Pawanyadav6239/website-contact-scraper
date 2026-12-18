"""Write results as Excel (3 sheets), CSV or JSON."""
import csv
import json

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

NEW_COLUMNS = ["Website Used", "Website Source", "Best Email", "Email Score", "Email Type",
               "Other Emails", "Best Phone", "Phone Type", "Phone Score", "Other Phones",
               "WhatsApp", "LinkedIn", "Facebook", "Instagram", "X / Twitter", "YouTube",
               "Address", "Website Status", "Method", "Pages Scanned", "Overall Status"]
STATUS_FILL = {"Verified": "C6EFCE", "Partial": "FFEB9C", "Not found": "FFC7CE"}
HEADER_FILL = "1F4E78"


def overall_status(res):
    em, ph = res.get("emails") or [], res.get("phones") or []
    good_email = em and em[0]["score"] >= 60
    good_phone = ph and ph[0]["score"] >= 50
    if good_email and good_phone:
        return "Verified"
    if em or ph:
        return "Partial"
    return "Not found"


def build_records(header, rows, sites, site_sources, results):
    """One flat dict per input row, plus one row per contact for the long sheet."""
    companies, contacts = [], []
    for row, site, source in zip(rows, sites, site_sources):
        res = results.get(site) or {}
        em, ph, so = res.get("emails") or [], res.get("phones") or [], res.get("socials") or {}
        wa = next((p["display"] for p in ph if p.get("whatsapp")), "")
        rec = dict(zip(header, row))
        rec.update({
            "Website Used": site or "", "Website Source": source,
            "Best Email": em[0]["email"] if em else "",
            "Email Score": em[0]["score"] if em else "",
            "Email Type": f'{em[0]["type"]} / {em[0]["kind"]}' if em else "",
            "Other Emails": ", ".join(e["email"] for e in em[1:6]),
            "Best Phone": ph[0]["display"] if ph else "",
            "Phone Type": ph[0]["type"] if ph else "",
            "Phone Score": ph[0]["score"] if ph else "",
            "Other Phones": ", ".join(p["display"] for p in ph[1:6]),
            "WhatsApp": wa,
            "LinkedIn": so.get("linkedin", ""), "Facebook": so.get("facebook", ""),
            "Instagram": so.get("instagram", ""), "X / Twitter": so.get("x", ""),
            "YouTube": so.get("youtube", ""),
            "Address": res.get("address") or "",
            "Website Status": res.get("status") or ("No website" if not site else "Not scraped"),
            "Method": res.get("method", ""),
            "Pages Scanned": len(res.get("pages") or []),
            "Overall Status": overall_status(res),
        })
        companies.append(rec)
        name = row[0] if row else ""
        for e in em:
            contacts.append({"Company": name, "Website": site, "Type": "Email",
                             "Value": e["email"], "Score": e["score"],
                             "Details": f'{e["type"]} / {e["kind"]}'
                                        + (f' / SMTP: {e["smtp"]}' if e.get("smtp") else ""),
                             "Found Via": ", ".join(e["sources"]), "Pages": e["pages"]})
        for p in ph:
            contacts.append({"Company": name, "Website": site, "Type": "Phone",
                             "Value": p["display"], "Score": p["score"],
                             "Details": p["type"] + (" / WhatsApp" if p.get("whatsapp") else ""),
                             "Found Via": ", ".join(p["sources"]), "Pages": p["pages"]})
    return companies, contacts


def _style_header(ws):
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions


def _sheet(wb, title, records, widths=None, first=False):
    ws = wb.active if first else wb.create_sheet(title)
    ws.title = title
    cols = list(records[0].keys()) if records else []
    ws.append(cols)
    for r in records:
        ws.append([r.get(c, "") for c in cols])
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(c, 20)
    if cols:
        _style_header(ws)
    return ws, cols


def write_xlsx(companies, contacts, path):
    wb = openpyxl.Workbook()
    ws, cols = _sheet(wb, "Companies", companies, first=True,
                      widths={"Best Email": 32, "Other Emails": 40, "Address": 40,
                              "LinkedIn": 34, "Website Used": 28})
    if companies:
        sc = cols.index("Overall Status") + 1
        for r in range(2, ws.max_row + 1):
            cell = ws.cell(r, sc)
            cell.fill = PatternFill("solid", fgColor=STATUS_FILL.get(cell.value, "FFFFFF"))
    _sheet(wb, "All Contacts", contacts,
           widths={"Company": 34, "Value": 34, "Details": 34, "Found Via": 30, "Website": 28})

    s = wb.create_sheet("Summary")
    total = len(companies)
    counts = {k: sum(1 for c in companies if c["Overall Status"] == k) for k in STATUS_FILL}
    with_email = sum(1 for c in companies if c["Best Email"])
    with_phone = sum(1 for c in companies if c["Best Phone"])
    with_social = sum(1 for c in companies if c["LinkedIn"] or c["Facebook"] or c["Instagram"])
    found_sites = sum(1 for c in companies if c["Website Source"] == "Found by search")
    lines = [("Metric", "Value"), ("Companies", total)]
    lines += [(k, f"{v} ({v * 100 // max(total, 1)}%)") for k, v in counts.items()]
    lines += [("With an email", with_email), ("With a phone", with_phone),
              ("With a social profile", with_social),
              ("Websites found by search", found_sites), ("Contacts in 'All Contacts'", len(contacts)),
              ("", ""), ("Status", "Meaning"),
              ("Verified", "Email scored 60+ AND phone scored 50+"),
              ("Partial", "Some contact found, but not both at that confidence"),
              ("Not found", "Site down, blocked, or no contacts published"),
              ("", ""), ("Score (0-100)", "How it's built"),
              ("Email", "Company domain +30, mailto/structured data +15, on a contact page +10, "
                        "export/sales address +10, SMTP-confirmed +15, free mail -5, HR/jobs -10"),
              ("Phone", "tel: link/structured data +20, contact page +15, on several pages +10, "
                        "WhatsApp +10, only in body text -10"),
              ("Email check", "Every email's domain has a mail server (MX). With --smtp-verify the "
                              "mailbox itself is asked too.")]
    for line in lines:
        s.append(list(line))
    for cell in s[1]:
        cell.font = Font(bold=True)
    s.column_dimensions["A"].width = 28
    s.column_dimensions["B"].width = 100
    wb.save(path)
    return counts


def write_csv(companies, path):
    if not companies:
        open(path, "w").close()
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(companies[0].keys()))
        w.writeheader()
        w.writerows(companies)


def write_json(companies, contacts, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"companies": companies, "contacts": contacts}, f, ensure_ascii=False,
                  indent=2, default=str)
