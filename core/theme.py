"""Theme presets and scoped CSS generation for Educatio AI."""

import re


PRESETS = {
    "Clean Daylight": {
        "bg_color": "#F7F9FC",
        "sidebar_color": "#EEF2F8",
        "accent_color": "#4F46E5",
    },
    "Midnight Dark": {
        "bg_color": "#111827",
        "sidebar_color": "#1F2937",
        "accent_color": "#818CF8",
    },
    "Soft Mint": {
        "bg_color": "#F1FAF6",
        "sidebar_color": "#E2F3EA",
        "accent_color": "#16866A",
    },
    "Warm Sand": {
        "bg_color": "#FBF6ED",
        "sidebar_color": "#F2E8D8",
        "accent_color": "#B86B35",
    },
}


def _validate_color(color: str, name: str) -> str:
    if not isinstance(color, str) or re.fullmatch(r"#[0-9A-Fa-f]{3}([0-9A-Fa-f]{3})?", color) is None:
        raise ValueError(f"{name} must be a 3- or 6-digit hex color")
    return color


def _relative_luminance(color: str) -> float:
    hex_color = color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(channel * 2 for channel in hex_color)
    channels = [int(hex_color[index : index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_text_color(background: str) -> str:
    return "#111827" if _relative_luminance(background) > 0.179 else "#F9FAFB"


def generate_theme_css(bg_color: str, sidebar_color: str, accent_color: str) -> str:
    """Return Streamlit styling for the workspace and its interactive elements."""
    background = _validate_color(bg_color, "bg_color")
    sidebar = _validate_color(sidebar_color, "sidebar_color")
    accent = _validate_color(accent_color, "accent_color")
    background_text = _contrast_text_color(background)
    sidebar_text = _contrast_text_color(sidebar)
    chat_surface = "#FFFFFF" if background_text == "#111827" else "#1F2937"
    return f"""
<style>
    :root {{
        --edu-bg: {background};
        --edu-sidebar: {sidebar};
        --edu-accent: {accent};
        --edu-text: {background_text};
        --edu-sidebar-text: {sidebar_text};
        --edu-chat-surface: {chat_surface};
    }}
    .stApp, [data-testid="stAppViewContainer"] {{
        background: var(--edu-bg);
        color: var(--edu-text);
    }}
    [data-testid="stSidebar"] {{
        background: var(--edu-sidebar);
        border-right: 1px solid rgba(120, 130, 150, 0.18);
        color: var(--edu-sidebar-text);
    }}
    [data-testid="stAppViewContainer"] h1,
    [data-testid="stAppViewContainer"] h2,
    [data-testid="stAppViewContainer"] h3,
    [data-testid="stAppViewContainer"] label,
    [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"],
    [data-testid="stAppViewContainer"] [data-testid="stTab"] {{
        color: var(--edu-text);
    }}
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {{
        color: var(--edu-sidebar-text);
    }}
    [data-testid="stTabs"] button {{
        color: var(--edu-text);
    }}
    .stButton > button, [data-testid="stFormSubmitButton"] > button {{
        border-radius: 0.7rem;
        border-color: var(--edu-accent);
        transition: transform 120ms ease, box-shadow 120ms ease;
    }}
    .stButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {{
        color: var(--edu-accent);
        border-color: var(--edu-accent);
        transform: translateY(-1px);
        box-shadow: 0 4px 14px rgba(40, 50, 80, 0.12);
    }}
    [data-testid="stChatMessage"] {{
        border: 1px solid rgba(120, 130, 150, 0.16);
        border-radius: 1rem;
        padding: 0.85rem 1rem;
        margin-bottom: 0.65rem;
        background: var(--edu-chat-surface);
        color: var(--edu-text);
    }}
    [data-testid="stChatInput"] {{
        border-color: var(--edu-accent);
    }}
    h1, h2, h3 {{
        letter-spacing: -0.025em;
    }}
</style>
"""
