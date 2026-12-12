# -*- coding: utf-8 -*-
"""Mensajes y severidad de lo que encuentra el revisor de ScriptDom (scriptdom_revisor.cs).

Cada tipo devuelve (qué se encontró, qué hacer), con el estilo de la usuaria: en crítico y alto la acción va
en infinitivo; en medio y bajo, «Se recomienda …, ya que …». Si hay varios casos del mismo tipo se juntan
en una sola observación con todas sus líneas.

Lo que hace fallar el script o da un resultado equivocado se comprobó en SQL Server (error al lado).
"""

import difflib
from collections import Counter
import re
from typing import Callable, Dict, List, Optional, Tuple

from app.modelos.hallazgo import Severidad

Partes = Tuple[str, str]

# Tipos de SQL Server, para reconocer uno mal escrito (VARCHR, DATTIME) sin confundirlo con un tipo propio.
_TIPOS_SQL = [
    "BIGINT", "BINARY", "BIT", "CHAR", "DATE", "DATETIME", "DATETIME2", "DATETIMEOFFSET", "DECIMAL", "FLOAT",
    "IMAGE", "INT", "MONEY", "NCHAR", "NTEXT", "NUMERIC", "NVARCHAR", "REAL", "SMALLDATETIME", "SMALLINT",
    "SMALLMONEY", "TEXT", "TIME", "TINYINT", "UNIQUEIDENTIFIER", "VARBINARY", "VARCHAR", "XML",
]
_TIPOS_VALIDOS = {"SYSNAME", "HIERARCHYID", "GEOGRAPHY", "GEOMETRY", "SQL_VARIANT", "TIMESTAMP", "ROWVERSION"}


def _cantidad(numero: int, singular: str, plural: str) -> str:
    return f"{numero} {singular if numero == 1 else plural}"


# --- 1 · Haría fallar el script (crítico) --------------------------------------------------------------
def _values_filas(h: Dict) -> Partes:
    esperados, valores = int(h["esperados"]), int(h["valores"])
    tabla = f" {h['tabla']}" if h.get("tabla") else ""
    return (f"Se identificó un INSERT INTO{tabla} cuya primera fila de VALUES envía "
            f"{_cantidad(esperados, 'valor', 'valores')}, pero otra fila envía {_cantidad(valores, 'valor', 'valores')}.",
            "Igualar la cantidad de valores en todas las filas, ya que SQL Server no ejecutará el INSERT (error 10709).")


def _insert(h: Dict) -> Partes:
    columnas, valores = int(h["columnas"]), int(h["valores"])
    es_select = h.get("origen") == "SELECT"
    if es_select:
        error = 121 if valores > columnas else 120
        envia = f"su SELECT devuelve {_cantidad(valores, 'columna', 'columnas')}"
    else:
        error = 110 if valores > columnas else 109
        envia = f"envía {_cantidad(valores, 'valor', 'valores')}"
    tabla = f" {h['tabla']}" if h.get("tabla") else ""
    return (f"Se identificó un INSERT INTO{tabla} que indica {_cantidad(columnas, 'columna', 'columnas')}, pero {envia}.",
            f"Igualar la cantidad de {'columnas del INSERT y del SELECT' if es_select else 'columnas y de valores'}, "
            f"ya que SQL Server no ejecutará el INSERT (error {error}).")


def _columna_repetida(h: Dict) -> Partes:
    return (f"Se identificó que la columna {h['columna']} se define dos veces en la tabla {h['tabla']}.",
            "Retirar la columna repetida, ya que SQL Server no podrá crear la tabla (error 2705).")


def _temporal_dos_veces(h: Dict) -> Partes:
    return (f"Se identificó que la tabla temporal {h['tabla']} se crea dos veces en el mismo bloque.",
            "Usar un nombre distinto para cada una, ya que SQL Server no permite crear dos veces la misma temporal "
            "en un procedimiento, aunque se elimine antes o esté en un IF / ELSE (error 2714).")


def _dos_pk(h: Dict) -> Partes:
    return (f"Se identificó que la tabla {h['tabla']} define {h['cantidad']} PRIMARY KEY.",
            "Dejar una sola, ya que una tabla solo puede tener una clave primaria y SQL Server no podrá crearla "
            "(error 8110).")


def _dos_identity(h: Dict) -> Partes:
    return (f"Se identificó que la tabla {h['tabla']} define {h['cantidad']} columnas IDENTITY.",
            "Dejar una sola, ya que una tabla solo puede tener una columna IDENTITY y SQL Server no podrá crearla "
            "(error 2744).")


def _alias(h: Dict) -> Partes:
    if h.get("esAlias"):
        return (f"Se identificó que el alias {h['nombre']} se usa dos veces en el mismo FROM.",
                "Usar un alias distinto para cada tabla, ya que SQL Server no ejecutará la consulta (error 1011).")
    return (f"Se identificó que {h['nombre']} aparece dos veces en el mismo FROM con el mismo nombre.",
            "Asignar un alias distinto a cada una, ya que SQL Server no ejecutará la consulta (error 1013).")


def _punto_y_coma(h: Dict) -> Partes:
    # Texto aprobado por la usuaria (9 nov.): la línea donde se escribe el «;» (donde termina la instrucción anterior) y
    # cómo queda («END;»); probado en SQL Server: el «;» dentro del bloque (ROLLBACK TRANSACTION;) no basta.
    instruccion = h["instruccion"]
    fin = h.get("fin", h["anterior"])
    termina = (h.get("termina") or "").strip()
    # Texto dictado por la usuaria (10 nov.) para el bloque END; sin la línea del THROW (la tarjeta ya la muestra).
    error = 319 if instruccion == "WITH" else 102
    if termina.upper() == "END":
        return (f"Se identificó la ausencia de «;» al finalizar el bloque END, antes de la instrucción {instruccion}.",
                f"Se recomienda agregar el punto y coma (;) al finalizar el bloque (END;), para evitar el error de "
                f"sintaxis {error} durante la ejecución del procedimiento.")
    # Otra instrucción (PRINT, SELECT, SET…): el mismo texto, con la línea donde termina (sin «(OFF;)» ni «(1;)»,
    # que no aclaran).
    return (f"Se identificó la ausencia de «;» al finalizar la instrucción anterior a {instruccion}.",
            f"Se recomienda agregar el punto y coma (;) al finalizar esa instrucción, para evitar el error de sintaxis "
            f"{error} durante la ejecución del procedimiento.")


def _throw_transaccion(h: Dict) -> Partes:
    return (f"Se identificó un THROW después de un {h['instruccion']} sin «;», por lo que SQL Server lo toma como el "
            f"nombre de la transacción.",
            # Probado en SQL Server (9 y 30 nov.): el procedimiento se crea y se ejecuta normal; solo cuando ocurre un
            # error, ROLLBACK busca una transacción llamada THROW (error 6401, la transacción queda abierta) o, si no
            # hay transacción, el error se pierde en silencio. COMMIT ignora el nombre, confirma y sigue sin error.
            # Medio, no crítico (usuaria, 30 nov.): no impide ejecutar el procedimiento.
            f"Se recomienda agregar «;» al final del {h['instruccion']}, ya que, si ocurre un error, "
            + ("este no se relanza: se pierde o se reemplaza por el error 6401 y la transacción puede quedar abierta."
               if h["instruccion"].startswith("ROLLBACK")
               else "este se pierde y el código continúa como si no hubiera fallado."))


def _throw_alias(h: Dict) -> Partes:
    return ("Se identificó un THROW justo después de un SELECT sin «;», por lo que SQL Server lo toma como el nombre "
            "de una columna del SELECT y el error nunca se relanza.",
            "Agregar «;» al final del SELECT, ya que, sin él, el error se pierde en silencio y el procedimiento "
            "continúa como si no hubiera fallado.")


def _no_declarada(h: Dict) -> Partes:
    return (f"Se identificó que la variable {h['variable']} se usa sin estar declarada (o antes de su DECLARE).",
            "Declararla con DECLARE antes de usarla, ya que SQL Server no ejecutará el código (error 137).")


def _dos_veces(h: Dict) -> Partes:
    return (f"Se identificó que {h['variable']} se declara dos veces.",
            "Dejar una sola declaración o usar otro nombre, ya que SQL Server no ejecutará el código (error 134).")


def _union(h: Dict) -> Partes:
    return (f"Se identificó un {h['operacion']} cuyo primer SELECT devuelve {_cantidad(int(h['primera']), 'columna', 'columnas')} "
            f"y el siguiente {_cantidad(int(h['segunda']), 'columna', 'columnas')}.",
            "Igualar la cantidad de columnas de cada SELECT, ya que SQL Server no ejecutará la consulta (error 205).")


def _tipo_desconocido(h: Dict) -> Optional[Partes]:
    tipo = str(h["tipoDato"]).upper()
    if tipo in _TIPOS_VALIDOS:
        return None
    parecido = difflib.get_close_matches(tipo, _TIPOS_SQL, n=1, cutoff=0.75)
    if not parecido:
        return None  # puede ser un tipo propio de la base
    return (f"Se identificó el tipo de dato {h['tipoDato']}, que SQL Server no reconoce (¿quiso decir {parecido[0]}?).",
            f"Corregir el nombre del tipo (ej.: {parecido[0]}), ya que SQL Server no ejecutará el código (error 2715).")


def _tamano(h: Dict) -> Partes:
    return (f"Se identificó el tipo {h['valor']}, fuera del tamaño permitido para {h['tipoDato']} ({h['limite']}).",
            f"Corregir el tamaño, ya que SQL Server no ejecutará el código (error {h['error']}).")


def _cte_columnas(h: Dict) -> Partes:
    return (f"Se identificó que la CTE {h['cte']} indica {_cantidad(int(h['columnas']), 'columna', 'columnas')}, pero su "
            f"consulta devuelve {_cantidad(int(h['consulta']), 'columna', 'columnas')}.",
            "Igualar la cantidad de columnas, ya que SQL Server no ejecutará la consulta (error 8159).")


def _cte_nombre(h: Dict) -> Partes:
    return (f"Se identificó que la CTE {h['cte']} se define dos veces en el mismo WITH.",
            "Usar un nombre distinto para cada CTE, ya que SQL Server no ejecutará la consulta (error 239).")


def _break(h: Dict) -> Partes:
    return (f"Se identificó un {h['instruccion']} fuera de un WHILE.",
            f"Retirarlo o ubicarlo dentro del WHILE, ya que {h['instruccion']} solo funciona dentro de un bucle y "
            f"SQL Server no ejecutará el código (error 135).")


def _goto(h: Dict) -> Partes:
    return (f"Se identificó un GOTO {h['etiqueta']}, pero la etiqueta {h['etiqueta']}: no existe en el bloque.",
            "Crear la etiqueta o corregir su nombre, ya que SQL Server no ejecutará el código (error 133).")


def _orden_subconsulta(h: Dict) -> Partes:
    return ("Se identificó un ORDER BY dentro de una subconsulta, tabla derivada, CTE o vista, sin TOP.",
            "Retirar el ORDER BY (o agregar TOP si se necesita), ya que ahí no ordena el resultado final y SQL Server "
            "no ejecutará la consulta (error 1033).")


def _agregado_where(h: Dict) -> Partes:
    return ("Se identificó una función de agregado (SUM, COUNT, MAX…) en el WHERE.",
            "Moverla a un HAVING o a una subconsulta, ya que SQL Server no la permite en el WHERE (error 147).")


# --- 2 · Errores silenciosos (alto) --------------------------------------------------------------------
def _varchar_sin_tamano(h: Dict) -> Partes:
    donde = "en un CAST o CONVERT" if h.get("contexto") == "conversion" else "al declarar"
    return (f"Se identificó {h['tipoDato']} sin tamaño {donde}, por lo que SQL Server lo toma como "
            f"{h['tipoDato']}({h['largo']}).",
            f"Indicar el tamaño (ej.: {h['tipoDato']}(100)), ya que, sin él, SQL Server corta el texto a "
            f"{_cantidad(int(h['largo']), 'carácter', 'caracteres')} sin avisar.")


