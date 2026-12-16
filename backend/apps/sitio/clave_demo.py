"""Clave compartida de las cuentas de demostración.

Se lee de la variable de entorno CLAVE_PERFILES_DEMO. La clave del servidor de demostración no se
publica en el repositorio: se entrega al docente junto con las cuentas de prueba. Sin la
variable, las demos locales y las pruebas usan un valor solo local.
"""

import os

CLAVE_PERFILES = os.environ.get("CLAVE_PERFILES_DEMO", "clave-demo-local")
