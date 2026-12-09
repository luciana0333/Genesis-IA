# -*- coding: utf-8 -*-
"""
ortografia.py
-------------
Detecta palabras mal escritas en las descripciones del diccionario.

- Usa el diccionario oficial de español Perú (RLA-ES, es_PE, el de LibreOffice),
  expandido a todas sus formas en app/reglas/diccionario_es_pe.txt.gz (funciona
  sin internet y sin instalar nada). Licencia: GPL / LGPL / MPL (proyecto RLA-ES).
- Revisa las tildes: si la palabra solo existe con otra tilde («codigo» → «código»,
  «guión» → «guion»), se marca y se sugiere la forma correcta.
- Acepta además formas derivadas a partir de su raíz (prefijos como re- o des-,
  participios, derivados en -dor o -mente) que el diccionario no trae sueltas.
- Ignora nombres de objetos (columnas, tablas), siglas en mayúsculas,
  palabras con mayúsculas internas (nEstadoId) y el vocabulario técnico del
  equipo (app/reglas/vocabulario_tecnico.txt).
"""

import gzip
import bisect
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Set, Tuple

_PALABRA = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")
# Identificadores dentro del texto: nEstadoId, cCodPersona / SolicitudArchivos.
_IDENTIFICADOR_CAMEL = re.compile(r"^[a-z]{1,4}(?:[A-Z][a-z0-9]+)+[A-Z]?[a-z0-9]*$")
_IDENTIFICADOR_PASCAL = re.compile(r"^(?:[A-Z][a-z0-9]+){2,}$")
# Sigla pegada a un nombre en PascalCase: NETOrigenes, NETOrigenesDetalles (tablas de la Caja; usuaria, 7 dic.,
# 89PSA2026_DD_PA: «Referencia: Tabla NETOrigenes»).
_IDENTIFICADOR_CON_SIGLA = re.compile(r"^[A-Z]{2,5}(?:[A-Z][a-z0-9]+)+$")
# Fragmentos sin espacios; si contienen _ . @ # $ son identificadores técnicos
# (sys.sp_addextendedproperty, @level2name, TB_Estado) y no se revisan.
_FRAGMENTO = re.compile(r"[\w@#$.]+")
_IDENTIFICADOR_TECNICO = re.compile(r"[_@#$]|\w\.\w")
# Verbos con cambio de raíz: puede -> poder, tiene -> tener, sirve -> servir.
_CAMBIOS_DE_RAIZ = (("ue", "o"), ("ie", "e"), ("i", "e"))
_VOCABULARIO = Path(__file__).resolve().parent.parent / "reglas" / "vocabulario_tecnico.txt"
_DICCIONARIO_ES = Path(__file__).resolve().parent.parent / "reglas" / "diccionario_es_pe.txt.gz"
_LONGITUD_MINIMA = 3

# Terminación -> terminaciones de la forma base que se prueban en su lugar.
_TERMINACIONES = (
    # participios y adjetivos verbales
    ("ados", ("ar", "ado")), ("adas", ("ar", "ado")), ("ado", ("ar",)), ("ada", ("ar", "ado")),
    ("idos", ("er", "ir", "ido")), ("idas", ("er", "ir", "ido")), ("ido", ("er", "ir")), ("ida", ("er", "ir", "ido")),
    # gerundios
    ("ando", ("ar",)), ("iendo", ("er", "ir")),
    # derivados agentivos: identificador -> identificar
    ("dores", ("r",)), ("doras", ("r",)), ("dora", ("r",)), ("dor", ("r",)),
    # sustantivos de acción: actualización -> actualizar
    ("ciones", ("r",)), ("cion", ("r",)),
    # adverbios
    ("mente", ("",)),
    # conjugaciones frecuentes en descripciones
    ("amos", ("ar",)), ("emos", ("er",)), ("imos", ("ir",)),
    ("an", ("ar", "a")), ("en", ("er", "ir", "e")),
    # infinitivos que el diccionario solo trae por su familia: auditar <- auditor
    ("ar", ("or", "o", "a", "acion")), ("er", ("or", "o", "imiento")), ("ir", ("or", "o", "cion")),
    # plurales
    ("es", ("",)), ("s", ("",)),
    # género y persona: registra -> registrar, encuentra -> encuentro
    ("a", ("ar", "o", "e", "")), ("o", ("ar", "er", "ir", "a", "e")), ("e", ("er", "ir", "ar", "a", "o")),
)


def normalizar(palabra: str) -> str:
    """Minúsculas y sin tildes (la ñ se conserva)."""
    descompuesta = unicodedata.normalize("NFD", palabra.lower().replace("ñ", "\0"))
    sin_tildes = "".join(c for c in descompuesta if unicodedata.category(c) != "Mn")
    return sin_tildes.replace("\0", "ñ")


@lru_cache(maxsize=1)
def _diccionario_es() -> FrozenSet[str]:
    """Todas las palabras del español (en minúsculas y con sus tildes). Vacío si falta el archivo."""
    if not _DICCIONARIO_ES.is_file():
        return frozenset()
    with gzip.open(_DICCIONARIO_ES, "rt", encoding="utf-8") as archivo:
        return frozenset(linea.strip().lower() for linea in archivo if linea.strip())


@lru_cache(maxsize=1)
def _formas_con_tilde() -> Dict[str, Tuple[str, ...]]:
    """Palabra sin tildes -> sus formas correctas («codigo» -> ('código',); «practico» -> ('práctico', ...))."""
    formas: Dict[str, List[str]] = {}
    for palabra in _diccionario_es():
        formas.setdefault(normalizar(palabra), []).append(palabra)
    return {clave: tuple(sorted(valores)) for clave, valores in formas.items()}


