from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
import pymupdf
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

TOKEN = os.getenv("BOT_TOKEN")

def start_dummy_server():
    port = int(os.getenv("PORT", 10000))
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Bot is alive")
        def log_message(self, *args):
            pass
    try:
        HTTPServer(("0.0.0.0", port), Handler).serve_forever()
    except Exception as e:
        print(f"Dummy server error: {e}")

threading.Thread(target=start_dummy_server, daemon=True).start()

PDF_FILE = "csc313.pdf"
CHUNKS = []
FULL_TEXT = ""

def clean_chunk(text):
    # Fix 1: Remove duplicated lines / sentences from bad PDF extraction
    lines = []
    seen = set()
    for line in text.split("\n"):
        line = line.strip()
        if not line or line in seen:
            continue
        seen.add(line)
        lines.append(line)
    # Join, then remove duplicated sentences inside the chunk
    joined = " ".join(lines)
    sentences = re.split(r'(?<=[.!])\s+', joined)
    seen_s = set()
    out_s = []
    for s in sentences:
        s = s.strip()
        if s and s not in seen_s:
            seen_s.add(s)
            out_s.append(s)
    return " ".join(out_s)

def load_pdf():
    global CHUNKS, FULL_TEXT
    try:
        doc = pymupdf.open(PDF_FILE)
        full_text = ""
        for page in doc:
            full_text += page.get_text() + "\n"
        FULL_TEXT = full_text
        # Fix 2: Split by lines, not just blank lines, and keep short chunks
        # Keep paragraphs but also keep headings / list items
        raw_paras = [p.strip() for p in re.split(r'\n\s*\n', full_text) if len(p.strip()) > 20]
        CHUNKS = []
        for p in raw_paras:
            c = clean_chunk(p)
            if len(c) > 20:
                CHUNKS.append(c)
        print(f"Loaded PDF: {len(doc)} pages, {len(CHUNKS)} chunks")
    except Exception as e:
        print(f"PDF load error: {e}")
        CHUNKS = []

def search_pdf(query, mode="ask"):
    q = query.lower().strip()
    query_words = [w.lower() for w in re.findall(r'\w+', q) if len(w) > 3]
    if not query_words or not CHUNKS:
        return None

    # --- DEFINE MODE: find "Term: definition" exactly ---
    if mode == "define":
        term = q.replace("define", "").strip()
        # 1. Exact "Term:" pattern
        for chunk in CHUNKS:
            # e.g. "Openness: The attribute..."
            m = re.search(rf"\b{re.escape(term)}\b\s*:\s*(.+)", chunk, re.IGNORECASE)
            if m:
                return clean_chunk(m.group(0))[:900]
        # 2. Fallback: chunk where term is in first 40 chars (heading) + next chunk
        for i, chunk in enumerate(CHUNKS):
            if term in chunk.lower()[:80]:
                combined = chunk
                if i + 1 < len(CHUNKS):
                    combined += " " + CHUNKS[i+1]
                return clean_chunk(combined)[:900]

    # --- LIST MODE: works for ANY list, not just fallacies ---
    if mode == "ask" and ("list" in q or "attributes" in q or "types" in q or "fallacies" in q or "examples" in q or "characteristics" in q):
        # Find where topic starts in FULL_TEXT, not just CHUNKS
        # Use FULL_TEXT lines so we don't lose "1." on its own line
        lines = [l.strip() for l in FULL_TEXT.split("\n") if l.strip()]
        start_idx = -1
        # topic = main keyword, e.g. "fallacies" or "attributes"
        topic = "fallacies" if "fallacies" in q else query_words[-1] if query_words else ""
        for i, line in enumerate(lines):
            if topic and topic in line.lower():
                start_idx = i
                break
        if start_idx != -1:
            results = []
            window = lines[start_idx:start_idx+60]
            for j, line in enumerate(window):
                if re.match(r'^\d+\.\s*$', line):
                    if j+1 < len(window):
                        combined = f"{line} {window[j+1]}"
                        if combined not in results:
                            results.append(combined)
                elif re.match(r'^\d+\.\s+\S', line):
                    if line not in results:
                        results.append(line)
                elif re.match(r'^\d+\)\s+\S', line):
                    if line not in results:
                        results.append(line)
            if len(results) >= 3:
                title = " ".join(query_words).title()
                return f"{title}:\n\n" + "\n".join(results[:10])

    # --- NORMAL ASK / DEFINE FALLBACK ---
    best = None
    best_score = 0
    # Skip CHUNKS[0] if it's the generic intro - search from 1 onwards first
    search_pool = CHUNKS[1:] if len(CHUNKS) > 5 else CHUNKS
    for chunk in search_pool:
        low = chunk.lower()
        score = sum(1 for w in query_words if w in low)
        # Big bonus if ALL words appear together
        if query_words and all(w in low for w in query_words):
            score += 5
        # Penalty for the generic intro chunk
        if "a distributed system is a collection" in low and len(query_words) > 1:
            score -= 3
        if score > best_score:
            best_score = score
            best = chunk
    if best_score <= 0:
        return None
    best = clean_chunk(best)
    if len(best) > 900:
        best = best[:900] + "..."
    return best