# Formatos de fecha de CONVERT cuyo resultado nunca pasa de 30 caracteres, con su largo máximo. Medido en SQL Server
# (18 nov.) con DATETIME, DATETIME2(7), DATETIMEOFFSET(7), DATE, TIME(7) y SMALLDATETIME. Los demás (9, 13, 21, 25,
# 109, 113, 121, 130, 131) llegan a 34-37 con DATETIME2 o DATETIMEOFFSET y sí se cortan: siguen en VARCHAR_SIN_TAMANO.
# Los formatos 0-3 y 126 también sirven para números: tampoco se toman como fecha.
LARGO_POR_FORMATO_DE_FECHA = {
    4: 8, 5: 8, 6: 9, 7: 10, 8: 15, 10: 8, 11: 8, 12: 6, 14: 23, 20: 26, 22: 27, 23: 10, 24: 15,
    100: 26, 101: 10, 102: 10, 103: 10, 104: 10, 105: 10, 106: 11, 107: 12, 108: 15, 110: 10, 111: 10, 112: 8,
    114: 23, 120: 26, 127: 28,
}


def es_formato_de_fecha_corto(estilo) -> bool:
    try:
        return int(estilo) in LARGO_POR_FORMATO_DE_FECHA
    except (TypeError, ValueError):
        return False


def _varchar_sin_tamano_fecha(h: Dict) -> Partes:
    # Texto de la usuaria (18 nov.).
    estilo = int(h["estilo"])
    return (f"Se identificó un caso de CONVERT({h['tipoDato']}, ..., {estilo}) sin especificar el tamaño del tipo de dato.",
            f"Se recomienda especificar el tamaño de {h['tipoDato']} según el formato de fecha utilizado, por ejemplo, "
            f"{h['tipoDato']}({LARGO_POR_FORMATO_DE_FECHA[estilo]}) para el formato {estilo}, a fin de definir "
            f"explícitamente la longitud del resultado.")


def mensaje_varchar_sin_tamano_fecha(hechos: List[Dict]) -> str:
    """Todos los casos en una frase, sin repetir cada uno (usuaria, 18 nov.: «no redundar»)."""
    if len(hechos) == 1:
        return " ".join(_varchar_sin_tamano_fecha(hechos[0]))
    formas = list(dict.fromkeys(f"CONVERT({h['tipoDato']}, ..., {int(h['estilo'])})" for h in hechos))
    formas_texto = formas[0] if len(formas) == 1 else f"{', '.join(formas[:-1])} y {formas[-1]}"
    return (f"Se identificaron {len(hechos)} casos de {formas_texto} sin especificar el tamaño del tipo de dato. "
            f"{_varchar_sin_tamano_fecha(hechos[0])[1]}")


# Largo máximo de cada entero convertido a texto, con el signo (usuaria, 23 nov.): nunca pasa de 30, no se corta.
LARGO_POR_ENTERO = {"TINYINT": 3, "SMALLINT": 6, "INT": 11, "BIGINT": 20}


def _varchar_sin_tamano_entero(h: Dict) -> Partes:
    largo = LARGO_POR_ENTERO.get(h["tipoConvertido"], 20)
    return (f"Se identificó la conversión de {h['convertido']} ({h['tipoConvertido']}) a {h['tipoDato']} sin "
            f"especificar el tamaño.",
            f"Se recomienda especificar el tamaño, por ejemplo, {h['tipoDato']}({largo}), a fin de definir "
            f"explícitamente la longitud del resultado.")


def mensaje_varchar_sin_tamano_entero(hechos: List[Dict]) -> str:
    """Todos los casos en una frase, como las fechas (sin repetir cada uno)."""
    if len(hechos) == 1:
        return " ".join(_varchar_sin_tamano_entero(hechos[0]))
    casos = list(dict.fromkeys(f"{h['convertido']} ({h['tipoConvertido']})" for h in hechos))
    texto = casos[0] if len(casos) == 1 else f"{', '.join(casos[:-1])} y {casos[-1]}"
    largo = max(LARGO_POR_ENTERO.get(h["tipoConvertido"], 20) for h in hechos)
    return (f"Se identificaron {len(hechos)} conversiones de números enteros a {hechos[0]['tipoDato']} sin especificar "
            f"el tamaño: {texto}. Se recomienda especificar el tamaño, por ejemplo, {hechos[0]['tipoDato']}({largo}), "
            f"a fin de definir explícitamente la longitud del resultado.")


def _con_null(h: Dict) -> Partes:
    return (f"Se identificó la comparación {h['comparacion']}, que nunca es verdadera.",
            f"Usar {'IS NOT NULL' if h.get('negada') else 'IS NULL'}, ya que en SQL Server una comparación con NULL "
            f"usando = o <> no devuelve verdadero ni falso.")


def _isnull_trunca(h: Dict) -> Partes:
    return (f"Se identificó ISNULL({h['variable']}, '{h['texto']}'), donde {h['variable']} admite "
            f"{_cantidad(int(h['largo']), 'carácter', 'caracteres')}, por lo que devuelve '{h['queda']}'.",
            "Usar COALESCE o ampliar el tamaño de la variable, ya que ISNULL corta el texto al tamaño de la primera "
            "expresión sin avisar.")


# Texto unido a un número y dato que se corta en una variable más chica (usuaria, 7 dic.): seguro → se afirma;
# lo que depende del contenido real → «Se recomienda validar».
def _texto_mas_numero(h: Dict) -> Partes:
    return (f"Se identificó que se une un texto con un valor numérico sin convertirlo ({h['texto']} + {h['numero']}).",
            "Se recomienda convertir el valor numérico con CAST(… AS VARCHAR(n)) o usar CONCAT, ya que SQL Server "
            "intenta convertir el texto a número y la sentencia falla al ejecutarse.")


def _texto_mas_numero_validar(h: Dict) -> Partes:
    return (f"Se identificó que se une la variable de texto {h['texto']} con un valor numérico sin convertirlo "
            f"({h['numero']}).",
            "Se recomienda validar el contenido de la variable y convertir el valor numérico con CAST(… AS VARCHAR(n)) "
            "o usar CONCAT, ya que si la variable no contiene solo números la sentencia falla al ejecutarse, y si los "
            "contiene SQL Server los suma en lugar de unirlos.")


def _dato_cortado(h: Dict) -> Partes:
    if _COLUMNA_DE_VARIABLE_TABLA.match(h["origen"]):
        # Columna de una temporal o variable tabla: texto de la usuaria (11 dic.); puede ser la temporal la que sobra.
        return (f"Se identificó que {h['origen']}, declarada como {h['tipoOrigen']}, se asigna a la variable "
                f"{h['variable']}, declarada como {h['tipoVariable']}.",
                f"Se recomienda validar el tamaño real del dato y mantener ambos con la misma longitud, ya que, si supera "
                f"{'el' if int(h['largo']) == 1 else 'los'} {_cantidad(int(h['largo']), 'carácter', 'caracteres')}, se "
                f"truncará y se perderá información.")
    return (f"Se identificó que {h['origen']} ({h['tipoOrigen']}) se guarda en {h['variable']}, declarada como "
            f"{h['tipoVariable']}.",
            f"Se recomienda validar que el dato no supere los {h['largo']} caracteres o declarar la variable con el "
            f"mismo tamaño que el dato de origen, ya que si lo supera SQL Server lo corta sin mostrar error y se "
            f"pierde información.")


# «Dato que se corta en una variable más chica» con varios casos: en tabla, no en el párrafo (usuaria, 7 dic.).
DATO_CORTADO_EN_TABLA_DESDE = 2
_COLUMNA_DE_VARIABLE_TABLA = re.compile(r"^la columna (\S+) de ([@#]\S+)$")
_VALOR_DEL_XML = re.compile(r"^el valor '(.*)' del XML$")


def _origen_corto(origen: str) -> str:
    """Nombre del dato de origen para la tabla: «@CATALOGOS.nConsEquivalente», «XML '@g'», «cCorreoElec»."""
    columna = _COLUMNA_DE_VARIABLE_TABLA.match(origen)
    if columna:
        return f"{columna.group(2)}.{columna.group(1)}"
    xml = _VALOR_DEL_XML.match(origen)
    if xml:
        return f"XML '{xml.group(1)}'"
    return "XML" if origen == "el valor del XML" else origen


def grupos_dato_cortado(hechos: List[Dict]) -> Optional[List[Dict]]:
    """Desde DATO_CORTADO_EN_TABLA_DESDE casos: una fila por caso (Dato de origen | Se guarda en | Tamaño).
    `nombre` es lo que dice la barra de «Ver en el código» («Dato 1 de 3: origen → variable»): uno por caso, aunque
    el mismo origen se guarde en varias variables."""
    unicos = list({(int(h["linea"]), h["origen"], h["variable"]): h for h in hechos}.values())
    if len(unicos) < DATO_CORTADO_EN_TABLA_DESDE:
        return None
    unicos.sort(key=lambda h: int(h["linea"]))
    return [{"nombre": f"{_origen_corto(h['origen'])} → {h['variable']}", "tipo": "Dato",
             "origen": _origen_corto(h["origen"]), "variable": h["variable"], "tipoOrigen": h["tipoOrigen"],
             "tipoVariable": h["tipoVariable"], "lineas": [int(h["linea"])]} for h in unicos]


def _texto_largo(h: Dict) -> Partes:
    return (f"Se identificó que a {h['variable']}, de {_cantidad(int(h['largo']), 'carácter', 'caracteres')}, se le "
            f"asigna '{h['texto']}', por lo que queda '{h['queda']}'.",
            "Ampliar el tamaño de la variable, ya que SQL Server corta el texto sin avisar.")


def _varias_filas(h: Dict) -> Partes:
    return (f"Se identificó SELECT {h['variable']} = … FROM sin WHERE, TOP ni agregado.",
            f"Se recomienda filtrar a una sola fila (WHERE por la clave o TOP 1 con ORDER BY), ya que si la tabla "
            f"tiene varias filas {h['variable']} queda con el valor de cualquiera de ellas.")


def _not_in(h: Dict) -> Partes:
    # Texto de la usuaria (18 nov.), con la columna en lugar de «(SELECT ...)», que no se entendía (usuaria, 22 nov.).
    return (f"Se identificó el uso de NOT IN sobre {h['expresion']} para excluir registros mediante una subconsulta.",
            "Se recomienda evaluar su reemplazo por NOT EXISTS, ya que si la subconsulta devuelve valores NULL, la "
            "comparación con NOT IN puede generar resultados inesperados.")


def _top(h: Dict) -> Partes:
    return (f"Se identificó un {h['top']} sin ORDER BY.",
            "Se recomienda validar si la consulta puede devolver más de una fila y, de ser así, agregar un ORDER BY "
            "para garantizar qué fila se obtiene, ya que SQL Server no asegura un orden específico si no se indica "
            "explícitamente.")


def _between(h: Dict) -> Partes:
    return (f"Se identificó {h['expresion']} BETWEEN … AND {h['hasta']}, donde {h['expresion']} guarda fecha y hora.",
            f"Usar {h['expresion']} >= fecha inicial AND {h['expresion']} < día siguiente a la fecha final, ya que "
            f"BETWEEN deja fuera todo el último día después de las 00:00.")


def _between_validar(h: Dict) -> Partes:
    """Tabla física: no se sabe si la columna guarda hora (usuaria, 10 dic., PRB10 PA_BienesAsegurados_Sel_Bienes)."""
    return (f"Se identificó un BETWEEN sobre la fecha {h['expresion']} con un límite sin hora ({h['hasta']}).",
            "Se recomienda validar si la columna guarda hora y, de ser así, usar >= fecha inicial y < día siguiente a la "
            "final, ya que se perderían los registros del último día.")


def _rowcount(h: Dict) -> Partes:
    return (f"Se identificó que {h['variable']} se lee justo después de otra instrucción y no después del INSERT, "
            f"UPDATE o DELETE.",
            f"Guardar {h['variable']} en una variable inmediatamente después de la instrucción que interesa, ya que "
            f"cada instrucción, incluso un SET, lo reemplaza.")


def _identity(h: Dict) -> Partes:
    return ("Se identificó el uso de @@IDENTITY.",
            "Se recomienda usar SCOPE_IDENTITY(), ya que @@IDENTITY puede devolver el id generado por un trigger en "
            "otra tabla.")


_VALOR_INICIAL = {"varchar": "''", "nvarchar": "N''", "char": "''", "nchar": "N''", "bit": "0", "date": "GETDATE()",
                  "datetime": "GETDATE()", "datetime2": "GETDATE()", "smalldatetime": "GETDATE()"}