@lru_cache(maxsize=1)
def _corrector():
    """
    pyspellchecker, si está instalado: solo para desempatar sugerencias por lo frecuente que es
    cada palabra. Ya no decide qué palabra es válida (su lista viene de subtítulos y está incompleta).
    """
    try:
        from spellchecker import SpellChecker
    except ImportError:  # pragma: no cover - depende del entorno
        return None
    return SpellChecker(language="es")


@lru_cache(maxsize=1)
def _palabras_validas() -> Set[str]:
    """Palabras válidas sin tildes: el diccionario de español y el vocabulario técnico del equipo."""
    return set(_formas_con_tilde()) | _vocabulario_tecnico()


@lru_cache(maxsize=1)
def _vocabulario_tecnico() -> Set[str]:
    if not _VOCABULARIO.is_file():
        return set()
    palabras = set()
    for linea in _VOCABULARIO.read_text(encoding="utf-8").splitlines():
        linea = linea.split("#", 1)[0].strip()
        if linea:
            palabras.add(normalizar(linea))
    return palabras


def disponible() -> bool:
    """True si el diccionario de español está en el proyecto."""
    return bool(_diccionario_es())


def _variantes_de_raiz(raiz: str) -> Set[str]:
    """La raíz tal cual y con el cambio vocálico revertido (pued -> pod)."""
    variantes = {raiz}
    for actual, original in _CAMBIOS_DE_RAIZ:
        posicion = raiz.rfind(actual)
        if posicion > 0:
            variantes.add(raiz[:posicion] + original + raiz[posicion + len(actual):])
    return variantes


# Prefijos de palabras compuestas: si «servicio» es válida, «microservicio» también.
_PREFIJOS = (
    "des", "re", "in", "pre", "sub", "auto", "micro", "macro", "multi", "inter", "intra", "sobre", "super",
    "semi", "anti", "contra", "post", "pos", "mini", "hiper", "extra", "infra", "ultra", "tele", "mono", "co",
)


def es_palabra_valida(palabra: str) -> bool:
    validas = _palabras_validas()
    n = normalizar(palabra)
    if n in validas:
        return True
    # exoneración, bancarización…: la tilde la revisa tilde_correcta.
    if _sustantivo_de_verbo(palabra):
        return True
    # Verbo que sale de un sustantivo en -ión y que el diccionario no trae: provisión → provisionar, provisionada,
    # provisionando (usuaria, 7 dic., 80PSA2026_DD_PA: «al momento de provisionar» sugería «provisional»).
    if _verbo_de_sustantivo(n):
        return True
    # Prefijos comunes: si «programados» es válida, «reprogramados» también.
    for prefijo in _PREFIJOS:
        if n.startswith(prefijo) and len(n) - len(prefijo) >= 4 and es_palabra_valida(n[len(prefijo):]):
            return True
    # Sin diccionario completo (falta el archivo), se aceptan además las formas que se deducen de la
    # raíz. Con el diccionario no hace falta: ya trae todas las formas, y deducirlas deja pasar
    # errores (actualisa ≈ actuales).
    if _diccionario_es():
        return False
    for terminacion, reemplazos in _TERMINACIONES:
        if n.endswith(terminacion) and len(n) - len(terminacion) >= 2:
            for raiz in _variantes_de_raiz(n[: -len(terminacion)]):
                if any(raiz + reemplazo in validas for reemplazo in reemplazos):
                    return True
    return False


_CONECTORES = {"y", "o", "e", "u", "de", "al", "el", "la", "lo", "en", "un", "mi", "su", "tu", "a"}


def separar_palabras(texto: str) -> Optional[List[str]]:
    """
    Separa palabras pegadas en minúsculas con el diccionario de español
    («esquematotalizadoejecutivos» -> ['esquema', 'totalizado', 'ejecutivos']).
    Elige la separación con menos palabras (y, a igual cantidad, palabras más largas).
    None si no hay diccionario o alguna parte no es una palabra conocida.
    """
    n = normalizar(texto)
    if not disponible() or not n.isalpha() or len(n) > 80:
        return None
    # mejor[i]: (cantidad de palabras, -suma de cuadrados de longitudes, cortes) para n[:i].
    mejor: List[Optional[Tuple[int, int, List[int]]]] = [None] * (len(n) + 1)
    mejor[0] = (0, 0, [])
    for fin in range(1, len(n) + 1):
        for inicio in range(max(0, fin - 25), fin):
            anterior = mejor[inicio]
            pieza = n[inicio:fin]
            # Trozos de 1 o 2 letras solo si son conectores (de, y, en...): evita «ti + enda».
            if anterior is None or (len(pieza) <= 2 and pieza not in _CONECTORES) or not es_palabra_valida(pieza):
                continue
            candidato = (anterior[0] + 1, anterior[1] - len(pieza) ** 2, anterior[2] + [fin])
            if mejor[fin] is None or candidato[:2] < mejor[fin][:2]:
                mejor[fin] = candidato
    if mejor[-1] is None:
        return None
    cortes = [0] + mejor[-1][2]
    return [texto[cortes[i]:cortes[i + 1]].lower() for i in range(len(cortes) - 1)]


def _parece_identificador(palabra: str) -> bool:
    """
    Nombres de columnas u objetos escritos dentro de la descripción:
    prefijo en minúsculas + partes con mayúscula inicial (nEstadoId,
    cCodPersona) o PascalCase compuesto (SolicitudArchivos). Una palabra con
    mayúsculas sueltas al final ('clienteYY') no lo es y se revisa.
    """
    return bool(_IDENTIFICADOR_CAMEL.match(palabra) or _IDENTIFICADOR_PASCAL.match(palabra)
                or _IDENTIFICADOR_CON_SIGLA.match(palabra))


