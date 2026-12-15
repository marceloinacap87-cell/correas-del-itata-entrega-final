"""HU-64: colores de cuero editables, su migración reversible y la validación del cuero."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, models
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from apps.catalogo import catalogo_web as servicio
from apps.catalogo.models import (
    ColorCuero,
    Material,
    TipoMaterial,
    Unidad,
    Variante,
    olvidar_colores,
    opciones_color,
)
from apps.catalogo.services import ComponenteSolicitado, crear_version_lista
from apps.cuentas.models import Bitacora


@pytest.mark.django_db
def test_la_migracion_crea_los_colores_del_caso_con_el_mismo_codigo():
    colores = list(ColorCuero.objects.values_list("codigo", "nombre", "activo"))
    assert colores == [("negro", "Negro", True), ("cafe", "Café", True), ("miel", "Miel", True)]
    assert opciones_color()[:3] == [("negro", "Negro"), ("cafe", "Café"), ("miel", "Miel")]


@pytest.mark.django_db
def test_los_colores_no_se_borran():
    negro = ColorCuero.objects.get(codigo="negro")
    with pytest.raises(models.ProtectedError):
        negro.delete()


@pytest.mark.django_db
def test_color_nuevo_queda_disponible_para_variantes_y_se_desactiva(cliente_dueno, dueno, catalogo):
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:colores"),
        {"codigo": "rojo", "nombre": "Rojo", "orden": 4, "activo": "on", "motivo": "Temporada"},
    )
    assert respuesta.status_code == 302
    rojo = ColorCuero.objects.get(codigo="rojo")
    assert ("rojo", "Rojo") in opciones_color()
    c4 = catalogo["C4-L"]
    respuesta = cliente_dueno.post(
        reverse("catalogo_web:variante_nueva", args=[c4.pk]),
        {"color": "rojo", "largo_cm": 100, "motivo": "Nueva variante"},
    )
    assert respuesta.status_code == 302
    variante = Variante.objects.get(producto=c4, color="rojo", largo_cm=100)
    assert variante.get_color_display() == "Rojo"
    assert str(variante) == "C4-L Rojo 100 cm"
    # Desactivar el color: la variante lo conserva, pero no se crean variantes nuevas con él.
    cliente_dueno.post(
        reverse("catalogo_web:color", args=[rojo.pk]),
        {"codigo": "otro", "nombre": "Rojo", "orden": 4, "motivo": "Fin de temporada"},
    )
    rojo.refresh_from_db()
    assert not rojo.activo and rojo.codigo == "rojo"
    variante.full_clean()
    assert variante.get_color_display() == "Rojo"
    with pytest.raises(ValidationError, match="color disponible"):
        servicio.crear_variante(usuario=dueno, producto=c4, color="rojo", largo_cm=90, motivo="x")
    servicio.cambiar_variante(usuario=dueno, variante=variante, activa=False, motivo="x")
    with pytest.raises(ValidationError, match="inactivo"):
        servicio.cambiar_variante(usuario=dueno, variante=variante, activa=True, motivo="x")
    acciones = set(Bitacora.objects.values_list("accion", flat=True))
    assert {"guardar_color_cuero", "crear_variante", "desactivar_variante"} <= acciones
    pagina = cliente_dueno.get(reverse("catalogo_web:colores")).content.decode()
    assert "No disponible para variantes nuevas" in pagina


@pytest.mark.django_db
def test_variante_repetida_o_largo_invalido(dueno, catalogo):
    c4 = catalogo["C4-L"]
    with pytest.raises(ValidationError, match="ya existe"):
        servicio.crear_variante(usuario=dueno, producto=c4, color="negro", largo_cm=100, motivo="x")
    with pytest.raises(ValidationError, match="largo"):
        servicio.crear_variante(usuario=dueno, producto=c4, color="negro", largo_cm=0, motivo="x")


@pytest.mark.django_db
def test_un_color_inexistente_no_valida():
    variante = Variante(producto_id=1, color="inventado", largo_cm=100)
    with pytest.raises(ValidationError) as error:
        variante.full_clean(exclude=["producto"])
    assert "color" in error.value.message_dict


@pytest.mark.django_db
def test_el_cuero_sigue_validandose_contra_el_color_de_la_variante(dueno, catalogo):
    ColorCuero.objects.create(codigo="rojo", nombre="Rojo", orden=4)
    cuero_rojo = Material.objects.create(
        codigo="CUE-ROJ",
        nombre="Cuero rojo",
        tipo=TipoMaterial.CUERO,
        color="rojo",
        unidad=Unidad.PIEL,
    )
    assert cuero_rojo.get_color_display() == "Rojo"
    negra = Variante.objects.get(producto=catalogo["C4-L"], color="negro", largo_cm=100)
    componentes = [ComponenteSolicitado(cuero_rojo, Decimal("0.04"), Decimal(0))]
    with pytest.raises(ValidationError, match="CUE-ROJ es cuero rojo y la variante es negro"):
        crear_version_lista(
            usuario=dueno,
            variante=negra,
            componentes=componentes,
            motivo="x",
            clave_operacion=uuid4(),
        )
    roja = Variante.objects.create(producto=catalogo["C4-L"], color="rojo", largo_cm=100)
    listas = crear_version_lista(
        usuario=dueno,
        variante=roja,
        componentes=componentes,
        motivo="ok",
        clave_operacion=uuid4(),
    )
    assert listas[0].variante == roja


@pytest.mark.django_db
def test_opciones_usan_cache_y_se_actualizan_al_guardar(django_assert_num_queries):
    olvidar_colores()
    with django_assert_num_queries(1):
        opciones_color()
        opciones_color()
    color = ColorCuero.objects.get(codigo="miel")
    color.nombre = "Miel claro"
    color.save()
    assert ("miel", "Miel claro") in opciones_color()


@pytest.mark.django_db(transaction=True)
def test_migracion_de_colores_es_reversible_y_conserva_las_referencias():
    """Ida y vuelta entre 0006 (lista fija) y 0008: los códigos guardados no cambian."""
    ejecutor = MigrationExecutor(connection)
    antes = [("catalogo", "0006_cantidad_seis_decimales_y_reservado")]
    final = ejecutor.loader.graph.leaf_nodes()
    try:
        ejecutor.migrate(antes)
        estado = MigrationExecutor(connection).loader.project_state(antes).apps
        Producto = estado.get_model("catalogo", "Producto")
        VarianteAntigua = estado.get_model("catalogo", "Variante")
        MaterialAntiguo = estado.get_model("catalogo", "Material")
        producto = Producto.objects.create(codigo="C9-L", nombre="9 cm", ancho_cm=9)
        VarianteAntigua.objects.create(producto=producto, color="cafe", largo_cm=100)
        MaterialAntiguo.objects.create(
            codigo="CUE-X", nombre="Cuero x", tipo="cuero", color="cafe", unidad="piel"
        )
        MaterialAntiguo.objects.create(
            codigo="HEB", nombre="Hebilla", tipo="hebilla", unidad="unidad"
        )

        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([("catalogo", "0008_catalogo_web")])
        estado = ejecutor.loader.project_state([("catalogo", "0008_catalogo_web")]).apps
        ColorNuevo = estado.get_model("catalogo", "ColorCuero")
        assert set(ColorNuevo.objects.values_list("codigo", flat=True)) == {"negro", "cafe", "miel"}
        VarianteNueva = estado.get_model("catalogo", "Variante")
        assert VarianteNueva.objects.get(producto__codigo="C9-L").color == "cafe"
        ProductoNuevo = estado.get_model("catalogo", "Producto")
        c9 = ProductoNuevo.objects.get(codigo="C9-L")
        assert c9.categoria.slug == "correas"
        assert c9.modo_venta == "en_linea" and not c9.publicado_web  # no cumple: sin precio

        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate(antes)
        estado = ejecutor.loader.project_state(antes).apps
        assert estado.get_model("catalogo", "Variante").objects.get().color == "cafe"
        assert estado.get_model("catalogo", "Material").objects.get(codigo="CUE-X").color == "cafe"
    finally:
        MigrationExecutor(connection).migrate(final)
        olvidar_colores()
