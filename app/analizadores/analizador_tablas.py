# -*- coding: utf-8 -*-
"""
Valida la estructura de CREATE TABLE y ALTER TABLE según el manual de
nomenclatura de base de datos de CAJA ICA.

CREATE TABLE (tabla nueva): esquema, nombre en PascalCase sin palabras de
enlace, clave primaria (índice clúster identidad nNombreTablaId) y todas las
columnas (prefijo del tipo + PascalCase, COLLATE, NOT NULL o DEFAULT).

ALTER TABLE: solo las columnas nuevas (ADD): prefijo, nombre y COLLATE; si
aceptan NULL se pide evaluar un valor por defecto, porque la tabla ya tiene
registros y no se puede exigir NOT NULL.

La severidad de cada regla sale del catálogo app/reglas/reglas_tablas.py.
"""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.analizadores.punto_y_coma import REGLA as REGLA_PUNTO_Y_COMA, punto_y_coma_repetido
from app.analizadores.diccionario_agrupar import agrupar, con_elemento
from app.analizadores.ortografia import (
    disponible as diccionario_disponible, errores_en_nombre, errores_en_nombre_de_tabla, es_palabra_valida, separar_palabras,
)
from app.analizadores.objetos_repetidos import hallazgo_repetidos, quitar_creaciones_repetidas
from app.analizadores.siglas import es_sigla_aprobada, uso_de_siglas
from app.analizadores.varchar_max_html import nombre_de_html, prefijo_json
from app.reglas.reglas_tablas import REGLAS_TABLAS


_IDENTIFICADOR = r"(?:\[[^\]]+\]|[A-Za-z_][\w$#@]*)"
_COMENTARIOS = re.compile(r"--[^\r\n]*|/\*.*?\*/", re.DOTALL)
_PALABRAS_NO_COLUMNA = {"CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "INDEX", "KEY", "PERIOD"}
_PREFIJOS_TIPO = (
    ("c", r"(?:N?VARCHAR|N?CHAR|N?TEXT)\b"),
    ("n", r"(?:BIGINT|SMALLINT|TINYINT|INT|MONEY|SMALLMONEY|DECIMAL|NUMERIC|FLOAT|REAL)\b"),
    ("b", r"BIT\b"),
    # Todo lo de fecha u hora lleva «d».
    ("d", r"(?:DATETIME2|DATETIMEOFFSET|DATETIME|SMALLDATETIME|DATE|TIME)\b"),
)
_TIPOS_NUMERICOS = r"(?:BIGINT|SMALLINT|TINYINT|INT|DECIMAL|NUMERIC)\b"
_PALABRAS_OMITIBLES_TABLA = {"de", "del", "la", "el", "los", "las", "mi", "mis", "su", "sus"}

# Manual: cada palabra con mayúscula inicial y el resto en minúscula.
_PASCAL_CASE = re.compile(r"^(?:[A-Z][a-z0-9]+)+$")
# Columnas: prefijo del tipo en minúscula + PascalCase (cPersonaNombre).
_NOMBRE_COLUMNA = re.compile(r"^[a-z](?:[A-Z][a-z0-9]+)+$")
# Posible sigla: dos o más mayúsculas seguidas (MetaTPPP, nSaldoTCF, nSaldoRenovacionPFId).
_SIGLA = re.compile(r"[A-Z]{2,}(?=[A-Z][a-z]|[0-9]|$)")
# Ejemplo de nombre descriptivo en lugar de la sigla (propuesto por la usuaria).
_EJEMPLO_SIN_SIGLA = {"tabla": "MetaTasaPromPonderada", "columna": "nMetaTasaPromPonderada"}


def _siglas_del_nombre(nombre: str, patron: re.Pattern) -> List[str]:
    """
    Siglas del nombre, solo si es lo único que lo saca del estándar: con cada sigla escrita en
    PascalCase (TPPP -> Tppp) el nombre cumpliría. Si tiene otros errores (guion bajo, TB_...), vacío.
    """
    siglas = _SIGLA.findall(nombre)
    # Un nombre todo en mayúsculas (PERSONA, cPERSONA) no es una sigla: está fuera del estándar.
    if not siglas or not re.search(r"[A-Z][a-z]", nombre):
        return []
    normal = _SIGLA.sub(lambda m: m.group(0)[0] + m.group(0)[1:].lower(), nombre)
    return list(dict.fromkeys(siglas)) if patron.match(normal) else []


def _revisar_siglas(nombre: str, patron: re.Pattern) -> Optional[List[str]]:
    """
    Siglas del nombre según el glosario (app/reglas/siglas.txt):
    - None: no es un caso de siglas (tiene otros errores, o es una palabra en mayúsculas como PERSONA).
    - []: solo lleva siglas aprobadas (RRHH, TEA...): el nombre es válido.
    - [TPPP, ...]: siglas que no están en el glosario: «por validar».
    """
    siglas = list(dict.fromkeys(_SIGLA.findall(nombre)))
    if not siglas:
        return None
    normal = _SIGLA.sub(lambda m: m.group(0)[0] + m.group(0)[1:].lower(), nombre)
    if not patron.match(normal):
        return None
    desconocidas = [sigla for sigla in siglas if not es_sigla_aprobada(sigla)]
    # Una palabra en mayúsculas (PERSONA, CLIENTE) no es una sigla: está fuera del estándar.
    if any(es_palabra_valida(sigla.lower()) and len(sigla) > 3 for sigla in desconocidas):
        return None
    # Todo en mayúsculas y largo (CLIENTEDATOS): tampoco es una sigla.
    if not re.search(r"[A-Z][a-z]", nombre) and any(len(sigla) > 5 for sigla in desconocidas):
        return None
    return desconocidas


def _texto_siglas(siglas: List[str], articulo: bool = True) -> str:
    """«la sigla TPPP» / «las siglas TCF y TPPP» (sin artículo: «sigla TPPP»)."""
    if len(siglas) == 1:
        return f"{'la ' if articulo else ''}sigla {siglas[0]}"
    lista = ", ".join(siglas[:-1]) + f" y {siglas[-1]}"
    return f"{'las ' if articulo else ''}siglas {lista}"


def _mensaje_sigla(objeto: str, siglas: List[str], tipo: str) -> str:
    """Nombre con sigla por validar (severidad media): no es un error seguro, se pide validarlo."""
    una = len(siglas) == 1
    return (
        f"Se identificó que el nombre de {objeto} contiene {_texto_siglas(siglas)}. Se recomienda validar "
        f"{'su significado' if una else 'el significado de cada sigla'} y, de ser posible, "
        f"{'reemplazarla' if una else 'reemplazarlas'} por palabras descriptivas (ej.: {_EJEMPLO_SIN_SIGLA[tipo]}), "
        f"ya que las siglas dificultan identificar qué información almacena la {tipo}."
    )


@dataclass
class ColumnaNueva:
    nombre: str
    definicion: str
    posicion: int


# ---------------------------------------------------------------------------
# UTILIDADES
# ---------------------------------------------------------------------------

def _limpiar_identificador(valor: str) -> str:
    return valor[1:-1] if valor.startswith("[") and valor.endswith("]") else valor


def _sin_comentarios(texto: str) -> str:
    """Reemplaza comentarios por espacios conservando posiciones y saltos de línea."""
    return _COMENTARIOS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto or "")


def _numero_linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


def _posicion_tabla(texto: str) -> int:
    """Posición del nombre en el CREATE/ALTER TABLE; ahí van los hallazgos de toda la tabla."""
    coincidencia = re.search(r"\b(?:CREATE|ALTER)\s+TABLE\s+(\S)", texto, re.IGNORECASE)
    return coincidencia.start(1) if coincidencia else 0


def _hallazgo(texto: str, posicion: int, regla: str, mensaje: str) -> Hallazgo:
    """Hallazgo con la severidad definida en el catálogo de reglas."""
    return Hallazgo(
        linea=_numero_linea(texto, posicion if posicion >= 0 else _posicion_tabla(texto)),
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(REGLAS_TABLAS[regla].severidad),
        regla=regla,
        mensaje=mensaje,
    )