# Formato de fecha u hora escrito en la descripción: YYYY, YYYYMMDD, yyyy, HH24MISS (usuaria, 7 dic.,
# 102PSN2026_03_DD_PA: «FECHA A PROCESAR [YYYY-MM-DD]» marcaba «YYYY»).
_FORMATO_DE_FECHA = re.compile(r"^(?:yyyy|yy|mm|dd|hh24|hh12|hh|mi|ss|ms)+$", re.IGNORECASE)


def _debe_ignorarse(palabra: str, nombres_objeto: Set[str], texto_en_mayusculas: bool = False) -> bool:
    if len(palabra) < _LONGITUD_MINIMA:
        return True
    if _FORMATO_DE_FECHA.match(palabra):
        return True
    # Siglas (RUC, DNI, SQL). Si la descripción está escrita en mayúsculas, solo se toman
    # como siglas las palabras cortas: las demás se revisan (CONSULTA LA ROJSH DEL CLIENTE).
    if palabra.isupper() and (not texto_en_mayusculas or len(palabra) <= 3):
        return True
    if _parece_identificador(palabra):
        return True
    # Sin vocales no es una palabra del español: es una abreviatura (Trx, Nro, Cbr).
    if not re.search(r"[aeiouyáéíóúü]", palabra, re.IGNORECASE):
        return True
    return normalizar(palabra) in nombres_objeto


def _distancia(a: str, b: str) -> int:
    """
    Distancia de edición que cuenta como un solo error el intercambio de dos
    letras vecinas (Fehca -> Fecha), el tipeo más común.
    """
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            costo = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + costo)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


_LETRAS = "abcdefghijklmnopqrstuvwxyzáéíóúñü"
_LETRAS_SIN_TILDE = "abcdefghijklmnopqrstuvwxyzñ"


def _a_una_letra(palabra: str, letras: str = _LETRAS) -> Set[str]:
    """Todas las variantes a un cambio de letra: quitar, cambiar, agregar o intercambiar vecinas."""
    partes = [(palabra[:i], palabra[i:]) for i in range(len(palabra) + 1)]
    quitar = {a + b[1:] for a, b in partes if b}
    intercambiar = {a + b[1] + b[0] + b[2:] for a, b in partes if len(b) > 1}
    cambiar = {a + letra + b[1:] for a, b in partes if b for letra in letras}
    agregar = {a + letra + b for a, b in partes for letra in letras}
    return quitar | intercambiar | cambiar | agregar


# Letras que se confunden al escribir en español (desactiba → desactiva, actualisa → actualiza).
_CONFUSIONES = {frozenset(par) for par in ("bv", "sz", "cs", "cz", "yi", "gj", "kc", "qc")}


def _es_confusion_tipica(original: str, candidata: str) -> bool:
    """True si la candidata cambia una sola letra por otra que se confunde al escribir."""
    if len(original) != len(candidata):
        return False
    distintas = [(a, b) for a, b in zip(original, candidata) if a != b]
    return len(distintas) == 1 and frozenset(distintas[0]) in _CONFUSIONES


def _sustantivo_de_verbo(palabra: str) -> Optional[str]:
    """
    Sustantivo que sale de un verbo en -ar y que el diccionario no trae: exonerar → exoneración(es),
    bancarizar → bancarización, financiar → financiamiento. Devuelve la forma correcta, con su tilde.
    """
    if not _diccionario_es():
        return None
    n = normalizar(palabra)
    for final, correcto in (("aciones", "aciones"), ("acion", "ación"), ("amientos", "amientos"), ("amiento", "amiento")):
        raiz = n[: -len(final)]
        if n.endswith(final) and len(raiz) >= 3 and (raiz + "ar") in _diccionario_es():
            # Si existe con -cción (transacción, de «transar»), esa es la palabra: no se inventa «transación».
            if final.startswith("acion") and {raiz + "acción", raiz + "acciones"} & _diccionario_es():
                return None
            return raiz + correcto
    # Adjetivo de un sustantivo en -ión: concesión → concesional(es), previsión → previsional.
    for final in ("ionales", "ional"):
        raiz = n[: -len(final)]
        if n.endswith(final) and len(raiz) >= 3 and (raiz + "ión") in _diccionario_es():
            return raiz + final
    return None


_FORMAS_DE_VERBO_EN_IONAR = ("ionar", "ionado", "ionada", "ionados", "ionadas", "ionando", "iona", "ionan", "ione",
                             "ionen")


def _verbo_de_sustantivo(normalizada: str) -> bool:
    """True si la palabra es una forma de un verbo en -ionar cuyo sustantivo en -ión existe (provisión → provisionar)."""
    if not _diccionario_es():
        return False
    for final in sorted(_FORMAS_DE_VERBO_EN_IONAR, key=len, reverse=True):
        raiz = normalizada[: -len(final)]
        if normalizada.endswith(final) and len(raiz) >= 3:
            return (raiz + "ión") in _diccionario_es()
    return False


def tilde_correcta(palabra: str) -> Optional[List[str]]:
    """
    Si la palabra está bien escrita salvo por la tilde, sus formas correctas («codigo» -> ['código'],
    «guión» -> ['guion']); si no, None. Las palabras del vocabulario técnico no se revisan.
    """
    minuscula = palabra.lower()
    if minuscula in _diccionario_es() or normalizar(palabra) in _vocabulario_tecnico():
        return None
    formas = _formas_con_tilde().get(normalizar(palabra))
    if formas:
        return list(formas)
    # Sustantivo de un verbo que el diccionario no trae: exoneracion → exoneración.
    derivado = _sustantivo_de_verbo(palabra)
    return [derivado] if derivado and derivado != minuscula else None


