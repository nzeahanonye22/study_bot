from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
import pymupdf
import os
import re

TOKEN = os.getenv("BOT_TOKEN")
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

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

def load_pdf():
    global CHUNKS
    try:
        doc = pymupdf.open(PDF_FILE)
        full_text = ""
        for page in doc:
            full_text += page.get_text() + "\n"
        paras = [p.strip() for p in re.split(r'\n\s*\n', full_text) if len(p.strip()) > 80]
        CHUNKS = paras
        print(f"Loaded PDF: {len(doc)} pages, {len(CHUNKS)} chunks")
    except Exception as e:
        print(f"PDF load error: {e}")
        CHUNKS = []

def search_pdf(query):
    query_words = [w.lower() for w in re.findall(r'\w+', query) if len(w) > 3]
    if not query_words or not CHUNKS:
        return None

    q = query.lower()

    # 1. SPECIAL CASE: User wants a LIST (like the 8 fallacies)
    if "list" in q or "fallacies" in q or "all 8" in q or "eight" in q:
        # Find the chunk where the topic starts
        start_idx = -1
        for i, chunk in enumerate(CHUNKS):
            if "fallacies" in chunk.lower():
                start_idx = i
                break
        
        if start_idx != -1:
            results = []
            # Flatten all lines from the list area into one list
            all_lines = []
            for chunk in CHUNKS[start_idx:start_idx + 10]:
                for line in chunk.split("\n"):
                    line = line.strip()
                    if line:
                        all_lines.append(line)

            # Now walk through and join "1." + next line together
            for i, line in enumerate(all_lines):
                # Case 1: "1." alone on a line -> join with next line
                if re.match(r'^\d+\.\s*$', line) or re.match(r'^\d+\)\s*$', line):
                    if i + 1 < len(all_lines):
                        combined = f"{line} {all_lines[i+1]}"
                        if combined not in results:
                            results.append(combined)
                # Case 2: "1. The network..." already on one line
                elif re.match(r'^\d+\.\s+\S', line) or re.match(r'^\d+\)\s+\S', line):
                    if line not in results:
                        results.append(line)
                # Case 3: bullet
                elif line.startswith("-") or line.startswith("•"):
                    if line not in results:
                        results.append(line)
                    # Also catch lines like "The network is reliable" if they are short
                    # and follow a number - we already got them above

            if len(results) >= 3:
                return "The 8 Fallacies of Distributed Computing:\n\n" + "\n".join(results[:8])

    # 2. NORMAL SEARCH - your old logic, unchanged
    best = None
    best_score = 0
    for chunk in CHUNKS:
        low = chunk.lower()
        score = sum(1 for w in query_words if w in low)
        if score > best_score:
            best_score = score
            best = chunk
    if best_score == 0:
        return None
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
    result = search_pdf(query)
    if result:
        await update.message.reply_text(f"From your PDF (Ch1-Ch6):\n\n{result}")
    else:
        await update.message.reply_text("Not found in PDF. Try: replication, scalability, latency")

async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /ask What is fault tolerance?")
        return
    query = " ".join(context.args)
    result = search_pdf(query)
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