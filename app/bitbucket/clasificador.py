# -*- coding: utf-8 -*-
"""
Dice qué es cada .sql que llega de Bitbucket y a qué módulo de Genesis va (contrato en
frontend/src/features/bitbucket/archivos.js).

Se mira el contenido, no la carpeta: los desarrolladores no siempre guardan en la carpeta correcta.
Procedimiento o reporte no se adivina (ver memoria «no mezclar Reportes y Normales»): solo se decide cuando el
nombre o el contenido lo dicen claro; si no, el archivo queda «Por confirmar» y la usuaria elige.
"""

import re
from typing import Optional

from app.analizadores.encabezado import create_de_un_procedimiento_existente
from app.analizadores.firma_sql import fin_de_la_firma

_COMENTARIOS = re.compile(r"--[^\r\n]*|/\*.*?\*/", re.DOTALL)
# Nombre de objeto: [base].[esquema].[nombre], esquema.nombre o nombre, con o sin corchetes o comillas.
_PARTE = r'(?:\[[^\]]+\]|"[^"]+"|[A-Za-z_@#][\w@#$]*)'
_NOMBRE = rf"({_PARTE}(?:\s*\.\s*{_PARTE}){{0,3}})"

_CREA_TABLA = re.compile(rf"\bCREATE\s+TABLE\s+{_NOMBRE}", re.IGNORECASE)
_CREA_INDICE = re.compile(
    rf"\bCREATE\s+(?:UNIQUE\s+)?(?:(?:NON)?CLUSTERED\s+)?(?:COLUMNSTORE\s+)?INDEX\s+{_PARTE}\s+ON\s+{_NOMBRE}",
    re.IGNORECASE)
_CREA_PROC = re.compile(rf"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\s+{_NOMBRE}", re.IGNORECASE)
_CREA_FUNCION = re.compile(rf"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?FUNCTION\s+{_NOMBRE}", re.IGNORECASE)
_CREA_ESQUEMA = re.compile(rf"\bCREATE\s+SCHEMA\s+{_NOMBRE}", re.IGNORECASE)
_PROPIEDAD = re.compile(r"\bsp_(?:add|update)extendedproperty\b", re.IGNORECASE)
_DATOS = re.compile(r"\b(?:INSERT\s+(?:INTO\s+)?|UPDATE\s+|DELETE\s+(?:FROM\s+)?|MERGE\s+)", re.IGNORECASE)
_BASE_BI = re.compile(r"\bDBCMACICABI\b", re.IGNORECASE)

# Argumentos de sp_addextendedproperty, con nombre (@level1type = N'TABLE') o por posición, y con o sin comillas.
_ARGUMENTO = re.compile(r"\s*(?:@(\w+)\s*=\s*)?(N?'(?:[^']|'')*'|[^,;\s]+)\s*", re.IGNORECASE)
_ORDEN_ARGUMENTOS = ("name", "value", "level0type", "level0name", "level1type", "level1name", "level2type", "level2name")
_TIPO_DICCIONARIO = {"TABLE": "diccionario_tabla", "PROCEDURE": "diccionario_procedimiento",
                     "FUNCTION": "diccionario_funcion"}
# Acciones del nombre PA_Tabla_Acción_Finalidad que modifican datos: eso es un procedimiento, no un reporte.
_ACCIONES_QUE_MODIFICAN = {"ins": "Ins", "upd": "Upd", "del": "Del", "proc": "Proc"}


def _sin_comentarios(texto: str) -> str:
    return _COMENTARIOS.sub(" ", texto or "")


def nombre_objeto(crudo: str) -> str:
    """'[DB].[dbo].[PA_X]' → 'dbo.PA_X'. Se quita la base: el objeto es esquema + nombre."""
    partes = [parte.strip().strip('[]"') for parte in re.split(r"\s*\.\s*", crudo.strip())]
    partes = [parte for parte in partes if parte]
    return ".".join(partes[-2:])


def clave_objeto(nombre: Optional[str]) -> str:
    """Para emparejar: sin esquema se asume dbo, y sin distinguir mayúsculas (COLLATE ..._CI_AS)."""
    if not nombre:
        return ""
    return (nombre if "." in nombre else f"dbo.{nombre}").lower()