def _falta_una_letra(escrita: str, candidata: str) -> bool:
    """True si la candidata es la palabra escrita con una o dos letras más (vencdos → vencidos, Destinario →
    Destinatario): olvidar letras al escribir es el error más común."""
    if not 1 <= len(candidata) - len(escrita) <= 2:
        return False
    letras = iter(candidata)
    return all(letra in letras for letra in escrita)


@lru_cache(maxsize=1)
def _por_inicial_y_largo() -> Dict[Tuple[str, int], Tuple[str, ...]]:
    """Palabras del diccionario (sin tildes) agrupadas por primera letra y largo: búsqueda rápida."""
    grupos: Dict[Tuple[str, int], List[str]] = {}
    for clave in _formas_con_tilde():
        grupos.setdefault((clave[:1], len(clave)), []).append(clave)
    return {k: tuple(v) for k, v in grupos.items()}


def _con_letras_faltantes(base: str) -> Set[str]:
    """Palabras del diccionario (sin tildes) que son la escrita con una o dos letras más."""
    grupos = _por_inicial_y_largo()
    return {
        clave for extra in (1, 2) for clave in grupos.get((base[:1], len(base) + extra), ())
        if _falta_una_letra(base, clave)
    }


@lru_cache(maxsize=1)
def _claves_ordenadas() -> Tuple[str, ...]:
    return tuple(sorted(_formas_con_tilde()))


def _es_inicio_de_palabra(texto: str) -> bool:
    """True si alguna palabra del diccionario empieza así (Garant → garantía, Pers → persona): una abreviatura."""
    claves = _claves_ordenadas()
    base = normalizar(texto)
    posicion = bisect.bisect_left(claves, base)
    return posicion < len(claves) and claves[posicion].startswith(base) and claves[posicion] != base


# Nombre con prefijo de tipo (c, n, d, b, j, x… en minúscula y luego la primera palabra): cCorreoDestinario.
_NOMBRE_CON_PREFIJO = re.compile(r"^[@#]?[a-z]{1,2}(?=[A-ZÁÉÍÓÚÑ])")
_PALABRAS_DEL_NOMBRE = re.compile(r"[A-ZÁÉÍÓÚÑ]{2,}(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñ]|$)|[A-ZÁÉÍÓÚÑ]?[a-záéíóúñ]+")
_LARGO_MINIMO_NOMBRE = 6  # palabras más cortas suelen ser abreviaturas (Cod, Pers, Cta, Mov)


def errores_en_nombre(nombre: str) -> List[Tuple[str, List[str]]]:
    """
    Palabras mal escritas dentro de un nombre de columna o parámetro (@cCorreoDestinario → Destinatario).
    Para no confundir abreviaturas con errores, solo se marca una palabra si: el nombre tiene prefijo de tipo,
    la palabra tiene 6 letras o más, no es sigla (MAYÚSCULAS), no es inicio de otra palabra (Garant → Garantía),
    no está en el vocabulario técnico y hay una corrección segura para sugerir.
    """
    prefijo = _NOMBRE_CON_PREFIJO.match(nombre or "")
    if not prefijo or not disponible():
        return []
    return _errores_en_palabras(nombre[prefijo.end():])


def errores_en_nombre_de_tabla(nombre: str) -> List[Tuple[str, List[str]]]:
    """
    Palabras mal escritas en el nombre de una tabla (usuaria, 7 dic.: dbo.IncidetesBCRP → IncidentesBCRP). La tabla
    no lleva prefijo de tipo; se revisa cada palabra con los mismos cuidados que en una columna.
    """
    if not nombre or not disponible():
        return []
    return _errores_en_palabras(nombre.strip("[]"))


def _errores_en_palabras(texto: str) -> List[Tuple[str, List[str]]]:
    errores = []
    for palabra in _PALABRAS_DEL_NOMBRE.findall(texto):
        if palabra.isupper() or len(palabra) < _LARGO_MINIMO_NOMBRE:
            continue
        if es_palabra_valida(palabra) or tilde_correcta(palabra) or _es_inicio_de_palabra(palabra):
            continue
        # Un plural de una palabra válida no es error (usuaria, 30 nov.: nNumDesembolsos sugería «Desembolso»).
        if _es_plural_valido(palabra) or _es_valida_sin_enie(palabra):
            continue
        # Primero, la palabra que sale de intercambiar dos de sus letras (Modena → Moneda): en un nombre es el error
        # de tipeo más común y conserva las mismas letras (usuaria, 25 nov.: cTipoModena sugería «Moderna»).
        sugeridas = _con_dos_letras_cambiadas(palabra) or sugerencias(palabra)
        # Un nombre de objeto no lleva ñ (carácter especial): nunca se sugiere una corrección con ñ.
        sugeridas = [s for s in sugeridas if "ñ" not in s.lower()]
        if sugeridas:
            errores.append((palabra, sugeridas))
    return errores


def _es_plural_valido(palabra: str) -> bool:
    """Desembolsos, Créditos, Operaciones: el plural (-s / -es) de una palabra válida."""
    n = normalizar(palabra)
    return any(n.endswith(final) and len(n) - len(final) >= 4 and es_palabra_valida(n[:-len(final)])
               for final in ("s", "es"))