def _palabras_nombre_tabla(nombre: str) -> List[str]:
    """Separa nombres PascalCase para revisar palabras omitibles."""
    return [parte.lower() for parte in re.findall(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|\d+", nombre)]


def _a_pascal_case(nombre: str) -> Optional[str]:
    """
    Propone el nombre en PascalCase: quita guiones bajos, espacios y el prefijo TB_.
    Las partes todo en minúsculas o mayúsculas se separan en palabras con el diccionario
    (esquematotalizadoejecutivos -> EsquemaTotalizadoEjecutivos). Si una parte sin guiones no
    se puede separar con certeza, no se propone nada (None) en lugar de un nombre equivocado.
    """
    partes = [p for p in re.split(r"[_\s]+", nombre) if p]
    if len(partes) > 1 and partes[0].upper() in {"TB", "TBL"}:
        partes = partes[1:]
    resultado = []
    for parte in partes:
        if not (parte.isupper() or parte.islower()):
            # Mayúsculas y minúsculas mezcladas: cada tramo se separa por su cuenta
            # (esquematotalizadoSupervisores -> Esquema + Totalizado + Supervisores).
            tramos = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", parte)
            arreglado = ""
            for tramo in tramos:
                # Solo el tramo todo en minúsculas: si el autor ya puso la mayúscula (Supervisores), se respeta.
                palabras = separar_palabras(tramo) if tramo.islower() else None
                if palabras and len(palabras) > 1:
                    arreglado += "".join(p.capitalize() for p in palabras)
                else:
                    arreglado += tramo[0].upper() + tramo[1:]
            resultado.append(arreglado)
            continue
        palabras = separar_palabras(parte)
        if palabras:
            resultado.append("".join(p.capitalize() for p in palabras))
        elif len(partes) > 1:
            resultado.append(parte.capitalize())  # los guiones bajos ya separaban las palabras
        else:
            return None
    return "".join(resultado)


# Palabras cortas que sí pueden ir entre dos palabras de un nombre (CuentasPorPagar).
_CONECTORES_NOMBRE = {"a", "al", "con", "de", "del", "el", "en", "la", "las", "los", "o", "para", "por", "sin", "y"}


def _otra_forma_valida(palabra: str) -> bool:
    """
    True si la palabra existe en otro género o número, aunque el diccionario no traiga esta forma:
    «moratorios» -> «moratoria». Así no se parte en dos («mora» + «torios»).
    """
    singular = palabra[:-2] if palabra.endswith("es") else palabra[:-1] if palabra.endswith("s") else palabra
    formas = {singular, palabra[:-1]}
    for forma in list(formas):
        if forma.endswith(("o", "a")):
            formas.add(forma[:-1] + ("a" if forma.endswith("o") else "o"))
            formas.add(forma[:-1] + ("as" if forma.endswith("o") else "os"))
    return any(len(forma) >= 4 and es_palabra_valida(forma) for forma in formas - {palabra})


def _corregir_palabras_pegadas(nombre: str) -> Optional[str]:
    """
    Nombre que ya parece PascalCase pero con dos palabras pegadas en un tramo
    (Cuentaspagadas -> CuentasPagadas, nMontoaprobado -> nMontoAprobado). Solo cuando es seguro:
    el tramo no es una palabra conocida y todas sus piezas son palabras de 4 letras o más (o
    conectores como de, por, y). None si no hay palabras pegadas o no hay diccionario.
    """
    if not diccionario_disponible():
        return None
    salida, cambiado = "", False
    for tramo in re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", nombre):
        bajo = tramo.lower()
        if tramo.isupper() or tramo.isdigit() or len(bajo) < 8 or es_palabra_valida(bajo) or _otra_forma_valida(bajo):
            salida += tramo
            continue
        palabras = separar_palabras(bajo)
        if palabras and len(palabras) > 1 and all(len(x) >= 4 or x in _CONECTORES_NOMBRE for x in palabras):
            salida += "".join(x.capitalize() for x in palabras)
            cambiado = True
        else:
            salida += tramo
    return salida if cambiado else None


def _sugerencia_tabla(tabla: str) -> Optional[str]:
    sugerido = _a_pascal_case(tabla)
    return sugerido if sugerido and sugerido != tabla and _PASCAL_CASE.match(sugerido) else None


# Palabra en minúscula pegada después de una sigla: cPersIDnro («nro» tras «ID»).
_MINUSCULA_TRAS_SIGLA = re.compile(r"(?<=[A-Z]{2})([a-z][a-z0-9]*)")


def _cumple_nomenclatura(nombre: str) -> bool:
    """PascalCase después del prefijo; las siglas en mayúsculas (cPersIDNro) también cumplen."""
    return bool(_NOMBRE_COLUMNA.match(nombre) or _siglas_del_nombre(nombre, _NOMBRE_COLUMNA))


def _corregir_tras_sigla(nombre: str) -> Optional[str]:
    """cPersIDnro -> cPersIDNro: la palabra después de la sigla empieza con mayúscula."""
    corregido = _MINUSCULA_TRAS_SIGLA.sub(lambda m: m.group(1).capitalize(), nombre)
    return corregido if corregido != nombre and _cumple_nomenclatura(corregido) else None


def _motivo_pascal(nombre: str, pegadas: bool) -> str:
    """Qué está mal en el nombre, en concreto: «la palabra «nro» debe iniciar con mayúscula»."""
    if "_" in nombre:
        return "contiene guiones bajos"
    if pegadas:
        return "tiene palabras pegadas, sin mayúscula inicial"
    if len(nombre) > 2 and nombre[1:].isupper():
        return "está escrito en mayúsculas"
    tras_sigla = _MINUSCULA_TRAS_SIGLA.findall(nombre)
    if tras_sigla:
        palabras = [f"«{p}»" for p in tras_sigla]
        if len(palabras) == 1:
            return f"la palabra {palabras[0]} debe iniciar con mayúscula"
        return f"las palabras {', '.join(palabras[:-1])} y {palabras[-1]} deben iniciar con mayúscula"
    return "cada palabra debe iniciar con mayúscula"


def _sugerencia_columna(nombre: str, prefijo: Optional[str]) -> Optional[str]:
    """Propone el nombre corregido de la columna (prefijo correcto + PascalCase)."""
    tiene_prefijo = bool(re.match(r"^[a-z][A-Z_]", nombre))
    if prefijo is None and not tiene_prefijo:
        # Tipo sin prefijo en el manual (UNIQUEIDENTIFIER, XML...): no se inventa uno
        # con la primera letra del nombre (Datos XML -> «dDatos» sería fecha).
        return None
    # Si ya trae un prefijo de otro tipo (nPersonaNombre en un VARCHAR), se reemplaza.
    resto = nombre[1:] if tiene_prefijo else nombre
    if "_" not in resto and " " not in resto and resto.islower() and len(resto) > 1:
        return None  # 'cpersonanombre': no se pueden separar las palabras con certeza.
    resto_pascal = _a_pascal_case(resto.lstrip("_"))
    if resto_pascal is None:
        return None
    sugerido = (prefijo or nombre[:1].lower()) + resto_pascal
    return sugerido if sugerido != nombre and _NOMBRE_COLUMNA.match(sugerido) else None


def _prefijo_esperado(definicion: str) -> Optional[str]:
    for prefijo, patron_tipo in _PREFIJOS_TIPO:
        if re.search(rf"^\s*{patron_tipo}", definicion, re.IGNORECASE):
            return prefijo
    return None


def _tipo_de_dato(definicion: str) -> str:
    coincidencia = re.match(r"\s*([A-Za-z0-9_]+)", definicion)
    return coincidencia.group(1).upper() if coincidencia else "?"


_DESCRIPCION_PREFIJO = {"c": "texto", "n": "número", "b": "bit", "d": "fecha u hora"}
# Valor por defecto de ejemplo según el tipo, para la columna NOT NULL agregada en un ALTER.
_DEFAULT_POR_PREFIJO = {"c": "''", "n": "0", "b": "0", "d": "GETDATE()"}

# Tipos legacy (obsoletos) y su reemplazo actual.
_REEMPLAZO_LEGACY = {"TEXT": "VARCHAR(MAX)", "NTEXT": "NVARCHAR(MAX)", "REAL": "DECIMAL(p, s)"}


def _tipo_completo(definicion: str) -> str:
    """Tipo con su longitud, tal como se escribió (ej.: VARCHAR(100))."""
    coincidencia = re.match(r"\s*([A-Za-z0-9_]+\s*(?:\([^)]*\))?)", definicion)
    return coincidencia.group(1).upper().replace(" ", "") if coincidencia else "VARCHAR"


def _es_tipo_texto(definicion: str) -> bool:
    return bool(re.search(r"^\s*(?:N?VARCHAR|N?CHAR|N?TEXT)\b", definicion, re.IGNORECASE))


def _separar_por_comas(contenido: str) -> List[Tuple[str, int]]:
    """Divide por comas de primer nivel (respeta paréntesis y cadenas)."""
    segmentos, inicio, profundidad, en_cadena = [], 0, 0, False
    for indice, caracter in enumerate(contenido):
        if caracter == "'":
            en_cadena = not en_cadena
        elif not en_cadena:
            if caracter == "(":
                profundidad += 1
            elif caracter == ")":
                profundidad = max(0, profundidad - 1)
            elif caracter == "," and profundidad == 0:
                segmentos.append((contenido[inicio:indice], inicio))
                inicio = indice + 1
    segmentos.append((contenido[inicio:], inicio))
    return [parte for segmento, posicion in segmentos for parte in _separar_restriccion_pegada(segmento, posicion)]


# Restricción de tabla (con su lista de columnas) escrita sin coma después de la última columna. SQL Server la
# acepta y la aplica a las columnas de la lista, no a la columna anterior:
#     , bEstado bit not null
#     constraint PK_Tasa_nTasaId primary key clustered (nTasaId)      <- la PK es nTasaId, no bEstado
# Un CONSTRAINT de la propia columna (constraint DF_X default '') no lleva lista de columnas y no se separa.
_RESTRICCION_DE_TABLA = re.compile(
    r"\b(?:CONSTRAINT\s+\S+\s+)?(?:(?:PRIMARY\s+KEY|UNIQUE)(?:\s+(?:CLUSTERED|NONCLUSTERED))?|FOREIGN\s+KEY)\s*\(",
    re.IGNORECASE,
)


def _separar_restriccion_pegada(segmento: str, posicion: int) -> List[Tuple[str, int]]:
    """[(columna, pos), (restricción, pos)] si la restricción de tabla quedó pegada a la columna; si no, el segmento."""
    if re.match(r"\s*(?:CONSTRAINT|PRIMARY|UNIQUE|FOREIGN|CHECK|INDEX)\b", segmento, re.IGNORECASE):
        return [(segmento, posicion)]
    restriccion = _RESTRICCION_DE_TABLA.search(segmento)
    if not restriccion:
        return [(segmento, posicion)]
    corte = restriccion.start()
    return [(segmento[:corte], posicion), (segmento[corte:], posicion + corte)]


def _columna_desde_segmento(segmento: str, posicion: int) -> Optional[ColumnaNueva]:
    coincidencia = re.match(rf"\s*({_IDENTIFICADOR})(.*)", segmento, re.DOTALL)
    if not coincidencia:
        return None
    nombre = _limpiar_identificador(coincidencia.group(1))
    if nombre.upper() in _PALABRAS_NO_COLUMNA:
        return None
    return ColumnaNueva(nombre, coincidencia.group(2), posicion + coincidencia.start(1))


# ---------------------------------------------------------------------------
# EXTRACCIÓN
# ---------------------------------------------------------------------------

def extraer_objeto_tabla(texto_sql: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Devuelve (base_de_datos, esquema, tabla); prioriza el CREATE TABLE."""
    texto = _sin_comentarios(texto_sql)
    for verbo in ("CREATE", "ALTER"):
        coincidencia = re.search(
            rf"\b{verbo}\s+TABLE\s+((?:{_IDENTIFICADOR}\s*\.\s*){{0,2}}{_IDENTIFICADOR})",
            texto,
            re.IGNORECASE,
        )
        if coincidencia:
            partes = [_limpiar_identificador(p.strip()) for p in coincidencia.group(1).split(".")]
            if len(partes) == 3:
                return partes[0], partes[1], partes[2]
            if len(partes) == 2:
                return None, partes[0], partes[1]
            return None, None, partes[0]
    return None, None, None


def extraer_tipo_sentencia(texto_sql: str) -> str:
    """CREATE si el script crea la tabla (aunque luego tenga ALTER TABLE)."""
    texto = _sin_comentarios(texto_sql)
    if re.search(r"\bCREATE\s+TABLE\b", texto, re.IGNORECASE):
        return "CREATE"
    if re.search(r"\bALTER\s+TABLE\b", texto, re.IGNORECASE):
        return "ALTER"
    return "DESCONOCIDO"


def _create_sin_parentesis(texto: str) -> Optional[int]:
    """Posición donde empiezan las columnas si el CREATE TABLE no las encierra entre paréntesis."""
    m = re.search(
        rf"\bCREATE\s+TABLE\s+(?:{_IDENTIFICADOR}\s*\.\s*){{0,2}}{_IDENTIFICADOR}",
        texto,
        re.IGNORECASE,
    )
    if not m or texto[m.end():].lstrip().startswith("("):
        return None
    return m.end()


def _segmentos_create(texto: str) -> List[Tuple[str, int]]:
    """Definiciones (columnas y restricciones) entre los paréntesis del CREATE TABLE."""
    inicio = re.search(
        rf"\bCREATE\s+TABLE\s+(?:{_IDENTIFICADOR}\s*\.\s*){{0,2}}{_IDENTIFICADOR}\s*\(",
        texto,
        re.IGNORECASE,
    )
    if not inicio:
        # Sin paréntesis (error de sintaxis): las columnas se leen igual, hasta el ";" o GO,
        # para revisar también su nomenclatura.
        sin_parentesis = _create_sin_parentesis(texto)
        if not sin_parentesis:
            return []
        fin = re.search(r";|\bGO\b", texto[sin_parentesis:], re.IGNORECASE)
        cuerpo = texto[sin_parentesis:sin_parentesis + fin.start()] if fin else texto[sin_parentesis:]
        return [(segmento, sin_parentesis + posicion) for segmento, posicion in _separar_por_comas(cuerpo)]
    apertura = inicio.end()
    profundidad, cierre = 0, len(texto)
    for indice in range(apertura, len(texto)):
        if texto[indice] == "(":
            profundidad += 1
        elif texto[indice] == ")":
            if profundidad == 0:
                cierre = indice
                break
            profundidad -= 1
    return [(segmento, apertura + posicion) for segmento, posicion in _separar_por_comas(texto[apertura:cierre])]


def _columnas_create(texto: str) -> List[ColumnaNueva]:
    columnas = (_columna_desde_segmento(s, p) for s, p in _segmentos_create(texto))
    return [c for c in columnas if c]


def _columnas_alter(texto: str) -> List[ColumnaNueva]:
    """Columnas agregadas con ADD en cada ALTER TABLE (admite varias por ADD)."""
    columnas = []
    sentencias = re.finditer(
        r"\bALTER\s+TABLE\b(.*?)(?=;|\bGO\b|\bALTER\s+TABLE\b|\bCREATE\b|\Z)",
        texto,
        re.IGNORECASE | re.DOTALL,
    )
    for sentencia in sentencias:
        cuerpo, base = sentencia.group(1), sentencia.start(1)
        if re.search(r"\bALTER\s+COLUMN\b", cuerpo, re.IGNORECASE):
            continue
        agregar = re.search(r"\bADD\b(?:\s+COLUMN\b)?", cuerpo, re.IGNORECASE)
        if not agregar:
            continue
        resto = cuerpo[agregar.end():]
        desplazamiento = base + agregar.end()
        # ALTER TABLE t ADD ( ... ) con paréntesis envolvente.
        recortado = resto.lstrip()
        if recortado.startswith("(") and recortado.rstrip().endswith(")"):
            desplazamiento += len(resto) - len(recortado) + 1
            resto = recortado.rstrip()[1:-1]
        for segmento, posicion in _separar_por_comas(resto):
            columna = _columna_desde_segmento(segmento, desplazamiento + posicion)
            if columna:
                columnas.append(columna)
    return columnas


def extraer_columnas_nuevas(texto_sql: str) -> List[ColumnaNueva]:
    """Columnas del CREATE TABLE o, en un ALTER, las columnas agregadas."""
    texto = _sin_comentarios(texto_sql)
    return _columnas_create(texto) if extraer_tipo_sentencia(texto) == "CREATE" else _columnas_alter(texto)


def _clave_primaria(texto: str, columnas: List[ColumnaNueva]) -> Tuple[List[str], bool, int]:
    """
    Devuelve (columnas de la PK, es_cluster, posición). Reconoce la PK en la
    columna (nId INT PRIMARY KEY), como restricción del CREATE o agregada
    con ALTER TABLE ... ADD CONSTRAINT ... PRIMARY KEY en el mismo script.
    """
    for columna in columnas:
        if re.search(r"\bPRIMARY\s+KEY\b", columna.definicion, re.IGNORECASE):
            no_cluster = re.search(r"\bPRIMARY\s+KEY\s+NONCLUSTERED\b", columna.definicion, re.IGNORECASE)
            return [columna.nombre], not no_cluster, columna.posicion
    restriccion = re.search(
        r"\bPRIMARY\s+KEY\s*(CLUSTERED|NONCLUSTERED)?\s*\(([^)]*)\)",
        texto,
        re.IGNORECASE,
    )
    if restriccion:
        nombres = [
            _limpiar_identificador(re.sub(r"\s+(?:ASC|DESC)\s*$", "", n.strip(), flags=re.IGNORECASE))
            for n in restriccion.group(2).split(",") if n.strip()
        ]
        es_cluster = (restriccion.group(1) or "CLUSTERED").upper() == "CLUSTERED"
        return nombres, es_cluster, restriccion.start()
    return [], False, -1


# ---------------------------------------------------------------------------
# VALIDACIONES
# ---------------------------------------------------------------------------

# Largo máximo de los nombres (sin el esquema): uno más largo dificulta escribir y leer las consultas.
_LARGO_MAXIMO_TABLA = 30
_LARGO_MAXIMO_COLUMNA = 40
# «Qué hacer» del nombre de tabla muy largo (texto de la usuaria).
_ACCION_TABLA_MUY_LARGA = (
    "Se recomienda reducir la longitud del nombre de la tabla, ya que resulta demasiado extenso. El nombre debe "
    "ser breve, claro y descriptivo, de manera que permita identificar fácilmente su finalidad."
)


def _validar_tabla(texto: str, esquema: Optional[str], tabla: str, referencia: str) -> List[Hallazgo]:
    hallazgos = []
    if not esquema:
        hallazgos.append(_hallazgo(
            texto, -1, "TABLA_SIN_ESQUEMA",
            f"Se identificó que la tabla {tabla} no tiene declarado un esquema. Se recomienda añadir el "
            f"esquema; si es dbo, definirlo explícitamente.",
        ))
    siglas = None if _PASCAL_CASE.match(tabla) else _revisar_siglas(tabla, _PASCAL_CASE)
    # Ya en PascalCase pero con palabras pegadas (Cuentaspagadas): también está fuera del estándar.
    pegadas = _corregir_palabras_pegadas(tabla) if _PASCAL_CASE.match(tabla) else None
    if siglas:
        observacion = con_elemento(_hallazgo(
            texto, -1, "TABLA_NOMBRE_CON_SIGLA", _mensaje_sigla(f"la tabla {referencia}", siglas, "tabla"),
        ), f"{referencia} ({', '.join(siglas)})")
        observacion.siglas = siglas
        hallazgos.append(observacion)
    elif siglas is None and (not _PASCAL_CASE.match(tabla) or pegadas):
        sugerido = pegadas or _sugerencia_tabla(tabla)
        # Texto de la usuaria: no enumera causas que quizá no tiene (guiones bajos, TB_...).
        accion = (
            f"Se sugiere ajustar el nombre de la tabla a {sugerido}, conforme a la nomenclatura PascalCase."
            if sugerido
            else "Ajustar el nombre de la tabla a la nomenclatura PascalCase: cada palabra con mayúscula "
                 "inicial (ej.: CuentasPorPagar)."
        )
        observacion = con_elemento(_hallazgo(
            texto, -1, "TABLA_NOMBRE_NO_PASCALCASE",
            f"Se identificó que la tabla {tabla} no cumple con el estándar de nomenclatura PascalCase "
            f"establecido en el manual. {accion}",
        ), f"{referencia} → {sugerido}" if sugerido else referencia)
        observacion.sugerido = sugerido
        hallazgos.append(observacion)
    # Nombre de la tabla con una palabra mal escrita (usuaria, 7 dic.): el diccionario acepta los nombres del script tal
    # como están, así que el error se avisa aquí, una vez, igual que en las columnas (dbo.IncidetesBCRP).
    mal_escritas = errores_en_nombre_de_tabla(tabla) if diccionario_disponible() else []
    if mal_escritas:
        correcto = tabla
        for palabra, opciones in mal_escritas:
            correcto = correcto.replace(palabra, opciones[0], 1)
        cambios = ", ".join(f"«{palabra}» → «{opciones[0]}»" for palabra, opciones in mal_escritas)
        hallazgos.append(con_elemento(_hallazgo(
            texto, -1, "TABLA_NOMBRE_MAL_ESCRITO",
            f"Se identificó que el nombre de la tabla {referencia} podría estar mal escrito: {cambios}. Se recomienda "
            f"corregirlo ({correcto}) antes de crear la tabla, ya que después cambiar el nombre de una tabla obliga a "
            f"modificar todos los objetos que la usan.",
        ), f"{referencia} → {correcto}"))
    omitibles = sorted(set(_palabras_nombre_tabla(tabla)) & _PALABRAS_OMITIBLES_TABLA)
    if omitibles:
        hallazgos.append(_hallazgo(
            texto, -1, "TABLA_CON_PALABRA_OMITIBLE",
            f"El nombre de la tabla {tabla} incluye la palabra de enlace '{omitibles[0]}'. Quítela "
            f"del nombre: la nomenclatura no usa palabras como de, del, mi o su.",
        ))
    if len(tabla) > _LARGO_MAXIMO_TABLA:
        hallazgos.append(con_elemento(_hallazgo(
            texto, -1, "TABLA_NOMBRE_MUY_LARGO",
            f"Se identificó que el nombre de la tabla {referencia} tiene {len(tabla)} caracteres. "
            f"{_ACCION_TABLA_MUY_LARGA}",  # Texto de la usuaria.
        ), f"{referencia} ({len(tabla)} caracteres)"))
    return hallazgos


def _tabla_padre_de_la_pk(texto: str, nombre_pk: str, columna_pk) -> Optional[str]:
    """La tabla a la que apunta la PK si también es FK: «cCtaCod … PRIMARY KEY REFERENCES dbo.CaptacCTS (cCtaCod)» o
    «FOREIGN KEY (cCtaCod) REFERENCES dbo.CaptacCTS (cCtaCod)». None si la PK no es una relación."""
    tabla = r"((?:\[[^\]]+\]|[\w#$]+)(?:\s*\.\s*(?:\[[^\]]+\]|[\w#$]+)){0,2})"
    if columna_pk:
        en_la_columna = re.search(rf"\bREFERENCES\s+{tabla}", columna_pk.definicion, re.IGNORECASE)
        if en_la_columna:
            return re.sub(r"\s+", "", en_la_columna.group(1)).replace("[", "").replace("]", "")
    nombre = re.escape(nombre_pk)
    aparte = re.search(rf"\bFOREIGN\s+KEY\s*\(\s*\[?{nombre}\]?\s*\)\s*REFERENCES\s+{tabla}", texto, re.IGNORECASE)
    return re.sub(r"\s+", "", aparte.group(1)).replace("[", "").replace("]", "") if aparte else None


def _validar_clave_primaria(
    texto: str, tabla: str, referencia: str, columnas: List[ColumnaNueva]
) -> List[Hallazgo]:
    # Con el nombre de la tabla ya corregido (EsquematotalizadoEjecutivos -> EsquemaTotalizadoEjecutivos):
    # si no, se pediría renombrar una PK correcta a un nombre equivocado.
    nombre_tabla = (_corregir_palabras_pegadas(tabla) or tabla) if _PASCAL_CASE.match(tabla) else tabla
    nombre_esperado = f"n{nombre_tabla}Id"
    pk, es_cluster, posicion = _clave_primaria(texto, columnas)
    if not pk:
        existe = any(c.nombre == nombre_esperado for c in columnas)
        accion = (
            f"Defina la columna {nombre_esperado} como PRIMARY KEY CLUSTERED." if existe
            else f"Agregue la columna {nombre_esperado} INT IDENTITY(1,1) y defínala como PRIMARY KEY CLUSTERED."
        )
        return [_hallazgo(texto, -1, "PK_FALTANTE", f"La tabla {referencia} no tiene clave primaria. {accion}")]

    hallazgos = []
    if len(pk) > 1:
        hallazgos.append(_hallazgo(
            texto, posicion, "PK_COMPUESTA",
            f"La clave primaria de {referencia} combina varias columnas ({', '.join(pk)}). Use una "
            f"sola columna identidad, {nombre_esperado}; si necesita que la combinación no se repita, "
            f"cree un índice UNIQUE aparte.",
        ))
    if not es_cluster:
        hallazgos.append(_hallazgo(
            texto, posicion, "PK_NO_CLUSTER",
            f"La clave primaria de {referencia} está definida como NONCLUSTERED. Cámbiela a "
            f"PRIMARY KEY CLUSTERED: debe ser el índice clúster de la tabla.",
        ))
    if len(pk) > 1:
        return hallazgos

    nombre_pk = pk[0]
    columna_pk = next((c for c in columnas if c.nombre.upper() == nombre_pk.upper()), None)
    padre = _tabla_padre_de_la_pk(texto, nombre_pk, columna_pk)
    if padre:
        # Caso poco común (usuaria, 21 nov.): la PK es también la relación con otra tabla (uno a uno) y hereda su
        # tipo; pedir INT IDENTITY o renombrarla rompería la relación. Va aparte, para validar con el DBA.
        tipo = _tipo_completo(columna_pk.definicion) if columna_pk else ""
        de_tipo = f"es {tipo} y " if tipo else ""
        heredada = con_elemento(_hallazgo(
            texto, columna_pk.posicion if columna_pk else posicion, "PK_HEREDADA",
            f"Se identificó que la clave primaria {nombre_pk} también es la relación con {padre} (uno a uno), por "
            f"eso {de_tipo}no autoincremental. Validar con el DBA, ya que es una excepción al estándar de clave "
            f"primaria.",
        ), nombre_pk)
        heredada.poco_comun = True
        return hallazgos + [heredada]
    # Si el nombre de la tabla no sigue el estándar, ese error ya se reporta y
    # el nombre esperado de la PK no tendría sentido (nTB_EstadoId).
    if _PASCAL_CASE.match(tabla) and nombre_pk != nombre_esperado:
        hallazgos.append(con_elemento(_hallazgo(
            texto, posicion, "PK_NOMBRE_INVALIDO",
            f"La clave primaria se llama {nombre_pk}, pero debe llamarse n + nombre de la tabla + Id. "
            f"Renómbrela como {nombre_esperado}.",
        ), f"{nombre_pk} → {nombre_esperado}"))
    if columna_pk:
        if not re.search(r"\bIDENTITY\b", columna_pk.definicion, re.IGNORECASE):
            hallazgos.append(con_elemento(_hallazgo(
                texto, columna_pk.posicion, "PK_SIN_IDENTITY",
                f"La clave primaria {nombre_pk} no es autoincremental. Defínala como identidad: "
                f"{nombre_pk} INT IDENTITY(1,1) NOT NULL.",
            ), nombre_pk))
        if not re.search(rf"^\s*{_TIPOS_NUMERICOS}", columna_pk.definicion, re.IGNORECASE):
            hallazgos.append(con_elemento(_hallazgo(
                texto, columna_pk.posicion, "PK_NO_NUMERICA",
                f"La clave primaria {nombre_pk} es de tipo {_tipo_de_dato(columna_pk.definicion)}. "
                f"De preferencia use un tipo numérico (INT o BIGINT): ocupa menos y se busca más rápido.",
            ), nombre_pk))
    return hallazgos


def _validar_columna(
    texto: str, columna: ColumnaNueva, referencia: str, es_dbcmaica: bool
) -> List[Hallazgo]:
    hallazgos = []
    definicion = columna.definicion
    prefijo = _prefijo_esperado(definicion)
    elementos = {}  # regla -> cómo se lista la columna si se agrupa

    sugerido = _sugerencia_columna(columna.nombre, prefijo)
    # Ya en el estándar pero con palabras pegadas (nMontoaprobado): también está fuera del estándar.
    pegadas = _corregir_palabras_pegadas(columna.nombre) if _NOMBRE_COLUMNA.match(columna.nombre) else None
    if prefijo and not columna.nombre.startswith(prefijo):
        accion = f"Renómbrela como {sugerido}." if sugerido else f"Agregue la '{prefijo}' al inicio del nombre."
        elementos["COLUMNA_PREFIJO_TIPO_INVALIDO"] = f"{columna.nombre} → {sugerido}" if sugerido else columna.nombre
        observacion = _hallazgo(
            texto, columna.posicion, "COLUMNA_PREFIJO_TIPO_INVALIDO",
            f"La columna {columna.nombre} es de tipo {_tipo_de_dato(definicion)}, así que su nombre "
            f"debe iniciar con '{prefijo}' ({_DESCRIPCION_PREFIJO[prefijo]}). {accion}",
        )
        observacion.cambio = (columna.nombre, sugerido, columna.nombre[:1], prefijo)
        hallazgos.append(observacion)
    elif not _NOMBRE_COLUMNA.match(columna.nombre) and _revisar_siglas(columna.nombre, _NOMBRE_COLUMNA):
        siglas = _revisar_siglas(columna.nombre, _NOMBRE_COLUMNA)
        elementos["COLUMNA_NOMBRE_CON_SIGLA"] = f"{columna.nombre} ({_texto_siglas(siglas, articulo=False)})"
        observacion = _hallazgo(
            texto, columna.posicion, "COLUMNA_NOMBRE_CON_SIGLA",
            _mensaje_sigla(f"la columna {columna.nombre} de la tabla {referencia}", siglas, "columna"),
        )
        observacion.columna, observacion.siglas = columna.nombre, siglas
        hallazgos.append(observacion)
    elif (not _NOMBRE_COLUMNA.match(columna.nombre) and _revisar_siglas(columna.nombre, _NOMBRE_COLUMNA) is None) \
            or pegadas:
        sugerido = pegadas or _corregir_tras_sigla(columna.nombre) or sugerido
        # Texto aprobado por la usuaria (1 nov.): dice qué palabra está mal y cómo queda el nombre.
        regla_pascal = "después del prefijo cada palabra debe iniciar con mayúscula"
        if "_" in columna.nombre:
            regla_pascal += ", sin guiones bajos"
        accion = (
            f"Renombrar la columna como {sugerido}, ya que {regla_pascal}." if sugerido
            else "Renombrar la columna escribiendo cada palabra con mayúscula inicial después del prefijo."
        )
        elementos["COLUMNA_NOMBRE_NO_PASCALCASE"] = f"{columna.nombre} → {sugerido}" if sugerido else columna.nombre
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_NOMBRE_NO_PASCALCASE",
            f"El nombre de la columna {columna.nombre} no cumple la nomenclatura PascalCase: "
            f"{_motivo_pascal(columna.nombre, bool(pegadas))}. {accion}",
        ))

    # Fecha guardada como texto (usuaria, 25 nov.: cFechaProceso VARCHAR(8)). El periodo (cPeriodo, yyyyMM) no cuenta.
    if re.search(r"Fecha", columna.nombre) and _es_tipo_texto(definicion):
        tipo_texto = _tipo_completo(definicion)
        elementos["COLUMNA_FECHA_COMO_TEXTO"] = f"{columna.nombre} ({tipo_texto})"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_FECHA_COMO_TEXTO",
            # Texto de la usuaria.
            f"Se identificó que la columna {columna.nombre} almacena fechas, pero está definida como {tipo_texto}. "
            f"Se recomienda evaluar su cambio a DATE.",
        ))

    # Nombre de la columna con una palabra mal escrita (usuaria, 25 nov.: dFechaResgistro, cTipoModena). Solo palabras
    # de 6 letras o más con una corrección segura (errores_en_nombre), para no confundir abreviaturas (Cod, Pers).
    mal_escritas = errores_en_nombre(columna.nombre) if diccionario_disponible() else []
    if mal_escritas:
        cambios = [f"«{palabra}» → «{opciones[0]}»" for palabra, opciones in mal_escritas]
        correcto = columna.nombre
        for palabra, opciones in mal_escritas:
            correcto = correcto.replace(palabra, opciones[0], 1)
        elementos["COLUMNA_NOMBRE_MAL_ESCRITO"] = f"{columna.nombre} → {correcto}"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_NOMBRE_MAL_ESCRITO",
            f"Se identificó que el nombre de la columna {columna.nombre} podría estar mal escrito: "
            f"{', '.join(cambios)}. Se recomienda corregirlo ({correcto}) antes de crear la tabla, ya que después "
            f"cambiar el nombre de una columna obliga a modificar todos los objetos que la usan.",
        ))

    numeros = re.findall(r"\d+", columna.nombre)
    if numeros:
        # Texto de la usuaria.
        cuantos = "un número" if len(numeros) == 1 else "números"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_NOMBRE_CON_NUMERO",
            f"Se identificó que la columna {columna.nombre} de la tabla {referencia} contiene {cuantos} en "
            f"su nombre, lo cual no cumple con las buenas prácticas de nomenclatura. Renombrar la columna, "
            f"evitando el uso de números y utilizando un nombre descriptivo que permita identificar "
            f"claramente su finalidad.",
        ))

    if len(columna.nombre) > _LARGO_MAXIMO_COLUMNA:
        elementos["COLUMNA_NOMBRE_MUY_LARGO"] = f"{columna.nombre} de {len(columna.nombre)} caracteres"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_NOMBRE_MUY_LARGO",
            f"Se identificó que el nombre de la columna {columna.nombre} de la tabla {referencia} tiene "
            f"{len(columna.nombre)} caracteres. Se recomienda usar nombres de máximo {_LARGO_MAXIMO_COLUMNA} "
            f"caracteres, ya que un nombre largo dificulta escribir y leer las consultas que usan la columna.",
        ))

    binario = re.match(r"\s*(VARBINARY|IMAGE)\b", definicion, re.IGNORECASE)
    if binario:
        elementos["COLUMNA_VARBINARY_PROHIBIDA"] = f"{columna.nombre} ({binario.group(1).upper()})"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_VARBINARY_PROHIBIDA",
            # Texto de la usuaria (19 nov.).
            f"Se identificó que la columna {columna.nombre} utiliza el tipo de dato {binario.group(1).upper()}, que "
            f"permite guardar documentos directamente en la base de datos. Se recomienda evaluar alternativas "
            f"externas para el almacenamiento de documentos, considerando que la base de datos está destinada "
            f"principalmente al manejo de datos transaccionales.",
        ))

    legacy = re.match(r"\s*(NTEXT|TEXT|REAL)\b", definicion, re.IGNORECASE)
    if legacy:
        tipo = legacy.group(1).upper()
        elementos["COLUMNA_TIPO_LEGACY"] = f"{columna.nombre} ({tipo} → {_REEMPLAZO_LEGACY[tipo]})"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_TIPO_LEGACY",
            f"La columna {columna.nombre} es de tipo {tipo}, una sintaxis legacy (obsoleta) que no está "
            f"permitida. Usar {_REEMPLAZO_LEGACY[tipo]} en su lugar, ya que los tipos legacy dejarán de "
            f"estar soportados en SQL Server.",
        ))

    if re.match(r"\s*FLOAT\b", definicion, re.IGNORECASE):
        elementos["COLUMNA_TIPO_APROXIMADO"] = f"{columna.nombre} (FLOAT → DECIMAL)"
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_TIPO_APROXIMADO",
            f"La columna {columna.nombre} es de tipo FLOAT, que guarda valores aproximados (por ejemplo, "
            f"0.1 + 0.2 no da exactamente 0.3). Emplear DECIMAL(p, s) en su lugar, ya que montos, tasas y "
            f"cantidades deben guardarse con valores exactos.",
        ))

    tiene_collate = re.search(r"\bCOLLATE\s+\w+", definicion, re.IGNORECASE)
    if _es_tipo_texto(definicion) and not es_dbcmaica and not tiene_collate:
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLUMNA_SIN_COLLATE",
            f"La columna de texto {columna.nombre} no define COLLATE. Agréguelo después del tipo "
            f"(ej.: {_tipo_completo(definicion)} COLLATE SQL_Latin1_General_CP1_CI_AS); solo las tablas de "
            f"DBCMAICA pueden omitirlo.",
        ))
    if not _es_tipo_texto(definicion) and tiene_collate:
        hallazgos.append(_hallazgo(
            texto, columna.posicion, "COLLATE_EN_TIPO_NO_TEXTO",
            f"La columna {columna.nombre} es de tipo {_tipo_de_dato(definicion)} y tiene COLLATE, que "
            f"solo aplica a columnas de texto (CHAR o VARCHAR). Quite el COLLATE de esta columna.",
        ))
    for hallazgo in hallazgos:
        con_elemento(hallazgo, elementos.get(hallazgo.regla, columna.nombre))
    return hallazgos


def _tiene_not_null_o_default(definicion: str) -> bool:
    return bool(re.search(r"\bNOT\s+NULL\b|\bDEFAULT\b", definicion, re.IGNORECASE))


# ---------------------------------------------------------------------------
# ORQUESTADOR
# ---------------------------------------------------------------------------

# Reglas de columna que, repetidas, se reportan una vez con la lista de columnas y su línea.
_PLANTILLAS_AGRUPADAS = {
    # --- De la tabla (cuando el script trae varias tablas) ---------------------
    "CREATE_SIN_PARENTESIS": (
        "CREATE TABLE sin paréntesis en sus columnas",
        "Encerrar las columnas de cada tabla entre paréntesis, ya que sin ellos SQL Server no puede crear "
        "las tablas.",
    ),
    "TABLA_SIN_ESQUEMA": (
        "tablas sin esquema declarado",
        "Se recomienda añadir el esquema a cada tabla; si es dbo, definirlo explícitamente.",
    ),
    "TABLA_NOMBRE_NO_PASCALCASE": (
        "tablas con nombre fuera del estándar",
        "Renombrar cada tabla en PascalCase (como se sugiere, cuando hay sugerencia): cada palabra con "
        "mayúscula inicial, sin guiones bajos, espacios ni prefijos como TB_, ya que es la nomenclatura "
        "del manual.",
    ),
    "TABLA_CON_PALABRA_OMITIBLE": (
        "tablas con palabras de enlace en el nombre",
        "Quitar las palabras de enlace (de, del, mi, su) del nombre de cada tabla, ya que la nomenclatura "
        "no las usa.",
    ),
    "TABLA_NOMBRE_CON_SIGLA": (
        # Texto de la usuaria.
        "tablas cuyos nombres contienen siglas",
        "Validar que las siglas sean comprensibles y estén estandarizadas. De ser necesario, reemplazarlas por "
        "términos descriptivos que faciliten la comprensión del nombre de la tabla.",
    ),
    "TABLA_NOMBRE_MUY_LARGO": (
        "tablas con nombre muy largo",
        _ACCION_TABLA_MUY_LARGA,
    ),
    "COLUMNA_NOMBRE_MUY_LARGO": (
        "columnas con nombre muy largo",
        "Se recomienda usar nombres de máximo 40 caracteres, ya que un nombre largo dificulta escribir y leer "
        "las consultas que usan la columna.",
    ),
    "PK_FALTANTE": (
        "tablas sin clave primaria",
        "Definir en cada una la columna n + nombre de la tabla + Id (INT IDENTITY(1,1)) como PRIMARY KEY "
        "CLUSTERED, ya que toda tabla debe tener su clave primaria.",
    ),
    "PK_COMPUESTA": (
        "tablas con clave primaria de varias columnas",
        "Usar en cada una una sola columna identidad (n + nombre de la tabla + Id) y, si la combinación "
        "no debe repetirse, crear un índice UNIQUE aparte.",
    ),
    "PK_NO_CLUSTER": (
        "tablas con clave primaria NONCLUSTERED",
        "Cambiarlas a PRIMARY KEY CLUSTERED, ya que la clave primaria debe ser el índice clúster de la tabla.",
    ),
    "PK_NOMBRE_INVALIDO": (
        "claves primarias con nombre fuera del estándar",
        "Renombrar cada una como n + nombre de la tabla + Id, como se sugiere.",
    ),
    "PK_SIN_IDENTITY": (
        "claves primarias que no son autoincrementales",
        "Definir cada una como identidad (INT IDENTITY(1,1) NOT NULL).",
    ),
    "PK_NO_NUMERICA": (
        "claves primarias que no son numéricas",
        "De preferencia usar un tipo numérico (INT o BIGINT) en cada una, ya que ocupa menos y se busca "
        "más rápido.",
    ),
    # --- De las columnas -------------------------------------------------------
    "COLUMNA_PREFIJO_TIPO_INVALIDO": (
        "columnas con un prefijo que no corresponde a su tipo de dato",
        "Renombrar cada columna con el prefijo de su tipo, como se sugiere en cada una, ya que el "
        "prefijo indica qué dato guarda la columna.",
    ),
    "COLUMNA_NOMBRE_NO_PASCALCASE": (
        "columnas con nombre fuera del estándar",
        "Renombrar cada columna según la nomenclatura (como se sugiere, cuando hay sugerencia): prefijo del "
        "tipo en minúscula y cada palabra con mayúscula inicial, sin guiones bajos, ya que es la "
        "nomenclatura del manual.",
    ),
    "COLUMNA_NOMBRE_CON_SIGLA": (
        "columnas cuyo nombre contiene siglas",
        "Se recomienda validar el significado de cada sigla y, de ser posible, reemplazarla por palabras "
        "descriptivas (ej.: nMetaTasaPromPonderada), ya que las siglas dificultan identificar qué información "
        "almacena cada columna.",
    ),
    "COLUMNA_FECHA_COMO_TEXTO": (
        "columnas que almacenan fechas, pero están definidas como texto",
        "Se recomienda evaluar su cambio a DATE.",
    ),
    "COLUMNA_NOMBRE_MAL_ESCRITO": (
        "columnas cuyo nombre podría estar mal escrito",
        "Se recomienda corregir cada nombre como se sugiere antes de crear las tablas, ya que después cambiar el "
        "nombre de una columna obliga a modificar todos los objetos que la usan.",
    ),
    "COLUMNA_NOMBRE_CON_NUMERO": (
        "columnas con números en el nombre",
        "Renombrar cada columna, evitando el uso de números y utilizando un nombre descriptivo que permita "
        "identificar claramente su finalidad.",
    ),
    "COLUMNA_VARBINARY_PROHIBIDA": (
        "columnas que permiten guardar documentos directamente en la base de datos (VARBINARY o IMAGE)",
        "Se recomienda evaluar alternativas externas para el almacenamiento de documentos, considerando que la base "
        "de datos está destinada principalmente al manejo de datos transaccionales.",
    ),
    "COLUMNA_TIPO_LEGACY": (
        "columnas con tipos de dato legacy",
        "Reemplazar cada tipo por su equivalente actual (TEXT → VARCHAR(MAX), NTEXT → NVARCHAR(MAX), "
        "REAL → DECIMAL), ya que los tipos legacy dejarán de estar soportados en SQL Server.",
    ),
    "COLUMNA_TIPO_APROXIMADO": (
        "columnas de tipo FLOAT",
        "Emplear DECIMAL(p, s) en cada una, ya que FLOAT guarda valores aproximados y montos, tasas y "
        "cantidades deben guardarse con valores exactos.",
    ),
    "COLUMNA_SIN_COLLATE": (
        "columnas de texto sin COLLATE",
        "Añadir COLLATE SQL_Latin1_General_CP1_CI_AS después del tipo de cada una, ya que solo las "
        "tablas de DBCMAICA pueden omitirlo.",
    ),
    "COLLATE_EN_TIPO_NO_TEXTO": (
        "columnas que no son de texto con COLLATE",
        "Retirar el COLLATE de esas columnas, ya que solo aplica a columnas de texto (CHAR o VARCHAR).",
    ),
    "COLUMNA_SIN_NOT_NULL_NI_DEFAULT": (
        "columnas que aceptan valores nulos",
        "Definir cada columna como NOT NULL o asignarle un valor por defecto (DEFAULT), ya que una "
        "tabla nueva no debe almacenar valores nulos.",
    ),
    "COLUMNA_VARCHAR_MAX": (
        "tablas con columnas definidas como (N)VARCHAR(MAX)",
        "Se recomienda establecer una longitud específica para cada columna (por ejemplo, VARCHAR(500)), de acuerdo "
        "con la cantidad de texto que se espera almacenar. Utilizar VARCHAR(MAX) solo cuando sea necesario guardar "
        "textos muy extensos, como JSON, XML o HTML.",
    ),
    "COLUMNA_NOT_NULL_SIN_DEFAULT_EN_ALTER": (
        "columnas nuevas NOT NULL sin valor por defecto",
        "Agregue un DEFAULT a cada una o defínalas como NULL, ya que el ALTER TABLE fallará si la tabla ya "
        "tiene registros: SQL Server necesita un valor para las filas existentes.",
    ),
    "COLUMNA_NULL_EN_ALTER": (
        "columnas nuevas que aceptan valores nulos",
        "Se recomienda evaluar un valor por defecto (DEFAULT) para cada una; no es obligatorio, ya que "
        "la tabla ya tiene registros.",
    ),
}


def _sentencias_de_tabla(texto: str) -> List[str]:
    """
    Cada CREATE/ALTER TABLE del script por separado. Lo demás se reemplaza por
    espacios para conservar las posiciones (y así las líneas de los hallazgos).
    Un ALTER TABLE de la misma tabla que se acaba de crear va junto a su CREATE.
    """
    inicios = list(re.finditer(rf"\b(CREATE|ALTER)\s+TABLE\s+((?:{_IDENTIFICADOR}\s*\.\s*){{0,2}}{_IDENTIFICADOR})", texto, re.IGNORECASE))
    if len(inicios) <= 1:
        return [texto]
    grupos: List[List[Tuple[int, int]]] = []
    nombre_anterior = None
    for indice, inicio in enumerate(inicios):
        fin = inicios[indice + 1].start() if indice + 1 < len(inicios) else len(texto)
        nombre = inicio.group(2).split(".")[-1].strip("[] ").upper()
        if inicio.group(1).upper() == "ALTER" and grupos and nombre == nombre_anterior:
            grupos[-1].append((inicio.start(), fin))
            continue
        grupos.append([(inicio.start(), fin)])
        nombre_anterior = nombre
    sentencias = []
    for tramos in grupos:
        visible = [False] * len(texto)
        for ini, fin in tramos:
            visible[ini:fin] = [True] * (fin - ini)
        sentencias.append("".join(c if visible[i] or c == "\n" else " " for i, c in enumerate(texto)))
    return sentencias


def _es_id_con_el_nombre_de_la_tabla(columna: str, tabla: str) -> bool:
    """nCE_ProyectosInmobiliarios_ValorObraId en la tabla CE_PROYECTOSINMOBILIARIOS_VALOROBRA: el prefijo, el nombre
    de la tabla tal como existe (sin importar mayúsculas) e «Id»."""
    nombre = re.fullmatch(r"[a-z](.+)Id", columna.strip("[]"))
    return bool(nombre) and nombre.group(1).lower() == tabla.strip("[]").lower()


def verificar_tabla(texto_sql: str, es_dbcmaica: bool = False) -> List[Hallazgo]:
    """
    Valida cada CREATE TABLE o ALTER TABLE del script según el manual de nomenclatura.
    Con una sola tabla, las reglas repetidas se juntan como siempre. Con varias, cada regla se
    reporta una sola vez para todo el script, indicando la tabla de cada caso.
    """
    # «;;» (usuaria, 29 nov.): sobre el script tal como se pegó, para que las líneas coincidan.
    repetido = punto_y_coma_repetido(texto_sql, REGLAS_TABLAS[REGLA_PUNTO_Y_COMA].severidad)
    # Una tabla creada dos veces se avisa una vez y se revisa solo su primera copia.
    texto_sql, repetidas = quitar_creaciones_repetidas(texto_sql, "tabla")
    duplicada = hallazgo_repetidos(
        repetidas, "tabla", "TABLA_DUPLICADA", REGLAS_TABLAS["TABLA_DUPLICADA"].severidad,
        OrigenAnalisis.REGLAS_ESTATICAS,
    )
    sentencias = _sentencias_de_tabla(_sin_comentarios(texto_sql))
    hallazgos: List[Hallazgo] = []
    for sentencia in sentencias:
        hallazgos += _verificar_una_tabla(sentencia, es_dbcmaica)
    if len(sentencias) > 1:
        hallazgos = _agrupar_entre_tablas(hallazgos)
        hallazgos += _tipos_distintos_con_historico(texto_sql, sentencias)
    else:
        hallazgos = agrupar(hallazgos, _PLANTILLAS_AGRUPADAS)
    return ([duplicada] if duplicada else []) + hallazgos + ([repetido] if repetido else [])


# --- Tabla y su histórico en el mismo script (usuaria, 7 dic., dbo.IncidentesBCRP / dbo.IncidentesBCRPHist) ----------
# «si es su hist y la tabla física está allí en el mismo script debería mantener el mismo dato». cCodigoEntidad
# VARCHAR(4) en la tabla y VARCHAR(5) en el histórico: un código de 5 entra en uno y en el otro el INSERT falla
# (error 2628, probado en SQLEXPRESS). Solo la tabla con su histórico (mismo nombre + Hist, Historico, Log…): dos
# tablas cualesquiera pueden tener columnas del mismo nombre con otro propósito.
_SUFIJO_HISTORICO = re.compile(r"^(?P<base>.+?)_?(?:Hist|Historico|Historial|Log|Bitacora|Auditoria|Audit|Aud)$", re.IGNORECASE)


def _tipo_normalizado(definicion: str) -> str:
    """VARCHAR(06) = VARCHAR(6), DECIMAL(018,02) = DECIMAL(18,2) (usuaria, 17 nov.)."""
    return re.sub(r"\d+", lambda numero: str(int(numero.group())), re.sub(r"\s+", "", _tipo_completo(definicion)))


def _tipos_distintos_con_historico(texto: str, sentencias: List[str]) -> List[Hallazgo]:
    tablas = []  # (nombre para mostrar, nombre sin esquema, {columna: (nombre, tipo, posición)})
    for sentencia in sentencias:
        _, esquema, tabla = extraer_objeto_tabla(sentencia)
        if not tabla:
            continue
        columnas = {}
        for columna in extraer_columnas_nuevas(sentencia):
            columnas.setdefault(columna.nombre.lower(), (columna.nombre, _tipo_normalizado(columna.definicion),
                                                         columna.posicion))
        tablas.append((f"{esquema}.{tabla}" if esquema else tabla, tabla.lower(), columnas))
    por_nombre = {sin_esquema: (mostrar, columnas) for mostrar, sin_esquema, columnas in tablas}
    grupos, primera = [], None
    for historico, sin_esquema, columnas_hist in tablas:
        sufijo = _SUFIJO_HISTORICO.match(sin_esquema)
        if not sufijo or sufijo.group("base").lower() not in por_nombre:
            continue
        principal, columnas_tabla = por_nombre[sufijo.group("base").lower()]
        for clave, (nombre, tipo_tabla, posicion_tabla) in columnas_tabla.items():
            if clave not in columnas_hist or columnas_hist[clave][1] == tipo_tabla:
                continue
            _, tipo_hist, posicion_hist = columnas_hist[clave]
            lineas = [_numero_linea(texto, posicion_tabla), _numero_linea(texto, posicion_hist)]
            primera = primera if primera is not None else posicion_hist
            grupos.append({
                "nombre": nombre, "tipo": "Columna", "lineas": lineas, "etiquetas": [tipo_tabla, tipo_hist],
                "detalle": [{"tipo": tipo_tabla, "tablas": [principal], "lineas": [lineas[0]]},
                            {"tipo": tipo_hist, "tablas": [historico], "lineas": [lineas[1]]}],
            })
    if not grupos:
        return []
    vinetas = "; ".join(f"'{g['nombre']}': {g['detalle'][0]['tipo']} en {g['detalle'][0]['tablas'][0]} y "
                        f"{g['detalle'][1]['tipo']} en {g['detalle'][1]['tablas'][0]}" for g in grupos)
    sujeto = ("Se identificaron las siguientes columnas" if len(grupos) > 1
              else "Se identificó la siguiente columna")
    hallazgo = _hallazgo(
        texto, primera, "TIPO_DISTINTO_CON_HISTORICO",
        f"{sujeto} con distinto tipo de dato o tamaño entre la tabla y su histórico: {vinetas}. Se recomienda usar "
        f"el mismo tipo y tamaño en ambas tablas, ya que el histórico guarda los mismos datos y un valor que entra en "
        f"una puede fallar o cortarse al guardarse en la otra.",
    )
    hallazgo.grupos = grupos  # en pantalla, tabla «Nombre columna | Desglose de tipos» (como en las temporales)
    hallazgo.lineas = [n for grupo in grupos for n in grupo["lineas"]]
    return [hallazgo]


# Reglas de la tabla (no de una columna): su elemento ya nombra la tabla.
_REGLAS_DE_TABLA = {
    "CREATE_SIN_PARENTESIS", "TABLA_SIN_ESQUEMA", "TABLA_NOMBRE_NO_PASCALCASE", "TABLA_CON_PALABRA_OMITIBLE",
    "TABLA_NOMBRE_CON_SIGLA", "TABLA_NOMBRE_MUY_LARGO", "TABLA_NOMBRE_MAL_ESCRITO",
    "PK_FALTANTE", "PK_COMPUESTA", "PK_NO_CLUSTER",
}


# Desde cuántos casos una regla de columnas se muestra en tabla (como CASOS_EN_VINETAS de agrupar_casos: más de 3).
_CASOS_EN_VINETAS = 3
# Reglas con su propio texto entre tablas (no pasan a tabla).
_CON_REDACCION_PROPIA = {"COLUMNA_PREFIJO_TIPO_INVALIDO", "TABLA_NOMBRE_NO_PASCALCASE", "COLUMNA_NOMBRE_CON_SIGLA"}
# Título de la segunda columna de la tabla, si no es «Columnas».
_TITULO_DE_LA_TABLA = {"PK_NOMBRE_INVALIDO": "Nombre actual → sugerido"}


def _etiqueta_de_la_tabla(hallazgo: Hallazgo) -> str:
    """Lo que va en la cajita: la columna (o «actual → sugerido»), sin la tabla, que ya es la fila."""
    elemento = getattr(hallazgo, "elemento", None) or getattr(hallazgo, "columna", None) or hallazgo.mensaje
    return re.sub(r"\s*\([^()]*\)$", "", elemento).strip()


_NUMEROS_EN_LETRAS = {
    2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete", 8: "ocho", 9: "nueve", 10: "diez",
}
# Para «…datos de tipo texto y no numéricos».
_DATO_EN_PLURAL = {"c": "de texto", "n": "numéricos", "b": "de tipo bit", "d": "de fecha u hora"}
_DATO_EN_SINGULAR = {"c": "texto", "n": "numérico", "b": "bit", "d": "fecha u hora"}


def _enumerar(nombres: List[str]) -> str:
    """«A», «A y B», «A, B y C»."""
    return nombres[0] if len(nombres) == 1 else f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def _mensaje_prefijo_entre_tablas(grupo: List[Hallazgo]) -> Optional[str]:
    """
    Prefijo de columna inválido en varias tablas (redacción de la usuaria):
    «Se identificaron dos columnas cuyo prefijo no corresponde al tipo de dato definido:
    Tabla : Cambiar x por y; … Corregir los nombres de ambas columnas, utilizando
    el prefijo c en lugar de n, ya que corresponden a datos de tipo texto y no numéricos.»
    """
    cambios = [getattr(h, "cambio", None) for h in grupo]
    if not all(cambio and cambio[1] for cambio in cambios):
        return None
    total = len(grupo)
    cantidad = _NUMEROS_EN_LETRAS.get(total, str(total))
    # La misma columna con el mismo cambio en varias tablas se dice una vez, con todas sus tablas.
    por_cambio: Dict[tuple, List[str]] = {}
    for h in grupo:
        por_cambio.setdefault((h.cambio[0], h.cambio[1]), []).append(h.tabla)
    casos = [
        f"{tablas[0]} : Cambiar {actual} por {nuevo}" if len(tablas) == 1
        # Texto de la usuaria.
        else f"Cambiar {actual} por {nuevo} en las tablas {_enumerar(tablas)}"
        for (actual, nuevo), tablas in por_cambio.items()
    ]
    cuales = "ambas columnas" if total == 2 else f"las {cantidad} columnas"
    pares = {(c[2], c[3]) for c in cambios}
    if len(pares) == 1:
        actual, nuevo = pares.pop()
        motivo = f"ya que corresponden a datos de tipo {_DATO_EN_SINGULAR[nuevo]}"
        if actual in _DATO_EN_PLURAL:
            motivo += f" y no {_DATO_EN_PLURAL[actual]}"
        recomendacion = (f"Corregir los nombres de {cuales}, utilizando el prefijo {nuevo} "
                         f"en lugar de {actual}, {motivo}.")
    else:
        recomendacion = (f"Corregir los nombres de {cuales}, utilizando el prefijo de su tipo de "
                         f"dato como se indica en cada una, ya que el prefijo indica qué dato guarda la columna.")
    return (f"Se identificaron {cantidad} columnas cuyo prefijo no corresponde al tipo de dato definido: "
            f"{'; '.join(casos)}. {recomendacion}")


def _mensaje_pascal_case_entre_tablas(grupo: List[Hallazgo]) -> str:
    """
    Tablas fuera de PascalCase en varias tablas, en el estilo del texto de la usuaria:
    «Se identificaron dos tablas que no cumplen con el estándar de nomenclatura PascalCase establecido
    en el manual: Tabla : Ajustar el nombre a X; … Ajustar el nombre de ambas tablas conforme a la
    nomenclatura PascalCase, como se sugiere en cada una.»
    """
    total = len(grupo)
    cantidad = _NUMEROS_EN_LETRAS.get(total, str(total))
    casos = [
        f"{h.tabla} : Ajustar el nombre a {h.sugerido}" if getattr(h, "sugerido", None)
        else f"{h.tabla} : Ajustar el nombre a PascalCase (cada palabra con mayúscula inicial)"
        for h in grupo
    ]
    cuales = "ambas tablas" if total == 2 else f"las {cantidad} tablas"
    return (f"Se identificaron {cantidad} tablas que no cumplen con el estándar de nomenclatura PascalCase "
            f"establecido en el manual: {'; '.join(casos)}. Ajustar el nombre de {cuales} conforme a la "
            f"nomenclatura PascalCase, como se sugiere en cada una.")


def _agrupar_entre_tablas(hallazgos: List[Hallazgo]) -> List[Hallazgo]:
    """
    Script con varias tablas: una observación por regla. Si la regla aparece varias veces se listan
    todos los casos con su tabla y línea, y el «qué hacer» va en plural; si aparece una sola vez,
    el mensaje dice de qué tabla es.
    """
    grupos = {}
    for hallazgo in hallazgos:
        grupos.setdefault(hallazgo.regla, []).append(hallazgo)

    resultado: List[Hallazgo] = []
    for regla, grupo in grupos.items():
        if len(grupo) == 1:
            hallazgo = grupo[0]
            tabla = getattr(hallazgo, "tabla", "")
            nombre_corto = tabla.split(".")[-1]
            if tabla and nombre_corto not in hallazgo.mensaje:
                hallazgo.mensaje = f"En la tabla {tabla}, {hallazgo.mensaje[0].lower()}{hallazgo.mensaje[1:]}"
            resultado.append(hallazgo)
            continue

        grupo = sorted(grupo, key=lambda h: h.linea)
        numeros = sorted({h.linea for h in grupo})
        # Las líneas van en el encabezado de la observación: los casos solo dicen su tabla.
        mensaje = (
            _mensaje_prefijo_entre_tablas(grupo) if regla == "COLUMNA_PREFIJO_TIPO_INVALIDO"
            else _mensaje_pascal_case_entre_tablas(grupo) if regla == "TABLA_NOMBRE_NO_PASCALCASE"
            else None
        )
        if mensaje is None:
            if regla in _REGLAS_DE_TABLA:
                casos = [h.elemento for h in grupo]
            elif regla == "COLUMNA_NOMBRE_CON_SIGLA":
                # La tabla se nombra una sola vez, con sus columnas al costado y las siglas al final.
                por_tabla = {}
                for h in grupo:
                    por_tabla.setdefault(h.tabla, []).append(h)
                casos = []
                for tabla, de_la_tabla in por_tabla.items():
                    siglas = list(dict.fromkeys(s for h in de_la_tabla for s in h.siglas))
                    columnas = ", ".join(h.columna for h in de_la_tabla)
                    casos.append(f"{tabla} : {columnas} ({_texto_siglas(siglas, articulo=False)})")
            else:
                # La misma columna con el mismo error en varias tablas se dice una vez, con todas sus tablas.
                por_columna: Dict[str, List[str]] = {}
                for h in grupo:
                    tablas = por_columna.setdefault(h.elemento, [])
                    if h.tabla not in tablas:
                        tablas.append(h.tabla)
                casos = [f"{elemento} ({_enumerar(tablas)})" for elemento, tablas in por_columna.items()]
            sustantivo, accion = _PLANTILLAS_AGRUPADAS[regla]
            cantidad = _NUMEROS_EN_LETRAS.get(len(grupo), str(len(grupo)))
            mensaje = f"Se identificaron {cantidad} {sustantivo}: {'; '.join(casos)}. {accion}"
        resumido = Hallazgo(
            linea=numeros[0],
            origen=grupo[0].origen,
            severidad=grupo[0].severidad,
            regla=regla,
            mensaje=mensaje,
        )
        resumido.lineas = numeros
        # Más de 3 casos de una regla de columnas, sin redacción propia: la pantalla los muestra en tabla
        # (Tabla | Columnas, cada columna en su cajita y «+N más»), como en Procedimientos (usuaria, 25 nov.).
        if (len(grupo) > _CASOS_EN_VINETAS and regla not in _REGLAS_DE_TABLA and regla not in _CON_REDACCION_PROPIA
                and all(getattr(h, "tabla", None) for h in grupo)):
            por_tabla: Dict[str, List[Hallazgo]] = {}
            for h in grupo:
                por_tabla.setdefault(h.tabla, []).append(h)
            resumido.grupos = [{
                "nombre": tabla,
                "tipo": "Tabla",
                "tituloDetalle": _TITULO_DE_LA_TABLA.get(regla, "Columnas"),
                "enCajitas": True,
                "lineas": [h.linea for h in de_la_tabla],
                "etiquetas": list(dict.fromkeys(_etiqueta_de_la_tabla(h) for h in de_la_tabla)),
            } for tabla, de_la_tabla in por_tabla.items()]
        # Siglas por validar de todo el grupo («Aprobar siglas» en la pantalla).
        siglas = list(dict.fromkeys(s for h in grupo for s in (getattr(h, "siglas", None) or [])))
        if siglas:
            resumido.siglas = siglas
            resumido.uso_siglas = uso_de_siglas(grupo)
        resultado.append(resumido)
    return resultado


_TIPO_MAX = re.compile(r"^\s*(N?VARCHAR)\s*\(\s*MAX\s*\)", re.IGNORECASE)


def _validar_varchar_max(
    texto: str, columnas: List[ColumnaNueva], referencia: str, es_create: bool,
) -> List[Hallazgo]:
    """Columnas nuevas (N)VARCHAR(MAX): validar si pueden tener una longitud definida. Una sola observación
    por tabla (texto de la usuaria, 11 nov.). No se marcan las que por su nombre guardan JSON, XML o HTML."""
    casos = []
    for columna in columnas:
        tipo = _TIPO_MAX.match(columna.definicion)
        if not tipo:
            continue
        nombre = columna.nombre
        if prefijo_json(nombre) or nombre_de_html(nombre) or re.search(r"json|xml|html", nombre, re.IGNORECASE):
            continue
        casos.append((columna, f"{tipo.group(1).upper()}(MAX)"))
    if not casos:
        return []
    tipos = {tipo for _, tipo in casos}
    tipo = tipos.pop() if len(tipos) == 1 else "(N)VARCHAR(MAX)"
    ejemplo = casos[0][1].replace("MAX", "500")
    reservado = "VARCHAR(MAX)" if tipo == "(N)VARCHAR(MAX)" else tipo
    nombres = [columna.nombre for columna, _ in casos]
    # Texto de la usuaria (11 nov.); en plural cuando son varias columnas.
    if len(casos) == 1:
        mensaje = (f"Se identificó que la columna {nombres[0]} de la tabla {referencia} está definida como {tipo}. "
                   f"Se recomienda establecer una longitud específica para la columna (por ejemplo, {ejemplo}), de "
                   f"acuerdo con la cantidad de texto que se espera almacenar. Utilizar {reservado} solo cuando sea "
                   f"necesario guardar textos muy extensos, como JSON, XML o HTML.")
    else:
        mensaje = (f"Se identificó que las columnas {_enumerar(nombres)} de la tabla {referencia} están definidas "
                   f"como {tipo}. Se recomienda establecer una longitud específica para cada columna (por ejemplo, "
                   f"{ejemplo}), de acuerdo con la cantidad de texto que se espera almacenar. Utilizar {reservado} "
                   f"solo cuando sea necesario guardar textos muy extensos, como JSON, XML o HTML.")
    hallazgo = _hallazgo(texto, casos[0][0].posicion, "COLUMNA_VARCHAR_MAX", mensaje)
    # Con varias tablas en el script se juntan en una sola observación: «cDetalle (dbo.A); cObs (dbo.B)».
    hallazgo.elemento = _enumerar(nombres)
    lineas = sorted({_numero_linea(texto, columna.posicion) for columna, _ in casos})
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return [hallazgo]


def _verificar_una_tabla(texto_sql: str, es_dbcmaica: bool) -> List[Hallazgo]:
    """Valida un CREATE TABLE o ALTER TABLE según el manual de nomenclatura."""
    texto = _sin_comentarios(texto_sql)
    base, esquema, tabla = extraer_objeto_tabla(texto)
    tipo = extraer_tipo_sentencia(texto)
    if tabla is None or tipo == "DESCONOCIDO":
        return []

    referencia = f"{esquema}.{tabla}" if esquema else tabla
    pertenece_a_dbcmaica = es_dbcmaica or (base or "").upper() == "DBCMAICA"
    hallazgos: List[Hallazgo] = []

    if tipo == "CREATE":
        columnas = _columnas_create(texto)
        sin_parentesis = _create_sin_parentesis(texto)
        if sin_parentesis is not None:
            hallazgos.append(_hallazgo(
                texto, sin_parentesis, "CREATE_SIN_PARENTESIS",
                f"El CREATE TABLE de la tabla {referencia} no encierra sus columnas entre paréntesis. "
                f"Encerrar las columnas entre paréntesis, ya que sin ellos SQL Server no puede crear la "
                f"tabla (ej.: CREATE TABLE {referencia} ( ... );).",
            ))
        hallazgos += _validar_tabla(texto, esquema, tabla, referencia)
        hallazgos += _validar_clave_primaria(texto, tabla, referencia, columnas)
        hallazgos += _validar_varchar_max(texto, columnas, referencia, es_create=True)
        for columna in columnas:
            hallazgos += _validar_columna(texto, columna, referencia, pertenece_a_dbcmaica)
            # La PK y las columnas IDENTITY ya son NOT NULL implícitamente.
            implicita = re.search(r"\bPRIMARY\s+KEY\b|\bIDENTITY\b|^\s*AS\b", columna.definicion, re.IGNORECASE)
            if not implicita and not _tiene_not_null_o_default(columna.definicion):
                hallazgos.append(con_elemento(_hallazgo(
                    texto, columna.posicion, "COLUMNA_SIN_NOT_NULL_NI_DEFAULT",
                    f"La columna {columna.nombre} acepta valores nulos. Defínala como NOT NULL o "
                    f"asígnele un valor por defecto (DEFAULT).",
                ), columna.nombre))
    else:
        if not esquema:
            hallazgos.append(_hallazgo(
                texto, -1, "TABLA_SIN_ESQUEMA",
                f"Se identificó que la tabla {tabla} no tiene declarado un esquema. Se recomienda añadir el "
                f"esquema; si es dbo, definirlo explícitamente.",
            ))
        hallazgos += _validar_varchar_max(texto, _columnas_alter(texto), referencia, es_create=False)
        for columna in _columnas_alter(texto):
            de_columna = _validar_columna(texto, columna, referencia, pertenece_a_dbcmaica)
            if _es_id_con_el_nombre_de_la_tabla(columna.nombre, tabla):
                # La tabla ya existe con ese nombre: su Id lo repite tal cual, con sus guiones bajos (usuaria, 22 nov.:
                # nCE_ProyectosInmobiliarios_ValorObraId en CE_PROYECTOSINMOBILIARIOS_VALOROBRA).
                de_columna = [h for h in de_columna if h.regla != "COLUMNA_NOMBRE_NO_PASCALCASE"]
            hallazgos += de_columna
            definicion = columna.definicion
            # SQL Server permite NOT NULL sin DEFAULT en IDENTITY, TIMESTAMP/ROWVERSION y columnas calculadas.
            sin_default = not re.search(
                r"\bDEFAULT\b|\bIDENTITY\b|^\s*(?:AS|TIMESTAMP|ROWVERSION)\b", definicion, re.IGNORECASE
            )
            if re.search(r"\bNOT\s+NULL\b", definicion, re.IGNORECASE) and sin_default:
                # SQL Server no puede llenar la columna en las filas que ya existen: el ALTER falla.
                ejemplo = (
                    f"{columna.nombre} {_tipo_completo(definicion)} NOT NULL CONSTRAINT DF_{tabla}_{columna.nombre} "
                    f"DEFAULT ({_DEFAULT_POR_PREFIJO.get(_prefijo_esperado(definicion), '...')})"
                )
                hallazgos.append(con_elemento(_hallazgo(
                    texto, columna.posicion, "COLUMNA_NOT_NULL_SIN_DEFAULT_EN_ALTER",
                    f"La columna nueva {columna.nombre} se agrega como NOT NULL sin un valor por defecto, por lo "
                    f"que el ALTER TABLE fallará si la tabla ya tiene registros. Agregue un DEFAULT (ej.: "
                    f"{ejemplo}) o defínala como NULL, ya que SQL Server necesita un valor para las filas existentes.",
                ), columna.nombre))
            elif not _tiene_not_null_o_default(definicion):
                hallazgos.append(con_elemento(_hallazgo(
                    texto, columna.posicion, "COLUMNA_NULL_EN_ALTER",
                    f"La columna nueva {columna.nombre} acepta valores nulos. ¿Evaluó definir un valor por "
                    f"defecto (DEFAULT)? No es obligatorio: como la tabla ya tiene registros, no se exige "
                    f"NOT NULL.",
                ), columna.nombre))

    # Las reglas desactivadas en el catálogo no se reportan. Cada observación recuerda su tabla y,
    # si no nombra una columna, a la tabla como elemento (para juntarlas entre tablas).
    activos = [h for h in hallazgos if REGLAS_TABLAS[h.regla].activo]
    # La PK con nombre fuera del estándar ya tiene su observación (con el nombre correcto): no se
    # repite como «Nombre de columna fuera del estándar».
    pks_mal_nombradas = {
        h.elemento.split(" → ")[0] for h in activos if h.regla == "PK_NOMBRE_INVALIDO" and getattr(h, "elemento", None)
    }
    activos = [
        h for h in activos
        if not (h.regla == "COLUMNA_NOMBRE_NO_PASCALCASE"
                and (getattr(h, "elemento", "") or "").split(" → ")[0] in pks_mal_nombradas)
    ]
    for hallazgo in activos:
        hallazgo.tabla = referencia
        if not getattr(hallazgo, "elemento", None):
            hallazgo.elemento = referencia
    return activos