def _sin_valor(h: Dict) -> Partes:
    familia = str(h.get("familia") or "").lower()
    inicial = _VALOR_INICIAL.get(familia, "0")
    return (f"Se identificó que {h['variable']} se lee antes de recibir un valor, por lo que vale NULL.",
            f"Se recomienda asignarle un valor inicial (ej.: SET {h['variable']} = {inicial}) o confirmar que el NULL "
            f"es intencional, ya que una operación con NULL (+ 1, concatenación, comparación) también da NULL.")


def _output_sin_valor(h: Dict) -> Partes:
    return (f"Se identificó que el parámetro OUTPUT {h['variable']} nunca recibe un valor.",
            "Asignarle el valor que debe devolver, ya que el procedimiento siempre lo devolverá en NULL.")


def _division(h: Dict) -> Partes:
    return (f"Se identificó la división {h['expresion']} sin proteger el divisor.",
            f"Se recomienda usar NULLIF({h['divisor']}, 0), ya que si el divisor es 0 el procedimiento falla con "
            f"error de división entre cero.")


def _rollback(h: Dict) -> Partes:
    return ("Se identificó un ROLLBACK en el CATCH sin validar que haya una transacción abierta.",
            "Usar IF @@TRANCOUNT > 0 ROLLBACK, ya que si el error ocurrió antes del BEGIN TRAN el ROLLBACK falla "
            "(error 3903) y oculta el error original.")


def _trancount_mayor_a_1(h: Dict) -> Partes:
    """Probado en su SQLEXPRESS (1 dic., PA_INSERCTSSUELDOS): sin ROLLBACK la transacción queda abierta, el error real
    se pierde (quien llama recibe el 266) y la variable de retorno queda en NULL."""
    return (f"Se identificó que el CATCH valida IF {h['condicion']} antes del ROLLBACK, pero el procedimiento abre "
            f"una sola transacción, por lo que la condición nunca se cumple.",
            "Se recomienda usar IF @@TRANCOUNT > 0, ya que, si ocurre un error, no se hace el ROLLBACK: la transacción "
            "queda abierta, los cambios sin deshacer y el error real se pierde (quien llama recibe el error 266).")


def _drop_temporal_inexistente(h: Dict) -> Partes:
    """Usuaria, 2 dic.: «DROP TABLE IF EXISTS #TmpRegistros» cuando la temporal es #TmpRegistro (le falta/sobra la s)."""
    # Sin IF EXISTS ni IF OBJECT_ID, el DROP de una tabla que no existe falla (error 3701, probado en su SQLEXPRESS).
    # Texto de la usuaria (2 dic.) cuando hay una temporal con un nombre casi igual (#TmpRegistros → #TmpRegistro).
    if h.get("parecida"):
        return (f"Se identificó que se intenta eliminar la tabla temporal {h['tabla']}, pero esta no se crea ni se "
                f"utiliza dentro del procedimiento; la tabla utilizada es {h['parecida']}.",
                f"Se recomienda corregir el nombre a {h['parecida']}, ya que el DROP TABLE intenta eliminar una tabla "
                f"temporal que no corresponde a la utilizada en el procedimiento.")
    # Sin un nombre parecido, con el mismo estilo; sin IF EXISTS ni IF OBJECT_ID falla (error 3701, probado).
    falla = " y, como no valida que exista, falla con el error 3701" if h.get("sin_validar") else ""
    return (f"Se identificó que se intenta eliminar la tabla temporal {h['tabla']}, pero esta no se crea ni se utiliza "
            f"dentro del procedimiento.",
            f"Se recomienda validar el nombre de la tabla temporal o retirar el DROP TABLE, ya que intenta eliminar una "
            f"tabla temporal que no se utiliza en el procedimiento{falla}.")


def mensaje_drop_temporal_inexistente(hechos: List[Dict]) -> str:
    """Una o varias temporales en un solo mensaje, con el estilo del texto de la usuaria (2 dic.)."""
    unicos = list({h["tabla"].lower(): h for h in hechos}.values())
    if len(unicos) == 1:
        return " ".join(_drop_temporal_inexistente(unicos[0]))
    tablas = [h["tabla"] for h in unicos]
    lista = ", ".join(tablas[:-1]) + " y " + tablas[-1]
    falla = (" y, como no se valida que existan, fallan con el error 3701"
             if all(h.get("sin_validar") for h in unicos) else "")
    return (f"Se identificó que se intenta eliminar las tablas temporales {lista}, pero estas no se crean ni se "
            f"utilizan dentro del procedimiento. Se recomienda validar sus nombres o retirar esos DROP TABLE, ya que "
            f"intentan eliminar tablas temporales que no se utilizan en el procedimiento{falla}.")


def _que_hacer_pista_sin_with(pistas: List[str]) -> str:
    """Texto de la usuaria (1 dic.). Casi siempre es NOLOCK; si hay otra pista (ROWLOCK…) se nombra la que corresponde."""
    pista = pistas[0] if len(pistas) == 1 else "NOLOCK"
    return (f"Se recomienda utilizar WITH ({pista}) en lugar de ({pista}), ya que esta última sintaxis está obsoleta y "
            f"podría dejar de ser compatible en futuras versiones de SQL Server.")


def mensaje_pista_sin_with(hechos: List[Dict]) -> str:
    """
    «Uso de NOLOCK sin WITH» (texto de la usuaria, 1 dic.). Hasta 3 tablas, en el párrafo («A, B y C»); desde 4, una
    tabla por cajita en la pantalla («A; B; C; D», CAJITAS_DESDE de PanelHallazgos).
    """
    tablas = list(dict.fromkeys(h["tabla"] for h in hechos))
    pistas = list(dict.fromkeys(h["pista"] for h in hechos))
    if len(pistas) == 1:
        lista = tablas
        uso = f"({pistas[0]})"
    else:  # pistas distintas: cada tabla con la suya
        lista = list(dict.fromkeys(f"{h['tabla']} ({h['pista']})" for h in hechos))
        uso = "una pista"
    que_hacer = _que_hacer_pista_sin_with(pistas)
    if len(lista) == 1:
        return f"Se identificó una tabla que utiliza {uso} sin la palabra clave WITH: {lista[0]}. {que_hacer}"
    enumerado = "; ".join(lista) if len(lista) > 3 else (", ".join(lista[:-1]) + " y " + lista[-1])
    return (f"Se identificaron {len(lista)} tablas que utilizan {uso} sin la palabra clave WITH: {enumerado}. "
            f"{que_hacer}")


def _pista_sin_with(h: Dict) -> Partes:
    return (f"Se identificó una tabla que utiliza ({h['pista']}) sin la palabra clave WITH: {h['tabla']}.",
            _que_hacer_pista_sin_with([h["pista"]]))


def _transaccion_sin_try(h: Dict) -> Partes:
    return ("Se identificó un BEGIN TRANSACTION fuera de un BEGIN TRY y sin SET XACT_ABORT ON.",
            "Ubicar la transacción dentro de BEGIN TRY … BEGIN CATCH con su ROLLBACK, ya que si una instrucción "
            "falla la transacción puede quedar abierta y bloquear las tablas.")


def _como_lista(cosas) -> List[str]:
    if not cosas:
        return []
    return [str(cosas)] if isinstance(cosas, str) else [str(c) for c in cosas]


def _lista(cosas) -> str:
    cosas = _como_lista(cosas)
    return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]


def _funcion_con_transaccion(h: Dict) -> Partes:
    # Probado en el SQL Server de la usuaria (29 nov.): error 443 aunque la transacción tenga COMMIT y ROLLBACK.
    return (f"Se identificó {_lista(h.get('instrucciones'))} dentro de la función.",
            "Retirarlo de la función, ya que SQL Server no permite transacciones ni TRY…CATCH en una función "
            "(error 443) y no la deja crear; si necesita cambiar datos, usar un procedimiento.")


def _funcion_con_temporal(h: Dict) -> Partes:
    # Probado en el SQL Server de la usuaria (29 nov.): error 2772.
    tablas = _como_lista(h.get("tablas"))
    que = f"la tabla temporal {tablas[0]}" if len(tablas) == 1 else f"las tablas temporales {_lista(tablas)}"
    return (f"Se identificó {que} dentro de la función.",
            "Usar una variable de tabla (@tabla) en lugar de la temporal, ya que SQL Server no permite tablas "
            "temporales en una función (error 2772) y no la deja crear.")


def _inalcanzable(h: Dict) -> Partes:
    return ("Se identificó código después de un RETURN.",
            "Se recomienda retirarlo o revisar la lógica, ya que ese código nunca se ejecuta.")


# --- 3 · Rendimiento -----------------------------------------------------------------------------------
def _apply(h: Dict) -> Partes:
    return (f"Se identificaron {h['cantidad']} subconsultas a {h['tabla']} con la misma condición en el SELECT.",
            f"Se recomienda evaluar unirlas en un {h['apply']}, ya que la tabla se leería una sola vez por fila en "
            f"lugar de {h['cantidad']} (ej.: {h['ejemplo']}).")


_SUGERENCIA_FUNCION = {
    "YEAR": "comparar con un rango de fechas (ej.: dFecha >= '20260101' AND dFecha < '20270101')",
    "MONTH": "comparar con un rango de fechas",
    "DAY": "comparar con un rango de fechas",
    "DATEPART": "comparar con un rango de fechas",
    "EOMONTH": "comparar con un rango de fechas",
    "ISNULL": "comparar la columna directamente (ej.: cCodigo = 'X'), ya que un NULL tampoco sería igual al valor",
    "UPPER": "comparar la columna directamente, ya que el COLLATE de la empresa no distingue mayúsculas",
    "LOWER": "comparar la columna directamente, ya que el COLLATE de la empresa no distingue mayúsculas",
    "RTRIM": "comparar la columna directamente, ya que el = ya ignora los espacios del final",
}


_FUNCIONES_DE_FECHA = {"YEAR", "MONTH", "DAY", "DATEPART", "EOMONTH", "FECHA_TEXTO"}

# Fecha convertida a texto en el filtro (usuaria, 11 dic.): el rango que da las mismas filas, según lo que se compara.
_RANGO_DE_FECHAS = {
    "dia": "{c} >= @dFecha AND {c} < DATEADD(DAY, 1, @dFecha)",
    "mes": "{c} >= @dInicioMes AND {c} < DATEADD(MONTH, 1, @dInicioMes)",
    "anio": "{c} >= @dInicioAnio AND {c} < DATEADD(YEAR, 1, @dInicioAnio)",
    "": "{c} >= @dDesde AND {c} < @dHasta",
}


def _rango_de_fechas(hechos: List[Dict]) -> Optional[Partes]:
    """Filtros que pasan la fecha a texto: se filtra por un rango de fechas, con el ejemplo de la primera columna."""
    if not all(h.get("funcion") == "FECHA_TEXTO" for h in hechos):
        return None
    veces = Counter(h["expresion"] for h in hechos)
    expresiones = [f"{e} ({n} veces)" if n > 1 else e for e, n in veces.items()]
    if len(hechos) == 1:
        problema = f"Se identificó un filtro que convierte la fecha {hechos[0]['columna']} a texto: {hechos[0]['expresion']}."
    else:
        problema = f"Se identificaron {len(hechos)} filtros que convierten la fecha a texto: {_enumerar(expresiones)}."
    ejemplo = _RANGO_DE_FECHAS.get(hechos[0].get("grano") or "", _RANGO_DE_FECHAS[""]).format(c=hechos[0]["columna"])
    return problema, (f"Se recomienda filtrar por un rango de fechas (ej.: {ejemplo}), ya que una función sobre la "
                      f"columna impide que SQL Server use su índice para buscar.")


def _funcion_columna(h: Dict) -> Partes:
    return partes_funcion_columna([h])