def _plural_regular(palabra: str) -> bool:
    """
    Plural bien formado de una palabra válida: -s tras vocal (elegible → elegibles), -es tras consonante
    (canal → canales). El diccionario no trae todos los plurales (usuaria, 7 dic., 89PSA2026_DD_PA: «eventos
    elegibles» sugería «elegible»). Más estricto que _es_plural_valido: «cuentaes» no pasa.
    """
    n = normalizar(palabra)
    if len(n) < 5:
        return False
    if n.endswith("es") and n[-3] not in "aeiou" and es_palabra_valida(n[:-2]):
        return True
    return n.endswith("s") and n[-2] in "aeiou" and es_palabra_valida(n[:-1])


def _es_valida_sin_enie(palabra: str) -> bool:
    """
    Pequena, Anio, Contrasena: una palabra válida escrita con «n» en lugar de «ñ». En un nombre de objeto la ñ es un
    carácter especial y se evita, así que no es un error (usuaria, 30 nov.: nSaldoPequena sugería «Pequeña»).
    """
    n = normalizar(palabra)
    posiciones = [i for i, letra in enumerate(n) if letra == "n"]
    for i in posiciones:
        variante = n[:i] + "ñ" + n[i + 1:]
        if es_palabra_valida(variante) or _es_plural_valido(variante):
            return True
    # «nio» → «ño» (Anio → Año).
    return "nio" in n and es_palabra_valida(n.replace("nio", "ño", 1))


def _con_dos_letras_cambiadas(palabra: str) -> List[str]:
    """La palabra válida que resulta de intercambiar dos letras (sin tocar la primera), si hay una sola."""
    letras = list(palabra.lower())
    halladas = set()
    for i in range(1, len(letras)):
        for j in range(i + 1, len(letras)):
            if letras[i] == letras[j]:
                continue
            cambiada = letras[:]
            cambiada[i], cambiada[j] = cambiada[j], cambiada[i]
            candidata = "".join(cambiada)
            if es_palabra_valida(candidata):
                halladas.add(candidata)
    if len(halladas) != 1:
        return []
    candidata = halladas.pop()
    return [candidata[:1].upper() + candidata[1:] if palabra[:1].isupper() else candidata]


def _sonido(texto: str) -> str:
    """Letras que suenan igual en español, unificadas (b/v, s/z, y/i): «-iba» y «-iva» terminan igual."""
    return texto.translate(str.maketrans("bzy", "vsi"))


# Verbo con pronombre pegado (destinarlo, enviarse): en nombres y descripciones casi nunca es la palabra buscada.
_VERBO_CON_PRONOMBRE = re.compile(r"(?:[aei]r|ndo)(?:lo|la|le|los|las|les|se|me|nos)$")


def sugerencias(palabra: str, maximo: int = 1) -> List[str]:
    """
    Palabras parecidas del diccionario, con la misma mayúscula inicial que la
    original. Solo se sugieren palabras que empiezan con la misma letra (los
    errores de tipeo rara vez cambian la primera), ordenadas por cercanía y
    luego por frecuencia. Si no hay una buena candidata, no se sugiere nada.
    """
    formas = _formas_con_tilde()
    if not formas:
        return []
    original = palabra.lower()
    base = normalizar(original)
    # Se busca sin tildes (más rápido) y luego se toman las formas reales con su tilde:
    # palabras a un cambio de letra (s/z, b/v, letras de más o de menos, vecinas intercambiadas)
    # y, en palabras largas, a dos cambios.
    cercanas = _a_una_letra(base, _LETRAS_SIN_TILDE)
    claves = {c for c in cercanas if c in formas}
    if len(base) >= 7 and not claves:
        claves = {c for primera in cercanas for c in _a_una_letra(primera, _LETRAS_SIN_TILDE) if c in formas}
    # En palabras largas también las que solo tienen letras de menos (Destinario → Destinatario), aunque
    # haya otra a un cambio (destinarlo): olvidar letras es el error más común.
    if len(base) >= 7:
        claves |= _con_letras_faltantes(base)
    candidatas = {f for clave in claves if clave[:1] == base[:1] for f in formas[clave] if f != original}
    # Sustantivos de un verbo que el diccionario no trae (exonerasion → exoneración).
    derivadas = {d for c in cercanas if (d := _sustantivo_de_verbo(c)) and d != original}
    candidatas |= derivadas
    corrector = _corrector()
    # Solo se sugiere si la corrección es casi segura: una letra de diferencia (o dos en
    # palabras largas). Si no, se pide revisar la palabra en vez de adivinar (ROJSH ≠ ROJO).
    tolerancia = 2 if len(original) >= 7 else 1
    candidatas = {c for c in candidatas if _distancia(normalizar(c), normalizar(original)) <= tolerancia}
    # Con pyspellchecker: si alguna candidata es de uso común, las que nadie usa (cumplimento) pierden.
    hay_usadas = bool(corrector) and any(corrector.word_usage_frequency(c) > 0 for c in candidatas)

    def prioridad(candidata: str):
        # 1) puntaje (abajo); 2) sin tildes agregadas; 3) confusión típica del español (b/v, s/z...);
        # 4) la más usada (si pyspellchecker está instalado); 5) orden alfabético, para que sea estable.
        tilde_nueva = any(letra in "áéíóú" and letra not in original for letra in candidata)
        escrita, propuesta = normalizar(original), normalizar(candidata)
        # Puntaje (menor es mejor): letras por cambiar; +0.5 si cambia la terminación (-ario, -ción: dice
        # qué palabra es); -0.6 si solo le falta una letra (Cdigo → Código) o dos y empieza igual
        # (Destinario → Destinatario); verbos con pronombre pegado (destinarlo) al final.
        solo_faltan = _falta_una_letra(escrita, propuesta) and (
            len(propuesta) == len(escrita) + 1 or propuesta[:3] == escrita[:3]
        )
        # Solo le faltan letras y empieza y termina igual (SOLITADO → SOLICITADO): olvidar letras es el error
        # más común, así que gana a una palabra rara a un cambio (SOLIDADO, SOLTADO). Caso de la usuaria, 7 nov.
        faltan_en_medio = solo_faltan and propuesta[:3] == escrita[:3] and propuesta[-3:] == escrita[-3:]
        puntaje = (
            _distancia(propuesta, escrita)
            + (0.5 if _sonido(propuesta[-3:]) != _sonido(escrita[-3:]) else 0)
            # Una letra olvidada o una confusión típica (c/s, b/v, z/s) es el error más probable.
            - (0.6 if solo_faltan or _es_confusion_tipica(escrita, propuesta) else 0)
            - (0.6 if faltan_en_medio and len(propuesta) > len(escrita) + 1 else 0)
            + (5 if _VERBO_CON_PRONOMBRE.search(propuesta) else 0)
            # Las formadas por regla (exoneración, previsional) no figuran en la lista de uso: no se castigan.
            + (1.1 if hay_usadas and candidata not in derivadas and corrector.word_usage_frequency(candidata) == 0 else 0)
        )
        return (
            puntaje,
            tilde_nueva,
            not _es_confusion_tipica(original, candidata),
            -(corrector.word_usage_frequency(candidata) if corrector else 0),
            candidata,
        )

    ordenadas = sorted(candidatas, key=prioridad)[:maximo]
    if palabra.isupper() and len(palabra) > 1:
        ordenadas = [c.upper() for c in ordenadas]
    elif palabra[:1].isupper():
        ordenadas = [c[:1].upper() + c[1:] for c in ordenadas]
    return ordenadas


