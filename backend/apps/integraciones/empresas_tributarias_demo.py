"""Fichas ficticias de comerciantes de cuero para evaluación mayorista."""

from motores.rut import formatear_rut

# Ciudad, razón social, inicio de actividades, término de giro y situación financiera ficticia.
EMPRESAS = (
    ("Arica", "Cueros Azapa SpA", "2018-03-12", False, "Liquidez holgada"),
    ("Iquique", "Comercial Cuero Tamarugal SpA", "2021-08-04", False, "Flujo de caja estable"),
    ("Antofagasta", "Cueros Costa Norte Ltda.", "2023-05-18", False, "Ventas estacionales"),
    ("Copiapó", "Distribuidora Cuero Atacama SpA", "2019-07-22", False, "Endeudamiento moderado"),
    ("La Serena", "Cueros Valle del Elqui SpA", "2024-01-09", False, "Capital de trabajo ajustado"),
    (
        "Valparaíso",
        "Mercantil Cueros del Puerto Ltda.",
        "2016-04-11",
        False,
        "Cartera con pagos atrasados",
    ),
    ("Rancagua", "Comercial Cueros Cachapoal SpA", "2022-09-05", False, "Inversión en expansión"),
    ("Talca", "Cueros del Maule SpA", "2017-02-20", True, "Operaciones cerradas"),
    ("Temuco", "Cueros Cautín SpA", None, False, "Preoperativa con capital inicial"),
    ("Valdivia", "Mercado Cuero Calle-Calle SpA", None, False, "Preoperativa sin ventas"),
)


def ficha_tributaria_demo(rut: str) -> dict | None:
    for numero, (ciudad, razon_social, inicio, termino, finanzas) in enumerate(
        EMPRESAS, 76_101_001
    ):
        rut_demo = formatear_rut(numero)
        if rut != rut_demo:
            continue
        return {
            "success": True,
            "message": "Consulta tributaria simulada",
            "data": {
                "rut": numero,
                "dv": rut_demo.split("-")[1],
                "razon_social": razon_social,
                "inicio_actividades": inicio is not None,
                "fecha_inicio_actividades": inicio,
                "moneda_extranjera": False,
                "pro_pyme": inicio is not None and not termino,
                "obligacion_dte": inicio is not None and not termino,
                "excepcion_dte": False,
                "actividades": [
                    {
                        "codigo": "462010",
                        "glosa": "Venta mayorista de materias primas agropecuarias",
                        "afecta": True,
                        "categoria": 1,
                    }
                ]
                if inicio
                else [],
                "documentos_timbrados": [],
                "observaciones": dict.fromkeys(
                    (
                        "inconcurrente",
                        "suplantado",
                        "no_ubicado",
                        "domicilio_inexistente",
                        "actividad_esporadica",
                        "no_habido_domicilio",
                        "termino_giro_obligatorio",
                    ),
                    False,
                )
                | {"termino_giro": termino},
            },
            "demo": {"ciudad": ciudad, "situacion_financiera": finanzas},
        }
    return None
