import asyncio
import base64
import random
import streamlit as st
import streamlit.components.v1 as components
import edge_tts
from google import genai
from google.genai import types

# --- Page Setup ---
st.set_page_config(page_title="DuoTalk Live", page_icon="🎙️", layout="centered")
st.title("🎙️ DuoTalk Live")
st.caption("Two AI speakers having a continuous spoken conversation on any topic.")

# --- Voice & Topic Options ---
VOICES = {
    "US Male (Andrew)": "en-US-AndrewNeural",
    "US Female (Ava)": "en-US-AvaNeural",
    "UK Male (Ryan)": "en-GB-RyanNeural",
    "UK Female (Sonia)": "en-GB-SoniaNeural",
    "Indian Male (Prabhat)": "en-IN-PrabhatNeural",
    "Indian Female (Neerja)": "en-IN-NeerjaNeural",
}

SURPRISE_TOPICS = [
    "Why humans love telling stories around a fire and in movies",
    "A teacher explaining the beauty of zero and infinity to a curious student",
    "How ancient history still shapes modern everyday life",
    "Two colleagues debating whether remote work changes friendship",
    "Why some English grammar rules confuse even native speakers",
    "What makes a travel destination unforgettable",
]

# --- Session State Initialization ---
if "running" not in st.session_state:
    st.session_state.running = False
if "history" not in st.session_state:
    st.session_state.history = []  # List of dicts: {"speaker": str, "text": str}
if "next_speaker" not in st.session_state:
    st.session_state.next_speaker = "A"
if "active_topic" not in st.session_state:
    st.session_state.active_topic = ""

# --- Settings Panel ---
with st.expander("⚙️ Speakers & Settings", expanded=not st.session_state.running):
    col1, col2 = st.columns(2)
    with col1:
        name_a = st.text_input("Speaker A Name", value="Alex")
        role_a = st.text_input("Speaker A Role", value="Curious conversationalist / student")
        voice_a_label = st.selectbox("Speaker A Voice", list(VOICES.keys()), index=0)
    with col2:
        name_b = st.text_input("Speaker B Name", value="Maya")
        role_b = st.text_input("Speaker B Role", value="Thoughtful expert / teacher")
        voice_b_label = st.selectbox("Speaker B Voice", list(VOICES.keys()), index=1)

    topic_input = st.text_input(
        "Topic (leave blank for a surprise topic)",
        placeholder="e.g., History of the Mughal Empire, English tenses, Science of sleep...",
    )
    nudge_input = st.text_input(
        "Optional nudge (steer them at any time)",
        placeholder="e.g., Ask a follow-up question or give a simple example",
    )

# --- Controls ---
btn1, btn2, btn3 = st.columns(3)
with btn1:
    if st.button("▶️ Start / Continue", use_container_width=True, type="primary"):
        if not st.session_state.active_topic:
            st.session_state.active_topic = (
                topic_input.strip() if topic_input.strip() else random.choice(SURPRISE_TOPICS)
            )
        st.session_state.running = True
        st.rerun()
with btn2:
    if st.button("⏹️ Stop", use_container_width=True):
        st.session_state.running = False
        st.rerun()
with btn3:
    if st.button("🗑️ Reset", use_container_width=True):
        st.session_state.running = False
        st.session_state.history = []
        st.session_state.next_speaker = "A"
        st.session_state.active_topic = ""
        st.rerun()

if st.session_state.active_topic:
    st.info(f"**Current topic:** {st.session_state.active_topic}")

# --- Helper Functions ---
async def synthesize_mp3_bytes(text: str, voice_id: str) -> bytes:
    """Generate MP3 audio bytes using edge-tts."""
    communicate = edge_tts.Communicate(text, voice_id)
    audio_chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_chunks.append(chunk["data"])
    return b"".join(audio_chunks)


def generate_next_turn(speaker_name: str, speaker_role: str, other_name: str) -> str:
    """Ask Gemini for the next short spoken turn."""
    api_key = st.secrets["GEMINI_API_KEY"]
    client = genai.Client(api_key=api_key)

    recent_lines = "\n".join(
        f"{item['speaker']}: {item['text']}" for item in st.session_state.history[-10:]
    )
    if not recent_lines:
        recent_lines = "(Start the conversation naturally.)"

    nudge_text = f"\nDirection from listener: {nudge_input.strip()}" if nudge_input.strip() else ""

    prompt = f"""You are {speaker_name} ({speaker_role}).
You are having a natural, lively spoken conversation with {other_name}.
Topic: {st.session_state.active_topic}{nudge_text}

Recent transcript:
{recent_lines}

Reply strictly as {speaker_name} in 2 to 3 natural spoken sentences (no stage directions, no markdown, no name prefix)."""

    response = client.models.generate_content(
        model="gemini-3.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.8),
    )
    return response.text.strip()


def render_autoplay_audio(mp3_bytes: bytes):
    """Embed an auto-playing HTML5 audio player."""
    b64 = base64.b64encode(mp3_bytes).decode()
    audio_html = f"""
    <audio autoplay controls style="width:100%;">
        <source src="data:audio/mp3;base64,{b64}" type="audio/mp3">
    </audio>
    """
    components.html(audio_html, height=70)


# --- Display Conversation History ---
for msg in st.session_state.history:
    avatar = "🧑" if msg["speaker"] == name_a else "👩"
    with st.chat_message(msg["speaker"], avatar=avatar):
        st.markdown(f"**{msg['speaker']}:** {msg['text']}")

# --- Active Speaking Loop (One Turn per Cycle) ---
if st.session_state.running:
    if "GEMINI_API_KEY" not in st.secrets:
        st.error("Please add GEMINI_API_KEY in Streamlit Community Cloud Secrets.")
        st.session_state.running = False
    else:
        if st.session_state.next_speaker == "A":
            speaker_name, speaker_role, other_name = name_a, role_a, name_b
            voice_id = VOICES[voice_a_label]
            next_turn = "B"
        else:
            speaker_name, speaker_role, other_name = name_b, role_b, name_a
            voice_id = VOICES[voice_b_label]
            next_turn = "A"

        with st.spinner(f"{speaker_name} is thinking and speaking..."):
            try:
                reply = generate_next_turn(speaker_name, speaker_role, other_name)
                mp3_bytes = asyncio.run(synthesize_mp3_bytes(reply, voice_id))
            except Exception as e:
                st.error(f"Error generating turn: {e}")
                st.session_state.running = False
                st.stop()

        st.session_state.history.append({"speaker": speaker_name, "text": reply})
        st.session_state.next_speaker = next_turn

        # Show the new line and play audio
        avatar = "🧑" if speaker_name == name_a else "👩"
        with st.chat_message(speaker_name, avatar=avatar):
            st.markdown(f"**{speaker_name}:** {reply}")
        render_autoplay_audio(mp3_bytes)

        # Brief button/hint to keep mobile browsers happy with autoplay
        st.caption("Tap **Start / Continue** for the next reply so Android Chrome lets the audio play.")
        st.session_state.running = False
