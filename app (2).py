import streamlit as st
from editor import parse_changes, edit_docx

st.title("Exact Name Editor")
st.write("Only the names you list are changed. Nothing else.")

file = st.file_uploader("Upload a Word file", type=["docx"])
text = st.text_area("Changes (one per line)", placeholder="Ali = Ahmed\nSara = Hina")

if st.button("Apply changes"):
    changes = parse_changes(text)
    if not file or not changes:
        st.warning("Upload a file and write at least one change like: Ali = Ahmed")
    else:
        result, counts = edit_docx(file.getvalue(), changes)
        for old, n in counts.items():
            st.write(f"**{old}** → **{changes[old]}**: {n} place(s)")
        st.download_button("Download edited file", result, "edited_" + file.name)
