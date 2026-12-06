import os
import tempfile
import streamlit as st
from haremi_fl_qc import run_full_qc

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_JAR = os.path.join(BASE_DIR, "epubcheck-5.3.0", "epubcheck.jar")
CLOUD_JAR = "/opt/epubcheck-5.3.0/epubcheck.jar"
EPUBCHECK_JAR = CLOUD_JAR if os.path.exists(CLOUD_JAR) else LOCAL_JAR

st.set_page_config(page_title="Haremi FL QC - Bento Studio", layout="wide")

# ==========================================
# BENTO UI CUSTOM CSS
# ==========================================
st.markdown("""
<style>
    /* Main Background */
    .stApp {
        background-color: #F4F6F9;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    /* Hide default Streamlit header/footer clutter */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    
    /* Bento Hero Banner */
    .bento-hero {
        background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%);
        color: #FFFFFF;
        padding: 28px 32px;
        border-radius: 20px;
        margin-bottom: 22px;
        box-shadow: 0 10px 25px -5px rgba(15, 23, 42, 0.15);
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .bento-hero h1 {
        margin: 0;
        font-size: 26px;
        font-weight: 700;
        letter-spacing: -0.5px;
        color: #F8FAFC;
    }
    .bento-hero p {
        margin: 6px 0 0 0;
        font-size: 14px;
        color: #94A3B8;
    }
    .bento-badge {
        background: rgba(56, 189, 248, 0.15);
        color: #38BDF8;
        border: 1px solid rgba(56, 189, 248, 0.3);
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
    }

    /* Bento Cards */
    .bento-card {
        background: #FFFFFF;
        border-radius: 18px;
        padding: 20px 22px;
        border: 1px solid #E2E8F0;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.03);
        margin-bottom: 16px;
    }
    .bento-card-title {
        font-size: 13px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #64748B;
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
        color: #64748B;
        margin-top: 4px;
    }

    /* Checklist Mini Bento Pill */
    .check-pill {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 14px 16px;
        text-align: center;
        box-shadow: 0 2px 6px rgba(0,0,0,0.02);
    }
    .check-pill-title {
        font-size: 13px;
        font-weight: 700;
        color: #1E293B;
    }
    .check-pill-desc {
        font-size: 11px;
        color: #64748B;
        margin-top: 3px;
    }

    /* File Uploader Styling */
    [data-testid="stFileUploader"] {
        background-color: #FFFFFF;
        padding: 18px;
        border-radius: 18px;
        border: 1.5px dashed #CBD5E1;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.02);
    }

    /* Primary Button */
    div.stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
        color: white;
        border: none;
        border-radius: 14px;
        padding: 12px 28px;
        font-weight: 600;
        font-size: 15px;
        width: 100%;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.3);
        transition: all 0.2s ease;
    }
    div.stButton > button[kind="primary"]:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 20px rgba(37, 99, 235, 0.4);
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# TEAM PASSWORD LOGIN (BENTO CARD)
# ==========================================
TEAM_PASSWORD = os.environ.get("TEAM_PASSWORD", "Haremi@2026")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.markdown("""
        <div class="bento-hero">
            <div>
                <h1>Haremi FL Automated QC Studio</h1>
                <p>Fixed Layout EPUB Quality Assurance & Accessibility Validation Suite</p>
            </div>
            <div class="bento-badge">TEAM PORTAL</div>
        </div>
    """, unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        st.markdown('<div class="bento-card"><div class="bento-card-title">Authentication Required</div>', unsafe_allow_html=True)
        pwd = st.text_input("Enter Team Access Password", type="password", placeholder="••••••••")
        if st.button("Access QC Workspace", type="primary"):
            if pwd == TEAM_PASSWORD:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Invalid password. Please contact your QC Lead.")
        st.markdown('</div>', unsafe_allow_html=True)
    st.stop()

# ==========================================
# MAIN BENTO DASHBOARD
# ==========================================
st.markdown("""
    <div class="bento-hero">
        <div>
            <h1>Haremi Fixed Layout EPUB — QC Dashboard</h1>
            <p>Automated Comparison: Input PDF vs Output FL EPUB | WCAG 2.1 | NVDA | EPUBCheck 5.3.0 | DAISY Ace</p>
        </div>
        <div class="bento-badge">LIVE WORKSPACE</div>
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
    st.markdown('<div class="bento-card-title">Step 1 — Source Reference</div>', unsafe_allow_html=True)
    pdf_file = st.file_uploader("Upload Input PDF", type=["pdf"], label_visibility="collapsed")
with u_col2:
    st.markdown('<div class="bento-card-title">Step 2 — Deliverable Package</div>', unsafe_allow_html=True)
    epub_file = st.file_uploader("Upload Output EPUB", type=["epub"], label_visibility="collapsed")

st.markdown("<br>", unsafe_allow_html=True)

# Action Trigger
run_btn = st.button("Run Full 7-Point QC Validation", type="primary")

if run_btn:
    if not pdf_file or not epub_file:
        st.warning("Please upload both Input PDF and Output EPUB files to start validation.")
    else:
        with st.spinner("Analyzing Metadata, Pagination, TOC, WCAG Contrast, NVDA Spans, EPUBCheck & DAISY Ace..."):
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

                # Calculate Bento KPI Stats
                total_rows = len(df)
                fail_count = len(df[df["Status"].isin(["FAIL", "ERROR", "FATAL"])])
                check_count = len(df[df["Status"].isin(["CHECK", "WARNING"])])
                is_clean = (total_rows == 1 and df.iloc[0]["Status"] == "PASS")

                st.markdown("<br>", unsafe_allow_html=True)
                st.markdown('<div class="bento-card-title">Validation Summary Overview</div>', unsafe_allow_html=True)

                m1, m2, m3, m4 = st.columns(4)
                with m1:
                    st.markdown(f"""
                        <div class="bento-card">
                            <div class="bento-card-title">Overall Status</div>
                            <div class="bento-metric-val" style="color: {'#16A34A' if is_clean else '#DC2626'};">
                                {'PASS' if is_clean else 'ISSUES FOUND'}
                            </div>
                            <div class="bento-metric-sub">{epub_file.name}</div>
                        </div>
                    """, unsafe_allow_html=True)
                with m2:
                    st.markdown(f"""
                        <div class="bento-card">
                            <div class="bento-card-title">Critical Fails / Errors</div>
                            <div class="bento-metric-val" style="color: #DC2626;">{fail_count}</div>
                            <div class="bento-metric-sub">Must fix before delivery</div>
                        </div>
                    """, unsafe_allow_html=True)
                with m3:
                    st.markdown(f"""
                        <div class="bento-card">
                            <div class="bento-card-title">Warnings / Manual Check</div>
                            <div class="bento-metric-val" style="color: #D97706;">{check_count}</div>
                            <div class="bento-metric-sub">Verify against source</div>
                        </div>
                    """, unsafe_allow_html=True)
                with m4:
                    st.markdown(f"""
                        <div class="bento-card">
                            <div class="bento-card-title">Export Report</div>
                            <div class="bento-metric-sub" style="margin-bottom: 10px;">Multi-sheet Excel ready</div>
                        </div>
                    """, unsafe_allow_html=True)
                    with open(excel_path, "rb") as f:
                        st.download_button(
                            label="Download Excel Report (.xlsx)",
                            data=f,
                            file_name=report_name,
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True
                        )

                # Detailed Bento Table Card
                st.markdown('<div class="bento-card"><div class="bento-card-title">Detailed Issue Log</div>', unsafe_allow_html=True)
                st.dataframe(df, use_container_width=True, height=400)
                st.markdown('</div>', unsafe_allow_html=True)
