import sqlite3, qrcode, random, os, threading
from io import BytesIO
from datetime import datetime
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

# ========== CONFIG ==========
BOT_TOKEN = "8552187341:AAH2LKGhfF9Le42f1FeKLFQrHSYceJSx2IE"
OWNER_ID = 8530173618
SUPPORT1 = "@sexyyboyhere"
SUPPORT2 = "@TITANXSELLER"

# ========== DATABASE ==========
conn = sqlite3.connect('/tmp/escrow.db', check_same_thread=False)
conn.execute('''CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, user TEXT, name TEXT, upi TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS deals (
    did TEXT PRIMARY KEY, seller_user TEXT, seller_id INTEGER, seller_name TEXT,
    buyer_id INTEGER, buyer_name TEXT, buyer_user TEXT,
    amt REAL, fee REAL, total REAL, product TEXT,
    admin_id INTEGER, admin_name TEXT, admin_upi TEXT, status TEXT
)''')
conn.execute('''CREATE TABLE IF NOT EXISTS admins (aid INTEGER PRIMARY KEY, upi TEXT, name TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS release_req (did TEXT PRIMARY KEY, upi TEXT, amt REAL)''')
conn.commit()

def save_user(uid, user, name):
    conn.execute('INSERT OR IGNORE INTO users VALUES (?,?,?,NULL)', (uid, user, name))
    conn.commit()
def set_upi(uid, upi):
    conn.execute('UPDATE users SET upi=? WHERE id=?', (upi, uid))
    conn.commit()
def get_upi(uid):
    r = conn.execute('SELECT upi FROM users WHERE id=?', (uid,)).fetchone()
    return r[0] if r else None
def calc_fee(amt):
    if amt <= 400: return 10
    elif amt <= 2000: return round(amt * 0.03)
    elif amt <= 5000: return round(amt * 0.035)
    else: return round(amt * 0.03)
def get_admin():
    a = conn.execute('SELECT aid, upi, name FROM admins ORDER BY RANDOM() LIMIT 1').fetchone()
    if not a:
        conn.execute('INSERT INTO admins VALUES (?,?,?)', (OWNER_ID, "owner@upi", "Owner"))
        conn.commit()
        return (OWNER_ID, "owner@upi", "Owner")
    return a
def make_qr(upi, name, amt):
    qr = qrcode.make(f"upi://pay?pa={upi}&pn={name}&am={amt}&cu=INR")
    bio = BytesIO()
    qr.save(bio, 'PNG')
    bio.seek(0)
    return bio

app = Application.builder().token(BOT_TOKEN).build()

async def start(update, context):
    uid = update.effective_user.id
    save_user(uid, update.effective_user.username, update.effective_user.first_name)
    msg = f"""🔥 TITAN X ESCROW

Welcome {update.effective_user.first_name}!

/deal @s amt product - Create
/claim ID - Claim
/accept - Accept deal
/reject - Reject deal
/paid - After payment
/delivered - After delivery
/confirm - Confirm receipt
/release - Get paid
/mydeals - Your deals
/fees - Fee chart
/setupi UPI - Set UPI

📞 {SUPPORT1} | {SUPPORT2}"""
    if uid == OWNER_ID:
        msg += "\n\n👑 /owner , /stats , /broadcast , /addadmin , /verify"
    await update.message.reply_text(msg)

async def fees(update, context):
    await update.message.reply_text("💰 FEES: ₹1-400=₹10 | ₹401-2000=3% | ₹2001-5000=3.5% | ₹5000+=3%")

async def setupi(update, context):
    if len(context.args)<1: return await update.message.reply_text("/setupi your@upi")
    set_upi(update.effective_user.id, context.args[0])
    await update.message.reply_text(f"✅ UPI set: {context.args[0]}")

async def deal(update, context):
    args = context.args
    if len(args)<3: return await update.message.reply_text("/deal @seller amount product")
    seller = args[0].replace('@','').lower()
    try: amt = float(args[1])
    except: return await update.message.reply_text("Invalid amount")
    product = ' '.join(args[2:])
    if amt<10: return await update.message.reply_text("Min ₹10")
    fee = calc_fee(amt)
    total = amt + fee
    admin = get_admin()
    did = f"D{int(datetime.now().timestamp())}{random.randint(10,99)}"
    conn.execute('INSERT INTO deals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                 (did, seller, None, None, update.effective_user.id,
                  update.effective_user.first_name, update.effective_user.username,
                  amt, fee, total, product, admin[0], admin[2], admin[1], 'pending'))
    conn.commit()
    await update.message.reply_text(f"✅ DEAL CREATED!\nID: {did}\nProduct: {product}\nAmount: ₹{amt}\nTotal: ₹{total}\n\nShare ID: {did}")

