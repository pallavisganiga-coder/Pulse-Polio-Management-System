from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, render_template, request, session, redirect, url_for, send_file
import sqlite3
import csv
import io
import psycopg
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from datetime import date, datetime
import os
from dotenv import load_dotenv
load_dotenv()
def get_db_connection():
    return psycopg.connect(os.getenv('DATABASE_URL'))

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY')

# Create database and table
def init_db():
    conn = sqlite3.connect('pulse_polio.db')
    
    # Create admin credentials table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL,
            password TEXT NOT NULL
        )
    ''')

    # Insert default admin credentials if not available
    conn.execute("""
        INSERT INTO admin (id, username, password)
        SELECT 1, 'admin', 'admin123'
        WHERE NOT EXISTS (
            SELECT 1 FROM admin WHERE id = 1
        )
    """)

    # Convert existing plain-text password into a secure hash
    admin_data = conn.execute(
        "SELECT password FROM admin WHERE id=1"
    ).fetchone()

    if admin_data and not admin_data[0].startswith(("scrypt:", "pbkdf2:")):
        hashed_password = generate_password_hash(admin_data[0])
        conn.execute(
            "UPDATE admin SET password=? WHERE id=1",
            (hashed_password,)
        )

    conn.execute('''
        CREATE TABLE IF NOT EXISTS children (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            parent_name TEXT NOT NULL,
            mobile TEXT NOT NULL,
            email TEXT NOT NULL,
            address TEXT,
            child_name TEXT NOT NULL,
            dob TEXT NOT NULL,
            gender TEXT NOT NULL,
            centre TEXT NOT NULL
        )
    ''')

        # Create vaccination centres table
    conn.execute('''
        CREATE TABLE IF NOT EXISTS centres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            centre_name TEXT NOT NULL,
            location TEXT NOT NULL,
            contact TEXT
        )
    ''')

    # Add vaccination status column if it does not exist
    columns = [row[1] for row in
               conn.execute("PRAGMA table_info(children)").fetchall()]

    if 'vaccination_status' not in columns:
        conn.execute("""
            ALTER TABLE children
            ADD COLUMN vaccination_status TEXT DEFAULT 'Pending'
        """)

        # Add original vaccination centres if they do not exist
    original_centres = [
        ('Kundapura Health Centre', 'Kundapura', ''),
        ('Udupi Health Centre', 'Udupi', ''),
        ('Mangalore Health Centre', 'Mangalore', '')
    ]

    for name, location, contact in original_centres:
        conn.execute(
            """INSERT INTO centres (centre_name, location, contact)
               SELECT ?, ?, ?
               WHERE NOT EXISTS (
                   SELECT 1 FROM centres WHERE centre_name = ?
               )""",
            (name, location, contact, name)
        )

    conn.commit()
    conn.close()

def init_postgres_db():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL,
            password TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS centres (
            id SERIAL PRIMARY KEY,
            centre_name TEXT NOT NULL,
            location TEXT NOT NULL,
            contact TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS children (
            id SERIAL PRIMARY KEY,
            parent_name TEXT NOT NULL,
            mobile TEXT NOT NULL,
            email TEXT NOT NULL,
            address TEXT,
            child_name TEXT NOT NULL,
            dob TEXT NOT NULL,
            gender TEXT NOT NULL,
            centre TEXT NOT NULL,
            vaccination_status TEXT DEFAULT 'Pending'
        )
    """)

    conn.commit()
    conn.close()

# Welcome Dashboard
@app.route('/')
def welcome():
    return render_template('welcome.html')


# Home page
@app.route('/home')
def home():
    return render_template('index.html')

# About Page
@app.route('/about')
def about():
    return render_template('about.html')

# Vaccination Centres Page
@app.route('/centres')
def centres_page():
    return render_template('centres.html')

# Contact Page
@app.route('/contact')
def contact():
    return render_template('contact.html')


# Child registration
@app.route('/register', methods=['GET', 'POST'])
def register():

    if request.method == 'POST':

        parent_name = request.form['parent_name']
        mobile = request.form['mobile']
        email = request.form['email']
        address = request.form['address']

        child_name = request.form['child_name']
        dob = request.form['dob']
        gender = request.form['gender']
        centre = request.form['centre']

        conn = get_db_connection()

        conn.execute('''
            INSERT INTO children
            (parent_name, mobile, email, address,
             child_name, dob, gender, centre)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ''', (parent_name, mobile, email, address,
              child_name, dob, gender, centre))

        conn.commit()
        conn.close()

        return render_template(
            'success.html',
            child_name=child_name,
            parent_name=parent_name
        )

    conn = get_db_connection()
    centres = conn.execute(
        "SELECT centre_name FROM centres ORDER BY centre_name"
    ).fetchall()
    conn.close()
    return render_template(
        'register.html',
        today=date.today().isoformat(),
        centres=centres
    )



# Admin Login
@app.route('/login', methods=['GET', 'POST'])
def login():

    if request.method == 'POST':

        username = request.form['username']
        password = request.form['password']

        conn = get_db_connection()

        admin = conn.execute(
            "SELECT * FROM admin WHERE username=%s",
            (username,)
        ).fetchone()

        conn.close()

        if admin and check_password_hash(admin[2], password):

            session['admin'] = True

            return redirect(url_for('admin'))

        else:
            return render_template(
                'login.html',
                error='Invalid username or password'
            )

    return render_template('login.html')



# Change Admin Password
@app.route('/change_password', methods=['GET', 'POST'])
def change_password():

    if not session.get('admin'):
        return redirect(url_for('login'))

    if request.method == 'POST':

        current_password = request.form['current_password']
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']

        conn = get_db_connection()

        admin = conn.execute(
            "SELECT * FROM admin WHERE id=1"
        ).fetchone()

        if not admin or not check_password_hash(
            admin[2], current_password
        ):
            conn.close()
            return render_template(
                'change_password.html',
                error='Current password is incorrect'
            )

        if new_password != confirm_password:
            conn.close()
            return render_template(
                'change_password.html',
                error='New passwords do not match'
            )

        if len(new_password) < 8:
            conn.close()
            return render_template(
                'change_password.html',
                error='Password must contain at least 8 characters'
            )

        hashed_password = generate_password_hash(new_password)

        conn.execute(
            "UPDATE admin SET password=%s WHERE id=1",
            (hashed_password,)
        )

        conn.commit()
        conn.close()

        return render_template(
            'change_password.html',
            success='Password changed successfully!'
        )

    return render_template('change_password.html')


# Admin Logout
@app.route('/logout')
def logout():

    session.pop('admin', None)

    return redirect(url_for('home'))




@app.route('/admin')
def admin():

    if not session.get('admin'):
        return redirect(url_for('login'))

    search = request.args.get('search', '')
    status_filter = request.args.get('status', '')
    centre_filter = request.args.get('centre', '')

    conn = get_db_connection()

    # Build search and filter query
    query = "SELECT * FROM children WHERE 1=1"
    params = []

    if search:
        query += " AND child_name LIKE %s"
        params.append('%' + search + '%')

    if status_filter:
        query += " AND vaccination_status = %s"
        params.append(status_filter)

    if centre_filter:
        query += " AND centre = %s"
        params.append(centre_filter)

    children = conn.execute(query, params).fetchall()

    # Dashboard statistics
    total = conn.execute(
        "SELECT COUNT(*) FROM children"
    ).fetchone()[0]

    male = conn.execute(
        "SELECT COUNT(*) FROM children WHERE gender='Male'"
    ).fetchone()[0]

    female = conn.execute(
        "SELECT COUNT(*) FROM children WHERE gender='Female'"
    ).fetchone()[0]

    vaccinated = conn.execute(
        "SELECT COUNT(*) FROM children WHERE vaccination_status='Vaccinated'"
    ).fetchone()[0]

    pending = conn.execute(
        "SELECT COUNT(*) FROM children WHERE vaccination_status='Pending'"
    ).fetchone()[0]

    not_vaccinated = conn.execute(
        "SELECT COUNT(*) FROM children WHERE vaccination_status='Not Vaccinated'"
    ).fetchone()[0]

    if total > 0:
        vaccination_percentage = round((vaccinated / total) * 100)
    else:
        vaccination_percentage = 0

    centres = conn.execute(
        "SELECT COUNT(DISTINCT centre) FROM children"
    ).fetchone()[0]

    # Get vaccination centre names for dropdown
    centre_list = conn.execute(
        "SELECT centre_name FROM centres ORDER BY centre_name"
    ).fetchall()

    # Get 5 most recent registrations
    recent_children = conn.execute(
        "SELECT * FROM children ORDER BY id DESC LIMIT 5"
    ).fetchall()

    conn.close()

    return render_template(
        'admin.html',
        children=children,
        recent_children=recent_children,
        total=total,
        male=male,
        female=female,
        vaccinated=vaccinated,
        pending=pending,
        not_vaccinated=not_vaccinated,
        vaccination_percentage=vaccination_percentage,
        centres=centres,
        centre_list=centre_list,
        search=search,
        status_filter=status_filter,
        centre_filter=centre_filter
    )


# Add Vaccination Centre
@app.route('/add_centre', methods=['GET', 'POST'])
def add_centre():

    if not session.get('admin'):
        return redirect(url_for('login'))

    if request.method == 'POST':

        centre_name = request.form['centre_name']
        location = request.form['location']
        contact = request.form['contact']

        conn = get_db_connection()

        conn.execute(
            """INSERT INTO centres (centre_name, location, contact)
               VALUES (%s, %s, %s)""",
            (centre_name, location, contact)
        )

        conn.commit()
        conn.close()

        return redirect(url_for('manage_centres'))

    return render_template('add_centre.html')

# Manage Vaccination Centres
@app.route('/manage_centres')
def manage_centres():

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    centres = conn.execute(
        "SELECT * FROM centres ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template(
        'manage_centres.html',
        centres=centres
    )


# Delete Vaccination Centre
@app.route('/delete_centre/<int:id>', methods=['POST'])
def delete_centre(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    conn.execute(
        "DELETE FROM centres WHERE id=%s",
        (id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for('manage_centres'))

# Edit Vaccination Centre
@app.route('/edit_centre/<int:id>', methods=['GET', 'POST'])
def edit_centre(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    if request.method == 'POST':

        centre_name = request.form['centre_name']
        location = request.form['location']
        contact = request.form['contact']

        old_centre = conn.execute(
            "SELECT centre_name FROM centres WHERE id=%s",
            (id,)
        ).fetchone()

        if old_centre is None:
            conn.close()
            return "Vaccination centre not found", 404

        old_centre_name = old_centre[0]

        conn.execute(
            """UPDATE centres
               SET centre_name=%s, location=%s, contact=%s
               WHERE id=%s""",
            (centre_name, location, contact, id)
        )

        conn.execute(
            "UPDATE children SET centre=%s WHERE centre=%s",
            (centre_name, old_centre_name)
        )

        conn.commit()
        conn.close()

        return redirect(url_for('manage_centres'))

    centre = conn.execute(
        "SELECT * FROM centres WHERE id=%s",
        (id,)
    ).fetchone()

    conn.close()

    if centre is None:
        return "Vaccination centre not found", 404

    return render_template('edit_centre.html', centre=centre)

# Edit Child Details
@app.route('/edit/<int:id>', methods=['GET', 'POST'])
def edit_child(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    if request.method == 'POST':

        data = (
            request.form['parent_name'],
            request.form['mobile'],
            request.form['email'],
            request.form['address'],
            request.form['child_name'],
            request.form['dob'],
            request.form['gender'],
            request.form['centre'],
            id
        )

        conn.execute('''
            UPDATE children
            SET parent_name=%s, mobile=%s, email=%s,
                address=%s, child_name=%s, dob=%s,
                gender=%s, centre=%s
            WHERE id=%s
        ''', data)

        conn.commit()
        conn.close()

        return redirect(url_for('admin'))

    child = conn.execute(
        "SELECT * FROM children WHERE id=%s", (id,)
    ).fetchone()

    conn.close()

    if child is None:
        return "Child record not found", 404

    return render_template('edit.html', child=child)

# Delete Child Record
@app.route('/delete/<int:id>', methods=['POST'])
def delete_child(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    conn.execute(
        "DELETE FROM children WHERE id=%s",
        (id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for('admin'))


# Update Vaccination Status
@app.route('/update_status/<int:id>', methods=['POST'])
def update_status(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    status = request.form['vaccination_status']

    conn = get_db_connection()

    conn.execute(
        "UPDATE children SET vaccination_status=%s WHERE id=%s",
        (status, id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for('admin'))


# Generate Vaccination Certificate
@app.route('/certificate/<int:id>')
def generate_certificate(id):

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    child = conn.execute(
        "SELECT * FROM children WHERE id=%s", (id,)
    ).fetchone()

    conn.close()

    if child is None:
        return "Child record not found", 404

    if child[9] != 'Vaccinated':
        return "Certificate is available only for vaccinated children", 403

    output = io.BytesIO()

    pdf = canvas.Canvas(
        output,
        pagesize=landscape(A4)
    )

    width, height = landscape(A4)

    # Background
    pdf.setFillColor(colors.HexColor("#f4fbf7"))
    pdf.rect(0, 0, width, height, fill=1, stroke=0)

    # Outer border
    pdf.setStrokeColor(colors.HexColor("#087f8c"))
    pdf.setLineWidth(5)
    pdf.rect(25, 25, width - 50, height - 50)

    # Inner border
    pdf.setStrokeColor(colors.HexColor("#28a745"))
    pdf.setLineWidth(1.5)
    pdf.rect(35, 35, width - 70, height - 70)

    # Heading
    pdf.setFillColor(colors.HexColor("#087f8c"))
    pdf.setFont("Helvetica-Bold", 30)
    pdf.drawCentredString(
        width / 2, height - 95,
        "PULSE POLIO"
    )

    pdf.setFillColor(colors.HexColor("#333333"))
    pdf.setFont("Helvetica-Bold", 19)
    pdf.drawCentredString(
        width / 2, height - 125,
        "VACCINATION CERTIFICATE"
    )

    # Decorative line
    pdf.setStrokeColor(colors.HexColor("#28a745"))
    pdf.setLineWidth(2)
    pdf.line(170, height - 145, width - 170, height - 145)

    # Certificate ID
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        65, height - 175,
        "Certificate ID: PP-" + str(id).zfill(5)
    )

    # Certificate content
    pdf.setFont("Helvetica", 15)
    pdf.drawCentredString(
        width / 2, height - 205,
        "This is to certify that"
    )

    pdf.setFillColor(colors.HexColor("#087f8c"))
    pdf.setFont("Helvetica-Bold", 26)
    pdf.drawCentredString(
        width / 2, height - 245,
        str(child[5])
    )

    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica", 13)

    pdf.drawCentredString(
        width / 2, height - 280,
        "Parent Name: " + str(child[1])
    )

    pdf.drawCentredString(
        width / 2, height - 305,
        "Date of Birth: " + str(child[6])
    )

    pdf.drawCentredString(
        width / 2, height - 330,
        "Gender: " + str(child[7])
    )

    pdf.drawCentredString(
        width / 2, height - 355,
        "Vaccination Centre: " + str(child[8])
    )

    pdf.setFillColor(colors.HexColor("#218838"))
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawCentredString(
        width / 2, height - 390,
        "Vaccination Status: VACCINATED"
    )

    # Certificate date
    pdf.setFillColor(colors.black)
    pdf.setFont("Helvetica", 12)
    pdf.drawCentredString(
        width / 2, height - 420,
        "Certificate Date: " + date.today().strftime("%d-%m-%Y")
    )

    # Signature area
    pdf.setStrokeColor(colors.black)
    pdf.line(width - 210, 85, width - 65, 85)

    pdf.setFont("Helvetica", 10)
    pdf.drawCentredString(
        width - 137, 68,
        "Admin Signature"
    )

    # Footer
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        65, 65,
        "Pulse Polio Management System"
    )

    pdf.setFont("Helvetica-Oblique", 8)
    pdf.drawCentredString(
        width / 2, 48,
        "Computer-generated project record. Verify against the registered vaccination details."
    )

    pdf.save()

    output.seek(0)

    return send_file(
        output,
        mimetype='application/pdf',
        as_attachment=False,
        download_name='Vaccination_Certificate.pdf'
    )


# Export Child Records to CSV
@app.route('/export')
def export_csv():

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    children = conn.execute("""
        SELECT id, parent_name, mobile, email, address,
               child_name, dob, gender, centre,
               vaccination_status
        FROM children
    """).fetchall()

    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        'ID', 'Parent Name', 'Mobile', 'Email',
        'Address', 'Child Name', 'Date of Birth',
        'Gender', 'Vaccination Centre',
        'Vaccination Status'
    ])

    writer.writerows(children)

    output.seek(0)

    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8-sig')),
        mimetype='text/csv',
        as_attachment=True,
        download_name='Pulse_Polio_Records.csv'
    )


# Export Child Records to PDF
@app.route('/export_pdf')
def export_pdf():

    if not session.get('admin'):
        return redirect(url_for('login'))

    conn = get_db_connection()

    children = conn.execute("""
        SELECT id, parent_name, mobile, child_name,
               dob, gender, centre, vaccination_status
        FROM children
    """).fetchall()

    conn.close()

    output = io.BytesIO()

    pdf = canvas.Canvas(
        output,
        pagesize=landscape(A4)
    )

    width, height = landscape(A4)

    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawCentredString(
        width / 2, height - 40,
        "PULSE POLIO VACCINATION REPORT"
    )

    # Report Generation Date and Time
    pdf.setFont("Helvetica", 9)
    pdf.drawString(
        40, height - 55,
        "Generated On: " + datetime.now().strftime("%d-%m-%Y %I:%M %p")
    )

    # Vaccination Summary
    total = len(children)
    vaccinated = sum(1 for child in children if child[7] == 'Vaccinated')
    pending = sum(1 for child in children if child[7] == 'Pending')
    not_vaccinated = sum(
        1 for child in children
        if child[7] == 'Not Vaccinated'
    )

    percentage = round((vaccinated / total) * 100) if total > 0 else 0

    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(40, height - 70, "Vaccination Summary")

    pdf.setFont("Helvetica", 10)
    pdf.drawString(40, height - 90, "Total Children: " + str(total))
    pdf.drawString(200, height - 90, "Vaccinated: " + str(vaccinated))
    pdf.drawString(350, height - 90, "Pending: " + str(pending))
    pdf.drawString(480, height - 90, "Not Vaccinated: " + str(not_vaccinated))
    pdf.drawString(650, height - 90, "Completion: " + str(percentage) + "%")

    headers = [
        "ID", "Parent", "Mobile", "Child",
        "DOB", "Gender", "Centre", "Status"
    ]

    x_positions = [40, 75, 175, 250, 330, 400, 465, 600]

    y = height - 135

    pdf.setFont("Helvetica-Bold", 9)

    for i, header in enumerate(headers):
        pdf.drawString(x_positions[i], y, header)

    y -= 20

    pdf.setFont("Helvetica", 8)

    for child in children:

        if y < 50:
            pdf.showPage()
            y = height - 50
            pdf.setFont("Helvetica", 8)

        for i, value in enumerate(child):
            pdf.drawString(
                x_positions[i],
                y,
                str(value)[:22]
            )

        y -= 20

    pdf.save()

    output.seek(0)

    return send_file(
        output,
        mimetype='application/pdf',
        as_attachment=True,
        download_name='Pulse_Polio_Report.pdf'
    )

if __name__ == '__main__':
    init_postgres_db()
    app.run(debug=False)
