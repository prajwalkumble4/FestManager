from flask import Flask, render_template, request, redirect, url_for, g, send_file, jsonify
import sqlite3
import os
import json
import random
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from io import BytesIO

app = Flask(__name__)
DATABASE = 'fest_database_v5.db'

TEAM_ALIASES = {
    "Aavirbhav - Shatranj ka khel": ["Apollo", "Matrix", "Nexus", "Cipher", "Pixel", "Cobalt", "Logic", "Vector",
                                     "Syntax", "Kernel"],
    "Vanijya - The Corporate Clash": ["Titan", "Apex", "Vault", "Ledger", "Equity", "Sterling", "Bullion", "Summit",
                                      "Fiscal", "Prime"],
    "Vigyan - The Science Symphony": ["Nova", "Atom", "Cosmos", "Flora", "Gene", "Helix", "Orbit", "Pulse", "Quark",
                                      "Radiant"],
    "Kala - The Arts Aesthetic": ["Canvas", "Rhythm", "Aura", "Muse", "Lyric", "Tempo", "Palette", "Fresco", "Sonata",
                                  "Hue"],
    "Prabandhan - The Management Matrix": ["Pinnacle", "Vision", "Quest", "Focus", "Drive", "Pace", "Core", "Strata",
                                           "Merit", "Acumen"]
}


def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def init_db():
    with app.app_context():
        db = get_db()
        db.execute('''
                   CREATE TABLE IF NOT EXISTS registrations
                   (id INTEGER PRIMARY KEY AUTOINCREMENT, team_alias TEXT NOT NULL, 
                    team_leader TEXT NOT NULL, leader_phone TEXT NOT NULL, 
                    college_name TEXT NOT NULL, course_level TEXT NOT NULL, 
                    course_name TEXT NOT NULL, fest_theme TEXT NOT NULL, 
                    event_name TEXT NOT NULL, participants_data TEXT NOT NULL, 
                    payment_status TEXT DEFAULT 'Pending', utr_number TEXT)
                   ''')
        db.commit()


if not os.path.exists(DATABASE):
    init_db()


def get_unique_alias(theme, db_conn):
    pool = TEAM_ALIASES.get(theme, ["Delta", "Echo", "Foxtrot", "Golf", "Hotel"])
    cur = db_conn.execute('SELECT team_alias FROM registrations')
    used_aliases = {row['team_alias'].upper() for row in cur.fetchall()}
    available_names = list(set(name.upper() for name in pool) - used_aliases)

    if available_names:
        return random.choice(available_names)
    else:
        nato = ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]
        return f"{random.choice(pool)} {random.choice(nato)}".upper()


@app.route('/', methods=['GET', 'POST'])
def register():
    error_message = None
    if request.method == 'POST':
        cart_data_raw = request.form.get('cart_data')
        utr_number = request.form.get('utr_number', 'SIMULATED')

        if cart_data_raw:
            cart_data = json.loads(cart_data_raw)
            if not cart_data.get('college_name') or not cart_data.get('team_leader') or len(
                    cart_data.get('leader_phone', '')) != 10 or not cart_data.get('events'):
                return render_template('index.html', error="FATAL ERROR: Core registration details are missing.")

            db = get_db()
            primary_theme = cart_data['events'][0]['fest_theme']
            team_alias = get_unique_alias(primary_theme, db)

            for event in cart_data['events']:
                db.execute('''
                           INSERT INTO registrations (team_alias, team_leader, leader_phone, college_name, course_level, course_name, fest_theme, event_name, participants_data, utr_number)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                           ''',
                           (team_alias, cart_data['team_leader'], cart_data['leader_phone'], cart_data['college_name'],
                            cart_data['course_level'], cart_data['course_name'], event['fest_theme'],
                            event['event_name'], json.dumps(event['participants']), utr_number))
            db.commit()
            return redirect(url_for('register_success', alias=team_alias))

    return render_template('index.html', error=error_message)


