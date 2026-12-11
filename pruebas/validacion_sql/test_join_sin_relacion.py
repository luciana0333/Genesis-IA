# -*- coding: utf-8 -*-
"""JOIN cuya condición no usa la tabla unida (usuaria, 10 dic., PRB10 PA_BienesServicios_Sel_BienesPorRubro L176 y L315):
«INNER JOIN Logistica.SiniestroDetalle D ON R.nCodigoBien = A.IdProducto» cruza con todos los detalles. Probado en
SQLEXPRESS: un bien con su siniestro eliminado desaparece de la lista si otro bien tiene uno vigente."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REAL = ("SELECT A.c FROM #Bien A WHERE NOT EXISTS (SELECT R.nId FROM Logistica.SiniestroCab R WITH(NOLOCK) "
        "INNER JOIN Logistica.SiniestroDetalle D WITH(NOLOCK) ON R.nCodigoBien = A.c "
        "WHERE R.nCodigoBien = A.c AND D.nEstado <> 4)")

SE_MARCA = {
    "caso real": REAL,
    "LEFT JOIN": "SELECT R.n FROM dbo.R R LEFT JOIN dbo.D D ON R.n = R.n",
    "sin alias": "SELECT dbo.R.n FROM dbo.R INNER JOIN dbo.D ON R.n = R.m",
    "variable solo en la otra tabla": "SELECT R.n FROM dbo.R R INNER JOIN dbo.D D ON R.n = @nId",
    "con filtro fijo en el WHERE": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = R.m WHERE D.nEstado = 1",
    "el tercero de la cadena": "SELECT R.n FROM dbo.R R JOIN dbo.B B ON B.n = R.n JOIN dbo.D D ON B.n = R.n",
    "subconsulta con varias filas": "SELECT R.n FROM dbo.R R JOIN (SELECT n FROM dbo.X) D ON R.n = R.m",
    "UPDATE": "UPDATE R SET R.c = D.c FROM dbo.R R JOIN dbo.D D ON R.n = R.m",
    "DELETE": "DELETE R FROM dbo.R R JOIN dbo.D D ON R.n = R.m",
}
NO_SE_MARCA = {
    "bien relacionada": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON D.n = R.n",
    "mayúsculas y corchetes": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON [d].[n] = r.n",
    "sin alias, con esquema": "SELECT dbo.R.n FROM dbo.R JOIN dbo.D ON dbo.D.n = dbo.R.n",
    "relacionada en el WHERE": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = R.m WHERE D.n = R.n",
    "relacionada en otro ON": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = R.m JOIN dbo.B B ON B.n = D.n AND B.m = R.m",
    "las dos con la misma variable": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = @nId WHERE D.n = @nId",
    "columna sin alias en el ON": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON nDetalle = R.n",
    "columna sin alias en el WHERE": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = R.m WHERE nDetalle = R.n",
    "cruce a propósito": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON 1 = 1",
    "CROSS JOIN": "SELECT R.n FROM dbo.R R CROSS JOIN dbo.D D",
    "función sobre la columna": "SELECT R.n FROM dbo.R R JOIN dbo.D D ON R.n = LEFT(D.n, 18)",
    "catálogo de una fila": "SELECT R.n FROM dbo.R R LEFT JOIN dbo.D D ON D.nConsCod = 8 AND D.nConsValor = 1",
    "subconsulta de una fila": "SELECT R.n FROM dbo.R R JOIN (SELECT MAX(d) AS d FROM dbo.X) D ON R.n = R.m",
    "TOP 1": "SELECT R.n FROM dbo.R R JOIN (SELECT TOP 1 d FROM dbo.X ORDER BY d) D ON R.n = R.m",
    "JOIN dentro de otro": "SELECT A.n FROM dbo.A A LEFT JOIN dbo.B B INNER JOIN dbo.D D ON D.n = B.n ON B.m = A.m",
}


def _hallazgos(consulta):
    codigo = f"CREATE PROCEDURE dbo.PA_X @nId INT AS\nBEGIN\n{consulta};\nEND"
    return [h for h in validar_estructura(codigo) or [] if h.regla == "JOIN_SIN_RELACION"]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class JoinSinRelacionTest(unittest.TestCase):

    def test_se_marca(self):
        for caso, consulta in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual([h.severidad.value for h in _hallazgos(consulta)], ["medio"])

    def test_no_se_marca(self):
        for caso, consulta in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(_hallazgos(consulta), [])

    def test_mensaje(self):
        self.assertEqual(_hallazgos(REAL)[0].mensaje, (
            "Se identificó un JOIN con Logistica.SiniestroDetalle cuya condición no utiliza ninguna columna de esa "
            "tabla. Se recomienda relacionarla por su campo en común (ej.: ON D.nCodigo = R.nCodigo), ya que, de lo "
            "contrario, se cruza con todos sus registros y el resultado puede ser incorrecto."))


if __name__ == "__main__":
    unittest.main()
