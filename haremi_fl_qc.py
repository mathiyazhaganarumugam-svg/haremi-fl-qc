import os
import re
import json
import zipfile
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
import fitz  # PyMuPDF
import pandas as pd
from bs4 import BeautifulSoup
import webcolors
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# Pre-compile regex patterns once
RE_NON_ISBN = re.compile(r'[^0-9X]')
RE_ISBN_FIND = re.compile(r'(?:ISBN(?:-1[03])?:?\s*)?((?:97[89][- ]?)?[0-9]{1,5}[- ]?[0-9]+[- ]?[0-9]+[- ]?[0-9X])')
RE_WORDS = re.compile(r'[A-Za-z0-9]+')
RE_CSS_BLOCK = re.compile(r'([^{]+)\{([^}]+)\}')
RE_FG_COLOR = re.compile(r'(?<!background-)(?<!-fill-)color\s*:\s*([^;}"\']+)')
RE_BG_COLOR = re.compile(r'background-color\s*:\s*([^;}"\']+)')
RE_OPACITY = re.compile(r'opacity\s*:\s*([0-9.]+)')
RE_MERGED_TAGS = re.compile(r'>([A-Za-z0-9]+)</(?:span|div|p|a|b|i|em|strong)><(?:span|div|p|a|b|i|em|strong)[^>]*>([A-Za-z0-9]+)<')
RE_RGB_NUMS = re.compile(r'[\d.]+')


def parse_color(color_str):
    if not color_str:
        return None
    color_str = color_str.strip().lower()
    if color_str in ["transparent", "inherit", "initial", "none"]:
        return None
    try:
        if color_str.startswith("#"):
            hex_val = color_str.lstrip("#")
            if len(hex_val) == 3:
                hex_val = "".join([c * 2 for c in hex_val])
            elif len(hex_val) == 8:
                if hex_val[6:] == "00":
                    return None
                hex_val = hex_val[:6]
            rgb = webcolors.hex_to_rgb(f"#{hex_val}")
            return (rgb.red, rgb.green, rgb.blue)
        elif color_str.startswith("rgb"):
            nums = [float(x) for x in RE_RGB_NUMS.findall(color_str)]
            if len(nums) >= 4 and nums[3] <= 0.05:
                return None
            if len(nums) >= 3:
                return (int(nums[0]), int(nums[1]), int(nums[2]))
        else:
            for token in color_str.split():
                try:
                    rgb = webcolors.name_to_rgb(token)
                    return (rgb.red, rgb.green, rgb.blue)
                except Exception:
                    continue
    except Exception:
        return None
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


