"""Ortografía dentro de nombres de columnas y parámetros, y sugerencias con letras faltantes."""

import unittest

from app.analizadores.ortografia import errores_en_nombre, sugerencias


class OrtografiaEnNombresTest(unittest.TestCase):
    def test_detecta_palabras_mal_escritas(self):
        self.assertEqual(errores_en_nombre("@cCorreoDestinario"), [("Destinario", ["Destinatario"])])
        self.assertEqual(errores_en_nombre("bActivoo"), [("Activoo", ["Activo"])])
        self.assertEqual(errores_en_nombre("dFechaRegsitro"), [("Regsitro", ["Registro"])])

    def test_abreviaturas_siglas_y_nombres_correctos_no_se_marcan(self):
        for nombre in ("nNumGarant", "cPersCodUsuario", "cCtaCod", "nTEAMinima", "nEnvioOpcionalEECCFisico",
                       "cCorrelacionIdTestimonio", "nSeguroDesgravamenMensual", "nTasaMoratorioAnual", "@jData",
                       "@profile_name", "@recipients"):
            with self.subTest(nombre=nombre):
                self.assertEqual(errores_en_nombre(nombre), [])


class SugerenciasTest(unittest.TestCase):
    def test_errores_tipicos(self):
        casos = {
            "Destinario": "Destinatario", "vencdos": "vencidos", "Cdigo": "Código", "clinete": "cliente",
            "logisitica": "logística", "descripcon": "descripción", "movimeinto": "movimiento",
            "garnatia": "garantía", "prestmo": "préstamo", "Desactiba": "Desactiva", "disponivle": "disponible",
        }
        for escrita, esperada in casos.items():
            with self.subTest(escrita=escrita):
                self.assertEqual(sugerencias(escrita), [esperada])


if __name__ == "__main__":
    unittest.main()


class AbreviaturasYCompuestasEnDescripcionesTest(unittest.TestCase):
    def test_palabras_del_nombre_documentado_no_se_marcan(self):
        from app.analizadores.ortografia import palabras_mal_escritas
        self.assertEqual(palabras_mal_escritas("Código de la Trx registrada.", {"@cCodTrx"}), [])
        self.assertEqual(palabras_mal_escritas("Identificador del microservicio.", {"@nMicroservicioId"}), [])

    def test_sin_vocales_es_abreviatura_y_prefijos_compuestos(self):
        from app.analizadores.ortografia import palabras_mal_escritas
        self.assertEqual(palabras_mal_escritas("Código Trx del registro Nro"), [])
        self.assertEqual(palabras_mal_escritas("Operación interbancaria multimoneda del microservicio"), [])

    def test_los_errores_reales_se_siguen_marcando(self):
        from app.analizadores.ortografia import palabras_mal_escritas
        self.assertEqual(palabras_mal_escritas("Código de la trasaccion", {"@cCodTrx"}),
                         [("trasaccion", ["transacción"])])


class PalabrasFormadasPorReglaTest(unittest.TestCase):
    """Palabras correctas que el diccionario es_PE no trae, formadas con reglas del español."""

    def test_adjetivos_en_ional_y_sustantivos_en_acion(self):
        from app.analizadores.ortografia import palabras_mal_escritas
        for texto in ("Tipo de cuota concesional", "Préstamos concesionales", "Aporte previsional",
                      "Registra la exoneración", "REGISTRA LA EXONERACION", "El financiamiento"):
            with self.subTest(texto=texto):
                self.assertEqual(palabras_mal_escritas(texto), [])

    def test_sugerencias_correctas(self):
        casos = {"concecional": "concesional", "previcional": "previsional", "exonerasion": "exoneración",
                 "transacion": "transacción"}
        for escrita, esperada in casos.items():
            with self.subTest(escrita=escrita):
                self.assertEqual(sugerencias(escrita), [esperada])


class NombresConPluralOSinEnieTest(unittest.TestCase):
    """Falsos positivos de la prueba real de la usuaria (30 nov., 215PSN2026_CREATE_TABLES)."""

    def test_el_plural_de_una_palabra_valida_no_es_error(self):
        from app.analizadores.ortografia import errores_en_nombre
        for nombre in ("nNumDesembolsos", "nNumCreditos", "nTotalOperaciones"):
            with self.subTest(nombre=nombre):
                self.assertEqual(errores_en_nombre(nombre), [])

    def test_la_n_en_lugar_de_la_enie_no_es_error(self):
        # En un nombre de objeto la ñ es un carácter especial: se escribe con n y no se marca.
        from app.analizadores.ortografia import errores_en_nombre
        for nombre in ("nSaldoPequena", "nAnio", "cContrasena", "nSaldoPequenas"):
            with self.subTest(nombre=nombre):
                self.assertEqual(errores_en_nombre(nombre), [])

    def test_los_errores_reales_se_siguen_marcando(self):
        from app.analizadores.ortografia import errores_en_nombre
        casos = {"nDiscapDispocisionCorporal": "Disposicion", "dFechaResgistro": "Registro",
                 "cTipoModena": "Moneda", "cCorreoDestinario": "Destinatario"}
        for nombre, esperada in casos.items():
            with self.subTest(nombre=nombre):
                self.assertEqual(errores_en_nombre(nombre)[0][1][0], esperada)
