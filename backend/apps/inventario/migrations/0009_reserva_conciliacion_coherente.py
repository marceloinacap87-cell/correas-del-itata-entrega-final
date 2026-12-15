"""Coherencia de lo conciliado, una vez completadas las reservas conciliadas antes."""

import django.db.models.expressions
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventario", "0008_reserva_conciliada_cantidad"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='reserva',
            constraint=models.CheckConstraint(condition=models.Q(('conciliada_cantidad__gte', 0), ('repuesta__gte', 0), ('repuesta__lte', models.F('descontada')), ('repuesta__lte', models.F('conciliada_cantidad')), ('sin_cubrir__gte', django.db.models.expressions.CombinedExpression(models.F('conciliada_cantidad'), '-', models.F('repuesta')))), name='reserva_conciliacion_coherente'),
        ),
    ]
