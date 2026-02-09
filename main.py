import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import sqlite3
import pandas as pd
from datetime import datetime, timedelta
import random
import urllib.parse

# ==========================================
# 1. DATABASE & CONFIGURATION
# ==========================================

app = FastAPI(title="KiranaAI: Diamond Edition")
DB_FILE = "kirana_diamond.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    # 1. Products
    c.execute('''CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        barcode TEXT UNIQUE,
        selling_price REAL,
        cost_price REAL,
        quantity INTEGER,
        expiry_date TEXT,
        category TEXT
    )''')
    
    # 2. Sales
    c.execute('''CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id TEXT,
        product_id INTEGER,
        quantity INTEGER,
        total_amount REAL,
        profit REAL,
        sale_date TEXT,
        payment_mode TEXT
    )''')

    # 3. Udhaar (Credit Ledger)
    c.execute('''CREATE TABLE IF NOT EXISTS udhaar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT,
        phone TEXT,
        amount REAL,
        bill_id TEXT,
        date TEXT,
        status TEXT
    )''')

    # 4. Stock Logs
    c.execute('''CREATE TABLE IF NOT EXISTS stock_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        quantity_added INTEGER,
        supplier_name TEXT,
        date_added TEXT
    )''')

    # --- SEED DEMO DATA IF EMPTY ---
    c.execute("SELECT count(*) FROM products")
    if c.fetchone()[0] == 0:
        today = datetime.now()
        near_exp = (today + timedelta(days=2)).strftime("%Y-%m-%d")
        far_exp = (today + timedelta(days=180)).strftime("%Y-%m-%d")
        
        products = [
            ("Amul Milk", "111", 60, 50, 5, near_exp, "Dairy"), # Expiring
            ("Maggi Noodles", "222", 14, 10, 100, far_exp, "Snacks"),
            ("Coke 500ml", "333", 40, 30, 20, far_exp, "Beverages"),
            ("Bread", "444", 30, 25, 3, near_exp, "Bakery"), # Expiring
            ("Tata Salt", "555", 25, 18, 50, far_exp, "Grocery")
        ]
        c.executemany("INSERT INTO products (name, barcode, selling_price, cost_price, quantity, expiry_date, category) VALUES (?,?,?,?,?,?,?)", products)
        print("💎 Diamond Edition: Demo Data Loaded!")

    conn.commit()
    conn.close()

init_db()

# ==========================================
# 2. BACKEND API
# ==========================================

class BillItem(BaseModel):
    barcode: str
    quantity: int
    final_price: float # Price after discount

class BillPayload(BaseModel):
    items: list[BillItem]
    payment_mode: str # CASH or UDHAAR
    customer_name: str = ""
    customer_phone: str = ""

class ProductInput(BaseModel):
    barcode: str
    name: str
    price: float
    cost: float
    qty: int
    expiry: str

@app.get("/api/dashboard")
def get_stats():
    conn = sqlite3.connect(DB_FILE)
    
    # Financials
    today = datetime.now().strftime("%Y-%m-%d")
    sales = pd.read_sql_query(f"SELECT * FROM sales WHERE sale_date LIKE '{today}%'", conn)
    revenue = sales['total_amount'].sum() if not sales.empty else 0
    profit = sales['profit'].sum() if not sales.empty else 0
    
    # Inventory Health
    prods = pd.read_sql_query("SELECT * FROM products", conn)
    low_stock = len(prods[prods['quantity'] < 5])
    
    # Top Selling
    if not sales.empty:
        top_prod_id = sales['product_id'].mode()[0]
        top_name = prods[prods['id'] == top_prod_id]['name'].values[0] if top_prod_id in prods['id'].values else "None"
    else:
        top_name = "No Sales Yet"
        
    conn.close()
    return {"revenue": revenue, "profit": profit, "low_stock": low_stock, "top_selling": top_name}

@app.get("/api/products")
def get_products():
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query("SELECT * FROM products", conn)
    conn.close()
    
    products = df.to_dict(orient="records")
    today = datetime.now()
    
    for p in products:
        # Expiry Logic
        try:
            exp = datetime.strptime(p['expiry_date'], "%Y-%m-%d")
            days = (exp - today).days
            p['days_left'] = days
        except:
            p['days_left'] = 999
            
        # Happy Hour / Dynamic Pricing Logic
        if p['days_left'] <= 2:
            p['current_price'] = p['selling_price'] * 0.5
            p['discount_tag'] = "🔥 50% OFF"
        elif p['days_left'] <= 5:
            p['current_price'] = p['selling_price'] * 0.9
            p['discount_tag'] = "⚠️ 10% OFF"
        else:
            p['current_price'] = p['selling_price']
            p['discount_tag'] = ""
            
    return products