@app.route('/success/<string:alias>')
def register_success(alias):
    db = get_db()
    cur = db.execute('SELECT * FROM registrations WHERE team_alias = ?', (alias,))
    records_raw = cur.fetchall()

    records = []
    for row in records_raw:
        r_dict = dict(row)
        r_dict['participants'] = json.loads(r_dict['participants_data'])
        records.append(r_dict)

    return render_template('index.html', success=1, alias=alias, records=records)


@app.route('/download_receipt/<string:alias>')
def download_receipt(alias):
    db = get_db()
    cur = db.execute('SELECT * FROM registrations WHERE team_alias = ?', (alias,))
    records = cur.fetchall()
    if not records:
        return "Receipt not found", 404
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    p.setFont("Helvetica-Bold", 20)
    p.drawString(50, height - 50, "Official Fest Registration Receipt")
    p.setFont("Helvetica", 12)

    p.drawString(50, height - 80, f"Confidential Team Alias: {alias.upper()}")
    p.drawString(50, height - 100, f"Institution: {records[0]['college_name']}")
    p.drawString(50, height - 120, f"Team Leader: {records[0]['team_leader']} - {records[0]['leader_phone']}")
    p.drawString(50, height - 140, f"Payment UTR Ref: {records[0]['utr_number']}")
    p.line(50, height - 150, width - 50, height - 150)

    y_position = height - 180
    for record in records:
        p.setFont("Helvetica-Bold", 14)
        p.drawString(50, y_position, f"Event: {record['event_name']}")
        y_position -= 20
        participants = json.loads(record['participants_data'])
        p.setFont("Helvetica", 11)
        for part in participants:
            p.drawString(70, y_position, f"- {part['name']} - {part['phone']}")
            y_position -= 15
        y_position -= 10
        if y_position < 100:
            p.showPage()
            y_position = height - 50

    p.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"{alias}_Receipt.pdf", mimetype='application/pdf')


@app.route('/admin')
def admin():
    db = get_db()
    cur = db.execute('SELECT * FROM registrations ORDER BY id DESC')
    registrations_raw = cur.fetchall()
    registrations = []

    unique_teams = set()
    total_pending = 0
    total_participants = 0
    event_counts = {}

    for row in registrations_raw:
        row_dict = dict(row)
        try:
            row_dict['participants'] = json.loads(row_dict['participants_data'])
            row_dict['team_size_actual'] = len(row_dict['participants'])
        except:
            row_dict['participants'] = []
            row_dict['team_size_actual'] = 0

        registrations.append(row_dict)

        unique_teams.add(f"{row_dict['team_alias']}_{row_dict['utr_number']}")
        total_participants += row_dict['team_size_actual']

        if row_dict['payment_status'] in ['Verified', 'Completed']:
            e_name = row_dict['event_name']
            event_counts[e_name] = event_counts.get(e_name, 0) + 1
        else:
            total_pending += 1

    kpis = {'teams': len(unique_teams), 'pending': total_pending, 'participants': total_participants}

    return render_template('admin.html', registrations=registrations, event_counts=event_counts, kpis=kpis)


@app.route('/update_status/<int:reg_id>/<string:new_status>', methods=['GET', 'POST'])
def update_status(reg_id, new_status):
    if new_status in ['Pending', 'Verified', 'Completed']:
        db = get_db()
        db.execute('UPDATE registrations SET payment_status = ? WHERE id = ?', (new_status, reg_id))
        db.commit()
    return jsonify({'success': True, 'new_status': new_status})


@app.route('/delete_registration/<int:reg_id>', methods=['GET', 'POST'])
def delete_registration(reg_id):
    db = get_db()
    db.execute('DELETE FROM registrations WHERE id = ?', (reg_id,))
    db.commit()
    return jsonify({'success': True})


if __name__ == '__main__':
    app.run(debug=True)