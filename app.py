import streamlit as st
from stremio_random import EpisodeSelectorError, load_series_list, pick_random_episode

st.set_page_config(
    page_title="Stremio Random Episode",
    page_icon="🎲",
    layout="centered",
)

# --- Session state setup ---
if "series_list" not in st.session_state:
    st.session_state.series_list = load_series_list()
if "result" not in st.session_state:
    st.session_state.result = None
if "error" not in st.session_state:
    st.session_state.error = None


def roll():
    """Pick a random episode and store the result."""
    st.session_state.error = None
    try:
        st.session_state.result = pick_random_episode(st.session_state.series_list)
    except EpisodeSelectorError as exc:
        st.session_state.error = str(exc)
        st.session_state.result = None


# --- Sidebar: manage show list ---
with st.sidebar:
    st.header("📺 Your shows")
    st.caption(f"{len(st.session_state.series_list)} shows in the list")

    # Display current shows
    for i, entry in enumerate(st.session_state.series_list):
        name = entry if isinstance(entry, str) else list(entry.keys())[0]
        col1, col2 = st.columns([4, 1])
        col1.write(name)
        if col2.button("✕", key=f"remove_{i}", help=f"Remove {name}"):
            st.session_state.series_list.pop(i)
            st.rerun()

    st.divider()

    # Add a show
    with st.form("add_show", clear_on_submit=True):
        new_show = st.text_input("Add a show", placeholder="e.g. Breaking Bad")
        submitted = st.form_submit_button("Add")
        if submitted and new_show.strip():
            clean = new_show.strip()
            existing = [
                (e if isinstance(e, str) else list(e.keys())[0])
                for e in st.session_state.series_list
            ]
            if clean.lower() not in [n.lower() for n in existing]:
                st.session_state.series_list.append(clean)
                st.rerun()
            else:
                st.warning("That show is already in the list.")

    if st.button("Reset to defaults"):
        st.session_state.series_list = load_series_list()
        st.session_state.result = None
        st.rerun()


# --- Main area ---
st.title("🎲 Stremio Random Episode")
st.write(
    "Can't decide what to watch? Hit the button and let fate choose "
    "a random episode from your list."
)

col1, col2 = st.columns(2)
with col1:
    st.button(
        "🎰 Roll a random episode",
        on_click=roll,
        use_container_width=True,
        type="primary",
    )
with col2:
    if st.session_state.result:
        st.button(
            "🔄 Roll again",
            on_click=roll,
            use_container_width=True,
        )

# Show error
if st.session_state.error:
    st.error(f"Something went wrong: {st.session_state.error}")

# Show result
if st.session_state.result:
    r = st.session_state.result
    st.divider()

    st.subheader(r["show"])
    c1, c2 = st.columns(2)
    c1.metric("Season", r["season"])
    c2.metric("Episode", r["episode"])

    st.markdown(f"**{r['title']}**")

    st.link_button(
        "▶️ Open in Stremio Web",
        r["link"],
        use_container_width=True,
        type="primary",
    )