QUESTIONS = [
    {"q": "What is a Distributed System?", "options": "A) One computer doing everything\nB) Many computers working as one system\nC) A system with no network", "answer": "B", "explain": "Many computers working together as one system."},
    {"q": "What is Scalability?", "options": "A) System gets slower\nB) System handles growth by adding resources\nC) System crashes", "answer": "B", "explain": "Scalable = handles more users by adding resources."},
    {"q": "What is Fault Tolerance?", "options": "A) Stops when one part fails\nB) Keeps working even if a part fails\nC) Has no errors", "answer": "B", "explain": "Fault tolerant = keeps working even if something fails."},
    {"q": "What is Latency?", "options": "A) Time for data to travel\nB) Number of users\nC) Size of computer", "answer": "A", "explain": "Latency is delay / time for data to travel."},
    {"q": "What is Replication?", "options": "A) Deleting data\nB) Making copies on multiple machines\nC) Turning off servers", "answer": "B", "explain": "Replication = copies on multiple machines."},
]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["score"] = 0
    context.user_data["q_index"] = 0
    await update.message.reply_text(
        "Hey! I'm your Study Bot 📚 Now with your Ch1-Ch6 PDF!\n\n"
        "/define <topic> - definition\n"
        "/ask <question> - search your PDF\n"
        "/quiz - 5 questions\n"
        "/score - your score\n\n"
        "Try: /ask What is distributed system?"
    )

async def define(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /define scalability")
        return
    query = " ".join(context.args)
    result = search_pdf(query, mode="define")
    if result:
        await update.message.reply_text(f"From your PDF (Ch1-Ch6):\n\n{result}")
    else:
        await update.message.reply_text("Not found in PDF. Try: replication, scalability, latency")

async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /ask What is fault tolerance?")
        return
    query = " ".join(context.args)
    result = search_pdf(query, mode="ask")
    if result:
        await update.message.reply_text(f"From your PDF:\n\n{result}")
    else:
        await update.message.reply_text("Hmm, not in Ch1-Ch6. Try simpler words, e.g. /ask replication")

async def quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["score"] = 0
    context.user_data["q_index"] = 0
    await send_question(update, context)

async def send_question(update, context):
    idx = context.user_data.get("q_index", 0)
    if idx >= len(QUESTIONS):
        s = context.user_data.get("score", 0)
        await update.message.reply_text(f"Quiz done! 🎉\nYour score: {s}/{len(QUESTIONS)}")
        return
    q = QUESTIONS[idx]
    await update.message.reply_text(f"Q{idx+1}: {q['q']}\n\n{q['options']}\n\nReply A, B, or C")

async def handle_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().upper()
    if text not in ["A", "B", "C"]:
        return
    idx = context.user_data.get("q_index", 0)
    if idx >= len(QUESTIONS):
        return
    q = QUESTIONS[idx]
    if text == q["answer"]:
        context.user_data["score"] = context.user_data.get("score", 0) + 1
        await update.message.reply_text(f"Correct ✅ +1\n{q['explain']}")
    else:
        await update.message.reply_text(f"Wrong ❌ Correct is {q['answer']}\n{q['explain']}")
    context.user_data["q_index"] = idx + 1
    await send_question(update, context)

async def score(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = context.user_data.get("score", 0)
    await update.message.reply_text(f"Your score: {s}/{len(QUESTIONS)}")

load_pdf()

if not TOKEN:
    print("ERROR: BOT_TOKEN not found. Set it in PowerShell with: $env:BOT_TOKEN='your-token'")
else:
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("define", define))
    app.add_handler(CommandHandler("ask", ask))
    app.add_handler(CommandHandler("quiz", quiz))
    app.add_handler(CommandHandler("score", score))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_answer))
    print("Bot is running...")
    app.run_polling()