def _argumentos(llamada: str) -> dict:
    """{'level1type': 'TABLE', ...} de una llamada a sp_addextendedproperty."""
    resto = llamada[_PROPIEDAD.search(llamada).end():]
    valores, posicion = {}, 0
    for parte in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", resto):
        argumento = _ARGUMENTO.match(parte)
        if not argumento or not argumento.group(2):
            break
        valor = argumento.group(2)
        valor = valor[2:-1] if valor[:2].upper() == "N'" else valor[1:-1] if valor.startswith("'") else valor
        clave = (argumento.group(1) or "").lower()
        if not clave:
            if posicion >= len(_ORDEN_ARGUMENTOS):
                break
            clave = _ORDEN_ARGUMENTOS[posicion]
        posicion += 1
        valores[clave] = valor.replace("''", "'").strip().strip("[]")
    return valores


def _diccionario(texto: str):
    """(tipo, objeto) de un script de propiedades extendidas, o None si no documenta un objeto reconocible."""
    for llamada in re.split(r"(?i)\bEXEC(?:UTE)?\b", texto):
        if not _PROPIEDAD.search(llamada):
            continue
        valores = _argumentos(llamada)
        tipo = _TIPO_DICCIONARIO.get(valores.get("level1type", "").upper())
        if tipo and valores.get("level1name"):
            esquema = valores.get("level0name") or "dbo"
            return tipo, f"{esquema}.{valores['level1name']}"
    return None


# Comentarios y textos entre comillas tapados con espacios (se conservan las posiciones para cortar el original).
_TAPAR = re.compile(r"--[^\n]*|/\*[\s\S]*?(?:\*/|$)|N?'(?:[^']|'')*'?")
_CABECERA = re.compile(rf"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?(?:PROC(?:EDURE)?|FUNCTION)\s+{_NOMBRE}", re.IGNORECASE)


def firma(texto: str) -> str:
    """
    Lo que la usuaria pega en Diccionarios (usuaria, 9 dic.): desde CREATE/ALTER PROCEDURE (o FUNCTION) con su
    nombre y sus parámetros, hasta antes del AS; sin encabezado ni cuerpo. Si el archivo trae varios, van todos.
    Si no se encuentra el AS, va el texto desde la cabecera, para no perder parámetros.
    """
    texto = texto or ""
    limpio = _TAPAR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)
    cabeceras = list(_CABECERA.finditer(limpio))
    if not cabeceras:
        return texto
    limites = [c.start() for c in cabeceras[1:]] + [len(texto)]
    firmas = []
    for cabecera, limite in zip(cabeceras, limites):
        fin = fin_de_la_firma(limpio, cabecera.end(), limite)
        firmas.append(texto[cabecera.start():fin if fin is not None else limite].rstrip())
    return "\n\n".join(firmas)


def _procedimiento_o_reporte(objeto: str, texto: str) -> tuple[str, bool, str]:
    """(tipo, dudoso, motivo)."""
    esquema, _, nombre = objeto.rpartition(".")
    segmentos = nombre.split("_")
    if len(segmentos) > 1 and segmentos[0].upper() == "PA" and segmentos[1].upper() == "GDD":
        return "reporte", False, "Empieza con PA_GDD_: reporte de Gestión de Datos."
    if esquema.lower() == "tablon" or (len(segmentos) > 1 and segmentos[1].upper() == "BI") or _BASE_BI.search(texto):
        return "procedimiento", False, "Es de Inteligencia de Negocios: se revisa como procedimiento."
    for segmento in segmentos[2:]:
        accion = _ACCIONES_QUE_MODIFICAN.get(segmento.lower())
        if accion:
            return "procedimiento", False, f"Modifica datos ({accion}): es un procedimiento."
    if any(segmento.lower() == "sel" for segmento in segmentos[2:]):
        return "procedimiento", True, "Solo consulta datos (Sel): puede ser un reporte o un procedimiento."
    return "procedimiento", True, "El nombre no dice si es un reporte o un procedimiento."


