import asyncio
import base64
import json
import random
import streamlit as st
import streamlit.components.v1 as components
import edge_tts
from google import genai
from google.genai import types

# --- Page Setup ---
st.set_page_config(page_title="DuoTalk Live", page_icon="🎙️", layout="centered")
st.title("🎙️ DuoTalk Live")
st.caption("Two AI speakers having a spoken conversation in English or Bengali.")

# --- Language & Voice Presets ---
LANGUAGE_CONFIG = {
    "English": {
        "prompt_lang": "English",
        "speech_lang": "en-US",
        "default_a": ("Alex", "Curious student / conversationalist"),
        "default_b": ("Maya", "Thoughtful teacher / subject expert"),
        "voices": {
            "US Male (Andrew)": "en-US-AndrewNeural",
            "US Female (Ava)": "en-US-AvaNeural",
            "UK Male (Ryan)": "en-GB-RyanNeural",
            "UK Female (Sonia)": "en-GB-SoniaNeural",
            "Indian Male (Prabhat)": "en-IN-PrabhatNeural",
            "Indian Female (Neerja)": "en-IN-NeerjaNeural",
        },
        "surprise_topics": [
            "Why humans love telling stories around a fire and in movies",
            "A teacher explaining zero, fractions, and infinity to a curious student",
            "How history still shapes everyday politics and society",
            "Two colleagues discussing whether remote work changes teamwork",
            "Why English tenses and prepositions trip up learners",
            "What makes a travel route or tour memorable",
        ],
    },
    "বাংলা (Bengali)": {
        "prompt_lang": "Bengali (বাংলা)",
        "speech_lang": "bn-BD",
        "default_a": ("আরিফ", "কৌতূহলী শিক্ষার্থী ও আলোচক"),
        "default_b": ("নাদিয়া", "অভিজ্ঞ শিক্ষক ও বিষয় বিশেষজ্ঞ"),
        "voices": {
            "BD Male (Pradeep)": "bn-BD-PradeepNeural",
            "BD Female (Nabanita)": "bn-BD-NabanitaNeural",
            "IN Male (Bashkar)": "bn-IN-BashkarNeural",
            "IN Female (Tanishaa)": "bn-IN-TanishaaNeural",
        },
        "surprise_topics": [
            "দৈনন্দিন জীবনে বিজ্ঞানের ছোট ছোট চমৎকার ও ব্যবহার",
            "একজন শিক্ষক ও শিক্ষার্থীর কথোপকথনে ইংরেজি গ্রামারের সহজ নিয়ম",
            "ইতিহাস ও রাষ্ট্রবিজ্ঞান কীভাবে আজকের সমাজকে বোঝায়",
            "সহকর্মীদের আড্ডায় ভ্রমণ, বই ও সিনেমার গল্প",
            "গণিতের ভয় কাটানোর বাস্তব কৌশল",
        ],
    },
}

VOICE_MODES = [
    "Auto (Edge TTS + Phone Fallback)",
    "Edge TTS only",
    "Phone Voice only",
]