def partes_funcion_columna(hechos: List[Dict]) -> Partes:
    """«Filtro que no aprovecha el índice» (usuaria, 18 nov.: entendible, sin redundar y sin exagerar). No se afirma que
    recorra toda la tabla: si otra condición ya busca por un índice (cPersCod = @c), la función no cuesta; Genesis no
    conoce los índices. Cada expresión una vez, con «(2 veces)» si se repite."""
    rango = _rango_de_fechas(hechos)
    if rango:
        return rango
    veces = Counter(h["expresion"] for h in hechos)
    expresiones = [f"{e} ({n} veces)" if n > 1 else e for e, n in veces.items()]
    funciones = {h["funcion"] for h in hechos}
    ejemplos = {h.get("ejemplo") or None for h in hechos}  # ISNULL: la condición reescrita
    motivo = "ya que una función sobre la columna impide que SQL Server use su índice para buscar."
    if len(hechos) == 1:
        h = hechos[0]
        problema = f"Se identificó un filtro que aplica una función sobre la columna {h['columna']}: {h['expresion']}."
        general = "dejar la columna sin función en el filtro y aplicar el cálculo al otro lado de la comparación"
    else:
        problema = (f"Se identificaron {len(hechos)} filtros que aplican una función sobre la columna: "
                    f"{_enumerar(expresiones)}.")
        general = "dejar las columnas sin función en los filtros y aplicar el cálculo al otro lado de la comparación"
    # Un ejemplo concreto solo si todos los casos son de la misma función (YEAR → rango de fechas, ISNULL → reescrita).
    if len(ejemplos) == 1 and None not in ejemplos:
        sugerencia = f"reescribir la condición sin la función (ej.: {ejemplos.pop()})"
    elif len(funciones) == 1 and next(iter(funciones)) in _SUGERENCIA_FUNCION:
        sugerencia = _SUGERENCIA_FUNCION[next(iter(funciones))]
    elif funciones <= _FUNCIONES_DE_FECHA:
        # MONTH y YEAR sobre la misma fecha (18 nov., PA real): las dos se resuelven con un rango de fechas.
        sugerencia = _SUGERENCIA_FUNCION["YEAR"]
    else:
        sugerencia = general
    if " ya que " in sugerencia:  # UPPER, RTRIM, ISNULL ya traen su motivo: se suma el del índice, sin repetir «ya que»
        return problema, f"Se recomienda {sugerencia} y la función impide que SQL Server use su índice para buscar."
    return problema, f"Se recomienda {sugerencia}, {motivo}"


def _like(h: Dict) -> Partes:
    return (f"Se identificó {h['columna']} LIKE '{h['patron']}', con el comodín al inicio.",
            "Se recomienda evaluar si la búsqueda puede hacerse con el comodín solo al final, ya que con el comodín al "
            "inicio no se aprovechan los índices y se recorre toda la tabla.")


def _count(h: Dict) -> Partes:
    return (f"Se identificó {h['comparacion']} para saber si hay registros.",
            f"Se recomienda usar {h['propuesta']} (SELECT 1 FROM …), ya que EXISTS se detiene en el primer registro "
            f"y COUNT(*) los cuenta todos.")


def _funcion_escalar(h: Dict) -> Partes:
    return (f"Se identificó la función {h['funcion']} dentro de {h.get('contexto', 'una consulta')}.",
            "Se recomienda evaluar reemplazarla por un JOIN o un APPLY, ya que una función escalar propia se ejecuta "
            "una vez por cada fila.")


def _conversion(h: Dict) -> Partes:
    return (f"Se identificó la comparación de la columna de texto {h['columna']} con {h['otro']} ({h['tipoDato']}).",
            "Se recomienda comparar con un valor del mismo tipo (ej.: entre comillas o como VARCHAR), ya que SQL "
            "Server convierte la columna en cada fila y no puede usar su índice.")


def _conversion_validar(h: Dict) -> Partes:
    """Solo el prefijo c dice que la columna (de una tabla física) es texto: se pide validar, no se afirma (22 nov.)."""
    # Sin la tabla (columna sin alias con varias tablas en el FROM) no hay consulta: no se la menciona.
    con_consulta = " con la consulta adjunta" if h.get("tabla") else ""
    return (f"Se identificó la comparación de {h['columna']} con {h['otro']} ({h['tipoDato']}).",
            f"Se recomienda validar el tipo de dato de la columna{con_consulta}: si es de texto, comparar con un valor "
            "del mismo tipo (ej.: entre comillas o como VARCHAR), ya que SQL Server convertiría la columna en cada "
            "fila y no podría usar su índice.")


def _or(h: Dict) -> Partes:
    return (f"Se identificó un OR entre las columnas {h['primera']} y {h['segunda']} en el WHERE.",
            "Se recomienda evaluar separarlo en dos consultas con UNION ALL, ya que un OR entre columnas distintas "
            "suele impedir el uso de los índices.")


def _union_sin_all(h: Dict) -> Partes:
    # Validar, no obligar (usuaria, 8 dic., PRB04): el UNION puede ser a propósito para quitar duplicados (p. ej. el
    # resultado va a una temporal con PRIMARY KEY). Texto aprobado por la usuaria.
    return ("Se identificó un UNION sin ALL.",
            "Se recomienda validar si se requiere quitar filas repetidas; de no ser así, usar UNION ALL, ya que "
            "UNION compara todo el resultado para eliminar duplicados y es más lento.")


def _union_en_suma(h: Dict) -> Partes:
    # El UNION alimenta un SUM: si dos filas son iguales (mismo monto, misma moneda) se cuenta una sola vez y el total
    # sale menor (usuaria, 9 dic., PRB06 pa_RiesgosAnexo15A/B, anexo regulatorio). Alto.
    return ("Se identificó un UNION sin ALL en una consulta cuyo resultado luego se suma (SUM).",
            "Se recomienda usar UNION ALL, ya que UNION elimina las filas repetidas y, si dos filas tienen los mismos "
            "valores (por ejemplo, el mismo monto en la misma moneda), una se pierde y el total sale menor.")


def _distinct(h: Dict) -> Partes:
    return ("Se identificó un SELECT DISTINCT con JOIN.",
            "Se recomienda revisar las condiciones del JOIN, ya que el DISTINCT puede estar ocultando filas repetidas "
            "por una condición incompleta y obliga a ordenar todo el resultado.")


def _join_sin_relacion(h: Dict) -> Partes:
    """Aprobado por la usuaria (10 dic., PRB10 PA_BienesServicios_Sel_BienesPorRubro), en severidad media."""
    return (f"Se identificó un JOIN con {h['tabla']} cuya condición no utiliza ninguna columna de esa tabla.",
            f"Se recomienda relacionarla por su campo en común (ej.: ON {h['alias']}.nCodigo = {h['otra']}.nCodigo), ya "
            f"que, de lo contrario, se cruza con todos sus registros y el resultado puede ser incorrecto.")


_LEFT_JOIN_SIN_USO = ("Se recomienda validar si es necesario y, si no lo es, retirarlo, ya que no aporta datos al "
                      "resultado y, si encuentra más de una fila por registro, repite las filas y los totales (SUM, "
                      "COUNT) salen mayores.")


def _left_join_sin_uso(h: Dict) -> Partes:
    """Aprobado por la usuaria (11 dic., PRB11 dbo.pa_RiesgosReporteCifrasBalance L263): que validen."""
    return (f"Se identificó un LEFT JOIN con {h['tabla']} cuyas columnas no se usan en la consulta.", _LEFT_JOIN_SIN_USO)


def _decimal_sin_decimales(h: Dict) -> Partes:
    """Aprobado por la usuaria (10 dic., PRB10 dbo.PA_Ins_MovBaja), en severidad media."""
    tipo = f" {h['tipoDato']}" if h.get("tipoDato") else ""
    return (f"Se identificó {h['frase']}{tipo} sin indicar sus decimales.",
            "Se recomienda definirlos (ej.: DECIMAL(18,2)), ya que, sin ellos, SQL Server redondea a entero "
            "(1250.75 se guarda como 1251).")


def _orden_insert(h: Dict) -> Partes:
    return partes_orden_insert([h])


def partes_orden_insert(hechos: List[Dict]) -> Partes:
    """Texto de la usuaria (18 nov.). Comprobado en SQL Server: sin IDENTITY el ORDER BY se ignora (mismo plan, sin
    ordenamiento); con IDENTITY se ordena y define la numeración. Por eso no se dice que «agrega trabajo» y, si el
    destino es una tabla física, se pide validar antes si tiene IDENTITY."""
    tablas = list(dict.fromkeys(h.get("tabla") or "" for h in hechos))
    nombradas = [t for t in tablas if t]
    fisicas = [t for t in nombradas if not t.startswith(("#", "@"))]
    # Temporal que no se crea en el script (la crea quien llama): no se sabe si tiene IDENTITY (22 nov.).
    sin_definir = list(dict.fromkeys(h["tabla"] for h in hechos
                                     if (h.get("tabla") or "").startswith(("#", "@")) and h.get("definida") is False))
    if len(hechos) == 1:
        donde = f" en la tabla {nombradas[0]}" if nombradas else ""
        problema = f"Se identificó un ORDER BY al insertar datos con SELECT{donde}."
    else:
        donde = (f" en la tabla {nombradas[0]}" if len(nombradas) == 1 else
                 f" en las tablas {_enumerar(nombradas)}" if nombradas else "")
        problema = f"Se identificaron {len(hechos)} casos de ORDER BY al insertar datos con SELECT{donde}."
    que_hacer = "Se recomienda retirar el ORDER BY, ya que la tabla no conserva ese orden al consultarla."
    if fisicas and not sin_definir:
        cual, tenga = ("la tabla física", "tenga") if len(fisicas) == 1 else ("las tablas físicas", "tengan")
        que_hacer += (f" En el caso de {cual}, validar previamente que no {tenga} una columna IDENTITY, ya que en ese "
                      "caso el ORDER BY define la numeración de los registros.")
    elif sin_definir:
        validar = [t for t in nombradas if t in fisicas or t in sin_definir]  # en el orden del texto
        cual, tenga = (f"la tabla {validar[0]}, cuya definición", "tenga") if len(validar) == 1 else \
            (f"las tablas {_enumerar(validar)}, cuya definición", "tengan")
        que_hacer += (f" En el caso de {cual} no está en el procedimiento, validar previamente que no {tenga} una "
                      "columna IDENTITY, ya que en ese caso el ORDER BY define la numeración de los registros.")
    return problema, que_hacer


# --- ISNULL sobre columnas: validar si la columna acepta NULL -----------------------------------------
def _de_la_columna(h: Dict) -> str:
    if h.get("temporal"):
        return (f"sobre la columna {h['columnaTemporal']} de {h['temporal']}, que se llena desde "
                f"{h['tabla']}.{h['columna']}")
    return f"sobre la columna {h['columna']} de {h['tabla']}"


# Desde cuántas tablas «ISNULL posiblemente innecesario» se muestra como tabla (Tabla | Columnas), igual que
# «COLLATE no especificado» (usuaria, 18 nov.). Mismo número en frontend/src/components/TablaColumnasSinCollate.jsx.
TABLAS_PARA_VER_EN_TABLA = 3


def _por_donde(h: Dict) -> str:
    """La temporal por la que llega la columna: «#M», «#R.nSaldoActual» si allí se llama distinto, o «» si es directa."""
    if not h.get("temporal"):
        return ""
    if str(h.get("columnaTemporal", "")).lower() == str(h["columna"]).lower():
        return h["temporal"]
    return f"{h['temporal']}.{h['columnaTemporal']}"


def _enumerar(elementos: List[str]) -> str:
    return elementos[0] if len(elementos) == 1 else f"{', '.join(elementos[:-1])} y {elementos[-1]}"


def _columnas_por_tabla(hechos: List[Dict]) -> List[Tuple[str, List[Tuple[str, str]], List[Dict]]]:
    """[(tabla física, [(columna, por dónde llega)] sin repetir, hechos de esa tabla)] en el orden en que aparecen."""
    tablas: Dict[str, Tuple[str, Dict[Tuple[str, str], None], List[Dict]]] = {}
    for h in hechos:
        tabla, columnas, suyos = tablas.setdefault(h["tabla"].lower(), (h["tabla"], {}, []))
        columnas[(h["columna"], _por_donde(h))] = None
        suyos.append(h)
    return [(tabla, list(columnas), suyos) for tabla, columnas, suyos in tablas.values()]


def _columnas_de_una_tabla(columnas: List[Tuple[str, str]], separador=_enumerar) -> str:
    """
    «nIdDescTrx, nMonto (a través de #M)»: cada columna una sola vez, y las que llegan por los mismos caminos juntas
    (usuaria, 30 nov.: «nCapVig, …, nCapVig (a través de #Det)» repetía columnas): «nCapVig y nCapJud (directamente
    y a través de #Det) y provision_real (a través de #Det.nProvisionReal)».
    """
    return separador([separador(nombres) + por for nombres, por in _grupos_por_camino(columnas)])


