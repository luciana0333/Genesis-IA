"""Saltos de línea solo con «\\r» (formato antiguo de Mac) → «\\n» (usuaria, 9 dic., PRB07 RIESGOS.Pa_Sel_Rep4A).

Un archivo con solo «\\r» no tiene ningún «\\n»: las reglas que leen un comentario «--» hasta el fin de línea tomaban
el resto del archivo como comentario y no se detectaba ninguna buena práctica. Se cambia cada «\\r» suelto (no seguido
de «\\n») por «\\n»: un carácter por otro, así no se corren las posiciones ni los números de línea. «\\r\\n» queda igual.
"""

import re

_RETORNO_SUELTO = re.compile(r"\r(?!\n)")


def normalizar_saltos(texto: str) -> str:
    if not texto or "\r" not in texto:
        return texto
    return _RETORNO_SUELTO.sub("\n", texto)
