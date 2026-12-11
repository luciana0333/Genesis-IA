"""Diccionarios (usuaria, 11 dic.): si el script usa BEGIN TRANSACTION, tiene que tener su COMMIT y su ROLLBACK."""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas
from app.analizadores.transaccion_diccionario import transacciones_incompletas

EXEC = ("EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Procedimiento que registra el pago.', "
        "@level0type=N'SCHEMA', @level0name=N'dbo', @level1type=N'PROCEDURE', @level1name=N'PA_Pago_Ins'\n")
EXEC_TABLA = ("EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Tabla que almacena los pagos.', "
              "@level0type=N'SCHEMA', @level0name=N'dbo', @level1type=N'TABLE', @level1name=N'Pago'\n"
              "EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Identificador del pago.', "
              "@level0type=N'SCHEMA', @level0name=N'dbo', @level1type=N'TABLE', @level1name=N'Pago', "
              "@level2type=N'COLUMN', @level2name=N'nPagoId'\n")


def _script(cuerpo, commit=True, rollback=True, begin=True):
    return ("BEGIN TRY\n" + ("BEGIN TRANSACTION PROCESO\n" if begin else "") + cuerpo
            + ("COMMIT TRANSACTION PROCESO\n" if commit else "") + "END TRY\nBEGIN CATCH\n"
            + ("ROLLBACK TRANSACTION PROCESO\n" if rollback else "") + "SELECT ERROR_MESSAGE()\nEND CATCH\n")


class TransaccionDelDiccionario(unittest.TestCase):
    def test_casos(self):
        casos = {
            "completa": (_script(EXEC), []),
            "sin transacción": (EXEC, []),
            "sin transacción, con TRY": (_script(EXEC, False, False, False), []),
            "sin COMMIT": (_script(EXEC, commit=False), [(2, ["COMMIT"])]),
            "sin ROLLBACK": (_script(EXEC, rollback=False), [(2, ["ROLLBACK"])]),
            "sin los dos": (_script(EXEC, False, False), [(2, ["COMMIT", "ROLLBACK"])]),
            "BEGIN TRAN corto": (_script(EXEC).replace("BEGIN TRANSACTION PROCESO", "BEGIN TRAN"), []),
            "COMMIT solo dentro de un comentario": (_script(EXEC, commit=False).replace("SELECT ERROR", "-- COMMIT\nSELECT ERROR"), [(2, ["COMMIT"])]),
            "COMMIT solo dentro de un texto": (_script(EXEC.replace("el pago", "el COMMIT"), commit=False), [(2, ["COMMIT"])]),
            "dos bloques con GO, el segundo sin COMMIT": (_script(EXEC) + "GO\n" + _script(EXEC, commit=False), [(12, ["COMMIT"])]),
            "anidada bien cerrada": ("BEGIN TRAN\nBEGIN TRAN\n" + EXEC + "COMMIT\nCOMMIT\nIF @@TRANCOUNT > 0 ROLLBACK\n", []),
            "primer bloque sin COMMIT, segundo sin ROLLBACK": (_script(EXEC, commit=False) + "GO\n" + _script(EXEC, rollback=False),
                                                               [(2, ["COMMIT"]), (11, ["ROLLBACK"])]),
            "dos bloques sin GO, el primero sin COMMIT": (_script(EXEC, commit=False) + _script(EXEC), [(2, ["COMMIT"])]),
            "sin TRY/CATCH, dos transacciones con GO": ("BEGIN TRAN\n" + EXEC + "COMMIT\nGO\nBEGIN TRAN\n" + EXEC + "COMMIT\n",
                                                        [(1, ["ROLLBACK"]), (5, ["ROLLBACK"])]),
            "ROLLBACK fuera del bloque no cuenta": (_script(EXEC, rollback=False) + "GO\nROLLBACK\n", [(2, ["ROLLBACK"])]),
            "anidada con un COMMIT de menos": ("BEGIN TRAN\nBEGIN TRAN\n" + EXEC + "COMMIT\nROLLBACK\n", [(1, ["COMMIT"])]),
        }
        for nombre, (texto, esperado) in casos.items():
            with self.subTest(nombre):
                self.assertEqual(transacciones_incompletas(texto), esperado)

    def test_comilla_sin_cerrar_no_inventa_nada(self):
        self.assertEqual(transacciones_incompletas(_script(EXEC.replace("pago.'", "pago."))), [])

    def test_sale_en_procedimientos_funciones_y_tablas(self):
        pa = "CREATE PROCEDURE dbo.PA_Pago_Ins\nAS"
        hallazgo = [h for h in verificar_diccionario(pa, _script(EXEC, commit=False)) if h.regla == "TRANSACCION_INCOMPLETA"][0]
        self.assertEqual((hallazgo.severidad.value, hallazgo.linea, hallazgo.seccion), ("alto", 2, "diccionario"))
        self.assertEqual(hallazgo.mensaje, (
            "Se identificó que el script del diccionario abre una transacción (BEGIN TRANSACTION) sin COMMIT. Se "
            "recomienda cerrar cada transacción con COMMIT al terminar y con ROLLBACK en el CATCH, ya que sin el COMMIT "
            "la transacción queda abierta, bloquea las tablas y las descripciones no se guardan."))
        funcion = verificar_diccionario("CREATE FUNCTION dbo.FN_Pago (@n INT) RETURNS INT", _script(
            EXEC.replace("PROCEDURE", "FUNCTION").replace("PA_Pago_Ins", "FN_Pago").replace("Procedimiento", "Función"),
            rollback=False), "funcion")
        self.assertIn("TRANSACCION_INCOMPLETA", [h.regla for h in funcion])
        tabla = verificar_diccionario_tablas("CREATE TABLE dbo.Pago (nPagoId INT NOT NULL)", _script(EXEC_TABLA, False, False))
        self.assertIn("sin COMMIT ni ROLLBACK", [h for h in tabla if h.regla == "TRANSACCION_INCOMPLETA"][0].mensaje)
        for completo in (verificar_diccionario(pa, _script(EXEC)), verificar_diccionario_tablas(
                "CREATE TABLE dbo.Pago (nPagoId INT NOT NULL)", _script(EXEC_TABLA))):
            self.assertNotIn("TRANSACCION_INCOMPLETA", [h.regla for h in completo])

    def test_varias_en_una_sola_observacion(self):
        pa = "CREATE PROCEDURE dbo.PA_Pago_Ins\nAS"
        dicc = _script(EXEC, commit=False) + "GO\n" + _script(EXEC.replace("PA_Pago_Ins'", "PA_Pago_Ins' --"), rollback=False)
        [hallazgo] = [h for h in verificar_diccionario(pa, dicc) if h.regla == "TRANSACCION_INCOMPLETA"]
        self.assertEqual(hallazgo.lineas, [2, 11])
        self.assertIn("2 transacciones (BEGIN TRANSACTION) incompletas", hallazgo.mensaje)
        self.assertIn("línea 2: sin COMMIT; línea 11: sin ROLLBACK", hallazgo.mensaje)


if __name__ == "__main__":
    unittest.main()