def palabras_mal_escritas(
    texto: str, nombres_objeto: Iterable[str] = ()
) -> List[Tuple[str, Optional[List[str]]]]:
    """
    Devuelve [(palabra, sugerencias)] por cada palabra mal escrita del texto,
    sin repetir. Si el corrector no está instalado devuelve [].
    """
    if not disponible() or not texto:
        return []
    ignorar = {normalizar(n) for n in nombres_objeto if n} | _NOMBRES_DEL_SCRIPT.get()
    # Las palabras que forman el nombre de lo que se documenta son vocabulario del equipo: si el parámetro
    # se llama @nMicroservicioId o @cCodTrx, «microservicio» y «Trx» no son errores en su descripción.
    ignorar |= {normalizar(p) for n in nombres_objeto if n for p in _PALABRAS_DEL_NOMBRE.findall(n)}
    resultado: List[Tuple[str, Optional[List[str]]]] = []
    vistas: Set[str] = set()
    palabras = [
        palabra
        for fragmento in _FRAGMENTO.findall(texto)
        if not _IDENTIFICADOR_TECNICO.search(fragmento.strip("."))
        for palabra in _PALABRA.findall(fragmento)
    ]
    # Descripción escrita en mayúsculas: al menos dos palabras en mayúsculas que existen en
    # español (CONSULTA, CLIENTE). Entonces las mayúsculas no indican siglas.
    en_mayusculas = sum(
        1 for palabra in palabras
        if palabra.isupper() and len(palabra) >= _LONGITUD_MINIMA and es_palabra_valida(palabra)
    ) >= 2
    sin_que = falta_que(texto)
    if sin_que:
        resultado.append((sin_que[0], [sin_que[1]]))
    for indice, palabra in enumerate(palabras):
        clave = normalizar(palabra)
        if clave in vistas or _debe_ignorarse(palabra, ignorar, en_mayusculas):
            continue
        vistas.add(clave)
        # Las tildes no se exigen (pedido de la usuaria, 7 nov.): en el diccionario se pueden omitir para que
        # no salgan caracteres raros. «codigo», «numero» o «solicito» (por «solicitó») son válidas; solo se
        # marcan las palabras mal escritas. es_palabra_valida compara sin tildes.
        if not es_palabra_valida(palabra):
            if _armada_con_nombres_del_script(palabra) or _plural_regular(palabra):
                continue
            opciones = sugerencias(palabra)
            if not opciones and _parece_nombre_en_mayusculas(palabra):
                continue
            resultado.append((palabra, opciones))
    return resultado


# --- Nombres de tabla armados con piezas de los nombres del script (idea de la usuaria, 24 nov.) ------------------
# «NETTIPOCONCILIACION» = NET (PA_NET_…) + TIPO + CONCILIACION (@pTipoConciliacion): si una palabra en mayúsculas se
# arma toda con piezas de los nombres del script (procedimientos, parámetros, columnas), es un nombre de objeto.
# Una pieza puede ir abreviada, desde 3 letras (DET por DETALLE). Va junto con la regla de la forma de la palabra.
_VOCABULARIO_DEL_SCRIPT: ContextVar[FrozenSet[str]] = ContextVar("vocabulario_del_script", default=frozenset())
# Nombres completos del script (tablas, columnas, parámetros), sin tildes y en minúsculas. Un diccionario con varias
# tablas se revisa tabla por tabla, y la descripción de una puede nombrar a otra del mismo script: «…identificador de la
# tabla IncidentesBCRP» en la columna de dbo.IncidentesBCRPHist no es una palabra mal escrita (usuaria, 7 dic.).
_NOMBRES_DEL_SCRIPT: ContextVar[FrozenSet[str]] = ContextVar("nombres_del_script", default=frozenset())
_NOMBRE_EN_SCRIPT = re.compile(r"@[A-Za-z_][\w$#]*|[A-Za-z][\w$#]*_[\w$#]*|[a-z]+[A-Z][\w$#]*|[A-Z][a-z]+[A-Z][\w$#]*")
_PIEZA = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def vocabulario_de_nombres(texto: str) -> FrozenSet[str]:
    """Piezas (en mayúsculas, sin tildes) de los nombres del script: PA_NET_InsertaData → PA, NET, INSERTA, DATA."""
    piezas = set()
    for nombre in _NOMBRE_EN_SCRIPT.findall(texto or ""):
        for pieza in _PIEZA.findall(nombre.replace("_", " ")):
            if len(pieza) >= 2:
                piezas.add(normalizar(pieza).upper())
    return frozenset(piezas)


