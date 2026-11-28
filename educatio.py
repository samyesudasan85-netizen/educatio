"""Educatio AI: a multilingual, student-friendly study workspace."""

import hashlib
import io
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from google.genai.errors import APIError
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError
from streamlit.errors import StreamlitSecretNotFoundError

from core.ai_engine import (
    chat_with_tutor,
    generate_practice_quiz,
    search_topic_web_and_youtube,
)
from core.database import Database
from core.theme import PRESETS, generate_theme_css


load_dotenv()
st.set_page_config(
    page_title="Educatio AI | Study Workspace",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_database() -> Database:
    return Database()


database = get_database()
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

st.markdown(
    """
    <div style="padding: 0.6rem 0 1rem;">
      <div style="font-size: 0.88rem; font-weight: 700; opacity: 0.7;">
        YOUR PERSONAL LEARNING SPACE
      </div>
      <h1 style="margin: 0.15rem 0;">🎓 Educatio AI</h1>
      <div style="font-size: 1.05rem; opacity: 0.78;">
        Learn at your pace. Ask freely. Make every study session count.
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)


def folder_label(folder: dict) -> str:
    return f"{folder['name']} · #{folder['id']}"


folders = database.list_folders()
folder_labels = {folder_label(folder): folder["id"] for folder in folders}

with st.sidebar:
    st.title("📚 My Workspace")
    language = st.selectbox("Study language", ["English", "Tamil", "Hindi"])
    selected_folder_label = st.selectbox(
        "Current subject folder",
        list(folder_labels),
        key="workspace_folder",
    )
    active_folder_id = folder_labels[selected_folder_label]
    st.divider()
    st.subheader("📄 Study materials")
    uploaded_file = st.file_uploader(
        "Upload lecture notes or a syllabus",
        type=["pdf"],
        help="PDFs are saved locally and remain available after reloads.",
        key="pdf_upload",
    )

    if uploaded_file is not None:
        pdf_bytes = uploaded_file.getvalue()
        upload_fingerprint = hashlib.sha256(pdf_bytes).hexdigest()
        processed_uploads = st.session_state.setdefault("processed_uploads", set())
        if upload_fingerprint not in processed_uploads:
            try:
                reader = PdfReader(io.BytesIO(pdf_bytes))
                original_name = os.path.basename(uploaded_file.name.replace("\\", "/"))
                extracted_pages = [
                    f"[Source: {original_name} | Page {page_number}]\n"
                    f"{page.extract_text() or ''}"
                    for page_number, page in enumerate(reader.pages, start=1)
                ]
                extracted_text = "\n\n".join(extracted_pages)
                document_id = database.save_document(
                    active_folder_id, original_name, extracted_text
                )
                try:
                    (UPLOAD_DIR / f"{document_id}.pdf").write_bytes(pdf_bytes)
                except OSError:
                    database.delete_document(document_id)
                    raise
                processed_uploads.add(upload_fingerprint)
                database.log_activity("PDF uploaded", original_name)
                st.success(f"Saved {original_name} ({len(reader.pages)} pages).")
            except (PdfReadError, FileNotDecryptedError, ValueError, OSError) as error:
                st.error(f"Could not read or save this PDF: {error}")

    available_documents = database.list_documents(active_folder_id)
    if available_documents:
        st.caption("Select the files to use in your AI study chat.")
        active_documents = []
        for document in available_documents:
            is_active = st.checkbox(
                document["filename"],
                key=f"active_document_{document['id']}",
            )
            if is_active:
                active_documents.append(document)
    else:
        active_documents = []
        st.info("Upload a PDF or start a topic search without one.")

    st.divider()
    st.subheader("🔑 Gemini access")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        try:
            api_key = str(st.secrets["GEMINI_API_KEY"]).strip()
        except (KeyError, StreamlitSecretNotFoundError):
            api_key = ""
    if not api_key:
        api_key = st.text_input(
            "Gemini API key",
            type="password",
            help="Used only for this session. Add GEMINI_API_KEY to .env for convenience.",
            key="gemini_api_key_input",
        ).strip()
    if api_key:
        st.caption("AI features are ready.")
    else:
        st.caption("Add a Gemini API key to enable tutor, search, and quiz features.")

    st.divider()
    with st.expander("🎨 Customize Theme", expanded=False):
        theme_names = [*PRESETS, "Custom"]
        theme_name = st.selectbox(
            "Choose a look",
            theme_names,
            key="theme_choice",
        )
        if st.session_state.get("applied_theme") != theme_name:
            if theme_name in PRESETS:
                preset = PRESETS[theme_name]
                st.session_state["theme_bg_color"] = preset["bg_color"]
                st.session_state["theme_sidebar_color"] = preset["sidebar_color"]
                st.session_state["theme_accent_color"] = preset["accent_color"]
            st.session_state["applied_theme"] = theme_name
        bg_color = st.color_picker(
            "Background Color", key="theme_bg_color"
        )
        sidebar_color = st.color_picker(
            "Sidebar Color", key="theme_sidebar_color"
        )
        accent_color = st.color_picker(
            "Accent Color", key="theme_accent_color"
        )

st.markdown(
    generate_theme_css(bg_color, sidebar_color, accent_color),
    unsafe_allow_html=True,
)

study_chat_tab, search_tab, organize_tab, history_tab = st.tabs(
    [
        "💬 AI Study Chat & Quiz",
        "🔍 Topic Search",
        "🗂️ Organize & Rename",
        "📜 Activity & Teacher Queue",
    ]
)

with study_chat_tab:
    sessions = database.list_chat_sessions(active_folder_id)
    if not sessions:
        initial_session_id = database.create_chat_session(
            active_folder_id, "New chat"
        )
        sessions = database.list_chat_sessions(active_folder_id)
        st.session_state["active_chat_id"] = initial_session_id

    session_ids = [session["id"] for session in sessions]
    selector_key = f"chat_tab_selector_{active_folder_id}"
    if st.session_state.get(selector_key) not in session_ids:
        active_id = st.session_state.get("active_chat_id")
        st.session_state[selector_key] = (
            active_id if active_id in session_ids else session_ids[0]
        )

    def add_chat_tab() -> None:
        new_id = database.create_chat_session(active_folder_id, "New chat")
        database.log_activity("Chat created", f"Chat #{new_id}")
        st.session_state["active_chat_id"] = new_id
        st.session_state[selector_key] = new_id

    tab_columns = st.columns([5, 1])
    with tab_columns[0]:
        selected_session_id = st.radio(
            "Your chat tabs",
            session_ids,
            format_func=lambda value: next(
                session["title"]
                for session in sessions
                if session["id"] == value
            ),
            horizontal=True,
            label_visibility="collapsed",
            key=selector_key,
        )
    with tab_columns[1]:
        st.button(
            "＋ New Chat Tab",
            use_container_width=True,
            on_click=add_chat_tab,
        )

    st.session_state["active_chat_id"] = selected_session_id
    active_session = next(
        session for session in sessions if session["id"] == selected_session_id
    )
    messages = database.fetch_chat_messages(selected_session_id)
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    selected_text = "\n\n".join(
        f"Document: {document['filename']}\n{document['extracted_text']}"
        for document in active_documents
    )
    if active_documents:
        st.caption(f"Using {len(active_documents)} selected document(s).")
    else:
        st.caption("No documents selected — ask a general study question.")

    prompt = st.chat_input("Ask a question, explore an idea, or clarify a doubt")
    if prompt:
        database.append_chat_message(selected_session_id, "user", prompt)
        database.log_activity("Study question", prompt)
        with st.chat_message("user"):
            st.markdown(prompt)
        if active_session["title"] == "New chat":
            database.rename_chat_session(selected_session_id, prompt[:48])
        try:
            with st.spinner("Your tutor is thinking..."):
                answer = chat_with_tutor(
                    prompt,
                    messages,
                    selected_text,
                    language,
                    api_key=api_key or None,
                )
            with st.chat_message("assistant"):
                if "ESCALATE_TO_TEACHER" in answer:
                    reason = "The selected study materials do not support this syllabus-specific question."
                    database.log_escalation(prompt, reason)
                    database.log_activity("Teacher escalation", prompt)
                    display_answer = answer.replace("ESCALATE_TO_TEACHER", "").strip()
                    st.warning(
                        "This needs a teacher's syllabus-specific guidance. "
                        "Your question has been added to the Teacher Queue."
                    )
                    st.markdown(display_answer)
                    database.append_chat_message(
                        selected_session_id, "assistant", display_answer
                    )
                else:
                    st.markdown(answer)
                    database.append_chat_message(
                        selected_session_id, "assistant", answer
                    )
                    database.log_activity("Doubt resolved", prompt)
        except (APIError, ValueError, RuntimeError) as error:
            st.error(f"The tutor could not respond: {error}")

    st.divider()
    st.subheader("🧠 Quick practice")
    quiz_topic = st.text_input(
        "Quiz topic",
        value=active_session["title"]
        if active_session["title"] != "New chat"
        else "",
        key=f"quiz_topic_{selected_session_id}",
        placeholder="For example: photosynthesis",
    )
    if st.button(
        "✨ Generate 3-Question Quiz",
        disabled=not quiz_topic.strip(),
        key=f"generate_quiz_{selected_session_id}",
    ):
        try:
            with st.spinner("Creating your practice quiz..."):
                quiz = generate_practice_quiz(
                    quiz_topic,
                    selected_text,
                    language,
                    api_key=api_key or None,
                )
            database.append_chat_message(selected_session_id, "assistant", quiz)
            database.log_activity("Quiz generated", quiz_topic)
            st.markdown(quiz)
        except (APIError, ValueError, RuntimeError) as error:
            st.error(f"The quiz could not be generated: {error}")

with search_tab:
    st.subheader("Explore a topic on the web")
    st.write(
        "Get a student-friendly explanation, reliable web reading, and video "
        "tutorials. You do not need to upload a PDF."
    )
    with st.form("topic_search_form"):
        search_topic = st.text_input(
            "What would you like to understand?",
            placeholder="e.g., Simple Present Tense, Photosynthesis, Newton's Laws...",
        )
        search_submitted = st.form_submit_button(
            "🔍 Search the web", type="primary"
        )
    if search_submitted and search_topic.strip():
        try:
            with st.spinner("Searching the live web for helpful sources..."):
                result = search_topic_web_and_youtube(
                    search_topic.strip(),
                    language,
                    active_doc_context=selected_text,
                    api_key=api_key or None,
                )
            st.session_state["topic_search_result"] = result
            database.log_activity("Topic searched", search_topic.strip())
        except (APIError, ValueError, RuntimeError) as error:
            st.error(f"Topic search could not be completed: {error}")

    search_result = st.session_state.get("topic_search_result")
    if search_result:
        st.markdown(f"### {search_result['topic']}")
        if search_result.get("search_notice"):
            st.info(search_result["search_notice"])
        st.markdown(search_result["summary"])
        st.markdown("#### ▶️ Relevant YouTube Videos")
        if search_result["videos"]:
            for video in search_result["videos"]:
                st.link_button(video["title"], video["url"])
        else:
            st.info("No direct YouTube videos were returned for this search.")
        st.markdown("#### 📖 Web Articles")
        if search_result["articles"]:
            for article in search_result["articles"]:
                st.link_button(article["title"], article["url"])
        else:
            st.info("No web article links were returned for this search.")

with organize_tab:
    st.subheader("Keep your study space tidy")
    with st.form("create_folder_form"):
        new_folder_name = st.text_input(
            "Create a subject folder", placeholder="For example: Biology"
        )
        create_folder_submitted = st.form_submit_button("＋ Create folder")
    if create_folder_submitted:
        if new_folder_name.strip():
            folder_id = database.create_folder(new_folder_name.strip())
            database.log_activity("Folder created", new_folder_name.strip())
            st.success("Folder created. Select it from the sidebar to use it.")
            st.rerun()
        else:
            st.warning("Enter a folder name first.")

    folders = database.list_folders()
    folder_ids = [folder["id"] for folder in folders]
    folder_names_by_id = {folder["id"]: folder["name"] for folder in folders}

    st.markdown("#### 📁 Folders")
    selected_manage_folder = st.selectbox(
        "Choose a folder",
        folder_ids,
        format_func=lambda value: folder_names_by_id[value],
        key="manage_folder_id",
    )
    with st.form("rename_folder_form"):
        renamed_folder = st.text_input(
            "Rename folder",
            value=folder_names_by_id[selected_manage_folder],
            key=f"rename_folder_{selected_manage_folder}",
        )
        rename_folder_submitted = st.form_submit_button("Save folder name")
    if rename_folder_submitted:
        if renamed_folder.strip():
            database.rename_folder(selected_manage_folder, renamed_folder)
            database.log_activity("Folder renamed", renamed_folder)
            st.rerun()
        else:
            st.warning("Folder name cannot be empty.")

    if st.button(
        "🗑️ Delete selected folder",
        key=f"delete_folder_{selected_manage_folder}",
    ):
        for document in database.list_documents(selected_manage_folder):
            stored_pdf = UPLOAD_DIR / f"{document['id']}.pdf"
            if stored_pdf.exists():
                stored_pdf.unlink()
        if database.delete_folder(selected_manage_folder):
            database.log_activity(
                "Folder deleted", folder_names_by_id[selected_manage_folder]
            )
            st.rerun()

    st.markdown("#### 💬 Chat tabs")
    all_sessions = database.list_chat_sessions()
    if all_sessions:
        session_titles = {
            session["id"]: session["title"] for session in all_sessions
        }
        managed_session_id = st.selectbox(
            "Choose a chat tab",
            list(session_titles),
            format_func=lambda value: session_titles[value],
            key="manage_chat_id",
        )
        with st.form("manage_chat_form"):
            renamed_chat = st.text_input(
                "Rename chat tab",
                value=session_titles[managed_session_id],
                key=f"rename_chat_{managed_session_id}",
            )
            destination_folder = st.selectbox(
                "Move chat to folder",
                folder_ids,
                format_func=lambda value: folder_names_by_id[value],
                key=f"move_chat_folder_{managed_session_id}",
            )
            rename_chat_submitted = st.form_submit_button("Save chat changes")
        if rename_chat_submitted:
            if renamed_chat.strip():
                database.rename_chat_session(managed_session_id, renamed_chat)
                database.move_chat_session(managed_session_id, destination_folder)
                database.log_activity("Chat updated", renamed_chat)
                st.rerun()
            else:
                st.warning("Chat title cannot be empty.")
        if st.button(
            "🗑️ Delete selected chat tab",
            key=f"delete_chat_{managed_session_id}",
        ):
            database.delete_chat_session(managed_session_id)
            database.log_activity("Chat deleted", session_titles[managed_session_id])
            st.rerun()
    else:
        st.info("Create a chat from the AI Study Chat tab.")

    st.markdown("#### 📄 Uploaded files")
    all_documents = database.list_documents()
    if all_documents:
        document_names = {
            document["id"]: document["filename"] for document in all_documents
        }
        managed_document_id = st.selectbox(
            "Choose an uploaded file",
            list(document_names),
            format_func=lambda value: document_names[value],
            key="manage_document_id",
        )
        document_folder = st.selectbox(
            "Move file to folder",
            folder_ids,
            format_func=lambda value: folder_names_by_id[value],
            key=f"move_document_folder_{managed_document_id}",
        )
        with st.form("manage_document_form"):
            renamed_document = st.text_input(
                "Rename uploaded file",
                value=document_names[managed_document_id],
                key=f"rename_document_{managed_document_id}",
            )
            document_change = st.form_submit_button("Save file changes")
        if document_change:
            if renamed_document.strip():
                database.rename_document(managed_document_id, renamed_document)
                database.move_document(managed_document_id, document_folder)
                database.log_activity("File updated", renamed_document)
                st.rerun()
            else:
                st.warning("File name cannot be empty.")
        if st.button(
            "🗑️ Delete selected file",
            key=f"delete_document_{managed_document_id}",
        ):
            stored_pdf = UPLOAD_DIR / f"{managed_document_id}.pdf"
            if stored_pdf.exists():
                stored_pdf.unlink()
            database.delete_document(managed_document_id)
            database.log_activity("File deleted", document_names[managed_document_id])
            st.rerun()
    else:
        st.info("Uploaded PDFs will appear here.")

with history_tab:
    history_column, teacher_column = st.columns(2)
    with history_column:
        st.subheader("📜 Recent activity")
        activity = database.fetch_activity_history(limit=100)
        if activity:
            for item in reversed(activity):
                st.markdown(f"**{item['action_type']}**")
                st.write(item["details"])
                st.caption(item["created_at"])
        else:
            st.info("Your searches, quizzes, and study milestones will show here.")

    with teacher_column:
        st.subheader("👩‍🏫 Teacher Queue")
        escalations = database.fetch_escalations(limit=100)
        if escalations:
            for escalation in escalations:
                with st.container(border=True):
                    st.markdown(f"**Question:** {escalation['question']}")
                    st.caption(escalation["reason"])
                    st.caption(escalation["created_at"])
        else:
            st.success("No questions waiting for teacher review.")
