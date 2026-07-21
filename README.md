# CommerceIQ — AI-Powered E-commerce Analytics Assistant

🔗 **[Live Demo](https://commerceiq-m9muue8azzac8v89nvunqy.streamlit.app)**

An AI-powered analytics tool that lets anyone ask business questions in plain English and get instant, data-backed answers — no SQL knowledge required.

## What It Does

- Ask questions in plain English — e.g. "Which state has the most orders?" — and get instant answers powered by AI-generated SQL
- Automated Business Briefing — generates a natural language summary of key business metrics on demand, without needing to ask a specific question
- Built on real-world e-commerce data (100,000+ orders from the Olist Brazilian marketplace)

## Tech Stack

Python, Pandas, SQLite, Google Gemini API, Streamlit

## How It Works

1. Raw e-commerce data (CSV files) is cleaned and loaded into a SQLite database
2. When a user asks a question, the Gemini API converts it into a SQL query using a schema-aware prompt
3. The query runs against the database, and results are displayed in a clean web interface
4. A separate feature calculates verified business metrics and asks Gemini to summarize them into a readable briefing

## A Debugging Case Study

While testing the assistant, the AI-generated answer for "late delivery percentage" (8.11%) didn't match a manually-calculated ground truth (6.77%). Investigation traced the discrepancy to inconsistent date/time handling — estimated delivery dates were stored at midnight while actual delivery dates included timestamps, causing same-day deliveries to be miscounted as late. Fixing the SQL to compare dates only (ignoring time) resolved the discrepancy.

This highlighted an important lesson: AI-generated SQL can be technically valid but still produce misleading results without proper validation against business context.

## Project Structure

notebooks/01_data_exploration.ipynb — Understanding the raw dataset
notebooks/02_database_setup.ipynb — Building the SQLite database
notebooks/03_eda.ipynb — Manual analysis (ground truth for validation)
notebooks/04_nl_to_sql.ipynb — AI-powered natural language querying
notebooks/05_auto_insights.ipynb — Automated business insight generation
app/streamlit_app.py — Final web application

## Running Locally

Install dependencies: pip install -r requirements.txt
Run the app: streamlit run app/streamlit_app.py

You'll need a Google Gemini API key set in a .env file as GOOGLE_API_KEY=your_key_here

## Screenshots

### Overview Dashboard
![Overview](screenshots/overview.png)

### AI Business Briefing
![AI Briefing](screenshots/ai_briefing.png)

### Ask a Question
![Chat Interface](screenshots/chat.png)

## Built By

Palak Jagade — LinkedIn · GitHub
