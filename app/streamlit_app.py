import streamlit as st
import sqlite3
import pandas as pd
from dotenv import load_dotenv
import os
from google import genai
import time

# ============================================
# SETUP - Database aur Gemini connection
# ============================================

@st.cache_resource
def get_connection():
    conn = sqlite3.connect('database/commerceiq.db', check_same_thread=False)
    return conn

@st.cache_resource
def get_gemini_client():
    try:
        api_key = st.secrets["GOOGLE_API_KEY"]
    except:
        load_dotenv(r'D:\CommerceIQ\.env')
        api_key = os.getenv('GOOGLE_API_KEY')
    return genai.Client(api_key=api_key)

conn = get_connection()
client = get_gemini_client()

# ============================================
# SCHEMA
# ============================================

schema_description = """
You are working with a SQLite database for an e-commerce company. Here are the tables and their exact columns:

1. orders
   - order_id (text), customer_id (text), order_status (text)
   - order_purchase_timestamp, order_approved_at, order_delivered_carrier_date
   - order_delivered_customer_date, order_estimated_delivery_date (all datetime)

2. customers
   - customer_id (text), customer_unique_id (text), customer_zip_code_prefix (text)
   - customer_city (text), customer_state (text)

3. order_items
   - order_id (text), order_item_id (integer), product_id (text), seller_id (text)
   - shipping_limit_date (datetime), price (float), freight_value (float)

4. products
   - product_id (text), product_category_name (text)

5. payments
   - order_id (text), payment_sequential (integer), payment_type (text)
   - payment_installments (integer), payment_value (float)

6. reviews
   - review_id (text), order_id (text), review_score (integer)

7. sellers
   - seller_id (text), seller_zip_code_prefix (text), seller_city (text), seller_state (text)

8. category_translation
   - product_category_name (text), product_category_name_english (text)

Relationships:
- orders.order_id connects to order_items.order_id, payments.order_id, reviews.order_id
- orders.customer_id connects to customers.customer_id
- order_items.product_id connects to products.product_id
- order_items.seller_id connects to sellers.seller_id
- products.product_category_name connects to category_translation.product_category_name

Important rules:
- When calculating delivery delays, compare DATE(order_delivered_customer_date) with 
  DATE(order_estimated_delivery_date) - ignore time component, only compare dates.
  Only include orders where order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL.
- When analyzing payment methods, exclude payment_type = 'not_defined'.
- Currency is Brazilian Real (BRL), use "R$" symbol, not "$".
"""

# ============================================
# FUNCTIONS - NL to SQL
# ============================================

def generate_sql(user_question, retries=3):
    prompt = f"""
{schema_description}

Based on the schema above, write a SQLite query to answer this question:
"{user_question}"

Rules:
- Return ONLY the SQL query, nothing else
- Do not include explanations, markdown formatting, or ```sql code blocks
- Use proper JOINs based on the relationships described
- The query must be valid SQLite syntax
- If the question is ambiguous, default to using total revenue as the metric, 
  and add a SQL comment at the top explaining your interpretation

SQL Query:
"""
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model='gemini-3.5-flash',
                contents=prompt
            )
            return response.text.strip()
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(3)
            else:
                raise

def ask_commerceiq(user_question):
    sql = generate_sql(user_question)
    result = pd.read_sql(sql, conn)

    for col in result.columns:
        if 'percentage' in col.lower() or 'percent' in col.lower():
            result[col] = result[col].apply(lambda x: f"{x}%" if pd.notnull(x) else x)

    return sql, result

# ============================================
# FUNCTIONS - Auto Insights
# ============================================

