import os
import tempfile
import pandas as pd
import streamlit as st
from haremi_fl_qc import run_full_qc, ensure_external_tools, export_issues_to_excel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_JAR = os.path.join(BASE_DIR, "epubcheck-5.3.0", "epubcheck.jar")
CLOUD_JAR = "/opt/epubcheck-5.3.0/epubcheck.jar"
EPUBCHECK_JAR = CLOUD_JAR if os.path.exists(CLOUD_JAR) else LOCAL_JAR

st.set_page_config(page_title="Haremi Fixed Layout EPUB — QC Validator", layout="wide")


@st.cache_resource(show_spinner=False)
def init_qc_tools(jar_path):
    try:
        return ensure_external_tools(jar_path)
    except Exception:
        return jar_path, "ace", os.environ.copy()


st.markdown("""
<style>
    .stApp {
        background-color: #EFF6FF;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    [data-testid="stHeader"] {
        background-color: rgba(239, 246, 255, 0.85);
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    .block-container {
        padding-top: 3.2rem !important;
        padding-bottom: 3.5rem !important;
    }

    .clean-title-wrap {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 10px;
        padding-top: 4px;
    }
    .clean-logo-icon {
        width: 32px;
        height: 32px;
        background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 100%);
        border-radius: 9px;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        box-shadow: 0 3px 8px rgba(30, 58, 138, 0.25);
    }
    .clean-title-text {
        margin: 0;
        padding: 0;
        font-size: 21px;
        font-weight: 800;
        color: #1E3A8A;
        letter-spacing: -0.3px;
    }

    /* Secondary Buttons */
    button[kind="secondary"] {
        background-color: #FFFFFF;
        border: 1px solid #93C5FD;
        color: #1E3A8A;
        border-radius: 12px;
        font-size: 13px;
        font-weight: 600;
        padding: 9px 14px;
        box-shadow: 0 2px 6px rgba(30, 58, 138, 0.08);
        transition: all 0.15s ease;
    }
    button[kind="secondary"]:hover {
        border-color: #2563EB;
        background-color: #DBEAFE;
        color: #1D4ED8;
    }

    [data-testid="stForm"] {
        background: #FFFFFF;
        border-radius: 16px;
        padding: 24px 26px;
        border: 1px solid #BFDBFE;
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.08);
    }
    [data-testid="InputInstructions"] {
        display: none !important;
    }
    [data-testid="stFormSubmitButton"] > button {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
        color: #FFFFFF;
        border: none;
        border-radius: 12px;
        padding: 10px 26px;
        font-weight: 600;
        font-size: 14px;
        width: 100%;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.3);
    }

    .bento-strip-container {
        background: linear-gradient(180deg, #DBEAFE 0%, #E0E7FF 100%);
        border: 1px solid #BFDBFE;
        border-radius: 16px;
        padding: 14px;
        margin-top: 10px;
        margin-bottom: 18px;
        box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.8), 0 4px 12px rgba(37, 99, 235, 0.06);
        display: grid;
        grid-template-columns: repeat(7, 1fr);
        gap: 10px;
    }
    .check-pill {
        background: #FFFFFF;
        border: 1px solid #BFDBFE;
        border-radius: 12px;
        padding: 11px 8px;
        text-align: center;
        box-shadow: 0 2px 6px rgba(30, 58, 138, 0.06);
    }
    .check-pill-title {
        font-size: 12px;
        font-weight: 700;
        color: #1E3A8A;
    }
    .check-pill-desc {
        font-size: 10px;
        color: #475569;
        margin-top: 3px;
    }

    /* Module Detail Preview Box */
    .module-detail-box {
        background: #FFFFFF;
        border: 1.5px solid #2563EB;
        border-radius: 14px;
        padding: 16px 20px;
        margin-top: 8px;
        margin-bottom: 16px;
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.10);
    }
    .module-detail-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 8px;
    }
    .module-detail-title {
        font-size: 15px;
        font-weight: 800;
        color: #1E3A8A;
    }
    .module-detail-badge {
        font-size: 11px;
        font-weight: 700;
        background: #DBEAFE;
        color: #1E40AF;
        padding: 3px 10px;
        border-radius: 20px;
    }
    .module-detail-desc {
        font-size: 13px;
        color: #334155;
        line-height: 1.5;
    }

    .bento-card {
        background: #FFFFFF;
        border-radius: 14px;
        padding: 16px 18px;
        border: 1px solid #BFDBFE;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.06);
        margin-bottom: 12px;
        text-align: center;
    }
    .bento-card-title {
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #1E40AF;
        margin-bottom: 6px;
    }
    .bento-metric-val {
        font-size: 24px;
        font-weight: 800;
        color: #0F172A;
        line-height: 1.1;
    }
    .bento-metric-sub {
        font-size: 11px;
        color: #475569;
        margin-top: 4px;
    }

    [data-testid="stFileUploader"] {
        background-color: #FFFFFF;
        padding: 12px;
        border-radius: 14px;
        border: 1.5px dashed #93C5FD;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.04);
    }

    /* Primary & Download Buttons */
    div.stButton > button[kind="primary"], div.stDownloadButton > button {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
        color: #FFFFFF;
        border: none;
        border-radius: 12px;
        padding: 10px 22px;
        font-weight: 600;
        font-size: 14px;
        width: auto !important;
        white-space: nowrap;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.3);
    }
    div.stButton > button[kind="primary"]:hover, div.stDownloadButton > button:hover {
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.4);
        color: #FFFFFF;
    }

    /* Compact Card-style Buttons inside the 7-Module Strip */
    div[data-testid="stHorizontalBlock"]:has(.module-strip-marker) div.stButton > button {
        width: 100% !important;
        min-height: 64px;
        padding: 8px 6px !important;
        border-radius: 12px !important;
        font-size: 12px !important;
        line-height: 1.35 !important;
        white-space: normal !important;
    }

    .bottom-left-tagline {
        position: fixed;
        left: 24px;
        bottom: 14px;
        font-size: 13px;
        font-weight: 700;
        color: #1E3A8A;
        background: rgba(255, 255, 255, 0.92);
        border: 1px solid #BFDBFE;
        padding: 6px 14px;
        border-radius: 20px;
        box-shadow: 0 2px 8px rgba(30, 58, 138, 0.08);
        z-index: 999;
    }
</style>
""", unsafe_allow_html=True)

