"""SELECT * en una sola observación (compartido por Reportes y Negocio; texto de la usuaria, 7 nov.).

«Se identificó el uso de SELECT * sobre las tablas temporales #TEMPCALEND y #Constante.» y el «Qué hacer» de la
usuaria. SELECT x.* cuenta igual: se nombra la tabla del alias.
"""

import re
from typing import List, Optional, Tuple

from app.modelos.hallazgo import Hallazgo

REGLA = "SELECT_ESTRELLA_PROHIBIDO"

# Texto de la usuaria (7 nov.), igual en Reportes y Negocio.
QUE_HACER_SELECT_ESTRELLA = (
    "Evitar el uso de SELECT *, ya que esta instrucción obtiene todas las columnas de la tabla, incluso aquellas "
    "que no se utilizan. Se recomienda definir explícitamente las columnas necesarias en la consulta."
)


def marcar(hallazgo: Hallazgo, nombre: Optional[str], es_funcion: bool = False) -> Hallazgo:
    """Guarda sobre qué objeto es el SELECT * (para unirlos después en una sola observación)."""
    hallazgo.objeto_estrella = (("funcion" if es_funcion else "tabla"), (nombre or "").strip())
    return hallazgo


def _enumerar(nombres: List[str]) -> str:
    return nombres[0] if len(nombres) == 1 else f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def _es_temporal(nombre: str) -> bool:
    return nombre.lstrip("[").startswith("#")


def mensaje_select_estrella(objetos: List[Tuple[str, str]]) -> str:
    """objetos: [(tipo 'tabla'|'funcion', nombre)] en orden de aparición; sin nombre si no se reconoce."""
    vistos, tablas, funciones = set(), [], []
    for tipo, nombre in objetos:
        if not nombre or nombre.lower() in vistos:
            continue
        vistos.add(nombre.lower())
        (funciones if tipo == "funcion" else tablas).append(nombre)

    partes = []
    if tablas:
        if all(_es_temporal(t) for t in tablas):
            sustantivo = "la tabla temporal" if len(tablas) == 1 else "las tablas temporales"
        else:
            sustantivo = "la tabla" if len(tablas) == 1 else "las tablas"
        partes.append(f"{sustantivo} {_enumerar(tablas)}")
    if funciones:
        partes.append(f"{'la función' if len(funciones) == 1 else 'las funciones'} {_enumerar(funciones)}")
    sobre = f" sobre {' y '.join(partes)}" if partes else ""
    return f"Se identificó el uso de SELECT *{sobre}. {QUE_HACER_SELECT_ESTRELLA}"


def unir_select_estrella(hallazgos: List[Hallazgo]) -> List[Hallazgo]:
    """Todos los SELECT * del procedimiento en una observación, en el lugar del primero, con sus líneas."""
    casos = sorted((h for h in hallazgos if h.regla == REGLA), key=lambda h: h.linea)
    if not casos:
        return hallazgos
    primero = casos[0]
    objetos = [getattr(h, "objeto_estrella", ("tabla", "")) for h in casos]
    primero.mensaje = mensaje_select_estrella(objetos)
    lineas = sorted({h.linea for h in casos})
    if len(lineas) > 1:
        primero.lineas = lineas  # «Ver en el código» recorre cada SELECT *
    resultado, puesto = [], False
    for hallazgo in hallazgos:
        if hallazgo.regla != REGLA:
            resultado.append(hallazgo)
        elif not puesto:
            resultado.append(primero)
            puesto = True
    return resultado


# «SELECT ROW_NUMBER() OVER (…) AS NRO, * FROM #T»: el * después de una coma también trae todas las columnas
# (caso de la usuaria, 8 nov.). COUNT(*) no cuenta: ahí el * va después de un paréntesis.
_ESTRELLA_TRAS_COMA = re.compile(r",\s*(\*)(?=\s*(?:,|\bFROM\b|\bINTO\b))", re.IGNORECASE)
_TABLA_DEL_FROM = re.compile(r"\bFROM\s+((?:\[[^\]]+\]|[#@]?[A-Za-z_][\w$#]*)(?:\s*\.\s*(?:\.\s*)?(?:\[[^\]]+\]|[A-Za-z_][\w$#]*)){0,3})",
                             re.IGNORECASE)


