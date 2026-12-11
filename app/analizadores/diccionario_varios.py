# -*- coding: utf-8 -*-
"""Diccionarios de varios objetos a la vez (varias tablas o varios procedimientos).

El script se separa por objeto (cada CREATE/ALTER TABLE o CREATE/ALTER PROCEDURE) y cada
sentencia del diccionario se reparte al objeto que documenta (su @level1name). Así cada
objeto se revisa con las mismas reglas de siempre y la misma columna o el mismo parámetro
en dos objetos distintos no se toma como duplicado.

Para no perder los números de línea, cada objeto se revisa sobre una copia del texto
completo en la que todo lo que no le pertenece se reemplaza por espacios.
"""

import difflib
import re
from typing import Callable, Dict, List, Optional, Pattern, Set, Tuple

from app.analizadores.diccionario_agrupar import agrupar
from app.analizadores.propiedades_extendidas import leer_propiedades_extendidas

Rango = Tuple[int, int]


def _limpiar(nombre: str) -> str:
    """Solo el nombre del objeto, sin esquema ni corchetes: «DUN.PA_X» → «PA_X»."""
    return _partes(nombre)[1]


def _partes(nombre: str) -> Tuple[str, str]:
    """(esquema, nombre) sin corchetes y en mayúsculas; el esquema vacío si no se escribió."""
    partes = [p.strip().strip("[]").upper() for p in re.split(r"\s*\.\s*", (nombre or "").strip())]
    return (partes[-2] if len(partes) > 1 else ""), partes[-1]


def _esquema_del_encabezado(m: re.Match) -> str:
    """Esquema escrito en «CREATE PROCEDURE DUN.PA_X» («» si no se escribió)."""
    completo = re.sub(r"\s*\.\s*", ".", m.group(0).strip()).split()[-1]
    return _partes(completo)[0]