HEADER_HTML = (
    '<div class="clean-title-wrap">'
    '<div class="clean-logo-icon">'
    '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>'
    '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>'
    '<polyline points="9 11 11.5 13.5 16 9"></polyline>'
    '</svg>'
    '</div>'
    '<div class="clean-title-text">Haremi Fixed Layout EPUB — QC Validator</div>'
    '</div>'
)

TAGLINE_HTML = '<div class="bottom-left-tagline">Smarter Testing. Superior Quality. Faster Delivery.</div>'


@st.dialog("Confirm Logout")
def confirm_logout_dialog():
    st.write("Are you sure you want to logout?")
    y_col, n_col = st.columns(2)
    with y_col:
        if st.button("Yes", type="primary", use_container_width=True):
            for k in [
                "authenticated", "excel_bytes_no_ss", "excel_bytes_with_ss",
                "report_name", "epub_name", "fail_count", "check_count",
                "is_clean", "cat_counts", "qc_issues", "qc_spine",
                "saved_pdf_bytes", "selected_module"
            ]:
                st.session_state.pop(k, None)
            st.rerun()
    with n_col:
        if st.button("No", use_container_width=True):
            st.rerun()


TEAM_PASSWORD = os.environ.get("TEAM_PASSWORD", "Haremi@2026")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "selected_module" not in st.session_state:
    st.session_state.selected_module = None

