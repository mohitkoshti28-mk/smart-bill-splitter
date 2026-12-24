import os
import sqlite3
import psycopg2
from datetime import date
from flask import Flask, render_template, request, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__,
            template_folder=os.path.join(BASE_DIR, 'templates'),
            static_folder=os.path.join(BASE_DIR, 'static'))

app.secret_key = os.environ.get('SECRET_KEY', 'bill_splitter_secret_2026')
DATABASE_URL = os.environ.get('DATABASE_URL')

ADMIN_USER = os.environ.get('ADMIN_USER', 'mohit_admin').lower()
ADMIN_PASS = os.environ.get('ADMIN_PASS', 'Mohit282510').strip()

def get_db():
    if DATABASE_URL:
        return psycopg2.connect(DATABASE_URL)
    return sqlite3.connect(os.path.join(BASE_DIR, 'bills.db'))

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    if DATABASE_URL:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS splits (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                friend_name TEXT NOT NULL,
                total_amount REAL NOT NULL,
                friend_owes REAL NOT NULL,
                split_date TEXT NOT NULL,
                is_settled INTEGER DEFAULT 0
            )
        ''')
    else:
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS splits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                friend_name TEXT NOT NULL,
                total_amount REAL NOT NULL,
                friend_owes REAL NOT NULL,
                split_date TEXT NOT NULL,
                is_settled INTEGER DEFAULT 0
            )
        ''')
    conn.commit()
    conn.close()

init_db()

@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        if username.lower() == ADMIN_USER:
            error = "यह यूज़रनेम आरक्षित है, कृपया दूसरा चुनें।"
        else:
            hashed_pw = generate_password_hash(password)
            conn = get_db()
            cursor = conn.cursor()
            p = '%s' if DATABASE_URL else '?'
            try:
                cursor.execute(f"INSERT INTO users (username, password) VALUES ({p}, {p})", (username, hashed_pw))
                conn.commit()
                conn.close()
                return redirect('/login')
            except Exception:
                conn.rollback()
                conn.close()
                error = "यह यूज़रनेम पहले से मौजूद है!"
    return render_template('register.html', error=error)

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        
        if username.lower() == ADMIN_USER and password == ADMIN_PASS:
            session['is_admin'] = True
            session['username'] = 'Admin'
            return redirect('/admin')
            
        conn = get_db()
        cursor = conn.cursor()
        p = '%s' if DATABASE_URL else '?'
        cursor.execute(f"SELECT id, password FROM users WHERE username = {p}", (username,))
        user = cursor.fetchone()
        conn.close()
        
        if user and check_password_hash(user[1], password):
            session['user_id'] = user[0]
            session['username'] = username
            return redirect('/')
        error = "गलत यूज़रनेम या पासवर्ड!"
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/admin')
def admin_dashboard():
    if not session.get('is_admin'):
        return redirect('/login')
        
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username FROM users ORDER BY id DESC")
    users = cursor.fetchall()
    
    cursor.execute("SELECT user_id, friend_owes, is_settled FROM splits")
    all_splits = cursor.fetchall()
    conn.close()
    
    users_data = []
    for u in users:
        uid, uname = u[0], u[1]
        u_splits = [s for s in all_splits if s[0] == uid]
        pending_amt = sum(s[1] for s in u_splits if s[2] == 0)
        users_data.append({
            "id": uid,
            "username": uname,
            "total_bills": len(u_splits),
            "pending_amt": pending_amt
        })
        
    return render_template('admin.html', users_data=users_data, total_bills=len(all_splits))

@app.route('/admin/delete_user/<int:uid>')
def delete_user(uid):
    if not session.get('is_admin'):
        return redirect('/login')
    conn = get_db()
    cursor = conn.cursor()
    p = '%s' if DATABASE_URL else '?'
    cursor.execute(f"DELETE FROM splits WHERE user_id = {p}", (uid,))
    cursor.execute(f"DELETE FROM users WHERE id = {p}", (uid,))
    conn.commit()
    conn.close()
    return redirect('/admin')

@app.route('/', methods=['GET', 'HEAD'])
def home():
    if session.get('is_admin'):
        return redirect('/admin')
    if 'user_id' not in session:
        return redirect('/login')
        
    uid = session['user_id']
    conn = get_db()
    cursor = conn.cursor()
    p = '%s' if DATABASE_URL else '?'
    cursor.execute(f"SELECT id, title, friend_name, total_amount, friend_owes, split_date, is_settled FROM splits WHERE user_id = {p} ORDER BY is_settled ASC, id DESC", (uid,))
    splits = cursor.fetchall()
    conn.close()
    
    total_pending = sum(s[4] for s in splits if s[6] == 0)
    total_settled = sum(s[4] for s in splits if s[6] == 1)
    
    # हर दोस्त के हिसाब से कुल बाकी उधार (Friend-wise Summary)
    friend_summary = {}
    for s in splits:
        if s[6] == 0:
            fname = s[2].strip().title()
            friend_summary[fname] = friend_summary.get(fname, 0) + s[4]
            
    return render_template('index.html', 
                           splits=splits, 
                           total_pending=total_pending, 
                           total_settled=total_settled,
                           friend_summary=friend_summary,
                           today=date.today().isoformat())

@app.route('/add_split', methods=['POST'])
def add_split():
    if 'user_id' not in session:
        return redirect('/login')
        
    title = request.form['title'].strip()
    friend_name = request.form['friend_name'].strip()
    total_amount = float(request.form['total_amount'])
    split_type = request.form['split_type']
    split_date = request.form['split_date']
    
    # अगर आधा-आधा (50-50) बांटना है तो आधी राशि, वरना पूरी राशि दोस्त पर उधार
    friend_owes = (total_amount / 2.0) if split_type == 'half' else total_amount
    
    conn = get_db()
    cursor = conn.cursor()
    p = '%s' if DATABASE_URL else '?'
    cursor.execute(f"INSERT INTO splits (user_id, title, friend_name, total_amount, friend_owes, split_date) VALUES ({p}, {p}, {p}, {p}, {p}, {p})",
                   (session['user_id'], title, friend_name, total_amount, friend_owes, split_date))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/settle/<int:sid>')
def settle_split(sid):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    cursor = conn.cursor()
    p = '%s' if DATABASE_URL else '?'
    cursor.execute(f"UPDATE splits SET is_settled = 1 WHERE id = {p} AND user_id = {p}", (sid, session['user_id']))
    conn.commit()
    conn.close()
    return redirect('/')

@app.route('/delete_split/<int:sid>')
def delete_split(sid):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    cursor = conn.cursor()
    p = '%s' if DATABASE_URL else '?'
    cursor.execute(f"DELETE FROM splits WHERE id = {p} AND user_id = {p}", (sid, session['user_id']))
    conn.commit()
    conn.close()
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)