@app.get("/api/product/{barcode}")
def scan_product(barcode: str):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT * FROM products WHERE barcode=?", (barcode,))
    row = c.fetchone()
    conn.close()
    
    if row:
        return {"found": True, "id": row[0], "name": row[1], "barcode": row[2], 
                "selling_price": row[3], "cost_price": row[4], "quantity": row[5], "expiry_date": row[6]}
    return {"found": False}

@app.post("/api/products")
def add_product(p: ProductInput):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO products (name, barcode, selling_price, cost_price, quantity, expiry_date, category) VALUES (?,?,?,?,?,?,?)",
                  (p.name, p.barcode, p.price, p.cost, p.qty, p.expiry, "General"))
        c.execute("INSERT INTO stock_logs (product_id, quantity_added, supplier_name, date_added) VALUES (?,?,?,?)",
                  (c.lastrowid, p.qty, "Initial", datetime.now().strftime("%Y-%m-%d")))
        conn.commit()
    except:
        conn.close()
        raise HTTPException(status_code=400, detail="Barcode exists")
    conn.close()
    return {"message": "Created"}

@app.post("/api/wholesaler/add")
def add_stock(data: dict):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, quantity FROM products WHERE barcode=?", (data['barcode'],))
    row = c.fetchone()
    if row:
        c.execute("UPDATE products SET quantity=? WHERE id=?", (row[1] + int(data['quantity']), row[0]))
        c.execute("INSERT INTO stock_logs (product_id, quantity_added, supplier_name, date_added) VALUES (?,?,?,?)",
                  (row[0], data['quantity'], "Wholesaler Scan", datetime.now().strftime("%Y-%m-%d")))
        conn.commit()
    conn.close()
    return {"message": "Stock Added"}

@app.post("/api/bill")
def generate_bill(bill: BillPayload):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    bill_id = f"B-{int(datetime.now().timestamp())}"
    total = 0
    
    for item in bill.items:
        c.execute("SELECT id, cost_price, quantity FROM products WHERE barcode=?", (item.barcode,))
        row = c.fetchone()
        if not row: continue
        
        pid, cp, stock = row
        # Update Stock
        c.execute("UPDATE products SET quantity=? WHERE id=?", (stock - item.quantity, pid))
        
        # Record Sale
        profit = (item.final_price - cp) * item.quantity
        c.execute("INSERT INTO sales (bill_id, product_id, quantity, total_amount, profit, sale_date, payment_mode) VALUES (?,?,?,?,?,?,?)",
                  (bill_id, pid, item.quantity, item.final_price * item.quantity, profit, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), bill.payment_mode))
        
        total += item.final_price * item.quantity

    # Handle Udhaar
    wa_link = ""
    if bill.payment_mode == "UDHAAR":
        c.execute("INSERT INTO udhaar (customer_name, phone, amount, bill_id, date, status) VALUES (?,?,?,?,?,?,?)",
                  (bill.customer_name, bill.customer_phone, total, bill_id, datetime.now().strftime("%Y-%m-%d"), "PENDING"))
        
        msg = f"Namaste {bill.customer_name}! You have a pending credit of ₹{total} at Kirana Store. Please pay soon."
        wa_link = f"https://wa.me/91{bill.customer_phone}?text={urllib.parse.quote(msg)}"

    conn.commit()
    conn.close()
    return {"bill_id": bill_id, "wa_link": wa_link}

@app.get("/api/udhaar")
def get_udhaar():
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query("SELECT * FROM udhaar WHERE status='PENDING'", conn)
    conn.close()
    return df.to_dict(orient="records")

@app.post("/api/spin-reward")
def spin_reward(data: dict):
    if data['amount'] < 500: return {"allowed": False}
    rewards = [
        {"name": "Better Luck Next Time", "val": 0},
        {"name": "₹10 OFF", "val": 10},
        {"name": "₹50 OFF", "val": 50},
        {"name": "Free Chocolate", "val": 20}
    ]
    return {"allowed": True, "reward": random.choice(rewards)}

# ==========================================
# 3. FRONTEND (REACT + GLASSMORPHISM UI)
# ==========================================

