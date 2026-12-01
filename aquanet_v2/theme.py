"""
theme.py - Visual Design System and Color Palette for AquaNet V2.
Project: Self-Healing Underwater Wireless Sensor Networks
Strict Theme Requirement: NO BLUE or CYAN.

Palette:
- Deep Forest Background: #172923
- Dark Moss Panels:       #284438
- Deep Moss Surface:      #1E352C
- Muted Green:            #718B68
- Lime Accent:            #C5D86D
- Warm Sand:              #E5A875
- Off White:              #F1F0E8
- Muted Text:             #AAB9AA
- Failure Red:            #D96C63
- Border Color:           #3B5A4B
"""

# Color Palette Constants
COLOR_BG = "#172923"
COLOR_PANEL = "#284438"
COLOR_PANEL_ALT = "#1E352C"
COLOR_MUTED_GREEN = "#718B68"
COLOR_LIME = "#C5D86D"
COLOR_SAND = "#E5A875"
COLOR_OFF_WHITE = "#F1F0E8"
COLOR_MUTED_TEXT = "#AAB9AA"
COLOR_RED = "#D96C63"
COLOR_BORDER = "#3B5A4B"
COLOR_HOVER = "#345244"
COLOR_CARD_SHADOW = "rgba(10, 20, 16, 0.4)"

# Color Aliases for consistent naming
COLOR_DEEP_FOREST = COLOR_BG
COLOR_DARK_MOSS = COLOR_PANEL
COLOR_LIME_ACCENT = COLOR_LIME
COLOR_WARM_SAND = COLOR_SAND
COLOR_FAILURE_RED = COLOR_RED

