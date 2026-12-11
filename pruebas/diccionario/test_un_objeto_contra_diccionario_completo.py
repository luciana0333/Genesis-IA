"""Un solo PA o una sola tabla contra el diccionario completo (usuaria, 11 dic., PRB10 80PSA2026): los otros, aunque se
le parezcan, tienen su propia documentación y no son el nombre mal escrito."""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas
from app.analizadores.ortografia import palabras_mal_escritas


def _exec(tipo, objeto, valor, elemento=None, tipo_elemento=None):
    nivel2 = f", @level2type=N'{tipo_elemento}', @level2name=N'{elemento}'" if elemento else ""
    return (f"EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'{valor}', @level0type=N'SCHEMA', "
            f"@level0name=N'Logistica', @level1type=N'{tipo}', @level1name=N'{objeto}'{nivel2}\n")


def _pa(nombre, *parametros):
    return _exec("PROCEDURE", nombre, f"Procedimiento que atiende {nombre}.") + "".join(
        _exec("PROCEDURE", nombre, f"Dato {i} de {nombre}.", p, "PARAMETER") for i, p in enumerate(parametros))


def _tabla(nombre, *columnas, descripcion=True):
    return (_exec("TABLE", nombre, f"Tabla que almacena {nombre}.") if descripcion else "") + "".join(
        _exec("TABLE", nombre, f"Identificador {i} de la tabla.", c, "COLUMN") for i, c in enumerate(columnas))


DD_PA = (_pa("PA_SiniestroDetalle_Del_Siniestro", "@nSiniestroId")
         + _pa("PA_SiniestroDetalle_Del_FinalizarSiniestro", "@nSiniestroId", "@cUsuario")
         + _pa("PA_SiniestroDetalle_Upd_Siniestro", "@cJSONDataActualizar"))
SQL_PA = "{} PROCEDURE Logistica.PA_SiniestroDetalle_Del_Siniestro\n(\n\t@nSiniestroId INT\n)\nAS"
SQL_TABLA = "CREATE TABLE Logistica.Envio (nEnvioId INT NOT NULL, cPeriodo VARCHAR(6) NOT NULL)"


class UnObjetoContraElDiccionarioCompleto(unittest.TestCase):
    def _fuera(self, hallazgos, regla):
        return next(h for h in hallazgos if h.regla == regla)

    def test_procedimiento_con_nombres_parecidos(self):
        for verbo in ("CREATE", "ALTER"):
            with self.subTest(verbo):
                hallazgos = verificar_diccionario(SQL_PA.format(verbo), DD_PA)
                reglas = {h.regla for h in hallazgos}
                self.assertFalse(reglas & {"NOMBRE_NO_COINCIDE", "PARAMETRO_NO_EXISTE", "PARAMETRO_NOMBRE_INCORRECTO"}, reglas)
                fuera = self._fuera(hallazgos, "PROCEDIMIENTO_FUERA_DEL_SCRIPT")
                self.assertEqual([(g["nombre"], g["tipo"], g["tituloDetalle"], g["etiquetas"]) for g in fuera.grupos], [
                    ("PA_SiniestroDetalle_Del_FinalizarSiniestro", "Procedimiento", "Líneas", ["3", "4", "5"]),
                    ("PA_SiniestroDetalle_Upd_Siniestro", "Procedimiento", "Líneas", ["6", "7"])])

    def test_nombre_mal_escrito_se_sigue_marcando(self):
        malo = "PA_SiniestroDetalle_Del_Siniestr"
        casos = {"en el parámetro": _pa("PA_SiniestroDetalle_Del_Siniestro") + _pa(malo, "@nSiniestroId").split("\n", 1)[1],
                 "en la descripción": _pa(malo) + _pa("PA_SiniestroDetalle_Del_Siniestro", "@nSiniestroId").split("\n", 1)[1],
                 "en todo": _pa(malo, "@nSiniestroId")}
        for nombre, diccionario in casos.items():
            with self.subTest(nombre):
                self.assertIn("NOMBRE_NO_COINCIDE", {h.regla for h in verificar_diccionario(SQL_PA.format("CREATE"), diccionario)})

    def test_tabla_y_su_historico(self):
        for descripcion in (True, False):  # ControlEnvioAlertaSiniestro y su Hist: ninguna con descripción de tabla
            with self.subTest(descripcion=descripcion):
                diccionario = (_tabla("Envio", "nEnvioId", "cPeriodo", descripcion=descripcion)
                               + _tabla("EnvioHist", "nEnvioHistId", "nEnvioId", "cPeriodo", descripcion=descripcion)
                               + _tabla("Envios", "nEnvioId", "cOtro", descripcion=descripcion))
                hallazgos = verificar_diccionario_tablas(SQL_TABLA, diccionario)
                reglas = {h.regla for h in hallazgos}
                self.assertFalse(reglas & {"NOMBRE_TABLA_NO_COINCIDE", "COLUMNA_NO_EXISTE", "COLUMNA_NOMBRE_INCORRECTO", "DESCRIPCION_REPETIDA"}, reglas)
                self.assertEqual("TABLA_SIN_DESCRIPCION" in reglas, not descripcion)
                self.assertEqual([g["nombre"] for g in self._fuera(hallazgos, "TABLA_FUERA_DEL_SCRIPT").grupos], ["EnvioHist", "Envios"])

    def test_tabla_mal_escrita_se_sigue_marcando(self):
        diccionario = _tabla("Envio", "nEnvioId") + _tabla("Envios", "cPeriodo", descripcion=False)
        self.assertIn("NOMBRE_TABLA_NO_COINCIDE", {h.regla for h in verificar_diccionario_tablas(SQL_TABLA, diccionario)})

    def test_registral_y_proforma_son_palabras_correctas(self):
        self.assertEqual(palabras_mal_escritas("Indica la partida registral y la proforma de reposicion", set()), [])


if __name__ == "__main__":
    unittest.main()