def ensure_external_tools(epubcheck_jar):
    """Download/install EPUBCheck & DAISY Ace once and cache paths."""
    if not os.path.exists(epubcheck_jar):
        cached_jar = "/tmp/epubcheck-5.3.0/epubcheck.jar"
        if not os.path.exists(cached_jar):
            zip_tmp = "/tmp/epubcheck-5.3.0.zip"
            urllib.request.urlretrieve(
                "https://github.com/w3c/epubcheck/releases/download/v5.3.0/epubcheck-5.3.0.zip",
                zip_tmp
            )
            with zipfile.ZipFile(zip_tmp, "r") as zf:
                zf.extractall("/tmp/")
        if os.path.exists(cached_jar):
            epubcheck_jar = cached_jar

    ace_cmd = "ace"
    env = os.environ.copy()
    env["PUPPETEER_SKIP_CHROMIUM_DOWNLOAD"] = "true"
    env["DBUS_SESSION_BUS_ADDRESS"] = "/dev/null"
    for chrom_path in ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]:
        if os.path.exists(chrom_path):
            env["PUPPETEER_EXECUTABLE_PATH"] = chrom_path
            break

    try:
        subprocess.run(["ace", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, env=env)
    except Exception:
        local_npm_dir = "/tmp/daisy_ace_pkg"
        local_ace_bin = os.path.join(local_npm_dir, "node_modules", ".bin", "ace")
        if not os.path.exists(local_ace_bin):
            os.makedirs(local_npm_dir, exist_ok=True)
            subprocess.run(
                ["npm", "install", "--no-save", "--no-audit", "--no-fund", "--prefix", local_npm_dir, "@daisy/ace"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
            )
        if os.path.exists(local_ace_bin):
            ace_cmd = local_ace_bin

    return epubcheck_jar, ace_cmd, env


def run_epubcheck_task(epubcheck_jar, epub_path, work_dir):
    results = []
    if not os.path.exists(epubcheck_jar):
        return [("EPUBCheck 5.3.0", "System", "JAR File", "Missing", "ERROR", "EPUBCheck JAR not found")]

    ec_json = os.path.join(work_dir, "epubcheck.json")
    res = subprocess.run(
        ["java", "-Xmx512m", "-jar", epubcheck_jar, epub_path, "--json", ec_json],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if os.path.exists(ec_json):
        with open(ec_json, "r", encoding="utf-8") as f:
            for msg in json.load(f).get("messages", []):
                sev = msg.get("severity", "ERROR")
                if sev in ["FATAL", "ERROR", "WARNING"]:
                    loc = msg.get("locations", [{}])[0]
                    results.append((
                        f"EPUBCheck ({sev})",
                        f"{loc.get('path','')} L:{loc.get('line','-')}",
                        "Valid EPUB",
                        msg.get("ID", ""),
                        sev,
                        msg.get("message", "")
                    ))
    elif res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore")[:150]
        results.append(("EPUBCheck 5.3.0", "System", "Java Runtime", err, "ERROR", "Add default-jre to packages.txt & Reboot app"))
    return results


def run_ace_task(ace_cmd, epub_path, work_dir, env):
    results = []
    ace_dir = os.path.join(work_dir, "ace_out")
    run_env = env.copy()
    run_env["DBUS_SESSION_BUS_ADDRESS"] = "/dev/null"

    try:
        res_ace = subprocess.run(
            [ace_cmd, "-f", "-o", ace_dir, epub_path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=run_env
        )
        ace_json = os.path.join(ace_dir, "report.json")
        if os.path.exists(ace_json):
            with open(ace_json, "r", encoding="utf-8") as f:
                for item in json.load(f).get("assertions", []):
                    url = item.get("earl:testSubject", {}).get("url", "Unknown")
                    for sub in item.get("assertions", []):
                        res = sub.get("earl:result", {})
                        if res.get("earl:outcome") == "fail":
                            results.append((
                                "DAISY Ace",
                                url,
                                "Pass",
                                sub.get("earl:test", {}).get("dct:title", ""),
                                "FAIL",
                                res.get("dct:description", "")
                            ))
        elif res_ace.returncode != 0:
            err_txt = res_ace.stderr.decode("utf-8", errors="ignore").strip()[:220]
            results.append(("DAISY Ace", "System", "Chromium Headless", err_txt or "Execution failed", "ERROR", "Add nodejs, npm, chromium, dbus-x11 to packages.txt & Reboot"))
    except Exception as e:
        results.append(("DAISY Ace", "System", "DAISY Ace CLI", str(e), "ERROR", "Add nodejs, npm, chromium, dbus-x11 to packages.txt & Reboot"))
    return results


def get_page_dominant_bg(pdf_page):
    """Sample corner pixels of rendered PDF page to detect actual page background color."""
    try:
        pix = pdf_page.get_pixmap(dpi=36)
        w, h = pix.width, pix.height
        if w < 10 or h < 10:
            return (255, 255, 255)
        samples = [
            pix.pixel(2, 2)[:3],
            pix.pixel(w - 3, 2)[:3],
            pix.pixel(2, h - 3)[:3],
            pix.pixel(w - 3, h - 3)[:3],
        ]
        return max(set(samples), key=samples.count)
    except Exception:
        return (255, 255, 255)


def resolve_element_colors(tag_parent, css_rules, page_bg_rgb):
    """
    Walk up parent chain to resolve foreground & background colors.
    Skips invisible/transparent overlay layers (opacity:0, transparent fill).
    Falls back to actual sampled page background RGB.
    """
    fg_rgb = None
    bg_rgb = None
    has_explicit_fg = False
    curr = tag_parent

    while curr and getattr(curr, "name", None) not in [None, "[document]"]:
        style = curr.get("style", "").lower()
        if style:
            compact = style.replace(" ", "")
            if "display:none" in compact or "visibility:hidden" in compact:
                return None, None
            if "-webkit-text-fill-color:transparent" in compact or "color:transparent" in compact:
                return None, None
            op_m = RE_OPACITY.search(style)
            if op_m and float(op_m.group(1)) <= 0.05:
                return None, None

            if fg_rgb is None:
                fg_m = RE_FG_COLOR.search(style)
                if fg_m:
                    fg_rgb = parse_color(fg_m.group(1))
                    if fg_rgb:
                        has_explicit_fg = True
            if bg_rgb is None:
                bg_m = RE_BG_COLOR.search(style)
                if bg_m:
                    bg_rgb = parse_color(bg_m.group(1))

        classes = curr.get("class") or []
        for cls in classes:
            rule = css_rules.get(f".{cls}")
            if rule:
                if rule.get("hidden"):
                    return None, None
                if fg_rgb is None and rule["fg"]:
                    fg_rgb = rule["fg"]
                    has_explicit_fg = True
                if bg_rgb is None and rule["bg"]:
                    bg_rgb = rule["bg"]

        tag_rule = css_rules.get(curr.name)
        if tag_rule:
            if tag_rule.get("hidden"):
                return None, None
            if fg_rgb is None and tag_rule["fg"]:
                fg_rgb = tag_rule["fg"]
                has_explicit_fg = True
            if bg_rgb is None and tag_rule["bg"]:
                bg_rgb = tag_rule["bg"]

        if fg_rgb is not None and bg_rgb is not None:
            break
        curr = curr.parent

    if not has_explicit_fg:
        return None, None

    final_bg = bg_rgb if bg_rgb is not None else page_bg_rgb

    if fg_rgb == final_bg and fg_rgb in [(255, 255, 255), (0, 0, 0)]:
        return None, None

    return fg_rgb, final_bg


def check_word_merge_and_split(pdf_tokens, epub_tokens, page_label, log_fn):
    """
    Bidirectional check comparing Input PDF words vs Output EPUB words:
    1. 2 words in PDF merged into 1 word in EPUB (e.g., 'New York' -> 'NewYork')
    2. 1 word in PDF split into 2 words in EPUB (e.g., 'reading' -> 'read ing')
    """
    pdf_lower = [w.lower() for w in pdf_tokens]
    epub_lower = [w.lower() for w in epub_tokens]
    pdf_set = set(pdf_lower)
    epub_set = set(epub_lower)

    reported_pairs = set()

    # Case A: 2 PDF words merged into 1 EPUB word (e.g. 'New' + 'York' -> 'NewYork')
    for i in range(len(pdf_tokens) - 1):
        w1, w2 = pdf_tokens[i], pdf_tokens[i + 1]
        combined_low = (w1 + w2).lower()
        if len(w1) >= 2 and len(w2) >= 2 and combined_low in epub_set and combined_low not in pdf_set:
            key = ("merge", combined_low)
            if key not in reported_pairs:
                reported_pairs.add(key)
                log_fn(
                    "NVDA - Merged Words (2-to-1)",
                    page_label,
                    f"{w1} {w2}",
                    f"{w1}{w2}",
                    "FAIL",
                    f"2 words '{w1} {w2}' in PDF merged into single word tag '{w1}{w2}' in EPUB"
                )

    # Case B: 1 PDF word split into 2 EPUB words (e.g. 'welcome' -> 'wel come')
    for j in range(len(epub_tokens) - 1):
        e1, e2 = epub_tokens[j], epub_tokens[j + 1]
        joined_low = (e1 + e2).lower()
        # Ignore hyphenation/valid separate words by requiring joined form to exist in PDF and NOT as separate pair in PDF
        if len(e1) >= 1 and len(e2) >= 1 and joined_low in pdf_set:
            if e1.lower() not in pdf_set or e2.lower() not in pdf_set:
                key = ("split", e1.lower(), e2.lower())
                if key not in reported_pairs:
                    reported_pairs.add(key)
                    # Find original casing from PDF
                    orig_pdf_word = next((w for w in pdf_tokens if w.lower() == joined_low), e1 + e2)
                    log_fn(
                        "NVDA - Split Word (1-to-2)",
                        page_label,
                        orig_pdf_word,
                        f"{e1} {e2}",
                        "FAIL",
                        f"Single word '{orig_pdf_word}' in PDF split into 2 word tags '{e1} {e2}' in EPUB; NVDA reads separately"
                    )


def run_full_qc(pdf_path, epub_path, epubcheck_jar, excel_out_path, work_dir, ace_cmd=None, ace_env=None):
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

    if not ace_cmd or not ace_env:
        try:
            epubcheck_jar, ace_cmd, ace_env = ensure_external_tools(epubcheck_jar)
        except Exception as e:
            log("System Setup", "Tools", "Download/Install", str(e), "ERROR", "Tool setup failed")
            ace_cmd, ace_env = "ace", os.environ.copy()

    executor = ThreadPoolExecutor(max_workers=2)
    future_ec = executor.submit(run_epubcheck_task, epubcheck_jar, epub_path, work_dir)
    future_ace = executor.submit(run_ace_task, ace_cmd, epub_path, work_dir, ace_env)

    pdf_doc = fitz.open(pdf_path)

    with zipfile.ZipFile(epub_path, "r") as epub_zip:
        zip_names = set(epub_zip.namelist())
        container_soup = BeautifulSoup(epub_zip.read("META-INF/container.xml"), "xml")
        opf_path = container_soup.find("rootfile")["full-path"]
        opf_dir = os.path.dirname(opf_path)
        opf_soup = BeautifulSoup(epub_zip.read(opf_path), "xml")

        manifest = {item["id"]: item["href"] for item in opf_soup.find_all("item")}
        spine_files = [manifest[ref["idref"]] for ref in opf_soup.find_all("itemref") if ref["idref"] in manifest]

        # ==========================================
        # 1. METADATA CHECK
        # ==========================================
        pdf_meta = pdf_doc.metadata
        epub_title = opf_soup.find("dc:title").text.strip() if opf_soup.find("dc:title") else "Missing"
        epub_author = opf_soup.find("dc:creator").text.strip() if opf_soup.find("dc:creator") else "Missing"
        epub_lang = opf_soup.find("dc:language").text.strip() if opf_soup.find("dc:language") else "Missing"

        epub_isbn = "Missing"
        for ident in opf_soup.find_all("dc:identifier"):
            val = RE_NON_ISBN.sub('', ident.text.upper())
            if len(val) in [10, 13]:
                epub_isbn = val
                break

        front_text = "".join([pdf_doc[i].get_text() for i in range(min(5, len(pdf_doc)))])
        isbn_m = RE_ISBN_FIND.search(front_text)
        pdf_isbn = RE_NON_ISBN.sub('', isbn_m.group(1)) if isbn_m else "Not in PDF text"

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

        # ==========================================
        # PARSE ALL SPINE XHTMLs ONCE (LXML FAST PARSER)
        # ==========================================
        parsed_pages = {}
        raw_pages = {}
        for sp in spine_files:
            x_path = os.path.normpath(os.path.join(opf_dir, sp)).replace("\\", "/")
            if x_path in zip_names:
                raw_html = epub_zip.read(x_path).decode("utf-8", errors="ignore")
                raw_pages[x_path] = raw_html
                parsed_pages[x_path] = BeautifulSoup(raw_html, "lxml")

        # ==========================================
        # 2. PAGINATION & MISSING CONTENT CHECK
        # ==========================================
        if len(pdf_doc) != len(spine_files):
            log("Pagination - Count", "Spine", f"{len(pdf_doc)} Pages", f"{len(spine_files)} XHTMLs", "FAIL", "Page count mismatch")

        page_pdf_tokens = {}
        page_epub_tokens = {}

        for idx in range(min(len(pdf_doc), len(spine_files))):
            # Join hyphenated line-breaks in PDF before tokenizing so natural line wraps aren't flagged as split words
            raw_pdf_txt = re.sub(r'([A-Za-z])-\s*\n\s*([A-Za-z])', r'\1\2', pdf_doc[idx].get_text())
            pdf_tokens = RE_WORDS.findall(raw_pdf_txt)
            page_pdf_tokens[idx] = pdf_tokens

            xhtml_path = os.path.normpath(os.path.join(opf_dir, spine_files[idx])).replace("\\", "/")
            soup = parsed_pages.get(xhtml_path)
            if not soup:
                continue

            # Extract text preserving space between block/inline tags so tag splits are detected accurately
            epub_spaced_txt = " ".join(soup.stripped_strings)
            epub_tokens = RE_WORDS.findall(epub_spaced_txt)
            page_epub_tokens[idx] = epub_tokens

            if len(pdf_tokens) > 0:
                diff = abs(len(pdf_tokens) - len(epub_tokens)) / len(pdf_tokens)
                if diff > 0.15:
                    log("Pagination - Content", f"Page {idx+1} ({spine_files[idx]})", f"~{len(pdf_tokens)} words", f"~{len(epub_tokens)} words", "FAIL", f"{int(diff*100)}% content difference")

        # ==========================================
        # 3. TOC CONTENT & NAVIGATION CHECK
        # ==========================================
        pdf_toc = pdf_doc.get_toc()
        nav_item = opf_soup.find("item", {"properties": re.compile(r'\bnav\b')})
        if not nav_item:
            log("TOC - Missing", "content.opf", "nav.xhtml", "Missing", "FAIL", "No nav document")
        else:
            nav_path = os.path.normpath(os.path.join(opf_dir, nav_item["href"])).replace("\\", "/")
            nav_soup = parsed_pages.get(nav_path) or BeautifulSoup(epub_zip.read(nav_path).decode("utf-8"), "lxml")
            toc_nav = nav_soup.find("nav", {"epub:type": "toc"}) or nav_soup.find("nav")
            links = toc_nav.find_all("a") if toc_nav else []

            if len(pdf_toc) != len(links):
                log("TOC - Count", nav_path, f"{len(pdf_toc)} bookmarks", f"{len(links)} TOC links", "CHECK", "TOC count differs")

            for i, link in enumerate(links):
                title = link.get_text(strip=True)
                href = link.get("href", "")
                t_file, _, t_id = href.partition("#")
                full_t = os.path.normpath(os.path.join(os.path.dirname(nav_path), t_file)).replace("\\", "/")

                if full_t not in zip_names:
                    log("TOC - Broken Link", title, "Valid file", href, "FAIL", "Target XHTML missing")
                    continue

                t_soup = parsed_pages.get(full_t) or BeautifulSoup(epub_zip.read(full_t).decode("utf-8"), "lxml")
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

        # ==========================================
        # 4. WCAG 2.1 CONTRAST & 5. NVDA SPEECH / WORD TAG CHECK
        # ==========================================
        css_rules = {}
        for f in zip_names:
            if f.endswith(".css"):
                blocks = RE_CSS_BLOCK.findall(epub_zip.read(f).decode("utf-8", errors="ignore"))
                for sel_group, body in blocks:
                    body_low = body.lower()
                    body_compact = body_low.replace(" ", "")
                    is_hidden = (
                        "display:none" in body_compact
                        or "visibility:hidden" in body_compact
                        or "-webkit-text-fill-color:transparent" in body_compact
                        or "color:transparent" in body_compact
                    )
                    op_m = RE_OPACITY.search(body_low)
                    if op_m and float(op_m.group(1)) <= 0.05:
                        is_hidden = True

                    fg = RE_FG_COLOR.search(body)
                    bg = RE_BG_COLOR.search(body)
                    fg_val = parse_color(fg.group(1)) if fg else None
                    bg_val = parse_color(bg.group(1)) if bg else None
                    if fg_val or bg_val or is_hidden:
                        for sel in sel_group.split(","):
                            s_clean = sel.strip()
                            if s_clean not in css_rules:
                                css_rules[s_clean] = {"fg": None, "bg": None, "hidden": False}
                            if fg_val:
                                css_rules[s_clean]["fg"] = fg_val
                            if bg_val:
                                css_rules[s_clean]["bg"] = bg_val
                            if is_hidden:
                                css_rules[s_clean]["hidden"] = True

        color_cache = {}
        for idx, sp in enumerate(spine_files):
            x_path = os.path.normpath(os.path.join(opf_dir, sp)).replace("\\", "/")
            raw_html = raw_pages.get(x_path, "")
            soup = parsed_pages.get(x_path)
            if not soup:
                continue

            page_label = f"Page {idx+1} ({sp})"

            # 5A. Adjacent Tag Without Space (Direct HTML level merge)
            for w1, w2 in RE_MERGED_TAGS.findall(raw_html):
                log("NVDA - Merged Words (2-to-1)", page_label, f"{w1} {w2}", f"{w1}{w2}", "FAIL", "Missing space between adjacent tags; NVDA merges 2 words into 1")

            # 5B. PDF vs EPUB Word Merge (2-to-1) & Word Split (1-to-2) Check
            if idx < len(pdf_doc):
                pdf_tokens = page_pdf_tokens.get(idx, [])
                epub_tokens = page_epub_tokens.get(idx, [])
                check_word_merge_and_split(pdf_tokens, epub_tokens, page_label, log)

                # 5C. Missing Inline Letter / Icon Between Words
                epub_token_set = set(t.lower() for t in epub_tokens)
                for t_i in range(1, len(pdf_tokens) - 1):
                    mid_tok = pdf_tokens[t_i]
                    if len(mid_tok) <= 2 and mid_tok.lower() not in epub_token_set:
                        prev_w = pdf_tokens[t_i - 1]
                        next_w = pdf_tokens[t_i + 1]
                        if prev_w.lower() in epub_token_set and next_w.lower() in epub_token_set:
                            log(
                                "NVDA - Missing Inline Letter/Icon",
                                page_label,
                                f"{prev_w} [{mid_tok}] {next_w}",
                                f"{prev_w} {next_w}",
                                "FAIL",
                                f"Letter/icon '{mid_tok}' between '{prev_w}' and '{next_w}' in PDF is missing in EPUB code (NVDA skips it)"
                            )

                pdf_small_icons = 0
                for img_info in pdf_doc[idx].get_images(full=True):
                    w_px, h_px = img_info[2], img_info[3]
                    if 8 <= w_px <= 120 and 8 <= h_px <= 120:
                        pdf_small_icons += 1

                epub_accessible_imgs = [
                    im for im in soup.find_all("img")
                    if im.get("alt", "").strip() != ""
                ]
                if pdf_small_icons > 0 and len(epub_accessible_imgs) < pdf_small_icons:
                    log(
                        "NVDA - Missing Icon Markup",
                        page_label,
                        f"{pdf_small_icons} inline icon(s) from PDF",
                        f"{len(epub_accessible_imgs)} accessible <img> in EPUB",
                        "FAIL",
                        "Inline icon(s) from PDF were flattened into background without <img>/alt code; NVDA cannot read them"
                    )

            # 5D. Image Alt & Empty Alt (Skipped Inline Icon) Check
            for img in soup.find_all("img"):
                src = img.get("src", "")
                if not img.has_attr("alt"):
                    log("NVDA - Image Alt", page_label, "alt attribute", "Missing", "FAIL", f"Image {src} has no alt")
                elif img.get("alt", "").strip() == "":
                    prev_txt = img.previous_sibling.strip() if isinstance(img.previous_sibling, str) else ""
                    next_txt = img.next_sibling.strip() if isinstance(img.next_sibling, str) else ""
                    parent_txt = img.parent.get_text(strip=True) if img.parent else ""
                    if prev_txt or next_txt or parent_txt:
                        log(
                            "NVDA - Skipped Inline Icon",
                            page_label,
                            "Descriptive alt text",
                            'alt="" (Empty)',
                            "FAIL",
                            f"Inline icon '{src}' between text has empty alt=''; NVDA skips reading it"
                        )

            # 5E. Inline SVG & Empty Glyph/Icon Tag Check
            for svg in soup.find_all("svg"):
                has_label = svg.get("aria-label") or svg.get("aria-labelledby") or svg.find("title")
                parent_txt = svg.parent.get_text(strip=True) if svg.parent else ""
                if not has_label and parent_txt:
                    log(
                        "NVDA - Skipped SVG Icon",
                        page_label,
                        "aria-label or <title>",
                        "Unlabeled <svg>",
                        "FAIL",
                        "Inline SVG icon next to text has no accessible label; NVDA skips it"
                    )

            for icon_tag in soup.find_all(["span", "i"]):
                if not icon_tag.get_text(strip=True) and not icon_tag.find(["img", "svg"]):
                    cls_str = " ".join(icon_tag.get("class") or []).lower()
                    style_str = icon_tag.get("style", "").lower()
                    if ("icon" in cls_str or "char" in cls_str or "glyph" in cls_str or "background-image" in style_str):
                        if not icon_tag.get("aria-label"):
                            log(
                                "NVDA - Skipped Glyph/Icon",
                                page_label,
                                "aria-label attribute",
                                f"Empty <{icon_tag.name}>",
                                "FAIL",
                                f"Empty icon element ({cls_str or 'inline style'}) has no aria-label; NVDA skips it"
                            )

            # 4. WCAG 2.1 Contrast Check
            page_bg_rgb = get_page_dominant_bg(pdf_doc[idx]) if idx < len(pdf_doc) else (255, 255, 255)
            for tag in soup.find_all(string=True):
                txt = tag.strip()
                if not txt or tag.parent.name in ["style", "script", "title"]:
                    continue

                fg_rgb, bg_rgb = resolve_element_colors(tag.parent, css_rules, page_bg_rgb)
                if fg_rgb is None or bg_rgb is None:
                    continue

                pair = (fg_rgb, bg_rgb)
                if pair not in color_cache:
                    color_cache[pair] = contrast_ratio(fg_rgb, bg_rgb)

                ratio = color_cache[pair]
                if ratio < 4.5:
                    log(
                        "WCAG 2.1 Contrast",
                        page_label,
                        ">= 4.5:1",
                        f"{ratio:.2f}:1",
                        "FAIL",
                        f"Low contrast (RGB {fg_rgb} on RGB {bg_rgb}) for '{txt[:25]}'"
                    )

    pdf_doc.close()

    # Collect parallel results from EPUBCheck & DAISY Ace
    for item in future_ec.result():
        log(*item)
    for item in future_ace.result():
        log(*item)
    executor.shutdown(wait=False)

    # ==========================================
    # EXPORT FORMATTED EXCEL
    # ==========================================
    df = pd.DataFrame(issues) if issues else pd.DataFrame([{"Category": "All", "Status": "PASS", "Remarks": "No issues found!"}])

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    cell_align = Alignment(horizontal="left", vertical="top", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB")
    )

    def format_worksheet(ws, dataframe):
        ws.row_dimensions[1].height = 26
        for col_idx, col_name in enumerate(dataframe.columns, start=1):
            col_letter = get_column_letter(col_idx)
            header_cell = ws[f"{col_letter}1"]
            header_cell.font = header_font
            header_cell.fill = header_fill
            header_cell.alignment = header_align
            header_cell.border = thin_border

            max_len = len(str(col_name))
            for row_idx in range(2, len(dataframe) + 2):
                cell = ws[f"{col_letter}{row_idx}"]
                cell.alignment = cell_align
                cell.border = thin_border
                val_len = len(str(cell.value)) if cell.value is not None else 0
                if val_len > max_len:
                    max_len = val_len

            ws.column_dimensions[col_letter].width = min(max(max_len + 5, 14), 55)

        ws.freeze_panes = "A2"

    with pd.ExcelWriter(excel_out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="All_Issues_Summary", index=False)
        format_worksheet(writer.sheets["All_Issues_Summary"], df)

        for cat in df["Category"].apply(lambda x: x.split(" - ")[0]).unique():
            sub_df = df[df["Category"].str.startswith(cat)]
            s_name = re.sub(r'[\\/*?:\[\]]', '', cat)[:30]
            sub_df.to_excel(writer, sheet_name=s_name, index=False)
            format_worksheet(writer.sheets[s_name], sub_df)

    return df
