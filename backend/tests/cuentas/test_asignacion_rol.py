import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.cuentas.models import AsignacionRol, Rol, Usuario


@pytest.mark.django_db(transaction=True)
def test_migracion_asigna_el_rol_anterior_y_conserva_los_usuarios_al_revertir():
    anterior = [("cuentas", "0006_usuario_mayoria_edad_declarada_en")]
    actual = [("cuentas", "0007_asignacion_rol")]
    ejecutor = MigrationExecutor(connection)
    final = ejecutor.loader.graph.leaf_nodes()
    try:
        ejecutor.migrate(anterior)
        usuario_anterior = ejecutor.loader.project_state(anterior).apps.get_model(
            "cuentas", "Usuario"
        )
        for rol in [Rol.DUENO, Rol.OPERARIO, Rol.CONSUMIDOR]:
            usuario_anterior.objects.create(correo=f"{rol}@example.com", nombre=rol, rol=rol)
        roles_previos = set(usuario_anterior.objects.values_list("pk", "rol"))

        MigrationExecutor(connection).migrate(actual)
        assert set(AsignacionRol.objects.values_list("usuario_id", "rol")) == roles_previos
        assert not AsignacionRol.objects.filter(revocado_en__isnull=False).exists()

        MigrationExecutor(connection).migrate(anterior)
        assert AsignacionRol._meta.db_table not in connection.introspection.table_names()
        assert set(usuario_anterior.objects.values_list("pk", "rol")) == roles_previos
    finally:
        MigrationExecutor(connection).migrate(final)


@pytest.mark.django_db
def test_un_solo_rol_vigente_por_usuario_permite_conservar_asignaciones_revocadas():
    usuario = Usuario.objects.create(correo="equipo@example.com", nombre="Equipo", rol=Rol.FINANZAS)
    datos = {"usuario": usuario, "rol": Rol.FINANZAS, "motivo": "Asignación de prueba"}
    primera = usuario.asignaciones_rol.get()
    with pytest.raises(IntegrityError), transaction.atomic():
        AsignacionRol.objects.create(**datos)
    primera.revocado_en = timezone.now()
    primera.save(update_fields=["revocado_en"])
    AsignacionRol.objects.create(**datos)
    assert usuario.asignaciones_rol.count() == 2
