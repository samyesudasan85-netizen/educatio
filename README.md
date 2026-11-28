# Educatio AI

Educatio AI is a multilingual study workspace built with Streamlit and Gemini.
Students can chat with an AI tutor, ask questions using selected PDF notes,
practice with quizzes, search web sources, and organize work by subject folder.

## Run locally

1. Install the packages listed in `requirements.txt`.
2. Set `GEMINI_API_KEY` in a local `.env` file, or enter it in the app sidebar.
3. Start the workspace:

   ```powershell
   python -m streamlit run educatio.py
   ```

The app stores folders, documents, conversations, activity, and teacher
escalations in `edu_tracker.db`. Uploaded PDFs are kept in `uploads/`; both are
local files and excluded from version control.
