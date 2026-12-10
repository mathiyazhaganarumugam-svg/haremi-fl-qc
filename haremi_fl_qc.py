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
from openpyxl.drawing.image import Image as XLImage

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
RE_PAGE_NUM = re.compile(r'Page\s+(\d+)', re.IGNORECASE)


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
        return [("EPUBCheck 5.3.0", "System", "JAR File", "Missing", "ERROR", "EPUBCheck JAR not found", None, "")]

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
                    loc_path = loc.get("path", "")
                    results.append((
                        f"EPUBCheck ({sev})",
                        f"{loc_path} L:{loc.get('line','-')}",
                        "Valid EPUB",
                        msg.get("ID", ""),
                        sev,
                        msg.get("message", ""),
                        None,
                        ""
                    ))
    elif res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore")[:150]
        results.append(("EPUBCheck 5.3.0", "System", "Java Runtime", err, "ERROR", "Add default-jre to packages.txt & Reboot app", None, ""))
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
                                res.get("dct:description", ""),
                                None,
                                ""
                            ))
        elif res_ace.returncode != 0:
            err_txt = res_ace.stderr.decode("utf-8", errors="ignore").strip()[:220]
            results.append(("DAISY Ace", "System", "Chromium Headless", err_txt or "Execution failed", "ERROR", "Add nodejs, npm, chromium, dbus-x11 to packages.txt & Reboot", None, ""))
    except Exception as e:
        results.append(("DAISY Ace", "System", "DAISY Ace CLI", str(e), "ERROR", "Add nodejs, npm, chromium, dbus-x11 to packages.txt & Reboot", None, ""))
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


def extract_pdf_non_image_text_and_images(pdf_page):
    """
    Separates image regions from normal text on a PDF page:
    - Collects bounding boxes of real images on the page (ignoring full-page background scans).
    - Excludes words that sit inside/over image rectangles so text inside images is treated as part of the image.
    - Returns (clean_non_image_text, visible_image_count).
    """
    page_area = abs(pdf_page.rect) or 1.0
    image_rects = []

    for img_info in pdf_page.get_images(full=True):
        xref = img_info[0]
        try:
            rects = pdf_page.get_image_rects(xref)
            for r in rects:
                r_area = abs(r)
                # Ignore tiny decorative artifacts (<10x10pt) and full-page background layer (>92% page area)
                if r.width >= 10 and r.height >= 10 and (r_area / page_area) < 0.92:
                    image_rects.append(r)
        except Exception:
            continue

    # Deduplicate overlapping image rects
    unique_img_rects = []
    for r in image_rects:
        if not any(abs(r & ur) > 0.75 * abs(r) for ur in unique_img_rects):
            unique_img_rects.append(r)

    # Extract words and exclude any word whose center falls inside an image rectangle
    words = pdf_page.get_text("words")  # (x0, y0, x1, y1, word, block_no, line_no, word_no)
    kept_words = []
    for w in words:
        wx0, wy0, wx1, wy1, word_txt = w[0], w[1], w[2], w[3], w[4]
        w_center = fitz.Point((wx0 + wx1) / 2.0, (wy0 + wy1) / 2.0)
        inside_image = any(ir.contains(w_center) for ir in unique_img_rects)
        if not inside_image:
            kept_words.append(word_txt)

    clean_text = " ".join(kept_words)
    clean_text = re.sub(r'([A-Za-z])-\s+([A-Za-z])', r'\1\2', clean_text)
    return clean_text, len(unique_img_rects)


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


def check_word_merge_and_split(pdf_tokens, epub_tokens, page_idx, page_label, log_fn):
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

    # Case A: 2 PDF words merged into 1 EPUB word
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
                    f"2 words '{w1} {w2}' in PDF merged into single word tag '{w1}{w2}' in EPUB",
                    page_idx=page_idx,
                    highlight_text=f"{w1} {w2}"
                )

    # Case B: 1 PDF word split into 2 EPUB words
    for j in range(len(epub_tokens) - 1):
        e1, e2 = epub_tokens[j], epub_tokens[j + 1]
        joined_low = (e1 + e2).lower()
        if len(e1) >= 1 and len(e2) >= 1 and joined_low in pdf_set:
            if e1.lower() not in pdf_set or e2.lower() not in pdf_set:
                key = ("split", e1.lower(), e2.lower())
                if key not in reported_pairs:
                    reported_pairs.add(key)
                    orig_pdf_word = next((w for w in pdf_tokens if w.lower() == joined_low), e1 + e2)
                    log_fn(
                        "NVDA - Split Word (1-to-2)",
                        page_label,
                        orig_pdf_word,
                        f"{e1} {e2}",
                        "FAIL",
                        f"Single word '{orig_pdf_word}' in PDF split into 2 word tags '{e1} {e2}' in EPUB; NVDA reads separately",
                        page_idx=page_idx,
                        highlight_text=orig_pdf_word
                    )