def get_custom_css() -> str:
    """Returns CSS rules embedding the Deep Forest & Dark Moss design system."""
    return f"""
    <style>
    /* Global Application Background and Font */
    html, body, [data-testid="stAppViewContainer"] {{
        background-color: {COLOR_BG} !important;
        color: {COLOR_OFF_WHITE} !important;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif !important;
    }}
    
    [data-testid="stHeader"] {{
        background-color: transparent !important;
    }}
    
    /* Hide default Streamlit decoration line */
    [data-testid="stDecoration"] {{
        display: none !important;
    }}
    
    /* Main Content Container Padding */
    .block-container {{
        padding-top: 1.5rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
        max-width: 1400px !important;
    }}
    
    /* Top Navigation Bar Styling */
    .aquanet-nav {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        background-color: {COLOR_PANEL};
        border: 1px solid {COLOR_BORDER};
        border-radius: 12px;
        padding: 0.75rem 1.5rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 16px {COLOR_CARD_SHADOW};
    }}
    
    .aquanet-brand {{
        display: flex;
        align-items: center;
        gap: 0.75rem;
    }}
    
    .aquanet-brand-badge {{
        background: {COLOR_LIME};
        color: {COLOR_BG};
        font-weight: 800;
        font-size: 0.85rem;
        padding: 0.2rem 0.55rem;
        border-radius: 6px;
        letter-spacing: 0.05em;
    }}
    
    .aquanet-brand-title {{
        color: {COLOR_OFF_WHITE};
        font-size: 1.2rem;
        font-weight: 700;
        letter-spacing: -0.01em;
    }}
    
    .aquanet-brand-subtitle {{
        color: {COLOR_MUTED_TEXT};
        font-size: 0.78rem;
        font-weight: 400;
    }}
    
    /* Navigation Pills / Buttons */
    div[data-testid="stRadio"] > div {{
        display: flex;
        flex-direction: row;
        justify-content: flex-end;
        gap: 0.5rem;
        background-color: transparent !important;
    }}
    
    div[data-testid="stRadio"] label {{
        background-color: {COLOR_PANEL} !important;
        border: 1px solid {COLOR_BORDER} !important;
        border-radius: 8px !important;
        padding: 0.45rem 1rem !important;
        color: {COLOR_MUTED_TEXT} !important;
        font-weight: 600 !important;
        font-size: 0.9rem !important;
        cursor: pointer !important;
        transition: all 0.2s ease !important;
    }}
    
    div[data-testid="stRadio"] label:hover {{
        background-color: {COLOR_HOVER} !important;
        color: {COLOR_OFF_WHITE} !important;
        border-color: {COLOR_MUTED_GREEN} !important;
    }}

    div[data-testid="stRadio"] label:focus-within {{
        outline: 2px solid {COLOR_LIME} !important;
        outline-offset: 2px !important;
    }}
    
    /* Only the top menu is pushed to the right; other radio groups start at the left */
    div[data-testid="stRadio"] > div[data-testid="stRadioGroup"] {{
        justify-content: flex-start;
        flex-wrap: wrap;
    }}
    .st-key-top_nav_radio div[data-testid="stRadio"] > div[data-testid="stRadioGroup"] {{
        justify-content: flex-end;
    }}

    /* The question above a radio group ("Start the agent from") is plain text, not a pill */
    div[data-testid="stRadio"] label[data-testid="stWidgetLabel"],
    div[data-testid="stRadio"] label[data-testid="stWidgetLabel"]:hover {{
        background-color: transparent !important;
        border: none !important;
        padding: 0 0 0.25rem 0 !important;
        color: {COLOR_OFF_WHITE} !important;
        cursor: default !important;
    }}

    /* Selected Radio item (Streamlit creates div span or radio input) */
    div[data-testid="stRadio"] label[data-checked="true"],
    div[data-testid="stRadio"] div[aria-checked="true"] {{
        background-color: {COLOR_LIME} !important;
        color: {COLOR_BG} !important;
        border-color: {COLOR_LIME} !important;
    }}
    
    /* Panels and Cards */
    .moss-card {{
        background-color: {COLOR_PANEL};
        border: 1px solid {COLOR_BORDER};
        border-radius: 12px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.25rem;
        box-shadow: 0 4px 14px {COLOR_CARD_SHADOW};
        transition: transform 0.2s ease, border-color 0.2s ease;
    }}
    
    .moss-card:hover {{
        border-color: {COLOR_MUTED_GREEN};
    }}
    
    .moss-card-header {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        border-bottom: 1px solid {COLOR_BORDER};
        padding-bottom: 0.6rem;
        margin-bottom: 0.9rem;
    }}
    
    .moss-card-title {{
        color: {COLOR_OFF_WHITE};
        font-size: 1.05rem;
        font-weight: 700;
        display: flex;
        align-items: center;
        gap: 0.5rem;
    }}
    
    .moss-card-subtitle {{
        color: {COLOR_MUTED_TEXT};
        font-size: 0.82rem;
    }}
    
    /* Streamlit st.metric readability on the dark theme */
    [data-testid="stMetricValue"] {{
        color: {COLOR_OFF_WHITE} !important;
        font-size: 1.45rem !important;
        font-weight: 700 !important;
    }}
    [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {{
        color: {COLOR_MUTED_TEXT} !important;
    }}
    [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {{
        color: {COLOR_OFF_WHITE} !important;
    }}
    button[data-baseweb="tab"] p {{
        color: {COLOR_OFF_WHITE} !important;
        opacity: 0.85;
        font-size: 0.95rem !important;
    }}
    button[data-baseweb="tab"][aria-selected="true"] p {{
        color: {COLOR_LIME} !important;
        font-weight: 700 !important;
        opacity: 1;
    }}

    /* Metric Indicators */
    .metric-grid {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
        gap: 0.9rem;
        margin-bottom: 1.25rem;
    }}
    
    .metric-box {{
        background-color: {COLOR_PANEL_ALT};
        border: 1px solid {COLOR_BORDER};
        border-radius: 10px;
        padding: 0.9rem 1.1rem;
        text-align: left;
    }}
    
    .metric-box-label {{
        color: {COLOR_MUTED_TEXT};
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin-bottom: 0.25rem;
    }}
    
    .metric-box-value {{
        font-size: 1.5rem;
        font-weight: 800;
        color: {COLOR_LIME};
        line-height: 1.2;
    }}
    
    .metric-box-sub {{
        color: {COLOR_MUTED_TEXT};
        font-size: 0.75rem;
        margin-top: 0.25rem;
    }}
    
    /* Standard Buttons */
    div.stButton button,
    div[data-testid="stFormSubmitButton"] button {{
        background-color: {COLOR_PANEL} !important;
        color: {COLOR_OFF_WHITE} !important;
        border: 1px solid {COLOR_BORDER} !important;
        border-radius: 8px !important;
        padding: 0.5rem 1.2rem !important;
        font-weight: 600 !important;
        font-size: 0.88rem !important;
        transition: all 0.2s ease !important;
        outline: none !important;
    }}
    
    div.stButton button:hover,
    div[data-testid="stFormSubmitButton"] button:hover {{
        background-color: {COLOR_HOVER} !important;
        border-color: {COLOR_LIME} !important;
        color: {COLOR_LIME} !important;
    }}
    
    div.stButton button:focus-visible,
    div[data-testid="stFormSubmitButton"] button:focus-visible {{
        background-color: {COLOR_PANEL} !important;
        color: {COLOR_LIME} !important;
        border-color: {COLOR_LIME} !important;
        outline: 2px solid {COLOR_LIME} !important;
        outline-offset: 2px !important;
        box-shadow: 0 0 10px rgba(197, 216, 109, 0.4) !important;
    }}

    div.stButton button:active,
    div[data-testid="stFormSubmitButton"] button:active {{
        background-color: {COLOR_LIME} !important;
        color: {COLOR_BG} !important;
        border-color: {COLOR_LIME} !important;
    }}
    
    /* Primary Action Buttons */
    div.stButton button[kind="primary"],
    .st-emotion-cache-19rx701 {{
        background-color: {COLOR_LIME} !important;
        color: {COLOR_BG} !important;
        border: 1px solid {COLOR_LIME} !important;
        font-weight: 700 !important;
    }}
    
    div.stButton button[kind="primary"]:hover {{
        background-color: #B5C85D !important;
        color: {COLOR_BG} !important;
        box-shadow: 0 4px 12px rgba(197, 216, 109, 0.35) !important;
    }}

    div.stButton button[kind="primary"]:focus-visible {{
        outline: 2px solid {COLOR_OFF_WHITE} !important;
        outline-offset: 2px !important;
    }}
    
    /* Sliders and Form Inputs */
    div[data-baseweb="slider"] div {{
        background-color: {COLOR_PANEL_ALT} !important;
    }}
    
    div[data-baseweb="slider"] [role="slider"] {{
        background-color: {COLOR_LIME} !important;
        border: 2px solid {COLOR_BG} !important;
    }}

    div[data-baseweb="slider"] [role="slider"]:focus-visible {{
        outline: 2px solid {COLOR_LIME} !important;
        outline-offset: 3px !important;
        box-shadow: 0 0 8px {COLOR_LIME} !important;
    }}
    
    div[data-baseweb="input"] {{
        background-color: {COLOR_PANEL_ALT} !important;
        border: 1px solid {COLOR_BORDER} !important;
        color: {COLOR_OFF_WHITE} !important;
        border-radius: 8px !important;
        transition: border-color 0.2s ease, box-shadow 0.2s ease !important;
    }}

    div[data-baseweb="input"]:focus-within {{
        border-color: {COLOR_LIME} !important;
        box-shadow: 0 0 0 2px rgba(197, 216, 109, 0.25) !important;
    }}
    
    div[data-baseweb="input"] input,
    div[data-baseweb="textarea"] textarea {{
        color: {COLOR_OFF_WHITE} !important;
        caret-color: {COLOR_LIME} !important;
        user-select: text !important;
        -webkit-user-select: text !important;
    }}
    
    /* Selectbox & Dropdowns */
    div[data-baseweb="select"] > div {{
        background-color: {COLOR_PANEL_ALT} !important;
        border: 1px solid {COLOR_BORDER} !important;
        color: {COLOR_OFF_WHITE} !important;
        border-radius: 8px !important;
        transition: border-color 0.2s ease, box-shadow 0.2s ease !important;
    }}

    div[data-baseweb="select"]:focus-within > div {{
        border-color: {COLOR_LIME} !important;
        box-shadow: 0 0 0 2px rgba(197, 216, 109, 0.25) !important;
    }}
    
    div[data-baseweb="popover"], div[data-baseweb="menu"] {{
        background-color: {COLOR_PANEL} !important;
        border: 1px solid {COLOR_BORDER} !important;
        border-radius: 8px !important;
    }}
    
    div[data-baseweb="menu"] li {{
        color: {COLOR_OFF_WHITE} !important;
        outline: none !important;
    }}
    
    div[data-baseweb="menu"] li:hover,
    div[data-baseweb="menu"] li:focus,
    div[data-baseweb="menu"] li[aria-selected="true"] {{
        background-color: {COLOR_HOVER} !important;
        color: {COLOR_LIME} !important;
    }}
    
    /* Expanders & Accordions */
    div[data-testid="stExpander"] {{
        background-color: {COLOR_PANEL} !important;
        border: 1px solid {COLOR_BORDER} !important;
        border-radius: 10px !important;
    }}
    
    div[data-testid="stExpander"] summary {{
        color: {COLOR_OFF_WHITE} !important;
        font-weight: 600 !important;
    }}
    
    /* Custom Badges */
    .badge {{
        display: inline-block;
        padding: 0.2rem 0.55rem;
        border-radius: 6px;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
    }}
    .badge-lime {{
        background-color: rgba(197, 216, 109, 0.18);
        color: {COLOR_LIME};
        border: 1px solid {COLOR_LIME};
    }}
    .badge-sand {{
        background-color: rgba(229, 168, 117, 0.18);
        color: {COLOR_SAND};
        border: 1px solid {COLOR_SAND};
    }}
    .badge-red {{
        background-color: rgba(217, 108, 99, 0.18);
        color: {COLOR_RED};
        border: 1px solid {COLOR_RED};
    }}
    .badge-green {{
        background-color: rgba(113, 139, 104, 0.22);
        color: {COLOR_OFF_WHITE};
        border: 1px solid {COLOR_MUTED_GREEN};
    }}
    
    /* Flow Sequence Pills */
    .flow-sequence {{
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 0.8rem;
        flex-wrap: wrap;
        padding: 1rem;
        background-color: {COLOR_PANEL_ALT};
        border: 1px solid {COLOR_BORDER};
        border-radius: 10px;
        margin: 1rem 0;
    }}
    .flow-step {{
        display: flex;
        align-items: center;
        gap: 0.4rem;
        font-weight: 700;
        font-size: 0.88rem;
        padding: 0.4rem 0.8rem;
        border-radius: 6px;
    }}
    .flow-arrow {{
        color: {COLOR_MUTED_TEXT};
        font-size: 1.1rem;
        font-weight: 800;
    }}
    
    /* Code and Preformatted blocks */
    code, pre {{
        background-color: {COLOR_PANEL_ALT} !important;
        color: {COLOR_LIME} !important;
        border: 1px solid {COLOR_BORDER} !important;
        border-radius: 6px !important;
    }}
    
    /* Scrollbars */
    ::-webkit-scrollbar {{
        width: 8px;
        height: 8px;
    }}
    ::-webkit-scrollbar-track {{
        background: {COLOR_BG};
    }}
    ::-webkit-scrollbar-thumb {{
        background: {COLOR_BORDER};
        border-radius: 4px;
    }}
    ::-webkit-scrollbar-thumb:hover {{
        background: {COLOR_MUTED_GREEN};
    }}
    </style>
    """


