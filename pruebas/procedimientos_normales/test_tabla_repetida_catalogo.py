"""
TABLA_REPETIDA_EN_CONSULTA y los catálogos (usuaria, 7 dic., dbo.Pa_CapGetDatosCuentaCTS): «#CONSTANTE T, T1, T2, T3»
con nConsCod 2001, 1008, 2002 y 100322. Cada JOIN busca otra fila del catálogo (estado, tipo de cuenta, tasa, canal):
no hay resultado que reutilizar. Se sigue marcando la misma tabla unida varias veces sin ese filtro. Solo Procedimientos
(Reportes no tiene esta regla).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal

REGLA = "TABLA_REPETIDA_EN_CONSULTA"


def _pa(consulta):
    return f"ALTER PROCEDURE dbo.P @c VARCHAR(18) AS\nBEGIN\nSET NOCOUNT ON\n{consulta}\nEND"


def _marca(consulta):
    return REGLA in [h.regla for h in verificar_procedimiento_normal(_pa(consulta))]


CASO_REAL = """SELECT T.cConsDescripcion, T1.cConsDescripcion, T2.cConsDescripcion, T3.cConsDescripcion
FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Captaciones C WITH (NOLOCK) ON C.cCtaCod = P.cCtaCod
INNER JOIN #CONSTANTE T ON P.nPrdEstado = T.nConsValor
INNER JOIN #CONSTANTE T1 ON C.nPrdCtaTpo = T1.nConsValor
INNER JOIN #CONSTANTE T2 ON C.nPrdTasaInteres = T2.nConsValor
INNER JOIN #CONSTANTE T3 ON ISNULL(C.nCanalApertura, 0) = T3.nConsValor AND T3.nConsCod = 100322
WHERE T.nConsCod = 2001 AND T1.nConsCod = 1008 AND T2.nConsCod = 2002 AND P.cCtaCod = @c"""

NO_SE_MARCA = {
    "el caso real (filtros en el WHERE y en el ON)": CASO_REAL,
    "todos los filtros en el ON": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Constante A WITH (NOLOCK) ON A.nConsValor = P.n1 AND A.nConsCod = 1
INNER JOIN dbo.Constante B WITH (NOLOCK) ON B.nConsValor = P.n2 AND B.nConsCod = 2
INNER JOIN dbo.Constante C WITH (NOLOCK) ON C.nConsValor = P.n3 AND C.nConsCod = 3
INNER JOIN dbo.Constante D WITH (NOLOCK) ON D.nConsValor = P.n4 AND D.nConsCod = 4""",
    "valor a la izquierda y con AS": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
LEFT JOIN dbo.Constante AS A WITH (NOLOCK) ON 10 = A.nConsCod AND A.nConsValor = P.n1
LEFT JOIN dbo.Constante AS B WITH (NOLOCK) ON 20 = B.nConsCod AND B.nConsValor = P.n2
LEFT JOIN dbo.Constante AS C WITH (NOLOCK) ON 30 = C.nConsCod AND C.nConsValor = P.n3
LEFT JOIN dbo.Constante AS D WITH (NOLOCK) ON 40 = D.nConsCod AND D.nConsValor = P.n4""",
    "códigos de texto distintos": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Tabla A WITH (NOLOCK) ON A.cTipo = 'EST' AND A.cValor = P.c1
INNER JOIN dbo.Tabla B WITH (NOLOCK) ON B.cTipo = 'MON' AND B.cValor = P.c2
INNER JOIN dbo.Tabla C WITH (NOLOCK) ON C.cTipo = 'AGE' AND C.cValor = P.c3
INNER JOIN dbo.Tabla D WITH (NOLOCK) ON D.cTipo = 'CAN' AND D.cValor = P.c4""",
}