def generate_issue_screenshot(pdf_doc, page_idx, highlight_text, out_img_path):
    """
    Renders the target PDF page, locates `highlight_text`, draws a red bounding box
    and yellow highlight over the matching issue area, and crops a clean context image.
    """
    if page_idx is None or page_idx < 0 or page_idx >= len(pdf_doc):
        return None

    try:
        page = pdf_doc[page_idx]
        page_rect = page.rect
        rects = []

        if highlight_text:
            clean_query = highlight_text.replace("[", "").replace("]", "").strip()
            if clean_query:
                rects = page.search_for(clean_query)
                if not rects:
                    words = [w for w in clean_query.split() if len(w) >= 3]
                    for w in words[:2]:
                        rects.extend(page.search_for(w))

        shape = page.new_shape()
        if rects:
            union_rect = fitz.Rect(rects[0])
            for r in rects:
                union_rect |= r
                box = fitz.Rect(r.x0 - 3, r.y0 - 2, r.x1 + 3, r.y1 + 2)
                shape.draw_rect(box)
                shape.finish(color=(0.86, 0.15, 0.15), fill=(1.0, 0.95, 0.2), fill_opacity=0.35, width=1.8)

            shape.commit()

            pad_x = max(140, (page_rect.width - union_rect.width) * 0.28)
            pad_y = 65
            clip_rect = fitz.Rect(
                max(0, union_rect.x0 - pad_x),
                max(0, union_rect.y0 - pad_y),
                min(page_rect.width, union_rect.x1 + pad_x),
                min(page_rect.height, union_rect.y1 + pad_y)
            )
            pix = page.get_pixmap(dpi=130, clip=clip_rect)
        else:
            frame = fitz.Rect(4, 4, page_rect.width - 4, page_rect.height - 4)
            shape.draw_rect(frame)
            shape.finish(color=(0.86, 0.15, 0.15), width=3.0)
            shape.commit()
            pix = page.get_pixmap(dpi=65)

        pix.save(out_img_path)
        return out_img_path
    except Exception:
        return None


def resolve_page_index_from_location(location_str, spine_files):
    """Infer 0-based PDF page index from location string or spine filename."""
    if not location_str:
        return None
    m = RE_PAGE_NUM.search(location_str)
    if m:
        p_num = int(m.group(1))
        if p_num >= 1:
            return p_num - 1

    loc_norm = location_str.replace("\\", "/")
    for idx, sp in enumerate(spine_files):
        base_sp = os.path.basename(sp)
        if sp in loc_norm or (base_sp and base_sp in loc_norm):
            return idx
    return None