if not st.session_state.authenticated:
    st.markdown(HEADER_HTML, unsafe_allow_html=True)
    st.markdown("<div style='height:18px;'></div>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1.1, 1.3, 1.1])
    with c2:
        with st.form("login_form", clear_on_submit=False):
            st.markdown(
                '<div class="bento-card-title" style="text-align:center; font-size:13px; margin-bottom:14px;">'
                'QC Team Login</div>',
                unsafe_allow_html=True
            )
            pwd = st.text_input("Enter Access Password", type="password", placeholder="", autocomplete="new-password")
            submitted = st.form_submit_button("Login to QC Validator")

            if submitted:
                if pwd.strip() == TEAM_PASSWORD:
                    st.session_state.authenticated = True
                    st.rerun()
                elif pwd.strip() == "":
                    st.warning("Please enter the access password.")
                else:
                    st.error("Invalid password. Please contact your QC Lead.")

    st.markdown(TAGLINE_HTML, unsafe_allow_html=True)
    st.stop()

cached_jar, cached_ace_cmd, cached_env = init_qc_tools(EPUBCHECK_JAR)

h_left, h_center, h_right = st.columns([1.2, 5, 1.2])
with h_center:
    st.markdown(HEADER_HTML, unsafe_allow_html=True)
with h_right:
    if st.button("Logout"):
        confirm_logout_dialog()

st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

# ==========================================
# INTERACTIVE 7-MODULE STRIP (CLICK TO VIEW)
# ==========================================
MODULES = [
    {
        "id": "01",
        "title": "01. Metadata",
        "subtitle": "ISBN, Title, Lang, Author",
        "cat_prefix": "Metadata",
        "details": "Verifies 10/13-digit ISBN against front-matter PDF text, checks dc:title, dc:creator, and validates ISO language codes in content.opf."
    },
    {
        "id": "02",
        "title": "02. Pagination",
        "subtitle": "Page & Word Count Sync",
        "cat_prefix": "Pagination",
        "details": "Matches total PDF pages against EPUB spine XHTML files, compares image counts, and checks body word count sync (excluding text overlaid on images)."
    },
    {
        "id": "03",
        "title": "03. TOC & Links",
        "subtitle": "Labels & Target Anchors",
        "cat_prefix": "TOC",
        "details": "Validates nav.xhtml TOC structure against PDF bookmarks, checks target XHTML existence, anchor IDs (#id), label accuracy, and destination page numbers."
    },
    {
        "id": "04",
        "title": "04. WCAG 2.1 CCA",
        "subtitle": "4.5:1 Contrast Ratio",
        "cat_prefix": "WCAG 2.1 Contrast",
        "details": "Resolves foreground and background RGB values across inline CSS and stylesheets, flagging visible text elements below the WCAG 2.1 AA 4.5:1 contrast threshold."
    },
    {
        "id": "05",
        "title": "05. NVDA Speech",
        "subtitle": "Word-by-Word Spacing",
        "cat_prefix": "NVDA",
        "details": "Detects merged adjacent tags (2-to-1 words), split word tags (1-to-2), missing inline letters/icons, and missing alt/aria-label attributes that disrupt NVDA screen reading."
    },
    {
        "id": "06",
        "title": "06. EPUBCheck",
        "subtitle": "v5.3.0 Spec Validation",
        "cat_prefix": "EPUBCheck",
        "details": "Runs W3C EPUBCheck v5.3.0 to validate OPF packaging, spine declarations, XHTML schema compliance, and fixed-layout specification rules."
    },
    {
        "id": "07",
        "title": "07. DAISY Ace",
        "subtitle": "A11y Audit & Compliance",
        "cat_prefix": "DAISY Ace",
        "details": "Executes DAISY Ace automated accessibility checks via headless Chromium to detect WCAG and EPUB Accessibility 1.1 compliance failures."
    },
]

mod_cols = st.columns(7)
for idx_m, mod in enumerate(MODULES):
    with mod_cols[idx_m]:
        if idx_m == 0:
            st.markdown('<span class="module-strip-marker"></span>', unsafe_allow_html=True)
        is_selected = (st.session_state.selected_module == mod["id"])
        btn_type = "primary" if is_selected else "secondary"
        if st.button(f"{mod['title']}\n{mod['subtitle']}", key=f"mod_btn_{mod['id']}", type=btn_type):
            st.session_state.selected_module = None if is_selected else mod["id"]
            st.rerun()

# Show selected module details & live filtered issues right below the strip
if st.session_state.selected_module:
    active_mod = next((m for m in MODULES if m["id"] == st.session_state.selected_module), None)
    if active_mod:
        has_run = "qc_issues" in st.session_state
        matching_issues = [
            iss for iss in st.session_state.get("qc_issues", [])
            if iss.get("Category", "").startswith(active_mod["cat_prefix"])
        ]
        badge_text = (
            f"{len(matching_issues)} Issue(s) Found" if has_run
            else "Click a card anytime to inspect rules & results"
        )

        st.markdown(
            f'<div class="module-detail-box">'
            f'<div class="module-detail-header">'
            f'<div class="module-detail-title">{active_mod["title"]} — {active_mod["subtitle"]}</div>'
            f'<div class="module-detail-badge">{badge_text}</div>'
            f'</div>'
            f'<div class="module-detail-desc">{active_mod["details"]}</div>'
            f'</div>',
            unsafe_allow_html=True
        )

        if has_run:
            if matching_issues:
                preview_rows = [
                    {
                        "Category": r["Category"],
                        "Page / File": r["Page / File"],
                        "Expected": r["Expected (Input PDF / Standard)"],
                        "Actual": r["Actual (Output EPUB)"],
                        "Status": r["Status"],
                        "Remarks": r["Remarks"],
                    }
                    for r in matching_issues
                ]
                st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)
            else:
                st.success(f"No issues found under {active_mod['title']}!")

        if st.button("Close Preview", key="close_mod_preview"):
            st.session_state.selected_module = None
            st.rerun()

