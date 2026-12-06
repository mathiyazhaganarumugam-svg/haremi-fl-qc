import os
import tempfile
import streamlit as st
from haremi_fl_qc import run_full_qc

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_JAR = os.path.join(BASE_DIR, "epubcheck-5.3.0", "epubcheck.jar")
CLOUD_JAR = "/opt/epubcheck-5.3.0/epubcheck.jar"
EPUBCHECK_JAR = CLOUD_JAR if os.path.exists(CLOUD_JAR) else LOCAL_JAR

st.set_page_config(page_title="Haremi FL QC Portal", layout="wide")

# ==========================================
# TEAM PASSWORD PROTECTION
# ==========================================
TEAM_PASSWORD = os.environ.get("TEAM_PASSWORD", "Haremi@2026")  # Default password

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.title("Haremi Fixed Layout EPUB - QC Portal")
    pwd = st.text_input("Enter Team Access Password:", type="password")
    if st.button("Login"):
        if pwd == TEAM_PASSWORD:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("Wrong password. Please contact your QC Lead.")
    st.stop()  # Password correct-ah irundha mattum keela ulla app load aagum

# ==========================================
# MAIN QC APPLICATION
# ==========================================
st.title("Haremi Fixed Layout EPUB - Live QC Tool")
st.markdown("Input PDF matrum Output EPUB upload panni automatic-ah Excel QC Report download pannunga.")

col1, col2 = st.columns(2)
with col1:
    pdf_file = st.file_uploader("1. Upload Input PDF", type=["pdf"])
with col2:
    epub_file = st.file_uploader("2. Upload Output EPUB", type=["epub"])

if st.button("Start QC Validation", type="primary"):
    if not pdf_file or not epub_file:
        st.warning("Rendu files-ayum (Input PDF & Output EPUB) upload pannunga.")
    else:
        with st.spinner("Running Metadata, Pagination, TOC, WCAG CCA, NVDA, EPUBCheck & DAISY Ace..."):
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

                st.success(f"QC Completed! Total logged rows: {len(df)}")
                st.dataframe(df, use_container_width=True)

                with open(excel_path, "rb") as f:
                    st.download_button(
                        label="Download Full Excel QC Report",
                        data=f,
                        file_name=report_name,
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
