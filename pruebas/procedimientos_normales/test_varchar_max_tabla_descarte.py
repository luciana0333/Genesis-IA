"""
VARCHAR(MAX) en una @T que solo descarta el resultado de un EXEC (usuaria, 7 dic.; FP4 del 1 dic.):
«DECLARE @Temp TABLE (cMovNro VARCHAR(MAX)) … INSERT INTO @Temp(cMovNro) EXEC sp_generamovnro …» en
TIB.PA_Mov_Ins_RetiroCargoInmediataExt. Nunca se lee, y un tamaño corto podría hacer fallar el INSERT … EXEC.
Procedimientos y Reportes. Si la @T se lee, o el VARCHAR(MAX) es de una variable, se sigue marcando.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLA = "VARCHAR_MAX_PROHIBIDO"


def _procedimiento(cuerpo):
    return f"ALTER PROCEDURE dbo.P @c VARCHAR(18) AS\nBEGIN\nSET NOCOUNT ON\nDECLARE @cMovNro VARCHAR(25)\n{cuerpo}\nEND"


def _reporte(cuerpo):
    return f"ALTER PROCEDURE dbo.PA_GDD_X_Sel @c VARCHAR(18) AS\nBEGIN\nSET NOCOUNT ON\nDECLARE @cMovNro VARCHAR(25)\n{cuerpo}\nEND"


MODULOS = (("Procedimientos", _procedimiento, verificar_procedimiento_normal), ("Reportes", _reporte, verificar_reporte))

EXEC = "EXEC sp_generamovnro @c, @c, @c, @cMovNro OUTPUT\n"
USO = "UPDATE dbo.Captaciones SET cUltimaActualizacion = @cMovNro WHERE cCtaCod = @c"

NO_SE_MARCA = {
    "el caso real (con lista de columnas)": f"DECLARE @Temp TABLE(\n\tcMovNro VARCHAR(MAX)\n)\nINSERT INTO @Temp(cMovNro)\n{EXEC}{USO}",
    "sin lista de columnas": f"DECLARE @Temp TABLE (cMovNro VARCHAR(MAX))\nINSERT INTO @Temp {EXEC}{USO}",
    "con AS y NVARCHAR": f"DECLARE @T AS TABLE (cMovNro NVARCHAR ( MAX ))\nINSERT @T EXECUTE dbo.sp_GeneraMovNro @c, @c, @c, @cMovNro OUTPUT\n{USO}",
}

SE_MARCA = {
    "la @T se lee": f"DECLARE @Temp TABLE (cMovNro VARCHAR(MAX))\nINSERT INTO @Temp(cMovNro)\n{EXEC}"
                    "SELECT m.nMovNro FROM dbo.Mov m WITH(NOLOCK) INNER JOIN @Temp t ON t.cMovNro = m.cMovNro",
    "la @T se llena con SELECT": "DECLARE @Temp TABLE (cMovNro VARCHAR(MAX))\n"
                                 "INSERT INTO @Temp(cMovNro) SELECT cMovNro FROM dbo.Mov WITH(NOLOCK) WHERE nMovNro = 1\n"
                                 "SELECT cMovNro FROM @Temp",
    "variable VARCHAR(MAX) al lado de la @T de descarte": "DECLARE @cGlosa VARCHAR(MAX) = @c\n"
                                 f"DECLARE @Temp TABLE (cMovNro VARCHAR(25))\nINSERT INTO @Temp(cMovNro)\n{EXEC}{USO}\n"
                                 "UPDATE dbo.Mov SET cMovDesc = @cGlosa WHERE cMovNro = @cMovNro",
    "otra @T que sí se lee junto a la de descarte": "DECLARE @Temp TABLE (cMovNro VARCHAR(MAX))\n"
                                 f"DECLARE @Lista TABLE (cDato VARCHAR(MAX))\nINSERT INTO @Temp(cMovNro)\n{EXEC}{USO}\n"
                                 "INSERT INTO @Lista (cDato) VALUES (@c)\nSELECT cDato FROM @Lista",
}


def _marca(armar, revisar, cuerpo):
    return REGLA in [h.regla for h in revisar(armar(cuerpo))]


class VarcharMaxTablaDescarteTest(unittest.TestCase):
    def test_tabla_de_descarte_no_se_marca(self):
        for modulo, armar, revisar in MODULOS:
            for caso, cuerpo in NO_SE_MARCA.items():
                with self.subTest(modulo=modulo, caso=caso):
                    self.assertFalse(_marca(armar, revisar, cuerpo), cuerpo)

    def test_lo_demas_se_sigue_marcando(self):
        for modulo, armar, revisar in MODULOS:
            for caso, cuerpo in SE_MARCA.items():
                with self.subTest(modulo=modulo, caso=caso):
                    self.assertTrue(_marca(armar, revisar, cuerpo), cuerpo)


if __name__ == "__main__":
    unittest.main()