SE_MARCA = {
    "la misma condición varias veces (Persona)": """SELECT P1.cPersNombre FROM dbo.Captaciones C WITH (NOLOCK)
INNER JOIN dbo.Persona P1 WITH (NOLOCK) ON P1.cPersCod = C.cPersCod
INNER JOIN dbo.Persona P2 WITH (NOLOCK) ON P2.cPersCod = C.cPersCod
INNER JOIN dbo.Persona P3 WITH (NOLOCK) ON P3.cPersCod = C.cPersCod
INNER JOIN dbo.Persona P4 WITH (NOLOCK) ON P4.cPersCod = C.cPersCod""",
    "el mismo código por la misma columna": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Constante A WITH (NOLOCK) ON A.nConsValor = P.n1 AND A.nConsCod = 1
INNER JOIN dbo.Constante B WITH (NOLOCK) ON [P].[n1] = B.nConsValor AND B.nConsCod = 1
INNER JOIN dbo.Constante C WITH (NOLOCK) ON C.nConsValor = P.n3 AND C.nConsCod = 3
INNER JOIN dbo.Constante D WITH (NOLOCK) ON D.nConsValor = P.n4 AND D.nConsCod = 4""",
    "a uno le falta el filtro fijo": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Constante A WITH (NOLOCK) ON A.nConsValor = P.n1 AND A.nConsCod = 1
INNER JOIN dbo.Constante B WITH (NOLOCK) ON B.nConsValor = P.n2 AND B.nConsCod = 2
INNER JOIN dbo.Constante C WITH (NOLOCK) ON C.nConsValor = P.n3 AND C.nConsCod = 3
INNER JOIN dbo.Constante D WITH (NOLOCK) ON D.nConsValor = P.n4""",
    "el filtro fijo es de otra columna en cada uno": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Constante A WITH (NOLOCK) ON A.nConsValor = P.n1 AND A.nConsCod = 1
INNER JOIN dbo.Constante B WITH (NOLOCK) ON B.nConsValor = P.n2 AND B.nEstado = 2
INNER JOIN dbo.Constante C WITH (NOLOCK) ON C.nConsValor = P.n3 AND C.nTipo = 3
INNER JOIN dbo.Constante D WITH (NOLOCK) ON D.nConsValor = P.n4 AND D.nGrupo = 4""",
    "sin alias": """SELECT dbo.Persona.c FROM dbo.Captaciones C WITH (NOLOCK)
INNER JOIN dbo.Persona WITH (NOLOCK) ON dbo.Persona.cPersCod = C.c1
INNER JOIN dbo.Persona WITH (NOLOCK) ON dbo.Persona.cPersCod = C.c2
INNER JOIN dbo.Persona WITH (NOLOCK) ON dbo.Persona.cPersCod = C.c3
INNER JOIN dbo.Persona WITH (NOLOCK) ON dbo.Persona.cPersCod = C.c4""",
}


# Catálogo con un código repetido por columnas distintas: se pide validar (usuaria, 10 dic., PRB10).
SE_VALIDA = {
    "el caso real (moneda del monto y del deducible)": """SELECT d.c, e.c, f.c, g.c
FROM Logistica.SiniestroDetalle c WITH(NOLOCK)
INNER JOIN Logistica.ConstanteLogistico d WITH(NOLOCK) on d.nConsValor = c.nEstado and d.nConsCod = 2424
INNER JOIN Logistica.ConstanteLogistico e WITH(NOLOCK) ON e.nConsValor = c.nTipo AND e.nConsCod = 2525
LEFT JOIN Logistica.ConstanteLogistico f WITH(NOLOCK) ON f.nConsValor = c.nTipoMonedaMonto AND f.nConsCod = 8
LEFT JOIN Logistica.ConstanteLogistico g WITH(NOLOCK) ON g.nConsValor = c.nTipoMonedaDeducible AND g.nConsCod = 8""",
    "todos con el mismo código, al revés y con función": """SELECT A.c FROM dbo.Producto P WITH (NOLOCK)
INNER JOIN dbo.Constante A WITH (NOLOCK) ON P.n1 = A.nConsValor AND A.nConsCod = 1
INNER JOIN dbo.Constante B WITH (NOLOCK) ON ISNULL(P.n2, 0) = B.nConsValor AND B.nConsCod = 1
INNER JOIN dbo.Constante C WITH (NOLOCK) ON C.nConsValor = P.n3 AND 1 = C.nConsCod
INNER JOIN dbo.Constante D WITH (NOLOCK) ON D.nConsValor = P.n4
WHERE D.nConsCod = 1""",
}


class TablaRepetidaCatalogoTest(unittest.TestCase):
    def test_codigo_repetido_por_otra_columna_se_pide_validar(self):
        for caso, consulta in SE_VALIDA.items():
            with self.subTest(caso=caso):
                hallazgos = [h for h in verificar_procedimiento_normal(_pa(consulta))
                             if h.regla.startswith("TABLA_REPETIDA")]
                self.assertEqual([(h.regla, h.severidad.value) for h in hallazgos],
                                 [("TABLA_REPETIDA_VALIDAR", "bajo")])
                self.assertEqual(len(hallazgos[0].lineas), 4)

    def test_mensaje_de_validar(self):
        consulta = SE_VALIDA["el caso real (moneda del monto y del deducible)"]
        mensaje = next(h.mensaje for h in verificar_procedimiento_normal(_pa(consulta))
                       if h.regla == "TABLA_REPETIDA_VALIDAR")
        self.assertEqual(mensaje, (
            "Se identificaron 4 JOIN sobre la tabla 'Logistica.ConstanteLogistico' que, si bien obtienen datos "
            "distintos, consultan la misma tabla. Se recomienda validar si es posible unificarlos o reducir la "
            "cantidad de JOIN, ya que cada uno es un acceso adicional a la tabla."))

    def test_solo_una_tarjeta_por_consulta_de_catalogo(self):
        for consulta in (*NO_SE_MARCA.values(), *SE_MARCA.values()):
            self.assertNotIn("TABLA_REPETIDA_VALIDAR",
                             [h.regla for h in verificar_procedimiento_normal(_pa(consulta))])

    def test_catalogo_con_codigos_distintos_no_se_marca(self):
        for caso, consulta in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertFalse(_marca(consulta), consulta)

    def test_repeticion_real_se_sigue_marcando(self):
        for caso, consulta in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertTrue(_marca(consulta), consulta)


if __name__ == "__main__":
    unittest.main()