async def claim(update, context):
    if len(context.args)<1: 
        return await update.message.reply_text("Usage: /claim DEAL_ID")
    
    did = context.args[0]
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    
    if not d: 
        return await update.message.reply_text("❌ Invalid Deal ID")
    if d[14] != 'pending': 
        return await update.message.reply_text(f"❌ Deal already {d[14]}")
    
    uname = update.effective_user.username or ""
    if d[1] != uname.lower(): 
        return await update.message.reply_text(f"❌ This deal is for @{d[1]}, not you!")
    
    # Store in context
    context.user_data['claim_did'] = did
    
    await update.message.reply_text(f"""📋 DEAL REQUEST

Buyer: {d[5]} (@{d[6]})
Product: {d[11]}
Amount: ₹{d[7]:,.0f}
Fee: ₹{d[8]:,.0f}
Total: ₹{d[9]:,.0f}

Type /accept to accept
Type /reject to reject""")

# ========== ACCEPT - FIXED ==========
async def accept(update, context):
    # First check context
    did = context.user_data.get('claim_did')
    
    # If not in context, search database
    if not did:
        uname = update.effective_user.username or ""
        d = conn.execute('SELECT did FROM deals WHERE seller_user=? AND status="pending"', (uname,)).fetchone()
        if d:
            did = d[0]
            context.user_data['claim_did'] = did
            await update.message.reply_text(f"✅ Found pending deal: {did}")
        else:
            return await update.message.reply_text("❌ No pending deal found. Use /claim DEAL_ID first")
    
    # Get deal details
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    if not d:
        return await update.message.reply_text("❌ Deal not found")
    if d[14] != 'pending':
        return await update.message.reply_text(f"❌ Deal already {d[14]}")
    
    # Accept the deal
    conn.execute('UPDATE deals SET seller_id=?, seller_name=?, status=? WHERE did=?',
                 (update.effective_user.id, update.effective_user.first_name, 'pay_pending', did))
    conn.commit()
    
    # Get updated deal
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    qr = make_qr(d[13], d[12], d[9])
    
    # Send QR to buyer
    await update.message.bot.send_photo(d[4], qr, caption=f"""✅ SELLER ACCEPTED YOUR DEAL!

Deal ID: {did}
Product: {d[11]}
Amount: ₹{d[7]:,.0f}
Fee: ₹{d[8]:,.0f}
Total to Pay: ₹{d[9]:,.0f}
Admin: {d[12]}
UPI: {d[13]}

After payment, type /paid and send screenshot""")
    
    await update.message.reply_text(f"✅ Deal accepted! Deal ID: {did}\nWaiting for buyer payment...")
    
    # Clear context
    context.user_data.pop('claim_did', None)

# ========== REJECT - FIXED ==========
async def reject(update, context):
    # First check context
    did = context.user_data.get('claim_did')
    
    # If not in context, search database
    if not did:
        uname = update.effective_user.username or ""
        d = conn.execute('SELECT did FROM deals WHERE seller_user=? AND status="pending"', (uname,)).fetchone()
        if d:
            did = d[0]
            context.user_data['claim_did'] = did
        else:
            return await update.message.reply_text("❌ No pending deal found")
    
    # Reject the deal
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('rejected', did))
    conn.commit()
    context.user_data.pop('claim_did', None)
    await update.message.reply_text("❌ Deal rejected!")

async def paid(update, context):
    context.user_data['wait_photo'] = True
    await update.message.reply_text("📸 Send your payment screenshot")

async def photo_handler(update, context):
    if not context.user_data.get('wait_photo'): 
        return
    
    d = conn.execute('SELECT * FROM deals WHERE buyer_id=? AND status="pay_pending"', (update.effective_user.id,)).fetchone()
    if not d: 
        return await update.message.reply_text("❌ No pending payment deal found")
    
    photo = await update.message.photo[-1].get_file()
    img = await photo.download_as_bytearray()
    
    await update.message.bot.send_photo(OWNER_ID, img, caption=f"""💰 PAYMENT RECEIVED

Deal ID: {d[0]}
Amount: ₹{d[9]:,.0f}
Buyer: {d[5]} (@{d[6]})
Product: {d[11]}

Type: /verify {d[0]} accept
Type: /verify {d[0]} reject""")
    
    await update.message.reply_text("✅ Screenshot sent to admin! Waiting for verification...")
    context.user_data.pop('wait_photo', None)