@contextmanager
def usar_nombres_del_script(texto: str):
    """Mientras dura, el corrector reconoce los nombres armados con piezas de los nombres de este script."""
    marca = _VOCABULARIO_DEL_SCRIPT.set(vocabulario_de_nombres(texto))
    marca_nombres = _NOMBRES_DEL_SCRIPT.set(frozenset(
        normalizar(nombre.lstrip("@")) for nombre in _NOMBRE_EN_SCRIPT.findall(texto or "")))
    try:
        yield
    finally:
        _NOMBRES_DEL_SCRIPT.reset(marca_nombres)
        _VOCABULARIO_DEL_SCRIPT.reset(marca)


def _armada_con_nombres_del_script(palabra: str) -> bool:
    piezas = _VOCABULARIO_DEL_SCRIPT.get()
    if not piezas or not palabra.isupper() or len(palabra) < 6:
        return False
    texto = normalizar(palabra).upper()
    alcanzado = [False] * (len(texto) + 1)
    alcanzado[0] = True
    for fin in range(2, len(texto) + 1):
        for inicio in range(fin - 1):
            if not alcanzado[inicio]:
                continue
            trozo = texto[inicio:fin]
            if trozo in piezas or (len(trozo) >= 3 and any(p.startswith(trozo) for p in piezas)):
                alcanzado[fin] = True
                break
    return alcanzado[-1]


# Nombre de tabla u objeto escrito todo en mayúsculas dentro de la descripción (usuaria, 24 nov.: «IDENTIFICADOR DE
# LA TABLA NETTIPOCONCILIACION» salía como mal escrita). Se reconoce si es largo, el corrector no le encuentra
# corrección y lleva dentro una palabra válida larga (CONCILIACION, ARCHIVO). Un error real tiene corrección
# (CONCILIASION → CONCILIACIÓN) y se sigue marcando.
_LARGO_NOMBRE_EN_MAYUSCULAS = 12
_LARGO_PALABRA_DENTRO = 6


def _parece_nombre_en_mayusculas(palabra: str) -> bool:
    if not palabra.isupper() or len(palabra) < _LARGO_NOMBRE_EN_MAYUSCULAS:
        return False
    texto = normalizar(palabra)
    return any(
        es_palabra_valida(texto[inicio:fin])
        for inicio in range(len(texto) - _LARGO_PALABRA_DENTRO + 1)
        for fin in range(inicio + _LARGO_PALABRA_DENTRO, len(texto) + 1)
        if (inicio, fin) != (0, len(texto))
    )


# Tras «que», «el cual» o «se», un verbo terminado en -o casi siempre es el pasado sin su tilde:
# «el usuario el cual solicito la disponibilidad» → «solicitó». «Solicito» existe («yo solicito»),
# pero en una descripción no se escribe en primera persona.
_ANTES_DEL_PASADO = {"que", "cual", "cuales", "quien", "quienes", "se"}


def _pasado_sin_tilde(palabra: str, anterior: str, siguiente: str) -> Optional[str]:
    """«solicitó» si «solicito» va tras «que / el cual / se» (no ante «de»: «que tipo de»)."""
    if anterior not in _ANTES_DEL_PASADO or siguiente == "de" or palabra.isupper():
        return None
    if not palabra.endswith("o") or len(palabra) < 4:
        return None
    forma = palabra[:-1] + "ó"
    return forma if forma.lower() in _diccionario_es() else None


# «Procedimiento almacenado actualiza…» / «Tabla almacena…»: falta el «que» antes del verbo.
# Después del verbo va lo que hace («actualiza el estado», «almacena los créditos»); así no se toma
# como verbo un adjetivo que también lo es («Tabla maestra de agencias»: maestrar).
_INICIO_SIN_QUE = re.compile(
    r"^\s*((?:Procedimiento(?:\s+almacenado)?|Tabla)\s+([a-záéíóúñ]+))\s+"
    r"(?:el|la|los|las|lo|un|una|unos|unas|al|todos|todas|información|datos)\b",
    re.IGNORECASE,
)
_NO_SON_VERBOS = {"para", "contra", "hacia", "sobre", "entre"}


def _es_verbo_conjugado(palabra: str) -> bool:
    """«actualiza» (actualizar), «obtiene» (obtener), «devuelve» (devolver)."""
    # Palabras cortas («de», «se», «la») no se toman como verbo.
    if palabra in _NO_SON_VERBOS or len(palabra) < 4:
        return False
    if palabra.endswith("a"):
        infinitivos = {palabra + "r"}
    elif palabra.endswith("e"):
        infinitivos = {raiz + fin for raiz in _variantes_de_raiz(palabra[:-1]) for fin in ("er", "ir")}
    else:
        return False
    return any(infinitivo in _diccionario_es() for infinitivo in infinitivos)


def falta_que(texto: str) -> Optional[Tuple[str, str]]:
    """('Procedimiento almacenado actualiza', 'Procedimiento almacenado que actualiza') o None."""
    inicio = _INICIO_SIN_QUE.match(texto or "")
    if not inicio or not _es_verbo_conjugado(inicio.group(2).lower()):
        return None
    frase, verbo = inicio.group(1), inicio.group(2)
    return frase, f"{frase[:len(frase) - len(verbo)]}que {verbo}"


