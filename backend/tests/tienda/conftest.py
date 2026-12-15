"""Fixtures de la tienda pública."""

from datetime import date
from decimal import Decimal
from itertools import count

import pytest
from django.utils import timezone

from apps.catalogo.models import (
    LineaLista,
    ListaMateriales,
    Material,
    ModoVenta,
    TipoMaterial,
    Unidad,
)
from apps.cuentas.models import Rol, Usuario
from apps.planificacion.models import Estacion, TiempoEstandar


@pytest.fixture(autouse=True)
def catalogo_en_linea(request):
    """Deja el catálogo de prueba a la venta en línea (HU-62): publicado, con una lista de
    materiales en cada variante activa y tiempos estándar en una estación activa.

    Solo actúa si la prueba usa el catálogo; la lista base usa un material aparte con stock
    holgado, para que las pruebas de reservas sigan mirando solo `CU-TIENDA`.
    """
    if "catalogo" not in request.fixturenames:
        return
    catalogo = request.getfixturevalue("catalogo")
    # Vigente desde antes, para las pruebas que fijan la fecha de hoy.
    hoy = date(2026, 1, 1)
    base = Material.objects.create(
        codigo="BASE-TIENDA",
        nombre="Insumo base de prueba",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=100000,
    )
    estacion = Estacion.objects.filter(activa=True).first() or Estacion.objects.create(
        nombre="Corte de prueba", orden=1
    )
    for producto in catalogo.values():
        TiempoEstandar.objects.get_or_create(
            estacion=estacion,
            producto=producto,
            vigente_desde=hoy,
            defaults={"minutos_100u": Decimal(30), "preparacion_min": Decimal(0)},
        )
        for variante in producto.variantes.filter(activa=True):
            if not variante.listas.filter(activa=True).exists():
                lista = ListaMateriales.objects.create(
                    variante=variante, version=1, vigente_desde=hoy
                )
                LineaLista.objects.create(lista=lista, material=base, cantidad=Decimal("0.0001"))
        producto.modo_venta = ModoVenta.EN_LINEA
        producto.publicado_web = True
        producto.save(update_fields=["modo_venta", "publicado_web"])


@pytest.fixture
def material(variante):
    material = Material.objects.create(
        codigo="CU-TIENDA",
        nombre="Cuero",
        tipo=TipoMaterial.CUERO,
        unidad=Unidad.PIEL,
        stock_fisico=10,
    )
    # Reemplaza la lista base de la variante: sus reservas se miden en este material.
    anterior = variante.listas.filter(activa=True).first()
    version = 1
    if anterior is not None:
        anterior.activa = False
        anterior.save(update_fields=["activa"])
        version = anterior.version + 1
    receta = ListaMateriales.objects.create(
        variante=variante, version=version, vigente_desde=timezone.localdate()
    )
    LineaLista.objects.create(lista=receta, material=material, cantidad=Decimal("0.1"))
    return material


_numero_cuenta = count(1)


def nueva_cuenta(rol=Rol.CONSUMIDOR, **campos):
    """Cuenta de cliente nueva para comprar en la tienda (HU-73 exige sesión al pagar)."""
    numero = next(_numero_cuenta)
    return Usuario.objects.create_user(
        correo=campos.pop("correo", f"compra{numero}@example.test"),
        password="clave-de-prueba-larga",
        nombre=campos.pop("nombre", f"Compradora {numero}"),
        rol=rol,
        **campos,
    )


def con_sesion(navegador, usuario=None):
    """Ingresa al navegador con una cuenta de cliente si aún no tiene sesión."""
    if "_auth_user_id" not in navegador.session:
        usuario = usuario or nueva_cuenta()
        navegador.force_login(usuario)
    return navegador
