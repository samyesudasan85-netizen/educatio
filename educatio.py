import os
import sqlite3
import streamlit as st
from pypdf import PdfReader
from dotenv import load_dotenv
from google import genai
from google.genai import types

# 1. Load API key from .env
load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

# 2. Setup lightweight SQLite database for Student Progress & Escalations
conn = sqlite3.connect("edu_tracker.db", check_same_thread=False)
conn.execute("CREATE TABLE IF NOT EXISTS progress (topic TEXT, status TEXT)")
conn.execute("CREATE TABLE IF NOT EXISTS escalations (question TEXT, reason TEXT)")
conn.commit()

st.set_page_config(page_title="EduAgent AI - AURA-X 2026", layout="wide")
st.title("🎓 Multilingual AI Tutor & Teacher Assistant")

# Sidebar: Upload Notes & Select Language
with st.sidebar:
    st.header("1. Knowledge Base (RAG)")
    uploaded_pdf = st.file_uploader("Upload Lecture Notes / Syllabus (PDF)", type="pdf")
    language = st.selectbox("2. Preferred Language", ["English", "Tamil", "Hindi"])
    
    st.divider()
    st.header("📊 Student Progress")
    rows = conn.execute("SELECT topic, status FROM progress").fetchall()
    for topic, status in rows[-5:]:
        st.write(f"- **{topic}**: {status}")

# Extract text from uploaded PDF
notes_text = ""
if uploaded_pdf:
    reader = PdfReader(uploaded_pdf)
    for i, page in enumerate(reader.pages):
        notes_text += f"\n--- Page {i+1} ---\n" + (page.extract_text() or "")
    st.sidebar.success(f"Loaded {len(reader.pages)} pages!")

# Main Tabs: Student Tutor vs Teacher Escalation Dashboard
tab1, tab2 = st.tabs(["💬 Student Tutor & Quiz", "👩‍🏫 Teacher Escalation Queue"])

with tab1:
    mode = st.radio("Choose Action:", ["Ask a Doubt (Cited RAG)", "Generate Practice Quiz"], horizontal=True)
    user_query = st.text_input("Enter your topic or question:")

    if st.button("Run AI Agent") and user_query:
        if not notes_text:
            st.warning("Please upload a PDF in the sidebar first!")
        else:
            with st.spinner("Agent analyzing syllabus & generating response..."):
                if mode == "Ask a Doubt (Cited RAG)":
                    prompt = f"""
                    You are an intelligent academic tutor. Answer the student's question ONLY using the lecture notes below.
                    - Respond in {language}.
                    - Always cite the exact Page Number from the notes.
                    - If the answer is NOT in the notes, reply strictly with: ESCALATE_TO_TEACHER
                    
                    LECTURE NOTES:
                    {notes_text[:25000]}
                    
                    STUDENT QUESTION: {user_query}
                    """
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=prompt
                    )
                    if "ESCALATE_TO_TEACHER" in response.text:
                        conn.execute("INSERT INTO escalations VALUES (?, ?)", (user_query, "Out of syllabus / needs teacher review"))
                        conn.commit()
                        st.error("⚠️ Topic not found in syllabus. Automatically escalated to your Teacher Dashboard!")
                    else:
                        conn.execute("INSERT INTO progress VALUES (?, ?)", (user_query[:30], "Doubt Resolved"))
                        conn.commit()
                        st.markdown(response.text)

                else:
                    prompt = f"""
                    Create a 3-question multiple-choice quiz with answers and explanations based ONLY on these notes.
                    Write the entire quiz in {language}. Topic focus: {user_query}
                    
                    LECTURE NOTES:
                    {notes_text[:25000]}
                    """
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=prompt
                    )
                    conn.execute("INSERT INTO progress VALUES (?, ?)", (f"Quiz: {user_query[:25]}", "Completed"))
                    conn.commit()
                    st.markdown(response.text)

with tab2:
    st.subheader("Questions Escalated to Teacher")
    esc_rows = conn.execute("SELECT question, reason FROM escalations").fetchall()
    if not esc_rows:
        st.info("No escalated doubts yet. The AI handled all syllabus questions!")
    else:
        for q, r in esc_rows:
            st.warning(f"**Student Question:** {q} — *{r}*")