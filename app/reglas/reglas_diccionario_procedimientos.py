# -*- coding: utf-8 -*-
"""Reglas para diccionario de procedimientos."""

from app.reglas.reglas_base import ReglaDiccionario

REGLAS_DICCIONARIO_PROCEDIMIENTOS = {
    "PROCEDIMIENTO_DUPLICADO": ReglaDiccionario(
        codigo="PROCEDIMIENTO_DUPLICADO",
        nombre="Procedimiento duplicado en el script",
        severidad="critico",
        descripcion="El mismo procedimiento se crea dos veces (dos CREATE PROCEDURE); SQL Server falla en el segundo (error 2714).",
        alcance="procedimiento",
        activo=True,
    ),
    "OBJETO_SIN_ESQUEMA": ReglaDiccionario(
        codigo="OBJETO_SIN_ESQUEMA",
        nombre="Procedimiento sin esquema",
        severidad="alto",
        descripcion="El procedimiento indica su esquema en el CREATE o ALTER (ej.: dbo.PA_Cliente_Sel_PorId).",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_SIN_PREFIJO_PA": ReglaDiccionario(
        codigo="PROCEDIMIENTO_SIN_PREFIJO_PA",
        nombre="Nombre sin prefijo PA_",
        severidad="alto",
        descripcion="Al crear el procedimiento, su nombre empieza con PA_ (PA_Tabla_Acción_Finalidad).",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_NOMBRE_INCOMPLETO": ReglaDiccionario(
        codigo="PROCEDIMIENTO_NOMBRE_INCOMPLETO",
        nombre="Nombre de procedimiento incompleto",
        severidad="alto",
        descripcion="Al crear el procedimiento, su nombre indica la tabla y la acción.",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_ACCION_SIN_SEPARAR": ReglaDiccionario(
        codigo="PROCEDIMIENTO_ACCION_SIN_SEPARAR",
        nombre="Acción sin separar",
        severidad="alto",
        descripcion="La acción va separada de la finalidad con guion bajo (PA_Registro_Sel_Ejecuciones).",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_ACCION_NO_ABREVIADA": ReglaDiccionario(
        codigo="PROCEDIMIENTO_ACCION_NO_ABREVIADA",
        nombre="Acción sin abreviar",
        severidad="alto",
        descripcion="Las acciones estándar usan la abreviatura del manual: Sel, Upd, Ins, Del.",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_SIN_ACCION": ReglaDiccionario(
        codigo="PROCEDIMIENTO_SIN_ACCION",
        nombre="Nombre sin acción",
        severidad="alto",
        descripcion="Después de la tabla va la acción: Sel, Upd, Ins, Del o un verbo (personalizado).",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "PROCEDIMIENTO_TABLA_SEPARADA": ReglaDiccionario(
        codigo="PROCEDIMIENTO_TABLA_SEPARADA",
        nombre="Tabla separada con guion bajo en el nombre",
        severidad="alto",
        descripcion="En PA_Tabla_Acción_Finalidad la tabla va sin guion bajo (PA_GarantiaTestimonio_Upd_...).",
        alcance="procedimiento",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Procedimientos (y Reportes); aquí solo va lo del diccionario.
        activo=False,
    ),
    "DOCUMENTACION_COLUMNAS_FUNCION": ReglaDiccionario(
        codigo="DOCUMENTACION_COLUMNAS_FUNCION",
        nombre="Documentación de columnas de la función",
        severidad="bajo",
        descripcion="Se documentan las columnas que devuelve una función (N'COLUMN'); según el estándar solo se "
                    "documentan la función y sus parámetros.",
        alcance="procedimiento",
        activo=True,
    ),
    "TIPO_NIVEL_INCORRECTO": ReglaDiccionario(
        codigo="TIPO_NIVEL_INCORRECTO",
        nombre="Tipo de nivel incorrecto",
        severidad="alto",
        descripcion="En el diccionario de un procedimiento, @level2type debe ser PARAMETER.",
        alcance="procedimiento",
        activo=True,
    ),
    "PARAMETRO_NO_EXISTE": ReglaDiccionario(
        codigo="PARAMETRO_NO_EXISTE",
        nombre="Parámetro documentado que no existe",
        severidad="critico",
        descripcion="Se documenta un parámetro que el procedimiento no declara: el script del diccionario falla.",
        alcance="procedimiento",
        activo=True,
    ),
    "PARAMETRO_NOMBRE_INCORRECTO": ReglaDiccionario(
        codigo="PARAMETRO_NOMBRE_INCORRECTO",
        nombre="Parámetro documentado con nombre incorrecto",
        severidad="critico",
        descripcion="Se documenta un parámetro que no existe, pero el procedimiento tiene uno con el mismo nombre y otro prefijo (@cCodAge / @nCodAge).",
        alcance="procedimiento",
        activo=True,
    ),
    "PARAMETROS_INCOMPLETOS": ReglaDiccionario(
        codigo="PARAMETROS_INCOMPLETOS",
        nombre="Sentencia incompleta",
        severidad="alto",
        descripcion="A la sentencia sp_addextendedproperty le faltan datos obligatorios (@name, @value, niveles).",
        alcance="procedimiento",
        activo=True,
    ),
    "SINTAXIS_DICCIONARIO": ReglaDiccionario(
        codigo="SINTAXIS_DICCIONARIO",
        nombre="Error de sintaxis en el diccionario",
        severidad="critico",
        descripcion="El script del diccionario tiene errores de escritura y SQL Server no lo podría ejecutar.",
        alcance="procedimiento",
        activo=True,
    ),
    "NOMBRE_PROPIEDAD_INCORRECTO": ReglaDiccionario(
        codigo="NOMBRE_PROPIEDAD_INCORRECTO",
        nombre="Nombre de propiedad mal escrito",
        severidad="alto",
        descripcion=(
            "El nombre de la propiedad parece MS_Description pero está mal escrito (MS_Descripcion, "
            "Descripcion...): la descripción no se reconoce como la del diccionario."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "DOCUMENTACION_DUPLICADA": ReglaDiccionario(
        codigo="DOCUMENTACION_DUPLICADA",
        nombre="Documentación duplicada",
        severidad="alto",
        descripcion="El mismo procedimiento o parámetro se documenta más de una vez con sp_addextendedproperty; SQL Server rechaza la segunda.",
        alcance="procedimiento",
        activo=True,
    ),
    "ESQUEMA_NO_COINCIDE": ReglaDiccionario(
        codigo="ESQUEMA_NO_COINCIDE",
        nombre="Esquema no coincide",
        severidad="alto",
        descripcion="El esquema documentado en @level0name no coincide con el esquema real del objeto.",
        alcance="procedimiento",
        activo=True,
    ),
    "NOMBRE_VACIO": ReglaDiccionario(
        codigo="NOMBRE_VACIO",
        nombre="Nombre vacío en el diccionario",
        severidad="alto",
        descripcion="@level0name, @level1name o @level2name no pueden ir vacíos (N''): deben indicar el "
                    "esquema, el procedimiento o el parámetro documentado.",
        alcance="procedimiento",
        activo=True,
    ),
    "PROCEDIMIENTO_FUERA_DEL_SCRIPT": ReglaDiccionario(
        codigo="PROCEDIMIENTO_FUERA_DEL_SCRIPT",
        nombre="Procedimiento documentado que no está en el script",
        severidad="medio",
        descripcion=(
            "Con varios procedimientos, el diccionario documenta uno cuyo CREATE/ALTER no está en el script: "
            "no se puede revisar su documentación."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "NOMBRE_NO_COINCIDE": ReglaDiccionario(
        codigo="NOMBRE_NO_COINCIDE",
        nombre="Nombre del procedimiento no coincide",
        severidad="alto",
        descripcion="El nombre documentado en @level1name no coincide con el nombre real del objeto.",
        alcance="procedimiento",
        activo=True,
    ),
    "PARAMETRO_SIN_DESCRIPCION": ReglaDiccionario(
        codigo="PARAMETRO_SIN_DESCRIPCION",
        nombre="Parámetro sin descripción",
        severidad="medio",
        descripcion="Un parámetro declarado en el procedimiento no tiene descripción en el diccionario.",
        alcance="procedimiento",
        activo=True,
    ),
    "PARAMETRO_FALTANTE": ReglaDiccionario(
        codigo="PARAMETRO_FALTANTE",
        nombre="Parámetro no documentado",
        severidad="alto",
        descripcion="El parámetro declarado falta en el diccionario. Solo CREATE PROCEDURE (en ALTER se pide validar).",
        alcance="procedimiento",
        activo=True,
    ),
    "PROCEDIMIENTO_SIN_DESCRIPCION": ReglaDiccionario(
        codigo="PROCEDIMIENTO_SIN_DESCRIPCION",
        nombre="Procedimiento no documentado",
        severidad="alto",
        descripcion="El procedimiento no tiene una descripción válida a nivel PROCEDURE en el diccionario. Alto en CREATE PROCEDURE; medio en ALTER.",
        alcance="procedimiento",
        activo=True,
    ),
    "DESCRIPCION_VACIA": ReglaDiccionario(
        codigo="DESCRIPCION_VACIA",
        nombre="Descripción de parámetro vacía",
        severidad="medio",
        descripcion="El parámetro figura en el diccionario, pero no cuenta con una descripción.",
        alcance="procedimiento",
        activo=True,
    ),
    "DESCRIPCION_PROCEDIMIENTO_VACIA": ReglaDiccionario(
        codigo="DESCRIPCION_PROCEDIMIENTO_VACIA",
        nombre="Procedimiento sin descripción",
        severidad="medio",
        descripcion="El diccionario del procedimiento está documentado, pero su descripción está vacía.",
        alcance="procedimiento",
        activo=True,
    ),
    "PALABRA_REPETIDA": ReglaDiccionario(
        codigo="PALABRA_REPETIDA",
        nombre="Palabra repetida en la descripción",
        severidad="bajo",
        descripcion="La misma palabra aparece dos veces seguidas en una descripción («de de»).",
        alcance="procedimiento",
        activo=True,
    ),
    "DESCRIPCION_SIN_FORMATO_ESTANDAR": ReglaDiccionario(
        codigo="DESCRIPCION_SIN_FORMATO_ESTANDAR",
        nombre="Descripción sin formato estándar",
        severidad="bajo",
        descripcion="La descripción del objeto debe iniciar con la palabra de su tipo: «Tabla», «Procedimiento» o "
                    "«Función» (usuaria, 13 nov.).",
        alcance="procedimiento",
        activo=True,
    ),
    "ERROR_ORTOGRAFICO": ReglaDiccionario(
        codigo="ERROR_ORTOGRAFICO",
        nombre="Errores ortográficos en la descripción",
        severidad="medio",
        descripcion=(
            "La descripción del procedimiento o de un parámetro tiene palabras mal escritas. "
            "No exige tildes. Vocabulario del equipo: app/reglas/vocabulario_tecnico.txt."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "DESCRIPCION_NO_COINCIDE_CON_NOMBRE": ReglaDiccionario(
        codigo="DESCRIPCION_NO_COINCIDE_CON_NOMBRE",
        nombre="Descripción que no coincide con el nombre",
        severidad="medio",
        descripcion=(
            "La descripción de un parámetro habla de un dato distinto al que indica su nombre "
            "(p. ej. @nCodMoneda descrito como «Monto…»)."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "VALIDAR_DOCUMENTACION_ALTER": ReglaDiccionario(
        codigo="VALIDAR_DOCUMENTACION_ALTER",
        nombre="Validar documentación existente",
        severidad="bajo",
        descripcion=(
            "En un ALTER PROCEDURE, al diccionario le falta la descripción del procedimiento o de un "
            "parámetro. No es error: el objeto ya existía y puede estar documentado de antes; validar."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "DOCUMENTACION_EXISTENTE_EN_ALTER": ReglaDiccionario(
        codigo="DOCUMENTACION_EXISTENTE_EN_ALTER",
        nombre="Validar documentación existente",
        severidad="bajo",
        descripcion=(
            "En un ALTER PROCEDURE se agrega (sp_addextendedproperty) la descripción del procedimiento o de "
            "sus parámetros, que ya existían. No es error, pero la sentencia falla si ya estaban documentados: "
            "se pide verificar (igual que en el diccionario de tablas)."
        ),
        alcance="procedimiento",
        activo=True,
    ),
    "CREATE_SIN_DICCIONARIO": ReglaDiccionario(
        codigo="CREATE_SIN_DICCIONARIO",
        nombre="Procedimiento nuevo sin diccionario",
        severidad="alto",
        descripcion="Se crea un procedimiento (CREATE) y no se adjunta ningún diccionario (usuaria, 9 dic.).",
        alcance="procedimiento",
        activo=True,
    ),
    "ALTER_SIN_DICCIONARIO": ReglaDiccionario(
        codigo="ALTER_SIN_DICCIONARIO",
        nombre="ALTER sin diccionario",
        severidad="bajo",
        descripcion="Se detecta un ALTER sin script de documentación válido del diccionario.",
        alcance="procedimiento",
        activo=True,
    ),
    "VALOR_SIN_COMILLAS": ReglaDiccionario(
        codigo="VALOR_SIN_COMILLAS",
        nombre="Valor sin comillas",
        severidad="critico",
        descripcion=(
            "Nombres sin comillas (@level0name = dbo). Desactivada: SQL Server acepta nombres simples "
            "sin comillas en sp_addextendedproperty."
        ),
        alcance="procedimiento",
        activo=False,
    ),

    # Diccionario de funciones (usuaria, 11 nov.): mismas reglas que el procedimiento; estas nombran a la función.
    "FUNCION_SIN_DESCRIPCION": ReglaDiccionario(
        codigo="FUNCION_SIN_DESCRIPCION",
        nombre="Función no documentada",
        severidad="alto",
        descripcion="Toda función nueva debe tener su descripción en el diccionario.",
        alcance="funcion",
        activo=True,
    ),
    "DESCRIPCION_FUNCION_VACIA": ReglaDiccionario(
        codigo="DESCRIPCION_FUNCION_VACIA",
        nombre="Función sin descripción",
        severidad="medio",
        descripcion="El diccionario de la función está documentado, pero su descripción está vacía.",
        alcance="funcion",
        activo=True,
    ),
    "FUNCION_DUPLICADA": ReglaDiccionario(
        codigo="FUNCION_DUPLICADA",
        nombre="Función duplicada en el script",
        severidad="critico",
        descripcion="La misma función se crea más de una vez en el script.",
        alcance="funcion",
        activo=True,
    ),
    "FUNCION_FUERA_DEL_SCRIPT": ReglaDiccionario(
        codigo="FUNCION_FUERA_DEL_SCRIPT",
        nombre="Función documentada que no está en el script",
        severidad="medio",
        descripcion="El diccionario documenta una función cuyo CREATE/ALTER no está en el script.",
        alcance="funcion",
        activo=True,
    ),
    "NOMBRE_FUNCION_NO_COINCIDE": ReglaDiccionario(
        codigo="NOMBRE_FUNCION_NO_COINCIDE",
        nombre="Nombre de la función no coincide",
        severidad="alto",
        descripcion="El @level1name del diccionario no coincide con el nombre de la función.",
        alcance="funcion",
        activo=True,
    ),
    "TRANSACCION_INCOMPLETA": ReglaDiccionario(
        codigo="TRANSACCION_INCOMPLETA",
        nombre="Transacción sin COMMIT o ROLLBACK",
        severidad="alto",
        descripcion="Si el script del diccionario usa BEGIN TRANSACTION, tiene su COMMIT y su ROLLBACK (usuaria, 11 dic.).",
        alcance="procedimiento",
        activo=True,
    ),
}
