# Gmail y acceso Google del proyecto

Cuenta de empresa confirmada: **talabarteria.chillan87@gmail.com**. La integración local usa Gmail para el envío por SMTP y Google OAuth para el ingreso de clientes (HU-69). Las credenciales son distintas y se guardan únicamente en variables privadas del entorno.

## Estado actual

- Contacto inicial del sitio actualizado; la base demo recibió el correo confirmado mediante el servicio y la bitácora.
- Perfil CORREO_PROVEEDOR=gmail preparado: SMTP Gmail, puerto 587, STARTTLS y remitente de la misma cuenta. La plantilla `docs/plantillas/google.env.example` contiene los valores públicos y espacios vacíos para los secretos.
- Google OAuth ya está implementado con allauth. Usa openid, profile y email; los trabajadores mantienen su acceso separado. La configuración y la entrega reales permanecen pendientes de las credenciales y de las comprobaciones en Google.
- Gmail y Google Cloud abiertos en el navegador de ChatGPT con la cuenta correcta. La primera entrada a Cloud presenta las Condiciones del Servicio: el usuario debe revisarlas y aceptar si está de acuerdo antes de continuar.

## Envío Gmail

1. Configurar la verificación en dos pasos de la cuenta Google y generar una contraseña de aplicación si la cuenta ofrece esa opción. Introducirla directamente en EMAIL_HOST_PASSWORD del entorno protegido; no usar la contraseña habitual ni pegarla en el chat.
2. Incorporar los valores de `docs/plantillas/google.env.example` al entorno que se quiera habilitar. Mantener EMAIL_USE_TLS=true y EMAIL_USE_SSL=false para 587.
3. La demo separada mantiene correo de consola y pagos simulados. Para comprobar Gmail real usar el entorno de desarrollo o producción elegido expresamente, con las credenciales privadas.
4. Ejecutar `python manage.py comprobar_google` en ese entorno: muestra presencia de configuración sin imprimir contraseñas ni conectarse. La entrega se verifica después con un mensaje de prueba autorizado; todavía no se ha enviado ninguno.

Fuentes oficiales: [Contraseñas de aplicación](https://support.google.com/mail/answer/185833?hl=es) y [configuración SMTP de Gmail](https://support.google.com/mail/answer/7104828?hl=es). La disponibilidad de contraseñas de aplicación depende de la cuenta y su configuración.

## Ingreso con Google

1. En Google Cloud, con la cuenta de empresa, crear o seleccionar el proyecto del sitio. Configurar nombre de la aplicación, correo de soporte/contacto y audiencia de clientes.
2. Crear un cliente OAuth de tipo Aplicación web. Registrar exactamente los callbacks del entorno que se usará:
   - Publicado: `https://talabarteriachillan.cl/cuentas/google/login/callback/`.
   - Desarrollo en localhost: `http://localhost:8000/cuentas/google/login/callback/`.
3. Incorporar GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET a las variables privadas. El secreto debe guardarse en el servidor; nunca en el frontend o repositorio.
4. Mientras la aplicación esté en prueba, preparar los usuarios de prueba que solicite Google. Antes de abrir el ingreso a clientes reales, completar la publicación/verificaciones que corresponda en Google.
5. Comprobar ingreso, aceptación de privacidad y registro al por menor/mayorista. El servidor conserva las restricciones de roles y no vincula automáticamente cuentas existentes por coincidencia del correo.

Fuente oficial: [OAuth para aplicaciones web](https://developers.google.com/identity/protocols/oauth2/web-server).

## Estado actual y uso local

OAuth está creado y probado hasta el formulario final de registro local. Falta que el usuario acepte la privacidad del sitio para completar su registro y genere la contraseña de aplicación Gmail. No se activó facturación ni se desplegó código.

Ejecutar `./iniciar-google-local.ps1` desde la raíz para usar OAuth real con datos de demostración, correo de consola y pagos simulados. Las credenciales están en `.env.google.local`, excluido del repositorio y de Docker; este perfil no lee el `.env` habitual.

Para habilitar envío real, ejecutar `./configurar-gmail.ps1` e introducir la contraseña de aplicación en su solicitud privada. Después iniciar `./iniciar-google-local.ps1 -ConGmail`. La contraseña se guarda en `.env.gmail.local`, también excluido. No pegar contraseñas en el chat. No se ha enviado ningún correo real.


## Avance en Google Cloud del 11 de noviembre de 2026

Con autorización explícita del usuario se creó el proyecto **Talabarteria Chillan** en la cuenta de empresa. ID: `academic-timing-514415-d3`; número: `604621564403`. No se activó facturación.

Con autorización explícita se aceptó la Política de Datos del Usuario de las APIs de Google y se creó el cliente web Talabartería Chillán. Se configuraron ambos callbacks documentados, audiencia externa en prueba y la cuenta empresarial como usuario de prueba. Los únicos permisos son openid, userinfo.email y userinfo.profile; no se solicita acceso a la bandeja Gmail.

Las credenciales privadas se incorporaron al perfil local aislado. La autenticación real de Google retornó correctamente al formulario de alta, que ahora usa la plantilla del sitio y mantiene la aceptación explícita de privacidad. Validación: 28 pruebas de configuración y registro aprobadas; Ruff sin errores en los archivos comprobados.
