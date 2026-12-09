"""Falsos positivos de la carpeta PRB09 de Bitbucket (COLOCACIONES.FluCredAprb_InsDatos_SP; usuaria, 9 dic.).

CASE sin ELSE que nunca llega al ELSE:
- L1493: WHEN DAY(@a) = DAY(@b) … > … < : los WHEN cubren «menor», «igual» y «mayor» de los mismos dos valores.
- L1182: WHEN @bDev = 1 … WHEN @bSeg = 1 … WHEN @bDev = 0 AND @bSeg = 0: variables BIT que nunca quedan NULL
  (declaradas con 0 o 1 y que solo reciben 0 o 1) y toda combinación cae en un WHEN.
Cada caso trae su contraparte: lo que sí puede dar NULL se sigue marcando.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _case(codigo):
    return [h for h in validar_estructura(codigo) or [] if h.regla == "CASE_SIN_ELSE"]


def _pa(cuerpo, parametros=""):
    return f"CREATE PROCEDURE dbo.PA_X {parametros} AS\nBEGIN\nSET NOCOUNT ON;\n{cuerpo}\nEND"


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestCaseConLasTresComparaciones(unittest.TestCase):
    def _codigo(self, cuandos):
        return _pa("DECLARE @dVig DATE = GETDATE(), @dVenc DATE = GETDATE(), @dFin DATE\n"
                   f"SET @dFin = (CASE {cuandos} END)\nSELECT @dFin")

    def test_igual_mayor_menor_no_se_observa(self):
        self.assertEqual(_case(self._codigo(
            "WHEN DAY(@dVig) = DAY(@dVenc) THEN @dVenc "
            "WHEN DAY(@dVig) > DAY(@dVenc) THEN DATEADD(MM, 1, @dVig) "
            "WHEN DAY(@dVig) < DAY(@dVenc) THEN DATEADD(MM, 2, @dVig)")), [])

    def test_lados_invertidos_y_mayor_o_igual_no_se_observa(self):
        self.assertEqual(_case(self._codigo(
            "WHEN DAY(@dVig) >= DAY(@dVenc) THEN @dVenc WHEN DAY(@dVenc) > DAY(@dVig) THEN @dVig")), [])

    def test_falta_una_comparacion_se_observa(self):
        self.assertEqual(len(_case(self._codigo(
            "WHEN DAY(@dVig) = DAY(@dVenc) THEN @dVenc WHEN DAY(@dVig) > DAY(@dVenc) THEN @dVig"))), 1)

    def test_valores_distintos_se_observa(self):
        self.assertEqual(len(_case(self._codigo(
            "WHEN DAY(@dVig) = DAY(@dVenc) THEN @dVenc WHEN DAY(@dVig) > 15 THEN @dVig "
            "WHEN DAY(@dVig) < DAY(@dVenc) THEN @dVig"))), 1)

    def test_columna_igual_y_distinto_se_observa(self):
        # La columna puede ser NULL (LEFT JOIN): el NULL llega al ELSE (Motor_CalcularConfiguracion L1706).
        codigo = _pa("SELECT CASE WHEN g.nTipo = 2 THEN 1 WHEN g.nTipo <> 2 THEN 0 END" + chr(10) +
                     "FROM dbo.A a WITH (NOLOCK) LEFT JOIN dbo.G g WITH (NOLOCK) ON g.cCta = a.cCta")
        self.assertEqual(len(_case(codigo)), 1)

    def test_columna_igual_mayor_menor_se_observa(self):
        codigo = _pa("SELECT CASE WHEN a.n = a.m THEN 1 WHEN a.n > a.m THEN 2 WHEN a.n < a.m THEN 3 END FROM dbo.A a WITH (NOLOCK)")
        self.assertEqual(len(_case(codigo)), 1)


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class TestCaseConBitsSiempreConValor(unittest.TestCase):
    CUANDOS = ("WHEN @bDev = 1 THEN 2 WHEN @bSeg = 1 THEN 1 WHEN @bDev = 0 AND @bSeg = 0 THEN 0")

    def _codigo(self, declaracion="DECLARE @bSeg BIT = 0, @bDev BIT = 0", asignaciones="", cuandos=None, parametros=""):
        return _pa(f"{declaracion}\n"
                   "IF EXISTS (SELECT 1 FROM dbo.T WITH (NOLOCK)) SET @bDev = 1\n"
                   f"IF EXISTS (SELECT 2 FROM dbo.T WITH (NOLOCK)) SET @bSeg = 1\n{asignaciones}\n"
                   f"UPDATE dbo.C SET nTipo = CASE {cuandos or self.CUANDOS} END WHERE cCtaCod = '1'", parametros)

    def test_caso_real_no_se_observa(self):
        self.assertEqual(_case(self._codigo()), [])

    def test_valor_en_el_lado_izquierdo_no_se_observa(self):
        self.assertEqual(_case(self._codigo(
            cuandos="WHEN 1 = @bDev THEN 2 WHEN 1 = @bSeg THEN 1 WHEN 0 = @bDev AND 0 = @bSeg THEN 0")), [])

    def test_combinacion_sin_cubrir_se_observa(self):
        self.assertEqual(len(_case(self._codigo(cuandos="WHEN @bDev = 1 THEN 2 WHEN @bSeg = 1 THEN 1"))), 1)

    def test_bit_sin_valor_inicial_se_observa(self):
        self.assertEqual(len(_case(self._codigo(declaracion="DECLARE @bSeg BIT, @bDev BIT = 0"))), 1)

    def test_bit_que_recibe_una_columna_se_observa(self):
        self.assertEqual(len(_case(self._codigo(
            asignaciones="SELECT @bSeg = bActivo FROM dbo.T WITH (NOLOCK)"))), 1)

    def test_bit_que_recibe_un_output_se_observa(self):
        self.assertEqual(len(_case(self._codigo(asignaciones="EXEC dbo.PA_Y @bSeg OUTPUT"))), 1)

    def test_bit_parametro_se_observa(self):
        self.assertEqual(len(_case(self._codigo(declaracion="DECLARE @bDev BIT = 0",
                                                parametros="(@bSeg BIT = 0)"))), 1)

    def test_variable_que_no_es_bit_se_observa(self):
        self.assertEqual(len(_case(self._codigo(declaracion="DECLARE @bSeg INT = 0, @bDev BIT = 0"))), 1)


if __name__ == "__main__":
    unittest.main()
