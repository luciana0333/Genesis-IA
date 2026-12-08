"""
LIKE con el comodín al inicio cuando la misma columna ya se busca por su inicio en el mismo filtro (usuaria, 7 dic.,
CONTABILIDAD.PA_AsientoDNHistorico_Sel_LibroCajaMovimientoEfectivo): «M.cMovNro LIKE @cPeriodo + '%' AND … M.cMovNro
LIKE '%XXX3'». SQL Server busca en el índice con el periodo y el '%XXX3' solo revisa esas filas (probado en SQLEXPRESS:
52 lecturas contra 1094 sin el periodo). Si la columna solo tiene el '%…', o el otro filtro va en un OR, se sigue marcando.
"""
import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

DISPONIBLE = LECTOR_SCRIPTDOM.estado().get("disponible")
REGLA = "LIKE_COMODIN_INICIO"


def _marca(sql):
    return REGLA in [h.regla for h in validar_estructura(sql)]


_DECLARA = "DECLARE @cPeriodo VARCHAR(6) = '202401', @cSufijo VARCHAR(1) = '1', @cTexto VARCHAR(10) = 'X'\n"

NO_SE_MARCA = {
    "el caso real (el '%XXX3' dentro de un OR)": """SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK)
WHERE M.cMovNro LIKE @cPeriodo + '%' AND M.nMovFlag = 0
AND ((M.cOpeCod = '701107' AND M.cMovNro LIKE '%XXX' + @cSufijo) OR (M.cOpeCod = '701108' AND M.cMovNro LIKE '%XXX3'))""",
    "prefijo con texto fijo": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE '202401%' AND M.cMovNro LIKE '%XXX3'",
    "prefijo después del '%…'": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE '%XXX3' AND M.cMovNro LIKE @cPeriodo + '%'",
    "igualdad": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro = @cTexto AND M.cMovNro LIKE '%XXX3'",
    "rango con >= y <": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro >= '202401' AND M.cMovNro < '202402' AND M.cMovNro LIKE '%XXX3'",
    "BETWEEN": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro BETWEEN '202401' AND '202402' AND M.cMovNro LIKE '%XXX3'",
    "sin alias en el prefijo": "SELECT nMovNro FROM dbo.Mov WITH(NOLOCK) WHERE cMovNro LIKE @cPeriodo + '%' AND cMovNro LIKE '%XXX3'",
    "en el ON de un JOIN": """SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK)
INNER JOIN dbo.MovCta C WITH(NOLOCK) ON C.nMovNro = M.nMovNro AND C.cCtaContCod LIKE '1110%' AND C.cCtaContCod LIKE '%03'""",
}

SE_MARCA = {
    "solo el '%…'": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE '%XXX3' AND M.nMovFlag = 0",
    "el prefijo es de otra columna": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cOpeCod LIKE '70%' AND M.cMovNro LIKE '%XXX3'",
    "el prefijo es de la misma columna de otra tabla": """SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK)
INNER JOIN dbo.MovRef R WITH(NOLOCK) ON R.nMovNro = M.nMovNro WHERE R.cMovNro LIKE @cPeriodo + '%' AND M.cMovNro LIKE '%XXX3'""",
    "el prefijo va en un OR": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE @cPeriodo + '%' OR M.cMovNro LIKE '%XXX3'",
    "el otro LIKE también empieza con %": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE '%2024%' AND M.cMovNro LIKE '%XXX3'",
    "el otro patrón es una variable sola (puede traer %)": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro LIKE @cTexto AND M.cMovNro LIKE '%XXX3'",
    "NOT LIKE como prefijo": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro NOT LIKE '2024%' AND M.cMovNro LIKE '%XXX3'",
    "distinto (<>)": "SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK) WHERE M.cMovNro <> @cTexto AND M.cMovNro LIKE '%XXX3'",
    "el prefijo está en el WHERE de afuera y el '%…' en una subconsulta": """SELECT M.nMovNro FROM dbo.Mov M WITH(NOLOCK)
WHERE M.cMovNro LIKE @cPeriodo + '%' AND EXISTS (SELECT 1 FROM dbo.Mov X WITH(NOLOCK) WHERE X.cMovNro LIKE '%XXX3' AND X.nMovNro = M.nMovNro)""",
}


@unittest.skipUnless(DISPONIBLE, "Esta PC no tiene ScriptDom (viene con SSMS).")
class LikeComodinConInicioFijoTest(unittest.TestCase):
    def test_con_inicio_fijo_no_se_marca(self):
        for caso, consulta in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertFalse(_marca(_DECLARA + consulta), consulta)

    def test_sin_inicio_fijo_se_sigue_marcando(self):
        for caso, consulta in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertTrue(_marca(_DECLARA + consulta), consulta)


if __name__ == "__main__":
    unittest.main()