async def verify(update, context):
    uid = update.effective_user.id
    if uid != OWNER_ID and not conn.execute('SELECT 1 FROM admins WHERE aid=?', (uid,)).fetchone():
        return await update.message.reply_text("❌ Only admin can verify!")
    
    if len(context.args) < 2:
        return await update.message.reply_text("Usage: /verify DEAL_ID accept/reject")
    
    did, action = context.args[0], context.args[1].lower()
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    
    if not d: 
        return await update.message.reply_text("❌ Deal not found")
    
    if action == 'accept':
        conn.execute('UPDATE deals SET status=? WHERE did=?', ('verified', did))
        conn.commit()
        await update.message.bot.send_message(d[2], f"""✅ PAYMENT VERIFIED!

Deal ID: {did}
Amount: ₹{d[9]:,.0f}

Deliver product to buyer.
After delivery, type: /delivered""")
        await update.message.reply_text(f"✅ Payment verified for {did}")
    else:
        conn.execute('UPDATE deals SET status=? WHERE did=?', ('pay_rejected', did))
        conn.commit()
        await update.message.bot.send_message(d[4], f"❌ Payment rejected! Contact {SUPPORT1}")
        await update.message.reply_text(f"❌ Payment rejected for {did}")

async def delivered(update, context):
    d = conn.execute('SELECT * FROM deals WHERE seller_id=? AND status="verified"', (update.effective_user.id,)).fetchone()
    if not d: 
        return await update.message.reply_text("❌ No verified deal found")
    
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('delivered', d[0]))
    conn.commit()
    
    await update.message.bot.send_message(d[4], f"""📦 SELLER MARKED AS DELIVERED!

Deal ID: {d[0]}

Type /confirm if you received
Type /dispute if any issue""")
    
    await update.message.reply_text("✅ Marked as delivered! Waiting for buyer confirmation.")

async def confirm(update, context):
    d = conn.execute('SELECT * FROM deals WHERE buyer_id=? AND status="delivered"', (update.effective_user.id,)).fetchone()
    if not d: 
        return await update.message.reply_text("❌ No delivered deal found")
    
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('wait_upi', d[0]))
    conn.commit()
    
    await update.message.bot.send_message(d[2], f"""✅ BUYER CONFIRMED RECEIPT!

Deal ID: {d[0]}

Type /release to request payment""")
    
    await update.message.reply_text("✅ Confirmed! Seller will request payment release.")

async def release(update, context):
    d = conn.execute('SELECT * FROM deals WHERE seller_id=? AND status="wait_upi"', (update.effective_user.id,)).fetchone()
    if not d: 
        return await update.message.reply_text("❌ No deal found")
    
    upi = get_upi(update.effective_user.id)
    if not upi: 
        return await update.message.reply_text("❌ Set UPI first: /setupi your@upi")
    
    conn.execute('INSERT OR REPLACE INTO release_req VALUES (?,?,?)', (d[0], upi, d[9]))
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('release_req', d[0]))
    conn.commit()
    
    await update.message.bot.send_message(OWNER_ID, f"""💰 RELEASE REQUEST

Deal ID: {d[0]}
Amount: ₹{d[9]:,.0f}
Seller UPI: {upi}

Type: /release_pay {d[0]}""")
    
    await update.message.reply_text(f"✅ Release request sent! Amount: ₹{d[9]:,.0f}")

async def release_pay(update, context):
    if update.effective_user.id != OWNER_ID:
        return await update.message.reply_text("❌ Only owner!")
    
    if len(context.args) < 1:
        return await update.message.reply_text("Usage: /release_pay DEAL_ID")
    
    did = context.args[0]
    req = conn.execute('SELECT * FROM release_req WHERE did=?', (did,)).fetchone()
    if not req: 
        return await update.message.reply_text("❌ No release request")
    
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('completed', did))
    conn.execute('DELETE FROM release_req WHERE did=?', (did,))
    conn.commit()
    
    await update.message.bot.send_message(d[2], f"🎉 PAYMENT RELEASED! ₹{d[9]:,.0f} sent to your UPI")
    await update.message.bot.send_message(d[4], f"🎉 DEAL COMPLETED! Thank you!")
    await update.message.reply_text(f"✅ Released {did}")

async def dispute(update, context):
    d = conn.execute('SELECT * FROM deals WHERE (buyer_id=? OR seller_id=?) AND status="delivered"', (update.effective_user.id, update.effective_user.id)).fetchone()
    if not d: 
        return await update.message.reply_text("❌ No deal found")
    
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('disputed', d[0]))
    conn.commit()
    await update.message.reply_text(f"⚠️ Dispute raised! Contact {SUPPORT1}")