def _grupos_por_camino(columnas: List[Tuple[str, str]]) -> List[Tuple[List[str], str]]:
    """[(columnas, « (a través de #T)»)]: cada columna una sola vez, juntas las que llegan por los mismos caminos."""
    caminos_de: Dict[str, Tuple[str, List[str]]] = {}
    for columna, por in columnas:
        _, caminos = caminos_de.setdefault(columna.lower(), (columna, []))
        if por not in caminos:
            caminos.append(por)
    grupos: Dict[Tuple[str, ...], List[str]] = {}
    for nombre, caminos in caminos_de.values():
        grupos.setdefault(tuple(caminos), []).append(nombre)

    def por_donde(caminos: Tuple[str, ...]) -> str:
        temporales = [c for c in caminos if c]
        if not temporales:
            return ""
        return f" ({'directamente y ' if '' in caminos else ''}a través de {_enumerar(temporales)})"

    return [(nombres, por_donde(caminos)) for caminos, nombres in grupos.items()]


def _isnull_validar(h: Dict) -> Partes:
    return mensaje_isnull_validar_partes([h])


def mensaje_isnull_validar_partes(hechos: List[Dict]) -> Partes:
    """Texto de la usuaria (18 nov.): cada columna una sola vez, aunque el ISNULL se repita en varias líneas.
    Desde 3 tablas, «las siguientes columnas: tabla: columnas; …», que la pantalla muestra como tabla."""
    por_tabla = _columnas_por_tabla(hechos)
    varias = len(por_tabla) > 1 or len(por_tabla[0][1]) > 1
    que_hacer = ("Se recomienda validar si estas columnas permiten valores NULL. De no permitirlos, se puede retirar "
                 "el ISNULL, ya que no sería necesario." if varias else
                 "Se recomienda validar si esta columna permite valores NULL. De no permitirlos, se puede retirar el "
                 "ISNULL, ya que no sería necesario.")
    if len(por_tabla) >= TABLAS_PARA_VER_EN_TABLA:
        detalle = "; ".join(f"{tabla}: {_columnas_de_una_tabla(columnas, ', '.join)}" for tabla, columnas, _ in por_tabla)
        return f"Se identificó el uso de ISNULL en las siguientes columnas: {detalle}.", que_hacer
    # «NIDDESCTRX de DBO.MOVCAP (a través de #MovimientosBase)», «nSaldo y nMora de dbo.Credito»; si llegan por
    # caminos distintos, cada grupo de columnas con el suyo.
    partes = []
    for tabla, columnas, _ in por_tabla:
        grupos = _grupos_por_camino(columnas)
        if len(grupos) == 1:
            nombres, por = grupos[0]
            partes.append(f"{_enumerar(nombres)} de {tabla}{por}")
        else:
            partes.append(f"{_columnas_de_una_tabla(columnas)} de {tabla}")
    sujeto = "la columna" if not varias else "las columnas"
    return f"Se identificó el uso de ISNULL en {sujeto} {_enumerar(partes)}.", que_hacer


def grupos_isnull_validar(hechos: List[Dict]) -> Optional[List[Dict]]:
    """Desde 3 tablas: una fila por tabla (Tabla | Columnas) y sus líneas, para «Ver en el código»."""
    por_tabla = _columnas_por_tabla(hechos)
    if len(por_tabla) < TABLAS_PARA_VER_EN_TABLA:
        return None
    grupos = []
    for tabla, columnas, suyos in por_tabla:
        paradas = sorted({(int(h["linea"]), h["columna"]) for h in suyos})
        grupos.append({"nombre": tabla, "tipo": "Tabla", "lineas": [linea for linea, _ in paradas],
                       "etiquetas": [columna for _, columna in paradas],
                       "columnas": _columnas_de_una_tabla(columnas, ", ".join)})
    return grupos


def _isnull_condicion(h: Dict) -> Partes:
    reescrita = f" (si los acepta, se puede reescribir sin la función: {h['ejemplo']})" if h.get("ejemplo") else ""
    return (f"Se identificó {h['expresion']} en una condición, {_de_la_columna(h)}.",
            f"Se recomienda validar si la columna acepta valores nulos con la consulta adjunta, ya que, si no los "
            f"acepta, el ISNULL no es necesario y en una condición impide usar el índice{reescrita}.")


def _isnull_not_null(h: Dict) -> Partes:
    indice = " y en una condición impide usar el índice" if h.get("contexto") == "condicion" else ""
    return (f"Se identificó {h['expresion']} sobre la columna {h['columna']} de {h['tabla']}, que se define NOT "
            f"NULL.",
            f"Se recomienda retirar el ISNULL, ya que la columna no acepta valores nulos{indice}.")


def consulta_de_nulos(hechos: List[Dict]) -> Optional[str]:
    """
    Consulta lista para copiar: si cada columna acepta NULL, según la definición de su tabla física. Una sola
    consulta con todas las columnas; las tablas de otra base (DBCMACICA.dbo.T) se consultan en esa base.
    """
    return _consulta_de_columnas([(h["tabla"], h["columna"]) for h in hechos], "IS_NULLABLE",
                                 "IS_NULLABLE = NO: la columna no acepta NULL y el ISNULL no es necesario")


def consulta_de_tipos(hechos: List[Dict]) -> Optional[str]:
    """Consulta lista para copiar: el tipo real de cada columna comparada (22 nov.)."""
    return _consulta_de_columnas([(h["tabla"], h["nombreColumna"]) for h in hechos if h.get("tabla")],
                                 "DATA_TYPE, CHARACTER_MAXIMUM_LENGTH",
                                 "DATA_TYPE varchar, char, nvarchar o nchar: la columna es de texto y la comparación "
                                 "la convierte en cada fila")


def _consulta_de_columnas(pares: List[Tuple[str, str]], datos: str, comentario: str) -> Optional[str]:
    por_base: Dict[str, Dict[Tuple[str, str], List[str]]] = {}
    for tabla_completa, columna in pares:
        partes = [p.strip("[]") for p in str(tabla_completa).split(".")]
        base, esquema, tabla = ([""] * (3 - len(partes)) + partes)[-3:]
        columnas = por_base.setdefault(base, {}).setdefault((esquema, tabla), [])
        if columna not in columnas:
            columnas.append(columna)
    if not por_base:
        return None
    consultas = []
    for base, tablas in por_base.items():
        condiciones = []
        for (esquema, tabla), columnas in tablas.items():
            filtro = f"TABLE_SCHEMA = '{esquema}' AND " if esquema else ""
            lista = ", ".join(f"'{c}'" for c in columnas)
            condiciones.append(f"({filtro}TABLE_NAME = '{tabla}' AND COLUMN_NAME IN ({lista}))")
        origen = f"{base}.INFORMATION_SCHEMA.COLUMNS" if base else "INFORMATION_SCHEMA.COLUMNS"
        consultas.append(
            f"SELECT TABLE_CATALOG, TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, {datos}\nFROM {origen}\nWHERE "
            + "\n   OR ".join(condiciones)
        )
    return f"-- {comentario}\n" + "\nUNION ALL\n".join(consultas) + "\nORDER BY TABLE_NAME, COLUMN_NAME;"


# --- 4 · Seguridad (alto) ------------------------------------------------------------------------------
def _inyeccion(h: Dict) -> Partes:
    return (f"Se identificó SQL dinámico armado concatenando el parámetro {h['variable']}.",
            f"Usar sp_executesql con parámetros (ej.: … WHERE cCodigo = @p', N'@p VARCHAR(20)', @p = {h['variable']}), "
            f"ya que concatenar un parámetro permite la inyección de SQL.")


def _xp_cmdshell(h: Dict) -> Partes:
    return ("Se identificó el uso de xp_cmdshell.",
            "Retirarlo, ya que ejecuta comandos del sistema operativo desde la base de datos y es un riesgo de "
            "seguridad.")


def _credencial(h: Dict) -> Partes:
    return ("Se identificó un usuario o una contraseña escritos en el código.",
            "Retirarlos y usar la autenticación integrada o una credencial del servidor, ya que el código queda en "
            "repositorios y respaldos donde cualquiera puede leerlos.")


# --- 6 · Mantenibilidad (bajo) -------------------------------------------------------------------------
def _anidamiento(h: Dict) -> Partes:
    return partes_anidamiento([h])


def partes_anidamiento(hechos: List[Dict]) -> Partes:
    """Varios lugares: cuántos y hasta cuántos niveles, sin «N casos: …; …» (usuaria, 22 nov.)."""
    que_hacer = ("Se recomienda simplificar la lógica (condiciones combinadas, salidas tempranas con RETURN o "
                 "procedimientos separados), ya que tantos niveles dificultan leer y mantener el código.")
    if len(hechos) == 1:
        return f"Se identificaron {hechos[0]['niveles']} niveles de IF / WHILE uno dentro de otro.", que_hacer
    maximo = max(int(h["niveles"]) for h in hechos)
    return (f"Se identificaron {len(hechos)} lugares con IF / WHILE uno dentro de otro (hasta {maximo} niveles).",
            que_hacer)


def _bloque(h: Dict) -> Partes:
    return partes_bloque([h])


def partes_bloque(hechos: List[Dict]) -> Partes:
    """Varias instrucciones repetidas en una sola frase, sin el formato antiguo «N casos: …; …» (usuaria, 22 nov.,
    caso real FluGenSol_InsPropuesta_SP: 4 INSERT y 2 UPDATE repetidos). Las líneas van arriba, en la tarjeta."""
    if len(hechos) == 1:
        return (f"Se identificó la misma instrucción {hechos[0]['instruccion']} repetida en varias partes del código.",
                "Se recomienda escribirla una sola vez (en una tabla temporal, una CTE o un procedimiento), ya que "
                "repetida hay que corregirla en cada lugar.")
    por_tipo: Dict[str, int] = {}
    for h in hechos:
        por_tipo[h["instruccion"]] = por_tipo.get(h["instruccion"], 0) + 1
    if len(por_tipo) == 1:
        problema = (f"Se identificaron {len(hechos)} instrucciones {next(iter(por_tipo))} repetidas en varias partes "
                    "del código.")
    else:
        detalle = _enumerar([f"{n} {tipo}" for tipo, n in por_tipo.items()])
        problema = f"Se identificaron {len(hechos)} instrucciones repetidas en varias partes del código: {detalle}."
    return (problema, "Se recomienda escribir cada una una sola vez (en una tabla temporal, una CTE o un "
                      "procedimiento), ya que repetidas hay que corregirlas en cada lugar.")


def _parametro_sin_uso(h: Dict) -> Partes:
    # Texto de la usuaria (1 dic.): validar, no «retirar» de frente; la aplicación u otro PA puede enviarlo (EXEC).
    return (f"Se identificó un parámetro que no presenta uso dentro del procedimiento: {h['variable']}.",
            "Se recomienda validar si este parámetro es necesario, considerando que podría ser utilizado en las "
            "llamadas externas al procedimiento (EXEC), aunque no presente uso dentro de su lógica.")


def _case_sin_else(h: Dict) -> Partes:
    return ("Se identificó un CASE sin ELSE.",
            "Se recomienda agregar un ELSE, ya que si ningún WHEN se cumple el resultado es NULL.")