def clasificar_contenido(texto: str) -> dict:
    """{tipo, objeto, dudoso, motivo} de un script."""
    limpio = _sin_comentarios(texto)

    proc = _CREA_PROC.search(limpio)
    if proc:
        objeto = nombre_objeto(proc.group(1))
        tipo, dudoso, motivo = _procedimiento_o_reporte(objeto, limpio)
        return {"tipo": tipo, "objeto": objeto, "dudoso": dudoso, "motivo": motivo}

    funcion = _CREA_FUNCION.search(limpio)
    if funcion:
        return {"tipo": "funcion", "objeto": nombre_objeto(funcion.group(1)), "dudoso": False,
                "motivo": "Tiene CREATE FUNCTION: se revisa en Procedimientos, pestaña Función."}

    tablas = [t for t in _CREA_TABLA.finditer(limpio) if not nombre_objeto(t.group(1)).split(".")[-1].startswith("#")]
    if tablas:
        return {"tipo": "tabla", "objeto": nombre_objeto(tablas[0].group(1)), "dudoso": False,
                "motivo": "Tiene CREATE TABLE."}

    diccionario = _diccionario(limpio)
    if diccionario:
        tipo, objeto = diccionario
        que = {"diccionario_tabla": "la tabla", "diccionario_procedimiento": "el procedimiento",
               "diccionario_funcion": "la función"}[tipo]
        return {"tipo": tipo, "objeto": objeto, "dudoso": False,
                "motivo": f"Documenta {que} {objeto} con sp_addextendedproperty."}

    indice = _CREA_INDICE.search(limpio)
    if indice:
        objeto = nombre_objeto(indice.group(1))
        return {"tipo": "indices", "objeto": objeto, "dudoso": False,
                "motivo": f"Tiene CREATE INDEX sobre {objeto}."}

    esquema = _CREA_ESQUEMA.search(limpio)
    if esquema:
        return {"tipo": "esquema", "objeto": nombre_objeto(esquema.group(1)), "dudoso": False,
                "motivo": "Tiene CREATE SCHEMA."}

    if _DATOS.search(limpio):
        return {"tipo": "datos", "objeto": None, "dudoso": False,
                "motivo": "Solo inserta, actualiza o borra datos: se revisa en Procedimientos, pestaña Script de datos."}
    return {"tipo": "otro", "objeto": None, "dudoso": False, "motivo": "No se reconoce el tipo de objeto."}


def crea_procedimiento_nuevo(texto: str) -> bool:
    """
    CREATE de un procedimiento que de verdad es nuevo (usuaria, 9 dic.): si el PR no trae diccionario, solo estos se
    observan. No cuentan los ALTER (ya existen y ya están documentados) ni un CREATE cuyo encabezado registra cambios
    de hace tiempo (ya existe: Procedimientos avisa «Posible ALTER en lugar de CREATE»).
    """
    texto = texto or ""
    limpio = _TAPAR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)
    cabecera = _CABECERA.search(limpio)
    if not cabecera or not cabecera.group(0).upper().startswith("CREATE"):
        return False
    return create_de_un_procedimiento_existente(texto, limpio) is None


# Objetos que se revisan en Diccionarios solo con su firma (nombre y parámetros), como lo hace la usuaria.
_CON_FIRMA = {"procedimiento", "reporte", "funcion"}
_DOCUMENTA = {"diccionario_tabla": {"tabla"}, "diccionario_procedimiento": {"procedimiento", "reporte"},
              "diccionario_funcion": {"funcion"}}


def clasificar(archivos: list[dict]) -> list[dict]:
    """
    Recibe [{id, ruta, estado, contenido}] y devuelve cada uno con tipo, objeto, pareja, dudoso y motivo (y la
    firma de los procedimientos, reportes y funciones, para revisar su diccionario).
    La pareja une un diccionario con el objeto que documenta y unos índices con su tabla, si vienen en el cambio.
    """
    salida = []
    for archivo in archivos:
        if archivo["estado"] == "eliminado":
            datos = {"tipo": "otro", "objeto": None, "dudoso": False, "motivo": "Se eliminó en el cambio."}
        else:
            datos = clasificar_contenido(archivo["contenido"])
        if datos["tipo"] in _CON_FIRMA:
            datos["firma"] = firma(archivo["contenido"])
        if datos["tipo"] in ("procedimiento", "reporte"):
            datos["creaNuevo"] = crea_procedimiento_nuevo(archivo["contenido"])
        salida.append({**archivo, **datos, "pareja": None})

    vigentes = [a for a in salida if a["estado"] != "eliminado"]
    for archivo in vigentes:
        buscados = _DOCUMENTA.get(archivo["tipo"]) or ({"tabla"} if archivo["tipo"] == "indices" else None)
        if not buscados:
            continue
        clave = clave_objeto(archivo["objeto"])
        pareja = next((otro for otro in vigentes
                       if otro is not archivo and otro["tipo"] in buscados and clave_objeto(otro["objeto"]) == clave),
                      None)
        if pareja:
            archivo["pareja"] = pareja["id"]
    return salida