def _con_mayusculas(forma: str, original: str) -> str:
    """La forma sugerida con las mayúsculas de la palabra original (Codigo → Código)."""
    if original.isupper() and len(original) > 1:
        return forma.upper()
    return forma[:1].upper() + forma[1:] if original[:1].isupper() else forma


def es_error_de_tilde(palabra: str, opciones: Optional[List[str]]) -> bool:
    """True si la palabra solo se diferencia de la sugerida en la tilde."""
    return bool(opciones) and normalizar(palabra) == normalizar(opciones[0]) and palabra != opciones[0]


def _opciones(palabra: str, opciones: List[str]) -> str:
    """'código', o 'práctico' o 'practicó' cuando la tilde depende del sentido."""
    if es_error_de_tilde(palabra, opciones) and len(opciones) > 1:
        return " o ".join(f"'{o}'" for o in opciones[:2])
    return f"'{opciones[0]}'"


# «Qué hacer» de las faltas de ortografía (aprobado por la usuaria, 1 nov.), igual en tablas y procedimientos.
ACCION_ORTOGRAFIA = (
    "Se recomienda revisar y corregir las palabras indicadas en el diccionario, a fin de mantener una "
    "documentación clara y correcta."
)


def redactar_error_ortografico(objeto: str, errores: List[Tuple[str, Optional[List[str]]]], documento: str) -> str:
    """
    Mensaje del hallazgo de ortografía: cada palabra con su corrección (o sola, si no hay sugerencia)
    y el «Qué hacer» común. objeto: "del procedimiento dbo.PA_X", "de la columna cNombre"...
    documento: a qué documenta el diccionario (se conserva por compatibilidad con quien llama).
    """
    error = "un error de escritura" if len(errores) == 1 else f"{len(errores)} errores de escritura"
    return (
        f"Se {'identificó' if len(errores) == 1 else 'identificaron'} {error} en la descripción {objeto}: "
        f"{_cambios(errores)}. {ACCION_ORTOGRAFIA}"
    )


def _cambios(errores: List[Tuple[str, Optional[List[str]]]]) -> str:
    """«'codigo' → 'código' (tilde), 'clinete' → 'cliente', 'ROJSH'»."""
    return ", ".join(
        (f"'{palabra}' → {_opciones(palabra, opciones)}"
         + (" (tilde)" if es_error_de_tilde(palabra, opciones) else ""))
        if opciones else f"'{palabra}'"
        for palabra, opciones in errores
    )


def _tipo_de_error(palabra: str, opciones: Optional[List[str]]) -> str:
    """tilde (credito → crédito), redaccion (falta el «que»: varias palabras) o escritura (clienet → cliente)."""
    if " " in palabra.strip():
        return "redaccion"
    return "tilde" if es_error_de_tilde(palabra, opciones) else "escritura"


def _un_cambio(palabra: str, opciones: Optional[List[str]]) -> str:
    """«'credito' → 'crédito'»; sin sugerencia, «'ROJSH' (revisar)»."""
    return f"'{palabra}' → {_opciones(palabra, opciones)}" if opciones else f"'{palabra}' (revisar)"


# (singular, plural) de cada tipo, y su título cuando se mezclan varios tipos.
_TIPOS_DE_ERROR = {
    "tilde": ("una palabra sin tilde", "palabras sin tilde", "Sin tilde"),
    "escritura": ("una palabra mal escrita", "palabras mal escritas", "Mal escritas"),
    "redaccion": ("un error de redacción", "errores de redacción", "Redacción"),
}


def mensaje_ortografia_diccionario(errores: List[Tuple[str, Optional[List[str]]]]) -> str:
    """
    Errores de ortografía del diccionario, cada palabra una vez y sin decir dónde está (eso lo muestra
    «Ver en el código»). Dice qué tipo de error es: si todos son del mismo, en la frase («7 palabras sin
    tilde»); si se mezclan, por tipo («Sin tilde: …; Mal escritas: …»).
    """
    por_tipo: Dict[str, List[str]] = {}
    for palabra, opciones in errores:
        por_tipo.setdefault(_tipo_de_error(palabra, opciones), []).append(_un_cambio(palabra, opciones))
    if len(por_tipo) == 1:
        tipo, cambios = next(iter(por_tipo.items()))
        singular, plural, _ = _TIPOS_DE_ERROR[tipo]
        if len(cambios) == 1:
            return f"Se identificó {singular} en el diccionario: {cambios[0]}."
        return f"Se identificaron {len(cambios)} {plural} en el diccionario: {_enumerar(cambios)}."
    grupos = "; ".join(f"{_TIPOS_DE_ERROR[tipo][2]}: {_enumerar(cambios)}"
                       for tipo in _TIPOS_DE_ERROR if (cambios := por_tipo.get(tipo)))
    return f"Se identificaron {len(errores)} errores ortográficos en el diccionario: {grupos}."


def formatear_cambio(palabra: str, opciones: Optional[List[str]]) -> str:
    """«'codigo' → 'código' (tilde)» o solo «'ROJSH'» si no hay sugerencia."""
    return _cambios([(palabra, opciones)])


def _enumerar(elementos: List[str]) -> str:
    return elementos[0] if len(elementos) == 1 else ", ".join(elementos[:-1]) + " y " + elementos[-1]


def elemento_ortografico(objeto: str, errores: List[Tuple[str, Optional[List[str]]]]) -> str:
    """Línea de la lista cuando se agrupan varios errores: "del parámetro @x: 'a' → 'b'"."""
    return f"Descripción {objeto}: {_cambios(errores)}"