# tipo -> (severidad, mensaje)
MENSAJES: Dict[str, Tuple[Severidad, Callable[[Dict], Optional[Partes]]]] = {
    "INSERT_COLUMNAS_NO_COINCIDEN": (Severidad.CRITICO, _insert),
    "VALUES_FILAS_DISTINTAS": (Severidad.ALTO, _values_filas),  # alto, no crítico (usuaria, 9 dic.)
    "FUNCION_CON_TRANSACCION": (Severidad.CRITICO, _funcion_con_transaccion),
    "FUNCION_CON_TEMPORAL": (Severidad.CRITICO, _funcion_con_temporal),
    "COLUMNA_REPETIDA_EN_TABLA": (Severidad.CRITICO, _columna_repetida),
    "TEMPORAL_CREADA_DOS_VECES": (Severidad.CRITICO, _temporal_dos_veces),
    "DOS_PRIMARY_KEY": (Severidad.CRITICO, _dos_pk),
    "DOS_IDENTITY": (Severidad.CRITICO, _dos_identity),
    "ALIAS_REPETIDO_EN_FROM": (Severidad.CRITICO, _alias),
    "PUNTO_Y_COMA_FALTANTE": (Severidad.CRITICO, _punto_y_coma),
    "PUNTO_Y_COMA_ANTES_DE_WITH": (Severidad.CRITICO, _punto_y_coma),
    "THROW_TOMADO_COMO_ALIAS": (Severidad.CRITICO, _throw_alias),
    "THROW_TOMADO_COMO_TRANSACCION": (Severidad.MEDIO, _throw_transaccion),
    "VARIABLE_NO_DECLARADA": (Severidad.CRITICO, _no_declarada),
    "VARIABLE_DECLARADA_DOS_VECES": (Severidad.CRITICO, _dos_veces),
    "UNION_COLUMNAS_DISTINTAS": (Severidad.CRITICO, _union),
    "TIPO_DESCONOCIDO": (Severidad.CRITICO, _tipo_desconocido),
    "TAMANO_FUERA_DE_RANGO": (Severidad.CRITICO, _tamano),
    "CTE_COLUMNAS_DISTINTAS": (Severidad.CRITICO, _cte_columnas),
    "CTE_NOMBRE_REPETIDO": (Severidad.CRITICO, _cte_nombre),
    "BREAK_FUERA_DE_WHILE": (Severidad.CRITICO, _break),
    "GOTO_SIN_ETIQUETA": (Severidad.CRITICO, _goto),
    "ORDER_BY_EN_SUBCONSULTA": (Severidad.CRITICO, _orden_subconsulta),
    "AGREGADO_EN_WHERE": (Severidad.CRITICO, _agregado_where),
    "VARCHAR_SIN_TAMANO": (Severidad.ALTO, _varchar_sin_tamano),
    "VARCHAR_SIN_TAMANO_FECHA": (Severidad.BAJO, _varchar_sin_tamano_fecha),
    "VARCHAR_SIN_TAMANO_ENTERO": (Severidad.BAJO, _varchar_sin_tamano_entero),
    "COMPARACION_CON_NULL": (Severidad.ALTO, _con_null),
    "ISNULL_TRUNCA": (Severidad.ALTO, _isnull_trunca),
    "TEXTO_MAS_LARGO_QUE_VARIABLE": (Severidad.ALTO, _texto_largo),
    "TEXTO_MAS_NUMERO": (Severidad.CRITICO, _texto_mas_numero),
    "TEXTO_MAS_NUMERO_VALIDAR": (Severidad.ALTO, _texto_mas_numero_validar),
    "DATO_CORTADO_EN_VARIABLE": (Severidad.ALTO, _dato_cortado),
    "BETWEEN_FECHA_SIN_HORA": (Severidad.ALTO, _between),
    "BETWEEN_FECHA_VALIDAR": (Severidad.BAJO, _between_validar),  # bajo (usuaria, 11 dic.)
    "ROWCOUNT_DESPUES_DE_OTRA": (Severidad.ALTO, _rowcount),
    "PARAMETRO_OUTPUT_SIN_VALOR": (Severidad.ALTO, _output_sin_valor),
    "ROLLBACK_SIN_VALIDAR": (Severidad.ALTO, _rollback),
    "ROLLBACK_CON_TRANCOUNT_MAYOR_A_1": (Severidad.ALTO, _trancount_mayor_a_1),
    "PISTA_SIN_WITH": (Severidad.BAJO, _pista_sin_with),
    "DROP_TEMPORAL_INEXISTENTE": (Severidad.BAJO, _drop_temporal_inexistente),
    "TRANSACCION_SIN_TRY": (Severidad.ALTO, _transaccion_sin_try),
    "SQL_DINAMICO_CONCATENA_PARAMETRO": (Severidad.ALTO, _inyeccion),
    "XP_CMDSHELL": (Severidad.ALTO, _xp_cmdshell),
    "CREDENCIAL_EN_CODIGO": (Severidad.ALTO, _credencial),
    "ASIGNACION_VARIAS_FILAS": (Severidad.MEDIO, _varias_filas),
    "VARIABLE_SIN_VALOR": (Severidad.MEDIO, _sin_valor),
    "NOT_IN_SUBCONSULTA": (Severidad.MEDIO, _not_in),
    "TOP_SIN_ORDER_BY": (Severidad.MEDIO, _top),
    "USO_ARROBA_IDENTITY": (Severidad.MEDIO, _identity),
    "DIVISION_SIN_NULLIF": (Severidad.MEDIO, _division),
    "CODIGO_INALCANZABLE": (Severidad.MEDIO, _inalcanzable),
    "SUBCONSULTAS_A_APPLY": (Severidad.MEDIO, _apply),
    "FUNCION_SOBRE_COLUMNA": (Severidad.BAJO, _funcion_columna),  # depende de los índices (18 nov.)
    "COUNT_EN_LUGAR_DE_EXISTS": (Severidad.MEDIO, _count),
    "ISNULL_EN_CONDICION": (Severidad.MEDIO, _isnull_condicion),
    "ISNULL_EN_COLUMNA_NOT_NULL": (Severidad.MEDIO, _isnull_not_null),
    "ISNULL_VALIDAR_NULOS": (Severidad.BAJO, _isnull_validar),
    "FUNCION_ESCALAR_POR_FILA": (Severidad.MEDIO, _funcion_escalar),
    "CONVERSION_PREVISIBLE": (Severidad.MEDIO, _conversion),
    "CONVERSION_PREVISIBLE_VALIDAR": (Severidad.BAJO, _conversion_validar),
    "LIKE_COMODIN_INICIO": (Severidad.BAJO, _like),
    "OR_ENTRE_COLUMNAS": (Severidad.BAJO, _or),
    "UNION_SIN_ALL": (Severidad.BAJO, _union_sin_all),
    "UNION_EN_SUMA": (Severidad.ALTO, _union_en_suma),  # el total puede salir menor (usuaria, 9 dic.)
    "DECIMAL_SIN_DECIMALES": (Severidad.MEDIO, _decimal_sin_decimales),  # medio (usuaria, 10 dic.)
    "JOIN_SIN_RELACION": (Severidad.MEDIO, _join_sin_relacion),  # medio (usuaria, 10 dic.)
    "LEFT_JOIN_SIN_USO": (Severidad.BAJO, _left_join_sin_uso),  # bajo: es «validar» (usuaria, 11 dic.)
    "DISTINCT_CON_JOIN": (Severidad.BAJO, _distinct),
    "ORDER_BY_EN_INSERT": (Severidad.BAJO, _orden_insert),
    "ANIDAMIENTO_EXCESIVO": (Severidad.BAJO, _anidamiento),
    "BLOQUE_REPETIDO": (Severidad.BAJO, _bloque),
    "PARAMETRO_SIN_USO": (Severidad.BAJO, _parametro_sin_uso),
    "CASE_SIN_ELSE": (Severidad.BAJO, _case_sin_else),
    # «Procedimiento muy largo» se retiró: no es necesario (usuaria, 22 nov.). ScriptDom lo sigue informando, pero sin
    # mensaje no se muestra.
}


def partes_del_hecho(hecho: Dict) -> Optional[Partes]:
    entrada = MENSAJES.get(hecho.get("tipo"))
    return entrada[1](hecho) if entrada else None


def mensaje_hecho(hecho: Dict) -> Optional[str]:
    """Mensaje de un solo caso: «qué se encontró. Qué hacer.»."""
    partes = partes_del_hecho(hecho)
    return f"{partes[0]} {partes[1]}" if partes else None


def severidad(tipo: str) -> Severidad:
    return MENSAJES[tipo][0]


def mensaje_agrupado(hechos: List[Dict]) -> Optional[str]:
    """Varios casos del mismo tipo en una observación: cada caso y el «Qué hacer» una sola vez."""
    con_mensaje = [(h, p) for h, p in ((h, partes_del_hecho(h)) for h in hechos) if p]
    if not con_mensaje:
        return None
    if len(con_mensaje) == 1:
        return " ".join(con_mensaje[0][1])
    if con_mensaje[0][0].get("tipo") == "FUNCION_SOBRE_COLUMNA":
        return " ".join(partes_funcion_columna([h for h, _ in con_mensaje]))
    if con_mensaje[0][0].get("tipo") == "ORDER_BY_EN_INSERT":
        return " ".join(partes_orden_insert([h for h, _ in con_mensaje]))
    if con_mensaje[0][0].get("tipo") == "BLOQUE_REPETIDO":
        return " ".join(partes_bloque([h for h, _ in con_mensaje]))
    if con_mensaje[0][0].get("tipo") in ("FUNCION_CON_TRANSACCION", "FUNCION_CON_TEMPORAL"):
        # Varias funciones en el mismo script: una sola frase con todo lo que encontró (sin «N casos: …; …»).
        clave = "instrucciones" if con_mensaje[0][0]["tipo"] == "FUNCION_CON_TRANSACCION" else "tablas"
        juntas = list(dict.fromkeys(x for h, _ in con_mensaje for x in _como_lista(h.get(clave))))
        que, hacer = partes_del_hecho({"tipo": con_mensaje[0][0]["tipo"], clave: juntas})
        return f"{que.replace('dentro de la función', 'dentro de las funciones')} {hacer}"
    if con_mensaje[0][0].get("tipo") == "ANIDAMIENTO_EXCESIVO":
        return " ".join(partes_anidamiento([h for h, _ in con_mensaje]))
    # Sin redundar (usuaria, 18 nov., modelo «Se identificaron 2 casos de CASE sin ELSE.»): lo común se dice una vez
    # y las líneas van arriba, en la tarjeta (hallazgo.lineas), no en el texto.
    total = len(con_mensaje)
    que_hacer = con_mensaje[0][1][1]
    restos = list(dict.fromkeys(_sin_se_identifico(p[0]) for _, p in con_mensaje))
    if len(restos) == 1 and restos[0] is not None:
        return f"Se identificaron {total} {_casos_de(restos[0])}. {que_hacer}"
    # Lo distinto en medio de la frase (la variable, la columna…): la frase en plural y solo lo que cambia.
    tipo = con_mensaje[0][0].get("tipo")
    plural = _PLURALES.get(tipo)
    if plural:
        frase, elemento, mismo = plural
        # SQL Server no distingue mayúsculas ni espacios: «top 1» y «TOP 1» son lo mismo (22 nov.: salía «2 TOP sin
        # ORDER BY: top 1 y TOP 1» con 29 casos). Se muestra la primera forma escrita.
        veces: Dict[str, List] = {}
        formas: Dict[str, Dict[str, int]] = {}
        for h, _ in con_mensaje:
            texto = elemento(h)
            clave = re.sub(r"\s+", "", texto).lower()
            veces.setdefault(clave, [texto, 0])[1] += 1
            formas.setdefault(clave, {}).setdefault(texto, 0)
            formas[clave][texto] += 1
        for clave, valor in veces.items():  # se muestra la forma más escrita («TOP 1», no «top 1» si es la minoría)
            valor[0] = max(formas[clave].items(), key=lambda forma: (forma[1], forma[0].isupper()))[0]
        elementos = [texto for texto, _ in veces.values()]
        # En los tipos que cuentan apariciones (cada TOP, cada división), el número es el total de casos y la
        # repetición se dice con «(N veces)»; en los que cuentan cosas (variables, tablas), cada una una vez.
        por_caso = tipo in _CUENTA_CASOS
        cantidad = total if por_caso else len(elementos)
        if len(elementos) > 1 and (not mismo or len({str(h.get(mismo)) for h, _ in con_mensaje}) == 1):
            que_hacer = _QUE_HACER_EN_PLURAL.get(tipo, que_hacer)
            if tipo == "CONVERSION_PREVISIBLE_VALIDAR" and not all(h.get("tabla") for h, _ in con_mensaje):
                que_hacer = que_hacer.replace(" con la consulta adjunta", "")
            lista = [_con_veces(texto, n) if por_caso and n > 1 else texto for texto, n in veces.values()]
            return f"Se identificaron {cantidad} {frase}: {_enumerar(lista)}. {que_hacer}"
        if len(elementos) == 1 and not mismo:
            # Siempre lo mismo (29 TOP 1, 17 divisiones entre @nValFijo): la frase en plural con el total y el «Qué
            # hacer» del caso, que sirve para todos; nunca «N casos: …; …» (22 nov.).
            return f"Se identificaron {cantidad} {frase}: {elementos[0]}. {que_hacer}"
    if all(resto is not None for resto in restos):
        # Solo cambia el final (ORDER BY … a #A / a #B): «2 casos de ORDER BY … a #A y #B».
        comun, finales = _comun_al_inicio(restos)
        if comun:
            return f"Se identificaron {total} {_casos_de(comun)} {_enumerar(finales)}. {que_hacer}"
    # Otros casos distintos: una viñeta por caso, sin repetir «Se identificó».
    casos = list(dict.fromkeys(_mayuscula(_sin_se_identifico(p[0]) or p[0].rstrip(".")) for _, p in con_mensaje))
    return f"Se identificaron {total} casos: {'; '.join(casos)}. {que_hacer}"