def estrellas_tras_coma(limpio: str) -> List[Tuple[int, str]]:
    """[(posición del *, tabla del FROM que le sigue)] de cada «…, *» de una lista de columnas."""
    resultado = []
    for match in _ESTRELLA_TRAS_COMA.finditer(limpio):
        tabla = _TABLA_DEL_FROM.search(limpio, match.end(1))
        nombre = re.sub(r"\s+", "", tabla.group(1)) if tabla else ""
        resultado.append((match.start(1), nombre))
    return resultado


# --- SELECT * dentro de EXISTS (usuaria, 7 dic., Cheque.PA_GeneraAsientoChequeRebotadoCaptaciones_Ins) ----------
# «IF NOT EXISTS (SELECT * FROM MovOpeVarias WHERE …)»: el EXISTS solo verifica si hay filas y no lee ninguna columna,
# así que no es el SELECT * de siempre (alto). Va aparte, en bajo, recomendando SELECT 1. Procedimientos y Reportes.
REGLA_EXISTS = "SELECT_ESTRELLA_EN_EXISTS"
_ANTES_DEL_SELECT_EN_EXISTS = re.compile(r"\bEXISTS\s*(?:\(\s*)+$", re.IGNORECASE)
_SELECT_ESTRELLA = re.compile(
    r"\bSELECT\s+(?:ALL\s+|DISTINCT\s+)?(?:TOP\s*(?:\(\s*[\w@]+\s*\)|\d+)\s*(?:PERCENT\s+)?(?:WITH\s+TIES\s+)?)?\*",
    re.IGNORECASE,
)


def en_exists(limpio: str, posicion: int) -> bool:
    """¿El SELECT que empieza en `posicion` es el de un EXISTS / NOT EXISTS («EXISTS (SELECT * …»)?"""
    return bool(_ANTES_DEL_SELECT_EN_EXISTS.search(limpio[max(0, posicion - 60):posicion]))


def _sustantivo(tablas: List[str]) -> str:
    if all(_es_temporal(t) for t in tablas):
        return "la tabla temporal" if len(tablas) == 1 else "las tablas temporales"
    return "la tabla" if len(tablas) == 1 else "las tablas"


def mensaje_select_estrella_en_exists(casos: List[Tuple[str, bool]]) -> str:
    """casos: [(tabla, es NOT EXISTS)] en orden. Texto de la usuaria (7 dic.)."""
    tablas = list(dict.fromkeys(t for t, _ in casos if t))
    sobre = f" sobre {_sustantivo(tablas)} {_enumerar(tablas)}" if tablas else ""
    tabla, negado = casos[0]
    ejemplo = f"IF {'NOT ' if negado else ''}EXISTS (SELECT 1 FROM {tabla or 'Tabla'} WHERE …)"
    porque = ("ya que el EXISTS solo verifica si existen registros y no utiliza las columnas consultadas; de esta "
              "forma se mantiene la buena práctica de evitar el uso de SELECT *.")
    if len(casos) == 1:
        return (f"Se identificó el uso de SELECT * dentro de un EXISTS{sobre}. Se recomienda reemplazar SELECT * por "
                f"SELECT 1 (ej.: {ejemplo}), {porque}")
    return (f"Se identificaron {len(casos)} usos de SELECT * dentro de EXISTS{sobre}. Se recomienda reemplazar "
            f"SELECT * por SELECT 1 en cada EXISTS (ej.: {ejemplo}), {porque}")


def select_estrella_en_exists(limpio: str) -> List[Tuple[int, str, bool]]:
    """[(posición del SELECT, tabla del FROM, es NOT EXISTS)] de cada SELECT * de un EXISTS."""
    resultado = []
    for match in _SELECT_ESTRELLA.finditer(limpio):
        if not en_exists(limpio, match.start()):
            continue
        tabla = _TABLA_DEL_FROM.search(limpio, match.end())
        nombre = re.sub(r"\s+", "", tabla.group(1)) if tabla else ""
        negado = bool(re.search(r"\bNOT\s+EXISTS\s*(?:\(\s*)+$", limpio[max(0, match.start() - 60):match.start()],
                                re.IGNORECASE))
        resultado.append((match.start(), nombre.replace("[", "").replace("]", ""), negado))
    return resultado
