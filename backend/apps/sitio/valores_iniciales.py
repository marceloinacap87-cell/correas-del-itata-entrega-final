"""Valores iniciales de la configuración del sitio (HU-60), marcados como datos de prueba.

El contacto lo entregó el cliente (WhatsApp y teléfono +56 9 8957 4974, Instagram
@talabarteria_chillan, Chillán, Ñuble, lunes a sábado de 9:00 a 15:00) y el correo es el del
dominio del sitio. Los textos corrigen los errores del ejemplo: el nombre es el del sitio (D-46)
y no otro, y no se usa ningún correo de otro dominio. Las páginas legales son un borrador que
el dueño debe revisar, idealmente con asesoría legal, antes de publicar el sitio.
"""

from typing import Any

from django.conf import settings


def _valores() -> dict[str, Any]:
    nombre = settings.NOMBRE_SITIO
    razon = settings.RAZON_SOCIAL
    dominio = settings.DOMINIO_SITIO
    correo = settings.CORREO_CONTACTO
    return {
        "whatsapp": "+56989574974",
        "telefono": "+56989574974",
        "correo_contacto": correo,
        "instagram": "talabarteria_chillan",
        "otras_redes": "",
        "direccion": "",
        "comuna": "Chillán",
        "region": "Ñuble",
        "horario": "Lunes a sábado: 9:00 a 15:00",
        "portada_titulo": nombre,
        "portada_lema": "Artesanía en cuero hecha en Chillán, pieza por pieza.",
        "nosotros_titulo": "Tradición en cuero que se proyecta hacia el futuro",
        "nosotros_texto": (
            f"Desde 2019, {nombre} desarrolla un trabajo dedicado al cuero, inspirado en el "
            "rescate de una tradición familiar y en el legado de la talabartería chilena, "
            "profundamente arraigada en la identidad de Chillán y de la Región de Ñuble.\n\n"
            "Nuestro trabajo busca preservar los conocimientos y las técnicas tradicionales del "
            "oficio talabartero, especialmente aquellos vinculados al mundo del huaso chileno y "
            "sus aperos.\n\n"
            "Elaboramos una amplia variedad de artículos, con especial dedicación a los aperos y "
            "accesorios del caballo chileno. También desarrollamos cinturones, correas, bolsos, "
            "maletines y accesorios personales para hombres, mujeres y mascotas.\n\n"
            "Cada producto refleja la unión entre tradición, oficio y búsqueda constante de "
            "nuevas formas de trabajar el cuero. Nos interesa que este patrimonio artesanal no "
            "permanezca únicamente en el recuerdo, sino que siga evolucionando y formando parte "
            "de la vida cotidiana.\n\n"
            "Desde Chillán, proyectamos nuestro trabajo hacia toda la Región de Ñuble, con el "
            "propósito de acercar nuestros productos a nuevos clientes, fortalecer la identidad "
            "talabartera de nuestro territorio y contribuir a mantener viva una tradición que "
            "forma parte de la cultura chilena."
        ),
        "nosotros_imagen_alt": "",
        "portada_imagen_alt": "",
        "pie_texto": (
            "Artesanía en cuero de Chillán: tradición de talabartería y diseño actual en cada "
            "pieza."
        ),
        "politica_privacidad": (
            "## Quién trata tus datos\n\n"
            f"{razon}, que opera el sitio {nombre} ({dominio}), es responsable de los datos "
            f"personales que entregas al comprar, crear una cuenta o escribirnos. Puedes "
            f"contactarnos en {correo}.\n\n"
            "## Qué datos usamos y para qué\n\n"
            "- Nombre, correo, teléfono y dirección de entrega: para preparar, despachar y "
            "avisarte el estado de tus pedidos.\n"
            "- RUT y datos tributarios: para emitir la boleta o factura que exige la ley.\n"
            "- Datos de la cuenta: para que ingreses y veas tus pedidos.\n\n"
            "Los pagos se procesan en Webpay: no recibimos ni guardamos los datos de tu "
            "tarjeta.\n\n"
            "## Con quién los compartimos\n\n"
            "Solo con quienes nos ayudan a cumplir tu pedido: el servicio de pago, la empresa "
            "de despacho y el emisor de documentos tributarios electrónicos. No vendemos ni "
            "cedemos tus datos.\n\n"
            "## Cuánto tiempo los guardamos\n\n"
            "Mientras tengas una cuenta o un pedido en curso, y después el tiempo que exigen "
            "las normas tributarias para los documentos de venta.\n\n"
            "## Tus derechos\n\n"
            "Puedes pedir acceso, rectificación, cancelación u oposición al tratamiento de tus "
            "datos, conforme a la Ley N° 19.628 sobre protección de la vida privada y a la "
            f"normativa que la reemplace. Escríbenos a {correo} y te responderemos en los plazos "
            "legales.\n\n"
            "*Borrador inicial: revisar antes de publicar el sitio.*"
        ),
        "terminos_venta": (
            "## Quién vende\n\n"
            f"Las ventas de {nombre} ({dominio}) las realiza {razon}, que emite la boleta o "
            "factura de cada compra.\n\n"
            "## Productos y precios\n\n"
            "- Los precios se muestran en pesos chilenos e incluyen IVA.\n"
            "- Los productos marcados para venta en línea se compran en la tienda; los demás se "
            "cotizan por WhatsApp, teléfono o correo, y el precio final se acuerda antes de "
            "fabricarlos.\n"
            "- Cada pieza es artesanal: pueden existir pequeñas diferencias de tono y textura "
            "del cuero respecto de las fotos.\n\n"
            "## Plazos de fabricación y despacho\n\n"
            "El plazo estimado se informa antes de pagar y se cuenta desde la confirmación del "
            "pago. Te avisaremos por correo si cambia.\n\n"
            "## Derecho a retracto\n\n"
            "En las compras a distancia puedes ejercer el derecho a retracto dentro de 10 días "
            "desde que recibes el producto, conforme al artículo 3 bis de la Ley N° 19.496 sobre "
            "protección de los derechos de los consumidores, con las excepciones que esa ley "
            "establece. El producto debe estar sin uso y con su embalaje. Escríbenos para "
            "coordinar la devolución y el reembolso.\n\n"
            "## Garantía\n\n"
            "Si un producto presenta una falla de fabricación, tienes los derechos de garantía "
            "legal que establece la Ley N° 19.496: cambio, reparación o devolución del dinero.\n\n"
            "## Contacto\n\n"
            f"Para dudas o reclamos, escríbenos a {correo}.\n\n"
            "*Borrador inicial: revisar antes de publicar el sitio.*"
        ),
        "es_prueba": True,
    }


def valores_iniciales() -> dict[str, Any]:
    """Valores iniciales calculados con la marca vigente (NOMBRE_SITIO, RAZON_SOCIAL)."""
    return _valores()
