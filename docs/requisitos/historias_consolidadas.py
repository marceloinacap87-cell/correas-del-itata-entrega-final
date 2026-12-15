"""Backlog consolidado del 26-11-2026: 114 historias construidas → 40 historias de usuario,
más RNF-14 (interfaz y presencia en buscadores) y dos tareas de prueba (TP-01 y TP-02).
Los criterios de aceptación conservan su código original (por ejemplo CA-81.1) para no romper
la trazabilidad con las pruebas. Genera historias_consolidadas.md y backlog-jira-consolidado.csv."""
import csv
import re
from pathlib import Path

AQUI = Path(__file__).parent

# id, épica, como, quiero, para, criterios, historias originales
H = [
    (1, "Pedidos y clientes", "administradora", "registrar un pedido de cualquier canal con un número correlativo común", "tener un único registro de lo que se vende",
     "Número correlativo común para todos los canales", [1]),
    (2, "Pedidos y clientes", "cliente empresa", "armar un pedido en un carro, solicitarlo en el portal y seguir su estado", "pedir sin depender de WhatsApp ni llamar",
     "Elige producto, color, largo y cantidad y ve una fecha estimada; la solicitud queda pendiente de revisión sin fecha confirmada; solo ve sus pedidos, nunca costos ni otros clientes", [2, 3, 4]),
    (3, "Pedidos y clientes", "administradora", "agrupar los encargos de consumidores en un lote semanal", "no interrumpir los pedidos grandes",
     "Respeta el cupo semanal y registra el abono", [5]),
    (4, "Pedidos y clientes", "administradora", "mantener la ficha comercial del cliente con sus precios por canal y sus datos tributarios", "cotizar y facturar sin errores",
     "Aplica el precio vigente y conserva el precio del pedido; registra RUT, razón social, giro y dirección", [6, 7]),
    (5, "Materiales y abastecimiento", "dueño", "mantener la lista de materiales de cada producto y ver lo que exige un pedido", "saber si puedo aceptarlo",
     "Incluye cantidades, unidad y versión; calcula por producto con 5 % de holgura en cuero", [8, 9]),
    (6, "Materiales y abastecimiento", "administradora", "registrar entradas, consumos y ajustes y hacer conteos físicos", "conocer el stock real",
     "Cada ajuste exige motivo y usuario; el conteo compara con el registro y exige ajuste autorizado", [10, 12]),
    (7, "Materiales y abastecimiento", "dueño", "evaluar la disponibilidad de materiales de cada pedido y lote, con el visto bueno de bodega, y reservarlos al aprobar", "no prometer dos veces el mismo material",
     "Disponible = físico − reservado y nunca queda negativo; compara necesidad, reservas, consumo y compras pendientes; bodega da visto bueno o informa el faltante (CA-82.1 a CA-82.12, CA-104.0 a CA-104.6)", [11, 82, 104]),
    (8, "Materiales y abastecimiento", "administradora", "cargar y validar los datos iniciales y los históricos de ventas, producción y abastecimiento", "partir con información trazable",
     "Valida formatos y muestra errores por fila; distingue registros ausentes, períodos parciales y datos sintéticos (CA-83.1 a CA-83.8)", [13, 83]),
    (9, "Materiales y abastecimiento", "dueño", "saber cuándo se acabará cada insumo y recibir una compra sugerida que respete el tope de hebillas de fragua", "comprar a tiempo y lo justo",
     "Alerta al cruzar el punto de reorden con fecha de quiebre; indica cantidad, proveedor y costo respetando lotes mínimos; advierte si se superan las 200 hebillas mensuales", [14, 15, 16]),
    (10, "Materiales y abastecimiento", "administradora", "gestionar las órdenes de compra, la recepción, las facturas y el crédito con proveedores", "controlar lo que llega y no exceder el cupo",
     "Actualiza stock y registra diferencias de calidad; muestra deuda, vencimientos y cupo; asocia la factura con su orden", [17, 18, 51]),
    (11, "Materiales y abastecimiento", "dueño", "proyectar la demanda y comparar escenarios de temporada", "preparar compras y capacidad para septiembre y diciembre",
     "Promedio móvil ponderado con índice estacional y su error; compara métodos y escenarios de demanda, materiales, bodega y crédito (CA-87.1 a CA-87.12)", [19, 20, 87]),
    (12, "Planificación y promesa de fecha", "dueño", "configurar estaciones, tiempos estándar y calendario, y recalibrar los tiempos", "calcular con la capacidad real",
     "Tiempos editables por estación y producto; ausencias y máquinas detenidas cambian las fechas; propone el ajuste comparando estándar y registrado", [21, 22, 29]),
    (13, "Planificación y promesa de fecha", "dueño", "evaluar un pedido, conocer la causa de su fecha sugerida y aprobarla o cambiarla", "prometer con respaldo",
     "Considera cola, capacidad, secado, materiales y plazo del proveedor; muestra limitante, alternativas, margen y cupo; nada se confirma sin aprobación y queda quién y cuándo", [23, 24, 25]),
    (14, "Planificación y promesa de fecha", "dueño", "simular un pedido urgente", "ver a quién afecta antes de aceptarlo",
     "Lista pedidos desplazados y días de atraso, sin guardar cambios", [26]),
    (15, "Planificación y promesa de fecha", "dueño", "registrar cambios y cancelaciones y avisar al cliente", "mantener el historial y que el cliente no se entere al llamar",
     "Exige motivo, libera reservas no consumidas y recalcula fechas; envía el aviso y registra fecha y destinatario", [27, 28]),
    (16, "Planificación y promesa de fecha", "dueño", "ver la carga del taller, el Gantt, los pedidos por etapa y la línea de tiempo de cada pedido", "detectar pedidos en riesgo y dónde se atasca el flujo",
     "Carga por estación y pedidos atrasados; etapas con área, responsable, fecha y documento; pedidos detenidos más de lo esperado (CA-109.1 a CA-109.6, CA-110.1 a CA-110.4)", [30, 109, 110]),
    (17, "Producción y trazabilidad", "jefe de producción", "generar las órdenes de trabajo y el QR de cada lote desde un pedido confirmado", "iniciar la fabricación sin instrucciones de palabra",
     "Divide en lotes sin duplicar por reintento; código único vinculado a orden y pedido; solo con materiales reservados (CA-105.1 a CA-105.5)", [31, 32, 105]),
    (18, "Producción y trazabilidad", "operario", "registrar inicio y término en mi estación con el QR desde la pantalla del taller, aunque falle un envío", "informar el avance sin perder ni duplicar registros",
     "Máximo tres toques; entra directo a sus lotes sin precios ni clientes; guarda localmente con identificador único y sincroniza al volver la red", [33, 41, 42, 75]),
    (19, "Producción y trazabilidad", "dueño", "una sugerencia de corte por pedido", "aprovechar mejor cada piel",
     "Combina largos y colores, y estima pieles y retazos", [34]),
    (20, "Producción y trazabilidad", "operario", "registrar defectos, mermas, retazos y subproductos", "controlar calidad, consumo y aprovechamiento",
     "Registra motivo, cantidad, estación y destino, y descuenta material", [35, 36]),
    (21, "Producción y trazabilidad", "dueño", "ver la historia completa de un lote", "responder ante reclamos",
     "Muestra pedido, materiales, estaciones y despacho", [37]),
    (22, "Despacho y postventa", "jefe de bodega", "recibir y contar las correas terminadas, despachar entregas parciales y seguir el envío", "que solo salga lo que bodega confirmó",
     "No permite entregar más de lo terminado; registra número de seguimiento y estado (CA-106.1 a CA-106.7)", [38, 40, 106]),
    (23, "Despacho y postventa", "administradora", "gestionar devoluciones y garantías", "resolver reclamos con respaldo",
     "Vincula el reclamo con lote, entrega y documento", [39]),
    (24, "Venta y documentos", "consumidor", "armar el carro sin cuenta, pagar el abono o el total con Webpay y ver mis encargos", "comprar sin escribir por WhatsApp",
     "El carro se conserva al ingresar; sin sesión no se paga; la confirmación se valida desde el servidor; ve solo sus encargos y guarda sus datos de entrega", [43, 44, 73, 74]),
    (25, "Venta y documentos", "administradora", "emitir factura, boleta, notas de crédito y débito y guías desde el pedido, y ver su estado", "no digitar de nuevo ni perder un documento",
     "Neto, IVA y total por entrega; ambiente de prueba con folio; referencia al documento original; muestra rechazos y reintenta sin duplicar", [45, 46, 47, 48, 49, 50]),
    (26, "Venta y documentos", "persona de finanzas", "facturar por período o agrupar entregas de varios pedidos, solo con despachos confirmados", "emitir una sola factura con información verificada",
     "Elige mes y cliente; impide facturar lo no validado; resume lo facturado, pendiente y vencido (CA-92.1 a CA-92.8, CA-93.1 a CA-93.4, CA-107.1 a CA-107.5, CA-114.1 a CA-114.5)", [92, 93, 107, 114]),
    (27, "Venta y documentos", "administradora", "controlar abonos y vencimientos y exportar ventas y compras del mes", "saber quién debe y entregar al contador",
     "Saldo, días de atraso y bloqueo por cupo; archivo por período sin datos faltantes", [52, 53]),
    (28, "Venta y documentos", "integrante del equipo", "abrir la misma ficha del trabajo desde mi área e imprimir sus documentos operativos", "colaborar sin perder el historial",
     "Acciones según rol; previsualiza, imprime y descarga (CA-112.1 a CA-112.4, CA-113.1 a CA-113.4)", [112, 113]),
    (29, "Gestión y control", "dueño", "administrar usuarios, roles por sección y personas con varios roles y un rol activo", "limitar el acceso y delegar",
     "Operarios y clientes no ven costos; roles de Finanzas y jefaturas con su menú; segundo factor para perfiles críticos (CA-54.1 a CA-54.4, CA-89.1 a CA-89.6, CA-90.1 a CA-90.6)", [54, 89, 90]),
    (30, "Gestión y control", "dueño", "una bitácora de acciones críticas", "saber quién cambió qué",
     "Registra usuario, fecha, acción y motivo", [55]),
    (31, "Gestión y control", "dueño o administradora", "un panel con mis tareas y decisiones pendientes y los indicadores clave", "decidir a tiempo sin recorrer pantallas",
     "Administración ve despachos, cobros, documentos y alertas del día; el dueño, aprobaciones pendientes y 6 a 8 indicadores (CA-91.1 a CA-91.5)", [76, 77, 91]),
    (32, "Gestión y control", "dueño", "medir los indicadores, el costo real de cada pedido y la operación con y sin sistema", "demostrar la mejora",
     "Cumplimiento, tiempos, utilización e inventario; materiales y horas por pedido; repite un año de pedidos y compara", [56, 57, 58]),
    (33, "Gestión y control", "dueño", "analizar ventas, producción, inventario, compras y finanzas en un solo panel BI con históricos", "identificar patrones y decidir con datos coherentes",
     "Modelo común actualizado y filtros de período, cliente, producto y área (CA-84.1 a CA-84.8, CA-101.1 a CA-101.7, CA-102.1 a CA-102.6)", [84, 101, 102]),
    (34, "Gestión y control", "cliente", "conocer la política de privacidad y los términos y ejercer mis derechos sobre mis datos", "usar el sitio con información clara",
     "Política versionada con evidencia de aceptación; solicitudes con seguimiento, cierre de cuenta y desvinculación de Google (CA-80.1 a CA-80.6)", [59, 67, 80]),
    (35, "Gestión y control", "usuario autenticado", "un centro de notificaciones y una bandeja con lo que me entregó la sección anterior", "atender a tiempo lo que me corresponde",
     "Avisos según perfil y permisos; prioridad, lectura y resolución; ninguna etapa queda esperando sin aviso (CA-81.1 a CA-81.12, CA-108.1 a CA-108.6)", [81, 108]),
    (36, "Sitio público y cuentas", "dueño", "configurar contacto, horario, textos, logo e historia de la empresa", "mantener el sitio sin programar",
     "Cada cambio queda en la bitácora; el logo se mantiene hasta que el video esté listo (CA-98.1 a CA-98.5, CA-99.1 a CA-99.3)", [60, 98, 99]),
    (37, "Sitio público y cuentas", "dueño", "administrar el catálogo web con categorías, productos, colores, fotos, ficha y modo de venta", "decidir qué se muestra y qué se vende en línea",
     "Solo se vende en línea un producto con variantes, precio, materiales y tiempos; imágenes válidas sin metadatos; colores nuevos sin borrar los existentes (CA-94.1 a CA-94.5)", [61, 62, 63, 64, 94]),
    (38, "Sitio público y cuentas", "visitante", "ver la empresa y el catálogo sin cuenta y resolver dudas por WhatsApp o respuestas frecuentes", "consultar o cotizar sin esperar",
     "Portada y catálogo con filtros en computador y teléfono; enlaces desde la configuración; respuesta frecuente más parecida o WhatsApp (CA-100.1 a CA-100.6)", [65, 66, 100]),
    (39, "Sitio público y cuentas", "visitante", "crear una cuenta con correo o Google y usar un acceso separado del de los trabajadores", "comprar solo con lo que me corresponde",
     "Verifica el correo; el registro nunca otorga un rol interno; accesos separados con mensaje genérico; intranet en el pie (CA-72.1 a CA-72.3, CA-88.1 a CA-88.4)", [69, 72, 88]),
    (40, "Sitio público y cuentas", "empresa", "solicitar una cuenta mayorista que se verifique y apruebe", "comprar al por mayor con precio y crédito",
     "Botón Mayorista en la ficha; tipo de negocio y sitio; filtro de RUT, actividades y giro; el dueño aprueba con categoría, plazo y cupo o rechaza con motivo (CA-95.1 a CA-95.5, CA-96.1 a CA-96.3, CA-97.1 a CA-97.7)", [70, 71, 95, 96, 97]),
]
EXTRA = [
    ("RNF-14", "Interfaz y presencia en buscadores", "Estructura visual uniforme, paleta cálida con colores de estado reservados, color del rol activo, menú agrupado por área y metadatos para buscadores y enlaces compartidos", [68, 78, 85, 86, 103]),
    ("TP-01", "Catálogo de prueba", "Datos de catálogo marcados como prueba, retirables sin afectar los productos reales", [79]),
    ("TP-02", "Caso de demostración de punta a punta", "Pedido de 100 correas que recorre todas las secciones (CA-111.1 a CA-111.5)", [111]),
]


