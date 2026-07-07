import sqlite3
import os
import json
import uuid
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory, session

app = Flask(__name__, static_folder='.', static_url_path='')
app.secret_key = os.environ.get('SECRET_KEY', 'smartcare-clinic-secret-key-98765')

# ── Session Config ──────────────────────────────────────────────────
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False  # True in production with HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'smartcare.db')

def check_admin_auth():
    if session.get('admin_logged_in'):
        return True
    auth_header = request.headers.get('Authorization', '')
    if auth_header == 'Bearer admin123':
        return True
    return False

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # Appointments table
    c.execute('''
        CREATE TABLE IF NOT EXISTS appointments (
            id TEXT PRIMARY KEY,
            name TEXT,
            phone TEXT,
            email TEXT,
            date TEXT,
            doctor TEXT,
            reason TEXT,
            status TEXT DEFAULT 'Pending',
            bookedAt TEXT
        )
    ''')
    # Applications table
    c.execute('''
        CREATE TABLE IF NOT EXISTS applications (
            id TEXT PRIMARY KEY,
            name TEXT,
            phone TEXT,
            service TEXT,
            notes TEXT,
            status TEXT DEFAULT 'Pending',
            date TEXT
        )
    ''')
    # Settings table
    c.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')
    conn.commit()
    conn.close()

init_db()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ── CORS Headers for all responses ─────────────────────────────────
@app.after_request
def add_cors_headers(response):
    origin = request.headers.get('Origin', '')
    response.headers['Access-Control-Allow-Origin'] = origin or '*'
    response.headers['Access-Control-Allow-Credentials'] = 'true'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response

@app.route('/api/ping', methods=['GET'])
def ping():
    return jsonify({'status': 'ok', 'message': 'SmartCare API running'})

# ── STATIC FILE SERVING ────────────────────────────────────────────
@app.route('/')
def serve_index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def serve_file(path):
    try:
        return send_from_directory('.', path)
    except Exception:
        return jsonify({'error': 'Not found'}), 404

# ── ADMIN AUTH API ─────────────────────────────────────────────────
@app.route('/api/admin/login', methods=['POST', 'OPTIONS'])
def admin_login():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    data = request.get_json(silent=True) or {}
    password = data.get('password', '')
    if password == 'admin123':
        session['admin_logged_in'] = True
        session.permanent = True
        return jsonify({'success': True, 'message': 'Login successful'})
    return jsonify({'success': False, 'error': 'Invalid password'}), 401

@app.route('/api/admin/logout', methods=['POST', 'OPTIONS'])
def admin_logout():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    session.clear()
    return jsonify({'success': True})

@app.route('/api/admin/check-auth', methods=['GET', 'OPTIONS'])
def check_auth():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    return jsonify({'authenticated': bool(check_admin_auth())})

# ── ADMIN SETTINGS API ──────────────────────────────────────────────
@app.route('/api/admin/settings', methods=['GET', 'POST', 'OPTIONS'])
def admin_settings():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401
    
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        key = data.get('key')
        value = data.get('value')
        if not key:
            return jsonify({'error': 'Missing key'}), 400
        
        conn = get_db()
        c = conn.cursor()
        try:
            c.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, value))
            conn.commit()
            return jsonify({'success': True})
        except Exception as e:
            conn.rollback()
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    # GET method
    key = request.args.get('key')
    conn = get_db()
    c = conn.cursor()
    try:
        if key:
            c.execute('SELECT value FROM settings WHERE key = ?', (key,))
            row = c.fetchone()
            return jsonify({key: row['value'] if row else ''})
        else:
            c.execute('SELECT * FROM settings')
            rows = c.fetchall()
            return jsonify({r['key']: r['value'] for r in rows})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

