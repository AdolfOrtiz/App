Punto de Venta (POS) para restaurante

Requisitos:
- Python 3.10+

Instalación:

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Ejecutar:

```bash
python app.py
```

Rutas principales:
- `/` — ver menú y realizar pedidos
- `/admin/menu` — añadir productos al menú
- `/ordenes` — ver órdenes y cambiar estado

Las imágenes subidas se guardan en `static/uploads`.

Credenciales por defecto:
- Usuario: `admin`
- Contraseña: `AdminPass123`

Por seguridad, cambia la contraseña del administrador al iniciar sesión o establece la variable de entorno `FLASK_SECRET` para la aplicación.
