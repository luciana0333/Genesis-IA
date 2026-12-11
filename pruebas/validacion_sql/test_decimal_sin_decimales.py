# -*- coding: utf-8 -*-
"""DECIMAL / NUMERIC sin decimales (usuaria, 10 dic., PRB10 dbo.PA_Ins_MovBaja «@nMontoVenta Decimal =0»). Probado en
SQLEXPRESS: 1250.75 queda en 1251 y 0.40 en 0. Pidió cubrir de una vez lo que debe salir y lo que no."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)

# Cuerpo del PA -> se marca.
SE_MARCA = [
    "DECLARE @nMonto DECIMAL = 10; SELECT @nMonto AS n",
    "DECLARE @nMonto NUMERIC; SET @nMonto = @nEntero; SELECT @nMonto AS n",
    "DECLARE @nMonto DEC; SET @nMonto = 1; SELECT @nMonto AS n",
    "DECLARE @nMonto DECIMAL(18) = 0; SELECT @nMonto AS n",                       # un solo número: también sin decimales
    "DECLARE @nValor DECIMAL = 0.00; SELECT @nValor AS n",
    "DECLARE @nValor DECIMAL; SELECT @nValor = nImporte FROM #T; SELECT @nValor AS n",
    "DECLARE @nValor DECIMAL; SET @nValor = @nReal; SELECT @nValor AS n",          # recibe un DECIMAL(18,2)
    "DECLARE @nValor DECIMAL; EXEC dbo.PA_Y @nSalida = @nValor OUTPUT; SELECT @nValor AS n",
    "DECLARE @nValor DECIMAL = 0; FETCH NEXT FROM cur INTO @nValor; SELECT @nValor AS n",
    "DECLARE @nTipoCambio DECIMAL = 3; SELECT @nTipoCambio AS n",                  # «Cambio» manda sobre «Tipo»
    "DECLARE @nTEA DECIMAL = 1; SELECT @nTEA AS n",
    "CREATE TABLE #T (nSaldo DECIMAL)",
    "CREATE TABLE #T (nSaldo NUMERIC(15) NULL)",
    "DECLARE @T TABLE (nImporte DECIMAL NOT NULL)",
    "ALTER TABLE #T ADD nInteres DECIMAL",
    "SELECT J.nMonto FROM OPENJSON(@cJson) WITH (nMonto DECIMAL '$.nMonto') J",
    "SELECT T.c.value('@MontoRemuneracion', 'DECIMAL') AS n FROM @x.nodes('/R') T(c)",
    "SELECT T.c.value('(Saldo/text())[1]', 'numeric(18)') AS n FROM @x.nodes('/R') T(c)",
    "SELECT CAST(nMonto AS DECIMAL) AS n FROM #T",
    "SELECT CONVERT(DECIMAL, A.nSaldo) AS n FROM #T A",
    "SELECT TRY_CAST(cValor AS NUMERIC) AS n FROM #T",                             # texto: puede traer decimales
    "SELECT TRY_CONVERT(DECIMAL, '1250.75') AS n",
    "SELECT CAST(nMonto AS DECIMAL) / 100 AS n FROM #T",
    "SELECT CAST(SUM(nMonto) AS DECIMAL) AS n FROM #T",
    "SELECT CAST(ISNULL(nMonto, 0) AS DECIMAL(18)) AS n FROM #T",
    "SELECT CAST(CASE WHEN n = 1 THEN nMonto ELSE 0 END AS DECIMAL) AS n FROM #T",
    "SELECT CAST(ROUND(nMonto, 2) AS DECIMAL) AS n FROM #T",
]
NO_SE_MARCA = [
    "DECLARE @nMonto DECIMAL(18,2) = 0; SELECT @nMonto AS n",
    "DECLARE @nMonto DECIMAL(18,0) = 0; SELECT @nMonto AS n",                      # escrito a propósito
    "DECLARE @nMonto MONEY = 0; SELECT @nMonto AS n",
    "DECLARE @nMovNro DECIMAL = 0; SELECT @nMovNro AS n",
    "DECLARE @nMovNro NUMERIC(18) = 0; SELECT @nMovNro AS n",
    "DECLARE @nCantidad DECIMAL = 1; SELECT @nCantidad AS n",
    "DECLARE @nDiasAtraso NUMERIC; SET @nDiasAtraso = DATEDIFF(DAY, @dIni, GETDATE()); SELECT @nDiasAtraso AS n",
    "DECLARE @nNroCuota DECIMAL = 1; SELECT @nNroCuota AS n",
    "DECLARE @nTotal DECIMAL; SET @nTotal = (SELECT COUNT(n) FROM #T); SELECT @nTotal AS n",  # solo recibe enteros
    "DECLARE @nTotal DECIMAL = 0; SELECT @nTotal = COUNT(n) FROM #T; SELECT @nTotal AS n",
    "DECLARE @nTotal DECIMAL; SET @nTotal = @@ROWCOUNT; SELECT @nTotal AS n",
    "CREATE TABLE #T (nId NUMERIC IDENTITY(1,1), nSaldo DECIMAL(18,2))",
    "CREATE TABLE #T (nMovNro NUMERIC(18))",
    "SELECT J.nMovNro FROM OPENJSON(@cJson) WITH (nMovNro DECIMAL '$.nMovNro') J",
    "SELECT T.c.value('@nMovNro', 'DECIMAL') AS n FROM @x.nodes('/R') T(c)",
    "SELECT T.c.value('@nMonto', 'DECIMAL(18,2)') AS n FROM @x.nodes('/R') T(c)",
    "SELECT CAST(COUNT(n) AS DECIMAL) / 3 AS n FROM #T",                           # entero convertido para dividir
    "SELECT CAST(@nEntero AS DECIMAL) AS n",
    "SELECT CAST(nOtro AS DECIMAL) / NULLIF(nTodo, 0) AS n FROM #T",
    "SELECT CAST(DATEDIFF(DAY, @dIni, GETDATE()) AS NUMERIC) AS n",
    "SELECT CAST(ROUND(nMonto, 0) AS DECIMAL) AS n FROM #T",                       # redondeo a propósito
    "SELECT CAST(FLOOR(nMonto) AS DECIMAL) AS n FROM #T",
    "SELECT CAST(nMonto AS DECIMAL(18,2)) AS n FROM #T",
    "SELECT CAST('150' AS DECIMAL) AS n",
    "SELECT n FROM #T -- DECIMAL\nWHERE c = 'DECIMAL'",
]


def _hallazgos(cuerpo, parametros=""):
    codigo = (f"CREATE PROCEDURE dbo.PA_X @nEntero INT, @nReal DECIMAL(18,2), @dIni DATE, @cJson VARCHAR(MAX), @x XML{parametros}"
              f"\nAS\nBEGIN\n{cuerpo};\nEND")
    return [h for h in validar_estructura(codigo) or [] if h.regla == "DECIMAL_SIN_DECIMALES"]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class DecimalSinDecimalesTest(unittest.TestCase):

    def test_se_marca(self):
        for cuerpo in SE_MARCA:
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual([h.severidad.value for h in _hallazgos(cuerpo)], ["medio"])

    def test_no_se_marca(self):
        for cuerpo in NO_SE_MARCA:
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual([h.mensaje for h in _hallazgos(cuerpo)], [])

    def test_parametros(self):
        for parametro, sale in ((", @nMontoVenta Decimal =0", True), (", @nValor NUMERIC", True), (", @nMonto DECIMAL(10)", True),
                                (", @nMovNro NUMERIC", False), (", @nValor DECIMAL(10)", False), (", @nMonto DECIMAL(10,4)", False)):
            with self.subTest(parametro=parametro):
                self.assertEqual(bool(_hallazgos("SELECT 1 AS n", parametro)), sale)

    def test_funcion_que_devuelve_decimal(self):
        for tipo, sale in (("DECIMAL", True), ("DECIMAL(18,2)", False), ("INT", False)):
            with self.subTest(tipo=tipo):
                codigo = f"CREATE FUNCTION dbo.FN_X (@n INT) RETURNS {tipo} AS\nBEGIN\nRETURN @n\nEND"
                reglas = [h.regla for h in validar_estructura(codigo) or []]
                self.assertEqual("DECIMAL_SIN_DECIMALES" in reglas, sale)

    def test_mensaje_de_uno(self):
        self.assertEqual(_hallazgos("SELECT 1 AS n", ", @nMontoVenta Decimal =0")[0].mensaje, (
            "Se identificó que @nMontoVenta se declara como DECIMAL sin indicar sus decimales. Se recomienda definirlos "
            "(ej.: DECIMAL(18,2)), ya que, sin ellos, SQL Server redondea a entero (1250.75 se guarda como 1251)."))

    def test_varios_en_una_sola_tarjeta(self):
        hallazgos = _hallazgos("DECLARE @nSaldo DECIMAL = 1\nSELECT CAST(nMonto AS NUMERIC) AS n, @nSaldo AS s FROM #T")
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].mensaje, (
            "Se identificaron 2 datos en DECIMAL o NUMERIC sin indicar sus decimales: @nSaldo y CAST(nMonto AS NUMERIC). "
            "Se recomienda definirlos (ej.: DECIMAL(18,2)), ya que, sin ellos, SQL Server redondea a entero (1250.75 se "
            "guarda como 1251)."))


if __name__ == "__main__":
    unittest.main()
