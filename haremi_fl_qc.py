import os
import re
import json
import zipfile
import subprocess
import fitz  # PyMuPDF
import pandas as pd
from bs4 import BeautifulSoup
import webcolors

def parse_color(color_str):
    color_str = color_str.strip().lower()
    try:
        if color_str.startswith("#"):
            return webcolors.hex_to_rgb(color_str)
        elif color_str.startswith("rgb"):
            nums = [int(x) for x in re.findall(r'\d+', color_str)[:3]]
            return tuple(nums)
        else:
            return webcolors.name_to_rgb(color_str)
    except Exception:
        return None

def relative_luminance(rgb):
    r, g, b = [x / 255.0 for x in rgb]
    r = r / 12.92 if r <= 0.03928 else ((r + 0.055) / 1.055) ** 2.4
    g = g / 12.92 if g <= 0.03928 else ((g + 0.055) / 1.055) ** 2.4
    b = b / 12.92 if b <= 0.03928 else ((b + 0.055) / 1.055) ** 2.4
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast_ratio(rgb1, rgb2):
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

def run_full_qc(pdf_path, epub_path, epubcheck_jar, excel_out_path, work_dir):
    issues = []

    def log(category, location, expected, actual, status="FAIL", remarks=""):
        issues.append({
            "Category": category,
            "Page / File": location,
            "Expected (Input PDF / Standard)": expected,
            "Actual (Output EPUB)": actual,
            "Status": status,
            "Remarks": remarks
        })

    pdf_doc = fitz.open(pdf_path)

    with zipfile.ZipFile(epub_path, "r") as epub_zip:
        container_soup = BeautifulSoup(epub_zip.read("META-INF/container.xml"), "xml")
        opf_path = container_soup.find("rootfile")["full-path"]
        opf_dir = os.path.dirname(opf_path)
        opf_soup = BeautifulSoup(epub_zip.read(opf_path), "xml")

        manifest = {item["id"]: item["href"] for item in opf_soup.find_all("item")}
        spine_files = [manifest[ref["idref"]] for ref in opf_soup.find_all("itemref") if ref["idref"] in manifest]

        # 1. METADATA
        pdf_meta = pdf_doc.metadata
        epub_title = opf_soup.find("dc:title").text.strip() if opf_soup.find("dc:title") else "Missing"
        epub_author = opf_soup.find("dc:creator").text.strip() if opf_soup.find("dc:creator") else "Missing"
        epub_lang = opf_soup.find("dc:language").text.strip() if opf_soup.find("dc:language") else "Missing"

        epub_isbn = "Missing"
        for ident in opf_soup.find_all("dc:identifier"):
            val = re.sub(r'[^0-9X]', '', ident.text.upper())
            if len(val) in [10, 13]:
                epub_isbn = val
                break

        front_text = "".join([pdf_doc[i].get_text() for i in range(min(5, len(pdf_doc)))])
        isbn_m = re.search(r'(?:ISBN(?:-1[03])?:?\s*)?((?:97[89][- ]?)?[0-9]{1,5}[- ]?[0-9]+[- ]?[0-9]+[- ]?[0-9X])', front_text)
        pdf_isbn = re.sub(r'[^0-9X]', '', isbn_m.group(1)) if isbn_m else "Not in PDF text"

        if pdf_isbn != "Not in PDF text" and pdf_isbn != epub_isbn:
            log("Metadata - ISBN", "content.opf", pdf_isbn, epub_isbn, "FAIL", "ISBN mismatch")
        elif epub_isbn == "Missing":
            log("Metadata - ISBN", "content.opf", pdf_isbn, epub_isbn, "FAIL", "ISBN missing")

        pdf_title = pdf_meta.get("title", "").strip()
        if pdf_title and pdf_title.lower() != epub_title.lower():
            log("Metadata - Title", "content.opf", pdf_title, epub_title, "CHECK", "Title differs from PDF metadata")

        pdf_author = pdf_meta.get("author", "").strip()
        if pdf_author and pdf_author.lower() != epub_author.lower():
            log("Metadata - Author", "content.opf", pdf_author, epub_author, "CHECK", "Author differs from PDF metadata")

        if epub_lang == "Missing" or len(epub_lang) < 2:
            log("Metadata - Language", "content.opf", "ISO Code (e.g., en)", epub_lang, "FAIL", "Invalid language")

        # 2. PAGINATION
        if len(pdf_doc) != len(spine_files):
            log("Pagination - Count", "Spine", f"{len(pdf_doc)} Pages", f"{len(spine_files)} XHTMLs", "FAIL", "Page count mismatch")

        for idx in range(min(len(pdf_doc), len(spine_files))):
            pdf_words = re.findall(r'\w+', pdf_doc[idx].get_text().lower())
            xhtml_path = os.path.normpath(os.path.join(opf_dir, spine_files[idx])).replace("\\", "/")
            soup = BeautifulSoup(epub_zip.read(xhtml_path).decode("utf-8", errors="ignore"), "html.parser")
            epub_words = re.findall(r'\w+', soup.get_text().lower())

            if len(pdf_words) > 0:
                diff = abs(len(pdf_words) - len(epub_words)) / len(pdf_words)
                if diff > 0.15:
                    log("Pagination - Content", f"Page {idx+1} ({spine_files[idx]})", f"~{len(pdf_words)} words", f"~{len(epub_words)} words", "FAIL", f"{int(diff*100)}% content difference")

        # 3. TOC
        pdf_toc = pdf_doc.get_toc()
        nav_item = opf_soup.find("item", {"properties": re.compile(r'\bnav\b')})
        if not nav_item:
            log("TOC - Missing", "content.opf", "nav.xhtml", "Missing", "FAIL", "No nav document")
        else:
            nav_path = os.path.normpath(os.path.join(opf_dir, nav_item["href"])).replace("\\", "/")
            nav_soup = BeautifulSoup(epub_zip.read(nav_path).decode("utf-8"), "html.parser")
            toc_nav = nav_soup.find("nav", {"epub:type": "toc"}) or nav_soup.find("nav")
            links = toc_nav.find_all("a") if toc_nav else []

            if len(pdf_toc) != len(links):
                log("TOC - Count", nav_path, f"{len(pdf_toc)} bookmarks", f"{len(links)} TOC links", "CHECK", "TOC count differs")

            for i, link in enumerate(links):
                title = link.get_text(strip=True)
                href = link.get("href", "")
                t_file, _, t_id = href.partition("#")
                full_t = os.path.normpath(os.path.join(os.path.dirname(nav_path), t_file)).replace("\\", "/")

                if full_t not in epub_zip.namelist():
                    log("TOC - Broken Link", title, "Valid file", href, "FAIL", "Target XHTML missing")
                    continue

                t_soup = BeautifulSoup(epub_zip.read(full_t).decode("utf-8"), "html.parser")
                if t_id and not t_soup.find(id=t_id):
                    log("TOC - Broken Anchor", title, f"#{t_id}", "Missing ID", "FAIL", "Anchor ID not found")

                if i < len(pdf_toc):
                    exp_title, exp_page = pdf_toc[i][1].strip(), pdf_toc[i][2]
                    if exp_title.lower() != title.lower():
                        log("TOC - Label", f"Item {i+1}", exp_title, title, "FAIL", "TOC text mismatch")
                    rel_t = os.path.relpath(full_t, opf_dir).replace("\\", "/")
                    if rel_t in spine_files:
                        act_page = spine_files.index(rel_t) + 1
                        if act_page != exp_page:
                            log("TOC - Page Link", title, f"Page {exp_page}", f"Page {act_page}", "FAIL", "Links to wrong page")

        # 4. WCAG 2.1 CONTRAST & 5. NVDA WORD-BY-WORD
        css_rules = {}
        for f in epub_zip.namelist():
            if f.endswith(".css"):
                blocks = re.findall(r'([^{]+)\{([^}]+)\}', epub_zip.read(f).decode("utf-8", errors="ignore"))
                for sel, body in blocks:
                    fg = re.search(r'(?<!background-)color\s*:\s*([^;]+)', body)
                    bg = re.search(r'background-color\s*:\s*([^;]+)', body)
                    css_rules[sel.strip()] = {
                        "fg": parse_color(fg.group(1)) if fg else None,
                        "bg": parse_color(bg.group(1)) if bg else None
                    }

        for idx, sp in enumerate(spine_files):
            x_path = os.path.normpath(os.path.join(opf_dir, sp)).replace("\\", "/")
            raw_html = epub_zip.read(x_path).decode("utf-8", errors="ignore")
            soup = BeautifulSoup(raw_html, "html.parser")

            # NVDA Merged Words Check
            for w1, w2 in re.findall(r'>([A-Za-z0-9]+)</(?:span|div)><(?:span|div)[^>]*>([A-Za-z0-9]+)<', raw_html):
                log("NVDA - Merged Words", f"Page {idx+1} ({sp})", f"{w1} {w2}", f"{w1}{w2}", "FAIL", "Missing space between tags; NVDA merges words")

            # Image Alt Check
            for img in soup.find_all("img"):
                if not img.has_attr("alt"):
                    log("NVDA - Image Alt", f"Page {idx+1} ({sp})", "alt attribute", "Missing", "FAIL", f"Image {img.get('src')} has no alt")

            # Contrast Check
            for tag in soup.find_all(string=True):
                if not tag.strip() or tag.parent.name in ["style", "script", "title"]:
                    continue
                parent = tag.parent
                fg_rgb, bg_rgb = None, (255, 255, 255)
                style = parent.get("style", "")
                fg_m = re.search(r'(?<!background-)color\s*:\s*([^;]+)', style)
                bg_m = re.search(r'background-color\s*:\s*([^;]+)', style)
                if fg_m: fg_rgb = parse_color(fg_m.group(1))
                if bg_m: bg_rgb = parse_color(bg_m.group(1)) or bg_rgb

                if not fg_rgb and parent.get("class"):
                    for cls in parent.get("class"):
                        rule = css_rules.get(f".{cls}")
                        if rule:
                            if rule["fg"]: fg_rgb = rule["fg"]
                            if rule["bg"]: bg_rgb = rule["bg"]

                if fg_rgb and bg_rgb:
                    ratio = contrast_ratio(fg_rgb, bg_rgb)
                    if ratio < 4.5:
                        log("WCAG 2.1 Contrast", f"Page {idx+1} ({sp})", ">= 4.5:1", f"{ratio:.2f}:1", "FAIL", f"Low contrast on '{tag.strip()[:25]}'")

    # 6. EPUBCHECK 5.3.0
    if os.path.exists(epubcheck_jar):
        ec_json = os.path.join(work_dir, "epubcheck.json")
        subprocess.run(["java", "-jar", epubcheck_jar, epub_path, "--json", ec_json], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if os.path.exists(ec_json):
            with open(ec_json, "r", encoding="utf-8") as f:
                for msg in json.load(f).get("messages", []):
                    sev = msg.get("severity", "ERROR")
                    if sev in ["FATAL", "ERROR", "WARNING"]:
                        loc = msg.get("locations", [{}])[0]
                        log(f"EPUBCheck ({sev})", f"{loc.get('path','')} L:{loc.get('line','-')}", "Valid EPUB", msg.get("ID", ""), sev, msg.get("message", ""))

    # 7. DAISY ACE
    ace_dir = os.path.join(work_dir, "ace_out")
    try:
        subprocess.run(["ace", "-f", "-o", ace_dir, epub_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ace_json = os.path.join(ace_dir, "report.json")
        if os.path.exists(ace_json):
            with open(ace_json, "r", encoding="utf-8") as f:
                for item in json.load(f).get("assertions", []):
                    url = item.get("earl:testSubject", {}).get("url", "Unknown")
                    for sub in item.get("assertions", []):
                        res = sub.get("earl:result", {})
                        if res.get("earl:outcome") == "fail":
                            log("DAISY Ace", url, "Pass", sub.get("earl:test", {}).get("dct:title", ""), "FAIL", res.get("dct:description", ""))
    except FileNotFoundError:
        log("DAISY Ace", "System", "ace installed", "Not found", "ERROR", "Install @daisy/ace")

    # EXPORT EXCEL
    df = pd.DataFrame(issues) if issues else pd.DataFrame([{"Category": "All", "Status": "PASS", "Remarks": "No issues found!"}])
    with pd.ExcelWriter(excel_out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="All_Issues_Summary", index=False)
        for cat in df["Category"].apply(lambda x: x.split(" - ")[0]).unique():
            sub_df = df[df["Category"].str.startswith(cat)]
            sub_df.to_excel(writer, sheet_name=re.sub(r'[\\/*?:\[\]]', '', cat)[:30], index=False)

    return df