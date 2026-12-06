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
# BLUE BENTO UI CUSTOM CSS
# ==========================================
st.markdown("""
<style>
    /* Soft Blue Page Background */
    .stApp {
        background-color: #EFF6FF;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    
    /* Royal Blue Centered Hero Banner */
    .bento-hero {
        background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 100%);
        color: #FFFFFF;
        padding: 32px 24px;
        border-radius: 20px;
        margin-bottom: 24px;
        box-shadow: 0 10px 25px -5px rgba(30, 58, 138, 0.25);
        text-align: center;
    }
    .bento-hero h1 {
        margin: 0;
        font-size: 28px;
        font-weight: 700;
        letter-spacing: -0.4px;
        color: #FFFFFF;
    }

    /* Bento Cards */
    .bento-card {
        background: #FFFFFF;
        border-radius: 18px;
        padding: 22px 24px;
        border: 1px solid #BFDBFE;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.06);
        margin-bottom: 16px;
        text-align: center;
    }
    .bento-card-title {
        font-size: 13px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #1E40AF;
        margin-bottom: 8px;
    }
    .bento-metric-val {
        font-size: 28px;
        font-weight: 800;
        color: #0F172A;
        line-height: 1.1;
    }
    .bento-metric-sub {
        font-size: 12px;
        color: #475569;
        margin-top: 6px;
    }

    /* Checklist Mini Bento Pill */
    .check-pill {
        background: #FFFFFF;
        border: 1px solid #BFDBFE;
        border-radius: 14px;
        padding: 14px 12px;
        text-align: center;
        box-shadow: 0 2px 8px rgba(37, 99, 235, 0.05);
    }
    .check-pill-title {
        font-size: 13px;
        font-weight: 700;
        color: #1E3A8A;
    }
    .check-pill-desc {
        font-size: 11px;
        color: #475569;
        margin-top: 3px;
    }

    /* File Uploader Styling */
    [data-testid="stFileUploader"] {
        background-color: #FFFFFF;
        padding: 18px;
        border-radius: 18px;
        border: 1.5px dashed #93C5FD;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.04);
    }

    /* Primary & Download Buttons */
    div.stButton > button[kind="primary"], div.stDownloadButton > button {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
        color: #FFFFFF;
        border: none;
        border-radius: 14px;
        padding: 14px 28px;
        font-weight: 600;
        font-size: 15px;
        width: 100%;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.3);
        transition: all 0.2s ease;
    }
    div.stButton > button[kind="primary"]:hover, div.stDownloadButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 20px rgba(37, 99, 235, 0.4);
        color: #FFFFFF;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# TEAM PASSWORD LOGIN
# ==========================================
TEAM_PASSWORD = os.environ.get("TEAM_PASSWORD", "Haremi@2026")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.markdown("""
        <div class="bento-hero">
            <h1>Haremi Fixed Layout EPUB — QC Validator</h1>
        </div>
    """, unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        st.markdown('<div class="bento-card"><div class="bento-card-title">Team Login</div>', unsafe_allow_html=True)
        pwd = st.text_input("Enter Team Access Password", type="password", placeholder="••••••••")
        if st.button("Access QC Validator", type="primary"):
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
st.markdown("""
    <div class="bento-hero">
        <h1>Haremi Fixed Layout EPUB — QC Validator</h1>
    </div>
""", unsafe_allow_html=True)

# 7-Module Bento Strip
checks = [
    ("01. Metadata", "ISBN, Title, Lang, Author"),
    ("02. Pagination", "Page & Word Count Sync"),
    ("03. TOC & Links", "Labels & Target Anchors"),
    ("04. WCAG 2.1 CCA", "4.5:1 Contrast Ratio"),
    ("05. NVDA Speech", "Word-by-Word Spacing"),
    ("06. EPUBCheck", "v5.3.0 Spec Validation"),
    ("07. DAISY Ace", "A11y Audit & Compliance"),
]
cols = st.columns(7)
for col, (title, desc) in zip(cols, checks):
    with col:
        st.markdown(f"""
            <div class="check-pill">
                <div class="check-pill-title">{title}</div>
                <div class="check-pill-desc">{desc}</div>
            </div>
        """, unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# Bento Upload Grid
u_col1, u_col2 = st.columns(2)
with u_col1:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 1 — Input PDF</div>', unsafe_allow_html=True)
    pdf_file = st.file_uploader("Upload Input PDF", type=["pdf"], label_visibility="collapsed")
with u_col2:
    st.markdown('<div class="bento-card-title" style="text-align:left;">Step 2 — Output EPUB</div>', unsafe_allow_html=True)
    epub_file = st.file_uploader("Upload Output EPUB", type=["epub"], label_visibility="collapsed")

st.markdown("<br>", unsafe_allow_html=True)

# Run Validation
if st.button("Run QC Validation", type="primary"):
    if not pdf_file or not epub_file:
        st.warning("Please upload both Input PDF and Output EPUB files.")
    else:
        with st.spinner("Validating files & generating Excel report..."):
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

                # Store Excel bytes in session_state so download button stays active
                with open(excel_path, "rb") as f:
                    st.session_state["excel_bytes"] = f.read()
                st.session_state["report_name"] = report_name
                st.session_state["epub_name"] = epub_file.name
                st.session_state["fail_count"] = len(df[df["Status"].isin(["FAIL", "ERROR", "FATAL"])])
                st.session_state["check_count"] = len(df[df["Status"].isin(["CHECK", "WARNING"])])
                st.session_state["is_clean"] = (len(df) == 1 and df.iloc[0]["Status"] == "PASS")

# Show Summary & Direct Excel Download Card
if "excel_bytes" in st.session_state:
    st.markdown("<br>", unsafe_allow_html=True)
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

    st.download_button(
        label=f"Download QC Report ({st.session_state['report_name']})",
        data=st.session_state["excel_bytes"],
        file_name=st.session_state["report_name"],
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True
    )
