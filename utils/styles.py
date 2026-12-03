"""
Shared CSS theme for MIKE Results Analyzer.
Deep-ocean technical aesthetic: navy, electric cyan, steel blue.
"""

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

/* ── Root Variables ── */
:root {
    --navy:     #080F1E;
    --navy-mid: #0D1B35;
    --navy-ui:  #132244;
    --steel:    #1A3A6E;
    --blue:     #1B5FBF;
    --cyan:     #00C8F0;
    --cyan-soft:#00A3C4;
    --amber:    #F59E0B;
    --green:    #10B981;
    --red:      #EF4444;
    --text:     #E2E8F2;
    --text-dim: #8899BB;
    --border:   rgba(0,200,240,0.15);
    --card-bg:  rgba(13,27,53,0.8);
    --glow:     0 0 20px rgba(0,200,240,0.12);
}

/* ── Global Reset ── */
html, body, [class*="css"] {
    font-family: 'Outfit', 'Segoe UI', sans-serif !important;
    background: var(--navy) !important;
    color: var(--text) !important;
}

.main { background: var(--navy) !important; }
.block-container { background: transparent !important; padding-top: 1.2rem !important; }
section[data-testid="stMain"] { background: var(--navy) !important; }

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #050C1A 0%, #0D1B35 40%, #0F2040 100%) !important;
    border-right: 1px solid var(--border) !important;
}
[data-testid="stSidebarNav"] { padding-top: 0.5rem; }
[data-testid="stSidebarNav"] a {
    color: var(--text-dim) !important;
    font-family: 'Outfit', sans-serif !important;
    font-size: 0.875rem !important;
    font-weight: 500 !important;
    border-radius: 6px;
    margin: 2px 8px;
    padding: 8px 12px !important;
    transition: all 0.15s;
}
[data-testid="stSidebarNav"] a:hover {
    color: var(--cyan) !important;
    background: rgba(0,200,240,0.08) !important;
}
[data-testid="stSidebarNav"] [aria-selected="true"] a,
[data-testid="stSidebarNav"] a[aria-current="page"] {
    color: var(--cyan) !important;
    background: rgba(0,200,240,0.12) !important;
    border-left: 3px solid var(--cyan);
}

/* ── Page headings ── */
h1, h2, h3 { font-family: 'Outfit', sans-serif !important; font-weight: 700 !important; }
h1 { color: var(--text) !important; letter-spacing: -0.02em; font-size: 1.9rem !important; }
h2 { color: var(--text) !important; font-size: 1.35rem !important; }
h3 { color: var(--text) !important; font-size: 1.1rem !important; }

.page-header {
    display: flex; align-items: center; gap: 12px;
    padding-bottom: 16px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 24px;
}
.page-header .icon { font-size: 2rem; }
.page-header .title { font-size: 1.6rem; font-weight: 800; color: var(--text); letter-spacing: -0.02em; }
.page-header .sub { font-size: 0.875rem; color: var(--text-dim); margin-top: 2px; }

/* ── Section dividers ── */
.section-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.7rem;
    font-weight: 600;
    color: var(--cyan);
    text-transform: uppercase;
    letter-spacing: 0.12em;
    padding: 20px 0 8px 0;
    border-bottom: 1px solid var(--border);
    margin-bottom: 14px;
}

/* ── Cards ── */
.card {
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 20px;
    margin-bottom: 12px;
    backdrop-filter: blur(4px);
}
.card-accent { border-left: 3px solid var(--cyan); }
.card-warn   { border-left: 3px solid var(--amber); }
.card-ok     { border-left: 3px solid var(--green); }
.card-error  { border-left: 3px solid var(--red); }

.card .card-title {
    font-size: 0.95rem; font-weight: 600; color: var(--text); margin-bottom: 4px;
}
.card .card-sub { font-size: 0.8rem; color: var(--text-dim); }

/* ── Metric Cards ── */
[data-testid="stMetric"] {
    background: var(--card-bg) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
    padding: 16px 20px !important;
}
[data-testid="stMetric"] label {
    color: var(--text-dim) !important;
    font-size: 0.7rem !important;
    font-weight: 600 !important;
    font-family: 'JetBrains Mono', monospace !important;
    text-transform: uppercase;
    letter-spacing: 0.08em;
}
[data-testid="stMetric"] [data-testid="stMetricValue"] {
    color: var(--cyan) !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-weight: 600 !important;
    font-size: 1.6rem !important;
}
[data-testid="stMetric"] [data-testid="stMetricDelta"] {
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.8rem !important;
}

