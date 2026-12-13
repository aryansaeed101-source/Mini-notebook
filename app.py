import io
import time

import streamlit as st
from google import genai
from google.genai import types
from gtts import gTTS

from editor import parse_changes, edit_docx, edit_pdf

MODELS = ["gemini-3.8-flash", "gemini-3.5-flash"]  # second is the backup
RULE = "Use only what is in the source. Do not add your own facts. Write in simple English."


def ask_gemini(source):
    client = genai.Client(api_key=api_key)
    content = types.Content(parts=[source, types.Part(text="Summarize this. " + RULE)])
    fast = types.GenerateContentConfig(
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
        thinking_config=types.ThinkingConfig(thinking_level="low"),
    )
    tries = [(model, wait) for model in MODELS for wait in (5, 10)]
    for number, (model, wait) in enumerate(tries, 1):
        try:
            return client.models.generate_content(model=model, contents=content, config=fast).text
        except Exception as error:
            if "503" not in str(error) or number == len(tries):
                raise
            time.sleep(wait)


def summarize(source):
    try:
        with st.spinner("Summarizing... long videos take a while"):
            st.session_state.summary = ask_gemini(source)
    except Exception as error:
        st.error(f"Could not summarize: {error}")


st.title("My Notebook")

try:
    api_key = st.secrets["GEMINI_API_KEY"]
except Exception:
    api_key = st.sidebar.text_input("Gemini API key", type="password").strip()
    st.sidebar.caption("Paste your key here, then press Enter.")
video_tab, edit_tab, audio_tab = st.tabs(["YouTube summary", "Name editor", "Audio overview"])

with video_tab:
    url = st.text_input("Paste a public YouTube link")
    if st.button("Summarize video") and url:
        summarize(types.Part(file_data=types.FileData(file_uri=url.strip())))

with edit_tab:
    st.write("Only the names you list are changed. Nothing else.")
    file = st.file_uploader("Upload a Word or PDF file", type=["docx", "pdf"])
    text = st.text_area("Changes (one per line)", placeholder="Ali = Ahmed\nSara = Hina")
    if st.button("Apply changes"):
        changes = parse_changes(text)
        if not file or not changes:
            st.warning("Upload a file and write at least one change like: Ali = Ahmed")
        else:
            notes = []
            if file.name.lower().endswith(".pdf"):
                result, counts, notes = edit_pdf(file.getvalue(), changes)
            else:
                result, counts = edit_docx(file.getvalue(), changes)
            for note in notes:
                st.info(note)
            for old, n in counts.items():
                st.write(f"**{old}** → **{changes[old]}**: {n} place(s)")
            st.download_button("Download edited file", result, "edited_" + file.name)

with audio_tab:
    st.write("Listen to your video summary, or summarize a PDF first.")
    pdf = st.file_uploader("Upload a PDF (optional)", type=["pdf"])
    if st.button("Summarize PDF") and pdf:
        summarize(types.Part.from_bytes(data=pdf.getvalue(), mime_type="application/pdf"))
    if st.button("Create audio") and "summary" in st.session_state:
        audio = io.BytesIO()
        gTTS(st.session_state.summary.replace("*", "").replace("#", "")).write_to_fp(audio)
        st.audio(audio.getvalue(), format="audio/mp3")

if "summary" in st.session_state:
    st.subheader("Summary")
    st.markdown(st.session_state.summary)