async def mydeals(update, context):
    uid = update.effective_user.id
    d = conn.execute('SELECT did, product, amt, status FROM deals WHERE buyer_id=? OR seller_id=?', (uid, uid)).fetchall()
    if not d: 
        return await update.message.reply_text("No deals")
    msg = "YOUR DEALS:\n"
    for i in d: 
        msg += f"• {i[0]} | {i[1][:20]} | ₹{i[2]} | {i[3]}\n"
    await update.message.reply_text(msg)

async def status(update, context):
    if len(context.args)<1: 
        return await update.message.reply_text("/status ID")
    d = conn.execute('SELECT did, product, amt, status FROM deals WHERE did=?', (context.args[0],)).fetchone()
    if not d: 
        return await update.message.reply_text("Not found")
    await update.message.reply_text(f"ID: {d[0]}\nProduct: {d[1]}\nAmount: ₹{d[2]}\nStatus: {d[3]}")

async def owner(update, context):
    if update.effective_user.id != OWNER_ID:
        return await update.message.reply_text("Only owner")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 STATS", callback_data='stats')],
        [InlineKeyboardButton("📢 BROADCAST", callback_data='broadcast')],
        [InlineKeyboardButton("➕ ADD ADMIN", callback_data='addadmin')]
    ])
    await update.message.reply_text("👑 OWNER PANEL", reply_markup=kb)

async def stats(update, context):
    if update.effective_user.id != OWNER_ID: return
    users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    deals = conn.execute('SELECT COUNT(*) FROM deals').fetchone()[0]
    comp = conn.execute('SELECT COUNT(*) FROM deals WHERE status="completed"').fetchone()[0]
    amt = conn.execute('SELECT SUM(amt) FROM deals WHERE status="completed"').fetchone()[0] or 0
    await update.message.reply_text(f"USERS: {users}\nDEALS: {deals}\nCOMPLETED: {comp}\nVOLUME: ₹{amt:,.0f}")

async def broadcast(update, context):
    if update.effective_user.id != OWNER_ID: return
    if len(context.args)<1: return await update.message.reply_text("/broadcast message")
    msg = ' '.join(context.args)
    users = conn.execute('SELECT id FROM users').fetchall()
    s = 0
    for u in users:
        try:
            await update.message.bot.send_message(u[0], f"📢 {msg}")
            s += 1
        except:
            pass
    await update.message.reply_text(f"Sent to {s} users")

async def addadmin(update, context):
    if update.effective_user.id != OWNER_ID: return
    if len(context.args)<3: return await update.message.reply_text("/addadmin id upi name")
    conn.execute('INSERT OR REPLACE INTO admins VALUES (?,?,?)', (int(context.args[0]), context.args[1], ' '.join(context.args[2:])))
    conn.commit()
    await update.message.reply_text("Admin added")

async def callback(update, context):
    q = update.callback_query
    await q.answer()
    data = q.data
    if data == 'stats':
        await stats(update, context)
    elif data == 'broadcast':
        await q.edit_message_text("Send: /broadcast message")
    elif data == 'addadmin':
        await q.edit_message_text("/addadmin id upi name")

# ========== REGISTER ==========
app.add_handler(CommandHandler('start', start))
app.add_handler(CommandHandler('fees', fees))
app.add_handler(CommandHandler('setupi', setupi))
app.add_handler(CommandHandler('deal', deal))
app.add_handler(CommandHandler('claim', claim))
app.add_handler(CommandHandler('accept', accept))
app.add_handler(CommandHandler('reject', reject))
app.add_handler(CommandHandler('paid', paid))
app.add_handler(CommandHandler('delivered', delivered))
app.add_handler(CommandHandler('confirm', confirm))
app.add_handler(CommandHandler('release', release))
app.add_handler(CommandHandler('release_pay', release_pay))
app.add_handler(CommandHandler('dispute', dispute))
app.add_handler(CommandHandler('mydeals', mydeals))
app.add_handler(CommandHandler('status', status))
app.add_handler(CommandHandler('verify', verify))
app.add_handler(CommandHandler('owner', owner))
app.add_handler(CommandHandler('broadcast', broadcast))
app.add_handler(CommandHandler('addadmin', addadmin))
app.add_handler(CommandHandler('stats', stats))
app.add_handler(CallbackQueryHandler(callback))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))

# ========== FLASK ==========
flask_app = Flask(__name__)
@flask_app.route('/')
def home(): 
    return "Bot Running", 200

def run_flask():
    flask_app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 10000)))

threading.Thread(target=run_flask, daemon=True).start()

if __name__ == '__main__':
    print("🤖 TITAN X ESCROW BOT STARTED!")
    app.run_polling()