# ── CHATBOT PROXY API ───────────────────────────────────────────────
@app.route('/api/chatbot/query', methods=['POST', 'OPTIONS'])
def chatbot_query():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    data = request.get_json(silent=True) or {}
    prompt = data.get('prompt', '')
    if not prompt:
        return jsonify({'error': 'Missing prompt'}), 400

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("SELECT value FROM settings WHERE key = 'geminiApiKey'")
        row = c.fetchone()
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    api_key = row['value'] if row else None
    if not api_key:
        return jsonify({'error': 'Gemini API not configured by admin'}), 503

    import urllib.request
    import urllib.error
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    payload = {
        "contents": [{
            "role": "user",
            "parts": [{"text": "You are MediBot, a highly knowledgeable AI medical assistant for SmartCare Clinic. Provide concise, accurate, and easy-to-understand medical information. Use emojis. Do not use markdown headers (like # or ##) just use bolding for emphasis. Always include a disclaimer that you are an AI and they should consult a doctor. User query: " + prompt}]
        }]
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = json.loads(response.read().decode('utf-8'))
            return jsonify(res_data)
    except urllib.error.HTTPError as e:
        try:
            err_body = json.loads(e.read().decode('utf-8'))
            return jsonify(err_body), e.code
        except Exception:
            return jsonify({'error': f'HTTP Error {e.code}'}), e.code
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── APPOINTMENTS API ───────────────────────────────────────────────
@app.route('/api/appointments', methods=['POST', 'OPTIONS'])
def create_appointment():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    data = request.get_json(silent=True) or {}

    # Validate required fields
    required = ['name', 'phone', 'date', 'doctor']
    for field in required:
        if not data.get(field, '').strip():
            return jsonify({'success': False, 'error': f'Missing required field: {field}'}), 400

    appt_id = "APT-" + str(uuid.uuid4())[:8].upper()
    now = datetime.utcnow().isoformat() + "Z"

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('''
            INSERT INTO appointments (id, name, phone, email, date, doctor, reason, status, bookedAt)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            appt_id,
            data.get('name', '').strip(),
            data.get('phone', '').strip(),
            data.get('email', '').strip(),
            data.get('date', '').strip(),
            data.get('doctor', '').strip(),
            data.get('reason', '').strip(),
            'Pending',
            now
        ))
        conn.commit()
        return jsonify({'success': True, 'id': appt_id, 'message': 'Appointment booked successfully'}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/appointments', methods=['GET', 'OPTIONS'])
def get_appointments():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    phone = request.args.get('phone', '').strip()
    conn = get_db()
    c = conn.cursor()

    try:
        if phone:
            # Public tracking endpoint for patient by phone number
            c.execute('SELECT * FROM appointments WHERE phone = ? ORDER BY bookedAt DESC', (phone,))
        else:
            # Admin only access
            if not check_admin_auth():
                conn.close()
                return jsonify({'error': 'Unauthorized - Please login as admin'}), 401
            c.execute('SELECT * FROM appointments ORDER BY bookedAt DESC')

        rows = [dict(r) for r in c.fetchall()]
        return jsonify(rows)
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/appointments/<string:appt_id>/status', methods=['PUT', 'OPTIONS'])
def update_appointment_status(appt_id):
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    status = data.get('status', '').strip()

    if status not in ('Pending', 'Approved', 'Rejected'):
        return jsonify({'error': 'Invalid status value'}), 400

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('UPDATE appointments SET status = ? WHERE id = ?', (status, appt_id))
        if c.rowcount == 0:
            return jsonify({'error': 'Appointment not found'}), 404
        conn.commit()
        return jsonify({'success': True, 'id': appt_id, 'status': status})
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/appointments/clear', methods=['DELETE', 'OPTIONS'])
def clear_appointments():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('DELETE FROM appointments')
        conn.commit()
        return jsonify({'success': True, 'message': 'All appointments cleared'})
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

# ── APPLICATIONS API ───────────────────────────────────────────────
@app.route('/api/applications', methods=['POST', 'OPTIONS'])
def create_application():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    data = request.get_json(silent=True) or {}

    # Validate required fields
    if not data.get('name', '').strip() or not data.get('phone', '').strip():
        return jsonify({'success': False, 'error': 'Name and phone are required'}), 400

    app_id = "APP-" + str(uuid.uuid4())[:8].upper()
    now = datetime.utcnow().isoformat() + "Z"

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('''
            INSERT INTO applications (id, name, phone, service, notes, status, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            app_id,
            data.get('name', '').strip(),
            data.get('phone', '').strip(),
            data.get('service', 'General Health Checkup').strip(),
            data.get('notes', '').strip(),
            'Pending',
            now
        ))
        conn.commit()
        return jsonify({'success': True, 'id': app_id, 'message': 'Application submitted successfully'}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/applications', methods=['GET', 'OPTIONS'])
def get_applications():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    phone = request.args.get('phone', '').strip()
    conn = get_db()
    c = conn.cursor()

    try:
        if phone:
            # Public tracking endpoint for client by phone number
            c.execute('SELECT * FROM applications WHERE phone = ? ORDER BY date DESC', (phone,))
        else:
            # Admin only access
            if not check_admin_auth():
                conn.close()
                return jsonify({'error': 'Unauthorized - Please login as admin'}), 401
            c.execute('SELECT * FROM applications ORDER BY date DESC')

        rows = [dict(r) for r in c.fetchall()]
        return jsonify(rows)
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/applications/<string:app_id>/status', methods=['PUT', 'OPTIONS'])
def update_application_status(app_id):
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    status = data.get('status', '').strip()

    if status not in ('Pending', 'Approved', 'Rejected'):
        return jsonify({'error': 'Invalid status value'}), 400

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('UPDATE applications SET status = ? WHERE id = ?', (status, app_id))
        if c.rowcount == 0:
            return jsonify({'error': 'Application not found'}), 404
        conn.commit()
        return jsonify({'success': True, 'id': app_id, 'status': status})
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

@app.route('/api/applications/clear', methods=['DELETE', 'OPTIONS'])
def clear_applications():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('DELETE FROM applications')
        conn.commit()
        return jsonify({'success': True, 'message': 'All applications cleared'})
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

# ── STATS API (Admin convenience) ─────────────────────────────────
@app.route('/api/stats', methods=['GET'])
def get_stats():
    if not check_admin_auth():
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute('SELECT status, COUNT(*) as cnt FROM appointments GROUP BY status')
        appt_stats = {r['status']: r['cnt'] for r in c.fetchall()}
        c.execute('SELECT status, COUNT(*) as cnt FROM applications GROUP BY status')
        app_stats = {r['status']: r['cnt'] for r in c.fetchall()}
        c.execute('SELECT COUNT(*) as total FROM appointments')
        total_appts = c.fetchone()['total']
        c.execute('SELECT COUNT(*) as total FROM applications')
        total_apps = c.fetchone()['total']
        return jsonify({
            'appointments': {'total': total_appts, **appt_stats},
            'applications': {'total': total_apps, **app_stats}
        })
    finally:
        conn.close()

if __name__ == '__main__':
    print("=" * 50)
    print("  SmartCare Clinic Backend v2.0")
    print("  Running on http://localhost:3000")
    print("  Admin password: admin123")
    print("=" * 50)
    app.run(host='0.0.0.0', port=3000, debug=True)