def calculate_metrics():
    metrics = {}

    query1 = """
    SELECT COUNT(DISTINCT o.order_id) AS total_orders, ROUND(SUM(oi.price), 2) AS total_revenue
    FROM orders o JOIN order_items oi ON o.order_id = oi.order_id
    """
    result1 = pd.read_sql(query1, conn)
    metrics['total_orders'] = int(result1['total_orders'][0])
    metrics['total_revenue'] = float(result1['total_revenue'][0])

    query2 = """
    SELECT ROUND((SUM(CASE WHEN DATE(order_delivered_customer_date) > DATE(order_estimated_delivery_date) THEN 1.0 ELSE 0.0 END) * 100.0) / COUNT(*), 2) AS late_percentage
    FROM orders WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL
    """
    result2 = pd.read_sql(query2, conn)
    metrics['late_delivery_percentage'] = float(result2['late_percentage'][0])

    query3 = """
    SELECT t.product_category_name_english AS category, ROUND(SUM(oi.price), 2) AS revenue
    FROM order_items oi
    JOIN products p ON oi.product_id = p.product_id
    JOIN category_translation t ON p.product_category_name = t.product_category_name
    GROUP BY t.product_category_name_english ORDER BY revenue DESC LIMIT 1
    """
    result3 = pd.read_sql(query3, conn)
    metrics['top_category'] = result3['category'][0]
    metrics['top_category_revenue'] = float(result3['revenue'][0])

    query4 = "SELECT ROUND(AVG(review_score), 2) AS avg_score FROM reviews"
    result4 = pd.read_sql(query4, conn)
    metrics['average_review_score'] = float(result4['avg_score'][0])

    query5 = """
    SELECT c.customer_state AS state, COUNT(o.order_id) AS order_count
    FROM orders o JOIN customers c ON o.customer_id = c.customer_id
    GROUP BY c.customer_state ORDER BY order_count DESC LIMIT 1
    """
    result5 = pd.read_sql(query5, conn)
    metrics['top_state'] = result5['state'][0]
    metrics['top_state_orders'] = int(result5['order_count'][0])

    query6 = """
    SELECT payment_type, COUNT(*) AS count FROM payments
    WHERE payment_type != 'not_defined' GROUP BY payment_type ORDER BY count DESC LIMIT 1
    """
    result6 = pd.read_sql(query6, conn)
    metrics['top_payment_method'] = result6['payment_type'][0]

    return metrics

def generate_insight_summary(metrics_dict, retries=3):
    prompt = f"""
You are a data analyst presenting key findings to business stakeholders. Based on 
the following verified metrics from an e-commerce platform (currency: Brazilian Real, use "R$" symbol), 
write a clear, concise business summary (4-6 bullet points). Highlight what's working 
well and what might need attention. Use a professional but easy-to-understand tone.

Metrics:
{metrics_dict}

Write the summary now:
"""
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model='gemini-3.5-flash',
                contents=prompt
            )
            return response.text.strip()
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(3)
            else:
                raise

# ============================================
# UI - Page Config aur Styling
# ============================================

st.set_page_config(page_title="CommerceIQ", page_icon="🛍️", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700;800&family=Inter:wght@400;500;600&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

:root {
    --bg-main: #0B0F19;
    --bg-card: #151B2C;
    --accent: #818CF8;
    --accent-green: #34D399;
    --accent-amber: #FBBF24;
    --text-main: #E2E8F0;
    --text-muted: #64748B;
}

.stApp {
    background-color: var(--bg-main);
}

.block-container {
    padding-left: 3rem;
    padding-right: 3rem;
    padding-top: 4rem;
    max-width: 1400px;
}

.header-row {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
}

.pulse-dot {
    height: 10px;
    width: 10px;
    background-color: var(--accent-green);
    border-radius: 50%;
    display: inline-block;
    animation: pulse 2s infinite;
}

@keyframes pulse {
    0% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.6); }
    70% { box-shadow: 0 0 0 8px rgba(52, 211, 153, 0); }
    100% { box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }
}

@keyframes fadeIn {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
}

.fade-in {
    animation: fadeIn 0.5s ease-out;
}

.live-badge {
    color: var(--accent-green);
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 0.5px;
    font-family: 'Inter', sans-serif;
}

.main-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 44px;
    font-weight: 800;
    color: white;
    margin: 8px 0 0 0;
    padding: 0;
    letter-spacing: -1px;
    line-height: 1.2;
}

