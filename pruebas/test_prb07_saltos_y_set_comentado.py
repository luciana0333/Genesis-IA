"""PRB07 RIESGOS.Pa_Sel_Rep4A (usuaria, 9 dic.).

- Archivo con saltos solo «\\r»: sin normalizar, un «--» comentaba el resto del archivo y no salía ninguna buena
  práctica. Se cambia cada «\\r» suelto por «\\n» (un carácter por otro; «\\r\\n» queda igual).
- «--SET NOCOUNT ON» comentado es código comentado (Procedimientos y Reportes).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.saltos_linea import normalizar_saltos
from app.bitbucket.codificacion import decodificar

CR = chr(13)
LF = chr(10)


def _reglas(hallazgos, regla):
    return [h for h in hallazgos if h.regla == regla]


def _pa(lineas, salto=LF):
    return salto.join(["CREATE PROCEDURE dbo.PA_X AS", "BEGIN"] + lineas + ["END"])


class TestNormalizarSaltos(unittest.TestCase):
    def test_retorno_suelto_pasa_a_salto(self):
        self.assertEqual(normalizar_saltos("a" + CR + "b"), "a" + LF + "b")

    def test_crlf_queda_igual(self):
        texto = "a" + CR + LF + "b"
        self.assertEqual(normalizar_saltos(texto), texto)

    def test_mezcla_conserva_el_largo(self):
        texto = "a" + CR + "b" + CR + LF + "c" + CR
        resultado = normalizar_saltos(texto)
        self.assertEqual(resultado, "a" + LF + "b" + CR + LF + "c" + LF)
        self.assertEqual(len(resultado), len(texto))  # no se corren posiciones ni líneas

    def test_vacio_y_sin_retorno(self):
        self.assertEqual(normalizar_saltos(""), "")
        self.assertEqual(normalizar_saltos("a" + LF + "b"), "a" + LF + "b")

    def test_bitbucket_normaliza_al_leer(self):
        texto, _ = decodificar(("a" + CR + "b").encode("utf-8"))
        self.assertEqual(texto, "a" + LF + "b")


class TestArchivoSoloConRetorno(unittest.TestCase):
    LINEAS = ["--SELECT a FROM dbo.T", "DECLARE @nSinUso INT", "SELECT c.cCod FROM dbo.Cta c WITH (NOLOCK)"]

    def test_normalizado_detecta_igual_que_con_saltos_normales(self):
        normal = verificar_procedimiento_normal(_pa(self.LINEAS))
        solo_cr = verificar_procedimiento_normal(normalizar_saltos(_pa(self.LINEAS, CR)))
        self.assertEqual([(h.regla, h.linea) for h in solo_cr], [(h.regla, h.linea) for h in normal])
        self.assertTrue(_reglas(solo_cr, "VARIABLE_DECLARADA_SIN_USO"))
        self.assertEqual(_reglas(solo_cr, "CODIGO_SQL_COMENTADO")[0].linea, 3)


class TestSetComentado(unittest.TestCase):
    def _comentado(self, comentario, analizar=verificar_procedimiento_normal):
        return _reglas(analizar(_pa([comentario, "SELECT 1"])), "CODIGO_SQL_COMENTADO")

    def test_set_nocount_on_y_off(self):
        for comentario in ("--SET NOCOUNT ON", "--SET NOCOUNT OFF", "-- SET NOCOUNT ON;", "--set xact_abort on"):
            with self.subTest(comentario):
                self.assertEqual(len(self._comentado(comentario)), 1)

    def test_explicacion_no_es_codigo(self):
        self.assertEqual(self._comentado("-- SET NOCOUNT ON para que no devuelva el conteo de filas"), [])

    def test_otra_palabra_no_es_opcion(self):
        self.assertEqual(self._comentado("--SET NOCOUNT"), [])

    def test_tambien_en_reportes(self):
        # Aprobado para los dos módulos (usuaria, 9 dic.).
        self.assertEqual(len(self._comentado("--SET NOCOUNT ON", verificar_reporte)), 1)
        self.assertEqual(self._comentado("-- SET NOCOUNT ON para que no devuelva el conteo", verificar_reporte), [])

    def test_reportes_sigue_sin_if_en_bloque(self):
        # El «/* IF … */» comentado sigue solo en Procedimientos (no aprobado para Reportes).
        self.assertEqual(self._comentado("/* IF (@n = 0) BEGIN SELECT 1 END */", verificar_reporte), [])


if __name__ == "__main__":
    unittest.main()