def run_full_qc(pdf_path, epub_path, epubcheck_jar, excel_out_path, work_dir, ace_cmd=None, ace_env=None):
    issues = []

    def log(category, location, expected, actual, status="FAIL", remarks="", page_idx=None, highlight_text=""):
        issues.append({
            "Category": category,
            "Page / File": location,
            "Expected (Input PDF / Standard)": expected,
            "Actual (Output EPUB)": actual,
            "Status": status,
            "Remarks": remarks,
            "Screenshot": "",
            "_page_idx": page_idx,
            "_highlight_text": highlight_text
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
            log("Metadata - ISBN", "content.opf", pdf_isbn, epub_isbn, "FAIL", "ISBN mismatch", page_idx=0, highlight_text=pdf_isbn)
        elif epub_isbn == "Missing":
            log("Metadata - ISBN", "content.opf", pdf_isbn, epub_isbn, "FAIL", "ISBN missing", page_idx=0, highlight_text="ISBN")

        pdf_title = pdf_meta.get("title", "").strip()
        if pdf_title and pdf_title.lower() != epub_title.lower():
            log("Metadata - Title", "content.opf", pdf_title, epub_title, "CHECK", "Title differs from PDF metadata", page_idx=0, highlight_text=pdf_title)

        pdf_author = pdf_meta.get("author", "").strip()
        if pdf_author and pdf_author.lower() != epub_author.lower():
            log("Metadata - Author", "content.opf", pdf_author, epub_author, "CHECK", "Author differs from PDF metadata", page_idx=0, highlight_text=pdf_author)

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
        # 2. PAGINATION (IMAGE COUNT & NON-IMAGE TEXT SYNC)
        # ==========================================
        if len(pdf_doc) != len(spine_files):
            log("Pagination - Count", "Spine", f"{len(pdf_doc)} Pages", f"{len(spine_files)} XHTMLs", "FAIL", "Page count mismatch")

        page_pdf_tokens = {}
        page_epub_tokens = {}

        for idx in range(min(len(pdf_doc), len(spine_files))):
            # Exclude text sitting inside/over image regions so image text is treated strictly as image
            clean_pdf_txt, pdf_img_count = extract_pdf_non_image_text_and_images(pdf_doc[idx])
            pdf_tokens = RE_WORDS.findall(clean_pdf_txt)
            page_pdf_tokens[idx] = pdf_tokens

            xhtml_path = os.path.normpath(os.path.join(opf_dir, spine_files[idx])).replace("\\", "/")
            soup = parsed_pages.get(xhtml_path)
            if not soup:
                continue

            epub_spaced_txt = " ".join(soup.stripped_strings)
            epub_tokens = RE_WORDS.findall(epub_spaced_txt)
            page_epub_tokens[idx] = epub_tokens

            # Compare image count between Input PDF page & Output EPUB XHTML
            epub_img_count = len(soup.find_all(["img", "svg"]))
            if pdf_img_count != epub_img_count:
                log(
                    "Pagination - Images",
                    f"Page {idx+1} ({spine_files[idx]})",
                    f"{pdf_img_count} image(s)",
                    f"{epub_img_count} image(s)",
                    "FAIL",
                    f"Image count mismatch (PDF has {pdf_img_count} image(s), EPUB has {epub_img_count})",
                    page_idx=idx,
                    highlight_text=""
                )

            # Compare body text content (excluding text embedded on images)
            if len(pdf_tokens) > 0:
                diff = abs(len(pdf_tokens) - len(epub_tokens)) / len(pdf_tokens)
                if diff > 0.15:
                    sample_phrase = " ".join(pdf_tokens[:4])
                    log(
                        "Pagination - Content",
                        f"Page {idx+1} ({spine_files[idx]})",
                        f"~{len(pdf_tokens)} words (excl. image text)",
                        f"~{len(epub_tokens)} words",
                        "FAIL",
                        f"{int(diff*100)}% body text difference",
                        page_idx=idx,
                        highlight_text=sample_phrase
                    )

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
                exp_p_idx = (pdf_toc[i][2] - 1) if (i < len(pdf_toc) and pdf_toc[i][2] >= 1) else None

                if full_t not in zip_names:
                    log("TOC - Broken Link", title, "Valid file", href, "FAIL", "Target XHTML missing", page_idx=exp_p_idx, highlight_text=title)
                    continue

                t_soup = parsed_pages.get(full_t) or BeautifulSoup(epub_zip.read(full_t).decode("utf-8"), "lxml")
                if t_id and not t_soup.find(id=t_id):
                    log("TOC - Broken Anchor", title, f"#{t_id}", "Missing ID", "FAIL", "Anchor ID not found", page_idx=exp_p_idx, highlight_text=title)

                if i < len(pdf_toc):
                    exp_title, exp_page = pdf_toc[i][1].strip(), pdf_toc[i][2]
                    if exp_title.lower() != title.lower():
                        log("TOC - Label", f"Item {i+1}", exp_title, title, "FAIL", "TOC text mismatch", page_idx=exp_p_idx, highlight_text=exp_title)
                    rel_t = os.path.relpath(full_t, opf_dir).replace("\\", "/")
                    if rel_t in spine_files:
                        act_page = spine_files.index(rel_t) + 1
                        if act_page != exp_page:
                            log("TOC - Page Link", title, f"Page {exp_page}", f"Page {act_page}", "FAIL", "Links to wrong page", page_idx=exp_p_idx, highlight_text=exp_title)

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
                log(
                    "NVDA - Merged Words (2-to-1)",
                    page_label,
                    f"{w1} {w2}",
                    f"{w1}{w2}",
                    "FAIL",
                    "Missing space between adjacent tags; NVDA merges 2 words into 1",
                    page_idx=idx,
                    highlight_text=f"{w1} {w2}"
                )

            # 5B. PDF vs EPUB Word Merge (2-to-1) & Word Split (1-to-2) Check
            if idx < len(pdf_doc):
                pdf_tokens = page_pdf_tokens.get(idx, [])
                epub_tokens = page_epub_tokens.get(idx, [])
                check_word_merge_and_split(pdf_tokens, epub_tokens, idx, page_label, log)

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
                                f"Letter/icon '{mid_tok}' between '{prev_w}' and '{next_w}' in PDF is missing in EPUB code (NVDA skips it)",
                                page_idx=idx,
                                highlight_text=f"{prev_w} {mid_tok} {next_w}"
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
                        "Inline icon(s) from PDF were flattened into background without <img>/alt code; NVDA cannot read them",
                        page_idx=idx,
                        highlight_text=""
                    )

            # 5D. Image Alt & Empty Alt (Skipped Inline Icon) Check
            for img in soup.find_all("img"):
                src = img.get("src", "")
                parent_txt = img.parent.get_text(strip=True)[:40] if img.parent else ""
                if not img.has_attr("alt"):
                    log("NVDA - Image Alt", page_label, "alt attribute", "Missing", "FAIL", f"Image {src} has no alt", page_idx=idx, highlight_text=parent_txt)
                elif img.get("alt", "").strip() == "":
                    prev_txt = img.previous_sibling.strip() if isinstance(img.previous_sibling, str) else ""
                    next_txt = img.next_sibling.strip() if isinstance(img.next_sibling, str) else ""
                    if prev_txt or next_txt or parent_txt:
                        log(
                            "NVDA - Skipped Inline Icon",
                            page_label,
                            "Descriptive alt text",
                            'alt="" (Empty)',
                            "FAIL",
                            f"Inline icon '{src}' between text has empty alt=''; NVDA skips reading it",
                            page_idx=idx,
                            highlight_text=parent_txt
                        )

            # 5E. Inline SVG & Empty Glyph/Icon Tag Check
            for svg in soup.find_all("svg"):
                has_label = svg.get("aria-label") or svg.get("aria-labelledby") or svg.find("title")
                parent_txt = svg.parent.get_text(strip=True)[:40] if svg.parent else ""
                if not has_label and parent_txt:
                    log(
                        "NVDA - Skipped SVG Icon",
                        page_label,
                        "aria-label or <title>",
                        "Unlabeled <svg>",
                        "FAIL",
                        "Inline SVG icon next to text has no accessible label; NVDA skips it",
                        page_idx=idx,
                        highlight_text=parent_txt
                    )

            for icon_tag in soup.find_all(["span", "i"]):
                if not icon_tag.get_text(strip=True) and not icon_tag.find(["img", "svg"]):
                    cls_str = " ".join(icon_tag.get("class") or []).lower()
                    style_str = icon_tag.get("style", "").lower()
                    if ("icon" in cls_str or "char" in cls_str or "glyph" in cls_str or "background-image" in style_str):
                        if not icon_tag.get("aria-label"):
                            parent_txt = icon_tag.parent.get_text(strip=True)[:40] if icon_tag.parent else ""
                            log(
                                "NVDA - Skipped Glyph/Icon",
                                page_label,
                                "aria-label attribute",
                                f"Empty <{icon_tag.name}>",
                                "FAIL",
                                f"Empty icon element ({cls_str or 'inline style'}) has no aria-label; NVDA skips it",
                                page_idx=idx,
                                highlight_text=parent_txt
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
                        f"Low contrast (RGB {fg_rgb} on RGB {bg_rgb}) for '{txt[:25]}'",
                        page_idx=idx,
                        highlight_text=txt[:40]
                    )

    # Collect parallel results from EPUBCheck & DAISY Ace
    for item in future_ec.result():
        log(*item)
    for item in future_ace.result():
        log(*item)
    executor.shutdown(wait=False)

    # ==========================================
    # GENERATE HIGHLIGHTED SCREENSHOTS FOR EVERY ISSUE
    # ==========================================
    screenshots_dir = os.path.join(work_dir, "issue_screenshots")
    os.makedirs(screenshots_dir, exist_ok=True)
    screenshot_paths = []

    for row_i, issue in enumerate(issues):
        p_idx = issue.get("_page_idx")
        if p_idx is None:
            p_idx = resolve_page_index_from_location(issue.get("Page / File", ""), spine_files)

        if p_idx is not None and 0 <= p_idx < len(pdf_doc):
            img_file = os.path.join(screenshots_dir, f"issue_{row_i}.png")
            saved_img = generate_issue_screenshot(pdf_doc, p_idx, issue.get("_highlight_text", ""), img_file)
            screenshot_paths.append(saved_img)
        else:
            screenshot_paths.append(None)

    pdf_doc.close()

    # ==========================================
    # EXPORT FORMATTED EXCEL WITH EMBEDDED SCREENSHOTS
    # ==========================================
    if issues:
        clean_rows = []
        for idx_r, item in enumerate(issues):
            clean_rows.append({
                "Category": item["Category"],
                "Page / File": item["Page / File"],
                "Expected (Input PDF / Standard)": item["Expected (Input PDF / Standard)"],
                "Actual (Output EPUB)": item["Actual (Output EPUB)"],
                "Status": item["Status"],
                "Remarks": item["Remarks"],
                "Screenshot": "No page preview" if screenshot_paths[idx_r] is None else ""
            })
        df = pd.DataFrame(clean_rows)
    else:
        df = pd.DataFrame([{"Category": "All", "Status": "PASS", "Remarks": "No issues found!"}])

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

    def format_worksheet(ws, dataframe, row_img_paths):
        ws.row_dimensions[1].height = 26
        has_ss_col = "Screenshot" in dataframe.columns
        ss_col_idx = list(dataframe.columns).index("Screenshot") + 1 if has_ss_col else None
        ss_col_letter = get_column_letter(ss_col_idx) if ss_col_idx else None

        for col_idx, col_name in enumerate(dataframe.columns, start=1):
            col_letter = get_column_letter(col_idx)
            header_cell = ws[f"{col_letter}1"]
            header_cell.font = header_font
            header_cell.fill = header_fill
            header_cell.alignment = header_align
            header_cell.border = thin_border

            if col_name == "Screenshot":
                ws.column_dimensions[col_letter].width = 44
                continue

            max_len = len(str(col_name))
            for row_idx in range(2, len(dataframe) + 2):
                cell = ws[f"{col_letter}{row_idx}"]
                cell.alignment = cell_align
                cell.border = thin_border
                val_len = len(str(cell.value)) if cell.value is not None else 0
                if val_len > max_len:
                    max_len = val_len

            ws.column_dimensions[col_letter].width = min(max(max_len + 5, 14), 52)

        # Embed highlighted screenshots into Screenshot column
        if has_ss_col:
            for r_offset, img_path in enumerate(row_img_paths):
                excel_row = r_offset + 2
                sc_cell = ws[f"{ss_col_letter}{excel_row}"]
                sc_cell.alignment = Alignment(horizontal="center", vertical="center")
                sc_cell.border = thin_border

                if img_path and os.path.exists(img_path):
                    try:
                        xl_img = XLImage(img_path)
                        max_w, max_h = 290, 110
                        scale = min(max_w / xl_img.width, max_h / xl_img.height, 1.0)
                        xl_img.width = int(xl_img.width * scale)
                        xl_img.height = int(xl_img.height * scale)

                        ws.row_dimensions[excel_row].height = max(xl_img.height * 0.78 + 10, 48)
                        ws.add_image(xl_img, f"{ss_col_letter}{excel_row}")
                    except Exception:
                        sc_cell.value = "Screenshot render error"

        ws.freeze_panes = "A2"

    with pd.ExcelWriter(excel_out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="All_Issues_Summary", index=False)
        format_worksheet(writer.sheets["All_Issues_Summary"], df, screenshot_paths)

        for cat in df["Category"].apply(lambda x: x.split(" - ")[0]).unique():
            mask = df["Category"].str.startswith(cat)
            sub_df = df[mask].reset_index(drop=True)
            sub_imgs = [screenshot_paths[i] for i, m in enumerate(mask) if m]
            s_name = re.sub(r'[\\/*?:\[\]]', '', cat)[:30]
            sub_df.to_excel(writer, sheet_name=s_name, index=False)
            format_worksheet(writer.sheets[s_name], sub_df, sub_imgs)

    return df
