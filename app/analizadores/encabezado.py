"""«Encabezado del procedimiento» (compartido por Reportes y Negocio; pedido de la usuaria, 8 nov.).

Todo procedimiento lleva al inicio su encabezado de documentación (antes del CREATE/ALTER, o justo después del
AS o del BEGIN):

    /*****************************************************************
    Nombre del PA  | Logistica.PA_Provision_Sel_OrdenesSicmac
    Descripción    | Procedimiento que lista las ordenes del sicmac
    Autor          | LMPE
    Fecha          | 04/08/2025
    ------------------------------------------------------------------
    Control de Cambios
    Fecha    | Autor    | Descripción
    ------------------------------------------------------------------
    exec LOGISTICA.PA_Provision_Sel_OrdenesSicmac @cOpeCod=N'702401'
    *****************************************************************/

Una sola regla: sin encabezado, o con datos que faltan (se nombran solo los que faltan). Se aceptan los nombres
que usa cada equipo (PROPÓSITO, CREADO POR, FECHA CREACIÓN, HISTORIAL DE CAMBIOS...) y la plantilla en inglés de
SSMS (caso de la usuaria, 11 nov.):

    -- Author:      LFCE
    -- Create date: 05-09-2012
    -- Description: Inserta en tablas Datos de las Trx VISA
    -- AAAA-MM-DD - USER -  Descripcion del cambio
    -- 2016-04-29 - KAAY -  Agrega Registro de Usuario a NETLogConciliacion
"""

import datetime
import re
from typing import List, NamedTuple, Optional, Tuple

from app.analizadores.comentario_sin_apertura import encabezado_sin_abrir