.sub-title {
    color: var(--text-muted);
    font-size: 15px;
    margin-top: 4px;
    margin-bottom: 10px;
}

.metric-card {
    background-color: var(--bg-card);
    border: 1px solid #232B42;
    border-left: 3px solid var(--accent);
    border-radius: 12px;
    padding: 18px 20px;
    transition: all 0.25s ease;
}
.metric-card:hover {
    border-color: var(--accent);
    transform: translateY(-2px);
}
.metric-card.warning {
    border-left: 3px solid var(--accent-amber);
}
.metric-card.good {
    border-left: 3px solid var(--accent-green);
}
.metric-label {
    color: var(--text-muted);
    font-size: 13px;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}
.metric-value {
    font-family: 'Space Grotesk', sans-serif;
    color: white;
    font-size: 28px;
    font-weight: 700;
    margin-top: 4px;
}

.section-title {
    font-family: 'Space Grotesk', sans-serif;
    color: white;
    font-size: 22px;
    font-weight: 700;
    margin-top: 8px;
    margin-bottom: 4px;
}
.section-subtitle {
    color: var(--text-muted);
    font-size: 14px;
    margin-bottom: 16px;
}

div.stButton > button {
    background: var(--accent);
    color: white;
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
    font-weight: 600;
    transition: all 0.2s ease;
}
div.stButton > button:hover {
    background: #6D78E8;
    transform: scale(1.02);
}

.chip-button div.stButton > button {
    background: var(--bg-card);
    border: 1px solid #232B42;
    color: var(--text-main);
    font-weight: 500;
    font-size: 13px;
    padding: 6px 14px;
}
.chip-button div.stButton > button:hover {
    border-color: var(--accent);
    background: var(--bg-card);
}

.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
}
.stTabs [data-baseweb="tab"] {
    background-color: var(--bg-card);
    border-radius: 8px;
    padding: 10px 18px;
    font-weight: 600;
}
.stTabs [aria-selected="true"] {
    background-color: var(--accent) !important;
    color: white !important;
}
</style>
""", unsafe_allow_html=True)

# ============================================
# HEADER
# ============================================

st.markdown("""
<div class="header-row">
    <span class="pulse-dot"></span>
    <span class="live-badge">LIVE · CONNECTED TO OLIST DATABASE</span>