st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)

# ==========================================
# UPLOAD GRID
# ==========================================
u_col1, u_col2 = st.columns(2)
with u_col1:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 1 — Input PDF</div>', unsafe_allow_html=True)
    pdf_file = st.file_uploader("Upload Input PDF", type=["pdf"], label_visibility="collapsed")
with u_col2:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 2 — Output EPUB</div>', unsafe_allow_html=True)
    epub_file = st.file_uploader("Upload Output EPUB", type=["epub"], label_visibility="collapsed")

st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

if pdf_file is not None and epub_file is not None:
    if st.button("Run QC Validation", type="primary"):
        with st.spinner("Running 7-Point QC & Accessibility Audit..."):
            with tempfile.TemporaryDirectory() as tmpdir:
                pdf_bytes = pdf_file.getvalue()
                pdf_path = os.path.join(tmpdir, pdf_file.name)
                epub_path = os.path.join(tmpdir, epub_file.name)
                base_name = os.path.splitext(epub_file.name)[0]
                excel_path = os.path.join(tmpdir, f"{base_name}_QC_Report.xlsx")

                with open(pdf_path, "wb") as f:
                    f.write(pdf_bytes)
                with open(epub_path, "wb") as f:
                    f.write(epub_file.getbuffer())

                qc_result = run_full_qc(
                    pdf_path,
                    epub_path,
                    cached_jar,
                    excel_path,
                    tmpdir,
                    ace_cmd=cached_ace_cmd,
                    ace_env=cached_env,
                    include_screenshots=False
                )

                if isinstance(qc_result, tuple):
                    df, raw_issues, spine_files = qc_result
                else:
                    df = qc_result
                    raw_issues, spine_files = [], []

                with open(excel_path, "rb") as f:
                    st.session_state["excel_bytes_no_ss"] = f.read()

                st.session_state.pop("excel_bytes_with_ss", None)
                st.session_state["saved_pdf_bytes"] = pdf_bytes
                st.session_state["qc_issues"] = raw_issues
                st.session_state["qc_spine"] = spine_files
                st.session_state["report_name"] = base_name
                st.session_state["epub_name"] = epub_file.name
                st.session_state["fail_count"] = len(df[df["Status"].isin(["FAIL", "ERROR", "FATAL"])])
                st.session_state["check_count"] = len(df[df["Status"].isin(["CHECK", "WARNING"])])
                st.session_state["is_clean"] = (len(df) == 1 and df.iloc[0]["Status"] == "PASS")
                st.session_state["cat_counts"] = df["Category"].apply(lambda x: x.split(" - ")[0]).value_counts().to_dict()