_PROCEDIMIENTO = re.compile(r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\b", re.IGNORECASE)
# Funciones (usuaria, 29 nov.): el encabezado se revisa igual que en los procedimientos.
_FUNCION = re.compile(r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?FUNCTION\b", re.IGNORECASE)


def _objeto(limpio: str, funcion: bool):
    return (_FUNCION if funcion else _PROCEDIMIENTO).search(limpio)


def _de_la_funcion(texto: str, funcion: bool) -> str:
    """Los textos dicen «procedimiento»; en una función dicen «función»."""
    if not funcion:
        return texto
    return (texto.replace("el procedimiento creado", "la función creada")
            .replace("el nombre del procedimiento", "el nombre de la función")
            .replace("del procedimiento", "de la función").replace("el procedimiento", "la función"))
_COMENTARIO = re.compile(r"/\*[\s\S]*?(?:\*/|$)|--[^\n]*")

# Cada dato con su etiqueta y un valor en la misma línea («Autor | LMPE» o «Autor: LMPE»). La fila de títulos de
# «Control de Cambios» (Fecha | Autor | Descripción) no cuenta como valor: tras la etiqueta viene otra etiqueta.
_DESCRIPCION = r"(?:Descripci[oó]n|Prop[oó]sito|Objetivo|Description)"
_AUTOR = r"(?:Autor|Creado\s+por|Elaborado\s+por|Desarrollado\s+por|Responsable|Author)"
_FECHA = r"(?:Fecha|Date)"
_ETIQUETAS = rf"(?:Nombre|Name|{_DESCRIPCION}|{_AUTOR}|{_FECHA}|Motivo)\b"
_EXEC = r"\bEXEC(?:UTE)?\s+[\w\[]"
_DATOS = (
    # El nombre puede ir en su propia línea o en el EXEC de ejemplo, que lo nombra.
    ("el nombre del procedimiento",
     re.compile(rf"\bNombre\b[^|:\n]*[|:]\s*(?!{_ETIQUETAS})[\w\[]|{_EXEC}", re.IGNORECASE)),
    ("la descripción", re.compile(rf"\b{_DESCRIPCION}\b[^|:\n]*[|:]\s*(?!{_ETIQUETAS})\w", re.IGNORECASE)),
    ("el autor", re.compile(rf"\b{_AUTOR}\b[^|:\n]*[|:]\s*(?!{_ETIQUETAS})\w", re.IGNORECASE)),
    ("la fecha", re.compile(rf"\b{_FECHA}\b[^|:\n]*[|:]\s*[^|\n]*\d", re.IGNORECASE)),
    # El título («Control de Cambios», «Historial de cambios») o, sin título, la fila de títulos de la tabla de
    # cambios en una línea: «Fecha  Autor  Descripción» (o Responsable / Motivo).
    ("el control de cambios",
     re.compile(r"\b(?:Control|Historial)\s+de\s+(?:cambios|modificaciones|versiones)\b"
                # «HISTORIAL DE FECHA» (FluGenSol_InsPropuesta_SP, usuaria, 22 nov.: decía que no tenía control de
                # cambios con unas 80 líneas de historial).
                r"|\bHistorial\s+de\s+fechas?\b"
                r"|\bChange\s+(?:history|log)\b|\bDescripci[oó]n\s+del\s+cambio\b"
                r"|\bFecha\b[^\n]*\b(?:Autor|Responsable|Usuario)\b[^\n]*\b(?:Descripci[oó]n|Motivo|Detalle)\b"
                # Un cambio registrado: «2016-04-29 - KAAY - Agrega Registro…» o «29/04/2016 | KAAY | …».
                r"|\b\d{4}-\d{2}-\d{2}\s*[-|]\s*\w+\s*[-|]\s*\w"
                r"|\b\d{2}/\d{2}/\d{4}\s*[-|]\s*\w+\s*[-|]\s*\w"
                # O separado solo por espacios o tabulaciones, al inicio de la línea: «2019-03-06  IPAL   Se adapta…»,
                # «2016.11.18	BJMS	se cambió…». La fecha al inicio distingue el historial de «FECHA | 03/01/2019».
                r"|^[\s*|/'-]*(?:\d{4}[-/.]\d{2}[-/.]\d{2}|\d{2}[-/.]\d{2}[-/.]\d{4})[ \t]+\w{2,12}[ \t]+\w",
                re.IGNORECASE | re.MULTILINE)),
    ("el ejemplo de ejecución (EXEC)", re.compile(_EXEC, re.IGNORECASE)),
)
# Una función no se ejecuta con EXEC: su ejemplo es «SELECT … FROM esquema.FN_X(…)» o «SELECT esquema.FN_X(…)»
# (CONTABILIDAD.FN_Reprog956_Percibido, usuaria, 29 nov.). Lo demás se pide igual.
_SELECT_DE_FUNCION = r"\bSELECT\b[^\n]*[\w\]]\s*\(|" + _EXEC
_DATOS_FUNCION = tuple(
    (dato, patron) if not dato.startswith("el ejemplo") else
    ("el ejemplo de ejecución (SELECT)", re.compile(_SELECT_DE_FUNCION, re.IGNORECASE))
    for dato, patron in _DATOS
)

# Texto de la usuaria (8 nov.).
QUE_HACER_SIN_ENCABEZADO = (
    "Se recomienda agregar al inicio el encabezado con el nombre del procedimiento, la descripción, el autor, la "
    "fecha, el control de cambios y un ejemplo de ejecución."
)
QUE_HACER_ENCABEZADO_INCOMPLETO = (
    "Se recomienda completar los datos del encabezado, ya que permiten identificar su propósito y facilitan su "
    "mantenimiento."
)


# Cambio registrado suelto, sin sección de control de cambios (usuaria, 12 dic., PRB11
# dbo.pa_RiesgosReporteCreditoNoDesembolsado: «-- Fecha Actualizacion: 15/08/2023 / -- Modificacion: Adecuación…»).
# El cambio está; solo se pide ordenarlo debajo como en el modelo.
_CAMBIO_SUELTO = re.compile(
    r"\b(Fecha\s+(?:de\s+)?(?:actualizaci[oó]n|modificaci[oó]n)|Actualizaci[oó]n|Modificaci[oó]n|Modificado\s+por)"
    r"\s*[:|]\s*\S", re.IGNORECASE)
QUE_HACER_CAMBIO_SUELTO = (
    "registrarlo debajo, en una sección «Control de cambios» (Fecha | Autor | Descripción), ya que así se mantiene "
    "el orden y la consistencia con el modelo documentado."
)


def _cambio_suelto(encabezado: str) -> Optional[str]:
    """Las etiquetas del cambio suelto, como se escribieron («Fecha Actualizacion, Modificacion»)."""
    etiquetas = list(dict.fromkeys(" ".join(m.group(1).split()) for m in _CAMBIO_SUELTO.finditer(encabezado)))
    return ", ".join(etiquetas) if etiquetas else None


def _inicio_del_cuerpo(limpio: str, desde: int) -> int:
    """Posición de la primera instrucción del cuerpo: tras el AS (fuera de paréntesis) y, si lo hay, el BEGIN."""
    profundidad = 0
    for match in re.finditer(r"[()]|\bAS\b", limpio[desde:], re.IGNORECASE):
        token = match.group(0)
        if token == "(":
            profundidad += 1
        elif token == ")":
            profundidad -= 1
        elif profundidad == 0:
            fin = desde + match.end()
            begin = re.match(r"\s*BEGIN\b", limpio[fin:], re.IGNORECASE)
            if begin:
                fin += begin.end()
            siguiente = re.search(r"\S", limpio[fin:])
            return fin + siguiente.start() if siguiente else len(limpio)
    return len(limpio)


def _enumerar(datos: List[str]) -> str:
    return datos[0] if len(datos) == 1 else f"{', '.join(datos[:-1])} ni {datos[-1]}"


class _Comentario(NamedTuple):
    inicio: int
    texto: str


def _comentarios(zona: str) -> List[_Comentario]:
    """Los comentarios de la zona del encabezado. Si al encabezado le falta el /* (termina en un */ sin apertura), ese
    texto cuenta igual como encabezado: el validador ya avisa que falta el /* (usuaria, 23 nov.) y aquí no se dice
    «no cuenta con un encabezado» cuando sí lo tiene."""
    tramo = encabezado_sin_abrir(zona)
    if tramo is None:
        return [_Comentario(c.start(), c.group(0)) for c in _COMENTARIO.finditer(zona)]
    inicio, fin = tramo
    return ([_Comentario(c.start(), c.group(0)) for c in _COMENTARIO.finditer(zona[:inicio])]
            + [_Comentario(inicio, zona[inicio:fin])]
            + [_Comentario(c.start(), c.group(0)) for c in _COMENTARIO.finditer(zona, fin)])


def comentarios_del_encabezado(texto: str, limpio: str) -> List[str]:
    """Los comentarios del encabezado (antes del CREATE/ALTER, o justo después del AS o del BEGIN)."""
    procedimiento = _PROCEDIMIENTO.search(limpio)
    if not procedimiento:
        return []
    zona = texto[:_inicio_del_cuerpo(limpio, procedimiento.end())]
    return [c.texto for c in _comentarios(zona)]


def encabezado_observado(texto: str, limpio: str, funcion: bool = False) -> Optional[Tuple[int, str]]:
    """(posición, mensaje) si el procedimiento no tiene encabezado o le faltan datos; None si está completo.

    `limpio` es el texto sin comentarios con las mismas posiciones. Con funcion=True se revisa el CREATE/ALTER FUNCTION.
    """
    procedimiento = _objeto(limpio, funcion)
    if not procedimiento:
        return None
    observado = _encabezado_observado(texto, limpio, procedimiento)
    return (observado[0], _de_la_funcion(observado[1], funcion)) if observado else None


def _encabezado_observado(texto: str, limpio: str, procedimiento) -> Optional[Tuple[int, str]]:
    zona = texto[:_inicio_del_cuerpo(limpio, procedimiento.end())]
    comentarios = _comentarios(zona)
    encabezado = "\n".join(c.texto for c in comentarios)
    if not re.search(r"\w", encabezado):
        return procedimiento.start(), (
            f"Se identificó que el procedimiento no cuenta con un encabezado de documentación. "
            f"{QUE_HACER_SIN_ENCABEZADO}"
        )
    faltan = [dato for dato, patron in (_DATOS_FUNCION if _FUNCION.match(limpio, procedimiento.start()) else _DATOS)
              if not patron.search(encabezado)]
    # Etiqueta casi igual a la esperada («DESCRPICION: VALORIZA EL CHEQUE…»): el dato está, solo mal rotulado. No se
    # dice que falta; se avisa en la misma observación, que es de severidad baja (usuaria, 22 nov.: «muy secundario»).
    mal_escritas = []
    for dato in list(faltan):
        etiqueta = _etiqueta_mal_escrita(encabezado, dato)
        if etiqueta:
            faltan.remove(dato)
            if etiqueta[0] is not None:  # None: variante válida («FECHAS:», «AUTORES:»): el dato está
                mal_escritas.append(etiqueta)
    suelto = _cambio_suelto(encabezado) if "el control de cambios" in faltan else None
    if suelto:
        faltan.remove("el control de cambios")
        cambio = f"el cambio ({suelto}) fuera de una sección de control de cambios"
        if not faltan:
            return comentarios[0].inicio, (
                f"Se identificó que el encabezado registra {cambio}. Se recomienda {QUE_HACER_CAMBIO_SUELTO}")
        return comentarios[0].inicio, (
            f"Se identificó que el encabezado del procedimiento no indica {_enumerar(faltan)}. También registra "
            f"{cambio}. Se recomienda completar los datos que faltan y "
            f"{QUE_HACER_CAMBIO_SUELTO.replace('registrarlo', 'registrar el cambio', 1)}")
    if not faltan and not mal_escritas:
        return None
    avisos = [f"la etiqueta {escrita} parece mal escrita (¿{correcta}?)" for escrita, correcta in mal_escritas]
    if not faltan:
        corregir = "la etiqueta" if len(avisos) == 1 else "las etiquetas"
        return comentarios[0].inicio, (
            f"Se identificó que en el encabezado {_y(avisos)}. Se recomienda corregir {corregir}, ya que el "
            f"encabezado debe ser claro para quien mantenga el procedimiento."
        )
    adicional = f" Además, {_y(avisos)}." if avisos else ""
    return comentarios[0].inicio, (
        f"Se identificó que el encabezado del procedimiento no indica {_enumerar(faltan)}.{adicional} "
        f"{QUE_HACER_ENCABEZADO_INCOMPLETO}"
    )


# Etiquetas esperadas por dato, para reconocer una mal escrita (sin tildes, en mayúscula).
_ETIQUETAS_ESPERADAS = {
    "el nombre del procedimiento": [("NOMBRE", "Nombre")],
    "la descripción": [("DESCRIPCION", "Descripción"), ("PROPOSITO", "Propósito"), ("OBJETIVO", "Objetivo")],
    "el autor": [("AUTOR", "Autor"), ("RESPONSABLE", "Responsable")],
    "la fecha": [("FECHA", "Fecha")],
}


def _sin_tildes(texto: str) -> str:
    return texto.upper().translate(str.maketrans("ÁÉÍÓÚÜ", "AEIOUU"))


def _etiqueta_mal_escrita(encabezado: str, dato: str) -> Optional[Tuple[Optional[str], str]]:
    """(como está escrita, la correcta) si una línea del encabezado empieza con una etiqueta casi igual a la
    esperada y tiene un valor después de «:» o «|» (DESCRPICION: VALORIZA…); (None, la correcta) si es una variante
    bien escrita (FECHAS: …). Solo palabras de 5 letras o más."""
    import difflib
    for linea in encabezado.splitlines():
        rotulo = re.match(r"^[\s*|/'-]*([A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{5,})\s*[:|]\s*\S", linea)
        if not rotulo:
            continue
        palabra = _sin_tildes(rotulo.group(1))
        for esperada, correcta in _ETIQUETAS_ESPERADAS.get(dato, []):
            if palabra.startswith(esperada):  # plural o variante («FECHAS», «AUTORES»): está bien escrita
                return None, correcta
            if difflib.SequenceMatcher(None, palabra, esperada).ratio() >= 0.8:
                return rotulo.group(1), correcta
    return None


def _y(partes: List[str]) -> str:
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


# --- Nombre del encabezado distinto al del procedimiento (usuaria, 19 nov.; Reportes y Negocio) ----------------------
_REFERENCIA = r"(?:\[[^\]\n]+\]|[\w$#]+)(?:\s*\.\s*(?:\[[^\]\n]+\]|[\w$#]+)){0,2}"
# «PROCEDIMIENTO: DBO.PA_X», «NOMBRE | [DUN].[PA_X]», «Nombre del PA | Logistica.PA_X»: la etiqueta al inicio de la
# línea (así «PROPÓSITO | PROCEDIMIENTO ALMACENADO QUE…» no cuenta) y un nombre de objeto como valor.
_NOMBRE_EN_ENCABEZADO = re.compile(
    rf"^[\s*|/-]*(?:Nombre(?:\s+del\s+(?:PA|procedimiento|SP))?|Procedimiento|Procedure|Objeto|Name)\s*[|:]\s*"
    rf"(?P<nombre>{_REFERENCIA})",
    re.IGNORECASE | re.MULTILINE,
)
# Funciones: también «' Nombre : …» (encabezado con apóstrofo, como CONTABILIDAD.FN_Reprog956_Percibido) y «Función:».
_NOMBRE_EN_ENCABEZADO_FUNCION = re.compile(
    rf"^[\s*|/'-]*(?:Nombre(?:\s+de\s+la\s+funci[oó]n)?|Funci[oó]n|Function|Objeto|Name)\s*[|:]\s*"
    rf"(?P<nombre>{_REFERENCIA})",
    re.IGNORECASE | re.MULTILINE,
)
_NOMBRE_DEL_OBJETO = re.compile(rf"\s+(?P<nombre>{_REFERENCIA})")


def _partes(nombre: str) -> List[str]:
    """[esquema, nombre] sin corchetes ni espacios, en minúscula (la base, si viene, no se compara)."""
    partes = [p.strip().strip("[]").strip().lower() for p in nombre.split(".")]
    return partes[-2:]


def nombre_del_encabezado_distinto(texto: str, limpio: str, funcion: bool = False) -> Optional[Tuple[int, str, str]]:
    """(posición, nombre del encabezado, nombre del procedimiento) si el encabezado nombra otro objeto; None si
    coinciden o el encabezado no indica nombre. Mayúsculas, corchetes y la base no cuentan; el esquema solo si los
    dos lo indican (PA_X contra DBO.PA_X es el mismo)."""
    procedimiento = _objeto(limpio, funcion)
    objeto = _NOMBRE_DEL_OBJETO.match(limpio, procedimiento.end()) if procedimiento else None
    if not objeto:
        return None
    zona = texto[:_inicio_del_cuerpo(limpio, procedimiento.end())]
    for comentario in _comentarios(zona):
        for indicado in (_NOMBRE_EN_ENCABEZADO_FUNCION if funcion else _NOMBRE_EN_ENCABEZADO).finditer(comentario.texto):
            nombre = indicado.group("nombre")
            if "_" not in nombre and "." not in nombre:
                continue  # «NOMBRE: Juan»: no es un nombre de objeto
            del_encabezado, del_objeto = _partes(nombre), _partes(objeto.group("nombre"))
            iguales = del_encabezado[-1] == del_objeto[-1] and (
                len(del_encabezado) < 2 or len(del_objeto) < 2 or del_encabezado[0] == del_objeto[0])
            if iguales:
                return None
            return (comentario.inicio + indicado.start("nombre"), re.sub(r"\s+", "", nombre),
                    re.sub(r"\s+", "", texto[objeto.start("nombre"):objeto.end("nombre")]))
    return None


def mensaje_nombre_encabezado_distinto(del_encabezado: str, del_objeto: str, funcion: bool = False) -> str:
    # Texto de la usuaria (19 nov.).
    return _de_la_funcion(f"Se identificó que el encabezado indica el nombre {del_encabezado}, mientras que el procedimiento se crea "
            f"como {del_objeto}. Se recomienda actualizar el nombre indicado en el encabezado para que coincida con el "
            f"procedimiento creado y mantener la documentación alineada con el objeto.", funcion)


# --- ALTER en un procedimiento recién creado (usuaria, 30 nov.) -------------------------------------------------
# Caso real DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones: «FECHA CREACION | 20/11/2026», sin cambios en el
# historial y con ALTER PROCEDURE. El autor pudo dejar el ALTER de sus pruebas: si el procedimiento aún no existe en
# producción, el ALTER falla (error 208, probado en SQL Server el 30 nov.).
DIAS_RECIEN_CREADO = 14  # usuaria, 30 nov.: 30 días era mucho; máximo 14
_FECHA_DE_CREACION = re.compile(
    r"\b(?:Fecha\s*(?:de\s*)?creaci[oó]n|Create\s*date|Fecha)\b[^|:\n]*[|:]\s*(?P<fecha>[\d/.\-]{8,10})", re.IGNORECASE)
_FECHA_EN_LINEA = re.compile(r"\b(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})\b")
# Líneas del encabezado con fecha que no son un cambio registrado: el ejemplo de ejecución y sus variables.
_NO_ES_CAMBIO = re.compile(r"\bEXEC(?:UTE)?\b|\bDECLARE\b|@|=", re.IGNORECASE)


def _leer_fecha(texto: str) -> Optional[datetime.date]:
    for patron, orden in ((r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", "amd"), (r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$", "dma"),
                          (r"^(\d{4})(\d{2})(\d{2})$", "amd")):
        partes = re.match(patron, texto.strip())
        if partes:
            valores = dict(zip(orden, map(int, partes.groups())))
            try:
                return datetime.date(valores["a"], valores["m"], valores["d"])
            except ValueError:
                return None
    return None


def alter_de_un_procedimiento_nuevo(texto: str, limpio: str, hoy: Optional[datetime.date] = None,
                                    siempre: bool = False) -> Optional[Tuple[int, str]]:
    """
    (posición, mensaje) si el procedimiento se define con ALTER, su encabezado dice que se creó hace poco (hasta
    DIAS_RECIEN_CREADO días) y no registra ningún cambio en su historial: podría ser un CREATE. None si no.
    «siempre» (Procedimientos; usuaria, 11 dic., PRB10 PA_RegistroEdifTerrIns_Sel_Detalle, creado el 31/07/2026): se
    contrasta el encabezado aunque se haya creado hace más días. Si el procedimiento ya existe, falta el cambio en su
    historial, y el mensaje también lo dice.
    """
    procedimiento = _PROCEDIMIENTO.search(limpio)
    if not procedimiento or not re.match(r"ALTER\b", procedimiento.group(0), re.IGNORECASE):
        return None
    zona = texto[:_inicio_del_cuerpo(limpio, procedimiento.end())]
    encabezado = "\n".join(c.texto for c in _comentarios(zona))
    creacion = _FECHA_DE_CREACION.search(encabezado)
    fecha = _leer_fecha(creacion.group("fecha")) if creacion else None
    hoy = hoy or datetime.date.today()
    if fecha is None or fecha > hoy:
        return None
    reciente = (hoy - fecha).days <= DIAS_RECIEN_CREADO
    if not reciente and not siempre:
        return None
    # Un cambio registrado es otra línea del encabezado con fecha (no la de creación ni el ejemplo de ejecución).
    linea_creacion = encabezado.count("\n", 0, creacion.start())
    for numero, linea in enumerate(encabezado.split("\n")):
        if numero != linea_creacion and _FECHA_EN_LINEA.search(linea) and not _NO_ES_CAMBIO.search(linea):
            return None
    escrita = creacion.group("fecha")
    if not reciente:
        return procedimiento.start(), (
            f"Se observa que el encabezado indica que el procedimiento fue creado el {escrita} y no registra cambios en "
            f"su historial, pero se define con ALTER PROCEDURE. Se recomienda validar si el procedimiento ya existe en "
            f"producción. Si es nuevo, usar CREATE PROCEDURE, ya que el ALTER fallará al desplegarse (error 208). Si ya "
            f"existe, registrar el cambio en el historial del encabezado."
        )
    return procedimiento.start(), (
        f"Se observa que el procedimiento fue creado recientemente ({escrita}) y no cuenta con historial de cambios, "
        f"pero se define con ALTER PROCEDURE. Se recomienda validar si corresponde usar CREATE PROCEDURE, ya que, si "
        f"el procedimiento aún no existe en producción, el ALTER fallará al desplegarse (error 208)."
    )


def create_de_un_procedimiento_existente(texto: str, limpio: str, hoy: Optional[datetime.date] = None) -> Optional[Tuple[int, str]]:
    """
    (posición, mensaje) si el procedimiento se define con CREATE pero su encabezado registra cambios posteriores a su
    creación, de hace más de DIAS_RECIEN_CREADO días: el procedimiento ya existe y quizá debió enviarse con ALTER
    (usuaria, 9 dic., PRB09 FluCredAprb_InsDatos_SP: creado el 22/02/2016, cambios hasta 2023). Es el espejo de
    alter_de_un_procedimiento_nuevo. Si es una migración desde un microservicio, ella solo compara con el espejo y no lo
    pasa por Genesis. Si ya existe, el CREATE falla al desplegarse (error 2714, probado en SQL Server el 9 dic.).
    """
    procedimiento = _PROCEDIMIENTO.search(limpio)
    if not procedimiento or not re.match(r"CREATE\s+PROC", procedimiento.group(0), re.IGNORECASE):
        return None
    zona = texto[:_inicio_del_cuerpo(limpio, procedimiento.end())]
    encabezado = "\n".join(c.texto for c in _comentarios(zona))
    lineas = encabezado.split("\n")
    creacion = _FECHA_DE_CREACION.search(encabezado)
    linea_creacion = encabezado.count("\n", 0, creacion.start()) if creacion else -1
    fecha_creacion = _leer_fecha(creacion.group("fecha")) if creacion else None
    # Fechas de las líneas que registran un cambio (no la de creación ni el ejemplo de ejecución).
    cambios: List[Tuple[datetime.date, str]] = []
    for numero, linea in enumerate(lineas):
        if numero == linea_creacion or _NO_ES_CAMBIO.search(linea):
            continue
        for escrita in _FECHA_EN_LINEA.findall(linea):
            fecha = _leer_fecha(escrita)
            if fecha:
                cambios.append((fecha, escrita))
    if fecha_creacion is None:
        # Sin «Fecha de creación» legible, la fecha más antigua del encabezado hace de creación.
        if len(cambios) < 2:
            return None
        cambios.sort()
        fecha_creacion, escrita_creacion = cambios.pop(0)
    else:
        escrita_creacion = creacion.group("fecha")
    posteriores = sorted(c for c in cambios if c[0] > fecha_creacion)
    hoy = hoy or datetime.date.today()
    if not posteriores or (hoy - fecha_creacion).days <= DIAS_RECIEN_CREADO:
        return None
    ultimo = posteriores[-1][1]
    return procedimiento.start(), (
        f"Se observa que el procedimiento se define con CREATE PROCEDURE, sin embargo su encabezado registra cambios "
        f"ya realizados (creado el {escrita_creacion}, último cambio el {ultimo}). Se recomienda validar si corresponde "
        f"utilizar ALTER PROCEDURE, ya que, si el procedimiento ya existe en la base de datos, CREATE PROCEDURE generará "
        f"un error durante el despliegue."
    )