# Observaciones que se repiten con algo distinto en medio (una variable, una columna): la frase en plural y la lista
# de lo que cambia (usuaria, 18 nov.: sin redundar). (frase, qué se lista de cada caso, dato que debe ser igual en
# todos para que el «Qué hacer» del primero sirva para todos, o None).
_PLURALES: Dict[str, Tuple[str, Callable[[Dict], str], Optional[str]]] = {
    "VARIABLE_NO_DECLARADA": ("variables que se usan sin estar declaradas (o antes de su DECLARE)",
                              lambda h: h["variable"], None),
    "PARAMETRO_SIN_USO": ("parámetros que no presentan uso dentro del procedimiento", lambda h: h["variable"], None),
    "PARAMETRO_OUTPUT_SIN_VALOR": ("parámetros OUTPUT que nunca reciben un valor", lambda h: h["variable"], None),
    # «usos de»: el número cuenta cada llamada, no las funciones distintas (22 nov.).
    "FUNCION_ESCALAR_POR_FILA": ("usos de funciones escalares dentro de una consulta", lambda h: h["funcion"], None),
    "TOP_SIN_ORDER_BY": ("TOP sin ORDER BY", lambda h: h["top"], None),
    "DECIMAL_SIN_DECIMALES": ("datos en DECIMAL o NUMERIC sin indicar sus decimales", lambda h: h["elemento"], None),
    "JOIN_SIN_RELACION": ("JOIN cuya condición no utiliza ninguna columna de la tabla unida", lambda h: h["tabla"], None),
    "LEFT_JOIN_SIN_USO": ("LEFT JOIN cuyas columnas no se usan en la consulta", lambda h: h["tabla"], None),
    "LIKE_COMODIN_INICIO": ("LIKE con el comodín al inicio", lambda h: f"{h['columna']} LIKE '{h['patron']}'", None),
    "OR_ENTRE_COLUMNAS": ("OR entre columnas en el WHERE", lambda h: f"{h['primera']} OR {h['segunda']}", None),
    "COLUMNA_REPETIDA_EN_TABLA": ("columnas que se definen dos veces", lambda h: f"{h['columna']} en {h['tabla']}", None),
    "TEMPORAL_CREADA_DOS_VECES": ("tablas temporales que se crean dos veces en el mismo bloque",
                                  lambda h: h["tabla"], None),
    # Con divisores distintos, el «Qué hacer» en plural (sin nombrar uno solo).
    "DIVISION_SIN_NULLIF": ("divisiones sin proteger el divisor", lambda h: h["divisor"], None),
    # Sin repetir la frase en cada caso (usuaria, 22 nov.: «que ni una regla muestre el mensaje antiguo»).
    "VARIABLE_SIN_VALOR": ("variables que se leen antes de recibir un valor, por lo que valen NULL",
                           lambda h: h["variable"], None),
    "ASIGNACION_VARIAS_FILAS": ("asignaciones SELECT @variable = … FROM sin WHERE, TOP ni agregado",
                                lambda h: h["variable"], None),
    "BETWEEN_FECHA_SIN_HORA": ("BETWEEN sobre datos que guardan fecha y hora",
                               lambda h: f"{h['expresion']} BETWEEN … AND {h['hasta']}", None),
    "BETWEEN_FECHA_VALIDAR": ("BETWEEN sobre fechas con un límite sin hora",
                              lambda h: f"{h['expresion']} (hasta {h['hasta']})", None),
    "COMPARACION_CON_NULL": ("comparaciones con NULL que nunca son verdaderas", lambda h: h["comparacion"], None),
    "CONVERSION_PREVISIBLE_VALIDAR": ("comparaciones de columnas con valores de otro tipo",
                                      lambda h: f"{h['columna']} con {h['otro']} ({h['tipoDato']})", None),
    "CONVERSION_PREVISIBLE": ("comparaciones de columnas de texto con valores de otro tipo",
                              lambda h: f"{h['columna']} con {h['otro']} ({h['tipoDato']})", None),
    "COUNT_EN_LUGAR_DE_EXISTS": ("COUNT(*) para saber si hay registros", lambda h: h["comparacion"], None),
    "VALUES_FILAS_DISTINTAS": (
        "INSERT con filas de VALUES de distinta cantidad de valores",
        lambda h: (f"{h.get('tabla') or 'INSERT'} ({_cantidad(int(h['esperados']), 'valor', 'valores')} en la primera "
                   f"fila y {_cantidad(int(h['valores']), 'valor', 'valores')} en otra)"),
        None),
    "INSERT_COLUMNAS_NO_COINCIDEN": (
        "INSERT con distinta cantidad de columnas y valores",
        lambda h: (f"{h.get('tabla') or 'INSERT'} ({_cantidad(int(h['columnas']), 'columna', 'columnas')} y "
                   + (f"su SELECT devuelve {_cantidad(int(h['valores']), 'columna', 'columnas')})"
                      if h.get("origen") == "SELECT" else f"{_cantidad(int(h['valores']), 'valor', 'valores')})")),
        None),
    "ISNULL_EN_CONDICION": ("ISNULL en condiciones", lambda h: h["expresion"], None),
    "ISNULL_TRUNCA": ("ISNULL que cortan el texto",
                      lambda h: f"ISNULL({h['variable']}, '{h['texto']}') devuelve '{h['queda']}'", None),
    "PUNTO_Y_COMA_ANTES_DE_WITH": ("lugares sin «;» antes de la instrucción WITH", lambda h: _donde_falta(h), None),
    "PUNTO_Y_COMA_FALTANTE": ("lugares sin «;» antes de la instrucción THROW", lambda h: _donde_falta(h), None),
    "TAMANO_FUERA_DE_RANGO": ("tipos fuera del tamaño permitido",
                              lambda h: f"{h['valor']} ({h['tipoDato']}: {h['limite']})", None),
    "VARCHAR_SIN_TAMANO": (
        "tipos de texto sin tamaño",
        lambda h: (f"{h['tipoDato']} {'en un CAST o CONVERT' if h.get('contexto') == 'conversion' else 'al declarar'} "
                   f"(SQL Server lo toma como {h['tipoDato']}({h['largo']}))"),
        None),
    "NOT_IN_SUBCONSULTA": ("NOT IN que excluyen registros mediante una subconsulta", lambda h: h["expresion"], None),
    "ALIAS_REPETIDO_EN_FROM": ("nombres repetidos en el mismo FROM",
                               lambda h: f"el alias {h['nombre']}" if h.get("esAlias") else f"la tabla {h['nombre']}",
                               None),
    # 22 nov. (usuaria): estos 11 tipos aún salían con «Se identificaron N casos: …; …». Se encontraron simulando
    # todos los tipos agrupados (prueba permanente test_sin_mensaje_agrupado_antiguo), no solo los de los ejemplos.
    "DOS_PRIMARY_KEY": ("tablas que definen más de una PRIMARY KEY", lambda h: f"{h['tabla']} ({h['cantidad']})", None),
    "DOS_IDENTITY": ("tablas que definen más de una columna IDENTITY", lambda h: f"{h['tabla']} ({h['cantidad']})",
                     None),
    "THROW_TOMADO_COMO_TRANSACCION": ("THROW después de un COMMIT o ROLLBACK sin «;», que SQL Server toma como el "
                                      "nombre de la transacción",
                                      lambda h: f"después de {h['instruccion']}", None),
    "VARIABLE_DECLARADA_DOS_VECES": ("variables que se declaran dos veces", lambda h: h["variable"], None),
    "CTE_NOMBRE_REPETIDO": ("CTE que se definen dos veces en el mismo WITH", lambda h: h["cte"], None),
    "BREAK_FUERA_DE_WHILE": ("instrucciones fuera de un WHILE", lambda h: h["instruccion"], None),
    "GOTO_SIN_ETIQUETA": ("GOTO a etiquetas que no existen en el bloque", lambda h: h["etiqueta"], None),
    "ROWCOUNT_DESPUES_DE_OTRA": ("lecturas justo después de otra instrucción y no después del INSERT, UPDATE o DELETE",
                                 lambda h: h["variable"], None),
    "SUBCONSULTAS_A_APPLY": ("grupos de subconsultas a la misma tabla con la misma condición en el SELECT",
                             lambda h: f"{h['cantidad']} a {h['tabla']}", None),
    "ISNULL_EN_COLUMNA_NOT_NULL": ("ISNULL sobre columnas que se definen NOT NULL",
                                   lambda h: f"{h['expresion']} ({h['columna']} de {h['tabla']})", None),
    "UNION_COLUMNAS_DISTINTAS": ("UNION, EXCEPT o INTERSECT cuyos SELECT devuelven distinta cantidad de columnas",
                                 lambda h: f"{h['operacion']} ({h['primera']} y {h['segunda']})", None),
    "CTE_COLUMNAS_DISTINTAS": ("CTE que indican una cantidad de columnas distinta a la que devuelve su consulta",
                               lambda h: f"{h['cte']} ({h['columnas']} y {h['consulta']})", None),
    "ROLLBACK_CON_TRANCOUNT_MAYOR_A_1": ("CATCH que validan la transacción con una condición que nunca se cumple, ya "
                                         "que el procedimiento abre una sola transacción",
                                         lambda h: f"IF {h['condicion']}", None),
    "TEXTO_MAS_NUMERO": ("uniones de un texto con un valor numérico sin convertirlo",
                         lambda h: f"{h['texto']} + {h['numero']}", None),
    "TEXTO_MAS_NUMERO_VALIDAR": ("uniones de una variable de texto con un valor numérico sin convertirlo",
                                 lambda h: f"{h['texto']} + {h['numero']}", None),
    "DATO_CORTADO_EN_VARIABLE": ("datos que pueden cortarse al guardarse en una variable más chica",
                                 lambda h: f"{h['origen']} ({h['tipoOrigen']}) en {h['variable']} ({h['tipoVariable']})",
                                 None),
    "TEXTO_MAS_LARGO_QUE_VARIABLE": ("textos más largos que la variable que los recibe",
                                     lambda h: f"'{h['texto']}' en {h['variable']} (queda '{h['queda']}')", None),
}


# Tipos cuyo número es la cantidad de casos (cada TOP, cada comparación), no de cosas distintas (22 nov.).
_CUENTA_CASOS = {
    "FUNCION_ESCALAR_POR_FILA", "TOP_SIN_ORDER_BY", "JOIN_SIN_RELACION", "LEFT_JOIN_SIN_USO", "LIKE_COMODIN_INICIO",
    "OR_ENTRE_COLUMNAS", "DIVISION_SIN_NULLIF",
    "ASIGNACION_VARIAS_FILAS", "BETWEEN_FECHA_SIN_HORA", "BETWEEN_FECHA_VALIDAR", "COMPARACION_CON_NULL",
    "CONVERSION_PREVISIBLE",
    "CONVERSION_PREVISIBLE_VALIDAR",
    "COUNT_EN_LUGAR_DE_EXISTS", "INSERT_COLUMNAS_NO_COINCIDEN", "ISNULL_EN_CONDICION", "ISNULL_TRUNCA",
    "VALUES_FILAS_DISTINTAS",
    "PUNTO_Y_COMA_ANTES_DE_WITH", "PUNTO_Y_COMA_FALTANTE", "TAMANO_FUERA_DE_RANGO", "VARCHAR_SIN_TAMANO",
    "NOT_IN_SUBCONSULTA", "THROW_TOMADO_COMO_TRANSACCION", "BREAK_FUERA_DE_WHILE", "ROWCOUNT_DESPUES_DE_OTRA",
    "SUBCONSULTAS_A_APPLY", "ISNULL_EN_COLUMNA_NOT_NULL", "UNION_COLUMNAS_DISTINTAS", "TEXTO_MAS_LARGO_QUE_VARIABLE",
    "TEXTO_MAS_NUMERO", "TEXTO_MAS_NUMERO_VALIDAR", "DATO_CORTADO_EN_VARIABLE",
}


def _con_veces(texto: str, veces: int) -> str:
    """«cNumGarant con @x (BIGINT, 4 veces)» en lugar de «… (BIGINT) (4 veces)»."""
    if texto.endswith(")"):
        return f"{texto[:-1]}, {veces} veces)"
    return f"{texto} ({veces} veces)"


