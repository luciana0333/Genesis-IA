# -*- coding: utf-8 -*-
"""
Reglas para diccionario de tablas.

Este catálogo es la fuente de verdad: el analizador de diccionario de tablas
toma de aquí la severidad de cada regla y omite las que tengan activo=False.
"""

from app.reglas.reglas_base import ReglaDiccionario

REGLAS_DICCIONARIO_TABLAS = {
    "TABLA_DUPLICADA": ReglaDiccionario(
        codigo="TABLA_DUPLICADA",
        nombre="Tabla duplicada en el script",
        severidad="critico",
        descripcion="La misma tabla se crea dos veces (dos CREATE TABLE); SQL Server falla en la segunda (error 2714).",
        alcance="tabla",
        activo=True,
    ),
    # --- Qué debe estar documentado -------------------------------------
    "TABLA_SIN_DESCRIPCION": ReglaDiccionario(
        codigo="TABLA_SIN_DESCRIPCION",
        nombre="Tabla no documentada",
        severidad="alto",
        descripcion="Solo CREATE: la tabla no está documentada en el diccionario (falta la sentencia sin @level2type).",
        alcance="tabla",
        activo=True,
    ),
    "DESCRIPCION_TABLA_VACIA": ReglaDiccionario(
        codigo="DESCRIPCION_TABLA_VACIA",
        nombre="Tabla sin descripción",
        severidad="alto",
        descripcion="Solo CREATE: el diccionario de la tabla está documentado, pero su descripción está vacía.",
        alcance="tabla",
        activo=True,
    ),
    "COLUMNA_FALTANTE": ReglaDiccionario(
        codigo="COLUMNA_FALTANTE",
        nombre="Columna no documentada",
        severidad="alto",
        descripcion="La columna no está documentada en el diccionario. En un CREATE aplica a todas las columnas; en un ALTER, solo a las nuevas (ADD).",
        alcance="tabla",
        activo=True,
    ),
    "DESCRIPCION_COLUMNA_VACIA": ReglaDiccionario(
        codigo="DESCRIPCION_COLUMNA_VACIA",
        nombre="Columna sin descripción",
        severidad="alto",
        descripcion="La columna figura en el diccionario, pero no cuenta con una descripción.",
        alcance="tabla",
        activo=True,
    ),
    "DOCUMENTACION_EXISTENTE_EN_ALTER": ReglaDiccionario(
        codigo="DOCUMENTACION_EXISTENTE_EN_ALTER",
        nombre="Validar documentación existente",
        severidad="bajo",
        descripcion=(
            "En un ALTER TABLE se agrega la descripción de la tabla o de una columna que ya existía. "
            "No es error, pero la sentencia falla si ya estaba documentada: se pide verificar."
        ),
        alcance="tabla",
        activo=True,
    ),
    "ACTUALIZACION_SIN_DESCRIPCION_PREVIA": ReglaDiccionario(
        codigo="ACTUALIZACION_SIN_DESCRIPCION_PREVIA",
        nombre="Actualización sin descripción previa",
        severidad="alto",
        descripcion=(
            "Se usa sp_updateextendedproperty sobre una tabla nueva (CREATE) o una columna nueva "
            "(CREATE o ADD): aún no tiene descripción y la ejecución falla."
        ),
        alcance="tabla",
        activo=True,
    ),
    "VALIDAR_COLUMNA_MODIFICADA": ReglaDiccionario(
        codigo="VALIDAR_COLUMNA_MODIFICADA",
        nombre="Validar documentación de columna modificada",
        severidad="bajo",
        descripcion=(
            "Una columna modificada con ALTER COLUMN no está en el diccionario. No es error (ya existía "
            "y puede estar documentada), pero se pide validar."
        ),
        alcance="tabla",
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
        alcance="tabla",
        activo=True,
    ),
    "DESCRIPCION_REPETIDA": ReglaDiccionario(
        codigo="DESCRIPCION_REPETIDA",
        nombre="Descripción repetida",
        severidad="medio",
        descripcion="Varias columnas tienen exactamente la misma descripción (copiar y pegar).",
        alcance="tabla",
        activo=True,
    ),
    "ALTER_SIN_DICCIONARIO": ReglaDiccionario(
        codigo="ALTER_SIN_DICCIONARIO",
        nombre="ALTER sin diccionario",
        severidad="bajo",
        descripcion="ALTER TABLE sin diccionario y sin columnas ADD ni ALTER COLUMN reconocibles.",
        alcance="tabla",
        activo=True,
    ),

    # --- Que todo coincida con la tabla ---------------------------------
    "OBJETO_SIN_ESQUEMA": ReglaDiccionario(
        codigo="OBJETO_SIN_ESQUEMA",
        nombre="Tabla sin esquema",
        severidad="alto",
        descripcion="La tabla indica su esquema en el CREATE o ALTER (ej.: dbo.Cliente).",
        alcance="tabla",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Tablas; aquí solo va lo del diccionario.
        activo=False,
    ),
    "TABLA_NOMBRE_NO_ESTANDAR": ReglaDiccionario(
        codigo="TABLA_NOMBRE_NO_ESTANDAR",
        nombre="Nombre de tabla fuera del estándar",
        severidad="alto",
        descripcion="Al crear la tabla, su nombre no lleva prefijos como TB_, guiones bajos ni espacios, y empieza con mayúscula.",
        alcance="tabla",
        # Inactiva en Diccionarios (usuaria, 9 dic.): es del nombre del objeto y ya la revisa Tablas; aquí solo va lo del diccionario.
        activo=False,
    ),
    "ESQUEMA_NO_COINCIDE": ReglaDiccionario(
        codigo="ESQUEMA_NO_COINCIDE",
        nombre="Esquema no coincide",
        severidad="alto",
        descripcion="El esquema documentado en @level0name no coincide con el esquema real de la tabla.",
        alcance="tabla",
        activo=True,
    ),
    "NOMBRE_VACIO": ReglaDiccionario(
        codigo="NOMBRE_VACIO",
        nombre="Nombre vacío en el diccionario",
        severidad="alto",
        descripcion="@level0name, @level1name o @level2name no pueden ir vacíos (N''): deben indicar el "
                    "esquema, la tabla o la columna documentada.",
        alcance="tabla",
        activo=True,
    ),
    "TABLA_FUERA_DEL_SCRIPT": ReglaDiccionario(
        codigo="TABLA_FUERA_DEL_SCRIPT",
        nombre="Tabla documentada que no está en el script",
        severidad="medio",
        descripcion=(
            "Con varias tablas, el diccionario documenta una cuyo CREATE/ALTER no está en el script: no se puede "
            "revisar su documentación."
        ),
        alcance="tabla",
        activo=True,
    ),
    "NOMBRE_TABLA_NO_COINCIDE": ReglaDiccionario(
        codigo="NOMBRE_TABLA_NO_COINCIDE",
        nombre="Nombre de tabla no coincide",
        severidad="alto",
        descripcion="El nombre documentado en @level1name no coincide con el nombre real de la tabla.",
        alcance="tabla",
        activo=True,
    ),
    "COLUMNA_NO_EXISTE": ReglaDiccionario(
        codigo="COLUMNA_NO_EXISTE",
        nombre="Columna documentada que no existe",
        severidad="critico",
        descripcion="En un CREATE TABLE, el diccionario documenta una columna que no existe en la tabla: el script del diccionario falla.",
        alcance="tabla",
        activo=True,
    ),
    "COLUMNA_NOMBRE_INCORRECTO": ReglaDiccionario(
        codigo="COLUMNA_NOMBRE_INCORRECTO",
        nombre="Columna documentada con nombre incorrecto",
        severidad="critico",
        descripcion="Se documenta una columna que no existe, pero la tabla tiene una con el mismo nombre y otro prefijo (cFecha / dFecha).",
        alcance="tabla",
        activo=True,
    ),
    "TIPO_NIVEL_INCORRECTO": ReglaDiccionario(
        codigo="TIPO_NIVEL_INCORRECTO",
        nombre="Tipo de nivel incorrecto",
        severidad="alto",
        descripcion="En el diccionario de una tabla, @level0type debe ser SCHEMA y @level1type debe ser TABLE.",
        alcance="tabla",
        activo=True,
    ),

    # --- Calidad de las descripciones -----------------------------------
    "DESCRIPCION_TABLA_INADECUADA": ReglaDiccionario(
        codigo="DESCRIPCION_TABLA_INADECUADA",
        nombre="Descripción de tabla inadecuada",
        severidad="medio",
        descripcion="La descripción de la tabla es idéntica a la de una columna o describe un identificador en lugar del propósito de la tabla.",
        alcance="tabla",
        activo=True,
    ),

    "PALABRA_REPETIDA": ReglaDiccionario(
        codigo="PALABRA_REPETIDA",
        nombre="Palabra repetida en la descripción",
        severidad="bajo",
        descripcion="La misma palabra aparece dos veces seguidas en una descripción («de de»).",
        alcance="tabla",
        activo=True,
    ),
    "DESCRIPCION_SIN_FORMATO_ESTANDAR": ReglaDiccionario(
        codigo="DESCRIPCION_SIN_FORMATO_ESTANDAR",
        nombre="Descripción sin formato estándar",
        severidad="bajo",
        descripcion="La descripción del objeto debe iniciar con la palabra de su tipo: «Tabla», «Procedimiento» o "
                    "«Función» (usuaria, 13 nov.).",
        alcance="tabla",
        activo=True,
    ),
    "ERROR_ORTOGRAFICO": ReglaDiccionario(
        codigo="ERROR_ORTOGRAFICO",
        nombre="Errores ortográficos en la descripción",
        severidad="medio",
        descripcion=(
            "Una descripción tiene palabras mal escritas. No exige tildes. Si marca una palabra "
            "correcta del negocio, agréguela a app/reglas/vocabulario_tecnico.txt."
        ),
        alcance="tabla",
        activo=True,
    ),

    # --- Que el script se pueda ejecutar --------------------------------
    "SINTAXIS_DICCIONARIO": ReglaDiccionario(
        codigo="SINTAXIS_DICCIONARIO",
        nombre="Error de sintaxis en el diccionario",
        severidad="critico",
        descripcion="La sentencia sp_addextendedproperty no se puede ejecutar: coma sobrante, falta de '=', cadena sin cerrar o parámetro inválido.",
        alcance="tabla",
        activo=True,
    ),
    "PARAMETROS_INCOMPLETOS": ReglaDiccionario(
        codigo="PARAMETROS_INCOMPLETOS",
        nombre="Faltan datos en la sentencia",
        severidad="alto",
        descripcion="A la sentencia le faltan parámetros obligatorios (@name, @value, @level0/1 type y name) o @level2type sin @level2name.",
        alcance="tabla",
        activo=True,
    ),
    "DOCUMENTACION_DUPLICADA": ReglaDiccionario(
        codigo="DOCUMENTACION_DUPLICADA",
        nombre="Documentación duplicada",
        severidad="alto",
        descripcion="La misma tabla o columna se documenta más de una vez con sp_addextendedproperty; SQL Server rechaza la segunda.",
        alcance="tabla",
        activo=True,
    ),
    "VALOR_SIN_COMILLAS": ReglaDiccionario(
        codigo="VALOR_SIN_COMILLAS",
        nombre="Valor sin comillas",
        severidad="critico",
        descripcion=(
            "Nombres sin comillas (@level0name = dbo). Desactivada: SQL Server acepta nombres simples "
            "sin comillas; los que sí fallarían (espacios, puntos) los detecta SINTAXIS_DICCIONARIO."
        ),
        alcance="tabla",
        activo=False,
    ),
    "TRANSACCION_INCOMPLETA": ReglaDiccionario(
        codigo="TRANSACCION_INCOMPLETA",
        nombre="Transacción sin COMMIT o ROLLBACK",
        severidad="alto",
        descripcion="Si el script del diccionario usa BEGIN TRANSACTION, tiene su COMMIT y su ROLLBACK (usuaria, 11 dic.).",
        alcance="tabla",
        activo=True,
    ),
}