def separar_objetos(texto: str, encabezado: Pattern, nombre_de: Callable) -> List[Tuple[str, List[Rango]]]:
    """
    [(nombre, rangos del texto)] en el orden en que aparecen. Cada objeto va desde su
    encabezado hasta el siguiente; un mismo objeto en dos sentencias (CREATE TABLE y luego
    ALTER TABLE para sus restricciones) junta ambas partes. Lo anterior al primer
    encabezado va con el primer objeto.

    Un objeto es su esquema y su nombre: DUN.PA_X y COLOCACIONES.PA_X son dos objetos distintos (usuaria,
    21 nov.). Cuando dos objetos tienen el mismo nombre, se nombran con su esquema para distinguirlos.
    """
    sin_comentarios = re.sub(r"--[^\n]*|/\*[\s\S]*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)
    encabezados = [(m.start(), nombre_de(m), _esquema_del_encabezado(m)) for m in encabezado.finditer(sin_comentarios)]
    objetos: Dict[Tuple[str, str], Tuple[str, str, List[Rango]]] = {}
    for i, (inicio, nombre, esquema) in enumerate(encabezados):
        fin = encabezados[i + 1][0] if i + 1 < len(encabezados) else len(texto)
        desde = 0 if i == 0 else inicio
        objetos.setdefault((esquema, _limpiar(nombre)), (nombre, esquema, []))[2].append((desde, fin))
    repetidos = {n for (_, n) in objetos if sum(1 for (_, otro) in objetos if otro == n) > 1}
    return [
        (f"{esquema}.{nombre}" if _limpiar(nombre) in repetidos and esquema else nombre, rangos)
        for nombre, esquema, rangos in objetos.values()
    ]


def es_otro_objeto(nombre: str, claves: List[str], documentados: Tuple[str, ...] = (),
                   con_descripcion: Tuple[str, ...] = ()) -> bool:
    """
    True si el @level1name es de un objeto que no está en el script (otro procedimiento u otra tabla);
    False si coincide o se parece mucho a uno del script (nombre mal escrito: lo dice la revisión de ese objeto).
    `documentados`: nombres que el diccionario documenta; `con_descripcion`: los que tienen su propia descripción
    de objeto (sin @level2name).
    """
    clave = _limpiar(nombre or "")
    claves = [_limpiar(c) for c in claves]
    if not clave or clave in claves:
        return False
    if any(_sin_sufijo(clave, otra, documentados) for otra in claves):
        return False
    candidatas = _sin_documentar(claves, documentados) if clave in {_limpiar(c) for c in con_descripcion} else claves
    return max((difflib.SequenceMatcher(None, clave, otra).ratio() for otra in candidatas), default=0) < 0.85


def _documentados(llamadas) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """(nombres documentados, nombres con su propia descripción de objeto, sin @level2name)."""
    return (tuple(ll.texto("level1name") for ll in llamadas),
            tuple(ll.texto("level1name") for ll in llamadas if not ll.texto("level2name")))


def nombres_ajenos(llamadas, propio: str) -> Set[str]:
    """
    Con un solo objeto en el script (`propio`, ya documentado con su nombre): los nombres (limpios) que el diccionario
    documenta y son de otro objeto, no el mismo mal escrito. Es otro si no se le parece o si tiene su propia
    documentación: su descripción de objeto (PA_X_Del_Finalizar junto a PA_X_Del) o un elemento que el del script
    también documenta (la columna cPeriodo en la tabla y en su Hist). Usuaria, 11 dic., PRB10: un PA o una tabla contra
    el diccionario completo.
    """
    clave = _limpiar(propio)
    documentados, con_descripcion = _documentados(llamadas)
    if clave not in {_limpiar(d) for d in con_descripcion}:
        con_descripcion = ()  # al del script le falta su descripción: la del nombre parecido puede ser la suya
    elementos: Dict[str, Set[str]] = {}
    for ll in llamadas:
        elemento = _limpiar(ll.texto("level2name"))
        elementos.setdefault(_limpiar(ll.texto("level1name")), set()).update([elemento] if elemento else [])
    return {nombre for nombre, suyos in elementos.items()
            if nombre and nombre != clave and (suyos & elementos.get(clave, set())
                                               or es_otro_objeto(nombre, [clave], documentados, con_descripcion))}


def _sin_documentar(claves: List[str], documentados: Tuple[str, ...]) -> List[str]:
    """
    Los objetos del script que el diccionario no documenta con su propio nombre. Un nombre que tiene su propia
    descripción de objeto solo se atribuye a uno de ellos: si PA_X_Inicio ya está documentado como tal, PA_X_Fin (con
    su descripción) es otro procedimiento que no vino en el script, no un error de PA_X_Inicio (usuaria, 7 dic., PRB03
    sin el archivo de PA_..._AlmacenamientoS3_Fin). Un nombre mal escrito solo en una columna o parámetro sigue
    siendo «nombre no coincide» de su objeto.
    """
    propios = {_limpiar(d) for d in documentados}
    return [c for c in claves if c not in propios]


def _sin_sufijo(clave: str, del_script: str, documentados: Tuple[str, ...]) -> bool:
    """
    Procedimiento documentado sin la última parte de su nombre: PA_EventoOutbox_Ins por PA_EventoOutbox_Ins_Proceso
    (usuaria, 7 dic., PRB03 89PSA2026_DD_PA: salían 3 tarjetas —sin documentar, parámetros faltantes y fuera del
    script— por un solo error). Solo si el del script no está documentado con su propio nombre: entonces el otro sí
    sería un procedimiento distinto. Solo procedimientos (PA_): las tablas siguen igual.
    """
    return (del_script.startswith("PA_") and del_script.startswith(clave + "_")
            and del_script not in {_limpiar(d) for d in documentados})


def sin_otros_objetos(texto_diccionario: str, nombre: str) -> Optional[str]:
    """
    Con un solo objeto en el script: si el diccionario lo documenta con su nombre y además documenta
    otros objetos (nombres_ajenos), devuelve el diccionario con las sentencias de esos otros en
    blanco (mismas líneas), para revisar el objeto solo con lo suyo. None si no hay otros objetos.
    """
    clave = _limpiar(nombre)
    llamadas = leer_propiedades_extendidas(texto_diccionario)
    if not any(_limpiar(ll.texto("level1name")) == clave for ll in llamadas):
        return None  # el objeto no está documentado con su nombre: un nombre distinto puede ser un error
    ajenos = nombres_ajenos(llamadas, clave)
    caracteres, hubo_otros = list(texto_diccionario), False
    for indice, ll in enumerate(llamadas):
        if _limpiar(ll.texto("level1name")) not in ajenos:
            continue
        hubo_otros = True
        fin = llamadas[indice + 1].posicion if indice + 1 < len(llamadas) else len(texto_diccionario)
        for posicion in range(ll.posicion, fin):
            if caracteres[posicion] != "\n":
                caracteres[posicion] = " "
    return "".join(caracteres) if hubo_otros else None


def objetos_sin_script(texto_diccionario: str, nombres: List[str]) -> List[Tuple[str, List[int]]]:
    """[(nombre, líneas)] de los objetos que el diccionario documenta pero que no están en el script."""
    claves = [_limpiar(n) for n in nombres]
    encontrados: Dict[str, Tuple[str, List[int]]] = {}
    llamadas = leer_propiedades_extendidas(texto_diccionario)
    documentados, con_descripcion = _documentados(llamadas)
    # Un solo objeto, documentado con su nombre: los mismos que se le apartan al revisarlo.
    unico = len(claves) == 1 and claves[0] in {_limpiar(d) for d in documentados}
    ajenos = nombres_ajenos(llamadas, claves[0]) if unico else set()
    for ll in llamadas:
        nombre = ll.texto("level1name")
        if _limpiar(nombre) in ajenos if unico else es_otro_objeto(nombre, claves, documentados, con_descripcion):
            encontrados.setdefault(_limpiar(nombre), (nombre, []))[1].append(ll.linea)
    return list(encontrados.values())


def grupos_fuera_del_script(faltantes: List[Tuple[str, List[int]]], tipo: str) -> List[dict]:
    """«… documentado que no está en el script» con varios: tabla Procedimiento | Líneas (usuaria, 11 dic.)."""
    return [{"nombre": nombre, "tipo": tipo, "tituloDetalle": "Líneas", "enCajitas": True,
             "lineas": lineas, "etiquetas": [str(linea) for linea in lineas]} for nombre, lineas in faltantes]


def repartir_diccionario(texto_diccionario: str, nombres: List[str]) -> List[List[Rango]]:
    """
    Rangos del diccionario de cada objeto (en el orden de `nombres`). Cada sentencia va al
    objeto de su @level1name; si ese nombre está mal escrito, va al objeto al que más se parece
    (GarantiaTipos → GarantiaTipo, no a la tabla anterior Garantia), para que la revisión de ese
    objeto diga que el nombre no coincide. Con el nombre vacío va con la sentencia anterior.
    Lo que no es una sentencia (comentarios del inicio) va con el primer objeto.
    """
    completos = [_partes(n) for n in nombres]
    claves = [nombre for _, nombre in completos]
    llamadas = leer_propiedades_extendidas(texto_diccionario)
    rangos: List[List[Rango]] = [[] for _ in nombres]
    documentados, con_descripcion = _documentados(llamadas)
    if not llamadas:
        rangos[0].append((0, len(texto_diccionario)))
        return rangos

    def dueno_de(nombre: str, esquema: str) -> Optional[int]:
        clave = _limpiar(nombre)
        mismos = [i for i, otra in enumerate(claves) if otra == clave]
        if mismos:
            # Mismo nombre en dos esquemas (DUN.PA_X y COLOCACIONES.PA_X): va al de su @level0name.
            return next((i for i in mismos if completos[i][0] == _limpiar(esquema)), mismos[0])
        if not clave or es_otro_objeto(nombre, claves, documentados, con_descripcion):
            return None
        sufijo = [i for i, otra in enumerate(claves) if _sin_sufijo(clave, otra, documentados)]
        if sufijo:
            return sufijo[0]
        libres = _sin_documentar(claves, documentados) if clave in {_limpiar(c) for c in con_descripcion} else claves
        return max((i for i in range(len(claves)) if claves[i] in libres),
                   key=lambda i: difflib.SequenceMatcher(None, clave, claves[i]).ratio())

    duenos: List[Optional[int]] = [dueno_de(ll.texto("level1name"), ll.texto("level0name")) for ll in llamadas]
    anterior = next((d for d in duenos if d is not None), 0)
    for i, ll in enumerate(llamadas):
        if duenos[i] is None and es_otro_objeto(ll.texto("level1name"), claves, documentados, con_descripcion):
            continue  # documenta un objeto que no está en el script: se avisa aparte (objetos_sin_script)
        dueno = duenos[i] if duenos[i] is not None else anterior
        anterior = dueno
        desde = 0 if i == 0 else ll.posicion
        hasta = llamadas[i + 1].posicion if i + 1 < len(llamadas) else len(texto_diccionario)
        rangos[dueno].append((desde, hasta))
    return rangos


def enmascarar(texto: str, rangos: List[Rango]) -> str:
    """El texto con solo los rangos dados; lo demás en espacios (se conservan los saltos de línea)."""
    salida = re.sub(r"[^\n]", " ", texto)
    for desde, hasta in rangos:
        salida = salida[:desde] + texto[desde:hasta] + salida[hasta:]
    return salida


def por_objeto(
    texto_objeto: str, texto_diccionario: str, encabezado: Pattern, nombre_de: Callable
) -> Optional[List[Tuple[str, str, str]]]:
    """
    [(nombre, texto del objeto, texto de su diccionario)] si el script tiene más de un
    objeto; None si tiene uno solo (se revisa como siempre).
    """
    objetos = separar_objetos(texto_objeto, encabezado, nombre_de)
    if len(objetos) < 2:
        return None
    diccionarios = repartir_diccionario(texto_diccionario, [nombre for nombre, _ in objetos])
    return [
        (nombre, enmascarar(texto_objeto, rangos), enmascarar(texto_diccionario, rangos_dicc))
        for (nombre, rangos), rangos_dicc in zip(objetos, diccionarios)
    ]


def _con_objeto(caso: str, objeto: str) -> str:
    """«Descripción del parámetro @x (PA_Y): …»; sin cambios si el caso ya nombra el objeto."""
    if objeto.upper() in caso.upper():
        return caso
    titulo, detalle = caso.split(": ", 1)
    return f"{titulo} ({objeto}): {detalle}"


def nombres_del_script(texto_objeto: str, encabezado: Pattern, nombre_de: Callable) -> List[str]:
    """Nombres de los objetos que crea el script, en orden."""
    return [nombre for nombre, _ in separar_objetos(texto_objeto, encabezado, nombre_de)]


# Desde cuántos objetos una observación del diccionario pasa a tabla (más de 3, como en Procedimientos).
_OBJETOS_EN_VINETAS = 3


def agrupar_varios(hallazgos, plantillas: Dict[str, Tuple[str, str]], articulo: str) -> list:
    """
    Una observación por regla en todo el script. Si la regla aparece una vez, el mensaje dice de
    qué objeto es; si aparece varias, los casos van por objeto, nombrándolo una sola vez
    («tabla Cliente: cNombre, cApellido; tabla Proveedor: cNombre»). `articulo`: «la tabla» / «el procedimiento».
    `hallazgo.objeto` dice a qué objeto pertenece cada observación.
    """
    grupos: Dict[str, list] = {}
    for hallazgo in hallazgos:
        grupos.setdefault(hallazgo.regla, []).append(hallazgo)

    resultado = []
    for regla, grupo in grupos.items():
        if len(grupo) == 1:
            hallazgo = grupo[0]
            if hallazgo.objeto.upper() not in hallazgo.mensaje.upper():
                antes = len(hallazgo.mensaje)
                hallazgo.mensaje = f"En {articulo} {hallazgo.objeto}, {hallazgo.mensaje[0].lower()}{hallazgo.mensaje[1:]}"
                # El «Qué hacer» se corre lo que se agregó delante.
                if getattr(hallazgo, "inicio_que_hacer", None):
                    hallazgo.inicio_que_hacer += len(hallazgo.mensaje) - antes
            resultado.append(hallazgo)
            continue
        resumido = agrupar(grupo, plantillas)[0]
        elementos = [getattr(h, "elemento", None) for h in grupo]
        if regla in plantillas and all(elementos):
            por_objeto: Dict[str, List[str]] = {}
            for h in sorted(grupo, key=lambda h: (h.linea, getattr(h, "posicion", 0))):
                casos = por_objeto.setdefault(h.objeto, [])
                if h.elemento not in casos:
                    casos.append(h.elemento)
            sustantivo, accion = plantillas[regla]
            # Observaciones del objeto mismo (ALTER sin diccionario): solo la lista de objetos, sin repetir el nombre.
            del_objeto = all(h.elemento.split(".")[-1].lower() == h.objeto.split(".")[-1].lower() for h in grupo)
            casos = "; ".join(elems[0] for elems in por_objeto.values()) if del_objeto else "; ".join(
                # Casos que ya traen su detalle («Descripción del parámetro @x: 'a' → 'b'»): uno por
                # viñeta, con el objeto entre paréntesis si el caso no lo nombra.
                "; ".join(_con_objeto(e, objeto) for e in elems) if any(": " in e for e in elems)
                else f"{articulo.split()[-1]} {objeto}: {', '.join(elems)}"
                for objeto, elems in por_objeto.items()
            )
            total = sum(len(elems) for elems in por_objeto.values())
            # Las líneas van solo arriba de la observación (usuaria, 21 nov.).
            resumido.mensaje = f"Se identificaron {total} {sustantivo}: {casos}. {accion}"
            # Más de 3 tablas: la pantalla lo muestra en tabla, Tabla | Columnas, cada columna en su cajita y «+N más»
            # (usuaria, 25 nov.); el texto copiado sigue siendo la lista.
            if articulo == "la tabla" and len(por_objeto) > _OBJETOS_EN_VINETAS                     and not any(": " in e for elems in por_objeto.values() for e in elems):
                resumido.grupos = [{
                    "nombre": objeto,
                    "tipo": "Tabla",
                    "tituloDetalle": "Columnas",
                    "enCajitas": True,
                    "lineas": sorted({h.linea for h in grupo if h.objeto == objeto}),
                    "etiquetas": elems,
                } for objeto, elems in por_objeto.items()]
        resultado.append(resumido)
    return resultado


def unir_faltantes(faltantes: List[Optional[dict]]) -> Optional[dict]:
    """«Generar diccionario faltante» de varios objetos: un solo script, objeto por objeto."""
    partes = [f for f in faltantes if f]
    if not partes:
        return None
    return {
        "script": "\n".join(f["script"] for f in partes),
        "elementos": [e for f in partes for e in f["elementos"]],
    }
