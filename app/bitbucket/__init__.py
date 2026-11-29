# -*- coding: utf-8 -*-
"""
Conexión de Genesis con Bitbucket Cloud: SOLO LECTURA.

Genesis lee un pull request, una rama o un commit, trae los .sql que cambiaron y los revisa con sus reglas.
Nunca comenta, aprueba, edita ni escribe nada en Bitbucket (decisión de la usuaria, 28 nov. 2026): el cliente
solo sabe hacer GET a api.bitbucket.org.
"""