# --- Session State Initialization ---
for key, default in {
    "running": False,
    "history": [],  # list of {"speaker": str, "role_slot": "A"|"B", "text": str}
    "next_speaker": "A",
    "active_topic": "",
    "last_language": "English",
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

# --- Language Selector (Top-Level) ---
language = st.selectbox(
    "Conversation Language / ভাষার নির্বাচন",
    list(LANGUAGE_CONFIG.keys()),
    index=0 if st.session_state.last_language == "English" else 1,
)

lang_cfg = LANGUAGE_CONFIG[language]
voice_labels = list(lang_cfg["voices"].keys())

# Reset speaker defaults only when switching languages mid-session
if language != st.session_state.last_language:
    st.session_state.last_language = language
    st.session_state.running = False
    st.session_state.active_topic = ""
    st.session_state.next_speaker = "A"

# --- Settings Panel ---
with st.expander("⚙️ Speakers & Topic Settings", expanded=not st.session_state.running):
    voice_mode = st.selectbox("Voice Engine", VOICE_MODES, index=0)

    col1, col2 = st.columns(2)
    with col1:
        name_a = st.text_input("Speaker A Name", value=lang_cfg["default_a"][0], key=f"name_a_{language}")
        role_a = st.text_input("Speaker A Role", value=lang_cfg["default_a"][1], key=f"role_a_{language}")
        voice_a_label = st.selectbox("Speaker A Voice", voice_labels, index=0, key=f"voice_a_{language}")
    with col2:
        name_b = st.text_input("Speaker B Name", value=lang_cfg["default_b"][0], key=f"name_b_{language}")
        role_b = st.text_input("Speaker B Role", value=lang_cfg["default_b"][1], key=f"role_b_{language}")
        voice_b_idx = 1 if len(voice_labels) > 1 else 0
        voice_b_label = st.selectbox("Speaker B Voice", voice_labels, index=voice_b_idx, key=f"voice_b_{language}")

    topic_input = st.text_input(
        "Topic (leave blank for Surprise Me)",
        placeholder="e.g., Mughal history, Active vs Passive voice, Climate science...",
    )
    nudge_input = st.text_input(
        "Optional nudge (steer the next reply)",
        placeholder="e.g., Give a classroom example or ask a follow-up question",
    )

# --- Controls ---
btn1, btn2, btn3 = st.columns(3)
with btn1:
    if st.button("▶️ Start / Next Turn", use_container_width=True, type="primary"):
        if not st.session_state.active_topic:
            st.session_state.active_topic = (
                topic_input.strip()
                if topic_input.strip()
                else random.choice(lang_cfg["surprise_topics"])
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
    st.info(f"**Language:** {language}  |  **Topic:** {st.session_state.active_topic}")

# --- Audio & LLM Helpers ---
async def synthesize_mp3_bytes(text: str, voice_id: str, retries: int = 2) -> bytes:
    last_err = None
    for attempt in range(retries + 1):
        try:
            communicate = edge_tts.Communicate(text, voice_id)
            chunks = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
            if chunks:
                return b"".join(chunks)
            raise RuntimeError("No audio chunks returned by edge-tts")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    raise last_err


def generate_next_turn(speaker_name: str, speaker_role: str, other_name: str) -> str:
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

    recent_lines = "\n".join(
        f"{item['speaker']}: {item['text']}" for item in st.session_state.history[-10:]
    )
    if not recent_lines:
        recent_lines = "(Open the conversation naturally.)"

    nudge_clause = f"\nListener nudge: {nudge_input.strip()}" if nudge_input.strip() else ""

    prompt = f"""You are {speaker_name} ({speaker_role}).
You are having a natural spoken dialogue with {other_name} in {lang_cfg["prompt_lang"]}.
Topic: {st.session_state.active_topic}{nudge_clause}

Recent turns:
{recent_lines}

Respond strictly in {lang_cfg["prompt_lang"]} as {speaker_name} in 2 to 3 short, natural spoken sentences.
No stage directions, no bullet points, no markdown, and do not prefix your name."""

    response = client.models.generate_content(
        model="gemini-3.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.8),
    )
    return response.text.strip()


def render_audio_player(mp3_bytes: bytes):
    b64 = base64.b64encode(mp3_bytes).decode()
    html = f"""
    <audio autoplay controls style="width:100%;">
        <source src="data:audio/mp3;base64,{b64}" type="audio/mp3">
    </audio>
    """
    components.html(html, height=70)

def render_browser_tts_fallback(text: str, lang_code: str, role_slot: str, label: str = "🔊 Play with Phone Voice"):
    payload_text = json.dumps(text)
    payload_lang = json.dumps(lang_code)
    pitch = 0.92 if role_slot == "A" else 1.15
    voice_pick = "0" if role_slot == "A" else "matching.length - 1"
    html = f"""
    <button onclick="speakLine()" style="width:100%;padding:10px;border-radius:8px;border:1px solid #cbd5e1;background:#f8fafc;font-size:15px;cursor:pointer;">
        {label}
    </button>
    <script>
    function speakLine() {{
        if (!('speechSynthesis' in window)) {{
            alert('Phone voice synthesis is not supported in this browser.');
            return;
        }}
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance({payload_text});
        utter.lang = {payload_lang};
        utter.pitch = {pitch};
        utter.rate = 0.98;
        const voices = window.speechSynthesis.getVoices();
        const prefix = {payload_lang}.slice(0, 2).toLowerCase();
        const matching = voices.filter(v => (v.lang || '').toLowerCase().startsWith(prefix));
        if (matching.length > 0) {{
            utter.voice = matching[{voice_pick}];
        }}
        window.speechSynthesis.speak(utter);
    }}
    </script>
    """
    components.html(html, height=62)

def render_browser_tts_fallback(text: str, lang_code: str, role_slot: str, label: str = "🔊 Play with Phone Voice"):
    payload_text = json.dumps(text)
    payload_lang = json.dumps(lang_code)
    pitch = 0.92 if role_slot == "A" else 1.15
    html = f"""
    <button onclick="speakLine()" style="width:100%;padding:10px;border-radius:8px;border:1px solid #cbd5e1;background:#f8fafc;font-size:15px;cursor:pointer;">
        {label}
    </button>
    <script>
    function speakLine() {{
        if (!('speechSynthesis' in window)) {{
            alert('Phone voice synthesis is not supported in this browser.');
            return;
        }}
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance({payload_text});
        utter.lang = {payload_lang};
        utter.pitch = {pitch};
        utter.rate = 0.98;
        const voices = window.speechSynthesis.getVoices();
        const prefix = {payload_lang}.slice(0, 2).toLowerCase();
        const matching = voices.filter(v => (v.lang || '').toLowerCase().startsWith(prefix));
        if (matching.length > 0) {{
            const idx = {'A' == role_slot ? 0 : min_index(len_placeholder := 1)};
            utter.voice = matching[{0 if role_slot == 'A' else -1}];
        }}
        window.speechSynthesis.speak(utter);
    }}
    </script>
    """
    components.html(html, height=62)


# --- Transcript ---
for msg in st.session_state.history:
    role_slot = msg.get("role_slot", "A")
    avatar = "🧑" if role_slot == "A" else "👩"
    with st.chat_message(msg["speaker"], avatar=avatar):
        st.markdown(f"**{msg['speaker']}:** {msg['text']}")

# --- Generate One Spoken Turn ---
if st.session_state.running:
    if "GEMINI_API_KEY" not in st.secrets:
        st.error("Add GEMINI_API_KEY in Streamlit Community Cloud Secrets.")
        st.session_state.running = False
    else:
        if st.session_state.next_speaker == "A":
            role_slot = "A"
            speaker_name, speaker_role, other_name = name_a, role_a, name_b
            voice_id = lang_cfg["voices"][voice_a_label]
            next_turn = "B"
        else:
            role_slot = "B"
            speaker_name, speaker_role, other_name = name_b, role_b, name_a
            voice_id = lang_cfg["voices"][voice_b_label]
            next_turn = "A"

        with st.spinner(f"{speaker_name} is speaking..."):
            try:
                reply = generate_next_turn(speaker_name, speaker_role, other_name)
            except Exception as exc:
                st.error(f"Text generation failed: {exc}")
                st.session_state.running = False
                st.stop()

            mp3_bytes = None
            tts_error = None
            if voice_mode != "Phone Voice only":
                try:
                    mp3_bytes = asyncio.run(synthesize_mp3_bytes(reply, voice_id, retries=2))
                except Exception as exc:
                    tts_error = exc

        st.session_state.history.append({
            "speaker": speaker_name,
            "role_slot": role_slot,
            "text": reply,
        })
        st.session_state.next_speaker = next_turn

        avatar = "🧑" if role_slot == "A" else "👩"
        with st.chat_message(speaker_name, avatar=avatar):
            st.markdown(f"**{speaker_name}:** {reply}")

        if mp3_bytes:
            render_audio_player(mp3_bytes)
        elif voice_mode == "Edge TTS only":
            st.warning(f"Edge TTS failed: {tts_error}")
        else:
            if tts_error is not None:
                st.caption("Edge TTS was unavailable on the server; tap below to hear with your phone's voice.")
            render_browser_tts_fallback(
                reply,
                lang_cfg["speech_lang"],
                role_slot,
                label=f"🔊 Play {speaker_name} with Phone Voice",
            )

        st.caption("Tap **Start / Next Turn** for the next reply (keeps Android Chrome autoplay reliable).")
        st.session_state.running = False

# --- Export Transcript ---
if st.session_state.history:
    transcript_text = "\n\n".join(
        f"{m['speaker']}: {m['text']}" for m in st.session_state.history
    )
    st.download_button(
        "⬇️ Download Transcript (.txt)",
        data=transcript_text,
        file_name="duotalk_transcript.txt",
        mime="text/plain",
        use_container_width=True,
    )
