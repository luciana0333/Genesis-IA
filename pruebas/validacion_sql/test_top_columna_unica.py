"""
TOP 1 sin ORDER BY que filtra por una columna que no se repite (usuaria, 7 dic., RRHH.FluRh_EnvioAlertasAdendas_SP):
«SELECT TOP 1 cperscod FROM #tabTemp WHERE nId = @i» con nId IDENTITY(1,1), y «SELECT TOP 1 BossUpException FROM
#inmediato WHERE id_tabla = @i» con id_tabla de ROW_NUMBER() sin PARTITION BY en un SELECT … INTO. Siempre una sola
fila: no se marca. Se sigue marcando si la columna puede repetirse.
"""
import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

DISPONIBLE = LECTOR_SCRIPTDOM.estado().get("disponible")
REGLA = "TOP_SIN_ORDER_BY"

_IDENTITY = "DECLARE @i INT = 1, @c VARCHAR(50)\nCREATE TABLE #tabTemp (nId INT IDENTITY(1,1), cperscod VARCHAR(50), cArea VARCHAR(20))\n"
_NUMERADA = ("DECLARE @i INT = 1, @c VARCHAR(50)\nCREATE TABLE #tabTemp (cperscod VARCHAR(50), cArea VARCHAR(20))\n"
             "SELECT ROW_NUMBER() OVER (ORDER BY cArea DESC) AS id_tabla, * INTO #inmediato FROM (SELECT DISTINCT cArea FROM #tabTemp) T\n")

NO_SE_MARCA = {
    "IDENTITY (caso real)": _IDENTITY + "SET @c = (SELECT TOP 1 cperscod FROM #tabTemp WHERE nId = @i)",
    "IDENTITY con alias y otra condición": _IDENTITY + "SELECT TOP 1 @c = T.cperscod FROM #tabTemp T WHERE T.cArea <> '' AND T.nId = @i",
    "ROW_NUMBER sin PARTITION BY (caso real)": _NUMERADA + "SET @c = (SELECT TOP 1 cArea FROM #inmediato WHERE id_tabla = @i)",
    "valor a la izquierda": _NUMERADA + "SET @c = (SELECT TOP 1 cArea FROM #inmediato WHERE @i = id_tabla)",
    "PRIMARY KEY de una columna": "DECLARE @i INT = 1, @c VARCHAR(50)\nCREATE TABLE #P (nId INT PRIMARY KEY, c VARCHAR(50))\n"
                                  "SET @c = (SELECT TOP 1 c FROM #P WHERE nId = @i)",
    "variable de tabla con IDENTITY": "DECLARE @i INT = 1, @c VARCHAR(50)\nDECLARE @T TABLE (nId INT IDENTITY(1,1), c VARCHAR(50))\n"
                                      "SET @c = (SELECT TOP 1 c FROM @T WHERE nId = @i)",
    "IDENTITY() en SELECT INTO": "DECLARE @i INT = 1, @c VARCHAR(50)\n"
                                 "SELECT IDENTITY(INT, 1, 1) AS nId, cPersCod INTO #X FROM dbo.Persona WITH(NOLOCK)\n"
                                 "SET @c = (SELECT TOP 1 cPersCod FROM #X WHERE nId = @i)",
}

SE_MARCA = {
    "otra columna que sí puede repetirse": _IDENTITY + "SET @c = (SELECT TOP 1 cperscod FROM #tabTemp WHERE cArea = @c)",
    "la columna única va en un OR": _IDENTITY + "SET @c = (SELECT TOP 1 cperscod FROM #tabTemp WHERE nId = @i OR cArea = @c)",
    "comparada con > (rango)": _IDENTITY + "SET @c = (SELECT TOP 1 cperscod FROM #tabTemp WHERE nId > @i)",
    "con un JOIN que puede multiplicar filas": _IDENTITY + "CREATE TABLE #notas (cNota VARCHAR(50), cperscod VARCHAR(50))\n"
                                               "SET @c = (SELECT TOP 1 N.cNota FROM #tabTemp T INNER JOIN #notas N ON N.cperscod = T.cperscod WHERE T.nId = @i)",
    "ROW_NUMBER con PARTITION BY": "DECLARE @i INT = 1, @c VARCHAR(50)\nCREATE TABLE #tabTemp (cperscod VARCHAR(50), cArea VARCHAR(20))\n"
                                   "SELECT ROW_NUMBER() OVER (PARTITION BY cArea ORDER BY cperscod) AS id, * INTO #r FROM #tabTemp\n"
                                   "SET @c = (SELECT TOP 1 cperscod FROM #r WHERE id = @i)",
    "ROW_NUMBER y luego otro INSERT a la tabla": _NUMERADA + "INSERT INTO #inmediato (id_tabla, cArea) VALUES (1, 'X')\n"
                                                 "SET @c = (SELECT TOP 1 cArea FROM #inmediato WHERE id_tabla = @i)",
    "la columna se cambia con UPDATE": _NUMERADA + "UPDATE #inmediato SET id_tabla = 1\n"
                                       "SET @c = (SELECT TOP 1 cArea FROM #inmediato WHERE id_tabla = @i)",
    "IDENTITY con IDENTITY_INSERT ON": _IDENTITY + "SET IDENTITY_INSERT #tabTemp ON\n"
                                       "SET @c = (SELECT TOP 1 cperscod FROM #tabTemp WHERE nId = @i)",
    "tabla física (no se sabe su clave)": "DECLARE @i INT = 1, @c VARCHAR(50)\n"
                                          "SET @c = (SELECT TOP 1 cPersNombre FROM dbo.Persona WITH(NOLOCK) WHERE nId = @i)",
    "PRIMARY KEY de dos columnas": "DECLARE @i INT = 1, @c VARCHAR(50)\nCREATE TABLE #P (nId INT, nItem INT, c VARCHAR(50), PRIMARY KEY (nId, nItem))\n"
                                   "SET @c = (SELECT TOP 1 c FROM #P WHERE nId = @i)",
}


def _marca(sql):
    return REGLA in [h.regla for h in validar_estructura(sql)]


@unittest.skipUnless(DISPONIBLE, "Esta PC no tiene ScriptDom (viene con SSMS).")
class TopColumnaUnicaTest(unittest.TestCase):
    def test_columna_que_no_se_repite_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertFalse(_marca(sql), sql)

    def test_columna_que_puede_repetirse_se_sigue_marcando(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertTrue(_marca(sql), sql)


if __name__ == "__main__":
    unittest.main()
