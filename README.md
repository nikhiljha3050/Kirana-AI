# KiranaAI 🏪

A smart retail management system designed for local Kirana stores. I built this to help shopkeepers manage billing, inventory, and credit ("Udhaar") digitally without needing complex hardware.

The entire app (Backend + Frontend + Database) runs from a single Python file for easy deployment on any laptop.

## 🚀 Features

* **Smart POS (Billing):** Fast billing with Barcode scanning. Works with both USB Scanners and built-in Laptop Webcam.
* **Inventory Management:** Track stock levels. Adding new stock is as easy as scanning the item.
* **Udhaar (Credit) Ledger:** Manage customer credits. Sends automatic WhatsApp payment reminders with a payment link.
* **Expiry Alerts:** Items expiring soon (in < 5 days) are automatically discounted to clear stock.
* **Voice Commands:** Hands-free operation. Say "Checkout" or product names to add them.
* **Dashboard:** Real-time view of Today's Profit, Revenue, and Best Selling items.
* **Gamification:** "Spin the Wheel" discount for customers with bills over ₹500.

## 🛠️ Tech Stack

* **Backend:** Python (FastAPI)
* **Database:** SQLite (Zero configuration required)
* **Frontend:** React.js (Served directly via FastAPI)
* **Styling:** Tailwind CSS (Glassmorphism UI)
* **Libraries:** `pandas` (Analytics), `html5-qrcode` (Scanner)

## 💡 How it Works

* **First Run:** The app automatically creates a `kirana_diamond.db` file and fills it with some demo data (Amul Milk, Maggi, etc.) so you can test it immediately.
* **Selling:** Go to POS -> Scan Item -> Checkout.
* **Restocking:** Go to Wholesaler -> Scan Item -> Enter Qty.
* **New Products:** If you scan a barcode that doesn't exist, a popup appears to let you add it instantly.

## 📝 To-Do / Future Plans

* Add printer support for thermal receipts.
* Add a mobile-responsive view for the shopkeeper's phone.
* Integrate UPI QR code generation directly on the bill.

---
*Created for Hackathon 2026*
