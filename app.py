import os
import tempfile
import streamlit as st
from haremi_fl_qc import run_full_qc

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_JAR = os.path.join(BASE_DIR, "epubcheck-5.3.0", "epubcheck.jar")
CLOUD_JAR = "/opt/epubcheck-5.3.0/epubcheck.jar"
EPUBCHECK_JAR = CLOUD_JAR if os.path.exists(CLOUD_JAR) else LOCAL_JAR

st.set_page_config(page_title="Haremi Fixed Layout EPUB — QC Validator", layout="wide")

# ==========================================
# COMPACT BLUE BENTO UI CUSTOM CSS
# ==========================================
st.markdown("""
<style>
    .stApp {
        background-color: #EFF6FF;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 1.2rem;
    }

    /* Compact Centered Logo + Title Pill Banner */
    .bento-hero-wrap {
        display: flex;
        justify-content: center;
        margin-bottom: 16px;
    }
    .bento-hero {
        background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 100%);
        color: #FFFFFF;
        padding: 10px 24px;
        border-radius: 50px;
        box-shadow: 0 6px 16px -4px rgba(30, 58, 138, 0.25);
        display: inline-flex;
        align-items: center;
        gap: 12px;
    }
    .bento-logo {
        width: 32px;
        height: 32px;
        background: rgba(255, 255, 255, 0.16);
        border: 1px solid rgba(255, 255, 255, 0.3);
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
    }
    .bento-hero h1 {
        margin: 0;
        padding: 0;
        font-size: 17px;
        font-weight: 700;
        letter-spacing: -0.2px;
        color: #FFFFFF;
        white-space: nowrap;
    }

    /* Grouped Background Container for 7-Module Strip */
    .bento-strip-container {
        background: linear-gradient(180deg, #DBEAFE 0%, #E0E7FF 100%);
        border: 1px solid #BFDBFE;
        border-radius: 16px;
        padding: 14px;
        margin-bottom: 16px;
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
        transition: transform 0.15s ease;
    }
    .check-pill:hover {
        transform: translateY(-2px);
        border-color: #60A5FA;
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

    /* Bento Cards */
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

    /* File Uploader Styling */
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
        padding: 12px 24px;
        font-weight: 600;
        font-size: 14px;
        width: 100%;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.3);
        transition: all 0.2s ease;
    }
    div.stButton > button[kind="primary"]:hover, div.stDownloadButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.4);
        color: #FFFFFF;
    }
</style>
""", unsafe_allow_html=True)

# Reusable Header HTML with Custom SVG Book + Checkmark Logo
HERO_HEADER_HTML = """
<div class="bento-hero-wrap">
    <div class="bento-hero">
        <div class="bento-logo">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>
                <polyline points="9 11 11.5 13.5 16 9"></polyline>
            </svg>
        </div>
        <h1>Haremi Fixed Layout EPUB — QC Validator</h1>
    </div>
</div>
"""

