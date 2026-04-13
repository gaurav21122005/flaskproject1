from flask import Flask, render_template, request, redirect, flash, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from datetime import datetime, timedelta
from sqlalchemy import func

# PDF
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///db.sqlite3'

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------------- MODELS ----------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100))
    password = db.Column(db.String(100))
    is_admin = db.Column(db.Boolean, default=False)

class Slot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(10))
    status = db.Column(db.String(10), default='free')

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer)
    slot_id = db.Column(db.Integer)
    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)
    price = db.Column(db.Integer)
    payment_status = db.Column(db.String(20), default='Pending')

    # 📍 Find My Car
    latitude = db.Column(db.String(50))
    longitude = db.Column(db.String(50))

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ---------------- AUTO RELEASE ----------------
def auto_release():
    now = datetime.now()
    expired = Booking.query.filter(Booking.end_time < now).all()

    for b in expired:
        slot = Slot.query.get(b.slot_id)
        if slot:
            slot.status = 'free'
        db.session.delete(b)

    db.session.commit()

# ---------------- ROUTES ----------------
@app.route('/')
def home():
    return redirect('/login')

# REGISTER
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        user = User(username=request.form['username'], password=request.form['password'])
        db.session.add(user)
        db.session.commit()
        flash("✅ Registration Successful")
        return redirect('/login')
    return render_template('register.html')

# LOGIN
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username'], password=request.form['password']).first()
        if user:
            login_user(user)
            flash("✅ Login Successful")
            return redirect('/admin' if user.is_admin else '/dashboard')
        else:
            flash("❌ Invalid Login")
    return render_template('login.html')

# DASHBOARD
@app.route('/dashboard')
@login_required
def dashboard():
    auto_release()

    total = Slot.query.count()
    booked = Slot.query.filter_by(status='booked').count()
    free = Slot.query.filter_by(status='free').count()
    my = Booking.query.filter_by(user_id=current_user.id).count()

    total_spent = db.session.query(func.sum(Booking.price)).filter_by(user_id=current_user.id).scalar() or 0

    return render_template('dashboard.html',
                           total=total,
                           booked=booked,
                           free=free,
                           my=my,
                           total_spent=total_spent)

# SLOTS
@app.route('/slots')
@login_required
def slots():
    return render_template('slots.html', slots=Slot.query.all())

# BOOK SLOT
@app.route('/book/<int:id>', methods=['POST'])
@login_required
def book(id):
    slot = Slot.query.get(id)

    if slot.status == 'free':
        date = request.form['date']
        time = request.form['time']
        hours = int(request.form['hours'])

        lat = request.form.get('lat')
        lng = request.form.get('lng')

        start = datetime.strptime(date + " " + time, "%Y-%m-%d %H:%M")
        end = start + timedelta(hours=hours)

        # 💰 Dynamic Pricing
        hour = start.hour
        if 9 <= hour <= 18:
            price = hours * 80
        elif 19 <= hour <= 23:
            price = hours * 60
        else:
            price = hours * 40

        slot.status = 'booked'

        booking = Booking(
            user_id=current_user.id,
            slot_id=id,
            start_time=start,
            end_time=end,
            price=price,
            latitude=lat,
            longitude=lng
        )

        db.session.add(booking)
        db.session.commit()

        return redirect(f'/payment/{booking.id}')

    flash("❌ Slot already booked")
    return redirect('/slots')

# PAYMENT
@app.route('/payment/<int:id>')
@login_required
def payment(id):
    booking = Booking.query.get(id)
    return render_template('payment.html', booking=booking)

@app.route('/confirm_payment/<int:id>')
@login_required
def confirm_payment(id):
    booking = Booking.query.get(id)
    booking.payment_status = "Paid"
    db.session.commit()

    flash("💳 Payment Successful")
    return redirect('/my_bookings')

# BOOKINGS
@app.route('/my_bookings')
@login_required
def my_bookings():
    bookings = Booking.query.filter_by(user_id=current_user.id).all()
    return render_template('my_bookings.html', bookings=bookings)

# 📍 FIND CAR
@app.route('/find_car/<int:id>')
@login_required
def find_car(id):
    booking = Booking.query.get(id)
    return render_template('find_car.html', booking=booking)

# 📄 RECEIPT PDF
@app.route('/receipt/<int:id>')
@login_required
def receipt(id):
    booking = Booking.query.get(id)

    file_name = f"receipt_{id}.pdf"
    doc = SimpleDocTemplate(file_name)
    styles = getSampleStyleSheet()

    content = []

    content.append(Paragraph("Smart Parking Receipt", styles['Title']))
    content.append(Spacer(1, 10))

    content.append(Paragraph(f"Booking ID: {booking.id}", styles['Normal']))
    content.append(Paragraph(f"Slot: P{booking.slot_id}", styles['Normal']))
    content.append(Paragraph(f"Start: {booking.start_time}", styles['Normal']))
    content.append(Paragraph(f"End: {booking.end_time}", styles['Normal']))
    content.append(Paragraph(f"Price: ₹{booking.price}", styles['Normal']))
    content.append(Paragraph(f"Payment: {booking.payment_status}", styles['Normal']))

    doc.build(content)

    return send_file(file_name, as_attachment=True)

# CANCEL
@app.route('/cancel/<int:id>')
@login_required
def cancel(id):
    booking = Booking.query.get(id)
    slot = Slot.query.get(booking.slot_id)

    slot.status = 'free'
    db.session.delete(booking)
    db.session.commit()

    flash("❌ Booking Cancelled")
    return redirect('/my_bookings')

# ADMIN
@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        return "Not Authorized"

    slots = Slot.query.all()
    total = Slot.query.count()
    booked = Slot.query.filter_by(status='booked').count()

    return render_template('admin.html', slots=slots, total=total, booked=booked)

@app.route('/free/<int:id>')
def free(id):
    slot = Slot.query.get(id)
    slot.status = 'free'
    db.session.commit()
    return redirect('/admin')

# LOGOUT
@app.route('/logout')
def logout():
    logout_user()
    flash("👋 Logged out")
    return redirect('/login')

# INIT
if __name__ == '__main__':
    with app.app_context():
        db.create_all()

        if Slot.query.count() == 0:
            for i in range(1, 13):
                db.session.add(Slot(number=f"P{i}"))

            db.session.add(User(username="admin", password="admin", is_admin=True))
            db.session.commit()

    app.run(debug=True)