/* ── Buttons ── */
.stButton > button {
    background: linear-gradient(135deg, #1B5FBF 0%, #1A7AAA 100%) !important;
    color: #fff !important;
    border: 1px solid rgba(0,200,240,0.3) !important;
    border-radius: 8px !important;
    font-family: 'Outfit', sans-serif !important;
    font-weight: 600 !important;
    font-size: 0.875rem !important;
    padding: 0.45rem 1.2rem !important;
    transition: all 0.2s !important;
    letter-spacing: 0.02em;
}
.stButton > button:hover {
    background: linear-gradient(135deg, #2270D4 0%, #00A3C4 100%) !important;
    border-color: var(--cyan) !important;
    box-shadow: 0 0 16px rgba(0,200,240,0.25) !important;
    transform: translateY(-1px) !important;
}
.stButton > button[kind="secondary"] {
    background: rgba(13,27,53,0.8) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-dim) !important;
}
.stButton > button[kind="secondary"]:hover {
    border-color: var(--cyan) !important;
    color: var(--cyan) !important;
    background: rgba(0,200,240,0.06) !important;
}

/* ── Inputs ── */
[data-testid="stTextInput"] input,
[data-testid="stSelectbox"] > div > div,
[data-testid="stMultiSelect"] > div > div {
    background: var(--navy-ui) !important;
    color: var(--text) !important;
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
    font-family: 'Outfit', sans-serif !important;
}
[data-testid="stTextInput"] input:focus {
    border-color: var(--cyan) !important;
    box-shadow: 0 0 0 2px rgba(0,200,240,0.2) !important;
}
[data-testid="stSelectbox"] > div > div:hover,
[data-testid="stMultiSelect"] > div > div:hover {
    border-color: var(--cyan-soft) !important;
}

/* ── Labels ── */
label, [data-testid="stWidgetLabel"] p {
    color: var(--text-dim) !important;
    font-size: 0.8rem !important;
    font-weight: 500 !important;
    font-family: 'JetBrains Mono', monospace !important;
    letter-spacing: 0.05em;
    text-transform: uppercase;
}

/* ── Tabs ── */
.stTabs [data-baseweb="tab-list"] {
    background: var(--navy-ui) !important;
    border-radius: 8px !important;
    padding: 4px !important;
    gap: 2px !important;
    border: 1px solid var(--border) !important;
}
.stTabs [data-baseweb="tab"] {
    color: var(--text-dim) !important;
    font-family: 'Outfit', sans-serif !important;
    font-weight: 500 !important;
    font-size: 0.85rem !important;
    border-radius: 6px !important;
    padding: 6px 16px !important;
}
.stTabs [aria-selected="true"] {
    background: var(--steel) !important;
    color: var(--cyan) !important;
    font-weight: 600 !important;
}

/* ── Expanders ── */
[data-testid="stExpander"] {
    background: var(--card-bg) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
    margin-bottom: 8px !important;
}
[data-testid="stExpander"] summary {
    font-weight: 600 !important;
    color: var(--text) !important;
    padding: 12px 16px !important;
}
[data-testid="stExpander"] summary:hover {
    color: var(--cyan) !important;
}

/* ── Alerts ── */
[data-testid="stInfo"],
[data-testid="stSuccess"],
[data-testid="stWarning"],
[data-testid="stError"] {
    border-radius: 8px !important;
    border-width: 1px !important;
}
[data-testid="stInfo"] {
    background: rgba(27,95,191,0.12) !important;
    border-color: rgba(27,95,191,0.4) !important;
    color: #93C5FD !important;
}
[data-testid="stSuccess"] {
    background: rgba(16,185,129,0.1) !important;
    border-color: rgba(16,185,129,0.4) !important;
    color: #6EE7B7 !important;
}
[data-testid="stWarning"] {
    background: rgba(245,158,11,0.1) !important;
    border-color: rgba(245,158,11,0.4) !important;
    color: #FCD34D !important;
}
[data-testid="stError"] {
    background: rgba(239,68,68,0.1) !important;
    border-color: rgba(239,68,68,0.4) !important;
    color: #FCA5A5 !important;
}

/* ── DataFrames ── */
[data-testid="stDataFrame"],
[data-testid="data_editor"] {
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
    overflow: hidden !important;
}
.stDataFrame thead th {
    background: var(--steel) !important;
    color: var(--cyan) !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.75rem !important;
}
.stDataFrame tbody tr { background: var(--navy-ui) !important; }
.stDataFrame tbody tr:hover { background: var(--steel) !important; }
.stDataFrame tbody td {
    color: var(--text) !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.8rem !important;
}

/* ── Scrollbar ── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: var(--navy); }
::-webkit-scrollbar-thumb { background: var(--steel); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--blue); }

/* ── Code blocks ── */
code, [data-testid="stCode"] {
    background: var(--navy-ui) !important;
    color: var(--cyan) !important;
    border-radius: 4px;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.8rem !important;
}

/* ── Slider ── */
[data-testid="stSlider"] .rc-slider-track { background: var(--cyan) !important; }
[data-testid="stSlider"] .rc-slider-handle {
    border-color: var(--cyan) !important;
    background: var(--navy-ui) !important;
}

/* ── Checkboxes & Radios ── */
[data-testid="stCheckbox"] span { color: var(--text) !important; }

/* ── File uploader ── */
[data-testid="stFileUploadDropzone"] {
    background: var(--navy-ui) !important;
    border: 2px dashed var(--border) !important;
    border-radius: 10px !important;
    color: var(--text-dim) !important;
    transition: border-color 0.2s;
}
[data-testid="stFileUploadDropzone"]:hover {
    border-color: var(--cyan) !important;
}

/* ── Download button ── */
[data-testid="stDownloadButton"] > button {
    background: rgba(16,185,129,0.12) !important;
    border: 1px solid rgba(16,185,129,0.4) !important;
    color: var(--green) !important;
}
[data-testid="stDownloadButton"] > button:hover {
    background: rgba(16,185,129,0.2) !important;
    box-shadow: 0 0 12px rgba(16,185,129,0.2) !important;
}

/* ── Badge ── */
.badge {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 20px;
    font-size: 0.7rem;
    font-weight: 600;
    font-family: 'JetBrains Mono', monospace;
    letter-spacing: 0.05em;
}
.badge-cyan  { background: rgba(0,200,240,0.15); color: var(--cyan); border: 1px solid rgba(0,200,240,0.3); }
.badge-green { background: rgba(16,185,129,0.15); color: var(--green); border: 1px solid rgba(16,185,129,0.3); }
.badge-amber { background: rgba(245,158,11,0.15); color: var(--amber); border: 1px solid rgba(245,158,11,0.3); }
.badge-gray  { background: rgba(136,153,187,0.15); color: var(--text-dim); border: 1px solid rgba(136,153,187,0.2); }
.badge-violet { background: rgba(167,139,250,0.15); color: #A78BFA; border: 1px solid rgba(167,139,250,0.3); }

/* ── Hero (landing page) ── */
.hero {
    background: linear-gradient(135deg, #050C1A 0%, #0D1B35 40%, #0A2050 70%, #0D2A5E 100%);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 48px 56px;
    margin-bottom: 32px;
    position: relative;
    overflow: hidden;
}
.hero::before {
    content: '';
    position: absolute;
    top: -50%;
    right: -10%;
    width: 400px;
    height: 400px;
    background: radial-gradient(circle, rgba(0,200,240,0.06) 0%, transparent 60%);
    pointer-events: none;
}
.hero-title {
    font-size: 2.6rem;
    font-weight: 800;
    color: var(--text);
    letter-spacing: -0.03em;
    line-height: 1.15;
    margin-bottom: 12px;
}
.hero-title .accent { color: var(--cyan); }
.hero-sub {
    font-size: 1.05rem;
    color: var(--text-dim);
    max-width: 520px;
    line-height: 1.6;
}
.hero-stats { display: flex; gap: 32px; margin-top: 28px; }
.hero-stat-val {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1.8rem;
    font-weight: 600;
    color: var(--cyan);
}
.hero-stat-label { font-size: 0.78rem; color: var(--text-dim); margin-top: 2px; }

/* ── Feature grid ── */
.feat-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.feat-card {
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 20px 18px;
    transition: border-color 0.2s, box-shadow 0.2s;
}
.feat-card:hover {
    border-color: rgba(0,200,240,0.35);
    box-shadow: var(--glow);
}
.feat-icon { font-size: 1.8rem; margin-bottom: 10px; }
.feat-title { font-size: 0.95rem; font-weight: 600; color: var(--text); margin-bottom: 6px; }
.feat-desc { font-size: 0.8rem; color: var(--text-dim); line-height: 1.5; }

/* ── Clickable home cards (page_link styled as a full panel) ── */
.home-card-link [data-testid="stPageLink"] a,
.home-card-link a[data-testid="stPageLink-NavLink"] {
    display: block;
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 18px 16px;
    min-height: 118px;
    transition: border-color 0.2s, box-shadow 0.2s, transform 0.15s;
    text-decoration: none;
    white-space: pre-line;          /* honour the \n between title and desc */
    line-height: 1.45;
    color: var(--text);
}
.home-card-link [data-testid="stPageLink"] a:hover,
.home-card-link a[data-testid="stPageLink-NavLink"]:hover {
    border-color: rgba(0,200,240,0.45);
    box-shadow: var(--glow);
    transform: translateY(-2px);
    background: rgba(0,200,240,0.04);
}
/* first text line (icon + title) larger and brighter */
.home-card-link [data-testid="stPageLink"] a p,
.home-card-link a[data-testid="stPageLink-NavLink"] p {
    margin: 0;
    font-size: 0.82rem;
    color: var(--text-dim);
}
.home-card-link [data-testid="stPageLink"] a p::first-line,
.home-card-link a[data-testid="stPageLink-NavLink"] p::first-line {
    font-size: 1.0rem;
    font-weight: 700;
    color: var(--text);
}

/* ── Format table ── */
.fmt-table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
.fmt-table th {
    background: var(--steel);
    color: var(--cyan);
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding: 8px 14px;
    text-align: left;
}
.fmt-table td { padding: 8px 14px; color: var(--text-dim); border-bottom: 1px solid var(--border); }
.fmt-table td:first-child {
    font-family: 'JetBrains Mono', monospace;
    color: var(--cyan);
    font-weight: 500;
}
.fmt-table tr:last-child td { border-bottom: none; }
.fmt-table tr:hover td { background: rgba(0,200,240,0.04); }

/* ── Footer ── */
.footer {
    text-align: center;
    padding: 16px 0;
    color: var(--text-dim);
    font-size: 0.75rem;
    border-top: 1px solid var(--border);
    margin-top: 40px;
    font-family: 'JetBrains Mono', monospace;
    letter-spacing: 0.05em;
}

/* ── Plotly overrides ── */
.js-plotly-plot .plotly .modebar { background: var(--navy-ui) !important; border-radius: 6px; }

/* ── File-uploader & widget hover tooltips (info / error bubbles) ─────
   Streamlit/BaseWeb render hover tooltips (the ⓘ help bubbles, upload
   errors like "file too large", etc.) in a floating layer. We style that
   layer and ensure it renders above everything; BaseWeb anchors it just
   below the element so the bubble appears at the lower-right of the hover
   target rather than far away or clipped. */
div[data-baseweb="tooltip"] {
    z-index: 99999 !important;
}
div[data-baseweb="tooltip"] > div,
div[data-baseweb="tooltip"] [role="tooltip"] {
    background: var(--navy-ui, #0D2137) !important;
    color: var(--text, #E2E8F2) !important;
    border: 1px solid var(--cyan, #00C8F0) !important;
    border-radius: 6px !important;
    font-size: 0.78rem !important;
    padding: 6px 10px !important;
    max-width: 340px !important;
    box-shadow: 0 4px 14px rgba(0,0,0,0.35) !important;
}
/* Native browser tooltips (title="") on the uploaded-file rows can't be
   repositioned by CSS, so we make the row anchor a CSS bubble using the
   text it already contains, appearing just below-right of the row. */
[data-testid="stFileUploaderFile"] { position: relative; }
</style>
"""