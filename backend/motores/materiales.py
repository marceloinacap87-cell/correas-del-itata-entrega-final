"""Motor de materiales: lo que exige un conjunto de correas según su lista de materiales.

Python puro, sin Django (02_ALGORITMOS.md §2, paso 3). Lo usan el detalle del pedido (HU-09) y,
en I3, el motor de promesa para comparar necesidad con disponibilidad.

Regla RN-04: el consumo de cuero incluye una holgura por fallas de la piel. La holgura viene en
cada componente de la lista (5 % para el cuero en el caso), así que el motor no supone tipos de
material: aplica a cada componente la holgura que trae.
"""

from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

CIEN = Decimal(100)


@dataclass(frozen=True)
class Componente:
    """Un material de la lista: cantidad por correa y holgura en porcentaje."""

    material: str
    cantidad: Decimal
    holgura_pct: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        if self.cantidad <= 0:
            raise ValueError("La cantidad por correa debe ser mayor que cero.")
        if not 0 <= self.holgura_pct <= CIEN:
            raise ValueError("La holgura debe estar entre 0 y 100 %.")

    def por_correa_con_holgura(self) -> Decimal:
        """Cantidad efectiva por correa: la base más su holgura."""
        return self.cantidad * (CIEN + self.holgura_pct) / CIEN


def necesidades[Clave: Hashable](
    lineas: Iterable[tuple[Clave, int | Decimal]],
    recetas: Mapping[Clave, Sequence[Componente]],
) -> tuple[dict[str, Decimal], list[Clave]]:
    """Material requerido por un pedido y las variantes que no tienen lista.

    `Clave` identifica la variante: el servicio usa su id y las pruebas, un texto legible.

    `lineas` son pares (clave de variante, cantidad de correas); `recetas` asocia cada clave con
    sus componentes. Devuelve el requerido por código de material, sin redondear (el redondeo es
    cosa de la pantalla), y las claves sin receta en orden de aparición, sin repetir: una variante
    sin lista no aporta consumo, y quien llama debe advertirlo en vez de suponer cero.
    """
    requerido: dict[str, Decimal] = defaultdict(Decimal)
    sin_receta: list[Clave] = []
    for clave, cantidad in lineas:
        if cantidad <= 0:
            raise ValueError("La cantidad de correas debe ser positiva.")
        componentes = recetas.get(clave)
        if not componentes:
            if clave not in sin_receta:
                sin_receta.append(clave)
            continue
        for componente in componentes:
            requerido[componente.material] += componente.por_correa_con_holgura() * cantidad
    return dict(requerido), sin_receta
