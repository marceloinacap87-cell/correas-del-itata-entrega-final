"""Utilidades transversales sin modelos ni dependencias de otras apps.

Aquí va solo lo que usan varias apps y no pertenece a ningún dominio: montos en CLP, límites de
días en America/Santiago y recortes de texto. No es una app de Django (no tiene AppConfig) y no
importa modelos, para que cualquier módulo pueda usarla sin crear ciclos de importación.
"""