def originales():
    pts, pri, inc = {}, {}, {}
    est = {81: 8, 82: 8, 87: 8, 80: 5, 83: 5, 84: 5, 85: 3, 86: 2, 88: 2, 112: 5, 113: 5, 114: 5}
    for l in (AQUI / "historias.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| ?HU-(\d+) \|.*\| (Must|Should|Could) \| (\d+|Por estimar) \| ([^|]+)\|", l)
        if m:
            n = int(m[1])
            pri[n], inc[n] = m[2], m[4].strip()
            pts[n] = int(m[3]) if m[3].isdigit() else est[n]
    return pts, pri, inc


PTS, PRI, INC = originales()
ORDEN = ["Must", "Should", "Could"]


def resumen(ids):
    p = sum(PTS[i] for i in ids)
    pr = min((PRI[i] for i in ids), key=ORDEN.index)
    return p, pr


MAPA = {o: f"HU-{n:02d}" for n, *_, ids in H for o in ids}
MAPA.update({o: x[0] for x in EXTRA for o in x[3]})
assert sorted(MAPA) == sorted(PTS), set(PTS) - set(MAPA)

if __name__ == "__main__":
    total = 0
    lin = ["# Historias de usuario consolidadas (26-11-2026)", "",
           "Las 114 historias construidas se consolidan en 40 historias de usuario, agrupando las que comparten actor y objetivo. "
           "Cinco pasan al requisito no funcional RNF-14 y dos a tareas de prueba. Los criterios de aceptación conservan su código "
           "original para mantener la trazabilidad con las pruebas. Fuente: `historias_consolidadas.py`.", "",
           "| ID | Épica | Historia | Criterios de aceptación | Prioridad | Puntos | Historias originales |", "|---|---|---|---|---|---|---|"]
    filas = []
    for n, ep, como, quiero, para, crit, ids in H:
        p, pr = resumen(ids)
        total += p
        orig = ", ".join(f"HU-{i:02d}" for i in ids)
        lin.append(f"| HU-{n:02d} | {ep} | Como {como}, quiero {quiero}, para {para} | {crit} | {pr} | {p} | {orig} |")
        filas.append([f"HU-{n:02d}: {quiero[0].upper() + quiero[1:]}", "Story", "", ep,
                      f"Como {como}, quiero {quiero}, para {para}.\n\nCriterios de aceptación: {crit}.\n\nHistorias originales: {orig}.",
                      {"Must": "High", "Should": "Medium", "Could": "Low"}[pr], p,
                      " ".join(sorted({re.sub(r'\W+', '_', INC[i].split(' (')[0]) for i in ids}))])
    lin += ["", "| ID | Nombre | Alcance | Puntos | Historias originales |", "|---|---|---|---|---|"]
    for i, nom, alc, ids in EXTRA:
        p = sum(PTS[x] for x in ids)
        total += p
        lin.append(f"| {i} | {nom} | {alc} | {p} | {', '.join(f'HU-{x:02d}' for x in ids)} |")
        filas.append([f"{i}: {nom}", "Task", "", "Requisitos no funcionales y pruebas", alc, "Medium", p, i])
    lin += ["", f"Total: {total} puntos."]
    (AQUI / "historias_consolidadas.md").write_text("\n".join(lin) + "\n", encoding="utf-8")
    with open(AQUI / "backlog-jira-consolidado.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Summary", "Issue Type", "Epic Name", "Epic Link", "Description", "Priority", "Story Points", "Labels"])
        for ep in dict.fromkeys(h[1] for h in H):
            w.writerow([ep, "Epic", ep, "", f"Épica {ep}", "High", "", ""])
        w.writerow(["Requisitos no funcionales y pruebas", "Epic", "Requisitos no funcionales y pruebas", "", "RNF-14 y tareas de prueba", "Medium", "", ""])
        w.writerows(filas)
    print("puntos", total, "historias", len(H))