# ==========================================
# SUMMARY CARDS & COMPACT DUAL DOWNLOAD BUTTONS
# ==========================================
if "excel_bytes_no_ss" in st.session_state:
    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
    m1, m2, m3 = st.columns(3)
    with m1:
        status_color = "#16A34A" if st.session_state["is_clean"] else "#DC2626"
        status_text = "PASS" if st.session_state["is_clean"] else "ISSUES FOUND"
        st.markdown(
            f'<div class="bento-card">'
            f'<div class="bento-card-title">Validation Status</div>'
            f'<div class="bento-metric-val" style="color: {status_color};">{status_text}</div>'
            f'<div class="bento-metric-sub">{st.session_state["epub_name"]}</div>'
            f'</div>',
            unsafe_allow_html=True
        )
    with m2:
        st.markdown(
            f'<div class="bento-card">'
            f'<div class="bento-card-title">Critical Fails / Errors</div>'
            f'<div class="bento-metric-val" style="color: #DC2626;">{st.session_state["fail_count"]}</div>'
            f'<div class="bento-metric-sub">Logged in Excel report</div>'
            f'</div>',
            unsafe_allow_html=True
        )
    with m3:
        st.markdown(
            f'<div class="bento-card">'
            f'<div class="bento-card-title">Warnings / Manual Check</div>'
            f'<div class="bento-metric-val" style="color: #D97706;">{st.session_state["check_count"]}</div>'
            f'<div class="bento-metric-sub">Logged in Excel report</div>'
            f'</div>',
            unsafe_allow_html=True
        )

    if not st.session_state["is_clean"] and st.session_state.get("cat_counts"):
        cat_items = list(st.session_state["cat_counts"].items())
        cat_strip = '<div class="bento-strip-container" style="grid-template-columns: repeat(' + str(len(cat_items)) + ', 1fr);">' + "".join([
            f'<div class="check-pill"><div class="check-pill-title">{cat_name}</div><div class="bento-metric-val" style="font-size:18px; color:#DC2626; margin-top:2px;">{count}</div></div>'
            for cat_name, count in cat_items
        ]) + '</div>'
        st.markdown(cat_strip, unsafe_allow_html=True)

    dl_col1, dl_col2, _ = st.columns([1.4, 1.4, 2.2])
    base_rep = st.session_state["report_name"]

    with dl_col1:
        st.download_button(
            label="Issues Without Screenshot",
            data=st.session_state["excel_bytes_no_ss"],
            file_name=f"{base_rep}_QC_Report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    with dl_col2:
        if "excel_bytes_with_ss" not in st.session_state:
            if st.button("Prepare Issues With Screenshot"):
                with st.spinner("Highlighting issues on PDF pages..."):
                    with tempfile.TemporaryDirectory() as tmp_ss_dir:
                        tmp_pdf = os.path.join(tmp_ss_dir, "input.pdf")
                        tmp_xlsx = os.path.join(tmp_ss_dir, f"{base_rep}_QC_Report_With_Screenshots.xlsx")
                        with open(tmp_pdf, "wb") as f:
                            f.write(st.session_state["saved_pdf_bytes"])

                        export_issues_to_excel(
                            issues=st.session_state["qc_issues"],
                            excel_out_path=tmp_xlsx,
                            pdf_path=tmp_pdf,
                            spine_files=st.session_state["qc_spine"],
                            work_dir=tmp_ss_dir,
                            include_screenshots=True
                        )
                        with open(tmp_xlsx, "rb") as f:
                            st.session_state["excel_bytes_with_ss"] = f.read()
                st.rerun()
        else:
            st.download_button(
                label="Issues With Screenshot",
                data=st.session_state["excel_bytes_with_ss"],
                file_name=f"{base_rep}_QC_Report_With_Screenshots.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

st.markdown(TAGLINE_HTML, unsafe_allow_html=True)