@app.get("/", response_class=HTMLResponse)
def serve_ui():
    return """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>KiranaAI Ultimate</title>
    <script src="https://unpkg.com/react@17/umd/react.development.js" crossorigin></script>
    <script src="https://unpkg.com/react-dom@17/umd/react-dom.development.js" crossorigin></script>
    <script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/axios/0.21.1/axios.min.js"></script>
    <script src="https://unpkg.com/html5-qrcode" type="text/javascript"></script>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;500;700&display=swap" rel="stylesheet">
    <style>
        body { background: #0f0c29; background: linear-gradient(to right, #24243e, #302b63, #0f0c29); color: white; font-family: 'Outfit', sans-serif; }
        .glass { background: rgba(255, 255, 255, 0.05); backdrop-filter: blur(10px); border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37); }
        .glass-panel { background: rgba(17, 25, 40, 0.75); border: 1px solid rgba(255, 255, 255, 0.125); backdrop-filter: blur(16px) saturate(180%); }
        .neon-text { text-shadow: 0 0 10px rgba(0, 255, 255, 0.7); }
        .scanner-overlay { position: fixed; inset: 0; background: black; z-index: 50; display: flex; flex-direction: column; align-items: center; justify-center; }
        #reader { width: 100%; max-width: 400px; border-radius: 10px; overflow: hidden; border: 2px solid #00f2ff; }
        .sidebar-btn { transition: all 0.3s; }
        .sidebar-btn:hover, .active-btn { background: rgba(0, 242, 255, 0.15); color: #00f2ff; border-right: 3px solid #00f2ff; }
    </style>
</head>
<body>
    <div id="root"></div>
    <script type="text/babel">
        const { useState, useEffect, useRef } = React;

        function App() {
            const [view, setView] = useState('dashboard');
            const [products, setProducts] = useState([]);
            const [cart, setCart] = useState([]);
            const [stats, setStats] = useState({});
            const [udhaarList, setUdhaarList] = useState([]);
            
            // Scanner & Inputs
            const [barcode, setBarcode] = useState('');
            const [isScanning, setIsScanning] = useState(false);
            const scannerRef = useRef(null);
            
            // Modals
            const [showNewProd, setShowNewProd] = useState(false);
            const [newProdData, setNewProdData] = useState({});
            const [showUdhaarModal, setShowUdhaarModal] = useState(false);
            const [udhaarData, setUdhaarData] = useState({name:'', phone:''});

            // Voice
            const [isListening, setIsListening] = useState(false);

            useEffect(() => {
                fetchData();
                const interval = setInterval(fetchData, 5000); // Live Sync
                return () => clearInterval(interval);
            }, [view]);

            const fetchData = async () => {
                const p = await axios.get('/api/products');
                setProducts(p.data);
                const s = await axios.get('/api/dashboard');
                setStats(s.data);
                const u = await axios.get('/api/udhaar');
                setUdhaarList(u.data);
            };

            // --- UNIVERSAL SCAN LOGIC ---
            const handleScan = async (code) => {
                if(!code) return;
                const res = await axios.get(`/api/product/${code}`);
                
                if(res.data.found) {
                    const p = res.data;
                    // Happy Hour Pricing Logic applied in frontend for cart
                    const prodInList = products.find(prod => prod.id === p.id) || p;
                    const price = prodInList.current_price || p.selling_price;
                    
                    if(view === 'pos') {
                        const exist = cart.find(c => c.id === p.id);
                        if(exist) setCart(cart.map(c => c.id === p.id ? {...c, qty: c.qty+1} : c));
                        else setCart([...cart, {...p, qty: 1, current_price: price}]);
                    } else if (view === 'wholesaler') {
                        const q = prompt(`Adding stock for ${p.name}. Enter Qty:`, "10");
                        if(q) await axios.post('/api/wholesaler/add', {barcode: code, quantity: q});
                    }
                } else {
                    setNewProdData({barcode: code});
                    setShowNewProd(true);
                }
                setBarcode('');
            };

            // --- VOICE COMMAND ---
            const startVoice = () => {
                const recognition = new window.webkitSpeechRecognition();
                recognition.lang = 'en-US';
                setIsListening(true);
                recognition.onresult = (e) => {
                    const txt = e.results[0][0].transcript.toLowerCase();
                    if(txt.includes("checkout")) setShowUdhaarModal(true); // Default to checkout flow
                    else {
                        const p = products.find(prod => txt.includes(prod.name.toLowerCase().split(' ')[0].toLowerCase()));
                        if(p) handleScan(p.barcode);
                        else alert("Could not match product: " + txt);
                    }
                    setIsListening(false);
                };
                recognition.start();
            };

            // --- WEBCAM ---
            const startCam = () => {
                setIsScanning(true);
                setTimeout(() => {
                    const scanner = new Html5Qrcode("reader");
                    scannerRef.current = scanner;
                    scanner.start({facingMode: "environment"}, {fps: 10, qrbox: 250}, 
                        (decoded) => {
                            scanner.stop();
                            setIsScanning(false);
                            handleScan(decoded);
                        }
                    );
                }, 100);
            };

            // --- BILLING ---
            const checkout = async (mode) => {
                const payload = {
                    items: cart.map(c => ({barcode: c.barcode, quantity: c.qty, final_price: c.current_price})),
                    payment_mode: mode,
                    customer_name: udhaarData.name,
                    customer_phone: udhaarData.phone
                };
                const res = await axios.post('/api/bill', payload);
                if(res.data.wa_link) window.open(res.data.wa_link, '_blank');
                alert(`Bill Generated: ${res.data.bill_id}`);
                setCart([]); setShowUdhaarModal(false); fetchData();
            };

            const spinWheel = async () => {
                const total = cart.reduce((a,c)=>a+c.current_price*c.qty,0);
                const res = await axios.post('/api/spin-reward', {amount: total});
                if(res.data.allowed) {
                    alert(`🎉 You Won: ${res.data.reward.name}`);
                    if(res.data.reward.val > 0) {
                        setCart([...cart, {id: 999, name: "REWARD", current_price: -res.data.reward.val, qty: 1, barcode: "RW"}]);
                    }
                } else alert("Bill must be > ₹500 to Spin!");
            };

            const createProduct = async () => {
                await axios.post('/api/products', {
                    ...newProdData, 
                    price: parseFloat(newProdData.price), 
                    cost: parseFloat(newProdData.cost),
                    qty: parseInt(newProdData.qty),
                    expiry: newProdData.expiry || '2025-01-01'
                });
                setShowNewProd(false); fetchData();
            };

            const totalAmount = cart.reduce((a,c)=>a+c.current_price*c.qty, 0);

            return (
                <div className="flex h-screen overflow-hidden">
                    {/* SIDEBAR */}
                    <div className="w-20 lg:w-64 glass-panel border-r-0 flex flex-col z-20">
                        <div className="p-6 text-2xl font-bold text-center text-cyan-400 tracking-widest neon-text">KIRANA<br/>AI</div>
                        <nav className="flex-1 mt-6 space-y-2 px-3">
                            {['Dashboard', 'POS', 'Inventory', 'Wholesaler', 'Udhaar'].map(v => (
                                <button key={v} onClick={()=>setView(v.toLowerCase())} 
                                    className={`w-full text-left p-4 rounded-xl sidebar-btn ${view===v.toLowerCase() ? 'active-btn' : 'text-gray-400'}`}>
                                    {v}
                                </button>
                            ))}
                        </nav>
                        <div className="p-4 text-xs text-gray-500 text-center">v2.0 Ultimate</div>
                    </div>

                    {/* MAIN AREA */}
                    <div className="flex-1 flex flex-col relative">
                        {/* GLOBAL SEARCH BAR */}
                        <div className="h-20 glass-panel flex items-center px-8 justify-between z-10">
                            <div className="flex items-center gap-4 w-1/2">
                                <input autoFocus value={barcode} onChange={e=>setBarcode(e.target.value)} onKeyDown={e=>e.key==='Enter' && handleScan(barcode)}
                                    placeholder="Scan Barcode / Type Name..." className="w-full bg-gray-900/50 border border-gray-600 rounded-full px-6 py-3 focus:border-cyan-400 outline-none transition-all" />
                            </div>
                            <div className="flex gap-4">
                                <button onClick={startVoice} className={`p-3 rounded-full border border-gray-600 ${isListening ? 'bg-red-500 animate-pulse' : 'bg-gray-800'}`}>🎤</button>
                                <button onClick={startCam} className="bg-cyan-600 hover:bg-cyan-500 text-white px-6 py-2 rounded-full font-bold shadow-lg shadow-cyan-500/30 transition-all">📸 Scan</button>
                            </div>
                        </div>

                        <div className="flex-1 overflow-y-auto p-8 bg-gray-900/40">
                            
                            {/* DASHBOARD */}
                            {view === 'dashboard' && (
                                <div className="animate-fade-in">
                                    <h2 className="text-3xl font-bold mb-6 text-white">Store Analytics</h2>
                                    <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
                                        <div className="glass p-6 rounded-2xl border-l-4 border-green-500">
                                            <p className="text-gray-400 text-sm">Today's Profit</p>
                                            <p className="text-4xl font-bold text-green-400">₹{stats.profit}</p>
                                        </div>
                                        <div className="glass p-6 rounded-2xl border-l-4 border-blue-500">
                                            <p className="text-gray-400 text-sm">Revenue</p>
                                            <p className="text-4xl font-bold text-blue-400">₹{stats.revenue}</p>
                                        </div>
                                        <div className="glass p-6 rounded-2xl border-l-4 border-purple-500">
                                            <p className="text-gray-400 text-sm">Top Seller</p>
                                            <p className="text-xl font-bold text-purple-400 mt-2">{stats.top_selling}</p>
                                        </div>
                                        <div className="glass p-6 rounded-2xl border-l-4 border-red-500">
                                            <p className="text-gray-400 text-sm">Low Stock Alerts</p>
                                            <p className="text-4xl font-bold text-red-400">{stats.low_stock}</p>
                                        </div>
                                    </div>
                                </div>
                            )}

                            {/* POS SYSTEM */}
                            {view === 'pos' && (
                                <div className="flex gap-6 h-full">
                                    <div className="flex-1 glass rounded-2xl p-6 overflow-hidden flex flex-col">
                                        <div className="flex justify-between items-center mb-4">
                                            <h2 className="text-xl font-bold text-cyan-400">Shopping Cart</h2>
                                            {totalAmount > 500 && <button onClick={spinWheel} className="bg-yellow-500 text-black px-4 py-1 rounded-full font-bold animate-bounce">🎰 Spin Wheel</button>}
                                        </div>
                                        <div className="flex-1 overflow-y-auto space-y-2">
                                            {cart.map((item, i) => (
                                                <div key={i} className="bg-gray-800/50 p-4 rounded-xl flex justify-between items-center border border-gray-700">
                                                    <div>
                                                        <div className="font-bold">{item.name}</div>
                                                        <div className="text-xs text-gray-400">{item.barcode}</div>
                                                    </div>
                                                    <div className="text-right">
                                                        <div className="font-mono text-xl">₹{item.current_price * item.qty}</div>
                                                        {item.discount_tag && <div className="text-xs text-red-400">{item.discount_tag} applied</div>}
                                                    </div>
                                                </div>
                                            ))}
                                            {cart.length === 0 && <div className="text-center text-gray-500 mt-20">Scan items to begin...</div>}
                                        </div>
                                    </div>
                                    <div className="w-96 glass-panel rounded-2xl p-6 flex flex-col border border-cyan-500/20 shadow-2xl shadow-cyan-900/20">
                                        <div className="flex-1">
                                            <div className="flex justify-between text-gray-400 mb-2"><span>Items</span><span>{cart.length}</span></div>
                                            <div className="flex justify-between text-3xl font-bold text-white mb-6"><span>Total</span><span>₹{totalAmount}</span></div>
                                        </div>
                                        <button onClick={()=>checkout('CASH')} className="w-full bg-green-500 hover:bg-green-600 text-white py-4 rounded-xl font-bold text-xl mb-3 shadow-lg">💵 PAY CASH</button>
                                        <button onClick={()=>setShowUdhaarModal(true)} className="w-full bg-purple-600 hover:bg-purple-700 text-white py-4 rounded-xl font-bold text-xl shadow-lg">📒 UDHAAR</button>
                                    </div>
                                </div>
                            )}

                            {/* INVENTORY LIST */}
                            {view === 'inventory' && (
                                <div className="glass rounded-2xl overflow-hidden">
                                    <table className="w-full text-left">
                                        <thead className="bg-gray-800 text-gray-400 uppercase text-xs">
                                            <tr><th className="p-4">Product</th><th className="p-4">Stock</th><th className="p-4">Expiry</th><th className="p-4">Status</th></tr>
                                        </thead>
                                        <tbody>
                                            {products.map(p => (
                                                <tr key={p.id} className="border-b border-gray-700 hover:bg-gray-800/50">
                                                    <td className="p-4 font-bold">{p.name} <br/><span className="text-xs text-gray-500">{p.barcode}</span></td>
                                                    <td className="p-4 text-xl">{p.quantity}</td>
                                                    <td className="p-4">{p.expiry_date} <span className="text-red-400 text-xs block">{p.days_left} days left</span></td>
                                                    <td className="p-4">{p.discount_tag ? <span className="bg-red-500/20 text-red-400 px-2 py-1 rounded text-xs">{p.discount_tag}</span> : <span className="text-green-400">OK</span>}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}

                             {/* UDHAAR LEDGER */}
                             {view === 'udhaar' && (
                                <div>
                                    <h2 className="text-2xl font-bold mb-4">Pending Credits</h2>
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        {udhaarList.map((u,i) => (
                                            <div key={i} className="glass p-4 rounded-xl flex justify-between items-center">
                                                <div>
                                                    <div className="font-bold text-lg">{u.customer_name}</div>
                                                    <div className="text-gray-400">{u.phone}</div>
                                                    <div className="text-xs text-gray-500">{u.date}</div>
                                                </div>
                                                <div className="text-right">
                                                    <div className="text-2xl font-bold text-red-400">₹{u.amount}</div>
                                                    <button className="text-xs bg-green-600 px-3 py-1 rounded mt-2" onClick={()=>window.open(`https://wa.me/91${u.phone}?text=Please pay ₹${u.amount}`, '_blank')}>WhatsApp</button>
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            )}

                            {/* WHOLESALER */}
                            {view === 'wholesaler' && (
                                <div className="flex flex-col items-center justify-center h-full text-center">
                                    <div className="text-8xl mb-6 opacity-50">🚚</div>
                                    <h2 className="text-4xl font-bold mb-4">Stock Receive Mode</h2>
                                    <p className="text-xl text-gray-400 max-w-lg">Scan any item using the top bar or camera to instantly add inventory from suppliers.</p>
                                </div>
                            )}

                        </div>
                    </div>

                    {/* MODALS */}
                    {showNewProd && (
                        <div className="fixed inset-0 bg-black/80 flex items-center justify-center z-50">
                            <div className="glass-panel p-8 rounded-2xl w-96">
                                <h3 className="text-xl font-bold mb-4 text-cyan-400">New Product Detected</h3>
                                <input placeholder="Name" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-3" onChange={e=>setNewProdData({...newProdData, name: e.target.value})} />
                                <div className="flex gap-2">
                                    <input placeholder="Sell Price" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-3" onChange={e=>setNewProdData({...newProdData, price: e.target.value})} />
                                    <input placeholder="Cost Price" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-3" onChange={e=>setNewProdData({...newProdData, cost: e.target.value})} />
                                </div>
                                <input placeholder="Qty" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-3" onChange={e=>setNewProdData({...newProdData, qty: e.target.value})} />
                                <input placeholder="Expiry YYYY-MM-DD" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-6" onChange={e=>setNewProdData({...newProdData, expiry: e.target.value})} />
                                <button onClick={createProduct} className="w-full bg-cyan-600 py-3 rounded-xl font-bold">Save Product</button>
                            </div>
                        </div>
                    )}

                    {showUdhaarModal && (
                        <div className="fixed inset-0 bg-black/80 flex items-center justify-center z-50">
                            <div className="glass-panel p-8 rounded-2xl w-96 border border-purple-500">
                                <h3 className="text-xl font-bold mb-4 text-purple-400">📒 Udhaar Details</h3>
                                <input placeholder="Customer Name" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-3" onChange={e=>setUdhaarData({...udhaarData, name: e.target.value})} />
                                <input placeholder="Phone (9876543210)" className="w-full bg-gray-900 border border-gray-600 p-3 rounded mb-6" onChange={e=>setUdhaarData({...udhaarData, phone: e.target.value})} />
                                <button onClick={()=>checkout('UDHAAR')} className="w-full bg-purple-600 py-3 rounded-xl font-bold">Confirm & WhatsApp</button>
                                <button onClick={()=>setShowUdhaarModal(false)} className="w-full text-gray-400 mt-4">Cancel</button>
                            </div>
                        </div>
                    )}

                    {isScanning && (
                        <div className="scanner-overlay">
                            <div id="reader"></div>
                            <button onClick={()=>window.location.reload()} className="bg-red-500 text-white px-6 py-2 rounded mt-4">Close Camera</button>
                        </div>
                    )}

                </div>
            );
        }

        ReactDOM.render(<App />, document.getElementById('root'));
    </script>
</body>
</html>
    """

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)