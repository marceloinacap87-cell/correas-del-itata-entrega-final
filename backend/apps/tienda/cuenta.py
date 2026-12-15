"""Cliente de la tienda de cada cuenta y sus datos de entrega (HU-73, HU-74).

Cada cuenta de cliente compra en la tienda con un único Cliente consumidor, que se crea con su
primer encargo y guarda los datos de entrega para la próxima compra. Un cliente empresa aprobado
conserva aparte ese cliente para sus compras al por menor.
"""

from typing import Any

from django.db import transaction

from apps.cuentas.models import Rol, Usuario
from apps.cuentas.services import registrar
from apps.ventas.models import Cliente, TipoCliente

CAMPOS_ENTREGA = ("nombre", "telefono", "direccion", "ciudad")


def datos_entrega(usuario: Usuario) -> dict[str, str]:
    """Datos guardados para precargar el checkout y Mi cuenta."""
    cliente = usuario.cliente_tienda
    if cliente is None:
        return {"nombre": usuario.nombre, "telefono": "", "direccion": "", "ciudad": ""}
    return {
        "nombre": cliente.razon_social,
        "telefono": cliente.telefono,
        "direccion": cliente.direccion,
        "ciudad": cliente.ciudad,
    }


def _aplicar(cliente: Cliente, datos: dict[str, Any]) -> list[str]:
    valores = {
        "razon_social": str(datos["nombre"]).strip(),
        "telefono": str(datos["telefono"]).strip(),
        "direccion": str(datos["direccion"]).strip(),
        "ciudad": str(datos["ciudad"]).strip(),
    }
    cambios = [campo for campo, valor in valores.items() if getattr(cliente, campo) != valor]
    for campo in cambios:
        setattr(cliente, campo, valores[campo])
    return cambios


def cliente_de_compra(usuario: Usuario, datos: dict[str, Any]) -> Cliente:
    """Cliente consumidor de la cuenta con los datos de entrega del encargo.

    Se llama dentro de la transacción del encargo. Bloquea la cuenta, así dos encargos
    simultáneos de la misma cuenta no crean dos clientes.
    """
    # cliente_tienda es nullable: PostgreSQL no admite bloquear el lado opcional del join.
    # La cuenta serializa su creación y el cliente existente se bloquea aparte más abajo.
    cuenta = (
        Usuario.objects.select_for_update(of=("self",))
        .select_related("cliente_tienda")
        .get(pk=usuario.pk)
    )
    cliente = cuenta.cliente_tienda
    if cliente is None:
        cliente = Cliente(tipo=TipoCliente.CONSUMIDOR, correo_contacto=cuenta.correo)
        _aplicar(cliente, datos)
        cliente.full_clean()
        cliente.save()
        cuenta.cliente_tienda = cliente
        campos = ["cliente_tienda"]
        # El consumidor ve sus encargos con los permisos de siempre (Pedido.for_user, ver_pedido).
        if cuenta.rol == Rol.CONSUMIDOR and cuenta.cliente_id is None:
            cuenta.cliente = cliente
            campos.append("cliente")
        cuenta.save(update_fields=campos)
        registrar(cuenta, "crear_cliente_tienda", cliente, "Primer encargo en la tienda")
    else:
        cliente = Cliente.objects.select_for_update().get(pk=cliente.pk)
        cambios = _aplicar(cliente, datos)
        if cambios:
            cliente.full_clean()
            cliente.save(update_fields=cambios)
    usuario.cliente_tienda = cliente
    if cuenta.cliente_id == cliente.pk:
        usuario.cliente = cliente
    return cliente


def guardar_datos_entrega(usuario: Usuario, datos: dict[str, Any]) -> Cliente:
    """Mi cuenta (HU-74): edita los datos de entrega; queda en la bitácora sin los datos."""
    with transaction.atomic():
        existia = Usuario.objects.filter(pk=usuario.pk, cliente_tienda__isnull=False).exists()
        if not existia:
            return cliente_de_compra(usuario, datos)
        cliente = Cliente.objects.select_for_update().get(usuarios_tienda=usuario)
        cambios = _aplicar(cliente, datos)
        if cambios:
            cliente.full_clean()
            cliente.save(update_fields=cambios)
            registrar(usuario, "modificar_datos_entrega", cliente, "Desde Mi cuenta")
        usuario.cliente_tienda = cliente
        return cliente