</div>
<p class="main-title">CommerceIQ</p>
<p class="sub-title">AI-Powered E-commerce Analytics — Ask questions about your data in plain English</p>
""", unsafe_allow_html=True)

st.write("")

# ============================================
# TABS
# ============================================

tab1, tab2, tab3 = st.tabs(["📊 Overview", "📋 AI Briefing", "💬 Ask a Question"])

# ---------- TAB 1: OVERVIEW ----------
with tab1:
    st.write("")
    col1, col2, col3, col4 = st.columns(4)
    metric_data = [
        ("Total Orders", "98,666", "neutral"),
        ("Total Revenue", "R$ 13.6M", "good"),
        ("Avg Review Score", "4.09 / 5", "good"),
        ("On-Time Delivery", "93.2%", "warning"),
    ]
    for col, (label, value, status) in zip([col1, col2, col3, col4], metric_data):
        with col:
            css_class = f"metric-card {status}" if status != "neutral" else "metric-card"
            st.markdown(f"""
            <div class="{css_class} fade-in">
                <div class="metric-label">{label}</div>
                <div class="metric-value">{value}</div>
            </div>
            """, unsafe_allow_html=True)

    st.write("")
    st.markdown("""
    <div style="background-color: #151B2C; border: 1px solid #232B42; border-radius: 12px; padding: 20px; margin-top: 10px;">
        <p style="color: #94A3B8; font-size: 14px; line-height: 1.6; margin: 0;">
        Green markers indicate strong performance. Amber markers highlight areas that 
        may need attention — like our delivery timing, which has room to improve.
        </p>
    </div>
    """, unsafe_allow_html=True)

# ---------- TAB 2: AI BRIEFING ----------
with tab2:
    st.write("")
    st.markdown('<p class="section-title">AI Business Briefing</p>', unsafe_allow_html=True)
    st.markdown('<p class="section-subtitle">Get an automatically generated summary of key business trends</p>', unsafe_allow_html=True)

    if st.button("Generate Business Briefing"):
        with st.spinner("Analyzing data and generating insights..."):
            try:
                metrics = calculate_metrics()
                summary = generate_insight_summary(metrics)
                st.markdown(f'<div class="fade-in">', unsafe_allow_html=True)
                st.info(summary)
                st.markdown('</div>', unsafe_allow_html=True)
            except Exception as e:
                st.error(f"Something went wrong: {e}")

# ---------- TAB 3: ASK A QUESTION ----------
with tab3:
    st.write("")
    st.markdown('<p class="section-title">Ask CommerceIQ</p>', unsafe_allow_html=True)
    st.markdown('<p class="section-subtitle">Type any question about orders, sales, delivery, or customers</p>', unsafe_allow_html=True)

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "pending_question" not in st.session_state:
        st.session_state.pending_question = ""

    sample_questions = [
        "Which state has the most orders?",
        "Top 5 categories by revenue",
        "What % of orders are delivered late?",
    ]

    chip_cols = st.columns(len(sample_questions))
    for i, q in enumerate(sample_questions):
        with chip_cols[i]:
            st.markdown('<div class="chip-button">', unsafe_allow_html=True)
            if st.button(q, key=f"chip_{i}"):
                st.session_state.pending_question = q
            st.markdown('</div>', unsafe_allow_html=True)

    user_question = st.text_input(
        "",
        value=st.session_state.pending_question,
        placeholder="e.g. Which state has the most orders?",
        label_visibility="collapsed"
    )

    if st.button("Ask CommerceIQ"):
        if user_question:
            with st.spinner("Thinking..."):
                try:
                    sql, result = ask_commerceiq(user_question)
                    st.session_state.chat_history.insert(0, {
                        "question": user_question,
                        "sql": sql,
                        "result": result
                    })
                    st.session_state.pending_question = ""
                except Exception as e:
                    st.error(f"Something went wrong: {e}")
        else:
            st.warning("Please enter a question.")

    if len(st.session_state.chat_history) == 0:
        st.markdown("""
        <div style="text-align: center; padding: 40px 20px; color: #64748B;">
            <p style="font-size: 15px;">👆 Ask your first question above, or try one of the sample questions</p>
        </div>
        """, unsafe_allow_html=True)

    for entry in st.session_state.chat_history:
        with st.chat_message("user", avatar="🧑‍💼"):
            st.write(entry["question"])
        with st.chat_message("assistant", avatar="🤖"):
            st.markdown('<div class="fade-in">', unsafe_allow_html=True)
            st.dataframe(entry["result"], use_container_width=True)

            # Chart dikhao agar result chart-worthy hai (2 columns, ek numeric)
            df = entry["result"]
            if len(df.columns) == 2:
                numeric_col = None
                label_col = None
                for c in df.columns:
                    if pd.api.types.is_numeric_dtype(df[c]):
                        numeric_col = c
                    else:
                        label_col = c
                if numeric_col and label_col and len(df) > 1:
                    chart_df = df.set_index(label_col)[[numeric_col]]
                    st.bar_chart(chart_df, color="#818CF8")

            st.markdown('</div>', unsafe_allow_html=True)
            with st.expander("View generated SQL"):
                st.code(entry["sql"], language="sql")

# ============================================
# FOOTER
# ============================================

st.write("")
st.write("")
st.markdown("""
<div style="text-align: center; padding: 20px; color: #64748B; font-size: 13px; border-top: 1px solid #232B42; margin-top: 20px;">
    Built by Palak Jagade · Powered by Gemini AI & Streamlit · 
    <a href="https://github.com" style="color: #818CF8;">View on GitHub</a>
</div>
""", unsafe_allow_html=True)
