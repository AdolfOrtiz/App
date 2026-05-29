from flask import Flask, request, render_template, redirect, url_for, flash, session
import sqlite3
import os
from datetime import datetime
from werkzeug.utils import secure_filename
import io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET', 'clave_secreta_pro')
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
DATABASE = os.path.join(BASE_DIR, 'restaurante.db')
BUSINESS_NAME = os.environ.get('BUSINESS_NAME', 'Mi Restaurante S.A.')
BUSINESS_ADDRESS = os.environ.get('BUSINESS_ADDRESS', 'Calle Falsa 123, Ciudad')


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS menu (
        id INTEGER PRIMARY KEY,
        nombre TEXT NOT NULL,
        precio REAL NOT NULL,
        imagen TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS ordenes (
        id INTEGER PRIMARY KEY,
        mesa TEXT,
        estado TEXT,
        total REAL,
        fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS detalles (
        id INTEGER PRIMARY KEY,
        orden_id INTEGER,
        producto TEXT,
        notas TEXT,
        precio REAL,
        FOREIGN KEY(orden_id) REFERENCES ordenes(id) ON DELETE CASCADE
    )''')
    # Usuarios: id, nombre, username, password_hash, rol
    c.execute('''CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY,
        nombre TEXT,
        username TEXT UNIQUE,
        password_hash TEXT,
        rol TEXT
    )''')
    # Añadir campo costo a menu y detalles si faltan
    info_menu = conn.execute("PRAGMA table_info(menu)").fetchall()
    cols_menu = [r[1] for r in info_menu]
    if 'costo' not in cols_menu:
        conn.execute('ALTER TABLE menu ADD COLUMN costo REAL DEFAULT 0.0')

    info_det = conn.execute("PRAGMA table_info(detalles)").fetchall()
    cols_det = [r[1] for r in info_det]
    if 'costo' not in cols_det:
        conn.execute('ALTER TABLE detalles ADD COLUMN costo REAL DEFAULT 0.0')
    # Asegurar columnas adicionales en ordenes (usuario_id, mensaje)
    info = conn.execute("PRAGMA table_info(ordenes)").fetchall()
    col_names = [r[1] for r in info]
    if 'usuario_id' not in col_names:
        conn.execute('ALTER TABLE ordenes ADD COLUMN usuario_id INTEGER')
    if 'mensaje' not in col_names:
        conn.execute("ALTER TABLE ordenes ADD COLUMN mensaje TEXT")
    # notificado: 0 = no leído por mesero, 1 = leído
    if 'notificado' not in col_names:
        conn.execute("ALTER TABLE ordenes ADD COLUMN notificado INTEGER DEFAULT 1")
    # Crear usuario admin por defecto si no existen usuarios
    existing = conn.execute('SELECT COUNT(*) as c FROM usuarios').fetchone()['c']
    if existing == 0:
        pw = generate_password_hash('AdminPass123')
        conn.execute('INSERT INTO usuarios (nombre, username, password_hash, rol) VALUES (?, ?, ?, ?)', ('Administrador', 'admin', pw, 'admin'))
    conn.commit()
    conn.close()


def save_image(file_storage):
    if not file_storage:
        return None
    filename = secure_filename(file_storage.filename)
    if filename == '':
        return None
    prefix = datetime.utcnow().strftime('%Y%m%d%H%M%S')
    filename = f"{prefix}_{filename}"
    path = os.path.join(UPLOAD_FOLDER, filename)
    file_storage.save(path)
    return filename


def get_role_home(user):
    rol = user.get('rol') if user else None
    if rol in ('admin', 'encargado', 'dueno'):
        return url_for('admin_dashboard')
    if rol == 'cocina':
        return url_for('kitchen')
    if rol in ('mesero', 'caja'):
        return url_for('ordenes')
    return url_for('login')


@app.route('/')
def index():
    if not session.get('user'):
        return redirect(url_for('login'))
    return redirect(get_role_home(session.get('user')))


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user'):
            flash('Por favor inicia sesión')
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated


def role_required(role):
    from functools import wraps
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            u = session.get('user')
            if not u or u.get('rol') != role:
                flash('Acceso denegado')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated
    return decorator


@app.route('/admin/menu', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_menu():
    conn = get_db()
    if request.method == 'POST':
        nombre = request.form.get('nombre')
        precio = request.form.get('precio')
        costo = request.form.get('costo') or 0.0
        imagen = save_image(request.files.get('imagen'))
        try:
            precio_f = float(precio)
        except Exception:
            precio_f = 0.0
        try:
            costo_f = float(costo)
        except Exception:
            costo_f = 0.0
        conn.execute('INSERT INTO menu (nombre, precio, imagen, costo) VALUES (?, ?, ?, ?)', (nombre, precio_f, imagen, costo_f))
        conn.commit()
        conn.close()
        flash('Producto añadido')
        return redirect(url_for('admin_menu'))

    menu = conn.execute('SELECT * FROM menu').fetchall()
    conn.close()
    return render_template('admin_menu.html', menu=menu, user=session.get('user'))


@app.route('/admin/menu/<int:menu_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_menu(menu_id):
    conn = get_db()
    item = conn.execute('SELECT * FROM menu WHERE id = ?', (menu_id,)).fetchone()
    if not item:
        conn.close()
        flash('Producto no encontrado')
        return redirect(url_for('admin_menu'))
    if request.method == 'POST':
        nombre = request.form.get('nombre')
        precio = request.form.get('precio')
        costo = request.form.get('costo') or 0.0
        imagen = save_image(request.files.get('imagen')) or item['imagen']
        try:
            precio_f = float(precio)
        except Exception:
            precio_f = 0.0
        try:
            costo_f = float(costo)
        except Exception:
            costo_f = 0.0
        conn.execute('UPDATE menu SET nombre=?, precio=?, imagen=?, costo=? WHERE id = ?',(nombre, precio_f, imagen, costo_f, menu_id))
        conn.commit()
        conn.close()
        flash('Producto actualizado')
        return redirect(url_for('admin_menu'))

    conn.close()
    return render_template('admin_menu_edit.html', item=item)


@app.route('/admin/menu/<int:menu_id>/delete', methods=['POST'])
@login_required
@role_required('admin')
def delete_menu(menu_id):
    conn = get_db()
    conn.execute('DELETE FROM menu WHERE id = ?', (menu_id,))
    conn.commit()
    conn.close()
    flash('Producto eliminado')
    return redirect(url_for('admin_menu'))


@app.route('/pedir', methods=['POST'])
def pedir():
    # Requerir login para saber quien toma la orden
    if not session.get('user'):
        flash('Debes iniciar sesión para tomar la orden')
        return redirect(url_for('login', next=url_for('index')))

    producto_id = request.form.get('id')
    notas = request.form.get('notas')
    mesa = request.form.get('mesa') or 'Mostrador'
    usuario = session.get('user')

    conn = get_db()
    producto = conn.execute('SELECT nombre, precio, costo FROM menu WHERE id = ?', (producto_id,)).fetchone()
    if not producto:
        conn.close()
        flash('Producto no encontrado')
        return redirect(url_for('index'))

    # Crear orden nueva y agregar detalle
    cur = conn.execute('INSERT INTO ordenes (mesa, estado, total, usuario_id) VALUES (?, ?, ?, ?)', (mesa, 'abierta', 0.0, usuario.get('id')))
    orden_id = cur.lastrowid
    conn.execute('INSERT INTO detalles (orden_id, producto, notas, precio, costo) VALUES (?, ?, ?, ?, ?)',
                 (orden_id, producto['nombre'], notas, producto['precio'], producto['costo']))
    # Actualizar total
    total = conn.execute('SELECT SUM(precio) as total FROM detalles WHERE orden_id = ?', (orden_id,)).fetchone()['total'] or 0.0
    conn.execute('UPDATE ordenes SET total = ? WHERE id = ?', (total, orden_id))
    conn.commit()
    conn.close()
    flash('Pedido registrado')
    return redirect(url_for('ver_orden', orden_id=orden_id))


@app.route('/mis-ordenes')
@login_required
def my_orders():
    usuario = session.get('user')
    conn = get_db()
    ordenes = conn.execute('SELECT * FROM ordenes WHERE usuario_id = ? ORDER BY fecha DESC', (usuario.get('id'),)).fetchall()
    conn.close()
    return render_template('my_orders.html', ordenes=ordenes)


@app.route('/orden/<int:orden_id>/ack', methods=['POST'])
@login_required
def ack_order(orden_id):
    usuario = session.get('user')
    conn = get_db()
    orden = conn.execute('SELECT usuario_id FROM ordenes WHERE id = ?', (orden_id,)).fetchone()
    if not orden:
        conn.close()
        flash('Orden no encontrada')
        return redirect(url_for('my_orders'))
    if usuario.get('rol') == 'mesero' and orden['usuario_id'] != usuario.get('id'):
        conn.close()
        flash('Acceso denegado')
        return redirect(url_for('my_orders'))
    conn.execute('UPDATE ordenes SET notificado = 1 WHERE id = ?', (orden_id,))
    conn.commit()
    conn.close()
    flash('Orden marcada como leída')
    return redirect(url_for('my_orders'))


@app.route('/orden/<int:orden_id>/pagar', methods=['POST'])
@login_required
def pagar_orden(orden_id):
    user = session.get('user')
    if user.get('rol') not in ('caja', 'admin', 'encargado'):
        flash('Acceso denegado')
        return redirect(url_for('ver_orden', orden_id=orden_id))
    conn = get_db()
    conn.execute('UPDATE ordenes SET estado = ? WHERE id = ?', ('pagada', orden_id))
    conn.commit()
    conn.close()
    flash('Orden marcada como pagada')
    return redirect(url_for('ver_orden', orden_id=orden_id))


@app.route('/ordenes')
@login_required
def ordenes():
    conn = get_db()
    ordenes = conn.execute('SELECT * FROM ordenes ORDER BY fecha DESC').fetchall()
    conn.close()
    return render_template('orders.html', ordenes=ordenes)


@app.route('/orden/<int:orden_id>')
@login_required
def ver_orden(orden_id):
    conn = get_db()
    orden = conn.execute('SELECT * FROM ordenes WHERE id = ?', (orden_id,)).fetchone()
    detalles = conn.execute('SELECT * FROM detalles WHERE orden_id = ?', (orden_id,)).fetchall()
    conn.close()
    if not orden:
        flash('Orden no encontrada')
        return redirect(url_for('ordenes'))
    return render_template('order_view.html', orden=orden, detalles=detalles, user=session.get('user'))


@app.route('/orden/<int:orden_id>/estado', methods=['POST'])
@login_required
def cambiar_estado(orden_id):
    nuevo = request.form.get('estado')
    conn = get_db()
    conn.execute('UPDATE ordenes SET estado = ? WHERE id = ?', (nuevo, orden_id))
    conn.commit()
    conn.close()
    flash('Estado actualizado')
    return redirect(url_for('ver_orden', orden_id=orden_id))


@app.route('/kitchen')
@login_required
@role_required('cocina')
def kitchen():
    conn = get_db()
    ordenes = conn.execute("SELECT o.*, u.username as tomado_por FROM ordenes o LEFT JOIN usuarios u ON o.usuario_id = u.id WHERE estado IN ('abierta','preparando') ORDER BY fecha ASC").fetchall()
    # cargar detalles por orden para mostrar en cocina
    ords = []
    for o in ordenes:
        dets = conn.execute('SELECT * FROM detalles WHERE orden_id = ?', (o['id'],)).fetchall()
        o = dict(o)
        o['detalles'] = dets
        ords.append(o)
    ordenes = ords
    conn.close()
    return render_template('kitchen.html', ordenes=ordenes)


@app.route('/kitchen/<int:orden_id>/ready', methods=['POST'])
@login_required
@role_required('cocina')
def kitchen_ready(orden_id):
    mensaje = request.form.get('mensaje')
    conn = get_db()
    conn.execute("UPDATE ordenes SET estado = ?, mensaje = ? WHERE id = ?", ('lista', mensaje, orden_id))
    conn.commit()
    conn.close()
    flash('Orden marcada como lista y mensaje enviado')
    return redirect(url_for('kitchen'))


@app.route('/admin')
@login_required
@role_required('admin')
def admin_dashboard():
    conn = get_db()
    total_ventas = conn.execute("SELECT SUM(total) as total FROM ordenes WHERE estado='pagada'").fetchone()['total'] or 0.0
    ventas_por_dia = conn.execute("SELECT date(fecha) as dia, SUM(total) as total FROM ordenes WHERE estado='pagada' GROUP BY date(fecha) ORDER BY dia DESC LIMIT 7").fetchall()
    top_productos = conn.execute("SELECT producto, COUNT(*) as veces, SUM(precio) as total FROM detalles GROUP BY producto ORDER BY veces DESC LIMIT 10").fetchall()
    conn.close()
    return render_template('admin_dashboard.html', total_ventas=total_ventas, ventas_por_dia=ventas_por_dia, top_productos=top_productos)


@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def register():
    conn = get_db()
    if request.method == 'POST':
        nombre = request.form.get('nombre')
        username = request.form.get('username')
        password = request.form.get('password')
        rol = request.form.get('rol') or 'mesero'
        pw_hash = generate_password_hash(password)
        try:
            conn.execute('INSERT INTO usuarios (nombre, username, password_hash, rol) VALUES (?, ?, ?, ?)', (nombre, username, pw_hash, rol))
            conn.commit()
            flash('Usuario creado')
            return redirect(url_for('register'))
        except Exception as e:
            flash('Error creando usuario: ' + str(e))
    usuarios = conn.execute('SELECT id, nombre, username, rol FROM usuarios').fetchall()
    conn.close()
    return render_template('admin_users.html', usuarios=usuarios)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('user'):
        return redirect(get_role_home(session.get('user')))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        conn = get_db()
        u = conn.execute('SELECT * FROM usuarios WHERE username = ?', (username,)).fetchone()
        conn.close()
        if u and check_password_hash(u['password_hash'], password):
            session['user'] = {'id': u['id'], 'username': u['username'], 'nombre': u['nombre'], 'rol': u['rol']}
            flash('Bienvenido ' + u['nombre'])
            nxt = request.args.get('next')
            return redirect(nxt or get_role_home(session.get('user')))
        flash('Credenciales inválidas')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.pop('user', None)
    flash('Sesión cerrada')
    return redirect(url_for('index'))


@app.route('/orden/<int:orden_id>/ticket')
@login_required
def print_ticket(orden_id):
    # Solo mesero o admin pueden imprimir
    user = session.get('user')
    if not user or user.get('rol') not in ('mesero', 'admin'):
        flash('Acceso denegado')
        return redirect(url_for('ver_orden', orden_id=orden_id))

    conn = get_db()
    orden = conn.execute('SELECT o.*, u.nombre as atendio FROM ordenes o LEFT JOIN usuarios u ON o.usuario_id = u.id WHERE o.id = ?', (orden_id,)).fetchone()
    detalles = conn.execute('SELECT * FROM detalles WHERE orden_id = ?', (orden_id,)).fetchall()
    conn.close()

    attendant = user.get('nombre') if user.get('nombre') else (orden['atendio'] if orden else '')
    return render_template('ticket.html', orden=orden, detalles=detalles, business_name=BUSINESS_NAME, business_address=BUSINESS_ADDRESS, attendant=attendant)


def generate_ticket_pdf_bytes(orden, detalles, attendant):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    x = 40
    y = height - 40
    c.setFont('Helvetica-Bold', 14)
    c.drawString(x, y, BUSINESS_NAME)
    c.setFont('Helvetica', 10)
    y -= 18
    c.drawString(x, y, BUSINESS_ADDRESS)
    y -= 20
    c.drawString(x, y, f'Atendido por: {attendant}')
    y -= 14
    c.drawString(x, y, f'Mesa: {orden["mesa"]}    Fecha: {orden["fecha"]}')
    y -= 20
    c.line(x, y, width - x, y)
    y -= 14
    c.setFont('Helvetica', 10)
    for d in detalles:
        if y < 80:
            c.showPage()
            y = height - 40
        c.drawString(x, y, d['producto'])
        c.drawRightString(width - x, y, f"${d['precio']:.2f}")
        y -= 14
    y -= 6
    c.line(x, y, width - x, y)
    y -= 18
    c.setFont('Helvetica-Bold', 12)
    c.drawRightString(width - x, y, f"Total: ${orden['total']:.2f}")
    y -= 30
    c.setFont('Helvetica', 10)
    c.drawCentredString(width/2, y, 'Gracias por su preferencia, vuelva pronto')
    y -= 14
    c.drawCentredString(width/2, y, BUSINESS_ADDRESS)
    c.showPage()
    c.save()
    buf.seek(0)
    return buf.getvalue()


@app.route('/orden/<int:orden_id>/ticket/pdf')
@login_required
def ticket_pdf(orden_id):
    user = session.get('user')
    if not user or user.get('rol') not in ('mesero', 'admin', 'encargado', 'dueno'):
        flash('Acceso denegado')
        return redirect(url_for('ver_orden', orden_id=orden_id))
    conn = get_db()
    orden = conn.execute('SELECT o.*, u.nombre as atendio FROM ordenes o LEFT JOIN usuarios u ON o.usuario_id = u.id WHERE o.id = ?', (orden_id,)).fetchone()
    detalles = conn.execute('SELECT * FROM detalles WHERE orden_id = ?', (orden_id,)).fetchall()
    conn.close()
    attendant = user.get('nombre') if user.get('nombre') else (orden['atendio'] if orden else '')
    pdf_bytes = generate_ticket_pdf_bytes(orden, detalles, attendant)
    return (pdf_bytes, 200, {
        'Content-Type': 'application/pdf',
        'Content-Disposition': f'attachment; filename="ticket_{orden_id}.pdf"'
    })


@app.route('/admin/report', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_report():
    date = request.values.get('date') or datetime.utcnow().date().isoformat()
    conn = get_db()
    total = conn.execute("SELECT SUM(total) as total FROM ordenes WHERE estado='pagada' AND date(fecha)=?", (date,)).fetchone()['total'] or 0.0
    total_cost = conn.execute("SELECT SUM(d.costo) as total_cost FROM detalles d JOIN ordenes o ON d.orden_id=o.id WHERE o.estado='pagada' AND date(o.fecha)=?", (date,)).fetchone()['total_cost'] or 0.0
    profit = (total or 0.0) - (total_cost or 0.0)
    conn.close()
    return render_template('admin_report.html', date=date, total=total, total_cost=total_cost, profit=profit)


def generate_report_pdf_bytes(date, total, total_cost, profit):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    x = 40
    y = height - 40
    c.setFont('Helvetica-Bold', 16)
    c.drawString(x, y, f'Reporte de Ventas - {BUSINESS_NAME}')
    y -= 24
    c.setFont('Helvetica', 10)
    c.drawString(x, y, f'Fecha: {date}')
    y -= 18
    c.drawString(x, y, f'Total ventas: ${total:.2f}')
    y -= 14
    c.drawString(x, y, f'Total costo: ${total_cost:.2f}')
    y -= 14
    c.setFont('Helvetica-Bold', 12)
    c.drawString(x, y, f'GANANCIA: ${profit:.2f}')
    y -= 30
    c.setFont('Helvetica', 9)
    c.drawString(x, y, 'Este reporte muestra ventas pagadas y suma de costos registrados en los productos.')
    c.showPage()
    c.save()
    buf.seek(0)
    return buf.getvalue()


@app.route('/admin/report/pdf')
@login_required
@role_required('admin')
def admin_report_pdf():
    date = request.values.get('date') or datetime.utcnow().date().isoformat()
    conn = get_db()
    total = conn.execute("SELECT SUM(total) as total FROM ordenes WHERE estado='pagada' AND date(fecha)=?", (date,)).fetchone()['total'] or 0.0
    total_cost = conn.execute("SELECT SUM(d.costo) as total_cost FROM detalles d JOIN ordenes o ON d.orden_id=o.id WHERE o.estado='pagada' AND date(o.fecha)=?", (date,)).fetchone()['total_cost'] or 0.0
    conn.close()
    profit = (total or 0.0) - (total_cost or 0.0)
    pdf = generate_report_pdf_bytes(date, total, total_cost, profit)
    return (pdf, 200, {'Content-Type': 'application/pdf', 'Content-Disposition': f'attachment; filename="reporte_{date}.pdf"'})


if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)