def _donde_falta(h: Dict) -> str:
    """Dónde falta el «;»: al finalizar el bloque END o la instrucción anterior."""
    termina = (h.get("termina") or "").strip().upper()
    return "al finalizar el bloque END" if termina == "END" else "al finalizar la instrucción anterior"

# El «Qué hacer» en plural cuando el de un solo caso no concuerda («Declararla» → «Declararlas»).
_QUE_HACER_EN_PLURAL = {
    "VARIABLE_NO_DECLARADA": "Declararlas con DECLARE antes de usarlas, ya que SQL Server no ejecutará el código "
                             "(error 137).",
    "PARAMETRO_SIN_USO": "Se recomienda validar si estos parámetros son necesarios, considerando que podrían ser "
                         "utilizados en las llamadas externas al procedimiento (EXEC), aunque no presenten uso dentro "
                         "de su lógica.",
    "PARAMETRO_OUTPUT_SIN_VALOR": "Asignarles el valor que deben devolver, ya que el procedimiento siempre los "
                                  "devolverá en NULL.",
    "FUNCION_ESCALAR_POR_FILA": "Se recomienda evaluar reemplazarlas por un JOIN o un APPLY, ya que una función "
                                "escalar propia se ejecuta una vez por cada fila.",
    "COLUMNA_REPETIDA_EN_TABLA": "Retirar las columnas repetidas, ya que SQL Server no podrá crear la tabla "
                                 "(error 2705).",
    "JOIN_SIN_RELACION": "Se recomienda relacionar cada tabla por su campo en común, ya que, de lo contrario, se cruza "
                         "con todos sus registros y el resultado puede ser incorrecto.",
    "LEFT_JOIN_SIN_USO": "Se recomienda validar si son necesarios y, si no lo son, retirarlos, ya que no aportan datos "
                         "al resultado y, si encuentran más de una fila por registro, repiten las filas y los totales "
                         "(SUM, COUNT) salen mayores.",
    "OR_ENTRE_COLUMNAS": "Se recomienda evaluar separarlos en dos consultas con UNION ALL, ya que un OR entre "
                         "columnas distintas suele impedir el uso de los índices.",
    "DIVISION_SIN_NULLIF": "Se recomienda proteger cada divisor con NULLIF(divisor, 0), ya que si el divisor es 0 el "
                           "procedimiento falla con error de división entre cero.",
    "VARIABLE_SIN_VALOR": "Se recomienda asignarles un valor inicial o confirmar que el NULL es intencional, ya que una "
                          "operación con NULL (+ 1, concatenación, comparación) también da NULL.",
    "ASIGNACION_VARIAS_FILAS": "Se recomienda filtrar a una sola fila (WHERE por la clave o TOP 1 con ORDER BY), ya que "
                               "si la tabla tiene varias filas la variable queda con el valor de cualquiera de ellas.",
    "BETWEEN_FECHA_SIN_HORA": "Usar columna >= fecha inicial AND columna < día siguiente a la fecha final, ya que BETWEEN "
                              "deja fuera todo el último día después de las 00:00.",
    "BETWEEN_FECHA_VALIDAR": "Se recomienda validar si las columnas guardan hora y, de ser así, usar >= fecha inicial y "
                             "< día siguiente a la final, ya que se perderían los registros del último día.",
    "COMPARACION_CON_NULL": "Usar IS NULL o IS NOT NULL, ya que en SQL Server una comparación con NULL usando = o <> no "
                            "devuelve verdadero ni falso.",
    "COUNT_EN_LUGAR_DE_EXISTS": "Se recomienda usar EXISTS o NOT EXISTS (SELECT 1 FROM …), ya que EXISTS se detiene en el "
                                "primer registro y COUNT(*) los cuenta todos.",
    "INSERT_COLUMNAS_NO_COINCIDEN": "Igualar la cantidad de columnas y de valores en cada INSERT, ya que SQL Server no "
                                    "los ejecutará.",
    "VALUES_FILAS_DISTINTAS": "Igualar la cantidad de valores en todas las filas de cada VALUES, ya que SQL Server no "
                              "ejecutará esos INSERT (error 10709).",
    "ISNULL_EN_CONDICION": "Se recomienda validar si las columnas aceptan valores nulos con la consulta adjunta, ya que, "
                           "si no los aceptan, el ISNULL no es necesario y en una condición impide usar el índice.",
    "ISNULL_TRUNCA": "Usar COALESCE o ampliar el tamaño de las variables, ya que ISNULL corta el texto al tamaño de la "
                     "primera expresión sin avisar.",
    "PUNTO_Y_COMA_ANTES_DE_WITH": "Se recomienda agregar el punto y coma (;) en cada uno, para evitar el error de "
                                  "sintaxis 319 durante la ejecución del procedimiento.",
    "PUNTO_Y_COMA_FALTANTE": "Se recomienda agregar el punto y coma (;) en cada uno, para evitar el error de sintaxis "
                             "102 durante la ejecución del procedimiento.",
    "NOT_IN_SUBCONSULTA": "Se recomienda evaluar reemplazarlos por NOT EXISTS, ya que si la subconsulta devuelve "
                          "valores NULL, la comparación con NOT IN puede generar resultados inesperados.",
    "TAMANO_FUERA_DE_RANGO": "Corregir los tamaños, ya que SQL Server no ejecutará el código.",
    "VARCHAR_SIN_TAMANO": "Indicar el tamaño (ej.: VARCHAR(100)), ya que, sin él, SQL Server corta el texto sin avisar.",
    "ALIAS_REPETIDO_EN_FROM": "Usar un nombre o alias distinto para cada tabla, ya que SQL Server no ejecutará la "
                              "consulta.",
    "DOS_PRIMARY_KEY": "Dejar una sola en cada tabla, ya que una tabla solo puede tener una clave primaria y SQL Server "
                       "no podrá crearlas (error 8110).",
    "DOS_IDENTITY": "Dejar una sola en cada tabla, ya que una tabla solo puede tener una columna IDENTITY y SQL Server "
                    "no podrá crearlas (error 2744).",
    "THROW_TOMADO_COMO_TRANSACCION": "Se recomienda agregar «;» al final de cada COMMIT o ROLLBACK, ya que, si ocurre "
                                     "un error, este no se relanza (con ROLLBACK, además, se reemplaza por el error "
                                     "6401 y la transacción puede quedar abierta).",
    "VARIABLE_DECLARADA_DOS_VECES": "Dejar una sola declaración de cada una o usar otro nombre, ya que SQL Server no "
                                    "ejecutará el código (error 134).",
    "BREAK_FUERA_DE_WHILE": "Retirarlas o ubicarlas dentro del WHILE, ya que BREAK y CONTINUE solo funcionan dentro de "
                            "un bucle y SQL Server no ejecutará el código (error 135).",
    "GOTO_SIN_ETIQUETA": "Crear las etiquetas o corregir sus nombres, ya que SQL Server no ejecutará el código "
                         "(error 133).",
    "ROWCOUNT_DESPUES_DE_OTRA": "Guardar cada valor en una variable inmediatamente después de la instrucción que "
                                "interesa, ya que cada instrucción, incluso un SET, lo reemplaza.",
    "SUBCONSULTAS_A_APPLY": "Se recomienda evaluar unir cada grupo en un APPLY, ya que así cada tabla se leería una "
                            "sola vez por fila.",
    "ISNULL_EN_COLUMNA_NOT_NULL": "Se recomienda retirar el ISNULL, ya que estas columnas no aceptan valores nulos.",
    "CONVERSION_PREVISIBLE_VALIDAR": "Se recomienda validar el tipo de dato de estas columnas con la consulta "
                                     "adjunta: en las que sean de texto, comparar con un valor del mismo tipo (ej.: "
                                     "entre comillas o como VARCHAR), ya que SQL Server convertiría la columna en cada "
                                     "fila y no podría usar su índice.",
    "UNION_COLUMNAS_DISTINTAS": "Igualar la cantidad de columnas de cada SELECT, ya que SQL Server no ejecutará las "
                                "consultas (error 205).",
    "CTE_COLUMNAS_DISTINTAS": "Igualar la cantidad de columnas en cada CTE, ya que SQL Server no ejecutará las consultas "
                              "(error 8159).",
    "TEXTO_MAS_LARGO_QUE_VARIABLE": "Ampliar el tamaño de las variables, ya que SQL Server corta el texto sin avisar.",
    "TEXTO_MAS_NUMERO": "Se recomienda convertir los valores numéricos con CAST(… AS VARCHAR(n)) o usar CONCAT, ya que "
                        "SQL Server intenta convertir el texto a número y la sentencia falla al ejecutarse.",
    "TEXTO_MAS_NUMERO_VALIDAR": "Se recomienda validar el contenido de las variables y convertir los valores numéricos "
                                "con CAST(… AS VARCHAR(n)) o usar CONCAT, ya que si una variable no contiene solo "
                                "números la sentencia falla al ejecutarse, y si los contiene SQL Server los suma en lugar "
                                "de unirlos.",
    "DATO_CORTADO_EN_VARIABLE": "Se recomienda validar que cada dato no supere el tamaño de su variable o declarar las "
                                "variables con el mismo tamaño que el dato de origen, ya que si lo supera SQL Server lo "
                                "corta sin mostrar error y se pierde información.",
}


def _sin_se_identifico(texto: str) -> Optional[str]:
    """«Se identificó un CASE sin ELSE.» → «un CASE sin ELSE»; None si la frase no empieza así."""
    coincide = re.match(r"Se identificó (.+?)\.?$", texto.strip(), re.DOTALL)
    return coincide.group(1) if coincide else None


def _casos_de(resto: str) -> str:
    """«un CASE sin ELSE» → «casos de CASE sin ELSE»; «que la tabla #T…» → «casos en que la tabla #T…»."""
    if resto.startswith("que "):
        return f"casos en {resto}"
    return "casos de " + re.sub(r"^(?:un|una|el|la|los|las)\s+", "", resto)


def _comun_al_inicio(restos: List[str]) -> Tuple[str, List[str]]:
    """Palabras iguales al inicio de todos los casos, si lo distinto queda solo al final (una o dos palabras)."""
    palabras = [resto.split(" ") for resto in restos]
    largo = 0
    while all(len(p) > largo + 1 for p in palabras) and len({p[largo] for p in palabras}) == 1:
        largo += 1
    finales = [" ".join(p[largo:]) for p in palabras]
    if largo < 2 or any(len(p) - largo > 2 for p in palabras):
        return "", []
    return " ".join(palabras[0][:largo]), finales


def _mayuscula(texto: str) -> str:
    """Mayúscula inicial solo si empieza con una palabra común («un», «la», «que»…), no con un nombre de columna."""
    texto = re.sub(r"^que\s+", "", texto)
    if re.match(r"(?:un|una|el|la|los|las|lo)\s", texto):
        return texto[:1].upper() + texto[1:]
    return texto


# Líneas que el texto ya no dice y van arriba de la tarjeta junto a la del hallazgo (usuaria, 21 nov.: las líneas no
# se mencionan dentro del texto): la primera declaración, el RETURN, la definición de la columna…
_LINEAS_EXTRA = {
    "COLUMNA_REPETIDA_EN_TABLA": ("primera",),
    "TEMPORAL_CREADA_DOS_VECES": ("primera",),
    "VARIABLE_DECLARADA_DOS_VECES": ("primera",),
    "PUNTO_Y_COMA_FALTANTE": ("fin", "anterior"),
    "PUNTO_Y_COMA_ANTES_DE_WITH": ("fin", "anterior"),
    "THROW_TOMADO_COMO_TRANSACCION": ("inicio",),
    "ROWCOUNT_DESPUES_DE_OTRA": ("anterior",),
    "CODIGO_INALCANZABLE": ("retorno",),
    "ISNULL_EN_COLUMNA_NOT_NULL": ("definicion",),
}


def lineas_del_hecho(h: Dict) -> List[int]:
    """La línea del hallazgo y las que antes iban dentro del texto."""
    lineas = [h["linea"]]
    claves = _LINEAS_EXTRA.get(h.get("tipo"), ())
    if h.get("tipo", "").startswith("PUNTO_Y_COMA"):
        claves = ("fin",) if h.get("fin") else ("anterior",)
    lineas += [h[clave] for clave in claves if h.get(clave)]
    if h.get("tipo") in ("BLOQUE_REPETIDO", "FUNCION_CON_TRANSACCION", "FUNCION_CON_TEMPORAL"):
        lineas += list(h.get("lineas") or [])
    return [int(n) for n in lineas]