# ==========================================
# TEAM PASSWORD LOGIN
# ==========================================
TEAM_PASSWORD = os.environ.get("TEAM_PASSWORD", "Haremi@2026")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.markdown(HERO_HEADER_HTML, unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        st.markdown('<div class="bento-card"><div class="bento-card-title">Team Authentication</div>', unsafe_allow_html=True)
        pwd = st.text_input("Enter Access Password", type="password", placeholder="••••••••")
        if st.button("Login to QC Validator", type="primary"):
            if pwd == TEAM_PASSWORD:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Invalid password. Please contact your QC Lead.")
        st.markdown('</div>', unsafe_allow_html=True)
    st.stop()

# ==========================================
# MAIN QC VALIDATOR DASHBOARD
# ==========================================
st.markdown(HERO_HEADER_HTML, unsafe_allow_html=True)

# 7-Module Bento Strip inside Soft Blue Container
checks = [
    ("01. Metadata", "ISBN, Title, Lang, Author"),
    ("02. Pagination", "Page & Word Count Sync"),
    ("03. TOC & Links", "Labels & Target Anchors"),
    ("04. WCAG 2.1 CCA", "4.5:1 Contrast Ratio"),
    ("05. NVDA Speech", "Word-by-Word Spacing"),
    ("06. EPUBCheck", "v5.3.0 Spec Validation"),
    ("07. DAISY Ace", "A11y Audit & Compliance"),
]

pills_html = '<div class="bento-strip-container">'
for title, desc in checks:
    pills_html += f"""
        <div class="check-pill">
            <div class="check-pill-title">{title}</div>
            <div class="check-pill-desc">{desc}</div>
        </div>
    """
pills_html += '</div>'
st.markdown(pills_html, unsafe_allow_html=True)

# Bento Upload Grid
u_col1, u_col2 = st.columns(2)
with u_col1:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 1 — Input PDF</div>', unsafe_allow_html=True)
    pdf_file = st.file_uploader("Upload Input PDF", type=["pdf"], label_visibility="collapsed")
with u_col2:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 2 — Output EPUB</div>', unsafe_allow_html=True)
    epub_file = st.file_uploader("Upload Output EPUB", type=["epub"], label_visibility="collapsed")

st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

# Run Validation
if st.button("Run QC Validation", type="primary"):
    if not pdf_file or not epub_file:
        st.warning("Please upload both Input PDF and Output EPUB files.")
    else:
        with st.spinner("Running 7-Point QC & Accessibility Audit..."):
            with tempfile.TemporaryDirectory() as tmpdir:
                pdf_path = os.path.join(tmpdir, pdf_file.name)
                epub_path = os.path.join(tmpdir, epub_file.name)
                report_name = f"{os.path.splitext(epub_file.name)[0]}_QC_Report.xlsx"
                excel_path = os.path.join(tmpdir, report_name)

                with open(pdf_path, "wb") as f:
                    f.write(pdf_file.read())
                with open(epub_path, "wb") as f:
                    f.write(epub_file.read())

                df = run_full_qc(pdf_path, epub_path, EPUBCHECK_JAR, excel_path, tmpdir)

                with open(excel_path, "rb") as f:
                    st.session_state["excel_bytes"] = f.read()
                st.session_state["report_name"] = report_name
                st.session_state["epub_name"] = epub_file.name
                st.session_state["fail_count"] = len(df[df["Status"].isin(["FAIL", "ERROR", "FATAL"])])
                st.session_state["check_count"] = len(df[df["Status"].isin(["CHECK", "WARNING"])])
                st.session_state["is_clean"] = (len(df) == 1 and df.iloc[0]["Status"] == "PASS")
                st.session_state["cat_counts"] = df["Category"].apply(lambda x: x.split(" - ")[0]).value_counts().to_dict()

# Summary Cards & Direct Excel Download
if "excel_bytes" in st.session_state:
    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
    m1, m2, m3 = st.columns(3)
    with m1:
        st.markdown(f"""
            <div class="bento-card">
                <div class="bento-card-title">Validation Status</div>
                <div class="bento-metric-val" style="color: {'#16A34A' if st.session_state['is_clean'] else '#DC2626'};">
                    {'PASS' if st.session_state['is_clean'] else 'ISSUES FOUND'}
                </div>
                <div class="bento-metric-sub">{st.session_state['epub_name']}</div>
            </div>
        """, unsafe_allow_html=True)
    with m2:
        st.markdown(f"""
            <div class="bento-card">
                <div class="bento-card-title">Critical Fails / Errors</div>
                <div class="bento-metric-val" style="color: #DC2626;">{st.session_state['fail_count']}</div>
                <div class="bento-metric-sub">Logged in Excel report</div>
            </div>
        """, unsafe_allow_html=True)
    with m3:
        st.markdown(f"""
            <div class="bento-card">
                <div class="bento-card-title">Warnings / Manual Check</div>
                <div class="bento-metric-val" style="color: #D97706;">{st.session_state['check_count']}</div>
                <div class="bento-metric-sub">Logged in Excel report</div>
            </div>
        """, unsafe_allow_html=True)

    if not st.session_state["is_clean"] and st.session_state.get("cat_counts"):
        cat_items = list(st.session_state["cat_counts"].items())
        b_cols = st.columns(len(cat_items))
        for b_col, (cat_name, count) in zip(b_cols, cat_items):
            with b_col:
                st.markdown(f"""
                    <div class="check-pill">
                        <div class="check-pill-title">{cat_name}</div>
                        <div class="bento-metric-val" style="font-size:18px; color:#DC2626; margin-top:2px;">{count}</div>
                    </div>
                """, unsafe_allow_html=True)
        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

    d_col1, d_col2 = st.columns([4, 1])
    with d_col1:
        st.download_button(
            label=f"Download Formatted QC Report ({st.session_state['report_name']})",
            data=st.session_state["excel_bytes"],
            file_name=st.session_state["report_name"],
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
    with d_col2:
        if st.button("Clear / Reset"):
            for k in ["excel_bytes", "report_name", "epub_name", "fail_count", "check_count", "is_clean", "cat_counts"]:
                st.session_state.pop(k, None)
            st.rerun()
