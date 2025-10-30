import streamlit as st
import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor
import plotly.express as px

# --- CONFIG ---
st.set_page_config(
    page_title="Teplo – ceny podle úrovně předání",
    layout="wide",
)

st.title("📊 Teplo – ceny podle úrovně předání")
st.caption("Interaktivní náhled cen tepelné energie podle kraje, úrovně předání a paliva")


# --- DB CONNECTOR ---
@st.cache_resource(show_spinner=False)
def get_conn():
    return psycopg2.connect(
        host="localhost",
        port=5432,
        dbname="teplo",
        user="postgres",
        password="Password1*",
        cursor_factory=RealDictCursor,
    )


# helper na SQL dotazy -> vrátí pandas DataFrame
@st.cache_data(show_spinner=False)
def run_query(sql: str, params: tuple = ()):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return pd.DataFrame(rows)


# --- SIDEBAR FILTRY ---
st.sidebar.header("⚙️ Filtr")

# vytáhneme dynamicky seznam krajů
kraje_df = run_query(
    """
    SELECT DISTINCT kraj
    FROM pc2025_statistika
    ORDER BY kraj;
    """
)

# selectbox kraj
default_index = 0
if "Celkem ČR" in kraje_df["kraj"].tolist():
    default_index = kraje_df["kraj"].tolist().index("Celkem ČR")

kraj = st.sidebar.selectbox(
    "Kraj:",
    options=kraje_df["kraj"].tolist(),
    index=default_index,
)

# checkbox "jen uhlí" vs. všechna paliva
jen_uhli = st.sidebar.checkbox("Jen uhlí", value=False)

# --- DOTAZ DO DB ---
sql = """
    SELECT 
        u_predani,
        palivo,
        SUM(mnozstvi_gj) AS celkem_gj,
        SUM(trzby_kc) AS celkem_kc,
        SUM(trzby_kc) / NULLIF(SUM(mnozstvi_gj), 0) AS cena_kc_za_gj
    FROM pc2025_statistika
    WHERE kraj = %s
        AND (%s = FALSE OR palivo = 'Uhli')
    GROUP BY u_predani, palivo
    ORDER BY u_predani, palivo;
"""
df = run_query(sql, (kraj, jen_uhli))

# --- OŠETŘENÍ PRÁZDNÝCH DAT ---
if df.empty:
    st.warning(f"Pro kraj '{kraj}' nejsou k dispozici žádná data.")
    st.stop()

# --- KONVERZE DATOVÝCH TYPŮ ---
# Převeď čísla na správné typy (pokud jsou jako string z DB)
df['celkem_gj'] = pd.to_numeric(df['celkem_gj'], errors='coerce')
df['celkem_kc'] = pd.to_numeric(df['celkem_kc'], errors='coerce')
df['cena_kc_za_gj'] = pd.to_numeric(df['cena_kc_za_gj'], errors='coerce')

# --- METRIKY ---
st.subheader("📈 Souhrnné statistiky")
col1, col2, col3 = st.columns(3)

with col1:
    celkem_gj = df['celkem_gj'].sum()
    st.metric("Celkové množství", f"{celkem_gj:,.0f} GJ")

with col2:
    celkem_kc = df['celkem_kc'].sum()
    st.metric("Celkové tržby", f"{celkem_kc:,.0f} Kč")

with col3:
    prumer = celkem_kc / celkem_gj if celkem_gj > 0 else 0
    st.metric("Průměrná cena", f"{prumer:,.2f} Kč/GJ")

# --- VIZUALIZACE ---
st.subheader("📊 Graf cen podle úrovně předání")

fig = px.bar(
    df,
    x='u_predani',
    y='cena_kc_za_gj',
    color='palivo',
    title=f'Cena tepla podle úrovně předání - {kraj}',
    labels={
        'cena_kc_za_gj': 'Cena (Kč/GJ)',
        'u_predani': 'Úroveň předání',
        'palivo': 'Palivo'
    },
    barmode='group',
    text_auto='.2f',
)

fig.update_layout(
    xaxis_title="Úroveň předání",
    yaxis_title="Cena (Kč/GJ)",
    legend_title="Palivo",
    hovermode='x unified'
)

st.plotly_chart(fig, use_container_width=True)

# --- DETAILNÍ TABULKA ---
st.subheader("📋 Detailní data")

# Formátuj čísla pro lepší čitelnost
df_display = df.copy()
df_display['celkem_gj'] = df_display['celkem_gj'].apply(lambda x: f"{x:,.0f}")
df_display['celkem_kc'] = df_display['celkem_kc'].apply(lambda x: f"{x:,.0f}")
df_display['cena_kc_za_gj'] = df_display['cena_kc_za_gj'].apply(lambda x: f"{x:,.2f}" if pd.notna(x) else "N/A")

# Přejmenuj sloupce pro lepší zobrazení
df_display.columns = ['Úroveň předání', 'Palivo', 'Množství (GJ)', 'Tržby (Kč)', 'Cena (Kč/GJ)']

st.dataframe(df_display, use_container_width=True, hide_index=True)

# --- EXPORT DAT ---
st.sidebar.markdown("---")
st.sidebar.subheader("💾 Export")

csv = df.to_csv(index=False).encode('utf-8-sig')
st.sidebar.download_button(
    label="📥 Stáhnout data (CSV)",
    data=csv,
    file_name=f"teplo_{kraj.replace(' ', '_')}_{pd.Timestamp.now().strftime('%Y%m%d')}.csv",
    mime="text/csv",
)

# --- DODATEČNÉ ANALÝZY ---
with st.expander("🔍 Dodatečné analýzy"):
    col_a, col_b = st.columns(2)

    with col_a:
        st.write("**Top 3 nejdražší kombinace:**")
        top_3 = df.nlargest(3, 'cena_kc_za_gj')[['u_predani', 'palivo', 'cena_kc_za_gj']]
        for idx, row in top_3.iterrows():
            st.write(f"• {row['u_predani']} - {row['palivo']}: **{row['cena_kc_za_gj']:,.2f} Kč/GJ**")

    with col_b:
        st.write("**Top 3 nejlevnější kombinace:**")
        top_3_cheap = df.nsmallest(3, 'cena_kc_za_gj')[['u_predani', 'palivo', 'cena_kc_za_gj']]
        for idx, row in top_3_cheap.iterrows():
            st.write(f"• {row['u_predani']} - {row['palivo']}: **{row['cena_kc_za_gj']:,.2f} Kč/GJ**")

# --- FOOTER ---
st.sidebar.markdown("---")
st.sidebar.caption("💡 Tip: Vyberte kraj a filtrujte podle typu paliva")
st.sidebar.caption(f"📅 Aktualizováno: {pd.Timestamp.now().strftime('%d.%m.%Y %H:%M')}")