def render_header(title: str, subtitle: str = ""):
    """Renders a standard section header with subtitle."""
    import streamlit as st
    st.markdown(f"""
    <div style="margin-bottom: 1.25rem;">
        <h2 style="color: {COLOR_OFF_WHITE}; font-size: 1.6rem; font-weight: 700; margin: 0 0 0.25rem 0;">{title}</h2>
        {f'<div style="color: {COLOR_MUTED_TEXT}; font-size: 0.9rem;">{subtitle}</div>' if subtitle else ''}
    </div>
    """, unsafe_allow_html=True)


def render_card(content_html: str):
    """Renders content inside a dark moss card container."""
    import streamlit as st
    st.markdown(f"""
    <div style="background-color: {COLOR_PANEL}; border: 1px solid {COLOR_BORDER}; border-radius: 12px; padding: 1.25rem 1.5rem; margin-bottom: 1rem; box-shadow: 0 4px 14px {COLOR_CARD_SHADOW};">
        {content_html}
    </div>
    """, unsafe_allow_html=True)


def render_metric_pill(label: str, value: str, sub: str = "", color: str = COLOR_LIME) -> str:
    """Generates HTML string for a metric card."""
    return f"""
    <div style="background-color: {COLOR_PANEL_ALT}; border: 1px solid {COLOR_BORDER}; border-radius: 8px; padding: 0.75rem 1rem; text-align: center;">
        <div style="color: {COLOR_MUTED_TEXT}; font-size: 0.72rem; text-transform: uppercase; font-weight: 700;">{label}</div>
        <div style="color: {color}; font-size: 1.5rem; font-weight: 800; margin: 0.2rem 0;">{value}</div>
        {f'<div style="color: {COLOR_MUTED_TEXT}; font-size: 0.75rem;">{sub}</div>' if sub else ''}
    </div>
    """


def render_alert(message: str, alert_type: str = "info"):
    """Renders a styled alert banner."""
    import streamlit as st
    border_color = COLOR_BORDER
    bg_color = COLOR_PANEL_ALT
    if alert_type == "success":
        border_color = COLOR_LIME
    elif alert_type == "warning":
        border_color = COLOR_SAND
    elif alert_type == "error":
        border_color = COLOR_RED

    st.markdown(f"""
    <div style="background-color: {bg_color}; border-left: 4px solid {border_color}; border-top: 1px solid {COLOR_BORDER}; border-right: 1px solid {COLOR_BORDER}; border-bottom: 1px solid {COLOR_BORDER}; padding: 0.85rem 1.2rem; border-radius: 6px; margin: 0.75rem 0; font-size: 0.88rem; color: {COLOR_OFF_WHITE};">
        {message}
    </div>
    """, unsafe_allow_html=True)


def render_badge(text: str, badge_type: str = "normal") -> str:
    """Returns styled HTML badge."""
    if badge_type in ("normal", "lime"):
        return f'<span class="badge badge-lime">{text}</span>'
    elif badge_type in ("recovery", "sand"):
        return f'<span class="badge badge-sand">{text}</span>'
    elif badge_type in ("failed", "failure", "red"):
        return f'<span class="badge badge-red">{text}</span>'
    else:
        return f'<span class="badge badge-green">{text}</span>'


def set_active_section(section: str):
    """
    Safely schedules a navigation transition to the given section.
    Sets 'pending_nav' which is consumed and applied in app.py BEFORE 
    the navigation radio widget is instantiated, avoiding StreamlitWidgetAlreadyInstantiatedError.
    """
    import streamlit as st
    st.session_state.pending_nav = section
    st.session_state.active_nav = section


